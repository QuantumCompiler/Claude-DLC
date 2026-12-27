#!/usr/bin/env python3
"""Atelier's scripts: the UI gate and the design check. Standard library only, no model calls.

    atelier.py ui-review    as a job pack step: one JSON object on stdin ({"input": {"repo", "base", "job", "files", ...}}),
                            prints {"result": {"findings": [...], "counts": {...}}}
    atelier.py ui-review --repo <dir> [--base <rev>] [--ticket <file>]
                            the same check from a terminal or /atelier:design; prints the result object
    atelier.py design-check [--repo <dir>]
                            checks the design a run just wrote: changed tickets and docs/design files

The gate reads the change (`git diff <base>` plus untracked files) and judges only the lines it adds, against Ink's rules
(docs/ink-design.md) and the ticket's `## Design` section. Levels: critical stops a remote asset (the app's pages are
served with a local-only policy), medium stops a raw colour or font, low only warns. A change that touches no UI file
passes with no findings. It never reads another plugin's code or data folder.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

UI_SUFFIXES = {".css", ".scss", ".tsx", ".jsx", ".html", ".vue", ".svelte"}
SKIP_PARTS = {"node_modules", "vendor", "dist", "build", ".git", "__pycache__", "tests", "test", "fixtures", "gallery"}
TOKEN_FILES = ("Ink/tokens/", "Ink/brands/")  # where the raw values are defined
LEVELS = ("critical", "medium", "low")

HEX = re.compile(r"(?<![\w&/])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b(?!\s*[{,]\s*$)")
FUNC_COLOR = re.compile(r"\b(?:rgb|rgba|hsl|hsla|hwb|lab|lch|oklab|oklch)\(")
FONT = re.compile(r"""font-family\s*:\s*([^;}\n]+)|fontFamily\s*:\s*([^,}\n]+)""")
# Ink's two font tokens (Ink/tokens/tokens.json), taken only as the whole value of a declaration: no fallback, no list.
INK_FONT = r"var\(--ink-font-(?:ui|mono)\)(?:[ \t]*!important)?"
INK_FONT_VALUE = re.compile(rf"""(?:{INK_FONT}|(["'`]){INK_FONT}\1)[ \t]*""")
STYLE_ATTR = re.compile(r"""\bstyle\s*=\s*(["'])(?:(?!\1).)*$""")
REMOTE = re.compile(r"""(?:@import\s+(?:url\()?\s*["']?|url\(\s*["']?|\b(?:src|href)\s*=\s*["'])(https?:)?//""")
RAW_SIZE = re.compile(r"""(?:font-size|fontSize)\s*:\s*["']?\d+(?:\.\d+)?(?:px|rem|em)\b""")
RAW_SPACE = re.compile(r"""(?<![\w-])(?:padding|margin|gap)(?:-[a-z]+)?\s*:\s*[^;}\n]*\b\d+(?:\.\d+)?px\b""")
IMPORTANT = re.compile(r"!important")
NEEDS = ("screens", "ink parts", "states", "checked at")


def git(repo: str, *args: str) -> str:
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {r.stderr.strip()[:300]}")
    return r.stdout


def is_ui(path: str) -> bool:
    p = Path(path)
    if p.suffix.lower() not in UI_SUFFIXES or any(path.startswith(t) for t in TOKEN_FILES):
        return False
    if any(part in SKIP_PARTS for part in p.parts[:-1]) or ".test." in p.name or ".spec." in p.name:
        return False
    return True


def added_lines(repo: str, base: str) -> dict[str, list[tuple[int, str]]]:
    """{path: [(line number, text)]} of the lines the change adds to UI files: tracked changes since `base`
    (committed or not), and every line of an untracked file."""
    out: dict[str, list[tuple[int, str]]] = {}
    path, n = None, 0
    for line in git(repo, "diff", "--unified=0", "--no-color", "--no-ext-diff", base, "--").splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            n = int(m.group(1)) if m else 0
        elif line.startswith("+") and path and is_ui(path):
            out.setdefault(path, []).append((n, line[1:]))
            n += 1
    for path in git(repo, "ls-files", "-o", "--exclude-standard").splitlines():
        if is_ui(path):
            try:
                text = (Path(repo) / path).read_text(errors="replace")
            except OSError:
                continue
            out[path] = list(enumerate(text.splitlines(), 1))
    return out


def finding(level, title, file, line, blurb, fix) -> dict:
    return {"level": level, "title": title, "file": file, "start_line": line, "end_line": line, "blurb": blurb, "fix": fix}


def ink_font(text: str, m: re.Match) -> bool:
    """Whether a font declaration's value is one of Ink's font tokens and ends there, on this line."""
    g = 1 if m.group(1) is not None else 2
    value, after = m.group(g), text[m.end(g):m.end(g) + 1]
    attr = STYLE_ATTR.search(text, 0, m.start())
    if g == 1 and attr:  # in an inline style the value also ends where the attribute does
        value, quote, rest = value.partition(attr.group(1))
        after = quote or after
    return bool(after) and INK_FONT_VALUE.fullmatch(value) is not None


def raw_font_family(text: str) -> bool:
    return any("var(--font" not in (m.group(1) or m.group(2) or "") and not ink_font(text, m) for m in FONT.finditer(text))


def scan_line(path: str, n: int, text: str) -> list[dict]:
    found = []
    if REMOTE.search(text):
        found.append(finding("critical", "remote asset", path, n,
                             "The app's pages are served with a local-only policy and work offline; a remote font, style or script breaks both.",
                             "Use the copy Ink vendors, or a file in the plugin."))
    if HEX.search(text) or FUNC_COLOR.search(text):
        found.append(finding("medium", "raw colour", path, n, "A colour is written as a value, not as an Ink token.",
                             "Use a token: --surface-*, --text*, --accent, --ok, --warn, --bad or a --level-* colour."))
    if raw_font_family(text):
        found.append(finding("medium", "raw font", path, n, "A font family is written as a value, not as an Ink token.",
                             "Use var(--font-ui) for text and var(--font-mono) for code."))
    if RAW_SIZE.search(text):
        found.append(finding("low", "raw font size", path, n, "A font size is a fixed value, not an Ink size.", "Use var(--text-xs) to var(--text-xl)."))
    if RAW_SPACE.search(text):
        found.append(finding("low", "raw spacing", path, n, "A space is a fixed number of pixels, not an Ink step.", "Use var(--space-1) to var(--space-8)."))
    if IMPORTANT.search(text):
        found.append(finding("low", "!important", path, n, "An override with !important fights the cascade the tokens rely on.", "Raise the selector's specificity instead."))
    return found


def design_sections(text: str) -> list[str]:
    """The text under each `## Design` heading of a ticket (or of a quoted `> ## Design`), one string per heading."""
    out, cur = [], None
    for line in text.splitlines():
        bare = line.lstrip("> ").rstrip()
        if re.fullmatch(r"## Design", bare):
            cur = []
            out.append(cur)
        elif re.match(r"##? ", bare):
            cur = None
        elif cur is not None:
            cur.append(bare)
    return ["\n".join(s).strip() for s in out]


def design_problems(text: str) -> list[str]:
    sections = design_sections(text)
    if not sections:
        return ["no `## Design` section"]
    if len(sections) > 1:
        return ["more than one `## Design` section"]
    body = sections[0].lower()
    if not body:
        return ["the `## Design` section has no text"]
    return [f"the `## Design` section has no `{k}` item" for k in NEEDS if k not in body]


def review(repo: str, base: str, job: str = "", ticket: str | None = None) -> dict:
    """The gate's result: {"findings": [...], "counts": {...}, "ui_files": [...]}."""
    lines = added_lines(repo, base)
    findings = [f for path in sorted(lines) for n, t in lines[path] for f in scan_line(path, n, t)]
    if lines:  # a UI change is judged against its ticket's design
        text = job
        if ticket and (Path(repo) / ticket).is_file():
            text = (Path(repo) / ticket).read_text(errors="replace")
        problems = design_problems(text) if text.strip() else ["no `## Design` section"]
        where = ticket or "the job"
        if problems == ["no `## Design` section"]:  # nothing to check against: a warning, not a failure of the code
            findings.append(finding("low", "no design to check against", where, 1, "The ticket or job has no `## Design` section.",
                                    "Write the ticket's design first: /atelier:design, then the ui-spec routine."))
        elif problems:
            findings.append(finding("medium", "the design is incomplete", where, 1, "; ".join(problems) + ".",
                                    "Complete the ticket's `## Design` section with /atelier:design."))
    counts = {lv: sum(1 for f in findings if f["level"] == lv) for lv in LEVELS}
    return {"findings": findings, "counts": counts, "ui_files": sorted(lines)}


def is_ticket(path: str) -> bool:
    return bool(re.search(r"(^|/)tickets/\d+\.md$", path))


def changed_paths(repo: str) -> list[str]:
    changed = git(repo, "diff", "--name-only", "HEAD", "--").splitlines()
    changed += git(repo, "ls-files", "-o", "--exclude-standard").splitlines()
    return sorted(set(changed))


def before_file(repo: str) -> Path:
    return Path(repo) / git(repo, "rev-parse", "--git-path", "atelier-design-before.json").strip()


def design_snapshot(repo: str, job: str) -> int:
    """Before a design step of a flow: the tickets that already differ from HEAD, as they are. The tickets a flow has
    just written or re-prioritised are not this design run's work, so design-check compares with this."""
    tickets = {p: (Path(repo) / p).read_text(errors="replace")
               for p in changed_paths(repo) if is_ticket(p) and (Path(repo) / p).is_file()}
    ticket = os.path.relpath((Path(repo) / job).resolve(), Path(repo).resolve())
    before_file(repo).write_text(json.dumps({"head": git(repo, "rev-parse", "HEAD"), "job": Path(ticket).as_posix(),
                                             "tickets": tickets}))
    return 0


def read_before(repo: str) -> dict:
    """The snapshot of design-snapshot, if it was taken at this HEAD; else {}."""
    try:
        given = json.loads(before_file(repo).read_text())
        return given if given["head"] == git(repo, "rev-parse", "HEAD") else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def design_check(repo: str) -> int:
    """After a design run: each changed ticket still has one complete `## Design` section and nothing else of it changed.
    With a snapshot, a ticket other than the job's that is as it was before the run is not judged."""
    before = read_before(repo)
    earlier = before.get("tickets", {})
    problems = []
    seen = False
    for path in changed_paths(repo):
        if is_ticket(path):
            now = (Path(repo) / path).read_text(errors="replace")
            if path != before.get("job") and earlier.get(path) == now:
                continue
            seen = True
            problems += [f"{path}: {p}" for p in design_problems(now)]
            if path in earlier:
                old = earlier[path]
            else:
                try:
                    old = git(repo, "show", f"HEAD:{path}")
                except SystemExit:
                    continue  # a new ticket file: nothing to compare
            keep = lambda t: re.sub(r"(?ms)^(> )?## Design\s*$.*?(?=^(> )?##? |\Z)", "", t).strip()
            if keep(old) != keep(now):
                problems.append(f"{path}: something outside `## Design` changed; the ticket's other parts are not Atelier's")
        elif path.startswith("docs/design/"):
            seen = True
        elif path.startswith(("docs/queue/", "tickets/")):
            continue
    if not seen:
        problems.append("no ticket or docs/design file was changed")
    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="atelier.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ui = sub.add_parser("ui-review")
    ui.add_argument("--repo")
    ui.add_argument("--base", default="HEAD")
    ui.add_argument("--ticket")
    dc = sub.add_parser("design-check")
    dc.add_argument("--repo", default=".")
    ds = sub.add_parser("design-snapshot")
    ds.add_argument("--repo", default=".")
    ds.add_argument("--job", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "design-snapshot":
        return design_snapshot(a.repo, a.job)
    if a.cmd == "design-check":
        return design_check(a.repo)
    if a.repo:
        print(json.dumps(review(a.repo, a.base, ticket=a.ticket), indent=2))
        return 0
    try:
        want = (json.loads(sys.stdin.read() or "{}").get("input")) or {}
    except json.JSONDecodeError:
        raise SystemExit("ui-review: stdin is not one JSON object")
    if not want.get("repo") or not want.get("base"):
        raise SystemExit("ui-review: the input needs repo and base")
    print(json.dumps({"result": review(want["repo"], want["base"], str(want.get("job") or ""), want.get("ticket"))}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
