# `atlas.json`: the project's settings

One JSON file beside the builder. Paths are relative to the repository's root (`--root`, default the current directory). Only `project` and `source` are required.

| Key | Default | What it sets |
|---|---|---|
| `project` | required | The project's name: the browser tab, the search description, the default line above the title |
| `title` | `"Project Atlas"` | The page's heading |
| `eyebrow` | the project's name | The small line above the heading, e.g. `"Acme · the backend"` |
| `page_title` | `"<project>: <title>"` | The browser tab's title |
| `one_liner` | from the spec | The sentence under the heading. Set it when the spec has no such section |
| `goal` | from the spec | The goal paragraph. Set it when the spec has no such section; never invent it |
| `docs.dir` | `""` | The folder that holds the documents |
| `docs.roadmap`, `docs.spec`, `docs.milestones` | `ROADMAP.md`, `SPEC.md`, `MILESTONES.md` | File names inside `docs.dir`. A missing file is skipped. `""` turns one off |
| `docs.one_liner_heading`, `docs.goal_heading` | `One-liner`, `The destination` | The spec headings whose first paragraph is the one-liner and the goal |
| `links.blob_base` | none | Where a document's relative link points, e.g. `https://github.com/acme/acme/blob/main/`. Without it, relative links are plain text |
| `source` | required | The tracker: see below |
| `merges.repo` | none | A GitHub repository (`owner/name`) whose merged pull requests say which branch shipped what. Leave it out and finished work is not grouped by branch |
| `release_pattern` | `^v?(\d+)\.(\d+)(?:\.(\d+))?$` | What makes a group's name a release version |
| `ungrouped` | `"No release"` | The name shown for tickets with no group |
| `roadmap.release_level` | `3` | The heading level of a release in the roadmap |
| `roadmap.feature_code` | `^([A-Z]{1,3}\d+[a-z]?)\s—\s(.*)$` | How a feature's code is split from its title (two groups: code, title) |
| `roadmap.sections` | `{"maintenance": "Maintenance", "ideas": "Ideas", "non_goals": "Non-goals"}` | The roadmap's headings for those three sections |
| `maintenance.prefix` | `"Maintenance"` | A group whose name starts with this is maintenance |
| `maintenance.blurb` | `"Upkeep outside any release."` | The Maintenance section's sentence (the roadmap's Maintenance paragraphs follow it) |
| `maintenance.in_path` | `false` | Whether maintenance is the first step of the path to the goal |
| `maintenance.path_title`, `maintenance.path_tag` | `Maintenance`, `upkeep outside any release` | That step's words |
| `path.last_item_is_goal` | `true` | Whether the roadmap's last undesigned item is drawn as the destination |
| `path.shipped_shown` | `3` | How many shipped releases the path keeps before folding the older ones into one step |
| `sections.<id>.title`, `sections.<id>.blurb` | see the page reference | Rename a section or reword its sentence. Ids: `completed`, `current`, `planned`, `future`, `maintenance` |
| `sections.hide` | `[]` | Section ids to leave out |
| `card_rows` | `6` | How many groups a home-page card lists |
| `panels` | none for GitHub; Description, Acceptance criteria, Constraints, Notes for Jira | Ticket-body headings to draw as coloured panels: `{"Description": "note", "Acceptance criteria": "tip", "Constraints": "warn", "Notes": "imp"}`. `{}` turns it off |
| `theme` | `"dark"` | `"dark"` or `"light"` |
| `colors` | none | Overrides for the stylesheet's variables, e.g. `{"accent": "#e0a030", "paper": "#0e0f12"}`. Names: `paper`, `surface`, `ink`, `muted`, `rule`, `accent`, `accent-soft`, `done`, `open`, `idea`, `ready`, `blocked`, `decide`, `prog` (each with a `-soft` background), `imp` |
| `fonts` | `true` | `false` drops the Google Fonts request; the system fallbacks are used |
| `search_description` | generated | The text the artifact is found by |
| `artifact.url`, `artifact.slug` | none | Where the page is published. The builder does not read them; they are the project's record |

## `source`

**GitHub Issues**

```json
{"kind": "github", "repo": "acme/acme"}
```

Optional: `name` (how the tracker is named on the page, default `GitHub`), and `labels` when the project's label names differ:

```json
"labels": {"in_progress": "in-progress", "needs_decision": "needs-decision", "split_first": "split-first",
           "cancelled": "cancelled", "type_prefix": "type:", "priorities": ["p1", "p2", "p3"]}
```

**Jira**

```json
{"kind": "jira", "site": "acme.atlassian.net"}
```

Optional: `name` (default `Jira`), `labels` (the same names, without `type_prefix` and `priorities`), `blocks_link` (the link type that gates, default `Blocks`), `quiet_priorities` (priority names not worth showing, default `["Medium"]`), `key_pattern` (default any `ABC-123`; set it to the project's own, e.g. `ACM-\\d+`, when other keys appear in text).

## Customising beyond the settings

When no setting covers a request (a new part on the home page, a different order of its parts, a sixth section), change the project's copy of the builder, keep `references/page.md`'s description true in the project's own docs, rebuild, look, publish. If the change would suit every project, it belongs in this skill's `assets/atlas/` too, with a test in `tests/run.py`.
