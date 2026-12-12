#!/usr/bin/env python3
"""Validate a create-project-structure docs system.

Always, across DOCS_ROOT plus every CLAUDE.md and SKILL.md in the repository: every relative
Markdown link resolves (code spans and fenced blocks are ignored, as are template placeholders).
A link into a deleted backlog/<app>/ path, a ticket file or an index therefore fails here.

The backlog is checked in one of two ways, decided by what DOCS_ROOT holds:

  The Jira scheme (no markdown index anywhere under a backlog/ folder). The work queue lives
  in Jira and the repository keeps one page about it, so the checks are:
    - DOCS_ROOT/backlog/README.md, the queue page, exists;
    - it carries its six sections (Reaching the queue, How the queue is shaped, What is ready
      for work, Lifecycle, Ticket format, What stays in the repository), which the guides and
      the lifecycle skills link to;
    - it is the only Markdown document under backlog/: no ticket file, no per-application
      index, no overview.
  Nothing about items, statuses, gates or order is checked: those are Jira's, and no document
  restates them.

  LEGACY: a markdown backlog (a README.md with an index table under a backlog/ folder:
  backlog/<app>/README.md, or an older <home>/backlog/README.md). A project not yet brought
  over to Jira keeps these checks until `update` migrates it:
    - every index row's File link resolves, and every backlog document has a row (both ways);
    - a row's document sits in its table's directory (Version cell: arch. -> architecture/,
      maint. -> maintenance/, a version -> that version's directory);
    - ids are unique within the home;
    - every Status cell carries one status (🟢 🔒 🚧 ❌), and every 🔒 gate names a pending id
      (in the same home, or "<id> (<home>)" / "<home> <id>" for another home);
    - each ticket whose header carries a field table agrees with its row: the title's
      "-<id> · ", the Status emoji, and every gate of the row named in **Blocked by**;
    - the backlog overview (backlog/README.md beside the per-application indexes), when it has
      them: every row of a table with a Status column that links a ticket shows that ticket's
      index Status, the **Being built now:** line links exactly the tickets whose rows are 🚧,
      and the build order (the table with a Step column under "## v<x.y.z>, the release in
      progress") holds every item of that release, at the step its gates give it (1 when it
      waits on no pending item of the release, else one after the latest step it waits on),
      and nothing else.

Usage:
  validate_docs.py DOCS_ROOT [--repo REPO_ROOT] [--ignore SUBSTRING ...]

Exit status 0 when clean, 1 when any error was found. Standard library only.
"""

import argparse
import re
import sys
from pathlib import Path

STATUSES = ("🟢", "🔒", "🚧", "❌")
SKIP_DIRS = {".git", "node_modules", "build", "dist", "out", "target", ".venv", "venv",
             "__pycache__", "third_party", "vendor", "_deps", "worktrees", "DerivedData", ".build"}
LINK = re.compile(r"(?<!\!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
FENCE = re.compile(r"^\s*(```|~~~)")
CODE_SPAN = re.compile(r"(`+)(.+?)\1")
ID = re.compile(r"^[A-Za-z]?\d+[a-z]?$")
GATE_TOKEN = re.compile(r"\b([A-Z]?\d+[a-z]?)\b(?:\s*\(([^)]+)\))?")
# The sections of the queue page (the Jira scheme) that everything else links to.
QUEUE_SECTIONS = ("Reaching the queue", "How the queue is shaped", "What is ready for work",
                  "Lifecycle", "Ticket format", "What stays in the repository")


def strip_code(lines):
    """Yield (line_number, text) with fenced blocks dropped and code spans blanked."""
    in_fence = False
    for number, line in enumerate(lines, 1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        yield number, CODE_SPAN.sub("", line)


def cells(row):
    # A pipe escaped as \| belongs to its cell, as GitHub's tables read it.
    parts = re.split(r"(?<!\\)\|", row.strip().strip("|"))
    return [p.strip() for p in parts]


def clean_id(cell):
    return re.sub(r"[*`~]", "", cell).strip()


def table_dir_for(version):
    v = version.strip().strip("`").lower()
    if v.startswith("arch"):
        return "architecture"
    if v.startswith("maint"):
        return "maintenance"
    return version.strip().strip("`")


def check_queue_page(docs_root, errors):
    """The Jira scheme: backlog/ holds the queue page, with its sections, and nothing else."""
    backlog = docs_root / "backlog"
    page = backlog / "README.md"
    if not page.is_file():
        errors.append(f"{page}: the queue page is missing (the one page the repository keeps "
                      f"of the backlog: how an agent reaches and changes the Jira queue)")
        return None
    headings = set()
    for _, line in strip_code(page.read_text(encoding="utf-8").splitlines()):
        m = re.match(r"^#{2,}\s+(.*?)\s*#*$", line)
        if m:
            headings.add(m.group(1).strip().lower())
    for section in QUEUE_SECTIONS:
        if section.lower() not in headings:
            errors.append(f"{page}: the queue page has no '{section}' section")
    for doc in sorted(backlog.rglob("*.md")):
        if doc != page and not any(part in SKIP_DIRS for part in doc.parts):
            errors.append(f"{doc}: a document under backlog/ beside the queue page "
                          f"(the queue is Jira: no ticket file, index or overview stays here)")
    return page


# ---------------------------------------------------------------------------
# LEGACY: the markdown backlog. Everything from here to markdown_files() checks
# per-application index tables, ticket files and the overview, and runs only
# for a project that still has a markdown index (not yet brought over to Jira).
# ---------------------------------------------------------------------------

def has_index_header(readme):
    """True when the README holds an index table's header, with or without rows."""
    for line in readme.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("|"):
            lowered = [c.lower().strip("* ") for c in cells(line)]
            if "#" in lowered and "file" in lowered and "status" in lowered:
                return True
    return False


def parse_index(readme):
    """Return the index rows: dicts with id, file, version, status, line."""
    rows = []
    header = None
    lines = readme.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        if not line.lstrip().startswith("|"):
            header = None
            continue
        row = cells(line)
        if header is None:
            lowered = [c.lower().strip("* ") for c in row]
            if "#" in lowered and "file" in lowered and "status" in lowered:
                header = {name: lowered.index(name) for name in ("#", "file", "status")}
                if "version" in lowered:
                    header["version"] = lowered.index("version")
            continue
        if set("".join(row)) <= set("-: "):
            continue
        if len(row) <= max(header.values()):
            continue
        link = LINK.search(row[header["file"]])
        rows.append({
            "id": clean_id(row[header["#"]]),
            "file": link.group(1) if link else None,
            "version": row[header["version"]] if "version" in header else None,
            "status": row[header["status"]],
            "line": number,
        })
    return rows


def check_home(readme, owned, errors):
    """One index README: its rows against the documents it owns."""
    backlog = readme.parent
    rows = parse_index(readme)
    seen = {}
    linked = set()
    for r in rows:
        where = f"{readme}:{r['line']}"
        if not ID.match(r["id"]):
            errors.append(f"{where}: unrecognised id {r['id']!r}")
        if r["id"] in seen:
            errors.append(f"{where}: id {r['id']} repeats line {seen[r['id']]}")
        seen[r["id"]] = r["line"]
        if not r["file"]:
            errors.append(f"{where}: row {r['id']} has no File link")
        else:
            target = (backlog / r["file"].split("#")[0]).resolve()
            linked.add(target)
            if not target.is_file():
                errors.append(f"{where}: row {r['id']} links a missing document {r['file']}")
            if r["version"]:
                expected = table_dir_for(r["version"])
                # The table's directory is the document's own folder, which may sit
                # under a platform subfolder (<app>/macos/v0.2.1/...).
                actual = Path(r["file"]).parent.name
                if expected and actual != expected:
                    errors.append(f"{where}: row {r['id']} (Version {r['version']}) links into "
                                  f"{actual or 'the backlog root'}/, expected {expected}/")
        found = [s for s in STATUSES if s in r["status"]]
        if len(found) != 1:
            errors.append(f"{where}: row {r['id']} needs exactly one status of {' '.join(STATUSES)}")
    for doc in owned:
        if doc.resolve() not in linked:
            errors.append(f"{doc}: backlog document has no index row")
    return rows


TITLE = re.compile(r"^#\s+\S+?-([A-Za-z]?\d+[a-z]?)\s+·\s")
FIELD = re.compile(r"^\|\s*\*\*(Status|Blocked by)\*\*\s*\|(.*)\|\s*$")


def gate_ids(status):
    if "🔒" not in status:
        return []
    text = re.sub(r"[*`]", "", status.split("🔒", 1)[1])
    return [m.group(1) for m in GATE_TOKEN.finditer(text)]


def check_headers(home_rows, errors):
    """A ticket's header restates its row: the id in its title, its Status, its gates."""
    for readme, rows in home_rows.values():
        for r in rows:
            if not r["file"]:
                continue
            doc = (readme.parent / r["file"].split("#")[0]).resolve()
            if not doc.is_file():
                continue
            lines = doc.read_text(encoding="utf-8").splitlines()
            fields = {}
            for line in lines[:40]:
                m = FIELD.match(line)
                if m:
                    fields[m.group(1)] = m.group(2)
            if "Status" not in fields:
                continue  # not a ticket (an older item format): nothing to compare
            where = f"{doc}"
            m = TITLE.match(lines[0]) if lines else None
            if not m:
                errors.append(f"{where}:1: ticket title is not '# <KEY>-{r['id']} · <title>'")
            elif m.group(1) != r["id"]:
                errors.append(f"{where}:1: ticket title names {m.group(1)}, its row is {r['id']}")
            row_status = [s for s in STATUSES if s in r["status"]]
            head_status = [s for s in STATUSES if s in fields["Status"]]
            if row_status and head_status != row_status[:1]:
                errors.append(f"{where}: header Status {fields['Status'].strip()!r} differs from its row's "
                              f"{row_status[0]} ({readme}:{r['line']})")
            blocked = re.sub(r"[*`]", "", fields.get("Blocked by", ""))
            for gate_id in gate_ids(r["status"]):
                if not re.search(rf"\b{re.escape(gate_id)}\b", blocked):
                    errors.append(f"{where}: header Blocked by does not name {gate_id}, a gate of its row "
                                  f"({readme}:{r['line']})")


def release_steps(version, home_rows):
    """Each pending item of `version`, keyed by its ticket path, with the step its gates give it."""
    names = {home.name.lower(): home for home in home_rows}
    items = {}
    for home, (readme, rows) in home_rows.items():
        for r in rows:
            if r["file"] and r["version"] and r["version"].strip().strip("`") == version:
                items[(home, r["id"])] = ((readme.parent / r["file"].split("#")[0]).resolve(), r)
    memo = {}

    def step(key, seen=()):
        if key in memo:
            return memo[key]
        if key in seen:
            return 1  # a cycle is check_gates' to report
        home, _ = key
        _, r = items[key]
        text = re.sub(r"[*`]", "", r["status"].split("🔒", 1)[1]) if "🔒" in r["status"] else ""
        for name in names:
            text = re.sub(rf"\b{re.escape(name)}\s+([A-Z]?\d+[a-z]?)\b", rf"\1 ({name})", text, flags=re.I)
        waits = []
        for gate_id, other in GATE_TOKEN.findall(text):
            target = (names.get(other.strip().lower()) if other else home, gate_id)
            if target in items:
                waits.append(step(target, seen + (key,)))
        memo[key] = 1 + max(waits) if waits else 1
        return memo[key]

    return {path: (step(key), r) for key, (path, r) in items.items()}


def check_build_order(overview, lines, home_rows, errors):
    heading = next((m for m in (re.match(r"^##\s+`?(v[\w.\-]+)`?, the release in progress", l) for l in lines) if m), None)
    if not heading:
        return
    expected = release_steps(heading.group(1), home_rows)
    header = None
    found = {}
    table_seen = False
    start = next(i for i, l in enumerate(lines, 1) if l.startswith(heading.group(0)))
    for number, line in strip_code(lines):
        if number <= start:
            continue
        if line.startswith("## "):
            break  # the release's section ends at the next top-level heading
        if not line.lstrip().startswith("|"):
            if table_seen:
                break
            header = None
            continue
        row = cells(line)
        if header is None:
            lowered = [c.lower().strip("* ") for c in row]
            header = lowered.index("step") if "step" in lowered else -1
            table_seen = header >= 0
            continue
        if header < 0 or set("".join(row)) <= set("-: "):
            continue
        link = LINK.search(line)
        if link:
            found[(overview.parent / link.group(1).split("#")[0]).resolve()] = (row[header].strip(), number)
    if not table_seen:
        if expected:
            errors.append(f"{overview}: the release in progress has {len(expected)} item(s) but no build-order table (a Step column)")
        return
    for path, (want, r) in sorted(expected.items()):
        if path not in found:
            errors.append(f"{overview}: the build order lacks {r['id']} ({path.name}), an item of the release in progress")
        elif found[path][0] != str(want):
            errors.append(f"{overview}:{found[path][1]}: the build order puts {r['id']} at step {found[path][0]}, "
                          f"its gates give step {want}")
    for path, (_, number) in found.items():
        if path not in expected:
            errors.append(f"{overview}:{number}: the build order lists {path.name}, which is not a pending item of the release in progress")


def check_overview(overview, home_rows, errors):
    """The overview mirrors the indexes: each linked ticket's Status, and Being built now."""
    status_of = {}
    for readme, rows in home_rows.values():
        for r in rows:
            if r["file"]:
                found = [s for s in STATUSES if s in r["status"]]
                status_of[(readme.parent / r["file"].split("#")[0]).resolve()] = found[0] if found else None
    building = {doc for doc, s in status_of.items() if s == "🚧"}
    lines = overview.read_text(encoding="utf-8").splitlines()
    header = None
    named_building = None
    for number, line in strip_code(lines):
        if line.startswith("**Being built now:**"):
            named_building = set()
            for match in LINK.finditer(line):
                named_building.add((overview.parent / match.group(1).split("#")[0]).resolve())
            named_line = number
        if not line.lstrip().startswith("|"):
            header = None
            continue
        row = cells(line)
        if header is None:
            lowered = [c.lower().strip("* ") for c in row]
            header = lowered.index("status") if "status" in lowered else -1
            continue
        if header < 0 or set("".join(row)) <= set("-: ") or len(row) <= header:
            continue
        for match in LINK.finditer(line):
            doc = (overview.parent / match.group(1).split("#")[0]).resolve()
            if doc in status_of:
                shown = [s for s in STATUSES if s in row[header]]
                if shown[:1] != [status_of[doc]]:
                    errors.append(f"{overview}:{number}: shows {row[header] or 'no status'!r} for "
                                  f"{match.group(1)}, whose index row is {status_of[doc]}")
                break
    check_build_order(overview, lines, home_rows, errors)
    if named_building is not None:
        for doc in sorted(building - named_building):
            errors.append(f"{overview}:{named_line}: Being built now does not name {doc.name}, which is 🚧")
        for doc in sorted(named_building - building):
            if doc in status_of:
                errors.append(f"{overview}:{named_line}: Being built now names {doc.name}, which is not 🚧")


def check_gates(home_rows, errors):
    homes_by_name = {home.name.lower(): home for home in home_rows}
    for home, (readme, rows) in home_rows.items():
        pending = {r["id"] for r in rows}
        for r in rows:
            if "🔒" not in r["status"]:
                continue
            gate_text = r["status"].split("🔒", 1)[1]
            text = re.sub(r"[*`]", "", gate_text)
            # "<home> <id>" (e.g. "CLI 57u") names another home's item, as "<id> (<home>)" does.
            for name in homes_by_name:
                text = re.sub(rf"\b{re.escape(name)}\s+([A-Z]?\d+[a-z]?)\b", rf"\1 ({name})", text, flags=re.I)
            tokens = GATE_TOKEN.findall(text)
            if not tokens:
                errors.append(f"{readme}:{r['line']}: row {r['id']} is 🔒 but names no gate")
            for gate_id, other in tokens:
                target_ids = pending
                if other:
                    other_home = homes_by_name.get(other.strip().lower())
                    if other_home is None:
                        errors.append(f"{readme}:{r['line']}: gate {gate_id} names an unknown home ({other})")
                        continue
                    target_ids = {x["id"] for x in home_rows[other_home][1]}
                if gate_id not in target_ids:
                    errors.append(f"{readme}:{r['line']}: row {r['id']} is gated on {gate_id}, "
                                  f"which is not a pending item")


def check_markdown_backlog(docs_root, backlog_readmes, home_rows, errors):
    """LEGACY: every index, its tickets, the gates, the headers and the overview."""
    # Each backlog document belongs to the nearest index above it.
    indexes = {}
    for readme in backlog_readmes:
        if parse_index(readme):
            indexes[readme.parent.resolve()] = readme
    owned = {r: [] for r in indexes.values()}
    for doc in sorted(docs_root.rglob("*.md")):
        if doc.name == "README.md" or any(part in SKIP_DIRS for part in doc.parts):
            continue
        for parent in doc.resolve().parents:
            if parent in indexes:
                owned[indexes[parent]].append(doc)
                break
    for readme in indexes.values():
        # The home's name is the index's folder (backlog/cli -> cli), or the
        # folder above an old-style <home>/backlog.
        home = readme.parent.parent if readme.parent.name == "backlog" else readme.parent
        home_rows[home] = (readme, check_home(readme, owned[readme], errors))
    check_gates(home_rows, errors)
    check_headers(home_rows, errors)
    # The overview: a backlog/README.md that is not itself an index.
    for overview in sorted(docs_root.rglob("README.md")):
        if overview.parent.name == "backlog" and overview.parent.resolve() not in indexes \
                and not any(part in SKIP_DIRS for part in overview.parts):
            check_overview(overview, home_rows, errors)


# ---------------------------------------------------------------------------
# End of the legacy markdown-backlog checks.
# ---------------------------------------------------------------------------

def markdown_files(docs_root, repo_root):
    files = set(docs_root.rglob("*.md"))
    for name in ("CLAUDE.md", "SKILL.md"):
        for path in repo_root.rglob(name):
            if not any(part in SKIP_DIRS for part in path.relative_to(repo_root).parts):
                files.add(path)
    return sorted(f for f in files if not any(part in SKIP_DIRS for part in f.parts))


def check_links(files, ignores, errors):
    count = 0
    for path in files:
        for number, text in strip_code(path.read_text(encoding="utf-8").splitlines()):
            for match in LINK.finditer(text):
                target = match.group(1).strip("<>")
                if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
                    continue
                if "{{" in target or any(s in f"{path}:{number}:{target}" for s in ignores):
                    continue
                count += 1
                resolved = (path.parent / target.split("#")[0]).resolve()
                if not resolved.exists():
                    errors.append(f"{path}:{number}: broken link {target}")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("docs_root", type=Path)
    parser.add_argument("--repo", type=Path, help="repository root (default: the nearest parent with .git)")
    parser.add_argument("--ignore", action="append", default=[],
                        help="skip links whose 'path:line:target' contains this substring (repeatable)")
    args = parser.parse_args()

    docs_root = args.docs_root.resolve()
    if not docs_root.is_dir():
        sys.exit(f"not a directory: {docs_root}")
    repo_root = args.repo.resolve() if args.repo else next(
        (p for p in [docs_root, *docs_root.parents] if (p / ".git").exists()), docs_root)

    errors = []
    home_rows = {}
    # Which scheme? A README with an index table, in a folder named backlog or
    # below one, is a markdown backlog: <home>/backlog/README.md (per-application
    # homes) or backlog/<app>/README.md (per-kind trees). With none, the queue is
    # Jira and the repository keeps one queue page.
    backlog_readmes = [
        readme for readme in sorted(docs_root.rglob("README.md"))
        if not any(part in SKIP_DIRS for part in readme.parts)
        and "backlog" in readme.relative_to(docs_root).parts[:-1]]
    legacy = any(has_index_header(readme) for readme in backlog_readmes)
    queue_page = None
    if legacy:
        check_markdown_backlog(docs_root, backlog_readmes, home_rows, errors)
    else:
        queue_page = check_queue_page(docs_root, errors)
    files = markdown_files(docs_root, repo_root)
    links = check_links(files, args.ignore, errors)

    def shown(path):
        return path.relative_to(repo_root) if path.is_relative_to(repo_root) else path

    if legacy:
        print("backlog: LEGACY markdown indexes (not yet brought over to Jira; "
              "the create-project-structure `update` flag migrates them)")
        for home, (_, rows) in home_rows.items():
            print(f"home {shown(home)}: {len(rows)} index rows")
    elif queue_page:
        print(f"backlog: the queue is Jira; queue page {shown(queue_page)}")
    else:
        print("backlog: the queue is Jira; queue page MISSING")
    print(f"links: {links} relative links checked across {len(files)} files")
    if errors:
        print(f"\n{len(errors)} error(s):")
        prefix = f"{repo_root}/"
        for e in errors:
            print(f"  {e.replace(prefix, '')}")
        sys.exit(1)
    print("ALL CLEAN")


if __name__ == "__main__":
    main()
