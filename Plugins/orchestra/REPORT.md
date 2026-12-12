# Orchestra: measured result

Measured 2026-12-10/11 on a pinned copy of llama.cpp (`b39a7bf1`), main model Claude Opus 5.5, prices from `config/rates.json` (Anthropic's pricing page, read 2026-12-10). Every figure below comes from a run record in the data folder (`~/.claude/plugins/data/orchestra-orchestra-local/runs/<task>/`), and the tables are printed by:

```bash
python3 bench/report.py
```

The runs were made with `bench/run.sh <task> on|off` (medium, short) and `bench/port-regex-partial/run.sh playbook|direct|tiered-only|digest-only|gatekeeper-only` (long). Each task's acceptance check was written before any run (`bench/<task>/task.md`, `rules.md`).

## Verdict

**On the long task, Orchestra cost 21% less with output that passed the same check. On the medium and short tasks it made no measurable difference. All of the saving came from one part, the tiered agents of the port playbook. Digest and Gatekeeper never acted in a real task, so they neither saved nor cost anything there.**

| Task | Orchestra off | Orchestra on | Difference (means) | Spread between runs (off; on) | Check passed, both ways |
| --- | --- | --- | --- | --- | --- |
| Long: port `common/regex-partial.cpp` to Python with tests | $0.97 / $1.03 | $0.78 / $0.80 | **−21%** (beyond the spread) | $0.06; $0.02 | off 2/2, on 2/2 |
| Medium: size suffixes for `-c/-b/-ub`, several files | $0.63 / $0.89 | $0.84 / $0.62 | −4% (within the spread) | $0.25; $0.22 | off 2/2, on 2/2 |
| Short: one function in `gguf-py/gguf/utility.py` | $0.33 / $0.35 | $0.32 / $0.29 | −9% (within the spread) | $0.02; $0.03 | off 2/2, on 2/2 |

Against the four conditions in "Start here":

1. **Same task run both ways, costed from recorded tokens and published prices:** met. There are 12 runs across the three tasks, each priced by the ledger from Claude Code's transcripts.
2. **At least three real tasks of different sizes, including a short one where Orchestra should not help:** met. As expected, the short task shows no difference beyond the spread. No Orchestra part acted in it.
3. **Every run judged against the same acceptance check:** met. All 12 runs passed. For the long task the check is a hidden translation of llama.cpp's own `test-regex-partial.cpp` (100 cases), plus the port's own tests.
4. **Where the saving came from, and where Orchestra cost more:** see below. The evidence is thin: two runs each way, and one run per part.

## Where the saving came from

The long task, one part at a time (one run each, all passed):

| Configuration | Cost | What acted |
| --- | --- | --- |
| Orchestra off (main model alone) | $0.97 / $1.03 | nothing |
| Digest only | $1.06 | nothing: the main model never asked Digest (runs/port-regex-partial-digest-only) |
| Gatekeeper only | $0.94 | nothing: 3 commands were looked at and left alone (`cat` twice, a 4-line `pytest`) |
| Tiered agents only (playbook, Digest and Gatekeeper off) | $0.71 | the playbook |
| All together (playbook) | $0.78 / $0.80 | the playbook; Digest and Gatekeeper did not act |

- **The tiered agents earned their place.** The main model only dispatches. Its output fell from about 22,000 tokens to about 2,300. The Haiku 5.5 inventory cost about $0.015, the Sonnet 5.5 draft about $0.06, and the Opus 5.5 review about $0.16, which makes the review the dearest stage. Stage by stage for one run: inventory $0.19 (almost all of it the session's fixed first call, which every run pays), draft $0.14, check $0.06, review $0.18, fix $0.20 (runs/port-regex-partial, `playbook.stage_usd`).
- **Digest and Gatekeeper did not earn their place in these tasks.** They never acted in any of the 12 real runs, so their results are run-to-run spread ($1.06 and $0.94 sit inside the off runs' range). Digest did save money where it was used on purpose: one question about a 4,160-line file cost $0.18 against $0.67 for a direct read (Task 03, runs/digest-cost-large), but within that test's spread. In ordinary work the main model reads with line ranges and Grep and does not call it. The read gate stopped a read only in its own test. In the medium task the model's reads of the 191 KB `common/arg.cpp` were all line ranges, which the gate rightly lets through.

## Where Orchestra cost more than it saved

- **The short task:** nothing measurable. No part acted, and the −9% is inside the spread. The fixed cost is Orchestra's agent and command descriptions, about 460 tokens in every session's context. That is under a tenth of a cent per session at Opus cache prices.
- **Files digested and then read anyway:** none in any run (`digested_then_read_in_full` is empty in every record).
- **Pre-filled answers nobody used:** none. Task 07 (batch pre-fill) was skipped at the user's choice.
- **Failed playbook runs on the way:** about $0.46 each in two runs of an early version, plus one $1.10 run with two reviews. The causes were fixed and are described in NOTES.md (Task 05). The test that deliberately broke the drafts ($0.53, runs/port-regex-partial-break) showed the step-up path working, but that run ran out of rounds.

## Cost against token count

The bill went down while the token count did not. The two playbook runs used 734,000 and 675,000 tokens of all kinds, against 559,000 and 718,000 for the main model alone, and about twice as many output tokens (46,000 and 40,000 against 22,000 and 24,000). They cost less because most of those tokens went to Haiku 5.5 and Sonnet 5.5, at 1/40 and 1/2 of Opus 5.5's price. A token count is not a cost: the ledger reports dollars for that reason.

## Quality

Every run passed its check. One difference that a reviewer would notice: both direct ports compiled their patterns with `re.ASCII`, matching C++ `std::regex` on byte strings. Only one of the two recorded playbook ports did. In the other (d9b8e27e), the Opus reviewer flagged this and other `std::regex` vs Python `re` differences, but the run had no fix rounds left. The hidden check does not test these points. Raising `playbook.max_fix_rounds` from 2 to 3 would let review findings be acted on, at about $0.05 to $0.12 per extra round.

## Thresholds the controller recommends

None. `/orchestra:tune` proposes no change after these runs. Digest has 9 answers on record, all cheaper than a direct read (all from deliberate measurements). The read gate and the output filter each have 1 case, against the 5 that `tune.min_runs` needs. The defaults stay: read gate 50 KB, Digest 200 lines, filter 200 lines.

## What would save more

Rough sizes, from these measurements:

- **More playbooks** (largest, and proven): the same staging for writing tests already ran end to end (`bench/tests-gguf-utility`, $0.67, passed). Any job of the form "read a lot, write a lot, check" should save about the same 20%, and more as the job grows, because the main model's context stays near 53,000 tokens while the direct run's grows (80,000 here).
- **A code graph for lookups** (medium, unproven): the medium task spent most of its cost on the main model re-reading slices of `common/arg.cpp` (cache reads of 0.8 to 1.4 million tokens per run). Answering "where is X defined, who calls it" without reading could cut part of that, perhaps 10 to 30% of such a task. It is out of scope for this plugin.
- **A local model behind Digest** (small, as things stand): Digest's reader already costs about $0.002 per answer on Haiku 5.5. A local model saves that, but the main model rarely asks Digest, so the total would be cents.

## Decisions for you

1. **Keep the playbook for long port-or-write jobs:** recommended. It is the only part with a saving beyond the spread.
2. **Keep Digest and Gatekeeper installed:** recommended. They cost nothing when idle (local scripts, about 38 ms per tool call), they decline on their own, and Digest pays when it is asked. Whether ordinary work ever uses them needs more real sessions, which `/orchestra:tune` will count.
3. **Raise `playbook.max_fix_rounds` to 3**, so the reviewer's findings are acted on: optional. It closes the one quality gap seen, for about 5 to 15% more cost on a run that uses it.
4. **Commit the repository:** nothing is committed yet. Your call.
