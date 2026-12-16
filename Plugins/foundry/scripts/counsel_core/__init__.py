"""Counsel Review's helper: everything precise the review needs, with no model calls."""
import sys
from pathlib import Path

# ink_server (Ink's shared server code) is carried in the plugin: every importer of this package passes through here.
_INK_SERVER = str(Path(__file__).resolve().parents[2] / 'vendor' / 'ink-server')
if _INK_SERVER not in sys.path:
    sys.path.insert(0, _INK_SERVER)

LEVELS = ('critical', 'medium', 'low')
LEVEL_RANK = {name: i for i, name in enumerate(LEVELS)}
LEVEL_LABEL = {'critical': 'Critical', 'medium': 'Medium', 'low': 'Low'}
LEVEL_ICON = {'critical': '🔴', 'medium': '🟠', 'low': '🟡'}
MODES = ('self', 'peer')
