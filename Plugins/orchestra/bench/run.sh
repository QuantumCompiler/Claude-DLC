#!/bin/bash
# One measured run: prepare the benchmark copy, run the task headless, check it, record it.
# Usage: bench/run.sh <task> <on|off>
set -euo pipefail
TASK="$1"; STATE="$2"
[[ "$STATE" == on || "$STATE" == off ]] || { echo "state must be on or off"; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
BENCH="${ORCHESTRA_BENCH:-$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp}"
DATA="${ORCHESTRA_DATA:-$HOME/.claude/plugins/data/orchestra-orchestra-local}"
LOGS="$DATA/bench-logs"; mkdir -p "$LOGS"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)

"$HERE/prepare.sh"
cd "$BENCH"
echo "running $TASK with Orchestra $STATE ..."
EXTRA=(); [ -f "$HERE/$TASK/tools.txt" ] && while IFS= read -r t; do EXTRA+=("$t"); done < "$HERE/$TASK/tools.txt"
ORCHESTRA=$STATE claude -p "$(cat "$HERE/$TASK/prompt.txt")" \
  --model claude-opus-5-5 --output-format json --permission-mode acceptEdits \
  --allowedTools "Read" "Edit" "Write" "Grep" "Glob" \
    "Bash(ninja *)" "Bash(cmake *)" "Bash(ctest *)" "Bash(./build/bin/*)" "Bash(build/bin/*)" \
    "Bash(git diff *)" "Bash(git status *)" "Bash(grep *)" "Bash(ls *)" ${EXTRA[@]+"${EXTRA[@]}"} \
  < /dev/null > "$LOGS/$STAMP-$TASK-$STATE.session.json"
SID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["session_id"])' "$LOGS/$STAMP-$TASK-$STATE.session.json")
echo "session $SID"

if "$HERE/$TASK/check.sh" > "$LOGS/$STAMP-$TASK-$STATE.check.log" 2>&1; then CHECK=pass; else CHECK=fail; fi
git diff > "$LOGS/$STAMP-$TASK-$STATE.diff"
tail -3 "$LOGS/$STAMP-$TASK-$STATE.check.log"

ORCHESTRA=$STATE python3 "$ROOT/scripts/orchestra.py" --data "$DATA" --project "$BENCH" \
  record --session "$SID" "$TASK" "$CHECK"
