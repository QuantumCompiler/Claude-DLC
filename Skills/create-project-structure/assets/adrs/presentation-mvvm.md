# ADR {{NNNN}} — Presentation modules are MVVM, and share one styles module

**Status:** Accepted · **Date:** {{DATE}}

## Context

[ADR 0001](layer-enforcement.md) fixes the layers but says nothing about a Presentation module's *inside* — and that is where a UI codebase drifts first: views that reach straight into Business are untestable without UI automation, each module invents its own layout, and shared visual decisions (type, color, the look of a button) scatter until no two screens agree.

## Decision

**Every Presentation module except `styles` keeps the MVVM shape** ({{FRAMEWORK}}'s idiom: {{FRAMEWORK_MAPPING}}):

- **`Views/`** — layout and binding only; no business logic, no Data types beyond what the view-model exposes.
- **`ViewModels/`** — the module's state and intents; each consumes Business and exposes what views bind to, and **imports no UI framework**, so it tests headlessly.
- **Further directories only as real files need them** — `Components/` for the module's own reusable pieces, `Models/` for view-local types, `Previews/` for preview fakes and fixtures.

**The edge rule inside the layer:** a view binds to its view-model; the view-model consumes Business; a view never reaches Business directly.

**One `styles` module** owns the shared visual vocabulary — design tokens, colors, typography, spacing, themes and the common components. Every other Presentation module may use it; it depends on no sibling. A component born in one module is **promoted** to `styles` the moment a second module wants it, never copied.

## Consequences

- A new Presentation module starts as `Views/` + `ViewModels/`; its behavior lives in the view-model, so its tests are scripted-input tests, not UI automation.
- Shared visual changes land once, in `styles`; a duplicated component or an inline color is rejected by citing this record.
- The UI framework stays in Presentation (ADR 0001), and within Presentation its types stay out of `ViewModels/`.

## Enforcement

{{LAYERING_CHECK}} holds every Presentation module to the `Views/`/`ViewModels/` shape, refuses a `ViewModels/` file importing {{UI_FRAMEWORK_IMPORTS}}, and holds `styles` independent of its siblings.
