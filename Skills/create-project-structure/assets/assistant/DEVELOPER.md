# {{APP_TITLE}} — Developer Reference

The module-by-module reference: the tree, each module's files and interfaces, the build/test/lint commands, and the recipes for every extension point. The rules and their reasons are in [CLAUDE.md](CLAUDE.md) and the [ADRs](../../adrs/{{APP}}/README.md); this file says *where things are and how to work with them*.

## Directory tree

```
{{TREE}}
```

## Build, test, lint

| Task | Command |
|---|---|
| Build | `{{BUILD_COMMAND}}` |
| Test (includes the layering and layer-context checks) | `{{TEST_COMMAND}}` |
| Lint / format | `{{LINT_COMMAND}}` |
| Run | `{{RUN_COMMAND}}` |

## The test table

| Suite | Layer | What it covers |
|---|---|---|
| `{{SUITE}}` | | |

## Modules

<!-- guide: one ### section per module, grouped by layer: its concern, its files, its public interface, what depends on it. Keep it factual; rationale goes in ADRs. Delete this comment. -->

### Infrastructure

### Data

### Business

### Presentation

## Recipes

### Adding a module

1. Decide its layer (the lowest one that can hold it) and its one-phrase concern.
2. Create `{{SOURCE_ROOT}}/<layer>/<module>/` and `{{TESTS_ROOT}}/<layer>/<module>/`.
3. Add its row to the module map (`{{MODULE_MAP_PATH}}`) with the modules it may depend on.
4. Add its build unit: {{BUILD_UNIT_RECIPE}}.
5. Add its name to its layer card's **Modules** line and to ADR 0002's table.
6. Run `{{TEST_COMMAND}}` — the layering and layer-context checks must pass.

<!-- guide: add a recipe for every extension point the application grows (a new screen, endpoint, command, driver, dataset). Delete this comment. -->
