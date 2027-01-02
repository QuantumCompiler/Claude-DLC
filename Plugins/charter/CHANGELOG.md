# Changelog

## 0.7.9

- **Cancelled tickets are no longer counted as closed.** Totals and bars leave them out, and every count names them apart ("2 cancelled"): the atlas, the build's report, `check` and the Library.
- A cancelled release (`state: cancelled` in `releases.md`, or every one of its tickets cancelled) is listed in a section of its own, Cancelled, not under Completed Work.
- `queue next` offers no ticket of a cancelled release, and `queue new` does not put a ticket in one by default.

## 0.7.8

- The Atlas Library can carry a card that opens Orchestra's phone page.
- Charter now needs Orchestra 0.141.4 or later.

## 0.7.7

- **A release is shown as shipped only after the merge** (a queue of ticket files in git, `shipped_by` "closed"). One whose tickets are all closed is under review until its section of `releases.md` is closed on the default branch, or a tag names it as written (`v1.0` is not `v1.0.0`) and no other release. A project that leaves merged releases `open` or `current` in `releases.md` should close them there.
- A git tag that names no release of the queue or roadmap is ignored, unless its version is below them all.
- `status` calls the atlas stale after a release is closed on the default branch.

## 0.7.6

- The Library shows what is really being built and what needs you.
- A release counts as being built when one of its tickets is in progress or closed, or its pull request or tag is still to come. When none is, the atlas says the next one is not started.
- A release kept for later is marked with a `later: yes` line in `releases.md`.
- "Needs you" counts only open questions in the releases being built and the next one. "Split first" is no longer a question: those tickets show as Split first, in the Blocked column.

## 0.7.5

- The copy of Ink is 0.18.0: it adds `ProjectName`, a project's name with its mark, which Charter does not use yet, so nothing behaves differently.

## 0.7.4

- Carries Ink 0.17.1. It changes links drawn by Ink's Markdown, which Charter does not use, so nothing behaves differently.

## 0.7.3

- Carries Ink 0.17.0. Ink's Markdown now draws nested bullets nested; Charter does not use it, so nothing behaves differently.

## 0.7.2

- **A ticket's Jira address shows as its key.** In a release's description and in a ticket's body, a `/browse/ACM-12` address links to the ticket on the page, or to Jira when the ticket is not on it. A link with words of its own, and an address that goes on past the key (`?query`, `#fragment`, `/more`), are as before.
- **What follows an address is no longer swallowed by it**: an apostrophe, `**` or a dash, so both ends of a range are links.
- **A description holding only inline HTML is converted** (links, bold, italic, code), not shown as tags. A tag mentioned in backticks or a code block stays as written.

## 0.7.1

- **A Jira epic's HTML description is read.** It is converted as a ticket's body is, so the release's page shows text and working links, not tags. Markdown comes through unchanged.
- **A connector result wrapped in `"data"` is read**, not stopped with "no issues found".
- **A roadmap line's bold label is no longer its title.** In `**Gate:** a round is playable.` the title is "A round is playable", and the card shows "Gate" beside it. A label has its colon inside the bold and no feature code; `**Title**: rest` and `**F1 — Title:** rest` are as before.
- **A long address wraps on a phone** in a release's description and on roadmap cards, instead of running past the edge.

## 0.7.0

- **Charter's own spec writer is removed.** The routine `charter:idea-to-spec`, the skill `spec-format`, `atlas.py draft-check specs` and the spec path of `/charter:run` are gone. Writing a spec is Compass's (`/compass:run`). Tickets stay with Charter.
- **The old name still works.** `charter:idea-to-spec` is an alias for `compass:idea-to-spec` and needs `compass` in `personas.enabled`.
- **`charter:idea-to-publish` needs Compass.** Its first step is `compass:idea-to-spec`, with no fallback; with Compass off, the flow and `/charter:run` say to turn it on.
- **Needs Orchestra 0.101.0.** `persona.json` names `compass` as optional, so `routines check` stays quiet about the alias and the flow while Compass is off.

## 0.6.5

- **Two small flows for other flows to run.** `charter:apply-priorities` shows what the priorities file would change, asks, and writes only when the answer is `apply`. `charter:atlas-check` checks the queue. Both need Orchestra 0.92.0.

## 0.6.4

- Charter declares the activity words for its job and routines in `persona.json`.

## 0.6.3

- Releases that share a version number keep the order of releases.md, and "being built now" takes the one with work under way. It used to differ between builds.

## 0.6.2

- **Agents name a model family, not a version.**
- Needs Orchestra 0.81.0, which applies the approved model of each family. With Orchestra off, its agents run Claude Code's own latest model of their family.

## 0.6.1

- **Security: only web and mail links.** A page links only http, https, mailto and relative addresses.
- **Security: the local preview answers only to this computer's names.**

## 0.6.0

- **`charter:apply-priorities`.** A hidden skill applies `priorities.md` (the Compass plugin writes it) to the ticket files: it shows each old and new value and writes only after an explicit "apply".
- **`atlas.py queue priorities` and `queue apply-priorities --token <hex>`.** The first writes nothing; the second writes only the `priority` and `release` lines of the named open tickets, all or nothing, and refuses when the priorities file, `releases.md` or one of those tickets changed after the list.

## 0.5.2

- **The draft agent runs on Claude Sonnet 5.6.**

## 0.5.1

- **The agents' descriptions match Foundry's.** Foundry shortened its agents' descriptions to "Playbook stage; never call directly." in 0.25.1 to keep always-loaded text under the 600-token budget; Charter's four agents still carried the longer text and so failed `test_the_agents_have_foundrys_front_matter`. They now use the shorter text (the shorter side is right: agent descriptions are loaded in every session). No behaviour changes.

## 0.5.0

- **Charter is the Program Manager.** The plugin description, README and `/charter:info` say so: tickets, releases,
  status, the atlas and the Library.
- **The spec side is deprecated.** `charter:idea-to-spec`, the `spec-format` skill, `atlas.py draft-check specs` and the
  `/charter:run` spec row are marked deprecated, and still work. **This release starts the two-release window**: they
  may be removed in Charter 0.7.0 (ticket 81). A project without Compass loses nothing.
- **`charter:idea-to-publish` step 1 follows Compass.** With `compass` in `personas.enabled` it runs
  `compass:idea-to-spec`; with Compass off or not installed it runs Charter's own copy, as before (`else_run`). Later
  steps read the spec from the step's outputs. The step's `files` also takes the flow's `files`, so a project's own
  docs paths can be named. The `/charter:run` spec row points to `/compass:run` when Compass is on.
- Needs Orchestra 0.76.0 (`else_run`).

## 0.4.3

- **Implementations.** Charter's skills folder is `implementation-skills/` (Orchestra still reads `build-skills/`), its
  routines `idea-to-spec` and `spec-to-tickets` are `kind = "implementation"`, and the flow `idea-to-publish` asks
  "Implement these tickets?" and runs its `implement` step with the project's `ticket` implementation routine.
  Needs Orchestra 0.22.0.

## 0.4.2

- `charter:idea-to-publish` has a new input, `files` (comma-separated: the files and folders the idea may touch). The
  `build` step passes it, with the ticket, as the build's `files`, so a project's `ticket` routine need not list `files`
  itself. `references/idea-to-publish.md` has the session pick those files (under 80 in all) and say them to the user.
- The `tickets` step no longer takes the whole tickets folder (a build covers at most 80 files, so it failed on a queue
  of about 80 tickets). `charter:idea-to-publish` has a new input, `latest`, in place of `queue`: the queue's
  highest-numbered ticket file (`<queue>/tickets/1.md`, a file to create, in a queue with no ticket yet). The step's
  `files` are the spec and `latest`; the new tickets are numbered after it. `references/idea-to-publish.md` has the
  session find it.

## 0.4.1

- Carries Ink 0.7.0's copy of the mod parts. Nothing behaves differently.

## 0.4.0

- The first end-to-end flow, `charter:idea-to-publish` (a `flow` routine, budget $15): it writes a spec from an idea,
  asks whether to write tickets, writes them, asks whether to build them, builds each with the project's own `ticket`
  routine and validates the queue with `atlas.py check`. It does not publish: a session does, with `/charter:run`.
- `/charter:run` has a row for it ("build this idea end to end") and `references/idea-to-publish.md`.
- Needs Orchestra 0.20.0 or later, which runs flow routines.

## 0.3.3

- A publish from a temporary checkout (a git worktree, say) of a repository whose main folder is not temporary now
  records the project in the Orchestra hub, with the main folder as its path. Before, it recorded nothing, silently.
- `published` says `note: not recorded in the hub: <why>` when the hub was to be written and was not (it still exits
  0). It says nothing when there is no hub.

## 0.3.2

- `tickets/search.json` is split into shards of at most 8 MiB when the index is larger: it then holds
  `{"shards": ["search.1.json", ...]}` and each `tickets/search.<n>.json` is a list of entries. A smaller index is
  written as before. The home search fetches every shard and joins them in order.
- `plan` sends `tickets/search.json` after the shards it names.

## 0.3.1

- The page matches Sovereign's before the move: a Future Work card counts every sub-item as a part (those naming a ticket
  too), groups them Specced out, Still to spec and Rulings and notes, and labels and pills them as the reference does; its
  state is never "Closed" and its ticket chips list open tickets first.
- Lands-in chips keep their width and the row scrolls sideways. The Designed and waiting chips show each release's open
  tickets. Tile figures are in the ink colour; the goal box's paragraphs are at most 80ch with the reference's type sizes.
- An Ideas card takes a leading `*status:*` as its pill (else "Idea") and is titled by the words up to a bracket, `;` or
  `: `; code in a title does not break the line.
- A merged branch's Maintenance row shows the pull request's title after the branch chip. An open ticket's Details say
  "Opened <date>" (the model may carry `created_at`).
- `references/settings.md` lists `maintenance.products`.
- A home tile is a `div`: its label and figure are a stretched link to its page, its chips and Maintenance's "N finished"
  are links of their own, and a chip's count has a gap after the version.

## 0.3.0

- Charter writes specs and tickets on Orchestra (0.19.1 or later, now a dependency): the stage pack `charter:write`
  (agents `inventory`, `draft`, `draft-strong`, `review` and their prompts, written for documents, not code), the
  routines `charter:idea-to-spec` and `charter:spec-to-tickets`, and the build skills `spec-format` and `ticket-format`.
- `/charter:run` writes a spec from an idea and turns a spec into tickets; nothing is built from them without the
  user's yes. The hidden `backlog` skill points to them.
- New `atlas.py draft-check specs|tickets`: checks the specs or the tickets a write routine left (new or modified
  against git HEAD), and is the routines' check.
- A ticket's `## Design` section: the queue's check wants text under it and only one; the page shows it as a Design
  panel in the Description chip, after the description.

## 0.2.7

- Ink 0.6.1.

## 0.2.6

- Ink 0.6.0.

## 0.2.5

- With Orchestra installed, the Atlas button above the prompt gives way to the Orchestra button.

## 0.2.4

- Says how its atlas is previewed, for the servers list Orchestra writes.

## 0.2.3

- Declares itself to the Orchestra hub, and records its atlas's address there.
- A clone of a repository on this computer (of a worktree, say) is that repository's project. Temporary folders and
  plugins' data folders are no longer written to your own hub as projects.

## 0.2.2

The gate no longer refuses a page built from a branch that was rebased or squash merged.

- The build records a `sources` digest in `built-files.json`: a sha256 over the git object ids of the config, the
  documents and (for a files source) the queue folder at HEAD. When the live commit is not an ancestor of HEAD, or is
  not in this clone, `gate --live` passes with a note if HEAD or a commit within 500 back from it has the same digest.
  A page built from content HEAD never held is still refused. Older records keep working.

## 0.2.1

A project's atlas now links back to the Library.

- A `← Library` link in the top bar of every page, to the url in `<data>/library.json`. Only an `https://claude.ai/`
  url is drawn. `atlas.py build` and `gate` take `--data` (default `$CLAUDE_PLUGIN_DATA`) and pass it to the builder.

## 0.2.0

The first version number since 0.1.0; installed copies are cached by version, so they pick all of this up now.

- A publish gate that refuses a stale or uncommitted checkout, with `atlas.py gate`, `plan`, `published` and `status`.
- `/charter:create`, `/charter:run` and `/charter:info`, and the hidden backlog skill. They replace
  `/create-project-atlas`. Adds the `build`, `serve` and `queue` commands.
- The Library: one private artifact listing every project's atlas (`entry`, `library`).
- The Atlas button in the shared button row above the prompt, in a project with `.claude/charter/atlas.json`.
- Project identity: the Library's rows are keyed by the shared project key, and `published` and `serve` write the
  shared registry.
