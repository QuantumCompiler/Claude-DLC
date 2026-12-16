# Shared/projects

`project_key.py` works out which project a folder belongs to and writes the shared registry
(`~/.claude/hub/projects/<key>/<plugin>.json`). It is standard library only, imports nothing from any plugin, and
runs no subprocess: it reads git's own files, so a hook can call it on every event. The design is
[docs/projects-design.md](../../docs/projects-design.md).

## The identity rule

A project's identity is the first of these that exists:

1. `id` in `<top folder>/.claude/project.json` (never created by the module);
2. the `origin` remote, normalised to `host/owner/repo` (https, http, ssh and `git@host:owner/repo` forms agree;
   user names, passwords, tokens and ports are dropped);
3. the real path of the repository's common git folder, which every worktree shares;
4. outside git, the folder's real path.

The key is `<name>-<first 6 hex of sha256(identity)>`. `identify(folder)` also returns the lower signals as `aliases`
(keys the project would have had without the higher ones), so a repository that gains a remote can be joined later.

## Adopting it in a plugin

1. Run `python3 Shared/projects/sync.py <plugin's python folder>`. It writes `project_key.py` there, with a
   "do not edit" header.
2. Add `python3 Shared/projects/sync.py --check <folder>` to the plugin's check, so a copy that was edited or fell
   behind fails.
3. `from . import project_key`; stamp new records with `identify(folder)["key"]`; call
   `register(hub_root(data_dir), "<plugin>", project, summary=[...], route="...")` after work. A summary is counts
   only. Wrap both so an error never fails the plugin.

Tests: `python3 -m unittest discover -s Shared/projects`.

For a repository known only by its remote URL (a PR or MR link), `from_remote(url)` gives the same key. Use it, never the
underscored names.
