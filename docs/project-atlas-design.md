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
Plugins/charter/
  .claude-plugin/{plugin.json,marketplace.json}
  skills/
    create/     SKILL.md + references/   (visible)
    info/       SKILL.md                 (visible)
    run/        SKILL.md + references/   (visible)
    backlog/    SKILL.md                 (hidden: read and change the queue)
  hooks/{hooks.json,register.tsx}        the button above the prompt
  scripts/atlas.py                       one entry point: build, check, gate, queue, serve, status
  scripts/atlas_core/                    config, sources (files, github, jira), backlog, model, render, gate, plan
  assets/style.css
  tests/
```

Python 3, standard library only. The name is **Charter**; the id and folder are `charter`. The page it builds is the **Project Atlas**.

### The builder lives in the plugin

A project holds its data and one config file, not a builder. A design change is made once, in Claude-DLC, and every
atlas gets it at its next build. Two guards stop an old installed plugin from undoing a newer page:

- `atlas.json` names the oldest plugin version that may build it (`requires`);
- every build records the plugin version and the commit it was built from, in `out/tickets/built-files.json` as
  `{"plugin": "<version>", "commit": "<full sha of HEAD, "" outside git>", "sources": "<sources digest>", "files": [...]}`,
  and the gate refuses to go backwards. The sources digest is a sha256 over the git object ids, at that commit, of the
  atlas's inputs (the config, the documents, a files source's queue folder; never the out folder), so a rebase or
  squash merge, which leaves the commit out of main's history, still passes when main holds the same inputs. The build also reads the older bare list of files (Sovereign's live page has one), which has no version or
  commit; the gate notes that and goes on.

The cost: a machine without the plugin cannot rebuild the atlas, and a project can no longer change the page's design in
its own branch. Sovereign does that today (design work rides the open release branch), so that rule changes at cutover.

## Where the data lives

### Config: `.claude/charter/atlas.json`

One fixed place, so every command finds it with no argument. Paths are from the repository root. It keeps the skill's
keys ([settings reference](../Plugins/charter/references/settings.md)) and adds:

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
  "gate": {"clean": [".claude/charter"]},
  "artifact": {"url": "https://claude.ai/artifact/...", "slug": "..."}
}
```

`shipped_by` is `tag` (Sovereign's rule) or `closed` (every ticket in the release is closed, the skill's rule; the
default). With `tag` a version has shipped only when a git tag matching `tag_pattern` exists. The current releases are
then the lowest version with an open ticket, any version with a ticket in progress, and any version under review (no
tag, above the highest tag, no open ticket, at least one done).

How the page matches the reference atlas: under either rule the home tile "Tickets closed" counts every released
version tag (two- or three-part, patches included; under `closed` also the versions whose tickets are all closed), in "<n> releases shipped" and its chips. Completed Work rows show the version, its title
and "<n> closed" (or "<n> records"), with no bar; a completed group's page heading reads "<n> closed", and its
roadmap-feature headings carry no count, the tickets no feature names last under "Other tickets". Future Work rows
open with the section name (Later, Ideas, Non-goals), then the tagline, else the first sentence of the first paragraph,
else the item short names with a leading `*status:*` removed (one rule for every item: a bold lead's title, else the text up to a bracket, `;`, `: ` or its first clause; every item for a Later row, the first three for Ideas and Non-goals, as the reference does), and "none" for no items. A section row's dots show all four states (needs a decision, in progress, ready, blocked) in that order, zeros included. With `maintenance.products`
set, the Maintenance blurb is the default text alone, with no roadmap paragraphs appended.

The home page, top bar, Work menu and section lists look like the reference's, by eye: the home page has no eyebrow line
unless `eyebrow` is set, and its search reads "Search every ticket by number, title or text"; each tile has its section
colour as a left bar, a tinted border and background, a coloured uppercase label and tinted version chips; "In progress"
and "The path to the goal" are small muted headings; the path is a vertical timeline (a dot per step joined by a line,
the name in bold with its tagline below, the bar and "n of m" at the right). A section's list is one bordered table with
thin dividers, the release chips in a fixed-width column so the titles line up; the count beside its title is plain muted
text, and its search reads "Search <section title>", for example "Search Completed Work". The narrow-screen rules (a phone,
the unfolded iPhone Duo in both orientations) follow the reference's: tiles and the legend scroll sideways, rows share
their columns, the path's bar and count shrink.

The home page's column is centred like the reference's (the rail's grid
cell is taken only by a page that has the rail). The "Not yet designed" tile and its chips are pink (the `pink` token), and
the "+N" chip is left off a tile at 1100 pixels and wider. A Completed Work row for a merged branch or a history release
is a chip (the branch or release) and a title, like every other row. A release board's heading carries "k of n closed" as
plain muted text (a finished group: "n closed"), its search reads "Search <release>'s tickets", its ticket cards are a
coloured state dot beside a blue key with no coloured edge, and the ← Back button is small and muted.

The ticket view lists the tickets of the page the reader came from, as the reference does: each ticket's list is the one
of the page that lists it (a release, a merged branch for closed maintenance, a product board), under Needs you, In
progress, Ready, Blocked and Closed headings with their counts (for example "Closed · 5"), one truncated line each. Open tickets keep the tracker's order; closed ones (here and in a board's Closed
column) read by the number in their key, ascending, as the reference lists finished work. A release page's description
is shown whole on a phone, as in the reference; only the home goal box keeps its More button. A
group's file in `tickets/` therefore holds one page's tickets, named after that page's group or branch; the card names
its file. The article has no card around it, its section chips are small, the subtitle and title show backticks as code.
The Details list reads Status, Type (capitalised), Priority (P2), Release (plain text), Closed or Updated, and File
("<n>.md ↗" for a ticket file, "On <source> ↗" otherwise); "Waits on n open · m closed" and "Unblocks n" are small lists
shown only when there are any, and a line under them counts the criteria, constraints and open questions the body holds.
The reference's narrow rules apply: at 1399 pixels and under the list sits beside the ticket with its Details under it
side by side (the iPhone Duo open); at 820 and under (a phone) the list, the ticket and the Details are one column, the
list at most 45% of the screen high, with rows big enough to tap; a short screen (700 pixels high) pins nothing.

The page matches the reference atlas (Sovereign's) in its pages, counts and wording; where the reference names
Sovereign, a key stands in, with its default:

| Key | Default | Effect |
| --- | --- | --- |
| `brand` | `<project> Atlas` | The name in the top bar |
| `maintenance.patch_marker` | `Maintenance Patch` | A release whose title holds it is a patch: listed under Maintenance in Completed Work, newest first |
| `maintenance.products` | none | `[["engine","Engine"],...]`: Maintenance is one board per product (label `product:<key>`; the files source adds `product:<name>` to a ticket whose release is `Maintenance: <Name>`) |
| `path.planned_shown` | 5 | Planned releases the path names before "N more releases" |
| `path.shipped_shown` | 0 | Shipped releases the path names; 0 lists all |

A release's title is the first sentence of its `releases.md` story without the leading version, falling back to the
roadmap tagline. The path to the goal and the "Being built now" tile show the roadmap heading's tagline only
(`v0.5.0 — images` shows "images"; nothing when the roadmap gives none). Under "In progress" each ticket is Building,
or In review when flagged `in-review`, followed by the pull request lines of `releases.md` (as of the build, `merged`
when git shows the merge). A release's line is listed only when its `releases.md` state is `open` or it is not among the
shipped releases; a closed, released release has none. With no line and nothing in progress, the "as of this page's last
build" note does not appear.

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
fails. A ticket's `## Design` section (or `> ## Design`) must have text under it and appear once, and the page shows it
as a Design panel in the Description chip, after the description. `atlas.py draft-check tickets` checks the tickets
that Charter's write routines leave (new or changed against git HEAD) before anyone builds from them. Specs are
Compass's, checked by its own `compass.py draft-check`.

`atlas.py queue next` lists the tickets ready to build (priority, then number), `queue init` writes an empty queue
(`releases.md` with no release, and `tickets/`) and refuses where one exists, and `queue new` writes the next-numbered
ticket (one more than the highest file; release defaults to the first release not shipped, priority to `p2`) and
refuses, writing nothing, on an invalid value or a queue problem. `atlas.py serve` serves the built folder on
`127.0.0.1` only, and `--background` reuses a server already answering for the folder (state under the plugin's data
folder).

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
   - **the live page was built from a commit that is not an ancestor of HEAD, and no commit within 500 back from HEAD
     has its sources digest** (a rebase or squash merge passes with a note) (new: Sovereign's gate lets a branch
     that lacks another branch's tickets overwrite the newer page; `--diverged` overrides after the user says so);
   - the build fails or prints `CHECKS FAILED`.
3. `atlas.py plan --live-files <list_files saved as JSON>` compares the built folder's hashes with it and prints one JSON
   object: batches of `{"as", "path"}` to send (index.html first on a first publish, last on a republish), the live
   `tickets/` files to remove (never index.html, never an entry marked `of_type`), and the counts unchanged and bytes.
4. `publish_files` with exactly those, into the same artifact. On a version conflict: rebuild, plan again, publish.
5. `atlas.py published --version <id>` records what went out (in the plugin's data folder, one file named for the
   repository and config), for `status`.
6. Commit the built folder when the project's own rule says to.

**Size limits.** One publish call takes 256 files, 64 MiB in all and 32 MiB a file. Sovereign is at 154 files and
40.8 MiB, so a full publish still fits, but not for long. `plan` sends only what changed and splits a large first
publish over several calls. `search.json` is split into shards of at most 8 MiB (`search.<n>.json`, named by
`search.json` as `{"shards": [...]}`) when the index is larger; `plan` sends it after its shards.

**The first publish** creates the artifact, private to the user, and writes its link and slug into `atlas.json`. Sharing
stays the user's, and the skill says first that the page holds every ticket's text.

**Keeping in step** stays a rule, not an automation: `create` writes the upkeep rule into the project's `CLAUDE.md`
(change a ticket, a release or the roadmap: run `/charter:run` and publish in the same pass). Nothing publishes on its
own. `atlas.py status` compares a hash of the sources (the config, the documents the builder reads, the queue folder and
the git tags) with what was last published, so staleness is visible; for a github or jira source the tracker is not
fetched, and the line says so.

## The three commands

Following [plugin-commands-design](plugin-commands-design.md): thin routers, a capability table each, the question tool
when run bare.

| Command | Capabilities | Bare |
| --- | --- | --- |
| `/charter:create` | A new atlas for this project (ground, settle, scaffold the queue if there is none, first build, first publish, upkeep rule); adopt an existing atlas; add or change a ticket or release; change settings | Asks which; in a project with no atlas, goes straight to making one |
| `/charter:run` | Pull, gate, build, publish; `build` (preview only); `status` (what is stale); answer the artifact's comments | Asks what you are after: publish, build and preview, show what is stale, or answer the comments |
| `/charter:info` | The artifact link and the local preview address; on request, counts and staleness | Prints the addresses, ends |

The verb is `run` because the command does more than one thing and asks which; publishing is the choice that makes the
atlas true for the person reading it, and building is a part of it. The hidden `backlog` skill lets the model answer
"what is next?" and write tickets without a menu entry.

`info` gives the artifact link for the phone (the user signed in to claude.ai) and a `127.0.0.1` preview of the built
folder for this computer. There is no phone listener and no separate app: **the atlas is the app**.

## The Library

One place that lists every project's atlas made with the plugin, opened mainly on the user's phone.

### A Library artifact, not a served page

| | A Library artifact (chosen) | A page the plugin serves with phone access, as Orchestra and Foundry do |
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
once cannot overwrite each other. `<id>` is the project key (`identify(<root>)["key"]`, the same from a repository and
its worktrees, and different for the same `owner-name` on different hosts; see docs/projects-design.md). `entry` also
prints `replaces`, the paths the row may have had before (the old `owner-name` id, the old id from `project`, and
`atlases/<alias>` for each alias of the key); a publish deletes any that exist. `published` and `serve` register the
project in the shared registry with the build's counts. A checkout in a temporary folder (a worktree) of a repository
whose main folder is not temporary is recorded with that main folder as its path; a project that is temporary itself
is not recorded in the person's own hub, and `published` says so in a `note: not recorded in the hub: ...` line (still
exit 0).

```json
{"name": "Sovereign", "url": "https://claude.ai/artifact/...", "published": "2026-12-15T18:00:00Z",
 "closed": 800, "total": 979, "building": "v0.5.0", "needs_you": 2}
```

The figures are the build's own: it records them as `summary` (`closed`, `total`, `building`, `needs_you`) in
`tickets/built-files.json`, the same numbers the home page shows, and `atlas.py entry` reads them from there. The id
is lower-case letters, digits and `-`. The page itself is `assets/library.html`, with a version in its
`charter-library` meta; `atlas.py library --page` prints it, and `run` republishes the page only when it is newer than
the live one. Every value from the database is set as text, never as markup, and a link is drawn only for an `https://` url.

The only thing kept outside it is which artifact is the Library: `library.json` in the plugin's data folder. A new
computer finds it by its title with `list_artifacts`, and makes one only when there is none.

An atlas links back: its top bar ends with a plain `← Library` link to the url in `library.json`, read at build time
from `--data` (default `$CLAUDE_PLUGIN_DATA`; `gate` passes it on). It is drawn only for an `https://claude.ai/` url;
with no record or no data folder there is no link.

### How an atlas joins

- **`create`** adds the row after the first publish, making the Library first if the user has none. Adopting an existing
  atlas adds it the same way.
- **`run`** writes the row again after every publish, from `atlas.py entry`, so the figures match the atlas. It also
  republishes the Library's page when the plugin carries a newer one.
- **Removing** a project is a capability of `create`. It deletes the row, never the atlas.

A Library that cannot be written never fails a publish: the skill says so and the next publish writes the row.
`info` prints the Library's link with the project's own.

## The mod and MCP

- **Button.** `◆ Atlas` in the shared row above the prompt, only in a repository with an `atlas.json`. It opens the
  local preview in the browser pane without the model, and reads `◆ Atlas · stale` when `status` says so. Built in
  `hooks/register.tsx` with its pure helpers in `src/atlas.ts`: the status is read at session start, every two minutes
  and after a press, never during a render; a press runs `serve --background`, opens the printed address in the pane
  (else shows it in a toast), and a failure is a toast with the reason. The mod registers no command.
- **The row needs work.** Orchestra's mod renders the row and names counsel-review by hand, so a third button needs
  both mods to change. That belongs in `Ink/mod`, which the Ink design plans and does not yet exist. Until then the
  change is a small one in Orchestra's and Foundry's mods, done by their sessions.
- **No MCP server in the first version.** The skills call `atlas.py`, and publishing has to go through the artifact
  tools whatever the client is.

## The design scheme

"This design scheme" is taken to mean the atlas as it looks and behaves now: the frame, home card and tiles, section
indexes, boards, the ticket view, the colours, and the sizes it is checked at. [design.md](../Plugins/charter/references/design.md)
and [page.md](../Plugins/charter/references/page.md) moved into the plugin and stay the specification.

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

1. **Compare.** Build a clean Sovereign checkout with both builders, the same day, and look at the two atlases side
   by side at 1440 × 900, on the iPhone Duo open both ways, and on iPhone. The bar is a visual match, not
   byte-identical output (the user's choice, 2026-12-15): the plugin's builder is a rewrite, so its HTML and page
   addresses need not be the same. Pages, counts and ticket sections match by eye; any difference a reader would see
   is fixed in the plugin first.
2. **Add** `.claude/charter/atlas.json` with the existing artifact's slug and `out`.
3. **Repoint** the rules: the root and engine `CLAUDE.md`, the backlog README, the release and backlog skills.
4. **Remove** `lib/scripts/roadmap-artifact/` and its CI step (CI keeps `backlog.py check`). `backlog.py` stays.
5. **Publish** into the same artifact: same link, same ticket addresses, earlier versions still in its history.

Ticket files, documents and the artifact are never rewritten. To go back, revert the commit and publish with the old
builder.

## The existing skill

It became `/charter:create` and was deleted at step 4, with no pointer left behind: `Skills/create-project-atlas`, its
line in the README, its unit in the conduct routine and its part of the `skill` routine. Its link in `~/.claude/skills`
is removed when the plugin is installed. A project that copied the old builder keeps working until `create` adopts it.

## Tests and the build routine

- The skill's `tests/run.py` and fixtures go with the builder.
- Sovereign's `test_atlas.py` cases are ported to the `files` source, over a fixture queue in a temporary git
  repository.
- Gate tests: each refusal, over local bare remotes. No network.
- Plan tests: changed, new and removed files; a plan over the size limits.
- `claude plugin test .`, and the front-matter test that only `create`, `info` and `run` are visible.
- A browser pass at the four sizes before a release, as `design.md` describes. It is not automated.

`.claude/orchestra/routines/charter.toml`, with an `atlas-plugin` build skill for the new paths, and `skill-folder`
for the skill texts from step 4:

```toml
check = [
  "python3 .claude/orchestra/checks/check_skill.py Plugins/charter/skills/*",
  "(cd Plugins/charter && python3 -m unittest discover -s tests)",
  "(cd Plugins/charter && claude plugin test .)",
]
```

`projects.md` gets a Project Atlas row (folder `Plugins/charter`, routine `charter`), which replaces Create
Project Atlas at step 4.

## Migration plan

Each step is one `/orchestra:build` job, ships on its own and leaves Sovereign and the skill working.

| Step | Does | Done when |
| --- | --- | --- |
| 1 | Plugin skeleton, a copy of the builder and its tests, routine, `projects.md` | The copied tests pass; the plugin's manifests are valid |
| 2 | `files` source, `check`, `releases.md`, tag rule, In review, pull request lines, config keys | Sovereign's test cases pass; the two atlases match by eye at the four sizes (the comparison above) |
| 3 | `gate`, `plan`, `published`, `status` | Gate and plan tests pass |
| 4 | The three commands, the hidden skill, `serve`; the old skill deleted | Front-matter test passes; a new scratch project gets an atlas end to end |
| 5 | The Library: its page, `entry`, the rows | Two scratch projects show in it; a row's link opens its atlas on the phone |
| 6 | The button, and the shared row with Orchestra and Foundry | `claude plugin test`; seen in the desktop app |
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

A later decision renamed the plugin to Charter and its main command to `/charter:run`, which asks what you are after;
decision 4 is kept as it was made.
