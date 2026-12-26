# Compass

Compass is the product persona of Claude-DLC. It writes a spec from an idea and reviews one. It is a content plugin on Orchestra:
Orchestra runs its routine and job pack, and Compass meets the other personas only through the project's files
([design](../../docs/product-and-atelier-design.md)). It needs the Orchestra plugin (0.75.0 or later; a dependency in the
manifest).

## Status

Version 1.1.0 has two jobs: **write a spec from an idea** and **review a spec**. Research, strategy and roadmap, launch
and results are not built yet.

## Commands

| Command | Does |
| --- | --- |
| `/compass:run` | Write a spec from an idea, or review a spec, on Orchestra. Bare: asks which, and says only those two work |
| `/compass:create` | Change Compass's routines, the spec format or the docs paths for this project |
| `/compass:info` | Prints the routines, the specs Compass wrote and whether Orchestra can run it, then ends |

## The spec

`compass:idea-to-spec` (pack `compass:write`: an inventory, draft, review and fix on Orchestra's stages) writes one file,
`docs/specs/<name>.md`, with a Goal, a Scope (in and out), Acceptance criteria, Success measures and Open questions. It writes no tickets.
`compass.py draft-check specs` checks each new or changed spec after every round; a spec with no success measures fails.
An older spec with four sections is still read by Charter's `spec-to-tickets`: only Compass's own check wants five.

## The spec review

`compass:spec-review` (job pack `compass:challenge`) is one strong-model reviewer that reads a spec and the project's
files and writes nothing but its findings. It reports five kinds of problem, as `critical`, `medium` or `low` findings
in the shape of Atelier's `ui-review`: a requirement with no source, an untestable criterion, a success measure with no
way to measure it, scope that contradicts the goal, and an unanswered open question. A reviewer that fails, times out or
returns no findings list is never a pass; one that changes any file outside its run fails the run. It works alone on any
spec, one Compass did not write.

A fix round (`compass:spec-fix`, started by `/compass:run`) then edits only the spec, for at most Orchestra's
`playbook.max_fix_rounds` rounds. A finding that needs a decision becomes an open question; the fixer never invents a
source, a number or a user. `compass.py fix-start` and `fix-check` enforce that nothing but the spec changed.

## Turning it on

Install `compass` from this folder's marketplace (`compass-local`; Orchestra's, `orchestra-local`, is allowed across
marketplaces), then add `compass` to Orchestra's `personas.enabled` setting. It is off until you do: it is in no default.

## Files it owns

`persona.json` declares `owns`: `SPEC.md`, `ROADMAP.md`, `docs/specs/**` and `docs/product/**`. Nothing enforces it yet;
it is a declaration.

## Config

Optional `.claude/compass/compass.json`:

```json
{"docs": {"dir": "", "spec": "SPEC.md", "roadmap": "ROADMAP.md", "specs": "docs/specs"}}
```

Every key is optional. `dir` is the folder that holds the spec and the roadmap. With no file, Compass reads the `docs`
block of the project's `.claude/charter/atlas.json` (`dir`, `spec`, `roadmap`), then uses the defaults above.
`python3 scripts/compass.py paths` prints what it resolved.

## Tests

```bash
python3 -m unittest discover -s Plugins/compass/tests
```
