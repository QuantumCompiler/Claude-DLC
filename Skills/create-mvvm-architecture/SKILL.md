---
name: create-mvvm-architecture
description: Add the MVVM UI-architecture context to a project's agentic documentation — how every GUI application's Presentation layer is structured (one feature module per user-facing place, each with Views/ and ViewModels/ plus Components/, Models/ and Previews/ only as needed; UI-framework-free view-models over injected services; one shared `styles` module for tokens, themes and common components with promote-on-second-use; a `shell` module for navigation and chrome; an `app` module as the composition root; hermetic named previews per visible state; view-model tests as the proof of behavior) — written as ADRs, layer-card sections, CLAUDE.md rules and checklist lines, and DEVELOPER.md recipes, tailored to the project's language and UI framework. Language- and framework-agnostic: SwiftUI, UIKit, Jetpack Compose, Flutter, React, React Native, Vue, Svelte, Angular, .NET (WPF/WinUI/MAUI/Avalonia), Qt, Electron/Tauri, MVU frameworks and more; desktop, mobile and web. Use when the user runs /create-mvvm-architecture, or asks to document / record / add context for how a GUI app's UI should be structured, "set up MVVM for this app", "write down the UI architecture", or wants agents to follow their view/view-model/styles conventions.
---

# Create MVVM Architecture

This skill writes **the rules for how a GUI application's UI is structured into the project's agentic documentation**, so that every agent that later adds a screen, a view or a component builds it the same way without being told. It writes documentation, not application code: the deliverables are ADRs, layer-card sections, `CLAUDE.md` rules and checklist lines, and `DEVELOPER.md` recipes. Where the rules can be enforced mechanically, it records the checks (and, if the user asks, specs them as queued work — a Task in the project's Jira space when it was built by `create-project-structure`).

The conventions are the ones proven in the Apogee macOS app (SwiftUI, 19 Presentation modules, 122 views, every one previewed) and generalized to any framework. **The shape is fixed; each framework supplies its idiom.**

| Reference | Holds |
|---|---|
| [references/mvvm-laws.md](references/mvvm-laws.md) | The laws themselves, in depth: module shape, the view, the view-model, the edge rules, `styles`, `shell`, `app`, components, previews, tests |
| [references/framework-mapping.md](references/framework-mapping.md) | Each framework's idiom for view, view-model, observable state, injection, previews, tests and the module unit |
| [references/enforcement.md](references/enforcement.md) | Each law's mechanical check, and how to express it per ecosystem |

Templates are in [assets/](assets/) (placeholders `{{LIKE_THIS}}`; `<!-- guide: … -->` comments are instructions to you: act on them, then delete them).

## 1. Find the documentation and the application

1. **Locate the agentic docs.** In order of preference:
   - **A constructed project** (by `/create-project-structure`, or one shaped like it): a documentation router (`documentation/CLAUDE.md` or similar), per-application homes with `assistant/CLAUDE.md` and `adrs/`, `CLAUDE.md` cards at the layer roots, and a backlog kept in a **Jira space** (reached with the Atlassian MCP server) whose one page in the repository is the queue page, `backlog/README.md`. Integrate into these; the queue page says how to reach and change the queue, and is never given items.
   - **Some other docs system**: a root `CLAUDE.md`, an ADR folder, a `docs/` tree. Integrate into what exists, matching its formats.
   - **None**: write one standalone document, `docs/architecture/ui-architecture.md` (from [assets/ui-architecture-standalone.md](assets/ui-architecture-standalone.md)), and add a pointer to it in the root `CLAUDE.md` (created minimal if absent, never overwriting the user's content).
2. **Identify the GUI application(s)** this applies to. Several GUI apps (macOS + Windows, web + mobile) each get the context in their own home, each in its own framework's idiom; the laws are shared, so later homes cite the first.
3. **Read before writing:** the application's `CLAUDE.md`, its existing ADRs (an existing Presentation/UI record is **superseded by a new record**, never edited — ADRs are append-only), its Presentation layer card, its DEVELOPER.md, and the actual UI source tree if code exists.

## 2. Establish the facts, asking only what is unknown

From the docs and the code first; then one AskUserQuestion round (up to four questions, plain language, recommended option first) for what remains:

- **The UI framework and language**, and its version where it changes the idiom (e.g. SwiftUI's `@Observable` vs `ObservableObject`; Compose vs Views).
- **Directory naming**: the house casing is `Views/`, `ViewModels/`, `Components/`, `Models/`, `Previews/`. Use the language's idiom where it is strong (`views/`, `view_models/` in Python/Dart/Rust; `ui/` + `viewmodel/` packages in Kotlin if the project already does so) — recommend the house names unless the ecosystem fights them, and record the choice.
- **The preview tool** (the framework's native previews, Storybook, Widgetbook, a gallery app) — from [framework-mapping.md](references/framework-mapping.md); recommend the native one.
- **The module unit** (framework target, Gradle module, package, workspace package, folder + boundary lint) — usually already decided by the project's layering ADR; reuse it.
- **Existing code** (adopt mode): does today's UI already follow the shape? Measure it — modules with/without the `Views/`/`ViewModels/` split, view-model files importing the UI framework, colors/sizes hard-coded outside `styles`, views without previews — and report the numbers. Never restructure code in this skill; the gap becomes queued work (step 3.6) — in a constructed project an architecture Task in Jira with the measured numbers as its evidence, in a project with some other backlog an item in it — or a listed follow-up if there is no backlog.
- **Enforcement**: record the checks as the ADR's Enforcement section (always), and additionally spec them as queued work — a Task in Jira in a constructed project? (Ask; recommend yes when the project has a layering check to extend.)

## 3. Write the context

Tailor every template to the framework (the mapping's names, its observable mechanism, its preview tool) and to the project's real paths. State facts as of today with the real date; attribute decisions ("the user's call, YYYY-MM-DD").

**In a constructed project** (adapt the same pieces to any other docs system):

1. **ADR — Presentation modules are MVVM, and share one styles module** ([assets/adr-presentation-mvvm.md](assets/adr-presentation-mvvm.md)): next free number in the home's ADR index; supersedes any earlier UI record by name. Covers module shape, the view, the view-model, the edge rules, `styles`, `shell`, `app`, components.
2. **ADR — Every Presentation module stands alone, and every view has its previews** ([assets/adr-previews.md](assets/adr-previews.md)): the per-module build/test unit and hermetic named previews.
3. **The Presentation layer card** (`source/presentation/CLAUDE.md`): its **Modules** line lists `styles`, `shell`, `app` and the feature modules (only those that exist); add the **Shape** field ([assets/presentation-card-shape.md](assets/presentation-card-shape.md)); its **Changing this layer** gains the new-module recipe. The Presentation **test** card gains the view-model-test convention. Keep the card short — it points at the ADRs.
4. **The application's `CLAUDE.md`** ([assets/claude-md-section.md](assets/claude-md-section.md)): a short "UI architecture" paragraph in the architecture section, and the per-change checklist lines (a view has its view-model and previews; no hard-coded tokens; promote on second use; a new module brings its unit, previews and tests). If the laws are enforced, consider a `⚠` invariant for the most load-bearing one (view-models never import the UI framework).
5. **`DEVELOPER.md`** ([assets/developer-recipes.md](assets/developer-recipes.md)): the Presentation section's tree, and the recipes — adding a feature module, adding a view, adding a shared component / promoting one, adding a token, adding a navigation destination.
6. **The ADR index** gains the rows. **Queued work** — only if the user chose to spec enforcement or an adoption gap: in a constructed project, one **Task in the Jira space**, made by the rules of the project's queue page (`backlog/README.md`): under the application's maintenance epic (`Maintenance: <Application>`) unless the user names a release, labelled `queue-<app>`, its description in the project's ticket format (the coloured panels, written as HTML), and read back after writing. Writing to Jira is outward-facing: show the user the Task's summary, epic and labels and create it only on their go-ahead; if the Atlassian MCP server is missing or refuses, create nothing and report the Task as a follow-up. Its key then goes wherever the docs name the work — the ROADMAP line, and the ADRs' "until `<KEY>` lands". The queue page itself is not edited. Outside a constructed project, an item in that project's own backlog format, in the place the user names.
7. If the project has the module-map ADR and a layer-context check, the `styles`/`shell`/`app` names must agree with the map — note any module that doesn't exist yet as planned, not present.

## 4. Validate

- Every relative link in what you wrote resolves (if the `create-project-structure` skill is installed, run its `scripts/validate_docs.py <docs-root>`; otherwise check by script).
- No `{{` placeholder or `<!-- guide:` comment survives.
- Each framework-specific claim (an annotation name, a tool, an import to ban) matches the mapping reference; anything you are not sure is current for the project's framework version is stated as a `[default: …]`/`_TODO:_`, not asserted.

## 5. Report

Tell the user: where the context landed (each file, each ADR number); the framework idioms chosen (directory names, the view-model mechanism, the preview tool, the module unit); in adopt mode, the measured gap; the enforcement recorded (and the queued work, if specced — its Jira key in a constructed project); and anything left as an open call.
