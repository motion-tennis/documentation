# M4 Game Engine node: design and standalone test specification

[Documentation home](../README.md) · [Standalone PDF](DRS_M4_MotionTennis_GameEngine.pdf) · [ADR 0014](adr/0014-unity-ball-authority-and-pi-racket-input.md) · [ADR 0015](adr/0015-unity-match-ownership-and-exchange-rules.md) · [Successor contract](unity-authority-contract.md) · [Project status](project-status.md)

**Course milestone:** M4 node report, team Motion Tennis, report date 2026-12-02, owner role: game engine sub-team, requirements review: requirements engineer. This page is the readable source of the standalone PDF. **Status:** specification only. No Unity test, standalone player run, target timing or photon measurement has been executed. The timing re-allocation and the ADR 0015 points are proposals pending team review. The report does not change the active implementation stage.

The course M4 node report is separate from the former roadmap label "M4 four-player evaluation" in [project stages](project-stages.md#migration-from-earlier-roadmap-labels).

## Basis

Accepted M3 R7 (2026-11-18) defines the Windows game node as a C# committed-state service plus a separate Unity two-view client. [ADR 0014](adr/0014-unity-ball-authority-and-pi-racket-input.md) (2026-12-01) moves ball and contact authority to Unity. The game engine sub-team answers of 2026-12-02, recorded as proposed [ADR 0015](adr/0015-unity-match-ownership-and-exchange-rules.md), add avatar movement, scoring, serve acceptance and the match. The report specifies the node in that role while keeping the M3 transactions, stage budgets and requirement IDs (M2 F-01–F-21, NF-01–NF-15; NF-xx corresponds one-to-one to the N-xx labels in [requirements](requirements.md)).

## Node role

The Game Engine is one Unity process on the Windows laptop. It receives one `racket_input` per controller sample from the Pi, places the racket on the player's avatar, advances the only ball simulation, detects contact, decides serves in game context and returns exactly one `input_result` per input. It moves the four avatars, applies tennis scoring and renders two team views. It shares the laptop's failure domain with Camera Tracking and the Debug Collector.

| Responsibility | Game Engine | Not the Game Engine |
| --- | --- | --- |
| Ball and contact | Sole ball motion and hit decision; one HIT per physical contact | The Pi never computes a ball or a hit |
| Serve | Accepts or disregards a recognized serve observation by phase, assigned server and gesture identity | The Pi recognizes the serve motion |
| Match | Avatar movement, scoring, end changes, technical pause; technical failures award no point | No second scorer or avatar planner |
| Presentation | Two team views of one simulation on one 60 Hz screen, team A on top, team B below | Views never run separate simulations |
| Feedback | Marks HIT/COMPLETED_MISS as feedback-eligible | The Pi routes cues; the controller enforces expiry and safe output |

| M3 transaction | Objective | Game Engine part |
| --- | --- | --- |
| TX-01 controller feedback (successor slice TX-U01) | `t0` to reply `tr` p99 ≤30 ms; eligible electrical `t1` p99 ≤40 ms; local expiry 50 ms | Receive input, apply it in the next simulation step, send the result |
| TX-02 selected visible event (successor slice TX-U02) | `t0` to photons p99 ≤80 ms per view, zero missing selected events | The whole display branch |

Revised successor wording applies to F-04, F-05, F-08, F-09 and F-17 (ADR 0014); F-16 and F-18 move to Unity under proposed ADR 0015. F-02, F-14 and NF-09 belong to the controller; NF-02 and T-05–T-07 to controller and Pi; T-09/T-10 only to the historical v0.3 query/commit path.

## Timing budget

All values in milliseconds; they are design allocations, not measurements. M3 gave the game node two shared TX-01 stages (required query/response 1.00 and update/commit 1.00, both removed in the successor) and the TX-02 display stages (local publication 1.000, now an in-process render handoff; frame wait and scene update 18.667; submission to photons 20.000).

The Unity prototype's configuration reports a tennis simulation step of 8,333 µs (about 120 Hz) and Unity's default `Time.fixedDeltaTime` of 20 ms (50 Hz); the M3 5 ms step was the unmeasured Pi-physics reference. The proposed successor allocation replaces the M3 8.00 ms window from Pi receipt to Pi feedback send with 11.333 ms:

| Stage / responsible role | In | Act | Tx | Rx | Out | Total |
| --- | --- | --- | --- | --- | --- | --- |
| Read and encode IMU / controller | 0.20 | 0.30 | 0 | 0 | 0 | 0.50 |
| Controller → Pi / network and Pi I/O | 0 | 0 | 3.50 | 1.50 | 0 | 5.00 |
| Fuse pose, recognize serve, send `racket_input` / Pi fusion | 0.25 | 0.25 | 0 | 0 | 0 | 0.50 |
| Pi → Unity UDP 41050 / network and game I/O | 0 | 0 | 0.30 | 0.35 | 0 | 0.65 |
| Wait for next tennis step (8.333) / game engine | 0 | 8.333 | 0 | 0 | 0 | 8.333 |
| Apply racket, collide, decide result / game engine | 0 | 0.50 | 0 | 0 | 0 | 0.50 |
| Unity → Pi UDP 41051 / game I/O and network | 0 | 0 | 0.30 | 0.35 | 0 | 0.65 |
| Validate result, route feedback / Pi | 0 | 0.70 | 0 | 0 | 0 | 0.70 |
| Feedback → controller / network and controller | 0 | 0 | 3.50 | 1.50 | 0 | 5.00 |
| Validate and activate / controller output | 0 | 1.00 | 0 | 0 | 0.50 | 1.50 |
| **TX-01 total** (M3: 0.45 / 7.75 / 7.60 / 3.70 / 0.50 = 20.00) | 0.45 | 11.083 | 7.60 | 3.70 | 0.50 | **23.333** |

Game Engine residence (complete input receipt to result send) is 8.833 ms, 10.133 ms with both network rows. The routine path is 21.833 ms to reply and 23.333 ms to electrical output; 8.167 ms remain against the 30 ms reply objective.

| TX-02 stage | Budget |
| --- | --- |
| Shared prefix to the Unity decision (0.50 + 5.00 + 0.50 + 0.65 + 8.333 + 0.50; M3 envelope 13.500) | 15.483 |
| Simulation-to-render handoff | 1.000 |
| Frame wait and scene update | 18.667 |
| Submission to photons | 20.000 |
| **Total** (M3: 53.167; objective 80 ms p99 per view) | **55.150** |

Node obligations:

- Start a tennis step at least every 8.333 ms; ball motion and authoritative contact run on that step. Contact on the default 20 ms `fixedDeltaTime` would allow a 33.5 ms routine reply.
- Keep the player loop at ≥120 Hz (vSync off; rendering at 60 Hz, for example with `OnDemandRendering.renderFrameInterval`). A 60 Hz loop runs steps in bursts and gives a 30.167 ms routine reply, above the objective. The prototype's actual frame rate is not yet verified.
- Receive on a dedicated socket thread with complete-receipt timestamps; bounded queue of 4 inputs per controller, 16 in total; each step applies every queued input in arrival order.
- One `input_result` per `racket_input`, residence p99 ≤8.833 ms; the Pi times out after 40 ms (Pi clock). Overflow returns TECHNICAL_FAILURE at once and is counted.
- At most 4 catch-up steps per frame; pause when simulation lag exceeds 20 ms; no silent drops.
- 60 Hz presentation of both views from the same tick; decision to photons at most 64.517 ms at p99.
- More than 1 s without `pi_status` means Pi loss: pause within 1 s plus one frame.

Windows and GPU scheduling prevent a hard bound without target WCET and jitter evidence (NF-10, NF-14).

## Interfaces

Pi ↔ Game Engine traffic uses the physics sub-team's proposed `motion.v04` (major 0, minor 4): one Protobuf `Envelope` per UDP datagram, at most 1,200 bytes, with sender session ID and message sequence from 1. The proposal is to be confirmed at the 2026-12-03 integration test; it is not an accepted schema in this repository.

| Message or signal | Direction and rate | Content |
| --- | --- | --- |
| `racket_input`, UDP 41050 | Pi → Unity, one per controller sample (about 200 Hz each, up to 800/s) | Identity (run, Pi session, controller, boot session, request sequence, sample, slot, association, calibration); unmapped IMU time and Pi times; camera frame/person; body-local grip position with `position_valid` and `depth_measured` = false; orientation with validity; angular velocity; quality; serve candidate, gesture ID and onset |
| `input_result`, UDP 41051 | Unity → Pi, exactly one per input | Identity and gesture ID copied; random Unity session ID; tick; disposition APPLIED_NO_CONTACT, HIT, COMPLETED_MISS, INVALID_INPUT or TECHNICAL_FAILURE; contact ID and tick (HIT only, strictly increasing); serve disposition; feedback eligibility |
| `pi_status`, UDP 41050 | Pi → Unity every 100 ms | Pi session/time, camera connection and age, per-controller connection, age and rate, Pi counters |
| Display | Unity → one 60 Hz screen | Two horizontal team views, scoreboard, server, serve phase, readiness and faults |
| Operator input | Keyboard/mouse | Lobby team selection, binding confirmation, local pause; Pi control commands open |
| Diagnostics, UDP 41030 | Unity → Debug Collector, asynchronous | Proposed `TraceBatch` ([ADR 0013](adr/0013-live-trace-wire-encoding.md)); offline trace-v1 JSONL and a per-input journal until an encoder exists |

Coordinates: the Pi sends right-handed metres, +Y up, body-local grip frame with z backward. Unity converts position to (x, y, −z) and the quaternion to (−x, −y, z, w), then attaches the grip to the avatar's shoulder anchor. The node has no sensor of its own; its actuator is the display, measured with photodiodes. The v0.3 state stream (TCP 41010), control TCP 41041 and `state_publication` are not served by the successor; their bytes and evidence remain a reproducible baseline.

## Platform and deployment

| Layer | Design |
| --- | --- |
| Hardware | Windows laptop with RTX 5080, wired Ethernet (variant A switch, variant B Pi hotspot network), one 60 Hz display; shared with Camera Tracking and the Debug Collector |
| Engine | Unity 6 (6000.2.x reported; exact patch, render pipeline, scripting backend and packages still to be pinned), built-in 3D physics with continuous collision detection for the ball |
| Language and libraries | C#; `Google.Protobuf` with `protoc`-generated classes; .NET `Stopwatch` (QPC) microsecond timestamps |
| Tests | Unity Test Framework (EditMode, PlayMode); headless `-batchmode -runTests` |
| Deployment | Development in the Editor; timing tests on a Windows x64 standalone player started directly on the laptop, with run manifest (commit, Editor version, `packages-lock.json`, proto hash, build settings) |
| Historical | The S1 .NET 8 C# store and its 16 host checks implement the v0.3 role and are not on the successor runtime path |

The Unity project currently exists only on a developer machine; it is not yet in `motion-tennis-game-engine`.

## Node test specification

Each test names its requirements, stimulus, expected result and time measurement; the PDF holds the full text.

| ID | Test | Requirements |
| --- | --- | --- |
| GE-L01 | One result per input and complete accounting | F-04, F-06, F-10, NF-04 |
| GE-L02 | One hit per physical contact, including a 30 m/s ball | F-05, F-07, F-09 |
| GE-L03 | Contact-to-input attribution and dispositions | F-04, F-06, F-07, F-10 |
| GE-L04 | Serve acceptance in game context (staleness on Pi-clock values only) | F-17, F-18, F-20 |
| GE-L05 | Tennis rules, avatars and technical pause | F-16, F-18, F-19 |
| GE-L06 | Sessions, restarts and safe pause (0.9 s versus 1.1 s status gap) | F-11, F-20, F-21 |
| GE-L07 | Coordinate adapter and racket placement | F-03, F-13, NF-07 |
| GE-L08 | Bounded queues and overload | F-06, NF-03, T-03 |
| GE-I01 | Wire conformance against Pi codec fixtures, 1,201-byte rejection | F-10, NF-07 |
| GE-I02 | Live loop with the Pi simulator, 1–4 controllers | F-01, F-04, F-06, NF-04 |
| GE-I03 | Link faults and Pi loss | F-11, F-21, NF-04 |
| GE-I04 | Display output in both views | F-08, F-19, T-08 |
| GE-I05 | Diagnostic export does not block | F-12, NF-04, NF-06 |
| GE-T01 | Residence p99 ≤8.833 ms under load, single `Stopwatch` clock | NF-01, NF-03, NF-14, T-01, P-03 |
| GE-T02 | Loop contribution: `tr − t0` ≤30 ms, `t1 − t0` ≤40 ms at p99; network legs = Pi round trip (Pi clock) − Unity residence (laptop clock) | NF-01, T-01, T-02 |
| GE-T03 | Step cadence ≤8.333 ms p99 with the loop ≥120 Hz, catch-up, stalls | NF-03, NF-14, NF-15, T-04 |
| GE-T04 | Event to photons ≤80 ms p99 per view, photodiodes on the `t0` instrument timebase | F-19, P-01, P-02, T-08 |
| GE-T05 | Observation overhead ≤50 µs per trace point, ≤1 CPU point, ≤1 ms added p99 | NF-06, NF-04 |
| GE-D01 | Requirements-engineer document review | NF-05, NF-08, NF-12, P-03 |

Stubs and simulators: a scripted C# Pi simulator with result ledger; the physics sub-team's Pi node host build with simulated controllers and camera; deterministic swing and ball fixtures stepped manually at 8.333 ms; an injectable clock and frame driver; a seeded fault proxy on 41050/41051; off-screen render textures, a GPU/CPU load generator and a stalling trace sink.

## Open points and owners

| Open point | Evidence or decision to close it | Owner role |
| --- | --- | --- |
| Unity project not in the repository | Push it; pin 6000.2.x patch, packages, render pipeline, scripting backend | Game engine sub-team |
| 8.333 ms step versus M3 5 ms; frame rate | Team decision on T-04 deviation; keep contact off the 20 ms default; verify loop ≥120 Hz with GE-T01/T03 | Game engine sub-team |
| v0.4 is a proposal | Confirm at the 2026-12-03 integration test; record the successor schema/profile centrally with size evidence | Pi and game interface owners |
| Avatar, score and match ownership only in sub-team answers | Review proposed ADR 0015; re-baseline M3 IT-01, IT-04, IT-09 | Requirements engineer |
| No clock synchronization | Decide whether F-15/NF-11/NF-13 need revision | Time synchronization owner |
| Control commands undecided | Define pause, readiness, association and calibration commands and confirmations | Team review |
| Attribution, miss and serve thresholds | Labeled fixtures, GE-L03/L04 | Game engine and Pi fusion owners |
| 2.5D grip, constant depth, yaw drift | Collider tolerance, GE-L07 | Game engine and Pi fusion owners |
| Shared laptop CPU/GPU | GE-T01/T03 with inference running | Integration support |
| Windows-host fail-stop | Runs marked aborted; post-failure behavior inconclusive (Mx) | Integration support |
| Trace encoding | C# `TraceBatch` encoder or trace-v1 JSONL | Game engine sub-team with integration support |
| Historical v0.3 store | Retire or reuse as optional relay/mirror without authority | Game engine sub-team |

## Preparation record

Prepared on 2026-12-02 from M3 R7, Mx R3, ADR 0013/0014, the successor contract, the physics sub-team's `0.4` proposal and runbook, the game engine sub-team answers and the prototype step configuration supplied by the user. Checks on the PDF: all pages rendered and inspected; no student names, emails, credentials or local paths; all 46 requirement IDs (F-01–F-21, NF-01–NF-15, T-01–T-10, P-01–P-03) present; role-only metadata. These checks establish document integrity, not runtime behavior or team acceptance.
