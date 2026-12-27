---
name: ink-rules
applies: Any change to Ink's tokens, React components, gallery, brands or design document
---
# Ink's rules: tokens only, light and dark, gallery coverage

## Investigate

- Read `Ink/README.md`'s rules and `Ink/tokens/tokens.json`, the only source of values.
- In each changed component, CSS Module or style object, look at every added colour, size and font: it must be a token (`var(--ink-...)`). This covers hex, `rgb()`, `hsl()`, colour names, `px`, `rem`, `em` and font family names.
- A token added or changed in `tokens.json` needs a value in both `light` and `dark` (or one in `base`), and custom properties are named `--ink-*`.
- For each component or token the change adds or exports: is it shown in `Ink/gallery/src/Gallery.tsx`? Grep the gallery for its name. An export added to `Ink/react/src/index.ts` with nothing in the gallery is a finding, even when the gallery file is not part of the change.
- A new component is listed under "Components" in `Ink/README.md`. No new dependency in a `package.json` unless the change says why.

## Levels

- **Critical** — a change that leaves a theme unusable: a token used with no value in light or in dark.
- **Medium** — a raw colour, size or font added where a token belongs; a new exported component or token with no gallery page or swatch; a hand edit to a generated file.
- **Low** — the README's component list not updated; a rule of Ink kept in letter but not in spirit.

## Not a finding

- Raw values in `Ink/tokens/tokens.json` and `Ink/brands/`, where values are defined.
- Lines the change does not add or alter, even when they break a rule.
- The `0` value, percentages and unitless numbers such as `flex` or `opacity`.

## Example

```json
{
  "level": "medium",
  "title": "Raw colour in the Badge's border",
  "file": "Ink/react/src/components/Badge.module.css",
  "start_line": 4,
  "end_line": 4,
  "blurb": "The new border uses `#cccccc`. It stays light in dark mode. Use `var(--ink-line)`.",
  "confidence": "high"
}
```
