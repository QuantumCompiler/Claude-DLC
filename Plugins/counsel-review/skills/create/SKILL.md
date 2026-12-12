---
name: create
description: Create a new counsel-review review skill, or a new routine from existing skills, new ones or a mix. Use when the user runs /counsel-review:create or asks to make a review skill or routine.
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *), Bash(open http://127.0.0.1:*), Bash(xdg-open http://127.0.0.1:*), mcp__Claude_Browser__preview_start
---

Arguments: `$ARGUMENTS`

**If the arguments are `--open <url>`:** counsel-review's mod has started the creator as a chat on a local web page, and your only job is to open it. Open `<url>` in the built-in browser pane (`mcp__Claude_Browser__preview_start` with that `url`, or the browser pane's `navigate`) if this session has one; otherwise run `open "<url>"` (macOS) or `xdg-open "<url>"` (Linux). Then say in one line that the creator is open there, with the address in case it did not open, and stop. Do not ask the user anything here and do not follow the steps below: the chat happens on the page.

**Otherwise** (the mod is not loaded, or its page could not start), help the user create a new review skill or a new routine for counsel-review here, in the main conversation:

Ask one question at a time, in plain words, and offer the choices as a short list. Use the AskUserQuestion tool for questions with fixed choices where it is available.

1. **Skill or routine.** Unless the arguments already say, ask: a new review skill, or a new routine?
2. **New skill.** Ask what it should look for, and what makes a finding Critical, Medium or Low for it. Read one built-in skill as the model (`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" create show-skill --name bugs`), then draft the skill: `name` (lowercase, dashes), `title`, `applies` (one line: which changes it is for), `summary` (one or two sentences), `investigate` (concrete steps, each one line), `levels` (`critical`, `medium`, `low`, one line each), `not_a_finding` (lines), and `example` (one finding: `level`, `title`, `file`, `start_line`, `end_line`, `blurb`, optional `fix`, `confidence`).
3. **New routine.** First ask whether it should use **existing skills**, **brand new skills made for it**, or **a mix**.
   - Existing or a mix: list the skills (`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" skills`) by name and what each applies to, and let the user pick several (or "all"); with AskUserQuestion, use `multiSelect` (split the list into questions of up to four).
   - New or a mix: draft each new skill as in step 2, one at a time.
   - Then ask: should the hunter choose among the skills for each change, or should all of them always run (`hunter`)? The minimum level to report (`low`, `medium` or `critical`)? Any notes for the reviewers? And a name (lowercase, dashes).
4. **Check.** Build the draft as JSON, `{"skills": [<new skills>], "routine": <routine or null>}`, with the routine as `{"name", "title", "skills": [...] or "all", "hunter": true|false, "min_level", "notes"}`. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" create check --draft '<json>'` and fix every problem it lists, asking the user where only they can answer.
5. **Confirm, then save.** Show the draft in a few readable lines (each new skill's name, what it applies to and its levels; the routine's skills, hunter, minimum level, notes) and ask the user to save it. Only on their yes, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" create save --draft '<json>'` and report the files written. Tell them how to use it: `/counsel-review self --routine <name>`, or pick it in `/cr setup`.

Never edit or replace an existing skill or routine here; a name already taken means choosing another one.
