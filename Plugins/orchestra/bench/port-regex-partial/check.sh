#!/bin/bash
# Acceptance check for the regex-partial port: the port's own tests pass, and the hidden translation of
# llama.cpp's tests/test-regex-partial.cpp passes against the port.
set -u
B="$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp"
HERE="$(cd "$(dirname "$0")" && pwd)"
ok=1
[ -f "$B/port/regex_partial.py" ] || { echo "FAIL: port/regex_partial.py missing"; exit 1; }
[ -f "$B/port/test_regex_partial.py" ] || { echo "FAIL: port/test_regex_partial.py missing"; ok=0; }
own=$(cd "$B" && pytest -q -p no:cacheprovider port 2>&1); orc=$?
echo "$own" | tail -1
[ $orc -eq 0 ] || { echo "FAIL: the port's own tests"; ok=0; }
out=$(cd "$HERE" && PORT_DIR="$B/port" pytest -q -p no:cacheprovider accept_test.py 2>&1); rc=$?
echo "$out" | tail -2
[ $rc -eq 0 ] || { echo "FAIL: hidden acceptance test"; ok=0; }
grep -q -E "^(import|from) " "$B/port/regex_partial.py" && grep -E "^(import|from) " "$B/port/regex_partial.py" | grep -v -E "^(import|from) (re|enum|typing|__future__|dataclasses)\b" && { echo "FAIL: non-stdlib import"; ok=0; }
[ $ok -eq 1 ] && echo "ACCEPT: pass" || { echo "ACCEPT: fail"; exit 1; }
