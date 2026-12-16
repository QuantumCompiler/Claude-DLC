# Changelog

## 0.9.0

- Routines and build skills are found from inside a git submodule: a build with `--root MCP/<name>` also reads the superproject's `.claude/orchestra/` (and its superproject's, for nested submodules). The submodule's own files win, then the superproject's, then yours. Their source reads `superproject`.
- A conduct routine can list its units in `[[units]]` (`name`, `folder`, `title`, `build_routine`) and its standing sessions in `[[standing]]` (`name`, `covers`). Each unit builds with its own routine, else the top-level `build_routine`. The conductor's rules carry one line for each, `routines show` prints them, and `routines check` checks each unit's build routine.
- New `orchestra.py conduct units --routine <name>` prints the units, the build routine each gets, and the standing sessions. `conduct` alone is unchanged.
- New conduct key `verify_no_checks = "pass"`: a `verify` command that fails with `no checks reported` counts as passed, for branches with no CI.

## 0.8.1

- Save and Discard changes stay in view at the bottom of Settings, in Ink 0.2.0's new `ActionBar`. The save status moves into the bar.
- A long file path under a field wraps, so Settings no longer overflows sideways on a phone.

## 0.8.0

- The app moves to React on Ink 0.1.0: the page is built from `app/` into `app/dist/` and drawn with Ink's components and tokens. Same views at the same routes, same `/api/*` data, same settings editing.
- Stricter security policy: the page's scripts load from the server's own files (`script-src 'self'`), with no inline script. The server sends them from `app/dist/assets/` without a token; they hold no data.
- Home's latest-session note and each Costs session show the folder name in Mono, as Runs and Activity do.

## 0.7.2

- The Orchestra and counsel-review buttons above the prompt share one row: counsel-review offers its button as a component (`counsel-review`/`openButton`), Orchestra places it beside its own and leaves counsel-review's own row out. Either plugin alone draws its own button.

## 0.7.1

- The **◆ Orchestra** button above the prompt replaces the chip beside it. A press, `/orchestra:open` and `/orchestra:settings` open the app in the desktop app's browser pane with no model call: Orchestra calls the pane's own tools, reuses a tab already on the app and puts the pane on screen. Where there is no browser pane, the skill opens it as before.

## 0.7.0

- Routines: `/orchestra:build --routine <name> --job <file> --files a,b` builds by a build routine (`.claude/orchestra/routines/*.toml` in the project, or `routines/` in the data folder): its build skills, check, fix rounds, check timeout, review gate and notes. The job file is read as it is, its `## ` headings kept, with `job_drop_sections` left out. A rules file still works, alone or on top of a routine.
- Build skills (`.claude/orchestra/skills/*.md`): one concern each, whose `## Rules`, `## Files`, `## Inventory` and `## Review` join the build. Their `when` globs decide, without a model, which builds they join. The start output and the report name the routine and the skills used and left out.
- `/orchestra:routines` lists, shows (`show <name> [--files a,b]`) and checks (`check`) routines and build skills.
- Conduct routines (`kind = "conduct"`): `/orchestra:conduct --routine <name>` takes the conductor's settings from the routine, tells each unit's session which skill to run and which build routine to use, checks claims in one `orchestra.py verify` call, and asks once when the session is not on the routine's `conductor_model`.
- `/orchestra:tune` lists each routine's builds: runs, passes, fix rounds and cost.

## 0.6.0

- Build, one turn: `/orchestra:build` now runs the whole playbook in Orchestra's own background runner. Each agent stage is a headless `claude -p` session defined from `agents/*.md` (it starts at a few thousand tokens, with no MCP servers), and the check runs in the runner. The calling session runs `build-wait` until the report, instead of relaying about three turns per stage at its full context. `playbook.one_turn` (on) switches it; off, or without `claude` on PATH, the relay works as before.
- Build, review gate: a rules file's `## Review gate` (`counsel-review <routine>`), or `--counsel <routine>`, makes counsel-review the review stage. It runs headless through `counsel.py gate`, given the inventory and brief as context. Findings at `playbook.counsel_fix_levels` (critical) go back to a fix round that reuses the brief, and the next review runs only the skills that blocked, with `--from --carry`. The report gets a Review gate section, and the review's cost counts in the run's cost. Without counsel-review, Orchestra's own reviewer runs and the report says so.
- Build: a run whose agent, gate or runner failed is reported as `RESULT: fail`, even when its last check passed.

## 0.5.1

- Build: a background stage agent whose report the host takes through a hand-back tool call (the Claude desktop app's `SubagentHandback`) no longer reads as an empty result; Orchestra finds the report in the agent's transcript.
- Build: `playbook-next --stopped` gives a stage back when its background agent was stopped or killed, so the run no longer waits forever for a stop that never comes.

## 0.5.0

- `/orchestra:info` prints the app's address for this computer and for your phone. The app now stops after ten minutes without a page, not two.
- The app on your phone: `app.phone_access` (off by default) serves it, read only and behind a 6-digit code, on your local network at `app.phone_port`.

## 0.4.0

- Conductor: every question to the user now comes from the conductor, through the question tool; nested sessions send theirs to it.
- Two standing permissions, both off by default: `conduct.merge_without_asking` and `conduct.start_next_without_asking`.
- New app, `/orchestra:open` or the **◆ Orchestra** chip: Home, Runs, Costs, Measurements, Activity and Settings. The settings page is now one of its pages.

## 0.3.0

- New `/orchestra:conduct` skill: a session acts as conductor, starting one nested session per unit of work, relaying between it and you, and checking its report against git and `gh`. Each nested session gets the rules in a brief (`assets/conduct-brief.md`).
- New settings: `conduct.unit`, `conduct.title_pattern`, `conduct.keep_finished`, `conduct.conductor_does_no_work`, in a **Conductor** group on the settings page.

## 0.2.1

- `/orchestra:build` works when the host runs stage agents in the background.

## 0.2.0

- New `/orchestra:build`: the staged playbook for one change in place in a git repository.
