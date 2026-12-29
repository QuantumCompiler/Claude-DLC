# Atelier

Atelier is the design persona of Claude-DLC. It writes a ticket's `## Design` section and gates UI code against Ink. It
is a content plugin on Orchestra: Orchestra runs its routines and job packs, and Atelier meets Foundry and Charter only
through the project's files, routines and gates ([personas-design](../../docs/personas-design.md)). It needs the
Orchestra plugin (0.99.0 or later; a dependency in the manifest).

## The page

Atelier has its own page in the hub, with four views of the project picked there: **Designs** (each ticket's design
section, its choice and its mockups), **Flows** (the flow documents, as written), **Ink drift** (the reports, newest
first) and **Reviews** (usability reviews, and design reviews from Orchestra's run records). A review that did not finish
is never shown as a pass, and a review run as a gate inside a build may not be listed. The page only reads: it starts no
job, records nothing and writes nothing in a project. The version and the routines are not on it; `/atelier:info` prints
them.

A design's mockups are shown side by side, with no script allowed; **Enlarge** gives one direction the whole row and a taller frame, and **Shrink** puts it back. To
choose a direction, pick its letter, press **Copy words** and paste the words into a session (the one that is asking,
when a flow is waiting). The session records the choice; refresh the page to see it.

### On its own

`/atelier:info open` starts the page's server and gives you a link that works once, for ten minutes. It hands that
browser the key, which the page keeps; from then on `http://127.0.0.1:47831/atelier` works there, after a reload and
after a new server. The port and key are in `app.json` in the plugin data folder (`plugins/data/atelier-atelier-local`
under your Claude folder), readable by you only. When another program or another session's page holds the port, the
server takes a free one and says so. It runs until stopped.

To preview it outside the hub, run this from the repository's root and open the address it prints (until you stop it, any
program on this computer can read what the page shows):

```bash
python3 Plugins/atelier/scripts/page_server.py --preview 47828
```

A preview has its own key, is not kept by the browser, and cannot use the app's port.

## Commands

| Command | Does |
| --- | --- |
| `/atelier:design` | Design a ticket (writes its `## Design` section on Orchestra), draw mockups to choose between, write flows or interface wording, review usability, review a change's UI code against Ink and the ticket's design, report Ink drift and gaps in Ink's gallery, or change Ink. Bare: asks which |
| `/atelier:create` | Add the UI gate to a build routine, or change the design format for this project |
| `/atelier:info` | Prints the routines, the gate and whether Orchestra can run them, then ends. `open`: opens Atelier's page |

`/atelier:design` was `/atelier:review`. The old name still works for two releases.

## The design

`atelier:ui-spec` (pack `atelier:design`, an inventory, draft, review and fix on Orchestra's stages) writes one `## Design`
section in `<queue>/tickets/<n>.md`, or a file under `docs/design/`. The section has four labels: Screens, Ink parts,
States and Checked at (desktop, iPhone Duo both ways, iPhone, in light and dark). `atelier.py design-check` checks it
after each round, and that nothing else in the ticket changed. `atelier:design-then-build` is a flow:
`screen-design` (below), your yes, then the project's own `ticket` routine.

## Mockups

`atelier:mockups` (pack `atelier:mockup`) draws two directions for a ticket's screen, three on request, each a
HTML file in `docs/design/<n>/` with Ink's styles beside it in `vendor/ink/`. Each has links for the empty, loading,
error and filled states and a Light/Dark switch, and no script. `mockup.py check` refuses a raw colour, size or font, a
missing state, a dead link (a link stays in its page), anything loaded from outside and a change outside `docs/design/`.

The files to open are the self-contained copies `mockup.py build` writes to `docs/design/<n>/dist/`: a local page in the
browser pane loads no other file, so the copy carries Ink's styles inside it. They are built output, made again at any
time from the direction files.

`atelier:screen-design` is a flow whose job is a ticket file: the design, the flows, the mockups, then a `choose` step. The session
opens the directions in the browser pane and asks which to take; you may ask for a change first. The choice is written
in the ticket's `## Design` (`**Chosen:**` and why), and the other directions stay in the folder.

## Flows, copy and usability review

`atelier:flows` (pack `atelier:design`) writes `docs/design/flows/<name>.md`: the sources it read, who the person is (only
words quoted from a file, else `No user data.`), the journeys, the screen map and each screen's empty, loading, error and
filled states. `atelier:copy` writes `docs/design/copy/<name>.md`: each string of a screen's code with its line, the
proposed wording and why. It edits no code. `docs.py check` checks each after every round.

`atelier usability-review` is a job pack with one reviewer (opus unless you name another family): it reads a flow
document or a screen's code and reports whether a person can finish the task, as findings with a file and lines, and
writes `docs/design/reviews/<name>.md`. It fixes nothing, and a run that did not finish is not a pass.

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

## Drift and gallery reports

Two report-only jobs of script steps, no model. Each writes one report and changes nothing else; a report or a folder
above it that is a link is refused.

- `atelier ink-drift` scans the UI files (`.css`, `.scss`, `.tsx`, `.ts`, `.jsx`, `.html`) under every folder named
  `app`, and under `Ink/react/src` (not `node_modules/`, `vendor/`, `dist/`, `build/`, tests, fixtures, or Ink's token
  and brand files). It lists each raw colour, font and size by file and line, and in apps each element that may be
  hand-rolled where Ink has a part. Comments are not scanned. The report is `docs/design/drift/<date>.md`.
- `atelier gallery-check` lists each value Ink exports that the gallery never uses and each token it has no swatch for,
  in `docs/design/gallery/<date>.md`.

A file that cannot be read is listed as not scanned. The scan reads text, not the running app, so check a finding before
acting on it. Drift in an app is fixed by that plugin's own build job. Alone: `/atelier:design`, or
`python3 scripts/reports.py ink-drift --repo <dir>`.

## Ink changes

`atelier:ink` (pack `atelier:ink`) is an implementation routine for Ink's design layers: `Ink/tokens/**`,
`Ink/react/**`, `Ink/gallery/**`, `Ink/brands/**`, `Ink/README.md` and `docs/ink-design.md`. Its rules
(`atelier-ink-rules`) keep it out of Ink's plumbing (`mod`, `server`, `templates`, `scripts`, the package files) and
out of every plugin, ask for a token behind every value and a gallery entry for every component and token, and keep a
removed or renamed name as a deprecated alias for two Ink releases; where that cannot be done, the name stays and the
writer lists the places that use it. Ink's version and `Ink/CHANGELOG.md`, and the plugins' copies, are other steps'
work.

The check is `npm ci` and `npm run build` in `Ink/`, then Ink's server tests. The project's Foundry review routine
`ink` reviews the change: it is required, so the run fails when it did not happen (Foundry must be installed, and the
project must have that routine), and its medium findings go back to a fix round with the critical ones. `ui-review`
is not used here. `persona.json` `owns` lists Ink's design layers.

### The whole change

`atelier:ink-change` is the flow for an Ink change, started from `/atelier:design`. Its inputs are `name`, `job` (a file
saying what is asked), `files` (files of the design layers) and `summary`; `proposed=1` keeps a proposal already written.

1. `atelier:ink-propose` writes `docs/design/ink-proposals/<name>.md`.
2. `atelier:ink` builds it.
3. `scripts/ink_change.py` reads the diff against the merge base with `origin/main`. A new token, component or export, a
   changed token value (tokens or brands), a changed prop, an added or removed icon, or a removed or renamed name stops
   for your yes, in one question that names every change and, for a removed token or export, the places that use it. A
   gallery-only change, a redrawn icon or a bug fix asks nothing. When the script cannot tell, the run fails; so it does when the writer stopped, when a package file in
   the layers changed, or when nothing in the layers changed.
4. The project's `ink-version` raises Ink's version and CHANGELOG (a minor step when the change breaks), and its
   `ink-carriers` syncs every plugin that carries Ink.
5. The session opens one pull request with all of it. A flow step opens none: no routine commits or pushes.

The flow requires the owns check, so Atelier's own steps fail on a change outside `owns` and the files you named (the
flow's `start` step refuses a named file outside the design layers and `docs/design/`). The script reads declarations,
not behaviour: a prop whose meaning changes inside a component, with the same declaration, is for the writer's rules and
Foundry's review to catch.

## The dollar cap

A design run (`atelier:ui-spec`) stops at **$2**, or at your own limit when that is lower (`playbook.max_usd`, else the
budget gate's `cap_usd`): no stage starts once that much is spent, though a stage already running finishes. To raise it
for one run, give `/atelier:design` the flag, for example `/atelier:design ticket 12 --max-usd 5` (`0` removes
the cap). Flows, copy and usability review runs stop at $2 too, and a mockup run (`atelier:mockups`) at **$6**,
the same way. Inside a flow no flag is taken: the steps keep these caps, `screen-design` has $10 in all and
`design-then-build` $16. An Ink build (`atelier:ink`) stops at **$8**, Foundry's review included, and the whole
`ink-change` flow has $20. The UI gate and the
two reports run scripts only and cost nothing.

## Turning it on

Install `atelier` from this folder's marketplace (`atelier-local`; Orchestra's, `orchestra-local`, is allowed across
marketplaces), then add `atelier` to Orchestra's `personas.enabled` setting so its routines are found. The gate needs
only the plugin to be installed or beside Orchestra.

## Tests

```bash
python3 -m unittest discover -s Plugins/atelier/tests
```
