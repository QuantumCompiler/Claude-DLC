---
name: run
description: Use when the user runs /compass:run, or asks to write or review a spec, spec this idea, or do product work (research, strategy, roadmap, launch, results).
---

# Compass: run

Compass is the product persona. It runs on Orchestra: with Orchestra off or not installed, say so and stop.

In these files `compass.py <command>` stands for `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/compass.py" <command>`, run from the project's root.

Two jobs work in this version:

| Capability | When the user says | Steps |
| --- | --- | --- |
| Write a spec from an idea | "write a spec for…", "spec this idea" | [references/spec.md](references/spec.md) |
| Review a spec | "review this spec", "challenge the spec" | [references/review.md](references/review.md) |

Research, strategy and roadmap, launch and results are not built yet. Say so if asked; do not offer them as working.

With arguments, match them to the row and do it, asking only for what is missing. **Bare:** ask with the question tool which job, and say that only "write a spec from an idea" and "review a spec" work now.

Compass's files (`SPEC.md`, `ROADMAP.md`, `docs/specs/`, `docs/product/`) are its by convention; nothing enforces it yet.
