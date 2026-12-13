---
name: docs-drift
applies: Changes to behaviour, commands, configuration, environment variables or public APIs in a repository with docs, READMEs or doc comments
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.2.0
---
# Docs drift

Find documentation that this change made untrue: a README step that no longer works, a config option that was renamed, a doc comment describing the old behaviour. Wrong docs cost more than missing ones, because people trust them.

## Investigate

- For each changed name (function, flag, command, environment variable, config key, endpoint, file path), grep the docs: README files, `docs/`, doc comments, `--help` text, examples, changelogs, `.env.example`, CI or deploy scripts that echo instructions.
- Behaviour: does a doc comment on a changed function still describe what it does now (its arguments, return value, errors and side effects)?
- Commands and setup: does a documented command, script name, port or path still exist and work the same way? Is a new required step (a migration, an environment variable, a dependency) missing from the setup docs?
- Configuration: is a new option documented where the others are, with its default? Is a removed or renamed one still documented?
- Examples: does a code example in the docs still compile against the changed API?
- Changelog: if the repository keeps one, does a user-visible change have an entry?

## Levels

- **Critical**: following the docs now breaks something or does harm: a setup step that fails, a documented default that is no longer the default for a security setting, a destructive command whose meaning changed.
- **Medium**: docs that describe old behaviour, options or names a user will look for; a new required step or setting that isn't documented.
- **Low**: a stale example or doc comment detail; a missing changelog entry.

## Not a finding

- Docs that were already wrong before this change, unless the change makes them worse.
- Writing style, typos and formatting.
- A request for docs on something that has none and didn't change.

## Example

```json
{
  "level": "medium",
  "title": "README still tells people to set API_URL",
  "file": "src/config.ts",
  "start_line": 12,
  "end_line": 12,
  "blurb": "The change renames the `API_URL` environment variable to `BACKEND_URL` and drops the fallback. The README's setup section and `.env.example` still set `API_URL`, so anyone following them gets the default `localhost` backend without noticing.",
  "beyond_diff": "README.md:41 and .env.example:3 both use API_URL.",
  "fix": "const backend = process.env.BACKEND_URL ?? process.env.API_URL",
  "fix_lang": "ts",
  "confidence": "high"
}
```
