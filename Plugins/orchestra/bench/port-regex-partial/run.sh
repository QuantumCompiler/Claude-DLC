#!/bin/bash
# One measured run of the regex-partial port.
#   run.sh playbook        Orchestra on:  /foundry:run port common/regex-partial.cpp port/regex_partial.py --rules ...
#   run.sh direct          Orchestra off: the main model alone, given the same rules text
#   run.sh all [repeats]   direct and playbook alternately, repeats times each (default 5), unattended
#   run.sh <mode> [repeats]  any mode below, repeated (default 1)
#   run.sh playbook-break  Orchestra on, with playbook.test_break_draft (the stepping-up path; recorded as its own task)
#   run.sh playbook-5m     like playbook, with playbook.cache_5m on (recorded as task port-regex-partial-5m)
#   run.sh cache-ab [repeats]  playbook and playbook-5m alternately, repeats times each (default 5), unattended
set -uo pipefail
MODE="$1"; REPEATS="${2:-1}"; { [ "$MODE" = all ] || [ "$MODE" = cache-ab ]; } && REPEATS="${2:-5}"
[[ "$REPEATS" =~ ^[1-9][0-9]*$ ]] || { echo "repeats must be a positive number"; exit 2; }
B="$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp"
[ -d "$B/build" ] || { echo "bench copy missing or not built: $B (see bench/README.md)"; exit 2; }
if [ "$MODE" = all ] || [ "$MODE" = cache-ab ] || [ "$REPEATS" != 1 ]; then
  MODES=("$MODE"); [ "$MODE" = all ] && MODES=(direct playbook); [ "$MODE" = cache-ab ] && MODES=(playbook playbook-5m)
  for ((i = 1; i <= REPEATS; i++)); do
    for m in "${MODES[@]}"; do
      echo "== repeat $i of $REPEATS, $m =="
      bash "$0" "$m" 1 || echo "run failed (repeat $i, $m); going on"
    done
  done
  exit 0
fi
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(dirname "$(dirname "$HERE")")"
B="$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp"
DATA="$HOME/.claude/plugins/data/orchestra-orchestra-local"
LOGS="$DATA/bench-logs"; mkdir -p "$LOGS"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
"$ROOT/bench/prepare.sh" > /dev/null 2>&1 || { echo "prepare failed"; exit 1; }
cd "$B"
cp "$HERE/rules.md" "$B/.claude/port-rules.md"   # inside the project, ignored by git (.claude/ is excluded)
TASK=port-regex-partial
case "$MODE" in
  playbook|playbook-break|playbook-5m)
    STATE=on
    PROMPT="/foundry:run port common/regex-partial.cpp port/regex_partial.py --rules .claude/port-rules.md"
    if [ "$MODE" = playbook-break ]; then echo '{"playbook.test_break_draft": true}' > .claude/orchestra.json; TASK=port-regex-partial-break; fi
    if [ "$MODE" = playbook-5m ]; then echo '{"playbook.cache_5m": true}' > .claude/orchestra.json; TASK=port-regex-partial-5m; fi
    TOOLS=(Read Grep Glob "Skill(foundry:*)" "Skill(orchestra:*)") ;;
  tiered-only)
    # The playbook's tiered agents with Digest and Gatekeeper switched off (Task 08, one part at a time).
    STATE=on; TASK=port-regex-partial-tiered-only
    echo '{"digest.enabled": false, "gatekeeper.enabled": false}' > .claude/orchestra.json
    PROMPT="/foundry:run port common/regex-partial.cpp port/regex_partial.py --rules .claude/port-rules.md"
    TOOLS=(Read Grep Glob "Skill(foundry:*)" "Skill(orchestra:*)") ;;
  digest-only|gatekeeper-only)
    # The main model alone (no playbook), with one part on (Task 08).
    STATE=on; TASK=port-regex-partial-$MODE
    if [ "$MODE" = digest-only ]; then echo '{"gatekeeper.enabled": false}' > .claude/orchestra.json
    else echo '{"digest.enabled": false}' > .claude/orchestra.json; fi
    PROMPT="Do the job described by these rules. Source: common/regex-partial.cpp. Target: port/regex_partial.py.

$(cat "$HERE/rules.md")

When you are done, run the command under '## Check' and make it pass."
    TOOLS=(Read Edit Write Grep Glob "Bash(pytest *)") ;;
  direct)
    STATE=off
    PROMPT="Do the job described by these rules. Source: common/regex-partial.cpp. Target: port/regex_partial.py.

$(cat "$HERE/rules.md")

When you are done, run the command under '## Check' and make it pass."
    TOOLS=(Read Edit Write Grep Glob "Bash(pytest *)") ;;
  *) echo "usage: run.sh playbook|playbook-5m|cache-ab|direct|playbook-break|tiered-only|digest-only|gatekeeper-only"; exit 2 ;;
esac
echo "running $TASK ($MODE, Orchestra $STATE) ..."
ORCHESTRA=$STATE claude -p "$PROMPT" --model claude-opus-5-5 --output-format json --permission-mode acceptEdits \
  --allowedTools "${TOOLS[@]}" < /dev/null > "$LOGS/$STAMP-$TASK-$MODE.session.json" 2> "$LOGS/$STAMP-$TASK-$MODE.stderr"
rm -f .claude/orchestra.json
SID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["session_id"])' "$LOGS/$STAMP-$TASK-$MODE.session.json") || { echo "no session"; exit 1; }
echo "session $SID"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print("result:", d["result"][:600])' "$LOGS/$STAMP-$TASK-$MODE.session.json"
if "$HERE/check.sh"; then CHECK=pass; else CHECK=fail; fi
mkdir -p "$LOGS/$STAMP-$TASK-$MODE-port" && cp -R "$B/port/." "$LOGS/$STAMP-$TASK-$MODE-port/" 2>/dev/null
ORCHESTRA=$STATE python3 "$ROOT/scripts/orchestra.py" --data "$DATA" --project "$B" record --session "$SID" "$TASK" "$CHECK"
