# The MVVM laws

The UI-side rules, in full. They assume the application is layered (Infrastructure → Data → Business → Presentation, dependencies pointing down) and govern the **Presentation** layer's inside. In a project without explicit layers, read "Business" as "the services/use-case boundary the UI consumes", and the laws hold unchanged.

## 1. The Presentation layer's modules

```
presentation/
  styles/                 # the shared visual vocabulary — the layer's floor
    <tokens>              # Palette/Colors, Typography, Metrics/Spacing, Theme (files at the module root)
    Components/           # common components more than one module uses
    Previews/             # (debug-only) preview fixtures for the components
  shell/                  # the window around every screen
    Views/  ViewModels/  Previews/
  app/                    # the composition root of view-models; the scene(s)
    Views/  ViewModels/
  <feature>/              # one per user-facing place
    Views/  ViewModels/  [Components/  Models/  Previews/]
```

- **One feature module per user-facing place** — a screen, a window, a panel, an area of the product a person names ("Sessions", "Models", "Settings", "Checkout"). One concern each; the directory name is that place. A place that grows a second concern splits.
- **`styles`, `shell` and `app` are fixed roles**, present in every GUI app:
  - **`styles`** — tokens (color, typography, spacing/metrics, radius, elevation, motion), themes (light/dark/high-contrast, text scale), and the components shared across modules. It depends on **no** sibling Presentation module; every other module may use it.
  - **`shell`** — the chrome around every screen: the window/frame, the sidebar/tab bar/nav drawer, the **route** (which place is showing, as a value in its view-model), keyboard shortcuts and menus, global overlays, toasts/banners. Cross-place navigation goes through the shell's route.
  - **`app`** — the composition root: it constructs the services (or receives them from the entry point), builds every view-model with its dependencies injected, and mounts each place's screen in the shell. The only module that knows concrete implementations. Its view-model holds the composition; its views are the scenes.
- **The entry point is not a module** (`main`, the `@main` app struct, `index.tsx`, `MainActivity`, `main.dart`): it starts `app` and holds no logic.

## 2. Inside a feature module

- **`Views/`** — the framework's views. Layout, binding and purely visual concerns only.
- **`ViewModels/`** — the module's state and intents. **No UI framework imports.**
- **Further directories only when real files need them** — never empty scaffolding:
  - `Components/` — reusable pieces *this module* uses in several of its views.
  - `Models/` — view-local presentation types (a row's display model, a form's draft) that aren't Business types.
  - `Previews/` — preview fakes and fixtures (debug-only; see §8).

Directory names follow the house casing (`Views/`, `ViewModels/`…) unless the project's ADR records the language's idiom instead (`views/`, `view_models/`); one choice per application.

## 3. The view

- Binds to **its** view-model: reads state, sends intents. Nothing else.
- **No business logic**: no decisions, no validation rules, no service or network calls, no persistence, no Data-layer types beyond what the view-model exposes.
- **Visual only** may live here: layout, animation, focus, the mapping from a state to which component is shown.
- **Every color, font, size and spacing comes from `styles`** — no literal hex colors, point sizes or magic paddings in a feature view.
- One top-level view per file, named for what it draws.

## 4. The view-model

- **UI-framework-free.** It imports the language's standard library, the framework's *observation* primitive where that primitive lives outside the UI toolkit (Swift `Observation`, Kotlin `StateFlow`, a store library), and Business/Data — never the UI toolkit itself. This is the testability seam: a view-model is tested headlessly, without UI automation.
- **State is explicit values.** Each visibly different state is a named case — `notRead / reading / read / failed(reason)` rather than a tangle of booleans — so views switch on it and previews and tests name it.
- **Intents are methods** (`refresh()`, `select(id)`, `rename(to:)`), named for what the person does.
- **Dependencies are injected**, as Business interfaces (protocols, interfaces, abstract classes, function types), through the constructor. No singletons, service locators or global lookups inside a view-model. The `app` module supplies the real implementations; tests and previews supply fakes.
- **It owns its async work**: started by intents or lifecycle, cancellable, cancelled when the view-model ends; runs its state changes on the UI thread/actor the framework requires.
- **It shows the truth.** State reflects the source of truth as last read — read back after a change rather than mirrored; a change is shown applied when the source confirms it (or explicitly marked pending); failures are shown in the source's own words. A view-model never fabricates a value it wasn't given.
- It never references a view type, and never navigates by touching another module's views — it asks the shell's route.

## 5. The edge rules

- **View → its view-model → Business.** A view never reaches Business directly; a view-model never reaches a view.
- **Any module → `styles`**; `styles` → no sibling.
- **Feature → feature** only where genuinely needed, declared as a dependency, through the other module's public view-model/view, **never cyclic**; prefer routing through `shell` and sharing through `styles` or a lower layer.
- **`app` → every module** (it composes them); nothing → `app`.
- The UI toolkit is imported in Presentation's `Views/`, `Components/`, `styles` and `Previews/` only — never in `ViewModels/`, never below Presentation.

## 6. Components and the promotion rule

- A **component** is presentational: plain values (and callbacks/closures) in, events out. It does not take a feature's view-model — so it can move to `styles` without dragging a feature with it.
- A component born in a module's `Components/` is **promoted to `styles/Components/` the moment a second module wants it** — moved, never copied. Two copies of a component is the defect a review rejects.
- Shared components carry the design system's names (the design's "Card", "Empty state", "Install card"), so design and code speak one vocabulary.

## 7. Tokens and themes

- Tokens are the only source of visual constants; themes switch token values (and text scale) in one place.
- A new color/size need is a new token in `styles`, named for its role (`textSecondary`, `spacingL`), not its value (`gray500`).
- If the project has a design source (a design folder, Figma file), tokens name its source and change with it in the same change.

## 8. Every module stands alone, and every view has its previews

- **Each Presentation module builds and runs its tests on its own** — its own target/scheme/package/workspace project — so working on one place doesn't build the world. The whole-app build remains the one way to build and ship.
- **Every top-level view has at least one named preview** in its own file (or the tool's story file beside it), one **per visibly different state** the person can see (not read, read, failed, running…). The read state is the minimum.
- **Previews are hermetic**, like tests: no network, no real user data, no spawning real processes, no real account. Each builds the view's **real view-model over in-module fakes** of its Business interfaces and drives it **through its public intents** — never reaching past the view-model to set state the app couldn't.
- **Preview data is real data**: recorded fixtures (the API's or protocol's actual responses), copied into the module's `Previews/` — never shapes made up for the picture. A re-recorded fixture updates the previews that copy it in the same change. A state with no recording has no preview until one exists.
- **Preview support is debug-only** (compiled out of release builds) and per-module: a fake a second module wants is copied, since preview code is not shipped code and never justifies a shared module.
- **Previews show; tests decide.** A preview is never a substitute for a test.

## 9. Tests

- **`tests/presentation/<module>/`** mirrors the module.
- **View-model tests are the proof of behavior**: construct the view-model over scripted fakes, call intents, assert state — including every named state and the failure paths. No UI automation needed.
- Views are covered by previews (and optional snapshot tests); end-to-end UI tests, if any, are few and live in the highest layer.
- Fakes and recorded fixtures shared by several modules' tests live at the lowest test layer that needs them.

## 10. Recipes these laws imply

- **A new place** → a feature module (`Views/`, `ViewModels/`, `Previews/`), its build/test unit, its test directory, a route case in `shell`, its view-model built in `app`, its name on the Presentation card and in the module map.
- **A new view** → in its module's `Views/`, bound to that module's view-model, with named previews per visible state.
- **A new visual constant** → a token in `styles`.
- **A component a second module wants** → moved to `styles/Components/`, with its previews.
