---
name: info
description: Show where to open counsel-review's app on this computer and on your phone, with the phone's code.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" info`

Repeat the output above to the user exactly as printed, with no commentary.
