# UI architecture — {{APP_TITLE}}

How {{APP_TITLE}}'s user interface is structured. Every change to the UI follows this document; an agent adding a screen, view or component reads it first. Recorded {{DATE}} ({{WHOSE_CALL}}). Changes to these rules are dated notes here, never silent edits.

<!-- guide: for a project with no agentic docs system: this one file carries what a constructed project spreads across two ADRs, a layer card and CLAUDE.md lines. Fill it from references/mvvm-laws.md in the framework's idiom (references/framework-mapping.md); keep the law wording; drop what genuinely doesn't apply and say why. Add a pointer from the root CLAUDE.md: "The UI follows docs/architecture/ui-architecture.md — read it before changing anything under {{UI_ROOT}}." Delete this comment. -->

## The shape

{{TREE}}

- **One module per user-facing place**, each `{{VIEWS_DIR}}` + `{{VIEWMODELS_DIR}}`, with `Components/`, `Models/`, `Previews/` only when real files need them.
- **`styles`** — tokens, themes, shared components; depends on no sibling.
- **`shell`** — the chrome and the route.
- **`app`** — the composition root; builds view-models over real services.

## Views

{{VIEW_RULES}}

## View-models

{{VIEW_MODEL_RULES}}

## The edges

{{EDGE_RULES}}

## Components, tokens and themes

{{COMPONENT_RULES}}

## Previews

{{PREVIEW_RULES}}

## Tests

{{TEST_RULES}}

## Checklist for every UI change

- [ ] New UI logic is in a view-model, tested over fakes, every named state.
- [ ] Every new or changed view has a named preview per visible state, over recorded fixtures, debug-only.
- [ ] No literal color, font or size outside `styles`; a component a second module wants is promoted, not copied.
- [ ] A new place brings its module, unit, tests, route and composition in the same change.

## Enforcement

{{ENFORCEMENT}}
