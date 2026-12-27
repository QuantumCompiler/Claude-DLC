---
name: create
description: Use when the user runs /atelier:create, or asks to add the UI gate to a build routine, or to change Atelier's design rules, routines or skills for this project.
---

# Atelier: create

Makes or changes what Atelier holds for a project. Ask with the question tool which, when the request does not say.

| Capability | Does |
| --- | --- |
| Add the UI gate to a build | In the project's implementation routine (`.claude/orchestra/routines/<name>.toml`), set `review_gate` to Foundry's line and Atelier's: `"foundry sovereign\natelier ui-review"`. A routine with no Foundry gate may name only `atelier ui-review`. Check it with `/orchestra:info routines`. |
| Change the design format | Copy `implementation-skills/design-format.md` from the plugin into the project's `.claude/orchestra/implementation-skills/` and change the copy; a project's skill wins over the plugin's. |
| A routine of the project's own | Write it under `.claude/orchestra/routines/` with `pack = "atelier:design"`; see Orchestra's routines design. |

The gate blocks on critical and medium findings and only warns on low ones; that is fixed, not a setting. A flow of the project's own may run `atelier:screen-design` (design, flows, mockups, a `choose` step), `atelier:mockups` after `mockup.py start`, or `atelier:flows` and `atelier:copy` after `docs.py start`. Atelier needs the Orchestra plugin (0.99.0 or later) and runs only where the persona is switched on (`personas.enabled`).
