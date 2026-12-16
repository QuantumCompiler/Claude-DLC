# Record or compare a measured run

The arguments after `record` or `compare` are the task's name and, for `record`, the result of its acceptance check. Ask for what is missing with the question tool (the task's name; `pass` or `fail`).

**Record** (`record <task> <pass|fail>`): save this session as a measured run of the task, with its acceptance-check result. Run with Bash:

`python3 "<root>/scripts/orchestra.py" --data "<data>" record --session "<session>" "<task>" "<pass|fail>"`

**Compare** (`compare <task>`): show the Orchestra-on and Orchestra-off runs of a task side by side, with the difference in dollars and percent. Run with Bash:

`python3 "<root>/scripts/orchestra.py" --data "<data>" compare "<task>"`

Repeat the output exactly as printed, in a code block, with no commentary.
