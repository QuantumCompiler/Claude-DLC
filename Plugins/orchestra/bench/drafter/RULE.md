# The bench of ticket 112: how it is judged

Written 2026-12-27, before any run. It is not changed after the first run starts.

## Arms

- **A:** a Haiku Drafter session with a Sonnet Lead. The Lead reads the diff and the visible check, sends at most 2
  rounds, and moves up to a Sonnet Drafter on the triggers of `nest round` (round limit, the same finding twice, two
  failed checks in a row, a false claim, an edit outside the area, the Drafter saying it cannot).
- **B:** a Sonnet Drafter session alone: one work message with the same task, no check shown, no review, no round.

Both get the same work text and the same cap. Runs of a task go A, B, B, A. The bench runs with no other Lead working on
the machine, since seconds are judged.

## What is measured

- **Pass or fail:** the task's hidden `check.sh`, run once after the run is over, on a clean pinned copy with the run's
  changes applied. Neither arm, the bench Lead included, is shown it or its result while the bench runs.
- **Rounds and move-ups**, counted by the runner.
- **Wall seconds:** from the first work message to the Lead's `finish`, the hidden check not counted.
- **Dollars:** the ledger's price of the run's Drafter transcripts, plus, for arm A, what the Lead's transcript grew by
  during the run. The Lead's share of a B run is reported beside it and not counted.

## The rule, per task (one kind of work each)

Haiku takes the kind only if all three hold:

1. both A runs pass;
2. the mean dollars of the two A runs are less than the mean of the two B runs;
3. the mean wall seconds of the two A runs are at most 1.5 times the mean of the two B runs.

A task without all four runs finished is **not decided**, and its kind stays on Sonnet. A run stopped by its cap is a
finished run and is judged by the hidden check like any other. A B run that fails does not lower the bar for A.

| Task | Kind (`nest.haiku_kinds` entry) | Cap per run |
| --- | --- | --- |
| `implement-weight-notation` | `foundry:implement` (small change) | $1.50 |
| `llama-size-suffix` | feature | $1.50 |
| `port-regex-partial` | `foundry:port` | $2.50 |
| `docs-scripts` | documentation | $1.50 |

`nest.haiku_kinds` names an activity (`<plugin>:<job>`), which cannot separate a small change from a feature:
`foundry:implement` is added only if both `implement-weight-notation` and `llama-size-suffix` pass the rule. The
documentation result is reported; no activity is added for it without the user.

Two runs show large differences only.

## The money

Never past $30 in all. A run starts only if $30 less what is spent (every bench Lead's whole transcript and every
Drafter's) covers its cap. The Drafter gate refuses further tools once a run's cost is within $0.25 of its cap.
