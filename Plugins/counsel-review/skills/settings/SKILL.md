---
name: settings
description: Open counsel-review's settings pane to see and change its defaults, models, GitLab hosts and which review skills run.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *)
---

counsel-review's settings pane opens from its mod. You are reading this because the mod did not answer the command (it is not loaded, or it failed to start), so show the settings as text instead:

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" settings --all`

From the JSON above, show two short tables: the settings (setting, value, and "set" or "default"), and the review skills (name, on or off). Then say, in two or three lines:

- The pane did not open, so the settings are shown as text. A restart of Claude Code usually brings the pane back; `claude --debug` says why it did not load.
- To change a setting without the pane, edit the `file` named above (TOML, `key = "value"`; lists as `["a", "b"]`; `skills_off` turns review skills off).
- If the user named a change in their message (`$ARGUMENTS`), offer to make it with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" settings --set <key>=<value>` (lists comma-separated), and do it only on their yes.
