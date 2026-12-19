# Orchestra flavor: design

Date: 2026-12-19. Status: draft for approval. Owner: Orchestra (engine, hub app).

## Goal

"Flavor" is a structured memory of how the user likes their work done: UI, architecture, code style, process.
Orchestra keeps it once and gives it to whatever session runs in whatever project, so Claude starts with a general
idea of the user's taste. It is a structured memory beside Claude Code's own free-text memory, not a replacement.

## Decisions (from the user, 2026-12-19)

| Question | Decision |
| --- | --- |
| Categories | `ui`, `architecture`, `code-style`, `process`. A category is a plain string, so more can be added later without migration |
| Learning | Suggested from corrections, then confirmed. Entries can also be written by hand. Nothing is applied until accepted |
| Storage | Global, plus per-project overrides. Both live in Orchestra's data folder; nothing is written into a repository |
| Delivery | A SessionStart hook injects a short digest. (Brief injection and an on-demand skill are deferred; see Out of scope) |
| App | A top-level **Flavor** tab in the Orchestra app, between Projects and Settings |
| Memory files | Separate. Orchestra reads Claude Code memory files read-only and proposes suggestions from them. It never writes them |

## Data model

Folder `<data folder>/flavor/` (the same data folder as run records; mode 0600 files, written atomically):

| File | Holds |
| --- | --- |
| `global.json` | Accepted entries that apply everywhere |
| `projects/<project_key>.json` | Accepted entries for one project, keyed by the existing `project_key` (`scripts/orchestra_core/project_key.py`) |
| `suggestions.json` | Pending and dismissed suggestions, global or project-scoped |

An entry:

```json
{
  "id": "f-7c1a",
  "category": "ui",
  "text": "Compact density, soft flat surfaces, violet Ink palette; no ad hoc styles.",
  "strength": "rule",
  "overrides": null,
  "created": "2026-12-19T10:00:00Z",
  "updated": "2026-12-19T10:00:00Z",
  "source": "manual | suggestion | memory-import",
  "evidence": "short quote or note, never code or file contents"
}
```

- `strength`: `rule` (always) or `lean` (usually). Default `lean`.
- A project entry with `overrides: "<global id>"` replaces that global entry in that project. A project entry without it
  is simply added. A project can also set `overrides` with empty `text` to switch a global entry off there.
- `text` is one sentence to three at most. Over 400 characters is refused.
- Suggestion: the same shape plus `scope` (`global` or a project key), `status` (`pending`, `dismissed`) and `count`
  (times seen). Accepting moves it into the matching entries file; dismissing keeps it so it is not suggested again.

## Resolving flavor

`flavor.resolve(project_key)` returns global entries, minus those overridden or switched off by the project, plus the
project's own, grouped by category in the fixed order UI, architecture, code style, process, then others. Pure, no model
calls, standard library only (like the rest of `orchestra_core`).

## Delivery: SessionStart hook

`hook.py session-start` already runs in every project. It additionally prints `hookSpecificOutput.additionalContext`
with a digest:

```
Your user's flavor (how they like work done). Follow it unless they say otherwise this session.
UI: [rule] ... · [lean] ...
Architecture: ...
(Project overrides applied.) If the user corrects you or states a lasting preference, record it:
orchestra.py flavor suggest --category <c> --text "<one sentence>" [--project]
```

- Capped by `flavor.max_chars` (default 1500); `rule` entries first, then the newest `lean` ones; says how many were left out.
- Nothing is printed when flavor is empty or `flavor.enabled` is false (so a fresh install costs zero tokens).
- It never fails the session (the hook's existing guard).

## Learning: suggestions

No model call is spent on learning. Two sources:

1. **The session model.** The digest tells it to run `orchestra.py flavor suggest` when the user corrects it or states a
   lasting preference. This is the main source: the model already understands the correction. Repeats of the same text
   raise `count` instead of adding a row. The command takes `--project` for a preference that is about this project only.
2. **Memory import (read-only).** `orchestra.py flavor import-memory` reads `~/.claude/projects/*/memory/*.md` files whose
   frontmatter `type` is `feedback` or `user` (or whose body states a preference), and queues each as a suggestion with
   `source: memory-import` and the file name as evidence. It runs only when asked (a button on the Flavor tab). It never
   edits a memory file and does not copy `MEMORY.md`.

Every suggestion waits in the **Suggestions** inbox. Accept (optionally edit text, category, strength, scope), or dismiss.

## The Flavor tab

New top-level tab **Flavor** in the hub app, in Ink house style (sans UI, violet palette, compact, soft flat; Ink
components only). Layout:

- Header with a scope switch: **Global** or a project (the project list the Projects tab already has).
- Pending **Suggestions** card first when any exist: each shows text, category, scope, evidence, count, with Accept,
  Edit and Dismiss.
- One section per category listing entries: strength chip, text, edit and delete. Inline **Add** per category.
- In a project scope, global entries show as inherited, with **Override** and **Switch off here**.
- **Preview** card: the exact digest a session would receive in that scope, with its character count.
- **Import from Claude memory** button.
- Empty state in plain words that says what flavor is and how entries arrive.

The page reads and writes through the app's existing server (`orchestra.py app-data` style handlers), never the files
directly. Checked on desktop, iPhone Duo both orientations, iPhone, light and dark.

## Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `flavor.enabled` | true | Inject flavor at session start and accept suggestions |
| `flavor.max_chars` | 1500 | Digest size cap |
| `flavor.suggest_from_session` | true | The digest asks the model to record corrections. Off: the digest is read-only |

## Privacy

Flavor stays on this machine in the data folder. Entries hold preferences, not code or file contents. Evidence is a short
note. Nothing is sent to any service by Orchestra; the text does reach the model in the session, as the point of it.

## Build plan (Foundry implementations, one PR each, version bumped per PR)

| PR | Version | Holds |
| --- | --- | --- |
| 1. Store and delivery | 0.29.0 | `orchestra_core/flavor.py` (store, resolve, digest, suggestions), `orchestra.py flavor` commands (`list`, `add`, `edit`, `rm`, `suggest`, `accept`, `dismiss`, `preview`), settings, SessionStart injection, unit tests, README and CHANGELOG |
| 2. Flavor tab | 0.30.0 | The tab and its page (scopes, suggestions inbox, entries, overrides, preview), `app-data flavor` handlers, rebuilt `app/dist`, checked in all viewports and both themes |
| 3. Memory import | 0.31.0 | `flavor import-memory`, the Import button, tests with fixture memory files |

## Out of scope for now

- Injecting flavor into Foundry implementation briefs, and a model-queried skill (`flavor show <category>`). The store and
  `resolve` are built so both are small later additions.
- Automatic application of detected preferences without confirmation.
- Writing to Claude Code memory files.
- Syncing flavor between machines.

## Not yet verified

- That `additionalContext` from a plugin SessionStart hook reaches the model in the desktop app and the CLI (checked when
  PR 1 is built).
- That models reliably run the `suggest` command unprompted; the first measure is how many suggestions arrive per week.
