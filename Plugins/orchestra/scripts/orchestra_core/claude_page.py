"""The page of Orchestra for the Claude app (`orchestra.py claude-page build --out <file>`): one self-contained HTML
file, look only, to be published as a private artifact.

`collect` makes the only thing the page is written from: a new structure whose every field is copied by name. No record
is passed through. Text somebody wrote (project, job, release and plugin names) goes through `clean`, which caps it
and replaces one that looks like a path, an address, an email or a secret; `render` escapes all of it. Task text,
command text, session ids, folders, codes and keys are never read into the structure.

Building records nothing: no mark, no notice, no kept count.

Standard library only. No model calls.
"""

from __future__ import annotations

import html
import json
import re
import time
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import aside, autonomous, hub, nest, nest_tree, packs, progress, release_budget, stop_all
from . import project_key as pkey
from . import settings as cfg

NAME_MOST = 60
PROJECTS_MOST = 30
ROWS_MOST = 8  # of what is being worked on and of what waits, per project
FINISHED_MOST = 3
ARTIFACT = re.compile(r"https://claude\.ai/(?:code/)?artifact/[A-Za-z0-9_-]{8,64}")
_VERSION = re.compile(r"\d{1,4}(?:\.\d{1,4}){0,3}")
_PRIVATE = re.compile(
    r"@|\\|://|\bwww\.|\blocalhost\b"
    r"|(?:^|[\s(\[\"'=:,])[~/][^\s]|/[^/\s]*/|\b[\w.-]+/[\w-]+\.\w{1,6}\b"  # a path
    r"|\b[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){3,}"
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[\w-]+\.(?:com|net|org|io|ai|dev|app|local|internal|lan)\b"  # an address
    r"|\b\d{6}\b|\b(?:sk|pk|ghp|gho|xox[a-z])[-_][\w-]{8,}|\beyJ[\w-]{10,}"  # a code or a key
    r"|\b(?=[\w+=-]*\d)(?=[\w+=-]*[A-Za-z])[\w+=-]{24,}|\b[0-9a-f]{16,}\b", re.I)
GATE_NAMES = {"question": "Questions", "budget": "Budget", "plan_limit": "Plan limit", "mr": "Merging",
              "outward": "Posting outside", "destructive": "Destructive", "automation": "Automation",
              "concurrency": "Concurrency", "config": "Config", "escalation": "Escalation",
              "fix_round": "Fix rounds", "scope": "Scope", "resource": "Heavy work", "pr": "Pull requests"}
MODE_NAMES = {"off": "Off", "warn": "Warn", "ask": "Ask", "enforce": "Block"}
DOING = {"writing": "being written", "checking": "being checked", "waiting": "quiet", "unknown": "not known"}


def clean(value, neutral: str) -> str:
    """Somebody's words as the page may show them: one line, capped, or `neutral`."""
    text = "".join(c for c in " ".join(str(value or "").split()) if unicodedata.category(c)[0] != "C")
    if not text or _PRIVATE.search(text):
        return neutral
    return text if len(text) <= NAME_MOST else text[:NAME_MOST - 1].rstrip() + "…"


# ------------------------------------------------------------------ what the page is written from


def _jobs(data_dir: Path, key: str) -> tuple[list, bool]:
    """([(plugin, job)] of every jobs file of the project, whether all of them could be read)."""
    found, whole = [], True
    for path in sorted((data_dir / "leads" / key).glob("*/jobs.jsonl")):
        try:
            found += [(path.parent.name, job) for job in nest.load_jobs(path)]
        except (nest.NestError, OSError):
            whole = False
    return found, whole


def _title(root, number: str) -> str:
    """The title in the project's ticket file of this number, "" when there is none to read. The queue is the folder
    Charter's atlas.json names, else docs/queue, else the project's own."""
    if root is None:
        return ""
    queues = ["docs/queue", "."]
    try:
        named = json.loads((root / ".claude" / "charter" / "atlas.json").read_text())["source"]["dir"]
        if isinstance(named, str):
            queues.insert(0, named)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    for queue in dict.fromkeys(queues):
        for name in dict.fromkeys((number, number.zfill(3))):
            try:
                file = (root / queue / "tickets" / f"{name}.md").resolve()
                if not file.is_relative_to(root):
                    continue
                text = file.read_text(encoding="utf-8")
            except (OSError, ValueError):
                continue
            front = text[3:].split("\n---", 1)[0] if text.startswith("---") else ""
            found = re.search(r"(?m)^title:[ \t]*(\S.*)$", front)
            title = found.group(1).strip() if found else ""
            if len(title) > 1 and title[0] == title[-1] and title[0] in "\"'":
                title = title[1:-1].replace('\\"', '"')
            return title
    return ""


def _named(root, name) -> str:
    """A job's name as the page shows it. Where it is only a ticket's number: the ticket's title, else "ticket N"."""
    number = re.fullmatch(r"\s*(?:ticket\s+)?#?(\d{1,9})\s*", str(name), re.I)
    if not number:
        return clean(name, "unnamed job")
    return clean(_title(root, number.group(1)), "") or clean(f"ticket {number.group(1)}", "unnamed job")


def _job_name(root, plugin: str, job: dict) -> str:
    return _named(root, nest_tree._row(plugin, job, "", None)["name"])


def _result(job: dict) -> str:
    """How a finished job ended, in words of our own: of what was recorded only a pull request's number is taken."""
    if job.get("elsewhere"):
        return "done elsewhere"
    said = nest.result_words({**job, "pr": None, "branch": None})
    number = re.search(r"(\d{1,6})/?\s*$", str(job.get("pr") or ""))
    return f"{said}, pull request {number.group(1)}" if said and number else said


def _doing(row: dict) -> str:
    """What a live row says is being done; for a Lead's own job, by whom and since when."""
    if row.get("by") != "lead":
        return DOING.get(row["doing"], "not known")
    since = nest.when_words(row["since"])
    if row["doing"] == "writing":
        return f"being written by the Lead since {since}"
    if row["doing"] == "waiting":
        return f"the Lead's own, quiet since {since}"
    return f"the Lead's own since {since}, not known"


def _work(data_dir: Path, key: str, root, waiting_tickets: list) -> dict:
    """{now, waiting, finished, unreadable}: the project's jobs by name."""
    jobs, whole = _jobs(data_dir, key)
    live = nest_tree.live(data_dir, key)
    now = [{"name": _named(root, row["name"]), "plugin": clean(row["plugin"], "plugin"),
            "doing": _doing(row)} for row in live["jobs"]]
    working = {(row["plugin"], row["name"]) for row in now}
    latest: dict = {}
    for plugin, job in jobs:
        latest[plugin] = max(latest.get(plugin, 0), job["batch"])
    waiting = [{"name": _named(root, one["ticket"]) if re.fullmatch(r"#?\d{1,9}", one["ticket"])
                else clean(f"ticket {one['ticket']}", "a ticket"), "note": one["note"]} for one in waiting_tickets]
    for plugin, job in jobs:
        if job["batch"] != latest[plugin] or job["state"] not in ("todo", "running"):
            continue
        name = _job_name(root, plugin, job)
        if (clean(plugin, "plugin"), name) not in working:
            note = "paused" if job.get("paused") else "" if job["state"] == "todo" else "not active"
            if nest.owned(job):  # not under Now: its Lead has gone quiet
                _, _, at = nest_tree.own_activity(job, job.get("lead"), time.time())
                note = f"the Lead's own, quiet since {nest.when_words(at)}"
            waiting.append({"name": name, "note": note})
    done = sorted(((progress._finished_at(job), plugin, job["id"], job) for plugin, job in jobs
                   if job["state"] == "done"), key=lambda one: one[:3], reverse=True)
    finished = []
    for _, plugin, _, job in done:
        if len(finished) == FINISHED_MOST:
            break
        name = _job_name(root, plugin, job)
        if (clean(plugin, "plugin"), name) not in working:  # one of the same name at work stands under Now only
            result = _result(job)
            finished.append({"name": name, **({"result": result} if result else {})})
    return {"now": now[:ROWS_MOST], "now_more": max(0, len(now) - ROWS_MOST), "waiting": waiting[:ROWS_MOST],
            "waiting_more": max(0, len(waiting) - ROWS_MOST), "finished": finished,
            "unreadable": not whole or live["state"] != "ok"}


def _dollars(value) -> str:
    """Whole dollars, so the page does not change with every cent."""
    amount = Decimal(value)
    if 0 < amount < 1:
        return "under $1"
    return f"${int(amount)}"


def _spending(data_dir: Path, folder: str, values: dict, mode, busy: bool) -> dict:
    """{limit, spent, release, over}: `limit` "" for none, `spent` "" when none is shown; `over` only when both are
    known and the spending is at the limit or past it. Unknown is never 0. With no limit the spending is counted only
    for a `busy` project, one that gets a card anyway, from its release's start or else all of it."""
    out = {"limit": "", "spent": "", "release": "", "over": False}
    if mode.on:
        limit, given = (mode.limit_usd if "spending" in mode.stops else 0), None
    else:
        limit = values.get("gates.budget.release_cap_usd", 0)
        limit = limit if type(limit) is int and limit > 0 else 0
        given = limit
    if limit:
        out["limit"] = f"${limit}"
    elif not busy:
        return out
    else:
        given = 0
    try:
        found = release_budget.figures(data_dir, folder, given, keep=False, every=not limit)
        if found["release"]:
            out["release"] = clean(found["release"], "unnamed release")
        if limit and not found["since"] and not found["problem"]:
            out["spent"] = "not counted yet"
        elif found["total_usd"] is None:
            out["spent"] = "cannot be read"
        else:
            out["spent"] = _dollars(found["total_usd"])
            out["over"] = bool(limit) and Decimal(found["total_usd"]) >= limit
    except (OSError, ValueError, KeyError, InvalidOperation):
        out["spent"] = "cannot be read"
    return out


def _atlas(paths: list, plugins: list) -> str:
    """The claude.ai address of the project's atlas, "" when none is recorded."""
    urls = []
    for path in paths:
        try:
            urls.append(json.loads((Path(path) / ".claude" / "charter" / "atlas.json").read_text())["artifact"]["url"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    urls += [entry["url"] for entry in plugins if entry["plugin"] == "charter"]
    return next((url for url in urls if isinstance(url, str) and ARTIFACT.fullmatch(url)), "")


def _waiting_tickets(data_dir: Path) -> dict:
    """{resolved project folder: [{ticket, note}]} of the tickets set aside for the user: never what they need."""
    out: dict = {}
    for one in aside.waiting(data_dir):
        folder = str(Path(str(one.get("project") or "")).resolve())
        out.setdefault(folder, []).append({"ticket": str(one.get("ticket") or ""),
                                           "note": aside.REASONS.get(one.get("reason"), "waits for you")})
    return out


def _mains(paths: list) -> list:
    """The resolved main folders of these recorded folders that are on disk: a worktree counts as its repository's."""
    found = []
    for path in paths:
        if not Path(path).is_dir():
            continue
        info = pkey.identify(path)
        common = Path(info.get("common_dir") or "")
        main = common.parent if common.name == ".git" and common.parent.is_dir() else Path(info.get("path") or path)
        found.append(main.resolve())
    return list(dict.fromkeys(found))


def _holds_another(key: str, mains: dict) -> bool:
    """Whether a folder of this project is a proper ancestor of another recorded project's: a folder of projects."""
    return any(mine in theirs.parents for other, folders in mains.items() if other != key
               for theirs in folders for mine in mains[key])


def _quiet(p: dict) -> bool:
    """Nothing to show: no work of any kind, not autonomous, nothing unreadable and nothing spent."""
    if p["now"] or p["waiting"] or p["finished"] or p["autonomous"] or p["unreadable"] or p["spending"] is None:
        return False
    return not p["spending"]["limit"] or p["spending"]["spent"] in ("", "$0", "not counted yet")


def _project(data_dir: Path, row: dict, mains: list, tickets: dict) -> dict:
    folder = next((p for p in row["paths"] if Path(p).is_dir()), "")
    out = {"name": clean(mains[0].name, "unnamed project"),"autonomous": False, "spending": None, "gates": [], "atlas": _atlas(row["paths"], row["plugins"])}
    mine = [one for path in dict.fromkeys(str(Path(p).resolve()) for p in row["paths"]) for one in tickets.get(path, [])]
    out.update(_work(data_dir, row["key"], mains[0], mine))
    if folder:
        try:
            values = cfg.load(data_dir, Path(folder))["values"]
            mode = autonomous.state(data_dir, folder)
        except (cfg.SettingsError, OSError):
            return out
        out["autonomous"] = bool(mode.on)
        out["gates"] = [{"name": GATE_NAMES[g], "state": MODE_NAMES[values[f"gates.{g}.mode"]]}
                        for g in cfg.GATES if values.get(f"gates.{g}.mode") in MODE_NAMES]
        busy = any(out[k] for k in ("now", "waiting", "finished", "autonomous", "unreadable"))
        out["spending"] = _spending(data_dir, folder, values, mode, busy)
    return out


def _version(folder) -> str:
    """The version the plugin.json in this folder names, "" when it cannot be read."""
    try:
        return str(json.loads((Path(folder) / ".claude-plugin" / "plugin.json").read_text())["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def _installed_version(name: str) -> str | None:
    """The newest installed copy's version, so that a page built from a worktree does not show that worktree's; None
    when the plugin is not installed."""
    entries = packs._installed_entries(name)
    if not entries:
        return None
    entry = entries[0][1]
    folder = entry.get("installPath")
    return (_version(folder) if folder else "") or str(entry.get("version") or "")


def _plugins() -> list:
    """[{name, version, on}] of Orchestra and the installed or neighbouring plugins that have a persona."""
    off = hub._enabled()
    switched = {key.partition("@")[0]: value for key, value in off.items()}
    own = _installed_version("orchestra")
    out = [{"name": "orchestra", "version": own if own and _VERSION.fullmatch(own) else cfg.plugin_version(),
            "on": switched.get("orchestra") is not False}]
    for name in sorted(hub._installed_names() | hub._names()):
        try:
            root = packs.find_plugin(name)["root"]
        except (packs.PackError, OSError):
            continue
        version = _installed_version(name)
        if version is None:  # not installed: the folder it is found in says
            version = _version(root)
        out.append({"name": clean(name, "plugin"), "version": version if _VERSION.fullmatch(version) else "not known",
                    "on": switched.get(name) is not False})
    return out


def collect(data_dir) -> dict:
    """{stopped, projects, projects_more, projects_quiet, plugins}: everything the page says, in a stable order."""
    data_dir = Path(data_dir)
    rows = hub.projects(pkey.hub_root(data_dir), only=None)
    mains = {r["key"]: _mains(r["paths"]) for r in rows}
    tickets = _waiting_tickets(data_dir)
    found = [(r["key"], _project(data_dir, r, mains[r["key"]], tickets)) for r in rows
             if not r["hidden"] and mains[r["key"]] and not _holds_another(r["key"], mains)]
    shown = sorted((one for one in found if not _quiet(one[1])),
                   key=lambda one: (not one[1]["now"], one[1]["name"].casefold(), one[0]))
    return {"stopped": bool(stop_all.state(data_dir)["stopped"]),
            "projects": [project for _, project in shown[:PROJECTS_MOST]],
            "projects_more": max(0, len(shown) - PROJECTS_MOST), "projects_quiet": len(found) - len(shown),
            "plugins": _plugins()}


# ------------------------------------------------------------------ the page

_LIGHT = ("--surface-0:#f6f6f9;--surface-1:#ffffff;--surface-2:#efeff4;--text:#1a1a24;--text-dim:#5f5f70;"
          "--line:#dcdce6;--accent-soft:#ecebfc;--accent-ink:#3f34a8;--warn:#8a5a00;--warn-soft:#fbf0d9;"
          "--bad:#c4202e;--bad-soft:#fbe5e6;color-scheme:light")
_DARK = ("--surface-0:#15151d;--surface-1:#1e1e28;--surface-2:#262632;--text:#e9e9f0;--text-dim:#a3a3b5;"
         "--line:#33333f;--accent-soft:#2a2748;--accent-ink:#c3bdff;--warn:#e3b341;--warn-soft:#3a2f14;"
         "--bad:#ff8a82;--bad-soft:#4a1f22;color-scheme:dark")
_CSS = f""":root{{{_LIGHT}}}
@media (prefers-color-scheme: dark){{:root:not([data-theme="light"]){{{_DARK}}}}}
:root[data-theme="dark"]{{{_DARK}}}
*{{box-sizing:border-box}}
html{{-webkit-text-size-adjust:100%;text-size-adjust:100%}}
body{{margin:0;background:var(--surface-0);color:var(--text);font:15px/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",system-ui,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;
padding:calc(16px + env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) calc(24px + env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left))}}
main{{max-width:1120px;margin:0 auto}}
h1{{font-size:22px;line-height:1.25;margin:0 0 4px}}
h2{{font-size:18px;line-height:1.25;margin:0}}
h3{{font-size:12px;color:var(--text-dim);margin:12px 0 4px}}
p{{margin:0;max-width:65ch}}
ul{{list-style:none;margin:0;padding:0}}
li{{padding:4px 0}}
.dim{{color:var(--text-dim);font-size:13px}}
.updated{{font-size:22px;font-weight:600}}
.note{{margin-top:12px;padding:12px;border-radius:10px;background:var(--warn-soft);color:var(--warn)}}
.stop{{margin-top:12px;padding:12px;border-radius:10px;background:var(--bad-soft);color:var(--bad)}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:12px;margin:16px 0}}
.card{{background:var(--surface-1);border:1px solid var(--line);border-radius:12px;padding:16px;min-width:0}}
.tag{{display:inline-block;border-radius:999px;padding:0 8px;background:var(--surface-2);font-size:12px}}
.on{{background:var(--accent-soft);color:var(--accent-ink)}}
.gates{{display:flex;flex-wrap:wrap;gap:4px}}
.over{{color:var(--warn);font-weight:600}}
a{{color:var(--accent-ink);display:inline-block;padding:8px 0}}
[hidden]{{display:none}}"""
_SCRIPT = """var t=document.getElementById('updated'),d=new Date(t.getAttribute('datetime'));
if(!isNaN(d)){t.textContent=d.toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'});
var h=(Date.now()-d)/36e5,a=h<1?'under an hour ago':h<48?Math.floor(h)+' h ago':Math.floor(h/24)+' days ago';
document.getElementById('age').textContent=a;if(h>24)document.getElementById('old').hidden=false;}"""
SEARCH = ("Status of the work Orchestra records. Shows jobs, spending, gates and plugin versions. "
          "It only shows and changes nothing.")


def _e(value) -> str:
    return html.escape(str(value), quote=True)


def _list(rows: list, empty: str, more: int = 0) -> str:
    if not rows:
        return f'<p class="dim">{_e(empty)}</p>'
    items = "".join(f"<li>{row}</li>" for row in rows)
    if more:
        items += f'<li class="dim">and {int(more)} more</li>'
    return f"<ul>{items}</ul>"


def _gates(gates: list) -> str:
    """The gates that are not off, and how many are."""
    if not gates:
        return '<p class="dim">Cannot be read.</p>'
    tags = [f'<span class="tag">{_e(g["name"])}: {_e(g["state"])}</span>' for g in gates if g["state"] != "Off"]
    off = len(gates) - len(tags)
    if not tags:
        return '<p class="dim">All gates are off.</p>'
    if off:
        tags.append(f'<span class="dim">{off} {"other" if off == 1 else "others"} off</span>')
    return '<div class="gates">' + "".join(tags) + "</div>"


def _card(p: dict) -> str:
    out = [f'<section class="card"><h2>{_e(p["name"])}</h2>']
    if p["autonomous"]:
        out.append('<span class="tag on">Autonomous</span>')
    if p["unreadable"]:
        out.append('<p class="note">Some of its jobs cannot be read.</p>')
    out.append("<h3>Now</h3>")
    out.append(_list([f'{_e(r["name"])} <span class="dim">{_e(r["plugin"])}, {_e(r["doing"])}</span>' for r in p["now"]],
                     "Nothing is being worked on.", p["now_more"]))
    if p["waiting"]:
        out.append("<h3>Waiting</h3>")
        out.append(_list([f'{_e(r["name"])} <span class="dim">{_e(r["note"])}</span>' for r in p["waiting"]],
                         "", p["waiting_more"]))
    out.append("<h3>Recently finished</h3>")
    out.append(_list([_e(r["name"]) + (f' <span class="dim">{_e(r["result"])}</span>' if r.get("result") else "")
                      for r in p["finished"]], "None on record."))
    out.append("<h3>Spending</h3>")
    s = p["spending"]
    if s is None:
        out.append('<p class="dim">Cannot be read.</p>')
    elif not s["limit"]:
        release = f' on release {_e(s["release"])}' if s["release"] else ""
        if s["spent"].startswith(("$", "under")):
            about = "" if s["spent"].startswith("under") else "about "
            out.append(f'<p>Spent{release}: {about}{_e(s["spent"])}, an estimate and not a bill. No limit.</p>')
        elif s["spent"]:
            out.append(f'<p>Spent{release}: {_e(s["spent"])}. No limit.</p>')
        else:
            out.append("<p>No limit.</p>")
    else:
        release = f' on release {_e(s["release"])}' if s["release"] else ""
        over = ' <span class="over">Over the limit.</span>' if s["over"] else ""
        out.append(f'<p>Spent: {_e(s["spent"])}{release}. Limit: {_e(s["limit"])}.{over}</p>')
    out.append("<h3>Gates</h3>")
    out.append(_gates(p["gates"]))
    if p["atlas"]:
        out.append(f'<a href="{_e(p["atlas"])}">Open the project atlas</a>')
    out.append("</section>")
    return "".join(out)


def render(page: dict, updated: datetime) -> str:
    """The HTML of `collect`'s structure. The update time is in one element only, so that `unchanged` can set it
    aside."""
    stamp = updated.astimezone(timezone.utc)
    cards = "".join(_card(p) for p in page["projects"])
    quiet = int(page["projects_quiet"])
    none = "" if quiet else '<p class="note">No projects are recorded yet.</p>'
    projects = f'<div class="grid">{cards}</div>' if cards else none
    more = f'<p class="dim">{int(page["projects_more"])} more projects are not shown.</p>' if page["projects_more"] else ""
    if quiet:
        more += f'<p class="dim">{quiet} quiet project{"" if quiet == 1 else "s"} not shown.</p>'
    plugins = _list([f'{_e(one["name"])} <span class="dim">{_e(one["version"])}{"" if one["on"] else ", off"}</span>'
                     for one in page["plugins"]], "None found.")
    stopped = '<p class="stop">Stop everything is on. Resume on your Mac.</p>' if page["stopped"] else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Orchestra status</title>
<meta name="claude:search" content="{_e(SEARCH)}">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>{_CSS}</style>
</head>
<body>
<main>
<h1>Orchestra</h1>
<p class="dim">Updated</p>
<p class="updated"><time id="updated" datetime="{stamp.strftime('%Y-%m-%dT%H:%M:%SZ')}">{stamp.strftime('%Y-%m-%d %H:%M')} UTC</time></p>
<p class="dim" id="age">Over a day after this time, treat the page as out of date.</p>
<p class="note" id="old" hidden>This is over a day old. Ask for the page to be updated.</p>
{stopped}
{projects}
{more}
<section class="card"><h2>Plugins</h2>{plugins}</section>
<p class="dim">Look only: nothing here changes anything.</p>
</main>
<script>{_SCRIPT}</script>
</body>
</html>
"""


_TIME = re.compile(r'<time id="updated"[^>]*>[^<]*</time>')


def unchanged(before: str, after: str) -> bool:
    return _TIME.sub("", before) == _TIME.sub("", after)


def build(data_dir, out, now: datetime | None = None) -> bool:
    """Write the page to `out`. True when anything but the update time differs from the file that was there."""
    out = Path(out)
    text = render(collect(data_dir), now or datetime.now(timezone.utc))
    try:
        before = out.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        before = None
    nest._write(out, text)
    return before is None or not unchanged(before, text)
