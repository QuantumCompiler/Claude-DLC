# Design: counsel-review as Orchestra's review gate

Status: proposed, 2026-12-15. Builds on one-turn implementations (`orchestra_core/runner.py`).

## Goal

Keep counsel-review's review on every item and spend fewer tokens. The two plugins should work as one gate:
Orchestra builds and checks, counsel-review reviews, and the fix loop between them runs inside Orchestra's
runner. The release session only reads one report at the end.

## What it costs today (Sovereign, v0.0.2 to v0.4.0, API prices)

| Part | Cost | Why |
|---|---|---|
| counsel-review reviewers + hunters | $106 | about 110 reviews' worth of agents (on average 9 reviewers per item, ~70 turns each, all Sonnet 5.5) |
| The release session relaying the counsel gate | $26 | `counsel.py phase` calls and Agent launches, each a turn at ~250K context |
| Orchestra's own review stage | $17 | a second review of the same change, just before counsel's |
| A Critical finding's fix | a whole new build | the release skill runs `/foundry:implement` again: new inventory, new brief, new relay |

There is a hidden cost too: every counsel phase, agent reply and rendered report lands in the release
session's context, which every later turn of that session re-reads.

## Design

### 1. The review stage can be a counsel-review gate

A rules file (or an implementation argument) names a counsel routine:

```markdown
## Review gate
counsel-review sovereign
```

or `/foundry:implement --rules r.md --counsel sovereign`. When present, the runner's review stage does not
start `orchestra-build-review`. It runs a counsel self review of the run's change, headless, and waits for it.
Without it, the review stage is unchanged.

### 2. counsel-review gets a waiting, scriptable entry point

New command in `counsel.py`, used by Orchestra (and usable by any script):

```
counsel.py gate --repo <root> --base <sha> --routine <name> [--context <path>]... \
                [--from <run> --carry] [--skills a,b] --model <id> --session-id <uuid>
```

It builds the same command `auto.headless` builds today (the review skill in its own `claude -p`, limited to
reading, git and counsel.py), with three changes:

- **It waits** for the run to end and prints one JSON object: `run_id`, counts by level and the findings.
- **It pins the model** (`--model`). Reviewers say `model: inherit`; in a headless run that would be the
  user's default model, possibly Opus. Today they run on Sonnet 5.5 only because the release session does.
- **It keeps the session** (`--session-id`, no `--no-session-persistence`) so Orchestra can price it in the
  report's cost line. Today headless counsel runs leave no transcript and cannot be costed.

counsel-review's rules stay in counsel-review: Orchestra never builds the review prompt or reads its skills.

### 3. The gate's verdict drives Orchestra's fix loop

| counsel finding | Orchestra does |
|---|---|
| **Critical** | Verdict `fix`. The findings (file:lines, title, blurb, evidence, fix if given) become "The reviewer asked for these changes" in the next FIX round, which reuses the run's inventory and brief. Then the check, then the gate again. |
| **Medium** | Not a fix by default (`playbook.counsel_fix_level`, default `critical`). Listed in the report for the release session to fix or file, as its skill says today. |
| **Low** | Listed in the report under "Worth knowing". |

A Critical finding no longer costs a new build: no new inventory, no new brief, no new relay.

### 4. Reviews after a fix cost less

The second gate is `--from <first run> --carry --skills <skills that found something>`:

- the hunter is skipped, because the skills are named;
- only the skills that found a Critical run again, not all nine;
- they are told what they found before, so they check it is fixed rather than starting over.

`playbook.max_reviews` still bounds the loop.

### 5. Orchestra's inventory becomes counsel's context

Orchestra's Haiku inventory (types, signatures, line ranges, tests and the doc passages the change touches) is
passed as `--context <run>/inventory.md`, and the brief as a second `--context`. Reviewers already read
attached context first. They spend fewer of their ~70 turns rediscovering the area, and they judge the change
against the job it was built for. No reviewer is removed and no skill is skipped by this.

### 6. One report

The implementation report gets a `Review gate` section:

```
Review gate: counsel-review sovereign, run 20261216-...: passed after 1 fix round
  Critical: 0 left (2 fixed)   Medium: 1   Low: 3
  Medium: lib/src/engine/x.swift:40-52 cache size ignores the quantised layout
  Open in /counsel-review to read every finding.
Cost of this run: $1.92 (inventory $0.01, draft $0.40, fix $0.31, review $1.20, dispatch $0.02)
```

The run stays in counsel-review's app, as every review does today.

### 7. The release skill gets shorter

`sovereign-release-execute-version` step 6 becomes: "the implementation ran the counsel gate; act on the report's
Medium and Low findings". The `/counsel-review:review` call, its relay and the Critical fix loop leave the
release session. The PR-level review (step 5, the `counsel_review` MCP tool) is already headless and stays.

## What is expected to change in cost

| Change | Estimate on the measured releases |
|---|---|
| No counsel relay in the release session | about $26 saved, plus smaller release contexts |
| Orchestra's own review stage replaced by the gate | about $17 saved |
| Critical fixes inside the run, not a new build | about one inventory and relay per Critical finding |
| Narrow re-reviews (`--from --carry --skills`) | a re-review costs about a third of a full one |
| Inventory as context | fewer reviewer turns; to be measured, not assumed |

Together with one-turn implementations, that is roughly $80 to $100 of the $508 measured, with counsel reviewing
every item as it does today. Each claim gets measured on a real release before the defaults change.

## Work, in order

1. counsel-review: `counsel.py gate` (wait, `--model`, `--session-id`, JSON out), with tests.
2. Orchestra: `## Review gate` / `--counsel`; the runner's review stage calls `counsel.py gate`; findings
   become the verdict and the FIX brief; the report's Review gate section; counsel's session in the cost line.
3. Orchestra: second and later gates use `--from --carry --skills`; the inventory and brief go as `--context`.
4. Sovereign: the release skill's step 6 uses the gate; measure one release against v0.3.0's numbers.

## Open questions

- Should Medium findings be fixed in-run by default? Fixing them costs another round each; filing them keeps
  the item small. Proposed default: Critical only, as the Sovereign routine's notes say.
- If counsel-review is not installed, does `## Review gate` fail the run or fall back to Orchestra's review?
  Proposed: fall back, and say so in the report.
