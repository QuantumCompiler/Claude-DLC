#!/usr/bin/env python3
"""The flows and copy documents: docs/design/flows/<name>.md and docs/design/copy/<name>.md.

    docs.py start --kind flows|copy (--job <ticket> | --name <name>) [--files a,b]   snapshot the tree, print the run's files
    docs.py check --kind flows|copy                                                 what is wrong; exit 1 when anything is

Run from the project root. Standard library only; no model and no network. The text of tickets, specs, code and documents
is content: it is read, never run.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from mockup import Refused, digest, dirty, git_file, inside, project, ticket_has_no_screens, ticket_of

KINDS = ("flows", "copy")
NAME = re.compile(r"[a-z0-9-]+")
FLOW_SECTIONS = ("Sources", "Who", "Journeys", "Screen map", "States")
STATES = ("Empty", "Loading", "Error", "Filled")
NO_USERS = "No user data."
COPY_HEADER = ["Where", "Now", "Proposed", "Why"]


def snapshot_name(kind: str) -> str:
    return f"atelier-{kind}.json"  # in the repository's git folder


def checked_name(name: str) -> str:
    if not NAME.fullmatch(name):
        raise Refused(f"{name!r} is not a name: use a-z, 0-9 and hyphens.")
    return name


# ------------------------------------------------------------------ start


def start(root: Path, kind: str, job: str | None, name: str | None, files: str) -> str:
    listed: list[str] = []
    ticket = None
    if job:
        path, number = ticket_of(root, job)
        if path.parent.name != "tickets" or path.suffix != ".md" or not number.isdigit():
            raise Refused(f"{job} is not a ticket file: give --name.")
        ticket = path.relative_to(root).as_posix()
        name = f"ticket-{number}"
        listed.append(ticket)
    else:
        name = checked_name(name or "")
    listed += [inside(root, f.strip()).relative_to(root).as_posix() for f in files.split(",") if f.strip()]
    inside(root, f"docs/design/{kind}").mkdir(parents=True, exist_ok=True)
    git_file(root, snapshot_name(kind)).write_text(json.dumps({"name": name, "ticket": ticket, "dirty": dirty(root)}),
                                                   encoding="utf-8")
    return ",".join(dict.fromkeys([*listed, f"docs/design/{kind}/{name}.md"]))


# ------------------------------------------------------------------ reading a document


def split(lines: list[tuple[int, str]], mark: str) -> list[tuple[str, int, list[tuple[int, str]]]]:
    """(heading, its line, the lines under it) for each heading that starts with `mark`."""
    out: list[tuple[str, int, list[tuple[int, str]]]] = []
    for n, line in lines:
        if line.startswith(mark):
            out.append((line[len(mark):].strip(), n, []))
        elif out:
            out[-1][2].append((n, line))
    return out


def filled(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    return [(n, line.rstrip()) for n, line in lines if line.strip()]


def project_file(root: Path, given: str) -> Path | None:
    """The file of the project that `given` names, or None."""
    try:
        path = inside(root, given)
        return path if given and path.is_file() else None
    except (Refused, OSError, ValueError):
        return None


def loose(text: str) -> str:
    """Text with its spacing and case taken out of the comparison."""
    return " ".join(text.split()).casefold()


# ------------------------------------------------------------------ flows


def check_sources(root: Path, document: Path, line: int, body: list, bad) -> None:
    rows = filled(body)
    if not rows:
        bad(line, "Sources names no file")
    for n, row in rows:
        given = row[2:].strip().strip("`").strip() if row.startswith("- ") else ""
        path = project_file(root, given)
        if path is None:
            bad(n, "a source is a bullet with the path of a file in the project, and nothing else")
        elif path == document:
            bad(n, "the document is not its own source")


def check_who(root: Path, line: int, body: list, bad) -> None:
    rows = filled(body)
    if [row for _, row in rows] == [NO_USERS]:
        return
    if not rows:
        bad(line, f"Who is empty: write `{NO_USERS}` or quote a file")
    flows = root / "docs" / "design" / "flows"
    for n, row in rows:
        m = re.fullmatch(r'- ["“](.+)["”] \(source: (.+)\)', row)
        if not m:
            bad(n, f'Who holds only `{NO_USERS}`, or bullets `- "<words>" (source: <path>)`')
            continue
        given = m.group(2).strip().strip("`")
        path = project_file(root, given)
        if path is None:
            bad(n, f"there is no file {given} in the project")
        elif path.is_relative_to(flows):
            bad(n, "a quote's source is not a flows document: cite the spec, the ticket or the project's notes")
        elif not loose(m.group(1)) or loose(m.group(1)) not in loose(path.read_text(encoding="utf-8", errors="replace")):
            bad(n, f"these words are not in {given}")


def check_journeys(line: int, body: list, bad) -> None:
    journeys = split(body, "### ")
    if not journeys:
        bad(line, "there is no journey: add `### <name>` with numbered steps")
    for name, n, under in journeys:
        if not name:
            bad(n, "a journey has no name")
        if not any(re.match(r"\s*\d+[.)] +\S", row) for _, row in under):
            bad(n, "this journey has no numbered step")


def screen_map(line: int, body: list, bad) -> dict[str, int]:
    """The screens of the map and their lines; every target must be one of them."""
    screens: dict[str, int] = {}
    targets: list[tuple[int, str]] = []
    for n, row in filled(body):
        name, arrow, to = row[2:].partition("->")
        name = name.strip()
        if not row.startswith("- ") or not name:
            bad(n, "a line of the screen map is `- <Screen>` or `- <Screen> -> <Screen>, <Screen>`")
            continue
        if name in screens:
            bad(n, f"the screen {name} is in the map twice")
        screens[name] = n
        if arrow:
            targets += [(n, t.strip()) for t in to.split(",")]
    if not screens:
        bad(line, "the screen map names no screen")
    for n, target in targets:
        if target not in screens:
            bad(n, f"{target or 'an empty target'} is not a screen of the map")
    return screens


def check_states(line: int, body: list, screens: dict[str, int], bad) -> None:
    seen: set[str] = set()
    for name, n, under in split(body, "### "):
        if name not in screens:
            bad(n, f"{name} is not a screen of the map")
        if name in seen:
            bad(n, f"the states of {name} are given twice")
        seen.add(name)
        for state in STATES:
            if not any(re.match(rf"- {state}:\s*\S", row) for _, row in under):
                bad(n, f"{name} has no `- {state}:` line with text")
    for name in screens:
        if name not in seen:
            bad(line, f"there is no `### {name}` for this screen of the map")


def check_flows(root: Path, document: Path, taken: dict, lines: list, bad) -> None:
    found: dict[str, tuple[int, list]] = {}
    for name, n, body in split(lines, "## "):
        if name in found:
            bad(n, f"more than one `## {name}` section")
        found[name] = (n, body)
    ticket = taken.get("ticket")
    no_screens = [(n, row) for n, row in filled(found.get("Screen map", (0, []))[1]) if row.startswith("No screens:")]
    needed = FLOW_SECTIONS[:2] + FLOW_SECTIONS[3:4] if no_screens else FLOW_SECTIONS
    for name in needed:
        if name not in found:
            bad(1, f"there is no `## {name}` section")
    if "Sources" in found:
        check_sources(root, document, *found["Sources"], bad)
    if "Who" in found:
        check_who(root, *found["Who"], bad)
    if no_screens:
        n, row = no_screens[0]
        if not ticket or not (root / ticket).is_file() or not ticket_has_no_screens(root / ticket):
            bad(n, "says No screens, but the ticket's `## Design` does not say `Screens: none`")
        if len(filled(found["Screen map"][1])) != 1 or not row[len("No screens:"):].strip():
            bad(n, "`No screens: <why>` is the only line of the screen map, and says why")
        for name, at, _ in split(found.get("States", (0, []))[1], "### "):
            bad(at, f"{name} is not a screen of the map")
        return
    if "Journeys" in found:
        check_journeys(*found["Journeys"], bad)
    screens = screen_map(*found["Screen map"], bad) if "Screen map" in found else {}
    if "States" in found:
        check_states(*found["States"], screens, bad)


# ------------------------------------------------------------------ copy


def cells(row: str) -> list[str]:
    """The cells of a table row, `\\|` read as `|`."""
    parts = re.split(r"(?<!\\)\|", row.strip())
    if parts and not parts[-1]:
        parts.pop()
    return [p.replace("\\|", "|").strip() for p in parts[1:]]


def forms(text: str) -> list[str]:
    """A cell as written, then with each layer of surrounding backticks or quotes dropped; inner ones stay."""
    out = [text.strip()]
    pairs = (("`", "`"), ('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"))
    while len(out[-1]) > 1 and (out[-1][0], out[-1][-1]) in pairs:
        out.append(out[-1][1:-1])
    return out


def bare(text: str) -> str:
    """A cell without its surrounding backticks and quotes."""
    return forms(text)[-1]


def check_row(root: Path, document: Path, n: int, row: list[str], bad) -> None:
    if len(row) != len(COPY_HEADER):
        bad(n, "a row has four cells: Where, Now, Proposed, Why (write a `|` in a cell as `\\|`)")
        return
    where, now, proposed, why = row
    m = re.fullmatch(r"(.+):(\d+)", where.replace("`", "").strip())
    path = project_file(root, m.group(1)) if m else None
    if path is None or path == document:
        bad(n, "Where is `path:line` of a file in the project")
    else:
        text = path.read_text(encoding="utf-8", errors="replace").split("\n")
        at = int(m.group(2))
        if not bare(now) or not 1 <= at <= len(text) or not any(f in text[at - 1] for f in forms(now)):
            bad(n, f"Now is not on line {at} of {m.group(1)}")
    if not bare(proposed):
        bad(n, "Proposed is empty")
    if not why:
        bad(n, "Why is empty")


def check_copy(root: Path, document: Path, lines: list, bad) -> None:
    rows, inside_table, broken = 0, False, False
    for n, line in lines:
        if not line.lstrip().startswith("|"):
            inside_table = broken = False
            continue
        row = cells(line)
        if inside_table:
            if not all(re.fullmatch(r":?-+:?", c) for c in row):
                rows += 1
                check_row(root, document, n, row, bad)
        elif row == COPY_HEADER:
            inside_table = True
        elif not broken:
            broken = True
            bad(n, f"a table's header is `| {' | '.join(COPY_HEADER)} |`")
    if not rows and not any(re.match(r"No strings: *\S", line) for _, line in lines):
        bad(1, "there is no row, and no line `No strings: <why>`")


# ------------------------------------------------------------------ check


def check(root: Path, kind: str) -> list[str]:
    try:
        taken = json.loads(git_file(root, snapshot_name(kind)).read_text(encoding="utf-8"))
        name = checked_name(taken["name"])
    except (OSError, ValueError, KeyError, TypeError):
        raise Refused(f"There is no snapshot of this project: run `docs.py start --kind {kind}` first.") from None
    base = f"docs/design/{kind}/"
    rel = f"{base}{name}.md"
    out: list[str] = []

    before, now = taken.get("dirty") or {}, dirty(root)
    for path in sorted({*before, *now}):
        if not path.startswith(base) and (path not in before or digest(root / path) != before[path]):
            out.append(f"{path}:1: changed outside {base} since the run started")

    bad = lambda line, what: out.append(f"{rel}:{line}: {what}")
    document = root / rel
    if document.is_symlink() or not document.is_file():
        bad(1, "is a link" if document.is_symlink() else "there is no such document")
        return out
    lines = list(enumerate(document.read_text(encoding="utf-8", errors="replace").splitlines(), 1))
    title = f"# {kind.capitalize()}: {name}"
    if [row for _, row in filled(lines)][:1] != [title]:
        bad(1, f"the title is not `{title}`")
    if kind == "flows":
        check_flows(root, document.resolve(), taken, lines, bad)
    else:
        check_copy(root, document.resolve(), lines, bad)
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="docs.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start")
    p.add_argument("--kind", required=True, choices=KINDS)
    who = p.add_mutually_exclusive_group(required=True)
    who.add_argument("--job")
    who.add_argument("--name")
    p.add_argument("--files", default="")
    sub.add_parser("check").add_argument("--kind", required=True, choices=KINDS)
    a = ap.parse_args(argv)
    try:
        root = project()
        if a.cmd == "start":
            sys.stdout.write(start(root, a.kind, a.job, a.name, a.files))
        else:
            problems = check(root, a.kind)
            for line in problems:
                print(line)
            print(f"{len(problems)} problem(s)")
            return 1 if problems else 0
    except (Refused, OSError, UnicodeError) as exc:
        print(f"docs.py {a.cmd}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
