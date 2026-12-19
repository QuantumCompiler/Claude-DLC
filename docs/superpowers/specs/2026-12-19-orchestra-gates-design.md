# Orchestra Gates: design

Status: draft for the user's approval, 2026-12-19. Orchestra 0.28.0 is the base.

A **gate** is a built-in policy that decides when work may proceed, when it must stop and ask, and who is told.
Thirteen gates ship in the first version. Each has global defaults and per-project overrides, edited in the Orchestra
app's Settings.

## Decisions the user made

| Question | Answer |
| --- | --- |
| Out-of-the-box strictness | Hard on risky, soft on cost. Destructive, Outward, Config and MR gates block and ask from day one. Budget, Plan-limit, Scope, Fix-round, Escalation, Concurrency and Automation only warn until a cap is set. |
| How an ask reaches the user | Through the conductor, one queue. A session with no conductor asks the user itself. |
| Project vs global | Project wins, per field. Order: built-in default < global < project < environment. |
| Resource over cap | Queue and wait up to 2 minutes, then ask (via the conductor). |
| Resource caps | Default from the hardware; each class editable globally or per project. |
| Budget, Escalation, Fix-round enforcement | Orchestra unit U4 (`orchestra/feature/run-budget`) owns it: `playbook.max_usd` (hard per-run dollar budget, outcome "budget"), `playbook.confirm_step_up`, per-run `max_fix_rounds`. Gates adds only the warning thresholds, conductor notices and gate settings on top of those limits, and builds no enforcement of its own. Cost gates are built after U4 merges. |
| Store | One shared resolver module, Flavor keeps its own files, gates stay in settings.json. |
| Budget cap default | Warn at 70% and 90%; at the cap pause and ask (raise, downgrade, finish the stage then stop, or stop). |

## What exists today (read from Plugins/orchestra)

- `scripts/orchestra_core/settings.py`: flat typed `{key: value}` store. Layers: `config/settings.default.json` <
  `<data>/settings.json` (global) < `<project>/.claude/orchestra.json` (project) < `ORCHESTRA` env. It already
  reports a source per key, saves to one scope atomically, and feeds the app's Settings page (`app/src/views/Settings.tsx`,
  grouped by key prefix).
- `hooks/hooks.json` + `scripts/hook.py`: PreToolUse (Agent, Read), PostToolUse (Agent, Read, Edit, Bash),
  PostToolUseFailure, SubagentStop, SessionStart. A hook can `deny` or `allow` with `permissionDecisionReason`.
- Engine: `playbook.py` / `runner.py` stage loop with `playbook.max_fix_rounds`, `playbook.counsel_*`; `flows.py`
  has `flows.budget_usd` and refuses a step once spent; `ledger.py` prices spend per session and agent.
- `scripts/statusline.py` writes `<data>/plan-limits.json` (`five_hour`, `seven_day`: `used_percentage`, `resets_at`,
  `captured_at`); `views.plan_limits` reads it.
- Conductor: `conduct.py` + `assets/conduct-brief.md`. Nested sessions never ask the user; they `SendMessage` the
  conductor. Standing permissions are `conduct.merge_without_asking` and `conduct.start_next_without_asking`; these
  become the Gates' MR and Automation settings (kept as aliases, so nothing breaks).

## One resolver, own files (decided with Flavor and the user)

The user chose "Shared resolver, own files". Flavor keeps its list files (`<data>/flavor/global.json`,
`projects/<project_key>.json`, `suggestions.json`) because preferences are list-shaped with pending suggestions and
do not fit flat key/value. Gates stay flat keys `gates.<gate>.<field>` in Orchestra's settings store. One small module,
`orchestra_core/layers.py`, holds the rules both use:

1. one **project key** (from `project_key.py`),
2. lookup order: built-in default, then global, then project, with the project overriding the global per field (per
   entry for Flavor, where `overrides: <id>` replaces a global entry),
3. per-source provenance (`default`, `global`, `project`).

`settings.py` and `flavor.py` both call it; Flavor's behavior and tests do not change. This switch is a separate small
PR (after PR 1, which merged as 0.33.0 with the layering still inside `settings.py`). Hostile project files may not
loosen gates (see below); Flavor's layering has no such rule and is unchanged.

Every gate has: `mode` (`off`, `warn`, `ask`, `enforce`) plus its own fields below. `warn` logs and tells the
conductor; `ask` stops and asks; `enforce` blocks with no ask (hard stop). Gates also take `notify`: `conductor`
(default), `session`, `digest`, `none`.

## How gates are enforced

Three mechanisms, each used where it works. A hook cannot push a message to another session, so notices are
model-mediated: honest limits are listed in each gate.

1. **Tool-call hooks** (`hook.py`, new `PreToolUse` matchers `Bash`, `Edit|Write|MultiEdit|NotebookEdit`, `mcp__.*`,
   plus the existing `Agent`). A hook returns `allow`, `deny` (with a reason that tells the model what to do) or
   `ask` (Claude Code's own permission prompt, used only when the session has no conductor). Local arithmetic, no
   model calls, errors fail open and are logged to `hook-errors.log`, as now.
2. **Stage-boundary checks** in the engine (`playbook.py`, `runner.py`, `flows.py`): before each stage, agent or
   check step the engine calls `gates.evaluate(...)`. This is where stopping cleanly (finish stage then stop, downgrade
   the next stage's model, stop a run) works, because the engine owns the loop.
3. **The conductor's relay.** A gate decision that needs a human is appended to `<data>/gates/queue.jsonl` and
   named in the deny reason. The conductor brief gains the rule: *a nested session that meets a gate sends the
   conductor the gate, the facts, its options and its recommendation; the conductor merges asks into one question to
   the user and sends the answer back with the user's words quoted.* The conductor's own hooks (`PostToolUse`,
   `UserPromptSubmit`) inject unread queue entries and budget/plan-limit warnings as `additionalContext`, so
   notices do not depend on the model remembering.

Common code: new `orchestra_core/gates.py` with `evaluate(gate, event, ctx) -> Decision(action, reason, notify,
options)`, one function per gate, a per-run/session/day state file `<data>/gates/state.json` (spend counters from the
ledger, rounds, sessions open), and a decision log `<data>/gates/log.jsonl` (shown in the app's Activity and by
`/orchestra:info why`). A user's answer to an ask can be remembered as `once`, `this run`, `this project` (written
to the project file) so the same question is not asked twice.

## The gates

Fields are `gates.<gate>.<field>`. Defaults are the first-run behavior.

| Gate | Decides | Mechanism | Fields (default) |
| --- | --- | --- | --- |
| **Question** | Where a session's questions go | Brief rule + hook reason; no new blocking | `route` = `conductor` / `session` / `digest` (conductor), `digest_minutes` (10), `interrupt_on` = hard stops (on) |
| **Budget** | Spend per run, session or day | Stage boundary (engine) + PreToolUse `Agent` hook; warnings via conductor | `scope` run/session/day (run), `cap_usd` (0 = no cap; flows keep `flows.budget_usd`), `warn_at` ([70, 90]), `at_cap` = `ask` / `downgrade` / `finish_stage` / `stop` (`ask`), `mode` warn |
| **Plan-limit** | 5-hour and weekly percent from `plan-limits.json` | Hook (`Agent`) and stage boundary read the file; stale if `captured_at` is older than 15 min, then the gate is silent and says so | `five_hour_warn` (80), `five_hour_stop` (95), `weekly_warn` (80), `weekly_stop` (95), `at_stop` = same actions as Budget (`ask`), `mode` warn |
| **MR** | Who may merge, and what must be true first | PreToolUse `Bash` on `gh pr merge`, `glab mr merge`, `git push` to the default branch; checks `gh pr checks`, Foundry report | `who` = `user` / `session_after_checks` / `conductor` (maps from `conduct.merge_without_asking`), `require_ci_green` (on), `block_on_critical` (on), `device_checks_required` (off; list of check names), `mode` ask |
| **Outward** | Anything that leaves the machine | PreToolUse on `mcp__*` publish/post/send names, `Bash` (`gh issue/pr comment`, `curl -X POST`, `git push` to another remote), other-repo paths | `publish`, `post`, `message`, `other_repos` each `allow`/`ask`/`deny` (`ask`); `allow_repos` (this repo), `mode` ask |
| **Destructive** | Resets, deletes, force pushes, migrations | PreToolUse `Bash` pattern match (`git reset --hard`, `push --force`, `rm -r`, `DROP`, migration commands) | `patterns` (built-in list, extendable), `allow_in_worktree` (on, for branches this run created), `mode` ask |
| **Automation** | When an automated agent may run | SessionStart + PreToolUse `Agent`, scheduled runs read it | `windows` (e.g. `Mon-Fri 08:00-22:00`, empty = always), `quiet_hours` (empty), `weekdays_only` (off), `mode` warn |
| **Concurrency** | Sessions at once, and cleanup | Hook on conductor `start_session` use, `SessionStart` count from the sessions list | `max_sessions` (0 = no cap), `max_writers_per_files` (1), `cleanup` = `report` / `ask_to_archive` (`report`), `mode` warn |
| **Config** | CLAUDE.md, settings, memory edits | PreToolUse on Edit/Write/Bash targeting those paths | `paths` (CLAUDE.md, `~/.claude/settings*.json`, `~/.claude/projects/*/memory/**`), `require_backup` (on: the deny reason tells the model to copy first, and the gate checks the backup exists before allowing), `mode` ask |
| **Escalation** | When a stage may use a stronger model or higher effort | Stage boundary (engine) | `allow_step_up` (on), `max_step_ups` (1), `strong_models` allowed list, `effort_cap` (`high`), `ask_above` (any use of `fable`/`opus` beyond the routine), `mode` warn |
| **Fix-round** | How many fix rounds | Stage boundary; reuses `playbook.max_fix_rounds` | `max_rounds` (2), `at_limit` = `step_up` / `ask` / `stop` (`step_up`), `mode` warn |
| **Resource** | How much heavy work the machine takes at once, across every session | Hook on `Bash` for heavy commands + SessionStart/PostToolUse release; machine-wide slots | See the Resource gate section; `mode` ask |
| **Scope** | Growth past declared files or a size limit | PostToolUse Edit/Write compares touched files to the declared `--files`; checks diff size at stage boundary | `max_extra_files` (3), `max_changed_lines` (0 = no limit), `at_limit` = `ask`/`stop` (`ask`), `mode` warn |

Notes on limits that are real:
- **Budget** can stop the next step, not a step already running (same as `flows.budget_usd` today). `downgrade`
  swaps the next stage's model to the next cheaper tier in `config/rates.json`; it only applies to engine stages,
  not to the session's own model.
- **Plan-limit** is only as fresh as the last status-line refresh; it needs the status line configured.
- **Question** cannot force a model to route a question; it adds the rule to briefs and denies nothing. The digest
  route only batches asks that arrive through the relay.
- **MR / Outward** match command text and tool names; a command hidden in a script can pass. They are a guard
  against accidents, not a sandbox.
- A project file in a hostile checkout must not be able to loosen gates: the first time a project file loosens a
  gate (lower mode, wider allow list) it is ignored and the app shows "project override waiting for your yes" until
  accepted in Settings. (Same shape as the pack permission hostile-checkout test in `tests/test_servers.py`.)

## The Resource gate (added at the user's request, urgent)

Why: parallel agents have started about 20 iOS builds at once and made the machine unusable. Every gate above counts
work per run or per session; this one counts per **machine**.

- **Detect hardware** once per boot into `<machine dir>/hardware.json`: cores (`sysctl hw.ncpu`), RAM
  (`hw.memsize`), free disk on the data and project volumes, GPU (`system_profiler`, cached; absent is fine).
- **Machine-wide slots.** The machine dir is `~/.claude/orchestra-machine/` (not the plugin data folder, which is per
  plugin install), holding one lease file per running heavy job under `slots/<class>/`, created with an atomic
  `O_EXCL` write and a lease time (default 30 min, refreshed by the hook on later calls). A lease whose session or
  owner process is gone expires. Twenty agents in twenty sessions therefore share one limit; subagents and parallel
  sessions are all covered because the hook runs in each of them.
- **Heavy-job classes** (matched on Bash command text like the Destructive gate): `xcodebuild`, `simulator`
  (`xcrun simctl`, `open -a Simulator`), `docker`, `node` (`npm|pnpm|yarn` install/build/test), `tests`
  (`pytest`, `swift test`, `cargo test`, `go test`, `ctest`, `gradle`), `compile` (`make`, `ninja`, `cmake --build`).
  The list and each class's patterns are editable.
- **Caps default from the hardware** (the user's choice), each editable globally or per project:
  `xcodebuild` and `simulator` = RAM/16 GB, at least 1, at most 2; `docker` = 2; `node`, `tests`, `compile` = cores/4,
  at least 1. `gates.resource.cap.<class>` = 0 means "use the hardware default"; a number means exactly that.
- **Live load checks** before a heavy command: memory pressure (`memory_pressure` / `vm_stat`, refuse when free+inactive
  falls under `min_free_ram_pct`, default 15), 1-minute load average over `max_load_per_core` (default 1.5), free disk
  under `min_free_disk_gb` (default 15 for xcodebuild/simulator/docker). A failed check counts as over cap.
- **When over a cap** (the user's choice: queue, wait, then ask): the hook waits for a slot, polling, up to
  `wait_seconds` (default 120; the hook's own timeout is raised to match). If a slot opens the command runs. If not, the
  hook denies with "queued behind N jobs; wait a minute and retry, or ask the conductor to approve running anyway",
  and nested sessions relay that ask like any gate. `at_cap` can be set to `refuse` (deny at once) or `wait` (never ask).
- **Releasing** happens in PostToolUse and PostToolUseFailure for Bash and in SubagentStop and Stop; a lease also frees
  itself at its end time, so a killed session cannot hold a slot forever.
- **Fields:** `gates.resource.mode` (default `ask`), `.wait_seconds`, `.at_cap`, `.cap.<class>`, `.min_free_ram_pct`,
  `.max_load_per_core`, `.min_free_disk_gb`, `.classes` (list), `.machine_dir`.
- **Honest limits:** only commands that go through Claude Code's Bash tool are seen. A build started inside a script,
  an editor or another app is not counted. A hook cannot slow a command already running; it only decides before the
  next one starts. The slot is held from the start of the hook until the Bash call ends, so a command that spawns
  background work and returns frees its slot early. macOS only for detection in v1 (Linux falls back to `/proc` and
  `nproc`; other systems turn the load checks off and say so).

## Settings UI

A new **Gates** page in the Orchestra app (route beside Settings; Settings keeps its list and links to it), built
with `@ink/react` only: one `Card` per gate with a `Toggle`/`Select` for mode, its fields, a `Badge` for where each
value comes from (default / global / project), a scope switch (Global | This project) on the page header, a
"Reset to default" per field, and a dry-run line ("with this, a $4.20 run would warn at $2.94 and ask at $4.20").
Gate decisions appear in Activity. Checked at desktop, iPhone Duo both orientations, iPhone, light and dark, per
the Ink house style; no new design tokens.

## Delivery: Foundry implementations, one group per PR

Each PR is its own branch from fresh `origin/main` (`orchestra/feature/gates-<group>`), bumps Orchestra's version
and CHANGELOG, includes tests (`python3 -m unittest discover -s tests`), a Foundry review with no Critical finding,
and is merged by this session. After each merge the conductor is messaged with the PR number and what was not verified.

| PR | Version | Contents |
| --- | --- | --- |
| 1. Core + safety | 0.33.0 (merged, #141) | `gates.py`, store keys, state/log/queue, conductor brief rule, hostile-checkout rule: **Question, Destructive, Config, Outward** |
| 2. Shared resolver | next free | `layers.py`; `settings.py` and `flavor.py` switch to it with no change in behavior; Flavor's tests stay green |
| 3. Resource | next free | **Resource** gate, machine-wide slots, hardware detection, load checks |
| 4. Gates page | next free | Gates page in the app (every gate, dry-run line, provenance badges) |
| 5. Cost | after U4 merges | **Budget, Escalation, Fix-round** as warnings, notices and settings over U4's limits; **Plan-limit** in full |
| 6. Flow | next free | **MR, Scope, Automation, Concurrency** |

Versions are taken at merge time (the next free one on main), never fixed in advance.

## Out of scope for v1

User-written gate scripts; gates for other plugins' internals (Foundry and Charter inherit them through the shared
hooks only); a model-based classifier for "is this outward"; changing the user's Claude Code permission rules.

## Open items

- Flavor's reply on the shared store (above).
- `UserPromptSubmit` and `ask` hook behavior inside nested sessions will be verified live in PR 1 and any difference
  recorded in `NOTES.md`.
