# Design: Ink, the house style for every plugin and MCP server

Status: proposed, 2026-12-15. Applies to everything under `Plugins/` and `MCP/` in Claude-DLC, and to plugins
not written yet.

## Goal

One signature, kept for years. Every plugin's app looks and behaves like part of one family: the same palette and
type, the same cards, buttons, search bars, tables and navigation, and the same plumbing underneath (the page
server, the button above the prompt, opening the browser pane, settings, phone access). Each plugin still shows its
own content. The shared parts are written once.

This is a design system in the corporate sense: tokens, then components built only from tokens, then patterns
built from components, with a reference page that shows all of it. A brand, such as a company's version of
counsel-review, changes the tokens and nothing else.

## Where things stand

Both apps already follow the same shape, with no shared code:

| | Orchestra | counsel-review |
|---|---|---|
| Page | `assets/app.html`, 463 lines, one file | `assets/app.html`, 5,190 lines, one file |
| Tokens | 12 CSS variables | about 25, a superset (`--bg`, `--panel`, `--text`, `--accent`, `--line`, `--radius`, ... and levels, rows, icons) |
| Font | monospace everywhere | monospace everywhere |
| Server | `scripts/page_server.py`, 245 lines | `scripts/page_server.py`, 980 lines |
| Server rules | 127.0.0.1, random port, token, idle exit, phone listener behind a code, CSP `script-src 'unsafe-inline'` | the same, written separately, plus `/mod/state` and `/mod/events` for the mod |
| Mod | `hooks/register.tsx`: find Python, start the server, open the pane, the button above the prompt | the same, written separately |

They drifted because each was written on its own. Ink makes the shared half one source.

## Ink: four layers

```
Ink/
  tokens/        the design tokens: one source, built to CSS variables and a TypeScript module
  react/         the React + TypeScript component library, built from tokens only
  mod/           TypeScript helpers for a plugin's Claude Code mod (hooks/register.tsx)
  server/        Python helpers for a plugin's local page server
  gallery/       the reference page: every token and component, light and dark
  scripts/sync   copies Ink into each plugin and checks the copies are current
```

### 1. Tokens

One file, `tokens/tokens.json`, holds every value a component may use. It is built to:

- `tokens.css`: CSS custom properties on `:root`, with `[data-theme="dark"]` and `[data-theme="light"]` sets and
  `prefers-color-scheme` as the default;
- `tokens.ts`: the same names, typed, for code that needs a value (a chart's colors).

| Group | Holds | Example names |
|---|---|---|
| Color, base | surfaces, text, lines | `--surface-0` (page), `--surface-1` (card), `--surface-2` (raised), `--text`, `--text-dim`, `--line` |
| Color, roles | meaning, never a hue by name | `--accent`, `--accent-text`, `--ok`, `--warn`, `--bad`, `--info` |
| Color, levels | review and severity levels | `--level-critical`, `--level-medium`, `--level-low` |
| Type | families, sizes, weights, line heights | `--font-ui`, `--font-mono`, `--text-xs` ... `--text-xl` |
| Space | one scale, 4 px steps | `--space-1` ... `--space-8` |
| Shape | radii, borders, shadows | `--radius-s`, `--radius-m`, `--radius-l`, `--shadow-1` |
| Motion | durations and easing, off under reduced motion | `--motion-fast`, `--ease` |
| Layout | widths and rows | `--nav-width`, `--content-max`, `--row-height` |

A **brand** is a second JSON file holding only the values it changes (`brands/<name>.json`). It is merged over the
base at build time. Components never name a raw color, size or font; a lint rule refuses one.

### 2. React components

`Ink/react` is a component library in React 19 and TypeScript, styled with CSS Modules that read tokens only. It
has no runtime dependency beyond React.

| Family | Components |
|---|---|
| Layout | `AppShell` (side navigation, header, content), `Page`, `Section`, `Stack`, `Grid`, `Split` |
| Navigation | `SideNav`, `Tabs`, `Breadcrumbs`, `Link` |
| Content | `Card`, `StatCard`, `LinkCard` (a card that is one link), `Table` (sortable, sticky header), `List`, `EmptyState`, `Markdown`, `Code`, `Diff` |
| Input | `Button` (primary, secondary, quiet, danger; sizes), `IconButton`, `SearchBar` (with keyboard focus `/`), `TextField`, `Select`, `Toggle`, `Chips` |
| Status | `Badge`, `LevelBadge`, `Progress`, `Spinner`, `Toast`, `Banner` |
| Overlay | `Dialog`, `Menu`, `Tooltip` |
| Data | `useApi` (calls the plugin's server with its token, with loading and error states), `useEvents` (the server's event stream), `useRoute` (hash routes, as today) |

Every component has keyboard use, focus rings and labels built in. The gallery shows each one in every state.

### 3. Mod helpers

`Ink/mod` holds what every plugin's `hooks/register.tsx` repeats today, as plain functions the module imports:
finding Python, starting the page server and reading its first JSON line, opening a URL in the browser pane
(the tab reuse and `show_pane` from 0.7.1), and the button above the prompt with the shared row (the
`openButton` component each plugin offers, so any set of plugins shares one row).

Claude Code's rule that `$` is followed only into functions declared in the module stays: each helper that needs
`$` takes it as an argument and the module keeps a one-line wrapper. The mod's JSX is Claude Code's own element set,
not React; it uses Ink's tokens only through the names its surface allows (`suggestion`, `dimColor`).

### 4. Server helpers

`Ink/server` is a Python package, standard library only, with what both page servers repeat:
the listener on 127.0.0.1 at a random port, the token check, the host check, the idle exit, the phone listener
behind a code with its sign-in page, JSON responses, the event stream, and the static file serving for a built app.
A plugin's server keeps only its routes.

*What was built (0.7.0):* the package is `ink_server` (`Ink/server/ink_server/`), vendored into a plugin as
`vendor/ink-server/ink_server/` (`node Ink/scripts/sync.mjs --server`, checked by the `ink` check of the [local checks](local-checks.md), like `vendor/ink-mod`). It is a
base request handler and helpers, not the `App` route registration sketched here: `ink_server.http` has `Handler`
(quiet log, `send`, `json`, host, token and cookie reads, `redirect`), `asset`, `with_custom_css` and
`serve_background`; `ink_server.phone` has the code and cookie file, the Mac's names, wrong-code counting and the
phone's `Listener`. Each plugin's handler subclasses `Handler` and keeps its routes, what the phone may do, its
sign-in page and its Host names. Charter's static preview server is not moved.

### The MCP servers

They have no UI, so they take the conventions, not the components: the same layout (`scripts/`, `<name>_core/`,
`tests/`, `config/settings.default.json`), the same settings loader from `Ink/server`, the same README sections and
the same changelog style. A server that grows a page later gets the rest for free.

## Shipping it: each plugin carries its own copy

An installed plugin can only read files inside its own folder (Claude Code copies it into its cache, as it would on
a work machine). A `../../Ink` reference works on this Mac and breaks anywhere else. So:

- `Ink/scripts/sync` copies the parts a plugin uses into `<plugin>/vendor/ink/`, with `vendor/ink/VERSION`
  holding Ink's version and a hash of what was copied. The mod code goes to `vendor/ink-mod/` and the server
  package to `vendor/ink-server/` the same way.
- Each plugin's tests check that hash against its copy, and a check in the repository fails when a plugin's copy
  is older than `Ink/`. Editing a vendored file by hand is refused the same way.
- Ink has its own version and changelog. A plugin's changelog names the Ink version it moved to.

One source, and every plugin stays self-contained.

## Atelier writes Ink's design layers

Since Atelier 1.7.0, the design persona changes Ink. The design layers are `Ink/tokens/`, `Ink/react/`,
`Ink/gallery/`, `Ink/brands/`, `Ink/README.md` and this document. Ink's plumbing (`mod/`, `server/`, `templates/`,
`scripts/`, the package files and the lockfile) is not among them and stays with the project's `ink` build routine.

- **`atelier:ink`** is the routine that builds one change to the design layers. Its check installs from the lockfile,
  runs `npm run build` in `Ink/` (tokens, contrast, type check, gallery) and runs Ink's server tests. Foundry's review
  routine `ink` is required, and its medium findings go back to a fix round. Atelier's own `ui-review` is not a gate
  on it. Its rules are the skill `atelier-ink-rules`.
- **`atelier:ink-change`** is the whole route, started through `/atelier:design`. It requires the `owns` check, so a
  step of Atelier's that changes a file outside what Atelier owns fails the run.

| Step of the flow | Does |
| --- | --- |
| `start` | Makes the proposal file, `docs/design/ink-proposals/<name>.md`, when it is missing |
| `propose` | `atelier:ink-propose` writes it; left out when it is already written |
| `build` | `atelier:ink`, with its check and Foundry's review |
| `decide`, `gate` | A script reads the diff against the merge base with `origin/main`; a new token or export, a changed value, prop or signature, or a removal is asked about in one question. A gallery-only change or a bug fix is not |
| `breaking` | The diff needs nothing beyond what was approved; then whether it breaks |
| `version` | The project's `ink-version` |
| `carriers` | The project's `ink-carriers` |

**Version and changelog.** The project's routine `ink-version` writes them, by script with no model: it raises
`Ink/package.json` by a patch step, or a minor step for a breaking change, and writes `Ink/CHANGELOG.md`.

**Carriers.** The project's flow `ink-carriers` runs one `ink-sync-<plugin>` routine for each plugin that carries a
copy. Each copies Ink in, raises the plugin's version and CHANGELOG and runs the plugin's checks. The list of routines
is fixed: the first step fails if `sync.mjs --list` names a plugin without one. `node Ink/scripts/sync.mjs --list`
names every folder that holds a copy, one line each, with its kind (app, mod or server).

`/atelier:design` opens one pull request with Ink, the proposal and every plugin's copy, after the flow passes.

## The app pages in React

Each plugin with a page gets an `app/` folder:

```
<plugin>/app/
  index.html, src/main.tsx, src/views/*.tsx      the plugin's own pages
  vite.config.ts, tsconfig.json, package.json     shared presets from Ink
  dist/                                           the built page, committed
```

- **Vite builds** `app/` into `app/dist/`, and `dist/` is committed. An installed plugin never runs Node or
  `npm install`; Python 3 stays its only requirement. `package.json` and `node_modules` are for development only and
  are left out of what installs (the plugin's `.claudeignore` or the marketplace's file list).
- **The page server serves `dist/`** through `Ink/server`. The security policy gets stricter than today's:
  `script-src 'self'` and `style-src 'self'` with hashed file names, instead of `'unsafe-inline'`. The token stays
  required on every `/api` call; the static files hold no data.
- **The API does not change.** `/api/home`, `/api/runs` and the rest stay exactly as the current pages call them,
  so a view can move to React one at a time.
- **Phone access** serves the same `dist/`, with its sign-in page drawn by Ink.
- **`dist/` is rebuilt with every change to `src/`** (`npm run build` in the `app/`). The
  [local checks](local-checks.md) build `Ink/` but not each `app/`.

## The reference page

`Ink/gallery` is a React page showing every token (swatches, the type scale, spacing) and every component in
every state, in light and dark, for the base and for each brand. It is built like a plugin's app and can be
published as an artifact, so the house style has one page to point at.

## Moving the plugins onto it

1. **Tokens and the gallery**: settle the look (below), write `tokens.json`, build the gallery. *Done in Ink 0.1.0,
   with a WCAG contrast check over 44 light and dark pairs.*
2. **The React library**: the components both apps already draw (shell, navigation, cards, tables, buttons, search,
   badges, toasts), in the gallery first.
   *Started in 0.1.0: shell, navigation, tabs, buttons, fields, search, cards, badges, a sortable table, banners,
   progress and empty states. More join as the two apps need them.*
3. **`Ink/server` and `Ink/mod`**: lift the shared code out of both plugins with their tests, and move both to it
   without changing a page. *Done for both page servers (Ink 0.7.0): Orchestra's and Foundry's servers and phone
   modules are built on `ink_server`. Charter's static preview server is not moved.*
4. **Orchestra's app in React**: the first app, and the Orchestra UI work already planned. Small: home, runs, costs,
   measurements, activity, settings.
5. **counsel-review's app in React**, view by view: Home, Reviews, Routines & Skills, Create, Store, Settings. The old
   page serves the views not yet moved, until none are left.
6. **The MCP servers**: the layout and settings conventions, one server at a time as each is next changed. The conventions are written in
   `docs/mcp-conventions.md`, with a runnable template in `Ink/templates/mcp-server/`.

Each step ships on its own and leaves both plugins working.

## Decisions

- **The look: decided 2026-12-15.** A sans-serif for interface text (`--font-ui`: the system UI font,
  `-apple-system, "SF Pro Text", "Segoe UI", system-ui, sans-serif`), monospace for code, paths, ids and figures
  (`--font-mono`: `ui-monospace, "SF Mono", Menlo, monospace`). Both are system fonts, so nothing is downloaded.
- **The palette: decided 2026-12-15, "Ink".** Deep neutrals with a violet accent, light and dark equal (the
  starting values; the gallery tunes them for contrast):

  | Token | Light | Dark |
  |---|---|---|
  | `--surface-0` (page) | `#f6f6f9` | `#15151d` |
  | `--surface-1` (card) | `#ffffff` | `#1e1e28` |
  | `--text` | `#1a1a24` | `#e9e9f0` |
  | `--text-dim` | `#6b6b7b` | `#9999aa` |
  | `--line` | `#dcdce6` | `#33333f` |
  | `--accent` | `#5b4fd6` | `#8f86ff` |
  | `--accent-text` | `#ffffff` | `#12102e` |

  Status and levels keep the same meanings in every palette: `--ok` green, `--warn` amber, `--bad` red, and the
  review levels critical red, medium orange, low amber (today's counsel-review values to start).
- **Density: decided, compact.** 13 px interface text, 12 px for secondary text and code, 32 px rows and controls,
  tight padding: lists of runs, reviews and findings show many rows at once.
- **Corners and depth: decided, soft and flat.** 8 px for controls, 12 px for cards, 10 px for panels inside a
  card, hairline borders; shadows only on menus, popovers and dialogs.
- **A brand for work: decided, planned.** The corporate counsel-review becomes the first brand file
  (`brands/work.json`): its colors and fonts as tokens over Ink, everything else shared. Its values come from work
  later; nothing of it is in this repository until then.
- **The name: decided, Ink.** The palette and the kit share one name: the folder `Ink/`, the packages
  `@ink/tokens`, `@ink/react`, `@ink/mod`, and the Python package `ink`.

## What this does not do

- **No component in a mod is React.** Claude Code draws the mod's elements; Ink shares tokens with it, not code.
- **No runtime download.** Nothing is fetched from a CDN; fonts are system fonts or files in the plugin.
- **No single shared install.** Each plugin carries its copy; there is no package a plugin must find at run time.
