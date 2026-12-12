<!-- guide: these fields go INTO the existing Presentation layer card (source/presentation/CLAUDE.md), replacing any earlier Shape field; the test-card line goes into tests/presentation/CLAUDE.md. Keep the card's other fields. Delete this comment. -->

**Modules:** `styles` (tokens, themes, the shared components), `shell` (the chrome: {{SHELL_CONTENTS}}, the route), `app` (the composition root of view-models; the scenes){{FEATURE_MODULES}}.

**Shape** ([ADR {{MVVM_ADR}}]({{DOCS_FROM_CARD}}/adrs/{{MVVM_ADR_FILE}})): every module but `styles` is `{{VIEWS_DIR}}` + `{{VIEWMODELS_DIR}}`, with `{{COMPONENTS_DIR}}`, `{{MODELS_DIR}}` or `{{PREVIEWS_DIR}}` only as real files need them. A view binds to its view-model, the view-model consumes Business through injected interfaces, and no file under `{{VIEWMODELS_DIR}}` imports {{BANNED_IMPORTS}}. `styles` leans on no sibling; every other module may use it, and every color, font and size comes from it. A component a second module wants is promoted to `styles`, never copied.

**Seen on its own** ([ADR {{PREVIEWS_ADR}}]({{DOCS_FROM_CARD}}/adrs/{{PREVIEWS_ADR_FILE}})): every module has its own {{MODULE_UNIT}}; every view has named previews per visible state, over the module's own fakes and recorded fixtures in `{{PREVIEWS_DIR}}`, debug-only, never reaching a real backend.

**Changing this layer:** a new place is a module `{{SOURCE_ROOT}}/presentation/<place>/` with `{{VIEWS_DIR}}` and `{{VIEWMODELS_DIR}}`, its {{MODULE_UNIT}}, its tests in `{{TESTS_ROOT}}/presentation/<place>/`, a route case in `shell`, its view-model built in `app`, a preview for every view it draws, and its name on this card's Modules line and in the module map.

<!-- Test card (tests/presentation/CLAUDE.md) line: -->
**View-models are the proof.** A module's tests construct its view-models over scripted fakes, call their intents and assert their named states — every state, the failures included. No UI automation; views are seen through their previews.
