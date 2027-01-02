# Foundry

Foundry is the engineering team, a Claude Code plugin on the [Orchestra](../orchestra/README.md) engine. It **implements and
ports** code (`/foundry:run implement …`, `/foundry:run port …`: the stage agents and what they are told are here; the
engine, checks and gates are Orchestra's, whose README covers rules files and routines), and its **Reviews** side
reviews code before it is merged.

Foundry was the `counsel-review` plugin until 0.15.0. On first use Foundry copies its data (reviews, routines,
skills, settings, tokens, the inbox and app settings) from `counsel-review-counsel-review-local` into
`foundry-foundry-local`, once, after any running review ends, and leaves the old folder untouched. Uninstall the old
plugin only with `claude plugin uninstall counsel-review@counsel-review-local --keep-data`. The old names
(`/counsel-review`, `/cr`, `/counsel-review:…`) are answered for two releases.

## Foundry

It reviews code before it is merged: your own branch before you open the PR, or someone else's PR on GitHub or MR on GitLab. A hunter reads the change and picks which review skills apply. One reviewer per skill then investigates beyond the diff, and every finding comes back anchored to its lines and rated Critical, Medium or Low, with a short explanation written the way a colleague would say it.

Status: version 0.15.0 (see the [changelog](CHANGELOG.md)).

Each review records which project it belongs to: the repository being reviewed, not the temporary checkout. The plugin writes the number of reviews per project to `~/.claude/hub` (or the folder in `CLAUDE_HUB_DIR`), counts only, never code or findings.

**Projects and the Orchestra hub.** The app's **Project** picker shows one project's reviews or all of them, and **Projects** lists each with its count; a review saved before projects were recorded gets one the first time the list is read. The same app opens inside Orchestra's hub, under **Foundry** in its side bar, filtered by the hub's picker. The hub uses a running Foundry server or starts one; one it started has no Claude Code session behind it, so starting a review works there, and Create, reports and posting say to use `/foundry:info open`.

## Install

This folder is both the plugin and a one-plugin marketplace named `foundry-local`. From the root of this repository:

```bash
claude plugin marketplace add ./Plugins/foundry
```

```bash
claude plugin install foundry@foundry-local --scope user
```

Reviews run on the [Orchestra](../orchestra/README.md) plugin's engine, so the install brings it in: add its marketplace first (`claude plugin marketplace add ./Plugins/orchestra`), or run `scripts/install.sh --plugins`. Without Orchestra, Foundry does not load (`claude plugin list` says why). With Orchestra off (its `enabled` setting, or `ORCHESTRA=off`), the app, reports and posting work and a new review says what to turn on. After installing, start Claude Code once, so Orchestra records where its engine is (`~/.claude/hub/engine.json`).

It needs Python 3.11 or later, and `gh` for GitHub or `glab` for GitLab when reviewing a PR/MR or posting comments, signed in with `gh auth login` / `glab auth login` or with a token set in Settings (see [Git access tokens](#git-access-tokens)). It loads from this folder: after editing it, run `claude plugin marketplace update foundry-local` and start a new session.

## Use

```text
/foundry:run <self|peer> [PR/MR] [--routine name] [--base ref]
```

| Command | Does |
| --- | --- |
| `/foundry:run self` | Reviews your branch against its base, uncommitted changes included, and shows the report here |
| `/foundry:run peer 482` | Reviews GitHub PR #482 in a temporary worktree; your checkout is never touched |
| `/foundry:run peer !97 --routine pre-release` | Reviews GitLab MR !97 with a custom routine |
| `/foundry:run setup` | Opens **New Review**: the repository and branch to compare with, or a PR/MR link and (optionally) your local copy of its repository, plus the routine, then **Start review** |
| `/foundry:run pane` | Opens the latest review of this repository, with its findings |
| `/foundry:run implement …`, `/foundry:run port …` | A staged implementation or port on Orchestra's engine |
| `/foundry:run` | Asks whether to implement or review |
| `/foundry:info open` | Opens the home page: reviews running now, the latest review here, and a way to every view |
| `/foundry:info routines` | Opens **Routines & Skills**; `/foundry:info routines show <name>` opens that routine |
| `/foundry:create` | Makes or changes anything in the plugin (with words, in the app's **Create** chat); see [Your own routines and skills](#your-own-routines-and-skills) |
| `/foundry:create settings` | Opens **Settings**: the default mode, models, GitLab hosts, the comment signature and Git access tokens |
| `/foundry:info` | The app's address on this computer, and on your phone with its code, printed in the conversation. See [On your phone](#on-your-phone) |

You can also just ask: "review my branch", "review MR 97 and post it".

**Digest**, the cheap reader for one question about a large file, is here too: its agents (`foundry:digest`,
`foundry:digest-deep`) and a hidden skill. Orchestra's hooks cache the answers and route the calls, and its settings
(`digest.*`) govern it.

## The status line

While the plugin is installed, its item in the status line under the prompt shows mode · routine (what a bare run would do), then the run's progress or its counts:

```text
Self · Default
Peer !97 (GitLab) · pre-release · review 4/6
Self · Default · 🔴1 🟠3 🟡4
Self · Default · 2 to review
```

The last shows PRs and MRs waiting for your review (see [Waiting for your review](#waiting-for-your-review)); outside a repository, that is all it shows.

Above the message box a **◆ Foundry** button opens the app's home page, as `/foundry:info open` does, with the number of review requests waiting after it. In the desktop app it opens the browser pane itself, with no model call, and brings forward a tab already showing the app; only where there is no browser pane does the `open` skill do it. The status line itself takes no clicks.

Claude Code labels the item with the plugin's name and gives it about 40 columns, so it is kept short; the app's Home and Reviews pages spell it out.

A toast says when a review finishes, and its page under Reviews lists its findings by level. Another says when someone asks for your review.

## Review skills

Foundry ships no review skills or routines of its own: they all come from the [Store](#the-store). On a new install, Home and New Review show **Install review skills to start**, which opens the install preview for the **default** routine. It names the ten general skills below, which install with it in one step after you read them. The same card comes back if the default routine, or a skill it names, is removed.

| Skill | Looks for |
| --- | --- |
| bugs | Logic errors: conditions, off-by-one, null and missing values, state |
| security | Auth and permission gaps, injection, secrets, unsafe input handling |
| missing-tests | Changed behaviour with no test that would catch it breaking |
| breaking-changes | Public functions, endpoints, schemas, config or flags changed under their callers |
| error-handling | Failures swallowed, unhandled or reported wrongly |
| concurrency | Races, shared mutable state, async mistakes |
| performance | Work in hot paths, N+1 queries, unbounded growth |
| data-and-migrations | Migrations and stored formats that lose or corrupt data |
| dependencies | New or changed packages: risk, licence, version pins |
| project-rules | The repository's own `CLAUDE.md`, ADRs and contributing rules |

Each is a markdown file in [`Store/counsel-review/skills/`](../../Store/counsel-review/skills/) with the same four sections: what to investigate, what makes a finding Critical, Medium or Low, what is not a finding, and an example.

## Your own routines and skills

Routines and review skills you make live in the plugin's data folder, outside every repository, so they are never committed. One of yours with the name of a store item is used instead of the store's (the Store shows that item as shadowed).

**A project's own** review routines and skills are in `<project>/.claude/foundry/routines/*.toml` and `skills/*.md`, committed with the project. Foundry reads them for the project a review runs on (and the app for the folder it was opened in), in addition to yours and the store's; one with the same name wins over both. Routines & Skills marks each item `project`, `yours` or `store`, as does `/foundry:info routines`. A project's own can't be edited or deleted in the app: change the file in the project.

A routine is a small TOML file:

```toml
name = "pre-release"
skills = ["security", "breaking-changes"]   # or "all"
hunter = false                              # run every listed skill, don't choose
min-level = "medium"                        # leave out Low findings
notes = "Release branch. Treat any public API change as Critical."
attach = ["/Users/me/specs/release-rules.md"]  # folders and files every review with it reads
```

**Attached** folders and files (Attach a file or folder, under the notes in the form) go with every review the routine runs: the hunter and the reviewers read them like extra context you attach to one review, and the review's page lists them as *from the routine*. They stay where they are on your computer; nothing is copied, so a store routine can't carry them. One that no longer exists is left out of the review, which says so. **Run again** doesn't carry them as yours: the routine brings them again.

### Editing and deleting

Each routine's and skill's page in Routines & Skills has **Edit** and **Delete**. What they do depends on where it comes from:

| It is | Edit | Delete |
|---|---|---|
| Yours | Changes it in place | Moves it to `trash/` in the data folder (nothing is erased). A skill is first taken out of every routine that runs it, and its switch is cleared; refused only for a routine's one skill (give that routine another skill first) and for the default routine |
| From the store | Changes the installed file; the Store then shows it as edited and asks before an update replaces your edits | Removes it, as the Store does, after taking a skill out of the routines that run it; install it again from the Store any time |

A routine is edited in a form: its title, every installed skill or the ones you tick, whether the hunter picks or all run, the minimum level, its notes and its attachments. A skill is edited as its whole text, and saved only if it passes the same checks as Create and the store, keeping its name. **Renaming.** Both editors have a **Name** field: letters (capitals too), digits and dashes. Two names that differ only in capitals, like `UI-Checks` and `ui-checks`, can't both exist, since they'd be the same file on macOS and Windows; changing only the capitals of one's own name works. Renaming updates everything that uses the name: the routines that run the skill (yours and ones from the store), and the default routine. Past reviews keep working: their **Run again** and `--routine <old name>` find it under the new name (the old names are kept in `renamed.json` in the data folder). Renaming one from the store makes it yours, so the Store no longer updates it, and a store routine whose skill you renamed shows as edited there. Renaming `default` keeps it the default routine. A save is refused if the file changed since the page opened it, so two tabs can't overwrite each other. Reviews are started from New Review, not from here.

### Creating one

**A routine** is only a choice of skills, so it is a form: **New routine** under Routines & Skills (or **New routine with them** after selecting skills in the list). Give it a name, tick its skills (or every installed skill), and choose whether the hunter picks among them or all run, the minimum level and any notes. A name already taken is refused.
Each skill is a row that opens, like a finding, to what it checks. The routine's own skills come first, numbered: drag one by its handle (or focus the handle and use the arrow keys) to set their order. Reviewers are started in that order, and findings of the same level are listed in it. A routine of every installed skill runs them in name order.

**Create** makes or changes anything the plugin holds from one chat: a review skill, a routine, an automation policy (saved switched off and in draft mode), a settings change (not phone access or the daily limit, which stay on Settings) or the app's look (`ui/custom.css` in your data folder, linked after the app's own styles; ask it to reset the look to delete it). Say what you want, or press one of its buttons. It makes the implementation side's too: an implementation routine, an implementation skill or a rules file, checked and saved by the engine into your own Orchestra folders, never over an existing one. A new kind is one entry in `scripts/counsel_core/kinds.py`.

**A review skill** is made there too: `/foundry:create` (or **New skill** under Routines & Skills) opens the app's **Create** view, separate from your main conversation.

1. It asks what the skill should look for and what makes a finding Critical, Medium or Low, then drafts it in the store skills' shape.
2. It checks the draft and shows it as a card with **Save**, **Keep talking** and **Cancel**. Nothing is written until you press Save, and nothing that exists is ever replaced.

The reply box grows as you type (Enter sends, Shift+Enter starts a new line) and can be resized by its corner.

The mod runs the chat itself with this session's model, so there is no API key to set up and your main conversation sees none of it. The model can only list what exists, read review skills, check a draft and propose it. Without the mod, the same command asks the same questions in the main conversation, except that automation policies are saved only in the app.

## The store

The store holds every review skill and routine, the ten general ones and those people shared, in this repository's [`Store/counsel-review/`](../../Store/counsel-review/). `/foundry:create store` (or **Store** in the app) lists them by kind, each with its author, version and state: **available**, **installed**, **update** (the store has a newer version), **edited** (you changed the installed file by hand) or **shadowed** (one of yours now has its name and is used instead).

- **Install:** opening an item shows its whole file; for a routine, also every review skill it needs that you don't have, which installs with it. Nothing is written until you press **I've read it: install**, and then exactly what you read is installed: every file comes from the one commit you saw, checked against the sha256 and size in the store's index and against the same checks Create uses. A routine whose skills don't all arrive installs nothing.
- **One of yours with the same name** (capitals aside): installing replaces it, and the preview says so first; yours goes to the trash folder, nothing is erased. If it was the default routine, the store's becomes the default. A skill a routine needs replaces yours only when yours is by the same author; otherwise yours is kept and the routine uses it, and the preview says so.
- **Skills a routine needs:** ones you don't have install with it; ones installed from the store with a newer version there are updated with it (unless you edited them by hand, which keeps them).
- **Update:** an item with a newer version shows what changed as a diff, and updates on **Update to …**. One you edited by hand is replaced only if you tick that you want your edits replaced. Nothing updates by itself.
- **Remove:** a skill a routine of yours or the store's runs is taken out of those routines first (refused when it is a routine's only skill). Removing a routine offers to remove the skills that came with it and nothing else uses.
- **Copy to mine:** copies an installed item to your own skills or routines under a new name, without its store keys, to change freely.


Installed items live in `store/` in the data folder, with `store/lock.json` recording the source, commit, version and sha256 of each. The store is read with `git ls-remote` (to pin `main`'s latest commit) and `raw.githubusercontent.com` at that commit; nothing about you or your repositories is sent. When GitHub can't be reached, the Store shows the last list it read, and installing is off.

From the command line: `counsel.py store list [--installed]`, `store show <kind>/<name>`, `store install <kind>/<name> [--yes]`, `store update [<kind>/<name>] [--yes] [--force]`, `store remove <kind>/<name> [--force] [--with-skills a,b]` and `store copy <kind>/<name> <new-name>`. Without `--yes`, install and update show every file and change and write nothing.

To try a store change before opening a pull request, set `COUNSEL_REVIEW_STORE` to a store folder (with its `store.json`), and Foundry reads that instead of GitHub.

### Sharing yours

```bash
python3 Plugins/foundry/scripts/counsel.py store publish skill/<name> --author <your-handle> --into <a clone of Claude-DLC>
```

prepares one of your skills or routines for the store in your clone: it copies the file into `Store/counsel-review/`, adds `version`, `author` and `min-plugin`, checks it, rebuilds `store.json`, and prints the `git` and `gh pr create` commands to run. It opens nothing itself. The store's [README](../../Store/counsel-review/README.md) has the rules a pull request is checked against.

## From a terminal

`scripts/cli.py` starts, stops and opens the web app's server without Claude Code. Link it onto your PATH once:

```bash
ln -s "$PWD/scripts/cli.py" ~/.local/bin/counsel-review
```

| Command | What it does |
|---|---|
| `counsel-review start` | Starts the server at the app's lasting address. It runs until you stop it |
| `counsel-review open` | Opens the app in your browser, starting the server first if needed |
| `counsel-review stop` | Stops the server, whoever started it |
| `counsel-review status` | Whether it runs, where, its pid, and whether this command or a Claude Code session started it |

Add `--json` for a result a script can read. It's the same server and the same data a Claude Code session uses. One started here doesn't stop by itself, since there is no session for it to follow; when a Claude Code session opens Foundry later, its server takes the address over. While it runs, review requests are checked and automatic reviews run, as they do while Claude Code is open. It needs Python 3.11 or newer as `python3`; its log is `server.log` in the data folder.

### A review a script waits for: `gate`

`python3 scripts/counsel.py gate --repo <folder> --base <commit> --routine <name>` runs a self review of the
folder's change (everything that differs from `--base`, uncommitted work included) in a Claude Code run of its
own that does the whole review in one session (not on Orchestra's engine), waits for it and prints one JSON object: the run id, its counts and its findings. It is for scripts.
`/foundry:implement`'s review gate (`## Review gate: counsel-review <routine>`) no longer uses it: from Orchestra
0.13.0 it runs the `review` job pack. Its options:

- `--model <id>` pins the model; the reviewers inherit it.
- `--session-id <uuid>` keeps the run's session under that id, so the caller can price it from its transcript.
- `--context <path>` (repeatable) gives the reviewers background to read, such as an implementation's inventory.
- `--skills a,b`, `--from <run> --carry` run it again narrowly: only those skills, told what the earlier review found.

The review opens in the app like any other. Like every review,
its agents write in a work folder outside `~/.claude` (Claude Code refuses a headless run's writes there), and the
run moves into the data folder when it ends.

## Use it from other tools (MCP)

Foundry also runs as an MCP server (`scripts/mcp_server.py`), so an editor or an agent can use it too. It speaks stdio and standard library only. The plugin doesn't register it; add it once, at user scope, with a Python 3.11 or newer given by its full path:

```bash
claude mcp add --scope user Counsel-Review-MCP -- /opt/homebrew/bin/python3 /path/to/foundry/scripts/mcp_server.py
```

| Tool | What it does |
|---|---|
| `counsel_routines`, `counsel_skills` | The routines, and the review skills each runs |
| `counsel_inbox` | PRs/MRs waiting for your review, as last checked, with their automatic-review status |
| `counsel_review` | Starts a whole review in the background (`mode` self with a `folder`, or peer with a `target`); returns its run id. With no `routine`, it takes the own default or only routine of the project in `folder` (not for a link to another repository), and the result says which and why. A PR/MR number needs `folder`, your local copy, and is reviewed from it. It runs on Orchestra's engine, so it uses Claude usage |
| `counsel_status`, `counsel_findings`, `counsel_render` | One review's state, its findings, and the review as Markdown |
| `counsel_draft` | What posting would send: the decision, summary and each inline comment. Posts nothing |
| `counsel_post` | Posts the review. It refuses unless `confirm` is exactly `yes, post it`, which the client sends only after you have said yes to the draft |

Posting is the one step that matters. The server can't tell who is asking, so the yes is the client's job: a client should show you `counsel_draft` and wait for your answer before it calls `counsel_post`.

## The web app

`/foundry:info open` opens Foundry's home page; every other command opens its own view of the same app. In the desktop app it opens in Claude's browser pane; in a terminal, in your browser. The side menu has six entries: **Home**, **Create**, **Implement**, **Reviews**, **Settings** and **Store** (in Orchestra's hub they are the tabs above the page; on a phone, a tab bar). Implement, Reviews and Settings have pages of their own, listed in a row above the page. Addresses from before 0.19 redirect.

The app is React on Ink, the house design system: its source is in `app/`, built by Vite into the committed `app/dist/` with `cd app && npm install && npm run build`. Installing the plugin needs only Python, because `app/dist/` is committed. Ink is copied into `app/vendor/ink/` by `node Ink/scripts/sync.mjs Plugins/foundry/app` and is never edited by hand. Every view is in it, the single review page included (its finish card, the report, the reports and posts, other people’s comments and the Run again dialog). Its security policy allows no inline script, and on a phone a tab bar replaces the side menu. The footer offers a theme choice: System, Light or Dark.

| View | Shows |
| --- | --- |
| **Home** | Reviews running now, each as a card with its progress; **Waiting for your review**; the latest review of this repository; **Recent implementations** (today's and running ones, with the older ones in a closed **Previous runs**); and a card for each view |
| **Reviews** | A search of every review and its findings at the top, then **Running now**, **Waiting for your review** and **Completed**: every review on this machine, newest first, filtered by repository (it starts on the one you are in). Runs of the same branch or the same PR/MR are one row, with the newest run's findings and how many runs; it opens that review's runs, newest first, and each run's page links back to them (**All 8 runs · Run 7 of 8**). Completed shows the reviews started today, with the older ones in a closed **Previous reviews** (a search with hits in it opens it); it sorts by newest, oldest, most findings or most runs, and you can select several reviews, as you select skills in Routines & Skills, to delete them (every run of each, after a yes); “Select every review shown” covers only the rows you can see, so the reviews in a closed **Previous reviews** stay unselected. A review's runs page selects runs the same way, to open one or delete some. **New Review** opens the form (see below), then **Start review** |
| A review | Everything about one review: what was reviewed, when, how long it took; its findings by level (click a count to hide a level), each opening to the code, the reasoning, what lies beyond the diff, the suggested fix and why the reviewer thinks it is real, with your own call on it (see below); the hunter's plan (which skills ran on which files, and which were skipped and why); the findings the checker dropped and why, folded under **Dropped** at the foot of Findings; the Generate report steps; and **Reports and posts**, every report and post with their threads and replies (see [Reports and posts](#reports-and-posts)). **Run again…** opens a dialog to run the review again with changes (see [Run again](#run-again)); **Delete** removes it for good, after asking |
| **Reviews › Routines & Skills** | Every routine (its skills, who picks them, the minimum level, its recent reviews) and every review skill in full, with the routines that use it. Ones installed from the store carry a **store** tag and link to their Store entry. Laid out like Reviews: each section has its controls on the right of its title and one list below. **Default:** beside Routines picks the one a bare `/foundry:run self` and New Review start with (marked **default**). The search under Review skills looks through their whole text. Review skills can be filtered (yours or the store's, by routine, or in no routine), sorted (by name, by how many routines use them, yours first), and selected several at a time to **add them to a routine**, **take them out of one**, start a **new routine with them**, or **delete** them. **Edit** and **Delete** on each one (see [Editing and deleting](#editing-and-deleting)). **New routine** opens a form; **New skill** starts a Create chat |
| **Create** | A chat that makes or changes anything here (skill, routine, automation policy, settings, look), saving only when you press **Save**. **Attach a file or folder** above the box sends files with your next message only (a team checklist or spec, say): their text goes into that message, up to 60 files and 300k characters, skipping files that aren't text |
| **Implement › Runs** and **New implementation** | Every implementation and port from Orchestra's engine, with its report, checks, reviews and change, as **Recent runs** (started today or running) and a **Previous runs** section that starts closed and remembers how you leave it. **New implementation** takes what to build, with a routine or a rules file if you like, and hands `/foundry:run implement …` to the session behind the app, or shows it to run when none is listening (the hub, say). It can't be started from a phone |
| **Implement › Routines & Rules** | The implementation routines, implementation skills and rules files of each project (`.claude/orchestra/`) and yours, with the default implementation routine: yours, or the one the project keeps in `.claude/orchestra/defaults.json` (`{"build_routine": "<name>"}`), which wins and travels with the repository |
| **Reviews › Automation** | Your automatic review policies (see below) |
| **Settings › Projects** | Every repository with implementations or saved reviews |
| **Store** | Every review skill and routine, to install, update, remove or copy to yours (see [The store](#the-store)). Laid out like Reviews: pick the kind and a state (installed, not installed, has an update, edited, shadowed) beside the title, and search by name, what it's for or author |
| **Settings** | Every setting, saved all at once |

**New Review** says exactly what will be reviewed:

- **My branch (local):** pick the **Repository** (the conversation's own, any you picked or reviewed before, or **Another folder…**, typed or browsed to). It shows the branch checked out there, how far ahead it is and whether there are uncommitted changes; **Compare with** lists that repository's branches, starting on its default.
- **A PR or MR:** paste its link; the form reads which forge, repository and number it is. **Local copy** starts on **Git Diff Only**, and offers the copies of that repository on this machine (matched by their `origin` remote), **Another folder…**, or **None: clone the repository**. Git Diff Only downloads nothing but the PR's diff: reviewers see the changed lines and the lines around them, and findings must point at lines the diff shows (a Markdown report stays with the review, as there is no repository to put it in). With a local copy, reviewers read your code as it is on your machine (your CLAUDE.md, your setup), with the PR checked out on the side. With none, a fresh clone is made for this review in Foundry's data folder (blobless), so reviewers still see the whole repository and not just the diff; **After the review** says whether it is deleted when the review finishes (the default) or kept. A kept clone shows on the review's page, under Review metadata, with **Delete clone**; deleting the review deletes it too. Posting and Run again work either way: posting names the repository to gh/glab, and Run again clones afresh. A folder that is a copy of another repository is refused.
- **Extra context** (either kind): folders and files the reviewers read as background, like a spec, design notes or a related repository. **Browse…** lets you tick several folders and files, across as many folders as you like, then **Attach selected**; **Attach this folder** takes the folder you're in; or paste a full path and **Add**. Up to 20. The hunter uses them to choose skills, and each reviewer reads what bears on its concern, so a change that goes against the attached spec can be a finding. Findings are only ever on the reviewed code. **Run again…** keeps them unless you remove them.

**A review's page** opens with **Review metadata**: the repository (linked on GitHub or GitLab) and its local folder; for a PR/MR, its link, state, author, assignees, reviewers and labels; the source and target branches with the commits compared; where the code was read from (your checkout, a local copy, a clone, or the diff only); the routine; the **Extra context** you attached (each folder with its number of files, each file with its size); and timing, status and what you did with it. The hunter's plan comes next, then the findings.

**Each finding, at a glance.** A finding opens to a one- or two-sentence summary, then clearly divided sections:

- **Evidence:** the reviewer's two to four points on why it's real (what they traced and checked), and every code spot behind it: the flagged lines first, then up to four more (a caller, a test, a config line, in any file), each with its code and a few words on what it is. Pick the spot the PR/MR comment (or the report) points at; the first is used unless you pick another. A spot outside the changed lines can't hold an inline comment, so its finding goes in the review comment instead.
- **Reviewer Context:** what the reviewer found around the change that matters for judging it, their confidence, and which skill found it.
- **Suggested fix** (when there is one): chosen the same way as the spot, between **Leave the fix out** (the default) and **Include this fix**.

**Your call on each finding.** Mark it **Valid**, **Not valid** or **Not sure**, choose how its **comment for the author** is made, and press **Add to the review**:

- **Generated** (the default): Claude writes the comment in your conversation when you generate the report, at the **Length** you pick (**Concise**, **Standard** or **Verbose**; Standard by default) and as **human-sounding** as the slider says (0 reads like a linter, 100 like a thoughtful colleague; 70 by default). The box is context for Claude: what the comment should include or stress. **Attach a file or folder for Claude** under it adds files Claude reads before writing that one comment, like a spec or an incident write-up; they stay with that finding only, and changing them drops its comment so it's written again. Claude's comments are saved into the report, so the report shows them before anything leaves the app; changing any setting of that finding drops its comment so it's written again.
- **Typed:** the box is the comment, posted under the finding's title.

A **Generated signature** goes under every comment Claude writes: set yours in **Settings → Comments** (for example `🤖 Generated By Taylor-Bot`; empty for none). In a finding's Your call you can turn it off for that comment or give that comment its own. Typed comments are never signed.

**Add | Ignore | Auto**, the pill at the end of each finding's title line, settles a finding without opening it: Add puts it in the review as valid (as Add to the review does); Ignore marks it not valid and keeps it out, dimming the row; Auto leaves it to Claude, which decides at Generate report whether it goes in (judging it against the code) and its spot, fix and comment. The row then says what Claude chose, with its reason on hover. Click the side that is on to clear it: not judged, not added. Remove from the review, inside a finding, clears it the same way. With any other choice the spot, the fix and the comment follow your choices inside the finding. A finding an automatic review left to Claude says so inside, with **Decide them yourself** to take them back.

What reaches the author is short: the title, the comment, and the fix if it goes; the evidence and context are for you.

### On your phone

You can look at counsel-review on your phone while you're away from your desk: reviews and their findings, reports, routines and skills, automatic-review policies and their log, and settings. **By default the phone only reads.** Running a review, adding or ignoring a finding, generating a report, posting, changing a policy or a setting, installing from the Store and the Git tokens all stay on your Mac. The page leaves those controls out, a page that can't work there says so in one line, and the server refuses every change from the phone, whatever the page shows, and never sends the tokens there.

1. Turn on **Settings → Phone → Open on your phone**. It's off by default. It's read from `settings.toml` in Foundry's data folder only, so nothing in a repository can turn it on.
2. Make sure the app's server runs. A Claude Code session starts it when phone access is on, or run `counsel-review start` in a terminal.
3. On your phone, on the same Wi-Fi, open the address that **Settings → Phone** or `/foundry:info` gives, such as `http://your-mac.local:8378`.
4. Type the 6-digit code shown with it. You type it once; the phone keeps a cookie for 30 days, and the page a key of its own; it takes both. After five wrong codes, no code is accepted for five minutes.

On the phone the app has a layout of its own: a tab bar at the bottom (Home, Create, Implement, Reviews, Settings, Store; no Create in look-only mode), one column, controls sized for a thumb, a finding's Add / Ignore / Auto across the screen, the selection's actions pinned while a list scrolls, and dialogs as sheets from the bottom. It follows the screen's width, not the device: from 600 points wide (a tablet, a phone on its side, or the iPhone Duo opened) details sit side by side again, a row's buttons go back to its right and the tabs show their labels beside the icons; folding or unfolding the Duo switches it as you go, without a reload. Your Mac's app looks as before at any width.

Or skip steps 3 and 4: **Settings → Phone** on your Mac shows a QR code. Scan it with the phone's camera and Foundry opens there, signed in. Each QR code works once, within ten minutes; **New QR code** makes another. It holds the Mac's network address and a one-time key, never the code or your token, and a phone can't make one.

The phone address uses port 8378 by default (Orchestra's is 8377); change it under **Port**. When servers of several versions run (each session starts its own), the newest one has the port: it asks an older one, proving it holds the app's key, to close its phone listener only. A server from before 0.50.0 can't be asked and keeps the port until its session ends. The listener answers only to your Mac's `.local` name and its network address. On your Mac, the app works as before, at `127.0.0.1` behind its own token.

**What the phone can do** (under Settings → Phone) starts at **Look only**, as above. **Look and change** lets the phone do what your Mac can: start and re-run reviews, decide findings, write comments, generate reports, manage policies, settings and the Store, and delete. Posting still goes through Claude in your Claude Code chat, which asks you before anything is posted. Even then, the phone can never see or change your Git tokens, and it can't change the Phone settings themselves, so it can't keep or widen its own access.

It's plain HTTP, so anyone on the same network can see what the phone loads. Use it on a network you trust, such as your home Wi-Fi, and turn it off otherwise. The code and the cookie's value are kept in `phone.json` in the data folder, readable by your user only; delete that file and `phone-page.key` to make a new code and sign every phone out.

### Waiting for your review

While Claude Code runs, Foundry asks GitHub and GitLab every 10 minutes (Settings changes how often, or turns it off) which open PRs and MRs wait for your review, and lists them on Home and at the top of Reviews, with their count on the Reviews tab and in the status line. A toast says when a new one arrives.

- **GitHub:** github.com, where a review is requested from you or from one of your teams.
- **GitLab:** gitlab.com and each self-hosted server in Settings, where you are a reviewer.

It asks; nothing is sent to it. So it needs no public address, webhook or admin rights on a repository: only `gh` and `glab` signed in, or the tokens in Settings, with the scopes they already need. A forge without its CLI installed is skipped; one that can't be reached keeps its last list and says why under the list.

Each request shows its repository, author and last update, and **reviewed before** (with **new commits since** when it moved on) when you've reviewed it already, **review asked for again** when the author re-requested your review since, and **your approval was revoked** for a PR/MR whose approval, posted from Foundry in the last 30 days, was dismissed, reset or withdrawn (such a PR/MR is listed even when it no longer asks for you). **Review** opens New Review on it, as a PR or MR; **Open** opens it on GitHub or GitLab; **Dismiss** hides it until it gets new commits, and **Show them** brings the dismissed ones back. **Check now** asks at once. What it found is kept in `inbox.json` in the data folder. Nothing checks while Claude Code is closed.

A request an [automatic review](#automatic-reviews) policy covers says so under it: **auto · <policy>**, and whether it will be reviewed now or why not (a draft, your own, already reviewed at this commit, a daily limit reached, or Claude Code's command line signed out).

### Automatic reviews

**Automation**, under Reviews, gives Foundry your standing permission to review requests that ask for you, and to post within your rules, while its server runs (Claude Code open, or `counsel-review start`). Each permission is a **policy**, its own file in `auto/<name>.toml` in the data folder, so it never goes in a repository and is easy to copy to another policy. A policy says:

| | |
|---|---|
| **Policy parameters** | Repositories, added as chips (host/owner/name, or a pasted link to the repository or a PR/MR; paste a list to add several); authors, picked from a search of GitHub/GitLab people by username or by email (an email matches the PR author's newest commit; empty: anyone who asks you); whether to skip drafts; and **Review again when**: the author asks for your review again, an approval you posted is dismissed, reset or withdrawn (new policies have these two), or its head commit changes. Your own PRs/MRs never are. Policies from before 0.8.17 keep their New commits choice. |
| **Review resources** | The routine, and the code it reads: a fresh clone (deleted after each review unless **After the review** keeps it), the diff only, or a local copy (read, never changed). |
| **Review content** | One row per level, Critical, Medium and Low: **Summary only** (counted in the summary comment, no comment of its own), **Comment**, or or **Comment and request changes**, the same three for every level. The levels stay in order: choosing one adjusts the others. Then **Approve if** (below).  |
| **The decision** | **Approve if**: nothing is found; only Low findings; only Medium or Low findings; no finding gets a comment; always, whatever is found; never (comment only); or never, and request changes on every review. A level marked to request changes does so unless Approve if is Always; otherwise the review comments only. |
| **Review style** | **Comments**: written by Claude for the PR's author after the review (as Generate report does: a headless step that writes them and generates the report, and never posts), or the finding's own text. Written ones take a **Length** (concise, standard, verbose), how human they **Sound** (0-100), optional **Guidance** for every comment, and a **Signature** (from Settings, the policy's own, or none). Also whether **Suggested fixes** go with them. Policies saved before 0.8.24 keep the finding's own text. |
| **Permissions** | Draft or Post as me; comments at most in one review (the most severe first); its own daily limit, under the overall one in Settings (10 a day by default, every policy together). |
| | **Draft** (the default): the review and its report wait in Reviews for you to press Post. **Post as me**: posted as soon as it is done, under your account. And **On** or **Off**: a new policy starts off. |

Policies are made, changed and switched on only on that page: there is no command for it, and Claude doesn't edit them. Switching on a policy that posts asks you first. The policies list selects several, as Routines & Skills selects skills, to switch them on or off or delete them together (all or none; deleting asks first, and their log stays); a policy's row opens it to edit.

When a check finds a request a policy will review, Foundry runs the review on Orchestra's engine, one at a time. Each of its agents may read the code under review and the review's own folder, run Foundry's read-only git, and write in that folder; everything else is refused, so it can't post, push or change your files. Then plain code, not Claude, picks what goes: each finding at or above your level, most severe first, as its own comment, with the summary and decision from your rules. Findings that make the same point (in the same file, within 5 lines, with titles sharing at least two words and a fifth of their words) go as one comment, the most severe of them; the log says how many were merged. The review itself keeps them all. A toast says when a review is ready or posted, or failed. Reviews it started carry an **auto · <policy>** tag, and the page lists every review, post and skip with its reason.

It needs Claude Code's command line signed in on its own: run `claude auth login` in a terminal once (the desktop app's sign-in doesn't carry over). Until then nothing runs, and the page says so.

### Generate report

Under the findings, **Generate report** takes you through three steps, each opening once the one before is done:

1. **Summary:** the general comments that open the report, before the findings (optional: **Continue without a summary**).
2. **Decision:** **Comment only**, **Approve** or **Request changes**. It goes with the report whatever you do with it.
3. **Generate the report**, or **Save for later**. The step lists the findings you added and how many comments Claude will write. Generating freezes your summary, your decision and those findings, each with its final comment, as **Report 1**, **Report 2**, and so on. When Claude owes comments, it writes them in your Claude Code conversation first, and the report appears on the page when it's ready.

Every choice is saved as you make it, so you can leave at any step and come back later from Reviews.

**From a generated report**, and only from one, the latest report in **Reports and posts** (below) offers:

- **Export Markdown:** writes the report to `.counsel-review/reports/<branch>-<time>-report-N.md` in the repository (kept out of git), or into the review's own folder for a diff-only review, and offers to copy it.
- **Post N comments to PR #482…** (the button names what it will do): your Claude Code conversation shows the draft and posts only when you say yes. GitHub posts it as one review with your decision (and refuses approving or requesting changes on your own PR). GitLab approves after the comments; it has no "request changes" state that can be set from here, so that choice opens the summary with "Changes requested.". A review of your own branch posts to its open PR/MR, once the branch is pushed and has no uncommitted changes.

You can generate a fresh report at any time; the card says when your choices have changed since the last one. Posting the same review twice is blocked: once a review has been posted, a later report can only be posted if it has findings that weren't posted before, and then only those go.

### Run again

**Run again…** on a review's page opens a dialog. Anything you leave as it is runs as it did last time; the foot of the dialog lists what you changed.

- **What runs:** **A routine** (starts on last time's), or **Pick skills**: tick the skills to run, starting on the ones that ran last time. Picked skills replace the routine's; the routine still sets the hunter, the minimum level and its notes.
- **More context:** **Carry this review over** gives the reviewers its findings with your call on each, its latest report and what was posted, with the replies, so they check what still holds and skip what you marked not valid. Last time's extra folders and files are kept; add more or remove them as on New Review.
- **Other people's comments** (when there's a PR/MR): **Leave them out**, **Read as context** (the reviewers don't repeat what was already said), or **Read and judge each**: a judge checks every comment against the code and calls it valid, partly valid, not valid or unclear, with its reason. Your own comments are left out. They're read from the PR/MR when the review starts (read only).

**Start review** sends you to Reviews, where the new review shows under **Running now** straight away (as **Starting…** until your Claude Code conversation has it running). Its page links back to the review it was run again from, and shows **Other people's comments** with the judge's verdicts.

From the chat: `--skills a,b`, `--from <review id>` with `--carry`, and `--others read|judge`.

### Reports and posts

One card keeps the review's history, newest first, under two tabs:

- **Reports:** every report you generated (**Report 2 · latest**, **Report 1**, …), as it was frozen: its decision, the summary, and one thread per finding on changed lines, each marked posted or not. The latest one carries **Export Markdown** and **Post**. Each report lists the Markdown files made from it; **View** opens one right there, rendered or as source, with **Copy**. Exporting opens the new file straight away, and the Markdown rows in Review metadata have a **View** button too.
- **Previous posts:** every post to the PR/MR, as it went out (**Post 2**, **Post 1**; a post made before reports were kept shows as **Earlier post**), with a link to it. Each thread shows the replies people left under it. On GitHub, what people wrote on the PR's conversation after a post shows under its review comment; on GitLab the summary note has its own replies.

Pick a report or post in the row under the tabs. The summary and every thread fold open and shut (**Expand all** / **Collapse all**). Replies are read from the PR/MR with `gh` or `glab` (read only) when the page opens, at most every 10 minutes, and whenever you press **Check for replies**.

**Review metadata** at the top shows the latest report, each post (which report, where, when, how many comments, the decision) and each Markdown file. The Reviews list marks a review posted, Markdown saved, report generated, or saved for later.

A finding you marked Not valid can't be added. Your calls stay with the review (`triage.json` in its folder); the reviewers never see or change them.

**Search.** Home has a search box over everything: pages, settings, reviews, the findings in them (their titles, files and reasoning), routines, and review skills (their full text). Results are grouped by kind and each opens where it points: a finding opens its review with that finding expanded, a setting scrolls to it. Arrow keys move through the results and Enter opens one. Reviews, Routines & Skills and Settings each have their own search bar for just that page; `/` puts the cursor in it.

Reviews are kept in the plugin's data folder until you delete them; each is a few kilobytes. A review started from the app or while it is open shows under Running now, and the app opens it when it finishes. PR/MR comments are still only posted after you say yes in the conversation.

How it works: the mod starts one small server for the session (`scripts/page_server.py`) on `127.0.0.1`, always at the same address: **http://127.0.0.1:47823/foundry** (the earlier `/counsel-review` leads there). A browser first opens it through a link from the plugin, which works once, for ten minutes, and never carries the app's token. The page keeps the token itself, in storage only this address's own page can read (no cookie, which every port on the computer would be sent), so the clean address then works by itself in that browser, as a bookmark too. A browser without it shows what to run. The app's API wants the token, so other programs and other users on the computer can't use it. A new session's server takes the address from one whose session ended (or from its own before a reload); while another session is using it, the new one runs on a free port and says so. To move it, run `page_server.py --port <port>` once; to get a new token, delete `app.json`: browsers then need `/foundry:info open` once more. The server answers the read-only views and the settings itself; for the creator's model, starting a review, and moving the page to the view a command names, it relays to the mod. When the app is already open in a tab, a command just moves it to its view; otherwise the plugin's `open` skill opens the address, which takes one short step in the main conversation (a mod can't open the browser pane itself). The server stops by itself two minutes after the session ends. If the app can't start, `/cr routines`, `/cr settings` and `/cr create` fall back to doing their job in the conversation.

## How it works

| Part | Does |
| --- | --- |
| `skills/review` | Starts a review on Orchestra's engine, waits and shows the report |
| `packs/review.json`, `scripts/pack.py` | The review as a job for the engine: prepare, hunt, plan, review in parallel (and judge), check, clean up |
| `scripts/counsel_core/engine.py` | Finds the engine and starts, waits for and stops a review; the command, app, automatic reviews and MCP server all use it |
| `agents/counsel-hunter` | Reads the change and writes the plan: which skills, on which files, and why the others were skipped |
| `agents/counsel-reviewer` | One per planned skill: investigates beyond the diff and writes line-anchored findings, each with its evidence |
| `scripts/counsel_core/store.py` | The store: its kinds, the index, fetching at one pinned commit, the lock, install, update, remove and copy |
| `scripts/counsel_core/validate.py` | The checks a skill or routine file must pass, shared by Create, the loaders, the store and its CI |
| `agents/counsel-judge` | When you ask for it: checks each of other people's PR/MR comments against the code and gives it a verdict with its reason |
| `skills/send` | Run by the app's Generate report and Post: writes the comments Claude owes and generates the report, or shows the report's draft and posts it only on your yes |
| `scripts/counsel.py` | The helper: collects the change (a worktree for peer mode), keeps run state, checks every finding against the real file, removes duplicates, renders the report, builds and posts comments |
| `hooks/register.tsx` | The mod: the `/foundry:*` commands, the status line, and the web app's bridge (its server, the creator's model, starting reviews) |
| `app/` | The web app's source: React and TypeScript on Ink, built into the committed `app/dist/` (`cd app && npm install && npm run build`). `app/vendor/ink/` is copied by `node Ink/scripts/sync.mjs Plugins/foundry/app` and never edited by hand |
| `scripts/page_server.py` | The web app's server, which serves the built app from `app/dist/`. `counsel_core/archive.py` reads and deletes saved reviews for it, `counsel_core/search.py` searches reviews, findings, routines and skills. A server left running across an install restarts itself when its page is next loaded (`counsel_core/page_fresh.py`) |

Findings whose file or lines don't exist are dropped before you see them, and overlapping findings from two skills are merged.

**Files not read.** A reviewer is given the files the hunter picked for its skill, so on a large change some files may reach none. The report, the review's page, `counsel.py` and the MCP tools, and a posted comment then say how many changed files were not read and name each with the reason (the hunter's, or that its reviewer did not finish). A comment folds a long list; if it can't fit the forge's size limit, it says how many names are not shown. An automatic review never approves such a change: it comments instead.

## QA for iOS apps

`/foundry:run qa <ticket>` tests the bullets under a ticket's `## Acceptance criteria` in the running app
([design](../../docs/foundry-qa-design.md)). Before the app is built, a model writes what must be seen and a second one
checks it; in the simulator a model picks each step to the screen from a closed list; plain code decides **pass**,
**fail** or **could not check**. It also lists what else it finds (crashes, buttons with no label or that do nothing,
dead ends, overlapping or cut off content) and writes `report.md`. It stops at `[limits] max_usd` (default 5) or
`--max-usd`. It asks before first building a project, and your yes covers every working copy of the same repository on
this Mac (a submodule, or a `.git` its repository does not point back to, is asked about and remembered for that folder
alone). It also asks each time when an app uses the network and `qa.toml` names no test setup
(`[launch] test_data = "..."`).

Once the plan is checked, the run says how many of the ticket's criteria it can check at all: on stderr before anything
is built, as `checkable` in the result and first in `report.md`. A criterion the plan ruled out gets no driving and no
time on a screen, so its screen is not looked at either. One only a look can settle is still taken to its screen, for
the screenshot and the model's opinion, and is not counted as checkable.

**QA never taps a buy button.** This holds for every tap: a criterion's own steps, the way to a screen, the
exploration, tabs and segments, `replay` (files saved earlier too), `export` and web pages. Not tapped:

- a button whose name says it buys (buy, rebuy, pay, purchase, order now, checkout, subscribe, unlock, upgrade, pro,
  premium, trial, restore purchases, donate, top up, remove ads; whole words, so "Profile" and "Product" are tapped)
  or carries a price ("Bet $5");
- an agreeing button (Yes, OK, Continue, Confirm, Accept and the like) on a screen where any visible text names a price,
  a purchase or a subscription.

Each one is listed in `report.md` under **Not tapped** as "not tried: looks like a purchase", and a criterion that
needs it is **could not check**. A system purchase sheet that appears anyway ends the run at once as **could not
check**, with nothing tapped on it. Where a button is play money, the project may allow it by its whole label, and the
report shows each allowance:

```toml
# .claude/foundry/qa.toml
[taps]
allow = ["Bet $5", "Yes"]   # "Yes" is then tapped under any price, e.g. a game's insurance
```

An allowance never covers a system purchase sheet. No plan, replay file or exported test can carry one: the XCUITest
always refuses, so a criterion that needs such a button is left out of it.

Before the screens are revisited on other sizes and appearances, each tab and segment of them is opened (never one that
looks like it buys, deletes, sends or signs out) and what it shows is revisited too, up to 12 more states. States with
one title are named apart, by what is selected or by a number.

**Numbers and repeats.** States that differ only in numbers (a bet, a count, a time) are one screen, screenshot and
revisited once. Screens whose controls differ, in kind, words or which tab or segment is selected, stay apart. One
problem is listed once: findings of one kind in the same words, numbers aside, are joined, and name every screen they
were seen on. Unlabelled buttons at different places stay apart.

**Broken labels.** A word, number or range set over more than one line with no space to break at is listed as
suspected, told from the frames of plain texts. Numbers and words of 2 or 3 letters are judged more strictly, and a
label inside a button or a heading is not judged. The sample app shows two with
`--config sample/qa/app/qa-short-labels.toml`.

**Two screens side by side.** On an open iPhone Duo an app may show the screen beside another one, such as its list. The
screen is then known by its own title, and what is found in the other pane is listed under that pane's title. Two panes
are told from the frames: a wide screen with an empty strip from top to bottom near its middle and a title on each side
at about the same height, one of them a heading. The sample app shows it with `--config sample/qa/app/qa-two-panes.toml`.

**The saved tests.** A good run saves the criteria that passed as one replay file a ticket, in Foundry's data folder.
`qa tests` lists every one of a project (files saved by earlier versions too): the criteria saved and left out with
why, the commit it was saved at and its last results.

```bash
python3 scripts/qa.py tests --project <folder>                       # the list
python3 scripts/qa.py tests run <ticket|all> --project <folder>      # run again, with no model
python3 scripts/qa.py tests remove <ticket> --project <folder>       # asks first (--asked is the yes)
python3 scripts/qa.py tests back <ticket> --project <folder>         # the version before; --screens for screen tests
```

A new good run keeps the version before it, and `back` swaps the two (again to undo). `remove` moves the files aside
and `back` brings them back; nothing is deleted.

**Tests in the project.** `tests save` puts your saved tests in the project, so they are in git with the code and work
on another Mac: `qa-tests/<ticket>.json`, and `<ticket>.screens.json` for screen tests. **Save to project** on the Tests
page does the same. Set another folder inside the project with:

```toml
# .claude/foundry/qa.toml
[tests]
folder = "tests/qa"
```

```bash
python3 scripts/qa.py tests save <ticket|all> --project <folder>                 # shows the files; --asked writes them
python3 scripts/qa.py tests use <ticket> --copy mine|project --project <folder>  # when the two copies differ
```

It commits nothing, and writes over no file that is not one of Foundry's. A test that types into a field for a secret or
a value shaped like a token, or that holds a value the app is built or launched with, is held back; read the shown files
before you commit them, as no check finds every secret. A project's file is data from outside: it holds no launch
argument, environment or allowed button, goes through the same guards as your own, and is marked **from the project**
until it has run here. When yours and the project's differ, both are listed and nothing of that ticket runs until you say
which counts. `remove` and `back` act on your own copies only, and results are kept in Foundry's data folder.

**Saved tests in a build.** A build routine whose review gate lists `foundry qa` can also run every saved test of the
project after a change. Off by default; turn it on per project:

```toml
# .claude/foundry/qa.toml
[tests]
in_build = true
```

The saved tests run first, on the build of the change, with no model and no cost. A failed one goes back to the builder
like a failed criterion, and the paid QA run waits until they pass. What cannot be checked stops the build and is shown.

**Screen tests** are listed apart. A run that goes to its end also saves the way to each screen the sweep reached (none
with `sweep = false`), and `tests run` walks them after the ticket's criteria. Passing means only that the screen could
be reached and showed its known elements; it is never a criterion passed. A screen is known by its headings, buttons,
tabs and links, by label only, at most 12: no value of any element, and no label with a digit, `@` or a comma or over
40 characters. No way is saved with a tap at a position, typing, or a button that may delete, send, pay or sign in or
out. Each tap goes through the purchase rule, and a test file holds no allowance, launch argument or environment. A
screen test fails only when the app ends, both of two times.

**Out of date.** In a saved test, criterion or screen, a button, field or element that is not found by name is never a
pass: a step or a screen that misses it is **could not check**, with "test out of date?".

**Run them all.** `tests run all` builds once and makes one simulator for every saved criterion and screen test of the
project. Before each, the app is ended, its privacy answers and the simulator's keychain are reset, and it is
uninstalled and installed again; what it keeps on a server stays. Each has a time limit (`[limits] test_seconds`,
default 180): one that runs over it is **could not check**, a new simulator replaces the one it may have left stuck,
and the others go on. A stop ends everything, as does a system purchase sheet. The yes to building and to an app's
network use is asked once, before anything is built. One `report.md` and `result.json` say what broke since each test
last passed: what newly fails, what passed before and cannot be checked now, and for each test its result, when and at
which commit it last passed.

**In the app.** **Tests**, under Implement, lists every project that has saved tests: each ticket's criterion
and screen tests with the commit they were saved at, the last result, what was left out and why, each test's steps in
plain words and the last screenshot. A project whose folder is gone is still listed. **Run** (one ticket) and **Run
all** (one project) start `tests run`, with no model, one run at a time, and the page asks first whatever the command
asks. **Remove** asks, and **Bring back** undoes it. On a phone the page only looks, at both levels.

`scripts/qa.py` builds a commit in a clone outside the project, makes a simulator of its own, installs and launches the
app, and deletes both afterwards. Only `run` calls a model.

```bash
python3 scripts/qa.py run --project <folder> --ticket <number or file>
python3 scripts/qa.py export --project <folder> --ticket <number or file>   # the replay file as an XCUITest
python3 scripts/qa.py check                      # is AXe usable?
python3 scripts/qa.py smoke --project <folder>   # build HEAD, launch it, read the screen
python3 scripts/qa.py verify --project <folder> --plan plan.json   # judge a plan's criteria
python3 scripts/qa.py cleanup                    # remove what a dead run left
```

**XCUITest export.** `/foundry:run qa export <ticket>` writes what a good run saved as one Swift test file, with no
model and no simulator: one test a criterion, launched as `qa.toml` says (`[launch]` arguments and environment are
written into the file), stricter than QA where XCUITest cannot say the same. What is left out is named in a comment with
why. The file goes to Foundry's data folder or `--out` outside the project; adding it to the UI test target is a build
you ask for. `python3 sample/qa/xcui/prove.py <empty folder>` shows it pass on the sample app and fail on a planted
break (needs XcodeGen).

**Verdicts.** `verify` takes each criterion from a fresh launch: the way to its screen, the state to confirm, the steps,
and what must then be seen (`sample/qa/plan.json` is an example). A **pass** needs the starting state confirmed, the
expected thing not there before, and then there on the named screen for 3 seconds, up to the last look. Seen means: in
the accessibility tree, on screen, answering a hit test, and with something drawn in its place in the screenshot. A
**fail** must happen twice. Everything else is **could not check**: a picture, a step by position, an ambiguous name,
text a canvas draws, something a scroll after a tap brings into view that was there anyway, something said to be gone
after a swipe. A pass can still be wrong in two cases: a picture or drawing with no accessibility element lies over the
thing, or it goes away after more than 3 seconds. `python3 sample/qa/app/make.py <new folder>` makes the sample app a
project to try it on.

It needs a Mac with Xcode and Python 3.11. Taps need [AXe](https://www.axe-cli.com) 2.3 up to 3.0, which you install
(`brew install cameroncooke/axe/axe`); Foundry runs it and never bundles it. Without it, or when a tap on Foundry's own
check app has no effect, the run uses `simctl`: launch, light and dark screenshots, the crash check and your UI tests.
Settings go in `.claude/foundry/qa.toml`, read from your working copy: `scheme`, `bundle_id`, `[build]`, `[launch]`,
`[simulator]`, `[limits]` and `[taps]` (`scripts/qa_core/config.py` lists the keys).

A run waits while the Mac is busy before building or booting. Cleaning up never waits. A stop or a kill removes the
run's simulator and clone; if that is cut off too, the next run or `cleanup` removes them.

**What it does not protect.** The build and the app get a clean environment, without your tokens. They are not
sandboxed: a project's build steps, and an app in the simulator, run as you and can read your files. Run it only on
code you would build yourself.

**Flutter.** AXe reads and taps Flutter apps in a debug simulator build (checked with Flutter 3.13.9 on iOS 26.5 and
27.0). A control with no label can be tapped only by position, and text drawn with `CustomPaint` cannot be read, so it
can only be seen in a screenshot. A Flutter project needs its build commands in `qa.toml`; the run prints them when
they are missing. Flutter 3.13.9's own `flutter build ios --simulator` fails with Xcode 27.3, hence `xcodebuild`.

### Use the app like a person (no ticket)

- **Start:** say "test my app" or "try signing up in my app" to `/foundry:run qa`.
- **Watch:** the session shows a line for each step and each problem as it is found.
- **Stop:** say stop; the simulator is deleted and you get the report written so far.

One agent uses the app in a new iPhone simulator, as a person would, and reports **Broken**, **Looks odd**, **Seen once** and
**Seen but not tried**, with screenshots and the steps. It needs AXe, and `python3` 3.11 or newer.

A game with play money needs its buttons listed, or the tester cannot place a bet. List their whole labels in
`.claude/foundry/qa.toml`, and the tester asks you with each of them before the run:

```toml
[taps]
allow = ["Add $5", "Add $25", "Rebuy $1,000", "Yes", "No"]
```

Only the exact label counts, and every button under the finger has to be listed. No list allows a purchase of the app,
real money, a system purchase sheet or anything the tester never taps. A listed "Yes" is tapped on a screen with a price
only where a question there names one of the prices in your labels ("Insurance for $5?") and none names another. For a
question whose amount varies, write the whole question with `*` for the amount, and check that it is play money:

```toml
[taps]
allow = ["Add $5", "Yes"]
questions = { "Yes" = "Insurance for $*?" }
```

That "Yes" then counts only while exactly that question is next to it, with no other question on the screen and nothing
there about buying, subscribing, unlocking or restoring. The tester cannot tell a real price in the same words. The
report says how often each was tapped.

A run is 40 steps or 20 minutes
by default, and uses your plan. Nothing is ever "passed". The report lists the controls it saw and did not try.
**Broken** is only what the picture shows and no design choice explains; the rest is **Looks odd**.

**Keep a problem as a test.** Ask, after a run, to save problem 2 as a test. It is made from the recorded steps, not from
the agent's words, and kept in Foundry's data folder. It runs again with no model and no cost:

```bash
python3 scripts/qa.py tests keep 2 --project <folder> --run <report folder>   # answers with its name, bug-…
python3 scripts/qa.py tests run <bug name|problems> --project <folder>
```

| Result | When |
| --- | --- |
| `still there` | The app ends again, or the screen reads and looks as it did (a tap that changed nothing still does) |
| `gone` | Only where code can be sure: the app no longer ends, or the tap that changed nothing now changes the screen |
| `could not check` | A screen could not be reached, a step was refused, or the screen changed and code cannot tell whether that fixed it. The reason says which |

- A replay goes through the same guard as the tester: a saved step on the never-tap list is refused.
- Only a Broken or Looks odd problem seen both times it was tried again can be saved, and never one that signed in.
- A wrong value, cut-off or unreadable text that has been fixed answers `could not check`: look at the screenshot.
- Pictures are compared as good as exactly: a blinking cursor, a clock in the app or changing content gives
  `could not check`.
- Nothing is written to your project unless you ask: `qa tests save <bug name>` shows the file and asks, then writes
  `qa-tests/<bug name>.problem.json`. It holds the names and values that were on the screen. `remove` and `back` work as
  for other tests.
- The app's Tests page lists them under the project, with **Run** and **Run all saved problems**.

**Start it from the app.** In the app opened with `/foundry:info open` from your app's folder, **Implement → QA → Try an
app**: pick the project, say what to try (or nothing, for "test it"), press **Start**. It asks there what a session
asks: building and running the project, buttons `qa.toml` lets it tap, an app that uses the network. Signing in needs a
test account you made for this; it is used for that run and not saved. While it runs the page shows the step, the
problems so far and the latest screenshot, and **Stop** ends it and deletes its simulator. The results stay on the same
page, under **Tester runs**.

- With no session, Foundry starts Claude in the background with no built-in tool, no settings, no skill and no other
  server: only the guard's five tools, and every other request for permission is denied. It uses your plan and stops at
  `[limits] max_usd` (default 5).
- One run at a time, and none while a Tests page run is going.
- On your Mac only. A phone can neither start nor stop it.
- It tests the last commit (`HEAD`), as a session does.

The testing agent has no shell and no file access: its only tools read the screen, do one thing and note a problem.
Each action is checked by code first. It never taps what looks like buying or a price, deleting, erasing, resetting,
sending, posting, sharing, inviting, calling, cancelling something you have (an order, a booking, a subscription) or
signing out, never allows a permission, types only into a field it
tapped, and signs in only with a test account you made, asked each time.

What the guard cannot do:

- It matches words. A button named only by a picture it has no name for, or in another language, can get through, so
  run it on test data.
- A session that starts the run still has its own tools. It reads the agent's answers and the step lines, which
  repeat text from the app.
- Nothing stops an app from reaching its real server.

### Web pages

`scripts/qa.py web` tries a page served from a folder (an `index.html` and its sample data) with the same verdict
rules. It needs Node 20 or later and Playwright 1.66.1, which only `web install --yes` installs, into Foundry's data
folder; without `--yes` it prints what it would do.

```bash
python3 scripts/qa.py web install                      # what would be installed; --yes installs it
python3 scripts/qa.py web verify --dir <folder> --plan plan.json
python3 scripts/qa.py web run --dir <folder> --ticket <file> [--max-usd 5]
python3 sample/qa/web/prove.py <empty folder>          # the sample page's planted bugs, with no model
```

A copy of the folder is served on 127.0.0.1 (GET and HEAD only) and is gone after the run. Every attempt has a new
browser with an empty profile, service workers blocked, and reaches nothing but that server. A fail is held back as
**could not check** when the page draws content its element list does not have (a canvas, a frame, a picture without a
name, CSS-made content) or opens a dialog. `web run` has no findings, sweep or replay file.

## Tests

```bash
cd tests && python3 -m unittest discover -s .
```

```bash
claude plugin test .
```

The first runs the helper's tests, the second the mod's. `claude plugin validate .` checks the manifest, the skills, the agents and the mod.

## Demo data

`sample/` holds a demo to look at the app with: 11 sample reviews in every state, the three small repositories they point at (`repos.tar.gz`, branches included), and the history of the PR #482 review (two reports, an earlier post, a post with replies).

```bash
python3 sample/seed.py --seed
```

It writes only the demo's own reviews and `sample/repos` into the data folder (`CLAUDE_PLUGIN_DATA` when set), so your other reviews, routines and settings stay as they are. Rerun it any time to put the demo back as it was.

Nothing is written without `--seed`: with no arguments or with `--help` the script prints its help, which names the folder it would use, and exits (status 2 for no arguments, 0 for `--help`). `--data <folder>` seeds that folder instead of `CLAUDE_PLUGIN_DATA` or the usual one.

## Known limits

- GitLab support is tested against recorded `glab` output only; it has not yet been run against a live GitLab.
- Posting is one review per run on GitHub, and one discussion per finding on GitLab (a retry after a failure posts only what is left).
- Posting a review of your own branch needs the branch pushed and clean: the PR's head must be your local HEAD.
- GitHub Enterprise hosts aren't recognised from the remote yet; name the PR as `#N` to review one.
- A review of another repository than the conversation's own reads and runs commands there from this conversation; Claude Code may ask for permission to work in that folder.
- Automatic reviews run only while the server runs (Claude Code open, or `counsel-review start`), one at a time. A review that fails isn't tried again at the same commit by itself; the log says why.
- A clone kept after a review stays in `<data>/clones/<review id>/` until you delete it on the review's page, or delete the review. Clones made by versions before 0.8.16 (`<data>/clones/<host>/`) are no longer used; delete that folder by hand.
- Reviews started from a terminal's server, automatic reviews and MCP reviews use Claude Code's own sign-in (`claude auth login`), and can't run when you sign in through a setting (`apiKeyHelper`, a provider in `env`).
- Peer mode hands the PR's description, comments and code to the review agents, which can run commands. Review PRs from people you don't trust with care.
