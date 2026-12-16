# Adopt an existing atlas

For a project that copied a builder into its scripts folder and keeps an `atlas.json` beside it. The page, its artifact and its tickets stay as they are; only who builds them changes.

1. Find the old builder folder and its `atlas.json`, and the artifact's link and slug (in that file's `artifact`, or in `CLAUDE.md`).
2. Write `.claude/charter/atlas.json` from the old one: its settings move over unchanged ([settings](../../../references/settings.md) lists them), `artifact.url` and `artifact.slug` kept so the next publish goes into the same artifact. Add `schema` 1 and `requires` (the installed plugin's version, from `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`). Paths are from the repository's root: correct any that were relative to the builder.
3. `atlas.py build`, then `atlas.py serve --background --data "${CLAUDE_PLUGIN_DATA}"`, and look at it as [new](new.md) step 5 says. A page that differs from the live one in a way a reader would see is a finding to report, not to hide.
4. Show the user the old builder folder and what depends on it (the upkeep rule in `CLAUDE.md`, scripts, CI steps). **Remove it only after they say so**, then change the upkeep rule to the one in [new](new.md) step 7.
5. The next publish is [run](../../run/references/publish.md). The old build has no plugin version or commit in its `built-files.json`; the gate says so and goes on.
6. **The Library.** Once the adopted atlas is built by the plugin (the build in step 3 leaves the summary `atlas.py entry` needs) and has an `artifact.url`, write its row as publish's "The Library row" says, so it is listed without waiting for the next publish. If the user has no Library yet, that step makes one. A Library that cannot be written does not stop the adoption: say so.
