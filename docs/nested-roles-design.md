# Design: three levels (Conductor, Lead, Drafter)

Status: study and design, 2026-12-26 (U19). Tickets 110 and 111 are built, on by default
(`nest.enabled`). The tickets are in the queue, release "Nested roles 1.0" (109 to 115).

## Leads draft with agents (Orchestra 0.142.0)

This replaces the decision below that Drafters are nested sessions (the user's decision of 2026-12-26). The user, later:
"I'm starting to be a believer that the drafters are too messy to mess with, particularly with the session management. Is
it possible to just have the leads use their special agents (like when some turns on ultracode), instead of trying to
have nested sessions with drafters?" They chose "Agents, teams if big": "A Lead uses one or a few agents for a normal
ticket, and an ultracode-style workflow of up to 10 agents only for large jobs that split well."

Built: one agent, one record, one worktree that the app makes for it, bound to one folder by the Drafter gate. A Lead
uses one agent, or a few when parts are different folders. Workflows are not used to draft. `nest.drafting` =
`sessions` keeps nested Drafter sessions, as the rest of this page describes them. Conductor and Leads stay sessions.

## Verdict: works with changes

*Replaced in Orchestra 0.142.0: Leads draft with agents (see the section above). Where this page says Drafters are nested
sessions, it describes `nest.drafting` = `sessions`.*

Drafters can be real sessions nested under their Lead. The Lead cannot be standing.

**Haiku will save little.** A Drafter session starts at 78K tokens, close to the 100K line where Haiku's price rises
five times. On estimates a ticket costs about $1.70 to $2.60 with Haiku Drafters and $2.40 to $3.70 with Sonnet, and if
Haiku needs twice the turns almost nothing is saved. The bench decides it, on real Drafter sessions.

| What was asked | Answer |
| --- | --- |
| Conductor (latest Opus) where the user talks | Works today |
| Every Drafter a real session under its Lead in the sidebar | Works: seen with Probe 1, for a start made on the Lead's first turn |
| One standing Lead per plugin | **Does not work as described.** A standing Lead gets new work by message, and on such a turn the app refused to start a session (Probe 2, Remote Control on) |
| Haiku drafts, Sonnet checks | Possible, but Haiku drafting has **never been measured** here. Sonnet drafts until Haiku passes, one kind of work at a time |

**The change:** a Lead is started **per release or job of a plugin**, with its whole brief. It starts each Drafter when
it is needed, on its first turn or on the turn an earlier Drafter's report wakes it (seen with the Probe Lead, Remote
Control on). Drafters run one after another. What a plugin remembers moves to files.

This rests on **observed behaviour of one app version, not a documented promise** (see "If the app changes").

## The user's decisions (2026-12-26)

*The first decision below, nested Drafter sessions, was replaced in Orchestra 0.142.0 (see "Leads draft with agents").*

- "I want the drafters to be nested under the leads, this is a non-negotiable." Real sidebar sessions. A hub list may
  be extra, never a replacement.
- **Leads: one per release or job**, instead of the standing Lead first chosen. The option the user picked reads: "You
  send one message, I start the Leads that can begin, and each works through its list with its Drafters under it. Its
  notes are saved on disk, so the next Foundry Lead knows what was decided. Work that passes from one plugin to the next
  needs a message from you at each handover." No stock of spare Drafters.
- **Limits: edit files only.** "Drafters read and change files for their job. Their Lead runs the tests, commits and
  merges. A new Orchestra gate enforces it, and if a command gets past the gate, the app asks you first." (The last
  part holds only partly: see "A Drafter's limits".)
- **Finished Drafters: deleted together at the end.** "When a Lead finishes, you get one card to delete all its
  Drafters. They stay in the sidebar until then."
- Bench: 4 tasks, each twice both ways (16 runs), **never past $30**.
- Drafters: Sonnet, then Haiku for each kind of work once it passes that test.
- Old sessions: replaced by five Leads. Thinking Room retires when its work is done, Sovereign Migration stays, old
  ones are archived, not deleted.
- Titles: see "Titles". QA: designed separately (U20).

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

### The Probe Lead (observed, from its transcript)

A Sonnet, low-effort session started by the conductor, told to start "Probe Drafter A" on its first turn and "Probe
Drafter B" on the turn A's note woke it, then to send A one more message. Remote Control on throughout.

| Question | Result |
| --- | --- |
| Start on its first turn | **Started** |
| Start on the turn A's note woke it (`side-sessions-event`, no message before it) | **Started** |
| Sidebar | Both Drafters under the Probe Lead, which is under the conductor: three levels (by `nestedUnder`, not checked by eye) |
| Do the Drafters' notes wake it | Yes, each as a new turn |
| A round by message to A | A got a turn, and its note woke the Lead, in the same turn as B's note |

The conductor started the Probe Lead on a turn the user's own message began, and received its report by `SendMessage`.
One link of the chain is proven. A third start, and a start after the Lead has had a round by message, were not tried.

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

- A long chain of starts (the Probe Lead proved one link), and a start after a round by message.
- Several starts on one turn, and how many the cap allows.
- Changing a running Drafter's model.
- Anything with Remote Control off.

## 2. The shape

### The Lead, one per release or job

| | |
| --- | --- |
| Started by | The Conductor, on a turn the user's own message began |
| Brief | Every job of the release, with the user's words, acceptance criteria, permissions and the handover files |
| First turn | Settles its plan and starts the first Drafter |
| After that | Checks each report, starts the next Drafter on that turn, sends rounds by message, commits, merges where permitted, writes the handover |
| Ends | When the work is checked. Deletes its Drafters, and is archived |

**A message can end the chain.** See "A question in the middle". Drafters report only by their end-of-turn note, the
Conductor sends a working Lead nothing but answers, and a refused start is never worked around.

### A question in the middle

The answer reaches the Lead as a message, and on that turn a start is refused. In order of preference:

1. **Ask before any work starts.** The Conductor reads the list and asks everything it can see before it starts the
   Lead. The Lead's first turn asks only if it must, before its first start.
2. **Ask early, while a Drafter is still working.** The Lead asks as soon as it sees the question and carries on with
   what does not depend on it. The answer goes into the files, and rounds with existing Drafters need no start. The next
   thing to wake the Lead is that Drafter's own report. **Whether a start is allowed on that turn, after a message, is
   not tested**, and the app's wording ("after a later message from a session, propose") suggests it may not be.
3. **Fresh Lead.** If a start is refused, or nothing is left running, the Lead finishes what it can, writes the handover
   with the answer, and reports. The Conductor says what is left; the user's **next message** lets it start a new Lead
   from the files. An answer through the question tool does not count as that message.

Never done: waking a Drafter only to get an event that allows a start, or starting idle Drafters ahead of a question so
that there is something to message. Both exist only to get round the rule.

### Two Drafters at once

The Lead is woken only when **both** are done (seen: a note was held until the other Drafter finished). So the quicker
one's check, rounds and merge wait, and a Drafter that hangs keeps the Lead asleep.

- **Default: up to three Drafters open** (`nest.parallel_drafters` 3), **one working at a time**.
- Two only for independent jobs of similar size with separate file areas.
- By the app's own words, a note also waits if the Drafter's turn **failed or was stopped, or the user typed into that
  Drafter**. The Lead then does not wake (not tested). On the user's next message the Conductor compares each Lead's job
  list with `list_sessions` and reports any Lead that has stalled. A fresh Lead takes over its remaining jobs.

### New work for a Lead that has finished

**Start a new Lead.** A message to the old one cannot give the work a Drafter. The user sees a new `<Plugin> Lead` row
under the Conductor, and the finished one archived, its Drafters deleted. The new Lead reads the handover, so the user
does not repeat earlier decisions.

The one exception: a follow-up on the finished Lead's own work, while that job's Drafter still exists, goes by message
to the Lead, which sends a round. No start is needed.

### How long one Lead can go

A Sonnet session here has a 400K window and compacts itself at 92% (read with `get_usage`). A Lead starts near 80K.
**Estimate**, not measured: each job adds 15K to 30K (the diff, check output, questions), so about 10 to 19 jobs would
fill it, and each turn costs more as it fills.

- A Lead takes at most `nest.batch_max_jobs` (8) jobs, and the first real ones take 3.
- The Lead writes the handover files after **every** job, so nothing depends on its memory.
- After each job it reads its own context. Past `nest.lead_refresh_percent` (60) it finishes, reports what is left, and
  the user's next message starts a fresh Lead. It never starts its own successor, which would sit a level too deep.
- **A second, unknown limit:** the app says that "after many such messages in a row with none from the user" notes wait
  for the next turn. The number is not given. It may stall a long list before context does.

### If the app changes

**Noticing.** An Orchestra hook on `start_session` records every attempt: app and Claude Code version, what began the
turn, Remote Control, the result word for word. (That the hook sees a refusal is not tested.) The Lead also checks each
new Drafter's `nestedUnder`, and the Conductor checks for stalled Leads. After a version change the next Lead takes few
jobs, and the Conductor tells the user the first time a start that used to work is refused.

**Falling back**, keeping every Drafter under its Lead:

| If | Then |
| --- | --- |
| Starts after a report are refused | One Lead per job, its Drafters started on its first turn (the Probe 1 case). More user messages |
| First-turn starts are refused too, at the desk | The Lead proposes each Drafter and the user clicks the card. Nesting of a clicked card not tested |
| Neither works (such as over Remote Control, where cards are not shown) | **Stop and tell the user.** Orchestra does not quietly switch to headless agents or subagents: that breaks the user's rule. The user decides |

### Against a truly standing Lead, the user loses

- **Live memory.** A new Lead knows only what the files say, plus what it reads.
- **One running conversation per plugin.** The sidebar shows a Lead per release or job.
- **Small jobs out of the blue.** Each needs a new Lead, so a user message and about $0.15 to start.
- **New work added along the way.** It waits for the next Lead, which needs a user message.
- **Questions in the middle** may cost a fresh Lead, so one more message.

It gains a small context (so cheap waking) and no refresh or replacement machinery. A standing Lead with a stock of spare
Drafters started up front was considered and dropped: its only purpose was to get past the refusal.

### When each Drafter of a job starts and works

| Drafter | Starts and works |
| --- | --- |
| Testing (when a job needs new acceptance tests) | First, on the Lead's first turn or on the turn the job before is checked |
| Coding, Writing, Researching and the like | On the turn the testing Drafter's note arrives |
| Reviewing (only when the job is itself a review) | When there is something to review |

Orchestra's inventory, digest and review-gate stages stay headless helpers. They are not Drafters.

### Rounds by message

A round is a message to a Drafter that already exists, so it needs no start. Seen with the Probe Lead: the message gave
the Drafter a turn, and its note woke the Lead. Notes of Drafters working at once can arrive in one turn. Drafters
report **only by their end-of-turn note**, never `SendMessage`.

### Moving a job up to Sonnet

First choice: a **new Sonnet Drafter** with the criteria and findings, started on the turn the last Haiku note arrives.
Whether that turn still allows a start after rounds by message is not tested. If refused, the Lead **changes the model
of the same Drafter** (`set_session_model` to its own model, no approval card expected), retitles it "(Sonnet)" and
sends the findings. That one inherits the Haiku conversation and rewrites its cache (about $0.30 to $0.50). Not tested.

### The Conductor's side: how often the user must send something

| | What the user sends |
| --- | --- |
| Jobs with no dependency between them | One message; the Conductor starts all their Leads |
| A release of build tickets | One message |
| A chain across plugins (spec → tickets → design → build) | **One message at each handover** |

To keep it low, the Conductor:

- asks every question **before** asking for the go-ahead, so one "go" starts everything;
- starts all the Leads that can begin on that one message;
- makes a Lead cover a release, not a ticket;
- has Leads report by their end-of-turn note, keeping `SendMessage` for questions and gate stops;
- says, when a stage is done, exactly what to send to start the next.

At the desk a proposal card could stand in for some messages; the user was told to expect one message per handover.

### Deleting

When a Lead finishes and its Drafters' work is checked, the Lead deletes all its Drafters in **one `delete_session`
call**, which shows the user one card (up to 25 sessions). Until then they stay in the sidebar. Their transcripts are
gone; costs stay in Orchestra's ledger. A Drafter that is working, pinned, open on screen or has uncommitted changes is
skipped, and the Lead says which. Whether the card can be answered from a phone is not documented.

### A Drafter's limits: edit files only

A Drafter session has the full toolset and would inherit bypass permissions. Three things limit it:

1. **The Drafter gate, the real limit.** A `PreToolUse` hook for a session whose first prompt opens
   with `[orchestra: drafter]`. It is an **allow list**: `Read`, `Grep`, `Glob`, `Edit`, `Write`, the app's own task-list and
   wrap-up tools, and the tools its activity declares. **Every other tool is refused**, including `Bash`, `Agent`,
   `SendMessage`, `start_session`, the artifact tools and every MCP tool. Edits outside the job's file area are refused.
   Because it goes by tool name, it does not depend on reading command text. A hook's refusal held in bypass mode in
   this study (Orchestra's config gate stopped a command). It is an exception to Orchestra's rule that no gate blocks
   the way out: a Drafter's way out is its end-of-turn note. A project file cannot add tools.
2. **`acceptEdits` mode**, which the Lead starts Drafters in. **It is a weaker backstop than the user was told**: by the
   [permission-modes page](https://code.claude.com/docs/en/permission-modes.md), it runs `mkdir`, `touch`, `rm`,
   `rmdir`, `mv`, `cp` and `sed` inside the working folder without asking. Other commands ask. So for those seven, and
   for anything the user's own allow rules let through (not looked at), only the gate stands in the way.
3. **The brief**, which is not a limit.

**No Drafter runs with real work until the gate is on.** A Lead checks that and starts none otherwise. Until the gate
and the Lead rules exist, sessions stay as they are today.

### Activities that need more than editing

Each extra tool is declared by name, per activity, in the plugin's `persona.json`, and shown to the user: the Conductor
names them before the go-ahead, and `routines show` lists them. There is no general exception.

| Plugin | Activity | Extra tools | The Lead does |
| --- | --- | --- | --- |
| Compass | Researching | `WebSearch`, `WebFetch` | Nothing extra |
| Compass | Writing, Reviewing, Fixing, Digesting | none | Puts supplied files where the Drafter can read them |
| Foundry | Coding, Porting, Fixing | none | Runs the tests and checks |
| Foundry | Testing | none: it writes tests, or a QA run's plan file | Runs the tests and checks, and `qa.py run` for app testing |
| Foundry | Reviewing | none | Writes the diff to a file; posts comments |
| Charter | Writing, Planning, Fixing | none | Commits |
| Charter | Publishing | none | Builds the atlas and publishes it |
| Atelier | Designing, Reviewing, Fixing | none | Takes screenshots and looks at screens |
| Orchestra | Coding, Reviewing, Fixing, Testing | none | Runs the tests; writes the diff |

**The app may still ask.** The gate lets a declared tool through; it does not approve it. In `acceptEdits`, `WebFetch`
asks for permission (documented; `WebSearch` is not stated), so a research Drafter may stop on a prompt until the user
answers, or allows the tool in their own settings.

**What cannot fit "edit files only":** running anything (tests, builds, the atlas builder, git), publishing, and looking
at a screen. The Lead does those, so those steps have no Drafter of their own. **One case does not fit:** Foundry's
security testing ([foundry-pentest-design.md](foundry-pentest-design.md), kept for later) has a `Pentesting` Drafter
that starts the job pack, and a Drafter that only edits files cannot start it. Either the Lead starts the pack, with no
Drafter for that step, or that one tool is declared for the activity. It is settled before that design is built.

**Testing is settled by the QA design** ([foundry-qa-design.md](foundry-qa-design.md)). Foundry's ordinary QA tests an app
with [AXe](https://www.axe-cli.com) in the iOS Simulator. The `Testing` Drafter only edits files: it writes the plan, what
to try and what must be seen, from the ticket's acceptance criteria and without seeing the coding Drafter's change. The
**Lead** runs one command allowed by name, `qa.py run`, which is the only thing that builds, launches or drives the app.
The gate is not widened.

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

4 tasks, each twice both ways, 16 runs, never past $30. Uses Orchestra's pinned private copy of llama.cpp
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
  run, with the Drafter gate on. A script cannot start desktop sessions, and a headless run starts far smaller, so it
  would sit under Haiku's price line and flatter Haiku. If a real session cannot be priced from its transcript, the
  bench stops and reports; it does not substitute headless runs.
- **Measured:** pass or fail on a check neither arm saw, rounds, move-ups, wall seconds, dollars for Drafter and Lead,
  priced by Orchestra's ledger from the transcripts.
- **Never past $30.** Each run has a cap: $2.50 for the port, $1.50 for each other run, $28 in all, leaving $2 for the
  Conductor and overhead. **A run starts only if $30 less what is spent covers its cap**; otherwise the bench stops and
  reports. A desktop session has no built-in dollar cap, so the Drafter gate enforces it: it refuses further tools once
  the run's ledger cost is within $0.25 of the cap. A model request already in flight is the only overshoot, which the
  margin is meant to cover (not tested). Expected spend: $12 to $20.
- **Decision, per kind of work:** Haiku takes the kind if both its runs pass, it costs less, and it takes no more than
  1.5 times as long. Two runs show large differences only.
- **Needs first:** the Drafter gate and the Lead rules (tickets 109 to 111).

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
| Lead | Sonnet | 78K | $0.15 / $0.31, once per release or job |
| Drafter | Sonnet (until a kind passes) | 78K | $0.15 / $0.31 |
| Drafter | Haiku | 78K | $0.008 / $0.016 |

A Drafter messaged more than an hour after its last turn pays the cold figure.

### Per job

Measured per turn: an Opus conductor about $0.085, a Sonnet session $0.027 to $0.046. Turn counts are **estimates**.
The Lead and Conductor start-ups are shared by a release; the tiny job is shown alone.

| | Tiny job on its own | Ticket-sized job in a release |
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
| Is | The session the user opens | A session per plugin per release or job, started by the Conductor | A session started by its Lead, one per piece of work |
| Model family | Opus | Sonnet | Sonnet, then Haiku per kind of work |
| Does | Talks to the user, splits and orders work, starts Leads, relays, checks claims, rolls up | Writes criteria and checks, starts and directs Drafters, runs tests, reviews, commits, merges where permitted, writes the handover | Reads and edits files, explains, fixes |
| Never | Does a plugin's work | Talks to the user, drafts the deliverable itself | Runs commands, messages anyone, commits, merges, pushes, starts sessions |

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
  Drafter's opens with `[orchestra: drafter]` and its header (`job:`, `area:`, `activity:`). The app delivers a started
  session's prompt under a Background section and a `Task:` line when the start has background text, so both markers
  count as the first line or the first line after `Task:`.
- **Confirmed before work.** A Drafter's first prompt carries no work. The Lead sends it only after
  `orchestra.py drafter status` says the gate is on and `drafter confirm --job <id>` confirms the mark.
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

- The app makes each Drafter's worktree when the Lead starts it (`use_worktree`), cut from a local branch the Lead
  names. A session may edit only a worktree that is its own folder, so a worktree the Lead made is refused to its
  Drafters. The Drafter starts with no file area; `nest place` records the real worktree and sets the area once, after
  checking it against the folder the Drafter's session started in. The Lead commits and pushes with `git -C`, under the
  project's branch name. Deleting the Drafter's session removes the worktree, so that comes after the merge.
- A move up keeps the same Drafter session and worktree and changes its model.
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
(design) → Foundry (build, with Atelier's UI gate). A later stage starts from the file, not from a retelling, on the
user's message.

### Titles

The user's pattern, 2026-12-26: `Conductor`, `<Plugin> Lead`, and `<Plugin> Drafter - <ticket> <Activity>`, such as
`Foundry Drafter - 77 Coding` or `Compass Drafter - 76 Researching`. Work with no ticket takes a short name instead:
`Charter Drafter - Atlas Publishing`. All three show in the sidebar, nested.

**Orchestra builds every title** from the plugin, the ticket or short name, and the activity. The session that starts
or renames another uses what Orchestra printed; no session makes up its own.

**Activity words.** A plugin declares them in its `persona.json`, mapping its jobs and routines to a word, with any
extra tools, so a new plugin brings its own. A job or routine with no word fails `routines check`.

```json
"activities": {
  "research": {"word": "Researching", "tools": ["WebSearch", "WebFetch"]},
  "idea-to-spec": {"word": "Writing"}
}
```

| Plugin | Words | From |
| --- | --- | --- |
| Foundry | Coding, Porting, Reviewing, Fixing, Testing | Jobs `implement`, `port`, `review` |
| Charter | Writing, Planning, Publishing, Fixing | Job `write`; `spec-to-tickets`; the atlas (the Drafter edits its sources, the Lead builds and publishes) |
| Compass | Writing, Reviewing, Fixing, Researching, Digesting | `idea-to-spec`, `spec-review`, `spec-fix`, `research`, `feedback-digest` |
| Atelier | Designing, Reviewing, Fixing | `ui-spec`, `ui-review` |
| Orchestra | Coding, Reviewing, Fixing, Testing | It has no `persona.json`, so its list ships with the title builder |

**When the work changes.** A fix round stays with the same Drafter, and the Lead renames it from `77 Coding` to
`77 Fixing`. A new piece of work, such as a review or tests, gets its own Drafter.

| Case | Title |
| --- | --- |
| Two Drafters with the same activity on one ticket | `Foundry Drafter - 77 Coding`, `Foundry Drafter - 77 Coding 2` |
| A retry with a new Drafter | `Foundry Drafter - 77 Coding (try 2)` |
| Moved up from Haiku | `Foundry Drafter - 77 Fixing (Sonnet)` |

**Length and order.** At most 60 characters. With a ticket number the longest form is about 53. A short name is cut to
fit; plugin, activity and suffixes are never cut. Titles sort by plugin, then ticket, as text; numbers are not padded.

**Two projects at once.** The titles are kept exactly as the user gave them, without the project (the conductor's
reading of the user's words, not an answer the user gave). What tells projects apart is nesting and folders:

- A Drafter sits under its Lead, and a Lead under its Conductor.
- The sidebar is grouped by folder here today (read with `list_sections`: `group_by` "project"), so two projects appear
  under two headings **if their sessions have different folders**.
- A started session takes its starter's folder. Today's conductor is opened in the folder above the projects, so all its
  sessions show that one. **Open each project's Conductor in that project's folder.**

How the headings and nested rows look together was not checked by eye.

**Renaming** (Coding to Fixing). The **Lead** does it, with `set_session_title` and the title Orchestra printed. By the
tool's own description the app asks only when **the user** set the current title, and in bypass permissions mode it does
not ask at all. Titles set at the start are not the user's, so no prompt is expected. No rename was tried. Because a
bypass Lead could silently overwrite a name the user typed, the Lead renames only when the current title is still the
one Orchestra last set; otherwise it leaves it. Drafters do not rename themselves.

**Testing and QA.** Here, "Testing" means a Drafter whose deliverable is tests. It does not cover running the checks
(the Lead does), exploratory testing, trying screens or devices, or judging release readiness. Foundry's ordinary app
testing with AXe is [foundry-qa-design.md](foundry-qa-design.md): there the Drafter writes the plan and the Lead runs it. Security testing is a separate command,
[foundry-pentest-design.md](foundry-pentest-design.md), built later, and adds the word `Pentesting`. For both, see
"Activities that need more than editing".

**Switching over.** Running sessions keep their `U#` names until they finish. `U#` ends when the Leads exist.

### Settings (proposed)

| Setting | Default |
| --- | --- |
| `nest.enabled` | on |
| `nest.conductor_family` | `opus` |
| `nest.lead_family` | `sonnet` |
| `nest.drafter_family` | `sonnet`, with `nest.haiku_kinds` (empty until the bench) |
| `nest.drafter_permission_mode` | `acceptEdits` |
| `nest.max_rounds` | 2 |
| `nest.parallel_drafters` | 3, one working at a time |
| `nest.batch_max_jobs` | 8 |
| `nest.lead_refresh_percent` | 60 |

Families only; versions come from the model registry.

### Cost per level in the hub

Each job line records the Conductor's, the Lead's and each Drafter's session ids. The ledger already prices sessions,
so the hub adds a tree, Conductor → Lead → Drafter, with dollars, tokens and time per node and per level. Archived and
deleted sessions keep their ledger lines.

### Moving over

| Today | Becomes |
| --- | --- |
| Until tickets 109 to 111 ship | **Nothing changes** |
| The `Claude-DLC` conductor | `Conductor`, on Opus |
| Orchestra, Foundry, Charter sessions | Archived when idle; a `<Plugin> Lead` starts at the next release or job, with a handover written from their reports |
| Gates, Flavor | Their work goes to the Orchestra Lead |
| Thinking Room | Retires when its current work is done; thinking work goes to the plugin's Lead |
| Sovereign Migration | Stays: it belongs to Sovereign |
| (none) | Compass and Atelier Leads at their first job |
| One session per ticket (`U19`, ...) | A job inside a Lead |

## Build plan

Release "Nested roles 1.0", in this order. The ticket files in `docs/queue/tickets/` hold the acceptance criteria.

| Order | Ticket | What | Needs |
| --- | --- | --- | --- |
| 1 | 109 | The Drafter gate and per-activity tools | none |
| 2 | 110 | Lead and Drafter briefs, conductor rules, handover files, settings, titles | 109 |
| 3 | 111 | Rounds, moving up, and noticing when the app's behaviour changes | 110 |
| 4 | 112 | The bench | 109, 110, 111 |
| 5 | 113 | The three-level tree with cost in the hub | 110 |
| 6 | 114 | Plugins' activity words, and the design documents' one-level rule | 110 |
| any | 115 | Bug: a config gate false positive | none |

## The config gate's false positive

Ticket 115. The Orchestra config gate stopped a read-only command with "approvals are recorded only from the user's own
message, never by a tool call. This is a hard stop". It was not retried. The command:

```text
cd Plugins/orchestra/scripts/orchestra_core; grep -n -E 'conductor-started|NESTED|nested|is_nested|gates\.question\.route|def who_is|parent' gates.py gate.py ledger.py hub.py views.py appdata.py | head -60; grep -n -i -E 'conductor|nested|gate question|approval' ../../docs/counsel-gate-design.md | head -5; ls ../../app/src/views
```

The same gate later stopped a script that was to write this command into this document and its bug ticket. The user then
allowed the document, the tickets and the release list to be saved with the editing tools.
