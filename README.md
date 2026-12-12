# Claude-DLC

My custom [Claude Code](https://claude.com/claude-code) skills and plugins, kept in one place.

## Skills

Each folder under [Skills/](Skills/) is one skill: a `SKILL.md` plus the references, templates and scripts it uses.

| Skill | What it does |
| --- | --- |
| [create-project-structure](Skills/create-project-structure/) | Sets up and maintains a repository for agent-driven, docs-first development: a four-layer architecture (Infrastructure, Data, Business, Presentation) with a check that fails on upward dependencies, a network of `CLAUDE.md` files, docs split by kind and application, and a backlog kept in Jira. Modes: `create`, `update`, `sync`. |
| [create-mvvm-architecture](Skills/create-mvvm-architecture/) | Writes the rules for how a GUI app's UI is structured (feature modules with Views and ViewModels, a shared `styles` module, previews for every view, view-model tests) into a project's docs as ADRs, layer cards, `CLAUDE.md` rules and `DEVELOPER.md` recipes. Works with most UI frameworks. |
| [create-project-atlas](Skills/create-project-atlas/) | Builds one page, a Claude artifact, showing where a project stands against its goal, with its roadmap and every ticket in its GitHub Issues or Jira queue. Tests: `python3 tests/run.py` from the skill's folder. |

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
| [orchestra](Plugins/orchestra/) | Lowers the API bill for long coding work by moving reading and drafting onto cheaper Claude models, and measures the result in dollars. Version 0.1.0. See its [README](Plugins/orchestra/README.md). |

### Install a plugin

Each plugin folder is also a one-plugin marketplace. From a clone of this repository:

```bash
claude plugin marketplace add ./Plugins/orchestra
```

```bash
claude plugin install orchestra@orchestra-local --scope user
```

It loads from this folder, so after editing it run `claude plugin marketplace update orchestra-local` and start a new session.

## Layout

| Path | Holds |
| --- | --- |
| `Skills/` | One folder per skill |
| `Plugins/` | One folder per plugin, each with its own `.claude-plugin/` manifest |

## License

[MIT](LICENSE)
