---
name: orchestra-ink-only
applies: Any change to Orchestra's app
when: ["Plugins/orchestra/app/**", "Ink/**"]
---
# Orchestra: the app is styled only by Ink

## Rules
- Every color, size, space, radius and font comes from Ink: an Ink component from `@ink/react`, or a `var(--ink-*)` token in a `style` or a CSS Module. No hex or rgb colors, no pixel sizes other than 1px borders (including component props such as `Grid min`), no other font.
- The app imports Ink only as `@ink/react` and `@ink/tokens` (and `@ink/tokens/tokens.css`, `@ink/react/base.css`), never by a relative path into `vendor/` or `Ink/`.
- `Plugins/orchestra/app/vendor/ink/` is a copy made by `node Ink/scripts/sync.mjs Plugins/orchestra/app`: never write in it. A general component Ink lacks goes in `Ink/react/src/components/` (exported from `Ink/react/src/index.ts`, styled from tokens only, shown in `Ink/gallery/src/Gallery.tsx`) and is re-synced; something only Orchestra needs stays in `app/src/`.
- No runtime dependency beyond React and React DOM: no router, state, data or fetch library. `app/package.json` changes only when the job asks for it.
- `app/index.html` has no inline script or style; `app/dist/` is made by the build, never by hand, and is committed with the change.
- One primary button per view. Sentence case. Money, ids, paths and folder names, commands and token counts in `Mono`; numbers tabular.

## Files
- Ink/react/src/index.ts

## Review
- No hard-coded color, size or font in `Plugins/orchestra/app/src/`; nothing edited under `app/vendor/`.
- No import of Ink by a relative path; no new runtime dependency.
- Every path, folder name, id, command and figure shown is in `Mono`.
