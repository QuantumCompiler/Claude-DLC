---
name: record
description: Save this session as a measured run of a task, with its acceptance-check result.
argument-hint: <task> <pass|fail>
arguments: task check
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" record --session "${CLAUDE_SESSION_ID}" "$task" "$check"`

Repeat the output above to the user exactly as printed, in a code block, with no commentary.
