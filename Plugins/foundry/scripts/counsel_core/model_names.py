# Copied by Shared/models/sync.py: do not edit.
# Change Shared/models/model_names.py, then run the sync again.
"""The name people see for a Claude model: "claude-opus-5-6" -> "Opus 5.6".

Ids stay as they are in files, settings values, JSON, records, commands and logs; only text for people is changed.
Standard library only. Ink/react/src/models.ts holds the same rules in TypeScript.
"""

from __future__ import annotations

import re

_ALIAS = re.compile(r"(haiku|sonnet|opus|fable)(\[1m\])?")
_DISPLAY = re.compile(r"Claude ([A-Z][a-z]+ \d{1,2}(?:\.\d{1,2})?)")
_ID = re.compile(r"(?:arn:\S*/)?(?:(?:[a-z]+(?:-[a-z]+)*\.)?anthropic\.|anthropic/)?claude-(.+)")
_SUFFIX = re.compile(r"(?:\[[^\]]*\]|@\d{8}|-v\d+(?::\d+)?|-\d{8}|-latest)$")
_REST = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")


def model_name(value):
    """The model's name ("Sonnet 5.6"), or `value` unchanged when it is not a Claude model."""
    if not isinstance(value, str) or not value:
        return value
    alias = _ALIAS.fullmatch(value)
    if alias:
        return alias[1].capitalize()
    display = _DISPLAY.fullmatch(value)
    if display:
        return display[1]
    found = _ID.fullmatch(value)
    if not found:
        return value
    rest = found[1]
    while _SUFFIX.search(rest):
        rest = _SUFFIX.sub("", rest)
    if not _REST.fullmatch(rest):
        return value
    words, version = [], []
    for part in rest.split("-"):
        if not part.isdigit():
            words.append(part[0].upper() + part[1:])
        elif len(part) <= 2:
            version.append(part)
    if not words:
        return value
    name = " ".join(words)
    return f"{name} {'.'.join(version)}" if version else name


def model_with_id(value):
    """For text where someone must type or copy the id: "Sonnet 5.6 (claude-sonnet-5-6)". An alias stays as typed."""
    name = model_name(value)
    if name == value or _ALIAS.fullmatch(value):
        return value
    return f"{name} ({value})"
