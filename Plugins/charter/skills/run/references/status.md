# Status

`atlas.py status --data "${CLAUDE_PLUGIN_DATA}"` prints one line:

- `never published`: nothing was recorded on this computer.
- `current`: the config, the documents, the queue folder and the git tags are as they were at the last publish.
- `stale: <what changed>`: publish with [publish](publish.md).

For a GitHub or Jira source the tracker is not fetched, and the line says so: it can be stale with no change here.

The record is kept per computer. A publish from another machine does not show in it.
