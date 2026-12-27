# Flows: ticket-92

## Sources

- `docs/queue/tickets/92.md`
- `Plugins/compass/README.md`
- `Plugins/orchestra/app/src/views/Plugin.tsx`
- `Plugins/orchestra/app/src/App.tsx`

## Who

No user data.

## Journeys

### Read a spec and its review

1. The person picks a project in the hub and opens Compass.
2. On Specs, the person sees each spec's title and its last review: "Not reviewed", the count of findings by level, or that the review did not finish.
3. The person presses a title and reads the spec, then each finding's level, kind, title, quote and fix.
4. The person presses the back `Button` and is on Specs again.

### Check a research claim

1. The person opens the Research tab and presses a topic's title.
2. The person reads the question, the findings, users and what is not known, with each claim's sources and confidence line.
3. The person opens the sources log, which is closed at first.
4. The person presses the back `Button`.

### Read a feedback digest

1. The person opens the Feedback tab, where the newest digest is first.
2. The person presses a digest's name.
3. The person reads its themes, its points by file, and any text that read as an instruction, marked as not followed.
4. The person presses the back `Button`.

### See what is next

1. The person opens the Strategy tab and reads the status line, goals, next, dropped and not known.
2. The person reads the priorities table and its own status.
3. The person switches the `Segmented` control to Roadmap and reads the roadmap file.

### Read a release's launch files

1. The person opens the Launch tab and goes to a release's section.
2. The person reads the release notes and the announcement, each with its "draft, not sent" status.
3. The person reads the results: spec, measure, result, data source and evidence.

## Screen map

- Specs -> Spec, Research, Feedback, Strategy, Launch
- Spec -> Specs
- Research -> Topic, Specs, Feedback, Strategy, Launch
- Topic -> Research
- Feedback -> Digest, Specs, Research, Strategy, Launch
- Digest -> Feedback
- Strategy -> Roadmap, Specs, Research, Feedback, Launch
- Roadmap -> Strategy, Specs, Research, Feedback, Launch
- Launch -> Specs, Research, Feedback, Strategy

## States

### Specs

- Empty: an `EmptyState` says specs go here and that the person writes one with `/compass:run`. With no project picked, it asks for one instead.
- Loading: a `Spinner` in the view. The `PageHeader` and tabs stay.
- Error: a `Banner` (bad tone) says what could not be read, with a retry `Button`. One bad file leaves the other rows, and its row says it cannot be read.
- Filled: a `PageHeader` with the name and a short line, then a `DataTable` in a flush `Card`: title as a `Button`, and last review as `LevelBadge` counts, "No findings" for a finished review that found none, "Not reviewed", or "Review did not finish". The last two also say to run the review with `/compass:run`. A review that did not finish is never shown as a pass. Desktop shows all columns. On iPhone, and on iPhone Duo where its width calls for it, there is one column of content, the title stays with `ellipsis`, and lesser columns use `narrowHide` and show through the row's `detail` button. Light and dark follow the hub through Ink tokens, and there is no sideways page scroll.

### Spec

- Empty: under the spec's text, a spec with no review says "Not reviewed. Run the review with `/compass:run`." A finished review with no findings says "No findings".
- Loading: a `Spinner` in the view. The `PageHeader` and tabs stay.
- Error: a bad-tone `Banner` and a retry `Button` for what could not be read. A spec that does not follow its format is plain text through `Markdown`. An unfinished review says "Review did not finish. Run the review again with `/compass:run`." and is not a pass.
- Filled: a back `Button`, the spec through `Markdown`, then each finding with a `LevelBadge`, kind, title, quote in `--ink-font-mono` and fix. Long text wraps. Desktop holds reading text to `--ink-content-max`. iPhone and iPhone Duo stack it in one column, and a wide table scrolls inside its own card. Light and dark follow the hub.

### Research

- Empty: an `EmptyState` says research topics go here and that the person researches one with `/compass:run`. With no project picked, it asks for one instead.
- Loading: a `Spinner` in the view. The `PageHeader` and tabs stay.
- Error: a bad-tone `Banner` with a retry `Button`. A topic file that cannot be read says so in its row, and the others still show.
- Filled: a `DataTable` in a flush `Card`: title as a `Button`, date and number of claims. It lists topic files only: the digests (`feedback-<date>.md`) and sources logs (`<topic>.sources.md`) in the same folder are never rows, and a folder holding only those is Empty. Desktop shows all columns. Narrow widths (iPhone, iPhone Duo where needed) keep the title with `ellipsis` and move date and claims to the row's `detail`. Light and dark follow the hub.

### Topic

- Empty: where the file holds "no user data", Users shows those words and no persona.
- Loading: a `Spinner` in the view. The `PageHeader` and tabs stay.
- Error: a bad-tone `Banner` with a retry `Button`. A file that does not follow its format is plain text through `Markdown`.
- Filled: a back `Button`, then the question, findings with sources and confidence line, users and what is not known, and a `CollapsibleSection` for the sources log with `defaultOpen={false}`. Dates and sources use `--ink-text-dim`. Desktop holds text to `--ink-content-max`. iPhone and iPhone Duo use one column, and long URLs wrap. Light and dark follow the hub.

### Feedback

- Empty: an `EmptyState` says digests go here: the person puts files in the feedback folder, then digests them with `/compass:run`. With no project picked, it asks for one instead.
- Loading: a `Spinner` in the view. The `PageHeader` and tabs stay.
- Error: a bad-tone `Banner` with a retry `Button`. A digest that cannot be read says so in its row, and the others still show.
- Filled: a `DataTable` in a flush `Card` of the digests, newest first, each name a `Button`. Desktop, iPhone Duo and iPhone show the same table, and the name stays with `ellipsis` when narrow. Light and dark follow the hub.

### Digest

- Empty: a digest is opened only from a row of Feedback. With nothing in it that read as an instruction, no text is marked as not followed.
- Loading: a `Spinner` in the view. The `PageHeader` and tabs stay.
- Error: a bad-tone `Banner` with a retry `Button`. A file that does not follow its format is plain text through `Markdown`.
- Filled: a back `Button`, then themes, points by file, and any instruction-like text with a `Badge` that says it was not followed, in words. Long text wraps. Desktop holds text to `--ink-content-max`, and iPhone and iPhone Duo use one column. Light and dark follow the hub.

### Strategy

- Empty: an `EmptyState` says the strategy goes here and that the person weighs ideas against the goals with `/compass:run`. With no project picked, it asks for one instead.
- Loading: a `Spinner` in the view. The `PageHeader`, tabs and `Segmented` control stay.
- Error: a bad-tone `Banner` with a retry `Button`. If only the strategy or only the priorities cannot be read, the other still shows. A file that does not follow its format is plain text through `Markdown`.
- Filled: `Segmented` set to Strategy, the status as a `Badge` with words ("proposal, not decided" or "decided by the user"), then goals, next, dropped and not known, then the priorities `DataTable` with its own status. Desktop shows all columns. iPhone and iPhone Duo use one column, keep the ticket column with `ellipsis` and move lesser columns to `detail`. Light and dark follow the hub.

### Roadmap

- Empty: an `EmptyState` says the roadmap goes here and that `/compass:run` can weigh ideas against the goals. Where the queue's `releases.md` is the roadmap, it says Compass writes no roadmap for this project.
- Loading: a `Spinner` in the view. The `PageHeader`, tabs and `Segmented` control stay.
- Error: a bad-tone `Banner` with a retry `Button`. A file that does not follow its format is plain text through `Markdown`.
- Filled: `Segmented` set to Roadmap, then the roadmap file through `Markdown` in a `Card`. Desktop holds text to `--ink-content-max`. iPhone and iPhone Duo use one column, and long lines wrap. Light and dark follow the hub.

### Launch

- Empty: an `EmptyState` says launch files go here and that the person drafts release notes or reports results with `/compass:run`. A project with no queue of ticket files is told that Launch needs one. With no project picked, it asks for one instead.
- Loading: a `Spinner` in the view. The `PageHeader` and tabs stay.
- Error: a bad-tone `Banner` with a retry `Button`. One bad file leaves the other files and releases showing. A file that does not follow its format is plain text through `Markdown`.
- Filled: one `Section` per release with the notes and announcement, each with a "draft, not sent" `Badge`, and a results `DataTable` with the result as a `Badge` with words. A release with only some files says which are missing. Desktop shows all five columns. iPhone and iPhone Duo keep the measure with `ellipsis`, move lesser columns to `detail` and scroll wide tables inside their own card. Light and dark follow the hub.

## Open questions

- Spec reviews: a review is a run, and no project file holds its findings. The ticket's design reads the last `compass:challenge` run for each spec from Orchestra's run records. It is not checked that they keep the findings and the spec's path. Is that right, or should a review be saved as a file?
- How does Compass serve the page: its own app with a server, or a page Orchestra draws?
- Should the new page keep what the simple page shows (version, on or off, commands, routines, recent runs and the API/Usage switch)?
- Should the page start any job (review, digest, release notes), or only read? The criteria ask only to show.
- Should it work on the phone address? The ticket says the hub's phone listener shows Orchestra's own views only, so "iPhone" is read as a screen size.
- Ink's `Markdown` draws nested bullets flat and leaves links to project files as text. Should Ink grow, or is that enough?
- The ticket says the views are tabs, with `SideNav` and `TabBar` outside the hub. The hub's code draws a plugin's pages as `SubNav` links inside its own `AppShell`. Is `SubNav` what the page should use, and is there a use outside the hub at all?
- Should an opened spec, topic or digest have its own address, so the browser's back works as the back `Button` does?
