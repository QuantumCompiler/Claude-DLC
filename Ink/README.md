# Ink

The house style for every Claude Code plugin and MCP server in Claude-DLC: one set of tokens (colors, type,
space, corners) and one React component library, so Orchestra, counsel-review and every future plugin look like
they belong together. The design is in [`../docs/ink-design.md`](../docs/ink-design.md).

| Folder | What it is |
|---|---|
| `tokens/` | `tokens.json`, the only source of values. `build.mjs` makes `dist/tokens.css` (custom properties named `--ink-*`, light and dark) and `dist/tokens.ts`. `contrast.mjs` checks every text and background pair against WCAG. |
| `react/` | `@ink/react`: React 19 components styled by CSS Modules that read tokens only. |
| `gallery/` | A page showing every token and component in light and dark. |
| `mod/` | Shared mod code for plugins (`buttonRow.tsx`, the one button row above the prompt). Copied into a plugin with `node Ink/scripts/sync.mjs --mod <plugin folder>` (to `vendor/ink-mod/`; add `--check` to verify, and `--mod --check` with no folder to verify every plugin that has a copy, as CI does). After a change in `mod/`, sync each of them. |
| `server/` | `ink_server`, the shared Python code of a plugin's local page server and its phone sign-in (standard library only): a base request handler and helpers (`http.py`), the phone's code and cookie, names, wrong-code counting and listener (`phone.py`). Routes and rules stay in the plugin. Copied into a plugin with `node Ink/scripts/sync.mjs --server <plugin folder>` (to `vendor/ink-server/ink_server/`; add `--check` to verify, and `--server --check` with no folder to verify every plugin that has a copy, as CI does). Its tests: `python3 -m unittest discover -s Ink/server/tests`. After a change in `server/`, sync each plugin. |
| `brands/` | Token overrides for a brand (the work brand comes later): `node tokens/build.mjs --brand <name>`. |

## Using it

```bash
npm install            # once, in Ink/
npm run gallery        # the gallery at http://localhost:5199
npm run build          # tokens, contrast check, type check, gallery build
```

`python3 scripts/ci.py run <n>` runs the build, the server tests and every `sync.mjs --check` for a pull request that
changes Ink or a vendored copy. `node Ink/scripts/sync.mjs --check` with no folder verifies every plugin's app copy.
`node Ink/scripts/sync.mjs --list` names the folders those checks cover, one `<kind>` (`app`, `mod` or `server`), tab,
folder line each; add `--mod` or `--server` to list one of those kinds.

In a page: import `@ink/tokens/tokens.css`, then `@ink/react/base.css`, then components from `@ink/react`.

## Rules

- Every value comes from a token: no hex colors or pixel sizes in a component. A value that is missing becomes a
  token first.
- System fonts only: `--ink-font-ui` for the interface, `--ink-font-mono` for code, paths, ids and figures.
- One primary button per view. Hairline borders; shadows only on menus, popovers and dialogs.
- `npm run contrast` must pass after any color change.
- The theme follows the system unless the page sets `data-theme="light"` or `"dark"` on `<html>` (`useTheme`).

## Components (0.13.0)

`AppShell`, `SideNav`, `Tabs`, `PageHeader`; `Button`, `IconButton`; `TextField`, `SearchBar` (press `/` to
focus it), `Select`, `Toggle`; `Card`, `Panel`, `StatCard`, `LinkCard` (a card that is one link); `Badge`, `LevelBadge`, `ProjectName`; `Table` (sortable);
`ActionBar` (sticks to the bottom of the viewport), `Banner`, `EmptyState`, `Progress`, `Spinner`, `Toast`; `Stack`, `Grid`, `Section`,
`CollapsibleSection`, `Mono`; `RunsList`; `StackedColumns`, `BarList`; `DataTable` (slim, sortable, day-grouped, expandable rows); `Icon`. Format helpers: `formatUsd`,
`formatTokens`, `formatDay`, `plural`.

Added in 0.18.0: `ProjectName` (`name`, and `mark` when the project has one), a project's name with its mark as an accent
badge, for tables, headings and list rows: `<ProjectName name="sample-app" mark="Autonomous" />`. It is inline text, so
it takes the size and weight around it, and a long name wraps with the badge below. The mark is words, so it does not
rest on color; without one only the name is drawn. Pickers (`Select`), charts and legends take plain text: write the
same words into the name as `sample-app · Autonomous`.

Added in 0.13.0: chart data helpers (pure TypeScript, no React), generalised from Orchestra's Costs page: `topSeries`
(the top 3 keys by total, then one "Other"), `seriesKeyOf` (a key's folded series key), `dayColumns` (one
`StackedColumn` per local calendar day, 14 at most and 7 at least, counting items or summing a `value`) and `barRows`
(`BarList` rows, `color` = the series position).

0.16.0: a `Segmented` option takes a `tone` (`warn`, `accent` or `bad`), which colors it while it is on. An option
without one looks as before.

0.14.0: `Ink/templates/mcp-server/`, a runnable template for an MCP server (layout, layered settings loader, README and
changelog skeletons); the conventions are in `docs/mcp-conventions.md`. No component changed.

0.13.1: DataTable cells are tighter on a narrow container.

Added in 0.12.0: `DataTable`, the slim sortable table moved from Orchestra's Costs page: sticky header buttons that sort
(stable, `firstDir` sets the first click), day groups with a heading and an aside while the default sort is on, expandable
detail rows, `narrowHide` columns that hide under 35rem of table width, and `ellipsis` cells. The format helpers
`formatUsd`, `formatTokens`, `formatDay` and `plural` are shared too. `StackedColumns` no longer prints a total above a
column whose total is 0 (its readout and label still say it).

Added in 0.11.0: charts built with HTML and CSS (no chart library), `StackedColumns` and `BarList`, and the data-viz
color tokens `viz-1` to `viz-4` and `viz-other`. A series' color is its position in the `series` array the page passes
(`vizColor(i)`: `viz-1` to `viz-4`, then `viz-other` from the fifth on), never its rank, so the caller keeps the order
stable and folds the rest into one "Other" series. In light mode slots 2 to 4 are below 3:1 contrast on the surface, so
a chart always prints its values as text and ships a table for screen readers.

Added in 0.10.0: `CollapsibleSection` takes `onOpenChange(open)`, called once after mount with the starting state and
after every change.

Added in 0.9.0: `CollapsibleSection` (a `Section` whose title is a button; `storageKey` remembers it per page in
`localStorage`) and `RunsList` (Orchestra's runs list: folded repeats and flow steps, "Recent runs" and "Previous runs"
grouped by day, filter tabs, a scratch switch). `RunsTable` is gone: every app uses `RunsList`.

Added in 0.6.0: `SubNav`, the pages inside one section of the navigation (`Tabs` stays for switching what a page shows).

Changed in 0.5.1: on a narrow screen with no tab bar, the navigation runs in rows above the page, one a group.

Added in 0.5.0: `RunsTable`, `RunReport` and `RunResult`, Orchestra's build and port runs, drawn the same in its app
and in Foundry's.

Added in 0.4.1, for the hub (docs/hub-design.md): inside a frame it names `ink-embedded`, `AppShell` draws the
page alone; `bare` drops the page's margins; `useTheme` follows a change made by another page of the origin.

Added in 0.4.0, for Counsel Review: `TabBar` (with `AppShell`'s `tabs`, on a narrow screen), `TextArea`,
`Segmented`, `Dialog`, `Markdown`, `Code`, `Diff`, `QrCode`; `ActionBar` takes `stacked` for a composer.
