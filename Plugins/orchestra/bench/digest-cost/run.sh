#!/bin/bash
# Digest against a direct read, on a large (4,160-line), a small (204) and a tiny (42) file, twice each.
# SIZES="tiny large small" picks which (default: large small).
# Direct = Orchestra off, the main model reads the whole file. Digest = Orchestra on, cache cleared first.
# Each session is recorded as a run of task digest-cost-<size>; check = the answer names the expected fact.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(dirname "$(dirname "$HERE")")"
BENCH="$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp"
DATA="$HOME/.claude/plugins/data/orchestra-orchestra-local"
cd "$BENCH"
mkdir -p .claude
echo '{"digest.min_file_lines": 0}' > .claude/orchestra.json   # let Digest run on the small file too, for this measurement
run() { # size file question expect mode
  local size=$1 file=$2 q=$3 expect=$4 mode=$5 state prompt
  if [ "$mode" = direct ]; then
    state=off; prompt="Read the whole file $file with the Read tool (no line range), then answer in one sentence: $q"
  else
    state=on; rm -rf "$DATA/digest-cache"
    prompt="Use the orchestra:orchestra-digest agent (Agent tool) with exactly this two-line prompt:
FILE: $file
QUESTION: $q
Then answer in one sentence. Do not read the file yourself."
  fi
  out=$(ORCHESTRA=$state claude -p "$prompt" --model claude-opus-5-5 --output-format json < /dev/null 2>/dev/null)
  sid=$(echo "$out" | python3 -c 'import json,sys; print(json.load(sys.stdin)["session_id"])')
  if echo "$out" | python3 -c 'import json,sys; sys.exit(0 if sys.argv[1].lower() in json.load(sys.stdin)["result"].lower() else 1)' "$expect"; then check=pass; else check=fail; fi
  ORCHESTRA=$state python3 "$ROOT/scripts/orchestra.py" --data "$DATA" --project "$BENCH" record --session "$sid" "digest-cost-$size" "$check" | head -1
}
SIZES="${SIZES:-large small}"
for rep in 1 2; do
  case " $SIZES " in *" tiny "*)
  run tiny common/reasoning-budget.h "According to the state machine comment, which state follows COUNTING when the budget is exhausted?" "WAITING_UTF8" direct
  run tiny common/reasoning-budget.h "According to the state machine comment, which state follows COUNTING when the budget is exhausted?" "WAITING_UTF8" digest
  ;; esac
  case " $SIZES " in *" large "*)
  run large common/arg.cpp "What numbers does the -ngl/--gpu-layers option store for the values 'auto' and 'all'?" "-2" direct
  run large common/arg.cpp "What numbers does the -ngl/--gpu-layers option store for the values 'auto' and 'all'?" "-2" digest
  ;; esac
  case " $SIZES " in *" small "*)
  run small common/regex-partial.cpp "What exception type and message does common_regex::search throw when pos is larger than the input size?" "out of bounds" direct
  run small common/regex-partial.cpp "What exception type and message does common_regex::search throw when pos is larger than the input size?" "out of bounds" digest
  ;; esac
done
rm -f .claude/orchestra.json
