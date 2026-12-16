#!/usr/bin/env python3
"""Counsel Review is now part of Foundry. This starts Foundry's mcp_server.py, for a registration or a link made with
this path."""
import runpy
import sys
from pathlib import Path

target = Path(__file__).resolve().parents[2] / 'foundry' / 'scripts' / 'mcp_server.py'
sys.path.insert(0, str(target.parent))
sys.argv[0] = str(target)
runpy.run_path(str(target), run_name='__main__')
