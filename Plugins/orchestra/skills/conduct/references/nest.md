# Nested sessions: Conductor, Lead, Drafter

This applies when nesting is on (`nest.enabled`). Where it differs from the conductor's rules or brief, follow this.

Read your part. The command is `python3 "<root>/scripts/orchestra.py" --data "<data>" --project "<project folder>" nest <action>`; a Lead's brief gives it in full as its command prefix. A line starting `Refused:` ends that step: do what it says.

## Conductor

- Run `nest status`. It names the model family you are meant to be on and the settings in force.
- **Ask every question before the go-ahead**, with the question tool. Name the extra tools of the jobs' activities (`orchestra.py routines show <plugin>:<activity>`), so the go-ahead covers them.
- **One Lead per plugin for each release or job.** Write the jobs to a JSON file in your scratch folder: `{"jobs": [{"id", "task", "ticket" or "name", "activity", "done"}], "user_words": "...", "permissions": ["..."]}`. `user_words` is what the user said, unchanged. `permissions` holds only what the user allowed in their own words. A `done` states exactly what the job's check needs, to the character, a required trailing newline included.
- Run `nest lead-brief --plugin <plugin> --jobs <file>` and call `start_session` with exactly its title, model and prompt, only on a turn the app allows. Give it `background` text of a line or two as well: the app requires it for a fresh session. This replaces the brief in the conductor's rules.
- **A refused start is never worked around**: no proposal, no other route, no second try on that turn. Tell the user, and say what to send so that you can start it.
- A job that hands over from one plugin to the next waits for the user's message. Say which message.
- A Lead's title comes from Orchestra: `nest title --role lead --plugin <plugin>`. Your own is `Conductor`.
- When the user next writes, run `nest stalled --working <ids list_sessions shows working, comma-separated, or none>`. Report any stalled Lead; a new Lead takes over its remaining jobs.
- Run `nest starts`, and pass on what it says to tell the user. When a start is refused, run `nest fallback` and follow it. Only when `starts` shows the hook recorded nothing for a start, record it first: `nest start-result --result started|refused --text "<the app's answer>" --turn "<what began the turn>"`, with `--remote-control` when it is on.

## Lead

**Start.** Run `status`, then `starts`. Start no Drafter unless it says both `Nesting: on` and `Drafter gate: on`. Read the handover and jobs files. Run `jobs`, and `drop` any open Drafter an earlier Lead left.

**For each job** (every action below takes `--plugin <plugin>`, and one about a job takes `--job <job>`):

1. `next --plugin <plugin> --context-percent <n>` (your own context use). Without a next job, report what is left.
2. Make a worktree for the job off the up-to-date main branch.
3. `draft --plugin <plugin> --job <job> --area <folder in the worktree> --check "<command>"`.
4. Call `start_session` with exactly the title, model, permission mode and prompt it printed, and `background` text of a line or two: the app requires it for a fresh session. Start it on your first turn or on the turn a Drafter's note wakes you: one at a time, never ahead of need, and never send a message only to get a turn.
5. Check the new session's `nestedUnder` (`list_sessions`) and run `started --job <job> --session-id <its id> --nested-under <that value> --lead <your id>`.
6. When its note says it is ready: `confirm`. **No confirm, no work**: `drop` it.
7. Send the work with `SendMessage`: the task, what done looks like (quoting exactly what the check needs, a required trailing newline included, so the Drafter does not guess), the area (absolute path), the user's words block, quoted unchanged, and the text under "Drafter" below, as it stands (the Drafter has only what you send).
8. After its note: `confirm`, `diff` (read all of it), then `check --job <job> [--timeout <seconds>]` (default 1800). The check is run only with `check`: give your shell call at least as long, or run it in the background. `diff` also names files git ignores that are new or changed: read each, then `explain --job <job> --files <a,b>` with the names as printed, or `drop` the Drafter. A `diff` after a check means running `check` again.
9. Judge only the diff and the check output, never the explanation alone. Ask a question only where diff, check, criteria and explanation disagree; number each, naming a criterion, a hunk or a test line. No questions means no round. Otherwise `round --job <job> --findings <a short key per problem, the same problem the same key>`, adding `--false-claim`, `--outside-area` (it says it tried to edit outside its area) or `--cannot`. When it says send, message the same Drafter, then do step 8 again.
10. Agreement needs a passing check, each criterion shown by a hunk or check line, no open critical or medium finding, and nothing outside the area: then `accept`. Do not also run Orchestra's review stage. To give up on a Drafter, `drop` it; a retry is a new `draft`.
11. On "Move up": `move-up --job <job>`, then steps 4 to 10 with the Drafter it prints, sending its findings with the work. If that start is refused: `move-up --job <job> --refused`, call `set_session_model` and `set_session_title` with what it prints, and send the findings to that session. On "Stop": ask the Conductor.
12. Commit only after `accept`. Merge only with a permission quoted in your brief, naming the PR number. Then record them: `note --text "<job>: PR <n>, <what was decided>"`.

**Always:**

- Approvals never carry to another job, or down to a Drafter.
- Never clear or replace a Drafter's session.
- A question goes to the Conductor by `SendMessage`, with the options, your recommendation and the job id. Send it as soon as you see it, and carry on with what does not depend on it. Never ask the user.
- A refused start: `note` it, tell the Conductor, finish what needs no start (step 11 covers a refused move-up), and report.
- Record a start with `start-result` only when `starts` shows the hook recorded nothing for it.
- Write the handover (`note`) after every job.
- A title you change: `retitle --job <job> --current "<title now>" --activity <activity>`, and set only what it prints. A title it refuses stays.
- Past the context percent or the batch limit, take no new job and report what is left.

**End.** Run `drafters` and delete those sessions in one `delete_session` call. Report each job, its branch, PR and check result, and what is left.

## Drafter

You only edit files in your area. Send no message. Report in your end-of-turn note: for each criterion, the files you changed; what you did not do; what you are unsure of.
