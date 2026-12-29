---
name: info
description: Use when the user runs /atelier:info, or asks what Atelier is, whether the UI gate is on, or which design routines exist, or asks to open Atelier's app. Prints Atelier's routines, the gate and whether Orchestra can run them, or opens the app, then ends.
---

# Atelier: info

Prints and ends. It asks nothing.

## open

On the argument `open`, or when asked to open the app, do only this. In the background, run:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/page_server.py" --data "${CLAUDE_PLUGIN_DATA}" --cwd "<project folder>" --owner "<session id>"
```

Leave out `--owner` when the session id is not known. From the JSON line it prints, give the person `url` once (a
one-time link, good for ten minutes) and name `home` as the address that works in that browser from then on. When
`fixed` is false, say the usual port is taken, so this address is only for now. It runs until stopped.

## Otherwise

Also say that `/atelier:info open` opens the app.

1. **Version and routines:** the `version` in `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`, then `atelier:ui-spec` (writes a ticket's `## Design` section), `atelier:mockups` (draws directions for a ticket's screen), `atelier:flows` (writes journeys, a screen map and each screen's states), `atelier:copy` (proposes a screen's wording, editing no code), `atelier:screen-design` (the design, the flows, the directions, then a `choose` step where you take one), `atelier:design-then-build` (screen-design, a yes, then the project's `ticket` routine), `atelier:ink` (builds a change to Ink's design layers, reviewed by the project's Foundry routine `ink`), `atelier:ink-propose` (writes its proposal), `atelier:ink-change` (proposal, build, your approval when needed, Ink's version and every carrier; needs the project's `ink-version` and `ink-carriers`). And the jobs `atelier usability-review`, `atelier ink-drift` and `atelier gallery-check` (the last two report only), run from `/atelier:design`.
2. **The gate:** `atelier ui-review`, named in a build routine's `review_gate` after Foundry's. Critical and medium findings stop the build, low ones warn. List the project's routines that name it: `grep -l "atelier ui-review" .claude/orchestra/routines/*.toml`.
3. **Ready:** say whether Orchestra is installed and on, and whether Atelier is in `personas.enabled` (`/orchestra:info status`). If not, say what is missing.
