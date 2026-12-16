#!/usr/bin/env python3
"""Copy Shared/projects/project_key.py into a plugin's folder, or check that the copy is current.

    python3 Shared/projects/sync.py <folder>            write <folder>/project_key.py
    python3 Shared/projects/sync.py <folder> --check    exit 1 when the copy is missing, edited or older
"""

from __future__ import annotations

import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "project_key.py"
HEADER = (
    "# Copied by Shared/projects/sync.py: do not edit.\n"
    "# Change Shared/projects/project_key.py, then run the sync again.\n"
)


def expected() -> str:
    return HEADER + SOURCE.read_text()


def main(argv: list[str]) -> int:
    check = "--check" in argv
    folders = [a for a in argv if a != "--check"]
    if len(folders) != 1:
        print("Usage: python3 Shared/projects/sync.py <folder> [--check]", file=sys.stderr)
        return 2
    target = Path(folders[0]) / "project_key.py"
    want = expected()
    if check:
        if not target.is_file():
            print(f"{target} is missing: run Shared/projects/sync.py {folders[0]}")
            return 1
        if target.read_text() != want:
            print(f"{target} differs from Shared/projects/project_key.py: run Shared/projects/sync.py {folders[0]}")
            return 1
        print(f"{target} is current")
        return 0
    if not target.parent.is_dir():
        print(f"{target.parent} is not a folder", file=sys.stderr)
        return 2
    target.write_text(want)
    print(f"Wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
