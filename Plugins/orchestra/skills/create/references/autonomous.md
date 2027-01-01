# Autonomous Mode

It is per project. Four stops can each be ticked (the agent waits for the user) or not: `spending`, `irreversible`, `outward`, `merging`. The saved gate settings are never changed by it.

Every command is `python3 "<root>/scripts/orchestra.py" --data "<data>" --project "<the project's folder>" autonomous <command>`.

| The user asks to | Command |
| --- | --- |
| See how it stands | `status` |
| See what turning it on would do | `plan` (`--stops` and `--limit` as for `on`) |
| Turn it on | `on`, with `--stops spending,merging` (or `none`) and `--limit 50` only when the user chose them |
| Turn it off | `off` |
| Tick or untick a stop | `tick <stop>`, `untick <stop>` |
| Change the release limit | `limit <dollars>` |

Run only what the user asked for.

While the mode is on, run a push, a pull request, a merge, a branch delete and a worktree removal each as a call of its own, with literal full paths and names. Fetch before deleting a merged branch. In your scratch folder, write new files rather than overwrite.

Some changes need the user's yes. The command then changes nothing and prints what would run without asking, what would still ask, and a `gate call <id>`. Show the user those words in full, ask with the question tool with `gate call <id>` in the question and the options it names, and after a yes run the same command again. Say what it printed. A no, or no answer, leaves things as they are.

Turning it on, unticking a stop and raising the limit then also ask on the Mac for Touch ID or the Mac password: say so before you run the command, and run it with a time limit of at least 90 seconds. If it says it was not confirmed, nothing changed: say so, and run it again only when the user asks.
