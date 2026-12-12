# Enforcing the MVVM laws

Each law below has a mechanical form. Record them in the MVVM ADR's **Enforcement** section. If the project has a layering check (the `create-project-structure` scheme's, or an ecosystem tool), these join it; if not, record them as "review holds the line until <item>" — `<item>` being the work's Jira key (`<SPACE>-<n>`) in a constructed project — and offer to spec the check as queued work: a Task in the project's Jira space (SKILL.md step 3.6), or an item in its own backlog outside a constructed project. **Every rule is proven against a planted violation** before it is trusted: plant it, watch the check fail naming the file and the rule, remove it.

| Law | The check | How, typically |
|---|---|---|
| Module shape | every Presentation module except `styles` has `Views/` and `ViewModels/`; no other top-level directories than the admitted ones (`Components/`, `Models/`, `Previews/`) | a directory walk in the layering test |
| View-models are UI-free | no file under `ViewModels/` imports the banned modules (framework-mapping.md) | import-scan regex per language; ESLint `no-restricted-imports` scoped to `**/ViewModels/**`; Konsist/ArchUnit; import-linter `forbidden` contract; a Dart custom lint |
| UI toolkit stays in Presentation | no file below Presentation imports the toolkit | the layering check's existing rule |
| `styles` is the floor | `styles` depends on no sibling Presentation module | module dependency declaration + the check |
| No feature cycles | the feature dependency graph is acyclic and every edge declared | the module map / build graph |
| Views don't reach Business | no file under `Views/`/`Components/` imports a Business module (except types the view-model re-exposes, if the ADR allows) | import scan scoped to `Views/` |
| Tokens only from `styles` | no literal colors (hex, `rgb(`, `Color(red:`) or raw font sizes outside `styles` | a regex lint over `Views/`/`Components/`; stylelint `color-no-hex` for CSS; a custom lint rule |
| Every view previewed | every top-level view type has a preview (or a story) in its file / beside it | a scan: view declarations vs preview declarations per file |
| Previews are hermetic and debug-only | preview code sits inside the debug-only guard; `Previews/` never names a real runner/client/network type | a scan for the guard and a denylist of real implementations |
| Each module stands alone | each module has its own build/test unit, which builds that module and runs its tests | parse the project/build files (schemes, Gradle modules, packages) |
| Tests mirror | each Presentation module has `tests/presentation/<module>/` | the layer-context check |

Ecosystem notes:

- **Swift/Xcode:** a Swift test target that parses `project.pbxproj` and the `.xcscheme` files and scans `import` lines works well (Apogee's `LayeringCheck.swift` is the precedent).
- **TypeScript:** `eslint-plugin-boundaries` element types per directory (`viewmodel`, `view`, `styles`, `feature`) express most rows directly; `no-restricted-imports` with `overrides` scoped to `**/ViewModels/**` bans React/Vue.
- **Kotlin:** Konsist reads Kotlin files and packages directly (`Konsist.scopeFromProject().files.withPackage("..viewmodel..")` style assertions); ArchUnit for JVM bytecode.
- **Dart:** a small script over `import` lines, or `custom_lint` rules.
- **.NET:** NetArchTest (`Types.InNamespace("…ViewModels").ShouldNot().HaveDependencyOn("Microsoft.UI.Xaml")`).
- **Python (Qt/PySide):** import-linter `forbidden` contracts (`*.view_models` may not import `PySide6.QtWidgets`).
