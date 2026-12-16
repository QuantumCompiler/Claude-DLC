---
name: counsel-review-ink-only
applies: Any change to counsel-review's app
when: ["Plugins/counsel-review/app/**", "Ink/**"]
---
# counsel-review: styled only by Ink

## Rules
- Every color, size, space, radius and font comes from Ink: an Ink component from `@ink/react`, or a `var(--ink-*)` token in a `style` or a CSS Module. No hex or rgb colors, no pixel sizes other than 1px borders, no other font. No CSS from `assets/app.html` is carried over.
- The app imports Ink only as `@ink/react` and `@ink/tokens` (and `@ink/tokens/tokens.css`, `@ink/react/base.css`), never by a relative path into `vendor/` or `Ink/`.
- `Plugins/counsel-review/app/vendor/ink/` is a copy made by `node Ink/scripts/sync.mjs`: never write in it. A general component Ink lacks goes in `Ink/react/src/components/` (exported from `Ink/react/src/index.ts`, styled from tokens only, shown in `Ink/gallery/src/Gallery.tsx`); something only counsel-review needs stays in `app/src/`.
- No runtime dependency beyond React and React DOM: no router, state, data, markdown or fetch library.
- `app/index.html` has no inline script or style; `app/dist/` is made by the build, never by hand.
- One primary button per view. Sentence case. Ids, paths, commands, branches and figures in `Mono`.

## Files
- Ink/react/src/index.ts

## Review
- No hard-coded color, size or font in `app/src/`; nothing edited under `app/vendor/`.
- No import of Ink by a relative path.
