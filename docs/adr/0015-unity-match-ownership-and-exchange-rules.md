# ADR 0015: Unity match ownership and Pi/Unity exchange rules

[Decision index](README.md) · [ADR 0014](0014-unity-ball-authority-and-pi-racket-input.md) · [Successor contract](../unity-authority-contract.md) · [M4 Game Engine node](../m4-game-engine-node.md) · [Project status](../project-status.md)

**Status:** Proposed. The game engine sub-team answered the physics sub-team's integration questions on 2026-12-02, and the M4 Game Engine node report of 2026-12-02 adopts these answers as its design basis. No requirements-engineer review or team acceptance of this record exists yet. The physics sub-team's proposed `0.4` wire contract that implements several of these points lives on an unmerged physics task branch and is confirmed or changed at the 2026-12-03 integration test; it is not part of this repository and is not an accepted schema.

## Context

[ADR 0014](0014-unity-ball-authority-and-pi-racket-input.md) moved ball position, ball motion, ball-racket contact and contextual serve use to Unity. It left automatic avatar locomotion, scoring, complete-match ownership, the racket reference point, result cadence, status handling and clock participation open. The physics sub-team asked the game engine sub-team about these points before the first Pi/Unity integration test.

## Proposal

These answers are recorded as the game engine sub-team's position. They are not agreed design until reviewed.

- **Match ownership.** Unity owns automatic avatar movement, tennis scoring, serve acceptance and the match state in addition to the ball and contacts from ADR 0014. The Pi does not plan avatars or award points.
- **Serve observation.** The Pi sends the recognized serve motion in the same message as the racket pose; Unity decides whether it is used.
- **Racket reference.** The Pi sends the grip position in the body-local frame (2.5D, depth not measured); Unity attaches it to the avatar it moves. The game scene is 3D.
- **Result cadence.** Unity answers every racket input with exactly one result: hit, no contact, completed miss, invalid input or technical failure. This keeps the controller-local response `tr` measurable for every sample.
- **Contact detection.** Unity detects a hit by collision in its own simulation. The mapping of a contact to the causing input is specified in the M4 node report (the input whose pose positioned the racket in the contact step) and still needs review.
- **Status.** A Pi status message every 100 ms is sufficient. More than 1 s without it counts as Pi loss, as in the successor contract.
- **Clock synchronization.** The game engine sub-team considers Unity participation in Pi clock exchange not necessary for now. Durations stay on single clocks; cross-device timing claims remain unavailable.
- **Control commands.** Pause, readiness/OK, association and calibration commands are undecided and need a team discussion.
- **Transport.** Message names and ports were left to the interface owners. The physics proposal uses UDP 41050 (Pi to Unity) and 41051 (Unity to Pi), one Protobuf envelope of at most 1,200 bytes per datagram.
- **Display arrangement.** One screen, horizontally split: team A view on top, team B view below. The project user stated this arrangement for the M4 report on 2026-12-02.

## Consequences

- Requirement F-16 (automatic avatar movement) and F-18 (scoring) would be served by Unity rather than by the Pi. F-08 complete-match ownership moves to Unity; any separate C# process can only relay or mirror state. Their requirement text and test mapping need the same review as the ADR 0014 revisions.
- Without clock participation, F-15, NF-11 (N-11) and NF-13 cannot be shown for durations that cross the Unity clock. The M4 report measures network legs as Pi round trip (Pi clock) minus Unity residence (laptop clock), joined by sample identity, and display photons on a common instrument timebase. Whether F-15/NF-13 need revision is open.
- Unity's simulation step enters the controller-feedback path. The local prototype configuration reports a tennis simulation step of 8,333 µs (about 120 Hz) and Unity's default `Time.fixedDeltaTime` of 20 ms. The M4 report re-allocates the M3 budget on that basis as a proposal (see the [M4 node source](../m4-game-engine-node.md#timing-budget)); no timing has been measured.
- The 5 ms physics step of M3 requirement T-04 was the planned Pi step. An 8.333 ms Unity step deviates from it and needs a recorded team decision.
- The single-screen split closes only the screen-arrangement part of M2 Q-05; match length and tie-break configuration remain open.

## Alternatives

- Keep avatar movement and scoring on the Pi and send them to Unity: rejected by the game engine sub-team because it splits match authority across two nodes after ADR 0014.
- Answer only hits: rejected because the controller team journals one reply per sample and needs `tr` for every sample.
- Participate in Pi clock exchange now: deferred; it adds a control path that does not exist yet.

## Validation needed

- Requirements-engineer review of each point and of the F-08, F-15, F-16, F-18, NF-13 and T-04 consequences.
- Integration-test evidence for the exchange rules (one result per input, at most one cue per contact, status timeout).
- Target measurements from the M4 tests GE-T01 to GE-T05, including the actual Unity frame rate, before any timing claim.
- A team decision on control commands.
