#!/usr/bin/env python3
"""The proof of `qa.py export` (ticket 125): `prove.py <empty folder>`. It copies the sample app there as a git project,
saves a replay file from the hand-written plan below (no QA run and no model: the plan stands for one), exports it
with the real command, adds the test to the copy, and runs it with `xcodebuild test` on a simulator of its own: it
must pass, and then fail with one break planted in the copy. Needs Xcode and XcodeGen; the simulator is deleted."""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parents[2]
sys.path.insert(0, str(PLUGIN / 'scripts'))

from qa_core import plan, proc, replay, sim, verdict  # noqa: E402

BUNDLE = 'dev.foundry.qasample'
BREAK = ('Button("Activate") { active = true }', 'Button("Activate") {}')
BROKEN = 'c03'  # the criterion the break makes false


def _heading(label):
    return {'visible': {'label': label, 'type': 'Heading'}}


def _button(label):
    return {'tap': {'label': label, 'type': 'Button'}}


def _plan(screen, action, expected, result=None):
    """A criterion on a screen reached by its button on the home screen: `(as planned, as run)`."""
    planned = {'start': [_heading(screen)], 'action': action, 'screen': result or _heading(screen), 'expect': expected}
    return planned, planned | {'go': [_button(screen)]}


def _back_home():
    planned, ran = _plan('Timer', [{'tap': {'label': 'Finish'}}], [plan.FIRST], plan.FIRST)
    return planned, ran | {'screen': _heading('Sample'), 'expect': [{'visible': {'label': 'Inbox', 'type': 'Button'}}]}


PLANS = {
    'c01': _plan('Inbox', [{'tap': {'label': 'Sync'}}], [{'visible': {'label': 'Sync finished'}}]),
    'c02': _plan('Orders', [{'tap': {'label': 'Show details'}}],
                 [{'visible': {'label': 'Cancel order', 'type': 'Button'}}]),
    'c03': _plan('Account', [{'tap': {'label': 'Activate'}}], [{'visible': {'label': 'Account: On'}}]),
    'c04': _plan('Wishlist', [{'tap': {'label': 'Add wish'}}, {'swipe': 'up'}],
                 [{'visible': {'label': 'Saved items: 1'}}]),
    'c05': _back_home(),
}


def save_replay(project: Path, commit: str) -> dict:
    """The replay file of ticket 1 of `project`, in the form and by the code of a good run."""
    ticket = project / 'tickets' / '1.md'
    words = plan.ticket_criteria(ticket)
    result = {'reason': None, 'commit': commit, 'criteria': [
        {'id': f'c{n:02d}', 'text': text, 'verdict': verdict.PASS if f'c{n:02d}' in PLANS else verdict.UNSURE}
        for n, text in enumerate(words, 1)]}
    return replay.save(result, project, ticket, words, BUNDLE, {k: v[0] for k, v in PLANS.items()},
                       {k: v[1] for k, v in PLANS.items()})


def _git(project: Path, *args) -> str:
    done = subprocess.run(['git', '-C', str(project), '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=QA sample',
                           '-c', 'user.email=qa@example.invalid', '-c', 'commit.gpgsign=false', *args],
                          check=True, capture_output=True, text=True)
    return done.stdout.strip()


def make(project: Path) -> str:
    """The copy of the app as a git project of its own; returns its commit."""
    shutil.copytree(HERE.parent / 'app', project / 'app', ignore=shutil.ignore_patterns('__pycache__'))
    (project / 'xcui').mkdir()
    shutil.copy(HERE / 'project.yml', project / 'xcui' / 'project.yml')
    (project / 'tickets').mkdir()
    shutil.copy(HERE / 'export-ticket.md', project / 'tickets' / '1.md')
    (project / '.claude' / 'foundry').mkdir(parents=True)
    shutil.copy(HERE.parent / 'app' / 'qa.toml', project / '.claude' / 'foundry' / 'qa.toml')
    _git(project, 'init', '-q')
    _git(project, 'add', '-A')
    _git(project, 'commit', '-qm', 'sample')
    return _git(project, 'rev-parse', 'HEAD')


def _test(project: Path, udid: str, derived: Path, log: Path) -> tuple:
    """`(exit code, tests passed, tests failed)` of one `xcodebuild test`."""
    done = proc.run(['xcodebuild', 'test', '-project', 'QAProof.xcodeproj', '-scheme', 'QASample',
                     '-destination', f'platform=iOS Simulator,id={udid}', '-derivedDataPath', str(derived),
                     '-parallel-testing-enabled', 'NO'], cwd=project / 'xcui', timeout=1800)
    text = done.stdout + done.stderr
    log.write_text(text, encoding='utf-8')
    found = re.findall(r"Test [Cc]ase '-\[\S+ test_(c\d+)\]' (passed|failed)", text)
    return (done.returncode, sorted({c for c, how in found if how == 'passed'}),
            sorted({c for c, how in found if how == 'failed'}))


def prove(folder: Path) -> bool:
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise SystemExit(f'{folder} is not empty')
    folder = folder.resolve()
    os.environ['CLAUDE_PLUGIN_DATA'] = str(folder / 'data')
    project = folder / 'project'
    commit = make(project)
    saved = save_replay(project, commit)
    if not saved['file']:
        raise SystemExit(f'the replay file was not saved: {saved["why"]}')
    exported = folder / 'QATicket1Tests.swift'
    done = subprocess.run([sys.executable, str(PLUGIN / 'scripts' / 'qa.py'), 'export', '--project', str(project),
                           '--ticket', '1', '--out', str(exported)], capture_output=True, text=True)
    print(done.stdout + done.stderr)
    if done.returncode:
        raise SystemExit('the export failed')
    tests = json.loads(done.stdout)['tests']
    # what a build does: the file goes into the UI test target
    (project / 'xcui' / 'UITests').mkdir()
    shutil.copy(exported, project / 'xcui' / 'UITests' / exported.name)
    subprocess.run(['xcodegen', 'generate', '--spec', 'project.yml'], cwd=project / 'xcui', check=True)

    udid = sim.create(f'foundry-xcui-proof-{secrets.token_hex(4)}', *sim.pick())
    try:
        sim.boot(udid)
        good = _test(project, udid, folder / 'derived', folder / 'test-good.log')
        print(f'as it is: exit {good[0]}, passed {good[1]}, failed {good[2]} (log: {folder / "test-good.log"})')
        app = project / 'app' / 'QASample.swift'
        source = app.read_text(encoding='utf-8')
        if source.count(BREAK[0]) != 1:
            raise SystemExit('the line to break is not in the app')
        app.write_text(source.replace(*BREAK), encoding='utf-8')
        bad = _test(project, udid, folder / 'derived', folder / 'test-broken.log')
        print(f'broken:   exit {bad[0]}, passed {bad[1]}, failed {bad[2]} (log: {folder / "test-broken.log"})')
    finally:
        sim.shutdown(udid)
        sim.delete(udid)

    ok = good[0] == 0 and good[1] == tests and not good[2] and bad[0] != 0 and bad[2] == [BROKEN]
    print('PROVEN: passes on the app, fails on the break' if ok else 'NOT PROVEN')
    return ok


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('usage: prove.py <empty folder>')
    sys.exit(0 if prove(Path(sys.argv[1])) else 1)
