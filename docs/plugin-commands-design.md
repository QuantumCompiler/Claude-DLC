# Plugin commands: three in the menu, everything else behind them

One convention for every Claude-DLC plugin. Design only; each plugin's own session applies it. The user's decisions are recorded [at the end](#decisions).

**The rule:** a plugin shows exactly three slash commands. Everything else it can do stays reachable by the model, and
by the person through those three.

| Command | Does | Run with no arguments |
| --- | --- | --- |
| `/<plugin>:create` | Makes or changes anything the plugin holds: routines, skills, rules, settings, the app's look | Asks with the question tool what to make or change |
| `/<plugin>:info` | The app's address on this computer and on the phone, and on request its status and figures | Prints the addresses at once, then ends. It has nothing to ask |
| `/<plugin>:<verb>` | The plugin's main job: `/orchestra:conduct`, `/counsel-review:run` | Asks with the question tool which job and for what it needs |

## What controls the menu (tested)

Tested with a scratch plugin on the desktop app's CLI, 2.1.345: headless runs, the SDK's command list (what a host
such as the desktop app gets) and the terminal's typeahead.

| Mechanism | Terminal menu | SDK command list | Person types it | Model's Skill tool |
| --- | --- | --- | --- | --- |
| Skill, no flags | listed | listed | runs | runs |
| `disable-model-invocation: true` | listed | listed | runs | **refused** |
| `user-invocable: false` | **not listed** | **not listed** | "can only be invoked by Claude" | runs |
| Mod hides it (`command.describe` → `isHidden`, or `register({ isHidden })`) | not listed | **still listed** | runs | runs |

So `user-invocable: false` is the only way to take a command out of the desktop app's menu. Three more results shape
the design:

1. A mod's `command.run` hook still hears a **typed** `user-invocable: false` name, and can answer it itself (without
   `next`). Calling `next` gives the "only by Claude" text.
2. A mod's own `$.command.run` of such a skill **does not run it**: it gets the same refusal. Both mods start skills
   this way today.
3. A mod's `prompt.submit` hook sees a typed name that no longer exists at all and can rewrite it (headless).

Not tested: the desktop app's composer itself. It is expected to follow the SDK list, and whether it sends a typed name
that is not in its list is unknown. Each plugin session checks both in the app before release.

## What ships today

"Menu" is whether a person sees it; "model" is whether the model can start it.

### Orchestra

| Skill | Does | Menu | Model | Started by |
| --- | --- | --- | --- | --- |
| `build` | Staged build of one change | yes | yes | user, conduct briefs, other skills |
| `conduct` | Makes the session a conductor | yes | yes, only when asked for | user, project instructions |
| `digest` | When to ask the cheap reader about a large file | no | yes, on its own | model |
| `routines` | List, show, check routines and build skills | yes | yes | user, model |
| `open` | Opens the app | yes | no | user, the mod (`--open <url>`, the button) |
| `settings` | Opens the settings page | yes | no | user, the mod |
| `info` | Local and phone addresses | yes | no | user |
| `port` | Staged job over source → target | yes | no | user |
| `record`, `compare`, `tune` | Measured runs; threshold changes | yes | no | user |
| `cost`, `status`, `why` | Figures, state, latest decisions | yes | no | user |

Mod `command.run` hooks: `orchestra:open`, `orchestra:settings`, `orchestra:info`. Fourteen skills, thirteen in the menu.

### Counsel Review

| Skill or command | Does | Menu | Model | Started by |
| --- | --- | --- | --- | --- |
| `review` | Reviews a branch or PR/MR | yes | yes, when asked | user, the mod (`/cr self`, the app's Start) |
| `create` | New review skill or routine | yes | yes | user, the mod (opens the app's chat) |
| `routines` | List or show routines and skills | yes | yes | user, the mod |
| `info` | Local and phone addresses | yes | no | user |
| `open` | Opens the app | yes | no | the mod only |
| `send` | Generates a report or posts it to the PR/MR | yes | no | the app's buttons, through the mod |
| `settings`, `store` | Open those app pages | yes | no | user, the mod |
| `/counsel-review` (`/cr`), registered by the mod | Home page; `self`, `peer`, `routines`, `create`, `store`, `settings`, ... | yes | no | user |

Mod `command.run` hooks: `counsel-review`, and `counsel-review:` `routines`, `info`, `settings`, `store`, `create`.
Eight skills and one mod command, all nine in the menu.

The agents of both plugins and counsel-review's MCP tools are not slash commands and do not change.

## The design

### Visible skills are thin routers

Each of the three is a short `SKILL.md`: a **capability table** (what it can do, the words that pick it, and where the
steps are) and the rule for no arguments. The steps live in `references/<capability>.md` of that skill, or in a hidden
skill when the model must be able to pick it up on its own.

With arguments, the skill matches them to a row and does it, asking only for what is missing. With none, it asks with
the question tool, at most four options, the likely ones first ("Other" covers the rest), and a second question only
when the choice needs a target. It reads what it can first (current branch, open PR, existing routines) so the options
are concrete. A session that must not ask the user (a nested conduct session) sends the same question to its
conductor, as its brief says.

### Orchestra

| Command | Capabilities |
| --- | --- |
| `/orchestra:conduct` | One session per unit (the conductor, today's `conduct`); build one change here (hands to `orchestra:build`); run a port job; record, compare a measured run |
| `/orchestra:create` | Build routine, conduct routine, build skill, rules file; change a setting or open the settings page; tune thresholds (`--apply`, `--undo`); change the app's look; list, show, check what exists |
| `/orchestra:info` | Addresses. `info cost`, `info status`, `info why`, `info routines`; `info open` opens the app |

`conduct` with no arguments asks: **build one change here**, **run this as one session per unit**, or **port or measure
a job**. Its conductor procedure moves to `skills/conduct/references/conductor.md`, and stays guarded: the model
starts a conductor only when the user or the project asks for one.

Hidden (`user-invocable: false`, model can invoke): `build`, `digest`, `routines`, `port`. `build` stays a skill
because conduct briefs, project instructions and other skills name `orchestra:build`; `routines` because the model
looks routines up on its own. Everything else becomes a reference file.

### Counsel Review

| Command | Capabilities |
| --- | --- |
| `/counsel-review:run` | Review my branch; review a PR/MR; set up a review in the app; show the latest; post or generate the report of a finished review (confirmed first) |
| `/counsel-review:create` | Review skill, routine; install, update, remove from the store; change settings (models, GitLab hosts, which skills run); change the app's look; list, show what exists |
| `/counsel-review:info` | Addresses. `info routines`, `info skills`; `info open` opens the app |

`run` with no arguments asks: **my branch**, **a PR or MR** (then which), or **open the app to choose**.

Hidden: `review`, `routines`. `review` stays a skill because "review my branch" must trigger it by its own
description. The procedures of `settings`, `store`, `open` and `send` become reference files.

`create` with arguments keeps opening the app's creator chat (the mod). With none, the mod must call `next(e)` so the
model asks first; choosing "a review skill" then opens the chat.

### The model keeps its reach

- A hidden skill keeps its `description`, so the model picks it up as today.
- A capability that is only a reference file is reached through its router, whose `description` names every capability
  and trigger phrase. Router descriptions are written for that and stay under 1024 characters.
- `disable-model-invocation` goes. What posts or writes outward confirms with the question tool instead: posting
  review comments (`run` may post only after that confirmation), `tune --apply`, installing from the store.
- The mods never start a hidden skill with `$.command.run`. They run the visible command
  (`counsel-review:run self …`, `counsel-review:run post <id>`), which routes on.

### Changing the app's look locally

An installed plugin's files are replaced on update, so local changes must live in the data folder. Each page server
adds one thing: if `<data>/ui/custom.css` exists, it is linked as a stylesheet after the built-in styles, and
`create` writes only there, overriding custom properties (Ink's `--ink-*` where the app is built on Ink: Orchestra's
built app in `app/dist/`; counsel-review's `assets/app.html` until it moves). "Reset the look" deletes the file. A
change CSS cannot make (new pages, moved controls) is a change to the plugin: `create` says so and offers to make it
in a clone of the repository, rebuild, and install from that clone.

### Adding a capability later

1. Add `references/<name>.md` under `create`, `info` or the verb skill, and one row in its capability table, with a
   test if it runs a script.
2. Only if the model must start it unprompted by the person's mention of the plugin, make it its own skill with
   `user-invocable: false`.
3. Never a new visible skill.

Each plugin gets a test that reads every `SKILL.md` front matter and fails unless the skills without
`user-invocable: false` are exactly its three, and every row of a capability table points to a file or skill that
exists. A new plugin starts from the same three files.

## Old to new, and what breaks

**Found while building Orchestra's (2026-12-15, CLI 2.1.345):** `$.prompt.submit` refuses a line that starts with
`/`, and a `command.run` or `prompt.submit` hook cannot call `$.command.run` while it holds the turn. A mod forwards
an old name by answering the hook (`{ text }`, or `{ drop }` from `prompt.submit`) and running the new visible
command from `$.clock.after`. Read "submits the new command" below that way.

A renamed or hidden name no longer shows in the menu. To keep typed habits working for **two releases**, each mod keeps
**one table** of old names and answers them: in its `command.run` hook for names that are still hidden skills, and in
`prompt.submit` for names that no longer exist. An answer that needs no model (open a page, print the addresses) is
given by the mod; the rest submits the new command with `$.prompt.submit`. A line says what the new name is.
Without the mod (mods off), a hidden name answers "can only be invoked by Claude" and a removed one is unknown.

| Old | New | Kept working by |
| --- | --- | --- |
| `orchestra:conduct` | the same | |
| `orchestra:build` | `conduct` → build; skill stays hidden | table → `conduct build …` |
| `orchestra:open` | `info open`, or the ◆ button | hook on `orchestra:open` answers itself (opens the pane, else prints the address) |
| `orchestra:settings` | `create settings` | hook answers itself (opens `#/settings`) |
| `orchestra:info` | the same | |
| `orchestra:port` | `conduct port …` | table |
| `orchestra:record`, `compare` | `conduct record …`, `conduct compare …` | table |
| `orchestra:tune` | `create tune …` | table |
| `orchestra:cost`, `status`, `why` | `info cost`, `status`, `why` | table |
| `orchestra:routines` | `info routines`; `create` | table; skill stays hidden |
| `orchestra:digest` | unchanged (already hidden) | |
| `counsel-review:review` | `counsel-review:run self \| peer …` | table; skill stays hidden |
| `counsel-review:create`, `info` | the same | |
| `counsel-review:routines` | `info routines` | table |
| `counsel-review:settings` | `create settings` | hook answers itself |
| `counsel-review:store` | `create store` | hook answers itself |
| `counsel-review:open`, `send` | internal to `run` | the mod is their only caller |
| `/counsel-review`, `/cr` | `run`, `info open` | the registration goes; the mod answers them when typed (see below) |

`/counsel-review` and `/cr` leave the menu, so they are no longer registered and only `prompt.submit` can hear them.
That was tested headless, not in the desktop app's composer: if the composer will not send an unlisted name, they stop
working there, and the Counsel Review session says so to the user.

The table is removed in the third release after the change.

Code that changes with the names:

- **Mods.** `orchestra:open --open <url>` (the button's fallback where there is no pane) and `counsel-review:open`,
  `send`, `review` go through the visible command or print the address. Left as they are, the refusal in result 2
  silently breaks the app's Start, Generate report and Post buttons.
- **`orchestra:build` callers** (`conduct-brief.md`, `conduct.py`, project instructions, scheduled prompts) keep
  working: a model reaches the hidden skill with the Skill tool. A person or a script typing it needs the table.
- **Texts** that tell the user to type an old name (app pages, hook messages, READMEs, skill descriptions) are updated.
- **Versions.** Both plugins raise a minor version and list the table in their changelog or README.

## Decisions

Made by the user, 2026-12-15.

1. **Orchestra's main command is `/orchestra:conduct`.**
2. **`/counsel-review` and `/cr` are removed from the menu.**
3. **Old names work for two releases.**
4. **Posting review comments:** `/counsel-review:run` may post after a confirmation in the question tool.

`/<plugin>:info` prints the addresses straight away instead of asking; the user was told.
