---
name: info
description: Use when the user runs /charter:info, or asks for the Project Atlas's link or address, where to open the atlas, or the local preview. Prints the artifact link and the local preview address of the atlas, then ends; on request, the ticket counts and whether the atlas is stale.
---

# Charter: info

Charter is the Program Manager: tickets, releases, status, the atlas and the Library; it can also apply a `priorities.md` to the ticket files (`charter:apply-priorities`). This prints where the atlas is.

Prints the addresses and ends. It asks nothing. Run from the project's root; `atlas.py <command>` stands for `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py" <command> --config .claude/charter/atlas.json`.

1. **The artifact link:** `artifact.url` in `.claude/charter/atlas.json`, the page for the phone (signed in to claude.ai). With none, say it has not been published: [/charter:run](../run/SKILL.md) does that.
2. **The local preview:** `atlas.py serve --background --data "${CLAUDE_PLUGIN_DATA}"` prints `http://127.0.0.1:<port>/index.html`, for this computer only. If it stops saying there is no built `index.html`, say to build with `/charter:run`.
3. **The Library link,** when there is one: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py" library --data "${CLAUDE_PLUGIN_DATA}"` (no `--config`) prints `{"slug", "url"}`; print its `url` as the Library of every project's atlas. With `none`, say nothing of it.
4. With no `.claude/charter/atlas.json`: say there is no atlas, and that [/charter:create](../create/SKILL.md) makes one. The Library link still prints.

Then end. Only on request:

- **Counts:** `atlas.py check` prints `<N> tickets, <M> problems` for a queue of ticket files (with `<C> cancelled` between them when any are, `<N>` leaving those out); for a tracker, the build's report has the counts.
- **Staleness:** `atlas.py status --data "${CLAUDE_PLUGIN_DATA}"` as [status](../run/references/status.md) says.
