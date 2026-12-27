# Claude-DLC

## Branches

Name a branch `<prefix>/<kind>/<short-name>`.

| Prefix | For |
| --- | --- |
| `orchestra` | Orchestra |
| `foundry` | Foundry (`Plugins/foundry`, Implementations and Reviews) |
| `charter` | Charter |
| `compass` | Compass |
| `ink` | Ink |
| `repo` | Docs, scripts, `install.sh` and work across plugins |

Shared work takes its own name where it has one (`ink`), else `repo`. A new plugin (such as Atelier) gets its own
prefix.

The kinds are `feature`, `bug`, `docs` and `chore`.

Examples: `orchestra/feature/job-packs`, `foundry/bug/gate-timeout`, `charter/chore/fixtures`, `ink/feature/tab-bar`,
`repo/docs/branch-names`.

Branches that are already open keep their names.

## Checks

The checks run on this Mac, not on GitHub. Before merging a pull request, run `python3 scripts/ci.py run <number>`, then
`python3 scripts/ci.py verify <number>`, then merge. "No checks reported" is never a pass.

## The Project Atlas

The queue is ticket files in `docs/queue/` (`releases.md` and `tickets/`), and the roadmap and every ticket are
mirrored to the Project Atlas
(<https://claude.ai/artifact/VmTMkGuEjQ82PmCZLC8mn2>). When a ticket or a release changes, run `/charter:run` and publish in the same pass.
The page in `docs/atlas/` is generated, never edited by hand.
