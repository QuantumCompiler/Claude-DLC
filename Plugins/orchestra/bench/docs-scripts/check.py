#!/usr/bin/env python3
"""Acceptance check for bench task docs-scripts. Exit 0 = pass. See task.md.

`check.py [<llama.cpp folder>]`: compares the folder's gguf-py/README.md with the pinned commit's.
"""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

README = "gguf-py/README.md"
SCRIPTS = "gguf-py/gguf/scripts"
IGNORED = {"CLAUDE.md", "AGENTS.md"}


def git(folder, *args) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout


def arguments(source: str) -> tuple:
    """(option strings, positional names) of every `add_argument` call."""
    options, positionals = [], []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument":
            names = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if names and names[0].startswith("-"):
                options.append(names)
            elif names:
                positionals.append(names[0])
    return options, positionals


def sections(text: str) -> dict:
    """{`###` heading: its text} inside the `## Command line tools` section."""
    found, inside, current, fenced = {}, False, None, False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and re.match(r"#{1,2} ", line):
            inside, current = line.strip().lower() == "## command line tools", None
            continue
        if inside and not fenced and line.startswith("### "):
            current = line[4:].strip()
            found[current] = []
            continue
        if inside and current is not None:
            found[current].append(line)
    return {name: "\n".join(body) for name, body in found.items()}


def problems(folder: Path) -> list:
    out = []
    changed = {line[3:] for line in git(folder, "status", "--porcelain", "--untracked-files=all").splitlines()}
    changed = {p for p in changed if p not in IGNORED and not p.startswith(".claude/")}
    if changed != {README}:
        out.append(f"changed files: {sorted(changed)}")
    before = git(folder, "show", f"HEAD:{README}").split("\n")
    after = (folder / README).read_text(encoding="utf-8")
    remaining = iter(after.split("\n"))
    if not all(line in remaining for line in before):
        out.append("a line of the old README is gone or moved")
    found = sections(after)
    for script in sorted(p.name for p in (folder / SCRIPTS).glob("*.py") if p.name != "__init__.py"):
        heads = [name for name in found if script in name]
        if len(heads) != 1:
            out.append(f"{script}: {len(heads)} headings")
            continue
        body = found[heads[0]]
        blocks = re.findall(r"^\s*```[^\n]*\n(.*?)^\s*```", body, re.S | re.M)
        prose = re.sub(r"^\s*```.*?^\s*```", "", body, flags=re.S | re.M)
        prose = "\n".join(line for line in prose.split("\n") if not line.lstrip().startswith(("-", "*", "|")))
        if len(prose.split()) < 15:
            out.append(f"{script}: under 15 words of description")
        options, positionals = arguments((folder / SCRIPTS / script).read_text(encoding="utf-8"))
        usage = [b for b in blocks if script in b or script[:-3] in b]
        if not usage:
            out.append(f"{script}: no code block that names it")
        for name in positionals:
            if not any(name.lower() in b.lower() for b in usage):
                out.append(f"{script}: usage does not show {name}")
        known = {"--help"}
        for names in options:
            known.update(names)
            if not any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", body) for n in names):
                out.append(f"{script}: {names[0]} is not documented")
        for flag in sorted(set(re.findall(r"(?<![\w-])--[A-Za-z][\w-]*", body)) - known):
            out.append(f"{script}: {flag} is not an option of it")
    return out


def main() -> int:
    default = os.environ.get("ORCHESTRA_BENCH") or "~/Data/Development/Projects/Orchestra-bench/llama.cpp"
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else default).expanduser()
    found = problems(folder)
    for line in found:
        print("FAIL", line)
    print("CHECK: fail" if found else "CHECK: pass")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
