# Ink proposal: markdown-nested-bullets

## Need

Ink's `Markdown` draws a nested bullet list as one flat list, so a reader cannot tell which bullets belong under which (a known limit recorded on ticket 92). The parser in `Ink/react/src/components/Markdown.tsx` drops each bullet's leading spaces. This is a bug fix.

## Screens

No screen changes its own code or layout. Each one below draws text through `Markdown`, and shows nesting where that text has it once its plugin carries the fixed Ink.

- Gallery, Markdown card: `Ink/gallery/src/Gallery.tsx`. Its `MARKDOWN_SAMPLE` gains nested bullets (see Mockup).
- Atelier, through `Prose`: `Plugins/atelier/app/src/components/Text.tsx`, used by `views/Flows.tsx` and `views/Designs.tsx`.
- Compass: `components/PlainText.tsx` and `views/Feedback.tsx`, `Launch.tsx`, `Research.tsx`, `Specs.tsx`, `Strategy.tsx`, under `Plugins/compass/app/src/`.
- Foundry: `views/create/Cards.tsx`, `views/review/HistoryCard.tsx`, `views/review/OthersCard.tsx`, `views/routines/SkillDetail.tsx`, `views/routines/SkillPicker.tsx` and `views/store/FileRow.tsx`, under `Plugins/foundry/app/src/`.
- Foundry chat text, `Plugins/foundry/app/src/views/create/Text.tsx`, is **not** fixed by this change when the text has no code fence: it gives each line its own `Markdown`, so no bullet has a parent. It stays flat, and changing it is outside this proposal.

## Change

Bug fix. No token and no component is new, changed, removed or renamed in name or interface. `Markdown` is **changed** in how it draws, and the gallery sample changes with it.

`Markdown.tsx`:

- A bullet keeps its indent. A tab counts up to the next multiple of 4 spaces.
- A bullet indented 2 or more spaces past the bullet above it at the current level is that bullet's child, drawn as a `<ul>` inside its `<li>`. One space is not enough, so uneven typing does not nest.
- A bullet indented less closes levels until it reaches one whose indent is no greater than its own, then follows the same rule.
- The first bullet of a list sets the top level, even if it is indented. A later bullet indented less than it joins the top level.
- A blank line followed by an indented bullet (2 or more spaces past the top level) does not end the list. A blank line otherwise ends it, as today.
- Depth has no limit.
- Each item's text is still drawn by the same inline rules. Only http(s) links become links, so links to project files stay text.
- Everything else parses as today: numbered lines and indented continuation lines gain no new behavior, and bullets inside a code block stay code.

`Markdown.module.css`:

- The existing `.doc ul` rule covers every level: each indents by `--ink-space-5` and spaces its items by `--ink-space-1`.
- One rule is added so a child list sits as far below its parent's text as siblings sit from each other: `.doc li > ul { margin-top: var(--ink-space-1); }`.
- Markers are the browser's own for each depth (disc, circle, square).

## Props

None. `Markdown` keeps `text: string` and `skipTitle?: boolean`, and no export is added, removed or changed.

## States

- Empty: empty text draws nothing, as today.
- Loading: none of its own. `Markdown` draws the text it is given.
- Error: none of its own. Uneven indents still draw every bullet, by the rules above.
- Filled, flat list: looks as before.
- Filled, nested list: each child level is indented one step under its parent.
- Light and dark: text and markers follow `--ink-text`, and links follow `--ink-accent-text`. No color is added.
- Desktop, iPhone Duo (both ways) and iPhone: the same drawing. Each level takes `--ink-space-5` of width, and long words wrap as they do now, so deep lists get narrower on a phone but need no separate layout.

## Mockup

The gallery sample's list, in Markdown:

```
- Read **every** changed file, and the `tests` beside it
  - Start with the diff
  - Then the callers
    - Across layers too
- Follow *each* call across layers; see [the docs](https://example.com/docs)
- A link like [this](javascript:alert) stays text
```

As drawn, the same in light and dark and at every width:

```
  • Read every changed file, and the tests beside it
      ◦ Start with the diff
      ◦ Then the callers
          ▪ Across layers too
  • Follow each call across layers; see the docs
  • A link like [this](javascript:alert) stays text
```

A narrow iPhone, where wrapped text stays aligned with its own level:

```
  • Read every changed file,
    and the tests beside it
      ◦ Start with the diff
      ◦ Then the callers
          ▪ Across layers
            too
```
