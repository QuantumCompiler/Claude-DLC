---
name: review
user-invocable: false
description: Review code changes like a careful colleague - your branch before a PR, or someone's PR/MR - with findings rated Critical, Medium or Low. Use for review requests or /counsel-review.
argument-hint: <self|peer> [PR/MR number or URL] [--repo folder | --clone [--keep-clone]] [--routine name | --skills a,b] [--base ref] [--from review --carry] [--others read|judge]
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" pack-start *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" pack-wait *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" pack-stop *), Read
---

Run a Foundry review. Arguments: `$ARGUMENTS`

The review runs on Orchestra's engine: it starts the hunter, the reviewers and the judge, checks their findings and cleans up. You start it, wait for it and show the report. Don't start review agents yourself, and don't read the change to review it.

## Inputs

- **mode**: `self` (the current branch against its base, uncommitted changes included) or `peer` (someone else's PR/MR, given by number or URL: `482`, `#482`, `!97`, or the URL).
- **routine**: `--routine <name>`; left out, the local default (normally `default`).
- **base**: `--base <ref>` to compare against something other than the default branch (self mode).
- **repo**: `--repo <folder>` (quoted when it has spaces): the repository to review when it is not this conversation's own. In self mode it is the branch checked out there; in peer mode it is the user's local copy of the PR/MR's repository, so reviewers read the code as it is on their machine.
- **context**: `--context <path>`, repeatable (quoted when it has spaces): folders and files the user attached as extra context, such as a spec, design notes or a related repository. They are background for the reviewers, not part of the change.
- **skills**: `--skills a,b`: the skills to run, picked by hand, in place of the routine's (the routine still sets the hunter, the minimum level and the notes).
- **run again**: `--from <review id>`: the review this one is run again from. With `--carry`, the reviewers also get what that review found, the user's call on each finding, its latest report and what was posted, with the replies.
- **others**: `--others read`: other people's comments on the PR/MR are read as context. `--others judge`: they are also each judged, valid or not, against the code.
- **clone**: `--clone` (peer mode, with a PR/MR link): there is no local copy, so the helper makes a fresh clone of the link's repository for this review, in the plugin's data folder, and reviews from there. `cleanup` deletes it at the end unless `--keep-clone` is given.
- **diff only**: `--diff-only` (peer mode, with a PR/MR link): nothing is downloaded but the PR/MR's diff. The reviewers get the diff (with context lines) and no checkout.

When invoked in plain words ("review my branch", "review MR 97 and post it"), work out these inputs from the request. Leave out what the user didn't say: the helper fills in the local defaults.

Below, `counsel` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py"`. Every command prints JSON; when one prints `{"error": ...}` without a `status`, tell the user the error in one sentence and stop. When the error says Orchestra is off or was not found, pass on what it says to turn on.

## Steps

1. **Start.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" pack-start --session ${CLAUDE_SESSION_ID}` with `--mode`, `--target`, `--routine`, `--base`, `--repo` (quoted), one `--context` (quoted) per attached path, `--skills`, `--from`, `--carry`, `--others`, `--clone`, `--keep-clone` and `--diff-only` as given. Keep `engine_run`.

2. **Wait.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" pack-wait --run <engine_run>` with a Bash timeout of 600000 ms. While `status` is `running`, run it again; When the output is too long and is saved to a file, read that file with Read. Say nothing between calls unless the user asks (then `run_id` names the review, which shows in the app). If the user asks to stop the review, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" pack-stop --run <engine_run>`.

3. **Report.** When `status` is:
   - `pass`: show `markdown` to the user exactly as printed, with nothing added before it. When `unread` is above 0, changed files were not read: keep the report's list of them, and never call the review complete or clean, then or later.
   - `empty`: tell the user there is nothing to review between the branch and its base, and stop.
   - `fail` or `stopped`: tell the user `error` in one sentence and stop.

   Then, one line each, only when they apply: `others_error` (other people's comments could not be read, and why), `context_missing` (those attachments of the routine no longer exist), `context_left_out` (those folders are too wide to be read), `failed_agents` (those reviewers failed, so the review is without them), `rejected` above 0 (the number of findings the check rejected; don't list them unless asked), and `others.judged` (how many of the comments in `others.comments` were judged valid, partly valid and not valid; the review's page shows each one).

4. **Finish.** End with one line: the review is open in `/foundry:info open`, where they choose the findings and their comments, write a summary, pick a decision, and generate the report (or save it for later); from a generated report they export Markdown or post it to the PR/MR. Nothing was posted or written. If the user asked in this request to post the review, also offer, in the same line, to post every finding as drafted; only on their yes, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" comments --run <run_id>`, show the draft (the summary comment, then each inline comment with its `path:start_line-line`), ask again, and **only if they say yes** run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" post --run <run_id> --yes` and give the link.

## Rules

- Never change the repository's files, and never switch the user's branch.
- Never post to a PR/MR without the user's yes to the draft in this conversation.
