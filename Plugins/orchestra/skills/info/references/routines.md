# Routines: list, show, check

Run with Bash: `python3 "<root>/scripts/orchestra.py" --data "<data>" routines <arguments after "routines">`, where the arguments are none (list), `show <name> [--files a,b]` or `check [<name>]`.

Show the output exactly as printed, in a code block. Add at most two sentences: what is broken, if anything, and how to fix it. Routines and skills are plain files: a project's own go in `.claude/orchestra/routines/*.toml` and `.claude/orchestra/skills/*.md`, yours for every project in Orchestra's data folder (`routines/`, `skills/`); `docs/routines-design.md` describes their keys and sections. To make or change one, `/orchestra:create` does it.
