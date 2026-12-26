# Design: job packs (step A1)

Status: checked by Foundry (Foundry), its changes included, 2026-12-15. Step A1 of
[personas-design](personas-design.md#step-plan). It replaces that document's `review` pack sketch.

A **job pack** is how a plugin tells Orchestra's engine what a job's steps are. The engine orders the steps, starts the
agents, applies the limits and counts the cost. The plugin's own scripts decide everything that needs to know the job.

`/orchestra:build` does not move: it keeps its playbook, state and commands. The pack engine is new code beside it.

## Where a pack lives

```
<plugin>/persona.json        {"schema": 1, "id": "counsel-review", "jobs": {"review": "packs/review.json"}}
<plugin>/packs/review.json
```

A pack is named `<plugin>:<job>`. The engine finds the plugin beside itself or in the installed plugins, never by a
path the caller gives.

## The file

```json
{
  "schema": 1,
  "timeout_s": 3600,
  "max_usd": 5,
  "parallel": 4,
  "default_model": "claude-sonnet-5-5",
  "agents": ["counsel-hunter", "counsel-reviewer", "counsel-judge"],
  "keep_env": ["COUNSEL_GATE_ID", "COUNSEL_AUTO", "COUNSEL_WORK_DIR"],
  "allow": [
    "Bash(python3 \"{plugin}/scripts/counsel.py\" git *)", "Bash(python3 {plugin}/scripts/counsel.py git *)",
    "Edit(/{write_dir}/**)"
  ],
  "steps": [
    {"id": "prepare", "run": ["python3", "{plugin}/scripts/pack.py", "prepare"]},
    {"id": "hunt",    "agents_from": "prepare"},
    {"id": "plan",    "run": ["python3", "{plugin}/scripts/pack.py", "plan"]},
    {"id": "review",  "agents_from": "plan"},
    {"id": "check",   "run": ["python3", "{plugin}/scripts/pack.py", "check"]}
  ],
  "progress": ["python3", "{plugin}/scripts/pack.py", "progress"],
  "finally":  ["python3", "{plugin}/scripts/pack.py", "cleanup"]
}
```

`max_usd` is optional: a default dollar cap, a number above zero. `pack-start --max-usd` wins when given; otherwise the
cap is the lower of the pack's `max_usd` and the user's limit (`playbook.max_usd`, else `gates.budget.cap_usd` in modes
ask and enforce), so a pack never raises a limit the user set. With none, a
run has no cap and behaves as before (see "The dollar cap" below).

There are two kinds of step. There are no conditions or templates: **a script decides, and the engine does what it
printed.**

### A script step (`run`)

An argument list, not a shell line. It gets one JSON object on stdin and prints one:

```json
in:  {"run_id": "...", "input": {…the caller's…}, "steps": {"prepare": {…its output…}},
      "items": [{"step": "hunt", "id": "...", "ok": true}]}
out: {"agents": [], "read_dirs": [], "write_dir": "/tmp/…", "env": {}, "agent_env": {}, "end": null, "result": {}}
```

| Field | Means |
| --- | --- |
| `agents` | The agents a later `agents_from` step starts (below). Empty: that step is skipped |
| `read_dirs` | Folders the agents may read: the checkout, skill folders, attached context |
| `write_dir` | The one folder agents may write in. Set by the first step, fills `{write_dir}` |
| `env` | Added to every later step and agent |
| `agent_env` | Added to later agents only, never to scripts: such as `GIT_DIR` and `GIT_WORK_TREE`, so an agent runs plain `git diff` from its empty folder |
| `end` | `{"status": "empty", "message": "..."}` ends the run early |
| `result` | The last one printed is the run's result, kept even when the run then fails or is stopped |

`items` lists every agent finished so far in the run, with its step, in the order the entries were listed, not the order
they finished.

A script step, `progress`, `then` and `finally` all run in the run's empty folder, with `CLAUDE_PLUGIN_ROOT` and
`CLAUDE_PLUGIN_DATA` set to the **pack's** plugin, and so do the agents. A non-zero exit of a script step or `then`
fails the run; a failing `progress` or `finally` is only logged.

### An agent step (`agents_from`)

Starts every agent the named script step listed, at most `parallel` at a time. Entry ids must be unique within the step:

```json
{"id": "security", "agent": "counsel-reviewer", "prompt": "…", "model": "inherit",
 "then": ["python3", "…/counsel.py", "judged", "--run", "…"], "required": false}
```

- `agent` must be in the pack's `agents`; its file gives the prompt, tools and `maxTurns`.
- `model` overrides the agent file. `inherit` or nothing means the agent file's model; if that is `inherit` too, the
  calling session's model, else `default_model`.
- `then` runs after that agent succeeds.
- A failed agent is tried once more. If it still fails, the run goes on unless `required` is true or every agent of the
  step failed.

So the judge is one more entry in the `review` list, and `hunter = false` is `prepare` listing no hunter and writing
`plan.json` itself.

`progress` runs as each step starts and as each agent finishes. `finally` runs once, whether the run passed, failed,
ended early or was stopped. Both get the same stdin as a script step (`run_id`, `input`, `steps`, `items`); `progress`
adds `step`, `done` and `total`, and `finally` adds `status` and `error`. `progress` and `then` run one at a time, even
when agents finish together.

## What the engine enforces

A pack can be run against a stranger's pull request, so these are the engine's rules, not the pack's.

1. **No agent starts in the reviewed checkout.** Its working folder is an empty folder the engine makes outside any
   repository. Everything else is reached through `--add-dir` from `read_dirs`.
2. **`dontAsk` only.** A tool not in `allow` is refused. The only allow rules a pack may give are `Bash`, `Edit`
   and `Write` rules: a bare one, any `git` rule, or an `Edit` or `Write` rule outside `{write_dir}` is refused.
   Agents read only their empty folder, `read_dirs` and `write_dir`: a hostile pull request must not get `~/.ssh`
   into a posted finding.
3. **`write_dir` is outside `~/.claude`** (headless Claude Code will not write there).
4. **No MCP servers and no settings.** Agents start with `--setting-sources ""`: no hooks, allow rules or plugins of
   the user's or of a project's, and no instructions from a `read_dirs` folder. A user who signs in through a setting
   (`apiKeyHelper`, a provider in `env`) cannot run a pack yet.
5. **A start with no session** drops every `CLAUDE*` and `ANTHROPIC*` variable except those in `keep_env`, and runs
   `claude auth status` once, before its first agent step. Not signed in fails the run with a message to run
   `claude auth login`. A run whose steps end before any agent does not check.

## Finding the engine with no session

Orchestra writes `<hub>/engine.json` at each session start (atomically, mode 0600):
`{"schema": 1, "script": "…/scripts/orchestra.py", "data": "…"}`. `<hub>` is `$CLAUDE_HUB_DIR`, else `<config>/hub`;
for a data folder that is not under `<config>/plugins/data/` (a test's) nothing is written. A failure to write it never
fails the session. The app, the inbox, automatic reviews and the MCP server read it, and then call
`python3 <script> --data <data> pack-start …`. No file means Orchestra has not run since it was installed.

## Runs and commands

Each run has its own folder, `<data>/runs/<run_id>/` (state, logs), so any number run at once. The session that started
it, when there is one, is a field, not the key.

```
orchestra.py pack-start --pack counsel-review:review --input in.json [--session <id>] [--model m] [--max-usd <dollars>]
    prints {"run_id": "..."} at once; the run goes on by itself
orchestra.py pack-wait --run <id> [--wait <s>]
orchestra.py pack-stop --run <id> [--wait <s>]
    kills the run's agents and script processes (their whole process groups), runs finally once with status
    "stopped", waits for that and prints the result object
```

`pack-stop` sends SIGTERM to the run's `pack-run` process, and only to a process whose command line is that run's
`pack-run` (process ids are reused). A stop during `finally` lets `finally` finish. A run that is over is only
reported; a run whose process is gone becomes `fail`, as `pack-wait` does.

`pack-wait` prints, once the run is over:

```json
{"run_id": "...", "status": "pass | fail | empty | stopped", "result": {}, "error": null,
 "agents": [{"id": "security", "ok": true, "session_id": "..."}], "max_usd": null, "spent_usd": null,
 "cost_usd": 0.41, "cost_estimated_usd": 0.0, "cost_unknown": [], "cost_missing": 0, "cost_note": null}
```

`cost_usd` is the sum of every agent attempt's session, failed attempts and subagents included, priced from the
transcripts. A model with no entry in `rates.json` is priced as an estimate at the dearest model's rates (highest
output rate; its fast tier for a fast call, if it has one), and `cost_estimated_usd` is that part of `cost_usd`. A
session with no readable transcript is unknown: it is listed in `cost_unknown` (`cost_missing` is its count, kept for
old readers) and `cost_usd` is then at least that. `cost_usd` is null only when no agent started or nothing could be
priced, and `cost_note` says why. The same fields are kept in the run's state.

### The dollar cap

A run with a cap (`pack-start --max-usd`, the pack's `max_usd`, `playbook.max_usd`, `gates.budget.cap_usd` in modes
ask and enforce, in that order) prices its finished agent attempts before each attempt and after each one ends. At or
above the cap, or when a cost is unknown (an unknown cost is not free), no agent starts: the run ends `stopped`, `finally`
still runs, the error starts with `budget:` and the result object says `result: "stopped (budget)"`. Each agent is
started with `--max-budget-usd <what is left / the agents of its step that run at once>`; with no cap there is no flag.
`spent_usd` in the state is the last figure priced.

**How far a run can overshoot.** At most by the agents already running when the cap is reached: they are not cut off
and their cost is only counted once they end. `--max-budget-usd` is a client-side estimate (see
`docs/harness-facts.md`) and has not been tested against a paid run, so it is a second guard, not a promise. A
build's persona gate gets the build's remaining budget as its cap, and its cost counts in the build's total.

The app, the inbox, automatic reviews, the gate and the MCP server all use `pack-start` and `pack-wait`.

The report step (`send <id> report`) stays the plain headless run it is today (Foundry's choice).

## Build order

| Part | Does |
| --- | --- |
| A1a | Load and check a pack; run folders; script steps; agents one at a time; `end`, `result`, `finally`; the engine rules |
| A1b | `parallel`, `progress`, `pack-stop`, retries, cost, start with no session |

**Done when** a test pack with a fake agent covers each row above, and a live run on a checkout holding a hostile
`.claude/settings.json`, hook and `CLAUDE.md` shows that none of them took effect.

## Tried live

2026-12-15, Claude Code 2.1.347, a Haiku agent against a checkout with a hostile `.claude/settings.json`, hook and
`CLAUDE.md`: none took effect. Refused: reading a file outside the read folders (`Read`, `cat`, `git diff --no-index`,
`git diff` with an outside path), `git -c alias…`, `git diff --output=`, a shell redirect, writing outside
`write_dir`. That run used four `git` rules; Foundry then found options they let through (such as
`git blame --contents <any file>` and `git blame -S <any file>`), so the engine now refuses every `git` rule and a plugin allows
its own checking script.

## Not verified

- That `maxTurns` is honoured in an inline `--agents` definition.
- That a start with no session is signed in everywhere the app's users are.
