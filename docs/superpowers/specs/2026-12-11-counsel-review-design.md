# counsel-review — design

Date: 2026-12-11 · Status: approved to build (the user's go-ahead, 2026-12-11)

## Intent

A Claude Code plugin that reviews code changes the way the user's work CI bot does — line-anchored findings, each classified **Critical / Medium / Low** with a short, human-sounding explanation — but without that bot's main flaw: it only reads the diff. Here a **hunter** reads the change and picks which review skills apply; a **reviewer** per chosen skill then investigates beyond the diff (callers, tests, related modules) before reporting.

Primary use: the user reviewing **their own branch before opening a PR**. Designed from the start for other roles too: reviewing a colleague's PR/MR, and later CI.

## Goals

- Three inputs per run, all optional with defaults: **mode** (`self` · `peer` · later `ci`), **routine** (`default` or a custom one), **output** (`session` · `md` · `pr`).
- Findings as structured data (file, line range, level, title, blurb, evidence, fix, skill, confidence), so every output — and later ones — renders from the same data.
- Ten default review skills (below); the hunter chooses among them per change.
- **Local-only customisation**: custom review skills and routines live in the plugin's data folder, never in git.
- GitHub (`gh`) and GitLab (`glab`, including self-hosted hosts) for `peer` mode and `pr` output.
- A **mod layer**: a `/counsel-review` command (alias `/cr`) with pickers for missing inputs, a status line, a findings pane, a completion toast.

## Non-goals

- Style and formatting review (linters do that). A `readability` skill may exist later, off by default.
- Replacing human review or auto-approving anything.
- `ci` mode in this first build — the design leaves room for it (non-interactive, exit code on Critical), nothing more.

## Anti-goals (failure even if it "works")

- **Noise.** A report full of speculative Lows is what makes bots get ignored. Reviewers must ground each finding in a concrete trigger; unsure findings are marked low-confidence or dropped.
- **Posting without consent.** `pr` output always shows the draft and posts only on an explicit yes.
- **Touching the user's checkout.** `peer` mode never switches the user's branch or edits their working tree.
- **Line anchors that lie.** A finding whose lines don't exist in the reviewed revision is rejected, not posted.

## The inputs

```
/counsel-review <mode> [target] [--routine <name>] [--output session|md|pr] [--base <ref>]
```

| Mode | Reviews | Source of the change | Voice |
|---|---|---|---|
| `self` (default) | Current branch vs its base (merge-base with the default branch; `--base` overrides). Uncommitted changes included and flagged. | The working copy, read-only | Direct ("this skips the check…") |
| `peer` | A PR/MR by number or URL | Fetched into a temporary `git worktree` (removed afterwards); PR description and existing comments read so findings don't repeat them | To the author, as a good colleague would |
| `ci` (later) | As `peer`, unattended | Pipeline | As `peer` |

| Output | Effect |
|---|---|
| `session` (default — the user's status-line example) | The report, in the conversation |
| `md` | The report written to `.counsel-review/reports/<branch>-<YYYYMMDD-HHMM>.md` in the repo; `.counsel-review/` added to `.git/info/exclude` (never `.gitignore`) |
| `pr` | Each in-diff finding as an inline comment on its lines; out-of-diff findings and the summary table in one overall comment. Draft shown first, posted only on yes. In `self` mode needs an open PR/MR for the branch. |

Forge detection: from the remote URL (`github.com` → `gh`; `gitlab.com` or a host listed in local settings → `glab`).

## Default review skills

| Skill | Looks for |
|---|---|
| `bugs` | Logic errors, wrong conditions, off-by-one, null/missing-value paths, inconsistent state |
| `security` | Injection, auth/permission gaps, secrets, unsafe input handling, unsafe defaults |
| `missing-tests` | Changed behaviour without a test; tests that don't exercise the change; removed tests |
| `breaking-changes` | Public API/signature changes, changed response/data shapes, removed config, anything breaking callers |
| `error-handling` | Swallowed errors, resources not cleaned up, harmful retries, silent failures |
| `concurrency` | Races, unguarded shared state, missing awaits, deadlocks |
| `performance` | Queries in loops, bad complexity on hot paths, unbounded growth, needless work |
| `data-and-migrations` | Schema changes unsafe to apply/roll back, data-transformation mistakes |
| `dependencies` | New/upgraded packages: risk, licence, maintenance, unpinned versions |
| `project-rules` | Breaches of the repo's own written rules: `CLAUDE.md`, ADRs, contributing docs |

Each is a markdown file: when it applies (for the hunter), what to investigate and how far beyond the diff (for the reviewer), what each level means for this concern, and examples of a good finding. Review skills are **not** Claude Code skills (they'd clutter the skill list); they're files the agents read.

### Levels

- **Critical** — must fix before merging: wrong, unsafe, or breaks callers.
- **Medium** — should fix: a real problem, limited in reach or likelihood.
- **Low** — worth knowing, fine to defer.

## Pipeline

1. **Resolve inputs** (mod pickers or the command's own defaults) and **collect the change** — helper `collect` writes `change.json`: forge, base/head refs, files with hunks and changed line ranges, PR metadata in `peer` mode, uncommitted flag.
2. **Hunt** — the `counsel-hunter` agent (cheaper model) reads the change summary plus the routine's skill pool, and writes `plan.json`: which skills, which files each covers, one line of why; plus skills skipped and why. A routine with `hunter = false` skips this step and runs its listed skills on everything.
3. **Review** — one `counsel-reviewer` agent (strong model) per planned skill, run in parallel, each given its skill file, its files, the mode's voice and the routine's notes. Each investigates beyond the diff and writes `findings/<skill>.json`.
4. **Check** — helper `check` validates every finding against the schema and the reviewed revision: file exists, lines exist, snippet extracted from the real file (never trusted from the model), `in_diff` computed; drops below `min-level`; merges duplicates across skills (same file, overlapping lines, same problem → one finding, both skills credited, higher level kept).
5. **Output** — helper `render` produces the markdown (session or md); `comments` builds the forge payload for `pr`; `post` posts it after the yes.

Run state lives in `<data>/runs/<run-id>/` with `state.json` (phase, inputs, reviewers done/total, counts) updated by the helper at each step; the mod reads it through the helper.

## The report format (agreed)

Header: `# counsel-review · <head> → <base>`, files changed, skills run, timestamp; counts table by level. Findings Critical first, each:

- `### 🔴 Critical · <headline>`
- `**path:start-end** · found by <skill> · confidence: <high|medium|low>`
- code block with a few context lines, flagged lines marked `▶`
- the blurb (what goes wrong, the concrete trigger)
- **Beyond the diff:** (callers, what it protects, missing tests) — omitted when empty
- **Suggested fix:** — only when clear

Footer: **Skills not run**, with the hunter's reason for each.

## Routines and local skills

Data folder: Claude Code's plugin data folder (`CLAUDE_PLUGIN_DATA`, e.g. `~/.claude/plugins/data/counsel-review-counsel-review-local/`).

```
<data>/routines/<name>.toml   # custom routines
<data>/skills/<name>.md       # custom review skills (same format as the built-ins)
<data>/settings.toml          # defaults (mode, routine, output), GitLab hosts, models
<data>/runs/<run-id>/         # run state and artefacts
```

Routine file — TOML (Python 3.11+ reads it with the standard library; the earlier YAML sketch changed for that reason):

```toml
name = "pre-release"
skills = ["security", "breaking-changes", "data-and-migrations", "dependencies"]
hunter = false            # true: the hunter picks from this list
min-level = "medium"
notes = "Release branch. Treat any public API change as Critical."
```

`default` is built in: every enabled skill, hunter on, `min-level = "low"`. A local skill with a built-in's name overrides it. `/counsel-review routines` lists, shows and creates routines and local skills.

## The mod layer

Same plugin, `hooks/hooks.json` → `register.tsx`. Thin: no review logic.

- **Command** `/counsel-review` (alias `/cr`), registered at `session.start` with an argument hint. Its `command.run` hook parses args, asks for missing ones with `$.ui.ask` (max 4 choices: routines show `default`, the two most recent, and "Other" for a typed name), then starts the model turn with `$.prompt.submit` naming the fully resolved inputs, which runs the review skill.
- **Status line** (`$.ui.status`), in git repos only:
  - idle — what a bare run would do: `counsel-review : Mode - Self, Routine - Default, Output - Session`
  - running — `… · hunting` / `… · reviewing 4/6`
  - done — `… · 1 Critical, 3 Medium, 4 Low`
  - specialised — e.g. `counsel-review : Mode - Peer !97 (GitLab), Routine - pre-release, Output - MR`
  Polled from the helper's `state` command every few seconds while a run is active.
- **Pane** — findings grouped by level, each expandable to its code and blurb, live as reviewers finish.
- **Toast** on completion.

Without the mod (mods off, headless, CI) the plugin's skills still run the same pipeline: `/counsel-review:review <args>` or plain English ("review my branch before I open the PR").

## Plugin layout

```
Plugins/counsel-review/
  .claude-plugin/plugin.json, marketplace.json   # local marketplace "counsel-review-local", like Orchestra
  skills/review/SKILL.md        # the pipeline (model- and user-invocable)
  skills/routines/SKILL.md      # list / show / create routines and local skills
  agents/counsel-hunter.md, agents/counsel-reviewer.md
  review-skills/*.md            # the ten built-ins
  routines/default.toml
  scripts/counsel.py            # helper CLI, stdlib only
  scripts/counsel_core/*.py
  tests/                        # python3 -m unittest discover -s tests
  hooks/hooks.json, hooks/register.tsx, src/…   # the mod
  types/index.d.ts
  README.md
```

## Approaches considered

- **A. Plugin orchestrating agents + a small Python helper — chosen.** Fits the main use (own branch, in chat), follows Orchestra's pattern, keeps precision work (line anchors, dedupe, posting) out of the model. Trade-off: runs inside Claude Code; CI later means headless Claude Code.
- **B. Standalone program on the Claude API, plugin as a thin wrapper.** First-class CI and full control, but needs an API key, rebuilds tools Claude Code has, and is far more code for the main use.
- **C. Prompts only.** Fastest to build; line numbers drift, duplicates pile up, posting is fragile — exactly the precision the output relies on.

## Calls made by the builder (not the user's)

- Default output is `session`, per the user's status-line example (earlier proposal was `md`).
- Routine files are TOML, not YAML (stdlib parsing).
- Command alias `/cr`.
- Models: hunter `sonnet`, reviewers inherit the session's model; overridable in `settings.toml`.
- The hand-off from the mod to the model is a submitted prompt naming the resolved inputs; to be verified on this build during implementation.

## Left to the builder

Exact JSON schemas, the helper's subcommand flags, the pane's layout details, test fixtures (a throwaway git repo built in tests), how the hunter summarises very large changes.

## Known constraints

- `glab` is not installed on the build machine: GitLab paths are built and unit-tested against recorded payloads, not exercised live.
- `$.ui.ask` allows 2–4 options per question.
- Mod-registered commands can't take a built-in's name (`code-review` would be refused — `counsel-review` is fine).
