# Design: telling projects apart, and seeing a plugin's use across all of them

Status: proposed, 2026-12-15. Builds on [hub-design](hub-design.md) and the
[persona contract](personas-design.md#the-persona-contract). Design only: no plugin code changes with this document.

## Goal

Open any persona plugin's app and see its use in this project, or in every project it has been used in. Two projects
never mix, one project never splits in two, and each plugin can tell which projects another has worked in without
reading that plugin's files.

## How it works today

| | Names a project by | Keeps per project |
| --- | --- | --- |
| Orchestra | The folder's path (the session's folder, or the repository's top folder) | Settings, routines and skills in the repository's `.claude/`; events, runs and costs in one data folder, stamped with the path |
| Counsel Review | The repository's top folder; the remote's `owner/repo` for PRs and policies | Nothing in the repository; runs in one data folder, stamped with the folder reviewed |
| Project Atlas | `atlas.json` in the repository; the Library's row is `owner-name` from the remote | The atlas and its config in the repository |

**A path is not a project.** On this Mac today, Counsel Review's runs name 11 different folders, 9 of them temporary
checkouts inside its own data folder. Orchestra's events name 9 folders, 2 of which no longer exist, and worktrees of
one repository count separately.

## A project's identity

A project is a repository. Its identity is the first of these that exists:

1. an `id` in `.claude/project.json`, written only when the user asks;
2. the `origin` remote, normalised to `host/owner/repo` (the same for HTTPS and SSH addresses);
3. the path of the repository's common git folder, which every worktree of it shares;
4. outside git, the folder's real path.

The **key** is a readable name plus a short hash of the identity, such as `claude-dlc-3f9a2c`. Every record also keeps
the other signals (remote, common folder, paths), so two keys can be recognised as one later.

| Case | Result |
| --- | --- |
| Two clones, or any number of worktrees | One project |
| A fork | Its own project (another remote) |
| A submodule | Its own project, noting its parent repository |
| A repository that gains a remote later | The old key becomes an alias of the new one |
| Two clones with no remote | Two projects until merged, or given an `id` |
| A temporary checkout made for a review | The project of the repository or PR it was made from, recorded when the run starts |

Every plugin must work out the same key, so the rule is one small Python module with test cases, copied into each
plugin and checked for drift the way Ink is. It needs nothing from Orchestra at run time.

## Where per-project data lives

Split by kind.

| Kind | Where | Why |
| --- | --- | --- |
| Shareable: routines, build skills, settings, `atlas.json`, the ticket files, specs | The repository (`.claude/` and the project's own folders) | Travels with the project; reviewed like code |
| History and state: runs, reviews, costs, events, published versions | The plugin's data folder, each record stamped with the project's key | Private, large, and can hold code and review text that must not be committed |

**Nothing moves.** The data folders keep their layout; records gain a `project` field.

| Plugin | Change |
| --- | --- |
| Orchestra | Events and run states carry the key beside the path they already carry |
| Counsel Review / Foundry | A run carries the key, taken from the repository or PR it reviews, not from its temporary checkout |
| Project Atlas / Charter | The Library's row id becomes the key (`owner-name` alone collides across hosts) |

Old records get a key the first time they are read, from their recorded path. A path that no longer exists is matched
to a known project's folder when it sits inside one, and otherwise listed under "unknown", where it can be assigned.

## The registry: how plugins find projects, and each other's

A neutral folder, written by the plugins' scripts:

```
~/.claude/hub/projects/<key>/<plugin>.json
```

**One file per project per plugin, and a plugin writes only its own.** There is nothing to lock and nothing shared to
corrupt.

```json
{
  "schema": 1,
  "plugin": "foundry",
  "project": {"key": "claude-dlc-3f9a2c", "name": "Claude-DLC", "remote": "github.com/owner/Claude-DLC",
              "common_dir": "/path/to/Claude-DLC/.git", "paths": ["/path/to/Claude-DLC"]},
  "first_used": "2026-12-15T18:00:00Z",
  "last_used": "2026-12-15T19:30:00Z",
  "summary": [{"label": "reviews", "value": 12}, {"label": "waiting for you", "value": 1}],
  "route": "reviews"
}
```

**The contract** (part of the persona contract):

- Write your file when you first work in a project, and after each piece of work.
- `summary` is a few counts. Never code, ticket text, findings or secrets.
- Read any plugin's file; read nothing else of theirs. Unknown fields are ignored.
- The files are the user's only (mode 0600) and stay on this machine.

So Charter can show that Foundry has reviews waiting in a project, without knowing how Foundry stores a review.

## What the apps show

- Every app has one picker: **this project**, **all projects**, or any project by name. "This project" is that of the
  session that opened the app.
- **All projects** lists each with its summary, most recently used first; choosing one filters the views.
- **Orchestra:** runs and costs, per project and totalled. **Foundry:** reviews, and later builds, across projects.
  **Charter:** every project's atlas, beside the Library.
- **In the hub**, the picker sits above the navigation and is picked once: each framed app receives the key in its
  address (`#/foundry/reviews?project=<key>`) and filters by it. A project's page in the hub shows every plugin used
  there, from the registry.

## Scaling and maintenance

| Case | What happens |
| --- | --- |
| Removing a project | "Forget" hides it and deletes its registry folder. Deleting its history is a second, separate choice that names what will go. The repository is never touched |
| Moving or renaming the folder | With a remote or an `id`, nothing changes; the new path is added on next use. Without, it appears as new and can be merged |
| Renaming the remote repository | A new key; the old one is kept as an alias, joined by the common folder |
| Many projects | One small folder each; lists read only the registry, and histories load when a project is opened. Unused ones can be hidden |
| One machine only | History and the registry are local. What is committed travels with the repository; across machines only Charter's Library is shared |
| A plugin uninstalled | Its files stay; the hub shows only installed plugins |
| `counsel-review` renamed to `foundry` | Its registry files are renamed by the same first-run step that moves its data |

## Steps

| Step | Where | Does | Waits on |
| --- | --- | --- | --- |
| P1 | shared module, orchestra, counsel-review | The key; new records carry it; the registry is written | The React move (one writer per plugin) |
| P2 | orchestra, counsel-review | The picker and "all projects" in each app; old records get keys | P1 |
| P3 | orchestra | The hub's picker and project page | P2, H1 |
| P4 | charter | Registry writes; the Library's row id | P1, the rename |

**P1 should be early, before step A:** every run recorded without a key has to be guessed at later, and temporary
checkouts cannot be.

## Not verified

- How the desktop app's sessions report the folder of a session started in a worktree, for every plugin's entry points.
- That every existing record has enough to resolve a key.

## Decisions

Open, each with the recommendation first:

1. **Identity:** remote, then common git folder, with an optional committed `id`; or an `id` committed to every project
   (exact, but writes to each repository, and a copied template carries it into another project); or the folder path,
   as today.
2. **Where data lives:** split by kind, records stamped, nothing moved; or data folders reorganised per project (a
   migration, and simpler deletion); or everything in the project's `.claude/` (easily committed or lost).
3. **The registry:** one file per project per plugin; or one shared file with locking; or kept by Orchestra and written
   through its script.
4. **Forgetting a project:** hides it, with deleting history asked separately; or deletes both at once.
5. **When:** P1 as soon as the React move lands, before step A; or together with the hub.
