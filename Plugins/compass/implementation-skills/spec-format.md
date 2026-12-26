---
name: spec-format
applies: Writing a spec from an idea
---
# The format of a spec

## Rules
- A spec is one file, `docs/specs/<name>.md`, with a short lower-case name joined by hyphens. Write only that file; write no ticket.
- It starts with `# <Title>`, then these five headings, in this order, each with text under it: `## Goal`, `## Scope`, `## Acceptance criteria`, `## Success measures`, `## Open questions`.
- `## Goal`: what the work is for and who it is for, in a few plain sentences.
- `## Scope`: what is in and what is out, as two short lists headed "In" and "Out".
- `## Acceptance criteria`: a list, one item for each thing that must be true when the work is done. Each is testable: a person can try it and answer yes or no. No "easy", "fast" or "nice" without a measure.
- `## Success measures`: a list, one item for each way the user will know the work succeeded after it ships. Each item says what is measured, the number or state that counts as success, where the data comes from (a count, a log, a survey, a person's report) and the date or time it is read. Take each only from the idea and the project's files; a target, a source or a date nobody has given is an open question, never a guess. A measure whose target is not yet known still names what is measured and says "target: see open questions".
- `## Open questions`: a list; each item is a decision only the user can make, with the choices if they are known. When there are none, the section says "None."
- Say only what the idea and the project's files say. Never invent a requirement: an unknown is an open question.
- Use plain words and short sentences. Name things as the project's own documents name them.

## Review
- The five headings are present, in order, each with text; the acceptance criteria and the success measures are lists.
- Each acceptance criterion can be tested; none is a wish.
- Each success measure says what is measured and where its data comes from; no number, source or date is made up.
- No requirement appears that neither the idea nor the project's files give; each unknown is an open question.
- Scope says what is out as well as what is in.
- No ticket was written.
