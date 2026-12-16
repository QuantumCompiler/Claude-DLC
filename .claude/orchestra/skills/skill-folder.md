---
name: skill-folder
applies: Any change to a skill under Skills/
when: ["Skills/**"]
---
# Claude-DLC skills: a valid skill folder

## Rules
- A skill is one folder `Skills/<name>/` holding `SKILL.md`, plus `references/` (read on demand), `assets/` (templates and files copied into a project), `scripts/` and `tests/` only as it needs them.
- `SKILL.md` starts with front matter between `---` lines: `name`, equal to the folder's name (lowercase letters, digits and `-`), and `description`, which says what the skill does and when to use it ("Use when ..."), with the slash command and the phrases that should trigger it.
- Keep the description as it is unless the job changes what the skill does or when it triggers; a new or rewritten description stays at or under 1024 characters.
- `SKILL.md` holds the procedure; depth goes into `references/`, which `SKILL.md` names by path. Every path `SKILL.md` or a reference names (`references/…`, `assets/…`, `scripts/…`, `tests/…`) exists in the folder, and every relative link inside the folder resolves.
- Links in `assets/` belong to the project the template is copied into: write them as they must read there, not as they resolve here.
- Scripts are Python 3, standard library only, and run from the skill's folder or by absolute path; they never write outside the folder they are given.
- The repository README's Skills table describes every skill: a new skill, a rename, or a change to what a skill does changes its row in the same change. A new skill folder also needs linking into `~/.claude/skills` (README, "Install the skills"); say so in the reply, do not do it.
- `create-project-structure` and `create-mvvm-architecture` refer to each other by name: a change to the Presentation layer's rules, the ADR names or the card fields in one is checked against the other.

## Files
- README.md

## Inventory
- The skill's `SKILL.md` steps and the references and assets each step names.
- Where the other skills in `Skills/` refer to the one being changed.

## Review
- `python3 .claude/orchestra/checks/check_skill.py Skills/*` passes (the check runs it).
- Nothing in `SKILL.md` repeats a reference at length; nothing in a reference contradicts `SKILL.md`.
- The README's Skills row still says what the skill does.
