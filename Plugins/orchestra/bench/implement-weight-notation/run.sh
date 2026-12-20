#!/bin/bash
# One measured run of a small change through /foundry:implement, whose stages are headless `claude -p` sessions, so
# playbook.cache_5m applies (the port task's stages are not headless).
#   run.sh off [repeats]    1-hour cache, as today (recorded as task implement-weight-notation)
#   run.sh 5m  [repeats]    playbook.cache_5m on (recorded as task implement-weight-notation-5m)
#   run.sh ab  [repeats]    off and 5m alternately, repeats times each (default 5), unattended
# BENCH_MAX_USD (a whole number) caps one run's stage spend through playbook.max_usd, the same in both arms.
set -uo pipefail
MODE="$1"; REPEATS="${2:-1}"; [ "$MODE" = ab ] && REPEATS="${2:-5}"
[[ "$REPEATS" =~ ^[1-9][0-9]*$ ]] || { echo "repeats must be a positive number"; exit 2; }
B="$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp"
[ -d "$B/build" ] || { echo "bench copy missing or not built: $B (see bench/README.md)"; exit 2; }
if [ "$MODE" = ab ] || [ "$REPEATS" != 1 ]; then
  MODES=("$MODE"); [ "$MODE" = ab ] && MODES=(off 5m)
  for ((i = 1; i <= REPEATS; i++)); do
    for m in "${MODES[@]}"; do
      echo "== repeat $i of $REPEATS, $m =="
      bash "$0" "$m" 1 || echo "run failed (repeat $i, $m); going on"
    done
  done
  exit 0
fi
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(dirname "$(dirname "$HERE")")"
DATA="$HOME/.claude/plugins/data/orchestra-orchestra-local"
LOGS="$DATA/bench-logs"; mkdir -p "$LOGS"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
case "$MODE" in off) TASK=implement-weight-notation; CACHE=false ;; 5m) TASK=implement-weight-notation-5m; CACHE=true ;;
  *) echo "usage: run.sh off|5m|ab [repeats]"; exit 2 ;; esac
"$ROOT/bench/prepare.sh" > /dev/null 2>&1 || { echo "prepare failed"; exit 1; }
cd "$B"
cp "$HERE/rules.md" "$B/.claude/impl-rules.md"   # inside the project, ignored by git (.claude/ is excluded)
python3 - "$CACHE" "${BENCH_MAX_USD:-}" <<'PY'
import json, sys
d = {"playbook.cache_5m": sys.argv[1] == "true"}
if sys.argv[2]:
    d["playbook.max_usd"] = int(sys.argv[2])
json.dump(d, open(".claude/orchestra.json", "w"))
PY
echo "running $TASK (cache_5m=$CACHE) ..."
ORCHESTRA=on claude -p "/foundry:run implement --rules .claude/impl-rules.md" --model claude-opus-5-5 --output-format json \
  --permission-mode acceptEdits \
  --allowedTools Read Grep Glob "Skill(foundry:*)" "Skill(orchestra:*)" "Bash(python3 *orchestra.py*)" \
  < /dev/null > "$LOGS/$STAMP-$TASK.session.json" 2> "$LOGS/$STAMP-$TASK.stderr"
rm -f .claude/orchestra.json
SID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["session_id"])' "$LOGS/$STAMP-$TASK.session.json") || { echo "no session"; exit 1; }
echo "session $SID"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print("result:", d["result"][:600])' "$LOGS/$STAMP-$TASK.session.json"
if "$HERE/check.sh" > "$LOGS/$STAMP-$TASK.check.log" 2>&1; then CHECK=pass; else CHECK=fail; fi
tail -3 "$LOGS/$STAMP-$TASK.check.log"
git diff > "$LOGS/$STAMP-$TASK.diff"
ORCHESTRA=on python3 "$ROOT/scripts/orchestra.py" --data "$DATA" --project "$B" record --session "$SID" "$TASK" "$CHECK"
