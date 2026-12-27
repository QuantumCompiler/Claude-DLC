# Claude-DLC projects

For the conductor (`/orchestra:conduct --routine claude-dlc`): each project has one session, titled by its display
name, which builds with its routine (`/foundry:implement --routine <routine> --job <file> --files <paths>`). A request
that names no project, touches several, or is about a new thing to make goes to the standing **Thinking Room**
session.

Paths are from the repository root. An MCP server is a git submodule of a third-party project: its session builds
inside it (`--root MCP/<name>`), where its check runs, and moving Claude-DLC's pointer to it is a separate Claude-DLC
commit.

The list of projects, with each one's folder and build routine, and the Thinking Room, lives in
[routines/claude-dlc.toml](routines/claude-dlc.toml):

```
python3 Plugins/orchestra/scripts/orchestra.py conduct units --routine claude-dlc
```

Each project's check is in its build routine. AutoRAG, GitDiagram, rea and SwiftLens have none yet: AutoRAG and
GitDiagram need `bun`, which is not installed here; rea needs Node `>=26.12.1` (here 26.8.1), then
`npm ci && npm run check:fast`; SwiftLens depends on `swiftlens-core`, which is not on PyPI, so `make test-unit`
cannot install. The Store's check is `counsel.py store check Store/counsel-review --main <origin/main's copy>`.

Repository-wide work (the root README, `scripts/`, `docs/`, `.github/`, `.claude/orchestra/` itself) belongs to the
Thinking Room unless it is one project's own. Each build routine's notes and skills: `python3
Plugins/orchestra/scripts/orchestra.py routines show <name>`; check them all with `routines check`.

## Keeping builds cheap

Batch related changes into one build, not one build per file or view. Use the `chore` routine for version bumps,
Ink or Shared syncs and doc-only edits: it has no inventory and no review stage.

## An Ink change and the plugins that carry it

The flow `ink-version` (inputs `summary`, `breaking`) raises Ink's version and writes `Ink/CHANGELOG.md`; then the
flow `ink-carriers` (input `summary`) runs `ink-sync-<plugin>` for every plugin `sync.mjs --list` names, in the same
worktree, so it all lands in one PR.
