# Benchmark tasks

Real, repeatable tasks for measuring Orchestra on and off. Each task folder holds:

- `task.md`: what the task is and its acceptance check, written before any run
- `prompt.txt`: the exact prompt given to Claude Code
- `check.sh`: the acceptance check; exit 0 = pass
- any hidden test files the check adds after the run

The codebase is a private copy of llama.cpp pinned to commit `b39a7bf1b038e8d1c3d58a313228dfc4f3993f5c`, at
`~/Data/Development/Projects/Orchestra-bench/llama.cpp`, built once with
`cmake -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=ON`.

`prepare.sh` puts the copy back to the pinned commit before each run. `run.sh <task> <on|off>` runs one measured session and records it.

Repeats: `run.sh <task> <on|off|both> [repeats]` and `port-regex-partial/run.sh <mode|all> [repeats]` take a repeat count (default 5
for `both` and `all`, else 1) and run the arms alternately, one after another, without anyone present; a failed run is
reported and the next one goes on. `report.py` shows each arm's mean, min-max and number of runs, and marks a difference
"within spread" when the two arms' ranges overlap. A full bench is 5 runs per arm, so it costs real API money: show the
estimate first and run it only on a yes.

Cache TTL: `implement-weight-notation/run.sh <off|5m|ab> [repeats]` runs one small change through `/foundry:run implement`,
whose stages are headless `claude -p` sessions, with `playbook.cache_5m` off (task `implement-weight-notation`) or on
(`implement-weight-notation-5m`); `ab` alternates them (default 5 each). `BENCH_MAX_USD` (a whole number) caps one run.
The port task cannot show it: its stages are Agent calls in the main session, which this setting does not reach.

`drafter/` is the bench of ticket 112: a Haiku Drafter with a Sonnet Lead against a Sonnet Drafter alone, on four tasks.
A bench Lead session runs it with `drafter/bench.py`, which never calls a model and judges each run by the task's `check.sh`.
`drafter/RULE.md` holds the rule, written before any run, and the $30 limit; `drafter/tasks.json` the tasks and caps.