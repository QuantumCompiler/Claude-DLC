# The {{LAYER}} layer

**Position.** {{ORDINAL}} of the four ([ADR 0001]({{DOCS_FROM_CARD}}/adrs/{{APP}}/layer-enforcement.md)): {{WHAT_THIS_LAYER_IS_FOR_IN_THIS_APP}}.

**Modules:** {{BACKTICKED_MODULES_WITH_PHRASES}}
<!-- guide: exactly the map's modules for this layer, each in backticks, optionally with a short parenthetical phrase. The layer-context check reads backticked words here as module names: write commands and paths on this line in plain text. "None yet" when the layer is empty. Delete this comment. -->

**Shape** ([ADR {{MVVM_ADR}}]({{DOCS_FROM_CARD}}/adrs/{{APP}}/presentation-mvvm.md)): every module but `styles` is `Views/` + `ViewModels/`, with any further directory it genuinely needs; a view binds to its view-model, the view-model consumes Business, and no file under `ViewModels/` imports a UI framework. `styles` leans on no sibling, and every other module may use it.
<!-- guide: Presentation of a UI application only; delete the Shape field elsewhere. Delete this comment. -->

**May depend on:** {{THIS_LAYER_AND_BELOW}}. {{FINER_RULES}}
<!-- guide: finer rules if any — a module held to an allow-list, a module that must never import another. Delete this comment. -->

**Enforced by:** {{BUILD_MECHANISM}} and {{LAYERING_CHECK_WITH_PATH}}.

**Changing this layer:**
- A new module: its directory `{{SOURCE_ROOT}}/{{LAYER_DIR}}/<module>/`, its row in the module map, its build unit, its tests in `{{TESTS_ROOT}}/{{LAYER_DIR}}/<module>/`, its name on this card and in [ADR 0002]({{DOCS_FROM_CARD}}/adrs/{{APP}}/module-map.md)'s table.
- {{LAYER_SPECIFIC_RULE}}

**Depth:** [the ADRs]({{DOCS_FROM_CARD}}/adrs/{{APP}}/README.md) · [CLAUDE.md]({{DOCS_FROM_CARD}}/assistant/{{APP}}/CLAUDE.md) · [DEVELOPER.md]({{DOCS_FROM_CARD}}/assistant/{{APP}}/DEVELOPER.md).
<!-- guide: {{DOCS_FROM_CARD}} is the relative path from this card's directory to the documentation root, and {{APP}} the application's folder inside each kind — with the default layout, src/<app>/source/<layer>/ → ../../../../documentation, so ADRs are ../../../../documentation/adrs/<app>/. Delete this comment. -->
