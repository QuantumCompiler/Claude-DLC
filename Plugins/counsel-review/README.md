# counsel-review

counsel-review is a Claude Code plugin that reviews code before it is merged: your own branch before you open the PR, or someone else's PR on GitHub or MR on GitLab. A hunter reads the change and picks which review skills apply. One reviewer per skill then investigates beyond the diff, and every finding comes back anchored to its lines and rated Critical, Medium or Low, with a short explanation written the way a colleague would say it.

Status: version 0.1.5.

## Install

This folder is both the plugin and a one-plugin marketplace named `counsel-review-local`. From the root of this repository:

```bash
claude plugin marketplace add ./Plugins/counsel-review
```

```bash
claude plugin install counsel-review@counsel-review-local --scope user
```

It needs Python 3.11 or later, and `gh` for GitHub or `glab` for GitLab when reviewing a PR/MR or posting comments. It loads from this folder: after editing it, run `claude plugin marketplace update counsel-review-local` and start a new session.

## Use

```text
/counsel-review <self|peer> [PR/MR] [--routine name] [--output session|md|pr] [--base ref]
```

`/cr` is the same command. With no arguments it asks for the mode, the routine and the output, one at a time; `/cr setup` puts them all on one pane.

| Example | What it does |
| --- | --- |
| `/cr self` | Reviews your branch against its base, uncommitted changes included, and shows the report here |
| `/cr self --output md` | The same, written to `.counsel-review/reports/<branch>-<time>.md` in the repository (kept out of git) |
| `/cr peer 482` | Reviews GitHub PR #482 in a temporary worktree; your checkout is never touched |
| `/cr peer !97 --routine pre-release --output pr` | Reviews GitLab MR !97 with a custom routine, then shows the draft comments and posts them only if you say yes |
| `/counsel-review:create` (or `/cr create`) | A chat on a local web page (in the browser pane) that makes a new review skill or a new routine; see [Your own routines and skills](#your-own-routines-and-skills) |
| `/counsel-review:settings` (or `/cr settings`) | Opens the settings page (in the browser pane): the defaults, the hunter and reviewer models, GitLab hosts, and an on/off switch for each review skill |
| `/cr setup` | Opens the setup pane: dropdowns for mode, routine and output, fields for the PR/MR and base branch, then **Run review** or **Save as my defaults** |
| `/cr routines` | Lists routines and review skills; `/cr routines new <name>` and `/cr routines new-skill <name>` make your own |
| `/cr pane` | Opens the findings pane |

You can also just ask: "review my branch", "review MR 97 and post it". The skills underneath are `/counsel-review:review` and `/counsel-review:routines`.

### Inputs

| Input | Values | Default |
| --- | --- | --- |
| mode | `self`: your branch against its base. `peer`: a PR/MR by number (`482`, `#482`, `!97`) or URL | `self` |
| routine | `default` (every enabled skill, the hunter chooses), or one of your own | `default` |
| output | `session`: the report in the conversation. `md`: a markdown file. `pr`: inline comments plus a summary on the PR/MR, after you approve the draft | `session` |

Change the defaults with **Save as my defaults** in `/cr setup`, or on the settings page.

### Settings

`/counsel-review:settings` (or `/cr settings`) opens a settings page with every setting. In the desktop app it opens in Claude's browser pane; in a terminal, in your browser.

- **Defaults:** mode, routine and output, for a bare `/counsel-review` and `/cr setup`.
- **Models:** the hunter's and the reviewers' (`inherit` is this session's model; `haiku`, `sonnet`, `opus`, `fable`).
- **GitLab:** self-hosted GitLab servers, comma-separated.
- **Review skills:** an on/off switch for each one. A skill switched off is left out of routines that use `"all"`; a routine that names it still runs it.

Each setting shows whether it is the default, set in the file, or changed and not saved yet. **Reset to default** puts one back, and **Save** writes every change at once. A value that isn't allowed is refused with the reason, and nothing is saved.

The page is served by `scripts/page_server.py` on `127.0.0.1` at a random port, behind a random token; it reads and saves through the same checks as `counsel.py settings`, and the server stops by itself two minutes after the tab is closed. Without the mod, the same command shows the settings as text.

They live in `settings.toml` in the plugin's data folder (`python3 scripts/counsel.py paths` prints it), which you can also edit by hand:

```toml
mode = "self"
routine = "default"
output = "session"
gitlab_hosts = ["gitlab.example.com"]   # self-hosted GitLab
hunter_model = "sonnet"
reviewer_model = "inherit"
skills_off = ["performance"]           # review skills switched off
```

## The status line

While the plugin is installed, its item in the status line under the prompt shows mode · routine · output (what a bare run would do), then the run's progress or its counts:

```text
Self · Default · Session
Peer !97 (GitLab) · pre-release · MR · review 4/6
Self · Default · Session · 🔴1 🟠3 🟡4
```

Claude Code labels the item with the plugin's name and gives it about 40 columns, so it is kept short; the findings pane heads its list with the full form, `Mode - Self, Routine - Default, Output - Session`.

A toast says when a review finishes, and the findings pane lists its findings by level.

## Review skills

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

Each is a markdown file in [review-skills/](review-skills/) with the same four sections: what to investigate, what makes a finding Critical, Medium or Low, what is not a finding, and an example.

## Your own routines and skills

Routines and review skills you make live in the plugin's data folder, outside every repository, so they are never committed. A local skill with a built-in's name replaces the built-in.

A routine is a small TOML file:

```toml
name = "pre-release"
skills = ["security", "breaking-changes"]   # or "all"
hunter = false                              # run every listed skill, don't choose
min-level = "medium"                        # leave out Low findings
notes = "Release branch. Treat any public API change as Critical."
```

### Creating one

`/counsel-review:create` (or `/cr create`) opens **counsel-review: create**, a chat on a small local web page, separate from your main conversation. In the desktop app it opens in Claude's browser pane; in a terminal, in your browser.

1. It asks whether you want a new review skill or a new routine.
2. **A skill:** it asks what the skill should look for and what makes a finding Critical, Medium or Low, then drafts it in the built-in skills' shape.
3. **A routine:** it first asks whether to use **existing skills**, **brand new skills** made for the routine, or **a mix**. Existing skills come as a checklist, each with what it applies to. It drafts any new ones, then asks whether the hunter chooses the skills or all always run, the minimum level, notes and a name.
4. It checks the draft and shows it as a card with **Save**, **Keep talking** and **Cancel**. Nothing is written until you press Save, and nothing that exists is ever replaced.

The reply box grows as you type (Enter sends, Shift+Enter starts a new line) and can be resized by its corner.

How it works: the mod starts a small server (`scripts/page_server.py`) on `127.0.0.1` at a random port, behind a random token, and runs the conversation itself with this session's model, so there is no API key to set up and your main conversation sees none of it. The model can only list and read review skills, check a draft and propose it. Opening the page takes one short step in the main conversation (the `create` skill opens the address). The server stops by itself two minutes after the chat ends or the session closes. Without the mod, the same command asks the same questions in the main conversation.

## How it works

| Part | Does |
| --- | --- |
| `skills/review` | The pipeline: start, hunt, review in parallel, check, output |
| `agents/counsel-hunter` | Reads the change and writes the plan: which skills, on which files, and why the others were skipped |
| `agents/counsel-reviewer` | One per planned skill: investigates beyond the diff and writes line-anchored findings |
| `scripts/counsel.py` | The helper: collects the change (a worktree for peer mode), keeps run state, checks every finding against the real file, removes duplicates, renders the report, builds and posts comments |
| `hooks/register.tsx` | The mod: the `/counsel-review` command and its pickers, the setup pane, the status line, the findings pane |

Findings whose file or lines don't exist are dropped before you see them, and overlapping findings from two skills are merged.

## Tests

```bash
cd tests && python3 -m unittest discover -s .
```

```bash
claude plugin test .
```

The first runs the helper's tests, the second the mod's. `claude plugin validate .` checks the manifest, the skills, the agents and the mod.

## Known limits

- GitLab support is tested against recorded `glab` output only; it has not yet been run against a live GitLab.
- Posting is one review per run on GitHub, and one discussion per finding on GitLab (a retry after a failure posts only what is left).
- `pr` output from self mode needs the branch pushed and clean: the PR's head must be your local HEAD.
- GitHub Enterprise hosts aren't recognised from the remote yet; name the PR as `#N` to review one.
- Peer mode hands the PR's description, comments and code to the review agents, which can run commands. Review PRs from people you don't trust with care.
