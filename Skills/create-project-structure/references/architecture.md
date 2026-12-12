# The layered architecture

## The law

Every application is four layers, lowest to highest:

1. **Infrastructure** — the mechanisms everything stands on, behind one interface each: the OS, the hardware, the runtime's services, the clock, the file system, processes, raw network primitives, logging. Knows nothing about the product.
2. **Data** — how the outside world is reached and represented: the contracts floor (types for protocols, APIs, file formats, schemas), persistence and its migrations, repositories, external clients, decoding that tolerates the unknown. Knows the shapes, not the rules.
3. **Business** — what the application *does*: the domain, its use cases, workflows, state machines, policies. The one place behavior lives. Framework-free.
4. **Presentation** — how it is shown and driven: screens and views, HTTP handlers, CLI commands, device UIs, the public API surface. Thin: it binds input to Business and renders what Business returns.

**A module may depend only on modules in its own layer or in any layer below it.** Dependencies point down, never up — not only to the adjacent layer (Presentation may read Data's contract types directly; that is the graph as built, and it is legal). Within a layer, sibling dependencies are allowed but declared, and never cyclic.

The rules that make the law useful:

- **Framework types stay in Presentation.** The UI framework (SwiftUI, Compose, React, Flutter, Qt, WinUI, a web framework's request types, an embedded display library) is imported in Presentation and nowhere below. A framework that wants to own the whole app's structure gets its wishes granted inside Presentation only.
- **One concern per module.** A module owns one responsibility, nameable in a phrase; the directory name is that phrase. A module description that needs "and" is a split waiting. New capability usually means a new module, not a bigger one. Splits are ordinary maintenance.
- **Shared types sink.** Anything two layers need lives at the lower one's floor — a contract type both Business and Presentation use is Data's.
- **One implementation per decision.** When the application has several surfaces (CLI + HTTP, web + mobile, a device's buttons + its host protocol), behavior lives once in Business and every surface renders it. A second copy of a decision chain for another surface is the defect.
- **Tests mirror the architecture.** `tests/<layer>/<module>/` mirrors `source/<layer>/<module>/`; a test lives in the layer of what it tests and obeys the same dependency law. A behavior spanning layers is tested in the highest layer it touches. Shared fixtures sink like shared code. An empty test directory is a visible hole.
- **The composition root is not a module.** The entry point (`main`, the app delegate, the server bootstrap, the firmware's `main()`, the notebook's import cell) wires the layers together and holds no logic. Nothing links or imports the entry point.
- **An upward edge is an architecture change**: it goes through the planning docs (a new ADR), never through a clever import.

Proportionality: a small project still has four layers, but a layer may hold one module, and the cards and ADRs stay short. The law costs little when the project is small and is what keeps it from tangling as it grows.

## What the layers mean, by project kind

Use the row(s) that fit each application; a project with several applications picks per application. These are starting points, not quotas — create only modules with real content.

| Kind | Infrastructure | Data | Business | Presentation |
|---|---|---|---|---|
| **Desktop GUI** (macOS, Windows, Linux) | process spawning, file paths, keychain/secret store, notifications, app lifecycle, OS integration | API/protocol contracts and decoding, local persistence (SQLite, Core Data, files), preferences, caches | use cases, sessions, sync, job tracking, domain state | windows, views, view-models, navigation, menus, `styles` |
| **Mobile app** (iOS, Android, cross-platform) | platform services (camera, location, push, biometrics, background tasks), networking primitives, storage primitives | API clients and DTOs, repositories, offline store, migrations, auth token storage | use cases, domain models, sync/offline policy, validation | screens, view-models, navigation, deep links, widgets, `styles` |
| **Web app** (SPA, SSR, PWA) | fetch wrapper, browser APIs (storage, workers), env config, telemetry | API clients and schemas (OpenAPI/GraphQL/zod types), the cache/query layer's keys and fetchers, local persistence | framework-free domain logic, use cases, client state stores | routes/pages, components, view-models (hooks/composables/stores binding to Business), `styles` (design tokens, components) |
| **Website** (content, marketing, docs; SSG/CMS) | build-time I/O, CMS SDK, image/asset pipeline | content schemas, CMS queries, frontmatter models | content transforms: taxonomy, search index, feeds, i18n resolution, navigation | layouts, pages, components, `styles` |
| **Backend** (API, service, worker) | DB drivers, queue/cache clients, config/env, crypto, clock, logging/metrics | schemas and migrations, repositories, message contracts, external API clients, DTOs | domain models, services/use cases, policies, workflows, authorization rules | HTTP/gRPC/GraphQL handlers, job/consumer entry points, CLI/admin commands, serialization, middleware |
| **Embedded / firmware** | HAL/BSP, drivers, RTOS abstraction, ISR plumbing, clocks, power | protocol frames (CAN/BLE/serial), persisted config (flash/EEPROM layout), sensor data models, comms stacks | control loops, state machines, application logic, fault handling | the device's faces: display/LED/button UX, the UART/USB shell, the host protocol endpoint |
| **AI / ML** | compute/device management, object storage, experiment-tracking client, seeding/determinism, env | datasets and loaders, schemas, feature stores, tokenizers, model-artifact I/O and registry | model definitions, training loops, evaluation, inference pipelines, prompt/agent logic | CLI/entry scripts, serving API, dashboards; notebooks as **consumers only** (they import, never define, logic) |
| **CLI / TUI tool** | terminal, process, file system, platform shims | config formats, contracts, stores, external clients | the commands' behavior, the core engine | argument parsing, commands, rendering, TUI screens |
| **Library / SDK** | platform shims | wire formats, contracts | the library's capability | the public API facade, language bindings |

Kind-specific invariants worth considering as `⚠` sections (only if they're real for this project):

- **Embedded:** no heap after init / bounded allocation; nothing blocking in an ISR; the HAL is the only code touching registers; host-side tests run Business and Data over a fake HAL.
- **AI/ML:** seeds and data splits are fixed and recorded; evaluation sets are never trained on; notebooks hold no logic; real-weights or GPU runs are the user's, unit tests use tiny fixtures.
- **Backend:** one mutation path per resource; migrations are forward-only and tested; secrets never logged or returned.
- **Web/mobile:** the API contract types come from one source (generated or hand-written once, in Data); no network call from a view.
- **Multi-application:** which application owns which capability, and that clients drive it through its published contract and never reimplement it.

## Presentation's inner shape

### UI applications: MVVM and one `styles` module

Every Presentation module except `styles` is:

- **`Views/`** — layout and binding only. No business logic, no Data types beyond what the view-model exposes.
- **`ViewModels/`** — the module's state and intents. A view-model consumes Business and exposes what views bind to; **it imports no UI framework**, so it tests headlessly (scripted inputs, asserted state) without UI automation.
- **Further directories only as real files need them** — `Components/` for the module's own reusable pieces, `Models/` for view-local presentation types, `Previews/` for preview fakes and fixtures. Never empty scaffolding.

The edge rule inside the layer: a view binds to its view-model; the view-model consumes Business; a view never reaches Business directly.

**`styles`** owns the shared visual vocabulary — design tokens, colors, typography, spacing, themes, and the components more than one module uses. It depends on no sibling Presentation module; every other Presentation module may use it. A component born in one module is **promoted** to `styles` the moment a second module wants it, never copied.

Mapping MVVM onto frameworks (name the directories in the framework's idiom when it has a strong one, and say so in the ADR):

| Framework | View | View-model (UI-framework-free) |
|---|---|---|
| SwiftUI / UIKit | `View` structs / view controllers | `@Observable` classes importing only Foundation/Observation |
| Jetpack Compose / Android Views | composables / fragments | `ViewModel` classes exposing `StateFlow` (no `androidx.compose.*` imports) |
| React / Next.js / React Native | components | plain TS modules or stores (Zustand/Redux slices) holding state and intents; a thin hook adapts them, and only the hook imports React |
| Vue / Nuxt | SFC templates | composables or Pinia stores whose logic sits in plain TS modules |
| Svelte / SvelteKit | components | stores and plain TS modules |
| Angular | components/templates | services/signals-based facades with no `@angular/core` UI imports beyond DI |
| Flutter | widgets | `ChangeNotifier`/Bloc/Riverpod notifiers importing no `material`/`widgets` |
| .NET (WPF, WinUI, MAUI, Avalonia) | XAML views | `INotifyPropertyChanged` view-models (CommunityToolkit.Mvvm) with no UI-namespace imports |
| Qt / QML | QML/Widgets | `QObject` view-models in C++/Python, no widget headers |
| Elm-style / MVU (Elm, Iced, Bubble Tea) | `view` functions | the model + `update` function — already the seam |
| Game engines (Unity, Godot) | scene nodes/MonoBehaviours | plain classes the scene scripts drive |

### Non-UI applications: thin surfaces

Presentation modules are one per surface (`http`, `grpc`, `cli`, `jobs`, `shell`, `serving`), each **thin**: parse input, call Business, render output. Rendering/serialization lives in its own module when two surfaces share it. A surface never holds a decision another surface would need — that decision belongs in Business.

When there are several surfaces, add the **surface parity** ADR: every capability is classified per surface (reachable / deliberately absent, with the reason), ideally in one table a test holds to the registered capabilities.

## Directory shape

Default, where the ecosystem lets the layout be free:

```
src/<app>/
  source/
    infrastructure/<module>/
    data/<module>/
    business/<module>/
    presentation/<module>/          # UI apps: <module>/Views, <module>/ViewModels; plus styles/
    <entry point>                   # main.*, App.*, the composition root — not a module
  tests/
    infrastructure/<module>/ … presentation/<module>/
    support/                        # shared fixtures and fakes, each at the lowest layer it needs
```

Where the ecosystem dictates layout, keep its shape and express the layers in it — and say how in the module-map ADR:

- **Gradle/Android:** one Gradle module per module, named `:<layer>:<module>`; the app module is the composition root.
- **Cargo:** a workspace, one crate per module, `crates/<layer>-<module>`.
- **Swift:** one framework target (Xcode) or SwiftPM target per module, named `<Layer><Module>`.
- **Python:** a package `<pkg>/<layer>/<module>/`, tests in `tests/<layer>/<module>/`.
- **TS monorepo:** one workspace package per module (`packages/<layer>-<module>`), or folders with path aliases plus a boundary linter.
- **File-routed web frameworks** (Next.js `app/`, Nuxt `pages/`, SvelteKit `routes/`, Rails `app/`): the framework's routing directory is Presentation's entry surface — route files stay thin and delegate to `src/presentation/<module>/` view-models, which consume `src/business/…`.
- **Embedded:** one static library per module in CMake/Make, the HAL as Infrastructure modules per peripheral family; board support files are the composition root.
