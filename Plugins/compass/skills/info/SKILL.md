---
name: info
description: Use when the user runs /compass:info, or asks what Compass is, which routines it has, what it wrote, or whether it is on. Prints Compass's routines, the specs it wrote and whether Orchestra can run it, then ends.
---

# Compass: info

Prints and ends. It asks nothing. Run from the project's root.

1. **Routines:** `compass:idea-to-spec` (writes `docs/specs/<name>.md` from an idea), `compass:spec-review` (reviews a spec) and `compass:spec-fix` (the fix round), `compass:research` (research in the live session; needs web access and a model) and `compass:feedback-digest` (digests the files in the feedback folder). Nothing else is built yet.
2. **What Compass wrote:** `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/compass.py" paths` prints the docs paths; list the `.md` files in its `specs` folder. With none, say so.
3. **Ready:** say whether Orchestra is installed and on, and whether `compass` is in `personas.enabled` (`/orchestra:info status`). If not, say what is missing.
