<!-- guide: two pieces for the application's assistant/CLAUDE.md. (1) The paragraph goes in "The architecture" section (or after the codebase map if there is none). (2) The checklist lines go in "Implementing a Feature". Optional (3): a ⚠ invariant, if enforcement exists. Delete this comment. -->

### The UI: MVVM, one styles module

Presentation is one module per user-facing place, each **`{{VIEWS_DIR}}` + `{{VIEWMODELS_DIR}}`** ([ADR {{MVVM_ADR}}](../adrs/{{MVVM_ADR_FILE}})): views lay out and bind; view-models hold state and intents, take Business through injected interfaces, and never import {{BANNED_IMPORTS}}. **`styles`** is the only source of colors, type, spacing and shared components; **`shell`** owns the chrome and the route; **`app`** composes the view-models. Every view has named previews per visible state over recorded fixtures, and every module builds and tests alone ([ADR {{PREVIEWS_ADR}}](../adrs/{{PREVIEWS_ADR_FILE}})). The Presentation layer card has the module list and the recipe.

Checklist lines:

- [ ] **A view has its view-model and its previews**: new UI logic lives in a view-model (tested over fakes, every named state), not the view; every new or changed view has a named preview per visible state, over recorded fixtures, debug-only ([ADR {{PREVIEWS_ADR}}](../adrs/{{PREVIEWS_ADR_FILE}})).
- [ ] **Visuals come from `styles`**: no literal color, font or size in a feature view — a new need is a token; a component a second module wants is promoted to `styles`, never copied ([ADR {{MVVM_ADR}}](../adrs/{{MVVM_ADR_FILE}})).
- [ ] **A new place is a module**: `{{VIEWS_DIR}}` + `{{VIEWMODELS_DIR}}`, its {{MODULE_UNIT}}, its test directory, its route in `shell`, its view-model in `app`, its name on the Presentation card and in the module map — in the same change.

Optional invariant:

### ⚠ View-models never import the UI toolkit

**Rule.** No file under a Presentation module's `{{VIEWMODELS_DIR}}` imports {{BANNED_IMPORTS}}.

**Why.** The view-model is the seam that makes every screen's behavior testable without UI automation and every state previewable from fakes. One toolkit import there, and the next agent puts the logic back in the view.

**Sub-rules.**
- A view-model that seems to need a toolkit type is resolved downward: the type becomes a plain value, and the view maps it.
- Toolkit adapters (a hook, a binding helper) live in `{{VIEWS_DIR}}`.

**Enforcement.** {{VM_IMPORT_CHECK}}
