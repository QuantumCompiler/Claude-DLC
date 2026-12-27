---
name: design-format
applies: Writing a ticket's design section
---
# The format of a ticket's design

## Rules
- The design of a ticket is one `## Design` section in `<queue>/tickets/<n>.md`, after the acceptance criteria. Change that section only: the ticket's header, description and criteria are not yours. A design that is bigger than a section goes in `docs/design/<n>.md`, and the section links to it.
- The section is a list with these four labels, each with text: `- **Screens:**` what each screen or panel shows; `- **Ink parts:**` the Ink components and tokens it is built from, by name; `- **States:**` empty, loading, error and filled; `- **Checked at:**` desktop, iPhone Duo (both ways) and iPhone, in light and dark.
- Design with Ink only: name its tokens (`--surface-1`, `--space-4`, `--text-dim`) and components (`Card`, `Table`, `Button`). Never write a raw colour, size or font. If Ink has no part for it, say so as an open question.
- Every acceptance criterion of the ticket is answered by something in the section. Say only what the ticket and the project's files say; an unknown is an open question for the user.
- A column the person reads to decide (a status, a result, a level) stays visible at every width; say which column that is.
- For a screen inside an existing app, a line `Menu: <item>, <item>` names the app's menu items as its code draws them. For each table, a line `Columns: <name>, <name>` names its columns. The mockups may draw no other.
- Use plain words and short sentences.

## Review
- Exactly one `## Design` section, with the four labels, each with text.
- Each acceptance criterion has a screen, a part and a state that answers it.
- No raw colour, size or font; each part is named as Ink names it.
- Nothing outside the `## Design` section changed.
