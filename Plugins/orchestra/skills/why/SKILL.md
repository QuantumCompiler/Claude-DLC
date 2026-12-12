---
name: why
description: Explain Gatekeeper's and Digest's most recent decisions in this session.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" why --session "${CLAUDE_SESSION_ID}"`

Repeat the output above to the user exactly as printed, in a code block, with no commentary.
