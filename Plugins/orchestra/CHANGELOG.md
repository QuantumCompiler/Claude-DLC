# Changelog

## 0.145.14

- In Autonomous Mode a pull request, issue, run, workflow, release or label command that only lists or shows something in
  this project's own repository now runs when it names that repository with `-R` or `--repo`, and so does opening a pull
  request. A comment or other post on an issue or pull request is asked about as a post, not as going to another
  repository.
- In Autonomous Mode deleting a GitHub branch whose commits are all in the main branch also runs with `-q` or
  `--quiet`, when GitHub answers that the repository is not a fork and no pull request is open from or into the branch.

## 0.145.13

- One question card can now ask about several stopped calls, one call to a question, and your yes is recorded for each
  one you approve. Before, only the first was recorded.
- Orchestra says which calls it recorded and which it did not, with the reason. A question that names more than one
  call, or a call named in more than one question, records nothing for them.
- A yes to a combined command does not cover a step that the same card asks about separately.

## 0.145.12

- The gate asks when its check cannot finish: when the check fails, and when a file it needs stays locked by another
  process past the call's time limit. A yes that cannot be read or recorded is not counted. A log that cannot be written
  leaves the decision as it is.
- In Autonomous Mode a release reading that fails keeps what the merge check decided, and asks.
- A guarded pattern with `**` that takes too long to search counts as guarded.
- A damaged record of conductor-started sessions is read as empty.
- When Orchestra's own files cannot all be loaded, a check that can still be made still stops what it would stop;
  anything else goes on with a warning.

## 0.145.11

- A flow now counts what QA spent in a build step: in the step's cost, in the flow's budget and in the step's report.
  Before, only the step's agent sessions were counted, so a flow could go past its budget.

## 0.145.10

- QA still checks a ticket that the builder closed during the run. The `state:` and `closed:` lines of the ticket's
  frontmatter no longer count as a change; any other change to the file still stops QA as "could not check".
- A run started before this update and resumed after it is checked while its ticket file is exactly as it was. If the
  file changed at all, closing included, QA stops as "could not check", as before.

## 0.145.9

- The gate's checks for one call now have a time limit: 50 seconds, and 6 seconds for a file edit. A call whose checks
  do not finish in it asks, or stays blocked where that is what you set.

## 0.145.8

- In Autonomous Mode, sessions are now told how to avoid needless stops: run a push, a pull request, a merge, a branch
  delete and a worktree removal each as a call of its own with literal full paths and names, fetch before deleting a
  merged branch, and write new files in the scratch folder rather than overwrite.
- A question in the mode that the form of a command caused now says so and what to do: several steps in one call, a
  variable for the folder of a Git step or a pull request, or a main branch whose newest commit is not fetched. No gate
  decides differently, and these words add at most 4 seconds to a call.

## 0.145.7

- A flow can now build a ticket with a routine whose review gate lists `foundry qa`. The build step gives QA the
  ticket: the step's `ticket` input, else its job when that is a ticket file of the queue, else the flow's `ticket`
  input. Before, the step stopped with "Give --ticket". A step with none of these still stops and says so.

## 0.145.6

- The temporary phone probe is gone. Orchestra no longer records which screens ask for its band, no longer shows the
  "Orchestra probe" message and no longer has the `probe` command. A `phone-probe.log` or `phone-probe.off` file
  already in the data folder is no longer used, and you can delete it.

## 0.145.5

- The README's "Moving up to Sonnet" now says what `nest move-up` does: a Drafter session is kept and moved to the
  Lead's model, and a drafting agent is replaced. It no longer names an option that does not exist.

## 0.145.4

- In Autonomous Mode, four routine steps now run without asking, each only within its limit, even with its stop
  ticked: cleaning up files a tool can make again and this session's scratch files; deleting a branch on GitHub whose
  work is all in the main branch; removing a job's own finished worktree when everything in it is saved in Git; and
  updating this project's own private atlas page. Anything unclear still asks.
- With the merging stop unticked, a merge runs without asking only when the checks of the pull request's current head
  are green and the command is one plain merge. No check result, a result for another commit, or a command that
  cannot be read asks.

## 0.145.3

- The "Leaves your control" stop no longer asks about every edit a Lead or its agents make in one of this project's
  own working folders (a git worktree that git lists for the project). Anything unclear still asks.

## 0.145.2

- The app no longer opens as a blank page after an install. The next time you load it, a server still running the
  old version shows "Starting the new version…" for a moment and restarts itself, at the same address.

## 0.145.1

- The Gates page on your Mac lists every project value that waits for your yes, not only the gates' and the two
  standing permissions': also `enabled`, `nest.workflows`, `nest.drafter_permission_mode`, `playbook.max_usd`,
  `playbook.confirm_step_up` and `personas.owns_mode`, each with a name and what it does. Accepting asks you to
  confirm, as before.
- `gates.accepted_project_overrides` set by a project file has no Accept button, and "Accept all" leaves it out.
- The phone's page is unchanged.

## 0.145.0

- New setting `nest.workflows`, off by default. Turned on, a Lead may draft a large job that splits well with one
  Workflow of at most 10 drafting agents: `nest draft --workflow` for each part, then `nest place --record` (no
  `--agent-id`) once the Workflow has ended. Turning it on asks you to confirm.
- The Drafter gate binds a Workflow's agent at its first edit, and refuses it unless its prompt names a pending record
  of the Lead's session with every `nest.agent_rules` paragraph, and its worktree is a clean one of the repository at
  the record's start. One record binds one agent.
- Interrupted and finished readings, and costs, find Workflow agents' files.

## 0.144.0

- A job a Lead does itself is no longer listed as waiting while it is being worked on. The Lead says so with the new
  `nest own --plugin <p> --job <id>`; the status page, the app's pages and the progress box then show it as being
  written by the Lead, and as quiet with the time once the Lead has stopped writing. `done-elsewhere` closes it, `drop`
  or `park` gives it back, and `nest next` does not hand it out again.

## 0.143.0

- The Costs page shows Leads and their agents: an agent's row and its job show what the agent cost, which the Lead's
  figure already holds, so no total counts it twice. Drafter sessions on record show as past sessions, and their costs
  stay counted.
- A job's row on the Costs page shows the job's name, not its task text, and an agent's row shows what it does
  ("Coding", "Coding (try 2)").
- A finished job says how it ended, such as "drafted by an agent and accepted", with its pull request or branch when
  recorded: in `nest jobs`, on the Costs page and on the status page (which names only the pull request's number).
- A Drafter session the app has deleted is no longer waited for, listed as open, kept or offered: `nest next` closes
  its record and offers the job again, and the progress box and reminders leave it out.
- With `nest.drafting` "agents", `nest.keep_drafters` and `nest.standing_drafters` have no effect: no session is kept
  for a next job, a waiting spare is offered for archiving, and nothing says a session is left open.
- The Lead's rules say that `draft` refuses a job whose activity has extra tools, and no longer have a Lead that drafts
  with agents start, keep or hand over a Drafter session.

## 0.142.1

- `nest draft` now refuses, in agents mode, a job whose activity has extra tools (such as web search), because a
  drafting agent cannot be given them. It names the tools and records and drops nothing.

## 0.142.0

- A Lead now drafts with agents of its own, each in its own worktree and held to one folder by the Drafter gate, not
  with nested Drafter sessions. `nest.drafting` "sessions" keeps the old way. Jobs under way keep the kind of Drafter
  they have; no session is archived or deleted by this change.
- `nest.agent_rules`: paragraphs every drafting agent's prompt must hold.
- `nest draft` prints the Agent call; `nest place --agent-id` binds the agent's worktree; `draft --replace` hands an
  agent's committed work to a new agent; `--record` chooses among parts of one job.
- `nest next` names agents that were interrupted, and removes the worktrees of finished agents whose work is in
  origin/main.

## 0.141.6

- Turning Autonomous Mode on now asks you to confirm.

## 0.141.5

- Gate settings now ask you to confirm.

## 0.141.4

- `/orchestra:info addresses` prints the phone's addresses alone, without the code, for the Atlas Library's Orchestra card.

## 0.141.3

- Fields are a little larger on touch screens, so a phone does not zoom in on a tap (Ink 0.18.3).

## 0.141.2

- With one pull request per release, the atlas reminder says to publish as soon as a ticket's commit is on the release branch.
- There, `nest next` and the start of a job name jobs accepted since the last publish of the atlas. A reminder only.

## 0.141.1

- Text keeps its size on a phone held on its side and on the open iPhone Duo.

## 0.141.0

- The QA build step can run a project's saved tests after a change, before QA itself (`[tests] in_build = true` in the project's `.claude/foundry/qa.toml`; off by default). A failed one goes to a fix round and QA is not paid for. Needs Foundry 0.54.0 or later.

## 0.140.1

- The pull request standard takes in what the first release through it showed.

## 0.140.0

- The nest commands remind a Lead to keep the tickets and the atlas up to date, in a project whose Charter queue is ticket files: a start says to flag the job's ticket, an accept or a merge elsewhere says to close or update it, and `nest progress` and `nest status` name jobs whose ticket disagrees. Nothing is refused or asked.
- A job that is done is no longer listed as being worked on.

## 0.139.4

- Merging without asking, and starting the next release without asking, are turned on for a project only by your own
  yes. A project's settings file that turns one on waits for it: `conduct` and `status` say so, and the app's Gates
  page on the Mac has Accept for it.

## 0.139.3

- The settings gate reads quotes, redirects and paths as the shell does, so fewer harmless commands stop.

## 0.139.2

- Small fixes to the phone's tabs, the status page and the question check.

## 0.139.1

- The phone shows no button that changes something in Orchestra's own pages: Projects no longer offers Hide or Show
  there. Foundry's page inside the hub is told it is on a phone that only reads, so it hides what its phone mode hides
  and says changes are made on your Mac; some of its buttons still show. The server refuses changes as before.

## 0.139.0

- A Conductor's question to you comes through the question tool. A Conductor whose turn ends with something waiting
  for your decision, and no question asked with the tool, is sent back once to ask it. A Lead or Drafter that asks you
  in text is told where the question goes. No gate or permission changes, and other sessions are untouched.

## 0.138.0

- One pull request per release is the default for a conducted project.
- `conduct.pr_per = job` keeps one pull request per job. A release skill of the project wins where it says something
  else. Settings for the base branch, footer, commit trailers, atlas commit and release artefact.
- The Lead's brief, added jobs and the conductor's rules state the settings in force.
- `orchestra.py release` writes the title and the body's skeleton, checks commit subjects and makes the annotated tag.
  It pushes, merges and publishes nothing. Works with GitHub and GitLab; on neither it says so and stops.
- The phone page shows a plain line in place of work in progress on Charter's page.

## 0.137.0

- Atelier, Charter, Compass and Foundry can be read on the phone, in the same order as on the Mac. It is read only:
  anything that would change something is refused, and the phone reads only the routes Orchestra names. A path in
  an answer reads as its last name. Foundry's tokens, inbox, automatic reviews, Store, QA runs and file browsing stay on the Mac.

## 0.136.1

- The phone is served by the newest installed Orchestra. When a session starts a newer version's page server, it takes
  over the phone's address from an older one, which goes on serving everything else. Phones stay signed in. Page
  servers started before this version do not take part: restart the Claude app once after updating.

## 0.136.0

- Orchestra on the iPhone from anywhere, through Tailscale. With phone access on, the phone's page also answers to
  this Mac's own Tailscale names and address, as the installed Tailscale client gives them. Home shows that address, or
  how to get one, and a QR code of the address. `/orchestra:info` names it too. The phone's page has a picture and a
  name for Add to Home Screen.

## 0.135.0

- A page of Orchestra for the Claude app: `orchestra.py claude-page build --out <file>` writes one look-only HTML page,
  to be published as a private artifact, and says whether anything but the time changed. It shows each project's jobs by
  name, spending against the limit, the gates, the plugins' versions and links to the atlases. It is written from a
  fixed list of fields, every value is escaped, and a name that looks like a path, an address, an email or a secret is
  replaced. Building it records nothing. A folder that holds other projects is left out, quiet projects are counted
  and not listed, projects with work now come first, and a job known only by a ticket number shows the ticket's title.

## 0.134.0

- After an app update, a Lead with a free Drafter goes on taking its jobs. The limit of three on a new app version now
  holds only session starts: a Lead tries at most three until one has worked on that version, and the refusal says so.

## 0.133.0

- Sign out all phones.
- The button is on the computer's Settings page, under Phone. It ends every phone's sign-in at once and changes the
  code.
- A phone's sign-in ends after 30 days. A phone signed in before this version stays signed in for up to 30 days.
- The next Stop everything keeps the list of sessions the last one held.

## 0.132.0

- The phone page can stop everything, switched off.
- The setting `app.phone_stop` (all projects only) gives the phone page one button, Stop everything. It can only
  pause work: you resume on your Mac. The stop is recorded as the phone's.
- Changing that setting asks first.

## 0.131.0

- Auto-compact for each role: conductor, lead and drafter, 400,000 tokens by default (`nest.compact_tokens.*`,
  Settings page group **Compact at**; 0 leaves a role to Claude's own). The mod sets the number in each session's own
  `CLAUDE_CODE_AUTO_COMPACT_WINDOW`; no settings file is written, and a value you set in the environment wins. A
  session's own `settings` command cannot raise it. `nest.lead_refresh_percent` counts against it when
  `next` or `hand-over` is given `--context-window`.

## 0.130.0

- A budget per release counts from when the cap was first set, not from everything the project ever cost. A cap
  set before this version counts from the first time it is seen.
- A Conductor records the release of its first job: the ticket's `release:`, when `releases.md` on the default
  branch lists it as open, and says so. The count moves when the release before it is finished. Autonomous Mode's
  count follows your own `release start` only.
- Changing the budget per release, from the command line or in a project's `.claude/orchestra.json`, asks first.
- The Gates page's Budget row shows what the current release has cost and since when, and says when the chosen
  number would be reached already.
- One notice at 70 and one at 90 percent of a budget per release; nothing stops there.

## 0.129.0

- A Lead can set a Drafter's job aside without losing the Drafter: `nest park` and `nest restore`. `restore` refuses a Drafter whose
  session was started by an earlier version, since no record says whether an edit of it was refused.

## 0.128.0

- `nest hand-over` takes a Drafter whose committed work was rebased or squashed onto another change to the same file,
  when one commit of its branch adds and removes the same lines. A refusal now says whether the work was never
  committed or its lines were changed, and what to do.
- The progress list marks a session whose short name is not recorded with a placeholder carrying its id.
- The progress reminder is only given in a session known to record its lists, and once until a stage changes.
- The list's finished jobs are those of the last day: one as its own line, more as `Done: N jobs`.

## 0.127.0

- New gate, Open pull requests (`gates.pr.mode`): `off` (the default) or `ask`. It covers `gh pr create`,
  `glab mr create`, the API's pulls endpoint and the known GitHub tools. A project may only make it stricter.
- A budget per release with Autonomous Mode off: `gates.budget.release_cap_usd`, whole dollars, 0 is none (the
  default). At the limit no new step starts and you are asked.
- The gates page shows Budget, Open pull requests and Merge; every other gate is in one closed section, More gates,
  with a count of those on. No saved value or default changes.

## 0.126.0

- The progress box is standard: a Conductor and every plugin's Lead keep the app's task list, one line per ticket or
  job with the session under it named. A Lead's brief says so, and a Lead ends each turn with one status line per
  ticket in work.
- `nest progress --plugin <p>` prints the list's items. `lead-brief`, `draft` and `spare` print a short `name` for the
  start, which the items use.
- In the desktop app, a Conductor or Lead whose list is behind its jobs is reminded once when a turn begins. The
  reminder stops nothing.

## 0.125.0

- With `nest.keep_drafters` on, a job with no unused spare left can be handed to a finished Drafter, so it need not
  wait for a new session. An unused spare is still taken first, and no session is archived or deleted.
- New setting `nest.keep_drafters_strict` (off): on, a Drafter that has had a job takes no other, as before.
- A Lead's rules and brief: on any turn where the app lets it start sessions, it opens enough Drafters for all the
  jobs it has, up to `nest.parallel_drafters`.

## 0.124.0

- Stop everything also holds a job pack that has no project. A project whose Claude settings switch the Orchestra
  plugin or its hooks off cannot be held: the Autonomous page and `autonomous stop` name it as not held.
- The sessions that were held, or ended their turn, while stopped are kept and listed, with their session ids, when
  you resume and by `autonomous stopped`, so that they can be told to go on.
- At the release limit these wait too: a message to another session that gives it work, `claude` run from a shell, a
  general-purpose sub-agent, `nest add-jobs` and a job pack's stages. `autonomous release` and the Autonomous page
  say which sessions are not counted.
- A session's edit or command cannot write the list of set-aside tickets; `autonomous aside add` and `aside clear`
  still do.
- In a project in the mode, your whole message `turn it off` or `turn off Autonomous Mode`, in a session that has
  already answered once, is your yes to turning the mode off.
- In a project in the mode, a session cannot put those words, as a whole prompt, or an `approve <id>` line into a
  wakeup, a scheduled or remote task, or a new session's prompt.
- With "can't be undone" ticked, a file tool that would write over uncommitted changes older than the session,
  outside the session's own worktree, asks first.

## 0.123.0

- The Autonomous page with no projects recorded says so and shows no Stop button; a stop in force still shows, with
  Resume.
- At a phone's width the side menu keeps its own height while a page is loading or shows an error.
- `nest check` first compiles the area's changed and new `.py` files. A syntax error is reported with its file, line
  and text, and counts neither as a pass nor as a failed check.
- `nest hand-over` accepts work committed on the Drafter's branch when a later commit there moved or removed the file.
  It looks for the accepted content in the commits of that branch.
- The Lead's rules: a Lead's own edit under `.claude/` is its own small pull request, from `main`, in its own
  worktree.

## 0.122.0

- The app has an Autonomous page: Stop everything on top, what waits for you, the choices agents made (mark one read,
  and see the words that reverse it), and every project's switch, four stops and spending limit. The page turns no
  mode on and records no yes: it shows the confirmation and the words to send. When stopped, Resume shows the words to
  send or the command.
- The Gates page shows, for a project in the mode, which stop covers which gate and what each gate does now.
- A project in Autonomous Mode is marked wherever the app lists projects.
- On a phone the page only looks.

## 0.121.1

- The copy of Ink is 0.18.0: it adds `ProjectName`, a project's name with its mark, which Orchestra does not use yet, so nothing behaves differently.

## 0.121.0

- Autonomous Mode: a ticket that waits for you or is stuck is set aside with its reason, and the run goes on to the end
  of the release (`autonomous aside add | list | clear`, `autonomous waiting` for every project). `nest next` passes
  over a set-aside ticket and those that depend on it; a set-aside ticket's Drafter session is kept.
- While the mode is on, Leads, Conductors and conducted sessions are told the rules of a run, and the places where Nest
  stops say to set the ticket aside. No round count, scope or check limit changes, and setting aside records no yes.
- `autonomous report` gives the one report of a release: done, set aside, cost and choices not yet read. You mark
  choices read with `autonomous choice read` from your own terminal.
- `nest check` no longer records a check that did not run (exit code 75, or a last line "no resource slot") as a failed
  check.

## 0.120.0

- **Stop everything and Resume.** One stop for every project in Autonomous Mode. While it is on, no agent of those projects takes a new step: tool calls are refused, except telling you and ending the turn; Orchestra's own runs wait before their next stage; no job is taken. A command already running finishes, nothing is deleted or undone, and other projects are unaffected.
- `autonomous stop` may be run by anyone, an agent included. Only you resume: `autonomous resume` in your own terminal, or your yes in a session. Turning the mode off and on does not resume, and every stop and resume is listed with your yeses.

## 0.119.0

- **A spending limit for a whole release.** While Autonomous Mode is on, Orchestra adds up what every session of the project has cost since the current release began, sub-agents and nested sessions included, each model call counted once. A session's cost stays counted after its transcript is gone.
- Before a new session, stage or ticket starts, the total is compared with the limit ($50 suggested). At the limit nothing new starts and you are asked; work already running finishes. A cost that cannot be read counts as at the limit. With "spending over a limit" unticked, it is logged and work goes on.
- `autonomous release` shows the total, the limit and the sessions counted. `autonomous release start --name <name>` starts the count again; it takes your yes, as raising the limit does. Turning the mode off and on does not.

## 0.118.0

- **Agents decide clear choices and list them.** While Autonomous Mode is on, an agent takes the recommended option of a choice whose others have no lasting cost, and records it with `autonomous choice add`: what, the other options, why and the ticket. `autonomous choice list` shows them.
- A Lead's brief, the Conductor's rules and a conducted session's brief carry the rule while the mode is on. A choice with no clear best answer, or one that changes people's saved data, still comes to you, and a choice is never a yes to a gate. With the mode off, briefs are as before.

## 0.117.1

- **The app is built with Ink 0.17.1,** which changes links drawn by Markdown. Orchestra's pages do not use Markdown, so nothing you see changes.

## 0.117.0

- **The four stops of Autonomous Mode.** While the mode is on, the gates recognise what each stop names: permanent deletes, force pushes and writing over work saved nowhere else; publishing publicly, to a registry or to the App Store or TestFlight, posting or messaging as you, and other repositories; merges, tags and repository releases. A ticked stop asks; an unticked one lets the action run and logs it, and unticked merging keeps the Merging gate's own rules.
- A store or package registry asks with either "leaves your control" or "merging and releasing" ticked. Opening a pull request in your own repository is not posting. The two stops now work separately.
- Turning the mode off takes your yes. While it is on, the gates recognise each step of a command, and everything they recognise without it. With the mode off, every gate decides as before.

## 0.116.0

- **Drafters that are always ready, for every plugin and project.** The app lets a new Lead start sessions on its first turn and not on a turn another session's message began, so a Lead now opens its Drafters on that first turn: one per job in its brief, up to `nest.parallel_drafters`, and a spare with no job when that gives fewer than `nest.standing_drafters` (new, 1 by default). The brief says how many to open, and a brief with no job is refused.
- **Spares** (`nest spare`). A spare has no file area and can edit nothing until `nest hand-over` gives it a job, after the checks a new Drafter's worktree and a hand-over pass. A job added later goes to a free Drafter, spare or accepted, with no start. With `nest.keep_drafters` on, spares are opened besides the jobs' own Drafters and take one job each. No context figure or number of jobs retires a spare by default.
- **A Lead with no Drafter left** that is refused a start says so to the conductor, which asks you one question with a button, and may replace a Lead that never had a Drafter.

## 0.115.1

- **The app is built with Ink 0.17.0,** where Markdown draws nested bullets nested instead of flat. Orchestra's pages do not use Markdown, so nothing you see changes.

## 0.115.0

- **Autonomous Mode, per project** (`orchestra.py autonomous`, or ask through `/orchestra:create`). Four stops, all ticked at first: spending over a limit, can't be undone, leaves your control, merging and releasing. A ticked stop holds its gate at Ask at least; an unticked one lowers Ask to Warn. Saved gate settings are never changed. It is off until you turn it on; turning it on, unticking a stop, raising the limit, and turning it off where that lets more through need your yes, and each change is kept in the record of your yeses.
- **The release limit** ($50 suggested) is stored and shown; nothing totals a release's cost yet.

## 0.114.0

- **A change in the main checkout pauses a nested job instead of stopping it.** The refusal names the files, and the job goes on only after your yes, given like any other and then `nest resume --job`. The files as they are then become the new starting point; if one changes again, you are asked again. A change outside the area in the Drafter's own worktree still stops the job.
- **Finished Drafters are archived, not deleted.** `nest drafters` lists the sessions to archive, and keeps those that can take the next job; nothing is deleted unless you ask. A Drafter's folder the app reuses is now taken when the earlier session is archived, as well as when it is deleted. With `nest.keep_drafters` (off by default; a project can turn it on) finished Drafters are left open, and each new job gets a new Drafter instead of a hand-over.
- **One lasting Lead per plugin.** A Lead is not archived when its jobs are done; new work reaches it with `add-jobs`, and it reads its handover again after the app compacts its session. While the Lead is there, `lead-brief` records nothing and says to use `add-jobs`.
- **New defaults:** `nest.lead_refresh_percent` is 100 (was 60) and `nest.batch_max_jobs` is 50 (was 8), so no context figure stops a Lead or a Drafter and a Lead takes many more jobs. Both can be lowered.
- **Leads and the Conductor:** a Lead reports in the last message of its turn; the Conductor leaves a Lead idle for 10 minutes before messaging it, starts the next Lead without asking where the app allows it and you asked for the work to go on, and names the order in which two Leads' pull requests merge. A Lead edits a project's `.claude` skills, routines and `atlas.json` itself when a job you approved includes them.

## 0.113.0

- **The Gates page is new.** One row a gate in four groups, with a switch for Off, Warn, Ask and Block and a line saying what that mode does; counts on top; a project's asks to loosen above the list; each gate's settings open under its row, rare ones under "Rarely used"; the save bar shows only when something changed; "Your yeses" and "Recent decisions" are folded below. A gate that can stop a call says what runs while it is off or only warns. No gate, default, stored setting or server behaviour changes.
- **Names on the page:** `enforce` is shown as Block, the MR gate as Merging, Resource as Heavy work and Question as Questions. Setting names and stored values are the same.

## 0.112.0

- **The app's tabs are in alphabetical order, Home first:** Activity, Costs, Flavor, Gates, Measurements, Projects, Runs, Settings. Their addresses are unchanged. In the side menu Orchestra stays first and the other plugins follow by title, ignoring case.
- **The desktop app's servers list never takes ports 47831 and 47832,** the lasting addresses of Atelier and Compass.

## 0.111.0

- **Leads and Drafters are on by default.** `nest.enabled` is now `true`; a project's `.claude/orchestra.json` can turn it off. `nest.parallel_drafters` is now `3`: a Lead may start that many Drafters, one per job, and only one works at a time.
- **A conductor uses Leads for every piece of work**, one-off jobs too. Its rules no longer print the plain session brief when nesting is on, and with a conduct routine that has a `unit_skill`, the release's session is its Lead.
- **A conductor is told when it starts something else.** With nesting on, a start by a conductor of anything but a Lead or a Drafter adds a note to use Leads. It only informs: nothing is stopped or asked.
- A refused start or a host without session tools is said to you, never quietly replaced by a plain session.

## 0.110.0

- **A Drafter can be started in bypass.** `nest.drafter_permission_mode` also takes `bypassPermissions`; the default stays `acceptEdits`. With it the Drafter is not asked before any action, so the app's permission prompts no longer stop it; Orchestra's Drafter gate still limits it to its allowed tools, and its edits to its file area. A project file that sets `bypassPermissions` is ignored until you add `<project folder>:nest.drafter_permission_mode` to `gates.accepted_project_overrides` in your own settings file.

## 0.109.0

- **Printing an unchanged diff again keeps a Lead's check.** `nest diff` now drops the recorded result only when something in the area changed since the check ran: a tracked, untracked or ignored file, by content, presence or executable bit. A result recorded by an earlier version is dropped, and so is one where the area holds a submodule or a nested checkout git does not ignore, whose changes cannot be told. `accept` asks what it asked before.
- **A unittest folder can run its files side by side.** `scripts/testparts.py <folder>`, given as a `--check` command, runs each test file in a process of its own with its own HOME and TMPDIR, six at once at most (never more than the cores), and passes only when every file ran as many tests as discovery found. It holds the machine's `tests` slot of the resource gate itself, and leaves no test process behind when it is interrupted, times out or is killed.

## 0.108.0

- **The app has a short, lasting address, `/orchestra`.** The first open in each browser goes through a one-time link that hands the page its key; after that the address works there, after a reload and in later sessions. The port (47830 by default) and key are kept in `app.json` in the data folder, readable by you only, and the key is in no address. A new session's server takes the port from a server that proves it holds the key and is not being looked at; otherwise it runs at another port and says so. `--preview` servers keep their own random key and port, and the phone's address and sign-in are unchanged.
- **The kept key is stored as `orchestra-key`**, no longer under a name a framed plugin page also uses.
- **A framed plugin page is loaded with a key of its own**, which opens only the plugin pages and lasts as long as the server.

## 0.107.0

- **The Conductor can add jobs to a Lead at work.** The new `nest add-jobs --plugin <p> --jobs <file>` adds them to the current Lead's batch and prints the message to send that Lead. Until now a job from a later `lead-brief` could not be handed to the Lead's Drafter, and the second brief left the Lead unknown. It refuses an id already in the jobs file, a plugin with no briefed Lead, and a caller other than the batch's Conductor. The context and job limits are unchanged.
- **A Lead reads its Drafter's context figure before each hand-over** (the app's `get_usage`), and tells the Conductor early when the next job will not fit.

## 0.106.0

- **A ticket link on Charter's page opens the atlas at that ticket**, for a running job's ticket and for each ticket flagged in progress. A ticket the built atlas does not have opens the atlas at its start.
- **A job name that is only the job's id reads plainly**, as for a job with no name (`ticket <n>`, else the id with spaces). The conductor is asked to name each job in plain words, and `nest lead-brief` notes a name that is the id.

## 0.105.0

- **The Costs page splits a reused Drafter's cost by job.** Since `nest hand-over`, one session does several jobs, and its whole cost showed under the first. Each job now has its Drafter row with its share, cut at the hand-over times. A share that cannot be told shows as unknown. The totals per Lead, Conductor, level and overall are unchanged. The split is kept in `nest/costs.json`, so a deleted session still splits.

## 0.104.0

- **A job can be marked as done elsewhere.** The new `nest done-elsewhere --plugin <p> --job <id> --text "<reason>"` is for a `todo` job whose work was merged outside this nest. `nest jobs` and a Lead's brief show it with its reason, it is never offered or drafted, and the reason goes into the handover file. It is not an accept and passes no check.

## 0.103.0

- **"Being worked on now" on Charter's page.** Each Lead's running jobs, of every plugin: the job's name, its ticket, whether it is being written, checked or waiting (or that it can't be told), and since when. A job quiet for 45 minutes is no longer listed. It updates by itself, and shows the project's tickets the atlas has in progress. It is read from the jobs files and the transcripts' file times only, on this Mac, and is not served to the phone.
- **`nest` records when a Drafter starts**, at `started` and at `hand-over`.

## 0.102.0

- **One Drafter per Lead.** The new `nest hand-over` gives an accepted Drafter the Lead's next job in its own folder, on a new branch the Lead makes there, so a new start is only the fallback. It needs the last job committed, a clean folder, this Lead's accepted Drafter and the session still in the app, and it starts rounds, checks and approvals at zero. A long history (`nest.lead_refresh_percent`, or 3 jobs when the context is not given) needs a new Drafter, and a moved-up model goes back to the default.
- **`accept` and `drop` take the Drafter's file area and extra tools away**, so it can edit nothing between jobs. The gate itself is unchanged.
- **`nest drafters` lists a session once**, and not for deletion while any job it held is open or unmerged.

## 0.101.1

- **Every plugin takes the common activity words** `implement`, `fix`, `write` and `docs`, so `nest` no longer refuses one a plugin does not list. This covers installed plugins and those Orchestra has built-in words for; any other name is refused as before. A plugin's own word for one of them still wins, and a word it does not list adds no tools. Any other unknown word is still refused.

## 0.101.0

- **A persona can name another plugin as optional.** With `optional_personas` in its `persona.json`, `routines check` no longer reports what its aliases, flows and conduct routines need from that plugin while it is off or not installed.
- **Only the report changes.** Running the alias or the flow still fails and says what to turn on, a review gate is never optional, and other plugins are reported as before. A value that is not a list is ignored.

## 0.100.0

- **QA can be a build step.** A last line `foundry qa` in a review gate runs Foundry's `qa.py run` on a throwaway commit of the working tree once the check, the review and any persona gates have passed. A one-turn implementation whose gate lists it needs `--ticket <number or file>`. A failed criterion or a proven Critical or Medium finding goes to a fix round and QA runs again; could not check (including a question QA would ask you) ends the run as `stopped (QA could not check)`, neither a pass nor a failure. It is not run when the branch has someone else's commits or nothing is left of the budget, and never with `--asked` or `--allow-network`.
- **Under nested sessions the Lead runs it.** `nest draft --routine <name>` and the new `nest qa`; `accept` waits for a pass on exactly the current diff.
- A gate that does not list `foundry qa` is unchanged.

## 0.99.3

- **`typecheck/README.md` names the local check** (`scripts/ci.py`); the GitHub workflow it named is removed.

## 0.99.2

- **The persona test's project has stand-ins for the two project routines `ink-version` and `ink-carriers`,** as it already had for `ticket`, so a persona's flow may run them. A test also shows that a persona flow naming a routine nobody has still fails. Tests only; nothing changes in how Orchestra runs.

## 0.99.1

- **`nest place` accepts a folder the app reused.** The app keeps the worktree of a deleted session and may give it to a new one, on a new branch; `place` refused every folder any Drafter had had, which stopped a Lead. It now accepts one only when every Drafter recorded there is accepted or dropped, the app shows its session deleted (its `deleted_<id>` file, and no record of the session), the folder is on another branch than each of them had, the app has the new session on record with this folder, and `git status` shows nothing, nested checkouts included. The other checks are unchanged. A record without a session or a branch still refuses, and so does anything that cannot be told.
- **The earlier Drafter's mark loses the file areas in that folder.** What it had is kept in the mark, so the session's cost is still found.
- **`nest drafters` leaves out sessions the app has deleted**, which have nothing left to delete and whose old folder may now be another's.

## 0.99.0

- **A check step can list items, so a flow asks only when it needs to.** `items = true` on a flow's `check` step makes its outputs the JSON array of non-empty strings on the last line of its standard output. A `for_each` step over them can run a flow with an `ask`; with `[]` there is no question and the flow goes on. The items also appear among the flow's outputs.
- **A step that cannot say fails:** a command that exits non-zero or does not finish, nothing printed, or a last line that is not such an array. A failed step lists nothing, so the steps over it do not pass.
- **`for_each` over a step that never lists outputs is refused** (an `ask` step, or a `check` step without `items`), by `routines check` and at flow start. Before, the step passed with nothing to repeat over. A routine that does this has to change.

## 0.98.0

- **A routine or flow key that requires Foundry's review.** `review_required = true` in an implementation or flow routine, or `--require-review` on the build start. A flow's key applies to every implementation step below it, nested flows included.
- **A required run fails, and says why, when the review does not happen:** Foundry is not found (Orchestra's own reviewer does not stand in), the run is not one-turn (it fails at start), or the last change was not reviewed. A run that requires the review and names no Foundry gate is not started. The report's gate line says the review was required.
- **It only requires.** The key takes `true` and nothing else. Without it, runs behave as before.

## 0.97.0

- **A routine or flow key that also sends Foundry's medium findings back to a fix round.** `gate_fix_levels = ["medium"]` in an implementation or flow routine, or `--fix-levels medium` on the build start, adds levels to those of `playbook.counsel_fix_levels` for the review gate. A flow's key applies to every implementation step below it, nested flows included.
- **It only adds.** The setting, the routine, the flows and the flag add up, and none removes a level another gives. With nothing added, the setting is used as it is. A value that is not a list of `critical`, `medium` and `low` is reported by `routines check`; a bad `--fix-levels` stops the start.

## 0.96.2

- **Nested Drafters work in worktrees the app makes for them.** The app refuses a session's edits to a worktree that is not its own folder, so a worktree made by the Lead could not be edited. `nest draft` now takes `--area` (a folder from the repository's root) and `--from` (a local branch), and prints a start with `use_worktree`. The Drafter has no file area until the new `nest place` records its worktree, after checking it against the folder the Drafter's session started in. The Drafter cannot set or change its area.
- **A move up keeps the same Drafter session and worktree** and changes its model. `move-up --refused` is gone.
- **`nest drafters` lists only sessions that are safe to delete** (dropped, or accepted and merged into the main branch) and names the others under `Keep:`, because deleting a session removes its worktree and branch.
- A placed Drafter's hooks read the project's settings, which its worktree does not hold.

## 0.96.1

- **The Drafter bench keeps its run copies inside the repository** (`.bench-runs/`, ignored by git), so a Drafter started in the repository folder edits them without asking. `next` refuses when run from a folder that does not hold them.
- **The bench stops if it changes under itself:** a task, a check or Orchestra's scripts, config or hooks that differ from what `init` saw refuse every further step.

## 0.96.0

- **`orchestra.py slot acquire|release`**: the resource gate for a job outside the hook (Foundry's QA run). It decides as the hook does, and releases only the slots it handed out.

## 0.95.0

- **The Drafter gate takes a bench cap.** A Drafter prompt with `bench-cap` and `bench-run` header lines is refused every tool once its run's cost is within $0.25 of the cap, or cannot be priced, and may read and search only inside its file area. Unusable lines refuse every tool. A Drafter without them is unchanged.
- **A bench of Haiku and Sonnet Drafters** (ticket 112): `bench/drafter/bench.py` runs the sixteen runs, refuses a run whose Drafter ran on the wrong model, and reports by the rule in `bench/drafter/RULE.md`.

## 0.94.1

- **A Lead's starts are recorded wherever its folder is.** The hook also records a `start_session` attempt for a session that a jobs file names as a Lead, or as the Conductor of an open job, even when `nest.enabled` is off for the session's folder, such as a parent of the project. With Orchestra off, nothing is recorded.
- **A refused move-up keeps the Drafter's rounds and findings.** They stay on its record as `earlier_rounds` and `earlier_findings` when the count starts again on Sonnet.
- The Lead and Conductor rules say that a fresh session also needs `background` text, and that "done" quotes exactly what the check needs, a trailing newline included.

## 0.94.0

- **A persona's `owns` is checked.** A build or flow run of `<persona>:<routine>` reports every file it changed outside the persona's `owns` and the files you named. The setting `personas.owns_mode` is `off`, `warn` (the default) or `enforce` (the run fails, also when the check cannot run).
- A flow with `owns = "enforce"` and a build started with `--owns enforce` require enforcement whatever the setting says.
- `routines check` reports an `owns` entry that is not a valid glob.

## 0.93.0

- **An ask step can take its options from a check step** (`options_from = "<id>"`, in place of `options`): the lines the step printed, 2 to 10 of them, each at most 40 characters. `routines check` and `flow show` know the key.
- A flow question that lists HTML files is shown in the browser pane before it is asked.

## 0.92.0

- **A flow step can run a persona's job pack** (`pack = "<persona>:<job>"`), only for a persona that is installed and switched on. It is capped at the lower of its own cap and what the flow has left, its sessions are charged to the step, and `flow-stop` stops it.
- **`{<step>.result}`** is what a finished check step printed (at most 20000 characters), or a pack step's result as JSON.
- **A step can be left out**: `unless = "<input>"`, or `optional = true` on a `run` or `pack` step whose persona, routine or job is not there. It is `not run`, never `pass`; the report lists such steps and why.
- A step that ran its `else_run` says so in its note.

## 0.91.1

- **A headless stage starts with at most what is left of its run's cap.** This covers implementation, port and flow stages (`--max-budget-usd`). Claude Code checks it between turns against its own estimate, so a run can still end slightly over. A stage stopped there is not tried again, and a failed attempt's cost counts. A flow's implementation step is also held to what the flow has left.

## 0.91.0

- **Plugins declare their activity words.** A Drafter's title takes its word from the plugin's `persona.json`, so a new plugin brings its own with no change to Orchestra. `routines check` names every job and routine of a switched-on persona that has no word. Update your other plugins along with Orchestra.

## 0.90.1

- **The Config gate reads shell commands more strictly.** A few unusual ways of writing a command are no longer treated as understood, so the gate stops them.

## 0.90.0

- **Cost of nested sessions.** The Costs page has a new "Nested sessions" section: Conductor, Lead, job and Drafter with dollars, tokens and time, and totals per level. Orchestra keeps each session's figures, so a deleted session still counts. A figure it cannot work out shows as unknown.

## 0.89.2

- **Fewer false stops from the Config gate.** A command that names folders with variables set at its start, or writes to a quoted path with a space, now passes when Orchestra can read the whole command for certain and nothing it writes is guarded. Writes to your settings, the approvals, Orchestra's own records or its plugin files are stopped as before, and any other command is judged as before.

## 0.89.1

- **Lead checks** (with `nest.enabled`). `nest check` runs the check command and records the result, in place of `nest ready` and `nest result`. `nest diff` names files git ignores in the area that are new or changed, and `nest check` and `nest accept` wait until each is named with `nest explain`. A `diff` after a check means the check is run again.

## 0.89.0

- **Drafter rounds, moving up to Sonnet, and noticing app changes** (with `nest.enabled`). `nest round` counts the rounds a Lead sends one Drafter, up to `nest.max_rounds`, and says when a Haiku Drafter's job moves up (`nest move-up`) or the Lead asks the conductor. A new hook records each `start_session` attempt; `nest starts`, `nest start-result` and `nest fallback` say what the attempts mean, and after a new app version a Lead takes few jobs. `nest stalled` lists unfinished jobs with no working session. See the README, Leads and Drafters.

## 0.88.0

- **Leads and Drafters, off by default.** With `nest.enabled`, the conductor starts one Lead per plugin for each release or job, and the Lead directs Drafter sessions that only edit files. `orchestra.py nest` keeps the jobs and handover files, builds the titles, and accepts a Drafter's work only when its diff was printed, the check passed and nothing outside its area changed. New settings `nest.*`. Without the setting, conducting is as before. See the README, Leads and Drafters.

## 0.87.0

- **The hub draws a page for a plugin with no app of its own.** A `persona.json` whose `app` declares only a `title` and an `icon` gets a sidebar entry and a page: whether the plugin and its routines are on, its commands, its routines and its recent runs. It is listed once installed, switched on or off. The runs list now says which plugin each run belongs to. See the README, The hub.

## 0.86.0

- **The Drafter gate.** A session whose first prompt is marked `[orchestra: drafter]` may read files and edit files in its job's area, and nothing else: an allow list that refuses when it cannot tell. A persona may add exact tools for an activity. `orchestra.py drafter status` and `drafter confirm --job <id>` say whether the gate is on and whether a job's session is marked. It never approves a call. See the README, Drafter sessions.
- The conductor-started mark is now also read when the app puts a Background section before the prompt.

## 0.85.1

- Approving or undoing a model now follows the other approvals: it needs a yes recorded from you, your own terminal or the app's button, and the change is announced and listed under Gates.

## 0.85.0

- Phones sign in again once: a phone’s cookie no longer opens anything by itself.

## 0.84.3

- The app sends another plugin's server its token only after that server proves it holds it. A server from before this check (Foundry before 0.25.4) is left alone and a new one is started.

## 0.84.2

- A Foundry findings file that cannot be read is no longer taken as "no review": the merge check says so, asks in the blocking modes and warns in warn mode.

## 0.84.1

- A run's start line names the model of the agents its stage pack really starts, for port jobs too, including a model you map or force yourself.

## 0.84.0

- **A yes is checked before it is recorded.** It counts when it comes from your own session or your own terminal. When Orchestra cannot tell, nothing is recorded, you are told, and the gate asks again. A `! ...` command typed inside a session is not your own terminal.
- You are told in one line each time a yes is recorded, used, or a gate setting is changed through Orchestra. Gates in the app lists your yeses, and can withdraw an open one.
- The record of approvals has its own folder; if it is changed outside Orchestra, every open yes lapses and you are told. Approvals recorded before this version have lapsed: you will be asked again.
- Writes to Orchestra's own records are refused, and changes to its settings or running code are asked about.
- This makes a false yes harder and easier to see. It cannot make one impossible: a session runs with your own rights.

## 0.83.0

- **Approve a new model with one click.** Settings shows the current and the new model side by side with their prices, whether your Claude Code is new enough, and the pinned models that stay as they are. One click moves that family in every plugin; "Go back to …" undoes it; "Not now" hides it until something about it changes. The same from a command: `/orchestra:create models`.
- Nothing changes without your yes. An agent that runs the approve or undo command is stopped until you say yes. With Orchestra or its mod off, agents run Claude Code's own latest model of their family.

## 0.82.1

- Out-of-range `gates.budget.warn_at` percents are reported like any bad setting.
- An edit that cannot be recorded, and an unreadable plan-limit reading (now "unknown"), are said once a session.
- Merge gate: a push that names no branch when git cannot say it, a branch git cannot say during the checks, or a merge check that fails now asks in the blocking modes and warns in warn mode.
- A damaged rates or routine file gives a clear message.

## 0.82.0

- **Orchestra looks for new models once a week.** It reads three public Anthropic pages (models, prices, the Claude Code version a model needs), sends no key and nothing about you, and records what is newer as a proposal. It never switches a model; the next session says one line about it. Settings has the switch and a Check now button.
- A page that cannot be read or does not look as expected changes nothing, and the error is shown.
- A fast call on a model found this way is priced as an estimate, and marked as one.

## 0.81.2

- The approvals rule no longer stops commands that only search, show or write documents about approvals. Recording one is still blocked, and the stop now names its gate call so it can be reported.

## 0.81.0

- **One place says which model each family means.** Agent files, packs and defaults name a family (haiku, sonnet, opus); Orchestra holds the approved model of each in its data folder and applies it, to headless runs itself and to in-session agents through its mod. A full id you or a project wrote stays pinned. Nothing changes which model you run today. An agent that ran another model says so.
- With Orchestra off (or mods disabled), agents run Claude Code's own latest model of their family.

## 0.80.1

- **Security: the atlas page is isolated from the app.** It works as before; its ticket data now comes with the page.

## 0.80.0

- **Models are shown by name.** Cost reports, the app's charts, tables and settings, gate and Digest messages and errors say "Opus 5.6", not `claude-opus-5-6`; where you must type an id, the name stands beside it. Ids in settings, records and commands are unchanged.
- **A chart's total no longer covers a very small column.**

## 0.79.0

- **A bad setting costs only itself.** A wrong type, an out-of-range value or an unknown key used to stop every hook silently, switching all gates off. Now that one setting falls back (a project's to your own value, then the default), everything else applies, and you are told once a session which file and setting is wrong; `/orchestra:info status`, the status line and the Settings page show it until fixed. A file that is not a JSON object is skipped whole. Saving still refuses bad values.
- **A paid run does not start on a bad spending limit**, unless you give `--max-usd`.
- A whole number written as `3.0` is accepted.
- A hook that fails says so once a session instead of only logging it.

## 0.78.2

- **An old Python is said plainly.** Orchestra needs Python 3.11. Under an older `python3` its hooks used to crash, leaving the gates off unnoticed. Now they do nothing, block nothing, and say so once a session; the status line and command line say why; `/orchestra:info status` shows the Python in use; `install.sh` warns.

## 0.78.1

- **A pack's `max_usd` never raises your limit.** Without `--max-usd`, a build, port or job pack run is capped at the
  lower of the pack's `max_usd` and `playbook.max_usd` (else `gates.budget.cap_usd` in modes ask and enforce). 0.77.0
  and 0.78.0 let the pack's figure win even over a lower one of yours. `--max-usd 0` now removes the pack's cap on a
  job pack run too.
- **Sonnet 5.6.** `digest.step_up_model`, `playbook.counsel_model` and the built-in fallbacks name `claude-sonnet-5-6`, and the app's model list adds Sonnet 5.6 and Opus 5.6 (the older ones stay, so a saved choice still shows). A headless run uses the `claude` on your PATH: update it if it is older than your Claude app.

## 0.78.0

- **Claude Opus 5.6 and Sonnet 5.6 have prices.** `rates.json` had no row for either, so their runs were only
  estimates. Rates read from the pricing page on 2026-12-26; the other rows had not changed. A new test fails when a
  plugin's agents, packs or Orchestra's default settings name a model with no price.
- **A stage pack may set `max_usd`.** It caps a build or port run of that pack, after `--max-usd` and before
  `playbook.max_usd`, as a job pack's does. Before this a stage pack's cap was ignored.

## 0.77.0

- **A dollar cap for job pack runs.** `pack-start --max-usd <dollars>`, a pack file's `max_usd` (a number above zero),
  `playbook.max_usd`, then `gates.budget.cap_usd` (modes ask and enforce) set a cap, in that order, as for a build. The
  cost is checked before each agent attempt and after each one ends; at or above the cap no agent starts and the run
  ends `stopped`, with a note starting `budget:` (the result object says `result: "stopped (budget)"`). Each agent also
  gets `--max-budget-usd` (what is left, divided by the agents of its step that run at once). A run can still overshoot
  by the agents already running; `--max-budget-usd` is a client-side estimate and has not been tested on a paid run.
  A run with no cap behaves as before.
- **A recorded cost, and an unknown cost is not free.** The result object and the run state add `cost_usd`,
  `cost_estimated_usd`, `cost_unknown` (session ids) and `cost_note` (`cost_missing` stays). A model with no entry in
  `rates.json` is priced as an estimate at the dearest model's rates and marked as one; a session with no readable
  transcript is unknown. A capped pack run, a capped build and a flow stop when a cost is unknown (a build says
  `RESULT: stopped (budget)`; a flow, its "could not be read" stop, no longer a raw ledger error).
- **A build's persona gate** passes its pack the build's remaining budget as the pack's cap, and its cost is in the
  build's total.

## 0.76.0

- **`else_run` on a flow step.** A step with `run = "a:b"` may add `else_run = "c:d"`: when `a:b` cannot be loaded
  (its persona is not installed or not in `personas.enabled`), the step runs `c:d` instead. One step, one id, so later
  steps still read `{<id>.outputs}`. `routines check` and a flow's start use the same choice. Charter's
  `idea-to-publish` uses it to run `compass:idea-to-spec` when Compass is on.

## 0.75.0

- **Persona aliases.** A persona's `persona.json` may map an old routine name to a new one:
  `"aliases": {"charter:idea-to-spec": "compass:idea-to-spec"}`. A name no routine has runs the new routine and the
  run's start output says which name replaces it. A routine that still exists under the old name wins over the alias. An alias to a
  persona that is not installed or not enabled fails, naming the persona and what to enable. `routines check` reports a
  bad alias, a loop, a chain, two personas claiming one old name, and a missing or switched-off target.
- **Choices in `ask`.** A flow's `ask` step takes `options = ["A", "B", "stop"]`: the answer must be one of them (anything
  else is refused and the run keeps waiting), `stop` ends the run, and a later step reads the choice as `{<id>.answer}`.
  A missing or unreadable answer fails that step; it is never a choice. An `ask` without `options` is unchanged.
- **`owns` written down.** `docs/routines-design.md` says what `persona.json` `owns` does: nothing reads it yet.

## 0.74.0

- **Any persona can supply a review gate.** `review_gate` takes more lines after Foundry's: `foundry sovereign` then
  `atelier ui-review`. A persona's gate runs only if the persona is installed, lists the routine under `gates` in its
  `persona.json` and has a job pack of the same name; the gate runs that pack after the review passes, in order, and
  its script steps print `result: {"findings": [...]}`. Critical and medium findings go back to a fix round (low ones
  only warn) and every gate then runs again. A gate that cannot run, fails twice or returns no findings list ends the
  run as not passed, never as a pass. Foundry's `foundry <routine>` and `counsel-review <routine>` lines work as before.
  Persona gates run in one-turn builds; a build run in the session ends as not passed rather than skip them.

## 0.73.1

- **Always-loaded text is under the 600-token budget.** The descriptions of `conduct`, `create`, `info`, `routines` and `run`
  are shorter (728 to 422 tokens by `check_context_budget.py`). Each still says when to use it and keeps the words people
  type (conductor, unit, record, compare, routines, cost, status, open). No skill was renamed or removed.

## 0.73.0

- **A finished session no longer counts toward `max_sessions`.** The session registry kept a session for the whole
  active window (15 minutes) after its last tool call, so headless sessions that had already exited were counted as
  "working at once" (found when a batch of 10 short sessions was stopped as "14 sessions are working at once"). A
  record whose process (`pid`) is gone is now dropped when sessions are counted. A record with no usable pid still counts.

## 0.72.1

- **The atlas's "← Library" link stays in the hub.** In the local copy of an atlas, that link (the published atlas's
  link to the Library artifact on claude.ai, where the person had to sign in) now goes to Charter's page in the hub, as
  the hub's own Back does. The page server adds to the atlas's `index.html` the script it already added for outside
  links; a click on `.libback` asks the hub (a message to the page that frames it) to open `#/charter`, and an atlas
  opened on its own goes to `../../#/charter`. The published artifact is unchanged and keeps linking to the Library.
  Charter's builder is unchanged. The only claude.ai address in the atlas's pages is that link (20 copies, one per
  page); every other address in it is relative.
- **The atlas page says when its local copy is behind.** The local copy is the build committed in the project's folder,
  so it stays old until that folder is pulled or `/charter:run` builds it again, while the hub's figures come from the
  last publish. The page now compares the two and shows, for example, "Local copy: 64 of 70 tickets closed; the
  published atlas has 65 of 70", with what to do.

## 0.72.0

- **The 5-minute cache is benched, and it stays off.** `bench/implement-weight-notation/run.sh <off|5m|ab>` runs one small
  change through `/foundry:run implement` (whose stages are headless) with `playbook.cache_5m` off or on, and `report.py`
  prints the two arms with their spread. Result, 5 runs a side on Opus 5.5 with Haiku and Sonnet stages (the 5-minute arm
  has 6, the first being the check that its stages really write 5-minute cache): 1 hour $0.215 mean ($0.208-$0.219),
  5 minutes $0.218 mean ($0.209-$0.230), +1%, within spread, check passed 11 of 11. The stages' first calls did move: they
  wrote 5-minute cache (978 / 2,805 / 6,537 tokens in the first run) and no 1-hour cache, and their cost fell about a
  quarter ($0.099 to $0.074 for the three first calls) but the main session's own 1-hour writes dominate the run, so the
  total did not move. The port task cannot show this setting: its stages are Agent calls in the calling session. The bench's
  `port-regex-partial` `playbook-5m` and `cache-ab` modes, added in 0.70.0, are removed for that reason.

## 0.71.0

- **Hooks start faster: a hook imports only the modules its handler uses.** `hook.py` imported every Orchestra module
  (gates, playbook, packs, resource and the rest) before it looked at the event. They now load on first use, so a Read
  or Bash hook no longer pays for the playbook and the 13 gates. Median of 15 on this machine, per hook call:
  `pre-read` 109 to 44 ms, `post-read` 110 to 41 ms, `pre-gate` 116 to 66 ms, `post-bash` 109 to 49 ms (a bare
  `python3` start is 19 ms). Behaviour is unchanged (Digest cache hits, read gate, output filter, re-read counting,
  SubagentStop results, the 13 gates, NEVER_BLOCK, approvals and the gate log); every existing test passes unchanged,
  and a new test checks that a Read hook does not load the gates, playbook or packs. No hub client or in-process
  module was needed: the spawn is 19 ms, the imports were 90.

## 0.70.0

- **A 5-minute prompt cache for headless stages, and `--strict-mcp-config` on every `claude -p`.** New setting
  `playbook.cache_5m` (off by default): when on, the one-turn runner's stages and job pack agents get
  `CLAUDE_CODE_PROMPT_CACHE_TTL=5m` and `CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL=5m`. Foundry's gate review, its
  automatic-review report writer and the Digest accuracy bench now pass `--strict-mcp-config` too, so no connector's
  tool schemas load into them; tests fail if any runner's argv lacks it. Digest's reader is an Agent-tool subagent,
  so the caller's session covers it. The bench has `port-regex-partial/run.sh (see the bench).
  The default is unchanged until a bench shows a saving beyond the spread.

## 0.69.0

- **The hooks module, app logic and mod tests type-check.** `tsc` was reporting 63 errors, most because the declarations
  beside the mod came from the 2.1.289 command line while the desktop app runs 2.1.353 (`hookEnv`, `AbovePromptList`,
  `session.info` and the rest exist there). A copy of the 2.1.353 declarations is now kept in `typecheck/`, and a new
  workflow, `orchestra typecheck`, runs `tsc` with the app's own TypeScript on every pull request that touches Orchestra.
  Code changes are type-only: index reads in `costsView.ts` and the tests, and the probe's `openButton` matcher as a
  pattern. No behaviour changes.

## 0.68.0

- **A budget-stopped run is its own result.** The report's first line is `RESULT: stopped (budget)` for a run the
  budget stop ended, whatever its check said; before, a passing check read `RESULT: pass` though the reviewer never saw
  the work. The runs list shows `stopped` (warn tone, counted under needs attention, not as failed), and the routine's
  pass count leaves it out. Other runs are unchanged.

## 0.67.0

- **The Gates page names a pending mode key in words.** "gates.destructive.mode: this project asks for off, now ask"
  now reads "Destructive gate: mode: this project asks for Off, now Ask (stop and ask)".

## 0.66.0

- **The gates close four detection gaps.** A command with two destructive steps now asks once under a combined id
  (the log entry's `covers` lists it and each step); one yes, by question or typed `approve <id>`, covers the
  combination or either step, and is one use. Scripts fed to python, node, ruby, perl, deno or bun (a here-document, or
  the string of `-c` / `-e` / `--eval`) are read too, with quoted lists such as `['git', 'reset', '--hard']` taken as
  command text, and the new `gates.destructive.script_patterns` (`shutil.rmtree(`, `os.remove(`, `fs.rmSync(` and the
  like) apply to scripts only. `--note`, `--summary`, `--text`, `--msg`, `--annotation` and `--desc` now carry text, as
  `--body` does. A session past `gates.concurrency.max_sessions` (the earliest `first_seen` sessions keep going) is
  stopped at Bash and edit calls, not only at an Agent call; at `warn` it is logged once per session.

## 0.65.0

- **The Gates page has an Accept button.** Each project override waiting for your yes is listed with what the project
  asks for and what is in force now, with "Accept for this project" (and "Accept all" for two or more) and an Undo.
  `POST /api/gates/accept` only accepts keys that are pending right now, and only with the page's token; a project
  file still cannot write the accepted list. `describe` rows that are pending carry `pending_value`.

## 0.64.0

- **The old `build` and `port` skills are gone.** `/orchestra:build` and `/orchestra:port`, typed, are answered by the
  old-names table (`/foundry:implement`, `/foundry:run port`); the model's Skill tool no longer finds them, so briefs
  that name them must say `foundry:implement` or `foundry:run`. Their descriptions leave every session's context.
- **The Flavor digest is capped at 600 characters** (`flavor.max_chars`, was 1500), to cut what every session starts with.

## 0.63.0

- **The Destructive, Outward and Config gates no longer read plain text as a command.** A commit message, a pull request
  `--body` or `--title`, an `echo` or `printf` string, and a here-document body (unless it is fed to a shell) are
  ignored, so a message that mentions a reset or a push is not stopped. What runs still counts: `bash -c '...'`,
  `sh -c`, `eval "..."`, any quoted string with a command substitution in it, `psql -c "..."`, and a here-document fed
  to `bash`. The Config gate now also looks inside a `bash -c` string for writes to guarded files.

## 0.62.0

- **A "for this run" or "for this project" yes reaches the session that asked.** When a conductor answers a relayed
  question, the yes was scoped to the conductor's own session, so the nested session's call asked again. It is now
  scoped to the session (and project) recorded in the gate log for that call id; a typed `approve <id> run` for an id
  that was never asked still falls back to the answering session.

## 0.61.0

- **A yes to a destructive or outward call follows the action, not the whole command.** The call id is made from the
  step that trips the gate (a recursive file removal of named folders, a pull request creation), so one approval
  covers the same action asked again alone or inside a longer command, and a different action gets a new id. (The
  Config gate already keyed on the guarded files, the MR gate on the pull request.)

## 0.60.0

- **The Budget, Escalation and Fix-round gates are built.** They sit on the run limits (`playbook.max_usd`,
  `playbook.confirm_step_up`, `playbook.max_fix_rounds`) and add conductor notices, settings and an "ask what to do"
  outcome; mode `warn` changes no run. Budget (run scope only; no session or day budget, no downgrade) queues one notice
  per `warn_at` percent (default 70, 90) and at the cap, applies `cap_usd` to a run with no budget of its own, and with
  `at_cap` ask words the outcome to ask whether to raise the budget. Fix-round notices the last round and the used-up
  rounds, can only tighten the limit with `max_rounds`, and with `at_limit` ask words the outcome to ask for more
  rounds. Escalation notices the step-up, can end the run before it (`allow_step_up` off, `max_step_ups` 0) or turn
  on `confirm_step_up` (`ask_above`); `effort_cap`, `strong_models` and per-stage effort are not built. A project file
  cannot loosen any of the new settings without your yes.

## 0.59.0

- **The MR gate no longer reads a shell redirect as the pull request.** `gh pr merge --squash 2>&1 | head` took `2>&1`
  for a branch name and stopped the merge with "CI state unknown". Redirects (`2>&1`, `>file`, `&>log`) are skipped.

## 0.58.0

- **The MR gate checks the pull request a merge command names.** `gh pr merge <number|url|branch>` (and `--repo`/`-R`)
  now looks at that pull request's checks and files, not the current branch's, so a merge run from another worktree
  no longer reads as "CI state unknown".
- **An approval follows the action, not the command text.** The gate call id for a merge is made from what is merged
  (the pull request, or the folder and branch when none is named), so a yes to one call covers the same merge asked
  again, alone or with other commands around it, from any session.

## 0.57.0

- **The MR gate runs `gh` where the merge command runs.** It used the folder the session was started in, which need
  not be the repository, so `gh` found no pull request and every merge read as "CI state unknown". It now uses the
  tool call's own working directory (and a leading `cd <folder> &&`). Text inside a here-document (a script that
  mentions `gh pr merge`) is no longer taken for a merge command. "No Foundry review found" is now said to be a fact,
  not a blocker, unless `gates.mr.require_review` is on.

## 0.56.0

- **A hard dollar budget per run (ticket 65).** `playbook.max_usd` (0 = no limit) or `--max-usd` on `implement-start`:
  before each stage the runner prices the run's headless stages, and a stage that would start at or after the budget
  is not started. The run ends cleanly with the outcome `budget:` and a report with a `Budget:` line. A stage already
  running is not cut off. If the prices cannot be read the limit cannot be checked and the run goes on.
- **A pause before the step-up.** `playbook.confirm_step_up` (default off) or `--confirm-step-up`: the run stops before
  the step-up to the session's model, `implement-wait` prints the question, and `implement-confirm --yes|--no` answers
  it (yes starts the runner again, no ends the run).
- **A per-run fix-round override.** `drive()` takes `max_fix_rounds` (the implementation's `--max-rounds` already set it
  at start), `max_usd` and `confirm_step_up`.
- **`playbook.limits(state)`** returns the budget, spend, fix rounds, step-up and pause state for the Gates session.
- A project file can tighten `playbook.max_usd` and `playbook.confirm_step_up` but loosening them waits for your yes.
  Both are on the Settings page.

## 0.55.0

- **The long bench task starts the playbook headless again.** The runner asked for `/orchestra:port`, which only
  prints that it is now `/foundry:run port`, so every Orchestra-on run recorded a failed $0 run. It now sends
  `/foundry:run port ...` and allows the Skill tool.
- **`bench/report.py` leaves failed $0 runs out of its figures.** They are shown as a count ("+N failed $0 left out")
  and the records stay on disk; a failed run that cost money still counts. The per-run table no longer crashes on a
  record with an empty `tokens_by_kind`.

## 0.54.0

- **The MR gate only waits for checks that a workflow would run.** With workflows in the repository and no checks yet,
  the gate reads each workflow's `pull_request` and `push` `paths` and `paths-ignore` filters and compares them with the
  pull request's files (`gh pr view --json files`). If no workflow would run for those files it passes at once ("no CI
  for these paths"); if one would, or a filter cannot be read, it waits up to 60 s and asks.

## 0.53.0

- **The bench stops at once when its copy of llama.cpp is missing.** `bench/run.sh` and the `port-regex-partial`
  runner exit with a message when the bench copy is missing or unbuilt, instead of failing every repeat quietly.
  `run.sh` and `llama-size-suffix/check.sh` are now executable (the repeat loop needed it).

## 0.52.0

- **The MR gate no longer passes a pull request whose checks have not started.** When `gh` shows no checks and the
  repository has a `.github/workflows` file, the gate re-checks for up to 60 s and then asks (pending). With no
  workflows it still passes at once. The merge hook's time limit is now 90 s.

## 0.51.0

- **The Plan-limit gate.** Orchestra reads the 5-hour and weekly percent the status line saves and reacts: each time a
  window first reaches a warn or stop level it queues one conductor notice and tells the next session you prompt
  ("Plan limit: 5-hour window at 85% (resets in 1h 20m); weekly at 40%."). In `ask` or `enforce` mode a stage agent's
  Agent call at a stop level asks first, and the engine ends an implementation run before its next stage with a
  `plan-limit:` outcome (`at_stop`: `ask`, `finish_stage` or `stop`; a stage that is running is never cut). The mode
  defaults to `warn`, which never stops anything. A reading older than `stale_minutes` (15) is ignored. A project file
  cannot lower the mode, raise a percentage or move `at_stop` toward ask without your yes. There is no model downgrade
  in this version.

## 0.50.0

- **The MR gate treats a repository with no CI as passing.** When `gh` answers that the pull request has no checks,
  `session_after_checks` counts CI as satisfied ("no CI is configured"). Failing and pending checks, `gh` missing or not
  answering, and a push with no pull request still count as not green.

## 0.49.0

- **The Gates page names the new gates' settings.** MR, Automation, Concurrency and Scope show plain labels instead of
  raw keys (and no longer say "not built yet"), with friendly names for their choices.

## 0.48.0

- **The MR gate.** A Bash command that merges (`gh pr merge`, `glab mr merge`, `gh api .../merge`, or a `git push`
  of `main`/`master`, also `HEAD:main`) now stops and asks. `gates.mr.who` is `user` (default), `conductor` or
  `session_after_checks`; the last lets the session merge only once CI is green (`require_ci_green`) and the latest
  Foundry review of the branch has no open Critical finding (`block_on_critical`; `require_review` also counts a missing
  review as unmet). Unknown CI state counts as not green. `device_checks_required` is listed in every ask and always
  forces one. `conduct.merge_without_asking` keeps working as an alias for `session_after_checks` while you have not set
  `who`. Other commands cost nothing extra.
- **The Scope gate.** After each draft or fix stage of an implementation run the engine counts the changed or new files
  outside the declared area (`max_extra_files`, default 3) and the lines changed (`max_changed_lines`, 0 for no
  limit). In `warn` mode it logs the decision and adds a "Scope:" line to the run report; in `ask` and `enforce` it
  ends the run with a `scope:` outcome, and with `at_limit` `ask` the outcome tells the caller to ask you whether to raise
  the limit or accept the extra files.
- **Settings.** A project file may not loosen either gate: a lower mode, `who` moved toward `session_after_checks`,
  fewer required checks or default branches, a higher limit, or `at_limit` `ask` over `stop` is ignored until you accept it.

## 0.47.0

- **The bench takes a repeat count.** `bench/run.sh <task> <on|off|both> [repeats]` and the `port-regex-partial`
  runner (`all [repeats]`) repeat a run, default 5, alternating the arms one after another without anyone present; a
  failed run is reported and the next goes on. `bench/report.py` shows each arm's mean, min-max and number of runs,
  and marks a difference "within spread" when the two arms' ranges overlap (the ledger's comparison uses the same
  rule), since two runs per arm could not separate effects under about 20%.

## 0.46.0

- **The bench report's overhead table shows each headless stage.** `bench/report.py` reads
  `playbook.headless_first_calls` (inventory, draft, review and the gate) and shows each stage's first-call cache split,
  overhead and share of its cost; records without it fall back to per-agent figures.

## 0.45.0

- **A playbook run's record holds every headless stage's first-call split.** `orchestra record` writes
  `playbook.headless_first_calls`: per stage, the first call's 5-minute and 1-hour cache writes, cache read and
  overhead dollars, summed over the stage's sessions and a gate's hunter and reviewer sub-agents, with the stage's
  whole cost beside it.

## 0.44.0

- **Each agent's first-call cache split is recorded, and the report shows the harness overhead.** A run record's
  `by_agent` entries now hold `first_call`: the first call's 5-minute and 1-hour cache writes (kept apart), its cache
  read, and `overhead_usd`, the dollars those cost (Claude Code's prompt and tools, not the work).
  `runner.headless_prefix` gives the same per headless stage. `bench/report.py` adds a table with each agent's
  overhead next to its whole cost and the overhead's share. Older records have no `first_call` and are skipped.

## 0.43.0

- **The Automation gate.** `gates.automation.*` says when an automated agent may run: `windows` (like
  `Mon-Fri 08:00-22:00`), `quiet_hours` (like `22:00-07:00`, crossing midnight, winning over windows), `weekdays_only`
  and `applies_to` (`engine` for a run start, `agent` for a Foundry, Charter or Orchestra stage agent). It is checked at
  `run-start`, `implement-start`, `build-start` and `flow-start`, and by a new PreToolUse `Agent` hook,
  `pre-automation`. Your own interactive session is never held back. Default mode is `warn`, and with no windows it
  does nothing.
- **The Concurrency gate.** `gates.concurrency.*` keeps a machine-wide record of active sessions and of who last edited
  each file, in the Resource gate's machine folder. `max_sessions` caps sessions (0 is no cap), `max_writers_per_file`
  stops two active sessions editing one file, `active_minutes` says how long a session counts, and `cleanup: report`
  adds one line at session start naming finished worktrees already merged into `origin/main` (it never removes any).
- **Settings.** A project file that loosens either gate (a higher cap or 0, more windows, fewer quiet hours, a shorter
  `active_minutes`, `cleanup: off`) is ignored until you accept it.

## 0.42.0

- **The Config gate no longer stops reading CLAUDE.md, settings or memory.** It guessed a write from any `>` or `rm`
  anywhere in a command, so `grep "->" CLAUDE.md` or `grep x CLAUDE.md 2>/dev/null` asked. It now asks only for a
  redirect into a guarded file, `tee`, `mv`, `rm`, `touch`, `truncate`, `dd of=`, `sed -i` or `perl -i` on one, or a
  `cp` whose destination is one. `grep`, `cat`, `head`, `sed -n`, `rg`, `diff`, `git diff` and the like pass.

## 0.41.0

- **A Gates page in the app.** One card per gate with its mode, a "built" or "not built yet" badge and, for the built
  gates, its other settings under Details. A save bar saves to all projects or this project, and a project override
  waiting for your yes is named in a banner.
- **Recent decisions on the Gates page.** The last 50 gate decisions, newest first, from the new `/api/gates/log`
  endpoint (not served to the phone). Settings no longer lists the `gates.*` rows; it points to the Gates page.

## 0.40.0

- **A yes given by answering a gate question now records.** The app writes the user's answers into the question call's
  own input before the after-hook runs, so the check that ignored any call with `answers` also ignored every real
  answer. The refusal of a call a model pre-filled stays where it belongs, before the call runs. A gate question that
  records nothing now leaves a line in the gate log (`approval`, `ignored`) with what the tool returned, so a
  different result shape can be seen instead of guessed.

## 0.38.0

- **A stopped session can get its yes by asking the user a question.** A gate's stop now tells the model to ask with
  AskUserQuestion, naming `gate call <id>` in the question, with options such as `Approve once` and `Approve for this
  run`; the user's real answer (read from the tool's result by a PostToolUse hook, never from model text) records the
  yes. The typed line `approve <id> [once|run|project]` still works and is now found as a line of its own anywhere in
  a message, so text the app puts before it no longer hides it; a line inside another session's message is ignored.
- **A model cannot answer its own question.** A yes is recorded only when the AskUserQuestion call carries no
  `answers` or `annotations` of its own, and the answer is one of the options the question showed. A call that carries
  `answers` or `annotations` is refused before it runs; a call without them always goes through.
- **No gate can block the way out.** `SendMessage`, the session send tool, `AskUserQuestion`, `ReadNotifications` and
  `FetchInboxMessage` are never stopped by any gate in any mode, so a stopped session can always relay to the
  conductor or ask the user.

## 0.37.0

- **Sessions a conductor starts are marked for the gates by their first prompt.** The conduct brief now opens with
  the line `[orchestra: conductor-started session]`; when a session's first message opens with it, the
  UserPromptSubmit hook records that Claude Code session id in `<data>/gates/nested.json`, and a gate that stops it
  tells it to relay the ask to the conductor. Nothing to run, nothing keyed to a folder, and the conductor session
  itself is never marked. A model cannot edit the marker file or run `gates.py nested --session <id>` (the same tamper
  rule as `approve`); that command is for the user, in a terminal.
- **The Outward gate no longer stops messages to other Claude sessions** (`SendMessage` and the session-management
  send tool): that message is the relay the other gates ask for, so stopping it left a nested session unable to ask.
  Found when the installed gates stopped this plugin's own session. Slack, email and other message tools still ask.

## 0.36.0

- **The Outward gate no longer stops a request to your own machine.** `curl -X POST http://127.0.0.1:...` and other
  loopback URLs were treated as posting out; they now pass. Found in a live test of the gates in a headless session.

## 0.35.0

- **Resource gate: machine-wide limits on heavy jobs.** `xcodebuild`, simulator, docker, npm/pnpm/yarn, test runners
  and compilers each get a number of slots shared by every session and subagent on the machine (from cores and RAM,
  or `gates.resource.cap.<class>`), kept in `~/.claude/orchestra-machine/`. A heavy command waits up to
  `gates.resource.wait_seconds` for a slot and while memory, load or disk are short; then it is stopped with "queued
  behind N jobs", and a yes (`approve <id>`) runs it once. `at_cap` can be `ask`, `refuse` or `wait`; mode `warn`
  only records. Slots are released after the call, at SubagentStop and Stop, and expire on their own. A project file
  can tighten these settings but not loosen them. `/orchestra:info why` lists the waits.
- Needs a Claude Code restart or `/reload-plugins` for the new hook (Bash PreToolUse timeout 200 s, and Stop).

## 0.34.0

- **One rule for "global, then project".** A small shared module (`orchestra_core/layers.py`) now holds the project key
  and the layering that settings (and so Gates) and Flavor both use: built-in default, then global, then project, the
  project winning per field (per entry for Flavor lists). Nothing changes for either; Flavor keeps its own files.

## 0.33.0

- **Gates: four built-in policies stop risky tool calls.** Destructive (resets, force pushes, `rm -r`, `DROP`,
  migrations), Config (CLAUDE.md, Claude settings, memory), Outward (publish, post, message, other repositories) and
  Question (where questions go) check every Bash, file-edit and MCP call. Each has a `mode` (off, warn, ask, enforce)
  and `notify`; decisions go to `<data>/gates/log.jsonl`, and asks for the conductor to `queue.jsonl`. A stop is a
  denial that tells a nested session to send the conductor the gate, facts, options and recommendation, and any
  other session to ask you. `ORCHESTRA_GATES=off` skips them for one session. Eight more gates have their `mode`
  setting but decide nothing yet.
- **A yes comes only from you.** A stopped call names an id; send the message `approve <id>` (add `run` or `project`
  to widen it) and the next try goes through. A tool call that tries to record an approval is denied. A session
  started by a conductor is told to relay when `ORCHESTRA_GATES=conductor` is in its environment; any other session
  is told to ask you, or to relay if a conductor started it. Config still asks after the backup copy exists.
- **A project file cannot loosen a gate on its own.** A `gates.*` value or `enabled: false` in `.claude/orchestra.json`
  that lowers a mode, hides asks (`notify` none) or widens an allow list is ignored until it is accepted; `describe` reports it as `pending`, and accepted ones are
  listed in your own settings under `gates.accepted_project_overrides`.
- **The conductor brief gains the relay rule** for nested sessions that meet a gate.

## 0.32.0

- **Flavor can import your Claude memory.** `orchestra.py flavor import-memory [--root <dir>]` reads the `feedback`
  and `user` notes under `<root>/projects/*/memory/` (root default `~/.claude`; `MEMORY.md` is skipped) and queues
  one pending suggestion for each, with the note's description as the text and `memory-import` as its source. A
  text that is already an entry or a pending or dismissed suggestion is skipped. The memory files are only read,
  never changed. The Flavor tab has an **Import from Claude memory** button (`POST /api/flavor/import-memory`, not
  on the phone) that says how many were added.

## 0.31.0

- **The app has a Flavor tab.** Between Projects and Settings: switch between Global and a project, see the
  suggestions waiting (Accept, Edit, Dismiss), and every entry by category with its strength, with Add, Edit and
  Delete. In a project, the global entries show as inherited, with Override and Switch off here. A Preview card
  shows the exact text a session would start with and its character count against `flavor.max_chars`. The page
  server answers `GET /api/flavor?scope=` and the `POST /api/flavor/<add|edit|delete|accept|dismiss|override|
  switch-off>` changes through the same store as `orchestra.py flavor`; the phone reads and never writes. Memory
  import comes in a later version.

## 0.30.0

- **A time unit for the cost chart.** The "per day" chart on Home and Costs has a "Time unit" switch: Years, Months,
  Days, Hours or Per run (one bar per session). Each unit caps its bars (5, 12, 14, 24 and 30) and a note under the
  chart says so. One shared setting, `display.period` (default `day`), remembered between visits and shown in the
  Settings page's Display group.

## 0.29.0

- **Flavor: a structured memory of how you like work done.** Orchestra keeps entries (category, one to three
  sentences, `rule` or `lean`) once in `<data folder>/flavor/`, with per-project overrides, and a session start
  gives the session a short digest of them (`additionalContext`, rules first, within `flavor.max_chars`). Nothing is
  printed when flavor is empty or off. `orchestra.py flavor list | add | edit | rm | suggest | accept | dismiss |
  preview` manage it; a suggestion waits until you accept it, a repeat raises its count, a dismissed one is not
  suggested again. New settings: `flavor.enabled`, `flavor.max_chars`, `flavor.suggest_from_session`. The app's
  Flavor tab and memory import come in later versions.

## 0.28.0

- **Atlas cards open the local copy of the atlas inside the hub.** No claude.ai sign-in: the card opens the atlas
  Charter built in the project (`/atlas/<project key>/`, read only) in a frame on the Charter page. A small "Open the
  artifact" link stays for sharing. Without a local build the card still opens the artifact and says to run
  `/charter:run`.

## 0.27.1

- **The Measurements page no longer fails with "Failed to fetch".** Playbook run folders in the runs folder (named like
  `20261216-174803-d7e844`, holding `input.json` and `state.json`) were read as measured tasks, and the crash dropped
  the connection. Only files with `orchestra` on or off, a `check` of pass or fail and a `total_usd` count as measured
  runs; a damaged or half-formed record shows as that task's error.
- **The page server answers an unexpected error.** An `/api/...` view that fails now answers HTTP 500 with the error's
  type and message, and the traceback goes to `logs/page-server.log` in the data folder. The app says in plain words
  what happened and offers **Retry**.

## 0.27.0

- **An API / Usage switch for every cost figure.** A new `display.unit` setting (`api`, the default, or `usage`) and an
  **API | Usage** switch in the header of Home, Runs, Costs, Measurements and a project's page, kept in step with the
  Settings page. Usage shows tokens (compact, never a dollar sign): total tokens, tokens by kind, the busiest model and
  day, "Tokens per day" stacked by model, and tokens by model and kind in each session's breakdown. Each session in the
  costs answer now also carries `tokens_by_model_kind` (input, output, cache read, cache write per model); every existing
  field is unchanged.
- **Plan limits.** `scripts/statusline.py` records the 5-hour and weekly limits Claude Code gives a status line to
  `plan-limits.json` in the data folder, and the new `GET /api/plan-limits` returns them (a window that has reset is
  dropped; `{"available": false}` when there is no file). In Usage mode Home and Costs show a "Plan limits" card with
  how much is used, when it resets and how old the figure is, or a note on how to turn it on.

## 0.26.0

- **Projects, a project's page, the plugin pages and Settings match the Costs page.** Projects gets totals, a chart of
  projects per plugin, and Recent, Previous and Hidden projects in sortable tables grouped by day. A project's page gets
  totals (plugins used, last used, runs) with its plugins and runs under their own headings. A plugin's page gets totals
  and its atlases, newest first. Settings gets totals on top (on or off, changed from default, where it saves) and each
  group opens and closes; every setting and the save bar work as before. The project page fits a phone: its runs list
  scrolls inside its own box instead of the whole page scrolling sideways.

## 0.25.0

- **Home, Runs, Activity and Measurements match the Costs page: totals on top, charts, then sortable tables.** Home
  gains a "Cost per day" chart with a link to Costs; Runs gains totals and charts of runs per day and by project;
  Activity gets totals, a chart of decisions per day and by project, and Recent and Previous decisions in sortable
  tables grouped by day; Measurements gets totals, a chart of the mean cost per run, and a tasks table whose rows open
  into the runs on and off. Money on these pages uses Ink's formatter.

## 0.24.0

- **Costs uses Ink's shared table; vendors Ink 0.12.0 (empty days no longer print $0.00).** The sessions tables are
  Ink's `DataTable`, and money, token counts and day names come from Ink's shared formatters; the look does not change.

## 0.23.0

- **A compact Costs page with charts.** Totals sit on top, then cost per day (stacked by model or project), cost by
  project and cost by model. Sessions are one slim, sortable table under "Recent sessions" (today) and "Previous
  sessions" (closed by default), grouped by day; a chevron opens a session's breakdown. Projects are named by their name or their last folder, not the full path, so a worktree and its project are one row; cost per day starts at the first day with spend (at least seven days); the four totals fit one row; the "Stack by" control sits on the chart's title line. Ink's `StackedColumns` still prints "$0.00" totals on empty days and needs a change (Ink, not Orchestra). Vendors Ink 0.11.0.
- **The token-kind table is no longer clipped.** In a session's breakdown, the "By token kind" table shows its Cost and Tokens columns in full at every width, without scrolling sideways; the three breakdown tables now start a new column at 300px.

## 0.22.5

- **Vendors Ink 0.10.0.** Vendors Ink 0.10.0 (CollapsibleSection onOpenChange); nothing visible changes.

## 0.22.4

- **The Runs page's list moved into Ink; Home uses it.** Runs are in "Recent runs" (started today, or running) and
  "Previous runs" sections, which fold and remember their state; Previous runs always starts closed on the Runs page.
  Home's list is the same compact list, without tabs.

## 0.22.3

- **The Runs page is easier to read.** A change run more than once (same title, project and kind) is one row, the newest
  attempt, with a note such as "pass after 2 fails" and a chevron that shows the earlier attempts; a flow's steps fold
  under the flow the same way. Runs are grouped by day (Today, Yesterday, then the date), each day with a line of
  counts and its cost. Tabs filter All, Needs attention and Passed, and scratch runs (project "unknown") are hidden
  until "Show scratch runs" is on. Home's list is unchanged.

## 0.22.2

- **Wording.** A persona's `implementation-skills/` folder is named in the notes next to `build-skills/`, which is
  still read.

## 0.22.1

- **Wording.** Orchestra's README, skills, settings comments and messages say implementation where they said build, and
  Foundry where they said Counsel Review. Nothing changes in how it runs.

## 0.22.0

- **Builds are now implementations.** The one-turn run's commands are `implement-start`, `implement-runner` and
  `implement-wait`; the old `build-*` names still work for two releases. A routine's `kind` is `implementation`
  (`build` is still read), and `build_routine` is now `implementation_routine`, in a conduct routine, its units, the
  project's `.claude/orchestra/defaults.json` and your `app-defaults.json`. The old key is still read, and your own
  default moves to the new key the first time it is read. The report's heading reads "Orchestra implementation report";
  runs written before still show as implementations. Routines and skills are "implementation routines" and
  "implementation skills" (a persona's `implementation-skills/` folder, as well as `build-skills/`). `orchestra:build`
  stays as an alias of `foundry:implement`. Technical builds (npm, Vite, Xcode) keep their name.

## 0.21.6

- **A temporary probe: which surfaces ask for the ◆ Orchestra band.** The iPhone shows the session but not the button, so
  the mod now records, once for each new combination, who asked for `AbovePrompt`, `openButton` or `AbovePromptList`
  (or attached or detached), from which surface, and what `$.session.surfaces()` said. It only observes and never
  changes what is drawn. The lines go to the debug log and to `phone-probe.log` in the data folder (read the last 40
  with `orchestra.py probe --read`), and a toast names each new surface that asks. The sign-in code, tokens and home
  folders are never written. It is temporary: turn it off with `touch <data>/phone-probe.off`, or set `PHONE_PROBE = false`
  at the top of `hooks/register.tsx`.

## 0.21.5

- **On the iPhone, the button opens a summary.** A phone has no browser pane, so a press of **◆ Orchestra** there now opens
  a short summary under the button: the Mac's phone address as a link (or where to turn phone access on), how many runs
  are going and the last three, and what the recent sessions cost. The sign-in code is not shown: it stays on your Mac
  (`/orchestra:info`). A second press closes it. Everywhere else the button works as before. New `orchestra.py mobile`
  prints the summary as JSON.

## 0.21.4

- **Atlas tiles.** The atlas cards on the hub's Charter page and on a project's page are now tiles in a wrapping grid,
  built on Ink's shared `LinkCard`. A tile is still one link with a focus ring; a project with no atlas keeps a plain
  tile that says so.

## 0.21.3

- **An atlas card is one link.** On the hub's Charter page, and on a project's page, a card for a published atlas opens it
  anywhere you click (in the default browser, as before), by keyboard too, with a focus ring and a hover state. The card
  holds nothing else to click. A project with no published atlas has a plain card that says so.

## 0.21.2

- **Flows repeat in numeric order.** A flow step with `for_each` now takes its files in natural order, so
  `docs/queue/tickets/9.md` is built before `10.md`.
- **`routines check` leaves a persona flow's project routine alone.** A persona's flow that runs a bare routine
  name (Charter's `run = "ticket"`) no longer fails the check in a project that has not written that routine; starting
  the flow still refuses it.

## 0.21.1

- **Shared server code.** The page server and the phone's sign-in now stand on Ink's `ink_server`, carried in
  `vendor/ink-server/`. Nothing behaves differently, except that a linked asset pointing outside the app's `assets/`
  folder is no longer served, and the phone's secret file is written in one step.

## 0.21.0

- **Personas in conduct routines.** A conduct routine, and each of its `[[units]]`, can name a `persona`: a plugin with
  a `persona.json`. The conductor then titles that session by the pattern with the persona's title in front, tells it
  to work as the persona, and, when no build routine is named, to build with the persona's routines (`<id>:<name>`).
  `routines load` and `routines check` report a persona that is not installed or is switched off, `routines show` and
  `conduct units` print each unit's persona. Without the key nothing changes.

## 0.20.0

- **Flow routines.** A third kind of routine, `kind = "flow"`: ordered steps that a detached Orchestra process runs one
  after another. A step runs a build or flow routine (`run`), one headless agent that follows a build skill (`agent`,
  cheap or strong), a shell command (`check`), or asks you a question (`ask`). Steps can need earlier steps, repeat
  over the files an earlier step made (`for_each`), and carry on after a failure (`on_fail = "continue"`). A step's
  `input`, an `ask` text and a `check` command can use `{name}`, `{item}`, `{<step>.outputs}` and `{<step>.answer}`;
  in a `check` command every value is passed as an environment variable, so a file name can never run a command.
- **Checked before anything runs.** `flows.graph` loads every routine a flow reaches and refuses a missing routine, a
  persona that is off, a conduct routine, an unknown build skill, a cycle (shown as `a -> b -> a`) and flows nested
  deeper than `flows.max_depth`. `orchestra routines check` of a flow reports the same, and `routines list` and `show`
  know flows.
- **Limits and a cost tree.** The settings `flows.max_depth` (3), `flows.max_steps` (50) and `flows.budget_usd` (15)
  limit a run; a flow's own `budget_usd` replaces the last, and a sub-flow can never raise its parent's limit. Every
  step's sessions are priced from the ledger as it ends; one that cannot be priced stops the run instead of being
  guessed. A step already running is not cut off when the budget is spent; no step starts after that. The report shows
  each step's own cost and the cost with its steps.
- **Pausing and resuming.** An `ask` step pauses the run and the process ends; `flow-resume --answer` carries on
  (an answer of `no` ends it as declined). A failed or stopped run can be resumed: passed steps are not run again.
  New commands `flow-start`, `flow-wait`, `flow-resume`, `flow-stop` and `flow-report`, and `flow <routine>` in
  `/orchestra:conduct`. One flow at a time per repository.
- **In the app.** A flow run is listed in the runs with its report, and its build runs follow it, marked. A flow is
  not in the library an app builds from, and is never the default build routine.
- A review gate of a build that a flow runs is started for the session that called the flow.

## 0.19.3

- **Opening an atlas no longer takes you away from the hub.** `POST /api/open-artifact` now runs
  `open https://claude.ai/artifact/<id>`, so macOS gives the address to your default browser and the desktop app stays
  on the hub. Before, `open claude://...` navigated the whole window to the artifact with no way back. The address
  checks are as before.

## 0.19.2

- The hub's "Open the atlas" opens the artifact in the desktop app, signed in, when the hub is open on this Mac: the
  link posts to the new `POST /api/open-artifact`, which runs `open claude://claude.ai/artifact/<id>` on macOS and
  accepts only a `https://claude.ai/artifact/<id>` or `https://claude.ai/code/artifact/<id>` address. When that does
  not work the https address opens in a new tab; on the phone the link is as before.

## 0.19.1

- In a persona routine's `check` commands, `{persona}` is replaced by the persona's folder, shell-quoted, when the
  routine is loaded. A project's or your own routine keeps the text as it is.
- `stages.installed()` (what the hooks guard, and whose agents get their prompt filled) now also returns every stage
  pack of every installed persona: each entry of a `persona.json`'s `jobs` whose file loads as a stage pack. A persona
  that cannot be read is skipped.
- The app's library leaves out a persona routine that has a pack of its own (such as Charter's writing routines):
  an app's builds list stays builds of code.

## 0.19.0

- Orchestra finds the persona plugins (those with a `persona.json`) and runs their own routines, named
  `<id>:<routine>`: `charter:ticket` is `routines/ticket.toml` of the plugin `charter`, and its build skills come
  from the plugin's `build-skills/`, after the project's, its superprojects' and yours. A project's or your own
  routine does not see them, and no file of a project or yours can take a name with `:`.
- New setting `personas.enabled` (default `["foundry", "charter"]`): the personas whose routines are found. Job packs
  and stage packs are not affected.
- `/orchestra:info routines` lists persona routines and says which personas are installed and whether each is on;
  `routines show` and `check`, a build by `--routine`, and the app's library and default routine take them too.
  A conduct routine may name a persona build routine.

## 0.18.4

- A project can keep its default build routine in `.claude/orchestra/defaults.json` (`{"build_routine": "<name>"}`);
  it comes before your own.

## 0.18.3

- A build whose last fix was not reviewed reports `pass (last fix not reviewed)`, and shows as unreviewed on the run
  page, instead of a plain pass.

## 0.18.2

- A plugin's pages in the hub are a labelled navigation with the current page marked, instead of a tab list that
  did not behave as one (Ink 0.6.0).

## 0.18.1

- A build's report says a last review's fixes were not reviewed again, instead of "fixed afterwards".
- The narrow-window navigation fix (Ink 0.5.1).

## 0.18.0

- `orchestra.py app-data default` keeps a default build routine for a persona's app.

## 0.17.1

- One button above the prompt: the Orchestra button now stands for every plugin's, which are all in its app.

## 0.17.0

- `orchestra.py app-data` gives a persona's app its build and port runs, and lists, checks and saves build routines,
  build skills and rules files. A rules file can be kept in `.claude/orchestra/rules/` or your data folder's `rules/`.
- The runs table and a run's page are Ink's (`RunsTable`, `RunReport`), shared with Foundry's app.

## 0.16.0

- **The desktop app's servers list.** `/orchestra:create servers` writes `.claude/launch.json`: a Hub entry that
  shows every plugin and only reads from them, Orchestra, and each plugin whose app declares a `preview`. Your own
  entries are kept, git is told to ignore the file, and a list Orchestra wrote is brought up to date at session start.
- `page_server.py --preview PORT --plugins`: the preview Hub.

## 0.15.1

- The hub's sidebar has one entry per plugin, Orchestra included; a plugin's own pages are tabs above its page.
  A plugin with no app (Charter) shows why, and its links.
- Runs, costs and activity name the project, not the folder. A project can be hidden; test and demo projects
  already recorded are left out.
- A clone of a repository on this computer (of a worktree, say) is that repository's project. Temporary folders and
  plugins' data folders are no longer written to your own hub as projects.

## 0.15.0

- **Digest's reader agents and skill are Foundry's** (`foundry:digest`, `foundry:digest-deep`). The answer cache, the
  read gate and the output filter stay here, and Digest is offered only where Foundry is installed. Costs recorded
  under the old agent names still count in reports and tuning.

## 0.14.0

- **Building and porting are Foundry's** (`/foundry:run`). The stage agents and prompts moved to Foundry's `build` and
  `port` packs; Orchestra keeps the stage machine, checks, gates and ledger. `/orchestra:build` and `port` still work
  for two releases and need Foundry installed. A build routine may name its pack (`pack = "foundry:build"`).
- The review gate runs Foundry's review. `review_gate = "counsel-review <routine>"` still works; `foundry <routine>`
  is the new form.
- `/orchestra:conduct` conducts and measures; it no longer offers to build or port.

## 0.13.1

- **The hub** (docs/hub-design.md, H1): Orchestra's app is one place for every installed plugin that declares an
  `app` in its `persona.json`. Its built files are served under `/p/<id>/`, its API is forwarded to its own server
  with its own token, and its pages sit in one navigation. No Orchestra change per new plugin.
- A **project picker** above the navigation filters Orchestra's runs, costs and activity, and reaches framed apps as
  `?project=<key>`. A **Projects** page shows every plugin used in a project.
- The phone listener and `--preview` servers forward to no other plugin and start none.
- Ink 0.4.1.

## 0.13.0

- **The review gate runs the review job pack.** A build's `## Review gate` (or `--counsel`) starts counsel-review's
  `review` pack on the engine, its reviewers side by side, instead of `counsel.py gate`'s single Claude Code session.
  What fails and what passes is the same, and every agent of the review is counted in the run's cost, a failed
  review's too. A runner that dies mid-review takes the same review up again.
  `ORCHESTRA_COUNSEL_SCRIPT` and `ORCHESTRA_COUNSEL_DATA` are gone.

## 0.12.6

- `page_server.py --preview PORT` for a one-click preview entry: the page needs no token, so anything on this
  computer can use the app while it runs. Sessions' servers are unchanged.

## 0.12.5

- A build routine may say `review = "skip"`: no review stage, the check alone decides.

## 0.12.4

- **The job pack engine is whole (part A1b).** The agents of a step run up to the pack's `parallel` at a time; their results, `progress` and `then` are taken one at a time, and `items` and the run's agent list keep the order the entries were listed in. Entry ids must be unique within a step.
- New command `pack-stop --run <id>`: kills the run's agents and scripts (their whole process groups), runs `finally` once with status `stopped`, waits and prints the result. A required agent, `then` or the time limit failing a run stops the agents still running too.
- The result object has `cost_usd` (every agent attempt of the run, failed ones and subagents included, priced from the transcripts; null when nothing could be priced) and `cost_missing` (sessions not found).
- A run with no session checks `claude auth status` once, before its first agent step; if Claude Code is not signed in, the run fails with a message to run `claude auth login`.
- At session start Orchestra writes `<hub>/engine.json` (the engine's script and data folder) for other plugins to find.

## 0.12.3

- A job pack may not allow any `git` command: git options can read any file, write one or run a program. A plugin allows a script of its own that checks them.

## 0.12.2

- **The job pack engine exists, and nothing calls it yet.** `orchestra_core/packs.py` loads and checks a plugin's job pack (`<plugin>:<job>`), makes a run folder under `runs/`, runs its script steps and its agents one at a time under the rules in `docs/job-packs-design.md`, and is reached by the new `pack-start` and `pack-wait` commands. `/orchestra:build` is unchanged.

## 0.12.1

- The app asks for its data and the custom stylesheet by relative addresses (`api/…`, `custom.css`), so it also works when served under a path, as the hub will.

## 0.12.0

- **A conduct routine can say how branches are named**, with the new optional key `branch_rule` (a non-empty one-line string). Each nested session's brief then gets a rule to name the branch it pushes by it, renaming or creating it before the first push, and the conductor's rules say so. Branches already open keep their names. `routines show` prints it. Without the key, brief and rules are unchanged.

## 0.11.0

- **Events, build and port run states and run records now carry a `project_key`** beside the project path, so a project is told apart by its repository (the `origin` remote, else the common git folder) and not by a folder that may be a worktree or a temporary checkout. The rule is `Shared/projects/project_key.py`, copied into `scripts/orchestra_core/` by `Shared/projects/sync.py`; it reads git's files and runs no command, so hooks stay cheap. Old records are not rewritten.
- **Orchestra writes its entry in the shared project registry**, `~/.claude/hub/projects/<key>/orchestra.json`: at the first event in a project, when a run starts or ends, and on `record`. It holds counts only (runs, measured runs) and stays on this machine. Nothing is written for a data folder outside `plugins/data/` unless `CLAUDE_HUB_DIR` is set.

## 0.10.1

- The **◆ Orchestra** button above the prompt now comes from the shared button row (`Ink/mod/buttonRow.tsx`, copied into `vendor/ink-mod/` by `node Ink/scripts/sync.mjs --mod`). Every plugin that uses it adds its button to one row, and Orchestra no longer places or hides another plugin's button by name. Until Counsel Review uses the shared row too, its button sits in its own row.

## 0.10.0

- The menu shows three commands: `/orchestra:conduct`, `/orchestra:create` and `/orchestra:info`. Each is a short router with a capability table; with no arguments `conduct` and `create` ask what to do (`info` prints the addresses at once). The steps moved into `references/` files. `build`, `port`, `routines` and `digest` stay as hidden skills (`user-invocable: false`) that the model can still start; `disable-model-invocation` is gone.
- Old names keep working for two releases, answered by the mod, which says the new name each time. The table is removed in 0.13.0.

  | Old | New |
  | --- | --- |
  | `/orchestra:conduct` | the same |
  | `/orchestra:build …` | `/orchestra:conduct build …` (the skill stays hidden) |
  | `/orchestra:port …` | `/orchestra:conduct port …` |
  | `/orchestra:record …`, `/orchestra:compare …` | `/orchestra:conduct record …`, `/orchestra:conduct compare …` |
  | `/orchestra:tune …` | `/orchestra:create tune …` (`--apply` now asks you to confirm first) |
  | `/orchestra:settings` | `/orchestra:create settings` |
  | `/orchestra:open` | `/orchestra:info open`, or the ◆ Orchestra button |
  | `/orchestra:cost`, `/orchestra:status`, `/orchestra:why` | `/orchestra:info cost`, `status`, `why` |
  | `/orchestra:routines …` | `/orchestra:info routines …` |
  | `/orchestra:info`, `/orchestra:digest` | the same |

- The ◆ Orchestra button, where there is no browser pane, opens the address through `/orchestra:info open --open <url>` instead of the removed `open` skill.
- The app's own look: if `<data folder>/ui/custom.css` exists, the page links it after the built-in styles (at `/custom.css`; no other file of `ui/` is served). `/orchestra:create look` writes it, overriding Ink's `--ink-*` properties; "reset the look" deletes it.
- Messages and app pages name the new commands. `orchestra.py info` keeps its shape; only the two command names inside it changed.

## 0.9.0

- Routines and build skills are found from inside a git submodule: a build with `--root MCP/<name>` also reads the superproject's `.claude/orchestra/` (and its superproject's, for nested submodules). The submodule's own files win, then the superproject's, then yours. Their source reads `superproject`.
- A conduct routine can list its units in `[[units]]` (`name`, `folder`, `title`, `build_routine`) and its standing sessions in `[[standing]]` (`name`, `covers`). Each unit builds with its own routine, else the top-level `build_routine`. The conductor's rules carry one line for each, `routines show` prints them, and `routines check` checks each unit's build routine.
- New `orchestra.py conduct units --routine <name>` prints the units, the build routine each gets, and the standing sessions. `conduct` alone is unchanged.
- New conduct key `verify_no_checks = "pass"`: a `verify` command that fails with `no checks reported` counts as passed, for branches with no CI.

## 0.8.1

- Save and Discard changes stay in view at the bottom of Settings, in Ink 0.2.0's new `ActionBar`. The save status moves into the bar.
- A long file path under a field wraps, so Settings no longer overflows sideways on a phone.

## 0.8.0

- The app moves to React on Ink 0.1.0: the page is built from `app/` into `app/dist/` and drawn with Ink's components and tokens. Same views at the same routes, same `/api/*` data, same settings editing.
- Stricter security policy: the page's scripts load from the server's own files (`script-src 'self'`), with no inline script. The server sends them from `app/dist/assets/` without a token; they hold no data.
- Home's latest-session note and each Costs session show the folder name in Mono, as Runs and Activity do.

## 0.7.2

- The Orchestra and counsel-review buttons above the prompt share one row: counsel-review offers its button as a component (`counsel-review`/`openButton`), Orchestra places it beside its own and leaves counsel-review's own row out. Either plugin alone draws its own button.

## 0.7.1

- The **◆ Orchestra** button above the prompt replaces the chip beside it. A press, `/orchestra:open` and `/orchestra:settings` open the app in the desktop app's browser pane with no model call: Orchestra calls the pane's own tools, reuses a tab already on the app and puts the pane on screen. Where there is no browser pane, the skill opens it as before.

## 0.7.0

- Routines: `/orchestra:build --routine <name> --job <file> --files a,b` builds by a build routine (`.claude/orchestra/routines/*.toml` in the project, or `routines/` in the data folder): its build skills, check, fix rounds, check timeout, review gate and notes. The job file is read as it is, its `## ` headings kept, with `job_drop_sections` left out. A rules file still works, alone or on top of a routine.
- Build skills (`.claude/orchestra/skills/*.md`): one concern each, whose `## Rules`, `## Files`, `## Inventory` and `## Review` join the build. Their `when` globs decide, without a model, which builds they join. The start output and the report name the routine and the skills used and left out.
- `/orchestra:routines` lists, shows (`show <name> [--files a,b]`) and checks (`check`) routines and build skills.
- Conduct routines (`kind = "conduct"`): `/orchestra:conduct --routine <name>` takes the conductor's settings from the routine, tells each unit's session which skill to run and which build routine to use, checks claims in one `orchestra.py verify` call, and asks once when the session is not on the routine's `conductor_model`.
- `/orchestra:tune` lists each routine's builds: runs, passes, fix rounds and cost.

## 0.6.0

- Build, one turn: `/orchestra:build` now runs the whole playbook in Orchestra's own background runner. Each agent stage is a headless `claude -p` session defined from `agents/*.md` (it starts at a few thousand tokens, with no MCP servers), and the check runs in the runner. The calling session runs `build-wait` until the report, instead of relaying about three turns per stage at its full context. `playbook.one_turn` (on) switches it; off, or without `claude` on PATH, the relay works as before.
- Build, review gate: a rules file's `## Review gate` (`counsel-review <routine>`), or `--counsel <routine>`, makes counsel-review the review stage. It runs headless through `counsel.py gate`, given the inventory and brief as context. Findings at `playbook.counsel_fix_levels` (critical) go back to a fix round that reuses the brief, and the next review runs only the skills that blocked, with `--from --carry`. The report gets a Review gate section, and the review's cost counts in the run's cost. Without counsel-review, Orchestra's own reviewer runs and the report says so.
- Build: a run whose agent, gate or runner failed is reported as `RESULT: fail`, even when its last check passed.

## 0.5.1

- Build: a background stage agent whose report the host takes through a hand-back tool call (the Claude desktop app's `SubagentHandback`) no longer reads as an empty result; Orchestra finds the report in the agent's transcript.
- Build: `playbook-next --stopped` gives a stage back when its background agent was stopped or killed, so the run no longer waits forever for a stop that never comes.

## 0.5.0

- `/orchestra:info` prints the app's address for this computer and for your phone. The app now stops after ten minutes without a page, not two.
- The app on your phone: `app.phone_access` (off by default) serves it, read only and behind a 6-digit code, on your local network at `app.phone_port`.

## 0.4.0

- Conductor: every question to the user now comes from the conductor, through the question tool; nested sessions send theirs to it.
- Two standing permissions, both off by default: `conduct.merge_without_asking` and `conduct.start_next_without_asking`.
- New app, `/orchestra:open` or the **◆ Orchestra** chip: Home, Runs, Costs, Measurements, Activity and Settings. The settings page is now one of its pages.

## 0.3.0

- New `/orchestra:conduct` skill: a session acts as conductor, starting one nested session per unit of work, relaying between it and you, and checking its report against git and `gh`. Each nested session gets the rules in a brief (`assets/conduct-brief.md`).
- New settings: `conduct.unit`, `conduct.title_pattern`, `conduct.keep_finished`, `conduct.conductor_does_no_work`, in a **Conductor** group on the settings page.

## 0.2.1

- `/orchestra:build` works when the host runs stage agents in the background.

## 0.2.0

- New `/orchestra:build`: the staged playbook for one change in place in a git repository.
