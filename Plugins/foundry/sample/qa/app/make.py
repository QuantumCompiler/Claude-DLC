#!/usr/bin/env python3
"""Puts the sample app in a folder as a git project of its own, ready for `qa.py`: `make.py <new folder>`.

`make.py --plant <made folder>` then commits three changes to it, for a rehearsal of `qa tests run all` after a good
run: a break (Bet $5 no longer says 'Bet placed'), a changed screen ('Show details' on Orders is now 'Details') and a
hang (Sync blocks the app). The hang does not reach the time limit: the blocked app is not kept in front, and its test
comes out 'could not check: another app came to the front' after about 45 s. It also sets the waits in that project's
qa.toml."""
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLANTS = (('note = "Bet placed"', 'note = "Bet lost"'),
          ('Button("Show details")', 'Button("Details")'),
          ('Task { try? await Task.sleep(for: .seconds(2)); synced = true }', 'Thread.sleep(forTimeInterval: 3600)'))
# a passing criterion takes 25 to 45 s on the simulator, and a fail is tried twice
LIMITS = '\n[limits]\nwait_seconds = 5\ntest_seconds = 150\n'


def _git(dest: Path, *args) -> None:
    subprocess.run(['git', '-C', str(dest), '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=QA sample',
                    '-c', 'user.email=qa@example.invalid', '-c', 'commit.gpgsign=false', *args], check=True)


def make(dest) -> Path:
    dest = Path(dest)
    (dest / '.claude' / 'foundry').mkdir(parents=True)
    for name in ('QASample.swift', 'Info.plist'):
        shutil.copy(HERE / name, dest / name)
    shutil.copy(HERE / 'qa.toml', dest / '.claude' / 'foundry' / 'qa.toml')
    for args in (['init', '-q'], ['add', 'QASample.swift', 'Info.plist'], ['commit', '-qm', 'sample']):
        _git(dest, *args)
    return dest


def plant(dest) -> Path:
    dest = Path(dest)
    source = dest / 'QASample.swift'
    text = source.read_text()
    for old, new in PLANTS:
        if text.count(old) != 1:
            raise SystemExit(f'make.py: {old!r} is not in {source} once')
        text = text.replace(old, new)
    source.write_text(text)
    settings = dest / '.claude' / 'foundry' / 'qa.toml'
    if '[limits]' not in settings.read_text():
        settings.write_text(settings.read_text() + LIMITS)
    _git(dest, 'commit', '-qm', 'planted: a break, a changed screen and a hang', 'QASample.swift')
    return dest


if __name__ == '__main__':
    print(plant(sys.argv[2]) if sys.argv[1] == '--plant' else make(sys.argv[1]))
