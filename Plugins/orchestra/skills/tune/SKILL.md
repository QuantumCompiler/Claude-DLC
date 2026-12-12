---
name: tune
description: Propose changes to Orchestra's thresholds from what the ledger measured; --apply writes them, --undo puts the previous file back.
argument-hint: "[--apply | --undo]"
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" tune $ARGUMENTS`

Repeat the output above to the user exactly as printed, in a code block, with no commentary.
