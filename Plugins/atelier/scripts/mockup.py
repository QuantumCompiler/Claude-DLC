#!/usr/bin/env python3
"""Mockups: two or three directions for a ticket's screen, as standalone HTML files in docs/design/<n>/.

    mockup.py start --job <ticket> [--files a,b] [--three]   copy Ink's styles, start the README, snapshot the tree
    mockup.py build --job <ticket>                           the self-contained copies to open, in dist/
    mockup.py check [--dir <folder>]                         what is wrong with the directions; exit 1 when anything is
    mockup.py options [--job <ticket>]                       the choices, one per line
    mockup.py show --job <ticket>                            the question to ask
    mockup.py record --job <ticket> --answer <A|B|C|continue> [--why text]

Run from the project root. Standard library only; no model and no network. The text of tickets, READMEs and HTML files
is content: it is read, never run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
SOURCES = {"tokens.css": "vendor/ink/tokens/tokens.css", "base.css": "vendor/ink/react/base.css",
           "kit.css": "assets/mockup/kit.css"}
VENDOR = ("tokens.css", "base.css", "theme.css", "kit.css")  # everything a direction's vendor/ink/ holds
SHEETS = tuple(f"vendor/ink/{n}" for n in VENDOR)
SNAPSHOT = "atelier-mockups.json"          # in the repository's git folder
DESIGN_BEFORE = "atelier-design-before.json"  # atelier.py's own; stale once the mockups start
STATES = ("empty", "loading", "error", "filled")
LETTERS = ("a", "b", "c")
NO_SCREENS = re.compile(r"No screens: \S.*")

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr", "param"}
BANNED = {"script", "iframe", "object", "embed", "base", "frame", "font", "portal"}
URL_ATTRS = {"href", "src", "srcset", "poster", "action", "formaction", "data", "cite", "background", "xlink:href",
             "ping", "longdesc", "manifest", "codebase", "icon"}
PAINT_ATTRS = {"fill", "stroke", "stop-color", "color", "flood-color", "lighting-color", "bgcolor"}
SIZE_ATTRS = {"width", "height", "font-size", "stroke-width", "size"}
# SVG attributes whose value may hold a url(): the presentation attributes, and what an animation sets them to
CSS_URL_ATTRS = {"fill", "stroke", "filter", "mask", "clip-path", "marker", "marker-start", "marker-mid", "marker-end",
                 "cursor", "to", "from", "by", "values"}
OUTSIDE_URL = r"url\((?!\s*[\"']?#)"  # any url() but url(#id)
FONT_PROPS = {"font-family", "font-size", "font-weight", "font"}

NAMED_COLOURS = """aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown
burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod
darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen
darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue
firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew
hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan
lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray
lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid
mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream
mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid palegoldenrod palegreen
paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple rebeccapurple red rosybrown royalblue
saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen
steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen""".split()
COLOUR = re.compile(r"#[0-9a-f]{3,8}\b|(?<![\w-])(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(|(?<![\w-])(?:"
                    + "|".join(NAMED_COLOURS) + r")(?![\w-])", re.I)
SIZE = re.compile(r"(?<![\w.#])[+-]?(\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?(?:px|rem|em|pt|pc|cm|mm|in|ch|ex|q)(?![\w%-])",
                  re.I)


class Refused(Exception):
    """Said on stderr; exit 1, and nothing was written."""


# ------------------------------------------------------------------ the project


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise Refused(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def project() -> Path:
    return Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip()).resolve()


def inside(root: Path, path: str | Path) -> Path:
    """`path` of the project, refused when it (or what a link in it points at) is outside."""
    p = (root / path).resolve()
    if not p.is_relative_to(root):
        raise Refused(f"{path} is outside the project.")
    return p


def ticket_of(root: Path, job: str) -> tuple[Path, str]:
    """(the job file, its number or name)."""
    path = inside(root, job)
    if not path.is_file():
        raise Refused(f"There is no job file {job}.")
    if path.parent.name == "tickets" and path.suffix == ".md" and path.stem.isdigit():
        return path, path.stem
    name = re.sub(r"[^a-z0-9-]+", "-", path.stem.lower()).strip("-")
    if not name:
        raise Refused(f"The job file {job} has no name to make a folder of.")
    return path, name


def title_of(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    front = re.match(r"---\n(.*?)\n---\n", text, re.S)
    m = re.search(r"(?m)^title:[ \t]*(.+)$", front.group(1)) if front else None
    m = m or re.search(r"(?m)^# (.+)$", text)
    return one_line(m.group(1).strip().strip("\"'")) if m else path.stem


def one_line(text: str) -> str:
    return " ".join(text.split())


def digest(p: Path) -> str | None:
    try:
        if p.is_symlink():
            return "link:" + os.readlink(p)
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return None


def dirty(root: Path) -> dict[str, str | None]:
    """Every path that differs from HEAD (both names of a rename) and a hash of what it holds now."""
    items = git(root, "status", "--porcelain", "-z", "--untracked-files=all").split("\0")
    out: dict[str, str | None] = {}
    i = 0
    while i < len(items):
        item = items[i]
        i += 1
        if len(item) < 4:
            continue
        paths = [item[3:]]
        if "R" in item[:2] or "C" in item[:2]:
            paths.append(items[i])  # the old name
            i += 1
        for path in paths:
            out[path] = digest(root / path)
    return out


def git_file(root: Path, name: str) -> Path:
    return root / git(root, "rev-parse", "--git-path", name).strip()


def snapshot(root: Path) -> dict | None:
    try:
        given = json.loads(git_file(root, SNAPSHOT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return given if isinstance(given, dict) and isinstance(given.get("folder"), str) else None


# ------------------------------------------------------------------ the styles and the README


def css_block(text: str, selector: str) -> list[tuple[str, str]]:
    m = re.search(r"(?m)^" + re.escape(selector) + r"\s*\{([^{}]*)\}", text)
    if not m:
        raise Refused(f"tokens.css has no `{selector}` block.")
    return [(k.strip(), v.strip()) for k, sep, v in (d.partition(":") for d in m.group(1).split(";")) if sep]


def theme_css(tokens: str) -> str:
    """The page's Light and Dark switch: it wins over the system's setting."""
    text = re.sub(r"/\*.*?\*/", "", tokens, flags=re.S)
    light = dict(css_block(text, ":root"))
    dark = css_block(text, ':root[data-theme="dark"]')
    rows = [(k, light[k]) for k, _ in dark if k.startswith("--") and k in light]
    block = lambda theme, decls: (f":root:has(#theme-{theme}:checked) {{\n"
                                  + "".join(f"  {k}: {v};\n" for k, v in decls) + "}\n")
    return ("/* Generated by Atelier's mockup.py from tokens.css: do not edit. */\n"
            + block("light", [*rows, ("color-scheme", "light")]) + block("dark", dark))


def vendor_files() -> dict[str, bytes]:
    """What `start` writes into vendor/ink/."""
    out = {name: (PLUGIN / source).read_bytes() for name, source in SOURCES.items()}
    out["theme.css"] = theme_css(out["tokens.css"].decode("utf-8")).encode("utf-8")
    return out


def section(letter: str) -> str:
    return (f"## {letter}: <name of direction {letter}>\n"
            "For: <one sentence: who or what moment this direction serves best>\n"
            "Differs: <one line: how it differs from the others>\n")


def read_readme(folder: Path) -> str:
    try:
        return (folder / "README.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def sections(readme: str) -> dict[str, dict]:
    """The README's directions by letter: {"name", "For", "Differs", "line", "body"}."""
    out: dict[str, dict] = {}
    current = None
    for n, line in enumerate(readme.splitlines(), 1):
        head = re.match(r"## ([ABC]):(.*)$", line.rstrip())
        if head:
            current = out[head.group(1)] = {"name": head.group(2).strip(), "For": "", "Differs": "", "line": n,
                                            "body": [line]}
        elif line.startswith("## "):
            current = None
        elif current is not None:
            current["body"].append(line)
            field = re.match(r"(For|Differs):(.*)$", line)
            if field:
                current[field.group(1)] = field.group(2).strip()
    return out


def says_no_screens(readme: str) -> bool:
    lines = [x.rstrip() for x in readme.splitlines() if x.strip()]
    return len(lines) > 1 and lines[0].startswith("# ") and bool(NO_SCREENS.fullmatch(lines[1]))


def design_headings(lines: list[str]) -> list[tuple[int, int]]:
    """(first line, line after the last) of each `## Design` section, as atelier.py reads them."""
    out, start = [], None
    for i, line in enumerate(lines):
        bare = line.lstrip("> ").rstrip()
        if re.match(r"##? ", bare):
            if start is not None:
                out.append((start, i))
                start = None
            if bare == "## Design":
                start = i
    if start is not None:
        out.append((start, len(lines)))
    return out


def ticket_has_no_screens(ticket: Path) -> bool:
    lines = ticket.read_text(encoding="utf-8", errors="replace").splitlines()
    body = "\n".join(x.lstrip("> ") for a, b in design_headings(lines) for x in lines[a + 1:b])
    return bool(re.search(r"(?im)screens\**[ \t]*:\**[ \t]*none\**[ \t]*(?=$|[.;,(—–]|-(?!\w))", body))


# ------------------------------------------------------------------ start


def start(root: Path, job: str, files: str, three: bool) -> str:
    ticket, n = ticket_of(root, job)
    folder = inside(root, f"docs/design/{n}")
    vendor = inside(root, f"docs/design/{n}/vendor/ink")
    readme = folder / "README.md"
    old = read_readme(folder)
    three = (three or "C" in sections(old)
             or any(Path(f.strip()).name == "direction-c.html" for f in files.split(",") if f.strip()))
    letters = LETTERS if three else LETTERS[:2]
    given = vendor_files()
    vendor.mkdir(parents=True, exist_ok=True)
    for name, data in given.items():
        target = vendor / name
        if target.is_symlink():
            target.unlink()
        target.write_bytes(data)
    if readme.is_symlink():
        raise Refused(f"docs/design/{n}/README.md is a link.")
    if not readme.is_file():
        head = f"# Mockups for ticket {n}: {title_of(ticket)}\n"
        readme.write_text("\n".join([head, *(section(x.upper()) for x in letters)]), encoding="utf-8")
    elif three and "C" not in sections(old) and not says_no_screens(old):
        readme.write_text(old.rstrip("\n") + "\n\n" + section("C"), encoding="utf-8")
    base = f"docs/design/{n}"
    rel = ticket.relative_to(root).as_posix()
    git_file(root, DESIGN_BEFORE).unlink(missing_ok=True)
    git_file(root, SNAPSHOT).write_text(json.dumps({"folder": base, "ticket": rel, "directions": list(letters),
                                                    "dirty": dirty(root)}), encoding="utf-8")
    flows = f"docs/design/flows/ticket-{n}.md"  # the drafter reads it when the flows were written
    return ",".join([rel, *([flows] if (root / flows).is_file() else []), f"{base}/README.md",
                     *(f"{base}/direction-{x}.html" for x in letters),
                     f"{base}/vendor/ink/kit.css", f"{base}/vendor/ink/tokens.css"])


# ------------------------------------------------------------------ build: the files to open

# A local page opened in the browser pane loads no other file, so the copy to open carries its styles inside it. It is
# built output, in dist/; the direction file beside it stays the source, and is what is checked.
LINK = re.compile(r"<link\b[^>]*?href\s*=\s*[\"'](?:\./)?(vendor/ink/(?:tokens|base|theme|kit)\.css)[\"'][^>]*>", re.I)


def standalone(source: str, sheets: dict[str, bytes]) -> str:
    def inline(m: re.Match) -> str:
        css = sheets[m.group(1).rsplit("/", 1)[1]].decode("utf-8")
        return f"<style>\n{css.rstrip()}\n</style>"
    return LINK.sub(inline, source)


def build(root: Path, job: str) -> list[str]:
    _, n, folder = folder_of(root, job)
    dist = inside(root, f"docs/design/{n}/dist")
    if (folder / "dist").is_symlink():
        raise Refused(f"docs/design/{n}/dist is a link.")
    sheets, out = vendor_files(), []
    for p in sorted(folder.glob("direction-*.html")):
        dist.mkdir(exist_ok=True)
        target = dist / p.name
        if target.is_symlink():
            target.unlink()
        target.write_text(standalone(p.read_text(encoding="utf-8", errors="replace"), sheets), encoding="utf-8")
        out.append(f"docs/design/{n}/dist/{p.name}")
    return out


# ------------------------------------------------------------------ check: one HTML file


def unescape_css(text: str) -> str:
    def one(m: re.Match) -> str:
        if m.group(1):
            code = int(m.group(1), 16)
            return chr(code) if 0 < code <= 0x10FFFF else "?"
        return m.group(2)
    return re.sub(r"\\(?:([0-9a-fA-F]{1,6})\s?|(.))", one, text)


def declarations(css: str, line: int) -> list[tuple[int, str, str]]:
    """(line, property, value) of every declaration. What stands before a `{` (a selector, an @media or @container
    condition) is not one."""
    out, buf, depth, quote, begun = [], "", 0, "", line
    for ch in css + ";":
        if ch == "\n":
            line += 1
        if not buf.strip():
            begun = line
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch in "{;}" and not depth:
            prop, sep, value = buf.partition(":")
            if ch != "{" and sep:
                name = prop.strip()
                out.append((begun, name if name.startswith("--") else name.lower(), value.strip()))
            buf = ""
            continue
        buf += ch
    return out


def plain(value: str) -> str:
    """A CSS value without what cannot be a colour or a size: strings, url(#id) and the names of variables."""
    value = re.sub(r"url\(\s*[\"']?#[^)]*\)", " ", value, flags=re.I)
    value = re.sub(r"\"[^\"]*\"|'[^']*'", " ", value)
    return re.sub(r"--[\w-]+", " ", value)


def css_problems(css: str, line: int, block: bool) -> list[tuple[int, str]]:
    """The problems of a <style> block, or (block False) of a style attribute."""
    css = unescape_css(re.sub(r"/\*.*?(\*/|\Z)", lambda m: "\n" * m.group().count("\n") or " ", css, flags=re.S))
    out = []
    for pattern, what in ((r"@import", "@import loads a file"), (r"https?:|//", "CSS loads from outside"),
                          (OUTSIDE_URL, "url() other than url(#id)"),
                          (r"image-set\(", "image-set() loads a file")):
        out += [(line + css.count("\n", 0, m.start()), what) for m in re.finditer(pattern, css, re.I)]
    for n, prop, value in declarations(css, line if block else 1):
        n = n if block else line
        bare = plain(value)
        if COLOUR.search(bare):
            out.append((n, f"raw colour in `{prop}`: {one_line(value)}"))
        if any(float(m.group(1)) for m in SIZE.finditer(bare)):
            out.append((n, f"raw size in `{prop}`: {one_line(value)}"))
        if prop in FONT_PROPS:
            rest = re.sub(r"!\s*important", "", value, flags=re.I).strip()
            if rest.lower() != "inherit" and (re.sub(r"var\(\s*--ink-[\w-]+\s*\)|[\s,/]", "", rest)
                                              or "var(" not in rest):
                out.append((n, f"raw font in `{prop}`: {one_line(value)}"))
    return out


class Page(HTMLParser):
    """What one direction file holds."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.problems: list[tuple[int, str]] = []
        self.stack: list[dict] = []
        self.states: list[dict] = []
        self.links: list[tuple[int, str | None]] = []  # every <a> and <area>: (line, href)
        self.ids: dict[str, int] = {}
        self.sheets: set[str] = set()
        self.inputs: set[str] = set()
        self.shape: list[tuple] = []
        self.styles: list[tuple[int, str]] = []
        self.menu: list[dict] = []  # the items of the app's own menu: .ink-side[data-frame="app"] .ink-item
        self.heads: list[dict] = []  # table column headings
        self.framed = False
        self.doctype = self.lang = self.viewport = False
        self.title = ""

    def bad(self, what: str) -> None:
        self.problems.append((self.getpos()[0], what))

    def handle_decl(self, decl):
        self.doctype = self.doctype or decl.strip().lower() == "doctype html"

    def handle_starttag(self, tag, attrs):
        line = self.getpos()[0]
        first = {k: v or "" for k, v in reversed(attrs)}  # a browser keeps the first of a repeated attribute
        classes = first.get("class", "").split()
        self.shape.append((tag, tuple(sorted(classes))))
        if tag in BANNED:
            self.bad(f"<{tag}> is not allowed")
        if tag == "html":
            self.lang = bool(first.get("lang", "").strip())
        if tag == "meta":
            if "http-equiv" in first:
                self.bad("meta http-equiv is not allowed")
            self.viewport = self.viewport or (first.get("name", "").lower() == "viewport" and bool(first.get("content")))
        if tag == "link":
            href = first.get("href", "").removeprefix("./")
            if first.get("rel", "").lower() == "stylesheet" and href in SHEETS:
                self.sheets.add(href)
            else:
                self.bad(f"a <link> other than the four stylesheets: {href or '(no href)'}")
        if tag == "input":
            self.inputs.add(first.get("id", ""))
        if tag in ("a", "area"):
            self.links.append((line, first.get("href") if "href" in first else first.get("xlink:href")))
        if "id" in first:
            if first["id"] in self.ids:
                self.bad(f"the id {first['id']!r} is used twice")
            self.ids.setdefault(first["id"], line)
        for name, value in attrs:
            self.attribute(tag, name, value or "", line)
        above = [n["tag"] for n in self.stack]
        if "ink-badge" in classes and "details" in above and "td" in above:
            self.bad("a badge inside a <details> in a table cell: a status is shown in the row at every width")
        node = {"tag": tag, "classes": classes, "state": None, "text": None,
                "frame": "ink-side" in classes and first.get("data-frame") == "app"}
        self.framed = self.framed or node["frame"]
        if tag == "th" or ("ink-item" in classes and any(n.get("frame") for n in self.stack)):
            node["text"] = {"line": line, "words": ""}
            (self.heads if tag == "th" else self.menu).append(node["text"])
        if "data-state" in first:
            node["state"] = {"state": first["data-state"], "id": first.get("id", ""), "line": line, "said": False,
                             "inside": any("mk-states" in n["classes"] for n in self.stack)}
            self.states.append(node["state"])
        if first.get("aria-label", "").strip():
            for n in [*self.stack, node]:
                if n["state"]:
                    n["state"]["said"] = True
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        current = self.stack[-1]["tag"] if self.stack else ""
        if current == "style":
            self.styles.append((self.getpos()[0], data))
            return
        if current == "title":
            self.title += data.strip()
        if data.strip():
            for n in self.stack:
                # a heading is all its words; a menu item is its first, before any count
                if n["text"] is not None and (n["tag"] == "th" or not n["text"]["words"]):
                    n["text"]["words"] += f" {data}"
                if n["state"]:
                    n["state"]["said"] = True

    def attribute(self, tag: str, name: str, value: str, line: int) -> None:
        if name.startswith("on"):
            self.problems.append((line, f"the event attribute `{name}` is not allowed"))
        if name in ("action", "formaction"):
            self.problems.append((line, f"`{name}` sends a form; it is not allowed"))
        if name == "face":
            self.problems.append((line, "a `face` attribute is a raw font"))
        if name in URL_ATTRS:
            url = re.sub(r"[\x00-\x20]", "", value).lower()
            if name in ("src", "poster") and not url.startswith("data:"):
                self.problems.append((line, f"`{name}` loads a file: only a data: URL is allowed"))
            elif name == "srcset":
                parts = [p for p in re.sub(r"(\d[wx]),", r"\1 ", value).split()
                         if not re.fullmatch(r"\d+(\.\d+)?[wx],?", p)]
                if not parts or not all(p.lower().startswith("data:") for p in parts):
                    self.problems.append((line, "`srcset` loads a file: only data: URLs are allowed"))
            elif not url.startswith("data:") and (re.search(r"https?:", url) or url.startswith(("//", "\\"))):
                self.problems.append((line, f"`{name}` loads from outside: {one_line(value)}"))
            elif name in ("href", "xlink:href") and tag not in ("a", "area", "link") and not url.startswith("#"):
                self.problems.append((line, f"`{name}` of <{tag}> loads a file"))
        if name == "style":
            self.problems += css_problems(value, line, block=False)
        if name in CSS_URL_ATTRS and re.search(OUTSIDE_URL, unescape_css(value), re.I):
            self.problems.append((line, f"url() other than url(#id) in the attribute `{name}`: {one_line(value)}"))
        if name in PAINT_ATTRS and COLOUR.search(plain(value)):
            self.problems.append((line, f"raw colour in the attribute `{name}`: {one_line(value)}"))
        if name in SIZE_ATTRS:
            number = re.match(r"\s*[+-]?(\d+(?:\.\d*)?|\.\d+)", value)
            if number and float(number.group(1)) and not value.strip().endswith("%"):
                self.problems.append((line, f"raw size in the attribute `{name}`: {one_line(value)}"))


def parse(path: Path) -> tuple[Page, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    page = Page()
    page.feed(text)
    page.close()
    return page, text


def page_problems(page: Page, text: str) -> list[tuple[int, str]]:
    out = list(page.problems)
    for line, css in page.styles:
        out += css_problems(css, line, block=True)
    if len(re.findall(r"<style\b", text, re.I)) != len(re.findall(r"</style\b", text, re.I)):
        out.append((1, "a <style> is not closed"))
    for ok, what in ((page.doctype, "no <!doctype html>"), (page.lang, "no <html lang>"),
                     (page.viewport, "no viewport meta"), (page.title, "no <title>")):
        if not ok:
            out.append((1, what))
    out += [(1, f"the stylesheet {s} is not linked") for s in SHEETS if s not in page.sheets]
    hrefs = {(h or "").strip() for _, h in page.links}
    for state in STATES:
        mine = [s for s in page.states if s["state"] == state and s["inside"]
                and (s["id"] == state or s["id"].endswith(f"-{state}"))]
        if not mine:
            out.append((1, f"no element inside .mk-states with data-state=\"{state}\" and the id {state}"
                           f" (or <screen>-{state})"))
        for s in mine:
            if not s["said"]:
                out.append((s["line"], f"the {state} state has no text and no aria-label"))
            if f"#{s['id']}" not in hrefs:
                out.append((s["line"], f"no link leads to the state #{s['id']}"))
    out += [(1, f"no <input id=\"theme-{t}\">") for t in ("light", "dark") if f"theme-{t}" not in page.inputs]
    for line, href in page.links:
        why = dead_link(page, href)
        if why:
            out.append((line, f"dead link: {why}"))
    return out


def listed_names(ticket: Path, label: str) -> set[str]:
    """The names on the `<label>: a, b` lines of the ticket's `## Design`; empty when it has none."""
    lines = ticket.read_text(encoding="utf-8", errors="replace").splitlines()
    body = [x.lstrip("> ") for a, b in design_headings(lines) for x in lines[a + 1:b]]
    found = [m.group(1) for x in body
             if (m := re.match(rf"\s*(?:[-*] )?\**{label}\**:\**\s*(.+)", x))]
    return {name(n) for row in found for n in row.split(",") if name(n)}


def name(text: str) -> str:
    """A menu item's or column's name as compared: no backticks, stars, final stop, extra spaces or case."""
    return " ".join(re.sub(r"[`*]", "", text).split()).rstrip(".").casefold()


def design_problems(page: Page, menu: set[str], columns: set[str]) -> list[tuple[int, str]]:
    """What a direction draws that the design's `Menu:` and `Columns:` lines do not give."""
    out = []
    if menu:
        if not page.framed:
            out.append((1, "the design lists the app's `Menu:`; draw it as <aside class=\"ink-side\" data-frame=\"app\">"))
        out += [(i["line"], f"the menu item {one_line(i['words'])!r} is not in the design's `Menu:`")
                for i in page.menu if name(i["words"]) not in menu]
    if columns:
        out += [(h["line"], f"the column {one_line(h['words'])!r} is not in a `Columns:` line of the design")
                for h in page.heads if name(h["words"]) and name(h["words"]) not in columns]
    return out


def dead_link(page: Page, href: str | None) -> str:
    """A link leads to an element of its own page: the browser pane opens one file, so nothing else can be followed."""
    href = (href or "").strip()
    if href in ("", "#"):
        return "a link that goes nowhere"
    if not href.startswith("#"):
        return f"{one_line(href)} leads out of the page; link to an id in it"
    return "" if href[1:] in page.ids else f"there is no element with the id of {href}"


# ------------------------------------------------------------------ check


def check(root: Path, given: str | None) -> list[str]:
    taken = snapshot(root)
    if taken is None and not given:
        raise Refused("There is no snapshot of this project: run `mockup.py start` first.")
    folder = inside(root, given or taken["folder"])
    base = folder.relative_to(root).as_posix()
    out: list[str] = []
    bad = lambda path, line, what: out.append(f"{path}:{line}: {what}")

    if taken is None:
        bad(base, 1, "there is no snapshot, so what changed outside docs/design/ cannot be told: run `mockup.py start`")
    else:
        before, now = taken.get("dirty") or {}, dirty(root)
        for path in sorted({*before, *now}):
            if path.startswith("docs/design/"):
                continue
            if (digest(root / path) != before[path]) if path in before else True:
                bad(path, 1, "changed outside docs/design/ since the mockups started")

    vendor, wanted = folder / "vendor" / "ink", vendor_files()
    if vendor.is_symlink() or (folder / "vendor").is_symlink():
        bad(f"{base}/vendor/ink", 1, "is a link")
    found = {p.name: p for p in vendor.iterdir()} if vendor.is_dir() else {}
    for name in sorted({*found, *wanted}):
        p = found.get(name)
        what = ("is not a file `start` writes" if name not in wanted
                else "is missing" if p is None
                else "differs from what `start` writes; nobody edits it"
                if p.is_symlink() or not p.is_file() or p.read_bytes() != wanted[name] else "")
        if what:
            bad(f"{base}/vendor/ink/{name}", 1, what)

    readme = read_readme(folder)
    readme_path = f"{base}/README.md"
    pages = sorted(folder.glob("direction-*.html"))
    if not readme:
        bad(readme_path, 1, "there is no README.md")
    if says_no_screens(readme):
        ticket = taken.get("ticket") if taken and taken.get("folder") == base else None
        if not ticket or not (root / ticket).is_file() or not ticket_has_no_screens(root / ticket):
            bad(readme_path, 1, "says No screens, but the ticket's `## Design` does not say `Screens: none`")
        for p in pages:
            bad(f"{base}/{p.name}", 1, "a direction file, though the README says there are no screens")
        return out

    named = sections(readme)
    files = {p.name for p in pages}
    for letter, s in sorted(named.items()):
        if f"direction-{letter.lower()}.html" not in files:
            bad(readme_path, s["line"], f"names direction {letter}, which has no file")
        if any(re.search(r"<[^<>\n]+>", x) for x in s["body"]):
            bad(readme_path, s["line"], f"the section of {letter} still holds a <...> placeholder")
        if not s["name"]:
            bad(readme_path, s["line"], f"the section of {letter} has no name")
        for field in ("For", "Differs"):
            if not s[field]:
                bad(readme_path, s["line"], f"the section of {letter} has no `{field}:` line")
    if readme and (len(named) < 2 or len(pages) < 2):
        bad(readme_path, 1, "fewer than two directions")

    dist = folder / "dist"
    if dist.is_symlink():
        bad(f"{base}/dist", 1, "is a link")
    for p in sorted(dist.iterdir()) if dist.is_dir() else []:
        source = folder / p.name
        if (p.is_symlink() or not p.is_file() or source not in pages
                or p.read_bytes() != standalone(source.read_text(encoding="utf-8", errors="replace"), wanted).encode()):
            bad(f"{base}/dist/{p.name}", 1, "is not what `build` makes of its direction file; run `mockup.py build`")

    ticket = taken.get("ticket") if taken and taken.get("folder") == base else None
    design = (root / ticket) if ticket and (root / ticket).is_file() else None
    menu, columns = (listed_names(design, "Menu"), listed_names(design, "Columns")) if design else (set(), set())
    shapes: dict[tuple, str] = {}
    for p in pages:
        rel = f"{base}/{p.name}"
        m = re.fullmatch(r"direction-([abc])\.html", p.name)
        if not m or m.group(1).upper() not in named:
            bad(rel, 1, "the README does not name this direction")
        if p.is_symlink() or not p.is_file():
            bad(rel, 1, "is not a plain file")
            continue
        page, text = parse(p)
        for line, what in sorted(set(page_problems(page, text) + design_problems(page, menu, columns))):
            bad(rel, line, what)
        other = shapes.setdefault(tuple(page.shape), p.name)
        if other != p.name:
            bad(rel, 1, f"has the same tags and classes as {other}: a direction is not a copy of another")
    return out


# ------------------------------------------------------------------ options, show, record


def folder_of(root: Path, job: str | None) -> tuple[Path, str, Path]:
    """(the ticket, its number or name, the mockups folder), from --job or else the snapshot."""
    if not job:
        taken = snapshot(root)
        if taken is None:
            raise Refused("There is no snapshot of this project: give --job <ticket>.")
        job = str(taken.get("ticket", ""))
    ticket, n = ticket_of(root, job)
    return ticket, n, inside(root, f"docs/design/{n}")


def chosen_from(root: Path, job: str | None) -> tuple[Path, str, dict[str, dict]]:
    """(the ticket, its number or name, the README's directions); no directions for a ticket with no screens."""
    ticket, n, folder = folder_of(root, job)
    readme = read_readme(folder)
    if not readme:
        raise Refused(f"There is no docs/design/{n}/README.md: make the mockups first.")
    if says_no_screens(readme) and ticket_has_no_screens(ticket):
        return ticket, n, {}
    named = sections(readme)
    for letter in named:
        if not (folder / f"direction-{letter.lower()}.html").is_file():
            raise Refused(f"Direction {letter} has no file in docs/design/{n}/.")
    if len(named) < 2:
        raise Refused(f"docs/design/{n}/README.md names fewer than two directions.")
    return ticket, n, dict(sorted(named.items()))


def options(root: Path, job: str | None) -> list[str]:
    named = chosen_from(root, job)[2]
    return list(named) or ["continue", "stop"]


def show(root: Path, job: str) -> str:
    ticket, n, named = chosen_from(root, job)
    head = f"Ticket {n}: {title_of(ticket)}"
    if not named:
        return (f"{head}\nThis ticket has no screen, so there is nothing to choose. Answer continue, or stop to end "
                "here; the files are kept.")
    lines = [head, "Which direction should this screen take? Each is a page you can open and click through."]
    for letter, s in named.items():
        lines += ["", f"{letter}: {s['name']}", f"  For: {s['For']}", f"  Differs: {s['Differs']}",
                  f"  Open: docs/design/{n}/dist/direction-{letter.lower()}.html"]
    letters = list(named)
    answers = ", ".join(letters[:-1]) + f" or {letters[-1]}"
    lines += ["", "Each page has links for the empty, loading, error and filled states and a Light/Dark switch.",
              "To have one changed first, say what to change: it is changed and you are asked again. "
              f"Answer {answers}, or stop to end here; the files are kept."]
    return "\n".join(lines)


def record(root: Path, job: str, answer: str, why: str | None) -> str:
    answer = answer.strip()
    ticket, n, named = chosen_from(root, job)
    if answer.lower() == "continue":
        if named:
            raise Refused("`continue` is only for a ticket with no screens: answer with a direction's letter.")
        return "Nothing to record: the ticket has no screen."
    letter = answer.upper()
    if letter not in named:
        raise Refused(f"There is no direction {answer!r} in docs/design/{n}/.")
    with open(ticket, encoding="utf-8", newline="") as f:
        lines = f.read().splitlines(keepends=True)
    found = design_headings([x.rstrip("\r\n") for x in lines])
    if len(found) != 1:
        raise Refused(f"The ticket has {'no' if not found else 'more than one'} `## Design` section.")
    a, b = found[0]
    end = "\r\n" if lines[a].endswith("\r\n") else "\n"
    quote = lines[a][:len(lines[a]) - len(lines[a].lstrip("> "))]
    body, after_chosen = [], False
    for line in lines[a:b]:
        bare = line.lstrip("> ")
        if bare.startswith("**Chosen:**"):
            if len(body) > 1 and not body[-1].lstrip("> ").strip():
                body.pop()  # the blank line an earlier record put before it
            after_chosen = True
            continue
        if not (after_chosen and bare.startswith("Why: ")):
            body.append(line)
        after_chosen = False
    tail: list[str] = []
    while len(body) > 1 and not body[-1].lstrip("> ").strip():
        tail.insert(0, body.pop())
    if not body[-1].endswith(("\n", "\r")):
        body[-1] += end
    s = named[letter]
    reason = one_line(why or "") or one_line(s["For"])
    body += [quote.rstrip() + end,
             f"{quote}**Chosen:** {letter}, {one_line(s['name'])} (`docs/design/{n}/direction-{letter.lower()}.html`)"
             + end, f"{quote}Why: {reason}" + end]
    if not tail and b < len(lines):
        tail = [end]
    with open(ticket, "w", encoding="utf-8", newline="") as f:
        f.write("".join(lines[:a] + body + tail + lines[b:]))
    return f"Recorded {letter} in {ticket.relative_to(root).as_posix()}."


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="mockup.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start")
    p.add_argument("--job", required=True)
    p.add_argument("--files", default="")
    p.add_argument("--three", action="store_true")
    sub.add_parser("build").add_argument("--job", required=True)
    sub.add_parser("check").add_argument("--dir")
    sub.add_parser("options").add_argument("--job")
    sub.add_parser("show").add_argument("--job", required=True)
    p = sub.add_parser("record")
    p.add_argument("--job", required=True)
    p.add_argument("--answer", required=True)
    p.add_argument("--why")
    a = ap.parse_args(argv)
    try:
        root = project()
        if a.cmd == "start":
            sys.stdout.write(start(root, a.job, a.files, a.three))
        elif a.cmd == "build":
            print("\n".join(build(root, a.job)))
        elif a.cmd == "check":
            problems = check(root, a.dir)
            for line in problems:
                print(line)
            print(f"{len(problems)} problem(s)")
            return 1 if problems else 0
        elif a.cmd == "options":
            print("\n".join(options(root, a.job)))
        elif a.cmd == "show":
            text = show(root, a.job)
            build(root, a.job)
            print(text)
        else:
            print(record(root, a.job, a.answer, a.why))
    except (Refused, OSError, UnicodeError) as exc:
        print(f"mockup.py {a.cmd}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
