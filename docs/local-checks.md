# Local checks

This repository's checks run on your Mac, with `scripts/ci.py`. GitHub does not run them.

## Order of work

1. Run the checks on the pull request:

   ```
   python3 scripts/ci.py run <pr number>
   ```

2. Before merging, confirm the result still holds:

   ```
   python3 scripts/ci.py verify <pr number>
   ```

3. Merge the pull request. The command never merges, pushes or approves.

4. Bring the main checkout up to date:

   ```
   python3 scripts/ci.py install
   ```

The command ends with 0 for a pass, 1 for anything that is not a pass, and 2 when it refused, was interrupted or could
not run.

**Run a copy whose `scripts/ci.py` is the same as the one on `origin/main`.** Any other copy posts no pass mark, and
`verify` refuses.

## What `run` does

It makes a clean, temporary clone, merges the pull request's newest commit with the current `main`, runs the checks that
apply, and removes the clone. It does not read or change your working files, so only pushed commits are checked. A pull
request that does not merge into `main` fails. The pull request must be against `main`.

| Check | Runs when the pull request changes |
| --- | --- |
| `context budget` | `Plugins/`, `Skills/`, `.claude/orchestra/checks/check_context_budget.py` or `.claude/orchestra/context-budget.json` |
| `counsel-review store` | `Store/counsel-review/` |
| `ink` | `Ink/`, or a plugin's vendored copy of Ink (`vendor/ink/`, `app/vendor/ink/`, `vendor/ink-mod/`, `vendor/ink-server/`) |
| `orchestra typecheck` | `Plugins/orchestra/` |
| `plugin tests (orchestra)`, `(foundry)`, `(charter)`, `(atelier)`, `(compass)` | anything under `Plugins/` (all five run) |
| `local checks` | `scripts/` |

When none applies, the result is a pass and the mark says `0 checks apply`.

Each check has 15 minutes; running over counts as a fail. Steps that use Node wait for a slot from Orchestra's resource
gate, and a check that gets none within 20 minutes does not pass.

## The mark

After a finished run, the command posts one commit status on the checked commit, with your `gh`: `local-ci`, `success`
or `failure`, with only a count such as `6/6 checks passed`. An interrupted or refused run posts none.

## What `verify` does

It passes only if a result saved on this computer says that the pull request's newest commit, merged with the current
`main`, passed. If either has moved, run the checks again. It is for before the merge: on a merged pull request it says
there is no result.

## What `install` does

It only fast-forwards the main checkout's `main` to the one on GitHub. Uncommitted, untracked and submodule changes are
left as they are. It refuses when the main checkout cannot be fast-forwarded or does not have `main` checked out, and
while a bench is running.

The running plugins load straight from the main checkout, so after `install` they are up to date. Older version numbers
in Claude Code's list of installed plugins do not matter.

## What differs from GitHub

- macOS, where GitHub used Linux.
- Python 3.12 when it is installed, as on GitHub; otherwise the Python that runs the command.
- Node 22 when it is installed; otherwise the Node on this Mac, which may be newer.
- Your own machine, where GitHub used a fresh one.

## Pull requests from other repositories

A pull request from another repository (a stranger's) is refused. It gets no automatic check.
