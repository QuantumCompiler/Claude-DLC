# The design, in detail

The atlas's look and layout, as the user settled them on the first atlas built this way (Sovereign's, December 2026). Read it before changing how any part of the page looks. `assets/style.css` and the builder carry it; keep this file true when they change.

## Two rules above the rest

1. **A design change is made across the whole page, never in one spot.** A change to how a list, a board, a ticket, a search row, a chip or a Back button looks is made to every view that shows that kind of thing, in the same pass. A comment anchored on one view is about every view like it.
2. **It holds on every screen the user reads it on**, checked in this order before each publish:
   1. Desktop, 1440 × 900.
   2. A foldable phone open (the iPhone Duo): landscape about 1000 × 703, portrait about 703 × 1000. This is the user's own phone: the second most important view.
   3. A phone: 393 × 852, and held sideways, 852 × 393.

   At every size: nothing makes the page wider than the screen; content that sits side by side (board columns, tiles, chips, tabs) stays in **one row that scrolls sideways** instead of wrapping into rows of columns; every control is at least about 38 pixels tall on a touch screen; nothing pinned in place (a side panel, a list) is taller than a short screen.

## The look

The visual language of the user's counsel-review and Orchestra apps: GitHub's Primer, quiet surfaces, colour only where it means something.

| Token | Light | Dark | Used for |
|---|---|---|---|
| `paper` | `#f7f7f5` | `#1b1d21` | The page behind everything |
| `surface` | `#ffffff` | `#24272c` | Cards, panels, the board's columns |
| `soft` | `#f0f0ee` | `#2c3036` | Code, wells inside a surface |
| `ink` / `muted` | `#1f2328` / `#6a737d` | `#e6e7e9` / `#9aa0a6` | Text, secondary text |
| `rule` | `#d9dbde` | `#393d44` | Every border |
| `accent` | `#2f6feb` | `#4c8dff` | Links, the selected tab, Description |
| `ok` | `#1a7f37` | `#3fb950` | Ready, Acceptance Criteria |
| `warn` | `#9a6700` | `#d29922` | Needs a decision |
| `done` | `#8250df` | `#a371f7` | Closed, Notes |
| orange | `#bc4c00` | `#f0883e` | Model Context |
| yellow | `#9a6700` | `#e3b341` | Testing |
| pink | `#bf3989` | `#f778ba` | Open Questions |

- The theme follows the reader's system (`prefers-color-scheme`); `theme` in `atlas.json` only picks which one a viewer with no preference gets.
- System fonts (`-apple-system`, `Segoe UI`, …) and the system monospace; no web fonts.
- Radius 12 pixels on surfaces, 999 on pills and chips. No shadows; borders do the separating, except the inset accent bar that marks the current entry in the Work rail.
- **State colours are one set everywhere**: Ready green, Blocked grey, Needs a decision amber, In progress blue, Closed purple, Not yet designed muted. A state is shown as a coloured dot or a tinted pill, never as a coloured block of text.
- Words: sentence case in running text, Title Case in release names the tracker gives. Short labels. Version names are never repeated beside themselves ("v0.3.0 · Chat With…", not "v0.3.0 · v0.3.0 : Chat With…").

## The frame

- **A top bar on every page**, pinned: the project's name on the left, then two tabs, Home and Work, the current one underlined in the accent. Work opens Current Work and is current on every work page. Under the bar, on every work page, a quieter **Work sub-navigation** lists Completed, Current, Future, Maintenance and Planned (alphabetical), each with its count; the page's own section is marked (see the next bullet). On a narrow screen the name stays on one line and the tabs scroll sideways: the brand never shrinks (no ellipsis, not squeezed to "A.." at 393 px); the tabs scroll.
- **Nested navigation is a column on the left on wide screens** (the user's call, 2026-12-15). At 1100 pixels and up it is a sticky rail beside the content (about 200 pixels wide, under the top bar, starting level with the page's first content) under a small "Work" label, the sections stacked one per line with their counts on the right, the current one marked by an accent bar on its left edge and a faint accent tint. Below 1100 pixels, where a column doesn't fit (and with no script), it becomes the quiet row of tabs under the top bar that scrolls sideways with fades like every other sideways row. Its entries are sorted alphabetically.
- **No breadcrumbs and no "back to the home page" links.** A page below a section (a release, a group, a ticket) has one **← Back** pill at its top that returns to the view the reader came from (the page keeps its own stack of views: a ticket view replaces the browser's history entry, so `history.back()` is not enough). The top bar is the way home.
- **A search on every page that lists anything**, at the top: a large rounded field with a search icon and a clear button, and **the state legend beside it** as six small tinted pills (Ready, Blocked, Needs a decision, In progress, Closed, Not yet designed). The legend appears nowhere else: no dot key under lists.
- A row that scrolls sideways **fades at the edge it can still scroll to**, so it reads as more to see.

## The home page

All of it is **one card**, titled with the page's `title` ("Sovereign AI Project Atlas"), under the search, which sits at the very top. Inside the card:

1. **The goal**: a panel with a soft gradient (accent to done) and a 4-pixel accent-to-done bar on its left; a small "The goal" label, the one-liner in bold, the goal paragraph, and a muted line saying when it was built and that the tracker is the authority. On a narrow screen the goal paragraph shows four lines and a **More** button.
2. **Stat tiles**, five (a sixth, **Cancelled**, only when a release is cancelled; see the page reference), all the same size (190 pixels tall), each a link to its page, each tinted by what it counts:
   - **Tickets closed** (purple): closed of total, a bar, the releases shipped as chips (the newest two, oldest first, then "+N").
   - **Being built now** (blue): the release, a bar, closed of total and the open ones by state.
   - **Maintenance** (green): planned and finished.
   - **Designed and waiting** (amber): releases with written tickets, the next two as chips then "+N".
   - **Not yet designed** (muted): roadmap items with no ticket, one chip then "+N".

   A tile never grows: its title and number cut off with an ellipsis, its sentence is two lines at most, its chips wrap to two rows at most. Five across on a wide screen; below 1100 pixels one row that scrolls sideways, snapping a tile at a time.
3. **In progress**: what is being built now, with its review state, and the pull request's state once the release has one.
4. **The path to the goal**: every release in order with its bar, then the undesigned items, the last marked as the destination.

There are no section cards: the tiles and the top bar lead to the sections.

## A section's page

A heading with its count, one sentence, the search and legend, then its groups as a **compact list**, one row per group: the version as a tinted pill in the section's colour (the colour of its tile on the home page: Completed purple, Current blue, Planned amber, Maintenance green, Future grey), its title (never repeating the version), a thin bar of tickets closed and "n/m", and the open tickets counted by state as coloured dots with numbers, or, where a row has no open tickets, its count ("7 closed") as a pill in the same colour. A row is a link to the group's page. A row stays on one line at every width, only its title truncating (with an ellipsis); on narrow screens (820 pixels and below) the rows of a list share their columns, and at 480 pixels and below the progress shows only its "n/m". Completed Work splits its rows under **Feature work** and **Maintenance**.

## A group's page (a release, a maintenance product, a branch)

← Back, the title and "n of m closed", the search and legend, the group's lead paragraph (four lines and More on a narrow screen), then a **board**: five columns, **Needs you**, **In progress**, **Ready**, **Blocked**, **Closed**, each with a coloured dot, its name and its count, holding small cards (the key and the title; a blocked card says what it waits on). An empty column says "None." Below 1100 pixels the columns are one row that scrolls sideways, a column at a time, each about 260 pixels or 78 % of the screen, whichever is less. A closed group's page lists its tickets under each roadmap feature as a grid of the same cards instead of a board.

## Future Work's pages: investigations as cards

A page of roadmap items with no tickets yet (Later, Ideas) is a **grid of cards**, never running prose: two or three across on a wide screen (each at least 440 pixels), one on a phone. The page has the search and legend like every listing page; the search filters the cards. Each card:

- A 3-pixel top edge and a faint wash in its state's colour: not yet designed grey, has open tickets blue, shipped purple; an idea built green, designed amber.
- **Header**: the item's code as a tinted pill (F9), its title in bold, its state pill (Not yet designed, 8 open, Designed, Built, Designed as a measurement).
- **Summary**: the item's text, four lines and More at every width. A version named in it (`v0.4.0`) is a small link to that release's page. An idea's title is the first clause of its text and is not repeated at the start of the summary.
- **Lands in**: every release the item names, oldest first, as chips that link to their pages; one row that scrolls sideways.
- **Parts**, a collapsible panel (open by default) with its count, when the item has sub-items: each part a row with its bold label, its own status pill (Designed, Designed in part, Not drafted; a ruling or note as Ruled or Note in grey), its text (four lines and More) and its own release chips. The parts are grouped by what is specced, each group with a small heading and its count, in this order: **Specced out** (Designed), **Still to spec** (Not drafted, Designed in part, or no status), **Rulings and notes** (Note, Ruled) last; roadmap order holds within a group; an empty group is left out, and when every part falls in one group the list shows without headings. The panel's count stays the total.
- **Tickets**: chips for the tickets it names, when it names any.

The section's own list row for such a page shows plain words (the first clause of its first items), never raw markdown.

## A ticket

Opened from anywhere (a board card, a search result, a reference in another ticket), a ticket shows **whole, as its own view**, laid out like a modern Jira issue:

- **Left, the group's list**: the group's open tickets under their state headings (Needs you · 1, In progress · 1, …), the open one highlighted. It is pinned while the page scrolls, only on a screen tall enough to hold it.
- **Middle, the ticket**: a muted "#32 · In progress" line, the title large and bold, the rest of the title as a muted subtitle, then a row of **section chips**, then one section at a time.
  - The chips, in order, each a pill with a coloured dot: **Description** (blue), **Acceptance Criteria** (green), **Open Questions** (pink), **Notes** (purple), **Model Context** (orange), **Testing** (yellow). Clicking one shows that section and hides the others; the selected chip is tinted in its colour. The row never wraps: it scrolls sideways.
  - **Open Questions** is always there: on a ticket with none it says "No open questions: every call on this ticket is settled."
  - Each section's content sits in **collapsible panels** (open by default), Jira's grouped panels: a header with a chevron, the panel's name, a count where it has one, and the body below a rule. Description holds Description, User story, Background and any other described section, then a **What shipped** panel for a closed ticket. Acceptance Criteria holds **What done looks like** (Given/Then as a two-column table), **All criteria** when there are more than the pairs, and **Constraints**. Notes holds the notes, the decision log and comments. Testing holds the testing section. Everything else goes to Model Context.
- **Right, the rail**: a **Details** panel (Status as a tinted pill, Type, Priority, Release, Opened, File as a link to the tracker), then **Waits on** and **Unblocks**, each a list of linked tickets with a state dot, the key and the title.

How the three columns give way:

| Width | Layout |
|---|---|
| 1400 and up | List, ticket, rail side by side; the rail is pinned. From 1100 up the Work rail sits to the left of all of these, so the three columns share the content column beside it |
| 821 to 1399 (a foldable open, a tablet, a narrow window) | List, then the ticket at full width with Details, Waits on and Unblocks **side by side under it** |
| 820 and below (a phone) | One column: the list, the ticket, then Details and the rest; linked-ticket rows wrap and are 44 pixels tall |

## Looking at it

The built-in browser cannot open a local file: serve the built folder (`atlas.py serve --background`, which prints the address) and open it there. Bust the cache with `index.html?v=N#…`. Use the browser's viewport sizes for each size above and put it back to desktop afterwards. A quick audit per size, in the page's console: for each page, every element's right edge against the viewport (nothing past it but scroll rows, code and tables), and every link, button, label and summary shorter than 32 pixels on a touch size.
