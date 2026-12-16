"""Orchestra's local logic: settings, and later the ledger, cache and controller."""
import sys
from pathlib import Path

# ink_server (Ink's shared server code) is carried in the plugin: every importer of this package passes through here.
_INK_SERVER = str(Path(__file__).resolve().parents[2] / "vendor" / "ink-server")
if _INK_SERVER not in sys.path:
    sys.path.insert(0, _INK_SERVER)
