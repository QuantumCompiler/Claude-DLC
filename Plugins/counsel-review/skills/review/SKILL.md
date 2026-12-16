---
name: review
description: Review code changes like a careful colleague before they are merged - your own branch before opening a PR, or someone else's PR/MR - with line-anchored findings rated Critical, Medium or Low. Use when the user asks to review their branch, their changes, a PR or an MR, or runs /counsel-review.
argument-hint: <self|peer> [PR/MR number or URL] [--repo folder | --clone [--keep-clone]] [--routine name | --skills a,b] [--base ref] [--from review --carry] [--others read|judge]
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" start *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" phase *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" check *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" render *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" judged *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" cleanup *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" git *), Read, Write, Agent
---

Run a counsel-review review. Arguments: `$ARGUMENTS`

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
- **diff only**: `--diff-only` (peer mode, with a PR/MR link): nothing is downloaded but the PR/MR's diff. `change.diff_only` is then true, `change.review_root` is null and `change.diff_file` is the diff (with context lines); give the hunter and every reviewer `diff_file` in place of `review_root` and `base_sha`, and tell them this review has only the diff.

When invoked in plain words ("review my branch", "review MR 97 and post it"), work out these inputs from the request. Leave out what the user didn't say: the helper fills in the local defaults.

Below, `counsel` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py"`. Every command prints JSON; when one prints `{"error": ...}`, tell the user the error in one sentence and stop. If a run was started, first run `counsel phase --run <id> --phase failed`, and in peer mode also `counsel cleanup --run <id>`, so no temporary worktree is left behind.

## Steps

1. **Start.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" start` with `--mode`, `--target`, `--routine`, `--base`, `--repo` (quoted), one `--context` (quoted) per attached path, `--skills`, `--from`, `--carry`, `--others`, `--clone`, `--keep-clone` and `--diff-only` as given. Keep `run_id`, `run_dir`, `inputs`, `routine`, `pool`, `change`, `others`, `models` and `git` from its output. If `others.error` is set, say in one line that other people's comments could not be read (and why), and go on without them. `inputs.context` also holds the routine's own attachments (marked `"from": "routine"`); if `inputs.context_missing` lists any, say in one line that those attachments of the routine no longer exist, and go on. If `empty` is true, tell the user there is nothing to review between the branch and its base, and stop.

2. **Hunt.** If `routine.hunter` is true: run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" phase --run <run_id> --phase hunting`, then use the Agent tool with `subagent_type: "counsel-review:counsel-hunter"` (and `model` set to `models.hunter` unless it is `inherit`). Give it the `git` command from step 1, `inputs.context` (the attached folders and files, if any), `run_dir`, `change.review_root`, the base commit from `<run_dir>/change.json` (`base_sha`), and the pool as a list of name, `applies` and path. It writes `<run_dir>/plan.json`.
   If `routine.hunter` is false, write `<run_dir>/plan.json` yourself: every pool skill in `run`, in the pool's order, with all changed files, `skipped` empty.
   The pool is in the routine's order; pass it to the hunter in that order.

3. **Review.** Read `<run_dir>/plan.json`. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" phase --run <run_id> --phase reviewing --total <number of skills in run> --done 0`. Then start **one `counsel-review:counsel-reviewer` agent per planned skill, all in a single message so they run in parallel**, in the pool's order (the routine's order) (`model` set to `models.reviewer` unless it is `inherit`). Give each:
   - the `git` command from step 1,
   - the skill's name and its file path from the pool,
   - `run_dir`, `review_root`, `base_sha`, and the skill's files from the plan,
   - the voice: in self mode, *direct and plain, as a colleague pointing out a problem in your own code*; in peer mode, *written to the author, constructive, the way a good colleague comments on a PR*,
   - the routine's `notes`, if any,
   - `inputs.context`, if any: the folders and files the user attached, with their paths,
   - when `inputs.carry` is true, `<run_dir>/previous.json`: the earlier review of this change, with the user's call on each finding (`your_verdict`: valid or not valid, `your_note`) and what was posted and replied. Tell the reviewer: check whether earlier findings still hold; don't report again what the user marked not valid unless the code changed in a way that makes it valid; a finding that still holds may be reported again, saying it was found before,
   - when `others.comments` is more than 0, `<run_dir>/others.json`: what other people said on the PR/MR. Tell the reviewer: don't repeat what a comment already says; build on it only with something new,
   - in peer mode, the PR/MR title, description and the path `<run_dir>/change.json` (its `pr.comments` hold the existing comments).
   When `inputs.others` is `judge` and `others.comments` is more than 0, start a `counsel-review:counsel-judge` agent in that same message (`model` set to `models.reviewer` unless it is `inherit`), with the `git` command from step 1, `run_dir`, `review_root` (or `diff_file`), `base_sha` and `inputs.context`. When it is done, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" judged --run <run_id>`.
   Each reviewer writes `<run_dir>/findings/<skill>.json`. As agents report back, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" phase --run <run_id> --phase reviewing --done <count so far>`.

4. **Check.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" phase --run <run_id> --phase checking`, then `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" check --run <run_id>`. It validates every finding against the real files, drops duplicates and anything below the routine's minimum level, and prints the counts.

5. **Report.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" render --run <run_id>` and show its `markdown` to the user exactly as printed, with nothing added before it. Nothing is posted or written at this point: every review lands in counsel-review's app, where the user decides what happens next.

6. **Finish.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" phase --run <run_id> --phase done`. In peer mode, also run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" cleanup --run <run_id>` to remove the temporary worktree, and the review's clone unless it is kept. Then end with one line: the review is open in `/counsel-review`, where they choose the findings and their comments, write a summary, pick a decision, and generate the report (or save it for later); from a generated report they export Markdown or post it to the PR/MR. If the user asked in this request to post the review, also offer, in the same line, to post every finding as drafted; only on their yes, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" comments --run <run_id>`, show the draft (the summary comment, then each inline comment with its `path:start_line-line`), ask again, and **only if they say yes** run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" post --run <run_id> --yes` and give the link.

## Rules

- Never change the repository's files, and never switch the user's branch.
- Never post to a PR/MR without the user's yes to the draft in this conversation.
- If `check` rejected findings, mention the number in one line after the report; don't list them unless asked.
- If other people's comments were judged, say in one line after the report how many were valid, partly valid and not valid (from `judged`); the review's page shows each one.
