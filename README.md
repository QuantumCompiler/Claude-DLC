# Claude-DLC

My custom [Claude Code](https://claude.com/claude-code) skills and plugins, kept in one place.

## Install everything

Orchestra and Foundry need Python 3.11 or later as `python3`; the installer says if yours is older.

From the root of a clone, `scripts/install.sh` does a fresh install into Claude Code:

```bash
scripts/install.sh --all
```

| Flag | Installs |
| --- | --- |
| `--skills` | Links every folder in `Skills/` into `~/.claude/skills` |
| `--plugins` | Adds each plugin in `Plugins/` (Orchestra, Atelier, Charter, Compass, Foundry) as a marketplace and installs it at user scope, Orchestra first |
| `--mcps` | Checks out any missing submodule in `MCP/`, then registers each server with Claude Code at user scope |
| `--all` | All three |
| `--dry-run` | Prints what would run and changes nothing |

With no flags it prints its help. Flags combine (`--skills --plugins`). Restart Claude Code afterwards.

- **Fresh** means each item is installed again from this clone, even if it came from somewhere else before. A marketplace that already reads from this clone is refreshed in place, so its installs at other scopes stay.
- **A real folder in `~/.claude/skills`** with a skill's name is moved to the Trash before the link replaces it.
- **Submodules already checked out** stay at the commit they're on. Only missing ones are checked out.
- **The MCP servers don't all install the same way:**
  - gitdiagram, mcp-for-blender, rea and superpowers are marketplaces themselves, installed like the plugins.
  - swiftlens and unity-mcp run from their submodules through `uvx`.
  - mcp-unity's server is built with `npm` and run with `node`.
  - AutoRAG's engine is installed from npm, and it's registered only once `autorag lite init` has built its index.
  - Both Unity servers also need their package added inside each Unity project. The script prints where it is.
- **A new folder in `MCP/`** needs either a `.claude-plugin/marketplace.json` or its own case in the script. Without one, the script reports it.

## Skills

Each folder under [Skills/](Skills/) is one skill: a `SKILL.md` plus the references, templates and scripts it uses.

| Skill | What it does |
| --- | --- |
| [create-project-structure](Skills/create-project-structure/) | Sets up and maintains a repository for agent-driven, docs-first development: a four-layer architecture (Infrastructure, Data, Business, Presentation) with a check that fails on upward dependencies, a network of `CLAUDE.md` files, docs split by kind and application, and a backlog kept in Jira. Modes: `create`, `update`, `sync`. |
| [create-mvvm-architecture](Skills/create-mvvm-architecture/) | Writes the rules for how a GUI app's UI is structured (feature modules with Views and ViewModels, a shared `styles` module, previews for every view, view-model tests) into a project's docs as ADRs, layer cards, `CLAUDE.md` rules and `DEVELOPER.md` recipes. Works with most UI frameworks. |

`create-mvvm-architecture` works best in a project set up by `create-project-structure`, and the two refer to each other by name.

### Install the skills

Claude Code loads personal skills from `~/.claude/skills/<name>/`. Each skill is installed as a symlink to its folder in this repository, so this repository is the only copy and an edit here takes effect in the next session.

From the root of a clone, link every skill:

```bash
for s in Skills/*/; do n=$(basename "$s"); ln -sfn "$PWD/Skills/$n" ~/.claude/skills/"$n"; done
```

Or link one:

```bash
ln -sfn "$PWD/Skills/create-project-structure" ~/.claude/skills/create-project-structure
```

`ln -sfn` replaces an existing link, so running it again is safe. It does not replace a real folder of the same name: it puts a stray link inside that folder instead. So move any copied skill out of `~/.claude/skills` first. Check the result with `ls -l ~/.claude/skills`: each skill should show as `<name> -> …/Skills/<name>`.

A few things follow from linking rather than copying:

- **Moving or renaming the clone breaks the links.** Run the loop again from the new location.
- **The checked-out branch is what every project gets.** A change on a branch is live everywhere until you switch back.
- **A new skill folder needs linking too.** Run the loop again after adding one.

To install without the repository, copy a skill folder into `~/.claude/skills/` instead (`cp -R Skills/<name> ~/.claude/skills/`).

Run a skill with `/<skill-name>`, or let Claude pick it up from its description.

## Plugins

| Plugin | What it does |
| --- | --- |
| [orchestra](Plugins/orchestra/) | Lowers the API bill for long coding work by moving reading and drafting onto cheaper Claude models, and measures the result in dollars. Shows the role running now in the status line; a settings page (`/orchestra:settings`). See its [README](Plugins/orchestra/README.md). |
| [charter](Plugins/charter/) | The Program Manager: tickets, releases and status. Builds a project's Project Atlas, one page published as a Claude artifact, from the project's own files or tracker. Commands: `/charter:create`, `/charter:run`, `/charter:info`. See its [README](Plugins/charter/README.md) and the [design](docs/project-atlas-design.md). |
| [compass](Plugins/compass/) | The Product Manager, on Orchestra: writes and reviews specs, proposes a strategy and roadmap, researches topics with sources and digests feedback files. Commands: `/compass:run`, `/compass:create`, `/compass:info`. See its [README](Plugins/compass/README.md). |
| [atelier](Plugins/atelier/) | The design persona: writes a ticket's `## Design` section, flows and interface wording, draws mockups to choose between and reviews usability on Orchestra, reports drift from Ink and gaps in its gallery, and gates UI code against Ink (`review_gate = "foundry <routine>\natelier ui-review"`). Commands: `/atelier:create`, `/atelier:design`, `/atelier:info`. See its [README](Plugins/atelier/README.md). |
| [foundry](Plugins/foundry/) | The engineering team, on Orchestra: implements and ports code with staged agents, and reviews your branch before you open a PR, or someone else's PR (GitHub) or MR (GitLab): a hunter picks review skills, reviewers investigate beyond the diff, and findings come back line by line as Critical, Medium or Low, in the session and the app, where you generate a report from your choices and export it as Markdown or post it as PR/MR comments. Commands: `/foundry:run`, `/foundry:create`, `/foundry:info`. Its web app has a home page with a search over everything and the reviews running now, an archive of every review with its findings, plan and report, a verdict and note on each finding and posting only the ones you add, routines and skills, creating new ones, a store of shared review skills and routines, and settings (with Git access tokens), and a status line. See its [README](Plugins/foundry/README.md). |

### Install a plugin

Each plugin folder is also a one-plugin marketplace named `<plugin>-local`. From a clone of this repository, for example:

```bash
claude plugin marketplace add ./Plugins/orchestra
```

```bash
claude plugin install orchestra@orchestra-local --scope user
```

The same two commands with `atelier`, `charter`, `compass` or `foundry` install the others (add Orchestra first). A plugin loads from its folder, so after editing it run `claude plugin marketplace update <plugin>-local` and start a new session.

## Layout

| Path | Holds |
| --- | --- |
| `Skills/` | One folder per skill |
| `Plugins/` | One folder per plugin, each with its own `.claude-plugin/` manifest |
| `MCP/` | Third-party MCP servers and plugins, as git submodules |
| `scripts/` | `install.sh` (fresh install), `add-submodule.sh`, `update-submodules.sh` |

## License

[MIT](LICENSE)
