---
name: cost
description: Show this session's cost so far in dollars, by model, agent and token kind.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" cost --session "${CLAUDE_SESSION_ID}"`

Repeat the cost report above to the user exactly as printed, in a code block, with no commentary.
