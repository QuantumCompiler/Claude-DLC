---
name: ticket-format
applies: Turning a spec into tickets
---
# The format of tickets

## Rules
- A ticket is one file, `<queue>/tickets/<n>.md`, where `<queue>` is the queue folder that holds `releases.md` and `<n>` is the next free number. Take the numbers after the highest one in `tickets/`, one after another. Never reuse a number, not even one of a closed or cancelled ticket. Write no other file.
- Start each file with the header the existing tickets have (read one of them and copy its layout): `number`, `title` (in double quotes), `type` (`story`, `task` or `bug`), `priority` (`p1`, `p2` or `p3`), `release`, `state`, `flags`, `blocked_by`, `parent`, `created`, `closed`. `number` is the file's number. `state: open`, `flags: []`, `created` is today's date, `closed` is empty. `release` is a title that is in `releases.md`, written exactly.
- `blocked_by: [<numbers>]` gives the order: a ticket that needs another first names it. A ticket blocked by nothing has `[]`.
- The body is: what the change is and why, in plain words; then `## Acceptance criteria`, a list of testable items taken from the spec; then the line ``Source: `<spec path>` ``.
- Each ticket is one change that can land on its own. Together the tickets cover every acceptance criterion of the spec; a criterion that no ticket covers is a defect.
- Say only what the spec says. Never invent a requirement.
- A spec's open question that belongs to a ticket goes in that ticket's `## Open questions` section, as a table with a row marked `[user]` for each decision only the user can make, and the ticket's `flags` is `[needs-decision]`. A ticket without such a row has no `needs-decision` flag.

## Review
- The numbers are the next free ones and none is reused; each file's `number` matches its name.
- The header has every key and the release is in `releases.md`; `blocked_by` names tickets that exist and gives a sound order.
- Each ticket has `## Acceptance criteria` as a list and a `Source:` line naming the spec.
- Every acceptance criterion of the spec is covered by a ticket, and each ticket can land on its own.
- `needs-decision` is set exactly when the ticket has a `[user]` row.
