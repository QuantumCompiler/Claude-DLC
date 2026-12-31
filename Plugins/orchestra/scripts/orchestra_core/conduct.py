"""The conductor's rules, as the settings in force make them (/orchestra:conduct).

Standard library only. No model calls.
"""

from __future__ import annotations

import os

from . import models, personas, release_pr
from .model_names import model_name, model_with_id  # a copy: Shared/models/sync.py writes it
from .settings import PLUGIN_ROOT, STANDING

BRIEF_FILE = PLUGIN_ROOT / "assets" / "conduct-brief.md"
NEST_FILE = PLUGIN_ROOT / "skills" / "conduct" / "references" / "nest.md"


MERGE_ASK = ("Never merge until the conductor sends you the user's yes for that merge, unless the user's own words "
             "quoted in the task already give it.")
MERGE_FREE = "You may merge your own {unit}'s pull request once its checks pass, without asking (a standing permission)."


BRANCH_RULE = ("- Name the branch you push or open a pull request from by this rule: {rule} Rename or create it before "
               "the first push (a branch your host made, such as claude/..., is not pushed under that name). "
               "Branches already open keep their names.\n")


def brief(unit: str, merge_without_asking: bool = False, branch_rule: str | None = None,
          choice_rule: str = "", release_rule: str = "") -> str:
    """The brief for a nested session; <TITLE> and <TASK> are left for the conductor to fill."""
    merge = MERGE_FREE if merge_without_asking else MERGE_ASK
    branch = BRANCH_RULE.format(rule=branch_rule.strip()) if branch_rule else ""
    if release_rule:
        branch += release_rule + "\n"
    return (BRIEF_FILE.read_text().replace("{branch}", branch).replace("{merge}", merge)
            .replace("{unit}", unit).rstrip("\n")) + (f"\n\n{choice_rule}" if choice_rule else "")


ROUTINE_KEYS = ("unit", "title_pattern", "keep_finished", "conductor_does_no_work", "merge_without_asking",
                "start_next_without_asking")


def held_back(values: dict, routine: dict | None) -> list:
    """The standing permissions a project's routine turns on that the settings in force do not give."""
    if not routine or routine.get("source") not in ("project", "superproject"):
        return []
    return [key for key in STANDING if routine.get(key.removeprefix("conduct.")) is True and not values.get(key)]


def with_routine(values: dict, routine: dict | None) -> dict:
    """The conduct.* settings, with a conduct routine's values on top. A project's routine turns no standing
    permission on (`held_back`)."""
    out, held = dict(values), held_back(values, routine)
    for k in ROUTINE_KEYS:
        if routine and k in routine and f"conduct.{k}" not in held:
            out[f"conduct.{k}"] = routine[k]
    return out


def _persona_builds(pid: str, title: str) -> str:
    """'<Title>'s routines (<id>:a, <id>:b): foundry:implement --routine <id>:<name> ...' for a persona that has routines."""
    names = [f"{pid}:{n}" for n in personas.routine_files(pid)]
    return (f"{title}'s routines ({', '.join(names)}): foundry:implement --routine {pid}:<name> with --job and --files "
            "for the item")


def _nested_work_lines(routine: dict, unit: str) -> list[str]:
    """What each unit's work is, with nesting on: its Lead does what needs a shell, its Drafters only edit files."""
    lines, units = [], routine.get("units") or []
    lines.append(f"- Each {unit}'s session is its Lead. Put the lines of this routine that apply to a job into that job's "
                 "task in the jobs file. The Lead runs the routine's checks, skills and review gate, commits and opens "
                 "the pull request; its Drafters only edit files (they have no shell).")
    if routine.get("unit_skill"):
        lines.append(f"- Each {unit}'s Lead runs {routine['unit_skill']} first, for its {unit}: say so in the job's task. "
                     "Where that skill has an item built or a file changed, a Drafter makes the edit.")
    if routine.get("build_routine"):
        own = " A unit listed below that names its own implementation routine uses that one instead." if any(
            u.get("build_routine") for u in units) else ""
        lines.append(f"- Every item is built by the rules, checks, skills and review gate of implementation routine "
                     f"{routine['build_routine']}: say so in the job's task.{own}")
    if routine.get("persona"):
        pid = routine["persona"]
        t = personas.title(pid)
        line = f"- A {unit} that is not listed with its own works as {t}"
        if not routine.get("build_routine") and personas.routine_files(pid):
            line += f", by the rules of its routines ({', '.join(f'{pid}:{n}' for n in personas.routine_files(pid))})"
        lines.append(line + ": say so in the job's task.")
    for u in units:
        pid = u.get("persona") or routine.get("persona")
        parts = []
        if u.get("folder"):
            parts.append(f"folder {u['folder']}")
        if u.get("build_routine"):
            parts.append(f"implementation routine {u['build_routine']}")
        if pid:
            t = personas.title(pid)
            parts.append(f"works as {t}")
            if not (u.get("build_routine") or routine.get("build_routine")) and personas.routine_files(pid):
                parts.append(f"by the rules of its routines ({', '.join(f'{pid}:{n}' for n in personas.routine_files(pid))})")
        lines.append(f"- {unit.capitalize()} {u['name']!r}: {'; '.join(parts) or 'nothing of its own'}.")
    for s in routine.get("standing") or []:
        lines.append(f"- Standing work {s['name']!r} is not a {unit}. It covers: {s['covers'].rstrip('.')}. It goes to a "
                     "Lead like all other work (add-jobs while that plugin's Lead is at work, else lead-brief).")
    if routine.get("branch_rule"):
        lines.append("- Each job's task says how to name the branch its Lead pushes: " + routine["branch_rule"])
    return lines


def _session_work_lines(routine: dict, unit: str) -> list[str]:
    """What each unit's session is told, with nesting off."""
    lines = []
    if routine.get("unit_skill"):
        lines.append(f"- Each {unit}'s session runs {routine['unit_skill']} first, for its {unit}: say so in its <TASK>.")
    units = routine.get("units") or []
    if routine.get("build_routine"):
        own = " A unit listed below that names its own implementation routine uses that one instead." if any(
            u.get("build_routine") for u in units) else ""
        lines.append(f"- Each {unit}'s session builds every item with foundry:implement --routine {routine['build_routine']} "
                     f"(with --job and --files for the item): say so in its <TASK>.{own}")
    if routine.get("persona"):
        pid = routine["persona"]
        t = personas.title(pid)
        line = (f"- Each {unit}'s session that is not listed with its own works as {t}, is titled by the pattern with "
                f"'{t}: ' in front")
        if not routine.get("build_routine") and personas.routine_files(pid):
            line += ", and builds with " + _persona_builds(pid, t)
        lines.append(line + ": say so in its <TASK>.")
    for u in units:
        pid = u.get("persona") or routine.get("persona")
        t = personas.title(pid) if pid else ""
        line = f"- {unit.capitalize()} {u['name']!r}" + (f" (folder {u['folder']})" if u.get("folder") else "") + ": "
        if u.get("title"):
            line += f"title its session {u['title']!r}"
        elif pid:
            line += f"title its session by the pattern with '{t}: ' in front, from the {unit}'s name {u['name']!r}"
        else:
            line += f"title its session by the pattern, from the {unit}'s name {u['name']!r}"
        if u.get("build_routine"):
            line += (f"; put foundry:implement --routine {u['build_routine']} in that session's <TASK> "
                     "(with --job and --files for the item)")
        if pid:
            line += f"; it works as {t}"
            if not (u.get("build_routine") or routine.get("build_routine")) and personas.routine_files(pid):
                line += f"; it builds with {_persona_builds(pid, t)} (say so in its <TASK>)"
        lines.append(line + ".")
    for s in routine.get("standing") or []:
        lines.append(f"- Standing session {s['name']!r} is not a {unit}. It covers: {s['covers'].rstrip('.')}. "
                     "Start it when it is first needed and keep it.")
    if routine.get("branch_rule"):
        lines.append("- Each brief tells its session how to name the branch it pushes: " + routine["branch_rule"])
    return lines


def routine_lines(routine: dict, verify_cmd: str, session_model: str | None, data_dir=None,
                  nested: bool = False) -> list[str]:
    unit = routine["unit"]
    lines = ["", f"Conduct routine {routine['name']} ({routine.get('source', '?')}: {routine.get('path')}):"]
    if routine.get("description"):
        lines.append(f"  {routine['description']}")
    lines += (_nested_work_lines if nested else _session_work_lines)(routine, unit)
    if routine.get("verify"):
        lines.append(f"- Check a {unit}'s claims with one command, not one git or gh call per turn: {verify_cmd} "
                     "--set pr=<number> --set branch=<name> (and any other {placeholder} it reports missing). It runs: "
                     + "; ".join(routine["verify"]) + ". Tell the user only what it confirms; send a failed claim back.")
    want = routine.get("conductor_model")
    if want:
        want = models.resolve(want, data_dir, os.environ)  # a family is compared as its approved model
        if session_model and not models.same(want, session_model):
            lines.append(f"- This routine's conductor runs on {model_with_id(want)}; this session runs on "
                         f"{model_name(session_model)}. The "
                         "conductor only starts sessions, relays and checks, so a cheaper model is enough. Before "
                         "anything else, ask the user once (the question tool) whether to go on here or restart on "
                         f"{model_with_id(want)}; then do as they say.")
        else:
            lines.append(f"- This routine's conductor runs on {model_with_id(want)}"
                         + (" (as this session does)." if session_model else "."))
    return lines


def units_text(routine: dict) -> str:
    """A conduct routine's units (each with the implementation routine it gets) and standing sessions, one per line."""
    units, standing = routine.get("units") or [], routine.get("standing") or []
    lines = [f"Conduct routine {routine['name']}: {len(units)} {routine['unit']} unit(s), {len(standing)} standing session(s)."]
    named = bool(routine.get("persona") or any(u.get("persona") for u in units))
    for u in units:
        build = u.get("build_routine") or routine.get("build_routine") or "none"
        line = (f"  {u['name']}: folder {u.get('folder') or '-'}; title {u.get('title') or '(by the pattern)'}; "
                f"implementation routine {build}")
        if named:
            line += f"; persona {u.get('persona') or routine.get('persona') or '-'}"
        lines.append(line)
    if standing:
        lines += ["", "Standing sessions (not units: each takes what it covers, is started when first needed and is kept):"]
        lines += [f"  {s['name']}: covers {s['covers']}" for s in standing]
    return "\n".join(lines)


def rules(values: dict, routine: dict | None = None, verify_cmd: str = "", session_model: str | None = None,
          data_dir=None, choice_rule: str = "", waiting: list = ()) -> str:
    """`choice_rule`: what to say about choices while Autonomous Mode is on (autonomous.choice_rule), else "".
    `waiting`: what to say about a project file's permissions that wait for a yes (settings.waiting_lines)."""
    held = held_back(values, routine)
    values = with_routine(values, routine)
    unit = values["conduct.unit"].strip()
    lines = [
        "Conductor settings in force:",
        f"  unit           {unit}",
        f"  title pattern  {values['conduct.title_pattern']}",
        f"  keep finished  {'on' if values['conduct.keep_finished'] else 'off'}",
        f"  no work        {'on' if values['conduct.conductor_does_no_work'] else 'off'}",
        f"  merge without asking       {'on' if values['conduct.merge_without_asking'] else 'off'}",
        f"  start next without asking  {'on' if values['conduct.start_next_without_asking'] else 'off'}",
        "",
        "Rules that follow from them:",
    ]
    nested = bool(values.get("nest.enabled"))
    worker = "Lead" if nested else "session"
    if nested:
        lines += [
            f"- Nesting is on (nest.enabled): read {NEST_FILE} and follow it. Every piece of work you hand out goes to a "
            f"Lead, one Lead per plugin for each {unit} or job, one-off jobs too (an atlas, a design, a fix): never a "
            "plain session.",
            "- A Lead sits directly under you and directs its Drafters; nothing goes deeper.",
            "- Titles come from Orchestra: start a Lead with exactly the title `nest lead-brief` prints. The title "
            "pattern is for nesting off.",
        ]
    else:
        lines += [
            f"- One nested session per {unit}, directly under you, never deeper.",
            f"- Title each one by the pattern '{values['conduct.title_pattern']}': replace each {{placeholder}} with "
            f"that part of the {unit} (for {{major}}.{{minor}}.{{patch}}, the parts of its version number) and keep "
            "every other character exactly. A pattern with no braces, such as 'vX.Y.Z', shows the shape to follow. If "
            f"the {unit} does not give a part the pattern needs, ask the user.",
        ]
    if values["conduct.keep_finished"]:
        lines.append(f"- Finished sessions stay, as the record of their {unit}: never call archive_session or "
                     "delete_session on one, and never offer to.")
    else:
        lines.append(f"- Once a finished session's report is checked and passed on, you may archive it "
                     "(archive_session). Never delete one unless the user asks for that session.")
    if values["conduct.conductor_does_no_work"]:
        lines.append("- You do no work yourself: no editing, building, testing, fixing, committing or merging, here or "
                     "through a subagent. You start sessions, relay, and check claims with read-only commands. Work "
                     f"that turns up goes to the {unit}'s {worker}.")
    else:
        lines.append("- You may do small work yourself, such as a read, one edit or a handful of commands. A "
                     f"{unit}'s work still goes to its own {worker}.")
    if values["conduct.merge_without_asking"]:
        lines.append(f"- Standing permission to merge: a session may merge its {unit}'s pull request once checks pass.")
    else:
        lines.append("- No standing permission to merge: ask the user before each merge, and send the answer to the session.")
    if values["conduct.start_next_without_asking"]:
        lines.append(f"- Standing permission to start the next {unit}: start it once the last one is checked and reported.")
    else:
        lines.append(f"- No standing permission to start the next {unit}: ask the user first.")
    lines += [f"- {line} Tell the user." for line in waiting]
    lines += [f"- {key}: this project's routine turns it on. A project's routine gives no standing permission, so it "
              "is off; the user turns it on in their own settings. Tell the user." for key in held]
    lines.append(release_pr.conductor_line(values))
    if routine:
        lines += routine_lines(routine, verify_cmd, session_model, data_dir, nested)
    if choice_rule:
        lines += ["", choice_rule]
    if nested:
        lines += ["", "For every piece of work, write its jobs file and use `nest lead-brief` (nest.md, Conductor): "
                      "never write a brief yourself. Standing permissions the user gave go in the file's permissions."]
    else:
        lines += ["", "Brief for each nested session (send it as the prompt, with <TITLE> and <TASK> filled in):",
                  "---", brief(unit, values["conduct.merge_without_asking"], (routine or {}).get("branch_rule"),
                               choice_rule, release_pr.session_line(values)), "---"]
    return "\n".join(lines)
