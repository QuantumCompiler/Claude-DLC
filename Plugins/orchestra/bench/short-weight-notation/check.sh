#!/bin/bash
# Acceptance check for bench task short-weight-notation. Exit 0 = pass. See task.md.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BENCH="${ORCHESTRA_BENCH:-$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp}"
cd "$BENCH"
fail=0
T=$(mktemp -d)
cp "$HERE/test_hidden.py" "$T/"
if PYTHONPATH=gguf-py /opt/homebrew/bin/pytest -q -p no:cacheprovider "$T/test_hidden.py"; then echo "PASS hidden test"; else echo "FAIL hidden test"; fail=1; fi
rm -rf "$T"
changed=$(git diff --name-only -- . ':!CLAUDE.md' ':!AGENTS.md')
if [ "$changed" = "gguf-py/gguf/utility.py" ]; then echo "PASS only utility.py changed"; else echo "FAIL changed files: $changed"; fail=1; fi
exit $fail
