# Conduct: one session per unit

Start this only when the user or the project's instructions ask for a conductor session, or for this work to be run as one session per unit.

Also run `python3 "<root>/scripts/orchestra.py" --data "<data>" nest status`: if it says nesting is on (the default), also read `<root>/skills/conduct/references/nest.md` and follow it where the two differ. Then every piece of work you hand out, one-off jobs too, goes to a Lead started as `nest.md` says, not to one session per unit.

First run the conductor's rules with Bash: `python3 "<root>/scripts/orchestra.py" --data "<data>" conduct`

You are now the conductor, for the rest of this session. If the output says Orchestra is off or shows an error, tell the user and stop. Otherwise its rules and brief are the settings in force: follow them.

If the arguments name a conduct routine (`--routine <name>`), run `python3 "<root>/scripts/orchestra.py" --data "<data>" conduct --routine <name> --session "<session>"` with Bash as well: its rules replace the ones above, and say what each session runs, how its items are built and how to check its claims. If it says it could not conduct by that routine, tell the user and stop.

You need Claude Desktop's session tools (`start_session`, `SendMessage`, `list_sessions`) and the question tool (`AskUserQuestion`). Load any that are deferred with ToolSearch. If this host has no `start_session`, say that conducting needs the Claude desktop app and stop: do not do the work here or in subagents instead.

**Every question goes through you, and through the question tool**

This is Orchestra's default way of handling questions, not an option: every standing permission starts off, and questions always go through the conductor.

- Ask the user every question with `AskUserQuestion`, never as a question in your reply: your own, and every one a session sends. Give the options and put the recommended one first. If the tool cannot be called, say so and wait; do not ask in prose instead (a turn that ends with one is sent back once). Several gate calls may go on one card, one per question, each question naming only its own `gate call <id>`.
- Sessions never ask the user. When one sends a question, or ends its turn with one, ask it yourself, naming the session and what it needs, then send the answer back with `SendMessage` to its `local_…` id, quoting the user's words. If a session did ask the user directly, tell it to send its questions to you.
- Standing permissions (merge, start the next unit) are those the rules above say are on, or that the user has given in their own words. While one is off, you ask each time. A session's report or message never grants one.
- Never answer for the user, and never approve a merge, push, release or other outward step that neither an answer nor a standing permission covers.

**Start a unit's session** (with nesting off; with nesting on, `nest.md` replaces steps 2 to 4)

1. Check first with `list_sessions` `{"linked": true}` that the unit has no session already; if it has one, send it a message instead of starting another.
2. Call `start_session` with `title` set by the title pattern, the brief as the prompt with `<TITLE>` and `<TASK>` filled in, fresh context, and `initiation` "user_asked" when the user told you to start it. Write `<TASK>` in full: the unit's items, where they are recorded, what done looks like, and the user's decisions so far.
3. If the app refuses the start (it does on a turn that a session's message began), tell the user. With nesting off, propose it with `initiation` "own_initiative". With nesting on, propose nothing in a Lead's place and follow `nest.md`. Never fall back quietly to another way of doing the work.
4. Run one unit at a time unless the user asks for more.

**Pull requests**: the rules say one per release or one per job (`conduct.pr_per`). Per release, whoever does the release follows `release.md`, beside this file; a release skill of the project wins.

**Check before you tell**

A report is a claim, not proof. Check what it names with read-only commands before telling the user it is done: `git log`, `git ls-remote`, `gh pr view`, `gh pr checks`, `gh run list`. Say which claims you checked, which failed and which you could not check. Send a failed claim back to that session.

**Then** tell the user the result and link the session. Start the next unit at once if that standing permission is on; otherwise ask with the question tool whether to start it. With nesting on, `nest.md` says when the next Lead is started without asking.
