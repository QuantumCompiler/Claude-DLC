# One button row above the prompt for every Claude-DLC plugin

## Today

Orchestra's mod draws the row, places Counsel Review's `openButton` by name, and hides Counsel Review's own row by
name. A third button (Project Atlas) would mean editing both mods.

## The plan

One small mod file, `Ink/mod/buttonRow.tsx`, the same in every plugin, naming no plugin:

- A plugin draws its own button as its component `openButton` (key `claude-dlc-button-<plugin>…`) and calls
  `buttonRow(on)`. For no button (Project Atlas outside a repository with an `atlas.json`) its hook returns `next(e)`.
  The plugin draws it because a mod cannot hand `$` to a callback from another file.
- Its `AbovePrompt` hook adds its button to its own row, and to any row that already carries the shared marker.
- Its `AbovePromptList` hook keeps the marked row with the most buttons and drops the other marked rows. Rows without
  the marker (other people's plugins) are never touched.

Adding a plugin then edits only that plugin. `Ink/scripts/sync.mjs` copies the file into each plugin, with `--check`,
as it does for the React components.

## Proven, and not

A prototype, run 2026-12-16 in a terminal session on CLI 2.1.345: three plugins made one row, an unrelated plugin's row
stayed, each press ran in its own plugin, and one plugin alone drew its own row. **Not tried:** the desktop app.

The order of the buttons follows the engine's plugin order; the plugins do not choose it.

## Steps

1. Orchestra: add `Ink/mod/buttonRow.tsx` and its sync, use it, and remove the by-name placing and hiding.
2. Counsel Review, after that: use it in place of `openButton`.
3. Project Atlas: use it from its first button.

**The order matters.** An older Orchestra hides Counsel Review's row by name, which could be the shared one. So
Orchestra ships first; until Counsel Review follows, the two buttons sit in two rows.
