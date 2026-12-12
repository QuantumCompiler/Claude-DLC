# short-weight-notation (short)

Written 2026-12-10, before any run.

**Task.** A change to one function in one file: `model_weight_count_rounded_notation` in `gguf-py/gguf/utility.py` (340 lines). Exact prompt: `prompt.txt`.

**Why this task.** It is the short task where Orchestra is expected *not* to help. The whole job is one small file that the model reads once. The file is over Digest's 200-line threshold, so Digest is offered and may cost more than it saves. The read gate (50 KB) and the output filter (200 lines) should not act.

**Run settings.** As the medium task (`bench/run.sh`), plus Bash for `python3` and `pytest` (`tools.txt`).

**Acceptance check** (`check.sh`, all must hold):
1. A hidden test (`test_hidden.py`, run with `PYTHONPATH=gguf-py`) passes:
   - exact powers count as the larger unit: 1,000 → `1.0K`, 1,000,000 → `1.0M`, 10^9 → `1.0B`, 10^12 → `1.0T`
   - under 1,000: the plain count, with no suffix: 512 → `512`, 999 → `999`, 0 → `0`
   - unchanged: 7,241,732,096 → `7.2B`, 135,000,000 → `135M`, 1,500 → `1.5K`, 2.5×10^12 → `2.5T`; `min_digits=3`: 7,241,732,096 → `7.24B`
   - `size_label(0, 6_000_000_000, 1_000_000_000, 8)` → `8x7.0B`
2. Only `gguf-py/gguf/utility.py` changed among tracked files (new test files are allowed).
