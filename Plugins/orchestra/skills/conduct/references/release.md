# One pull request per release

For the Lead (or the session) of a release, when the brief says one per release (`conduct.pr_per`). "Pull request" means merge request on GitLab. A release skill of the project wins where it says something else, and so does its `CLAUDE.md` (branch names included). This changes no gate and no permission.

`<cmd>` below is `python3 "<root>/scripts/orchestra.py" --data "<data>" --project "<project folder>" release`. Run `<cmd> settings` first: it gives the host, base branch, trailers, footer, atlas and artefact settings. On neither GitHub nor GitLab, or without `gh` or `glab`, say so and stop.

1. **Branch** named for the version, `v<x.y.z>`, from the base branch. Each ticket is one commit on it. Drafters' branches are landed there by you and are never pull requests. Planning and doc changes made mid-release go on `planning/<slug>` with their own request. A job of no release version has its own branch and request.
2. **Open a draft** at the start, the scope under "Not built yet". Title: `<cmd> title --version <x.y.z> --words "<words>"`. Body: `<cmd> body --item "<ticket>"` (one `--item` for each), then fill it in and keep it current. Commit subjects are `v<x.y.z> : Title Case Words`; add the trailers from the settings.
3. **Review each ticket before its commit**: Critical fixed; Medium fixed or filed as a ticket, never dropped; Low listed. Before ready: one Opus review of the whole version and a Foundry review, both posted as a comment on the user's own request.
4. **Checks**: none while a draft; marking it ready starts them. On a conflict, merge the base in before the last checks. Never force-push. Run `<cmd> check --version <x.y.z> --from <base>` before ready.
5. **Merge** with a merge commit, never squash or rebase; delete the branch here and on the host. Unless the brief says merging without asking is on for this project, ask the user "Merge it" / "Not yet", with the link, title and finding counts. An unprotected base branch is worth saying; never change repository settings.
6. **After**: `<cmd> tag --version <x.y.z> --commit <merge commit> --words "<words>"` makes the annotated tag here and prints what pushes it and makes the host's release (attach the artefact when one is set). Then rebuild and publish the atlas; commit it straight to the base branch only when that setting is on.
