# Orchestra

Orchestra is a Claude Code plugin that lowers the API bill for long coding work. It moves reading and drafting onto cheaper Claude models, keeps bulky content out of the main conversation, and measures the result in dollars.

Status: version 0.1.3. The ledger works; the saving parts are not built yet.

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
| `/orchestra:settings` | A settings page (in the browser pane) with every setting, grouped, to change and save for all projects or this project; see [Settings](#settings) |
| `/orchestra:status` | Version, whether Orchestra is on or off, the data folder, the thresholds in force, files marked "read directly" |
| `/orchestra:cost` | This session's cost so far, by model, by agent and by token kind |
| `/orchestra:record <task> <pass\|fail>` | Save this session as a measured run of a task, with its check result |
| `/orchestra:compare <task>` | The on and off runs of a task side by side, with the difference in dollars and percent |
| `/orchestra:port <source> <target> --rules <file>` | The staged playbook: inventory (Haiku 5.5), brief, draft (Sonnet 5.5), check, review (this session's model), fix, report. The rules file says what the job is (a port, writing tests, ...); see `bench/port-regex-partial/rules.md` and `bench/tests-gguf-utility/rules.md` |
| `/orchestra:tune [--apply \| --undo]` | Proposes threshold changes from the measured records, each with its evidence; `--apply` writes them, `--undo` puts the previous file back |
| `/orchestra:why` | Explains this session's latest read-gate, output-filter and Digest decisions |

Working in the background, with no command: **Digest** (the main model can ask a cheap reader one question about a large file; answers are cached by file content), the **read gate** (a whole read of a text file over 50 KB is stopped once, with a suggestion), and the **output filter** (long output from a successful build or test command is saved to a log and replaced by a summary; failing runs are never changed).

Every figure is computed from Claude Code's own session records and the prices in [config/rates.json](config/rates.json).

## Status line

Orchestra puts one word in Claude Code's status line, under the prompt:

| Shows | When |
| --- | --- |
| **Conductor** | Orchestra is on and the main session is working |
| **Reader**, **Drafter**, ... | One of Orchestra's agents is running; `Reader ×2` or `Reader, Drafter` when several run at once |
| **Skipped** | For about 10 seconds after Orchestra let through something it would otherwise handle: a large read the gate didn't stop (a second attempt, the session's quiet start, a file marked "read directly" or just edited), Digest turned down, or long output it didn't filter. Short output and small or non-text files don't count. |
| **Disabled** | Orchestra is off (`ORCHESTRA=off`, or `"enabled": false`) |
| **Error** | A hook failed in this session (see `hook-errors.log` in the data folder), the settings don't load, or the status line can't run Orchestra's helper |

The names are Orchestra's own and can be changed in the settings, for example `{"roles.draft": "Composer"}`:

| Setting | Role | Default name |
| --- | --- | --- |
| `roles.main` | the main session | Conductor |
| `roles.reader` | orchestra-digest | Reader |
| `roles.deep_reader` | orchestra-digest-deep | Senior Reader |
| `roles.inventory` | orchestra-inventory | Inventory |
| `roles.draft` | orchestra-draft | Drafter |
| `roles.strong_draft` | orchestra-draft-strong | Senior Drafter |
| `roles.review` | orchestra-review | Reviewer |

It comes from a small mod in `hooks/register.tsx`. The mod watches Orchestra's agent calls as they start and end, and asks `scripts/orchestra.py statusbar` for the rest every 5 seconds. It needs no setup and makes no model calls.

### Running cost in your own status line

To see the session's running cost instead, point your own `~/.claude/settings.json` at `statusline.py`:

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

`/orchestra:settings` opens a settings page with every setting in groups (switches, read gate, Digest, output filter, playbook, status line names, tuning): switches for on/off, number fields, model menus and text fields, each with what it does. In the desktop app it opens in Claude's browser pane; in a terminal, in your browser. Each setting shows its value in force and where it comes from. **Save to** picks the file for all projects or for this project. **Remove the … value** drops that file's own value, and **Save** writes every change at once. A value of the wrong kind, such as text in a number field, is refused, and nothing is saved. Changes apply on the next tool call; the status line picks up new names within 5 seconds. The two playbook model settings are shown for reference only, because the agent files pin those models. The page is served by `scripts/page_server.py`, which the mod starts on `127.0.0.1` at a random port, behind a random token; it saves through the same checks as `orchestra.py settings`, and stops by itself two minutes after the tab is closed. If the mod isn't loaded, the same command prints the settings as text.

Every setting, with its default and what it does, is in [config/settings.default.json](config/settings.default.json). You can also override them by hand with flat `{"key": value}` pairs in:

- `<data folder>/settings.json` for all projects
- `<project>/.claude/orchestra.json` for one project

## Layout

| Path | Holds |
| --- | --- |
| `.claude-plugin/plugin.json` | Plugin manifest |
| `.claude-plugin/marketplace.json` | Local marketplace entry for installing from this folder |
| `skills/` | Slash commands (`/orchestra:*`) and the skills that tell the main model when to use Digest |
| `agents/` | Sub-agents: digest reader, inventory, draft, review (Tasks 03, 05) |
| `hooks/` | Gatekeeper hooks (Task 04), and the mod (`register.tsx`): status line, and starting the settings page |
| `src/` | The mod's pure logic: `statusline.ts`, `settings.ts` |
| `scripts/` | Local scripts: settings, ledger, cache, controller, and the settings page's server. No model calls. |
| `assets/` | The settings page (`settings.html`). |
| `config/` | Default settings |
| `tests/` | Unit tests: `python3 -m unittest discover -s tests`; the mod's: `claude plugin test .` |
| `bench/` | Benchmark tasks on a pinned llama.cpp copy, with acceptance checks and `run.sh` to measure a run |
| `NOTES.md` | Build notes: what was read and decided |

Data (run records, digest cache, logs) lives outside the repository in Claude Code's plugin data folder, `~/.claude/plugins/data/orchestra-orchestra-local/`.
