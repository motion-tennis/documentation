# Pi/Unity 0.4 protocol and complete message catalogue

[All fields and enums](pi-unity-v04-messages.md) · [Protobuf schema](../spec/pi_unity_v04.proto) · [Profile](../spec/pi-unity-v04-profile.json) · [Examples with wire bytes](../fixtures/pi-unity-v04/examples.json) · [Size/check evidence](../evidence/pi-unity-v04-contract-report.json)

**User decisions confirmed on 2026-12-08:** Unity owns ball simulation, contacts, automatic avatar movement, serve context, rules and score. Pi supplies body-relative racket pose in metres and separately identified toss/lift and overhead-motion observations. The user accepted the three recommended choices after selecting the original responsibility change in [ADR 0014](adr/0014-unity-ball-authority-and-pi-racket-input.md).

**Status:** complete, reviewable interface candidate `0.4`, profile revision `pi-unity-body-local-v04-r1`. Schema, limits, examples and Python codec/field checks are supplied. This is not a running Pi/Unity implementation, C# interoperability proof, measured deadline claim, team integration acceptance or stage release. The accepted v0.3 schema/profile, controller interface and evidence are retained. The candidate must be implemented and reviewed at both ends before deployment.

## Task scope and compatibility

This documentation/contract task starts from fetched documentation main `2e6a656894859781a66577b7264356935be56c98` on `codex/pi-unity-protocol-v04`. S1 remains active. No gameplay runtime, existing state-store rewrite or sibling worktree change is authorized by this artifact. The old Pi-owned query/response/commit path is not a step in this new interface. There is no ball snapshot, avatar command or score update sent from Pi because Unity now owns those decisions. Controller/IMU acquisition and the diagnostic IRQ remain unchanged; Pi adapters must preserve their identities instead of pretending an ESP32 already speaks 0.4.

## Message inventory

Every listed body has exactly one definition in the schema. Common Envelope fields, nested fields, enum numbers and conservative byte maxima are all in the [generated field catalogue](pi-unity-v04-messages.md). There are no unspecified extension bags, JSON configuration bodies or hidden gameplay messages in this revision.

| Body | Direction | Channel / timing | Exact purpose and principal content |
| --- | --- | --- | --- |
| `hello` | Pi to Unity | First frame on each connection | Role, exact schema/profile hashes, input rate and data port; Envelope identifies Pi session, clock and run. |
| `hello_result` | Unity to Pi | Reply to each attachment | Acceptance or error, Unity role/hashes and Unity-created game session in Envelope. |
| `match_setup` | Unity to Pi | Control, while suspended | Command ID, roster revision, up to four explicit player/controller/person/hand/calibration bindings, diagnostic/full-match flag. |
| `command_result` | Pi to Unity | Control, after setup/control handling | Echoed command ID/kind, application acceptance, code/detail and installed roster revision. |
| `control_command` | Unity to Pi | Control, on operator action | Pause, resume, retire pending inputs or request recalibration; target slot and expected roster revision. |
| `clock_request` | Pi to Unity | Control, within each 1 s map refresh interval | Exchange ID and Pi send timestamp A. Multiple observations per refresh are allowed. |
| `clock_response` | Unity to Pi | Immediate control reply | Echoed exchange/A, Unity receipt B and response-send C. Pi captures D locally. |
| `clock_map` | Pi to Unity | Control, on a new fit, at least every 1 s while ready | Immutable map ID, Unity session/clock, source/Pi anchors, rate, error/rate bounds and expiry. |
| `heartbeat` | Both directions | Control, every 250 ms | Sender liveness/state and validity-flagged local health; does not relay controller identity. |
| `device_status` | Pi to Unity | Control, every 250 ms and on change | Full controller/camera status snapshot, original IDs/health, genuinely last-seen times, observed persons and ready-slot mask. |
| `racket_batch` | Pi to Unity | Data, each 5 ms release | Batch/roster IDs, 1..8 identified regular-sample inputs; pose, velocities, provenance/quality and serve observations. |
| `result_batch` | Unity to Pi | Data, after bounded physics evaluation | Matching batch/roster, exactly one terminal result per input in the same order, contact/cue and independent serve disposition. |
| `protocol_error` | Both directions | Offending channel, when safely identifiable | Offending sequence, error code/detail and related command ID; malformed framing closes the socket. |

## Transport and framing

Unity listens on TCP **41041 for control** and **41010 for data**. Pi initiates both connections. Their queues and receive assembly buffers are separate. A Unity background I/O adapter receives frames without calling scene APIs; the single Unity simulation consumes validated input at its physics boundary. An optional external relay is transparent and does not invent a healthy Pi, another simulation or another result authority.

Each TCP frame is exactly `uint32 big-endian envelope_length` followed by one `motion.unity.v04.Envelope`, length **1..8192 bytes**. The four-byte prefix excludes itself; total application frame size is at most 8196 bytes, excluding TCP/IP/link headers. Protobuf internal numeric encoding follows its wire format, not a C/C# structure layout. There are no fixed offsets for optional/default/variable fields. Encoded byte maxima in the catalogue include Envelope; helper-message sizes and C ABI allocations are different quantities.

Read partial frames and multiple coalesced frames correctly. Reject zero/oversized length before allocating; never search for a new frame inside a malformed payload. A partial data frame expires after 50 ms, a control frame after 1 s; close that connection and account affected work. Neither timer extends a controller's local 50 ms lifetime. Cap unsent/queued data at four frames and control at sixteen, plus one inbound assembly buffer per channel. If a data/result queue would overflow or hold expired work, stop/close that data stream, signal overload on control and suspend affected play. Do not silently drop an old sample to admit a new one. Network writes, physics and logs never wait on each other synchronously.

Both peers send the exact version, schema and profile bytes. Hash files after checkout in canonical LF form; distribute those LF files and record their SHA-256 values from the evidence report. Reject unknown versions/hashes, unknown fields/enums, duplicate singular fields, non-shortest varints and noncanonical known-field ordering/packed representation. Fixtures pin the agreed encoding for future Pi/C# codecs; Protobuf deterministic serialization alone is not a cross-language compatibility proof. No fallback to 0.3 or reinterpretation of its `state_update` is allowed. Diagnostic trace traffic retains its own existing protocol and is outside this gameplay/control inventory.

## Envelope, sessions and readiness

Envelope carries version 0.4, sender node/process session, per-channel increasing sequence, native send time/clock, run ID and game-session ID. UUID fields are exactly 16 opaque bytes; hashes exactly 32. Provisioned node IDs and clock IDs are positive. All uint64 values are at most `2^56-1`; restart the relevant session before counter exhaustion. Positions/velocities are finite SI values, timestamps integer monotonic microseconds, cue duration milliseconds. UTF-8 reasons are at most 128 encoded bytes and contain no NUL, personal data or secrets.

Pi first attaches control with `hello`, an empty game ID and the configured run ID. Unity responds with its current game ID. Before data attachment, Pi must have an accepted control session; the data `hello` again has an empty game ID but the same Pi session/run/clock and hashes. The data `hello_result` returns the existing game ID; it cannot start another game. Compare both replies, invalidate a previous socket on replacement and bind subsequent frames to the negotiated source sessions/run/game. An unregistered/superseded sender is rejected. Sequences are scoped to sender session and channel, continue across reconnect and are never compared across the two channels.

Start suspended. Unity sends operator-confirmed `match_setup`; Pi validates the unique physical bindings, performs the existing ESP32 association-installation ACK barrier, and returns `command_result` only after successful installation. Slot, controller and tracker-session/person keys are unique and slot-sorted; full doubles has four ready humans. One-to-three-controller diagnostic mode is explicit. No nearest-person reassignment, silent AI player or automatic team switch is permitted. Resume additionally requires valid calibration, clock maps, camera/controller freshness and attached data. Clock-map failures produce suspension even if TCP is alive.

Unity owns the single complete game simulation, roster/game phases, avatar movement and score. The Pi acknowledges input readiness and applies pause/resume/reset-input/recalibration controls; it cannot award points or change ball state. A new match or Unity restart creates a new game ID and closes/re-attaches both sockets; old frames and cues are fenced. A Pi/controller/tracker restart retires old input, gesture and mapping identities, invalidates affected bindings and requires reinstallation before resume. Reconnecting an unchanged source does not prove readiness by itself.

Setup/control commands have a unique ID per game session and kind. Retry an unanswered command after 250 ms with identical body and ID, expire after 1 s and remain suspended on ambiguity. A retry may have a new Envelope sequence; body semantics/ID are unchanged. Retain the original command outcome/body for 2 s, up to 64 commands; a changed duplicate rejects. Backpressure/pause rather than eviction is required while live retention is full. Input/result messages have **no live application retransmission**; TCP recovery is bounded by the original input lifetime. Retain up to 512 batch IDs, original bodies and terminal outcomes for 2 s; do not generate another hit/cue for a duplicate or process a changed body under the same batch ID.

## Racket coordinate and geometry contract

Pi provides the centre of the racket string bed relative to the calibrated player's body reference in metres. The origin is the observed hip midpoint; axes follow the player's calibrated neutral orientation, not a changing screen camera: **+X player-right, +Y gravity-up, +Z backward toward the player**, right-handed. The pose is a constrained calibrated 2.5D estimate, not a claim of measured free-space depth. Calibration includes grip/IMU-to-string-bed transform and the body reference; its ID changes when those conventions change.

The racket-local axes are +X across the string bed to its right, +Y handle-to-head and +Z completing the right-handed basis. The normalized quaternion `[x,y,z,w]` actively rotates that local frame into player-reference axes; q and -q represent the same orientation. The profile uses a string-bed oriented-box collision proxy with half-extents `(0.13,0.17,0.01)` m and norm tolerance 0.001. These chosen demonstrator geometry/range limits are versioned defaults, not measured racket accuracy. Local position components are bounded by 3 m, linear/angular speed magnitudes by 100 m/s and 100 rad/s respectively. Invalid/unavailable fields never become a valid origin or identity pose.

Unity maps this pose onto its own automatically positioned/oriented avatar. Do not add physical station translation to avatar court translation or have Pi predict the avatar root. The shared court diagnostic frame remains right-handed, centre origin, +X near-baseline-right, +Y up, +Z toward the near baseline. For Unity's left-handed representation use an explicit basis conversion, for example vector `S=diag(1,1,-1)` and rotation `R_unity=S*R_protocol*S`; compose with the avatar transform afterward. Verify the adapter with known axes/poses. A changed team camera or court end never changes input handedness or player identity.

## Input, collision, feedback and serve semantics

Every 200 Hz controller sample retains its original controller/session/request/sample identity. Pi may group inputs on the 5 ms release, normally four for four controllers, at most eight/two per controller. It does not create 200 fresh camera frames/s. Fusion retains capture provenance and quality, and joins historical camera/IMU samples with the existing trace evidence. Preserve source/native times in traces; the live message names the Pi-mapped times and map IDs used. A recent packet arrival is not a recent capture.

Unity uses a fixed proposed **5 ms physics step**, separate from 60 Hz render scheduling. A valid input becomes a pending candidate for its first available physics evaluation. Process batch members in their supplied order, close each input's evaluation once, and return a terminal outcome for every member in that same order. Unity may interpolate validated trajectories and use a swept/continuous ball-racket collision method, but may not retroactively reuse a finalized input as a new contact cause. Between fresh eligible inputs the old pose may remain visible; it cannot authorize a new contact after its evaluation/lifetime has ended. A completed missed swing differs from an ordinary no-contact sample and needs a semantic swing-completion decision, not a miss cue every 5 ms.

Exactly one `contact_id` identifies a physical contact episode. Persistent overlap/repeated collision callbacks retain the same event, produce no second gameplay effect and no repeated haptic onset; rearm after separation. A hit result identifies the pending input selected at that evaluation boundary. Store the input order/tick/contact linkage for audit, including any swept segment endpoints; never assign a hit by whichever packet happened to arrive nearest in wall time. Fast-ball and held-racket cases require real physics verification before acceptance.

For `QUALITY_VALID`, pose, calibrated orientation, supporting frame and source map IDs are present. Recheck freshness at Unity evaluation using uncertainty: IMU age at most 30 ms, supporting pose age 80 ms, prediction 50 ms and capture alignment 25 ms. All applicable bounds apply together; clock validity and source uncertainty are included, and unsupported cross-clock age cannot pass. These are inherited candidate limits, not achieved timing. Invalid/stale/overloaded input returns a technical disposition and does not create a hit or point.

Pi's `GESTURE_TOSS` and `GESTURE_OVERHEAD` are separate recognized motions with distinct positive Pi-session gesture IDs. Repeating one recognized event keeps its ID/time; neutral rearming is required before allocating another. No event is explicit `GESTURE_NONE`, ID/time zero. Unity accepts a toss only for the assigned server in its serve-ready phase, and overhead only for that server in the corresponding toss/contact phase. Both need valid input/binding and age at most 250 ms. An accepted overhead motion is **not a hit**; actual ball-racket collision remains required. During a rally, wrong-server, stale or duplicate gestures receive the corresponding serve disposition while valid racket motion can still drive ordinary play. Gesture rejection does not itself become a sporting fault.

`result_batch` echoes batch, roster and each transaction/sample/slot, including technical failures. `contact` is present iff the disposition is HIT; `cue` is always present, with explicit NONE for no output. Serve disposition/gesture identity is independent. A technical result with unavailable clock mapping has `unity_mapping_id=0` and unavailable `evaluated_pi_us=0`; its raw Unity Envelope time remains available and it cannot claim a mapped gameplay contact. Otherwise the result names the immutable mapping used. Pi routes the new semantic result to the original ESP32 and does not recalculate it.

The ESP32 enforces its original 50 ms local expiry from `t0`, original binding and once-only cue policy. Cue intensity is 0..1, requested pulse at most 50 ms and actual driver limits still apply. A late/lost result must not produce a late cue; a Unity game event that already happened is not undone to hide the failure. No unavailable `t1`, successful response or ordinary miss is invented for an expired transaction. Application RTT and electrical timing remain local `tr-t0` and eligible `t1-t0`; stage/display timing needs valid maps and separate optical evidence.

## Liveness, device failures and clocks

Both peers send control heartbeats every 250 ms. Only a **valid incoming control frame from the negotiated remote source** refreshes its 1 s liveness timer. Data traffic, a healthy PC relay, rendering and forwarded ESP32 health cannot masquerade as a Pi heartbeat. A full transmit buffer skips/counts a heartbeat rather than replaying it later. Sender heartbeats use association version zero and invalidate controller-only battery readings; relayed ESP32 health has its original identity/last-seen timestamp in `device_status`.

Pi publishes full device snapshots every 250 ms and on change, coalescing redundant unsent snapshots within bounded control queues. Mark an ESP32 disconnected after 1 s without a valid source control frame. Mark camera disconnected after 1 s without a genuinely new frame, not repeated delivery of an old frame. Unknown camera capture time is explicit `timing_valid=false`. Source freshness for gameplay can fail earlier than the connection timeout. Unity displays affected controller IDs or camera state; loss of Pi control for 1 s displays connection-to-Pi lost. A timeout does not distinguish a Pi crash from network failure. Suspend affected inputs; do not convert a technical failure into a tennis point. Reconnect requires the readiness barrier above.

Pi retains A/B/C/D of each clock exchange and estimates offset/drift with an explicit error bound, not RTT/2. It issues immutable anchor-based maps with rate and rate uncertainty; valid-for time is at most 5 s and accepted network mapping uncertainty at most 2 ms/source. Refresh at least every 1 s and reject readiness earlier when growing uncertainty exceeds its limit. Unity/ESP32/camera raw clocks never step. The live Pi/Unity ClockMap only maps Unity; controller/tracker map IDs resolve through Pi/trace evidence. A Pi restart creates a new reference epoch and invalidates all live maps. None of these numerical gates is proof the hardware can achieve it.

Perform time conversion as integer `pi_anchor_us + round_to_nearest_ties_even((t_unity_us - unity_anchor_us) * rate)`: subtract integer source anchors first, round the small scaled difference and only then add the integer Pi anchor. Do not first cast large absolute timestamps to double. Include quantization and rate-bound growth in uncertainty. At evaluation require estimated source age plus its full bound within each freshness limit, and reject a source time farther in the future than its bound allows.

## Reproduce the catalogue and checks

Use an isolated Python environment and install the pinned [compiler dependencies](../scripts/pi-unity-v04-requirements.txt). From this repository:

```sh
python -m pip install -r scripts/pi-unity-v04-requirements.txt
python scripts/check_pi_unity_v04.py --write
python scripts/check_pi_unity_v04.py
python scripts/check_docs.py
git diff --check
```

The helper compiles the new schema with protoc, creates real Python message classes, round-trips maximum structural witnesses, checks bounds/channel/role/framing and negative field/correlation examples, and regenerates the catalogue plus hexadecimal framed examples. A normal invocation rejects stale saved outputs. All outputs are separate from accepted v0.3 evidence. It does not exercise a live lifecycle, clock estimator, C#/Pi codec, simulation, controller, network or hardware deadline. The [integration test proposals](unity-authority-contract.md#planned-integration-acceptance) remain the runtime acceptance boundary; inherited response targets must be reassessed with actual Unity scheduling.

## Validation record, 2026-12-08

The compiled Python codec/field suite passed 65 checks, including all 13 body size roundtrips, invalid input/framing cases and result correlation. The largest structural envelope is 2017 bytes, within the 8192-byte cap. Saved-output freshness and `git diff --check` passed. The central documentation checker found the same four pre-existing links to the renamed ADR 0013 in the dirty game-repository guidance, with no new documentation errors; those unrelated files were not edited. The accepted v0.3 schema/profile/evidence have no diff. Runtime and target codec/physics acceptance are still pending.
