# Build and preview

Builds without publishing.

1. `atlas.py build --data "${CLAUDE_PLUGIN_DATA}"` (for a Jira source, add `--tickets <saved search files>`, as [sources](../../../references/sources.md) says). It ends with `checks passed` or `CHECKS FAILED`; read every `note:` line.
2. `atlas.py serve --background --data "${CLAUDE_PLUGIN_DATA}"` prints the local address and returns; a server already running for the folder is reused.
3. Open it. To check the look, use every size [design](../../../references/design.md) lists. The counts in the report must equal the source's.

The built folder is a copy: nothing in it is edited by hand.
