#!/usr/bin/env python3
"""The UserPromptSubmit hook for Atelier's old command name. Standard library only.

Reads the hook's JSON on stdin. When the prompt is `/atelier:review`, alone or with arguments, it adds context that
sends the session to `/atelier:design`; for anything else it prints nothing. It always exits 0.
"""
# Remove this file and hooks/hooks.json in the third release after 1.2.0.
from __future__ import annotations

import json
import re
import sys

OLD = re.compile(r"/atelier:review(?:\s+(.*))?", re.S)


def context(prompt: str) -> str | None:
    """The context to add for a prompt that uses the old name, else None."""
    m = OLD.fullmatch(prompt)
    if not m:
        return None
    args = m.group(1)
    passed = f"these arguments, as they were typed:\n{args}" if args else "no arguments."
    return ("The person typed the old name /atelier:review. First say in one line that it is now /atelier:design. "
            f"Then call the Skill tool with skill atelier:design and {passed}")


def main() -> int:
    try:
        prompt = json.loads(sys.stdin.buffer.read())["prompt"]
    except (ValueError, KeyError, TypeError):
        return 0
    text = context(prompt) if isinstance(prompt, str) else None
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
