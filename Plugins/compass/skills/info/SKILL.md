---
name: info
description: Use when the user runs /compass:info, asks what Compass is, which routines it has, what it wrote or whether it is on, or asks to open the Compass app (/compass:info open). Prints Compass's routines, the specs it wrote and whether Orchestra can run it, or opens the app, then ends.
argument-hint: "[open]"
---

# Compass: info

Prints and ends. It asks nothing. Run from the project's root. With `open`, or when the user asks to open the app, do
only **Open the app** below; with no argument, the four steps.

1. **Version and commands:** the `version` in `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`; `/compass:run`, `/compass:create` and `/compass:info`.
2. **Routines:** `compass:idea-to-spec` (writes `docs/specs/<name>.md` from an idea), `compass:spec-review` (reviews a spec) and `compass:spec-fix` (the fix round), `compass:research` (research in the live session; needs web access and a model), `compass:feedback-digest` (digests the files in the feedback folder) `compass:strategy` (weighs ideas against the goals; a proposal until the user accepts it), `compass:release-notes` (drafts release notes and an announcement; nothing is sent) `compass:results` (reports the success measures of a release from the data files you give) and `compass:idea-to-results` (the flow from an idea to release notes, stopping for your yes; budget $20).
3. **What Compass wrote:** `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/compass.py" paths` prints the docs paths; list the `.md` files in its `specs`, `launch` and `results` folders, and the `strategy` and `priorities` files with their status lines. With none, say so.
4. **Ready:** say whether Orchestra is installed and on, and whether `compass` is in `personas.enabled` (`/orchestra:info status`). If not, say what is missing.

## Open the app

1. Run in the background: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/page_server.py" --data "${CLAUDE_PLUGIN_DATA}" --owner "${CLAUDE_SESSION_ID}" --cwd "<the project's root>"`
2. Read its one JSON line. Open `url` **once**: in the browser pane if the session has one, else give it to the user.
   When they want the app in their own browser, give them the link instead: the key is kept in whichever browser opens
   the link first.
3. Tell the user the short address, `home`, which works from then on in that browser. Do not repeat the link, and never
   print what is in `app.json`. If `fixed` is false, say that the usual port was taken, so this address is not the
   lasting one. Orchestra's hub shows the same page.
