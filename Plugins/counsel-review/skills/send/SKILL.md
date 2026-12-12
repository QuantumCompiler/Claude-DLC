---
name: send
description: Hands the findings the user added to a review in counsel-review's web app to the PR/MR author (as comments) or to a Markdown report. Run by the app's Send button; to send yourself, open the review in /counsel-review.
disable-model-invocation: true
---

Arguments (a review id): `$ARGUMENTS`

The user picked findings of one review in counsel-review's web app (each with their verdict and, often, a note for the author) and pressed Send. Your job is to show them exactly what would be sent and send it only if they say yes. Below, `counsel` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py"`; every command prints JSON, and on `{"error": ...}` tell the user the error in one sentence and stop.

1. If the arguments are not one review id (like `20261212-144747-5e1d`), say in one line to press Send on a review in `/counsel-review`, and stop.
2. Run `counsel picked --run <id>`. If `added` is 0, `decision` is `comment` and `has_comment` is false, say there is nothing to send yet (no finding added, no review comment, no approval) and stop.
3. **`sends_to` is `pr`** (a review of someone's PR/MR): run `counsel comments --run <id> --picked`. Show the draft: first what the review does, from its `decision` (**comment only**, **approve**, or **request changes**; on GitLab, request changes is a comment that opens with "Changes requested", since GitLab's own state can't be set from here), then the summary comment, then each inline comment with its `path:start_line-line`, as it will appear (the user's notes are part of the comments). Ask whether to post it to PR/MR `<pr.number>`, naming the decision in the question (for example "Post these 2 comments to PR #482 and approve it?"). **Only if they say yes**, run `counsel post --run <id> --yes` and give them the link, saying whether it approved or requested changes. If the forge refuses the decision (for example, GitHub does not let you approve or request changes on your own PR), say so plainly: on GitHub the whole review is refused, so nothing was posted, and the user can pick comment only in the app and send again. If they say no, post nothing and offer the Markdown report instead (`counsel render --run <id> --output md --picked`).
4. **`sends_to` is `md`** (a review of their own branch): run `counsel render --run <id> --output session --picked` and show its `markdown` as printed. Ask whether to save it as a file to hand on. On yes, run `counsel render --run <id> --output md --picked` and give the path.

Never post without the user's explicit yes in this conversation, and never post findings they did not add.
