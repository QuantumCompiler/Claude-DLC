---
name: settings
description: Open Orchestra's settings page to see and change every setting, for all projects or this one.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *), Bash(open http://127.0.0.1:*), Bash(xdg-open http://127.0.0.1:*), mcp__Claude_Browser__preview_start
---

Arguments: `$ARGUMENTS`

**If the arguments are `--open <url>`:** Orchestra's mod has started the settings page on a local web server, and your only job is to open it. Open `<url>` in the built-in browser pane (`mcp__Claude_Browser__preview_start` with that `url`, or the browser pane's `navigate`) if this session has one; otherwise run `open "<url>"` (macOS) or `xdg-open "<url>"` (Linux). Then say in one line that the settings are open there, with the address in case it did not open, and stop. Run nothing else.

**Otherwise** the mod did not answer the command (it is not loaded, or the page could not start), so show the settings as text instead. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" settings --text` and repeat its table in a code block. Then say, in two or three lines:

- The settings page did not open, so the settings are shown as text. `/reload-plugins` or a restart of Claude Code usually brings it back; `claude --debug` says why it did not start.
- To change a setting without the page, put `"setting": value` pairs in the "All projects" file or this project's file named above. A project's file wins over the all-projects file.
- If the user named a change in their message (`$ARGUMENTS`), offer to make it with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" settings --scope user --set <key>=<value>` (or `--scope project`), and do it only on their yes.
