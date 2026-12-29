# Mockups for Gates in Orchestra's app

Open `index.html`. All projects, sessions, commands and dates in the pages are made up. The pages run no script:
they show the behaviour with plain HTML and CSS.

## A: Switchboard
For: the person who wants to check all the gates and change a few, on any screen.
Differs: one grouped list with a four-way switch per row, counts on top, settings opening under the row, yeses and
decisions folded below.

## B: Board
For: the person who asks "what can stop me right now?".
Differs: four columns by effect (Blocks, Asks you, Only warns, Off); a card moves when its mode changes; settings open
in a side sheet; yeses and decisions are tabs.

**Chosen: A, Switchboard** (the user, 2026-12-28). Orchestra builds it; B is kept for the record.

**Recommended: A.** Rows stay put while you change them, the phone and desktop layouts are the same, and there is room
for what turning a gate off opens up.

## Where everything on today's page goes

From `Plugins/orchestra/app/src/views/Gates.tsx` and `config/settings.default.json`.

| Today | A | B |
| --- | --- | --- |
| Title, loading, "Could not read the settings" | Same place | Same place |
| Cards: gates on, stop and ask, waiting for your yes | Five counts: Block, Stop and ask, Only warn, Off, Waiting | Column headings with counts; waiting line on top |
| Project asks to loosen: Accept, Accept all, result, Undo, "Not accepted" | Card above the list | Box on the gate's own card; Accept all on top |
| "Save to" all projects or this project; file path, "wins over all projects" | Two-way switch above the list; path under "Show setting names and file" | Same |
| Read only on a phone | Note on top; switches locked, save bar, yeses and decisions hidden | Same |
| Gate name, what it decides, "built" badge | Name and plain line. The badge is dropped: all 13 are built. A gate not built would say so | Same |
| Plan limit "no fresh reading" | On its row | On its card |
| Mode: Off, Warn, Ask, Enforce | Switch on the row: Off, Warn, Ask, Block, and one line saying what that does | Switch on the card; the column says what it does |
| Setting name (`gates.x.y`) | Under "Show setting names and file" | Same |
| Where a value is set: default, all projects, this project, environment, waiting | Small text by the gate or setting | "Set for …" on a card; no mark means default. In the side sheets only "waiting" is drawn |
| "Remove the value", "override removed on save" | Beside where it is set (drawn on the gates; no setting in the made-up data has a value of its own) | On the card; in the sheets it would sit under each set value (not drawn) |
| "changed, not saved" | Badge on the row, count in the save bar | Badge on the card |
| Long help line under each setting | A short line; the full text goes behind "More" (not drawn) | Card line; full text behind "More" (not drawn) |
| Details (count, stays open between visits) | "N settings" under the row | "N settings" side sheet |
| Text lists, numbers, choices, switches | In the settings; lists stay comma-separated, Enter still commits | Same |
| Discard changes, Save N changes, busy, "Saved N changes…", "Not saved" | Sticky bar, there only when something changed | Same |
| Your yeses: list, state, Withdraw, how, session, uses, events, errors, empty | Folded section below | Tab |
| Recent decisions (last 50): time, gate, action, subject, reason, errors, empty | Folded section below | Tab |

`gates.accepted_project_overrides` is not on today's page and is not on either direction.

### Every gate and its settings

Each gate has its mode, then these. "Rare" ones sit one step further in, under "Rarely used".

| Gate (shown as) | Settings | Rare |
| --- | --- | --- |
| Destructive | allow_in_worktree, notify | patterns, script_patterns |
| Config | require_backup, notify | paths |
| Scope | max_extra_files, max_changed_lines, at_limit | |
| Outward | publish, post, message, other_repos, notify | allow_repos |
| MR (Merging) | who, require_ci_green, block_on_critical, require_review | device_checks_required, default_branches |
| Budget | cap_usd, at_cap, warn_at | |
| Plan-limit (Plan limit) | five_hour_warn, five_hour_stop, weekly_warn, weekly_stop, at_stop | stale_minutes |
| Escalation | allow_step_up, ask_above | max_step_ups |
| Fix-round (Fix rounds) | max_rounds, at_limit | |
| Resource (Heavy work) | at_cap, wait_seconds, cap.* (six, in their own fold) | min_free_ram_pct, max_load_x100, min_free_disk_gb, classes, machine_dir |
| Automation | windows, quiet_hours, weekdays_only | applies_to |
| Concurrency | max_sessions, max_writers_per_file, cleanup | active_minutes |
| Question (Questions) | route, notify | digest_minutes, interrupt_on |

## Ink parts

Existing: AppShell, SideNav, PageHeader, `Segmented` (every mode and short choice), Card, Badge, Banner, Button,
CollapsibleSection, Toggle, TextField, Select, ActionBar, Progress, EmptyState; Tabs for B.

Needed:
- `Segmented` with a tone per option (warn, accent, bad). Today it has one look. A small addition, both directions.
- B only: a side sheet. `Dialog` exists; a sheet would be a new variant of it.

## What the mockups cannot do

- Save does not keep values: it shows "Saved". Discard does reset.
- Typed text and number changes are not counted in "changed, not saved".
- A counts a change inside a closed fold or not, depending on the browser. B's bar gives no number.
- The "Unsaved changes" state's Discard goes back to "Mixed".
- "Unsaved changes" and "Empty" show only what differs from "Mixed".
- "All but one off" has every gate's line and settings, but in A its settings are drawn simply (no setting names or
  sources), and in B its side sheets are the ones from "Mixed".
- B's board draws each gate once per column and shows the one that matches its switch. The app would move one card.
  In the mockup a keyboard user sees no focus ring on B's switches.
- "Environment" as a source is not drawn (only the `enabled` switch can come from it today).

## Open questions, with the answer I would take

1. **Call `enforce` "Block"?** Yes. The stored value stays `enforce`.
2. **Save on each click instead of Save and Discard?** No. Keep Save: turning a gate off should take a second step.
3. **Rename MR, Resource and Question in the interface?** Yes: Merging, Heavy work, Questions. The setting names stay.
4. **Question's Ask and Block do the same as Warn.** Keep the four choices and say so on the row. Cutting choices is a
   change to the gate, not the page.
5. **Should "Waiting for your yes" also list open approvals?** No. They are different things; "Your yeses" keeps them.
6. **Remember which folds are open, as today?** Yes.
