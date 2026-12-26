# Compass

Compass is the product persona of Claude-DLC. It writes a spec from an idea. It is a content plugin on Orchestra:
Orchestra runs its routine and job pack, and Compass meets the other personas only through the project's files
([design](../../docs/product-and-atelier-design.md)). It needs the Orchestra plugin (0.75.0 or later; a dependency in the
manifest).

## Status

Version 1.0.0 has one job: **write a spec from an idea**. Research, strategy and roadmap, launch and results are not
built yet.

## Commands

| Command | Does |
| --- | --- |
| `/compass:run` | Write a spec from an idea on Orchestra. Bare: asks which job, and says only that one works |
| `/compass:create` | Change Compass's routines, the spec format or the docs paths for this project |
| `/compass:info` | Prints the routines, the specs Compass wrote and whether Orchestra can run it, then ends |

## The spec

`compass:idea-to-spec` (pack `compass:write`: an inventory, draft, review and fix on Orchestra's stages) writes one file,
`docs/specs/<name>.md`, with a Goal, a Scope (in and out), Acceptance criteria and Open questions. It writes no tickets.
`compass.py draft-check specs` checks each new or changed spec after every round.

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
