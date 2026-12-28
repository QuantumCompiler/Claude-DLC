---
name: design
description: Use when the user runs /atelier:design, or asks for a ticket's design, a UI spec, mockups or directions for a screen, flows or a screen map, a usability review, interface wording, a design review of a change or screen, an Ink drift report, a gallery check or an Ink change. Writes a ticket's `## Design` section, mockups, flows or copy on Orchestra, reviews usability and UI code against Ink, or changes Ink.
---

# Atelier: design

Atelier is the design persona. It writes a ticket's `## Design` section, flows and interface wording, draws mockups to choose between, reviews usability, and gates UI code against Ink. It runs on Orchestra: with Orchestra off or not installed, say so and stop.

In these files `atelier.py <command>` stands for `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/atelier.py" <command>`, run from the project's root.

| Capability | When the user says | Steps |
| --- | --- | --- |
| Design a ticket | "design ticket 12", "write the design section", "UI spec" | [references/ticket.md](references/ticket.md) |
| Mockups | "mockups for ticket 12", "show me directions" | [references/mockups.md](references/mockups.md) |
| Flows | "flows for ticket 12", "screen map", "user journey" | [references/flows.md](references/flows.md) |
| Usability review | "usability review", "can a person finish this?" | [references/usability-review.md](references/usability-review.md) |
| Copy | "the wording of this screen", "review the strings" | [references/copy.md](references/copy.md) |
| Review a change | "review the UI", "check this against Ink", "is this on design?" | [references/ui-review.md](references/ui-review.md) |
| Ink drift | "ink drift", "where do the apps drift from Ink?" | [references/reports.md](references/reports.md) |
| Gallery check | "gallery check", "what is missing from the Ink gallery?" | [references/reports.md](references/reports.md) |
| Ink change | "add a token to Ink", "change Ink's button", "new Ink component" | [references/ink-change.md](references/ink-change.md) |

With arguments, match them to a row and do it, asking only for what is missing. **Bare:** ask with the question tool which job, with at most four options: a ticket's design first, then mockups, flows and usability review; say that copy, a UI code review, the Ink drift report, the gallery check and an Ink change can be typed.

This command writes a ticket's `## Design` section and files under `docs/design/`: the ticket's header, description and criteria are Charter's, the code is Foundry's. The one code Atelier builds is Ink's design layers, through the flow `atelier:ink-change` (the version and each plugin's copy are written by the project's own routines).

`/atelier:review` is the old name of this command.
