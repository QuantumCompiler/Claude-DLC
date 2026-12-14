---
name: info
description: Show the Orchestra app's address for this computer and for your phone.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" info`

Repeat the output above to the user exactly as printed, with no commentary.
