# ADR {{NNNN}} — Presentation modules are MVVM, and share one styles module

**Status:** Accepted · **Date:** {{DATE}}
<!-- guide: if this replaces an earlier UI record, add `· Supersedes [ADR NNNN](file.md)` and mark that record "Superseded by {{NNNN}}" in its Status line and the index (the only edit an old ADR ever gets). Delete this comment. -->

## Context

{{CONTEXT}}
<!-- guide: why now — the layer law (ADR 0001) says nothing about a Presentation module's inside, and that is where a UI codebase drifts first: views that call services directly are untestable without UI automation, each module invents its own layout, and visual decisions scatter until no two screens agree. Add the evidence you have: in adopt mode, the measured gap (modules without the split, view-model files importing the toolkit, literal colors outside styles); the user's call and its date. Delete this comment. -->

## Decision

**{{APP_TITLE}}'s Presentation layer is organized by MVVM**, in {{FRAMEWORK}}'s idiom: views are {{VIEW_IDIOM}}; view-models are {{VIEW_MODEL_IDIOM}}.

### The modules

- **One feature module per user-facing place** — a screen, window or area a person names — one concern each, named for that place.
- **`styles`** — the shared visual vocabulary: tokens (colors, typography, spacing, radius, elevation, motion), themes ({{THEMES}}), and the components more than one module uses. It depends on no sibling Presentation module; every other module may use it.
- **`shell`** — the chrome around every screen: {{SHELL_CONTENTS}}; the route (which place is showing) is a value in its view-model, and navigation between places goes through it.
- **`app`** — the composition root: it builds every view-model over the real services and mounts each place in the shell. The only module that knows concrete implementations.
- **The entry point** ({{ENTRY_POINT}}) is not a module: it starts `app` and holds no logic.

### Inside a feature module

- **`{{VIEWS_DIR}}`** — views: layout, binding and purely visual concerns. No business logic, no service calls, no Data types beyond what the view-model exposes; every color, font and size from `styles`.
- **`{{VIEWMODELS_DIR}}`** — the module's state and intents. **No file here imports {{BANNED_IMPORTS}}.** State is explicit values — each visibly different state a named case (`notRead`, `reading`, `read`, `failed(reason)`); intents are methods named for what the person does; dependencies are Business interfaces injected through the constructor, never looked up globally; async work is owned and cancellable; state shows the source of truth as last read, a change shown applied only when the source confirms it, failures in the source's own words.
- **Further directories only when real files need them**: `{{COMPONENTS_DIR}}` (this module's reusable pieces), `{{MODELS_DIR}}` (view-local presentation types), `{{PREVIEWS_DIR}}` (preview fakes and fixtures, ADR {{PREVIEWS_ADR}}). Never empty scaffolding.

### The edges

- A view binds to **its** view-model; the view-model consumes Business; a view never reaches Business, and a view-model never references a view.
- Every module may use `styles`; `styles` uses no sibling. `app` composes every module; nothing depends on `app`.
- A feature depends on another feature only where genuinely needed — declared, through its public view-model or view, never cyclic. Navigation goes through `shell`'s route; shared visuals through `styles`.

### Components

A component is presentational — plain values and callbacks in, events out; it never takes a feature's view-model. A component born in one module is **promoted to `styles` the moment a second module wants it** — moved, never copied — and carries the design system's name for it.

## Consequences

- A new place starts as a module with `{{VIEWS_DIR}}` and `{{VIEWMODELS_DIR}}`; its behavior lives in the view-model, so its tests are scripted-input tests over fakes, not UI automation.
- Shared visual changes land once, in `styles`; a duplicated component or a literal color in a feature view is rejected by citing this record.
- {{FRAMEWORK}}'s own patterns ({{FRAMEWORK_PATTERNS}}) live in views, components and `styles`; a view-model that needs one is a design smell to resolve downward.
- Chosen trade-off: more files and modules than a view-does-everything layout, accepted because the seam is what makes every screen testable headlessly and every visual decision single-sourced.

## Enforcement

{{ENFORCEMENT}}
<!-- guide: name each check (references/enforcement.md): the module shape, the view-model import ban, styles' independence, no feature cycles, views not reaching Business, tokens only from styles — by file/command, and "each verified against a planted violation, {{DATE}}". If not yet mechanical: "Until <item> lands (its Jira key in a constructed project), this record and review hold the line; view-model tests are the pattern's standing proof." Delete this comment. -->
