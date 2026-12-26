"""Looking for new models: three public Anthropic pages, read at most once a week by itself (and on "Check now").

What is found is recorded in <data>/models.json under `check` and offered as a proposal. The approved model of a family
(`approved`, in the same file) is never written here: nothing is switched without the person's yes (approve.py).

Only the three URLs below are requested, with a GET that says nothing about the person, the project or the machine.
The text of a page is data: what does not look exactly as expected changes nothing, and the error is recorded.

Standard library only. No model calls.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit

from . import ledger, models
from . import project_key as pkey  # a copy: Shared/projects/sync.py writes it
from . import settings as cfg
from .model_names import model_name  # a copy: Shared/models/sync.py writes it

OVERVIEW_URL = "https://platform.claude.com/docs/en/about-claude/models/overview.md"
PRICING_URL = "https://platform.claude.com/docs/en/about-claude/pricing.md"
CONFIG_URL = "https://code.claude.com/docs/en/model-config.md"
URLS = (OVERVIEW_URL, PRICING_URL, CONFIG_URL)

HEADERS = {"User-Agent": "orchestra-model-check", "Accept": "text/markdown"}
MAX_BYTES = 2_000_000
TIMEOUT_S = 10
WEEK_S = 7 * 24 * 3600
SETTING = "models.check_weekly"

PRICE_HEADER = ["Model", "Base input tokens", "5m cache writes", "1h cache writes", "Cache hits and refreshes",
                "Output tokens"]
# The price table's columns after the name, as rates.json names them.
PRICE_COLUMNS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")

_SUP = re.compile(r"<sup>.*?</sup>")
_PRICE = re.compile(r"\$(\d+(?:\.\d+)?) / MTok")
_NAME = r"(?:Haiku|Sonnet|Opus|Fable) \d{1,2}(?:\.\d{1,2})?"
# A price row's name, then nothing, a long-prompt note, or a markdown link in parentheses.
_ROW_NAME = re.compile(rf"Claude (?P<name>{_NAME})(?: \((?:for prompts (?P<side>up to|over) "
                       r"(?P<tokens>\d{1,3}(?:,\d{3})*) tokens|\[[^\]]*\]\([^)]*\))\))?")
_VERSION = r"v(\d+\.\d+\.\d+)"
_LIST = rf"(?:Claude )?{_NAME}(?:(?:, and |, | and )(?:Claude )?{_NAME})*"
_WITH = re.compile(rf"Claude Code {_VERSION} or later (?:with|for) ({_LIST})")
_REQUIRES = re.compile(rf"({_LIST}) (?:requires?|needs?) (?:Claude Code )?{_VERSION} or later")
_ALIAS_TO = re.compile(rf"`(?:haiku|sonnet|opus|fable)(?:\[1m\])?` (?:resolves )?to (?:Claude )?({_NAME})")


class DiscoveryError(Exception):
    """A page that could not be read, or does not say what was expected. The message says which."""


# ---------------------------------------------------------------- fetching


class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is followed only over https to the same host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        if new.scheme != "https" or new.netloc != old.netloc:
            raise DiscoveryError(f"{req.full_url} redirected to another address, which was refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, opener=None) -> str:
    """The text of one of the three pages. Raises DiscoveryError."""
    if url not in URLS:
        raise DiscoveryError(f"{url} is not a page this check reads")
    if opener is None:
        opener = urllib.request.build_opener(SameHostRedirect)
        opener.addheaders = []
    try:
        request = urllib.request.Request(url, headers=HEADERS, method="GET")
        with opener.open(request, timeout=TIMEOUT_S) as response:
            body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise DiscoveryError(f"{url} is larger than {MAX_BYTES:,} bytes")
        return body.decode("utf-8")
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise DiscoveryError(f"{url} could not be read ({type(exc).__name__})") from None


# ---------------------------------------------------------------- the pages


def _tables(text: str):
    """Each markdown table as its rows of cells."""
    table = []
    for line in [*text.splitlines(), ""]:
        line = line.strip()
        if line.startswith("|"):
            table.append([_SUP.sub("", c).strip() for c in line.removeprefix("|").removesuffix("|").split("|")])
        elif table:
            yield table
            table = []


def parse_overview(text: str) -> dict:
    """{name: (family, id)} of the current models, from the overview's comparison table."""
    for table in _tables(text):
        header = table[0]
        row = next((r for r in table[1:] if r[0] == "Claude API ID"), None)
        if header[0] != "Feature" or row is None:
            continue
        if len(row) != len(header) or len(header) < 2:
            raise DiscoveryError("models page: the table of current models is garbled")
        found, families = {}, set()
        for name, cell in zip(header[1:], row[1:]):
            model_id = cell.strip("`")
            match = models.MODEL_ID.fullmatch(model_id)
            if not match or name != f"Claude {model_name(model_id)}" or match[1] in families:
                raise DiscoveryError("models page: a model's name and id do not agree")
            families.add(match[1])
            found[model_name(model_id)] = (match[1], model_id)
        return found
    raise DiscoveryError("models page: the table of current models was not found")


def parse_pricing(text: str) -> tuple[dict, set]:
    """({name: {kind: Decimal, long_prompt?, long_prompt_tokens?}}, names whose prices were not accepted), from the
    first table with the expected header."""
    table = next((t for t in _tables(text) if t[0] == PRICE_HEADER), None)
    if table is None:
        raise DiscoveryError("pricing page: the price table was not found")
    rows: dict = {}
    bad: set = set()
    for cells in table[1:]:
        if all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        if len(cells) != len(PRICE_HEADER):
            raise DiscoveryError("pricing page: the price table is garbled")
        match = _ROW_NAME.fullmatch(cells[0])
        if not match:
            continue  # a row for something this check does not offer
        side = match["side"] or "base"
        tiers = rows.setdefault(match["name"], {})
        if side in tiers:
            bad.add(match["name"])
        prices = [_PRICE.fullmatch(c) for c in cells[1:]]
        tier = models.price_tier({k: p[1] for k, p in zip(PRICE_COLUMNS, prices)}) if all(prices) else None
        tiers[side] = (tier, int(match["tokens"].replace(",", "")) if match["tokens"] else None)
    out = {}
    for name, tiers in rows.items():
        if name in bad or any(tier is None for tier, _ in tiers.values()):
            bad.add(name)
        elif set(tiers) == {"base"}:
            out[name] = dict(tiers["base"][0])
        elif set(tiers) == {"up to", "over"} and tiers["up to"][1] == tiers["over"][1] > 0:
            out[name] = {**tiers["up to"][0], "long_prompt": tiers["over"][0],
                         "long_prompt_tokens": tiers["over"][1]}
        else:
            bad.add(name)
    return out, bad


def _numbers(version: str) -> tuple:
    return tuple(int(n) for n in version.split("."))


def parse_minimums(text: str) -> dict:
    """{name: the Claude Code version it needs}. A statement ("or later", "requires") wins over the table of what the
    aliases resolve to; among several of a kind the lowest version counts."""
    stated: dict = {}
    listed: dict = {}

    def keep(into: dict, names: list, version: str) -> None:
        for name in names:
            if name not in into or _numbers(version) < _numbers(into[name]):
                into[name] = version

    for line in text.splitlines():
        for match in _WITH.finditer(line):
            keep(stated, re.findall(_NAME, match[2]), match[1])
        for match in _REQUIRES.finditer(line):
            keep(stated, re.findall(_NAME, match[1]), match[2])
    for table in _tables(text):
        for cells in table:
            version = re.fullmatch(_VERSION, cells[0])
            if version and len(cells) > 1:
                keep(listed, _ALIAS_TO.findall(cells[1]), version[1])
    return {**listed, **stated}


# ---------------------------------------------------------------- the check


def _state(data: dict) -> dict:
    check_ = data.get("check")
    return check_ if isinstance(check_, dict) else {}


def _time(value) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _read_pages(get, now: float) -> tuple[dict, str | None]:
    """({id: entry as models.json holds it}, a note on prices that were not accepted). Raises DiscoveryError."""
    current = parse_overview(get(OVERVIEW_URL))
    prices, rejected = parse_pricing(get(PRICING_URL))
    minimums = parse_minimums(get(CONFIG_URL))
    day = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")
    found = {}
    for name, (family, model_id) in current.items():
        row = prices.get(name)
        if row is None:
            continue
        entry = {"family": family, **{k: str(row[k]) for k in PRICE_COLUMNS}}
        if "long_prompt" in row:
            entry["long_prompt"] = {k: str(v) for k, v in row["long_prompt"].items()}
            entry["long_prompt_tokens"] = row["long_prompt_tokens"]
        found[model_id] = {**entry, "min_claude": minimums.get(name), "read_on": day}
    if not found:
        raise DiscoveryError("pricing page: no current model has a usable price")
    refused = sorted(set(current) & rejected)
    return found, f"prices not accepted for {', '.join(refused)}" if refused else None


def check(data_dir, fetch_page=None, now: float | None = None) -> dict:
    """Reads the pages and records what they say under `check`; returns that state. A failed check keeps the models of
    the one before. `approved` is never written. A broken models.json is left as it is."""
    now = time.time() if now is None else now
    data, wrong = models.read(data_dir)
    if data is None:
        return {"checked_at": now, "ok": False, "error": f"models.json {wrong}: nothing was checked", "models": {}}
    found, note, error = None, None, None
    try:
        found, note = _read_pages(fetch_page or fetch, now)
    except DiscoveryError as exc:
        error = str(exc)
    except Exception as exc:
        error = f"the check failed ({type(exc).__name__})"
    state: dict = {}

    def record(data: dict) -> dict:
        previous = _state(data).get("models")
        previous = previous if isinstance(previous, dict) else {}
        kept = previous
        if found is not None:
            # an approved model, and the one before it, keep their recorded price after the pages have moved on
            mine = models.kept_ids(data)
            kept = {**{i: e for i, e in previous.items() if i in mine}, **found}
        state.update(checked_at=now, ok=error is None, error=error or note, models=kept)
        return {**data, "check": state}

    try:
        if not models.update(data_dir, record):
            return {"checked_at": now, "ok": False, "error": "models.json could not be read", "models": {}}
    except OSError as exc:
        return {"checked_at": now, "ok": False, "error": f"models.json could not be written ({type(exc).__name__})",
                "models": {}}
    return state


# ---------------------------------------------------------------- the schedule


def enabled(data_dir, project_dir=None) -> bool:
    """Whether the weekly check is on. A project file can switch it off, never on against your own setting."""
    on = cfg.load(data_dir, None)["values"][SETTING]
    return bool(on and (project_dir is None or cfg.load(data_dir, project_dir)["values"][SETTING]))


def _older_than_a_week(then: float | None, now: float) -> bool:
    return then is None or abs(now - then) > WEEK_S


def due(data_dir, now: float | None = None) -> bool:
    """Whether the last check is over a week old. False while models.json is broken: nothing could be recorded."""
    data, _ = models.read(data_dir)
    if data is None:
        return False
    return _older_than_a_week(_time(_state(data).get("checked_at")), time.time() if now is None else now)


def claim(data_dir, now: float | None = None) -> bool:
    """Records that a check is being started, when one is due and none was started this week, so that of several
    sessions one starts it. True for that one. Raises OSError."""
    now = time.time() if now is None else now

    def take(data: dict) -> dict | None:
        recent = [t for t in (_time(_state(data).get("checked_at")), _time(data.get("attempted_at"))) if t is not None]
        if not _older_than_a_week(max(recent, default=None), now):
            return None
        return {**data, "attempted_at": now}

    return models.update(data_dir, take)


def start_if_due(data_dir, project_dir, popen=None) -> bool:
    """Starts the weekly check as a detached process, when it is on, due and the data folder belongs to the person's
    own hub (so a test or a trial never starts one). Does not wait for it."""
    if not enabled(data_dir, project_dir) or not pkey.real_hub(pkey.hub_root(data_dir)) or not claim(data_dir):
        return False
    script = models.PLUGIN_ROOT / "scripts" / "orchestra.py"
    (popen or subprocess.Popen)(
        [sys.executable, str(script), "--data", str(data_dir), "--project", str(project_dir), "models", "check",
         "--scheduled"],
        cwd=tempfile.gettempdir(), start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    return True


# ---------------------------------------------------------------- proposals


def _price(entry) -> dict | None:
    if not entry:
        return None
    cached = entry.get("cache_read")
    return {"input": str(entry["input"]), "output": str(entry["output"]),
            "cache_read": None if cached is None else str(cached)}


def _signature(model_id: str, entry: dict, minimum: str | None) -> str:
    """What a "not now" was said to: the model, all its prices and the version it needs."""
    def prices(tier) -> dict:
        return {k: format(Decimal(str(tier[k])).normalize(), "f") for k in PRICE_COLUMNS if k in tier}

    long = entry.get("long_prompt")
    over = entry.get("long_prompt_tokens") or (long or {}).get("over_tokens")
    said = [model_id, prices(entry), [over, prices(long)] if long else None, minimum]
    return hashlib.sha1(json.dumps(said, sort_keys=True).encode()).hexdigest()


def proposals(data_dir) -> list:
    """For each family with a model newer than the approved one, the newest: found by the last check, or shipped with
    this version of the plugin. One the person said "not now" to is left out until something about it changes.
    Nothing is switched."""
    approved = models.approved(data_dir, [])
    data, _ = models.read(data_dir)
    found = models.found_entries(data or {})
    dismissed = models.records(data or {}, "dismissed")
    shipped = models.shipped()
    try:
        rates = ledger.load_rates()["models"]
    except ledger.LedgerError:
        rates = {}
    out = []
    for family in models.FAMILIES:
        current = approved[family]
        have = models.version_of(current)
        if have is None:
            continue
        candidates = [(models.version_of(i), True, i) for i, row in found.items() if row["family"] == family]
        candidates.append((models.version_of(shipped[family]), False, shipped[family]))
        newer = [c for c in candidates if c[0] is not None and c[0] > have]
        if not newer:
            continue
        _, from_page, model_id = max(newer)  # the page's entry wins over the plugin's for the same version
        minimum = found.get(model_id, {}).get("min_claude")
        signature = _signature(model_id, found.get(model_id) or rates.get(model_id) or {}, minimum)
        if dismissed.get(family, {}).get("signature") == signature:
            continue
        out.append({
            "family": family, "current": current, "proposed": model_id,
            "current_name": model_name(current), "proposed_name": model_name(model_id),
            "current_price": _price(rates.get(current) or found.get(current)),
            "proposed_price": _price(found.get(model_id) or rates.get(model_id)),
            "min_claude": minimum, "signature": signature,
            "source": "page" if from_page else "plugin",
        })
    return out


def _way_back(data: dict) -> list:
    """What can be undone: [{family, current, current_name, previous, previous_name}]."""
    out = []
    for family, record in models.records(data, "previous").items():
        current, before = data.get("approved", {}).get(family), record.get("model")
        if current and isinstance(before, str) and before:
            out.append({"family": family, "current": current, "current_name": model_name(current),
                        "previous": before, "previous_name": model_name(before)})
    return out


def status(data_dir, project_dir=None, environ=None, run=None) -> dict:
    """{enabled, checked_at, ok, error, proposals, undo}. checked_at and ok are None before the first check. Each
    proposal also says whether the installed Claude Code is new enough (`version`) and what approving would not move
    (`pins`). `run` starts `claude --version`, as subprocess.run does."""
    from . import approve  # here: approve imports this module

    environ = os.environ if environ is None else environ
    data, wrong = models.read(data_dir)
    state = _state(data or {})
    error = state.get("error")
    if data is None:
        error = f"models.json {wrong}"
    found = proposals(data_dir)
    if found:
        installed = approve.installed_version(environ, run)
        pinned = approve.pins(data_dir, project_dir, environ)
        for p in found:
            p["version"] = approve.compare(p["min_claude"], installed)
            p["pins"] = approve.pins_for(pinned, p["family"])
    return {"enabled": enabled(data_dir, project_dir), "checked_at": _time(state.get("checked_at")),
            "ok": False if data is None else state.get("ok"), "error": error if isinstance(error, str) else None,
            "proposals": found, "undo": _way_back(data or {})}


def notice(found: list) -> str | None:
    """The one line a session start says about proposals, or None when there are none."""
    if not found:
        return None
    new = " and ".join(p["proposed_name"] for p in found)
    now = " and ".join(p["current_name"] for p in found)
    return (f"Orchestra: {new} {'is' if len(found) == 1 else 'are'} available (you run {now}). "
            "See /orchestra:create models, or Settings in the app.")
