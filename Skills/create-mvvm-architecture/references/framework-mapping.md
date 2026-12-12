# Mapping the laws onto a framework

The laws are fixed; the names are the framework's. Use these rows to tailor the ADR, the card and the recipes. Where a row is uncertain for the project's framework version, check the project's own code and docs, and record what you chose as a `[default: …]` rather than asserting it.

## View, view-model, and what a view-model may not import

| Framework | View | View-model (UI-toolkit-free) | Banned in `ViewModels/` |
|---|---|---|---|
| **SwiftUI** | `View` structs | `@Observable` class (Observation), `@MainActor`; or `ObservableObject` + `@Published` (Combine) on older targets | `SwiftUI`, `UIKit`, `AppKit` |
| **UIKit / AppKit** | view controllers + views | a plain class exposing state via closures, Combine publishers or Observation | `UIKit`, `AppKit` |
| **Jetpack Compose** (Android, Compose Multiplatform) | `@Composable` functions | `androidx.lifecycle.ViewModel` (or a plain class) exposing `StateFlow<UiState>`; intents as functions | `androidx.compose.*`, `android.view.*`, `android.widget.*` |
| **Android Views (XML)** | fragments/activities + layouts | `androidx.lifecycle.ViewModel` + `StateFlow`/`LiveData` | `android.view.*`, `android.widget.*`, view-binding classes |
| **Flutter** | widgets | `ChangeNotifier` (from `foundation`), or a Riverpod `Notifier` / Bloc | `package:flutter/material.dart`, `widgets.dart`, `cupertino.dart` (`foundation.dart` is allowed) |
| **React** (web), **Next.js** client components | function components | a plain TS class/module or a framework-free store (Zustand vanilla store, Redux slice, MobX class); a thin `use<Name>ViewModel` hook in `Views/` adapts it to React | `react`, `react-dom`, any component library |
| **React Native** | components | as React | `react`, `react-native`, component libraries |
| **Vue / Nuxt** | SFCs | plain TS modules; composables or Pinia stores whose logic lives in those modules — reactivity primitives (`ref`, `computed`) allowed | rendering/component APIs (`defineComponent`, `h`, `.vue` imports), UI libraries |
| **Svelte / SvelteKit** | `.svelte` components | plain TS + `svelte/store`, or runes in `.svelte.ts` modules | `.svelte` component imports, UI libraries |
| **Angular** | components + templates | an `@Injectable` facade using signals (`signal`, `computed`, `inject` from `@angular/core`) | `Component`/`Directive`/`ElementRef`, `@angular/common`, `@angular/forms`, `@angular/material`, `@angular/cdk` |
| **WPF / WinUI / MAUI / Avalonia** | XAML views (minimal code-behind) | CommunityToolkit.Mvvm `ObservableObject` with `[ObservableProperty]` / `[RelayCommand]` | `System.Windows.*` (WPF), `Microsoft.UI.Xaml.*` (WinUI), `Microsoft.Maui.Controls`, `Avalonia.Controls` |
| **Qt** (C++/QML, PySide/PyQt) | QML or Widgets | `QObject` with `Q_PROPERTY` and signals (QtCore only) | `QtWidgets`, `QtQuick`, `QtGui` |
| **Electron / Tauri** | the renderer's framework | per that framework's row; the main process / Rust core is the lower layers, and IPC messages are Data contracts | per that framework's row |
| **MVU** (Elm, Iced, Bubble Tea, Fabulous) | `view` functions | the `Model` + `update(msg)` — already the seam; keep `update` pure | the rendering module |
| **Unity (UI Toolkit) / Godot** | scene nodes, `MonoBehaviour`s, UI documents | plain C#/GDScript classes the scene scripts drive | `UnityEngine.UIElements`/`UnityEngine.UI`, engine node types |

## Injection, previews, tests, the module unit

| Framework | Injection (the `app` module wires) | Previews (§8) | View-model tests | Module unit |
|---|---|---|---|---|
| **SwiftUI / UIKit / AppKit** | initializer parameters typed as protocols | `#Preview("State name")` per state, inside `#if DEBUG`, fakes in `Previews/` | Swift Testing / XCTest | an Xcode framework target + its own shared scheme, or a SwiftPM target |
| **Compose / Android Views** | constructor injection (Hilt, Koin, or manual) | `@Preview(name = "State name")` composables; `PreviewParameterProvider` for fixtures; layout previews with `tools:` for XML | JUnit + `kotlinx-coroutines-test` (+ Turbine for flows) | a Gradle module per feature (`:presentation:<feature>`) |
| **Flutter** | constructor injection, Provider/Riverpod overrides | Widgetbook use-cases per state (or the framework's widget previews where the project's version has them) | `package:test` on the notifier; golden tests optional | a Dart package per module (melos workspace), or folders + an import lint |
| **React / Next.js / React Native** | factories/constructors; provided through context by `app` | Storybook stories, one named export per state (`*.stories.tsx`) | Vitest/Jest on the view-model module | a workspace package per module, or folders + `eslint-plugin-boundaries` / dependency-cruiser |
| **Vue / Nuxt** | provide/inject or constructor args | Storybook or Histoire stories per state | Vitest | as React |
| **Svelte / SvelteKit** | constructor args, context | Storybook stories per state | Vitest | as React |
| **Angular** | Angular DI with interface tokens | Storybook stories per state | Jest/Vitest/Karma on the facade | a library per module (Nx), with module-boundary tags |
| **WPF / WinUI / MAUI / Avalonia** | `Microsoft.Extensions.DependencyInjection` | design-time data: `d:DataContext` / Avalonia `Design.DataContext` set to a fake-backed view-model per state | xUnit / NUnit / MSTest | a project per module |
| **Qt** | constructor args; exposed to QML as registered types or context properties | QML preview files loading fake-backed view-models (Qt Design Studio / `qml` tool) | Qt Test / pytest | a CMake target (or Python package) per module |
| **MVU** | `init` arguments / effects | a gallery program rendering `view` for fixture models | tests on `update` | a module/crate/package per feature |
| **Unity / Godot** | constructor args, a composition scene | a sandbox scene per screen state | edit-mode tests (Unity Test Framework) / GUT | an assembly definition (Unity) / folder per module |

## Directory casing

| Ecosystem | Default |
|---|---|
| Swift, C#, Kotlin (feature modules), TS/JS | `Views/`, `ViewModels/`, `Components/`, `Models/`, `Previews/` (the house names) |
| Python, Dart, Rust, Go | `views/`, `view_models/`, `components/`, `models/`, `previews/` when the project's lint/style requires lowercase |
| Kotlin packages | `…/<feature>/ui/` (views) and `…/<feature>/viewmodel/` only if the project already uses that convention; otherwise the house names as package segments in lowercase |

One choice per application, recorded in the MVVM ADR.
