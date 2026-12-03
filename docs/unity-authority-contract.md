# Unity ball authority and Pi racket-input contract

[Documentation home](../README.md) · [Decision ADR 0014](adr/0014-unity-ball-authority-and-pi-racket-input.md) · [Proposed follow-up ADR 0015](adr/0015-unity-match-ownership-and-exchange-rules.md) · [M4 Game Engine node](m4-game-engine-node.md) · [Historical v0.3 protocol](protocol.md) · [Project status](project-status.md)

**Agreed responsibility change, 2026-12-01:** Unity determines ball position and ball-racket hits. The Pi supplies racket position and recognized serve motion together; Unity decides whether the serve observation is useful in the current game context. **Proposed:** the message names/fields and migration details below. **Implemented:** none of this successor path. The historical v0.3 schema, byte sizes and store remain unchanged and do not implement this model.

## Ownership and data path

| Component | Successor responsibility |
| --- | --- |
| ESP32 | Keep regular IMU acquisition, source transaction IDs, local timeout accounting and safe feedback output. |
| Pi | Associate/fuse motion observations, calculate calibrated racket pose, detect serve motion, send both to Unity and route Unity's result to the correct controller. |
| Unity | Own ball position/motion, apply valid racket input to collision detection, decide hits, interpret serve observations using game phase/server and return identified results. |
| Optional separate C# adapter | Transport, bound, route and observe messages without becoming a second ball/contact authority. A stored ball snapshot is a replica of Unity's decision. |
| Debug tools | Join input, gesture, Unity tick/contact and controller feedback by IDs and source times; do not gate gameplay. |

```mermaid
sequenceDiagram
    participant C as ESP32 controller
    participant P as Pi fusion and gesture recognition
    participant U as Unity ball simulation
    C->>C: Regular sample, t0 and transaction ID
    C->>P: IMU sample and controller identity
    P->>P: Fuse observations; obtain racket pose; recognize serve motion
    P->>U: racket_input with pose and serve observation
    U->>U: Validate identity and freshness
    U->>U: Check serve context and simulate ball-racket contact
    U-->>P: input_result with correlated decision
    opt New eligible hit or completed-swing feedback
        P-->>C: Correlated feedback; same source transaction
        C->>C: Validate and actuate only before local expiry
    end
```

The arrows are logical interfaces; an optional PC adapter may relay them. Its local IPC and the successor Pi/PC transport are not implemented or finalized here. The Pi does not need to request ball state to calculate a hit, because it no longer calculates that hit. Any future ball snapshot sent back for diagnostics or avatar coordination is read-only and is not the former mandatory per-sample query.

## Requirement changes

IDs are retained for traceability with an explicit design revision. Earlier v0.3 tests keep their original interpretation; they are not evidence for the revised requirements.

| Requirement | Successor definition or retained constraint |
| --- | --- |
| F-03 | Pi combines camera/body observations and IMU data to produce calibrated racket input. |
| F-04, revised | Each valid selected input reaches Unity with its source identity and receives a correlated result or an explicitly counted failure; a Pi ball-state query is no longer required. |
| F-05, revised | Unity calculates ball motion and ball-racket hits. Pi does not independently decide them. |
| F-06, F-07 | Account for every generated sample. Distinguish no contact, completed missed swing, hit and technical fault; actuate only eligible semantic feedback. |
| F-08, revised for ball state | Unity owns authoritative ball state. A separate service can transport/store replicas without overwriting Unity's decision. Complete match-storage migration remains open. |
| F-09, revised for ball state | Only one Unity simulation authority advances the ball and emits contact results. Two team views do not create two simulations. |
| F-10, F-11, F-20 | Preserve controller/session/sample IDs, unique player binding, explicit faults, reconnect and restart handling. |
| F-14, F-15 | Diagnostic IRQ markers do not become serve detections or extra transactions. Preserve Pi-reference clock mapping and visible uncertainty. |
| F-17, revised | Pi recognizes serve motion and includes it with racket input. Unity alone accepts or disregards it using current game context. |

F-16 avatar locomotion, F-18 scoring and complete-match writer/commit migration need coordinated review with the changed ball authority. The game engine sub-team proposes that Unity owns all three ([ADR 0015](adr/0015-unity-match-ownership-and-exchange-rules.md), 2026-12-02, review pending). Until that review, their existing Pi-specific implementation plans must not be combined with this design as if integration were resolved. Exact lift/toss/contact recognition stages are also open; this decision does not replace a detected human motion with an automatic UI serve.

## Proposed Pi-to-Unity message: `racket_input`

One logical input keeps the originating regular-sample transaction. Batching may share an envelope but must not silently discard source transactions. A recognized serve observation belongs to that input; it is not a second transaction.

| Field group | Required information and meaning |
| --- | --- |
| Identity | Run and Pi session, controller ID/boot session, request sequence, sample ID, confirmed player slot, association version and calibration ID. |
| Timing/provenance | Original IMU time, selected camera frame/person and capture time, fusion time, source clock IDs and applicable Pi time-map version/uncertainty. Keep raw times in trace evidence. |
| Racket pose | Position in metres and normalized orientation quaternion with a declared coordinate frame and calibration. Physical station/body-local pose must not be mistaken for virtual avatar court position. |
| Motion | Racket linear velocity in m/s and angular velocity in rad/s when valid; explicit validity when unavailable. Unity must not derive velocity from unrelated packet-arrival intervals. |
| Input quality | Pose/timing validity and reasons for stale, unavailable, ambiguous or invalid observations. Invalid input cannot create a hit. |
| Serve observation | `NONE` or a recognized serve-motion candidate, a session-scoped gesture ID, source observation time and validity. The same candidate repeated in later inputs retains the same gesture ID. |

The Pi performs gesture recognition. Unity does not have to infer the serve motion again from raw IMU values. It still validates the observation before using it. Detailed gesture stages, detector thresholds and racket geometry are not invented here.

The spatial contract must define whether the Pi supplies a body-local racket pose or a fully transformed world pose, where avatar-root placement is applied, which point represents the racket and its collision surface. Metres, handedness, quaternion convention, axes and calibration must be identical at both ends. Retain the existing calibrated 2.5D constraint; putting a racket in a Unity 3D scene does not create measured camera depth.

## Serve acceptance in Unity

Unity considers a valid serve observation only when the game is in the appropriate serve phase, the controller belongs to the assigned server, the association/calibration is current and the gesture has not expired or already been consumed. Unity records a disposition such as accepted, irrelevant current phase, wrong server, stale or duplicate; these are proposed semantics, not current enum values.

During a rally, Unity can disregard the serve observation while still applying that message's valid racket pose for normal play. A technical fault affecting the pose is different: reject the affected input and show the fault. Repeated delivery of one gesture must not start another toss/serve. A continuous recognized posture is not a new gesture every sample; rearming creates a new gesture identity.

## Proposed Unity-to-Pi message: `input_result`

| Field group | Required information and meaning |
| --- | --- |
| Correlation | Echo the source controller/session/request/sample identity, run, player association and relevant gesture ID. Include Unity simulation session and tick. |
| Input disposition | Applied with no contact, hit, completed missed swing, invalid/stale input or another explicit technical failure. A normal no-contact sample is not a completed missed swing. |
| Contact | For a hit: unique contact/event ID, contact tick/time, point and normal where needed, plus the input identity that caused it. No fabricated contact fields for no contact. |
| Serve disposition | Whether the supplied observation was used or disregarded, with the correlated gesture ID and reason. Ignoring serve motion does not by itself reject racket input. |
| Feedback | Semantic feedback eligibility and enough identity for the Pi to route once to the correct ESP32. Driver limits, local expiry and safe output remain controller constraints. |

Every started input needs outcome accounting, including local Pi rejection, network loss and timeout. Unity's receipt of an input is not a hit. A result may contain a hit only after Unity has accepted one authoritative contact. Repeated collision callbacks during one physical contact must not award multiple hits or trigger multiple haptic cues. The exact mapping of a contact between simulation samples to its causal input must be specified and tested, not guessed by nearest packet arrival.

The Pi routes a valid new result back to its originating controller. It does not recompute the collision. An expired or old-session result cannot trigger a new cue; a Unity contact that happened before a lost/late return still remains a game event. Preserve both facts rather than undoing the event or fabricating timely feedback. Restarted sessions retire pending work and old gesture/contact IDs before reinitialization and resume.

## Transport, bytes and timing migration

This is a breaking semantic change. Propose a negotiated successor version `0.4` with explicit Pi-input and Unity-authority roles; reject mixed v0.3/successor operation. Do not put racket input in the old `state_update` field or call a Unity hit a Pi-generated committed decision. The old `motion.proto`, reference-profile bytes, accepted hashes and generated fixtures remain intact for reproduction.

The successor schema and profile must define bounded collections, string sizes, envelopes, transport, ports, framing and queue policies together. Existing TCP framing and transport reservations are candidates for reuse, not a completed successor wire contract. Recalculate encoded maxima and resource budgets from the finalized schema with both producer/consumer codecs. In particular, the old 2,770-byte publication and 2,779-byte update maxima say nothing about the size of `racket_input` or `input_result`. No exact successor byte count is claimed by this design note.

Keep `t0`, validated complete controller receipt `tr` and electrical onset `t1`. The measured input path now includes Pi fusion, delivery to Unity, Unity scheduling/collision handling, result delivery and feedback routing. A render-independent state-service response no longer proves timely hit calculation. Choose and measure the Unity physics step and continuous/swept collision policy with the actual fast-ball cases; rendering rate alone does not establish collision detection or latency. Reassess the existing 30/40/50 ms reference objectives against that path without inventing new measured limits.

For the previously requested status display, the Pi reports affected controller IDs and source status to the PC/Unity. Unity treats more than 1 s without a valid Pi-specific liveness observation as loss of the Pi connection. A healthy adapter or render loop must not refresh Pi liveness. Specify that status/heartbeat schema in the successor contract; a timeout alone cannot distinguish Pi failure from a network break.

## Planned integration acceptance

These are successor test proposals, not executed tests or replacements for recorded v0.3 evidence. One slice `TX-U01` starts at a regular controller sample and ends in its accounted Unity result and, when eligible, electrical feedback. `TX-U02` is the corresponding visible Unity output branch. A serve observation travels within these slices rather than inventing another sensor transaction.

| Test | Stimulus and expected result | Traceability |
| --- | --- | --- |
| IT-U01: Pi input | Known calibrated pose and labeled serve motions on the Pi. Verify racket pose, source identity and recognized gesture arrive together; no implicit Unity gesture detector is required. | F-03, F-10, F-17; TX-U01; Pi, Unity |
| IT-U02: contact | Known collision, near miss and sustained overlap at declared Unity ticks, including a fast ball. Unity alone reports one hit per contact, and the correct controller receives at most one eligible cue. | F-05, F-07, F-09; TX-U01; Unity, Pi, ESP32 |
| IT-U03: serve context | Deliver the same recognized motion for the valid server before serve, during a rally and from the wrong player. Only the valid context accepts it; otherwise normal valid racket input remains usable. | F-17, F-20; TX-U01; Pi, Unity |
| IT-U04: duplicates | Replay a gesture, input/result and collision callback. Preserve original IDs/results and prevent repeated serve, hit or haptic effect. | F-06, F-09, F-10; TX-U01; all participating nodes |
| IT-U05: stale/invalid input | Freeze/unplug the camera, supply invalid calibration or delay pose/input/result beyond each finalized limit. No invalid input creates a hit; no late result actuates. | F-03, F-06, F-11; TX-U01; tracking, Pi, Unity, ESP32 |
| IT-U06: disconnect/restart | Disconnect ESP32, stop Pi, stop Unity and restart each separately. Display the correct source fault, account pending inputs, fence old identities and require valid reinitialization before resume. | F-11, F-20; TX-U01/02; ESP32, Pi, Unity, optional adapter |
| IT-U07: timing/display | Load/stall Unity and the adapter independently while keeping source traffic. Measure controller-local `tr-t0` and eligible electrical `t1-t0` on hardware; correlate Pi/Unity stage timestamps using valid maps and measure display photons separately. Report losses/timeouts as failures. | F-06, F-10, F-15; N-01, N-04, N-11; TX-U01/02; all participating nodes |

Declare the pose/gesture and collision oracle, stimulus, actual hardware, clocks, thresholds and instrumentation before running each case. Test result names and detailed time budgets remain subject to the successor codec/physics review. No test has passed merely because it appears in this table.

## Follow-up proposals, 2026-12-02

None of the points below is accepted or implemented; they are review inputs.

- **Game engine sub-team answers**, recorded as proposed [ADR 0015](adr/0015-unity-match-ownership-and-exchange-rules.md): Unity owns avatar movement, scoring, serve acceptance and the match; the grip is the racket reference point; Unity answers every input with exactly one result; a 100 ms Pi status is sufficient; no Unity clock exchange for now; control commands are undecided; one screen, horizontal split with team A above team B.
- **Physics sub-team `0.4` proposal** on an unmerged physics task branch, to be confirmed or changed at the 2026-12-03 integration test: `racket_input` per sample and `pi_status` every 100 ms on UDP 41050, `input_result` on UDP 41051, one envelope of at most 1,200 bytes per datagram, a 40 ms Pi result timeout and cue cutoff on the Pi clock, a body-local grip frame with z backward and no measured depth. Its enum values refine the proposed dispositions above; this repository does not yet contain that schema.
- **Unity prototype configuration** reported for the M4 report: tennis simulation step 8,333 µs (about 120 Hz) and Unity's default `Time.fixedDeltaTime` of 20 ms. Nothing was measured; the frame rate is not verified.
- **M4 Game Engine node report:** a proposed TX-U01 budget (11.333 ms from Pi receipt to Pi feedback send, 23.333 ms routine path) and standalone node tests GE-L01–L08, GE-I01–I05 and GE-T01–T05 that complement IT-U01–IT-U07. See the [node report source](m4-game-engine-node.md).

## Handoff and remaining decisions

The user has selected the responsibilities, including Pi production of both input parts. The next bounded interface task is to review both ends and produce the successor schema/profile, compatible C#/Pi fixtures and encoded-size evidence. Resolve racket coordinate/geometry conventions, recognition stages/rearming, contact-to-input attribution, Unity authority session/control setup, broader avatar/score/commit ownership, transport/queue/retention bounds and Unity scheduling before runtime integration.

The scope of this change is the central successor design, ADR, migration notices and the available game-repository guidance. Existing S1 source, accepted v0.3 bytes and evidence, report/PDF/presentation and uncommitted work remain untouched. The controller, tracking, Pi and debug checkouts are unavailable here; their changes and producer/consumer acceptance are not claimed. S1 remains the active incomplete stage; M3/Gate 2 and later runtime gates are not accepted by this note.

## Documentation validation, 2026-12-01

The central checker inspected 56 Markdown files and reported the same 16 S0 evidence-freshness errors observed before this change; no new link, structure or profile errors appeared. `git diff --check` passed in both available repositories. The two new Markdown files passed strict UTF-8, trailing-whitespace and final-newline checks. Accepted v0.3 schema/profile/evidence files have no diff. Mermaid structure was checked, but no Mermaid renderer was available. No codec, runtime, Unity, device or hardware timing test was run for this documentation-only decision.
