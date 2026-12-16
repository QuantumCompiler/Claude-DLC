---
name: create
description: Use when the user runs /charter:create, or asks for a Project Atlas, a status page for a project, or one page (a Claude artifact) that shows where a project stands with its roadmap and every ticket. Makes a new atlas for this project, adopts an atlas built with an older copied builder, adds or changes a ticket or a release, or changes the atlas's settings, or removes a project from the Library.
---

# Charter: create

A **Project Atlas** is one HTML page, published as a Claude artifact, that shows where a project stands and holds every ticket whole. A script builds it from the project's own files or its tracker, so it is rebuilt, never edited.

**The rule everything follows from: the project's files or its tracker are the authority and the page is a copy.** Nothing on the page is typed by hand, and a source that cannot be read stops the build with the reason.

In these files `atlas.py <command>` stands for `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py" <command> --config .claude/charter/atlas.json`, run from the project's root. Commands that keep state also take `--data "${CLAUDE_PLUGIN_DATA}"`. The builder lives in the plugin: a project holds its data and that one config file, never a copy of the builder.

## What it does

| Capability | When the user says | Steps |
| --- | --- | --- |
| New atlas | "make an atlas", "a status page for this project", no atlas yet | [references/new.md](references/new.md) |
| Adopt | a project that copied the old builder and has its own `atlas.json` | [references/adopt.md](references/adopt.md) |
| Ticket or release | "add a ticket", "new release", "close or change ticket 12" | [references/ticket.md](references/ticket.md) |
| Settings | "rename the page", "change a colour", "another section title" | [references/settings.md](references/settings.md) |
| Remove from the Library | "take this project off the Library" | The Library below |

With arguments, match them to a row and do it, asking only for what is missing.

**Bare:** read the project first. With no `.claude/charter/atlas.json` and no old builder, go straight to a new atlas. Otherwise ask with the question tool which of the five, the likely one first.

**Remove a project from the Library.** The Library is the user's private artifact that lists their atlases. Find it (`atlas.py library --data "${CLAUDE_PLUGIN_DATA}"`, which takes no `--config`; else `list_artifacts` for the exact title `Project Atlas Library`), get the project's row path from `atlas.py entry` (its `path`; when `entry` stops, the same `atlases/<id>` from the repository's remote as [publish](../run/references/publish.md) says), and `db_write` a `delete` of that document. Never delete the atlas itself. The next publish writes the row again; say so.

Publishing is [/charter:run](../run/SKILL.md). The look of the page and its settings are the references the plugin holds: [settings](../../references/settings.md), [sources](../../references/sources.md), [page](../../references/page.md), [design](../../references/design.md).
