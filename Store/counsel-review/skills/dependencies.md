---
name: dependencies
applies: Changes to package manifests or lock files
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Dependencies

Find risk brought in by new, upgraded or removed third-party packages.

## Investigate

- Manifests and lock files in the change: `package.json`/lock, `requirements*.txt`, `pyproject.toml`, `Pipfile`, `go.mod`, `Cargo.toml`, `Gemfile`, `Package.swift`, `build.gradle`, `pom.xml`, `*.csproj`.
- New packages: is it needed (does the project or the standard library already do this)? Is the name exactly right (typosquats like `reqeusts`)? Is it maintained?
- Versions: unpinned or wide ranges (`*`, `latest`, `>=`) where the project otherwise pins; a manifest change without the matching lock file change, or the reverse.
- Major upgrades: breaking changes in the package's changelog that the code still depends on — grep for the APIs used.
- Licences: a copyleft licence (GPL, AGPL) brought into a project that isn't, when you can tell from the package metadata in the repo or lock file.
- Install scripts and native builds: packages that run code at install time.
- Don't guess facts you can't check from the repository; say what to verify instead and set confidence accordingly.

## Levels

- **Critical** — a likely typosquat or known-compromised package, or an upgrade that breaks code that is used.
- **Medium** — an unpinned dependency, a lock file out of step with the manifest, or a licence conflict.
- **Low** — an unnecessary dependency or a minor version concern.

## Not a finding

- Routine patch or minor bumps with no API change used by the code.
- Dev-only tooling version changes, unless they break the build.

## Example

```json
{
  "level": "medium",
  "title": "New dependency added to package.json but not to the lock file",
  "file": "package.json",
  "start_line": 27,
  "end_line": 27,
  "blurb": "`date-fns` is added to `dependencies` but `package-lock.json` isn't updated, so CI's `npm ci` will fail and every developer will resolve a different version.",
  "confidence": "high"
}
```
