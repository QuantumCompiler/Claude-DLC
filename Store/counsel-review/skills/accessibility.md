---
name: accessibility
applies: Changes to user interface code: HTML, templates, components, styles, or UI strings
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.2.0
---
# Accessibility

Find changes that make the interface harder or impossible to use with a keyboard, a screen reader, zoom, or without colour: the kind of break no visual check notices.

## Investigate

- Read each changed component whole, and the markup it renders, not just the changed lines.
- Controls: is everything clickable a real `button` or `a` (or has a role, a tab stop and key handling)? A `div` with an `onClick` alone can't be reached by keyboard.
- Names: does every control, image, icon button and form field have an accessible name (visible label, `aria-label`, `alt`, `label for`)? Is decorative imagery hidden (`alt=""`, `aria-hidden`)?
- Focus: after a dialog opens, a route changes or an item is deleted, where does focus go? Is the focus outline removed in the changed styles without a replacement?
- State: are expanded, selected, checked, disabled and invalid states exposed (`aria-expanded`, `aria-selected`, `aria-invalid`, `disabled`), not only drawn?
- Live changes: are errors, toasts and loading states announced (`role="alert"`, `aria-live`) when they appear without a page load?
- Colour and size: does the change carry meaning by colour alone, lower text contrast below 4.5:1, fix sizes in `px` that stop text from scaling, or hide content at 200% zoom?
- Look at the project's existing components (grep for the same pattern) to see how it already solves this; a change that skips the shared accessible component is evidence.

## Levels

- **Critical**: a task can't be done with a keyboard or a screen reader at all: an unreachable control, a focus trap, a form field with no name on a required step.
- **Medium**: it can be done, but with real difficulty: focus lost after an action, a state not announced, an icon button with no name, contrast clearly below 4.5:1.
- **Low**: a rough edge: redundant or misleading labels, a missing `alt=""` on decoration, heading levels out of order.

## Not a finding

- Visual design preferences that don't affect access.
- A pattern the project uses everywhere already, unless this change makes it worse; mention it once as context, not as a finding.
- Anything another review skill owns better (logic bugs, missing tests), unless it also blocks access.

## Example

```json
{
  "level": "critical",
  "title": "Delete control can't be reached by keyboard",
  "file": "src/components/FileRow.tsx",
  "start_line": 42,
  "end_line": 44,
  "blurb": "The delete control is a `div` with an `onClick` and no role, tab stop or key handler, so keyboard and screen reader users can't delete a file at all. It replaced a `button` in this change.",
  "beyond_diff": "FileRow is used in the uploads list and the trash view, so both lose keyboard deletion.",
  "fix": "<button type=\"button\" aria-label={`Delete ${file.name}`} onClick={onDelete}>",
  "fix_lang": "tsx",
  "confidence": "high"
}
```
