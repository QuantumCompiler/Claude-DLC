# Atelier

Atelier is the design persona of Claude-DLC. It writes a ticket's `## Design` section and gates UI code against Ink. It
is a content plugin on Orchestra: Orchestra runs its routines and job packs, and Atelier meets Foundry and Charter only
through the project's files, routines and gates ([personas-design](../../docs/personas-design.md)). It needs the
Orchestra plugin (0.78.0 or later; a dependency in the manifest).

## Commands

| Command | Does |
| --- | --- |
| `/atelier:design` | Design a ticket (writes its `## Design` section on Orchestra), or review a change's UI code against Ink and the ticket's design. Bare: asks which |
| `/atelier:create` | Add the UI gate to a build routine, or change the design format for this project |
| `/atelier:info` | Prints the routines, the gate and whether Orchestra can run them, then ends |

`/atelier:design` was `/atelier:review`. The old name still works for two releases.

## The design

`atelier:ui-spec` (pack `atelier:design`, an inventory, draft, review and fix on Orchestra's stages) writes one `## Design`
section in `<queue>/tickets/<n>.md`, or a file under `docs/design/`. The section has four labels: Screens, Ink parts,
States and Checked at (desktop, iPhone Duo both ways, iPhone, in light and dark). `atelier.py design-check` checks it
after each round, and that nothing else in the ticket changed. `atelier:design-then-build` is a flow: design, your
yes, then the project's own `ticket` routine.

## The UI gate

`atelier ui-review` is a job pack of script steps, no model: it reads the lines a change adds to UI files (`.css`,
`.scss`, `.tsx`, `.jsx`, `.html`, `.vue`, `.svelte`; not `vendor/`, `dist/`, tests, or Ink's token files) and judges them
against Ink and the ticket's `## Design` section. It takes no screenshots.

| Level | Finding | Effect |
| --- | --- | --- |
| Critical | A remote font, style or script | Stops the build |
| Medium | A raw colour or font; a `## Design` section that is empty or lacks a label | Stops the build |
| Low | A raw font size or space; `!important`; no `## Design` to check against | Warns, listed in the report |

Name it in a build routine, after Foundry's gate:

```toml
review_gate = "foundry sovereign\natelier ui-review"
```

Critical and medium findings go back to a fix round, and then every gate runs again. A gate that cannot run, or returns no
findings, is never a pass. It runs in one-turn builds. Alone: `/atelier:design`, or
`python3 scripts/atelier.py ui-review --repo . --base HEAD --ticket docs/queue/tickets/12.md`.

## The dollar cap

A design run (`atelier:ui-spec`) stops at **$2**, or at your own limit when that is lower (`playbook.max_usd`, else the
budget gate's `cap_usd`): no stage starts once that much is spent, though a stage already running finishes. To raise it
for one run, give `/atelier:design` the flag, for example `/atelier:design ticket 12 --max-usd 5` (`0` removes
the cap). The design step inside `design-then-build` takes no flag and keeps the $2. The UI gate runs scripts only and
costs nothing.

## Turning it on

Install `atelier` from this folder's marketplace (`atelier-local`; Orchestra's, `orchestra-local`, is allowed across
marketplaces), then add `atelier` to Orchestra's `personas.enabled` setting so its routines are found. The gate needs
only the plugin to be installed or beside Orchestra.

## Tests

```bash
python3 -m unittest discover -s Plugins/atelier/tests
```
