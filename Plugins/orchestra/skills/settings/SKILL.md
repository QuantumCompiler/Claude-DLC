---
name: settings
description: Open Orchestra's settings pane to see and change every setting, for all projects or this one.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *)
---

Orchestra's settings pane opens from its mod. You are reading this because the mod did not answer the command (it is not loaded, or it failed to start), so show the settings as text instead:

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" settings --text`

Repeat the table above in a code block. Then say, in two or three lines:

- The pane did not open, so the settings are shown as text. A restart of Claude Code usually brings the pane back; `claude --debug` says why it did not load.
- To change a setting without the pane, put `"setting": value` pairs in the "All projects" file or this project's file named above. A project's file wins over the all-projects file.
- If the user named a change in their message (`$ARGUMENTS`), offer to make it with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" settings --scope user --set <key>=<value>` (or `--scope project`), and do it only on their yes.
