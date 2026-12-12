# Update and sync

Both modes compare **a constructed project** with **this skill's spec** (SKILL.md, the references, the templates in `assets/`, the validator). They move in opposite directions:

| Mode | Changes | Source of truth | Never |
|---|---|---|---|
| `update` | the project | the skill | rewrites the project's own content, decisions or deliberate divergences |
| `sync` | the skill | the project's refinements | copies the project's names, products, Jira site, space key, issue keys, tools, paths or domain into the skill (an illustrative example clearly marked "e.g." aside) |

Both start with the same **inventory**, and both end with the source and the target agreeing, checked by running things, not by reading.

## The inventory (both modes)

Compare the project with the spec, one row per aspect, each measured (a command, a grep count, the validator's output, a `file:line`), never recalled:

| Aspect | What to compare |
|---|---|
| **Layout** | the docs split by kind then by application (`documentation/{assistant,adrs,reference}/<app>/`), `backlog/` holding the queue page and nothing else, the kind READMEs, the root pointer |
| **Router** | its kinds table, the per-application table in dependency order (Backlog column: Jira and the `queue-<app>` label), the cross-boundary facts (ownership, the work queue is Jira, the process home, Superpowers, the dev channel) |
| **Contributor guides** | each `assistant/<app>/CLAUDE.md`'s sections in order (claude-md-network.md), the work-queue-is-Jira rule and the **Written as a ticket** rule, being built → In Progress first, the Superpowers and dev-channel sections where they apply, the documentation-and-status flow (comment, Done, never deleted) |
| **Where the queue lives** | Jira (the scheme) or a markdown backlog (per-application indexes, ticket files, an overview): `ls documentation/backlog/`, and the validator's `backlog:` line, say which. A markdown backlog is the biggest lag there is: [Bringing a markdown backlog over to Jira](#bringing-a-markdown-backlog-over-to-jira) |
| **The queue page** | `backlog/README.md` with its six sections (Reaching the queue, How the queue is shaped, What is ready for work, Lifecycle, Ticket format, What stays in the repository), its Ticket format the coloured-panel layout written as HTML, the site and space key, every application's `queue-` label and maintenance epic key |
| **The queue itself** | read from Jira, never recalled: one standing `Maintenance: <Application>` epic per application; release epics titled by the version alone; summaries plain; every pending item under an epic with its `queue-` label, its `fix-` label mirroring its epic, `needs-decision` matching its Open questions table; descriptions in the ticket format's coloured panels, epics included (read a sample with `expand: "renderedFields"`: a rendered description with no `<div class="panel"` is still plain sections) |
| **What the repository restates** | nothing: no document carries a status, a gate or a build order; ROADMAP and MILESTONES name pending items by key |
| **ADRs and cards** | the starting records with their Enforcement sections; a card at every layer root with the fixed fields |
| **Enforcement** | the module map, the layering check and the layer-context check exist, run in the test command, and were each seen to fail on a plant |
| **Lifecycle skills** | the core and optional set present; each skill's steps against its contract in lifecycle-skills.md (the Jira opening and the stop rule, claim first, the ship flow's comment and Done, descriptions written as HTML in the panel layout and rebuilt whole on every edit, validation by reading back and through `renderedFields`) |
| **Validation** | this skill's `scripts/validate_docs.py` run against the project, and its output |

Each row ends in one of: **matches** · **project lags the skill** · **project goes beyond the skill** · **project diverges on purpose** (a dated decision in the project says so) · **unclear** (ask).

## `update` — bring the project up to the spec

1. **Ground.** Read the project's router and process guide first, then the inventory. Re-read live files and `git status` before every edit: other sessions may share the checkout.
2. **Show the plan, then get a yes.** One message: each lagging aspect, what changes and roughly how many files. An update touches many documents, so it starts only on the user's word. Rows marked **goes beyond** or **diverges on purpose** are kept as they are and listed; suggest `sync` for the first kind.
3. **Never move code in an update.** A gap in the architecture (an upward edge, a module in the wrong layer, a missing check) becomes an **architecture Task in Jira** with its measured evidence, under the application's maintenance epic, as adopt mode does; the code moves only when the user asks for that item to be built.
4. **Apply, in this order, each step its own reviewable change:**
   1. **Layout:** `git mv` every document to its kind folder, then sweep every relative link by script (the validator's link check is the gate); fix `file.md:N` references whose lines moved by content.
   2. **Templates for what is missing:** the queue page, the kind READMEs, the router's tables and facts, the guides' sections, the ADRs, the cards. Missing content stays an honest `_TODO:_`, never filler.
   3. **The queue:** a project still on a markdown backlog is brought over, by the section below — its own go-ahead, since it deletes files. A project already in Jira is brought to the shape instead, each change a Jira write the plan listed: a missing maintenance epic created, a release epic retitled to its version alone, a summary stripped of an id or prefix, a missing `queue-` or `fix-` label added, `needs-decision` made to match the Open questions table, a description reshaped to the ticket format **losslessly** (every fact, number, `file:line`, command, quote, date, decision, open question, criterion, constraint and link survives; nothing invented), written back whole and read back. **A project whose Jira descriptions are still plain sections is re-laid into the coloured panels**, on the user's go-ahead (the plan says how many issues and epics): each description is read, rebuilt whole as HTML in the panel layout with nothing lost, sent with `contentFormat: "html"`, and verified through `expand: "renderedFields"` (one `<div class="panel"` per panel); the `backlog-to-jira` skill carries a converter script for the standard format. Comments stay plain.
   4. **The lifecycle skills and the format definitions:** each skill's steps brought to its contract; every place that names an old section, an index, an overview or a status mark rewritten.
5. **Record it** in the project: a dated line where the project records process changes (its process guide or ROADMAP), "brought up to the create-project-structure spec, YYYY-MM-DD". A reshaped ticket gets no note of its own: its content is unchanged, only its shape. A queue brought over to Jira is dated on the queue page, in the router's fact and in the process guide ("the user's call, YYYY-MM-DD").
6. **Validate:** this skill's validator clean on the project; its test command green; its layering and layer-context checks run, and pass except for the violations step 3 queued as architecture Tasks — kept visible, never hidden: in the check's baseline allow-list (each entry naming its item's Jira key, which may only shrink; [enforcement.md](enforcement.md) → Adopt mode) when the project keeps one, and named in the report either way. A check the project lacks is written and proven as step 4 of SKILL.md says, in report mode while its violations are queued. Commit per the project's rules, staging only the update's paths (a file another session also edits is staged hunk by hunk).
7. **Report:** the inventory's before and after, every aspect still lagging and why (the user's call, a ticket queued), the deliberate divergences kept, the commits.

## Bringing a markdown backlog over to Jira

A project constructed before the queue moved to Jira keeps its backlog as markdown: `backlog/<app>/README.md` indexes, one ticket file per item, and an overview at `backlog/README.md`. `update` brings it over in two halves — **migrate**, then **retire the markdown** — and the second half **deletes files, so it needs the user's go-ahead of its own**, asked after the migration has been read back, never assumed from the update's first yes.

1. **Gather the target.** Ask the user for the Jira site and the space key. The space must exist: creating a Jira space is the user's to do. Confirm the Atlassian server reaches it; if it does not, stop and say so.
2. **Migrate with the `backlog-to-jira` skill.** It reads the ticket files, plans the issues (a free dry run), and creates them on the user's go-ahead in the scheme's shape: one epic per release, titled by the version alone, its description telling each former track's story; one standing `Maintenance: <Application>` epic per application, holding the standing tables' items; plain summaries; the labels, "Blocks" links, rank and attachments; each item carrying the id it had in the markdown as a `backlog-<old-id>` label. It ends with a read-back and an old id → Jira key table, and it hands the repository half to this mode. If that skill is not installed, say so and stop: a hand migration of a whole backlog is not improvised. A project whose backlog was already migrated (the user says so, or the space holds its items) skips to step 3.
3. **Check the migrated queue against the scheme before anything is deleted**, reading Jira, not the migration's report: the same count of pending items as the markdown held, each under a release's epic or its application's maintenance epic; every maintenance epic present, even an empty one; summaries plain; `queue-<app>` on every item, `fix-v<x.y.z>` mirroring its epic (none under maintenance), `needs-decision` exactly where the Open questions hold a `[user]` row; every description whole and in the panel layout (`expand: "renderedFields"`), with an attachment wherever its Evidence was trimmed (after the files go, that attachment is the only copy). An epic left over from an older migration shape (one per track) with no children is closed with a comment, on the user's word, never deleted. Anything that does not match is fixed in Jira first, as writes the user has seen listed.
4. **Retire the markdown — on the user's go-ahead**, naming what will be deleted and how many files:
   - delete every ticket file, every per-application index and the overview (`git rm`; history keeps them);
   - write the queue page at `backlog/README.md` from [assets/backlog/README.md](../assets/backlog/README.md), dating the move and keeping the two migration label rows;
   - repoint the docs: the router (the `backlog/` row, the Backlog column, the work-queue fact), every contributor guide (the docs table, **Where new work is written down**, **Working a backlog item**, **Documentation and status**), each ROADMAP (pending lines name Jira keys, taken from the migration's old id → key table; no status, gate or order), SPEC, MILESTONES and ADR intros that link an index, and every other link into `backlog/<app>/`. Shipped history that cites an old id stays as written: the `backlog-<old-id>` label finds it;
   - rewrite the lifecycle skills to their Jira contracts ([lifecycle-skills.md](lifecycle-skills.md));
   - **fix what read an index.** Grep the code, tests, scripts and CI configuration for the backlog path. A test that parsed an index, a script that listed its rows, a CI change-list or path filter that named `backlog/<app>/` (e.g. an application's test that read its index, and a pipeline's "what changed" list) each fail or go stale when the files leave: change them in the same pass, and run them.
5. **Validate:** the validator reports the Jira scheme (`backlog: the queue is Jira`) and ALL CLEAN — its link check is what catches a leftover link into a deleted path; the test command and the pipeline's local rehearsal pass; `backlog/` holds its queue page and nothing else.
6. **Record it:** the date and "the user's call" on the queue page, in the router's fact and in the process guide; a MILESTONES entry where the project records process changes.

## `sync` — bring a project's refinements into the skill

`sync` edits a global skill that may not be under version control, so it is the most careful mode.

1. **Back up the skill first:** copy the whole skill folder to a dated folder in the scratchpad (or wherever the user says), and say where. Nothing in the skill changes before the copy exists.
2. **Ground in the source project:** the path in the arguments, or the current repository. A project this skill never constructed (no documentation router) can still teach it something — a skill, a check, a format — but say so first and sync only the pieces the user names. Read its router, its process guide (working process, Superpowers, dev channel, documentation-and-status), its queue page, a few of its Jira tickets (read with the Atlassian MCP server; if it cannot be reached, say so and sync only what the documents show), its lifecycle skills and its validator use — then run the inventory.
3. **Classify every difference**, one row each, with its evidence (the project's text and `file:line`, the skill's text and path):
   - **Generic refinement** — a rule, a section, a check or a step that would serve any project built this way (a ticket format, a label, a "claim it first" rule, a validation check). **Port it.**
   - **Project-specific** — the project's names, products, Jira site, space key, issue keys, tools, platforms, domain rules, people. **Leave it.** A generic rule found inside project-specific wording is ported in generic words.
   - **The project lags the skill** — not sync's job; list it and suggest `update` in that project.
   - **Conflict or unclear** — the project and the skill disagree and either could be right. **Ask** (AskUserQuestion, plain language, the recommendation first).
4. **Show the classification and get a yes** on what to port, before editing.
5. **Watch the skill fail first.** Give a fresh agent only the skill and a realistic scenario (a new two-application project), and ask questions whose right answers are exactly the refinements being ported ("what does a backlog item look like?", "how does an agent find what is being built, and what is next?"). Record where it answers from the old spec. This is the baseline the change must fix.
6. **Port, generically:**
   - the references (the rule and its reason), the templates in `assets/` (the shape a project gets), the lifecycle contracts (the steps a skill runs), SKILL.md (the steps, the facts to gather, the operating principles), and the validator where the rule is mechanical;
   - the ticket format (the panel table, the HTML skeleton and its rules) lives in two places (docs-system.md and `assets/backlog/README.md`): change both together;
   - no project's name, product, Jira site, space key, issue key, tool, path or domain rule in the skill, except as an illustrative example clearly marked "e.g.";
   - a validator change is proven both ways: the source project still validates clean, and a copy of it (or a small fixture) with each new rule violated on purpose fails naming each violation.
7. **Check it took:** the same fresh-agent questions, now answered from the new spec; then an independent consistency review of the whole skill (stale wording, the two ticket templates disagreeing, a template's links not resolving from where it is written, placeholders never explained, the validator's docstring against its code). Fix and re-check until clean.
8. **Report:** what was ported (each with its source evidence), what was left as project-specific, what the project lags (for an `update` there), the questions asked and their answers, where the backup is, and **where the skill now goes beyond the source project** — offer to bring the project in line, since the skill and its source should not drift apart.
