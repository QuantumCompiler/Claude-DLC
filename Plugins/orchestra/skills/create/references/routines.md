# Routines, implementation skills and rules files: make, list, show, check

Routines and skills are plain files. A project's own go in `.claude/orchestra/routines/*.toml` and `.claude/orchestra/skills/*.md`; the user's, for every project, in Orchestra's data folder (`routines/`, `skills/`). `docs/routines-design.md` (in the plugin folder, `<root>/docs/routines-design.md`) describes their keys and sections. Rules files are plain files the user names (`--rules <file>`).

## List, show, check

Run with Bash, then show the output exactly as printed, in a code block. Add at most two sentences: what is broken, if anything, and how to fix it.

- list: `python3 "<root>/scripts/orchestra.py" --data "<data>" routines`
- show: `... routines show <name> [--files a,b]`
- check: `... routines check [<name>]`

## Make one

1. Ask with the question tool which kind to make if the arguments do not say: **implementation routine** (`routines/<name>.toml`, for `/foundry:run implement --routine <name>`), **conduct routine** (a `.toml` that says what each unit's session runs and how its claims are checked), **implementation skill** (`skills/<name>.md`, rules for one kind of change) or **rules file** (the checks and rules of one job, any path the user names).
2. Ask where it goes: **this project** (`.claude/orchestra/...`) or **every project** (the data folder, `<data>`). Read `docs/routines-design.md` for the keys, and read an existing routine or skill of that kind first (list above) to follow its shape.
3. Ask for what the file needs that you cannot read from the project: a name, what the job is, the check that must pass, the files or folders it applies to. Ask at most one question at a time.
4. Write only that file, then run `... routines check <name>` and show its output. If it reports a problem, fix the file and check again.
5. Say in one line what was made, where, and how to use it (`/foundry:run implement --routine <name> --job <file> --files a,b`).

Never write anywhere but the file the user agreed to.
