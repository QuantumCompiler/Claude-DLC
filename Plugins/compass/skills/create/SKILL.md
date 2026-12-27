---
name: create
description: Use when the user runs /compass:create, or asks to change Compass's routines, spec format or docs paths for this project.
---

# Compass: create

Makes or changes what Compass holds for a project. Ask with the question tool which, when the request does not say.

| Capability | Does |
| --- | --- |
| A routine of the project's own | Write it under `.claude/orchestra/routines/<name>.toml` with `pack = "compass:write"` and `skills = ["spec-format"]`; see Orchestra's routines design. Check it with `/orchestra:info routines`. |
| Change the spec format | Copy `implementation-skills/spec-format.md` from the plugin into the project's `.claude/orchestra/implementation-skills/` and change the copy; a project's skill wins over the plugin's. |
| Set the docs paths | Write `.claude/compass/compass.json`: `{"docs": {"dir": "", "spec": "SPEC.md", "roadmap": "ROADMAP.md", "specs": "docs/specs", "research": "docs/product/research", "feedback": "docs/product/feedback", "strategy": "docs/product/strategy.md", "priorities": "docs/product/priorities.md", "goals": "docs/product/goals.md", "launch": "docs/product/launch", "results": "docs/product/results"}}`. Every key is optional; `research` (research files and digests), `feedback` (the files to digest), `strategy`, `priorities`, `goals` (the goals in the user's words), `launch` (release notes and announcements) and `results` (results files) are read only from this file. With no file, Compass reads the `docs` block of `.claude/charter/atlas.json` (`dir`, `spec`, `roadmap`), then uses these defaults. Check it with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/compass.py" paths`. |

Compass needs the Orchestra plugin (0.92.0 or later) and runs only where the persona is switched on (`personas.enabled`).
