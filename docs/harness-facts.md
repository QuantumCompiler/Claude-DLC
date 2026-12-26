# Harness facts for the Orchestra Cost release

Ticket 62 (unit U1). Measured **2026-12-19** on **Claude Code 2.1.289** (`claude --version`), macOS, signed in with a
subscription (no `ANTHROPIC_API_KEY` set), model `haiku` (`claude-haiku-4-5`) for every experiment. Total spend on
experiments: well under $0.50.

Scratch files (probe plugin, HTTP listener) were kept outside the repository. Token counts below are input tokens of
all kinds (`input + cache_creation + cache_read`) from the `usage` object of `claude -p --output-format json`.

Two caveats that apply throughout:

- Haiku only caches prefixes above a minimum size, so small prompts show `cache_creation 0` even on a cold start.
  Compare **total input tokens**, not the cache split, unless a row says otherwise.
- Docs claims (marked *docs*) were read on 2026-12-19 from code.claude.com. The docs page for hooks was only partly
  read; the fields below are the ones that were read verbatim.

## Summary

| | Answer | Consequence |
| --- | --- | --- |
| (a) System prompt | `--system-prompt` **replaces** Claude Code's prompt; `--append-system-prompt` **adds**. An inline `--agents` definition used with `--agent` also replaces it (what Orchestra's runner already does). The big fixed cost is not the system prompt: it is **MCP tool definitions from connectors** (about 29k tokens here) and the **built-in tool list**. | `--strict-mcp-config` plus a short tool list gets a stage to about 3k tokens. The runner already passes both. |
| (b) 5-minute cache | **Yes.** `CLAUDE_CODE_PROMPT_CACHE_TTL=5m` or `FORCE_PROMPT_CACHING_5M=1` in the environment of `claude -p`. Default on a subscription is **1 hour**. | The 1-hour write is the expensive one. U6's "5-minute cache" is reachable without an API backend. |
| (c) Hooks | Five handler types: `command`, `http`, `mcp_tool`, `prompt`, `agent`. `register.tsx` **does** run inside the Claude Code process, **does** act on tool calls (deny or rewrite), and works under `claude -p --plugin-dir`. | U7 has a no-spawn option for both: `http` hooks and the in-process module. |
| (d) Agent SDK | The SDK **runs the same Claude Code binary** as a subprocess. It has a custom `systemPrompt` string, `tools`, `settingSources: []`, `strictMcpConfig`, `maxBudgetUsd`, per-step usage and `modelUsage`. It gives nothing the CLI flags do not. A truly smaller request needs the Messages API. | U6 can use the SDK or just `claude -p`; only the Messages API removes Claude Code's own tool schema and runtime. |

## (a) Can `claude -p` replace the system prompt, and which flags do which?

**Answer.** It can replace it. `--system-prompt <prompt>` replaces the default prompt. `--append-system-prompt <prompt>`
adds to it. `--bare` does not change the prompt; it removes hooks, CLAUDE.md discovery, plugin sync, auto-memory and
keychain/OAuth reads, and so needs `ANTHROPIC_API_KEY` (not tested here: no key was set and none was read).
`--exclude-dynamic-system-prompt-sections` only moves cwd/env/git sections into the first user message, and is ignored
with `--system-prompt`. `--tools ""` removes all built-in tools; `--tools "Read,Grep"` keeps only those.
`--strict-mcp-config` ignores every MCP server except `--mcp-config`. (`claude --help`, 2.1.289.)

**Experiments** (`claude -p "say ok" --model haiku --output-format json --no-session-persistence ...`, run from a
scratch directory; the session had the user's usual plugins and claude.ai connectors enabled):

| Flags added | Total input tokens |
| --- | --- |
| none (default prompt, all tools, connectors) | 34,029 |
| `--system-prompt "Reply with one word."` | 27,649 |
| `--system-prompt ... --tools ""` | 29,998 |
| `--append-system-prompt ... --tools ""` | 36,178 |
| `--system-prompt ... --tools "" --strict-mcp-config` | **518** |
| `--system-prompt ... --tools "" --strict-mcp-config --disable-slash-commands --setting-sources ""` | 521 |
| `--strict-mcp-config` only (default prompt, all tools) | 31,889 |
| `--strict-mcp-config --tools ""` (default prompt, no tools) | 6,693 |
| `--strict-mcp-config --tools "Read,Grep,Glob"` (default prompt) | 9,333 |
| `--system-prompt ... --strict-mcp-config --tools "Read,Grep,Glob"` | **3,161** |
| `--strict-mcp-config --tools "Read,Grep,Glob" --agents '{"s":{prompt:...}}' --agent s` (as `runner.py` does) | **3,162** |

What this shows:

1. Replacing the prompt saves about 6,200 tokens (9,333 vs 3,161), and `--append-system-prompt` saves nothing (it adds
   ~6k on top of the 30k).
2. An inline agent selected with `--agent` replaces the default prompt as well: its total (3,162) equals the
   `--system-prompt` run (3,161), not the default-prompt run. So `runner.py`'s stages are already on the short path.
3. The largest single item in this session was **MCP connector tool definitions, about 25–29k tokens**
   (31,889 → 6,693 with all other settings equal, minus tools). `--strict-mcp-config` removes it.
4. All built-in tools together cost about 25k tokens (31,889 vs 6,693); `Read,Grep,Glob` cost about 2.6k.
5. With `--system-prompt` and no tools, skills, settings and CLAUDE.md add almost nothing here (518 vs 521).

**Implication for the "46k of 53k is Claude Code" finding in `REPORT.md`.** That figure was for the *main* session,
which carries the default prompt, every built-in tool and whatever connectors are on. A staged `claude -p` that passes
`--strict-mcp-config` and a short `--tools` list was measured at about 3.2k here. A stage's remaining cost depends on
whether the user's connectors are loaded: **verify that every stage the runner starts passes `--strict-mcp-config`**
(the Foundry gate and Digest's reader may not).

## (b) Can a `claude -p` session choose a 5-minute cache write?

**Answer.** Yes. Set an environment variable for the `claude -p` process. Unset means automatic: *docs* say 1 hour on a
Claude subscription within its limits, 5 minutes on an API key, Bedrock, Vertex or Foundry. This machine got **1 hour**.

**Found by** `strings` on the 2.1.289 binary (variable names and help text), then tested. Each run used a unique
system prompt (a random nonce) so the write was cold. `usage.cache_creation` of the result:

| Environment | 5-minute tokens | 1-hour tokens |
| --- | --- | --- |
| none | 0 | 4,852 |
| `FORCE_PROMPT_CACHING_5M=1` | **4,848** | 0 |
| `CLAUDE_CODE_PROMPT_CACHE_TTL=5m` | **4,850** | 0 |
| `CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL=5m` alone | 0 | 4,851 (main conversation unaffected) |
| `ENABLE_PROMPT_CACHING_1H=0` | 0 | 4,848 (no effect on a subscription) |

- `CLAUDE_CODE_PROMPT_CACHE_TTL` (`5m` or `1h`) covers the main conversation of `-p`, "plus the helpers that run
  inline with it" (help text). `CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL` covers everything else, such as Agent-tool
  subagents. *Docs* also name settings `promptCacheTtl` and `subagentPromptCacheTtl` (not tested).
- For a playbook, set **both** variables in the environment `runner.py` passes to each stage, to be safe.
- A 5-minute write is cheaper to write and expires sooner. Whether it is cheaper overall depends on the gap between
  stages (stage calls minutes apart pay a fresh write either way). That is a question for ticket 64's measurement,
  not settled here. Cache-write rates are in `config/rates.json`.

## (c) Hook types besides `command`, and what `register.tsx` is

**Handler types** (*docs*, https://code.claude.com/docs/en/hooks, the "Hook handler fields" table):

| `type` | Does | Spawns a process |
| --- | --- | --- |
| `command` | runs a command (exec form when `args` is set) with the event JSON on stdin | yes |
| `http` | POSTs the event JSON to `url`; the response body uses the command hook's JSON output format | no |
| `mcp_tool` | calls `tool` on a configured MCP `server` | no (server may already run) |
| `prompt` | one model call that evaluates the event | no (a model call: costs money) |
| `agent` | a subagent with tools decides (marked experimental) | a model run: costs money |

Defaults: timeout 600 s for command, http and mcp_tool; 30 s prompt; 60 s agent. `if` takes one permission rule such
as `Bash(git *)` and only works on tool events. A timed-out `PreToolUse` hook does not block unless `onFailure:
"block"` (v2.1.295+, newer than this install). `mcp_tool` hooks are skipped at `SessionStart`. The per-event support
matrix was not read.

**Tested: `http`.** `claude -p ... --settings '{"hooks":{"PreToolUse":[{"matcher":"Read","hooks":[{"type":"http",
"url":"http://127.0.0.1:8765/h"}]}]}}'` with a 15-line Python listener. The listener logged one `PreToolUse Read`
request, so an `http` hook runs under `-p` with no process spawn. Not measured: latency per call.

**`register.tsx` runs inside the Claude Code process and can act on tool calls. Tested.** Evidence: the repo's three
`hooks/register.tsx` modules, the plugin-authoring skill's types and example, and this experiment. A throwaway plugin
(`.claude-plugin/plugin.json`, `hooks/hooks.json` = `{"modules":["./register.tsx"]}`, and a module with
`on('tool.call', { tool: 'Read' }, ($, e, next) => e.file_path.endsWith('secret.txt') ? { deny: '...' } : next(e))`)
was loaded with `claude -p --plugin-dir <dir>` (no hot-reload prompt needed under `-p`):

- `claude plugin validate <dir>` reported `hooks: tool.call{tool=Read}` and passed.
- Reading `ok.txt` returned its contents. Reading `secret.txt` returned the module's deny text as the tool's error.

So a module can deny a tool call, rewrite its input with `next({ ...e, ... })`, or act on the result after
`await next(e)`. It is JavaScript run by the engine, with no Python or other process spawn, and with only the `$`
interface (no Node, no DOM). It works in `claude -p` stages as well as the interactive app. Not measured: its
per-call time (it should be small, but U7's timing must show it). Not tested: whether the `$` interface can reach
the hub or a Python script cheaper than a spawn (`$.process` and `$.fs` exist in the types; the existing Orchestra
module already uses a Python spawn for status).

## (d) What the Agent SDK offers

*Docs* (https://code.claude.com/docs/en/agent-sdk/overview, `.../modifying-system-prompts`, `.../cost-tracking`,
`.../claude-code-features`), plus the CLI equivalents above. The SDK was not installed on this machine, so its option
names were read, not run (Python spellings are the snake_case of the TypeScript ones, inferred).

- **It is the same engine.** "A library that runs the Claude Code binary" as a subprocess (TypeScript bundles the
  binary; `pathToClaudeCodeExecutable` overrides). Anything it does costs what the equivalent `claude -p` flags cost.
- **System prompt:** `systemPrompt` (string, or an array with a cache boundary; Python `system_prompt`, or
  `{"type":"file","path":...}`). A string replaces the whole preset; omitted gives a minimal default prompt.
  `{type:"preset",preset:"claude_code",append,excludeDynamicSections}` keeps Claude Code's.
- **Tools:** `tools` (list of built-in names, or the preset; empty-list behaviour unread, but `--tools ""` was
  tested above and works), `disallowedTools` (a bare name removes the tool from context),
  `allowedTools` (**only auto-approves; does not restrict**), `skills: []` to disable skills.
- **Skip loading:** `settingSources: []` (no user/project/local settings, CLAUDE.md, skills, settings hooks),
  `strictMcpConfig: true`, `plugins` default `[]`, `mcpServers` default `{}`. Still read: managed policy,
  `~/.claude.json`, auto-memory (`autoMemoryEnabled: false`), claude.ai connectors (use `strictMcpConfig`).
- **Usage per call:** each `assistant` message carries `message.id` and `message.usage`; **parallel tool calls share an
  id with identical usage, so count each id once**; per-step `output_tokens` is a placeholder. The `result` message has
  `total_cost_usd` (client-side estimate), `usage` (top-level only) and `modelUsage` (subagent-inclusive, with
  `costUSD`, `cacheReadInputTokens`, `cacheCreationInputTokens`, `costBasis`). **Tested on the CLI:** with
  `--output-format stream-json --verbose` the stream has one `assistant` event per content block with the same
  id and usage (duplicates, as the docs warn), and a final `result` with `total_cost_usd` and `modelUsage`.
  The plain `--output-format json` result also has `modelUsage` and `usage.cache_creation` split by 5m/1h.
- **Budget:** `maxBudgetUsd` (`max_budget_usd`), result subtype `error_max_budget_usd`; the CLI has
  `--max-budget-usd` (tested only as listed in `--help`). It is a client-side estimate, so it can overshoot by one call.
- **Cache TTL:** through `env`/`options.env`, same variables as (b).
- **Fixed overhead of a minimal SDK stage:** equal to the `claude -p` rows in (a): about **3.2k tokens** with a custom
  prompt, `Read,Grep,Glob` and `strictMcpConfig`; about **0.5k** with no tools.
- **Not the SDK:** the Messages API (`anthropic` SDK) calls the model directly with no Claude Code binary, tools or
  runtime. Only that route gives a request containing nothing but your own prompt and tool schemas, and it needs
  `ANTHROPIC_API_KEY` (a subscription login does not work there). Not tested.

## What this allows or rules out

**U4, ticket 65 (budget, step-up pause, fix-round override): nothing is ruled out.** None of it depends on a harness
feature: it is `drive()` logic over costs already in each stage's `modelUsage`. Two options exist if the budget
should be enforced mid-stage: `--max-budget-usd` on each `claude -p`, which ends a stage with `error_max_budget_usd`
(the run then stops with outcome "budget"), but it is a client-side estimate. Pass the remaining budget to each stage.
Note that `total_cost_usd` is only known after a stage; a stage cannot be predicted before it starts.
Ticket 90 uses the flag on job pack agents: `--max-budget-usd <left / agents of the step running at once>`, only on a
run with a cap. It is a client-side estimate and has **not been tested against a paid run**; the cap itself is kept by
Orchestra, which prices the finished attempts before each agent starts. A run can overshoot by the agents already
running. An unknown cost (no readable transcript, or prices that cannot be read) stops a capped run.

**U6, ticket 67 (`api` backend for read-only stages): not ruled out, but its premise changes.** (1) "A short fixed
system prompt, only that stage's tools" is **already what the `claude-p` backend does** (about 3.2k tokens, see (a)).
The 46k figure applies to the main session. The `api` backend can save only the remaining ~3k tokens and the
Claude Code runtime, so the expected benefit is much smaller than the ticket assumes, and the bench with U3's overhead
split (ticket 64) should decide. (2) The "5-minute cache" does **not** need an API backend: set
`CLAUDE_CODE_PROMPT_CACHE_TTL=5m` on `claude-p` stages (a cheap change worth its own ticket or an addition to 64).
(3) The Agent SDK is **not** a way around Claude Code (it runs the binary), so the `api` backend means the Messages
API with `ANTHROPIC_API_KEY`: a separate billing path from the subscription the stages use now. The ticket already
requires the key to come from the environment only and to fall back. The cost basis differs (list price against
subscription), so a bench of `claude-p` against `api` is not like for like unless the user says so. Because the
ticket's wording ("or the Agent SDK") is then moot, the conductor should ask the user whether U6 is still wanted
as written, before ticket 67 is changed. Also check first that every `claude-p` stage already passes
`--strict-mcp-config`: if the Foundry gate does not, that alone may be most of the 46k.

**U7, ticket 68 (cheaper hook dispatcher): not ruled out; two cheaper options exist and both were shown to work.**
(1) `http` hooks: no process spawn, tested under `-p`; the hub (`engine.json`) would need to answer HTTP, which a
50 ms fallback to `hook.py` cannot do by itself, because no fallback to a local script is documented for an `http` hook (the docs
read only mention `onFailure: "continue"` or `"block"`; what a refused connection does was not tested). (2) An in-process `register.tsx` `tool.call` hook:
tested, no spawn, works in `-p`; it can call the hub or a script through `$`. But it changes only tool-call hooks.
`SessionStart`, `UserPromptSubmit` and `SubagentStop` hooks would stay as command hooks (or follow the same module,
if the `$` API has those events; not checked). The ticket's chosen design (a thin client that forwards to the hub
and falls back to `hook.py`) remains possible with either. Measure first, as the ticket says.

## Open points and what was not tested

- `--bare` (needs an API key; not set here, and none was read).
- Latency of an `http` hook and of an in-process module per tool call (U7's job).
- Whether Orchestra's other stage runners (Foundry's gate, Digest's reader) pass `--strict-mcp-config`.
- The hooks page's per-event matrix and the `agent` hook's fields; the SDK's Python option spellings; an SDK install.
- Whether 5-minute writes lower the cost of a whole playbook (needs ticket 64's repeated runs).
