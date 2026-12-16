# Changelog

## 0.2.7

- Ink 0.6.1.

## 0.2.6

- Ink 0.6.0.

## 0.2.5

- With Orchestra installed, the Atlas button above the prompt gives way to the Orchestra button.

## 0.2.4

- Says how its atlas is previewed, for the servers list Orchestra writes.

## 0.2.3

- Declares itself to the Orchestra hub, and records its atlas's address there.
- A clone of a repository on this computer (of a worktree, say) is that repository's project. Temporary folders and
  plugins' data folders are no longer written to your own hub as projects.

## 0.2.2

The gate no longer refuses a page built from a branch that was rebased or squash merged.

- The build records a `sources` digest in `built-files.json`: a sha256 over the git object ids of the config, the
  documents and (for a files source) the queue folder at HEAD. When the live commit is not an ancestor of HEAD, or is
  not in this clone, `gate --live` passes with a note if HEAD or a commit within 500 back from it has the same digest.
  A page built from content HEAD never held is still refused. Older records keep working.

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
