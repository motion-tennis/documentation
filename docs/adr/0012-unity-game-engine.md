# ADR 0012: Unity for the Windows game client

**Partial supersession, 2026-12-01:** [ADR 0013](0013-unity-ball-authority-and-pi-racket-input.md) replaces this record's Pi ball/contact authority and presentation-only Unity boundary for the successor design. Unity/C# selection remains. The decisions and v0.3 history below are retained for reproduction; use the [successor contract](../unity-authority-contract.md) for the new Pi racket/serve and Unity contact path.

[Decision index](README.md) · [Game integration](../game-engine.md) · [Master plan](../master-plan.md)

**Status:** Unity selected by explicit user request on 2026-10-29; C# for the committed-state service also confirmed by the user on 2026-11-03. Implementation and validation are pending. Supersedes the SDL3 renderer and native C++20 state-service proposals in [ADR 0005](0005-webcam-wireless-pi3-masterplan.md). The separate service process and Pi calculation authority remain unchanged.

## Context

The earlier reference proposed a native C++20 state service and a separate C++/SDL3 renderer on Windows. The user selected Unity for the game client and later specified C# for the committed-state service as well. The game still needs two views of one doubles match, explicit player assignment, a scoreboard and diagnostics without coupling the Pi's required state exchanges to graphics frames.

## Decision

- Implement the Windows game client, scene rendering, team cameras and player-facing UI in Unity with C#.
- Implement the headless committed-state service in C# and keep it in a separate process from the Unity client/render loop. Unity consumes committed snapshots/events and submits versioned control requests. Pin the verified .NET/runtime target and Unity/package versions with the first implementation.
- Keep ball physics, automatic avatar movement, contact/serve/rules and score calculation on the Pi. Unity animation and built-in physics must not become a second authoritative simulation.
- Preserve the required `ball_state_request`/`ball_state_response`, atomic versioned commits and `state_commit_result`, session/epoch fencing, bounded subscriptions, continuous 200 Hz inputs, diagnostic markers and timing definitions.
- Keep the accepted v0.3 schema and reference-profile bytes unchanged. This engine selection changes the presentation implementation, not the wire contract or calibrated 2.5D input model.
- Pin the Unity editor, Windows build support, render pipeline, scripting backend and C# codec/package versions only after a verified setup. No specific release, installed project or working build is established by this decision.

## Consequences and alternatives

The Unity client needs a compatible C# codec, a bounded state adapter, an explicit world-to-Unity coordinate conversion and two cameras sharing one match version. Existing host fixtures must be extended to verify the new consumer during implementation. Scene/UI work stays on the appropriate Unity thread; state-service responsiveness must be measured under Unity and tracking load. See the [implementation boundary](../game-engine.md#unity-implementation-boundary).

SDL3 is superseded for the game client. Moving state handling into Unity's frame loop or moving the Pi's simulation into Unity would change the established architecture and is outside this decision. Unity rendering does not resolve monocular depth ambiguity or prove timing targets.

## Validation and scope

This task updates shared documentation and the game repository's contributor guidance against documentation revision `7925028a6700df11a52b2eee0c225a9d9578f426`. S1 remains active; no runtime slice or later stage is released by this selection. Check documentation links, consistency and whitespace now. Later implementation must prove C# fixture compatibility, coordinate conversion, consistent two-view state, bounded disconnect/recovery and state-service performance under inference/render load. No Unity installation, source implementation, asset production or hardware test is part of this documentation change.
