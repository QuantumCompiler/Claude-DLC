---
name: ink-breaking-changes
applies: Changes to Ink's exports, component props, token names or CSS custom properties that the plugins' apps use
---
# Breaking changes in Ink

## Investigate

- The contract is `Ink/react/src/index.ts` (every export), each component's props and types, the token names in `Ink/tokens/tokens.json` (and so `--ink-*`), and the class names the shared mod and server code rely on.
- For each removed, renamed or retyped one, grep the plugins' own code (`Plugins/*/app/src`, not `vendor/`) and `Ink/gallery/src` for the old name. Name the files that still use it.
- A prop that becomes required, a changed default or a changed value of an existing token changes every plugin's look or build at its next sync.
- Is the change said in `Ink/README.md`, and does Ink's version in `Ink/package.json` move?

## Levels

- **Critical** — an export, prop or token removed or renamed while code still uses the old name, or that any plugin's app could use.
- **Medium** — a changed default or existing token value, or a newly required prop, with nothing that says so.
- **Low** — a deprecation or contract change that is handled but not written down.

## Not a finding

- A new export, an optional prop, a new token.
- A rename inside one component that nothing outside it can see.

## Example

```json
{
  "level": "critical",
  "title": "`StatCard` renamed while plugin apps import it",
  "file": "Ink/react/src/index.ts",
  "start_line": 3,
  "end_line": 3,
  "blurb": "`StatCard` is now `MetricCard`. Two plugin apps still import `StatCard`, so their next build fails.",
  "confidence": "high"
}
```
