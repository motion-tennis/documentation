"""Compile and inspect the isolated Pi/Unity candidate; no network or device use."""

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from google.protobuf import descriptor_pb2, json_format
from google.protobuf.descriptor import FieldDescriptor as F

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "spec/pi_unity_v04.proto"
PROFILE = ROOT / "spec/pi-unity-v04-profile.json"
COLLECTIONS = {"MatchSetup.players": 4, "DeviceStatus.controllers": 4,
               "CameraHealth.person_ids": 4, "RacketBatch.inputs": 8,
               "ResultBatch.results": 8}


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def variable_limit(field):
    if field.type == F.TYPE_STRING:
        assert field.name == "reason", field.full_name
        return 128
    if field.type == F.TYPE_BYTES:
        return 32 if field.name.endswith("sha256") else 16
    raise ValueError(field.full_name)


def scalar_max(field, profile):
    if field.type == F.TYPE_UINT64:
        return int(profile["maximum_wire_uint64"])
    if field.type == F.TYPE_UINT32:
        return 2**32 - 1
    if field.type == F.TYPE_SINT32:
        return -(2**31)
    if field.type == F.TYPE_BOOL:
        return True
    if field.type in (F.TYPE_FLOAT, F.TYPE_DOUBLE):
        return 1.5
    if field.type == F.TYPE_ENUM:
        return max(field.enum_type.values_by_number)
    if field.type in (F.TYPE_BYTES, F.TYPE_STRING):
        value = "x" * variable_limit(field)
        return value.encode() if field.type == F.TYPE_BYTES else value
    raise ValueError(field.full_name)


def fill_max(message, profile):
    for field in message.DESCRIPTOR.fields:
        if field.containing_oneof:
            continue
        if field.is_repeated:
            count = COLLECTIONS[f"{message.DESCRIPTOR.name}.{field.name}"]
            target = getattr(message, field.name)
            for _ in range(count):
                if field.type == F.TYPE_MESSAGE:
                    fill_max(target.add(), profile)
                else:
                    target.append(scalar_max(field, profile))
        elif field.type == F.TYPE_MESSAGE:
            fill_max(getattr(message, field.name), profile)
        else:
            setattr(message, field.name, scalar_max(field, profile))
    return message


def bounded(message, profile):
    for field, value in message.ListFields():
        if field.is_repeated:
            limit = COLLECTIONS[f"{message.DESCRIPTOR.name}.{field.name}"]
            require(len(value) <= limit, "collection bound")
        for item in value if field.is_repeated else (value,):
            if field.type == F.TYPE_MESSAGE:
                bounded(item, profile)
            elif field.type == F.TYPE_UINT64:
                require(item <= int(profile["maximum_wire_uint64"]), "uint64 bound")
            elif field.type in (F.TYPE_FLOAT, F.TYPE_DOUBLE):
                require(math.isfinite(item), "nonfinite value")
            elif field.type == F.TYPE_ENUM:
                require(item in field.enum_type.values_by_number, "unknown enum")
            elif field.type in (F.TYPE_BYTES, F.TYPE_STRING):
                raw = item.encode("utf-8") if isinstance(item, str) else item
                require(len(raw) <= variable_limit(field), "variable field bound")
                if isinstance(item, str):
                    require("\x00" not in item, "embedded NUL")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(values):
    return len(values) == len(set(values))


def transaction_key(item):
    tx = item.transaction
    require(tx.controller_id > 0 and len(tx.controller_session_id) == 16 and
            tx.request_seq > 0 and item.sample_id > 0 and 1 <= item.player_slot <= 4,
            "input identity")
    return (tx.controller_id, tx.controller_session_id, tx.request_seq)


def check_quaternion(q, tolerance):
    require(abs(math.sqrt(sum(getattr(q, k)**2 for k in "xyzw")) - 1) <= tolerance,
            "quaternion norm")


def check_heartbeat(h):
    require(h.heartbeat_seq > 0 and h.state != 0, "heartbeat identity/state")
    require(not h.battery_valid or h.battery_soc_percent <= 100, "battery percentage")
    if not h.battery_valid:
        require(h.battery_millivolts == h.battery_soc_percent == 0, "invalid battery data")
    require(h.temperature_valid or h.cpu_temperature_centi_c == 0, "invalid temperature data")
    require(h.wifi_valid or h.wifi_rssi_dbm == 0, "invalid radio data")


def validate(raw, module, profile, channel, role):
    require(len(raw) >= 4, "truncated length")
    size = struct.unpack(">I", raw[:4])[0]
    require(0 < size <= profile["limits"]["envelope_bytes"] and len(raw) == size + 4,
            "frame length")
    e = module.Envelope.FromString(raw[4:])
    clean = module.Envelope()
    clean.CopyFrom(e)
    clean.DiscardUnknownFields()
    require(clean.SerializeToString(deterministic=True) == raw[4:], "noncanonical/unknown field")
    require((e.major, e.minor) == (0, 4), "version")
    bounded(e, profile)
    require(e.sender_id > 0 and e.message_seq > 0 and e.clock_id > 0,
            "envelope identity")
    require(len(e.sender_session_id) == len(e.run_id) == 16, "envelope session/run")
    body = e.WhichOneof("body")
    require(body in profile["channels"][channel], "wrong channel")
    require(role in profile["sender_roles"][body], "wrong role")
    require(len(e.game_session_id) == (0 if body == "hello" else 16), "game session")
    m = getattr(e, body)
    if body in ("hello", "hello_result"):
        require(m.schema_sha256 == bytes.fromhex(sha(SCHEMA)) and
                m.profile_sha256 == bytes.fromhex(sha(PROFILE)), "hash mismatch")
        require(m.role == (module.ROLE_PI if body == "hello" else module.ROLE_UNITY), "hello role")
        if body == "hello":
            require(m.input_hz == 200 and m.data_port == 41010, "hello profile")
        else:
            require(m.accepted == (m.code == module.ERROR_NONE), "hello outcome")
    elif body == "match_setup":
        require(m.command_id > 0 and m.roster_revision > 0, "setup identity")
        require(1 <= len(m.players) <= 4 and (m.diagnostic_mode or len(m.players) == 4), "roster count")
        slots = [p.player_slot for p in m.players]
        require(slots == sorted(set(slots)) and all(1 <= x <= 4 for x in slots), "roster slots")
        require(unique([p.controller_id for p in m.players]) and
                unique([(p.tracking_session_id, p.person_id) for p in m.players]), "roster uniqueness")
        for p in m.players:
            require(p.controller_id > 0 and p.person_id > 0 and p.association_version > 0 and
                    p.calibration_id > 0 and p.hand != 0 and len(p.controller_session_id) == 16 and
                    len(p.tracking_session_id) == 16, "binding identity")
    elif body == "command_result":
        require(m.command_id > 0 and m.kind != 0 and m.accepted == (m.code == module.ERROR_NONE), "command result")
    elif body == "control_command":
        require(m.command_id > 0 and m.operation != 0 and m.player_slot <= 4 and
                m.expected_roster_revision > 0, "control command")
    elif body in ("clock_request", "clock_response"):
        require(m.exchange_id > 0, "clock exchange identity")
        if body == "clock_response":
            require(m.unity_send_us >= m.unity_receive_us, "clock response ordering")
    elif body == "clock_map":
        require(m.mapping_id > 0 and len(m.unity_session_id) == 16 and m.unity_clock_id > 0,
                "clock map identity")
        require(abs(m.rate - 1) <= 0.001 and m.uncertainty_us <= 2000 and
                0 <= m.valid_until_pi_us - m.pi_anchor_us <= 5000000, "clock map bounds")
    elif body == "heartbeat":
        check_heartbeat(m)
        require(m.association_version == 0 and not m.battery_valid, "node heartbeat is not controller health")
    elif body == "device_status":
        ids = [c.controller_id for c in m.controllers]
        require(ids == sorted(set(ids)) and all(x > 0 for x in ids) and m.ready_slot_mask <= 15,
                "device list")
        require(m.HasField("camera") and m.camera.state != 0, "camera status")
        require(list(m.camera.person_ids) == sorted(set(m.camera.person_ids)), "camera persons")
        for c in m.controllers:
            require(len(c.controller_session_id) == 16 and c.link_state != 0, "controller health identity")
            if c.HasField("health"):
                check_heartbeat(c.health)
    elif body == "racket_batch":
        require(m.batch_id > 0 and m.roster_revision > 0 and 1 <= len(m.inputs) <= 8, "input batch")
        keys = [transaction_key(x) for x in m.inputs]
        require(unique(keys) and all(sum(k[0] == key[0] for k in keys) <= 2 for key in keys), "input batch keys")
        for x in m.inputs:
            require(x.association_version > 0 and x.calibration_id > 0 and x.quality != 0 and x.HasField("serve"), "input metadata")
            if x.quality == module.QUALITY_VALID:
                require(x.HasField("pose") and x.pose.HasField("position_m") and
                        x.pose.HasField("orientation") and x.controller_mapping_id > 0 and
                        x.tracking_mapping_id > 0 and x.pose_frame_id > 0, "valid input provenance/pose")
                check_quaternion(x.pose.orientation, profile["limits"]["quaternion_norm_error"])
                require(all(abs(getattr(x.pose.position_m, k)) <= 3 for k in "xyz"), "position range")
                require(x.fusion_pi_us >= max(x.imu_pi_us, x.pose_pi_us), "input time order")
            if x.velocity_valid:
                require(x.HasField("linear_velocity_m_s") and x.HasField("angular_velocity_rad_s"), "velocity presence")
                for v in (x.linear_velocity_m_s, x.angular_velocity_rad_s):
                    require(sum(getattr(v, k)**2 for k in "xyz") <= 100**2, "velocity range")
            require((x.serve.kind == module.GESTURE_NONE and x.serve.gesture_id == x.serve.observed_pi_us == 0) or
                    (x.serve.kind != module.GESTURE_NONE and x.serve.gesture_id > 0), "gesture identity")
    elif body == "result_batch":
        require(m.batch_id > 0 and m.roster_revision > 0 and 1 <= len(m.results) <= 8, "result batch")
        require(unique([transaction_key(x) for x in m.results]), "result keys")
        for x in m.results:
            require(x.disposition != 0 and x.HasField("cue"), "result metadata")
            if x.disposition in (module.INPUT_NO_CONTACT, module.INPUT_HIT, module.INPUT_COMPLETED_MISS):
                require(x.unity_mapping_id > 0, "gameplay result clock map")
            elif x.unity_mapping_id == 0:
                require(x.evaluated_pi_us == 0, "unmapped result time must be unavailable")
            require(x.HasField("contact") == (x.disposition == module.INPUT_HIT), "contact presence")
            if x.HasField("contact"):
                require(x.contact.contact_id > 0 and x.contact.HasField("world_position_m") and
                        x.contact.HasField("world_normal") and 0 <= x.contact.relative_speed_m_s <= 100,
                        "contact fields")
                require(abs(math.sqrt(sum(getattr(x.contact.world_normal, k)**2 for k in "xyz")) - 1) <= 0.001, "contact normal")
            require((x.serve_disposition == module.SERVE_NONE) == (x.gesture_id == 0), "serve disposition")
            cue = x.cue
            require(0 <= cue.intensity <= 1 and cue.duration_ms <= 50, "cue limits")
            if cue.kind == module.CUE_NONE:
                require(cue.cue_id == cue.duration_ms == 0 and cue.intensity == 0 and not cue.electrical_eligible, "no-cue fields")
            else:
                require(cue.cue_id > 0, "cue identity")
            if x.disposition in (module.INPUT_NO_CONTACT, module.INPUT_HIT, module.INPUT_COMPLETED_MISS):
                require(x.code == module.ERROR_NONE, "gameplay error")
            else:
                require(x.code != module.ERROR_NONE, "missing technical error")
    elif body == "protocol_error":
        require(m.code != module.ERROR_NONE, "missing protocol error")
    return e


def frame(e):
    raw = e.SerializeToString(deterministic=True)
    return struct.pack(">I", len(raw)) + raw


def validate_pair(inputs, results, module):
    require((inputs.batch_id, inputs.roster_revision) == (results.batch_id, results.roster_revision),
            "result batch correlation")
    require([(transaction_key(x), x.sample_id, x.player_slot) for x in inputs.inputs] ==
            [(transaction_key(x), x.sample_id, x.player_slot) for x in results.results],
            "result member correlation")
    for x, y in zip(inputs.inputs, results.results):
        require(x.serve.gesture_id == y.gesture_id, "result gesture correlation")
        if y.serve_disposition == module.SERVE_TOSS_ACCEPTED:
            require(x.serve.kind == module.GESTURE_TOSS, "toss result kind")
        if y.serve_disposition == module.SERVE_OVERHEAD_ACCEPTED:
            require(x.serve.kind == module.GESTURE_OVERHEAD, "overhead result kind")
        if x.quality != module.QUALITY_VALID:
            require(y.disposition not in (module.INPUT_HIT, module.INPUT_NO_CONTACT, module.INPUT_COMPLETED_MISS),
                    "invalid input cannot produce gameplay")


def examples(m):
    def base(body):
        role = "UNITY" if body in {"hello_result", "match_setup", "control_command", "clock_response", "result_batch"} else "PI"
        e = m.Envelope(minor=4, sender_id=200 if role == "UNITY" else 100,
                       sender_session_id=(b"U" if role == "UNITY" else b"P") * 16,
                       message_seq=1, sent_time_us=1000000, clock_id=2 if role == "UNITY" else 1,
                       run_id=b"R"*16, game_session_id=b"" if body == "hello" else b"G"*16)
        getattr(e, body).SetInParent()
        return e
    result = {f.name: base(f.name) for f in m.Envelope.DESCRIPTOR.oneofs_by_name["body"].fields}
    h = result["hello"].hello
    h.role, h.input_hz, h.data_port = m.ROLE_PI, 200, 41010
    h.schema_sha256, h.profile_sha256 = bytes.fromhex(sha(SCHEMA)), bytes.fromhex(sha(PROFILE))
    h = result["hello_result"].hello_result
    h.role, h.accepted = m.ROLE_UNITY, True
    h.schema_sha256, h.profile_sha256 = bytes.fromhex(sha(SCHEMA)), bytes.fromhex(sha(PROFILE))
    setup = result["match_setup"].match_setup
    setup.command_id, setup.roster_revision, setup.diagnostic_mode = 1, 1, True
    setup.players.add(player_slot=1, controller_id=301, controller_session_id=b"C"*16,
                      tracking_session_id=b"T"*16, person_id=9, association_version=1,
                      calibration_id=1, hand=m.HAND_RIGHT)
    cr = result["command_result"].command_result
    cr.command_id, cr.kind, cr.accepted, cr.roster_revision = 1, m.COMMAND_SETUP, True, 1
    cc = result["control_command"].control_command
    cc.command_id, cc.operation, cc.expected_roster_revision = 2, m.CONTROL_PAUSE, 1
    result["clock_request"].clock_request.CopyFrom(m.ClockRequest(exchange_id=1, pi_send_us=1000000))
    result["clock_response"].clock_response.CopyFrom(m.ClockResponse(exchange_id=1, pi_send_us=1000000,
                                                                 unity_receive_us=1100000, unity_send_us=1100010))
    result["clock_map"].clock_map.CopyFrom(m.ClockMap(mapping_id=1, unity_session_id=b"U"*16,
        unity_clock_id=2, unity_anchor_us=1100000, pi_anchor_us=1000000, rate=1,
        uncertainty_us=500, valid_until_pi_us=6000000, rate_uncertainty_ppb=10000))
    result["heartbeat"].heartbeat.CopyFrom(m.Heartbeat(heartbeat_seq=1, state=m.NODE_READY))
    status = result["device_status"].device_status
    status.roster_revision, status.ready_slot_mask = 1, 1
    c = status.controllers.add(controller_id=301, controller_session_id=b"C"*16,
                               link_state=m.NODE_READY, last_seen_pi_us=1000000, calibration_id=1)
    c.health.CopyFrom(m.Heartbeat(heartbeat_seq=1, state=m.NODE_READY, association_version=1))
    status.camera.CopyFrom(m.CameraHealth(state=m.NODE_READY, tracking_session_id=b"T"*16,
        frame_id=1, capture_pi_us=980000, last_frame_received_pi_us=990000, timing_valid=True, person_ids=[9]))
    batch = result["racket_batch"].racket_batch
    batch.batch_id, batch.roster_revision = 1, 1
    x = batch.inputs.add(sample_id=1, player_slot=1, association_version=1, calibration_id=1,
        t0_controller_us=900000, imu_pi_us=990000, pose_pi_us=980000, pose_frame_id=1,
        fusion_pi_us=995000, controller_mapping_id=1, tracking_mapping_id=2,
        time_uncertainty_us=2000, velocity_valid=True, quality=m.QUALITY_VALID)
    x.transaction.CopyFrom(m.Transaction(controller_id=301, controller_session_id=b"C"*16, request_seq=1))
    x.pose.position_m.CopyFrom(m.Vector3(x=0.2, y=0.5))
    x.pose.orientation.w = 1
    x.linear_velocity_m_s.x, x.angular_velocity_rad_s.z = 1, 0.5
    x.serve.SetInParent()
    rb = result["result_batch"].result_batch
    rb.batch_id, rb.roster_revision = 1, 1
    y = rb.results.add(sample_id=1, player_slot=1, disposition=m.INPUT_HIT,
                       simulation_tick=200, evaluated_pi_us=1000000, unity_mapping_id=1)
    y.transaction.CopyFrom(x.transaction)
    y.contact.contact_id, y.contact.world_position_m.x, y.contact.world_normal.z = 1, 1, 1
    y.contact.relative_speed_m_s = 10
    y.cue.CopyFrom(m.Cue(kind=m.CUE_HIT, cue_id=1, intensity=0.5, duration_ms=20, electrical_eligible=True))
    result["protocol_error"].protocol_error.CopyFrom(m.ProtocolError(offending_message_seq=1,
        code=m.ERROR_MESSAGE, reason="Invalid message"))
    return result


def run_checks(m, profile):
    sample = examples(m)
    checks = []
    for body, e in sample.items():
        role = profile["sender_roles"][body][0]
        channel = "data" if body in {"racket_batch", "result_batch"} else "control"
        validate(frame(e), m, profile, channel, role)
        checks.append("valid_" + body)
    inp, out = sample["racket_batch"].racket_batch, sample["result_batch"].result_batch
    validate_pair(inp, out, m)
    checks.append("fixture_input_result_correlation")

    def reject(name, body, mutate=None, channel=None, role=None, raw=None):
        e = m.Envelope()
        e.CopyFrom(sample[body])
        if mutate:
            mutate(e)
        channel = channel or ("data" if body in {"racket_batch", "result_batch"} else "control")
        role = role or profile["sender_roles"][body][0]
        try:
            validate(raw if raw is not None else frame(e), m, profile, channel, role)
        except ValueError:
            checks.append("reject_" + name)
            return
        raise AssertionError("Unexpected acceptance: " + name)

    reject("old_version", "heartbeat", lambda e: setattr(e, "minor", 3))
    reject("wrong_channel", "racket_batch", channel="control")
    reject("wrong_role", "racket_batch", role="UNITY")
    reject("missing_session", "heartbeat", lambda e: setattr(e, "sender_session_id", b""))
    reject("unknown_enum", "heartbeat", lambda e: setattr(e.heartbeat, "state", 99))
    reject("bad_hash", "hello", lambda e: setattr(e.hello, "schema_sha256", b"X"*32))
    reject("long_reason", "protocol_error", lambda e: setattr(e.protocol_error, "reason", "x"*129))
    reject("embedded_nul", "protocol_error", lambda e: setattr(e.protocol_error, "reason", "x\x00y"))
    reject("uint64_overflow", "heartbeat", lambda e: setattr(e, "message_seq", 2**56))
    reject("invalid_battery", "heartbeat", lambda e: setattr(e.heartbeat, "battery_millivolts", 4000))
    reject("bad_quaternion", "racket_batch", lambda e: setattr(e.racket_batch.inputs[0].pose.orientation, "w", 2))
    reject("nonfinite", "racket_batch", lambda e: setattr(e.racket_batch.inputs[0].pose.position_m, "x", float("nan")))
    reject("position_range", "racket_batch", lambda e: setattr(e.racket_batch.inputs[0].pose.position_m, "x", 4))
    reject("pose_missing", "racket_batch", lambda e: e.racket_batch.inputs[0].ClearField("pose"))
    reject("bad_slot", "racket_batch", lambda e: setattr(e.racket_batch.inputs[0], "player_slot", 5))
    reject("duplicate_input", "racket_batch", lambda e: e.racket_batch.inputs.add().CopyFrom(e.racket_batch.inputs[0]))
    def too_many(e):
        for i in range(8):
            x = e.racket_batch.inputs.add()
            x.CopyFrom(e.racket_batch.inputs[0])
            x.transaction.request_seq = i + 2
    reject("nine_inputs", "racket_batch", too_many)
    reject("gesture_without_id", "racket_batch", lambda e: setattr(e.racket_batch.inputs[0].serve, "kind", m.GESTURE_TOSS))
    reject("hit_without_contact", "result_batch", lambda e: e.result_batch.results[0].ClearField("contact"))
    reject("no_contact_with_contact", "result_batch", lambda e: setattr(e.result_batch.results[0], "disposition", m.INPUT_NO_CONTACT))
    reject("cue_too_long", "result_batch", lambda e: setattr(e.result_batch.results[0].cue, "duration_ms", 51))
    reject("serve_without_gesture", "result_batch", lambda e: setattr(e.result_batch.results[0], "serve_disposition", m.SERVE_TOSS_ACCEPTED))
    reject("clock_reversed", "clock_response", lambda e: setattr(e.clock_response, "unity_send_us", 1))
    reject("partial_roster_as_match", "match_setup", lambda e: setattr(e.match_setup, "diagnostic_mode", False))
    reject("missing_length", "heartbeat", raw=b"\x00")
    reject("oversized_length", "heartbeat", raw=struct.pack(">I", 8193))
    reject("truncated_frame", "heartbeat", raw=frame(sample["heartbeat"])[:-1])
    # Correctly framed but unknown field and overlong varint must also be rejected.
    payload = sample["heartbeat"].SerializeToString(deterministic=True) + b"\xa0\x06\x01"
    reject("unknown_wire_field", "heartbeat", raw=struct.pack(">I", len(payload)) + payload)
    payload = sample["heartbeat"].SerializeToString(deterministic=True).replace(b"\x10\x04", b"\x10\x84\x00", 1)
    reject("overlong_varint", "heartbeat", raw=struct.pack(">I", len(payload)) + payload)
    # Positive gesture and no-contact cases preserve their independent semantics.
    e = m.Envelope()
    e.CopyFrom(sample["racket_batch"])
    e.racket_batch.inputs[0].serve.CopyFrom(m.ServeGesture(kind=m.GESTURE_TOSS, gesture_id=1, observed_pi_us=990000))
    validate(frame(e), m, profile, "data", "PI")
    sample["racket_toss_example"] = e
    checks.append("valid_toss_with_pose")
    e = m.Envelope()
    e.CopyFrom(sample["result_batch"])
    y = e.result_batch.results[0]
    y.ClearField("contact")
    y.cue.Clear()
    y.disposition = m.INPUT_NO_CONTACT
    y.gesture_id, y.serve_disposition = 1, m.SERVE_IGNORED_PHASE
    validate(frame(e), m, profile, "data", "UNITY")
    sample["ignored_serve_valid_pose_example"] = e
    checks.append("valid_ignored_serve_no_contact")
    validate_pair(sample["racket_toss_example"].racket_batch, e.result_batch, m)
    checks.append("ignored_gesture_preserves_input_correlation")
    eight = m.Envelope()
    eight.CopyFrom(sample["racket_batch"])
    eight.racket_batch.ClearField("inputs")
    for controller in range(4):
        for seq in range(1, 3):
            x = eight.racket_batch.inputs.add()
            x.CopyFrom(inp.inputs[0])
            x.player_slot = controller + 1
            x.transaction.controller_id = 301 + controller
            x.transaction.controller_session_id = bytes([65 + controller]) * 16
            x.transaction.request_seq, x.sample_id = seq, seq
    validate(frame(eight), m, profile, "data", "PI")
    sample["eight_input_example"] = eight
    checks.append("valid_four_controllers_eight_inputs")
    # Pair validation checks that a perfectly decodable result still belongs to this input.
    for label, change in (
            ("batch", lambda r: setattr(r, "batch_id", 2)),
            ("sample", lambda r: setattr(r.results[0], "sample_id", 2)),
            ("controller", lambda r: setattr(r.results[0].transaction, "controller_id", 999)),
            ("gesture", lambda r: setattr(r.results[0], "gesture_id", 2)),
            ("missing_result", lambda r: r.ClearField("results"))):
        r = m.ResultBatch()
        r.CopyFrom(out)
        change(r)
        try:
            validate_pair(inp, r, m)
        except ValueError:
            checks.append("reject_uncorrelated_" + label)
        else:
            raise AssertionError("Unexpected correlated acceptance: " + label)
    return checks, sample


def catalog(module, source, sizes):
    comments = {tuple(x.path): (x.leading_comments + x.trailing_comments).strip().replace("\n", " ")
                for x in source.source_code_info.location}
    lines = ["# Pi/Unity 0.4 complete message and field catalogue", "",
             "[Protocol and semantics](pi-unity-v04.md) · [Schema](../spec/pi_unity_v04.proto) · [Profile](../spec/pi-unity-v04-profile.json)", "",
             "Generated by `scripts/check_pi_unity_v04.py --write`. Field comments and tags come from the compiled schema. These are reviewable interface definitions, not implemented Pi/C# services.", "",
             "## Complete transmitted messages", "",
             "Every body below is wrapped in one Envelope and prefixed by a four-byte big-endian envelope length. Sizes are conservative encoded structural maxima, including Envelope, excluding the prefix and network headers. They are not typical traffic sizes or RAM struct sizes.", "",
             "| Body | Maximum envelope bytes | With length prefix |", "| --- | ---: | ---: |"]
    for name, row in sizes.items():
        lines.append(f"| `{name}` | {row['envelope_bytes']} | {row['framed_bytes']} |")
    lines.extend(["", "## Field-size rules", "",
                  "Protobuf has no fixed field offsets. A present field includes its tag, and length-delimited fields include a length varint. `float` values use 4 bytes, `double` 8, bool 1, uint32/sint32 at most 5 and this profile's uint64 at most 8, before the tag. Default-valued implicit scalar fields are omitted. Bytes/string sizes below exclude their tag/length. Repeated counts and all conditional presence rules are enforced by the profile and protocol; proto3 alone does not enforce them. See the [official encoding reference](https://protobuf.dev/programming-guides/encoding/).", ""])
    type_names = {F.TYPE_UINT32: "uint32", F.TYPE_UINT64: "uint64", F.TYPE_SINT32: "sint32",
                  F.TYPE_FLOAT: "float32", F.TYPE_DOUBLE: "float64", F.TYPE_BOOL: "bool",
                  F.TYPE_BYTES: "bytes", F.TYPE_STRING: "UTF-8 string"}
    for mi, descriptor in enumerate(module.DESCRIPTOR.message_types_by_name.values()):
        lines.extend([f"## {descriptor.name}", "", "| Tag | Field | Type / bound | Meaning / presence |", "| ---: | --- | --- | --- |"])
        for fi, field in enumerate(descriptor.fields):
            kind = (field.message_type.name if field.type == F.TYPE_MESSAGE else
                    field.enum_type.name if field.type == F.TYPE_ENUM else type_names[field.type])
            if field.is_repeated:
                kind += f" repeated, max {COLLECTIONS[descriptor.name + '.' + field.name]}"
            elif field.type in (F.TYPE_BYTES, F.TYPE_STRING):
                kind += f", max {variable_limit(field)} bytes"
            meaning = comments.get((4, mi, 2, fi), "") or ("Exactly one body is present." if field.containing_oneof else "See protocol presence rules.")
            lines.append(f"| {field.number} | `{field.name}` | {kind} | {meaning.replace('|', '/')} |")
        lines.append("")
    for descriptor in module.DESCRIPTOR.enum_types_by_name.values():
        lines.extend([f"## {descriptor.name}", "", "| Value | Name |", "| ---: | --- |"])
        for value in descriptor.values:
            lines.append(f"| {value.number} | `{value.name}` |")
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate catalogue, examples and size evidence")
    args = parser.parse_args()
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="pi-unity-v04-") as temp:
        subprocess.run([sys.executable, "-m", "grpc_tools.protoc", "-I", str(SCHEMA.parent),
                        "--python_out=" + temp, "--include_source_info",
                        "--descriptor_set_out=" + temp + "/schema.pb", str(SCHEMA)], check=True)
        spec = importlib.util.spec_from_file_location("pi_unity_v04_pb2", Path(temp) / "pi_unity_v04_pb2.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        source = descriptor_pb2.FileDescriptorSet.FromString((Path(temp) / "schema.pb").read_bytes()).file[0]
        checks, sample = run_checks(m, profile)
        sizes = {}
        for field in m.Envelope.DESCRIPTOR.oneofs_by_name["body"].fields:
            e = fill_max(m.Envelope(), profile)
            e.major, e.minor = 0, 4
            fill_max(getattr(e, field.name), profile)
            raw = frame(e)
            require(len(raw) - 4 <= profile["limits"]["envelope_bytes"], "structural maximum exceeds frame cap")
            require(m.Envelope.FromString(raw[4:]) == e, "maximum roundtrip")
            sizes[field.name] = {"envelope_bytes": len(raw) - 4, "framed_bytes": len(raw),
                                 "sha256": hashlib.sha256(raw[4:]).hexdigest()}
            checks.append("maximum_roundtrip_" + field.name)
        evidence = {"status": "passed_host_python_codec_checks_not_runtime_acceptance",
                    "schema_sha256": sha(SCHEMA), "profile_sha256": sha(PROFILE),
                    "validator_sha256": sha(Path(__file__)),
                    "requirements_sha256": sha(ROOT / "scripts/pi-unity-v04-requirements.txt"),
                    "tools": {n: importlib.metadata.version(n) for n in ("grpcio-tools", "protobuf")},
                    "maximum_method": "All bounded fields/collections populated, max legal uint widths, version fixed 0.4. Structural witnesses can be semantically invalid; valid examples are separate.",
                    "maximum_envelopes": sizes, "checks": checks, "check_count": len(checks),
                    "limitations": ["No generated C#/Pi codec, C ABI/RAM, physics, runtime, device or hardware timing evidence.",
                                    "Validator checks frame/field-local semantics, not a deployed lifecycle or clock estimator."]}
        examples_json = {name: {"envelope_bytes": len(frame(e)) - 4, "framed_hex": frame(e).hex(),
                               "decoded": json_format.MessageToDict(e, preserving_proto_field_name=True)}
                         for name, e in sample.items()}
        outputs = {ROOT / "evidence/pi-unity-v04-contract-report.json": json.dumps(evidence, indent=2) + "\n",
                   ROOT / "fixtures/pi-unity-v04/examples.json": json.dumps(examples_json, indent=2) + "\n",
                   ROOT / "docs/pi-unity-v04-messages.md": catalog(m, source, sizes)}
        for path, content in outputs.items():
            if args.write:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8", newline="\n")
            else:
                require(path.is_file() and path.read_text(encoding="utf-8") == content,
                        "Generated output is stale: " + str(path.relative_to(ROOT)))
        print(f"PASS: {len(checks)} host codec/field checks; {len(sizes)} body sizes; "
              f"largest envelope {max(x['envelope_bytes'] for x in sizes.values())} bytes.")


if __name__ == "__main__":
    main()
