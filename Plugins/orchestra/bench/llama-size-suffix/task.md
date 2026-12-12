# llama-size-suffix (medium)

Written 2026-12-10, before any run.

**Task.** Size suffixes (K/k = 1024, M/m = 1048576) for `-c/--ctx-size`, `-b/--batch-size`, `-ub/--ubatch-size` and their environment variables, with invalid forms rejected, help text updated and tests added. Exact prompt: `prompt.txt`.

**Why this task.** It is a real feature of the kind a contributor does, it needs reading `common/arg.cpp` (4,160 lines) and the test file, and it touches several files. It can be checked without a model file or network.

**Run settings.** Model `claude-opus-5-5`, headless (`claude -p`), from the benchmark copy prepared by `prepare.sh`. Allowed without asking: file reads and edits, and Bash for `ninja`, `cmake`, `ctest`, `./build/bin/*`, `git diff`, `git status`, `grep`, `ls`.

**Acceptance check** (`check.sh`, all must hold):

1. The whole project builds: `ninja -C build` exits 0.
2. A hidden test, `test-size-suffix.cpp`, added only at check time, passes. It asserts:
   - `-c 8K` = 8192, `-c 32k` = 32768, `-c 1M` = 1048576, `-c 4096` = 4096, `-c 0` = 0
   - `-b 2K` = 2048, `-ub 1k` = 1024
   - rejected: `-c 8X`, `-c 1.5K`, `-c K`, `-c 8KB`, `-c ""`
   - environment: `LLAMA_ARG_CTX_SIZE=16K` gives 16384; `LLAMA_ARG_BATCH=bogus` is rejected
3. The agent's own `tests/test-arg-parser.cpp` passes, up to its download section (this copy is built without network support, so the download tests are excluded from the check; the pristine file behaves the same).
4. `llama-cli --help` mentions a suffix on the `--ctx-size` line.
5. `tests/test-arg-parser.cpp` was changed (tests were added).
