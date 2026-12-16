# Claude-DLC projects

For the conductor (`/orchestra:conduct --routine claude-dlc`): each project has one session, titled by its display
name, which builds with its routine (`/orchestra:build --routine <routine> --job <file> --files <paths>`) and checks
with the command shown. A request that names no project here, touches several, or is about a new thing to make goes
to the standing **Thinking Room** session.

Paths are from the repository root. An MCP server is a git submodule of a third-party project: its session builds
inside it (`--root MCP/<name>`), where its check runs, and moving Claude-DLC's pointer to it is a separate Claude-DLC
commit.

| Project | Folder | Session | Build routine | Check |
| --- | --- | --- | --- | --- |
| Orchestra | `Plugins/orchestra` | Orchestra | `orchestra` | (its session's routine) |
| Counsel Review | `Plugins/counsel-review` | Counsel Review | `counsel-review` | (its session's routine) |
| Ink | `Ink` | Ink | `ink` | `cd Ink && npm ci && npm run build` |
| Store | `Store/counsel-review` | Store | `store` | `counsel.py store check Store/counsel-review --main <origin/main's copy>` |
| Project Atlas | `Plugins/project-atlas` | Project Atlas | `project-atlas` | `python3 tests/run.py` and `python3 -m unittest discover -s tests` in the plugin |
| create-mvvm-architecture | `Skills/create-mvvm-architecture` | Create MVVM Architecture | `skill` | `python3 .claude/orchestra/checks/check_skill.py Skills/*` |
| create-project-atlas | `Skills/create-project-atlas` | Create Project Atlas | `skill` | the skill check, then `python3 tests/run.py` in the skill |
| create-project-structure | `Skills/create-project-structure` | Create Project Structure | `skill` | `python3 .claude/orchestra/checks/check_skill.py Skills/*` |
| Blender MCP | `MCP/mcp-for-blender` | Blender MCP | `mcp-for-blender` | `uv run --frozen --with pytest pytest -q` (one test deselected, see the routine) |
| MCP Unity | `MCP/mcp-unity` | MCP Unity | `mcp-unity` | `cd Server~ && npm ci && npm run build && npm test` (C# needs Unity) |
| MCP for Unity | `MCP/unity-mcp` | MCP for Unity | `unity-mcp` | `cd Server && uv run --frozen --extra dev pytest -q tests` (C# needs Unity) |
| Superpowers | `MCP/superpowers` | Superpowers | `superpowers` | its four `tests/*/test-*.sh` scripts (see the routine) |
| AutoRAG | `MCP/AutoRAG` | AutoRAG | none yet | needs `bun`, not installed here |
| GitDiagram | `MCP/gitdiagram` | GitDiagram | none yet | needs `bun`, not installed here |
| rea | `MCP/rea` | rea | none yet | needs Node `>=26.12.1` (here 26.8.1); then `npm ci && npm run check:fast` |
| SwiftLens | `MCP/swiftlens` | SwiftLens | none yet | its dependency `swiftlens-core` is not on PyPI, so `make test-unit` cannot install |
| Thinking Room | anything else | Thinking Room | the project's, or none | as the work needs |

Repository-wide work (the root README, `scripts/`, `docs/`, `.github/`, `.claude/orchestra/` itself) belongs to the
Thinking Room unless it is one project's own. Each build routine's notes and skills: `python3
Plugins/orchestra/scripts/orchestra.py routines show <name>`; check them all with `routines check`.
