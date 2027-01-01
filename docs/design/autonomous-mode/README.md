# Mockups for Autonomous Mode in Orchestra's app

Open `index.html`. All projects, tickets, sessions, amounts and dates in the pages are made up. The pages run no script.
The pages are a design only. A first Autonomous Mode has since been built: what it does is under "What runs without asking"; the notes further down date from before it.

## What runs without asking

This is what works now, in Orchestra 0.145.3. The mode has four stops: **spending over a limit**, **can't be undone**,
**leaves your control**, and **merging and releasing**. All four are ticked when you first turn the mode on, unless you
name fewer then.

Ticking a stop means those actions ask (anything you set to Block stays blocked). Spending asks once the release reaches
its limit, or when its cost cannot be read. Unticking a stop lets its actions run and be logged, though your Off, Block
and `deny` settings still apply. A merge still asks when its checks are not met or it needs a check only you can do.
Other gates act as you saved them.

The Outward gate counts a file edit in a working folder that Git lists for this project's repository, such as a linked
worktree, as this project and not as another repository.

### Agreed, not yet built (ticket 165)

Four routine steps are to run without asking, each only within its limit:

- **Removing files:** only files a tool can make again, such as caches and downloaded packages, plus the agents' own
  scratch folders.
- **Deleting branches:** only this project's own branches, and only when all their work is already in main.
- **Removing a temporary working folder:** only a job's own, and only when everything in it is saved in Git.
- **Publishing:** only the project's own atlas page and Library card that already exist, while they are private.

Anything unclear still asks.

### What still asks on a normal job today

With all four stops ticked, a normal job still asks before:

- removing caches and scratch folders
- deleting a merged branch, on the remote or by force
- forcing the removal of a temporary worktree
- merging
- publishing the atlas

## A: One page
For: the person who starts a release, leaves, and checks back to see what wants them.
Differs: a new **Autonomous** page with what waits for you, the choices agents made, and every project's switch and
stops; Stop everything on top.

## B: On the project
For: the person who works on one project at a time.
Differs: no new page. The mode is a card on the project's page, with tabs for Needs you, Choices and Stops; Home lists
what waits across projects.

**Chosen: A, One page** (the user, 2026-12-28). B is kept for the record.

**Recommended: A.** One place answers "what is running, and what wants me?" for every project, and Stop everything is
always there. B reads well with one autonomous project and gets worse with two.

## How it works

The mode is for one project and is never on by default. Only you turn it on, untick a stop or raise the limit. Turning
it on shows what will run without asking and what still asks. It runs to the end of the release you started (every
ready ticket), reports, and stops.

| Case | What a session does |
| --- | --- |
| **Spending over a limit** | Before a new stage, session or ticket, the release's cost so far is compared with the limit (whole dollars). At the limit nothing new starts, work already running finishes (so it can go a little over), and it asks. Only you raise the limit. A cost that cannot be read counts as at the limit. |
| **Can't be undone** | The call is stopped and the question waits for you. |
| **Leaves your control** | The call is stopped and waits. |
| **Merging and releasing** | The session gets its pull request ready, then waits. Tickets that depend on it wait; others carry on. |
| A stop you unticked | It runs and is logged. Unticked merging still follows the Merging gate's own rules. |
| A choice with a clear best answer | It takes the recommended option, carries on, and adds it to the list: what, the other options, why, ticket. |
| A choice with no clear best answer | It comes to you. That ticket is set aside; others carry on. |
| Reversing a choice | You send the words to the session. It is new work (a new pull request if merged), not an undo. |
| Usage limit | Your Plan limit gate decides. At Ask or Block, new stages stop and it waits. At Warn (the default) it goes on until the plan itself refuses. Either way it does not resume by itself: you say go. |
| An agent is stuck (check still failing, no fix rounds left, scope over) | The ticket is set aside under Waiting for you with the reason; other tickets carry on. |
| Release done | A report: tickets done and set aside, cost, choices not read. The mode stays on and idle until you start another release. |
| Stop everything | No agent in any autonomous project takes a new step. A command already running finishes. Work stays in its branches. Resume continues. |
| Turn the mode off | Your Gates decide again from the next action. Nothing new starts by itself. Saved gate values were never changed. |

## Stops and gates

The mode sits over your Gates for this project only and never changes the saved values. A ticked stop raises its gate to
at least Ask (a gate you set to Block stays Block). An unticked stop lowers Ask to Warn (Off and Block stay as saved).

| Stop | Gates it covers |
| --- | --- |
| Spending over a limit | Budget, with a new limit for the whole release |
| Can't be undone | Destructive, with its settings held at their strictest while ticked |
| Leaves your control | Outward: posting, messages, other repositories, and publishing to a public place or a store |
| Merging and releasing | Merging (MR), and the release part of Outward's publishing |

| Gates no stop covers | In this mode |
| --- | --- |
| Config, Scope, Concurrency, Automation, Heavy work, Escalation, Fix rounds, Plan limit | As saved. An Ask from one waits for you like a stop. |
| Questions | As saved. The "decide and list it" rule is new and separate; the gate only routes and logs. |

Whatever is ticked, Orchestra's protection of its own files and its record of your yeses stays.

## What Orchestra cannot do today

File paths are under `Plugins/orchestra/`.

- **No mode.** There is no autonomous setting; a project file that loosens a gate is ignored until you accept it
  (`config/settings.default.json`, `gates.accepted_project_overrides`).
- **No release-wide spending limit.** Budget is per run only, with no session or day budget
  (`scripts/orchestra_core/cost_gates.py`); flows have their own `flows.budget_usd`.
- **The four stops are not yet matched by the gates.** Each gate recognises particular actions, and widening them to
  match the four stops is work to be built (`scripts/orchestra_core/gates.py`).
- **Choices are not recorded.** Nothing records a decision an agent made (`scripts/orchestra_core/gates.py`), and
  nothing can check such a list is complete.
- **The page cannot record a yes.** A yes comes from your own message, your answer to a session's question, or your
  terminal (`gates.py`, `provenance.py`).
- **The mode needs protecting.** The build must keep it in your own data folder, under Orchestra's protections, with
  each change recorded.
- **No stop-everything.** A flow run can be stopped (`skills/conduct/references/flow.md`, `flow-stop`); nothing stops
  every session.
- **The app may refuse to start a session** on a turn you did not begin (`skills/conduct/references/conductor.md`,
  `nest.md`). Unattended running to the end of a release cannot be promised until that is solved.
- **Permission prompts are the app's.** The permission mode is chosen per session in the app; Orchestra sets one only
  for Drafters (`nest.drafter_permission_mode`: acceptEdits or default). A prompt can still wait for you.
- **The conductor runs one unit at a time and asks before merging and before the next one**, unless standing permissions
  are on (`conductor.md`, `conduct.merge_without_asking`, `conduct.start_next_without_asking`).
- **Nothing resumes work when a usage window resets** (`scripts/orchestra_core/plan_limit.py`).
- **The phone app is read only** (`app.phone_access`).

## What would have to be built

1. A per-project mode kept in your own data folder (never a project file), writable only by you, with its changes in
   the record of yeses.
2. The overlay on the gates.
3. Wider recognition of actions for each stop.
4. A release-wide cost total and limit.
5. A record of choices, a rule in the briefs to write them, and the page to read and reverse them.
6. A list of what waits across sessions, and the set-aside and carry-on behaviour in the conductor.
7. Stop everything, checked at every tool call of sessions in these projects.
8. The pages, and the mark on every project list. New Ink part: a project name with its mark (for tables and
   headers); pickers and charts take the words in the name.

## What the mockups cannot do

- Nothing is saved or stopped. Stop everything only changes the words on the page.
- "Turn on" in A shows a line; in B it does nothing.
- Choosing On for sample-cli shows a short note instead of the whole confirmation.
- The counts do not change when you read or reverse a choice, or untick a stop.
- "Phone view" is a switch, not a real phone.
- Nothing was opened in a browser at 1440, 1000, 703 or 390 wide, in light or dark.

## Open questions

The user decided 1 and 2. For the others, the answer proposed here is taken.

1. **Should Stop everything work from the phone?** Decided by the user: yes, as the phone page's only button. It stays
   off until a security review is done and the user says yes.
2. **A suggested amount for a release's limit?** Decided by the user: $50, shown in the confirmation before the yes.
3. **Is opening a pull request in your own repository "posting as you"?** No. Comments and issues elsewhere are. The
   build would need to tell the two apart.
4. **Is a release under "Leaves your control" or "Merging and releasing"?** A tag or repository release: Merging and
   releasing. A store or public registry: both, and either ticked stop asks.
5. **Stay on after the release?** Yes, idle. You start the next release.
6. **Should Heavy work, at its limit, wait in this mode instead of asking you?** No. It is not one of your stops, so
   your saved setting holds; change it on Gates if it interrupts too often.
7. **Which choices count as "clear best"?** Only where the agent would have marked one option recommended and the
   others have no lasting cost. Anything that changes people's saved data comes to you.
8. **Should unticked merging be stricter than the Merging gate's own rules?** No. Keep them; a stricter rule would be
   a change to the gate.
