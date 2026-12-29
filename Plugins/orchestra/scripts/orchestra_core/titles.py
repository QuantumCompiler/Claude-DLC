"""The titles of nested sessions: `Conductor`, `<Plugin> Lead` and `<Plugin> Drafter - <ticket or short name>
<Activity>`. Orchestra builds every one; no session makes up its own.

Standard library only, Python 3.9 and later. personas is imported when it is needed, never at import time.
"""

from __future__ import annotations

MAX_TITLE = 60

# The activity words of a plugin that declares none in a persona.json, by plugin and activity.
WORDS = {
    "foundry": {"implement": "Coding", "port": "Porting", "review": "Reviewing", "fix": "Fixing", "test": "Testing"},
    "charter": {"write": "Writing", "spec-to-tickets": "Planning", "publish": "Publishing", "fix": "Fixing"},
    "compass": {"idea-to-spec": "Writing", "spec-review": "Reviewing", "spec-fix": "Fixing",
                "research": "Researching", "feedback-digest": "Digesting"},
    "atelier": {"ui-spec": "Designing", "ui-review": "Reviewing", "fix": "Fixing"},
    "orchestra": {"implement": "Coding", "review": "Reviewing", "fix": "Fixing", "test": "Testing"},
}

# The words every real plugin takes, listed or not: one installed, or one in WORDS. A plugin's own word for one of
# these wins. They add no tools.
COMMON = {"implement": "Coding", "fix": "Fixing", "write": "Writing", "docs": "Documenting"}


class TitleError(ValueError):
    """A title cannot be built from what was given."""


def words(plugin: str) -> dict[str, str]:
    """A plugin's activity words: its persona's, or the built-in ones when it declares none, and for a real plugin
    the common ones it has no word of its own for."""
    from . import personas
    own = personas.words(plugin) or WORDS.get(plugin, {})
    return {**COMMON, **own} if plugin in WORDS or plugin in personas.installed() else own


def known() -> str:
    """Every known activity, as `<plugin>:<activity>`."""
    from . import personas
    plugins = dict.fromkeys([*personas.installed(), *WORDS])
    return ", ".join(f"{plugin}:{activity}" for plugin in plugins for activity in words(plugin))


def activity_word(plugin: str, activity: str) -> str:
    word = words(plugin).get(activity)
    if word is None:
        raise TitleError(f"{plugin}:{activity} is not a known activity; the known ones are {known()}")
    return word


def plugin_title(plugin: str) -> str:
    from . import personas
    return personas.title(plugin)


def conductor() -> str:
    return "Conductor"


def lead(plugin: str) -> str:
    return f"{plugin_title(plugin)} Lead"


def spare(plugin: str, number: int = 1) -> str:
    """The title of a Drafter that has no job yet."""
    return f"{plugin_title(plugin)} Drafter - spare" + (f" {number}" if number > 1 else "")


def drafter(plugin: str, subject, activity: str, number: int = 1, attempt: int = 1, moved_up: bool = False) -> str:
    """A Drafter's title. `subject` is the ticket or short name: the only part cut to keep within MAX_TITLE."""
    word = activity_word(plugin, activity)
    subject = " ".join(str(subject or "").split())
    if not subject:
        raise TitleError("a Drafter's title needs a ticket or a short name")
    suffix = ((f" {number}" if number > 1 else "") + (f" (try {attempt})" if attempt > 1 else "")
              + (" (Sonnet)" if moved_up else ""))
    head, tail = f"{plugin_title(plugin)} Drafter - ", f" {word}{suffix}"
    room = MAX_TITLE - len(head) - len(tail)
    if room < 1:
        raise TitleError(f"the title would be longer than {MAX_TITLE} characters")
    return head + subject[:room].rstrip() + tail
