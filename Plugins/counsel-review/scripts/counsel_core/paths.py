"""Where counsel-review keeps its files."""
import os
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DATA = Path.home() / '.claude' / 'plugins' / 'data' / 'counsel-review-counsel-review-local'


def data_dir() -> Path:
    """The plugin's data folder (CLAUDE_PLUGIN_DATA when Claude Code sets it), created if missing."""
    d = Path(os.environ.get('CLAUDE_PLUGIN_DATA') or DEFAULT_DATA)
    d.mkdir(parents=True, exist_ok=True)
    return d


def builtin_skills_dir() -> Path:
    return PLUGIN_ROOT / 'review-skills'


def builtin_routines_dir() -> Path:
    return PLUGIN_ROOT / 'routines'


def local_dir(name: str) -> Path:
    return data_dir() / name
