# Tune thresholds

Proposes changes to Orchestra's thresholds from what the ledger measured. `--apply` writes them; `--undo` puts the previous file back.

- **Propose** (no flag): run `python3 "<root>/scripts/orchestra.py" --data "<data>" tune` with Bash and repeat the output exactly, in a code block, with no commentary.
- **Apply** (`--apply`): this writes settings, so confirm first. Run the propose command above, show its proposals in a code block, then ask with the question tool (`AskUserQuestion`) whether to apply them, with **Apply these changes** first and **Not now** second. Only on a yes run `python3 "<root>/scripts/orchestra.py" --data "<data>" tune --apply` and repeat its output exactly, in a code block. If a session's brief says never to ask the user directly, send the question to its conductor; never apply without an answer.
- **Undo** (`--undo`): run `python3 "<root>/scripts/orchestra.py" --data "<data>" tune --undo` and repeat the output exactly, in a code block, with no commentary.
