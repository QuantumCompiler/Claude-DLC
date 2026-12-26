# Design: three levels (Conductor, Lead, Drafter)

Status: study and design, 2026-12-26 (U19). Nothing is built. No ticket is in the queue yet.

## Verdict: works with changes

Drafters can be real sessions nested under their Lead. The Lead cannot be standing.

| What was asked | Answer |
| --- | --- |
| Conductor (latest Opus) where the user talks | Works today |
| Every Drafter a real session under its Lead in the sidebar | Works: seen with Probe 1, for a start made on the Lead's first turn |
| One standing Lead per plugin | **Does not work as described.** A standing Lead gets new work by message, and on such a turn the app refused to start a session (Probe 2, Remote Control on) |
| Haiku drafts, Sonnet checks | Possible, but Haiku drafting has **never been measured** here. Sonnet drafts until Haiku passes, one kind of work at a time |

**The change:** a Lead is started **per batch of a plugin's work** (a release, or one job), with its whole brief, and
starts that batch's Drafters on its first turn. What a plugin remembers moves to files.

**Still unproven:** whether a Lead may start a Drafter on the turn where an earlier Drafter reports. A probe for it is
written ("Probe Lead") and not yet run. The design works without it.

## The user's decisions (2026-12-26)

- "I want the drafters to be nested under the leads, this is a non-negotiable." Real sidebar sessions. A hub list may
  be extra, never a replacement.
- Bench: 4 tasks, each twice both ways (16 runs), stop at $30.
- Drafters: Sonnet, then Haiku for each kind of work once it passes that test.
- Old sessions: replaced by five Leads. Thinking Room retires when its work is done, Sovereign Migration stays, old
  ones are archived, not deleted.
- Titles: see "Titles".

## 1. What the desktop app can do

Versions: Claude desktop 20.3155.1, Claude Code 2.1.358, macOS 27, 2026-12-26.

### Documented (code.claude.com)

- A started session "appears under this session in the sidebar" ([desktop](https://code.claude.com/docs/en/desktop.md)).
- An idle session that gets a message starts a new turn
  ([cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging.md)).
- Sessions that bypass permission prompts form one class and all others another. A message into a bypassing session
  is held unless the sender bypasses too; a message into a prompting session is delivered. A message from another
  session never counts as the user's consent (same page).
- Remote Control forwards permission prompts and `AskUserQuestion`
  ([remote control](https://code.claude.com/docs/en/remote-control.md)). Proposal cards on a phone are not mentioned.

**Not documented:** whether a started session may start sessions, how deep the sidebar nests, a limit on sessions, and
any refusal to start a session. Everything on those points below is observed, or read from the app's own tool
descriptions.

### The two probes (observed)

Both asked for a `claude-haiku-5-5`, low-effort session told to reply "ok", with `initiation` "user_asked", from a
second-level session (itself started by the conductor).

| | Probe 1 | Probe 2 |
| --- | --- | --- |
| Kind of turn | The app's brief (the session's first turn) | A message from the conductor session |
| Remote Control | On | On |
| Result | **Started** | **Refused** |
| Shown under this session in the sidebar | Yes, by the app's own field (`nestedUnder`). Not checked by eye | No session |
| Who got its end-of-turn note | The session that started it, not the conductor | None |
| Did the note wake that session | **Yes**, after it had gone idle (a `side-sessions-event` turn) | None |

The refusal, word for word:

> Not started: The user is working over Remote Control, and this session was started by another session or forked from
> one, so it can't start sessions that way. Don't try again on this turn. If they asked for it, tell them why in one
> line, and that they can ask in a session they opened themselves, or start it in the desktop app.

### Rules from the app's own instructions and tool descriptions

- A side session may start sessions while working on its brief, "or after your sessions report". "After a later message
  from a session, propose." A proposal is a card the user clicks. This holds with Remote Control off too.
- A session is woken by its sessions' notes only when **none of those it started is still working**.
- "After many such messages in a row with none from the user, or after a turn of yours that was stopped or failed,
  notes wait for your next turn." The number is not given. It may stop a long chain.
- A starter may give a model of its own family or cheaper, and its own permission mode or a lower one.
- `set_session_model` changes a session's model from its next turn, without asking when the new model is the
  caller's own.
- The app caps how many sessions can be started. The number is not shown.
- `delete_session` shows an approval card in every permission mode, up to 25 sessions on one card. `archive_session`
  does not ask in bypass mode and can be undone.

### From local transcripts

- Over Remote Control, the conductor itself has been refused 13 times ("this turn didn't begin with a message from
  them"), and 4 proposals were not shown ("may not see a session card"). An answer given through the question tool did
  not count as a message.
- Two conductor starts succeeded on turns where an earlier session reported. Two others like it were refused. The
  transcripts do not record why they differ.
- This Mac (16 cores, 128 GB) ran 12 Claude Code processes at about 160 MB each. The practical limit is the plan's
  usage limit. Orchestra's Concurrency gate has `max_sessions` (default 0, no cap).

### Not tested

- A start on the turn a Drafter's note wakes the Lead, and a second round by message (the Probe Lead covers both).
- Several starts on one first turn, and how many the cap allows.
- Changing a running Drafter's model.
- Anything with Remote Control off.

## 2. The shape

### The Lead, one per batch

| | |
| --- | --- |
| Started by | The Conductor, on a turn the user's own message began |
| Brief | Every job of the batch, with the user's words, acceptance criteria, permissions and the handover files |
| First turn | Settles its plan and **starts every Drafter the batch needs**, each told to reply "ready" and wait |
| After that | Sends each Drafter its work by message, reviews, commits, merges where permitted, writes the handover |
| Ends | When the batch is checked. Archived |

Starting waiting Drafters on the first turn relies only on what was seen (Probe 1), apart from doing it several times
at once. It also survives questions: an answer reaches a Lead by message, after which it may start nothing.

**If the Probe Lead shows that starts work after a report**, a Lead may start each Drafter when it is needed instead,
which gives each a fresh brief and allows retries. Any message (a question's answer, the Conductor, a Drafter's
`SendMessage`) may end that for the rest of the Lead's life, so the Lead falls back to what it already started.

**No way around the refusal.** A Drafter starts only on a turn the app allows. A plugin's job arriving later gets a new
Lead on the user's next message.

### Against a truly standing Lead, the user loses

- **Live memory.** A new Lead knows only what the files say, plus what it reads.
- **One running conversation per plugin.** The sidebar shows a Lead per batch.
- **Small jobs out of the blue.** Each needs a new Lead, so a user message and about $0.15 to start.
- **New work added mid-batch.** It can be queued, but gets a Drafter only if a spare exists or starts are allowed.

It gains a small context (so cheap waking) and no refresh or replacement machinery.

**Considered and not recommended:** keep a standing Lead and have it start a stock of spare Drafters on its first turn,
to hand out to work that arrives later by message. It would keep the standing Lead, but its only purpose is to get past
the refusal, the sidebar fills with idle spares, and the stock runs out.

### When each Drafter of a job starts and works

| Drafter | Starts | Works |
| --- | --- | --- |
| Testing (when a job needs new acceptance tests) | Lead's first turn | First |
| Coding, Writing, Researching and the like | Lead's first turn | After the tests exist |
| Reviewing (only when the job is itself a review) | Lead's first turn | When there is something to review |

Orchestra's inventory, digest and review-gate stages stay headless helpers. They are not Drafters.

### Rounds by message

A round is a message to a Drafter that already exists, so it needs no start. By the app's documentation an idle session
gets a turn from a message, and the tool text says a note also follows a turn "a follow-up of yours began". **Not yet
seen**; the Probe Lead tests it. Drafters report **only by their end-of-turn note**, never `SendMessage`, so their
reports do not count as messages to the Lead.

### Moving a job up to Sonnet

A new Sonnet session needs an allowed turn. **Changing the model of the same Drafter needs none**: the Lead calls
`set_session_model` with its own model, retitles it "(Sonnet)", and sends the findings. No approval card is expected.
The cost is that Sonnet inherits the Haiku conversation and rewrites its cache (about $0.30 to $0.50). Not tested.
A retry with a clean Drafter is possible only where a start is allowed.

### The Conductor's side: how often the user must send something

| | Remote Control | At the desk |
| --- | --- | --- |
| Start Leads | One message from the user per group of starts | A message, or a click on a proposal card |
| Jobs with no dependency between them | One message starts all their Leads | The same |
| A chain (spec → tickets → design → build) | Plan on **one message per stage**, four in all | Possibly none after the first; a card click where a start is proposed |
| A release of build tickets | One message | One message |

To keep it low, the Conductor:

- asks every question **before** asking for the go-ahead, so one "go" starts everything;
- starts all independent Leads on that one message;
- makes a Lead cover a release, not a ticket;
- has Leads report by their end-of-turn note, keeping `SendMessage` for questions and gate stops;
- says, when a stage is done, exactly what to send to start the next.

### Deleting

| Choice | Clicks | Effect |
| --- | --- | --- |
| Delete each Drafter as it is checked | One card each | Clean; most interruptions |
| **Delete the batch in one call at the end** (recommended) | One card per batch | Transcripts gone; costs stay in Orchestra's ledger; up to 25 per card |
| Archive as each is checked | None in bypass mode, with the user's standing yes | Reversible; frees the process; the list of archived sessions grows |
| Leave them | None | Sidebar clutter; live processes keep their memory |

Whether the delete card can be answered from a phone is not documented. A Drafter that is working, pinned, open on
screen or has uncommitted changes is skipped.

### A Drafter's limits

A Drafter session, unlike a headless stage, has the full toolset, and inherits bypass permissions: it could run a
command, merge or push. Its brief forbids it, and a brief is not a limit. Two real limits:

1. **A lower permission mode.** The Lead starts Drafters in `acceptEdits`: file edits go through, and a command that
   no rule allows asks the user. A Lead in bypass can still message it. Drafters do not run checks, so prompts should
   be rare. What the user's own allow rules let through was not looked at.
2. **A Drafter role gate** (to build): an Orchestra hook that, for a session whose first line is
   `[orchestra: drafter]`, stops push, merge, publish, starting sessions and outward tools. Hooks act in every
   permission mode. It matches the text of commands, so it lowers the risk and does not remove it.

Recommended: both.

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

**A Drafter session starts at 78K, 22K short of Haiku's price line.** Past 100K, Haiku costs about a quarter of Sonnet
(half for cache reads), not a twentieth. Any job that reads a few files is past it.

From Orchestra's run records on this machine (headless stages, Sonnet 5.5, small mixed samples):

| Figure | Value |
| --- | --- |
| Real implement runs, draft stage (n=9) | $0.45 median / $0.70 mean; 107 s / 166 s |
| Fix stage | $0.14 / $0.21; 28 s / 31 s |
| Review stage | $0.14 / $0.17; 17 s / 21 s |
| Fix rounds / step-ups | 10 rounds and 2 step-ups over those 9 runs; first check passed 5 of 8 finished |

Haiku has been measured only reading: the Digest reader answered 18 of 20 questions, and one wrong answer, rebuilding
values across a long function, was marked "sure" (`Plugins/orchestra/NOTES.md`, lines 181 to 185). Even Sonnet's first
drafts have failed on wrong expected values in tests it wrote itself (line 311).

**Not measured:** Haiku drafting or fixing anything, how many rounds it needs, and whether a Sonnet review catches its
mistakes. Anthropic describes Haiku 5.5 as for high-volume, latency-sensitive work such as classification, extraction
and routing, and for subagent tasks.

### Break-even, with Drafter sessions

Estimates: a drafting job of 20 to 40 turns costs $0.55 to $1.10 on Sonnet and $0.20 to $0.45 on Haiku over 100K. One
round is about $0.22 (about four Lead turns and a Haiku fix).

| Haiku + Lead against | Extra rounds before Haiku is dearer | Share of jobs that may step up before Haiku loses |
| --- | --- | --- |
| Sonnet drafting alone, no review | about 1 | about 1 in 4 |
| Sonnet with a Lead review and its usual rounds | about 3 | about 4 in 10 |

**If Haiku needs twice the turns, the margin is nearly gone**: under one extra round. The case for Haiku is far weaker
with sessions than with headless drafters, and the bench decides it. Time: each round adds about a minute; if Haiku
drafts no faster than Sonnet, any round makes it slower.

### Which work might suit Haiku (to be proven, kind by kind)

| Try | Keep on Sonnet |
| --- | --- |
| Mechanical changes with a check: renames, sweeps, version bumps | Specs, design, strategy |
| Changelog, ticket and docs edits against a checklist | Changes that need reasoning across many files |
| Lookups and extraction | Concurrency, security, gate code |
| Small, well-specified changes whose tests already exist | How a screen looks; anything with no check |

### The rubber-duck step

1. **Before the draft**, the Lead fixes the acceptance criteria and the check. A coding Drafter never writes the only
   test that judges it.
2. **Draft.** The Drafter's note says, per criterion: files changed, what and why, what it did not do, what it is
   unsure of.
3. **Check.** The Lead runs it through Orchestra, not the Drafter.
4. **The Lead reads the evidence first**: the diff (from git) and the check's output, noting findings before reading
   the explanation.
5. **Questions**, only where diff, check, criteria and explanation disagree. Each is numbered and names a criterion, a
   hunk or a test line. No questions means agreement with no round.
6. **The same Drafter answers or fixes**, by message. The check runs again.

- **A round** is one set of questions, one answer or fix, one check. **Limit: 2.**
- **Agreement** needs all of: the check passes, each criterion points at a diff hunk or check line, no open critical or
  medium finding, no file outside the job's area. An explanation is never evidence. An answer that changes nothing
  counts only if the Lead confirms it in the code.
- **Move up to Sonnet** at the round limit, or earlier on: the same finding twice, two failed checks in a row, a false
  claim about the diff or tests, an edit outside the area, or the Drafter saying it cannot. If Sonnet also fails in 2
  rounds, the Lead asks the Conductor.

### Reviews that exist, so nothing is reviewed twice

| Step | Judges | Notes |
| --- | --- | --- |
| Check | Does it run and pass | Machine |
| Lead review | The acceptance criteria | Replaces Orchestra's own review stage |
| Foundry review gate, where the routine has one | The project's review concerns | Once, after agreement |
| Persona gates (such as Atelier's) | Their own concern | After it, as today |

Gate findings go back to the Drafter; the Lead reads only the fix.

### Bench plan (agreed; not run)

4 tasks, each twice both ways, 16 runs, stop at $30. Uses Orchestra's pinned private copy of llama.cpp
(`Plugins/orchestra/bench/`).

| Task | Kind | Judge |
| --- | --- | --- |
| `implement-weight-notation` | Small change | Its `check.sh` |
| `llama-size-suffix` | Feature, hidden test | Its `check.sh` |
| `port-regex-partial` | Port, the hard one | Hidden `accept_test.py` |
| New: a documentation update | Document | A checklist script written first |

- **Arms:** A = a Haiku Drafter session with a Sonnet Lead (2 rounds, then move up). B = a Sonnet Drafter session
  alone, same check, no review.
- **Run as it would really be used:** Drafter sessions in the app, started by a bench Lead, one copy of the code per
  run. A script cannot start desktop sessions, and a headless run starts far smaller, so it would sit under Haiku's
  price line and flatter Haiku.
- **Measured:** pass or fail on a check neither arm saw, rounds, move-ups, wall seconds, dollars for Drafter and Lead,
  priced by Orchestra's ledger from the transcripts.
- **The $30 stop** is checked between runs, one at a time: a session has no hard dollar cap, so the total can pass $30
  by at most the run in flight. A run past $3 is stopped with `stop_session`. Expected spend: $12 to $20.
- **Decision, per kind of work:** Haiku takes the kind if both its runs pass, it costs less, and it takes no more than
  1.5 times as long. Two runs show large differences only.
- **Needs first:** the Probe Lead's result, and the Lead brief (ticket N1).

## 4. What "always all three" costs

### What counts as a piece of work

A piece of work **makes or changes something** (a file, a repository, a ticket, a page), or needs reading beyond what
the role already holds to produce a deliverable. It gets its own Drafter, however small.

Not a piece of work: the Conductor answering from what it knows, relaying, checking a claim with read-only commands,
the Lead's review and check runs, its handover notes, and the merge or push itself.

### What a Drafter session loads

78K tokens before it does anything (Probe 1: 37K written to cache, 41K read from it). Rough parts, from that session's
transcript and a context report of another: connector and MCP tool definitions and their instructions (about 30K),
skill list (10K to 17K), built-in tools (19K), system prompt (8K to 10K), deferred tool and agent names (7K).

| Could be cut | Saves | Catch |
| --- | --- | --- |
| Connectors and plugins the user does not use | Perhaps 20K to 30K | Account and user settings: affects every session. The user's to change |
| Plugins switched off for this project only | Some of the skill list | Affects the Lead and Conductor too |
| Anything for Drafters alone | Nothing found | `start_session` has no option for tools or plugins |

Even at 55K, a ticket-sized Drafter passes 100K.

### Start-up, per level (first request)

| Level | Model | Tokens | Cost, warm prefix / all cold |
| --- | --- | --- | --- |
| Conductor | Opus | 44K median opened by the user; 76K nested | about $0.20 to $0.30 / $0.60 |
| Lead | Sonnet | 78K | $0.15 / $0.31, once per batch |
| Drafter | Sonnet (until a kind passes) | 78K | $0.15 / $0.31 |
| Drafter | Haiku | 78K | $0.008 / $0.016 |

A waiting Drafter whose first real work comes over an hour later pays the cold figure.

### Per job

Measured per turn: an Opus conductor about $0.085, a Sonnet session $0.027 to $0.046. Turn counts are **estimates**.
The Lead and Conductor start-ups are shared by a batch; the tiny job is shown alone.

| | Tiny job, a batch of one | Ticket-sized job in a release |
| --- | --- | --- |
| Conductor | $0.25 | $0.50 |
| Lead | $0.35 | $0.70 to $1.20 |
| Drafter(s), Sonnet | $0.25 | $1.00 to $1.80 (coding and testing) |
| Drafter(s), Haiku | $0.02 | $0.30 to $0.70 |
| Review gate, where there is one | none | $0.17 |
| **Three levels, Sonnet Drafters** | **about $0.85** | **about $2.40 to $3.70** |
| **Three levels, Haiku Drafters** | **about $0.60** | **about $1.70 to $2.60** (add about $0.90 for a move up) |
| Today | $0.40 to $0.65 | about $3.50 to $10 |

Today's ticket figure is measured but blunt: unit sessions of 31 to 100 turns cost a median $1.60 and those of 101 to
300 a median $8, plus about $1.40 of stages, and many did several items. Do not read the gap as a promised saving. A
tiny job costs more this way, and takes longer.

## 5. The design

### Roles

| | Conductor | Lead | Drafter |
| --- | --- | --- | --- |
| Is | The session the user opens | A session per plugin per batch, started by the Conductor | A session started by its Lead, one per piece of work |
| Model family | Opus | Sonnet | Sonnet, then Haiku per kind of work |
| Does | Talks to the user, splits and orders work, starts Leads, relays, checks claims, rolls up | Writes criteria and checks, starts and directs Drafters, reviews, commits, merges where permitted, writes the handover | Drafts, explains, fixes |
| Never | Does a plugin's work | Talks to the user, drafts the deliverable itself | Messages anyone, commits, merges, pushes, starts sessions, runs the judging check |

Plugins with Leads: Orchestra (the engine, with Gates and Flavor), Foundry, Charter, Atelier, Compass.

### Who may talk to whom

- Only the Conductor talks to the user.
- Conductor to Lead: the brief, then answers, by `SendMessage`. Lead to Conductor: `SendMessage` for a question or a
  gate stop; the final report is its end-of-turn note.
- Lead to Drafter: `SendMessage`. Drafter to Lead: its end-of-turn note only.
- Leads and Drafters never message each other sideways.

A note waits until nothing else the starter started is working, so a Lead's report can reach the Conductor late while
another Lead is busy. The Conductor can read a Lead's state with `list_sessions` when the user asks.

### How things travel

- **Brief.** Job ids, tasks, a block of the user's words quoted exactly and dated, the decisions so far, what is
  permitted, what done looks like, and the handover files. The Lead copies the quoted block unchanged into each
  Drafter's work message. A summary never replaces it.
- **First lines.** A Lead's brief opens with `[orchestra: conductor-started session]`, so gates tell it to relay. A
  Drafter's opens with `[orchestra: drafter]`.
- **Question.** Lead → Conductor: the question, options, recommendation, job id. The Conductor asks with
  `AskUserQuestion` and returns the answer quoted.
- **Gate stop.** A Drafter reports it in its note with the gate and call id, and does not retry. The Lead passes both
  to the Conductor unchanged. The yes is recorded from the user's answer and scoped to the session that was stopped
  (Orchestra 0.62.0). No level records or restates an approval as its own. Across three levels this is **not tested**.
- **Report.** What was done, with branch, PR, check results, rounds, models and cost. The Conductor checks with `git`
  and `gh` before telling the user.
- **Approvals do not stretch.** An approval is quoted with its job id and exact scope, never carried to another job or
  down to a Drafter. A standing permission is one the user gave in their own words, quoted in the brief.
- **Merge** is the Lead's: with the standing permission, after check and gates pass, naming the PR number.

### Worktrees and shared files

- The Lead makes one worktree per job off the up-to-date main branch and names it in the work message. Drafters are
  started in the project folder, so a worktree made after they start is still current. It is removed after merge.
- Every work message names the job's file area. Two Drafters work at once only when their areas do not overlap. A
  testing and a coding Drafter of one job work in turn.
- Across Leads, the Conductor holds back a job whose area overlaps one in flight. Orchestra's one-writer-per-file gate
  backs this up.

### Memory, context and replacement

State on disk, per project and plugin, in Orchestra's data folder (not the repository, since it quotes the user):

| File | Holds |
| --- | --- |
| `leads/<project>/<plugin>/handover.md` | Standing decisions with the user's quoted words, open questions, habits of this project |
| `leads/<project>/<plugin>/jobs.jsonl` | One line per job: id, state, branch, PR, session ids, rounds, cost |

The Lead updates both after every job. Every Lead is a new one, so replacing a failed or full Lead is the normal start:
the Conductor starts another on the user's next message, and it reads the files. Drafters of the old Lead cannot be
adopted and are archived.

### A job that spans plugins

A chain of Lead jobs, each handing over a file in the repository: Compass (spec) → Charter (tickets) → Atelier
(design) → Foundry (build, with Atelier's UI gate). A later stage starts from the file, not from a retelling.

### Titles

The user's pattern, 2026-12-26: `Conductor`, `<Plugin> Lead`, and `<Plugin> Drafter - <ticket> <Activity>`, such as
`Foundry Drafter - 77 Coding` or `Compass Drafter - 76 Researching`. Work with no ticket takes a short name instead:
`Charter Drafter - Atlas Publishing`. All three show in the sidebar, nested.

**Orchestra builds every title** from the plugin, the ticket or short name, and the activity. The session that starts
or renames another uses what Orchestra printed; no session makes up its own.

**Activity words.** A plugin declares them in its `persona.json`, mapping its jobs and routines to a word, so a new
plugin brings its own. A job or routine with no word fails `routines check`.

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

**When the work changes.** A fix round stays with the same Drafter, and the Lead renames it from `77 Coding` to
`77 Fixing`. A new piece of work, such as a review or tests, gets its own Drafter. A waiting Drafter already carries
its title.

| Case | Title |
| --- | --- |
| Two Drafters with the same activity on one ticket | `Foundry Drafter - 77 Coding`, `Foundry Drafter - 77 Coding 2` |
| A retry with a new Drafter | `Foundry Drafter - 77 Coding (try 2)` |
| Moved up from Haiku | `Foundry Drafter - 77 Fixing (Sonnet)` |

**Length and order.** At most 60 characters. With a ticket number the longest form is about 53. A short name is cut to
fit; plugin, activity and suffixes are never cut. Titles sort by plugin, then ticket, as text; numbers are not padded.

**Two projects at once.** Titles do not show the project. A Drafter sits under its Lead and a Lead under its Conductor,
and each session has its project folder (how plainly the sidebar shows it was not checked).

**Testing, until there is a QA agent.** For Foundry, "Testing" means a Drafter whose deliverable is tests. It does not
cover running the checks (the Lead does), exploratory testing, trying screens or devices, or judging release
readiness. No QA agent is designed here.

**Switching over.** Running sessions keep their `U#` names until they finish. `U#` ends when the Leads exist.

### Settings (proposed)

| Setting | Default |
| --- | --- |
| `nest.enabled` | off |
| `nest.conductor_family` | `opus` |
| `nest.lead_family` | `sonnet` |
| `nest.drafter_family` | `sonnet`, with `nest.haiku_kinds` (empty until the bench) |
| `nest.drafter_permission_mode` | `acceptEdits` |
| `nest.max_rounds` | 2 |
| `nest.parallel_drafters` | 2 |

Families only; versions come from U17's model registry.

### Cost per level in the hub

Each job line records the Conductor's, the Lead's and each Drafter's session ids. The ledger already prices sessions,
so the hub adds a tree, Conductor → Lead → Drafter, with dollars, tokens and time per node and per level. Archived and
deleted sessions keep their ledger lines.

### Moving over

| Today | Becomes |
| --- | --- |
| The `Claude-DLC` conductor | `Conductor`, on Opus |
| Orchestra, Foundry, Charter sessions | Archived when idle; a `<Plugin> Lead` starts at the next batch, with a handover written from their reports |
| Gates, Flavor | Their work goes to the Orchestra Lead |
| Thinking Room | Retires when its current work is done; thinking work goes to the plugin's Lead |
| Sovereign Migration | Stays: it belongs to Sovereign |
| (none) | Compass and Atelier Leads at their first batch |
| One session per ticket (`U19`, ...) | A job inside a Lead |

## Build plan (drafts, not in the queue)

| Id | Ticket | Acceptance | Needs |
| --- | --- | --- | --- |
| N0 | Run the Probe Lead | Known: whether a start works after a report, and whether a round by message wakes the Lead | A message from the user |
| N1 | Orchestra: Lead and Drafter briefs, Lead-per-batch conductor rules, handover and job files, `nest.*` settings | A Lead takes a two-job batch with waiting Drafters; a later Lead continues from the files | N0, U17 |
| N2 | Run the bench, arms A and B | The decision table filled for each kind, stopped at $30 | N1 |
| N3 | Orchestra: title builder and `persona.json` `activities` | Tests cover each suffix, the 60-character cut and a missing word | N1 |
| N4 | Orchestra: Drafter role gate, and gates across three levels | A live Drafter push is stopped; a gate stop reaches the user and returns with the right scope | N1 |
| N5 | Orchestra: rounds and move-up (round limit, agreement, `set_session_model`, no Orchestra review stage) | Tests cover each move-up trigger; a live Drafter changes model and keeps its history | N1 |
| N6 | Hub: the three-level tree with cost, as an extra view | Totals match the ledger; desktop, iPhone Duo both ways, iPhone, light and dark | N1 |
| N7 | Persona plugins and docs: five Leads; update `personas-design.md` and `routines-design.md` (one-level rule) | A cross-plugin job runs spec → build | N1, N3 |

## Open decisions

1. The Lead: one per batch (recommended), or standing with a stock of spare Drafters.
2. A Drafter's limits: `acceptEdits` and a role gate (recommended), or bypass and the gate alone.
3. Drafters when done: one delete card per batch (recommended, and what "deleted once checked" meant), or archive.
4. A QA agent: leave "Testing" as writing tests and specify QA separately (recommended), or specify it now.
5. Two projects open: keep the titles as given (recommended), or add the project, such as `Conductor - Apogee`.

## Follow-ups outside this unit

- **A gate false positive.** The Orchestra config gate stopped a read-only command with "approvals are recorded only
  from the user's own message, never by a tool call. This is a hard stop". It was not retried. The command:

  ```text
  cd Plugins/orchestra/scripts/orchestra_core; grep -n -E 'conductor-started|NESTED|nested|is_nested|gates\.question\.route|def who_is|parent' gates.py gate.py ledger.py hub.py views.py appdata.py | head -60; grep -n -i -E 'conductor|nested|gate question|approval' ../../docs/counsel-gate-design.md | head -5; ls ../../app/src/views
  ```
