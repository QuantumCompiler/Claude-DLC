---
name: mockup-format
applies: Drawing the directions for a ticket's screen
---
# The format of mockups

## Rules
- The files are in `docs/design/<n>/`: `README.md`, `direction-a.html`, `direction-b.html`, and `direction-c.html` when three are asked for. `vendor/ink/` holds Ink's styles; nobody edits it. Change nothing outside `docs/design/`, and never the ticket.
- `README.md` is the title `# Mockups for ticket <n>: <title>`, then for each direction `## A: <name>`, `For: <one sentence: who or what moment it serves best>` and `Differs: <one line: how it differs from the others>`. No `<...>` placeholder is left.
- A ticket whose `## Design` says `Screens: none` gets the line `No screens: <why>` directly under the title, and no direction file.
- Read `vendor/ink/kit.css` first. A direction file has `<!doctype html>`, `<html lang>`, a viewport meta and a `<title>`, and links only `vendor/ink/tokens.css`, `vendor/ink/base.css`, `vendor/ink/theme.css` and `vendor/ink/kit.css`.
- The bar is `<nav class="mk-bar">` with links to `#filled`, `#empty`, `#loading` and `#error` and the radios `theme-auto`, `theme-light` and `theme-dark`. The states are sections inside `<div class="mk-states">`, each with `data-state` and the same `id`; several screens use `<screen>-<state>` ids, and every state has a link to it.
- Each direction is a different idea of the screen: another layout, another first thing seen, another way through the task. Never a recolour or a reorder.
- Real, specific sample content, no lorem ipsum. All four states designed, each saying what happened and what to do. One primary action per screen.
- A column the person reads to decide (a status, a result, a level) is shown in the row at every width: under the name on a phone, never only behind a disclosure.
- A screen inside an existing app draws that app's frame as its code draws it (read the code): the same menu items and pickers, in every direction. Invent no menu item. Add no column or fact that the design and the project's formats do not give.
- The app's own menu is `<aside class="ink-side" data-frame="app">`. When the design has `Menu:` or `Columns:` lines, draw every menu item and table column from them and no other; the check compares.
- The directions differ on a phone too, not only on a wide screen.
- It works at 1440x900, iPhone Duo open both ways (1000x703, 703x1000) and iPhone (393x852), with no page wider than the screen.
- No script, event attribute, frame or form action; nothing loaded from outside; no `url()` but `url(#id)`. Every link leads to an id in its own page. Do not write `dist/`: `mockup.py build` makes it.
- No raw colour, size or font: Ink's classes and `var(--ink-...)` only.

## Review
- Each direction is a different idea of the screen, not a recolour or a reorder.
- Each acceptance criterion of the ticket is answered in every direction, with nothing invented.
- All four states say what happened and what to do; one primary action per screen.
- At 393 wide, every status, result and level is readable without opening anything.
- The app's frame matches its code, and is the same in every direction.
- The directions are still different at 393 wide.
- Nothing is wider than the screen at the four sizes.
- README.md says truly what each direction is for and how it differs.
