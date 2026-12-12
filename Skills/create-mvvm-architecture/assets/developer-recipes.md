<!-- guide: for the application's assistant/DEVELOPER.md: the Presentation tree goes in the directory tree / Presentation section; the recipes go under "Recipes". Fill with the real paths, unit names and commands. Delete this comment. -->

### Presentation

```
{{SOURCE_ROOT}}/presentation/
  styles/        {{TOKEN_FILES}}  Components/  Previews/
  shell/         {{VIEWS_DIR}}  {{VIEWMODELS_DIR}}  Previews/
  app/           {{VIEWS_DIR}}  {{VIEWMODELS_DIR}}
  <place>/       {{VIEWS_DIR}}  {{VIEWMODELS_DIR}}  [Components/  Models/  Previews/]
```

#### Adding a place (a feature module)

1. Create `{{SOURCE_ROOT}}/presentation/<place>/{{VIEWS_DIR}}` and `{{VIEWMODELS_DIR}}`, and `{{TESTS_ROOT}}/presentation/<place>/`.
2. Add its {{MODULE_UNIT}}: {{MODULE_UNIT_RECIPE}}. Declare its dependencies (Business modules it consumes, `styles`).
3. Write the view-model first: named states, intents, injected Business interfaces; test it over scripted fakes.
4. Write the views bound to it, every visual from `styles`, each with named previews per state over fixtures in `Previews/`.
5. Add the route case to `shell`'s view-model and its entry in the chrome; build the view-model in `app` with the real services.
6. Add the module's name to the Presentation card's Modules line and the module map. Run `{{TEST_COMMAND}}`.

#### Adding a view

In its module's `{{VIEWS_DIR}}`, one top-level view per file, bound to that module's view-model, visuals from `styles`, with a named preview per visible state in the same file.

#### Adding or promoting a shared component

A component a second module wants moves to `styles/Components/` (never copied): make its inputs plain values and callbacks (no feature view-model), move its previews with it, update both users' imports, delete the original.

#### Adding a token

Add it to `styles`' {{TOKEN_FILES}}, named for its role (`textSecondary`, `spacingL`), with a value per theme; replace the literal that prompted it.
