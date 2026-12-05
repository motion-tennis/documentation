# ADR 0015: Control heartbeat message

[Decision index](README.md) · [Protocol](../protocol.md#control-operations-and-lifecycle) · [Controller](../controller.md) · [Schema](../../spec/motion.proto)

**Status:** Proposed on 2026-12-05 by the requirements engineer's request; team review pending. The ESP32-S3 evaluation firmware (`motion-tennis-controller`, branch `eval/esp32-control-plane`) implements the controller side; no Pi control service implements it yet.

## Context

The [controller lifecycle](../controller.md#radio-and-connection-lifecycle) and the reference profile already propose a 250 ms connection heartbeat and a 1 s connection expiry, but the v0.3 schema had no message for it. `ControlCommand` does not allow a heartbeat operation, and reusing a source-initiated `ClockExchange` would mix liveness with clock observations that the Pi mapping does not consume. The Pi also has no typed way to see a controller's battery, temperature or radio quality, which it needs for warnings and for diagnosing Wi-Fi latency tails.

## Proposal

- Add `Heartbeat heartbeat = 46` to the `Envelope` body and allow it only on the control stream (`transport.control_stream_bodies`).
- Both peers send it every `connection_heartbeat` (250 ms). Any received control frame refreshes liveness; `connection_expiry` (1 s) without one closes the connection, which is then handled exactly like a closed socket.
- Fields: `heartbeat_seq` (per sender session, from 1, contiguous), sender `NodeState`, current `association_version`, battery millivolts and SOC, CPU temperature in 0.01 °C (`sint32`), Wi-Fi RSSI in dBm (`sint32`) and `control_frames_dropped`.
- Each reading has an explicit `*_valid` flag. Zero remains a real reading: 0 °C or a missing fuel gauge are never encoded as an ambiguous proto3 default. A Pi sender leaves the controller readings invalid.
- A sender skips a heartbeat when its transmit buffer is full and counts it, instead of queueing; heartbeats are not replayed.
- Heartbeat values are diagnostic. They never extend the 50 ms controller expiry, change gameplay eligibility or replace `controller_input.battery_millivolts`.

## Consequences

- The schema and profile SHA-256 values change. Every peer must use byte-identical files (LF line endings) to pass `hello`. The [S0 evidence](../../evidence/s0-contract-report.json) was regenerated; all previous roundtrip hashes are unchanged, the new structural maximum is 134 bytes on the control stream and the generated `Heartbeat` struct is 48 bytes on the host ABI.
- `wire_bounds.py` supports `sint32` structural maxima.
- The regenerated evidence was produced with Python 3.10 and GCC 11 instead of the earlier Python 3.14/GCC 16 environment, with the same pinned generator/runtime versions.

## Alternatives

- `ClockExchange` from the controller as heartbeat: no schema change, but it overloads clock evidence and carries no health data.
- Health data in `controller_input`: 200 Hz redundancy and a larger UDP payload for values that change slowly.
- TCP keepalive only: no application-level state and no health data; operating-system timers are not tied to the profile.

## Validation needed

- Pi control-service implementation and interoperability with the ESP32 firmware.
- Measured heartbeat jitter and expiry behavior under Wi-Fi loss and TCP head-of-line blocking (with the [Wi-Fi comparison](0007-wifi-topology-comparison.md)).
- Fuel-gauge integration for valid battery fields.
