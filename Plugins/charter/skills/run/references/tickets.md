# Turn a spec into tickets

Orchestra writes the tickets: its routine `charter:spec-to-tickets` drafts `<queue>/tickets/<n>.md` from a spec, and `atlas.py draft-check tickets` checks them after each round. This skill only prepares the job and shows the result.

It needs `.claude/charter/atlas.json` with a files queue (`"source": {"kind": "files", ...}`); [/charter:create](../../create/SKILL.md) makes it. Without one, say so and stop.

1. **Name the spec** (`docs/specs/<name>.md`) and read it. Ask with the question tool what only the user can decide: which release the tickets go to, what comes first, and any open question the spec leaves that a ticket must wait for.
2. **Save the job** as a file in the session's scratch folder, outside the repository: the spec's path, the release, the order, and what the user decided.
3. **Run it.** Orchestra off or not installed: say so and stop. Otherwise call the skill `orchestra:run` with `--pack charter:write --routine charter:spec-to-tickets --job <the job file> --files <list>` and follow it. `--files` names the spec, the queue's `releases.md` and two recent ticket files (the files to read), and the queue's `tickets/` folder is where the new ones go.
4. **After the run**, show the user the tickets that were written (number, title, release, order) and ask whether they are right. Nothing is built from the tickets without the user's yes.
5. **Then the upkeep rule**: the queue changed, so run `atlas.py check` (it must end with `0 problems`), then publish with [Publish](publish.md) in the same pass.

Each ticket is one change that can land on its own, and together they cover every acceptance criterion of the spec. A spec's open question that belongs to a ticket goes in that ticket's `## Open questions` table, marked `[user]`, with the flag `needs-decision`.
