# Design a ticket

Orchestra writes the design: its routine `atelier:ui-spec` drafts the ticket's `## Design` section, and `atelier.py design-check` checks it after each round.

1. **Find the ticket**, a file `<queue>/tickets/<n>.md`. Read it. Ask with the question tool only what the ticket leaves open and only the user can decide (who it is for, what must not change).
2. **Save the job** as a file in the session's scratch folder, outside the repository: the ticket's number and title, the user's words, and what is still open.
3. **Run it.** Call the skill `orchestra:run` with `--pack atelier:design --routine atelier:ui-spec --job <the job file> --files <the ticket file>`, adding `docs/design/<n>.md` when the section needs a document, and follow it. When the user gave a dollar limit (`--max-usd 5`, "spend up to $5"), add `--max-usd <dollars>` to the call: without it the run stops at $2 or their own lower limit. Never add one they did not ask for. If a run ends `stopped (budget)`, say so and that this flag raises it.
4. **After the run**, show the section that was written and ask whether it is right. Change what they ask for. Nothing is built from the design without the user's yes.

The section has four labels: Screens, Ink parts, States, Checked at (desktop, iPhone Duo both ways, iPhone, in light and dark). It names Ink's tokens and components and never a raw colour, size or font.
