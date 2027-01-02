# The page, in detail

Everything here is what the plugin's builder (`scripts/atlas_core/build.py`) does. Read it before changing the page's shape, and keep it true when the builder changes. How the page *looks* (tokens, sizes, the responsive rules) is in `design.md`; this file says what is on it.

## The output is a folder

`--out <dir>` writes:

- `<dir>/index.html`: the whole page, with every view in it except the ticket bodies.
- `<dir>/tickets/<group>.json`: one file per group of tickets. It holds the group's list for the ticket view and, for each ticket, its rendered middle and its rail. A ticket's body is fetched from here when the ticket is shown.
- `<dir>/tickets/search.json`: one entry per ticket (key, title, state, group, the start of its text) for the home search. A shard holds at most 8 MiB of UTF-8 bytes and an entry is never cut. When the whole index fits in one shard this file is the list; when it does not, it is `{"shards": ["search.1.json", ...]}` and each `tickets/search.<n>.json` is a list of entries, in order. The page fetches every shard and joins them in order; `plan` sends `search.json` after its shards.
- `<dir>/tickets/built-files.json`: every file the build wrote. A file an earlier build wrote that this one did not is removed.

The page fetches from its own folder, so look at it served (`atlas.py serve`), not as a file.

## The frame

- **A top bar on every page**: the project's name, then two tabs, Home and Work (the current one underlined), then a `← Library` link when the Library is recorded (a plain link to the url in `<data>/library.json`, drawn only for an `https://claude.ai/` url; with no record, no data folder or another url there is no link). Every work page has a sub-navigation: a column on the left at 1100 pixels and up, a row under the bar below that. Its entries are alphabetical (Completed, Current, Future, Maintenance, Planned), each with its count, the page's section marked.
- **One `← Back` pill** on every page below a section. The page keeps a stack of the views the reader came through, and the pill returns to the previous one. The top bar is the way home. There are no breadcrumbs and no "back to the home page" links.
- **The search, with the six-pill state legend beside it**, on every page that lists anything. On the home page it searches every ticket (key, title, text) through `search.json`; on other pages it filters what the page lists. The legend appears nowhere else.
- A page is chosen by the address's hash. With no script, one page shows at a time (the `html:not(.js)` rules).

## The home page

All of it is one card, under the search:

1. **Header**: the small line above the title (`eyebrow`), the title.
2. **The goal**: a panel with the one-liner in bold, the goal paragraph (from the spec's goal section or the `goal` setting; four lines and **More** on a narrow screen) and "Built on *date* from *the documents* and *the tracker*. *The tracker* is the authority on every ticket; this page is a copy for reading."
3. **Five tiles**. A tile is a `div` (class `tile`); its label and figure are one link to the tile's page, stretched so its hit area is the whole tile, and the other links sit above it and take their own taps (a visible focus ring and a hover style stay). Chips are links: *Tickets closed* chips go to that release's page and "+N" to Completed Work, *Designed and waiting* chips to that release's page and "+N" to Planned, *Not yet designed* chips and "+N" to Future; a chip whose page does not exist is a span. *Maintenance*'s "N finished" links to where the finished maintenance work is listed (plain text when none). A chip's count sits 5px after the version. Every link points at an existing id. The tiles: *Tickets closed* (closed of total, a bar, the newest two shipped releases and "+N"), *Being built now* (the release or releases, a bar, closed of total and the open ones by state), *Maintenance* (finished of all, planned and finished), *Designed and waiting* (releases with written tickets, the next two as chips, each with its count of open tickets after the version), *Not yet designed* (roadmap items with no ticket, one chip). A tile for a hidden section is left out.
4. **In progress**: the tickets in progress, as linked rows.
5. **The path to the goal**: maintenance (only when the settings make it a step), every release in version order with a bar and "*n* of *m*", then each roadmap item that has no ticket yet; the last is the destination. When more than three releases have shipped, the older ones fold into one step ("12 earlier releases").

## The section pages

Each section is a heading with its count, one sentence, the search and legend, and its groups as **compact rows**: the version as a pill in the section's colour, its title (the roadmap's tagline), a thin bar and "n/m", then the open tickets counted by state as dots, or, with none open, "n closed" as a pill. A row links to the group's page. A row stays on one line at every width, only its title truncating; on narrow screens the rows of a list share their columns.

| Section | Holds | Rows |
|---|---|---|
| **Completed Work** | Finished work toward a release | Under **Feature work**: entries in the record of finished work that have no ticket (by the merged branch that carried them), releases the roadmap describes that shipped before the tracker held the work, and every group whose tickets are all closed. Under **Maintenance**: the closed maintenance, by branch |
| **Current Work** | The release being built | The lowest version with an open ticket, plus any release with a ticket in progress; then open tickets that belong to no release, by group |
| **Planned Work** | Later releases whose tickets are written | One row per release |
| **Future Work** | What has no ticket yet | Roadmap sections that are not releases (or releases with no ticket, ahead of the one being built), then ideas, then non-goals; each row shows plain words, the first clause of its first items |
| **Maintenance** | Tickets outside any release | Open tickets, then the closed ones under the merged branch that shipped them, newest first |

Maintenance is its own section on purpose: upkeep is not progress toward a release.

## Cancelled

A cancelled ticket (its state, its tracker, or a cancelled release) is never open work and never counts as closed. "Closed" and "done" mean closed and not cancelled; a total, and a bar, is of the tickets not cancelled; and wherever a count or a bar shows, the cancelled ones are named apart ("3 cancelled"). A project with nothing cancelled shows none of what this section describes.

- A **release is cancelled** when its section of `releases.md` says `state: cancelled` (all its tickets then count as cancelled), or when it has tickets and every one is cancelled. The same holds for a group that is not a version. Maintenance groups stay under Maintenance.
- Cancelled releases have a section of their own, **Cancelled** (in the sub-navigation, with a home tile), one row and one page each. They are in no other section, are not counted as shipped or done, and are not on the path to the goal. Their roadmap items are not listed as undesigned.
- A cancelled ticket stays on its group's page, labelled **Cancelled**: on a board under its own heading below Closed, in the list beside a ticket under its own heading.
- Cancelled maintenance tickets have their own page, listed under Maintenance.
- `built-files.json`'s summary and the Library row gain `"cancelled"` only when it is above 0.

## A group's page

`← Back`, the title and "*n* of *m* closed", the search and legend, the group's lead paragraph (the tracker's description and the roadmap's paragraphs; four lines and **More** on a narrow screen), then:

- **a board** of five columns, **Needs you** (needs a decision, split first), **In progress**, **Ready**, **Blocked**, **Closed**, each with a dot, its name and its count. A card is the key and the title; a blocked one says what it waits on; an empty column says "None." Below 1100 pixels the columns are one row that scrolls sideways. When the roadmap names features for the release, they follow the board as cards;
- or, for a group whose tickets are all closed, **a grid of the same cards** under each roadmap feature that names them.

Every ticket is drawn once, as a card on exactly one page. Opening a card (or a search result, or a reference in another ticket) shows the ticket view.

## Future Work's pages

A roadmap section with no tickets yet (Later, Ideas, Non-goals) is a **grid of cards**. Each has: the item's code as a pill, its title, its state pill (*Shipped* when ticked, *n open* when it or its parts name open tickets, else *Not yet designed*; for Ideas the item's own leading `*status:*` (else *Idea*), for Non-goals *Non-goal*); its text (four lines and **More**), with a version it names as a link to that release's page; **Lands in**, the releases it names as chips, oldest first (a chip keeps its width; the row scrolls sideways); **Parts**, a collapsible panel counting every sub-item (those naming a ticket too). A part with a bold lead shows it as its label, with a pill: *Designed in part* (its text starts "(designed in part"), *Designed* (starts "(designed", or a ticked box), *Not drafted* (the label says so, or an unticked box), else none. A part with no bold lead is a *Ruled* (text starts "Ruled") or *Note* pill and its text. Parts are grouped *Specced out* (text starts "(designed" but not "(designed in part", or a ticked box), *Still to spec*, *Rulings and notes* (empty groups left out; no headings when all parts are one kind); and chips for the tickets it names, open ones first. An Ideas card's title is the item's words up to a bracket, `;` or `: `. The search filters the cards.

## A ticket

A ticket is drawn **whole and once**, as a view of its own: the group's list on the left (its open tickets under their state headings, closed ones folded), the ticket in the middle, the **Details** rail on the right. From 1100 pixels up the Work sub-navigation rail sits to the left of all of these, so the three columns share the content column beside it.

- **The middle**: a muted "key · state" line, the title large (the part after a colon or dash as a muted subtitle), then **six section chips**: Description, Acceptance Criteria, Open Questions, Notes, Model Context, Testing. One section shows at a time; the row scrolls sideways when it must. A section's content sits in collapsible panels, open by default.
- **Which section a body heading belongs to**, by its words and not by the tracker: *description, user story, background, summary* and the text before the first heading → Description; *acceptance criteria, done when, constraints* → Acceptance Criteria; *open questions* → Open Questions; *notes, decision log, comments* → Notes; *testing, test plan, verification* → Testing; anything else → Model Context. A chip with nothing in it is left out, except **Open Questions**, which always shows ("No open questions: every call on this ticket is settled.").
- **Design**: a `## Design` section (or `> ## Design` in a callout ticket) is a panel named Design in the Description chip, after the description. It is not a chip of its own and is not counted. The queue's check wants text under the heading and only one such heading (headings inside fenced code do not count).
- **What done looks like**: Given/Then lines in Acceptance Criteria become a two-column table; **All criteria** follows when there is more than the pairs. A closed ticket with an entry in the record of finished work has a **What shipped** panel in Description.
- **The body** is rendered by the builder's own small markdown reader: headings, paragraphs, lists (nested, numbered, task boxes), tables, code, block quotes, and GitHub callouts (`> [!NOTE]`, `> [!TIP]`, `> [!WARNING]`, `> [!IMPORTANT]`) as coloured panels. For a tracker whose panels come back as plain headings, the `panels` setting draws named sections as coloured panels inside their section. A reference to another ticket links to it.
- **The rail**: Details (Status as a pill, Type, Priority, Release, when it closed ("Closed <date>") or, while open, when it was opened ("Opened <date>"), a link to the ticket on the tracker; a row the tracker has no value for is left out), then **Waits on** and **Unblocks**, each a list of linked tickets with a state dot.

**State**, decided in this order: closed, or cancelled (a ticket file's `state: cancelled`, a cancelled release, or a closed tracker ticket labelled so or closed as not planned); in progress; needs a decision; split first; blocked (an open ticket blocks it); otherwise ready.

**Order** inside a group is the tracker's build order: priority then number on GitHub, rank on Jira. Finished tickets are listed by number.

## How the roadmap is read

- A heading at the release level (`###` by default) is a **release**: `### v0.2.0 — its tagline`. The name is the version; the rest is the tagline. A heading at that level that is not a version (`### Later`) is a roadmap section with no tickets yet.
- A top-level list item under it is a **feature**: `- [ ] **F1 — Title**: one sentence.` A ticked box means shipped. The code before the dash is optional.
- A nested item that links a ticket ties that ticket to the feature: `  - [ ] [#12](https://…/12) — what it does.` A feature may also name its ticket in brackets on its own line. A nested item with no ticket is a part of the feature.
- Sections titled Maintenance, Ideas and Non-goals (names are settings) feed the Maintenance sentence and the Future Work pages.
- The **record of finished work** has one entry per `## ` heading. An entry belongs to a ticket when its heading ends with the ticket's key in brackets, and to a merged branch when it cites one of that branch's commit hashes in backticks.
- The **spec** gives the one-liner and the goal: the first paragraph under the two headings named in the settings.

Documents are optional. With no roadmap, releases come from the tracker alone and Future Work is empty; with no spec, set `one_liner` and `goal`.

## The checks every build runs

The build fails (exit code 1, `CHECKS FAILED`) when: two elements share an id; an in-page link points at nothing; a ticket the tracker returned is not drawn exactly once. It prints a `note:` when the roadmap names a ticket the tracker did not return, and when no goal was found. Nothing that failed is published.

## Looks

See `design.md`: Primer-like tokens, light and dark from the reader's system (`theme` only picks the default for a reader with no preference; `colors` overrides the tokens), system fonts and no web fonts, no request but the page's own folder. State colours are the same everywhere: Ready green, Blocked grey, Needs a decision amber, In progress blue, Closed purple, Not yet designed muted.
