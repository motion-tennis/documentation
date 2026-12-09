# ADR 0014: Unity ball authority and Pi racket input

**Refinement confirmed on 2026-12-08:** the user accepted the recommended choices: Unity also owns automatic avatar movement/rules/score; Pi supplies a body-relative racket pose in metres; Pi reports toss/lift and overhead motion as separate events. The [complete 0.4 candidate](../pi-unity-v04.md) supplies schema, profile, fields, sizes and fixtures for review. The original decision below is retained as history; its formerly open ownership/frame/phase choices are now resolved. Runtime compatibility and stage acceptance remain pending.

[Decision index](README.md) · [Successor contract](../unity-authority-contract.md) · [Project status](../project-status.md)

**Status:** the project user selected this responsibility change on 2026-12-01 and explicitly confirmed that the Pi supplies both racket position and detected serve motion. The responsibilities below are agreed design; the successor wire format, detailed parameters and runtime implementation remain unreviewed and unimplemented.

## Context

The accepted S0 v0.3 baseline assigned ball simulation, contact decisions and serve interpretation to the Pi, with a separate Windows store and a presentation-only Unity client. The user now wants Unity to determine ball position, detect ball-racket collisions and return a hit. The Pi must provide racket position together with detected serve motion; Unity decides whether that motion is useful in the current game phase.

## Decision

- Unity is the sole authority for ball position, ball motion and ball-racket contact. The Pi must not calculate a competing ball trajectory or independently declare a hit.
- The Pi fuses the available motion observations into calibrated racket input, recognizes serve motion and supplies both in the same correlated input message. Gesture recognition remains a Pi responsibility even when Unity disregards a gesture.
- A recognized serve motion is an observation, not an instruction to serve. Unity checks the current phase, assigned server, input validity and whether the same gesture has already been consumed. An irrelevant gesture does not invalidate an otherwise usable racket pose.
- Unity returns an identified hit result to the Pi. The Pi routes eligible feedback to the originating ESP32 and preserves source identities, expiry and duplicate suppression.
- The new input/result path replaces the Pi-owned ball query/calculate/update transaction for this successor design. The old `ball_state_request` / `ball_state_response` requirement remains a v0.3 requirement, not a mandatory exchange on the new path.
- Retain the accepted v0.3 schema, profile, fixtures, old store and evidence as a reproducible historical baseline. Do not silently reinterpret those bytes as the new model. The successor contract requires a new negotiated version; `0.4` is the proposed identifier, not an accepted or implemented wire release.

This explicitly supersedes the Pi ball-authority and presentation-only Unity clauses of ADRs 0001, 0002, 0005, 0011 and 0012 for the successor design. It does not erase their historical acceptance or codec results. Unity/C#, the ESP32 hardware direction, Pi fusion, explicit player association, raw source timestamps and the independent diagnostic marker remain selected.

## Consequences and boundaries

Unity physics scheduling now contributes to input-to-hit and controller-feedback latency. The previous render-independent query/commit argument and its fine timing allocations do not establish the successor's timing. Use one Unity simulation authority and measure its tick scheduling and stalls. Both team views read the same ball simulation.

The optional separate C# process can transport input, route results, publish status or keep a replica. It cannot run another ball simulation or report a hit before Unity has decided it. The existing v0.3 store is not already this adapter.

This task changes ball/contact authority and serve observation/context handling only. Ownership and migration of automatic avatar locomotion, scoring, complete match commits and the former lift/toss sequence must be reconciled in the successor review; the user has not selected new algorithms or a replacement for every v0.3 subsystem. No mixed-authority runtime is approved by leaving those decisions open.

Camera capture/tracking deployment is outside this decision. The Pi remains the producer of racket/serve input regardless of where camera inference eventually runs; the earlier presentation arrow alone is not target-device feasibility evidence.

## Validation and handoff

The [successor contract](../unity-authority-contract.md) specifies the responsibility split, proposed fields, identity/failure handling, requirement deltas and planned integration tests. Producers and consumers in controller, tracking, Pi, game and debug need coordinated review. No peer review, runtime compatibility, payload size, hardware result or milestone acceptance is inferred from this user decision.

Task baseline: documentation `c9361531ab220ba8595347ae9574d2e7a89decf5`, game repository `af232d580bbef197a7edf1a85c677c94b2212a04`; active stage S1. Scope is documentation and interface migration design only. No runtime stage exception, stage advancement, source-code change, accepted schema rewrite or modification of the existing uncommitted game tests/capacity notes is part of this task.
