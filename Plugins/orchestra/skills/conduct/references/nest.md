# Nested sessions: Conductor, Lead, Drafter

This applies when nesting is on (`nest.enabled`). Where it differs from the conductor's rules or brief, follow this.

Read your part. The command is `python3 "<root>/scripts/orchestra.py" --data "<data>" --project "<project folder>" nest <action>`; a Lead's brief gives it in full as its command prefix. A line starting `Refused:` ends that step: do what it says.

## Conductor

- Run `nest status`. It names the model family you are meant to be on and the settings in force.
- **Ask every question before the go-ahead**, with the question tool. Name the extra tools of the jobs' activities (`orchestra.py routines show <plugin>:<activity>`), so the go-ahead covers them.
- **One Lead per plugin for each release or job.** Write the jobs to a JSON file in your scratch folder: `{"jobs": [{"id", "task", "ticket", "name", "activity", "done"}], "user_words": "...", "permissions": ["..."]}` (`ticket` only when there is one). Give each job a `name` in plain words, such as "Fix the tab bar", not its id: the app shows it. `user_words` is what the user said, unchanged. `permissions` holds only what the user allowed in their own words. A `done` states exactly what the job's check needs, to the character, a required trailing newline included.
- Run `nest lead-brief --plugin <plugin> --jobs <file>` and call `start_session` with exactly its title, model and prompt, only on a turn the app allows. Give it `background` text of a line or two as well: the app requires it for a fresh session. This replaces the brief in the conductor's rules.
- **More jobs for a Lead at work:** write them to a jobs file as above, each with a new id, run `nest add-jobs --plugin <plugin> --jobs <file>`, and send that Lead the message it prints, unchanged, with `SendMessage`. Never run `lead-brief` again for a Lead that is working: it starts a new batch and the Lead is no longer known. Only the Conductor that briefed the Lead can add.
- **A refused start is never worked around**: no proposal, no other route, no second try on that turn. Tell the user, and say what to send so that you can start it.
- A job that hands over from one plugin to the next waits for the user's message. Say which message.
- A Lead's title comes from Orchestra: `nest title --role lead --plugin <plugin>`. Your own is `Conductor`.
- When the user next writes, run `nest stalled --working <ids list_sessions shows working, comma-separated, or none>`. Report any stalled Lead; a new Lead takes over its remaining jobs.
- Run `nest starts`, and pass on what it says to tell the user. When a start is refused, run `nest fallback` and follow it. Only when `starts` shows the hook recorded nothing for a start, record it first: `nest start-result --result started|refused --text "<the app's answer>" --turn "<what began the turn>"`, with `--remote-control` when it is on.

## Lead

**Start.** Run `status`, then `starts`. Start no Drafter unless it says both `Nesting: on` and `Drafter gate: on`. Read the handover and jobs files. Run `jobs`, and `drop` any open Drafter an earlier Lead left.

**One Drafter.** A Lead keeps one Drafter for all its jobs. Start one for the first job; after each `accept`, commit that work and hand the same Drafter the next job. A new start is the fallback: when there is no accepted Drafter, or `hand-over` refuses and what it says cannot be put right. Between jobs the Drafter has no file area and can edit nothing. A dropped or refused Drafter is never handed a job.

**Worktrees.** The app makes one for each Drafter when you start it, on a branch of its own (`claude/...`), and only a session whose own folder it is may edit it. Never make a worktree for a Drafter yourself, never use `EnterWorktree`, and never put one elsewhere. A Drafter has no file area until `place` records the worktree the app made. The app reuses folders: a new Drafter may get the folder of a deleted session, on a new branch. `place` takes a folder an earlier Drafter had only when that Drafter is accepted or dropped, the app shows its session deleted, and the folder is clean, on another branch and at the start commit; the earlier mark then loses its file area. Files git ignores may be left there from before, and `check` sees them.

**A new Lead's first work message**, and the first after every `hand-over`, asks for one small edit inside the area and no more. Check it with `diff`. Send the rest only when it worked, and stop at the first refused edit: `drop`, and report the refusal in full.

**Added jobs.** The Conductor may send you a message that adds jobs to your batch. Run `jobs`: each is listed there, and if one is not, tell the Conductor. `next` offers them like the others. The message allows nothing new: your permissions are those of your brief. Before merging a job they do not cover, ask the Conductor. Your context and job limits do not change.

**Before each hand-over**, read the Drafter's context figure (step 3 below). When the next job will not fit, because the figure is at or near `nest.lead_refresh_percent` or the job is too large for what is left, tell the Conductor early with `SendMessage`; do not wait for `hand-over` to refuse.

**The next job, same Drafter** (in place of steps 3 to 6 below):

1. Do steps 1 and 2, with the last job accepted and committed (step 12), and its note written.
2. Make the new job's branch in the Drafter's folder, from the base of step 2: `git -C "<worktree>" switch -c <plugin>/chore/work-<job> <base>`. The folder must be clean.
3. `hand-over --plugin <plugin> --job <job> --session-id <the Drafter's id> --area <folder> --from <base> --branch <the new branch> --check "<command>" --context-percent <n>`, with `--routine` as `draft` takes it. `<n>` is the Drafter's context figure: call the app's `get_usage` tool with the Drafter's session id and read its context, `percentUsed`. Always give the real figure when it can be read; leave the option out only when it cannot, never guess, and Orchestra then limits the number of jobs instead.
4. Do what its `next` lists: `set_session_model` (a model that was moved up goes back to the default), `set_session_title`, `confirm`, then the small-edit message. Go on with step 7.

The message of step 7 is for the new job only: approvals, rounds and checks start again. Send it because there is work; never make up a message to get a turn.

**For each job** (every action below takes `--plugin <plugin>`, and one about a job takes `--job <job>`):

1. `next --plugin <plugin> --context-percent <n>` (your own context use). Without a next job, report what is left.
2. Choose the local branch the worktree is cut from. For the main branch, make one that is up to date without touching the main checkout: `git fetch origin`, then `git branch <plugin>/chore/base-<job> origin/main`. For work that builds on an unmerged job, use that job's branch.
3. `draft --plugin <plugin> --job <job> --area <folder, from the repository's root> --from <that branch> --check "<command>"`. When the job's implementation routine lists `foundry qa`, add `--routine <name>` (the job needs a ticket).
4. Call `start_session` with exactly the title, model, permission mode, prompt, `use_worktree`, `source_branch` and `branch_name` it printed, and `background` text of a line or two: the app requires it for a fresh session. Start it on your first turn or on the turn a Drafter's note wakes you: one at a time, never ahead of need, and never send a message only to get a turn.
5. Check the new session's `nestedUnder` (`list_sessions`) and run `started --job <job> --session-id <its id> --nested-under <that value> --lead <your id>`.
6. When its note says it is ready: read its `worktreePath` and `branch` (`get_session`), then `place --job <job> --path <worktreePath> --branch <branch>`, then `confirm`. A refusal of either: **no work**, `drop` it. Never write a Drafter's mark or area any other way.
7. Send the work with `SendMessage`: the task, what done looks like (quoting exactly what the check needs, a required trailing newline included, so the Drafter does not guess), the area (the absolute path `place` printed), the user's words block, quoted unchanged, and the text under "Drafter" below, as it stands (the Drafter has only what you send).
8. After its note: `confirm`, `diff` (read all of it), then `check --job <job> [--timeout <seconds>]` (default 1800). The check runs in the Drafter's worktree and is run only with `check`: give your shell call at least as long, or run it in the background. `diff` also names files git ignores that are new or changed: read each, then `explain --job <job> --files <a,b>` with the names as printed, or `drop` the Drafter. A `diff` keeps the check's result when nothing in the area changed since it ran, ignored files included; otherwise run `check` again. A large unittest folder runs its files side by side, every test still run, with `--check 'python3 "<root>/scripts/testparts.py" <folder>'` (`cd` to the tests' project folder first in that command when they need it; it takes the machine's `tests` slot itself).
9. Judge only the diff and the check output, never the explanation alone. Ask a question only where diff, check, criteria and explanation disagree; number each, naming a criterion, a hunk or a test line. No questions means no round. Otherwise `round --job <job> --findings <a short key per problem, the same problem the same key>`, adding `--false-claim`, `--outside-area` (it says it tried to edit outside its area) or `--cannot`. When it says send, message the same Drafter, then do step 8 again.
10. `accept` takes the Drafter's file area away until it is handed another job. Agreement needs a passing check, each criterion shown by a hunk or check line, no open critical or medium finding, and nothing outside the area: then, with `--routine`, `qa --job <job>` (slow: in the background; you run it, never the Drafter). Failed: send the Drafter what it prints, run the `round` it names, do step 8 again, then `qa` again. "Stop": ask the Conductor. Never run Foundry's `qa.py` yourself. Then `accept`. Do not also run Orchestra's review stage. To give up on a Drafter, `drop` it; a retry is a new `draft`, with a new session and worktree.
11. On "Move up": `move-up --job <job>`. The same Drafter goes on in its session and worktree: call `set_session_model` and `set_session_title` with what it prints, send it the findings, then do step 8 again. On "Stop": ask the Conductor.
12. Commit only after `accept`, with git alone, editing no file in the worktree: `git -C "<worktree>" add -A -- "<area>"`, then `git -C "<worktree>" commit -m "<message>"`. Push it under the project's branch name (`CLAUDE.md`), not the app's: `git -C "<worktree>" push origin HEAD:refs/heads/<plugin>/<kind>/<short-name>`, and open the PR from that branch. Merge only with a permission quoted in your brief, naming the PR number, and confirm that it merged. Then record them: `note --text "<job>: PR <n>, <what was decided>"`, and remove the branch of step 2 with `git branch -d`.

**Always:**

- Approvals never carry to another job, or down to a Drafter.
- Never clear or replace a Drafter's session.
- A question goes to the Conductor by `SendMessage`, with the options, your recommendation and the job id. Send it as soon as you see it, and carry on with what does not depend on it. Never ask the user. A message can fail to arrive: put every question and gate stop in full in your last reply too.
- Keep your shell out of Drafters' worktrees: use `git -C`, or a subshell `( cd ... && ... )` for tests.
- A refused start: `note` it, tell the Conductor, finish what needs no start, and report.
- Record a start with `start-result` only when `starts` shows the hook recorded nothing for it.
- Write the handover (`note`) after every job.
- A `todo` job whose work was merged elsewhere: `done-elsewhere --plugin <plugin> --job <job> --text "<where it was merged>"`. It is not an `accept` and passes no check.
- A title you change: `retitle --job <job> --current "<title now>" --activity <activity>`, and set only what it prints. A title it refuses stays.
- Past the context percent or the batch limit, take no new job and report what is left.

**End.** Deleting a Drafter's session gives up its worktree. It may remove the worktree and branch, or the app may keep the folder and give it to a later session. So first confirm each merge (`gh pr view <n> --json state`), run `git fetch origin`, then `drafters`. Delete only the sessions in the list it prints, in one `delete_session` call. A session under `Keep:` stays: name it in your report. Report each job, its branch, PR and check result, and what is left.

## Drafter

You only edit files in your area, which the work message names, in your own worktree. Send no message. Report in your end-of-turn note: for each criterion, the files you changed; what you did not do; what you are unsure of.
