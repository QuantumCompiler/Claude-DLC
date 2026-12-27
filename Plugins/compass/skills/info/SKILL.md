---
name: info
description: Use when the user runs /compass:info, or asks what Compass is, which routines it has, what it wrote, or whether it is on. Prints Compass's routines, the specs it wrote and whether Orchestra can run it, then ends.
---

# Compass: info

Prints and ends. It asks nothing. Run from the project's root.

1. **Version and commands:** the `version` in `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`; `/compass:run`, `/compass:create` and `/compass:info`.
2. **Routines:** `compass:idea-to-spec` (writes `docs/specs/<name>.md` from an idea), `compass:spec-review` (reviews a spec) and `compass:spec-fix` (the fix round), `compass:research` (research in the live session; needs web access and a model), `compass:feedback-digest` (digests the files in the feedback folder) `compass:strategy` (weighs ideas against the goals; a proposal until the user accepts it), `compass:release-notes` (drafts release notes and an announcement; nothing is sent) `compass:results` (reports the success measures of a release from the data files you give) and `compass:idea-to-results` (the flow from an idea to release notes, stopping for your yes; budget $20).
3. **What Compass wrote:** `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/compass.py" paths` prints the docs paths; list the `.md` files in its `specs`, `launch` and `results` folders, and the `strategy` and `priorities` files with their status lines. With none, say so.
4. **Ready:** say whether Orchestra is installed and on, and whether `compass` is in `personas.enabled` (`/orchestra:info status`). If not, say what is missing.
