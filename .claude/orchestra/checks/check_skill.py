#!/usr/bin/env python3
"""Check that a folder is a valid Claude Code skill, for the Orchestra skill routines.

Usage: python3 .claude/orchestra/checks/check_skill.py Skills/<name> [Skills/<name> ...]

A valid skill folder:
- has SKILL.md, starting with front matter between '---' lines;
- whose `name` equals the folder's name (lowercase letters, digits and '-');
- and whose `description` is present, not empty and at most 1024 characters;
- every relative Markdown link in its .md files that stays inside the folder resolves (code spans and
  fenced blocks ignored; assets/ and test fixtures are templates and inputs, whose links are the project's
  they are copied into, as is any link that leaves the folder);
- every path it names in backticks under references/, assets/, scripts/ or tests/ exists;
- every .py file in it compiles.

Standard library only. Exits 1 and lists the problems if any folder fails.
"""
import re
import sys
from pathlib import Path

NAME_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
DESCRIPTION_MAX = 1024
FENCE_RE = re.compile(r"^(```|~~~).*?^\1", re.S | re.M)
CODE_RE = re.compile(r"`[^`\n]*`")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
NAMED_RE = re.compile(r"`((?:references|assets|scripts|tests)/[^`\s<>{}*]+)`")


def front_matter(text: str) -> dict[str, str] | None:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        km = re.match(r"([A-Za-z][\w-]*):\s*(.*)$", line)
        if km:
            out[km.group(1)] = km.group(2).strip()
    return out


def check(folder: Path) -> list[str]:
    problems: list[str] = []
    skill = folder / "SKILL.md"
    if not skill.is_file():
        return [f"{folder}: no SKILL.md"]
    text = skill.read_text(encoding="utf-8")
    fm = front_matter(text)
    if fm is None:
        return [f"{skill}: no front matter between '---' lines"]
    name = fm.get("name", "")
    if not name:
        problems.append(f"{skill}: front matter has no name")
    elif name != folder.name:
        problems.append(f"{skill}: name {name!r} is not the folder's name {folder.name!r}")
    elif not NAME_RE.fullmatch(name):
        problems.append(f"{skill}: name {name!r} must be lowercase letters, digits and '-'")
    if not fm.get("description"):
        problems.append(f"{skill}: front matter has no description")
    elif len(fm["description"]) > DESCRIPTION_MAX:
        problems.append(f"{skill}: description is {len(fm['description'])} characters, over {DESCRIPTION_MAX}")

    for md in sorted(folder.rglob("*.md")):
        parts = md.relative_to(folder).parts
        if parts[0] == "assets" or "fixtures" in parts:
            continue  # templates copied into a project, and test inputs: their links are the project's
        body = md.read_text(encoding="utf-8")
        prose = CODE_RE.sub("", FENCE_RE.sub("", body))
        for target in LINK_RE.findall(prose):
            if re.match(r"[a-z][a-z0-9+.-]*:", target) or target.startswith("#") or "{" in target or "<" in target:
                continue
            path = target.split("#", 1)[0]
            if not path:
                continue
            resolved = (md.parent / path).resolve()
            if not resolved.is_relative_to(folder.resolve()):
                continue  # a template's link, for the project it is copied into
            if not resolved.exists():
                problems.append(f"{md}: link to {target} does not resolve")
        if md == skill or md.parent == folder:
            for named in NAMED_RE.findall(FENCE_RE.sub("", body)):
                if not (folder / named.rstrip("/.,:;")).exists():
                    problems.append(f"{md}: names `{named}`, which is not in the skill")

    for py in sorted(folder.rglob("*.py")):
        try:
            compile(py.read_text(encoding="utf-8"), str(py), "exec")
        except SyntaxError as e:
            problems.append(f"{py}:{e.lineno}: does not compile: {e.msg}")
    return problems


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.strip().splitlines()[2])
        return 2
    problems: list[str] = []
    for arg in argv:
        folder = Path(arg)
        if not folder.is_dir():
            problems.append(f"{arg}: not a folder")
            continue
        problems += check(folder)
    for p in problems:
        print(p)
    print(f"{len(argv)} skill folder(s) checked: " + ("ALL CLEAN" if not problems else f"{len(problems)} problem(s)"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
