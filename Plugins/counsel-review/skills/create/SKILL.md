---
name: create
description: Create a new counsel-review review skill, or (without the app) a routine by picking installed skills. Use when the user runs /counsel-review:create or asks to make a review skill or routine.
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *)
---

Arguments: `$ARGUMENTS`

counsel-review's web app normally answers this command (its Create view). You are reading this because the app could not start (the mod is not loaded, or its server failed), so help the user create a new review skill or a new routine for counsel-review here, in the main conversation:

Ask one question at a time, in plain words, and offer the choices as a short list. Use the AskUserQuestion tool for questions with fixed choices where it is available.

1. **Skill or routine.** Unless the arguments already say, ask: a new review skill, or a new routine?
2. **New skill.** Ask what it should look for, and what makes a finding Critical, Medium or Low for it. Read one installed skill as the model (`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" create show-skill --name bugs`, or any name from `counsel.py skills`; if none is installed, follow the shape described here), then draft the skill: `name` (letters, digits and dashes), `title`, `applies` (one line: which changes it is for), `summary` (one or two sentences), `investigate` (concrete steps, each one line), `levels` (`critical`, `medium`, `low`, one line each), `not_a_finding` (lines), and `example` (one finding: `level`, `title`, `file`, `start_line`, `end_line`, `blurb`, optional `fix`, `confidence`).
3. **New routine.** A routine is only a choice of installed skills (in the app it is a form: Routines & Skills, New routine). List the skills (`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" skills`) by name and what each applies to, and let the user pick several (or "all"); with AskUserQuestion, use `multiSelect` (split the list into questions of up to four). If a skill they want doesn't exist, make it first as in step 2, as its own draft.
   - Then ask: should the hunter choose among the skills for each change, or should all of them always run (`hunter`)? The minimum level to report (`low`, `medium` or `critical`)? Any notes for the reviewers? And a name (letters, digits and dashes).
4. **Check.** Build the draft as JSON: a new skill is `{"skills": [<the skill>], "routine": null}`, a routine `{"skills": [], "routine": <routine>}`, with the routine as `{"name", "title", "skills": [...] or "all", "hunter": true|false, "min_level", "notes"}`. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" create check --draft '<json>'` and fix every problem it lists, asking the user where only they can answer.
5. **Confirm, then save.** Show the draft in a few readable lines (each new skill's name, what it applies to and its levels; the routine's skills, hunter, minimum level, notes) and ask the user to save it. Only on their yes, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" create save --draft '<json>'` and report the files written. Tell them how to use it: `/counsel-review self --routine <name>`, or pick it under New review (`/cr setup`).

Never edit or replace an existing skill or routine here; a name already taken means choosing another one.
