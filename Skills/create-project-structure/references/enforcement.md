# Enforcing the layers

A rule with no teeth is a suggestion. Agents in particular will take the shortest import path that compiles; only a failing check stops it. Enforcement has three parts: **one declaration**, **the layering check**, and **the layer-context check** — and every rule is **proven against a planted violation** before it is trusted.

## 1. One declaration: the module map

Exactly one place states, for every module: its **layer**, and the modules it **may depend on** (its declared edges). The build and every check read it; nothing restates it except the module-map ADR's table, which the layer-context check holds equal.

Prefer the build's own declaration when it can carry the information — then the declaration *is* the build and cannot drift:

| Ecosystem | The declaration |
|---|---|
| C/C++ (CMake) | a `cmake/modules.cmake` listing `module layer deps…` rows; a function creates one static library per module and links exactly its row |
| Swift (Xcode) | the project's framework targets, named `<Layer><Module>`, and their declared target dependencies |
| Swift (SwiftPM) | `Package.swift` targets and their `dependencies` |
| Kotlin/Java (Gradle) | `settings.gradle(.kts)` modules named `:<layer>:<module>` and each module's `dependencies { }` |
| Rust | the Cargo workspace members and their `[dependencies]` |
| .NET | one project per module and its `ProjectReference`s |
| Go | packages under `<layer>/<module>`, plus a map file for allowed edges |
| Python | the package tree plus the import-linter contract in `pyproject.toml`/`.importlinter` |
| TypeScript | workspace packages + their `package.json` deps, or Nx project tags, or a `dependency-cruiser`/`eslint-plugin-boundaries` config |
| Dart/Flutter | packages per module (melos workspace) and their `pubspec.yaml` deps |
| Anything else | a single `architecture/modules.{json,yaml,toml}` file the check script reads |

## 2. The layering check

It fails, naming the file and the rule, on:

- an **upward edge** (a module importing a higher layer);
- an **undeclared edge** (an import the map doesn't declare for that module), and, where the build allows, a declared link the module doesn't need;
- a **cycle** among modules;
- a **UI framework imported below Presentation**;
- for UI apps: a `ViewModels/` file importing a UI framework; a Presentation module missing `Views/`/`ViewModels/`; `styles` depending on a sibling Presentation module;
- **anything importing or linking the entry point**;
- tests breaking the same law (a Data test importing Business).

Tools by ecosystem (use the established tool where one exists; a short script where not):

| Ecosystem | Tool | Notes |
|---|---|---|
| C/C++ | the build + an include scan | per-module include roots so an upward `#include` does not compile; a configure-time link policy walking every target's links against the map; a test scanning `#include` lines against the map |
| Swift | a check test/script reading the project/`Package.swift` + scanning `import` lines | forbid `import SwiftUI`/`UIKit`/`AppKit` below Presentation and in `ViewModels/` |
| Kotlin/Java | Gradle module deps + **Konsist** or **ArchUnit** tests | `layeredArchitecture()` in ArchUnit; Konsist for Kotlin package/import rules; forbid `androidx.compose` in view-models |
| TypeScript/JS | **dependency-cruiser** or **eslint-plugin-boundaries**; Nx `@nx/enforce-module-boundaries` | run in lint and CI; forbid `react`/`vue` imports in `ViewModels/` |
| Python | **import-linter** (`layers`, `forbidden`, `independence` contracts) | `lint-imports` in the test command |
| Go | **go-arch-lint**, or **depguard** in golangci-lint | `internal/` packages for hard encapsulation |
| Rust | Cargo forbids cycles; a test over `cargo metadata` checking layer order | crates make every edge explicit |
| .NET | **NetArchTest** or **ArchUnitNET** tests | project references give the coarse law for free |
| Dart/Flutter | package deps + a custom lint or script over `import` lines | forbid `package:flutter/material.dart`/`widgets.dart` in view-models |
| Embedded C | per-module static libraries + an include-scan script | host-built tests catch HAL leakage into Business |
| Fallback | a ~100-line script in the repo's language (or Python) | parse imports with a regex per language, resolve each to a module by path, compare with the map |

Run it in the normal test command (so an agent's routine "run the tests" catches it) and in CI. Where the build itself refuses the edge (per-module include roots, module deps), the violation cannot even compile — the strongest form.

## 3. The layer-context check

The docs must not drift from the map. A check (a test or script) holds:

- each **layer card's Modules line** (`source/<layer>/CLAUDE.md`) to exactly the modules the map puts in that layer;
- the **module-map ADR's table** (layer → modules → may depend on) to the map;
- the **tests tree** mirroring the source tree (every module has its `tests/<layer>/<module>/`, and no orphans);
- ADR 0001's numbered layer list to the map's layer order.

Parse only what is cheap and unambiguous — backticked names on the Modules line, the ADR's table rows. (A known trap: if the check reads every backticked word on the Modules line as a module name, write commands and paths there in plain text.)

## 4. Prove every rule

For each rule the checks claim, **plant a violation** (an upward import, an undeclared edge, a UI import in a view-model, a card missing a module), run the check, confirm it fails *naming that rule and file*, then remove the plant. Record it ("every rule verified against a planted violation, YYYY-MM-DD") in the ADR's Enforcement section or MILESTONES. A check never seen failing may be checking nothing — empty globs and misconfigured paths pass silently. Also fail the check on an **empty map** for the same reason.

## 5. Adopt mode: measure before carving

For an existing codebase, build the real dependency graph (the import scan in report mode) and quantify: modules found, edges, the share that already conform, and the violating edge types grouped by root cause. "93% of edges conform; 6 edge types violate, 5 from one root cause" decides a split; "mostly fine" decides nothing. Then:

- Commit the map, the check **in report mode** (or with a baseline allow-list of today's violations, each named with the Jira key of the item that removes it, which may only shrink), and the docs.
- Record the carve as architecture Tasks in Jira, one per root cause, each with its measured edges as evidence — under the application's maintenance epic, or under a release's epic when the user plans the carve for that release (created with the user's go-ahead, as part of the construction plan). Moving packages is pure renames where possible, reviewable on their own.
- When the last violation is carved out, flip the check to failing mode and delete the baseline — recorded as a milestone.
