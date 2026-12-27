# Review a spec

Orchestra runs the review: the job pack `compass:challenge` (one strong-model reviewer that reads the spec and the project's files and writes only its findings) and, for the fix round, the routine `compass:spec-fix`. It works on any spec, one Compass did not write. It is a paid, headless run.

1. **Find the spec**: the file the user names; ask which when they do not (the specs folder is `compass.py paths`' `specs`). Orchestra off or not installed: say so and stop.
2. **Review**: `compass.py review-start --spec <spec> --session ${CLAUDE_SESSION_ID}` prints `{"run_id"}`. The run is capped at $2 (it can end slightly over); add `--max-usd <dollars>` when the user asks for more. Then `compass.py review-wait --run <run_id> --wait 120`, again until `status` is not `running`. Save the last answer to a file in the session's scratch folder.
3. **A review that did not finish is not a pass.** `status` other than `pass`, no `result.findings` list, or an error: say so plainly and stop; do not call the spec sound. Never retry silently.
4. **Say the result**, by level, each finding with its kind (`no-source`, `untestable`, `no-measure`, `scope`, `open-question`), title, quote, and the fix. Say what the run cost (`cost_usd`). With no findings, say the reviewer found none.
5. **The fix round**, only on the user's yes, and only when there are `critical` or `medium` findings. Up to Orchestra's `playbook.max_fix_rounds` rounds (`orchestra.py settings`; ask `/orchestra:info` when unsure), each:
   1. `compass.py fix-job --result <saved answer> --out <job file>` writes the job and prints how many findings need a fix and how many a decision.
   2. `compass.py fix-start --spec <spec>`.
   3. Call the skill `orchestra:run` with `--pack compass:write --routine compass:spec-fix --job <job file> --files <spec>` and follow it (capped at $2 by the pack, and it can end slightly over; add `--max-usd <dollars>` only when the user asks for another cap). Its check, `compass.py fix-check`, fails the round if any file but the spec changed.
   4. Review again (steps 2 and 3). Stop when no `critical` or `medium` finding is left that does not need a decision, or the rounds are used.
6. **Findings that need a decision** are in the spec's Open questions after the round. Show them to the user and ask; do not answer them for the user. Nothing is built from the spec, and no ticket is written, without the user's yes.
