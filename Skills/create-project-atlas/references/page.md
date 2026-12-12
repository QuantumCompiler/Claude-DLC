# The page, in detail

Everything here is what `assets/atlas/build.py` does. Read it before changing the page's shape, and keep it true when the builder changes.

## The home page, top to bottom

1. **Header.** A small line above the title (`eyebrow`), the title, the project's one-liner, then: "Built on *date* from *the documents* and *the tracker*. *The tracker* is the authority on every ticket; this page is a copy for reading."
2. **Where the project stands.** One panel:
   - **The goal**: one paragraph, from the spec's goal section or the `goal` setting.
   - **Status lines**, all computed:
     - "*N* of *M* tickets are closed." then the releases shipped (named when four or fewer, counted with the latest named when more), or "No release has shipped yet."
     - "Being built now: *release* — *its tagline*. *n* of *m* tickets closed; *x* in progress, *y* ready to build, *z* blocked by another ticket, *w* waiting on a decision."
     - "Open outside any release: …" when open tickets belong to no release.
     - "Maintenance: *n* open, *m* closed."
     - "Designed and waiting: *release* (*n* tickets), …"
     - "Not yet designed: *n* items between there and the goal: …"
   - **The path to the goal**: an ordered list of steps, each a link: maintenance (only when the settings make it a step), every release in version order with a progress bar and "*n* of *m*", then each roadmap item that has no ticket yet. The last of those is marked as the destination. When more than three releases have shipped, the older ones fold into one step ("12 earlier releases").
3. **The legend**: Ready, Blocked, Needs a decision, In progress, Closed, Not yet designed.
4. **Find a ticket**: a search box over every ticket on every page (key, title and full text). Each result shows the key, the title, the state and the section it is in, and jumps to the card.
5. **One card per section**: its name, its count, one sentence, its last few groups with their counts, "Open →".

## The section pages

Each section is its own page. Only one page shows at a time, chosen by the address's hash; a hash that names a release or a ticket shows its page, opens everything around it and scrolls to it. Every section page has a bar with **← Home** and the other sections (the current one marked), its title and count, one sentence, a filter (text, and a state: all, open, ready, blocked, needs a decision, in progress, closed), its groups, and **← Back to the home page** at the foot.

| Section | Holds | Nested as |
|---|---|---|
| **Completed Work** | Finished work toward a release | (a) entries in the record of finished work that have no ticket, under the merged branch that carried them; (b) releases the roadmap describes that shipped before the tracker held the work; (c) closed tickets, by release, then by the roadmap feature that names them |
| **Current Work** | The release being built | The lowest version with an open ticket, plus any release with a ticket in progress, open by default; then open tickets that belong to no release, by group |
| **Planned Work** | Later releases whose tickets are written | One group per release, closed by default |
| **Future Work** | What has no ticket yet | Roadmap sections that are not releases (or releases with no ticket, ahead of the one being built); then ideas; then non-goals |
| **Maintenance** | Tickets outside any release | Open tickets in build order; then closed tickets, whole, under the merged branch that shipped them, newest branch first, each with its entry from the record of finished work ("What shipped") |

Maintenance is its own section on purpose: upkeep is not progress toward a release, so its closed tickets never appear under Completed Work.

A **release group** shows: the release's own description from the tracker (a milestone's or an epic's), the roadmap's paragraphs for it, a progress bar, then each roadmap **feature** as a block (its code, title, state, sentence, plain sub-items, chips for closed tickets it names, and the open tickets it names as cards), then any open ticket of the release that no feature names.

## A ticket

A ticket is drawn **whole and once**. Named a second time (two roadmap items share it), it is a one-line reference to its card.

- **The row**: key, title, state, type, priority, and the roadmap's one-line description of it when there is one.
- **Opened**: "Blocked by" and "Blocks" chips that link to those cards; "On *tracker*", a link to the ticket there; when it closed or was last updated; a "What shipped" panel when the record of finished work has an entry for it; then its **full body**.
- **The body** is rendered by the builder's own small markdown reader: headings, paragraphs, lists (nested, numbered, task boxes), tables, code, block quotes, and GitHub callouts (`> [!NOTE]`, `> [!TIP]`, `> [!WARNING]`, `> [!IMPORTANT]`) as coloured panels. For a tracker whose panels come back as plain headings, the `panels` setting turns named sections back into coloured panels. A reference to another ticket links to its card.

**State**, decided in this order: closed (cancelled when labelled so, or closed as not planned); in progress; needs a decision; split first; blocked (an open ticket blocks it); otherwise ready.

**Order** inside a group is the tracker's build order: priority then number on GitHub, rank on Jira. Finished tickets are listed by number.

## How the roadmap is read

- A heading at the release level (`###` by default) is a **release**: `### v0.2.0 — its tagline`. The name is the version; the rest is the tagline. A heading at that level that is not a version (`### Later`) is a roadmap section with no tickets yet.
- A top-level list item under it is a **feature**: `- [ ] **F1 — Title**: one sentence.` A ticked box means shipped. The code before the dash is optional.
- A nested item that links a ticket ties that ticket to the feature and gives the ticket its one-line description: `  - [ ] [#12](https://…/12) — what it does.` A feature may also name its ticket in brackets on its own line. A nested item with no ticket is a plain note.
- Sections titled Maintenance, Ideas and Non-goals (names are settings) feed the Maintenance blurb and the Future Work page.
- The **record of finished work** has one entry per `## ` heading. An entry belongs to a ticket when its heading ends with the ticket's key in brackets, and to a merged branch when it cites one of that branch's commit hashes in backticks.
- The **spec** gives the one-liner and the goal: the first paragraph under the two headings named in the settings.

Documents are optional. With no roadmap, releases come from the tracker alone and Future Work is empty; with no spec, set `one_liner` and `goal`.

## The checks every build runs

The build fails (exit code 1, `CHECKS FAILED`) when: two elements share an id; an in-page link points at nothing; a ticket the tracker returned is not drawn. It prints a `note:` when the roadmap names a ticket the tracker did not return, and when no goal was found. Nothing that failed is published.

## Looks

One reading column, 860 pixels at most. A dark theme by default and a light one, both from variables in `style.css` that `theme` and `colors` override. Three typefaces loaded from Google Fonts with system fallbacks (`"fonts": false` drops the request). State colours are the same everywhere: the pill, the card's left edge, the legend.
