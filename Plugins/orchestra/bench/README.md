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
