---
name: spec-format
applies: Writing a spec from an idea (deprecated since Charter 0.5.0, Compass has the current spec format)
---
# The format of a spec

## Rules
- A spec is one file, `docs/specs/<name>.md`, with a short lower-case name joined by hyphens. Write only that file; write no ticket.
- It starts with `# <Title>`, then these four headings, in this order, each with text under it: `## Goal`, `## Scope`, `## Acceptance criteria`, `## Open questions`.
- `## Goal`: what the work is for and who it is for, in a few plain sentences.
- `## Scope`: what is in and what is out, as two short lists headed "In" and "Out".
- `## Acceptance criteria`: a list, one item for each thing that must be true when the work is done. Each is testable: a person can try it and answer yes or no. No "easy", "fast" or "nice" without a measure.
- `## Open questions`: a list; each item is a decision only the user can make, with the choices if they are known. When there are none, the section says "None."
- Say only what the idea and the project's files say. Never invent a requirement: an unknown is an open question.
- Use plain words and short sentences. Name things as the project's own documents name them.

## Review
- The four headings are present, in order, each with text; the acceptance criteria are a list.
- Each acceptance criterion can be tested; none is a wish.
- No requirement appears that neither the idea nor the project's files give; each unknown is an open question.
- Scope says what is out as well as what is in.
- No ticket was written.
