# Changelog

## 1.0.0

- **The Atelier persona.** `/atelier:review` writes a ticket's `## Design` section on Orchestra (routine `atelier:ui-spec`,
  pack `atelier:design`, checked by `atelier.py design-check`) or reviews a change's UI code; `/atelier:create` adds the
  gate to a build routine; `/atelier:info` prints what is ready. The flow `atelier:design-then-build` designs a ticket,
  asks, then runs the project's `ticket` routine.
- **The UI gate, `atelier ui-review`.** A job pack of script steps (no model, no screenshots) that reads the lines a change
  adds to UI files and judges them against Ink and the ticket's `## Design` section. Critical (a remote asset) and medium
  (a raw colour or font, an incomplete design) stop a build; low only warns. Named in a routine's `review_gate` after
  Foundry's. Needs Orchestra 0.74.0.
