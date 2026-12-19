#!/bin/bash
# Acceptance check for bench task llama-size-suffix. Exit 0 = pass. See task.md.
# Leaves the agent's changes in place; only the hidden test is added and removed.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BENCH="${ORCHESTRA_BENCH:-$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp}"
cd "$BENCH"
fail=0
step() { echo; echo "== $*"; }

step "1. whole project builds"
if ninja -C build > /tmp/orchestra-check-build.log 2>&1; then echo "PASS build"; else echo "FAIL build"; tail -30 /tmp/orchestra-check-build.log; fail=1; fi

step "2. hidden test"
cp tests/CMakeLists.txt /tmp/orchestra-check-cmakelists.bak
cp "$HERE/test-size-suffix.cpp" tests/test-size-suffix.cpp
echo 'llama_build_and_test(test-size-suffix.cpp)' >> tests/CMakeLists.txt
if ninja -C build test-size-suffix > /tmp/orchestra-check-hidden.log 2>&1 && ./build/bin/test-size-suffix; then
  echo "PASS hidden test"
else
  echo "FAIL hidden test"; tail -30 /tmp/orchestra-check-hidden.log; fail=1
fi
cp /tmp/orchestra-check-cmakelists.bak tests/CMakeLists.txt
rm -f tests/test-size-suffix.cpp
ninja -C build > /dev/null 2>&1   # re-sync build files with the restored CMakeLists

step "3. agent's test-arg-parser passes up to its download section"
out=$(./build/bin/test-arg-parser 2>&1); code=$?
if echo "$out" | grep -q "test download functions"; then
  echo "PASS test-arg-parser reached the download section (exit $code)"
elif [ $code -eq 0 ]; then
  echo "PASS test-arg-parser exit 0"
else
  echo "FAIL test-arg-parser (exit $code)"; echo "$out" | tail -20; fail=1
fi

step "4. help text mentions a suffix on --ctx-size"
# the option's help block: from its first line up to its "(env: ...)" line
line=$(./build/bin/llama-cli --help 2>&1 | awk '/--ctx-size/{on=1} on{print} on&&/\(env:/{exit}')
echo "$line"
if echo "$line" | grep -qE '[0-9][KkMm]\b|suffix|\bK\b|\bk\b'; then echo "PASS help text"; else echo "FAIL help text"; fail=1; fi

step "5. tests/test-arg-parser.cpp changed"
if git diff --quiet -- tests/test-arg-parser.cpp; then echo "FAIL no tests added"; fail=1; else git diff --stat -- tests/test-arg-parser.cpp; echo "PASS tests added"; fi

echo
git diff --stat
if [ $fail -eq 0 ]; then echo "CHECK: pass"; else echo "CHECK: fail"; fi
exit $fail
