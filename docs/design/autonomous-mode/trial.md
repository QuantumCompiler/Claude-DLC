# The first trial of Autonomous Mode

Ticket 136. The release was Small fixes 1.0 (tickets 157 to 161), run on 2027-01-01 by a Conductor and three Leads
(Orchestra, Atelier and Foundry).

## How it was set up

The user was asked twice before anything ran: to switch the mode on (confirmed with Touch ID) and to start the release.
The stops ticked were spending over a limit ($50), anything that can't be undone and anything that leaves the user's
control. Merging was not ticked.

## What was done

- All 5 tickets were merged, each after its checks passed: pull requests 447 (157), 450 (158), 448 and 451 (159),
  452 (160) and 449 (161).
- No ticket was left set aside. One was set aside once, after a stop, and taken up again.
- No choices were recorded.
- Cost: $13.13 of the $50 limit, over 4 sessions. This is an estimate of plan usage, not a bill.

## When the user was asked

- Before the release: the two questions above.
- While the five tickets were done: not at all.
- After they were done: once. Updating a private status page is not one of the agreed routine steps, so it asked. The
  user approved it for the run.

## The stops

Orchestra's gates stopped 10 calls. The Leads and the Conductor settled each between themselves, and none was approved.

| Why it stopped | Stops | Did the action need the user? |
| --- | --- | --- |
| Several steps in one command (one of them a merge) | 5 | No. The same steps run on their own were checked as usual and passed. |
| A session's own temporary files (overwriting, a forced worktree removal, discarding rebuilt files) | 3 | No. Two were right by their rule: unsaved files were there. |
| A merged branch deleted before the new main was fetched | 1 | No. It passed after the fetch. |
| A note that quoted a merge command | 1 | No. Nothing would have been merged. |

Other refusals, not from Orchestra's gates: the app and Claude Code refused a few calls of their own, and updates of the
atlas page were refused twice until the files being replaced had been read again, which protects newer edits.

## Seen live without asking

Merges after passing checks, pull requests, branch deletes run on their own, and updates of the atlas page.

## What was missed or unclear

- The routine steps were only partly seen. Worktrees were removed without force; the forced removal of a job's worktree,
  the scratch cleanup and the cache cleanup were not seen live.
- A merge asking because its checks were not green was not seen: every merge had passed.
- No choice was made, so the list of choices was not tried.

## The user's answers

- "Did it ask you only when it had to?" "Yes, that's how I want it"
- "Which changes should I make?" "Teach the agents (Recommended)": agents are told to run these steps one at a time and
  download first, and each stop says how to fix it. No stop gets looser (ticket 168).
- "Keep Autonomous Mode on?" "Keep it on (Recommended)"
