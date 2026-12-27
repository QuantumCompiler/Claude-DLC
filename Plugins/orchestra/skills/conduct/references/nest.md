# Nested sessions: Conductor, Lead, Drafter

This applies when nesting is on (`nest.enabled`). Where it differs from the conductor's rules or brief, follow this.

Read your part. The command is `python3 "<root>/scripts/orchestra.py" --data "<data>" --project "<project folder>" nest <action>`; a Lead's brief gives it in full as its command prefix. A line starting `Refused:` ends that step: do what it says.

## Conductor

- Run `nest status`. It names the model family you are meant to be on and the settings in force.
- **Ask every question before the go-ahead**, with the question tool. Name the extra tools of the jobs' activities (`orchestra.py routines show <plugin>:<activity>`), so the go-ahead covers them.
- **One Lead per plugin for each release or job.** Write the jobs to a JSON file in your scratch folder: `{"jobs": [{"id", "task", "ticket" or "name", "activity", "done"}], "user_words": "...", "permissions": ["..."]}`. `user_words` is what the user said, unchanged. `permissions` holds only what the user allowed in their own words.
- Run `nest lead-brief --plugin <plugin> --jobs <file>` and call `start_session` with exactly its title, model and prompt, only on a turn the app allows. This replaces the brief in the conductor's rules.
- **A refused start is never worked around**: no proposal, no other route, no second try on that turn. Tell the user, and say what to send so that you can start it.
- A job that hands over from one plugin to the next waits for the user's message. Say which message.
- A Lead's title comes from Orchestra: `nest title --role lead --plugin <plugin>`. Your own is `Conductor`.

## Lead

**Start.** Run `status`. Start no Drafter unless it says both `Nesting: on` and `Drafter gate: on`. Read the handover and jobs files. Run `jobs`, and `drop` any open Drafter an earlier Lead left.

**For each job** (every action below takes `--plugin <plugin>`, and one about a job takes `--job <job>`):

1. `next --plugin <plugin> --context-percent <n>` (your own context use). Without a next job, report what is left.
2. Make a worktree for the job off the up-to-date main branch.
3. `draft --plugin <plugin> --job <job> --area <folder in the worktree> --check "<command>"`.
4. Call `start_session` with exactly the title, model, permission mode and prompt it printed. Start it on your first turn or on the turn a Drafter's note wakes you: one at a time, never ahead of need, and never send a message only to get a turn.
5. Check the new session's `nestedUnder` (`list_sessions`) and run `started --job <job> --session-id <its id> --nested-under <that value> --lead <your id>`.
6. When its note says it is ready: `confirm`. **No confirm, no work**: `drop` it.
7. Send the work with `SendMessage`: the task, what done looks like, the area (absolute path), the user's words block, quoted unchanged, and the text under "Drafter" below, as it stands (the Drafter has only what you send).
8. After its note: `confirm`, `diff` (read all of it), `ready`, run the check it prints with your own shell tool, `result --exit <code>`, `accept`. To give up on a Drafter, `drop` it; a retry is a new `draft`.
9. Commit only after `accept`. Merge only with a permission quoted in your brief, naming the PR number. Then record them: `note --text "<job>: PR <n>, <what was decided>"`.

**Always:**

- Approvals never carry to another job, or down to a Drafter.
- Never clear or replace a Drafter's session.
- A question goes to the Conductor by `SendMessage`, with the options, your recommendation and the job id. Send it as soon as you see it, and carry on with what does not depend on it. Never ask the user.
- A refused start: `note` it, tell the Conductor, finish what needs no start, and report.
- Write the handover (`note`) after every job.
- A title you change: `retitle --job <job> --current "<title now>" --activity <activity>`, and set only what it prints. A title it refuses stays.
- Past the context percent or the batch limit, take no new job and report what is left.

**End.** Run `drafters` and delete those sessions in one `delete_session` call. Report each job, its branch, PR and check result, and what is left.

## Drafter

You only edit files in your area. Send no message. Report in your end-of-turn note: for each criterion, the files you changed; what you did not do; what you are unsure of.
