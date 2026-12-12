# ADR {{NNNN}} — Every Presentation module stands alone, and every view has its previews

**Status:** Accepted · **Date:** {{DATE}}

## Context

{{CONTEXT}}
<!-- guide: a screen's look otherwise gets checked only by running the whole app against real data — slow, and unrepeatable — and working on one module builds them all. Add measured evidence in adopt mode (views without previews, modules without their own build unit). Delete this comment. -->

## Decision

### 1. Each Presentation module builds and tests on its own

Every Presentation module, `styles` and `app` included, has its own {{MODULE_UNIT}} that builds the module (and what it depends on) and runs **its** tests alone. It is committed and shared, never per-developer. The whole-application build ({{APP_BUILD}}) stays the one way to build and ship; a module's unit is for working on that module.

### 2. Every view has named previews, one per visible state

- Every top-level view — in a module's `{{VIEWS_DIR}}` and `{{COMPONENTS_DIR}}`, and `styles`' components — has at least one preview ({{PREVIEW_MECHANISM}}) in its own file or beside it.
- Each preview is **named for the state it shows** ("Read", "Failed", "A run in progress"). A view whose look changes with its view-model's state previews each state a person sees differently; the read state is the minimum.
- A helper private to one file is covered by its user's preview; a helper a second file uses is top-level and has its own.

### 3. Previews are hermetic, as tests are

- A preview never reaches the network, real user data, real accounts, or real processes.
- It builds the view's **real view-model over in-module fakes** of the Business interfaces that view-model takes, and drives it **through its public intents** — never setting state the app could not.
- **Its data is real data**: recorded fixtures ({{FIXTURE_SOURCE}}) copied into the module's `{{PREVIEWS_DIR}}`, never shapes made up for the picture. A re-recorded fixture updates the previews that copy it in the same change; a state with no recording has no preview until one exists.
- Preview support is **debug-only** ({{DEBUG_GUARD}}) and per-module: a fake a second module wants is copied — preview code is not shipped code and never justifies a shared module.

## Consequences

- Any place can be built, previewed and tested alone, from recorded data, with no app and no backend.
- The cost: a new view comes with its previews and their data; a new module with its build unit; a re-recorded fixture with its previews' updates.
- **Previews show; tests decide.** A preview never substitutes for a view-model test.

## Enforcement

{{ENFORCEMENT}}
<!-- guide: each module has its unit (parsed from the build files); every top-level view has a preview; preview code sits inside the debug guard; Previews/ names no real runner/client/network type — each verified against a planted violation. Or "review holds the line until <item>" (its Jira key in a constructed project). Delete this comment. -->
