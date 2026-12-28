---
name: run
description: Use when the user runs /charter:run, or asks to publish, update or republish the Project Atlas, to rebuild or preview it, to see whether it is stale, or to answer the comments left on its artifact. Pulls, gates, builds and publishes the atlas as a Claude artifact. It also turns a spec into tickets, on Orchestra; writing a spec from an idea is Compass's job (`/compass:run`).
---

# Charter: run

The Project Atlas is built from the project's own files or its tracker and published as a Claude artifact. Only a session can call the artifact tools, so this skill publishes; a script decides everything else.

In these files `atlas.py <command>` stands for `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py" <command> --config .claude/charter/atlas.json`, run from the project's root. Commands that keep state, and `build` and `gate` (the page's ← Library link comes from the data folder), also take `--data "${CLAUDE_PLUGIN_DATA}"`. With no `.claude/charter/atlas.json`, there is nothing to run: send the user to [/charter:create](../create/SKILL.md).

## What it does

| Capability | When the user says | Steps |
| --- | --- | --- |
| Publish | "publish", "update the atlas", "republish" | [references/publish.md](references/publish.md) |
| Build and preview | "build", "preview", "show me the page" | [references/build.md](references/build.md) |
| Status | "is it stale?", "what changed?" | [references/status.md](references/status.md) |
| Comments | "answer the comments", "the review on the atlas" | [references/comments.md](references/comments.md) |
| Write a spec from an idea (Compass's job) | "write a spec for…", "spec this idea" | `/compass:run`; see [Writing a spec](#writing-a-spec) |
| Turn a spec into tickets | "make tickets from the spec", "break this spec down" | [references/tickets.md](references/tickets.md) |
| From an idea to a published atlas | "build this idea end to end", "idea to publish" | [references/idea-to-publish.md](references/idea-to-publish.md) |
| Apply the priorities to the tickets | "apply the priorities", "apply priorities.md" | [apply-priorities](../apply-priorities/SKILL.md) |

With arguments, match them to a row and do it, asking only for what is missing.

**Bare:** ask with the question tool what the user is after: publish, build and preview, show what is stale, answer the comments, write a spec from an idea (with `/compass:run`), or turn a spec into tickets. Publish first.

## Writing a spec

Charter does not write specs: tell the user to run `/compass:run`. With `compass` not in `personas.enabled`, say this one sentence and stop:

> Writing a spec needs Compass: turn it on by adding `compass` to the setting `personas.enabled`.
