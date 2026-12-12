#!/bin/bash
# Produces five real command logs with their exit codes, for checking the output filter's summaries.
# Usage: make-logs.sh <out-dir>. Uses the llama.cpp bench copy; leaves it as prepare.sh would.
set -u
OUT="$1"; mkdir -p "$OUT"
HERE="$(cd "$(dirname "$0")" && pwd)"
B="$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp"
run() { local name=$1; shift; ( "$@" ) > "$OUT/$name.log" 2>&1; echo $? > "$OUT/$name.exit"; echo "$name: exit $(cat "$OUT/$name.exit"), $(wc -l < "$OUT/$name.log") lines"; }
cd "$B"
# 1. A long build that succeeds (no failures): touching a common header rebuilds much of the tree.
touch common/common.h
run 1-ninja-ok ninja -C build
# 2. ctest with real failures: the full suite, where tests needing model files or the network fail.
run 2-ctest-mixed ctest --test-dir build -j8 --timeout 60
# 3. A compile error.
printf '\nint orchestra_broken( { return 0; }\n' >> common/sampling.cpp
run 3-ninja-error ninja -C build
git checkout -- common/sampling.cpp
# 4 and 5. pytest with failures, and a pytest run whose process crashes.
T="$OUT/pytests"; mkdir -p "$T"
cat > "$T/test_mixed.py" <<'PY'
import pytest
def test_ok(): assert 1 + 1 == 2
def test_wrong_sum(): assert 1 + 1 == 3
@pytest.mark.parametrize("n", [1, 2, 3])
def test_even(n): assert n % 2 == 0
def test_raises(): {}["missing"]
PY
cat > "$T/test_crash.py" <<'PY'
import os
def test_before(): assert True
def test_crash(): os.abort()
def test_after(): assert True
PY
run 4-pytest-failures "$(command -v pytest)" -p no:cacheprovider "$T/test_mixed.py"
run 5-pytest-crash "$(command -v pytest)" -p no:cacheprovider "$T/test_crash.py"
ninja -C build > /dev/null 2>&1
