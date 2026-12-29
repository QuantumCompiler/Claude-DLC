"""The ledger's cost reader: a Claude Code session transcript -> dollars.

Reads the records Claude Code already keeps (it intercepts nothing):
  <config>/projects/<project>/<session>.jsonl                 main conversation
  <config>/projects/<project>/<session>/subagents/agent-*.jsonl  one file per sub-agent
  ...agent-*.meta.json                                         the sub-agent's type

Each assistant message record carries the model and a `usage` block. A message
with several content blocks is written as several records with the same
message id and the same usage, so usage is counted once per message id.

Every price comes from config/rates.json, except those of an approved model it
does not list yet: they are what the last check for new models read from the
pricing page (<data>/models.json). Anything the reader cannot price (unknown
model, missing field, unexpected record shape) is an error that names the
problem: never a silent zero. The one guess, a fast call on such a found model,
is marked as an estimate.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from . import models as registry
from .model_names import model_with_id  # a copy: Shared/models/sync.py writes it
from .settings import PLUGIN_ROOT

RATES_FILE = PLUGIN_ROOT / "config" / "rates.json"
KINDS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
MAIN = "main"
MILLION = Decimal(1_000_000)


class LedgerError(Exception):
    """A record or rate the ledger cannot price. The message says which and why."""


# ---------------------------------------------------------------- rates


def load_rates(path: Path = RATES_FILE) -> dict:
    try:
        rates = json.loads(path.read_text(), parse_float=Decimal, parse_int=Decimal)
    except (OSError, ValueError) as exc:
        raise LedgerError(f"cannot read rates file {path}: {exc}") from exc
    if not isinstance(rates, dict):
        raise LedgerError(f"rates file {path} is not a JSON object")
    for key in ("read_on", "source", "models", "inference_geo_multiplier", "web_search_per_1000"):
        if key not in rates:
            raise LedgerError(f"rates file {path} has no '{key}'")
    models = rates["models"]
    if not isinstance(models, dict) or not all(isinstance(e, dict) and all(
            isinstance(e.get(t, {}), dict) for t in ("fast", "long_prompt")) for e in models.values()):
        raise LedgerError(f"rates file {path}: 'models' must map each model to its prices")
    for model_id, entry in models.items():
        for tier in [entry] + [entry[t] for t in ("fast", "long_prompt") if t in entry]:
            missing = [k for k in KINDS if k not in tier]
            if missing:
                raise LedgerError(f"rates for {model_with_id(model_id)} lack {', '.join(missing)}")
    _add_approved(rates)
    return rates


def _add_approved(rates: dict) -> None:
    """The approved models rates.json lacks, at the prices the last check read (the data folder of
    CLAUDE_PLUGIN_DATA). rates.json always wins. Whatever is wrong with models.json changes nothing."""
    data_dir = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not data_dir:
        return
    try:
        for model_id, entry in registry.approved_prices(data_dir).items():
            rates["models"].setdefault(model_id, entry)
    except Exception:
        pass


def model_rates(rates: dict, model: str) -> dict:
    """Rates for a recorded model id. A dated id (…-YYYYMMDD) matches its undated key."""
    models = rates["models"]
    if model in models:
        return models[model]
    base, _, suffix = model.rpartition("-")
    if base in models and len(suffix) == 8 and suffix.isdigit():
        return models[base]
    raise LedgerError(
        f"unknown model '{model_with_id(model)}': it has no entry in {RATES_FILE.name}. "
        "Add its prices from the pricing page; the ledger will not guess."
    )


def is_known_model(rates: dict, model: str) -> bool:
    try:
        model_rates(rates, model)
    except LedgerError:
        return False
    return True


def dearest_rates(rates: dict) -> dict:
    """The entry of the model with the highest output rate: what an estimate uses for a model with no entry."""
    models = rates["models"]
    if not models:
        raise LedgerError(f"{RATES_FILE.name} has no models to estimate from")
    return models[max(sorted(models), key=lambda m: models[m]["output"])]


# ---------------------------------------------------------------- calls


@dataclass
class Call:
    """One billed model request."""

    agent: str
    model: str
    speed: str
    geo: str
    tokens: dict  # kind -> int
    web_searches: int
    timestamp: str
    where: str  # file:line, for error messages and audits
    tool_use_ids: list = field(default_factory=list)  # tool calls this message made (for stage attribution)
    msg_id: str = ""  # the message's own id: the same request copied into another transcript keeps it


def _req_int(usage: dict, key: str, where: str) -> int:
    if key not in usage:
        raise LedgerError(f"{where}: usage has no '{key}'")
    value = usage[key]
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise LedgerError(f"{where}: usage '{key}' is {value!r}, not a token count")
    return value


def call_from_record(record: dict, agent: str, where: str) -> Call:
    msg = record.get("message")
    if not isinstance(msg, dict):
        raise LedgerError(f"{where}: assistant record has no message")
    model = msg.get("model")
    if not model:
        raise LedgerError(f"{where}: message has no model")
    usage = msg.get("usage")
    if not isinstance(usage, dict):
        raise LedgerError(f"{where}: message has no usage")

    input_tokens = _req_int(usage, "input_tokens", where)
    output_tokens = _req_int(usage, "output_tokens", where)
    cache_read = _req_int(usage, "cache_read_input_tokens", where)
    cache_write = _req_int(usage, "cache_creation_input_tokens", where)

    split = usage.get("cache_creation")
    if isinstance(split, dict):
        w5 = _req_int(split, "ephemeral_5m_input_tokens", where)
        w1 = _req_int(split, "ephemeral_1h_input_tokens", where)
        if w5 + w1 != cache_write:
            raise LedgerError(
                f"{where}: cache writes split {w5} (5m) + {w1} (1h) != total {cache_write}"
            )
    elif cache_write == 0:
        w5 = w1 = 0
    else:
        raise LedgerError(
            f"{where}: {cache_write} cache-write tokens without the 5-minute/1-hour split; "
            "the two are priced differently"
        )

    for it in usage.get("iterations") or []:
        if it.get("type") != "message" or "model" in it:
            raise LedgerError(
                f"{where}: usage holds an iteration of type {it.get('type')!r}"
                f"{' on ' + str(model_with_id(it.get('model'))) if 'model' in it else ''}; "
                "the ledger does not yet know how to price it"
            )

    tier = usage.get("service_tier", "standard")
    if tier not in ("standard", None):
        raise LedgerError(f"{where}: service tier {tier!r} is not priced in the rates file")

    tools = usage.get("server_tool_use") or {}
    searches = tools.get("web_search_requests", 0) or 0

    return Call(
        agent=agent,
        model=model,
        speed=usage.get("speed") or "standard",
        geo=usage.get("inference_geo") or "global",
        tokens={
            "input": input_tokens,
            "cache_write_5m": w5,
            "cache_write_1h": w1,
            "cache_read": cache_read,
            "output": output_tokens,
        },
        web_searches=searches,
        timestamp=record.get("timestamp", ""),
        where=where,
    )


def read_calls(path: Path, agent: str, open_tail: bool = False) -> list[Call]:
    """Every billed call in one transcript file, once per message id. `open_tail`: a last line with no line break is
    one still being written, and is left for the next read instead of being an error."""
    by_id: dict[str, Call] = {}
    order: list[str] = []
    with path.open() as fh:
        for n, raw in enumerate(fh, 1):
            line = raw.strip()
            if not line:
                continue
            where = f"{path.name}:{n}"
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                if open_tail and not raw.endswith("\n"):
                    break
                raise LedgerError(f"{where}: not valid JSON ({exc})") from exc
            if record.get("type") != "assistant":
                continue
            msg = record.get("message") or {}
            if msg.get("model") == "<synthetic>":
                continue  # written locally by Claude Code (e.g. an error notice), never sent
            call = call_from_record(record, agent, where)
            content = msg.get("content")
            if isinstance(content, list):
                call.tool_use_ids = [b.get("id") for b in content
                                     if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id")]
            msg_id = msg.get("id") or f"{path.name}:{n}"
            call.msg_id = str(msg.get("id") or "")
            if msg_id in by_id:
                # While a reply streams, Claude Code may write a provisional record (output so far)
                # and then the final one under the same id. The prompt side must agree; output may
                # only grow. The last record is the billed one.
                prev = by_id[msg_id]
                prompt_side = [k for k in KINDS if k != "output"]
                if any(prev.tokens[k] != call.tokens[k] for k in prompt_side) or (
                    call.tokens["output"] < prev.tokens["output"]
                ):
                    raise LedgerError(
                        f"{where}: message {msg_id} appears again with inconsistent usage"
                    )
                call.tool_use_ids = prev.tool_use_ids + [t for t in call.tool_use_ids if t not in prev.tool_use_ids]
                by_id[msg_id] = call
                continue
            by_id[msg_id] = call
            order.append(msg_id)
    return [by_id[i] for i in order]


# ---------------------------------------------------------------- pricing


def _fast_unpriced(call: Call, rates: dict) -> bool:
    """A fast call on a model found by a check: the check reads no fast prices."""
    if call.speed != "fast" or not is_known_model(rates, call.model):
        return False
    entry = model_rates(rates, call.model)
    return bool(entry.get("found")) and "fast" not in entry


def is_estimate(call: Call, rates: dict) -> bool:
    """Whether what price_call gives for this call is an estimate rather than the model's own price."""
    return not is_known_model(rates, call.model) or _fast_unpriced(call, rates)


def price_call(call: Call, rates: dict, estimate: bool = False) -> dict:
    """Dollar cost of one call by token kind, as Decimals. A model with no entry raises, unless `estimate` is set:
    then the call is priced at the dearest model's entry (its fast tier for a fast call, if it has one). A fast call
    on a model found by a check is always priced that way (see is_estimate)."""
    estimated = _fast_unpriced(call, rates) or (estimate and not is_known_model(rates, call.model))
    entry = dearest_rates(rates) if estimated else model_rates(rates, call.model)
    if call.speed == "fast":
        if "fast" not in entry and not estimated:
            raise LedgerError(f"{call.where}: fast mode on {model_with_id(call.model)} has no fast prices")
        tier = entry.get("fast", entry)
    elif call.speed == "standard":
        tier = entry
    else:
        raise LedgerError(f"{call.where}: unknown speed {call.speed!r}")

    long_prompt = entry.get("long_prompt")
    if long_prompt is not None:
        prompt = sum(call.tokens[k] for k in KINDS if k != "output")
        if prompt > long_prompt["over_tokens"]:
            tier = long_prompt

    geo = rates["inference_geo_multiplier"].get(call.geo)
    if geo is None:
        raise LedgerError(f"{call.where}: inference region {call.geo!r} has no price multiplier")

    cost = {k: Decimal(call.tokens[k]) * tier[k] / MILLION * geo for k in KINDS}
    cost["web_search"] = Decimal(call.web_searches) * rates["web_search_per_1000"] / 1000
    return cost


# ---------------------------------------------------------------- sessions


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()


def find_transcript(session_id: str, projects: Path | None = None) -> Path:
    projects = projects or config_dir() / "projects"
    matches = sorted(projects.glob(f"*/{session_id}.jsonl"))
    if not matches:
        raise LedgerError(f"no transcript for session {session_id} under {projects}")
    if len(matches) > 1:
        raise LedgerError(f"session {session_id} found in more than one project: {matches}")
    return matches[0]


def agent_meta(meta_path: Path) -> dict:
    try:
        return json.loads(meta_path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def agent_label(meta_path: Path, agent_id: str) -> str:
    kind = agent_meta(meta_path).get("agentType") or "agent"
    return f"{kind} ({agent_id})"


def agent_tool_use_ids(transcript: Path) -> dict:
    """Sub-agent label -> the Agent tool call (tool_use_id) that started it."""
    out = {}
    for meta_path in sorted((transcript.with_suffix("") / "subagents").glob("agent-*.meta.json")):
        agent_id = meta_path.name.removeprefix("agent-").removesuffix(".meta.json")
        out[agent_label(meta_path, agent_id)] = agent_meta(meta_path).get("toolUseId")
    return out


def session_calls(transcript: Path) -> list[Call]:
    calls = read_calls(transcript, MAIN)
    sub_dir = transcript.with_suffix("") / "subagents"
    for path in sorted(sub_dir.glob("agent-*.jsonl")):
        agent_id = path.stem.removeprefix("agent-")
        label = agent_label(path.with_suffix(".meta.json"), agent_id)
        calls.extend(read_calls(path, label))
    return calls


@dataclass
class Breakdown:
    total: Decimal = Decimal(0)
    by_model: dict = field(default_factory=dict)
    by_agent: dict = field(default_factory=dict)  # agent -> {"model": set, "cost": Decimal}
    by_kind: dict = field(default_factory=dict)
    tokens_by_kind: dict = field(default_factory=dict)
    tokens_by_model: dict = field(default_factory=dict)  # model -> {input, output, cache_read, cache_write}
    calls: int = 0
    start: str = ""
    end: str = ""
    estimated_calls: int = 0  # priced as an estimate (is_estimate)

    def as_dict(self) -> dict:
        def money(d):
            return {k: str(v) for k, v in d.items()}

        return {
            "total_usd": str(self.total),
            "calls": self.calls,
            "start": self.start,
            "end": self.end,
            "by_model_usd": money(self.by_model),
            "by_agent": {
                a: {"models": sorted(v["models"]), "usd": str(v["cost"]),
                    **({"first_call": v["first_call"]} if "first_call" in v else {})}
                for a, v in self.by_agent.items()
            },
            "by_kind_usd": money(self.by_kind),
            "tokens_by_kind": dict(self.tokens_by_kind),
            "tokens_by_model_kind": {m: dict(v) for m, v in self.tokens_by_model.items()},
            **({"estimated_calls": self.estimated_calls} if self.estimated_calls else {}),
        }


def first_call_record(call: Call, cost: dict) -> dict:
    """An agent's first call: its cache write (5-minute and 1-hour apart) and cache read, with the dollars the
    cache write and read cost. That write is the harness overhead: Claude Code's prompt and tools, not the work."""
    t = call.tokens
    return {
        "cache_write_5m": t["cache_write_5m"],
        "cache_write_1h": t["cache_write_1h"],
        "cache_read": t["cache_read"],
        "overhead_usd": str(cost["cache_write_5m"] + cost["cache_write_1h"] + cost["cache_read"]),
    }


def cost_of_calls(calls: list[Call], rates: dict) -> Breakdown:
    b = Breakdown()
    zero = Decimal(0)
    for call in calls:
        cost = price_call(call, rates)
        c = sum(cost.values(), zero)
        b.total += c
        b.calls += 1
        b.estimated_calls += is_estimate(call, rates)
        b.by_model[call.model] = b.by_model.get(call.model, zero) + c
        agent = b.by_agent.setdefault(call.agent, {"models": set(), "cost": zero})
        agent["models"].add(call.model)
        agent["cost"] += c
        if "first_call" not in agent:
            agent["first_call"] = first_call_record(call, cost)
        for kind, v in cost.items():
            if v or kind in KINDS:
                b.by_kind[kind] = b.by_kind.get(kind, zero) + v
        for kind in KINDS:
            b.tokens_by_kind[kind] = b.tokens_by_kind.get(kind, 0) + call.tokens[kind]
        per = b.tokens_by_model.setdefault(call.model, {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0})
        per["input"] += call.tokens["input"]
        per["output"] += call.tokens["output"]
        per["cache_read"] += call.tokens["cache_read"]
        per["cache_write"] += call.tokens["cache_write_5m"] + call.tokens["cache_write_1h"]
        if call.web_searches:
            b.tokens_by_kind["web_searches"] = b.tokens_by_kind.get("web_searches", 0) + call.web_searches
        if call.timestamp:
            b.start = min(b.start or call.timestamp, call.timestamp)
            b.end = max(b.end, call.timestamp)
    return b


def session_cost(session_id: str, rates: dict | None = None, projects: Path | None = None) -> Breakdown:
    rates = rates or load_rates()
    return cost_of_calls(session_calls(find_transcript(session_id, projects)), rates)


def usd(value: Decimal) -> str:
    """Display dollars: cents for big amounts, more places for small ones."""
    if abs(value) >= 1:
        return f"${value:,.2f}"
    return f"${value:.4f}"
