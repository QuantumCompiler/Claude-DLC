# Publish

Read the artifact tools' guide first if this session has not published yet. Work from the project's root. Save every file named below outside the repository (the session's scratch folder), so it never lands in a commit.

1. `git pull --ff-only`.
2. **The live record.** Unless this is the first publish, `read_file` `tickets/built-files.json` from the artifact and save it as `live.json`.
3. **Gate.** `atlas.py gate --live live.json` (without `--live` on a first publish; for a Jira source, `--tickets <saved search files>`, as [sources](../../../references/sources.md) says). The gate builds into the project's `out` folder. It prints one `ok:` line, or one `refuse: <why>` line and stops.
   - A refusal is final until its cause is fixed: say what it says and what to do (pull, commit, update the plugin).
   - Only when a refusal ends with "pass --diverged if the user says so" may the gate be run again with `--diverged`, and only after the user says so. Tell them what it means: the live page was built from work this checkout does not hold, and publishing replaces it.
   - `CHECKS FAILED` is a bug in the settings or the documents. Fix the cause; a failed check is never published.
   - Read every `note:` and resolve or report each.
4. **Plan.** Unless this is the first publish, `list_files` on the artifact and save the result as `files.json`. Then `atlas.py plan --live-files files.json` (without `--live-files` on a first publish). It prints one JSON object: `batches` (each file as `{"as", "path"}`), `remove`, `unchanged`, `bytes`. Nothing in `batches` and `remove` means there is nothing to publish: say so and stop.
5. **Publish.** `publish_files` each batch in order, into the same artifact, with `as` as the file's name in the artifact and `path` as the file to read. Put the `remove` list in the last call. The plan has `index.html` last on a republish and first on a first publish; keep that order.
6. **A version conflict** means another publish landed first. Nothing of theirs is merged: run the gate again (it rebuilds), plan again from a fresh `list_files`, and publish. Never send an older file to settle a conflict.
7. **Record.** `atlas.py published --version <the version id the last call returned> --data "${CLAUDE_PLUGIN_DATA}"`.
8. **Commit** the built folder (and `.claude/charter/atlas.json` after a first publish) when the project's own rule says to, with the change that caused it, and push when its rule says to. Follow its rule for branches. Fetch before every push, never force-push.

## The first publish

The artifact is created private to the user, its title the page's title. **Before writing it, say** that the page holds every ticket's text, and that sharing it is the user's to decide. After it, write the artifact's `url` and `slug` into `artifact` in `.claude/charter/atlas.json` before step 7, so the record matches the config, and put the link in the project's upkeep rule ([new](../../create/references/new.md) step 7).

## Report

The artifact's link, the version, the counts (files sent, unchanged, removed), and every `note:`.
