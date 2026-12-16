# Design: job packs (step A1)

Status: draft, 2026-12-15, for Foundry (Counsel Review) to check before the build. Step A1 of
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
  "parallel": 4,
  "default_model": "claude-sonnet-5-5",
  "agents": ["counsel-hunter", "counsel-reviewer", "counsel-judge"],
  "keep_env": ["COUNSEL_GATE_ID", "COUNSEL_AUTO", "COUNSEL_WORK_DIR"],
  "allow": [
    "Read", "Grep", "Glob", "Bash(git *)",
    "Bash(python3 \"{plugin}/scripts/counsel.py\" *)",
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

There are two kinds of step. There are no conditions or templates: **a script decides, and the engine does what it
printed.**

### A script step (`run`)

An argument list, not a shell line. It gets one JSON object on stdin and prints one:

```json
in:  {"run_id": "...", "input": {…the caller's…}, "steps": {"prepare": {…its output…}}, "items": [{"id": "...", "ok": true}]}
out: {"agents": [], "read_dirs": [], "write_dir": "/tmp/…", "env": {}, "end": null, "result": {}}
```

| Field | Means |
| --- | --- |
| `agents` | The agents a later `agents_from` step starts (below). Empty: that step is skipped |
| `read_dirs` | Folders the agents may read: the checkout, skill folders, attached context |
| `write_dir` | The one folder agents may write in. Set by the first step, fills `{write_dir}` |
| `env` | Added to every later step and agent |
| `end` | `{"status": "empty", "message": "..."}` ends the run early |
| `result` | The last one printed is the run's result |

A non-zero exit fails the run.

### An agent step (`agents_from`)

Starts every agent the named script step listed, at most `parallel` at a time:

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

`progress` runs as each step starts and as each agent finishes (`{"step", "done", "total"}` on stdin). `finally` runs
once, whether the run passed, failed, ended early or was stopped.

## What the engine enforces

A pack can be run against a stranger's pull request, so these are the engine's rules, not the pack's.

1. **No agent starts in the reviewed checkout.** Its working folder is an empty folder the engine makes outside any
   repository. Everything else is reached through `--add-dir` from `read_dirs`.
2. **`dontAsk` only.** A tool not in `allow` is refused. The engine refuses a pack that allows bare `Bash`, `Edit` or
   `Write`, or an `Edit` rule outside `{write_dir}`.
3. **`write_dir` is outside `~/.claude`** (headless Claude Code will not write there).
4. **No MCP servers**, and no hooks, settings or instructions from a `read_dirs` folder.
5. **A start with no session** drops every `CLAUDE*` and `ANTHROPIC*` variable except those in `keep_env`, and checks
   `claude auth status` first.

## Runs and commands

Each run has its own folder, `<data>/runs/<run_id>/` (state, logs), so any number run at once. The session that started
it, when there is one, is a field, not the key.

```
orchestra.py pack-start --pack counsel-review:review --input in.json [--session <id>] [--model m]
    prints {"run_id": "..."} at once; the run goes on by itself
orchestra.py pack-wait --run <id> [--wait <s>]
orchestra.py pack-stop --run <id>          stops the agents, then runs finally
```

`pack-wait` prints, once the run is over:

```json
{"run_id": "...", "status": "pass | fail | empty | stopped", "result": {}, "error": null,
 "agents": [{"id": "security", "ok": true, "session_id": "..."}], "cost_usd": 0.41}
```

The app, the inbox, automatic reviews, the gate and the MCP server all use `pack-start` and `pack-wait`.

The report step (`send <id> report`) can be a second job with one agent, or stay the plain headless run it is today.
That is Counsel Review's choice.

## Build order

| Part | Does |
| --- | --- |
| A1a | Load and check a pack; run folders; script steps; agents one at a time; `end`, `result`, `finally`; the engine rules |
| A1b | `parallel`, `progress`, `pack-stop`, retries, cost, start with no session |

**Done when** a test pack with a fake agent covers each row above, and a live run on a checkout holding a hostile
`.claude/settings.json`, hook and `CLAUDE.md` shows that none of them took effect.

## Not verified

- That `--add-dir` loads nothing from the added folder (skills and settings); rule 4 may need `--setting-sources`.
- That the user's own allow rules can be kept out of a stage without losing sign-in.
- That `maxTurns` is honoured in an inline `--agents` definition.
- `Bash(git *)` lets an agent run any command through git options (`git -c alias.x='!…' x`). Counsel Review allows it
  today; a narrower list (`git diff`, `git log`, `git show`, `git blame`) would close it.
