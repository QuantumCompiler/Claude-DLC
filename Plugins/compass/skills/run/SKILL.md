---
name: run
description: Use when the user runs /compass:run, or asks to write or review a spec, research a topic, digest feedback files, or do product work (strategy, roadmap, launch, results).
---

# Compass: run

Compass is the product persona. Its spec, strategy and digest jobs run on Orchestra: with Orchestra off or not installed, say so and stop. Research runs in this session.

In these files `compass.py <command>` stands for `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/compass.py" <command>`, run from the project's root.

Five jobs work in this version:

| Capability | When the user says | Steps |
| --- | --- | --- |
| Write a spec from an idea | "write a spec for…", "spec this idea" | [references/spec.md](references/spec.md) |
| Review a spec | "review this spec", "challenge the spec" | [references/review.md](references/review.md) |
| Research a topic | "research…", "what do we know about…" | [references/research.md](references/research.md) |
| Digest feedback files | "digest the feedback", "summarise these interviews" | [references/digest.md](references/digest.md) |
| Strategy and roadmap | "what should we build next", "weigh these ideas", "update the roadmap" | [references/strategy.md](references/strategy.md) |

Launch and results are not built yet. Say so if asked; do not offer them as working.

With arguments, match them to the row and do it, asking only for what is missing. **Bare:** ask with the question tool which of the five jobs; it allows four options, so offer the four most likely and name the fifth in the question.

A spec, a review, a strategy or a digest run is capped at $2. When the user asks for a higher cap for one run ("cap it at $5"), add `--max-usd <dollars>` as that job's steps say; never raise it unasked.

Compass's files (`SPEC.md`, `ROADMAP.md`, `docs/specs/`, `docs/product/`) are its by convention; nothing enforces it yet.
