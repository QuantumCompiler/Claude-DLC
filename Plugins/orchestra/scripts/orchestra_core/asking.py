"""The Stop hook's send-back for a question the user may not see: a Conductor whose turn ends while something waits for
the user's decision, with no AskUserQuestion in that turn, is sent back once to ask it; a Lead or a Drafter that asks
in text is told where the question goes instead. It changes no gate and no permission.

Standard library only. No model calls.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import compact, project_key

TOOL = "AskUserQuestion"
TAIL = 1024 * 1024  # the most of a transcript that is read: a turn that does not start within it is left alone
LAST = 800  # the end of a reply, where a question to the user stands
KEPT = 200

_QUESTIONS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\b(?:should|shall|may|can) (?:I|we)\b[^?\n]{0,200}\?",
    r"\b(?:do|would|will) you (?:want|like|prefer|approve|allow|agree)\b[^?\n]{0,200}\?",
    r"\b(?:which|what)\b[^?\n]{0,200}\b(?:do you|would you|should I)\b[^?\n]{0,200}\?",
    r"\b(?:ok|okay|ready) to (?:merge|push|start|release|publish)\b[^?\n]{0,120}\?",
    r"\bmerge (?:it|this|them|PR ?#?\d+|the (?:pull|merge) request)\b[^?\n]{0,120}\?",
    r"\b(?:need|needs|waiting for|waiting on|awaiting) your (?:permission|approval|yes|go-ahead|decision|answer|ok)\b",
    r"\blet me know (?:which|whether)\b",
    r"\b(?:reply|send|type|say)\b[^.\n]{0,30}\bapprove [\w-]{4,}",
))
_NOT = re.compile(r"\b(?:no|not|nothing|none|never|without)\b[^.?!\n]{0,30}$", re.IGNORECASE)
# For a statement only, not a question: a contracted "not" before it, or a "will" that puts it later.
_NOT_NOW = re.compile(r"(?:n['’]t\b[^.?!\n]{0,30}|(?:\bwill|['’]ll)(?:\s+(?:still|also|only|then|again|later|probably|always|usually|normally|generally|often|sometimes|ever))*"
                      r"\s+)$", re.IGNORECASE)
# A rule, not a wait: the subject of "needs your yes" is a kind of action, not one thing. A bare "Merging needs your
# yes" or "it needs your yes" cannot be told apart from an ask, so it counts.
_CLAUSE = re.compile(r"[.?!;:,(\n]|\b(?:since|because|as|but|and|so)\b", re.IGNORECASE)
_GENERAL = re.compile(r"(?:any|each|every)\b|(?!(?:some|any|every|no)?thing\b)[a-z]+ing\b(?=\s+\S)"
                      r"(?!\s+(?:(?:it|this|that|these|those|them|the|my|our|its|their|PR|MR)\b|#|\d))", re.IGNORECASE)
_WOULD = re.compile(r"\bwould(?:\s+(?:still|also|then))*\s+$", re.IGNORECASE)


def _rule(before: str, words: str) -> bool:
    """Whether "need(s) your ..." states a standing rule."""
    if not words.lower().startswith("need"):
        return False
    return bool(_WOULD.search(before) or _GENERAL.match(_CLAUSE.split(before)[-1].strip()))


CONDUCTOR = ("Orchestra: {what}, and you did not ask with the question tool, so the user may not see it. Ask it now with "
             "AskUserQuestion (load it with ToolSearch if it is deferred), the recommended option first. If nothing "
             "needs their decision, end your turn.")
LEAD = ("Orchestra: a Lead does not ask the user. Send this question to your Conductor with SendMessage, naming the job, "
        "the options and your recommendation, then end your turn.")
DRAFTER = ("Orchestra: a Drafter does not ask the user and sends no message. End your turn with a note that names this "
           "as a question for your Lead, who takes it to the Conductor.")


def question_in(text: str) -> str | None:
    """The words that ask the user for a decision near the end of a reply, or None. Code, quoted lines and quoted
    questions are left out."""
    text = re.sub(r"```.*?(?:```|$)", " ", text or "", flags=re.DOTALL)
    text = "\n".join(line for line in text.split("\n") if not line.lstrip().startswith(">"))
    text = re.sub(r"[\"“][^\"“”\n]*\?[\"”]", " ", text).strip()[-LAST:]
    for pattern in _QUESTIONS:
        for found in pattern.finditer(text):
            before = text[:found.start()]
            words = found.group(0)
            later = not words.endswith("?") and (_NOT_NOW.search(before) or _rule(before, words))
            if not (_NOT.search(before) or later):
                return " ".join(found.group(0).split())
    return None


def _turn(path) -> tuple | None:
    """(the AskUserQuestion inputs of the turn that is ending, its last text), from the transcript's end; None when
    the turn's start is not found."""
    with open(path, "rb") as handle:
        handle.seek(0, 2)
        handle.seek(max(0, handle.tell() - TAIL))
        lines = handle.read().split(b"\n")
    asked, last = [], None
    for line in reversed(lines):
        try:
            entry = json.loads(line.decode("utf-8", "replace"))
            kind, content = entry["type"], entry["message"]["content"]
        except (ValueError, KeyError, TypeError, RecursionError):
            continue
        if entry.get("isSidechain") or entry.get("isMeta"):
            continue
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        if not isinstance(blocks, list):
            continue
        blocks = [b for b in blocks if isinstance(b, dict)]
        if kind == "user" and not any(b.get("type") == "tool_result" for b in blocks):
            return asked, last or ""
        if kind == "assistant":
            for block in reversed(blocks):
                if block.get("type") == "tool_use" and block.get("name") == TOOL:
                    asked.append(json.dumps(block.get("input")))
                elif block.get("type") == "text" and last is None:
                    last = str(block.get("text") or "")
    return None


def _waiting(data_dir, project, session: str) -> list:
    """(key, words) for each job of this Conductor's latest batches that is recorded as waiting for a decision."""
    folder = Path(data_dir) / "leads" / project_key.identify(project)["key"]
    found = []
    for path in sorted(folder.glob("*/jobs.jsonl")):
        jobs = [job for job in compact._records(path) if isinstance(job.get("batch"), int)]
        latest = max((job["batch"] for job in jobs), default=0)
        for job in jobs:
            if job["batch"] != latest or job.get("conductor_cli") != session or job.get("state") in ("done", "stopped"):
                continue
            name = f"job {job.get('id')} of {path.parent.name}"
            paused = job.get("paused")
            if isinstance(paused, dict) and paused.get("call"):
                found.append((str(paused["call"]), f"{name} is paused until the user's yes (gate call {paused['call']})"))
            from . import nest  # late: only a job with records needs it

            for one in job.get("drafters") or []:
                if isinstance(one, dict) and one.get("state") == "open" and one.get("ask") and not nest._lost(one):
                    found.append((f"ask:{path.parent.name}:{job.get('id')}:{one.get('id')}",
                                  f"{name} waits for a decision ({one['ask']})"))
    return found


def _file(data_dir, session: str) -> Path:
    return Path(data_dir) / "nest" / "asked" / f"{hashlib.sha256(session.encode()).hexdigest()}.json"


def _done(data_dir, session: str) -> list:
    try:
        kept = json.loads(_file(data_dir, session).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    return kept if isinstance(kept, list) else []


def remember(data_dir, session: str, keys: list) -> None:
    """These questions are asked or answered: none of them sends the session back again."""
    done = _done(data_dir, session)
    new = [key for key in keys if key not in done]
    if new:
        path = _file(data_dir, session)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps((done + new)[-KEPT:]), encoding="utf-8")


def send_back(data_dir, project, payload: dict) -> str | None:
    """Why this turn may not end yet, or None. Raises when something cannot be read or written: the caller then lets
    the turn end."""
    session = payload.get("session_id")
    if payload.get("stop_hook_active") or payload.get("agent_id") or not isinstance(session, str):
        return None
    role = compact.role_of(data_dir, project, session)
    if role is None:
        return None
    turn = _turn(payload["transcript_path"])
    if turn is None:
        return None
    asked, text = turn
    question = question_in(str(payload.get("last_assistant_message") or text))
    key = "text:" + hashlib.sha256(question.lower().encode()).hexdigest()[:16] if question else None
    if role != "conductor":
        # a question that names who it is for is a report to them, not to the user
        if not question or asked or re.search(r"\b(?:Conductor|Lead)\b", str(payload.get("last_assistant_message")
                                                                             or text)[-LAST:]):
            return None
        if key in _done(data_dir, session):
            return None
        remember(data_dir, session, [key])
        return LEAD if role == "lead" else DRAFTER
    waiting = _waiting(data_dir, project, session)
    if asked:  # a paused job's question names its gate call; any question covers the rest
        said = " ".join(asked)
        remember(data_dir, session, [k for k, _ in waiting if k.startswith("ask:") or k in said])
        return None
    done = _done(data_dir, session)
    new = [(k, words) for k, words in waiting if k not in done]
    if new:
        remember(data_dir, session, [k for k, _ in new] + ([key] if key else []))
        return CONDUCTOR.format(what="; ".join(words for _, words in new[:3]))
    if not question or key in done:
        return None
    remember(data_dir, session, [key])
    return CONDUCTOR.format(what=f"your reply asks the user in text ({question[:120]!r})")
