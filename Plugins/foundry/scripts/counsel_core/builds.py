"""Foundry's build side in the app and in Create. The runs, routines, implementation skills and rules files are the
engine's: everything here asks `orchestra.py app-data`, so their formats live in one place."""
from __future__ import annotations

import calendar
import json
import os
import re
import tempfile
import time
from pathlib import Path

from . import engine, project

NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')
RUN_ID = re.compile(r'^[A-Za-z0-9_-]*$')
WHAT_MAX = 4000
PARTS = ('routines', 'skills', 'rules')


def _ask(*args) -> dict:
    return engine._call(['app-data', *args], None, 60)


def runs(cwd: str | None, only: str = '') -> dict:
    """The implementation and port runs, newest first; only: a project's key, or 'here' for the session's own."""
    if only == 'here':
        only = project.here(cwd)
    return _ask('runs', *(['--project-key', only] if only else []))


def run(session: str, run_id: str) -> dict:
    if not (session and RUN_ID.match(session) and RUN_ID.match(run_id)):
        raise ValueError('not a run')
    return _ask('run', '--session', session, '--run', run_id)['run']


def folder_of(cwd: str | None, key: str) -> str | None:
    """The folder whose project's files to show: the picked project's, from its latest run whose folder is still
    there (the hub starts the app in no folder), else the session's."""
    if key and key not in ('here', project.here(cwd)):
        for r in runs(cwd, key)['runs']:
            if r.get('project') and os.path.isdir(os.path.join(r['project'], '.claude', 'orchestra')):
                return main_checkout(r['project'])
        return None
    return cwd


def main_checkout(folder: str) -> str:
    """A linked worktree's main checkout, when that holds the project's files too: the last run may have been in a
    worktree that is behind, or about to go. Any other folder as it is."""
    try:
        link = Path(folder, '.git').read_text()  # a linked worktree's .git is a file naming the repository's
    except OSError:
        return folder
    found = re.match(r'gitdir: (.+)/\.git/worktrees/[^/\n]+\s*$', link)
    return found[1] if found and os.path.isdir(os.path.join(found[1], '.claude', 'orchestra')) else folder


def library(cwd: str | None, key: str = '') -> dict:
    """Implementation routines, implementation skills and rules files. A project's key or 'here': that one's own, then yours. No key
    (all projects): every project's that has run an implementation, the session's first. A project's own file says which
    project it is of (`project`, its name) and where (`folder`); yours and the store's say neither."""
    if key:
        folder = folder_of(cwd, key)
        return _marked(_owned(_library_of(folder), folder))
    got = _marked(_owned(_library_of(cwd), cwd))
    got.update(default=default(), default_from='yours')  # all projects: yours; a project's own is marked on its card
    seen = {x['path'] for part in PARTS for x in got[part]}
    folders = {}
    for r in runs(cwd)['runs']:  # newest first: a project's latest folder that still holds its files
        folder, own = r.get('project'), r.get('key')
        if own and own not in folders and folder and os.path.isdir(os.path.join(folder, '.claude', 'orchestra')):
            folders[own] = (main_checkout(folder), r.get('name') or own)
    here = project.here(cwd) if cwd else ''
    for own, (folder, name) in folders.items():
        if own == here:
            continue
        found = _marked(_owned(_library_of(folder), folder, name))
        for part in PARTS:
            for x in found[part]:
                if x['path'] not in seen:
                    seen.add(x['path'])
                    got[part].append(x | {'source': name if x['source'] != 'yours' else 'yours'})
    return got


def _marked(found: dict) -> dict:
    """Marks the routine a project's own files name as its default."""
    if found.get('default_from') == 'project':
        for x in found['routines']:
            if x['name'] == found['default'] and x.get('project'):
                x['project_default'] = True
    return found


def _owned(found: dict, folder: str | None, name: str = '') -> dict:
    """Marks the files that lie in the project's folder with that project."""
    if folder:
        inside = os.path.realpath(folder) + os.sep
        for part in PARTS:
            for x in found[part]:
                if os.path.realpath(x['path']).startswith(inside):
                    x.update(project=name or os.path.basename(os.path.realpath(folder)), folder=folder)
    return found


def _library_of(cwd: str | None) -> dict:
    return _ask('library', *(['--project-dir', cwd] if cwd else []))


def set_default(name, cwd: str | None, key: str = '') -> dict:
    """The default implementation routine; '' for none. It may be any routine the list shows, a project's own among them."""
    if not (isinstance(name, str) and (name == '' or NAME.match(name))):
        raise ValueError('not a routine name')
    if name:
        item = next((x for x in library(cwd, key)['routines'] if x['name'] == name), None)
        cwd = (item or {}).get('folder') or cwd  # checked where it lives, not where the app happens to run
    return _ask('default', '--name', name, *(['--project-dir', cwd] if cwd else []))


def default(cwd: str | None = None) -> str:
    """The default implementation routine: the one the project in `cwd` keeps, else yours."""
    return _ask('default', *(['--project-dir', cwd] if cwd else []))['default']


def _with_draft(what: str, kind: str, draft, cwd: str | None) -> dict:
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
        json.dump(draft, f)
    try:
        return _ask(what, '--kind', kind, '--input', f.name, *(['--project-dir', cwd] if cwd else []))
    finally:
        os.unlink(f.name)


def check(kind: str, draft, cwd: str | None = None) -> dict:
    """{problems, lines, draft}."""
    return _with_draft('check', kind, draft, cwd or os.getcwd())


def save(kind: str, draft, cwd: str | None = None) -> dict:
    return _with_draft('save', kind, draft, cwd or os.getcwd())


def command(body: dict, cwd: str | None) -> str:
    """The `/foundry:run implement …` the New implementation form means: what to build, on a routine or a rules file or neither."""
    text = lambda k: ' '.join(str(body.get(k) or '').split())  # noqa: E731  (one line: it is a command's argument)
    what, routine, rules = text('what'), text('routine'), str(body.get('rules') or '').strip()
    if len(what) > WHAT_MAX:
        raise ValueError(f'keep what to build under {WHAT_MAX} characters, or put it in a rules file')
    if routine and rules:
        raise ValueError('pick a routine or a rules file, not both')
    if routine and not NAME.match(routine):
        raise ValueError('not a routine name')
    if rules:
        known = {r['path'] for r in library(cwd, 'here')['rules']}
        if rules not in known or '"' in rules:
            raise ValueError('not one of the rules files')
    if not (what or rules):
        raise ValueError('say what to build')
    parts = ['/foundry:run implement']
    if routine:
        parts.append(f'--routine {routine}')
    if rules:
        parts.append(f'--rules "{Path(rules)}"')
    if what:
        parts.append(what)
    return ' '.join(parts)


def with_builds(answer: dict, cwd: str | None) -> dict:
    """The app's projects (archive.projects: those with reviews) with each one's implementation runs, and the projects
    that only have builds. Without the engine, the reviews' projects as they are."""
    try:
        rows = runs(cwd)['runs']
    except ValueError:
        return answer
    found = {p['key']: p | {'builds': 0} for p in answer['projects']}
    for r in rows:
        key = r.get('key')
        if not key:
            continue
        stamp = _epoch(r.get('started'))
        p = found.setdefault(key, {'key': key, 'name': r.get('name') or key, 'reviews': 0, 'running': 0,
                                   'last_used': stamp, 'builds': 0})
        p['builds'] += 1
        p['last_used'] = max(p['last_used'], stamp)
    return answer | {'projects': sorted(found.values(), key=lambda p: p['last_used'], reverse=True)}


def _epoch(stamp) -> float:
    try:
        return float(calendar.timegm(time.strptime(stamp or '', '%Y-%m-%dT%H:%M:%SZ')))
    except ValueError:
        return 0
