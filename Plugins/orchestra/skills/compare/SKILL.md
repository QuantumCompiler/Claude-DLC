---
name: compare
description: Show the Orchestra-on and Orchestra-off runs of a task side by side, with the difference in dollars and percent.
argument-hint: <task>
arguments: task
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" compare "$task"`

Repeat the comparison above to the user exactly as printed, in a code block, with no commentary.
