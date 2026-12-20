# Orchestra build notes

What was read, what was decided and why, and where the Claude Code documentation changed the plan in the task documents.

## Environment

- Claude Code on this machine: **2.1.289**
- Python: 3.14.5 (scripts use the standard library only)
- Documentation read on **2026-12-10** from code.claude.com. None of the pages shows a last-updated date.

## Task 01: skeleton

### Pages read (2026-12-10)

- https://code.claude.com/docs/en/plugins
- https://code.claude.com/docs/en/plugins/create
- https://code.claude.com/docs/en/plugins/components
- https://code.claude.com/docs/en/plugins/manifest-reference
- https://code.claude.com/docs/en/plugins/cli-reference
- https://code.claude.com/docs/en/plugins/loading
- https://code.claude.com/docs/en/plugins/create-marketplace
- https://code.claude.com/docs/en/plugins/marketplace-reference
- https://code.claude.com/docs/en/skills
- https://code.claude.com/docs/en/settings

### What the documentation says that matters here

- The manifest is `.claude-plugin/plugin.json`; only `name` is required. Validation warns when `version`, `description` or `author` is missing, so all three are set.
- Components sit at the plugin root: `skills/<name>/SKILL.md`, `agents/*.md`, `hooks/hooks.json`, `bin/` (put on the Bash tool's PATH), `.mcp.json`.
- `commands/` is the older format; the docs say skills supersede commands for new work. A skill with `disable-model-invocation: true` is a user-only slash command.
- Every plugin component is namespaced by the plugin name: a skill `skills/status/` in plugin `orchestra` is `/orchestra:status`.
- Persistent data belongs in `${CLAUDE_PLUGIN_DATA}` = `~/.claude/plugins/data/<id>/`, where `<id>` is the plugin id with every character other than letters, digits, `_` and `-` replaced by `-`. It survives updates and is deleted on uninstall unless `--keep-data`. `${CLAUDE_PLUGIN_ROOT}` changes on update, so no state is written there.
- Both variables are substituted in skill bodies and hook commands, and exported to hook processes. They are **not** set in Bash commands Claude runs, so scripts take the data folder as an argument.
- Skill bodies can run a shell command before the model sees them with `` !`command` ``. The command is checked against permission rules; `allowed-tools` pre-approves it.
- A plugin is loaded for development with `claude --plugin-dir <path>` (session only, id `<name>@inline`) or installed from a local directory marketplace (`.claude-plugin/marketplace.json`, plugin `source: "./"`), which loads in place: edits apply at the next session or after `/reload-plugins`.
- Validation: `claude plugin validate <path> [--strict] [--json]`. When a folder holds both a marketplace and a plugin manifest, it validates the marketplace; pass `.claude-plugin/plugin.json` to validate the plugin.
- `claude plugin details <name>` prints a component inventory and a projected always-on token cost.
- Users can configure a plugin through `userConfig` in the manifest; values reach hooks as `CLAUDE_PLUGIN_OPTION_<KEY>`. A plugin-root `settings.json` is not documented in the pages read.

### Differences from the task documents (the documentation wins)

1. **Command names.** The tasks write `/orchestra status`, `/orchestra cost`, `/orchestra port …`. Plugin commands are namespaced, so they are `/orchestra:status`, `/orchestra:cost`, `/orchestra:port …`. One `orchestra` skill taking a sub-command would be `/orchestra:orchestra status`, which is worse. Each command is its own skill.
2. **"commands" folder.** The tasks ask for a commands place; the docs make `skills/` the current form. User commands are skills with `disable-model-invocation: true`, which the docs say keeps them from being run by the model on its own.
3. **Settings file.** The docs offer `userConfig` (set through `/plugin configure`, read-only to the plugin) but no plugin settings file with comments. The controller (Task 06) must write thresholds and undo them, so Orchestra keeps its own files:
   - `config/settings.default.json` in the plugin: every setting with its cautious default and a comment (JSON has no comments, so each entry is `{"default", "comment"}`).
   - `<data folder>/settings.json`: user-wide overrides, flat `{"key": value}`.
   - `<project>/.claude/orchestra.json`: per-project overrides.
   - `ORCHESTRA=on|off` in the environment overrides `enabled` for one session (the per-session A/B switch).
   Unknown keys and damaged files are errors, never silently ignored.
4. **Data folder.** `~/.claude/plugins/data/orchestra-orchestra-local/` when installed from the local marketplace (`orchestra-inline` when loaded with `--plugin-dir`).

### Decisions

- **Install path.** The repository root is both the plugin and a one-plugin local marketplace named `orchestra-local`, so it can be installed with the standard commands and still loads in place. Installed at **local scope** (this folder's `.claude/settings.local.json`, git-ignored), so no other project sees it.
- **Scripts in Python, standard library only.** Every hook and command that decides without a model is a local script (idle cost zero).
- **Empty places** are kept with `.gitkeep` rather than a README inside them, because the loader reads every `.md` in `agents/` as an agent definition. The layout is documented in `README.md`.
- **`bin/` not created yet.** It is put on the Bash tool's PATH while the plugin is enabled; Task 04's `orchestra-run` wrapper goes there.

### Check results

- `claude plugin validate .claude-plugin/plugin.json --strict`: passed, no warnings. `claude plugin validate . --strict` (marketplace): passed, no warnings.
- Installed: `claude plugin list` shows `orchestra@orchestra-local`, version 0.1.0, read from this folder, scope local, enabled.
- `claude plugin details` estimates **~24 always-on tokens** for the `status` skill, with or without `disable-model-invocation: true`. The skills page says a skill with that flag is not in context. Which is right has to be shown from a real session's usage record (check 3).
- Unit tests for settings: 7 pass (`python3 -m unittest discover -s tests`).
- **Fresh session answers.** `claude -p "/orchestra:status"` (session `503b5fd6`) printed version 0.1.0, state on (default), data folder `/Users/taylor/.claude/plugins/data/orchestra-orchestra-local`.
- **Idle cost, from the sessions' own usage records** (`~/.claude/projects/<project>/<session>.jsonl`, the `usage` of each assistant message). The same prompt ("Reply with exactly the word: ok") in fresh sessions, plugin disabled and enabled, alternated:

  | Run | Plugin | Model calls | Context tokens (input + cache write + cache read) |
  | --- | --- | --- | --- |
  | `11f633b2` | off | 1 | 43,286 |
  | `5af2335e` | on | 1 | 43,290 |
  | `793a2533` | off | 1 | 43,284 |
  | `893ac400` | on | 1 | 43,290 |
  | (test) | on, `status` skill removed | 1 | 43,284 |
  | (test) | on, skill without `description` | 1 | 43,287 |
  | (test) | on, same file as legacy `commands/status.md` | 1 | 43,288 |

  **No extra model calls.** **Not zero extra context:** the enabled plugin adds about 6 tokens to every session, and all of it is the `status` command (with it removed, on equals off). `disable-model-invocation: true` keeps the description out of the model's skill list, but some entry for the command remains (3 tokens with no description, 4 as a legacy command). The skills page says such a skill is "not in context"; measured, a few tokens are. Every later slash command will add a similar few tokens. The off runs differ by 2 tokens between themselves, so the measurement noise is about 2 tokens.

## Task 02: ledger and A/B switch

### Pages read (2026-12-10)

- https://platform.claude.com/docs/en/about-claude/pricing (no date or version marker on the page)
- https://code.claude.com/docs/en/costs
- https://code.claude.com/docs/en/monitoring-usage (long page; first 40K characters read in full)
- https://code.claude.com/docs/en/claude-directory
- https://code.claude.com/docs/en/sub-agents, https://code.claude.com/docs/en/statusline, https://code.claude.com/docs/en/settings

### Where the usage records live

- Main conversation: `~/.claude/projects/<project>/<session>.jsonl` (moves with `CLAUDE_CONFIG_DIR`). The claude-directory page documents the path; it does not document the record format or call it stable.
- Sub-agents: `~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl`, with `agent-<id>.meta.json` holding `agentType` (e.g. `Explore`, `web-fetch`).
- Retention: deleted after `cleanupPeriodDays`, default 30. Run records copy the costs out, so they outlive the transcripts.
- Confirmed against real sessions on this machine. Each `"type": "assistant"` record has `message.id`, `message.model` and `message.usage` with:
  `input_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`, `output_tokens`, `cache_creation.ephemeral_5m_input_tokens`, `cache_creation.ephemeral_1h_input_tokens`, `service_tier`, `speed` (`standard`/`fast`), `inference_geo` (`global`), `server_tool_use.web_search_requests`, `iterations`.
- A message with several content blocks is written as several records with the same `message.id` and identical usage. Counted once per id (checked: 27 of 34 messages in one session repeat, none with different usage).
- `"model": "<synthetic>"` records are written locally by Claude Code and never billed; skipped.
- Stability: the format is undocumented and Claude Code versions move fast (this machine has the 2.1.289 CLI and the desktop app writes 2.1.341). The reader therefore fails loudly on anything unexpected rather than guessing.
- A stable alternative exists: OpenTelemetry (`CLAUDE_CODE_ENABLE_TELEMETRY=1`, event `claude_code.api_request` with model, token counts and `cost_usd`). It needs a collector (exporters: console, otlp, prometheus; no file exporter), so the transcripts are used instead.

### What the records do not capture

- Requests that failed or were cut off before an assistant message was written (one session showed 35 `api-request` records against 34 messages).
- Code-execution container time (not used by Claude Code sessions here).
- Anything Claude Code calls outside the session (e.g. background title generation, if any): a headless run's own `total_cost_usd` matched the reader exactly, so none showed up there.

### Differences from the task documents (the documentation wins)

1. **Five token kinds, not four.** Cache writes have two prices: 5-minute (1.25x input) and 1-hour (2x input). Claude Code records which, and its main conversation uses the 1-hour cache. Pricing every write at one rate would be wrong by up to 60%.
2. **Per-call price tiers.** Haiku 5.5 charges more for a request whose prompt (input + cache reads + cache writes) is over 100,000 tokens. Fast mode and the `us` region (1.1x) also change prices per call. The rates file holds these; anything else unknown is an error.
3. **Cache reads are cheaper than 0.1x on new models**: 0.05x on Opus 5.5 and Sonnet 5.5, 0.025x on Fable 5.1 and 5.2.
4. **Fast-mode cache prices are derived.** The page gives fast input and output prices and says caching multipliers apply on top. The fast cache prices in the rates file are those multipliers applied, marked as derived.
5. **Status line.** No page read says a plugin can supply one. `scripts/statusline.py` is provided and `README.md` says how to add it.
6. **Shell variables in commands.** A skill's `!` command containing a shell variable (`$VAR`) is refused by the permission check ("a variable in this command can't be checked before it runs"). `${CLAUDE_PLUGIN_ROOT}`, `${CLAUDE_PLUGIN_DATA}` and `${CLAUDE_SESSION_ID}` are substituted before the check, so they work. The `ORCHESTRA` variable still reaches the script through its environment.

### The A/B switch

- One setting, `enabled`, and per session `ORCHESTRA=off claude`. Shown working: `ORCHESTRA=off claude -p "/orchestra:status"` printed `State: off (from environment (ORCHESTRA=off))`.
- A run record stores the state seen when `/orchestra:record` runs, which is the state the session was started with.

### Check results

- **Hand calculation to the cent, three sessions.** A separate script (raw records + rates file, no Orchestra code) against the cost reader:

  | Session | What | Hand | Reader | Claude Code's own figure |
  | --- | --- | --- | --- | --- |
  | `503b5fd6` | 1 call | $0.179162 | $0.1791618 | $0.1791618 |
  | `454f3e8f` | main + Explore sub-agent | $0.325917 | $0.3259168 | $0.3259168 |
  | `b73128ce` (frozen copy) | main + 2 Haiku sub-agents, 61 calls | $4.544829 | $4.5448289 | (not available) |

- **Sub-agent split.** `454f3e8f`: main $0.1824 + Explore $0.1435 = $0.3259. `b73128ce`: main $4.3863 + web-fetch $0.0844 + web-fetch $0.0742 = $4.5448. Each under its own name and model. Note: the built-in Explore agent ran on Opus 5.5, not a cheaper model.
- **Cache priced separately.** `b73128ce` costs $4.54 with each kind at its own rate. With cache reads and writes charged as plain input it would be about $40.51. Cache reads alone: 8.7M tokens at $0.20 = $1.75 instead of $35.0 as input.
- **Unit tests:** 28 pass, covering the arithmetic, the price tiers, missing and malformed fields (each a named error), an unknown model (an error naming it), duplicate records, the agent split and the comparison.

### The baseline

- **Codebase** (the user's pick): a private copy of llama.cpp pinned to commit `b39a7bf1b` at `~/Data/Development/Projects/Orchestra-bench/llama.cpp`, built once with CMake/Ninja (Release, tests on, no curl). `bench/prepare.sh` resets it to the pin before every run and keeps the build folder.
- **llama.cpp's `CLAUDE.md` and `AGENTS.md` are removed in the benchmark copy.** They tell agents to quiz the contributor and give guidance instead of implementing, which stalls an unattended run; the policy exempts private forks. Every run, on or off, sees the same files.
- **Task** `llama-size-suffix` (medium): K/M size suffixes for `-c`, `-b`, `-ub` and their environment variables, invalid forms rejected, help text and tests updated. Task, prompt, hidden test and acceptance check are in `bench/llama-size-suffix/`, written before the first run. The check was run on the untouched code first: it fails there (build and existing tests pass; hidden test, help text and added tests fail), so it discriminates. Two bugs in the check itself were found and fixed that way, before any measured run.
- **Run** with `bench/run.sh llama-size-suffix off`: headless, `claude-opus-5-5`, edits and a fixed list of build/test commands pre-approved, plugin installed (local scope in the copy) with `ORCHESTRA=off`.

| Run | Orchestra | Check | Cost | Model calls | Tokens (input / cache write 1h / cache read / output) | Time |
| --- | --- | --- | --- | --- | --- | --- |
| `5a514188` | off | pass (all 5 parts) | **$0.6332** | 15 | 30 / 39,708 / 812,360 / 7,646 | 85 s |

  Claude Code's own figure for the session: $0.633176, the same as the ledger. The change touched `common/arg.cpp` and `tests/test-arg-parser.cpp` (one shared parsing helper, overflow checked, 47 lines of tests); it reads as sound.
- **Observation for later tasks:** half of this run's cost is cache writes ($0.32) and a quarter is cache reads ($0.16); output is $0.15. The whole task cost 63 cents, so a part that adds even a few cents of fixed overhead per session may not pay on a task this size.
- Run record: `~/.claude/plugins/data/orchestra-orchestra-local/runs/llama-size-suffix/20261211T040302Z-off-5a514188.json`; session output, check log and diff in `bench-logs/` beside it.

## Task 03: Digest and its cache

### Pages read (2026-12-10)

- https://code.claude.com/docs/en/sub-agents (frontmatter reference read in full; later sections partly summarised by the fetch tool)
- https://code.claude.com/docs/en/hooks (long page; event list, PreToolUse/PostToolUse input and output, matchers, timeouts and plugin `hooks/hooks.json` read verbatim; some middle sections only summarised)
- https://code.claude.com/docs/en/skills (from Task 01)

### How Digest is built

- **Reader:** `agents/orchestra-digest.md`, plugin agent `orchestra:orchestra-digest`, `model: claude-haiku-5-5`, tools `Read, Grep` only, `omitClaudeMd: true` so its opening never changes between calls. Fixed four-line answer: ANSWER (at most 150 words), LINES, CONFIDENCE (sure/unsure), READ_DIRECTLY.
- **Step-up reader:** `agents/orchestra-digest-deep.md`, same instructions on `claude-sonnet-5-5`. An unsure answer makes the hook tell the main model to ask it once before opening the file.
- **The cache lookup happens before the reader starts**, in a `PreToolUse` hook on the `Agent` tool (`scripts/hook.py pre-agent`). Key = sha256(file content) + question with case and spacing evened out + reader model + hash of the agent file (the instructions version). Answers live in `<data>/digest-cache/`, are written atomically, are checked against their key and shape when read (a damaged entry is deleted and treated as a miss), and the oldest are dropped past `digest.cache_max_mb`. Only `sure` answers whose file did not change during the call are stored.
- **A hit makes no model call.** A hook cannot return a substitute result (only allow, deny, ask, defer, rewrite input or add context), so on a hit the hook *denies* the call and the reason carries the cached answer; Claude sees the denial reason. The skill tells the main model to treat it as the answer.
- **Declines are local:** malformed request, a general question (pattern list plus a four-word minimum), a file under `digest.min_file_lines`, a file marked "read directly", or Orchestra off. Each is logged with its reason and sizes.
- **Counting the misses:** a `PostToolUse` hook on `Read` sees a whole-file read (no offset or limit) of a file digested in the same session, logs `read_after_digest`, and at `digest.reread_limit` (2) marks the file "read directly" in `<data>/read-directly.json` (per project). Reads made inside sub-agents are ignored. `/orchestra:record` now adds to each run record what Digest did and the reader cost spent on files that were then read in full anyway (`digest_wasted_usd`), matched through the sub-agent's `toolUseId`.
- **The skill** `skills/digest/SKILL.md` (model-invoked, hidden from the `/` menu) says when Digest applies and how to call it.
- `claude plugin details` now projects about 305 always-on tokens for the plugin (5 skills, 2 agents; hooks add none).

### Differences from the task documents and surprises (the documentation wins)

1. **Model aliases are not the newest model.** With the per-call alias `haiku`, the reader ran on `claude-haiku-4-5-20251001`, which costs 10x Haiku 5.5. The docs say the Agent tool's per-call `model` takes an alias only, not a full id. So the agent files pin full ids, and the reader-model setting (the "one seam") passes an alias per call or must match the pinned id; a mismatch is declined with a plain message.
2. **The Claude Code 2.1.289 CLI prints `unrecognized_model` for `claude-haiku-5-5`** but runs it, and its own cost figure still matched the ledger. The ledger prices from `config/rates.json`, so it is unaffected.
3. **Streaming writes provisional records.** For Haiku 4.5, Claude Code wrote a record with `output_tokens: 1` and then the final record under the same message id. The ledger now keeps the final record and still fails if the prompt-side counts differ or output shrinks. Haiku 4.5 also records `inference_geo: "not_available"`; priced at 1.0, since the region multiplier applies only to 4.6 and later.
4. **"Off means off" has one limit.** No documented way lets a plugin hide its agents or skills per session, so their descriptions stay in context when Orchestra is off. Off does make every Digest call refused before any model call.
5. **The small file did not show Digest losing.** See below; the threshold was set from the measured break-even instead.
6. **Built-in Explore runs on the parent model (Opus 5.5 here)**, per the docs and as measured in Task 02. Digest is the cheap reader; Explore is not.

### Check results

- **Twenty file/question pairs** from llama.cpp (`bench/digest-accuracy/pairs.json`, answers checked in the code by hand first), run through the reader with `bench/digest-accuracy/run.py` (`claude -p --agent orchestra:orchestra-digest`, Haiku 5.5): **18/20 scored automatically, 19/20 after review.**
  - #14 (unmatched sampler character) is right: it says the character is skipped with `LOG_WRN`. The scoring key wanted the word "warn". Scoring error, not a reader error.
  - #12 (`fs_get_cache_directory` on macOS) is wrong *and marked sure*: it returned `$HOME/Library/Caches/` and missed the `llama.cpp` sub-folder appended nine lines past where it stopped reading.
  - Every right answer cited lines holding the evidence. Cost of all twenty: $0.029 ($0.0014 per question), ledger and Claude Code agreeing.
  - **Kind of question answered badly:** "what does this function return" when the return value is built across a long function. The reader stops at the first plausible line. Questions about one option, one constant or one branch were answered well.
- **Second ask makes no model call.** Same question in three real sessions on `common/arg.cpp`: session `622913b1` ran the reader (`claude-opus-5-5` + `claude-haiku-5-5` in its usage); session `a1c286ed` used only `claude-opus-5-5` and has no sub-agent transcript at all; the event log shows `cache_hit`.
- **Editing the file makes the next ask a miss.** After appending one line to `common/arg.cpp`, session `28d1e73e` ran the reader again (`cache_miss`, 4,161 lines).
- **Digest against a direct read** (`bench/digest-cost/run.sh`; direct = Orchestra off and a whole-file Read; Digest = Orchestra on, cache cleared; one question each, Opus 5.5 main, two runs each; all answers right):

  | File | Lines | Direct read, mean (runs) | Digest, mean (runs) | Difference |
  | --- | --- | --- | --- | --- |
  | `common/arg.cpp` | 4,160 | $0.6690 ($0.3640, $0.9740) | $0.1833 ($0.1868, $0.1798) | -72.6%; every Digest run below every direct run, but the gap ($0.49) is under the direct runs' spread ($0.61), so not claimed as a measured saving yet |
  | `common/regex-partial.cpp` | 204 | $0.2021 ($0.2051, $0.1990) | $0.1821 ($0.1851, $0.1790) | -9.9%, larger than the spread |
  | `common/reasoning-budget.h` | 42 | $0.1830 ($0.1853, $0.1807) | $0.1827 ($0.1861, $0.1793) | -0.2%, within the spread: a wash |

  The direct runs on the large file vary because one read the file in two chunks (the Read tool stops at 2,000 lines), doubling the cache written. The reader itself cost under $0.001 per question; what Digest saves is the file's tokens written to Opus's 1-hour cache at $8 per million (about $0.024 for the 204-line file).
- **Threshold.** The break-even for a single question is about 40 lines, so a small file shows Digest losing only below that. `digest.min_file_lines` is set to **200**, not lower, because a Digest answer that ends in a full read anyway costs both, and the reader was wrong-but-sure once in twenty.
- **Unit tests:** 54 pass (cache key, size limit, damaged entries, wrong-key and wrong-shape entries, re-read count and marking, request parsing and general questions, the hook end to end, the waste accounting, streamed records).
- **Hook running time:** about 30 ms per call (Python start-up included).

## Task 04: Gatekeeper

### Pages read (2026-12-10)

- https://code.claude.com/docs/en/hooks (again, for PreToolUse/PostToolUse/PostToolUseFailure output fields, matchers and plugin hooks)
- Then the behaviour was settled by experiment with a throwaway plugin (`--plugin-dir`) on Claude Code 2.1.289, because the question "can a hook replace a tool's output?" has a split answer.

### What hooks can and cannot do (measured)

| Question | Answer |
| --- | --- |
| Replace a successful Bash command's output | **Yes.** PostToolUse `updatedToolOutput` (the whole `{stdout, stderr, ...}` object) replaced what the model saw. |
| Replace a failing command's output (non-zero exit) | **No.** A non-zero exit fires `PostToolUseFailure`, not PostToolUse. Its `updatedToolOutput` was ignored; only `additionalContext` reached the model. The model always sees a failing run in full, with "Exit code N" from Claude Code itself. |
| Stop a read with a message | Yes. PreToolUse `permissionDecision: "deny"`; the model sees the reason, prefixed by Claude Code with "PreToolUse:Read hook error:". |
| Rewrite a command into a wrapper | Possible (`updatedInput`), but **the user's permission rules are checked against the rewritten command**, so the hook cannot slip anything past them. |
| A wrapper that keeps the real exit code | Every shape needed something the permission checker refuses or would need a rule broad enough to run anything: `cmd > log; summarise log $?` ("A variable in this command can't be checked"), `set -o pipefail; cmd | summarise` (`set` needs its own approval), `( ... )` ("can't be checked"), and `wrapper <cmd>` (an allow rule for the wrapper lets *any* command run unprompted). |

### Which output-filter design was built, and why

The hook design, for successful commands only. A noisy command (word-for-word prefix from `filter.noisy_commands`, now including `ninja`, `ctest` and `cmake --build`) that **succeeds** with at least `filter.min_output_lines` (200) lines has its full output saved to `<data>/logs/<session>/` and replaced by a summary (result lines, failing names, error lines, warning count, last 12 lines, exit code 0, log path). A failing command passes through untouched, and the pass-through is logged. The doc's wrapper design (`orchestra-run`) was **not** built: it would need either an allow rule that lets any command run without asking, or a permission prompt on every use, and a plugin should not weaken the user's permission rules. Logs are trimmed to `filter.log_max_mb` (50).

**No cheap-model fallback for summaries.** The plain rules always produce something usable (the last lines and the log path at least), so the "model only when rules find nothing" branch would never run. It also could not run without a model call from a hook. When no result, failure or error line is recognised, the summary says so and points at the full log.

### The read gate

PreToolUse on Read, main conversation only (sub-agents, including Digest's readers, are never gated). Files under `gate.read_min_bytes` return at once with nothing logged or stored. That threshold is now **50 KB**, about 12,000 tokens, about $0.10 written to Opus 5.5's 1-hour cache; a stopped read costs one short extra turn. Over it, the gate stops a whole-file read **once per file per session**, unless the read names a line range, the file was edited in this session (Edit, Write, MultiEdit and NotebookEdit are tracked), it is marked "read directly", it is not text, or the session has made fewer than `gate.quiet_start_reads` (20) reads. The message gives size and lines, suggests Digest only when the file is over Digest's own threshold, and says a second read will go through.

Decision log: every stop, summary and pass-through is logged with its reason and sizes, and so is every decline of a file that was over the size threshold. Reads under the threshold are not logged; logging them would grow the log on every read for no decision.

### Check results

- **No threshold met = no extra cost.** The same one-file question with Orchestra off and on, twice each: one model, two turns each; prompt tokens 90,498 and 90,508 (off) against 90,482 and 90,536 (on). That is within the run-to-run noise, and so are the costs ($0.2058/$0.2002 off, $0.1998/$0.2010 on). The hooks add no context ("harness-only", per `claude plugin details`).
- **Large file:** session `c640cffd`, `common/arg.cpp` (191 KB) with quiet start set to 0. The first whole read was stopped with the message, the second went through (and was cut by the Read tool's own 2,000-line limit). Logged as `stopped_read`, then `second_attempt`.
- **Edited file not gated:** session `814092c2`, `common/common.cpp` (71 KB): a ranged read (`line_range`), an Edit, then a whole read, which went through (`edited`).
- **Five real logs** (`bench/filter-logs/make-logs.sh`, checked with `check.py` against failing names pulled from the full log by separate patterns):

  | Log | Exit | Lines | Failing in log | In summary |
  | --- | --- | --- | --- | --- |
  | ninja full rebuild, no failures | 0 | 181 | 0 | 0 |
  | ctest, full llama.cpp suite | 8 | 127 | 2 (test-backend-ops timeout, test-quant-type-selection) | both |
  | ninja, compile error | 1 | 13 | 1 target | it, with both error lines |
  | pytest with 4 failures | 1 | 45 | 4 | all 4 |
  | pytest that crashed (abort) | 134 | 40 | 1 (test_crash) | it |

  The first pass named `[code=1]` instead of the ninja target and missed the crashed test's name; both rules were fixed and all five now pass. In real use only the first kind (a success) is summarised; the other four reach the model in full.
- **Real session with the filter:** session `dd527407`. `ninja -C build` (224 lines) was replaced by a 1,041-byte summary, and the model reported exit code 0. The failing `ctest` passed through with its real exit code.
- **Running time:** about 38 ms per hook call (median of 15; Python start-up alone is 17 ms) on every path: a small read, a gated read, an ignored command, a summarised command. Read calls carry two hooks (about 76 ms), Bash one.
- **Running time after U7 (0.71.0, ticket 68):** the 38 ms above was an earlier, smaller `hook.py`; on the same machine the 0.70.0 hook measured 109 ms (median of 15; `pre-read` 109, `post-read` 110, `pre-gate` 116, `post-bash` 109), of which about 90 ms was importing every module. With lazy imports: `pre-read` 44, `post-read` 41, `pre-gate` 66, `post-bash` 49 ms; a Read call (two hooks) went from about 219 to 85 ms. Bare `python3` start-up: 19 ms.
- **Real task, on and off** (`llama-size-suffix`, Opus 5.5): off $0.6332 and $0.8871, on $0.8388, all passing. **Gatekeeper did nothing in the on run.** Its reads of `common/arg.cpp` all named line ranges, and its build and test output was 40 and 10 lines (six logged declines). The cost difference is run-to-run spread; the two off runs alone differ by $0.25. Measured effect on this task: none. Gatekeeper only pays in longer sessions with whole-file reads or long successful build logs; Task 08's longer tasks are where that gets measured.

## Task 05: tiered agents and the port playbook

### Pages read (2026-12-10)

- https://code.claude.com/docs/en/sub-agents (model field, `inherit`, per-call model, plugin agents)
- https://code.claude.com/docs/en/model-config (what the aliases mean)
- https://code.claude.com/docs/en/skills (arguments, `allowed-tools`, how long a grant lasts)
- https://code.claude.com/docs/en/permissions (wildcards in Bash rules)
- https://code.claude.com/docs/en/workflows and plugins/manifest-reference (built-in scripted sequences of agents)
- https://code.claude.com/docs/en/hooks (again)

Then three behaviours were settled by experiment, because the docs do not cover them: a PreToolUse hook **can** rewrite an Agent call's `prompt`; a PostToolUse hook **can** replace an Agent call's result (`updatedToolOutput`); and a plugin agent with `model: inherit` runs on the session's model (Opus 5.5 here).

### Differences from the task documents (the documentation wins)

1. **There is a built-in way to script a sequence of agents ("dynamic workflows"), and plugins can ship them.** It was not used: the docs do not name the `agent()` options for choosing a model or a custom agent type, do not say whether hooks fire inside workflow agents, and do not say where their transcripts go (the ledger needs those to split cost by stage). Some plans also have workflows off by default. The playbook is a skill driven by hooks instead; worth revisiting once those points are documented.
2. **The alias `haiku` does not mean Haiku 5.5 here.** The model-config page says that on the Anthropic API `haiku` is Haiku 5.5, `sonnet` is Sonnet 5.5 and `opus` is Opus 5.5. On this machine (CLI 2.1.289) `haiku` ran `claude-haiku-4-5-20251001` (Task 03). The playbook agents pin full ids (`claude-haiku-5-5`, `claude-sonnet-5-5`); review and step-up use `model: inherit`.
3. **A skill's `allowed-tools` lasts only for the turn that ran the skill** ("the grant clears when you send a message after the turn that invokes the skill ends"), and `${CLAUDE_PLUGIN_ROOT}` is substituted there. So `/orchestra:port` grants exactly two scripts, its own start command and the check script, and only while it runs, instead of a broad `Bash(python3 *)`.
4. **A fourth agent.** The doc names three agents; stepping up "to the strong model" needed a writer on the strong model, and a per-call model may only be an alias (see 2). So `orchestra-draft-strong` has the drafter's instructions word for word (a unit test checks this) on `model: inherit`, the way Digest has a deeper reader.

### How it is built

- `/orchestra:port <source> <target> --rules <file>` (`skills/port/SKILL.md`). Its `!` line runs `orchestra.py playbook-start` before the model sees anything, which checks the arguments and the rules file and opens the run's state (`<data>/playbook/<session>.json`).
- **The main model only dispatches.** After each step, Orchestra says what comes next: the post-agent hook adds it as context, and the check script prints it. The model calls each agent with a one-word prompt (`DRAFT`, `FIX`, `REVIEW`), and the pre-agent hook replaces it with the real prompt built from the state: the brief, the round's failure summary or review notes, the review packet. So the strong model never writes the brief (output on Opus costs $20 per million tokens), and a call that is not the next step is refused with the right instruction.
- **Stages:** inventory (`orchestra-inventory`, Haiku 5.5, read-only) → brief (built by the hook from a fixed template: the job and rules first, the per-run inventory after, so the prefix is stable across rounds; no model call) → draft (`orchestra-draft`, Sonnet 5.5, Read/Write/Edit, no Bash) → check (`scripts/playbook_check.py` runs the rules file's `## Check` commands, saves the full logs and prints Gatekeeper's summary; exit code and failures come from the real run) → review (`orchestra-review`, the session's model, read-only) → fix (at most `playbook.max_fix_rounds` = 2 rounds, the step-up included), then report.
- **Stepping up:** the second failing check in a row sends the next round to `orchestra-draft-strong` with the failure summary. The run record holds `stepped_up` and `rounds_log`, and the step-up agent's cost shows under its own name.
- **Originals:** the drafter and the reviewer may open the source only with a line range (a whole-file read is refused); every such read is logged and listed in the run record.
- **Cost by stage:** `/orchestra:record` adds `playbook.stage_usd`. Each main-model call is assigned to the stage of the tool call it made (from stage markers in the decision log, matched by tool-call id); each sub-agent goes to the stage its Agent call opened; calls after the run finished (the report) count under "fix". The ledger now keeps every tool-call id of a message, even when Claude Code writes one message as several records.
- **Not tied to one job:** a rules file has `## Job`, `## Inventory`, `## Draft`, `## Review`, `## Check` and `## Open questions`. Nothing in the playbook knows about ports.
- **Testing the step-up path:** the setting `playbook.test_break_draft` (default off) appends a syntax error to the target after each mid-tier round, so the check fails and the step-up path runs.
- **Always-on context:** the four playbook agents' descriptions are cut to "Orchestra playbook stage only; never call directly." The plugin projects about 460 always-on tokens (it was about 305 before Task 05; about 610 with full descriptions).

### Check results

**One real module both ways:** llama.cpp's `common/regex-partial.cpp` (204 lines, plus its 56-line header) ported to Python (`bench/port-regex-partial/`). Both ways get the same rules text and must pass the same acceptance check: the port's own tests pass, and a hidden translation of llama.cpp's `tests/test-regex-partial.cpp` (100 cases) passes against the port. The hidden test was proved on a reference port first (100/100).

| Run | Way | Cost | Acceptance | Main model: peak context, output |
| --- | --- | --- | --- | --- |
| b40d60f6 | main model alone (Opus 5.5) | $0.9740 | pass (100/100, 152 own tests) | 79,850 tokens, 21,983 out |
| 3e5634cb | main model alone | $1.0349 | pass | 80,996 tokens, 23,699 out |
| 8d8f3482 | playbook | $0.7816 | pass | 52,581 tokens, 2,207 out |
| d9b8e27e | playbook (stepped up on its own) | $0.8026 | pass | 53,076 tokens, 2,455 out |

**Saving on this module: the playbook cost $0.79 on average against $1.00, 21% less.** Every playbook run was below every direct run, and the gap ($0.21) is larger than either way's spread ($0.06 and $0.02). Two runs each, so it is a small sample.

**Cost by stage** (playbook runs 8d8f3482 / d9b8e27e):

| Stage | 8d8f3482 | d9b8e27e | Note |
| --- | --- | --- | --- |
| inventory | $0.1906 | $0.1784 | Almost all of it is the main model's first call, which writes Claude Code's own system prompt to the cache (about $0.175, the same in the direct runs). The Haiku inventory itself cost $0.017 and $0.015. |
| brief | $0 | $0 | Built by the hook; no model call. |
| draft | $0.1431 | $0.1309 | Sonnet 5.5 draft, about $0.06, plus dispatch. |
| check | $0.0646 | $0.0650 | Main-model turns that ran the check script. |
| review | $0.1811 | $0.1688 | **The dearest single stage:** Opus 5.5, about $0.16 per review. |
| fix | $0.2022 | $0.2595 | Two fix rounds each (in d9b8e27e the second was the step-up on Opus, $0.12), plus the final report. |

**Reviewer's context against the direct run's:** the reviewer's largest prompt was 17,697 and 16,379 tokens, against 79,850 and 80,996 for the main model in the direct runs. The main model's own peak in the playbook runs was about 53,000 tokens, of which about 46,000 is Claude Code's system prompt and tools.

**Originals opened:** none by the reviewer or the drafter in these two runs. In the first playbook version (run d7067d61, two reviews), the drafter read lines 70 to 204 of the source, almost the whole function, and the reviewer read lines 109 to 163.

**What the mid-tier model got wrong, fixed in later rounds:** both first drafts failed their first check. The causes: expected values in its own hand-written tests were wrong (for example the reversed form of `a(bc|de)`, or `a{2,}`); and the order and type of errors (`re.error` raised by compiling the pattern instead of the C++ `ValueError` messages). In d9b8e27e the fix round did not clear the second failure, so the third round went to Opus (the step-up) and passed. The Opus reviewer then flagged differences between `std::regex` and Python `re` (`re.ASCII`, `$` before a trailing newline, `.` and `\r`, possessive quantifiers, `[]`), finer points than the acceptance check tests.

**Stepping-up path:** run 9557c08d with `playbook.test_break_draft`. The draft and the first fix were spoiled after they were written, both checks failed (exit 2), the third round went to `orchestra-draft-strong` on Opus 5.5, and the record shows `stepped_up: true` with `rounds_log` = fix, then step_up. The step-up removed the planted syntax error in one edit, which revealed a wrong expected value in the drafter's own tests (`a*{2}`), and with no rounds left the run ended as a failure ("check still failing after 2 fix rounds"). The path works; this run did not pass acceptance.

**Second rules file, end to end:** `bench/tests-gguf-utility/rules.md`, the same playbook used to *write tests* for `gguf-py/gguf/utility.py` (session aec469f9). The tests exist and pass, the source is unchanged, and it cost $0.6690. No change to the playbook was needed.

**What went wrong on the way, and was fixed:**
- **v1** (d7067d61, $1.10, pass): two Opus reviews at about $0.21 each, the second finding only finer points. So `playbook.max_reviews` now defaults to 1, and the reviewer is asked for at most 6 issues of at most 60 words.
- **v2** (dfb31af0 and 49f3fad3, $0.46 each, **fail**): the main model started the inventory agent *in the background*. Its result came back empty, the drafter worked without an inventory, and the agent's later completion started a new turn. That ended the skill's permission grant, so the check script needed an approval nobody could give in `-p` mode. Now the hook forces `run_in_background: false` on playbook agents and never moves on from an empty result. These records are kept under the separate task names `port-regex-partial-v1` and `-v2`.

## Task 06: the controller

No new documentation needed: the controller is arithmetic over Orchestra's own records (`scripts/orchestra_core/controller.py`) and makes no model calls.

### How it is built

- **The thresholds file** is `<data>/settings.json`, the user layer of the settings Orchestra already had: it can hold every number the parts decide by (`gate.read_min_bytes`, `gate.quiet_start_reads`, `digest.min_file_lines`, `read_directly`, `filter.noisy_commands`, `filter.min_output_lines` and the rest). `<project>/.claude/orchestra.json` overrides it per project, and `ORCHESTRA=on|off` overrides both. `/orchestra:status` now prints the thresholds in force, with where each comes from, and every file marked "read directly" (by hand, or automatically after repeated re-reads).
- **`/orchestra:tune`** reads `events.jsonl`, the run records and Claude Code's transcripts, and prints proposals with their evidence:
  - **Digest's smallest file:** one case per Digest answer. Digest's cost is the reader sub-agent's cost from its transcript, plus the answer's tokens written to the main model's cache, plus the whole direct-read cost again if the file was then read in full anyway. The direct read is estimated as the file's bytes ÷ 3.5 tokens, written once to the main model's 1-hour cache. Raise the threshold to the top of a size band where Digest lost in at least two thirds of 5+ cases (a band ends just past a loss, so it never stretches over large files where Digest wins). Lower it only from cases measured below the threshold where Digest won in 80%+ of 5+.
  - **Read gate:** if the file was read whole anyway after two thirds or more of 5+ stops, raise the threshold above the largest such file.
  - **Output filter:** if half or more of 5+ summaries were followed by a full read of the saved log in the same session (now logged), double the minimum. A command not on the noisy list that printed 200+ lines 5+ times (now logged) is proposed for the list.
  - **Quiet start:** no rule yet, and it says so.
  - It also lists each task's on/off comparison and whether the difference is beyond the spread.
- **Too little evidence:** each rule says how many cases it has and how many it needs (`tune.min_runs`, 5), and proposes nothing.
- **`/orchestra:tune --apply`** writes the proposals into the thresholds file and keeps the previous file (`settings.json.before-tune`, or a marker if there was none). **`/orchestra:tune --undo`** puts it back byte for byte, or removes the file if there was none. The one automatic change remains marking a re-read file "read directly" (Task 03).
- **`/orchestra:why`** explains this session's latest Gatekeeper and Digest decisions in plain words (what was compared with what). Older events that did not log the gate's threshold are explained with today's setting, and say so.
- New in the decision log for this: file size and tool-call id on Digest misses and answers, reads of saved filter logs, long output from unlisted commands, and the threshold and read count on gate stops. Every event now carries the project path. Older Digest answers without a tool-call id are matched to their reader when a session has exactly one Digest answer and one reader.
- The other skills' `allowed-tools` were narrowed from `Bash(python3 *)` to the one script they run.

### Check results

- **Unit tests** with made-up records (`tests/test_controller.py`, 10 tests): too little evidence (3 answers, 5 needed: nothing proposed, and it says so); small files losing (raise 200 → 400, "6 of 6"); a re-read counted as a loss; no change when Digest wins; the gate raised when it is always overridden; a command kind added; the filter minimum raised; apply/undo with and without an existing file; applied values load as valid settings. 88 tests pass in all.
- **Against the real records from Tasks 03 to 05:** no change proposed. Digest has 9 answers with size and cost (4,160, 204 and 42-line files), all cheaper than an estimated direct read, so there is no band where it loses. Lowering its threshold would need 5 cases measured below 200 lines; there are 2. The read gate and the output filter each have 1 case, against 5 needed. **So far no number of runs has been enough to propose anything under the default rules.** With `tune.min_runs` set to 2 (on a copy of the records), it proposes lowering Digest's smallest file from 200 to 40 lines on 2 of 2 wins. That is too thin to act on, and it is not applied to the real thresholds.
- **Apply, then undo:** on a copy of the real records with an existing thresholds file, the SHA-256 before apply and after undo is the same (`b2d5f3ae…`). The apply did write `digest.min_file_lines: 50` in between (that run predates the round-down fix to 40).
- `/orchestra:status`, `/orchestra:tune` and `/orchestra:why` run through Claude Code with the narrowed grants and no permission prompts.

## Task 08: measure and report

No new documentation needed. The result is in `REPORT.md`; the tables come from `python3 bench/report.py`.

- **New short task** `bench/short-weight-notation/` (one function in `gguf-py/gguf/utility.py`). Its check was written first and proved before any run: it fails on the pristine copy and passes on a reference change. `bench/run.sh` now reads extra allowed tools from a task's `tools.txt`.
- **Per-part switches** `digest.enabled` and `gatekeeper.enabled`, so the long task could be run one part at a time (`bench/port-regex-partial/run.sh tiered-only|digest-only|gatekeeper-only`). Tested in `test_gate.py` and `test_digest.py`. 90 tests pass.
- **Runs added:** short ×2 each way, medium on ×1 (making 2), and the three single-part runs of the long task. All passed.
- **Finding:** in all 12 real runs, Digest was never asked, and Gatekeeper never stopped a read or replaced output. The saving on the long task (−21%) is the tiered agents alone. The single-part runs agree: tiered only $0.71, Digest only $1.06, Gatekeeper only $0.94, off $0.97 / $1.03.
- **Controller fix found by these runs:** the gatekeeper-only run printed long output with `cat`, which the log counts as "long output from an unlisted command". File viewers (`cat`, `head`, `sed`, `grep`, `git` and others) are now never proposed for the noisy list: their output is what the model asked for.
- **Quality note:** one of the two recorded playbook ports lacks `re.ASCII`, which both direct ports have. The reviewer flagged it, but no fix round was left. The hidden check does not test it.

## 0.2.0: the build playbook

Asked for so that another project's skill (Sovereign's release skill) can run the playbook unattended for a real change: a GitHub issue touching several Swift files and docs, checked with `swift build --explicit-target-dependency-import-check error && swift test`.

- **A model can start it.** `/orchestra:port` keeps `disable-model-invocation: true`; the new `/orchestra:build` has no such line, so the Skill tool can run it (skill `orchestra:build`, args `--rules <file> ...`). The skill body keeps the dispatcher rule.
- **Separate agents, not wider port agents.** `orchestra-build` (Sonnet 5.5), `orchestra-build-strong` (inherit) and `orchestra-build-review` (inherit) have Grep and Glob, because a change in place has to find callers, tests and docs, and their instructions are about the job and its rules rather than a source to match. The port agents and their measured runs are unchanged. The inventory agent is shared (Haiku 5.5); it now also reads a list of files.
- **No Bash for the drafters.** The check runs the build and tests and its failures, with the log's path, come back in the fix round. A drafter running `swift build` itself would compete with the check for the build folder and spend Sonnet turns waiting.
- **Changes come from git.** At the start the run records `HEAD` and a hash of every file that already differed from it. Changed files are those that differ now and not exactly as they did then. So a caller's own earlier edits are left out unless the run touches them again, and the rules file is never counted.
- **Long checks.** The Bash tool stops a command after 10 minutes at most. The check now runs in a detached runner. `playbook_check.py` waits up to `playbook.check_wait_s` (480 s); if the runner has not finished, it says so and the dispatcher runs the same command again, which waits on the same runner. Each command is stopped after `playbook.check_timeout_s` (1800 s, or `--check-timeout`). Port runs use the same runner.
- **One folder per run.** A session may run several builds in a row (one per issue), so each run has its own folder (`playbook/<session>/<run id>/`), and the report's cost counts only calls and stage markers from the run's start.
- **The report is written by a script** (`orchestra.py playbook-report`), not by the dispatcher, so the caller can rely on its first line, `RESULT: pass|fail|stopped (budget)`. Port runs end with it too.

## 0.2.1: stage agents in the background

The first live run of `/orchestra:build` (Sovereign, in the Claude desktop app, 2026-12-13) stalled after the inventory. The pre-agent hook sets `run_in_background: false`, but that host ran the agent in the background anyway: the Agent tool returned `status: "async_launched"` with an `agentId`, and the post-agent hook saw no text and asked for a foreground call that the session could not make. The finished inventory reached the session only as a task notification, which no hook reads.

- **The result comes from `SubagentStop`.** Its payload carries `agent_id`, `agent_type` and `last_assistant_message`, the agent's final text. If a host leaves `last_assistant_message` out, the hook reads the last assistant text in `agent_transcript_path` instead. The other design was a step-result command that the caller passes the result to. It was not chosen, because the caller would have to copy a long inventory or review through a shell argument, and that spends the dear model's output tokens and can garble the text. The dispatcher's job also stays the same: relay one fixed command.
- **Matching.** When the post-agent hook sees `async_launched`, it records the `agentId` on the pending stage. `SubagentStop` ends the stage only for that agent. In the foreground, `SubagentStop` fires before the Agent tool returns, while the id is not yet known. So it only stashes the text, and the Agent result ends the stage, once. A stash is also used if the agent stops before the launch hook runs, or if a foreground result comes back empty.
- **`orchestra.py playbook-next --session <id>`** prints the next step, or says the agent is still running. If the stage agent stopped but the post-agent hook never ran, it finishes the stage from the stash. The dispatcher runs it after the completion notice.
- **No double start.** While a background stage agent runs, the pre-agent hook refuses another call to the playbook's agents.
- The skill's permission grant (see v2 above) may end when the notice starts a new turn. In that case `playbook-next` and the check need an approval in a session that asks for them.

