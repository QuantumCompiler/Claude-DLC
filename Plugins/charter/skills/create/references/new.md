# A new atlas

## 1. Ground

Find, without asking: the project's name; its tracker (a GitHub repository with issues, or a Jira site and project key, usually named in `CLAUDE.md`); its roadmap, spec and milestones documents; whether an atlas exists already (`.claude/charter/atlas.json`, an artifact link in `CLAUDE.md`, a copied builder folder with an `atlas.json`). If one exists, stop here: [adopt](adopt.md) an old one, or [change its settings](settings.md).

For a GitHub or Jira tracker, check it answers now (`gh issue list -R <repo> --limit 1`, or one Jira search). If it does not, stop and say so.

## 2. Settle what is the user's

Ask only what the project does not answer, in one round, recommendation first:

- The page's title (default "Project Atlas").
- The goal, when the spec has no section that states it. Do not invent one.
- Scope, for a tracker that holds several applications: one atlas per application (default), or one for all.
- Where the queue is, when the project has neither a tracker nor ticket files: a new project's queue is ticket files in the repository.

Everything else has a default in [settings](../../../references/settings.md); take it and say so. The look is not a question.

## 3. Write `.claude/charter/atlas.json`

Keys: `schema` 1, `requires` (the installed plugin's `version`, from `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`), `project`, `title`, `out` (the folder the built page goes in, beside the project's documentation, default `<docs>/atlas`), `docs`, `source`. Leave out any key whose default suits; every key is in [settings](../../../references/settings.md), and the sources in [sources](../../../references/sources.md). [atlas.example.json](../../../assets/atlas.example.json) is a start.

- **No tracker:** `"source": {"kind": "files", "dir": "<queue folder>"}`, then `atlas.py queue init` writes `releases.md` (no release yet) and `tickets/`. Add the first release to `releases.md` as `## <title>`, a `state: open` line, then its story. Write the first tickets as [ticket](ticket.md) says.
- **GitHub or Jira:** the tracker stays the source and the repository holds only the built copy. For Jira, save the search results to files first, as [sources](../../../references/sources.md) says, and pass them with `--tickets`.

## 4. Check, build

- `atlas.py check` (files source only) must end with `0 problems`.
- `atlas.py build --data "${CLAUDE_PLUGIN_DATA}"` ends with `checks passed` or `CHECKS FAILED`. A failed check is a bug in the settings or the documents: fix the cause. Read every `note:` line and resolve or report each.

## 5. Look at it

The counts in the build's report must equal the source's. Then `atlas.py serve --background --data "${CLAUDE_PLUGIN_DATA}"` prints the address; open it and look at the home page, one section, one release's board and one ticket at every size [design](../../../references/design.md) lists. The page loads its ticket files, so it is looked at served, never as a file.

## 6. First publish

Hand over to [publish](../../run/references/publish.md): the first publish creates the artifact, private to the user. After it, write the project's row in the Library as publish's "The Library row" says, making the Library first if the user has none. A Library that cannot be written does not fail the publish: say so.

## 7. The upkeep rule

Add this to the project's root `CLAUDE.md` (and to any skill or guide of the project that creates, edits or closes tickets), with the artifact's link:

> **The roadmap and every ticket are mirrored to the Project Atlas** (`<artifact link>`). When the roadmap, a ticket or a release changes, run `/charter:run` and publish in the same pass. The page is generated, never edited by hand.

## 8. Report

The artifact's link and the local address; the counts per section; every `note:` and what was done about it; what was defaulted; what was not verified.
