# Change settings

A request to change the page's **content** is a change to the tickets, the documents or the tracker, never to the HTML. A request to change its **shape or look** is a change to `.claude/charter/atlas.json`:

1. Find the key in [settings](../../../references/settings.md) (a renamed section keeps its address, so `#planned` still opens it). Edit `.claude/charter/atlas.json`; keep `artifact` as it is.
2. When no setting covers it, it is a change to the plugin's builder, made across the whole page and checked at every size ([design](../../../references/design.md)). Say so: it is made in a clone of Claude-DLC, not in the project.
3. `atlas.py build`, look at it as [new](new.md) step 5 says, then publish with [run](../../run/references/publish.md).

`requires` moves up only when the page needs a newer plugin than the one it names.
