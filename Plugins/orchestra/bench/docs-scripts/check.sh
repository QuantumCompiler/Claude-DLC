#!/bin/bash
# Acceptance check for bench task docs-scripts. Exit 0 = pass. See task.md.
exec python3 "$(cd "$(dirname "$0")" && pwd)/check.py"
