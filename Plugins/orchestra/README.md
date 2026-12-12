# Orchestra

Orchestra is a Claude Code plugin that lowers the API bill for long coding work. It moves reading and drafting onto cheaper Claude models, keeps bulky content out of the main conversation, and measures the result in dollars.

Status: version 0.1.0. The ledger works; the saving parts are not built yet.

## Install locally

This folder is both the plugin and a one-plugin marketplace named `orchestra-local`. From this folder:

```bash
claude plugin marketplace add ./ --scope local
```

```bash
claude plugin install orchestra@orchestra-local --scope local
```

`--scope local` keeps it to this folder. Use `--scope user` to have it in every project. It loads in place, so edits take effect in the next session or after `/reload-plugins`.

For one session without installing:

```bash
claude --plugin-dir /path/to/Orchestra
```

## Commands

| Command | What it does |
| --- | --- |
| `/orchestra:status` | Version, whether Orchestra is on or off, the data folder, the thresholds in force, files marked "read directly" |
| `/orchestra:cost` | This session's cost so far, by model, by agent and by token kind |
| `/orchestra:record <task> <pass\|fail>` | Save this session as a measured run of a task, with its check result |
| `/orchestra:compare <task>` | The on and off runs of a task side by side, with the difference in dollars and percent |
| `/orchestra:port <source> <target> --rules <file>` | The staged playbook: inventory (Haiku 5.5), brief, draft (Sonnet 5.5), check, review (this session's model), fix, report. The rules file says what the job is (a port, writing tests, ...); see `bench/port-regex-partial/rules.md` and `bench/tests-gguf-utility/rules.md` |
| `/orchestra:tune [--apply \| --undo]` | Proposes threshold changes from the measured records, each with its evidence; `--apply` writes them, `--undo` puts the previous file back |
| `/orchestra:why` | Explains this session's latest read-gate, output-filter and Digest decisions |

Working in the background, with no command: **Digest** (the main model can ask a cheap reader one question about a large file; answers are cached by file content), the **read gate** (a whole read of a text file over 50 KB is stopped once, with a suggestion), and the **output filter** (long output from a successful build or test command is saved to a log and replaced by a summary; failing runs are never changed).

Every figure is computed from Claude Code's own session records and the prices in [config/rates.json](config/rates.json).

## Running cost in the status line

A plugin cannot supply a status line, so add it to your own `~/.claude/settings.json`:

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 /path/to/Orchestra/scripts/statusline.py"
  }
}
```

It shows, for example, `orchestra $0.3259 · 1 sub-agent`.

## Switch one part off

`digest.enabled` and `gatekeeper.enabled` (both `true` by default) turn Digest or Gatekeeper off on their own, in `<data folder>/settings.json` or `<project>/.claude/orchestra.json`. `/orchestra:status` shows every threshold in force and where it comes from. All settings, with their reasons, are in [config/settings.default.json](config/settings.default.json). The measured result is in [REPORT.md](REPORT.md).

## Switch it off

- For one session: start Claude Code with `ORCHESTRA=off` in the environment, for example `ORCHESTRA=off claude`.
- Until changed: put `{"enabled": false}` in `settings.json` in the data folder (`/orchestra:status` shows where it is).
- Completely: `claude plugin disable orchestra@orchestra-local --scope local`.

## Settings

Every setting, with its default and what it does, is in [config/settings.default.json](config/settings.default.json). Override them with flat `{"key": value}` pairs in:

- `<data folder>/settings.json` for all projects
- `<project>/.claude/orchestra.json` for one project

## Layout

| Path | Holds |
| --- | --- |
| `.claude-plugin/plugin.json` | Plugin manifest |
| `.claude-plugin/marketplace.json` | Local marketplace entry for installing from this folder |
| `skills/` | Slash commands (`/orchestra:*`) and the skills that tell the main model when to use Digest |
| `agents/` | Sub-agents: digest reader, inventory, draft, review (Tasks 03, 05) |
| `hooks/` | Gatekeeper hooks (Task 04) |
| `scripts/` | Local scripts: settings, ledger, cache, controller. No model calls. |
| `config/` | Default settings |
| `tests/` | Unit tests: `python3 -m unittest discover -s tests` |
| `bench/` | Benchmark tasks on a pinned llama.cpp copy, with acceptance checks and `run.sh` to measure a run |
| `NOTES.md` | Build notes: what was read and decided |

Data (run records, digest cache, logs) lives outside the repository in Claude Code's plugin data folder, `~/.claude/plugins/data/orchestra-orchestra-local/`.
