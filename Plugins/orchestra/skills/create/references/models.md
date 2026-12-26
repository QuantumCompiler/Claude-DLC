# Newer models

Nothing changes without the person's yes. You never decide for them.

1. Run `python3 "<root>/scripts/orchestra.py" --data "<data>" models status` and show the output as printed.
2. With no newer model and nothing they asked to undo, stop there.
3. Ask with the question tool, for each family with a proposal: approve it, not now (dismiss), or leave it for later. Do not offer to approve a model the output says needs a newer Claude Code.
4. Run only what they said yes to, one family at a time, with the command the output prints for it (`models approve <family> <model id>`, `models dismiss <family> <model id>`, or `models undo <family>`).
5. A gate stops `approve` and `undo`: pass its question on to them as it says, with the gate call id, and run the command again only after their yes. If they say no, do not run it.

A refusal is one line: show it and stop.
