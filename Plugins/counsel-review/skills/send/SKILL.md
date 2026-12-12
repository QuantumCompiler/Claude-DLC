---
name: send
description: Hands the findings the user added to a review in counsel-review's web app to the PR/MR author (as comments) or to a Markdown file. Run by the app's Post and Export Markdown buttons; to post yourself, open the review in /counsel-review.
disable-model-invocation: true
---

Arguments (a review id, then `markdown` when the user asked for the Markdown file): `$ARGUMENTS`

The user picked findings of one review in counsel-review's web app (each with their verdict and how its comment is made) and pressed Post, or Export Markdown while Claude still owed some comments. Your job: write the comments you owe, then show them exactly what would be posted and post only if they say yes, or write the Markdown file. Below, `counsel` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py"`; every command prints JSON, and on `{"error": ...}` tell the user the error in one sentence and stop.

1. If the arguments are not a review id (like `20261212-144747-5e1d`), optionally followed by `markdown`, say in one line to press Post or Export Markdown on a review in `/counsel-review`, and stop.
2. Run `counsel picked --run <id>`. If `added` is 0, `decision` is `comment` and `has_comment` is false, say there is nothing to send yet (no finding added, no review comment, no approval) and stop.
3. **Write the comments Claude owes.** `to_write` lists the added findings whose comment you write now (the user chose Generated, or turned "You decide" off for them). For each, write the comment's words only: the title line, code and fix are added around them. Write for the author of the change, not the person reviewing: what is wrong, why it matters here, and what to do, using `summary`, `evidence`, `reviewer_context` and the code in `spots`. Never mention counsel-review, the reviewers, or "the evidence".
   - `context`: what the user wants the comment to include or stress. Follow it.
   - `length`: `concise` is one or two sentences; `standard` two to four; `verbose` a short paragraph, with a short list if it helps.
   - `human` (0-100): how human it should sound. Near 0: terse, impersonal, structured, like a linter. Around 50: plain and neutral. Near 100: the way a thoughtful colleague would say it, with contractions, no stock phrases, and nothing that reads as generated.
   - Write only the comment's text: no title, no fix and no signature. counsel adds the title, the fix when it goes, and the user's signature (from Settings, or the finding's own) under your text.
   - `decides` true (the user left it to you): `length` and `human` are null, so write what fits, in the voice of a good human reviewer. Also choose `spot` (the `index` of the spot a reader should see the comment on; on a PR/MR prefer one with `on_changed_lines` true, since only those can hold an inline comment) and, when `fix` is not null, whether to include it.
   - Save each with `counsel written --run <id> --finding <finding id>`, with the words on stdin through a quoted heredoc (`<<'EOF'`), adding `--spot <index> --fix yes|no` only when `decides` is true.

4. **With `markdown`:** run `counsel render --run <id> --output md --picked` and give the path in one line, with the counts. Nothing is posted. Stop here.
5. **Otherwise, post.** If `post.possible` is false, say in one sentence why (`post.why_not`), offer the Markdown file instead (`counsel render --run <id> --output md --picked`, only on their yes) and stop. Else run `counsel comments --run <id> --picked`. Show the draft: first what the review does, from its `decision` (**comment only**, **approve**, or **request changes**; on GitLab, request changes is a comment that opens with "Changes requested", since GitLab's own state can't be set from here), then the summary comment, then each inline comment with its `path:start_line-line`, as it will appear (the comments you wrote, or the user typed, are part of them). Ask whether to post it to `post.label`, naming the decision in the question (for example "Post these 2 comments to PR #482 and approve it?"). **Only if they say yes**, run `counsel post --run <id> --yes` and give them the link, saying whether it approved or requested changes. If the forge refuses the decision (for example, GitHub does not let you approve or request changes on your own PR), say so plainly: on GitHub the whole review is refused, so nothing was posted, and the user can pick comment only in the app and post again. If they say no, post nothing; their choices stay saved in the app.

Never post without the user's explicit yes in this conversation, and never post findings they did not add.
