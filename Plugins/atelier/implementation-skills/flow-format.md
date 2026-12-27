---
name: flow-format
applies: Writing a flows document
---
# The format of a flows document

## Rules
- The document is `docs/design/flows/<name>.md`, the listed one. Change nothing outside `docs/design/flows/`: not the ticket, not the spec, not the code.
- Find the spec the ticket names, and the existing screens' code, with Grep, and list what you read under Sources.
- The title is `# Flows: <name>`, then the sections `## Sources`, `## Who`, `## Journeys`, `## Screen map` and `## States`.
- **Sources:** bullets, each the path of a file in the project and nothing else (backticks allowed). Not the document itself.
- **Who:** the single line `No user data.`, or bullets `- "<words>" (source: <path>)` whose words are in that file. Nothing else: invent no user, quote or number.
- **Journeys:** `### <name>` for each, with numbered steps. The one who acts is "the person".
- **Screen map:** bullets `- <Screen>` or `- <Screen> -> <Screen>, <Screen>`; every target is a screen of the map.
- **States:** `### <Screen>` for every screen of the map and no other, each with `- Empty:`, `- Loading:`, `- Error:` and `- Filled:`, all with text.
- A ticket whose `## Design` says `Screens: none` has the one line `No screens: <why>` under Screen map, and needs no journey or state.
- Say only what the ticket, the spec and the code give. What they do not say is an open question, under `## Open questions`.

## Review
- Each acceptance criterion of the ticket or spec is answered by a journey and a screen.
- Every screen can be reached and left; each journey ends.
- Each state says what happened and what to do.
- Who holds no user, quote or number that a source does not give.
- Sources lists the files the document rests on.
