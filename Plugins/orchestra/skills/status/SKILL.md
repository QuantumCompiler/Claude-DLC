---
name: status
description: Show Orchestra's version, whether it is on or off, and where its data folder is.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *)
---

Orchestra status, as reported by the plugin's own script:

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" status`

Repeat the status above to the user exactly as printed, in a code block, with no commentary.
