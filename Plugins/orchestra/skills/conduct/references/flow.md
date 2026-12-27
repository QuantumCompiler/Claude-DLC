# Run a flow routine

`flow <routine> [key=value ...]`: the routine's name, then a value for each `{name}` its steps use. Ask with the question tool (`AskUserQuestion`) for a routine or value that is missing; `/orchestra:routines` lists the routines, and a flow is the one of kind `flow`.

**Start it.** Run with Bash, one `--input` for each `key=value`:

`python3 "<root>/scripts/orchestra.py" --data "<data>" flow-start --session "<session>" <routine> --input k=v`

It checks the flow before anything runs (a routine that is missing, a circle of flows, flows nested too deep), starts a background process and prints the run id, the steps, the budget and the `flow-wait` command to run next. If it says it could not start, tell the user why in one line and stop.

**Wait for it.** Run the `flow-wait` command it printed with Bash, with timeout 600000. If it says the flow is still running, run the same command again; do nothing else in between.

**A question.** When the flow stops to ask, `flow-wait` prints the question and the exact `flow-resume` command. Ask the user the question with `AskUserQuestion` (a session whose brief says never to ask the user directly sends the question to its conductor instead, and waits for the answer). Run the `flow-resume` command with the answer in `--answer`, then run the new `flow-wait` command it prints. An answer of `no` ends the flow. When a question lists HTML files to open, open them in the browser pane before asking; when the person asks for a change before answering, make it as the question says, show it and ask again; resume only with their choice.

**The end.** When `flow-wait` prints the report, pass it on exactly as printed, in a code block, with no commentary. A flow that failed or stopped can be taken up again with `flow-resume --run <id>` (a step limit or a budget that stopped it stays stopped until the setting or the routine's `budget_usd` allows more). `flow-stop --run <id>` stops a running flow.

A step with `for_each` repeats over the files of an earlier step in natural order (runs of digits compare as numbers), so `9.md` comes before `10.md`.

Do not commit, push or publish what a flow changed: that is the caller's decision.
