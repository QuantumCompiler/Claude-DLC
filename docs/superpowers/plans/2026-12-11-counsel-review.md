# counsel-review Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the counsel-review plugin: hunter + reviewer agents over ten review skills, a stdlib Python helper for collection, checking and output, and a mod for the command, status line and pane.

**Architecture:** Skills and agents run the pipeline inside Claude Code; every precise step (collecting the change, validating line anchors, de-duplicating, rendering, posting) is a subcommand of `scripts/counsel.py`, which prints JSON. The mod is a thin TypeScript layer that parses `/counsel-review` arguments, asks for missing ones, submits the resolved request as a prompt, and polls `counsel.py state` for the status line and pane.

**Tech Stack:** Python 3.11+ standard library (`tomllib`, `json`, `subprocess`, `unittest`); `git`, `gh`, `glab` CLIs; Claude Code mod API (build 2.1.345 types) in TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-11-counsel-review-design.md`

## Global Constraints

- Plugin root: `Plugins/counsel-review/`; plugin name `counsel-review`; marketplace `counsel-review-local`.
- Python: standard library only; every helper subcommand prints one JSON object to stdout and exits non-zero with `{"error": "..."}` on failure.
- Levels: exactly `critical`, `medium`, `low` (display `Critical`, `Medium`, `Low`, icons 🔴 🟠 🟡).
- Data folder: `$CLAUDE_PLUGIN_DATA`, else `~/.claude/plugins/data/counsel-review-counsel-review-local/`.
- Default inputs: mode `self`, routine `default`, output `session`.
- `md` reports go to `<repo>/.counsel-review/reports/<branch>-<YYYYMMDD-HHMM>.md`; `.counsel-review/` appended once to `.git/info/exclude`.
- `pr` output never posts without `--yes`, which the skill passes only after the user agrees in chat.
- `peer` mode never changes the user's checkout: it uses `git worktree add --detach` under `<data>/worktrees/<run-id>` and removes it at `cleanup`.
- Status line copy: `counsel-review : Mode - <Mode>, Routine - <Routine>, Output - <Output>` with ` · hunting`, ` · reviewing <d>/<t>`, ` · <n> Critical, <n> Medium, <n> Low` suffixes.

## Review Focus

- **No base branch found** (detached HEAD, repo without `main`/`master`, shallow clone): `start` must fail with a sentence naming `--base`, not a traceback. → Task 2 test `test_no_base_found_names_flag`.
- **Empty change** (branch equal to base, nothing uncommitted): the run ends early with "nothing to review", no agents started. → Task 2 test `test_empty_change`.
- **Findings on lines that moved or don't exist** (model miscounted): rejected with the reason, never rendered. → Task 5 test `test_rejects_line_past_eof`.
- **Binary, deleted and renamed files** in the diff: deleted files are listed but not anchorable; binary files skipped; renames keep the new path. → Task 2 test `test_binary_deleted_renamed`.
- **Malformed reviewer output** (not JSON, missing fields, unknown level): that file's findings rejected with reasons, the rest of the run continues. → Task 5 test `test_malformed_file_isolated`.

---

### Task 1: Scaffold, data folder, settings, routines, skill catalog

**Files:**
- Create: `Plugins/counsel-review/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.gitignore`
- Create: `scripts/counsel.py`, `scripts/counsel_core/__init__.py`, `paths.py`, `settings.py`, `routines.py`, `catalog.py`
- Create: `routines/default.toml`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `paths.data_dir() -> Path` (creates it); `settings.load() -> dict` with keys `mode, routine, output, gitlab_hosts: list[str], hunter_model, reviewer_model`; `routines.load(name) -> dict` keys `name, skills: list[str]|"all", hunter: bool, min_level, notes`; `routines.names() -> list[str]` (built-in first, then local by mtime desc); `catalog.skills() -> dict[name, {"name","path","applies","enabled","local"}]` reading frontmatter `name`, `applies`, `enabled` from `review-skills/*.md` then `<data>/skills/*.md` (local overrides built-in); `catalog.pool(routine) -> list[skill dict]`.
- CLI: `counsel.py routines list|show <name>`, `counsel.py skills list`.

- [ ] **Step 1: Write failing tests** — `test_defaults` (`settings.load()` with empty data dir gives `mode=="self"`, `routine=="default"`, `output=="session"`); `test_local_settings_override` (a `settings.toml` with `output = "md"` wins); `test_default_routine` (`load("default")` → `skills=="all"`, `hunter is True`, `min_level=="low"`); `test_local_routine_and_names` (write `pre-release.toml` → appears in `names()` after `default`); `test_unknown_routine_errors` (raises `ValueError` naming the routine); `test_local_skill_overrides_builtin` (a local `bugs.md` replaces the built-in path, `local is True`); `test_pool_filters_disabled` (`enabled: false` skill excluded from the `all` pool). Tests set `CLAUDE_PLUGIN_DATA` to a temp dir.
- [ ] **Step 2: Run** `cd Plugins/counsel-review && python3 -m unittest tests.test_config -v` → FAIL (imports missing).
- [ ] **Step 3: Implement** the modules; frontmatter parsed as `key: value` lines between `---` fences (no YAML library). `plugin.json`: name, version `0.1.0`, description, author, license MIT, `userConfig` none. `marketplace.json` mirrors Orchestra's with `"source": "./"`.
- [ ] **Step 4: Run** the tests → PASS.
- [ ] **Step 5: Commit** `feat(counsel-review): scaffold, settings, routines, skill catalog`.

### Task 2: Collecting a change in `self` mode

**Files:**
- Create: `scripts/counsel_core/gitx.py`, `scripts/counsel_core/change.py`
- Test: `tests/test_change.py`, `tests/support.py` (builds throwaway repos)

**Interfaces:**
- Produces: `gitx.run(args, cwd) -> str` (raises `GitError` with stderr); `gitx.base_ref(cwd, override=None) -> str` (override, else upstream's default branch `origin/HEAD`, else `main`, else `master`; raises `GitError("no base branch found; pass --base <ref>")`); `change.collect_self(repo, base=None) -> dict` shaped as below; `change.parse_diff(text) -> list[file dict]`.

```
change = {mode, forge, repo_root, review_root, base, base_sha, head, head_sha,
          uncommitted: bool,
          files: [{path, old_path, status: added|modified|deleted|renamed|binary,
                   ranges: [[start, end], ...]}],   # new-side changed lines
          stats: {files, added, removed}, pr: None}
```

- [ ] **Step 1: Write failing tests** — `test_branch_vs_main` (repo with `main`, branch adds lines 3–4 to `a.py` → `ranges == [[3, 4]]`, `uncommitted is False`); `test_uncommitted_included` (edit after commit → `uncommitted is True`, range present); `test_no_base_found_names_flag` (repo whose only branch is `feature` → error text contains `--base`); `test_empty_change` (`files == []`); `test_binary_deleted_renamed` (binary file → `status=="binary"`, no ranges; deleted → `status=="deleted"`; `git mv` + edit → `status=="renamed"`, `path` new, `old_path` old).
- [ ] **Step 2: Run** `python3 -m unittest tests.test_change -v` → FAIL.
- [ ] **Step 3: Implement.** Diff is `git diff --find-renames --unified=0 <merge-base>` against the working tree (covers commits and uncommitted at once); `uncommitted` from `git status --porcelain`; ranges from `@@ -a,b +c,d @@` headers (`d == 0` adds no range).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(counsel-review): collect a branch's change`.

### Task 3: Forges and `peer` mode

**Files:**
- Create: `scripts/counsel_core/forge.py`
- Modify: `scripts/counsel_core/change.py` (add `collect_peer`)
- Test: `tests/test_forge.py`, `tests/fixtures/gh_pr.json`, `tests/fixtures/glab_mr.json`

**Interfaces:**
- Produces: `forge.detect(remote_url, gitlab_hosts) -> "github"|"gitlab"|None`; `forge.parse_target(target) -> {"number": int, "host": str|None}` (accepts `482`, `#482`, `!97`, GitHub `/pull/N` and GitLab `/-/merge_requests/N` URLs); `forge.fetch_pr(kind, number, cwd, runner=subprocess.run) -> {number, url, title, body, author, head_sha, base, head_ref, comments: [{path, line, body}]}`; `change.collect_peer(repo, target, run_dir) -> change` (worktree at `<data>/worktrees/<run-id>`, `review_root` set to it, `pr` filled); `change.cleanup(change)` removes the worktree.

- [ ] **Step 1: Write failing tests** — `test_detect` (`git@github.com:a/b.git` → github; `https://gitlab.example.com/a/b.git` with that host listed → gitlab; unlisted host → None); `test_parse_target` (all five forms); `test_fetch_pr_github` and `test_fetch_pr_gitlab` (fake `runner` returns the fixture JSON; assert normalised fields); `test_peer_uses_worktree` (local repo with branch `pr-head`, fake fetch returning `head_ref="pr-head"` → `review_root` is under the data dir, user's `HEAD` unchanged, `cleanup` removes it).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** GitHub: `gh pr view N --json number,url,title,body,author,headRefOid,baseRefName,headRefName` plus `gh api repos/{owner}/{repo}/pulls/N/comments`; fetch with `git fetch origin pull/N/head`. GitLab: `glab mr view N -F json` plus `glab api projects/:id/merge_requests/N/discussions`; fetch `merge-requests/N/head`. The worktree is `git worktree add --detach <path> <head_sha>`; the diff is computed there against `merge-base(base, head_sha)`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(counsel-review): GitHub and GitLab peer reviews`.

### Task 4: Runs, state and the `start` / `phase` / `state` commands

**Files:**
- Create: `scripts/counsel_core/runs.py`
- Modify: `scripts/counsel.py`
- Test: `tests/test_runs.py`

**Interfaces:**
- Produces: `runs.start(repo, mode, target, routine, output, base) -> {"run_id","run_dir","change","routine","pool","inputs"}` (writes `change.json`, `state.json`); `runs.set_phase(run_id, phase, total=None, done=None)` where phase ∈ `collecting|hunting|reviewing|checking|done|failed`; `runs.state_for(cwd) -> {"repo": bool, "inputs": {mode,routine,output,target,forge}, "active": bool, "phase", "reviewers": {"done","total"}, "counts": {...}|None}` — the newest run for this repo if it is active or finished under 15 minutes ago, else the defaults with `active: False`.
- CLI: `counsel.py start --mode --routine --output [--target] [--base]`, `counsel.py phase --run ID --phase P [--total N] [--done N]`, `counsel.py state [--cwd DIR]`, `counsel.py cleanup --run ID`.

- [ ] **Step 1: Write failing tests** — `test_start_writes_state` (phase `collecting`→ caller sets `hunting`; `state.json` inputs match); `test_start_empty_change_ends` (`phase=="done"`, result has `"empty": true`); `test_state_idle_defaults` (no runs → `active False`, inputs are the settings defaults); `test_state_reports_counts_after_done`; `test_state_outside_repo` (`repo False`).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** Run id `YYYYMMDD-HHMMSS-<4 hex>`; runs under `<data>/runs/`. **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(counsel-review): run state and start/phase/state commands`.

### Task 5: Checking findings

**Files:**
- Create: `scripts/counsel_core/findings.py`
- Modify: `scripts/counsel.py` (`check`)
- Test: `tests/test_findings.py`

**Interfaces:**
- Consumes: `<run_dir>/findings/<skill>.json` — `{"skill": str, "findings": [{level, title, file, start_line, end_line, blurb, beyond_diff?, fix?, fix_lang?, confidence}]}`.
- Produces: `findings.check(run_dir, min_level) -> {"findings": [...], "rejected": [{skill, title, reason}], "counts": {critical, medium, low}}`, written to `<run_dir>/findings.json`. Each kept finding gains `id`, `skills: [..]`, `in_diff: bool`, `snippet: {"start", "lines": [str], "flagged": [int]}` (up to 3 context lines either side, read from `review_root`). Sorted critical→low, then file, then line.

- [ ] **Step 1: Write failing tests** — `test_valid_finding_gets_snippet` (snippet lines equal the file's real lines; flagged are the finding's lines); `test_rejects_line_past_eof` (reason mentions the file's length); `test_rejects_unknown_level`; `test_malformed_file_isolated` (one file of invalid JSON → its skill in `rejected`, other skill's findings kept); `test_in_diff` (inside a changed range → True, outside → False); `test_min_level_drops_low`; `test_dedupe_merges` (same file, overlapping lines, titles with ≥ 0.5 word overlap → one finding, `skills` both, higher level kept).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(counsel-review): validate, anchor and de-duplicate findings`.

### Task 6: The markdown report

**Files:**
- Create: `scripts/counsel_core/report.py`
- Modify: `scripts/counsel.py` (`render`)
- Test: `tests/test_report.py`

**Interfaces:**
- Consumes: `findings.json`, `change.json`, `<run_dir>/plan.json` (`{"run": [{skill, files, why}], "skipped": [{skill, why}]}`).
- Produces: `report.render(run_dir) -> str`; `report.write_md(run_dir) -> Path` (also adds the exclude line once). CLI `counsel.py render --run ID [--output session|md]` → `{"markdown": ...}` or `{"path": ...}`.

- [ ] **Step 1: Write failing tests** — `test_header_and_counts` (first line `# counsel-review · <head> → <base>`; table row `| 1 | 0 | 0 |`); `test_finding_block` (`### 🔴 Critical · <title>`, `**src/x.py:3-4** · found by security · confidence: high`, `▶` on lines 3 and 4 only); `test_optional_sections_omitted` (no `**Beyond the diff:**` when empty); `test_skills_not_run_footer`; `test_no_findings_says_so`; `test_md_written_and_excluded_once` (two writes → one `.counsel-review/` line in `.git/info/exclude`).
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5: Commit** `feat(counsel-review): render the review report`.

### Task 7: PR / MR comments

**Files:**
- Create: `scripts/counsel_core/comments.py`
- Modify: `scripts/counsel.py` (`comments`, `post`)
- Test: `tests/test_comments.py`

**Interfaces:**
- Produces: `comments.build(run_dir) -> {"forge", "number", "inline": [{path, start_line, line, body}], "summary": str}` (in-diff findings inline; the rest and the counts in `summary`); `comments.post(run_dir, yes: bool, runner=subprocess.run) -> {"posted": int, "url"}` — raises `ValueError("not confirmed")` without `yes`. `self` mode finds the branch's open PR/MR (`gh pr view --json number`, `glab mr view -F json`) and errors "no open PR/MR for <branch>" when none.
- [ ] **Step 1: Write failing tests** — `test_inline_vs_summary`; `test_body_has_level_and_blurb` (body starts `**🔴 Critical · <title>**`); `test_post_requires_yes`; `test_post_github_calls` (fake runner records one `gh api .../pulls/N/reviews` call with `comments` array); `test_post_gitlab_calls` (one discussion per inline finding with `position[new_line]`, one note for the summary); `test_self_without_pr_errors`.
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5: Commit** `feat(counsel-review): post findings to GitHub and GitLab`.

### Task 8: The ten review skills and the default routine

**Files:**
- Create: `review-skills/{bugs,security,missing-tests,breaking-changes,error-handling,concurrency,performance,data-and-migrations,dependencies,project-rules}.md`
- Modify: `routines/default.toml`
- Test: `tests/test_catalog_content.py`

Each file: frontmatter `name`, `applies` (one line for the hunter), `enabled: true`; then `## Investigate` (what to look at beyond the diff), `## Levels` (what Critical/Medium/Low mean for this concern), `## Not a finding` (noise to avoid), `## Example` (one finding in the JSON shape of Task 5).

- [ ] **Step 1: Write failing test** — `test_every_builtin_well_formed` (ten files; each has the frontmatter keys and the four sections; its example parses as a finding with a valid level).
- [ ] **Step 2–4:** Run → FAIL, write the files, run → PASS.
- [ ] **Step 5: Commit** `feat(counsel-review): the ten built-in review skills`.

### Task 9: Agents and the plugin's skills

**Files:**
- Create: `agents/counsel-hunter.md` (model `sonnet`, tools Read, Grep, Glob, Bash(git:*), Write), `agents/counsel-reviewer.md` (model `inherit`, tools Read, Grep, Glob, Bash(git:*), Write)
- Create: `skills/review/SKILL.md` (args `$ARGUMENTS`; `argument-hint: <self|peer> [target] [--routine name] [--output session|md|pr] [--base ref]`; allowed-tools for `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *`), `skills/routines/SKILL.md`
- Test: `tests/test_plugin_files.py`

The review skill's steps, in order: `start` → if empty, say so and stop → `phase hunting` → hunter (unless `hunter = false`) writes `plan.json` → `phase reviewing --total N` → one reviewer per planned skill **in parallel**, each writing `findings/<skill>.json`, `phase --done` after each → `phase checking` → `check` → `render`/`comments` per output → for `pr`, show the draft, ask, `post --yes` only on yes → `phase done` → `cleanup` in peer mode. The reviewer prompt carries the voice for the mode and the rule "ground every finding in a concrete trigger; when unsure, mark confidence low or leave it out".

- [ ] **Step 1: Write failing test** — `test_frontmatter` (each agent and skill has `name`, `description`; review skill has `argument-hint`); `test_skill_names_commands` (review SKILL.md mentions every CLI subcommand it uses and `findings/<skill>.json`).
- [ ] **Step 2–4:** Run → FAIL, write, run → PASS; then `claude plugin validate Plugins/counsel-review` → no errors.
- [ ] **Step 5: Commit** `feat(counsel-review): hunter and reviewer agents, review and routines skills`.

### Task 10: The mod layer

**Files:**
- Create: `hooks/hooks.json` (`{"modules": ["./register.tsx"]}`), `hooks/register.tsx`, `src/args.ts`, `src/status.ts`, `src/helper.ts`, `src/pane.tsx`, `types/index.d.ts`
- Modify: `.claude-plugin/plugin.json` (`"types": "./types/index.d.ts"`)
- Test: `tests/mod/args.test.ts`, `tests/mod/status.test.ts`, `tests/mod/command.test.tsx`

**Interfaces:**
- Produces: `parseArgs(text: string) -> { mode?, target?, routine?, output?, base?, errors: string[] }`; `statusLine(s: HelperState) -> string | undefined` (undefined outside a repo); `runHelper($, args: string[]) -> Promise<any>` via `$.process.run(["python3", root + "/scripts/counsel.py", ...args], { env: await $.process.hookEnv() })`.
- Command `counsel-review`, alias `cr`, argument hint as Task 9's. Missing mode → `$.ui.ask("Review whose code?", ["Self", "Peer"])`; peer without target → ask with "Other" typed; missing routine → `["default", <two most recent>]`; missing output → `["Session", "Markdown", "PR / MR"]`. Then `$.prompt.submit({ text: "/counsel-review:review <resolved args>" })`; if this build does not expand a slash command from a submitted prompt, submit the plain-English request naming the inputs instead.
- Status: on `session.start` and every 3 s while `active`, every 30 s otherwise, `$.ui.status(statusLine(await runHelper($, ["state"])))`. Toast when a run moves to `done`. Pane id `counsel-review`, opened by the command, drawing `counsel.py findings --run <id>` grouped by level.

- [ ] **Step 1: Write failing tests** — `args.test`: `"peer !97 --routine pre-release --output pr"` → mode peer, target `!97`, routine, output pr; unknown flag → an error; `status.test`: idle defaults → `counsel-review : Mode - Self, Routine - Default, Output - Session`; reviewing 4/6 → ends ` · reviewing 4/6`; done with counts → ` · 1 Critical, 3 Medium, 4 Low`; GitLab peer `!97` with output pr → `Mode - Peer !97 (GitLab)` and `Output - MR`; not a repo → undefined. `command.test`: bare `/counsel-review` answers the mode question then submits a prompt containing `--mode self`.
- [ ] **Step 2: Run** `claude plugin test Plugins/counsel-review` → FAIL.
- [ ] **Step 3: Implement**; add `counsel.py findings --run ID` (prints `findings.json`).
- [ ] **Step 4: Run** `claude plugin test` and `claude plugin validate` → PASS; `tsc -p Plugins/counsel-review` clean.
- [ ] **Step 5: Commit** `feat(counsel-review): command, status line and pane`.

### Task 11: Install, trial run, docs

**Files:**
- Create: `Plugins/counsel-review/README.md`
- Modify: root `README.md` (plugins table)

- [ ] **Step 1:** `claude plugin marketplace add ./Plugins/counsel-review` and `claude plugin install counsel-review@counsel-review-local --scope user`; `claude plugin list` shows it enabled.
- [ ] **Step 2:** Trial: a throwaway repo with a branch containing a planted auth bug (the design's example) → run the pipeline with output `md`; the report contains a Critical `security` finding anchored to the planted lines.
- [ ] **Step 3:** Write the plugin README (inputs, routines, local skills, outputs, mod, data folder) and add the row to the root README.
- [ ] **Step 4: Commit and push** `feat(counsel-review): install docs and README`.
