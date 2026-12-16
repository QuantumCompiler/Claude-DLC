# Add or change a ticket or a release

Only for a project whose source is ticket files. With a GitHub or Jira source the tracker owns the tickets and `atlas.py queue` says so; change them there, then [publish](../../run/references/publish.md).

The steps for tickets and releases are the hidden [backlog](../../backlog/SKILL.md) skill's. Follow it: it writes the ticket (`queue new`) or edits the file, checks it, and ends with the upkeep rule.

A new release is a `## <title>` section in `releases.md`, a `state:` line (`open`, or `shipped` under the `closed` rule), optional `pr:` and `pr-status:` lines, then its story. Ask the user for the title and the story; do not invent them.
