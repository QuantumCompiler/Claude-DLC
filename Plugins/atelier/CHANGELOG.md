# Changelog

## 1.10.10

- `/atelier:create` now names the right folder for your own design format: `.claude/orchestra/skills/` in the project. A copy put in `.claude/orchestra/implementation-skills/`, as it said before, was never used; move it to `skills/`.

## 1.10.9

- On an iPhone held on its side, the camera cutout no longer covers the menu. On a touch screen, tapping a field does not zoom the page.

## 1.10.8

- Text keeps its size on a phone held on its side and on the open iPhone Duo.

## 1.10.7

- The copy of Ink's server code is 0.18.1 (a phone listener's socket timeout). Atelier serves no phone page, so nothing behaves differently.

## 1.10.6

- The copy of Ink is 0.18.0: it adds `ProjectName`, a project's name with its mark, which Atelier does not use yet, so nothing behaves differently.

## 1.10.5

- Adding or removing an Ink icon asks for your approval, as a new component does.

## 1.10.4

- The Ink change flow asks and marks a change breaking only for what Ink exports: a change to an internal type no longer counts.
- The project's `ink-sync-atelier` routine now builds Atelier's app, so the pages Atelier ships carry the Ink change.

## 1.10.3

- The app's copy of Ink is 0.17.1: links in the text the pages show can be read, and are underlined.

## 1.10.2

- The app's copy of Ink is 0.17.0: nested bullets in the text the pages show are drawn nested instead of flat.

## 1.10.1

- The app's copy of Ink is 0.16.0 (a `Segmented` option can take a color); the pages look as before.

## 1.10.0

- **The tabs are in alphabetical order**, here and in the hub: Designs, Flows, Ink drift, Reviews. The page still opens on Designs.

## 1.9.0

- **The page has a short, lasting address**, `http://127.0.0.1:47831/atelier`, when opened on its own with `/atelier:info open`. The first open in a browser uses a one-time link that sets the key; no address carries the key. In the hub, nothing changes.

## 1.8.0

- **The hub shows Atelier's own page**, in place of the simple one: Designs, Flows, Reviews and Ink drift, read only. The version and routines are in `/atelier:info`.
- A ticket's mockups are side by side, and **Enlarge** gives one the whole row and a taller frame (**Shrink** puts it back). To choose a direction you copy the words the page shows into a session; the page records nothing.

## 1.7.0

- **Atelier can change Ink.** The flow `atelier:ink-change` writes a proposal (`atelier:ink-propose`), builds it with `atelier:ink`, asks you to approve it when the diff needs that, raises Ink's version and CHANGELOG with the project's `ink-version`, and syncs every carrier with `ink-carriers`. `/atelier:design` offers it and opens one PR.
- A script decides from the diff against the merge base with `origin/main`: a new component, export or token, a changed token value, or a breaking change stops for your yes; a gallery-only change or a bug fix does not. When it cannot tell, the run fails.
- The flow requires the owns check. `persona.json` `owns` now lists Ink's design layers.

## 1.6.0

- **Ink changes.** The routine `atelier:ink` (pack `atelier:ink`) builds a change to Ink's design layers: tokens, React components, gallery, brands, `Ink/README.md` and `docs/ink-design.md`. Its check builds Ink and runs Ink's server tests; Foundry's review routine `ink` is required, and its medium findings go back to a fix round. Atelier's `ui-review` is not a gate on it.
- The implementation skill `atelier-ink-rules` states the layers, the token-only rule, gallery coverage and deprecated aliases.
- Needs Orchestra 0.99.0 or later.

## 1.5.2

- The UI gate no longer reports `var(--ink-font-ui)` or `var(--ink-font-mono)`, Ink's own font tokens, as a raw font when one is the whole value. A fallback, a list or any other name is still reported, and each font declaration on a line is now checked.

## 1.5.1

- A design may list the app's `Menu:` and each table's `Columns:`; the mockup check then refuses any other menu item or column, and a direction with no app menu.

## 1.5.0

- **Ink drift.** The job `atelier ink-drift` reports, by file and line, each raw colour, size or font in the apps and Ink's components, and each element an app may have hand-rolled where Ink has a part, in `docs/design/drift/<date>.md`.
- **Gallery check.** The job `atelier gallery-check` reports each Ink export with no gallery page and each token with no swatch, in `docs/design/gallery/<date>.md`.
- Both are scripts in `scripts/reports.py`: report only, no model. `/atelier:design` has a row for each.

## 1.4.1

From the first real `screen-design` run (ticket 92):

- The mockup check refuses a status badge behind a disclosure in a table cell, which hid review results on a phone.
- The mockup and design formats say: keep the column a person decides by visible at every width; draw the existing app's frame as its code does, with no invented menu item or column; directions differ on a phone too.

## 1.4.0

- **Flows.** The routine `atelier:flows` writes `docs/design/flows/<name>.md`: journeys, the screen map and each screen's states, with no invented user. `scripts/docs.py` starts and checks it.
- **Copy.** The routine `atelier:copy` lists each string of a screen's code with the proposed wording and why, in `docs/design/copy/<name>.md`. It edits no code.
- **Usability review.** The job `atelier usability-review` ($2) reports whether a person can finish the task, as findings with file and lines, and writes `docs/design/reviews/<name>.md`.
- `screen-design` writes the flows before the mockups, with a $10 budget; `design-then-build` has $16.
- `/atelier:design` has rows for flows, usability review and copy.

## 1.3.0

- **Mockups.** The routine `atelier:mockups` (pack `atelier:mockup`, $6) draws two or three directions for a ticket's screen as standalone HTML files in `docs/design/<n>/`; `scripts/mockup.py` prepares, checks, shows and records them. The copies to open, with Ink's styles inside, are built into `docs/design/<n>/dist/`, since a local page in the browser pane loads no other file.
- **A choose step.** The new flow `atelier:screen-design` writes the design, draws the directions and asks which to take; the choice lands in the ticket's `## Design`. `design-then-build` runs it, with a $14 budget.
- `/atelier:design` has a row for mockups.
- In a flow, `design-check` no longer judges tickets the design step did not change (`atelier.py design-snapshot`).
- Needs Orchestra 0.93.0 or later.

## 1.2.0

- **The command is `/atelier:design`.** It was `/atelier:review`, and does the same two jobs. The old name still works for two releases: a prompt hook names the new command and runs it.

## 1.1.1

- Atelier declares the activity words for its jobs and routines in `persona.json`.

## 1.1.0

- **A page in Orchestra's hub.** Atelier declares a title and an icon, and Orchestra 0.87.0 draws its page: whether it is on, its commands, its routines and its recent runs.

## 1.0.3

- **Agents name a model family, not a version.**
- Needs Orchestra 0.81.0, which applies the approved model of each family. With Orchestra off, its agents run Claude Code's own latest model of their family.

## 1.0.2

- **A higher cap reaches the design run.** `/atelier:review` passes a `--max-usd` you give it on to the run. The $2
  never raises a lower limit of your own.
- **The draft agent runs on Claude Sonnet 5.6.**

## 1.0.1

- **A design run stops at $2.** `packs/design.json` sets `max_usd: 2`; `--max-usd` raises it for one run. Needs
  Orchestra 0.78.0, the first that reads a cap from a stage pack.

## 1.0.0

- **The Atelier persona.** `/atelier:review` writes a ticket's `## Design` section on Orchestra (routine `atelier:ui-spec`,
  pack `atelier:design`, checked by `atelier.py design-check`) or reviews a change's UI code; `/atelier:create` adds the
  gate to a build routine; `/atelier:info` prints what is ready. The flow `atelier:design-then-build` designs a ticket,
  asks, then runs the project's `ticket` routine.
- **The UI gate, `atelier ui-review`.** A job pack of script steps (no model, no screenshots) that reads the lines a change
  adds to UI files and judges them against Ink and the ticket's `## Design` section. Critical (a remote asset) and medium
  (a raw colour or font, an incomplete design) stop a build; low only warns. Named in a routine's `review_gate` after
  Foundry's. Needs Orchestra 0.74.0.
