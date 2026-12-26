# Design: three levels (Conductor, Lead, Drafter)

Status: study and design, 2026-12-26 (U19). Nothing is built. No ticket is in the queue yet.

## Verdict: works with changes

Three levels work. Three levels of **sidebar sessions** do not.

| What was asked | Answer |
| --- | --- |
| Conductor (latest Opus) where the user talks | Works today. |
| One standing Lead per plugin (Sonnet) | Works, as a desktop session the Conductor starts and messages. |
| Every piece of work gets its own Drafter (Haiku) | Works, if the Lead runs the Drafter as an Orchestra agent (headless, or a subagent). |
| Each Drafter as its own nested session under its Lead | **Does not work.** A standing Lead is woken by a message, and on such a turn the app refused to start a session (Probe 2). |

The one change: the Drafter is not a sidebar session. It is listed under its Lead in Orchestra's hub.

Whether Haiku is good enough to draft is **not yet measured**. No record on this machine shows Haiku drafting code or
documents in Orchestra. Run the bench (below) before Haiku becomes the default.

## 1. What the desktop app can do

Versions: Claude desktop 20.3155.1, Claude Code 2.1.358, macOS 27, 2026-12-26.

### Documented (code.claude.com)

- A started session "appears under this session in the sidebar" ([desktop](https://code.claude.com/docs/en/desktop.md)).
- An idle session that gets a message starts a new turn
  ([cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging.md)).
- Sessions that bypass permission prompts form one class and all others another. A message into a bypassing session
  is held unless the sender bypasses too. A message from another session never counts as the user's consent (same page).
- Subagents take a chosen model, can be continued with `SendMessage`, and can spawn up to three layers
  ([sub-agents](https://code.claude.com/docs/en/sub-agents.md)).
- Remote Control forwards permission prompts and `AskUserQuestion`
  ([remote control](https://code.claude.com/docs/en/remote-control.md)). Proposal cards on a phone are not mentioned.

**Not documented:** whether a started session may start sessions, how deep the sidebar nests, a limit on sessions, and
any refusal to start a session. Everything on those points below is observed.

### The two probes (observed)

Both asked for a `claude-haiku-5-5`, low-effort session told to reply "ok", with `initiation` "user_asked", from this
second-level session (itself started by the conductor).

| | Probe 1 | Probe 2 |
| --- | --- | --- |
| Kind of turn | The app's brief (this session's first turn) | A message from the conductor session |
| Remote Control | On | On |
| Result | **Started** | **Refused** |
| Shown under this session in the sidebar | Yes, by the app's own field (`nestedUnder` = this session). Not checked by eye | No session |
| Who got its end-of-turn note | This session, not the conductor | None |
| Did the note wake this session | **Yes**, after this session had gone idle (a `side-sessions-event` turn) | None |

The refusal, word for word:

> Not started: The user is working over Remote Control, and this session was started by another session or forked from
> one, so it can't start sessions that way. Don't try again on this turn. If they asked for it, tell them why in one
> line, and that they can ask in a session they opened themselves, or start it in the desktop app.

Probe 1 is `local_e3952297-cdb1-49c2-8f11-0fa5312e8970`, to be deleted. Probe 2 does not exist.

### Other observations

- **Without Remote Control it still fails for a standing Lead.** The app's own instructions to a side session say: it
  may start sessions while working on its brief or after its sessions report; "After a later message from a session,
  propose." A proposal is a card the user must click.
- **Proposal cards over Remote Control are not shown.** The local transcripts hold 4 results reading "Nothing was
  proposed. The user is working over Remote Control and may not see a session card".
- **The conductor is refused too.** The transcripts hold 13 earlier refusals reading "Not started: The user is working
  over Remote Control, and this turn didn't begin with a message from them". So over Remote Control, a Conductor starts
  a session only on the user's own message. Two starts also went through on the turn where an earlier session reported
  right after one; the transcripts do not record whether Remote Control was on then.
- **Wakes are batched.** The app says it continues a session when a session it started ends a turn *and no session it
  started is still working*. A Lead's report therefore wakes the Conductor late while other Leads are busy. Leads must
  report with `SendMessage`.
- **Delete asks every time.** `delete_session` shows the user an approval card in every permission mode (its own
  description). Drafter sessions could not be cleared away unattended. Headless agents and subagents need no delete.
- **Permission mode:** a started session takes the starter's mode or a lower one. Probe 1 got `bypassPermissions`.
- **Model:** the starter names it, but only its own family or cheaper. Opus can start Sonnet, and Sonnet Haiku.
- **How many at once:** no number is documented. The app has a cap on starts (its value is not shown). This Mac
  (16 cores, 128 GB) ran 12 Claude Code processes at about 160 MB each. The practical limit is the plan's usage limit.
  Orchestra's Concurrency gate has `max_sessions` (default 0, no cap) and is advisory for sessions that call no agent.

### Not tested

- Whether a Lead may start a session on the turn where an earlier Drafter session reports, with Remote Control on.
- Anything with Remote Control off (the probes could not switch it).
- What gates do inside a headless Orchestra stage.

## 2. If a Lead cannot start sessions: the choices

| | (a) Conductor starts Drafters for a Lead | (b) Orchestra headless agents | (c) Subagents in the Lead |
| --- | --- | --- | --- |
| The user sees | A sidebar row per Drafter, but under the **Conductor**, not the Lead | Lead in the sidebar; Drafters under it in the hub | Lead in the sidebar; Drafters in the Lead's transcript and tasks pane, and in the hub once it lists them |
| What breaks | The Conductor's turn is also a message turn: refused on Remote Control, a card otherwise. Each Drafter needs a user message. The note goes to the Conductor, not the Lead. Delete asks each time | The rubber duck needs `--resume`, which the runner does not do yet | Subagents live in the Lead's session and are not in the engine's budget caps or run records |
| Gates and approvals | A stop relays Drafter → Lead → Conductor → user | Draft agents have Read, Edit, Write, Grep, Glob only: no shell, so no merge, push or delete to stop. A refused call comes back as the run's outcome | Hooks apply; a stop surfaces in the Lead and is relayed like any Lead stop |
| Remote Control | **Does not work** without a message from the user per Drafter | Works: it is a Bash call | Works: it is a tool call |
| Start cost (measured) | 78K tokens | about 18K (Sonnet drafter) | about 9K (custom agent) |

Two further shapes, both rejected:

- **A fresh Lead per job** could start real Drafter sessions on its first turn (Probe 1's case). It gives up the
  standing Lead the user chose, and every Drafter must start on that one turn or on an untested one.
- **A Lead the user opens by hand** is still refused on turns that a message began.

**Recommendation:** (b) for any work that changes a repository, because Orchestra already runs drafters this way, with a
dollar cap, a check, run records and cost. (c) for other work (a lookup, a thinking question, a draft with no
repository). One rule, so "every piece of work gets a Drafter" always holds.

## 3. Haiku drafting, Sonnet checking

### What is measured

Rates, USD per million tokens (`Plugins/orchestra/config/rates.json`, matching the
[pricing page](https://platform.claude.com/docs/en/about-claude/pricing.md)):

| Model | Input | 1-hour cache write | Cache read | Output |
| --- | --- | --- | --- | --- |
| Opus 5.6 | 4 | 8 | 0.20 | 20 |
| Sonnet 5.6 | 2 | 4 | 0.10 | 10 |
| Haiku 5.5, prompt up to 100K tokens | 0.10 | 0.20 | 0.01 | 0.50 |
| Haiku 5.5, prompt over 100K (whole request) | 0.50 | 1.00 | 0.05 | 2.50 |

**The 100K line matters.** Haiku is about a twentieth of Sonnet's price below it and about a quarter above it (half for
cache reads). A desktop session starts at 78K, so a Haiku *session* crosses the line early. A headless or subagent
Drafter starts at 9K to 18K and can stay under. This is a second reason for (b) and (c).

From Orchestra's run records on this machine (small, mixed samples; Sonnet 5.5, not 5.6):

| Figure | Value |
| --- | --- |
| Real implement runs, draft stage (n=9) | $0.45 median / $0.70 mean; 107 s / 166 s |
| Fix stage | $0.14 / $0.21; 28 s / 31 s |
| Review stage | $0.14 / $0.17; 17 s / 21 s |
| Fix rounds / step-ups | 10 rounds and 2 step-ups over those 9 runs; first check passed 5 of 8 finished |
| Haiku inventory stage | $0.07 / $0.14; about 105 s |

Haiku has been measured only reading: the Digest reader answered 18 of 20 questions, and one wrong answer, rebuilding
values across a long function, was marked "sure" (`Plugins/orchestra/NOTES.md`, lines 181 to 185). Even Sonnet's first
drafts have failed on wrong expected values in tests it wrote itself (line 311).

**Not measured:** Haiku drafting or fixing anything, how many rounds it needs, and whether a Sonnet review catches its
mistakes. Anthropic describes Haiku 5.5 as for high-volume, latency-sensitive work such as classification, extraction
and routing, and for subagent tasks.

### Break-even

Assumptions: the same tokens for Haiku and Sonnet (a guess that favours Haiku), one Sonnet review round about $0.17,
one Haiku fix about $0.01 to $0.05. So a Haiku attempt with one review is about $0.21 (under 100K) or $0.35 (over), and
each further round about $0.18 to $0.22.

| Haiku + Lead against | Its cost | Extra rounds before Haiku is dearer |
| --- | --- | --- |
| Sonnet drafting alone, no review | $0.70 | about 2.7 (under 100K), 1.6 (over) |
| Today: Sonnet draft, review, 1.1 rounds on average | $1.29 | about 6 (under 100K), 4 (over) |

**Step-ups cost more than rounds.** A Haiku attempt that uses 2 rounds and then moves to Sonnet costs about $1.86.
Against today's $1.29, Haiku still wins on average if **fewer than about 6 jobs in 10** step up. Against Sonnet with no
review (where a step-up costs about $1.44), the figure is about 3 in 10.

**Time is the weaker side.** Each round adds about 50 s of fix and review, more with a conversation. If Haiku drafts in
half Sonnet's time (unmeasured), it is slower than Sonnet alone after about 1 extra round, and slower than today after
about 3. If it drafts no faster, any review round makes it slower than Sonnet alone.

If Haiku takes twice the turns to do a job, the margins above roughly halve.

### Which work suits Haiku (to be proven by the bench)

| Suits | Does not suit |
| --- | --- |
| Inventories, lookups, extraction | Specs, design, strategy |
| Mechanical changes with a check: renames, sweeps, version bumps | Changes that need reasoning across many files |
| Changelog, ticket and docs edits against a checklist | Concurrency, security, gate code |
| Small, well-specified changes whose tests already exist | How a screen looks |
| | Anything with no check the Lead can run |

A Lead may give a job to a Sonnet Drafter from the start when it is in the right column, and says so in its report.

### The rubber-duck step

1. **Before the draft**, the Lead fixes the acceptance criteria and the check. The Drafter never writes the only test
   that judges it.
2. **Draft.** The Drafter returns, per criterion: files changed, what and why, what it did not do, and what it is unsure of.
3. **Check.** Orchestra's runner runs it. The Drafter cannot report its own result.
4. **Lead reads the evidence first**: the diff (from git) and the check's output. It notes findings before reading the
   explanation, so the explanation cannot steer it.
5. **Questions**, only where diff, check, criteria and explanation disagree. Each is numbered and names a criterion, a
   hunk or a test line. No questions means agreement with no round.
6. **The same Drafter answers or fixes** (`--resume` for headless, `SendMessage` for a subagent), then the check runs again.

- **A round** is one set of questions, one answer or fix, one check. **Limit: 2.**
- **Agreement** needs all of: the check passes, each criterion points at a diff hunk or check line, no open critical or
  medium finding, no file outside the job's area. An explanation is never evidence. An answer that changes nothing
  counts only if the Lead confirms it in the code.
- **Step up to a Sonnet Drafter** at the round limit, or earlier on: the same finding twice, two failed checks in a row,
  a claim about the diff or tests that is false, an edit outside the area, or the Drafter saying it cannot. The new
  Drafter gets the criteria and the findings, not the Haiku transcript. If it also fails in 2 rounds, the Lead asks the
  Conductor.

### Reviews that exist, so nothing is reviewed twice

| Step | Judges | Notes |
| --- | --- | --- |
| Check | Does it run and pass | Machine |
| Lead review | The acceptance criteria | **Replaces** Orchestra's own review stage |
| Foundry review gate, where the routine has one | The project's review concerns | Once, after agreement |
| Persona gates (such as Atelier's) | Their own concern | After it, as today |

Gate findings go back to the Drafter; the Lead reads only the fix.

### Bench plan (not run; needs the user's yes)

Uses Orchestra's existing bench (a pinned private copy of llama.cpp, `Plugins/orchestra/bench/`).

| Task | Kind | Judge |
| --- | --- | --- |
| `implement-weight-notation` | Small change | Its `check.sh` |
| `llama-size-suffix` | Feature, hidden test | Its `check.sh` |
| `port-regex-partial` | Port, the hard one (about $1 a run on Opus or the playbook) | Hidden `accept_test.py` |
| New: a documentation update | Document | A checklist script written first |

- **Arms:** A = Haiku Drafter with a Sonnet Lead (2 rounds, then step-up). B = Sonnet Drafter alone, same check, no review.
- **Runs:** 4 tasks, 2 arms, 2 repeats = 16.
- **Measured:** pass or fail on a check neither arm saw, rounds, step-ups, wall seconds, dollars including the Lead's.
- **Caps:** $3 a run, **$30 in total**; the bench stops at the total. Expected spend about $10 to $15.
- **Decision, per kind of work:** Haiku becomes the default if it passes at least as often as B, costs less, and takes no
  more than 1.5 times as long. Two repeats show large differences only.
- **Needs first:** a script that plays the Lead loop (ticket N1).

## 4. What "always all three" costs

### What counts as a piece of work

A piece of work **makes or changes something** (a file, a repository, a ticket, a page), or needs reading beyond what
the role already holds to produce a deliverable. It gets its own Drafter, however small.

Not a piece of work: the Conductor answering from what it knows, relaying, checking a claim with read-only commands, the
Lead's review and check runs, its own handover notes, and the merge or push itself (a headless Drafter has no shell).

### Start-up, per level (measured from local transcripts, first request)

| Level | Model | Tokens | Cost |
| --- | --- | --- | --- |
| Conductor session | Opus | 44K median when the user opens it; 76K when nested | about $0.20 to $0.30 |
| Lead session | Sonnet | about 78K | about $0.15 (once, when first started) |
| Drafter, headless | Haiku | 7K to 18K | under $0.01 |
| Drafter, subagent | Haiku | about 9K (up to 48K for a general-purpose agent) | under $0.01 |
| Drafter as a desktop session (for comparison) | Haiku | 78K (Probe 1) | about $0.008 |

About 40K of a session's start came from cache. All of it cold would roughly double the cost.

### Running cost

Measured per turn: an Opus conductor about $0.085 (two sessions, 846 and 1,426 turns); a Sonnet unit session $0.027 to
$0.046. Turn counts below are **estimates**.

| | Tiny job (one-line fix) | Ticket-sized job |
| --- | --- | --- |
| Conductor | 3 turns, $0.25 | 6 turns, $0.50 |
| Lead | 6 turns, $0.18 | 25 to 40 turns, $1.00 to $1.70 (includes 2 rounds) |
| Drafter (Haiku) and its inventory | $0.01 | $0.10 to $0.30 |
| Review gate, where the routine has one | none | $0.17 |
| **Three levels** | **about $0.45** | **about $1.80 to $2.70** (add about $1.30 if it steps up) |
| **Today** (Conductor and a unit session with Sonnet stages) | about $0.40 to $0.65 | about $3.50 to $10 |

- Today's ticket figure is measured but blunt: unit sessions of 31 to 100 turns cost a median $1.60 and those of
  101 to 300 a median $8, plus about $1.40 of stages, and many of them did several items. Do not read the gap as a promised saving.
- A tiny job costs about the same either way. The Conductor is most of it.
- **The standing Lead's hidden cost is waking cold.** The cache lasts an hour on a subscription within included usage.
  A Lead idle longer, with 150K of context, pays about **$0.60 to wake**, more than a tiny job. A Conductor at its
  measured average of 237K pays about $1.90.
- The user chose "always all three". The design keeps it. The price over letting a Lead do a tiny job itself is small in
  dollars (about $0.05 to $0.10) and mostly time: a run, a check and a review.

## 5. The design

### Roles

| | Conductor | Lead | Drafter |
| --- | --- | --- | --- |
| Is | The session the user opens | A standing session per plugin, started by the Conductor at that plugin's first job | A headless Orchestra agent or a subagent, one per job |
| Model family | Opus | Sonnet | Haiku (Sonnet on step-up) |
| Does | Talks to the user, splits and orders work, sends jobs, relays, checks claims, rolls up | Writes criteria and check, runs the Drafter, reviews, commits, opens and merges PRs where permitted, keeps its notes | Drafts, explains, fixes |
| Never | Does a plugin's work | Talks to the user, starts sessions, drafts the deliverable itself | Runs commands, messages anyone, merges |

Plugins and Leads: Orchestra (the engine, including Gates and Flavor), Foundry, Charter, Atelier, Compass.

### Names

**"Drafter" means one thing: the worker that drafts and fixes a job.** That is what Orchestra's draft agents already
are, so the two do not need separate names. The other stage agents keep their stage names (inventory, digest, reviewer)
and are not called Drafters. "Lead" is new and used for nothing else.

### Who may talk to whom

- Only the Conductor talks to the user.
- Conductor and Lead: `SendMessage`, both ways. Leads do not message each other; a handoff goes through the Conductor.
- Lead and Drafter: the run's prompt and result (or `SendMessage` to its own subagent).

### How things travel

- **Brief.** The Conductor's message to a Lead carries: job id, the task, a block of the user's words quoted exactly and
  dated, the decisions so far, what is permitted, and what done looks like. The Lead copies the quoted block unchanged
  into the Drafter's rules file. A summary never replaces it.
- **First line.** A Lead's first message opens with `[orchestra: conductor-started session]`, so gates tell it to relay.
- **Question.** Lead → Conductor: the question, options, recommendation, job id. The Conductor asks with
  `AskUserQuestion` and returns the answer quoted.
- **Gate stop.** The message carries the gate and the call id unchanged. The yes is recorded from the user's answer to
  the Conductor and scoped to the session that was stopped (Orchestra 0.62.0 does this). No level records or restates an
  approval as its own.
- **Report.** Drafter → Lead (result), Lead → Conductor (what was done, with branch, PR, check results, rounds, models,
  cost). The Conductor checks with `git` and `gh` before telling the user.
- **Approvals do not stretch.** An approval is quoted with its job id and exact scope. It is never carried to another job
  or down to a Drafter, which cannot act on it anyway. A standing permission is one the user gave in their own words,
  quoted in the brief.
- **Merge** is the Lead's: with the standing permission, after check and gates pass, naming the PR number. Without it, it
  asks.

### Worktrees and shared files

- A Lead works from the project folder and makes one worktree per job off the up-to-date main branch, removed after merge.
- Every brief names the job's file area. A Lead runs two Drafters at once only when their areas do not overlap.
- Across Leads, the Conductor holds back a job whose area overlaps one in flight. Orchestra's one-writer-per-file gate
  backs this up.
- A Drafter that needs a file outside its area stops and says so.

### When a Lead's context fills, and replacing it

State on disk, per project and plugin, in Orchestra's data folder (not the repository, since it quotes the user):

| File | Holds |
| --- | --- |
| `leads/<project>/<plugin>/handover.md` | Standing decisions with the user's quoted words, open questions, habits of this project |
| `leads/<project>/<plugin>/jobs.jsonl` | One line per job: id, state, branch, PR, run id, rounds, cost |

The Lead updates both after every job, so a replacement needs nothing from the old session. The Conductor reads a Lead's
context use (`get_usage`) and, past `nest.lead_refresh_percent`, starts a fresh Lead from the files and archives the old
one. Over Remote Control that start happens on the user's next message. Archive, do not delete.

### A job that spans plugins

The Conductor runs it as a chain of Lead jobs, each handing over a file in the repository:

Compass Lead (spec) → Charter Lead (tickets) → Atelier Lead (design) → Foundry Lead (build, with Atelier's UI gate).

The user is asked at the joins the project already asks at. A later stage starts from the file, not from a retelling.

### Titles

The user settled these on 2026-12-26: `Conductor`, `<Plugin> Lead`, and `<Plugin> Drafter - <ticket> <Activity>`, such as
`Foundry Drafter - 77 Coding` or `Compass Drafter - 76 Researching`. Work with no ticket takes a short name in the
ticket's place: `Charter Drafter - Atlas Publishing`. The user's words: "I also would like to have the names of these
sessions follow this pattern".

| Level | Title | Where it shows |
| --- | --- | --- |
| Conductor | `Conductor` | Sidebar |
| Lead | `<Plugin> Lead` | Sidebar, under its Conductor |
| Drafter | `<Plugin> Drafter - <ticket or short name> <Activity>` | Orchestra's hub, under its Lead (a Drafter is not a sidebar session) |

**Orchestra builds every title** from the plugin, the ticket or short name, and the job's activity. No session makes up
its own. A Conductor finds its Leads with `list_sessions`, not by reading titles.

**Activity words.** A plugin declares a fixed list in its `persona.json`, mapping its jobs and routines to a word, so a
new plugin brings its own. A job or routine with no word fails `routines check`.

```json
"activities": {"implement": "Coding", "port": "Porting", "review": "Reviewing", "tests": "Testing"}
```

| Plugin | Words | From |
| --- | --- | --- |
| Foundry | Coding, Porting, Reviewing, Fixing, Testing | Jobs `implement`, `port`, `review` |
| Charter | Writing, Planning, Publishing, Fixing | Job `write`; `spec-to-tickets`; the atlas (the Drafter builds it, the Lead publishes) |
| Compass | Writing, Reviewing, Fixing, Researching, Digesting | `idea-to-spec`, `spec-review`, `spec-fix`, `research`, `feedback-digest` |
| Atelier | Designing, Reviewing, Fixing | `ui-spec`, `ui-review` |
| Orchestra | Coding, Reviewing, Fixing, Testing | It has no `persona.json`, so its list ships with the title builder |

**When the work changes.** A fix round stays with the **same Drafter**, which the rubber duck needs, and its title
changes from `77 Coding` to `77 Fixing`. The hub keeps the history of titles. A new piece of work, such as a review of
the finished change or tests written for it, gets a **second Drafter**, as "always all three" says. A fix round is part
of its job, not a new piece of work.

**Telling Drafters apart.** Suffixes come in this order, each only when needed:

| Case | Title |
| --- | --- |
| Two Drafters with the same activity on one ticket | `Foundry Drafter - 77 Coding`, `Foundry Drafter - 77 Coding 2` |
| A retry with a new Drafter | `Foundry Drafter - 77 Coding (try 2)` |
| A job moved up from Haiku | `Foundry Drafter - 77 Coding (Sonnet)` |

**Length and order.** A title is at most 60 characters. With a ticket number the longest form is about 53. A short name
is cut to fit; the plugin, activity and suffixes are never cut. Titles sort by plugin, then ticket. The hub sorts ticket
numbers as numbers (9 before 77), so numbers are not padded.

**Two projects at once.** Titles do not show the project, so two projects give two rows called `Conductor` and may give
two called `Foundry Lead`. The hub groups by project. In the sidebar, a Lead sits under its own Conductor, and each
session has its project folder (how plainly the sidebar shows it was not checked). See open decision 6.

**Testing, until there is a QA agent.** For Foundry, "Testing" means a Drafter whose deliverable is tests: tests for
existing code, or a job's acceptance tests written before the code, so the coding Drafter is not judged only by its own
(a second Drafter, per the rubber-duck rules). Running checks is the runner's work, not a Drafter's. It does not cover
exploratory testing, trying screens or devices, or judging release readiness. A QA agent would get its own words and
rules; none is designed here.

**Switching over.** Running sessions keep their `U#` names until they finish. `U#` ends when the Leads exist. These
titles replace `conduct.title_pattern` and the `<Title>: ` prefix for nested roles; unit conducting without roles keeps
both.

### Settings (proposed)

| Setting | Default |
| --- | --- |
| `nest.enabled` | off |
| `nest.conductor_family` | `opus` |
| `nest.lead_family` | `sonnet` |
| `nest.drafter_family` | `sonnet` until the bench passes, then `haiku` |
| `nest.step_up_family` | `sonnet` |
| `nest.max_rounds` | 2 |
| `nest.parallel_drafters` | 2 |
| `nest.lead_refresh_percent` | 60 |

Families only; versions come from U17's model registry.

### Cost per level in the hub

Each job line records its level and parent: the Conductor's session, the Lead's session, each run's headless session ids.
The ledger already prices sessions, headless stages and subagents, so the hub adds a tree: Conductor → Lead → job, with
dollars, tokens and time at each node and a total per level.

### Moving over

Much of this exists. A conduct routine already has `standing` sessions "started when first needed and kept", the unit
brief already says the session reviews what Sonnet drafts, and drafters already run headless.

| Today | Becomes |
| --- | --- |
| The `Claude-DLC` conductor | The `Conductor`. Model Opus |
| Orchestra, Foundry, Charter sessions | Retired when idle; a fresh `<Plugin> Lead` starts at the next job, with a handover written from their reports |
| Gates, Flavor | Their work goes to the Orchestra Lead |
| Thinking Room | Finishes its current fix. Thinking work then goes to the Lead of the plugin concerned |
| Sovereign Migration | Stays as it is: it belongs to Sovereign, not to a plugin |
| (none) | Compass Lead and Atelier Lead, at their first job |
| One session per ticket (`U19`, ...) | A job inside a Lead. Running sessions keep their `U#` names until they finish |

Old sessions are left or archived, never deleted without the user asking.

## Build plan (drafts, not in the queue)

| Id | Ticket | Acceptance | Needs |
| --- | --- | --- | --- |
| N1 | Bench the Haiku Drafter with a Sonnet Lead: a script for the Lead loop, the document task, run arms A and B | The table of section 3 filled, within $30; a yes or no per kind of work | The user's yes to spend; U17 |
| N2 | Orchestra: Lead role. `nest.*` settings, Lead brief, conductor rules for standing Leads, handover and job files, the title builder and `persona.json` `activities` | A Lead started once takes two jobs by message, a replacement continues from the files, and titles match the Titles section (tests cover each suffix and the 60-character cut) | U17 |
| N3 | Orchestra: a Drafter run a Lead can question: explanation in the report, `drafter-ask` resuming the headless session, round limit, step-up, no Orchestra review stage | Tests cover agreement, the limit and each step-up trigger; a resumed Drafter keeps its history | N2 |
| N4 | Orchestra: gates across three levels | A live gate stop in a headless stage and in a Lead reaches the user and returns with the right scope | N2 |
| N5 | Hub: the Conductor → Lead → job tree with cost per level | Totals match the ledger; desktop, iPhone Duo both ways, iPhone, light and dark | N2, N3 |
| N6 | Persona plugins and docs: conduct routine with five standing Leads; update `personas-design.md` and `routines-design.md` (one-level rule) | A cross-plugin job runs spec → build | N2, N3 |

N1 first: its result decides the Drafter's default and whether N3's Haiku path is worth building.

## Open decisions

1. Accept that Drafters are not sidebar sessions (recommended), or keep real Drafter sessions by giving up standing Leads.
2. Run the bench: 16 runs, $30 cap (recommended), a smaller one, or none.
3. The Drafter's model until the bench has run: Sonnet (recommended) or Haiku at once.
4. Old standing sessions: fold into the five Leads (recommended) or keep alongside.
5. A QA agent: not specified yet. Until it is, "Testing" means writing tests (recommended: leave it so, and specify QA
   separately).
6. Two projects open: keep the user's titles and tell them apart by nesting, folder and the hub (recommended), or add the
   project to the title, such as `Conductor - Apogee`.

## Follow-ups outside this unit

- **A gate false positive.** The Orchestra config gate stopped a read-only command with "approvals are recorded only from
  the user's own message, never by a tool call. This is a hard stop". It was not retried. The command:

  ```text
  cd Plugins/orchestra/scripts/orchestra_core; grep -n -E 'conductor-started|NESTED|nested|is_nested|gates\.question\.route|def who_is|parent' gates.py gate.py ledger.py hub.py views.py appdata.py | head -60; grep -n -i -E 'conductor|nested|gate question|approval' ../../docs/counsel-gate-design.md | head -5; ls ../../app/src/views
  ```
