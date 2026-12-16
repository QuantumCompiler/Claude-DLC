# Changelog

## 0.2.1

A project's atlas now links back to the Library.

- A `← Library` link in the top bar of every page, to the url in `<data>/library.json`. Only an `https://claude.ai/`
  url is drawn. `atlas.py build` and `gate` take `--data` (default `$CLAUDE_PLUGIN_DATA`) and pass it to the builder.

## 0.2.0

The first version number since 0.1.0; installed copies are cached by version, so they pick all of this up now.

- A publish gate that refuses a stale or uncommitted checkout, with `atlas.py gate`, `plan`, `published` and `status`.
- `/charter:create`, `/charter:run` and `/charter:info`, and the hidden backlog skill. They replace
  `/create-project-atlas`. Adds the `build`, `serve` and `queue` commands.
- The Library: one private artifact listing every project's atlas (`entry`, `library`).
- The Atlas button in the shared button row above the prompt, in a project with `.claude/charter/atlas.json`.
- Project identity: the Library's rows are keyed by the shared project key, and `published` and `serve` write the
  shared registry.
