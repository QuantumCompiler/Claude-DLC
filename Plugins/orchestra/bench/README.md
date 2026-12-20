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

Cache modes: `port-regex-partial/run.sh playbook-5m` is `playbook` with `playbook.cache_5m` on (recorded as task
`port-regex-partial-5m`); `cache-ab [repeats]` alternates `playbook` and `playbook-5m` (default 5 each).
