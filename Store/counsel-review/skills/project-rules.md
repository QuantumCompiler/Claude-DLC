---
name: project-rules
applies: Any change in a repository with CLAUDE.md, ADRs or contributing docs
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Project rules

Find places where the change breaks the repository's own written rules. The repository's documents are the authority here, not general best practice.

## Investigate

- Find the rules: `CLAUDE.md` files (root and in the folders the change touches, and their parents), `AGENTS.md`, `CONTRIBUTING.md`, ADRs (`docs/adr*`, `documentation/adrs/`), architecture docs, lint configs that encode conventions.
- Read the rules that apply to the touched folders: layer and dependency rules (e.g. Presentation must not import Data), module boundaries, naming, required tests, required docs updates (ROADMAP, MILESTONES, changelog), forbidden APIs.
- Check each changed file against those rules. Quote the rule and where it is written in the blurb.
- Checklists in `CLAUDE.md` ("a new module brings its tests and previews") apply to the change as a whole: check them once.
- If the repository has no written rules, report nothing.

## Levels

- **Critical** — breaks a rule the repo marks as an invariant or enforces mechanically (the check will fail in CI).
- **Medium** — breaks a stated rule that the repo relies on (layering, required tests or docs).
- **Low** — departs from a stated convention (naming, file placement).

## Not a finding

- Rules you infer rather than read — every finding must cite the document and the rule.
- Conventions the codebase visibly doesn't follow anywhere else (the rule is stale; mention it once as Low at most).

## Example

```json
{
  "level": "medium",
  "title": "View model imports SwiftUI, against ADR 0007",
  "file": "Sources/Presentation/Settings/ViewModels/SettingsViewModel.swift",
  "start_line": 2,
  "end_line": 2,
  "blurb": "ADR 0007 (`documentation/adrs/darwin/presentation-mvvm.md`) says view-models never import the UI framework, so they stay testable without a host. This one imports SwiftUI to use `Color`.",
  "beyond_diff": "The layer card `Sources/Presentation/CLAUDE.md` repeats the rule as an invariant.",
  "fix": "Move the colour choice into the view and expose a `Status` enum from the view-model.",
  "confidence": "high"
}
```
