"""The conductor's rules, as the settings in force make them (/orchestra:conduct).

Standard library only. No model calls.
"""

from __future__ import annotations

from .settings import PLUGIN_ROOT

BRIEF_FILE = PLUGIN_ROOT / "assets" / "conduct-brief.md"


MERGE_ASK = ("Never merge until the conductor sends you the user's yes for that merge, unless the user's own words "
             "quoted in the task already give it.")
MERGE_FREE = "You may merge your own {unit}'s pull request once its checks pass, without asking (a standing permission)."


def brief(unit: str, merge_without_asking: bool = False) -> str:
    """The brief for a nested session; <TITLE> and <TASK> are left for the conductor to fill."""
    merge = MERGE_FREE if merge_without_asking else MERGE_ASK
    return BRIEF_FILE.read_text().replace("{merge}", merge).replace("{unit}", unit).rstrip("\n")


def rules(values: dict) -> str:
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
        f"- One nested session per {unit}, directly under you, never deeper.",
        f"- Title each one by the pattern '{values['conduct.title_pattern']}': replace each {{placeholder}} with that "
        f"part of the {unit} (for {{major}}.{{minor}}.{{patch}}, the parts of its version number) and keep every other "
        "character exactly. A pattern with no braces, such as 'vX.Y.Z', shows the shape to follow. If the "
        f"{unit} does not give a part the pattern needs, ask the user.",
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
                     f"that turns up goes to the {unit}'s session.")
    else:
        lines.append("- You may do small work yourself, such as a read, one edit or a handful of commands. A "
                     f"{unit}'s work still goes to its own session.")
    if values["conduct.merge_without_asking"]:
        lines.append(f"- Standing permission to merge: a session may merge its {unit}'s pull request once checks pass.")
    else:
        lines.append("- No standing permission to merge: ask the user before each merge, and send the answer to the session.")
    if values["conduct.start_next_without_asking"]:
        lines.append(f"- Standing permission to start the next {unit}: start it once the last one is checked and reported.")
    else:
        lines.append(f"- No standing permission to start the next {unit}: ask the user first.")
    lines += ["", "Brief for each nested session (send it as the prompt, with <TITLE> and <TASK> filled in):",
              "---", brief(unit, values["conduct.merge_without_asking"]), "---"]
    return "\n".join(lines)
