# counsel-review store

Review skills and routines for [counsel-review](../../Plugins/counsel-review/), shared by the people who use it. This folder is the store: every copy of the plugin lists what is here and installs it on request.

## Using it

Run `/cr store` (or `/counsel-review:store`) and pick **Store** in the app, or use the command line:

```bash
python3 Plugins/counsel-review/scripts/counsel.py store list
```

Nothing installs by itself. Installing shows you the whole file first, and installs only after you say yes. Every install is pinned to one commit of this repository and checked against the checksum in `store.json`, so a later change here changes nothing on your machine until you update, after seeing what changed.

Installing an item with the name of one of your own replaces yours (moved to the trash folder), after the preview says so. A skill a routine needs replaces yours only when yours is by the same author.

## What is here

```text
store.json            the index: generated, never edited by hand
skills/<name>.md      review skills, in the same format as the plugin's review-skills/
routines/<name>.toml  routines, in the same format as the plugin's routines/default.toml
```

## Contributing

1. Make the skill or routine with `/counsel-review:create`, and use it on a few real reviews.
2. Prepare it for the store, in a clone of this repository:

   ```bash
   python3 Plugins/counsel-review/scripts/counsel.py store publish skill/<name> --author <your-handle> --into <your-clone>
   ```

   It copies the file here, adds `version`, `author` and `min-plugin`, checks it and rebuilds `store.json`, then prints the `git` and `gh pr create` commands to run. It opens nothing itself.
3. Open the pull request. To change an item later, raise its `version`.

A pull request that touches this folder runs these checks:

- every file passes its kind's checks (the same ones `/counsel-review:create` uses), and has `version`, `author` and `min-plugin`;
- names are unique;
- a changed file has a higher `version` than on `main`;
- every skill a routine names is in the store;
- `store.json` is up to date (`store build-index Store/counsel-review`).

It also marks lines for the maintainer to look at: web addresses, network commands, paths outside the review, encoded text, and lines that try to change the reviewer's instructions. A review skill is a prompt that a reviewer with shell access follows, so the maintainer reads every one before merging. The maintainer merges.

## Licence

Everything in this folder is released under the repository's [MIT licence](../../LICENSE). By opening a pull request that adds to it, you agree to release your contribution under that licence.
