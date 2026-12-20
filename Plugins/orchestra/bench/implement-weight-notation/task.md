# implement-weight-notation (cache TTL bench)

Written 2026-12-20, before any run.

**Task.** The `short-weight-notation` change, made through `/foundry:run implement --rules` (`rules.md`) instead of a plain prompt, so that its inventory, draft and review stages are headless `claude -p` sessions. That is the only way to measure `playbook.cache_5m`: the port task's stages are Agent calls in the calling session.

**Acceptance check.** `short-weight-notation/check.sh` (same hidden test, same one-file rule).

**Arms.** `off` (1-hour cache, today's default) and `5m` (`playbook.cache_5m` on, in the bench project's own `.claude/orchestra.json`; `BENCH_MAX_USD` adds `playbook.max_usd`). `run.sh ab [repeats]` alternates them.
