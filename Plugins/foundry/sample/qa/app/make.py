#!/usr/bin/env python3
"""Puts the sample app in a folder as a git project of its own, ready for `qa.py`: `make.py <new folder>`."""
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def make(dest) -> Path:
    dest = Path(dest)
    (dest / '.claude' / 'foundry').mkdir(parents=True)
    for name in ('QASample.swift', 'Info.plist'):
        shutil.copy(HERE / name, dest / name)
    shutil.copy(HERE / 'qa.toml', dest / '.claude' / 'foundry' / 'qa.toml')
    git = ['git', '-C', str(dest), '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=QA sample',
           '-c', 'user.email=qa@example.invalid', '-c', 'commit.gpgsign=false']
    for args in (['init', '-q'], ['add', 'QASample.swift', 'Info.plist'], ['commit', '-qm', 'sample']):
        subprocess.run(git + args, check=True)
    return dest


if __name__ == '__main__':
    print(make(sys.argv[1]))
