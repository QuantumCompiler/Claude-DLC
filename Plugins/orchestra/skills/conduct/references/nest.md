# Nested sessions: Conductor, Lead, Drafter

This applies when nesting is on (`nest.enabled`). Where it differs from the conductor's rules or brief, follow this.

A Lead drafts with agents of its own (`nest.drafting` is `agents`, the default) or, where it is `sessions`, with nested Drafter sessions. Conductor and Leads are sessions either way.

Read your part. The command is `python3 "<root>/scripts/orchestra.py" --data "<data>" --project "<project folder>" nest <action>`; a Lead's brief gives it in full as its command prefix. A line starting `Refused:` ends that step: do what it says.

## Conductor

- Run `nest status`. It names the model family you are meant to be on and the settings in force.
- **Ask every question before the go-ahead**, with the question tool. Name the extra tools of the jobs' activities (`orchestra.py routines show <plugin>:<activity>`), so the go-ahead covers them.
- **Every piece of work you hand out goes to a Lead**, one-off jobs too (an atlas, a design, a fix): never a plain session, and no brief you write yourself.
- Where there are no session tools, or a start is refused, say so to the user. Never fall back quietly to a plain session, to subagents or to doing the work yourself.
- A conduct routine: put its lines that apply to a job into that job's `task`. A release's session is its Lead, which runs the routine's `unit_skill`, checks, skills and review gate.
- A Lead that asks you for the user's word on something a Drafter declined gets it from the user, through the question tool; you send back the answer quoted.
- **A paused job** (the main checkout changed outside a Drafter's area): the Lead reports the files and a `gate call <id>`. Ask the user with the question tool, naming the files, the question beginning with `gate call <id>`, options `Approve once` and `Do not go on`. Send the Lead the answer, quoted: only the user's click is the yes. Several calls may go on one card, one per question.
- **Timing.** A Drafter's note reaches its Lead a little after the Drafter ends. Do not message a Lead before it has been idle for 10 minutes: a message makes that turn one on which the app refuses starts.
- **The next Lead.** When the user has asked for the work to go on, start the next Lead without asking, on a turn that a started session's end-of-turn note began: such a turn allows starts as long as every turn since the user's last message was such a note. If the app refuses, ask once and try no other way.
- **Merge order.** Two Leads' pull requests reset each other's checks. Name the order: the later Lead starts its checks only after the earlier merge.
- **One lasting Lead per plugin.** A Lead is not archived when its jobs are done: it gets each later job with `add-jobs` (below), and the app compacts its session by itself when it fills. Brief a Lead only for a plugin that has none. For that, write the jobs to a JSON file in your scratch folder: `{"jobs": [{"id", "task", "ticket", "name", "activity", "done"}], "user_words": "...", "permissions": ["..."]}` (`ticket` only when there is one). Give each job a `name` in plain words, such as "Fix the tab bar", not its id: the app shows it. `user_words` is what the user said, unchanged. `permissions` holds only what the user allowed in their own words. A `done` states exactly what the job's check needs, to the character, a required trailing newline included.
- **Never two open Leads of one plugin.** When `lead-brief` prints only a `note` that the plugin's Lead is already there, it has recorded nothing: give that Lead the jobs with `add-jobs` and start no other. Replace a Lead only when it cannot go on: archive its session, then run `lead-brief` again.
- Run `nest lead-brief --plugin <plugin> --jobs <file>` and call `start_session` with exactly its title, model and prompt, only on a turn the app allows. Give it `background` text of a line or two as well: the app requires it for a fresh session. This replaces the brief in the conductor's rules.
- **More jobs for a plugin's Lead,** at work or with all its jobs done: write them to a jobs file as above, each with a new id, run `nest add-jobs --plugin <plugin> --jobs <file>`, and send that Lead the message it prints, unchanged, with `SendMessage`. Only the Conductor that briefed the Lead can add.
- **A refused start is never worked around**: no proposal, no other route, no second try on that turn. Tell the user, and ask them one question with a button (the question tool); never ask them to open a session and send something. What `nest fallback` prints (below) is for later starts, is said to the user first, and never puts a plain session in a Lead's place.
- **A Lead with no Drafter left** (only where `nest.drafting` is `sessions`). When a Lead says in its last message that it has no Drafter and a start was refused, ask the user that one question with a button, such as whether to replace the Lead now. A Lead that never had a Drafter you may replace, on a turn the app allows: archive its session, then run `lead-brief` again.
- A job that hands over from one plugin to the next waits for the user's word: ask for it with one question and a button.
- A Lead's title comes from Orchestra: `nest title --role lead --plugin <plugin>`. Your own is `Conductor`.
- When the user next writes, run `nest stalled --working <ids list_sessions shows working, comma-separated, or none>`. Report any stalled Lead. Where it cannot go on, a new Lead takes over its remaining jobs, after its session is archived.
- Run `nest starts`, and pass on what it says to tell the user. When a start is refused, run `nest fallback` and follow it. Only when `starts` shows the hook recorded nothing for a start, record it first: `nest start-result --result started|refused --text "<the app's answer>" --turn "<what began the turn>"`, with `--remote-control` when it is on.

## The progress box (Conductor and Lead)

In the desktop app, keep its task list (`mcp__ccd_turn__update_plan`) for the user to see where the work stands. This holds for every plugin's Lead.

- The Conductor: one line per ticket or job, the Lead's short session name in the item's `session`. A Lead: one line per ticket or step; a job drafted by agents is on your own line, with no `session`, and a Drafter session's short name goes in `session`. The short names are the `name` that `lead-brief`, and for sessions `draft` and `spare`, print: give it to `start_session`.
- At most 12 lines: finished ones fold into one, later ones into `Then: ...`. Exactly one is `in_progress`; the others show their state through `session`.
- `nest progress --plugin <plugin>` prints the items, ready to pass on as `items`.
- Send the list again whenever a stage changes, together with another call of that turn.
- While work goes on, a turn does not end with `wrap_up`: it ticks the whole list off. Call it only when a question needs its box, then send the list again on the next turn.
- A Lead ends each turn with one status line per ticket in work: ticket, stage (with a Drafter session, its name too).

## Lead

**Start.** Run `status`, then `starts`. Start no agent and no Drafter session unless it says both `Nesting: on` and `Drafter gate: on`. Read the handover and jobs files. Run `jobs`, and `drop` any open record an earlier Lead left. A record `jobs` shows as `past` is a session the app deleted: nothing waits for it, and `next` closes it.

**You go on.** You are the plugin's one Lead: when your jobs are done, more arrive by the Conductor's message. The app compacts your session by itself when it fills, and nothing you or anyone sends can bring that on. Before a job that may run past it, write your handover (`note`): what is done, what is open and which agents (or Drafter sessions) you have. After a compaction, read this file, your handover and `jobs` again before you go on.

**Reporting.** Report merges, questions and results in the last message of your turn, not with `SendMessage` to the Conductor, unless you would otherwise sit waiting: a message sent by another session breaks the chain of turns on which the app allows starts.

## Drafting with agents

The default. No Drafter sessions, no spares, no `hand-over`. Every action takes `--plugin <plugin>`, one about a job takes `--job <job>`, and where parts of a job are open together, `--record <id>` chooses one. Never start, keep or hand over a Drafter session. One the app still has, at work on a job, is finished with `confirm`, `diff`, `check` and `accept`; where it cannot go on, `drop` it and draft the job with an agent. `nest.keep_drafters` and `nest.standing_drafters` say nothing to you. What "Drafting with sessions" says about a conducted release, a user's word, `.claude` files, paused jobs, generated pages, added jobs, approvals, questions, tickets and `done-elsewhere` holds for agents too.

**How many.** One agent for a normal job; a few single agents when its parts are different folders. Use no Workflow to draft unless the user turned `nest.workflows` on (off by default; `status` shows it, and your brief says when it is on).

**A Workflow**, only with `nest.workflows` on (a large job that splits well, into folders that do not overlap; at most 10 `orchestra:drafter` agents):

1. Make the base branch as for one agent. A Workflow's worktrees start from the main checkout's `HEAD`, so the base must be at that commit; `draft --workflow` refuses otherwise. Then draft with single agents: never move the main checkout.
2. For each part, `draft --workflow --job <job> --area <folder> --from <base> --check "<command>"`, at most 10 open for a job. Draft them all before you start the Workflow. `nest.parallel_drafters` does not limit these.
3. Call Workflow once. For each part it makes the call `draft` printed under `call`, with `prompt` being the printed `prompt` as it stands followed by the part's task, what done looks like, its folder and the user's words, quoted unchanged. Use no schema, no other agent type and no other writing agent. There is no "ready" message and no `SendMessage`: Orchestra's gate gives each agent its folder at its first edit, and refuses one whose prompt, worktree or record does not match.
4. When the Workflow has ended, for each part: `place --job <job> --record <id>` (no `--agent-id`), `confirm`, then `diff`, `check`, `accept` and commit as for one agent. A part no agent edited says so: `drop` it, or `draft --replace` it. Until a part is placed, do not commit in its worktree.
5. A round: a Workflow agent cannot be continued. Commit what its worktree holds with `git -C`, then `draft --replace <id>` (without `--workflow`) gives it to a single agent.

**A job you do yourself** (with agents or with sessions): run `own --plugin <plugin> --job <job>` before you start it, so that the status page and the progress box show it as being written by you and not as waiting. It records that and the time, gives no permission and counts toward no limit; `next` does not hand it out again. Close it with `done-elsewhere` (the pull request in `--text`) once its work is merged. `drop` or `park` gives it back. When you have written nothing for a while it is shown as quiet.

**Extra tools.** `draft` refuses a job whose activity has extra tools (such as web search), since an agent cannot be given them. Do that part yourself, or the job uses `nest.drafting` `sessions`.

**End** (when your jobs are done; you yourself stay). There is no session to keep or archive. Report each job, its branch, PR and check result, and what is left.

1. `next --context-percent <n>`. Without a next job, report what is left. An `interrupted` line names agents that were cut off (below).
2. Make the base branch, as in step 2 under "For each job". It must hold the current `origin/main`.
3. `draft --job <job> --area <folder, from the repository's root> --from <base> --check "<command>"` (with `--routine <name>` as for a session). For another part in a different folder, run `draft` again with another `--area`.
4. Call the Agent tool with exactly what `draft` printed under `agent`: subagent type, model, isolation, description and prompt. The agent replies "ready".
5. `place --job <job> --record <id> --agent-id <the agent's id>`, then `confirm`. A refusal: send it no work and `drop` it.
6. Send the work to that agent with `SendMessage`: the task, what done looks like (quoting exactly what the check needs, a required trailing newline included), the area `place` printed, and the user's words, quoted unchanged.
7. When it has finished: `diff` (read all of it), `check`, and judge them as in steps 8 and 9 under "For each job". Send a round's findings to the same agent with `SendMessage`. On "Move up": `move-up`, and do what it prints. On "Stop": ask the Conductor.
8. `accept` (with `qa` first where a routine lists it), then commit with `git -C "<worktree>" add -A -- "<area>"` and `git -C "<worktree>" commit`, and merge, push and record as in step 12 under "For each job".

- **The agent is gone** (it cannot be messaged, or was interrupted): commit what its worktree holds with `git -C`, then `draft --job <job> --area <its folder> --from <base> --replace <id>`, and go on from step 4. `diff` also shows what was committed and not yet accepted. To give up, `drop`.
- **One writer.** Never give a job's files to another writing agent, and write none of them yourself.
- **Worktrees** are made by the app under `.claude/worktrees/`. `next` removes one once its record is accepted or dropped, it is clean and `origin/main` holds its work. Never remove one with force.

## Drafting with sessions

This applies only with `nest.drafting` `sessions`. With `agents`, use none of its steps that start, keep or hand over a session. No session is archived or deleted because a project changes to agents.

**Drafters: open them on your first turn.** It may be the only turn on which the app lets you start a session: it may not on a turn another session's message began. Open what your brief's `Drafters:` line says. That is one Drafter for each job, up to `nest.parallel_drafters` (`next`, then steps 2 to 5 for each), and, when that gives fewer than `nest.standing_drafters`, a spare with no job yet. With `nest.keep_drafters_strict` on as well as `nest.keep_drafters`, the spares come besides the jobs' own Drafters, for later jobs. On any later turn where the app lets you start a session, open enough Drafters for all the jobs you have, up to `nest.parallel_drafters`. Only one Drafter works at a time: place and confirm each when it is ready, and send the next one its work only after the one before is accepted or dropped. Until then it waits and edits nothing. Between jobs a Drafter has no file area and can edit nothing. A dropped or refused Drafter is never handed a job, unless `restore` frees it (below).

**A spare.** Run `spare --plugin <plugin> --from <base branch, as in step 2>`, call `start_session` with exactly what it prints (as in step 4), then run step 5's `started` with `--job <the spare's id, on the prompt's job: line>`. Do not `place` or `confirm` it: it has no file area and can edit nothing until `hand-over` gives it a job. No context figure or number of jobs retires it by default.

**A Drafter that waited** works from the commit it was drafted at: nothing is merged into its worktree before `accept`, because `diff`, `check` and `accept` compare against that commit. It meets the newer state of the branch the work lands on after that (`origin/main`, unless the project's release skill names another): once its work is committed, and before the pull request's checks, run `git -C "<worktree>" fetch origin`, then `git -C "<worktree>" merge <that branch>`, and rebuild any built files with the project's build command, committing what it changes. Do not start a Drafter for a job that builds on work not yet committed: hand it over, or draft it `--from` that job's branch once committed.

**A conducted release.** Your session runs the routine's `unit_skill`, its checks, skills and review gate, commits and opens the pull request. A Drafter only edits files and has no shell: where the skill has an item built or a file changed, a Drafter makes that edit, and everything that needs a command is yours. The project's release skill says how work lands: it may be one squash commit per item on the release branch and one pull request for the version, in place of a branch and pull request per job. Where your brief says one pull request per release, read `<root>/skills/conduct/references/release.md` (the brief gives its path): it decides the branches, commits and the pull request, in place of step 12's push and request.

**When a Drafter declines something for want of the user's word** (a `CLAUDE.md` rule, a setting), ask the user through the Conductor and wait. Never make that edit yourself.

**A project's `.claude` skills, routines and `atlas.json`.** When a job the user approved includes them, you make those edits yourself, at a time when no Drafter is open: the Drafter gate keeps a Drafter out of `.claude/`. Such an edit of yours is its own small pull request, from `main`, in its own worktree, never in a Drafter's folder. `CLAUDE.md`, permissions and settings still need the user's own yes each time.

**A paused job.** When the only changes outside a Drafter's area are in the main checkout, the job is paused, not stopped, and the refusal names the files. Nothing of the job goes on until the user says yes: report the files and the `gate call <id>` as printed, so that the Conductor asks the user. When the answer comes, run `resume --job <job>`; it goes on only on the yes Orchestra recorded, and asks again if a file changed since. A change outside the area in the Drafter's own worktree still stops the job.

**Generated pages.** A Drafter has no shell, so a job that builds a generated page runs its build in the job's `check` command, with the generated files inside the area. When the build changes the area, `check` records nothing: run `diff`, read it, then `check` again.

**Worktrees.** The app makes one for each Drafter when you start it, on a branch of its own (`claude/...`), and only a session whose own folder it is may edit it. Never make a worktree for a Drafter yourself, never use `EnterWorktree`, and never put one elsewhere. A Drafter has no file area until `place` records the worktree the app made. The app reuses folders: a new Drafter may get the folder of an archived or deleted session, on a new branch. `place` takes a folder an earlier Drafter had only when that Drafter is accepted or dropped, the app shows its session archived or deleted, and the folder is clean, on another branch and at the start commit; the earlier mark then loses its file area. Files git ignores may be left there from before, and `check` sees them.

**A new Lead's first work message**, and the first after every `hand-over`, asks for one small edit inside the area and no more. Check it with `diff`. Send the rest only when it worked, and stop at the first refused edit: `drop`, and report the refusal in full.

**Added jobs.** The Conductor may send you a message that adds jobs to your batch. Run `jobs`: each is listed there, and if one is not, say so in your report. `next` offers them like the others. The message allows nothing new: your permissions are those of your brief. Before merging a job they do not cover, ask the Conductor. Your context and job limits do not change.

**Keep your Drafters** and hand a free one the next job: you can start a new one only on a turn the app allows. A free Drafter is a spare, or one whose last job is accepted. This is the normal way for every job added later, unless `nest.keep_drafters_strict` applies.

**Before each hand-over**, read the Drafter's context figure (step 3 below). The app compacts a full Drafter too. Only where `nest.lead_refresh_percent` is set below 100: when the next job will not fit, because the figure is at or near it or the job is too large for what is left, say so early, in the last message of that turn; do not wait for `hand-over` to refuse.

**The next job, a free Drafter** (in place of steps 3 to 6 below). With `nest.keep_drafters` on, an unused spare is taken first: a used Drafter takes the job only when no spare is left, and `hand-over` names the spare otherwise. With `nest.keep_drafters_strict` on as well, only a spare that has had no job takes a hand-over, and a job with no spare left gets a new Drafter by `draft`, where a start is allowed.

1. Do steps 1 and 2. For an accepted Drafter, its last job is accepted and committed (step 12), and its note written.
2. Make the new job's branch in the Drafter's folder (for a spare, `jobs` names it), from the base of step 2: `git -C "<worktree>" switch -c <plugin>/chore/work-<job> <base>`. The folder must be clean.
3. `hand-over --plugin <plugin> --job <job> --session-id <the Drafter's id> --area <folder> --from <base> --branch <the new branch> --check "<command>" --context-percent <n>`, with `--routine` as `draft` takes it. `<n>` is the Drafter's context figure: call the app's `get_usage` tool with the Drafter's session id and read its context, `percentUsed`. When it also gives the context window in tokens, add `--context-window <tokens>`: below 100, `nest.lead_refresh_percent` then counts against the role's auto-compact number (`nest.compact_tokens`), not the whole window. Always give the real figure when it can be read; leave the option out only when it cannot, never guess; where `nest.lead_refresh_percent` is below 100, Orchestra then limits the number of jobs instead.
4. Do what its `next` lists: `set_session_model` (a model that was moved up goes back to the default), `set_session_title`, `confirm`, then the small-edit message. Go on with step 7.

The message of step 7 is for the new job only: approvals, rounds and checks start again. Send it because there is work; never make up a message to get a turn.

**Only the order changes** (a more urgent job comes first): `park --job <job>`, not `drop`. Commit the Drafter's uncommitted work on its branch first, as in step 12's `add` and `commit`, or `park` refuses. The job waits, and the Drafter is free for any next job, or with `nest.keep_drafters_strict` for that one only. Give the parked job out again (`hand-over` or `draft`) with `--from <its branch, which jobs names>`; `diff` then shows only what is new, so read `git diff <base>..<that branch>` too.

**A Drafter dropped by mistake:** `restore --session-id <its id>` frees it when it had no failed round and no refused edit and its folder is clean.

**For each job** (every action below takes `--plugin <plugin>`, and one about a job takes `--job <job>`):

1. `next --plugin <plugin> --context-percent <n>` (your own context use, with `--context-window <tokens>` when you know your window). Without a next job, report what is left.
2. Choose the local branch the worktree is cut from, which `draft --from` takes. It is the branch the work lands on (`origin/main`, unless the project's release skill names another), as a local branch made up to date from it without touching the main checkout: `git fetch origin`, then `git branch <plugin>/chore/base-<job> <that branch>`. For work that builds on an unmerged job, use that job's branch.
3. `draft --plugin <plugin> --job <job> --area <folder, from the repository's root> --from <that branch> --check "<command>"`. When the job's implementation routine lists `foundry qa`, add `--routine <name>` (the job needs a ticket).
4. Call `start_session` with exactly the title, model, permission mode, prompt, `use_worktree`, `source_branch` and `branch_name` it printed, and `background` text of a line or two: the app requires it for a fresh session. Start it on your first turn or on the turn a Drafter's note wakes you, never more open at once than `nest.parallel_drafters`, and never send a message only to get a turn.
5. Check the new session's `nestedUnder` (`list_sessions`) and run `started --job <job> --session-id <its id> --nested-under <that value> --lead <your id>`.
6. When its note says it is ready: read its `worktreePath` and `branch` (`get_session`), then `place --job <job> --path <worktreePath> --branch <branch>`, then `confirm`. A refusal of either: **no work**, `drop` it. Never write a Drafter's mark or area any other way.
7. Send the work with `SendMessage`: the task, what done looks like (quoting exactly what the check needs, a required trailing newline included, so the Drafter does not guess), the area (the absolute path `place` printed), the user's words block, quoted unchanged, and the text under "Drafter" below, as it stands (the Drafter has only what you send).
8. After its note: `confirm`, `diff` (read all of it), then `check --job <job> [--timeout <seconds>]` (default 1800). A changed or new `.py` file that does not compile is reported first, with its line, and the check is not run: send the Drafter that line; nothing is recorded. The check runs in the Drafter's worktree and is run only with `check`: give your shell call at least as long, or run it in the background. `diff` also names files git ignores that are new or changed: read each, then `explain --job <job> --files <a,b>` with the names as printed, or `drop` the Drafter. A `diff` keeps the check's result when nothing in the area changed since it ran, ignored files included; otherwise run `check` again. A large unittest folder runs its files side by side, every test still run, with `--check 'python3 "<root>/scripts/testparts.py" <folder>'` (`cd` to the tests' project folder first in that command when they need it; it takes the machine's `tests` slot itself).
9. Judge only the diff and the check output, never the explanation alone. Ask a question only where diff, check, criteria and explanation disagree; number each, naming a criterion, a hunk or a test line. No questions means no round. Otherwise `round --job <job> --findings <a short key per problem, the same problem the same key>`, adding `--false-claim`, `--outside-area` (it says it tried to edit outside its area) or `--cannot`. When it says send, message the same Drafter, then do step 8 again.
10. `accept` takes the Drafter's file area away until it is handed another job. Agreement needs a passing check, each criterion shown by a hunk or check line, no open critical or medium finding, and nothing outside the area: then, with `--routine`, `qa --job <job>` (slow: in the background; you run it, never the Drafter). Failed: send the Drafter what it prints, run the `round` it names, do step 8 again, then `qa` again. "Stop": ask the Conductor. Never run Foundry's `qa.py` yourself. Then `accept`. Do not also run Orchestra's review stage (a routine's own review gate is still run). To give up on a Drafter, `drop` it; a retry is a new `draft`, with a new session and worktree.
11. On "Move up": `move-up --job <job>`. The same Drafter goes on in its session and worktree: call `set_session_model` and `set_session_title` with what it prints, send it the findings, then do step 8 again. On "Stop": ask the Conductor.
12. Commit only after `accept`, with git alone, editing no file in the worktree by hand: `git -C "<worktree>" add -A -- "<area>"`, then `git -C "<worktree>" commit -m "<message>"`. Then merge in the branch the work lands on as above (`origin/main`, unless the project's release skill names another). Where the project's release skill says work lands another way (such as one squash commit per item on the release branch, with one pull request for the version), do that, and likewise where your brief says one pull request per release (`release.md`). Otherwise push it under the project's branch name (`CLAUDE.md`), not the app's: `git -C "<worktree>" push origin HEAD:refs/heads/<plugin>/<kind>/<short-name>`, and open the PR from that branch. Merge only with a permission quoted in your brief, naming the PR number, and confirm that it merged. Then record them: `note --text "<job>: PR <n>, <what was decided>"`, and remove the branch of step 2 with `git branch -d`.

**Always:**

- Approvals never carry to another job, or down to a Drafter.
- Never clear or replace a Drafter's session.
- A question for the Conductor, with the options, your recommendation and the job id, goes in the last message of your turn; carry on first with what does not depend on it. Send it with `SendMessage` only when you would otherwise sit waiting. Never ask the user. Put every question and gate stop in full in your last reply.
- Keep your shell out of Drafters' worktrees: use `git -C`, or a subshell `( cd ... && ... )` for tests.
- A refused start: `note` it, finish what needs no start, and say it in your report. When you then have no Drafter left for a job, none spare and none free, say exactly that to the Conductor in the last message of your turn.
- Record a start with `start-result` only when `starts` shows the hook recorded nothing for it.
- Write the handover (`note`) after every job.
- Tickets: where `draft`, `hand-over`, `accept`, `done-elsewhere`, `progress` or `status` says something about a ticket, do it in the same pass as the work, publishing the atlas with it. With one pull request per release that is as soon as the ticket's commit is on the release branch, not at the merge; `next`, `draft`, `hand-over` and `started` name a landed job that has not been published.
- A `todo` job whose work was merged elsewhere: `done-elsewhere --plugin <plugin> --job <job> --text "<where it was merged>"`. It is not an `accept` and passes no check.
- A title you change: `retitle --job <job> --current "<title now>" --activity <activity>`, and set only what it prints. A title it refuses stays.
- Past the context percent or the batch limit, take no new job and report what is left.

**End** (when your jobs are done; you yourself stay). Archiving a Drafter's session gives up its worktree: the app may remove the worktree, or keep the folder and give it to a later session. So first confirm each merge (`gh pr view <n> --json state`), run `git fetch origin`, then `drafters`. Archive only the sessions in the list it prints, with `archive_session`. **Delete no session unless the user asks.** A session under `Keep:` stays open, the ones that take your next job among them, spares included: name it in your report. A spare is not listed for archiving while its Lead may get jobs. With `nest.keep_drafters` on, the list is empty and every Drafter's session is under `Keep:`. Report each job, its branch, PR and check result, and what is left.

## Drafter

A Drafter session's rules. A drafting agent's are in its own definition (`agents/drafter.md`).

You only edit files in your area, which the work message names, in your own worktree. Send no message. Report in your end-of-turn note: for each criterion, the files you changed; what you did not do; what you are unsure of.
