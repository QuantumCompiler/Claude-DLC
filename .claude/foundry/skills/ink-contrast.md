---
name: ink-contrast
applies: Changes to a colour token, or to which text colour sits on which background
---
# Contrast pairs a change touches

## Investigate

- When a colour in `Ink/tokens/tokens.json` changes, find the pairs it is in, in `Ink/tokens/contrast.mjs`, and work out both light and dark. Text needs 4.5:1; large text, borders and focus marks need 3:1.
- When a component or CSS Module puts a text token on a background token, is that pair in `contrast.mjs`? A pair the change introduces that the script does not check is a finding; work out its ratio and say it.
- A pair removed from `contrast.mjs`, or a minimum lowered there, needs a reason in the change.

## Levels

- **Critical** — text the change makes unreadable (under 3:1) in either theme.
- **Medium** — a text pair under 4.5:1 or a mark under 3:1 that the change introduces; a check removed or weakened with no reason.
- **Low** — a new pair that passes but is missing from `contrast.mjs`.

## Not a finding

- Pairs the change does not touch.
- Colour that only decorates, where the same thing is also said in words.

## Example

```json
{
  "level": "medium",
  "title": "Faint text on the accent tint is 2.4:1 in dark",
  "file": "Ink/react/src/components/Banner.module.css",
  "start_line": 9,
  "end_line": 9,
  "blurb": "The new hint uses `--ink-text-faint` on `--ink-accent-soft`, 2.4:1 in dark. Use `--ink-text-dim`.",
  "confidence": "high"
}
```
