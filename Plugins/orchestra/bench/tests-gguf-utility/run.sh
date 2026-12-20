#!/bin/bash
# The second rules file, end to end: /foundry:run port used to write tests for gguf-py/gguf/utility.py.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(dirname "$(dirname "$HERE")")"
B="$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp"
DATA="$HOME/.claude/plugins/data/orchestra-orchestra-local"; LOGS="$DATA/bench-logs"; STAMP=$(date -u +%Y%m%dT%H%M%SZ)
"$ROOT/bench/prepare.sh" > /dev/null 2>&1 || { echo "prepare failed"; exit 1; }
cd "$B" && cp "$HERE/rules.md" .claude/tests-rules.md
ORCHESTRA=on claude -p "/foundry:run port gguf-py/gguf/utility.py tests-written/test_utility.py --rules .claude/tests-rules.md" \
  --model claude-opus-5-5 --output-format json --permission-mode acceptEdits --allowedTools Read Grep Glob \
  < /dev/null > "$LOGS/$STAMP-tests-gguf-utility.session.json" 2> "$LOGS/$STAMP-tests-gguf-utility.stderr"
SID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["session_id"])' "$LOGS/$STAMP-tests-gguf-utility.session.json")
echo "session $SID"
python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["result"][:500])' "$LOGS/$STAMP-tests-gguf-utility.session.json"
CHECK=fail
if [ -f tests-written/test_utility.py ] && git diff --quiet -- gguf-py/gguf/utility.py && PYTHONPATH=gguf-py pytest -q -p no:cacheprovider tests-written/test_utility.py 2>&1 | tail -1 | grep -q passed; then CHECK=pass; fi
echo "CHECK: $CHECK (tests exist, pass, source unchanged)"
mkdir -p "$LOGS/$STAMP-tests-gguf-utility" && cp tests-written/* "$LOGS/$STAMP-tests-gguf-utility/" 2>/dev/null
ORCHESTRA=on python3 "$ROOT/scripts/orchestra.py" --data "$DATA" --project "$B" record --session "$SID" tests-gguf-utility "$CHECK"
