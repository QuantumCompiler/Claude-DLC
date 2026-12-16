# Design: Project Atlas, the skill grown into a plugin

Status: decided, 2026-12-15. The user's decisions are recorded [at the end](#decisions).

## Goal

One plugin that gives any project what Sovereign has: the repository holds the truth (tickets, releases, roadmap), a
build turns it into the **Project Atlas** page, and that page is the project's Claude artifact, kept in step by a gate
that refuses to publish a stale copy. Every project's atlas is listed in one **Library**, made to be opened on a
phone.

## What exists today

### Sovereign, the reference

| Part | Where | Note |
| --- | --- | --- |
| Queue | `lib/documentation/backlog/tickets/<n>.md` and `releases.md` | Front-matter header per ticket; the only authority on state, order and gates |
| Queue tool | `lib/scripts/backlog/backlog.py` | `list`, `show`, `ready`, `next`, `new`, `check`; never writes |
| Documents | `ROADMAP.md`, `SPEC.md`, `MILESTONES.md` | The release stories, the goal, what shipped |
| Builder | `lib/scripts/roadmap-artifact/{build,tickets}.py`, `style.css`, `test_atlas.py` | No network: files, git tags and merge commits |
| Gate | `lib/scripts/roadmap-artifact/publish_gate.py` | Refuses a detached, upstream-less or behind checkout, a changed builder, or a failed build |
| Output, committed | `lib/documentation/atlas/index.html` and `tickets/` | 154 files, 40.8 MiB; `search.json` alone is 13.8 MiB |
| Artifact | [Sovereign AI Project Atlas](https://claude.ai/artifact/S18PchhKMy5AuK1bEwcDZD) | The same files, private to the user |

The loop works like this. A session changes a ticket, `releases.md` or the roadmap. The rule in `CLAUDE.md` has it run
the gate, which builds into the repository's folder. The session then publishes that folder with the artifact tools and
commits it. No CI publisher exists, and none is possible: publishing needs a signed-in session's artifact tools.

### The skill, `Skills/create-project-atlas`

A generic copy of that design: a procedure, three reference files and a builder (`assets/atlas/`) that each project
copies. Its tests pass today. It is not a superset of Sovereign's builder:

- It reads **GitHub Issues or Jira only**. It cannot read ticket files, so it cannot build Sovereign's atlas.
- It has no `releases.md`, no "a version is released when it is tagged", no In review stage and no release pull
  request lines.
- It has no publish gate.
- Each project gets its own copy of the builder, so a design change has to be carried into every copy by hand.

## The plugin

```
Plugins/project-atlas/
  .claude-plugin/{plugin.json,marketplace.json}
  skills/
    create/     SKILL.md + references/   (visible)
    info/       SKILL.md                 (visible)
    publish/    SKILL.md + references/   (visible)
    backlog/    SKILL.md                 (hidden: read and change the queue)
  hooks/{hooks.json,register.tsx}        the button above the prompt
  scripts/atlas.py                       one entry point: build, check, gate, queue, serve, status
  scripts/atlas_core/                    config, sources (files, github, jira), backlog, model, render, gate, plan
  assets/style.css
  tests/
```

Python 3, standard library only. The name is **Project Atlas**; the id and folder are `project-atlas`.

### The builder lives in the plugin

A project holds its data and one config file, not a builder. A design change is made once, in Claude-DLC, and every
atlas gets it at its next build. Two guards stop an old installed plugin from undoing a newer page:

- `atlas.json` names the oldest plugin version that may build it (`requires`);
- every build records the plugin version and the commit it was built from, and the gate refuses to go backwards.

The cost: a machine without the plugin cannot rebuild the atlas, and a project can no longer change the page's design in
its own branch. Sovereign does that today (design work rides the open release branch), so that rule changes at cutover.

## Where the data lives

### Config: `.claude/project-atlas/atlas.json`

One fixed place, so every command finds it with no argument. Paths are from the repository root. It keeps the skill's
keys ([settings reference](../Skills/create-project-atlas/references/settings.md)) and adds:

```json
{
  "schema": 1,
  "requires": "1.0.0",
  "project": "Sovereign",
  "title": "Sovereign AI Project Atlas",
  "out": "lib/documentation/atlas",
  "docs": {"dir": "lib/documentation/assistant/engine"},
  "source": {"kind": "files", "dir": "lib/documentation/backlog"},
  "releases": {"shipped_by": "tag", "tag_pattern": "v{version}", "main": "main"},
  "gate": {"clean": [".claude/project-atlas"]},
  "artifact": {"url": "https://claude.ai/artifact/...", "slug": "..."}
}
```

`shipped_by` is `tag` (Sovereign's rule) or `closed` (every ticket in the release is closed, the skill's rule).

### The queue: `files`, the default

Sovereign's format, adopted as it is, so its 979 ticket files move over unedited.

| Ticket header key | Value |
| --- | --- |
| `number` | Matches the file name `tickets/<n>.md`; never reused |
| `title` | JSON-quoted plain text |
| `type` | `story`, `task`, `bug` |
| `priority` | `p1`, `p2`, `p3`; build order is priority, then number |
| `release` | A section title in `releases.md` |
| `state` | `open`, `closed`, `cancelled` |
| `flags` | `in-progress`, `in-review`, `needs-decision`, `split-first` |
| `blocked_by`, `parent` | Ticket numbers |
| `created`, `closed` | Dates |

The body is markdown in the callout layout; `## Comments` holds comments. A ticket body in the callout layout (a
`> [!NOTE]`-style callout, with `## Description` and `## Acceptance criteria`) is split as the reference atlas splits it:
the lead paragraph, "What done looks like", "All criteria", Constraints, Approach, Decisions and Comments panels under the
six chips; any other body is split by its headings. `releases.md` has one `## <title>` section per
release: `state:`, optional `pr:` and `pr-status:`, then the story. Maintenance is a release whose title starts with
the configured prefix. `atlas.py check` validates all of it, as `backlog.py check` does, and a build stops when it
fails.

`github` and `jira` stay as sources, unchanged from the skill. With them the tracker is the authority and the repository
holds only the built copy. All three produce one model, so the page does not differ by source.

### The output

`out/index.html` and `out/tickets/`, committed, never edited by hand, as today.

## Publishing and the gate

The skill does the publishing, because only a session can call the artifact tools. A script decides everything else.

1. `git pull --ff-only`.
2. `atlas.py gate --live <built-files.json read from the artifact>`. It refuses, with one `refuse:` line, when:
   - HEAD is detached or has no upstream, or the upstream cannot be fetched;
   - the checkout is behind its upstream;
   - anything under `gate.clean` differs from HEAD;
   - the installed plugin is older than `requires`, or than the version that built the live page;
   - **the live page was built from a commit that is not an ancestor of HEAD** (new: Sovereign's gate lets a branch
     that lacks another branch's tickets overwrite the newer page; `--diverged` overrides after the user says so);
   - the build fails or prints `CHECKS FAILED`.
3. `atlas.py plan` compares the built folder's hashes with `list_files` and prints the files to send and to remove.
4. `publish_files` with exactly those, into the same artifact. On a version conflict: rebuild, plan again, publish.
5. `atlas.py published <version>` records what went out (in the plugin's data folder), for `status`.
6. Commit the built folder when the project's own rule says to.

**Size limits.** One publish call takes 256 files, 64 MiB in all and 32 MiB a file. Sovereign is at 154 files and
40.8 MiB, so a full publish still fits, but not for long. `plan` sends only what changed and splits a large first
publish over several calls. After the migration, `search.json` is split into shards before it nears 32 MiB.

**The first publish** creates the artifact, private to the user, and writes its link and slug into `atlas.json`. Sharing
stays the user's, and the skill says first that the page holds every ticket's text.

**Keeping in step** stays a rule, not an automation: `create` writes the upkeep rule into the project's `CLAUDE.md`
(change a ticket, a release or the roadmap: run `/project-atlas:publish` in the same pass). Nothing publishes on its
own. `atlas.py status` compares a hash of the sources with what was last published, so staleness is visible.

## The three commands

Following [plugin-commands-design](plugin-commands-design.md): thin routers, a capability table each, the question tool
when run bare.

| Command | Capabilities | Bare |
| --- | --- | --- |
| `/project-atlas:create` | A new atlas for this project (ground, settle, scaffold the queue if there is none, first build, first publish, upkeep rule); adopt an existing atlas; add or change a ticket or release; change settings | Asks which; in a project with no atlas, goes straight to making one |
| `/project-atlas:publish` | Pull, gate, build, publish; `build` (preview only); `status` (what is stale); answer the artifact's comments | Asks: publish now, build and preview, or show what is stale |
| `/project-atlas:info` | The artifact link and the local preview address; on request, counts and staleness | Prints the addresses, ends |

The verb is `publish` because that is the step that makes the atlas true for the person reading it. Building is a part of
it. The hidden `backlog` skill lets the model answer "what is next?" and write tickets without a menu entry.

`info` gives the artifact link for the phone (the user signed in to claude.ai) and a `127.0.0.1` preview of the built
folder for this computer. There is no phone listener and no separate app: **the atlas is the app**.

## The Library

One place that lists every project's atlas made with the plugin, opened mainly on the user's phone.

### A Library artifact, not a served page

| | A Library artifact (chosen) | A page the plugin serves with phone access, as Orchestra and Counsel Review do |
| --- | --- | --- |
| On the phone | The Claude app or claude.ai, anywhere, signed in | A browser on the same network or tailnet, behind a sign-in code |
| Needs the computer | No | Yes: awake, with the server running |
| Figures | As of each project's last publish, like the atlases they link to | As of now |
| Code | One page and a few database rows | A server, a phone listener, a sign-in page |

The atlases are artifacts, so a list of them is only as useful as it is reachable where they are. Fresher figures would
not help: the atlas a row opens is the published one.

### The page

A private artifact titled **Project Atlas Library**, in the atlas's look, laid out for a phone first. One card per
project: its name, a link to its atlas, what is being built, what needs the user, tickets closed of all, and when it was
published. Cards that need the user come first, then the latest published. An empty Library says how to add one.

### Where the list is kept

In the Library artifact's own database (the `db` capability): one row per project, `atlases/<id>`, written with
`db_write`. The page reads the rows live, so adding a project never republishes the page and two projects publishing at
once cannot overwrite each other. `<id>` comes from the repository's remote (`owner-name`), or from `project` in
`atlas.json` when there is none.

```json
{"name": "Sovereign", "url": "https://claude.ai/artifact/...", "published": "2026-12-15T18:00:00Z",
 "closed": 800, "total": 979, "building": "v0.5.0", "needs_you": 2}
```

The only thing kept outside it is which artifact is the Library: `library.json` in the plugin's data folder. A new
computer finds it by its title with `list_artifacts`, and makes one only when there is none.

### How an atlas joins

- **`create`** adds the row after the first publish, making the Library first if the user has none. Adopting an existing
  atlas adds it the same way.
- **`publish`** writes the row again after every publish, from `atlas.py entry`, so the figures match the atlas. It also
  republishes the Library's page when the plugin carries a newer one.
- **Removing** a project is a capability of `create`. It deletes the row, never the atlas.

A Library that cannot be written never fails a publish: the skill says so and the next publish writes the row.
`info` prints the Library's link with the project's own.

## The mod and MCP

- **Button.** `◆ Atlas` in the shared row above the prompt, only in a repository with an `atlas.json`. It opens the
  local preview in the browser pane without the model, and reads `◆ Atlas · stale` when `status` says so.
- **The row needs work.** Orchestra's mod renders the row and names counsel-review by hand, so a third button needs
  both mods to change. That belongs in `Ink/mod`, which the Ink design plans and does not yet exist. Until then the
  change is a small one in Orchestra's and Counsel Review's mods, done by their sessions.
- **No MCP server in the first version.** The skills call `atlas.py`, and publishing has to go through the artifact
  tools whatever the client is.

## The design scheme

"This design scheme" is taken to mean the atlas as it looks and behaves now: the frame, home card and tiles, section
indexes, boards, the ticket view, the colours, and the sizes it is checked at. [design.md](../Skills/create-project-atlas/references/design.md)
and [page.md](../Skills/create-project-atlas/references/page.md) move into the plugin and stay the specification.

**It keeps its own look.** The page is a self-contained document, not a plugin app: it stays Python-built HTML with no
React and no build step in a project. Its colours live in one token block in `assets/style.css`.

One thing to weigh: Sovereign's stylesheet says its colours are those counsel-review's and Orchestra's apps shared.
Orchestra has since moved to Ink (violet accent), so keeping the atlas as it is means it no longer matches. It can
move later as an Ink brand. Ink's brands may only override tokens Ink already has, so the atlas's orange, yellow and
pink would have to be added to Ink first. Doing that now would also change the page during the migration and spoil the
comparison that proves it lost nothing.

Every design change is still carried across the whole page and checked at 1440 × 900, then the iPhone Duo open both
ways, then iPhone.

## Moving Sovereign onto the plugin

A separate task in Sovereign, after the plugin passes the comparison, **between releases**, on the user's yes.

1. **Compare.** Build a clean Sovereign checkout with both builders, the same day. Differences are limited to the
   recorded version and commit, or are fixed in the plugin first.
2. **Add** `.claude/project-atlas/atlas.json` with the existing artifact's slug and `out`.
3. **Repoint** the rules: the root and engine `CLAUDE.md`, the backlog README, the release and backlog skills.
4. **Remove** `lib/scripts/roadmap-artifact/` and its CI step (CI keeps `backlog.py check`). `backlog.py` stays.
5. **Publish** into the same artifact: same link, same ticket addresses, earlier versions still in its history.

Ticket files, documents and the artifact are never rewritten. To go back, revert the commit and publish with the old
builder.

## The existing skill

It becomes `/project-atlas:create`, and is deleted when the plugin ships (step 4), with no pointer left behind:
`Skills/create-project-atlas`, its link in `~/.claude/skills`, its row in `projects.md`, its line in the README, and its
part of the `skill` routine. Until then it stays as it is, and the plugin works from a copy of its builder. A project
that already copied the builder keeps working until `create` adopts it.

## Tests and the build routine

- The skill's `tests/run.py` and fixtures go with the builder.
- Sovereign's `test_atlas.py` cases are ported to the `files` source, over a fixture queue in a temporary git
  repository.
- Gate tests: each refusal, over local bare remotes. No network.
- Plan tests: changed, new and removed files; a plan over the size limits.
- `claude plugin test .`, and the front-matter test that only `create`, `info` and `publish` are visible.
- A browser pass at the four sizes before a release, as `design.md` describes. It is not automated.

`.claude/orchestra/routines/project-atlas.toml`, with an `atlas-plugin` build skill for the new paths, and `skill-folder`
for the skill texts from step 4:

```toml
check = [
  "python3 .claude/orchestra/checks/check_skill.py Plugins/project-atlas/skills/*",
  "(cd Plugins/project-atlas && python3 -m unittest discover -s tests)",
  "(cd Plugins/project-atlas && claude plugin test .)",
]
```

`projects.md` gets a Project Atlas row (folder `Plugins/project-atlas`, routine `project-atlas`), which replaces Create
Project Atlas at step 4.

## Migration plan

Each step is one `/orchestra:build` job, ships on its own and leaves Sovereign and the skill working.

| Step | Does | Done when |
| --- | --- | --- |
| 1 | Plugin skeleton, a copy of the builder and its tests, routine, `projects.md` | The copied tests pass; the plugin's manifests are valid |
| 2 | `files` source, `check`, `releases.md`, tag rule, In review, pull request lines, config keys | Sovereign's test cases pass; the comparison above shows no other difference |
| 3 | `gate`, `plan`, `published`, `status` | Gate and plan tests pass |
| 4 | The three commands, the hidden skill, `serve`; the old skill deleted | Front-matter test passes; a new scratch project gets an atlas end to end |
| 5 | The Library: its page, `entry`, the rows | Two scratch projects show in it; a row's link opens its atlas on the phone |
| 6 | The button, and the shared row with Orchestra and Counsel Review | `claude plugin test`; seen in the desktop app |
| 7 | Sovereign's cutover (its own repository and sessions) | The same artifact, published by the plugin |
| 8 | `search.json` shards | A fixture over the limit publishes |

Steps 4, 5 and 7 publish artifacts, so each asks first.

## Not verified

- That a plugin's mod can open the local preview in the browser pane for this server (the two existing mods do it for
  theirs).
- The artifact's limit on total files or size across several publishes. Only the per-call limits above are documented.
- That a link from the Library to an atlas opens well in the Claude app on the phone. Step 5 tries it before the Library
  counts as done.
- Sovereign's builder and the skill's have not been compared output for output; step 2 does that.

## Decisions

Made by the user, 2026-12-15.

1. **The atlas keeps its own look.**
2. **The builder lives in the plugin.**
3. **A new project's queue is ticket files in the repository.**
4. **The main command is `/project-atlas:publish`.**
5. **The old skill is deleted at once** when the plugin ships, with no pointer.
6. **No MCP server and no app; a Library instead**, one place for every project's atlas, mainly for the phone. It is
   designed as [above](#the-library), and the choice of an artifact over a served page is this design's.
7. **Sovereign moves between releases.**
