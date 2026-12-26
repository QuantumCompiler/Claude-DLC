# Changelog

## 1.0.0

- **The Compass persona.** `/compass:run` writes a spec from an idea on Orchestra (routine `compass:idea-to-spec`, pack
  `compass:write`, checked by `compass.py draft-check specs`); `/compass:create` changes the routines, the spec format
  and the docs paths; `/compass:info` prints what is ready. Research, strategy and roadmap, launch and results are not
  built yet.
- **`compass.py`.** `draft-check specs` checks the specs a write routine left; `paths` prints the resolved docs paths.
  Paths come from `.claude/compass/compass.json`, else the `docs` block of `.claude/charter/atlas.json`, else defaults.
  Needs Orchestra 0.75.0.
