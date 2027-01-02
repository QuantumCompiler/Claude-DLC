---
name: backlog
description: Use when the user asks what is next, what is ready to build, or what to work on in a project whose queue is ticket files (tickets/<n>.md and releases.md, with a Project Atlas config), or asks to write, change, close or reorder a ticket or a release there. Answers from the queue and writes tickets and releases with Charter's queue command.
user-invocable: false
---

# Charter: backlog

For a project whose `.claude/charter/atlas.json` has `"source": {"kind": "files", ...}`. With a github or jira source the tracker owns the queue and `atlas.py queue` says so: use the tracker. `atlas.py <command>` stands for `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py" <command> --config .claude/charter/atlas.json`, run from the project's root. The ticket files and `releases.md` are the only authority on state and order.

## What is next

`atlas.py queue next` lists the tickets ready to build, `#<n> <priority> <release> <title>` each, in build order (priority, then number), or `nothing ready`. Ready means open, not flagged `in-progress`, `in-review`, `needs-decision` or `split-first`, and with no open blocker, and not of a release that is `state: cancelled`. A cancelled ticket is not closed work: when counting, name cancelled tickets apart and leave them out of the total. Answer from that list; if the queue has a problem it stops and says which.

## A new ticket

1. Ask for what is missing: a title and a type (`story`, `task`, `bug`). Release defaults to the first one not shipped; priority to `p2` (`p1`, `p2`, `p3`).
2. Write the body to a scratch file and run `atlas.py queue new --title "<title>" --type <type> [--release <title>] [--priority p1|p2|p3] --body-file <file>`. It writes the next-numbered `tickets/<n>.md`, prints its path, and writes nothing when a value is invalid or the queue would then have a problem.

For the tickets of a whole spec, see [Turn a spec into tickets](../run/references/tickets.md) (writing the spec itself is Compass's job: [Writing a spec](../run/SKILL.md#writing-a-spec)).

## Changing a ticket or a release

Edit the file in place: a ticket's header (`number` matches the file name and is never reused; `state` is `open`, `closed` or `cancelled`; set `closed` to the date when closing; `flags`, `blocked_by`, `parent`), or a `## <title>` section of `releases.md` (`state:`, optional `pr:` and `pr-status:`, optional `later: yes` for a release kept for later, then the story; on the atlas such a release is not the next one and shows as being built only while one of its tickets is in progress). Never renumber, reuse or delete a number. Then `atlas.py check`: it must end with `0 problems`. A comment goes under `## Comments` in the ticket.

## Priorities from a file

To set the priority and release of several tickets from `priorities.md`, use `charter:apply-priorities` ([apply priorities](../apply-priorities/SKILL.md)): it shows each change and asks first.

## Then the upkeep rule

A change to a ticket, a release or the roadmap is not finished until the atlas is published: follow the upkeep rule in the project's `CLAUDE.md`, which is to run `/charter:run` and publish in the same pass.
