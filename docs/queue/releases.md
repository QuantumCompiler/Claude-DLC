# Releases

## Orchestra 0.12.6

state: shipped

What Orchestra has shipped, from its changelog.

## Counsel Review 0.13.1

state: shipped

What Counsel Review has shipped, from its changelog.

## Charter 0.2.1

state: shipped

What Charter has shipped, from its changelog.

## Orchestra 0.13

state: shipped

The next Orchestra work: the review gate on the engine, personas, flows and the hub.

## Foundry 0.16

state: shipped

Reviews run on Orchestra's engine, then the rename to Foundry. Planned as Counsel Review 0.14.

## Foundry 0.17

state: shipped

Foundry's app covers building as well as reviewing.

## Foundry 0.18

state: shipped

Build and review routines and skills are kept apart.

## Foundry 0.19

state: shipped

Six entries in Foundry's navigation, each section's pages under it.

## Foundry 0.20

state: shipped

Implementations and Reviews: the two sides under the names the user uses.

## Charter 0.3

state: shipped

Move Sovereign onto Charter, then the Product Manager's own work.

## Ink 0.5

state: shipped

Shared server helpers and the rest of the house style.

## Atelier 1.0

state: shipped

The design persona.

## Orchestra Cost

state: shipped

Cut the cost of Orchestra's fixed overhead and limit it: settle the harness facts, measure with repeats and per-stage cache cost, a hard dollar budget, a lint for always-loaded text, a direct-API backend for read-only stages and a cheaper hook dispatcher.

## Product 1.0

state: shipped

Compass, the Product persona, and Orchestra's small changes it needs. Charter becomes Program: the spec work moves to Compass, and Charter keeps tickets, releases, status and the atlas. Build order: persona aliases (71), choices in `ask` and what `owns` does (72), the Compass plugin (73), Charter's deprecation of the spec side (74), then spec challenge (75), a dollar cap and recorded cost for job pack runs (90), research (76), a simple hub page for plugins with no app (91), strategy and priorities (77), launch and results (78), the idea-to-results flow (79), and the install and README change (80).

## Product 1.1

state: shipped

Remove Charter's deprecated spec copies (81), two releases after the deprecation (74) shipped, so projects that still name the old routines have had time to move.

## Atelier 1.1

state: shipped

A bigger Atelier, after Compass. Build order: the `design` verb (82), mockups (83), flows, usability review and copy (84), CI for Ink (85), the drift and gallery reports (86), Foundry's `ink` review routine (87), Orchestra enforcing a persona's `owns` (89), then Atelier owning Ink's design layers (88), which waits for the CI, the review routine and the enforcement.

## Plugin pages 1.0

state: shipped

Fuller hub pages, after Product 1.0 and Atelier 1.1: Compass's specs, research and roadmap (92), and Atelier's designs and mockups to choose between (93). Charter's page shows what is being worked on now (127).

## Models 1.0

state: shipped

New Claude models without editing five plugins. Build order: one way of showing model names (94), one place that says which model each family means (95), a weekly look for new models (96), then the approve step (97).

## Foundry QA 1.0

state: shipped

`/foundry:run qa <ticket>`: an iOS app is built and run on a simulator of its own, and each acceptance criterion gets pass, fail or could not check. The runner and a Flutter check (116) go first, then verdicts and the sample app (117), the run (118), replay (119), the sweep (120), the build step (121), the page (122) and the first real run (123).

## Foundry QA 1.1

state: shipped

After 1.0: web pages with Playwright (124), an XCUITest export (125), and what the first run on a real app showed (137 to 142). QA stays off in other projects until those are done (the user, 2026-12-28).

## Foundry QA 1.2

state: shipped

A library for QA's tests: saved, listed and run again with no model (144, 145), a Tests page (146), a copy in the project (147) and a place in a build (148). The user chose "Foundry + project copy" (2026-12-30).

## Foundry QA 1.3

state: shipped

What the second run on a real app showed: two screens side by side on an open Duo (149), one screen counted many times (150) and broken labels not judged (151).

## Foundry Pentest 1.0

state: cancelled

Dropped by the owner on 2027-01-01: not wanted, and not to be proposed again. Nothing of it was shipped.

## Foundry Pentest 1.1

state: cancelled

Dropped by the owner on 2027-01-01: not wanted, and not to be proposed again. Nothing of it was shipped.

## Nested roles 1.0

state: open

The Conductor and a Lead per plugin are sessions; a Lead drafts with agents of its own (docs/nested-roles-design.md). Drafter sessions under each Lead were the first way and are still a setting (ticket 153). Build order: the Drafter gate (109), the Lead rules (110) and rounds (111), then the bench (112), then the hub tree (113) and the plugins' activity words (114). Ticket 115, a gate bug, is done. Until 109 to 111 ship, sessions work as they do today.

## Local checks 1.0

state: shipped

The repository's checks run on the user's Mac with `scripts/ci.py`, and the GitHub workflows are removed (126).

## Autonomous 1.0

state: open

Agents work to the end of a release and ask only when they must. This is Autonomous Mode: it is for one project, off until the user turns it on, and only the user can change it. The user ticks which of four things still stop and ask: spending over a limit, anything that can't be undone, anything that leaves the user's control, and merging and releasing. Choices with a clear best answer are taken and listed; a ticket that has to wait is set aside while the others go on. Orchestra builds it, with a small Ink part (design: `docs/design/autonomous-mode/`). Build order: the mode (128), the four stops (129), spending for a whole release (130), the record of choices (131), set aside and carry on (132), Stop everything (133), the Autonomous page (134), Stop everything from the phone (135), then a paid trial (136).

One limit comes from the app: it may refuse to start a session on a turn the user did not begin. A release can run on one Lead, which needs one start, but it cannot replace a full Lead by itself. Then it asks the user for that one click and carries on with what it can (132).

## Small fixes 1.0

state: shipped

Five small, separate fixes, the release of the first trial of Autonomous Mode (ticket 136).

## Small fixes 1.1

state: shipped

What the trial and its release turned up: agents learn how to avoid needless stops (168), two QA fixes (166, 167) and a time limit for the gate's checks (169).

## Small fixes 1.2

state: shipped

The gate asks when its check cannot finish (170).

## Small fixes 1.3

state: shipped

One question card can record several yeses (177).

## QA Tester 1.0

state: shipped

Foundry QA as a tester, with no ticket: you say "test my app", and Claude uses it in a simulator the way a person would and reports what is broken (docs/foundry-qa-tester-plan.md). The tester itself (171), then its trial on the sample app with planted bugs (172).

## QA Tester 1.1

state: open
later: yes

After 1.0, in this order: play money by exact name (178), what the first runs showed (179, 180), the first run on one of the user's apps (173), sizes and harder input (174), starting it from the Foundry app (175), keeping a found problem as a test (176).

## Small fixes 1.4

state: open

Two fixes: the atlas counts cancelled tickets and releases apart from done ones (181), and a safety check stops blocking harmless steps (182).
