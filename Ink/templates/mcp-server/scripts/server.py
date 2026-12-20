#!/usr/bin/env python3
"""Entry point: a thin file that puts the server's folder on the path and calls the core."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from example_core import settings  # noqa: E402

if __name__ == '__main__':
    values, _ = settings.load(Path.cwd())
    print(values['greeting'])
