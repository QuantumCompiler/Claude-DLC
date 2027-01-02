"""A problem the tester found, kept as a test and replayed with no model.

What is saved comes from the recorded run, never from the agent's words: the steps that led to the problem since the
app was last started fresh, and what the screen held when the problem was noted. Kept in Foundry's data folder, as the
other saved tests are; it is written into a project only by `save`, after a yes.

A replay walks the steps through the tester's own guard (`careful.py`), so a step that may not be taken is refused
whoever wrote the file, and answers one of three things:

- `still there`: the app ends again (a crash), or its screen reads and looks as it did when the problem was noted.
- `gone`: only where code can be sure: the app no longer ends, or the tap that changed nothing now changes something.
- `could not check`: the screen could not be reached, or it was reached and code cannot tell. Never a pass.

A file read back is data from disk: it must be whole and have the form of one."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from . import QaError, config, library, observe, pixels, proc, purchase, record, replay, source, tester

FORMAT, VERSION = 'foundry-qa-problem', 1
RUN_FORMAT = 'foundry-qa-problem-run'
RUN_FILE = 'problems.json'
SUFFIX = '.problem.json'
STILL, GONE, UNSURE = 'still there', 'gone', 'could not check'
PREFIX = 'bug-'
NAME = re.compile(r'bug-[0-9a-f]{8}')
ALL = 'problems'
ACTIONS = ('tap', 'type', 'swipe', 'back', 'key', 'appearance', 'text_size')
HOW = ('x', 'y', 'text', 'direction', 'value')
PRESSABLE = ('Button', 'Link', 'Cell', 'RadioButton', 'CheckBox', 'Switch', 'MenuItem', 'PopUpButton')
MOST_STEPS = 60
MOST_BYTES = 1 << 20
SPECK = 0.0002  # the share of a picture's pixels that may differ and still be the same screen
STILLS = 8  # screenshots taken at most, waiting for two that are the same


# ---------- what a screen held ----------

def signature(elements: list) -> list:
    """`[type, name, value]` of everything on screen, in order."""
    return [[str(e['type']), str(e['label'] or ''), str(e['value'] if e['value'] is not None else '')]
            for e in elements[1:] if e['on_screen']]


def shot(one, name: str) -> Path | None:
    """A screenshot kept in the run's work folder, once two in a row are the same: the element list settles before an
    animation has ended. None when it cannot be had, which only means code cannot say."""
    try:
        file, last = one.run.work / 'tmp' / name, None
        for _ in range(STILLS):
            one.run.axe().screenshot(file)
            now = Path(file).read_bytes()
            if now == last:
                break
            last = now
            time.sleep(tester.POLL)
        return file
    except (QaError, OSError, TypeError):
        return None


def picture(one, png: Path | None, screen: dict) -> str | None:
    """A hash of the picture without the status bar and the home indicator, at one pixel for each point."""
    if png is None:
        return None
    try:
        small = png.with_name(f'{png.stem}-points.png')
        done = proc.run(['sips', '-z', str(round(screen['height'])), str(round(screen['width'])), str(png),
                         '--out', str(small)], timeout=60)
        if done.returncode:
            return None
        width, height, rows = pixels.read_png(small)
        digest = hashlib.sha256(f'{width}x{height}'.encode())
        for y in range(pixels.TOP, height - pixels.BOTTOM):
            digest.update(rows[y])
        return digest.hexdigest()
    except (QaError, OSError, TypeError):
        return None


def alike(first: Path | None, second: Path | None, points: float) -> bool | None:
    """Whether two pictures of one run show the same, but for the few pixels a fading button leaves. `points` is
    the screen's width. None when they cannot be compared."""
    try:
        width, height, one = pixels.read_png(first)
        other_width, other_height, two = pixels.read_png(second)
        if (width, height) != (other_width, other_height):
            return False
        scale, most, found = width / points, width * height * SPECK, 0
        for y in range(round(pixels.TOP * scale), height - round(pixels.BOTTOM * scale)):
            a, b = one[y], two[y]
            if a == b:
                continue
            step = len(a) // width
            found += sum(any(abs(a[i + c] - b[i + c]) > pixels.DIFFERENT for c in range(3))
                         for i in range(0, len(a), step))
            if found > most:
                return False
        return True
    except (QaError, OSError, TypeError, ZeroDivisionError):
        return None


def mark(one) -> dict | None:
    """What the screen shows of a problem as it is noted: `crash`, `nothing` (the last tap changed nothing) or
    `screen` (what it reads and looks like). None when it cannot be read."""
    try:
        if not one._alive():
            return {'kind': 'crash'}
        one._settle()
        elements = one._read()
        now = signature(elements)
        last = one.path[-1] if one.path else None
        if (last and last['action'] == 'tap' and (last.get('target') or {}).get('type') in PRESSABLE
                and last.get('before') == now):  # by the list: a picture of that moment may be mid-animation
            return {'kind': 'nothing', 'known': _known(now)}
        return {'kind': 'screen', 'list': now, 'picture': picture(one, shot(one, 'noted.png'), elements[0]['frame'])}
    except (QaError, OSError):
        return None


def _known(items: list) -> list:
    """What a screen is known by: the type and name of its headings, buttons, tabs and links with steady words."""
    found = []
    for kind, label, _ in items:
        if kind in library.KNOWN and library.steady(label) and [kind, label] not in found:
            found.append([kind, label])
    return found[:library.MOST_KNOWN]


# ---------- the record of a run ----------

def _step(step: dict) -> dict:
    return {'action': step['action'], **{k: step.get(k) for k in HOW}, 'target': step.get('target')}


def keep_run(one) -> None:
    """Writes beside the report what `tests keep` needs of it. The account the tester typed is never in a step."""
    if not one.root or not one.problems:
        return
    data = {'format': RUN_FORMAT, 'version': VERSION, 'root': str(one.root),
            'project': replay.digest(str(source.common_dir(one.root)))[:16], 'commit': one.sha,
            'bundle_id': one.bundle,
            'problems': [{'number': n, 'title': p['title'], 'kind': p['kind'], 'times': p['times'],
                          'mark': p.get('mark'), 'steps': [_step(s) for s in p['path']]}
                         for n, p in enumerate(one.problems, 1)]}
    replay._write(one.out / RUN_FILE, data)


# ---------- the form of a saved test ----------

def _text(value, limit=2000) -> bool:
    return value is None or (isinstance(value, str) and len(value) <= limit)


def _real(value) -> bool:
    return value is None or (type(value) in (int, float) and abs(value) < 100000)


def _items(value, size: int) -> bool:
    return isinstance(value, list) and all(isinstance(p, list) and len(p) == size
                                           and all(isinstance(x, str) for x in p) for p in value)


def refused(test) -> str | None:
    """Why a saved problem must not be replayed, or None. The guard judges each step again as it is taken."""
    if not isinstance(test, dict) or not all(isinstance(test.get(k), str) and test[k]
                                             for k in ('name', 'title', 'bundle_id', 'commit')):
        return 'it has a form it must not'
    steps = test.get('steps')
    if not isinstance(steps, list) or not 0 < len(steps) <= MOST_STEPS:
        return f'its steps are not a list of at most {MOST_STEPS}'
    for step in steps:
        if not (isinstance(step, dict) and set(step) <= {'action', 'target', *HOW} and step.get('action') in ACTIONS
                and _text(step.get('text')) and _text(step.get('direction'), 10) and _text(step.get('value'), 40)
                and _real(step.get('x')) and _real(step.get('y'))):
            return 'a step has a form it must not'
        target = step.get('target')
        if target is not None and not (isinstance(target, dict) and set(target) <= {'type', 'label', 'x', 'y'}
                                       and _text(target.get('type'), 40) and _text(target.get('label'))
                                       and _real(target.get('x')) and _real(target.get('y'))
                                       and target.get('x') is not None and target.get('y') is not None):
            return 'a step has a form it must not'
        if step['action'] == 'tap' and target is None:
            return 'a tap has no recorded target'
        if step['action'] == 'type' and step.get('value') in ('account_email', 'account_password'):
            return 'it types a test account, which is never saved'
    found = test.get('mark')
    kind = found.get('kind') if isinstance(found, dict) else None
    if kind == 'crash':
        return None
    if kind == 'nothing' and _items(found.get('known'), 2) and steps[-1]['action'] == 'tap':
        return None
    if kind == 'screen' and _items(found.get('list'), 3) and _text(found.get('picture')):
        return None
    return 'what it expects has a form it must not'


def read(file: Path) -> dict:
    """A saved problem as it is on disk, whole and unchanged; a QaError else."""
    try:
        if file.is_symlink() or file.stat().st_size > MOST_BYTES:
            raise QaError('the saved problem is a link or too large')
        data = json.loads(file.read_text(encoding='utf-8'))
        whole = isinstance(data, dict) and data.pop('sha256', None) == replay.digest(data)
    except FileNotFoundError:
        raise QaError('there is no saved problem of this name') from None
    except (OSError, ValueError, RecursionError) as e:
        raise QaError(f'the saved problem could not be read: {e}') from None
    if not isinstance(data, dict) or data.get('format') != FORMAT or data.get('version') != VERSION:
        raise QaError('the saved problem does not have the form of one')
    if not whole:
        raise QaError('the saved problem was changed or is damaged: its sha256 does not match')
    why = refused(data)
    if why:
        raise QaError(f'the saved problem is refused: {why}')
    return data


# ---------- where they are ----------

def _own_folder(root) -> Path:
    return library._folder(root, 'problems')


def _files(root) -> dict:
    """`{name: file}`: your own, and the project's where you have none of the name."""
    found = {}
    try:
        folder = library.project_folder(root)
    except QaError:
        folder = None
    for file in folder.glob(f'{PREFIX}*{SUFFIX}') if folder else []:
        name = file.name[:-len(SUFFIX)]
        if NAME.fullmatch(name):
            found[name] = file
    for file in _own_folder(root).glob(f'{PREFIX}*.json'):
        if NAME.fullmatch(file.stem):
            found[file.stem] = file
    return dict(sorted(found.items()))


def _named(root, name: str) -> Path:
    files = _files(root)
    if name not in files:
        raise QaError('there is no saved problem of this name: `qa tests` lists them')
    return files[name]


def keep(project, run_dir, number) -> dict:
    """Saves one problem of a run as a test, when the user asks for it. `run_dir` is the folder of its report."""
    root = library._root(project)
    try:
        data = json.loads((Path(run_dir) / RUN_FILE).read_text(encoding='utf-8'))
        if data['format'] != RUN_FORMAT or data['version'] != VERSION:
            raise ValueError
        found = {p['number']: p for p in data['problems']}
        problem = found[int(number)]
        if data['project'] != replay.digest(str(source.common_dir(root)))[:16]:
            raise QaError('that report is of another project')
    except QaError:
        raise
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise QaError('there is no such problem in that report folder') from None
    if problem['kind'] == 'untried':
        raise QaError('that is a note of something not tried, not a problem')
    if problem['times'] != [True] * tester.TIMES:
        raise QaError('it was not seen every time it was tried again, so a replay could not tell whether it is gone')
    if not problem.get('mark'):
        raise QaError('the screen could not be read when it was noted')
    test = {'format': FORMAT, 'version': VERSION, 'title': problem['title'], 'bundle_id': data['bundle_id'],
            'commit': data['commit'], 'mark': problem['mark'], 'steps': problem['steps']}
    test['name'] = PREFIX + replay.digest([test['steps'], test['mark']['kind'], test['bundle_id']])[:8]
    why = refused(test)
    if why:
        raise QaError(f'it cannot be saved: {why}')
    test['saved_at'] = library.now()
    test['sha256'] = replay.digest(test)
    file = _own_folder(root) / f'{test["name"]}.json'
    replay.keep_previous(file)
    replay._write(file, test)
    library.remember(root)
    return {'status': 'ok', 'name': test['name'], 'title': test['title'], 'steps': len(test['steps']),
            'expects': test['mark']['kind'], 'file': str(file)}


def listing(root) -> list:
    if isinstance(root, library.Saved):
        folder = _own_folder(root)
        files = {f.stem: f for f in folder.glob(f'{PREFIX}*.json') if NAME.fullmatch(f.stem)}
    else:
        files = _files(root)
    out = []
    for name, file in sorted(files.items()):
        entry = {'name': name, 'file': str(file), 'source': 'yours' if file.parent == _own_folder(root) else 'project'}
        try:
            data = read(file)
            entry |= {'title': data['title'], 'expects': data['mark']['kind'], 'steps': len(data['steps']),
                      'commit': data['commit'], 'saved_at': data.get('saved_at')}
        except (QaError, OSError) as e:
            entry['problem'] = str(e)
        entry['last'] = _last(root, name)
        out.append(entry)
    return out


def _last(root, name: str) -> dict | None:
    try:
        data = json.loads((library._folder(root, 'results') / f'{name}.problem.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def remove(project, name: str, asked: bool = False) -> dict:
    """Moves your saved problem away, after a yes. `back` brings it back."""
    root = library._root(project)
    file = _own_folder(root) / f'{name}.json'
    if not NAME.fullmatch(name) or not file.is_file():
        raise QaError('there is no saved problem of your own of this name')
    gone = _own_folder(root) / 'removed' / f'{name}~{time.time_ns()}.json'
    if not asked:
        return {'status': 'ask', 'ask': 'remove', 'line': f'Remove the saved problem {name}? It is moved to '
                f'{gone.parent}, and `qa tests back {name}` brings it back.'}
    record.private_dir(gone.parent)
    os.replace(file, gone)
    return {'status': 'ok', 'removed': name, 'moved_to': str(gone)}


def back(project, name: str) -> dict:
    root = library._root(project)
    if not NAME.fullmatch(name):
        raise QaError('there is no saved problem of this name')
    file = _own_folder(root) / f'{name}.json'
    if file.is_file():
        earlier = replay.previous_of(file)
        if not earlier.is_file():
            raise QaError('there is no earlier version of it')
        library._swap(file, earlier)
        return {'status': 'ok', 'name': name, 'file': str(file)}
    gone = sorted((_own_folder(root) / 'removed').glob(f'{name}~*.json'),
                  key=lambda p: int(p.stem.rsplit('~', 1)[1]))
    if not gone:
        raise QaError('there is no saved problem of this name')
    os.replace(gone[-1], file)
    return {'status': 'ok', 'restored': name, 'file': str(file)}


def save(project, name: str, asked: bool = False) -> dict:
    """Writes your saved problem (or `problems`: all of them) into the project's tests folder, after a yes. Nothing is
    committed, and one that holds a value that may be a secret is held back."""
    root = library._root(project)
    folder, top = library.project_folder(root), root.resolve()
    mine = {f.stem: f for f in _own_folder(root).glob(f'{PREFIX}*.json') if NAME.fullmatch(f.stem)}
    names = sorted(mine) if name == ALL else [name]
    if not names or not set(names) <= set(mine):
        raise QaError('there is no saved problem of your own of this name')
    values = library._launch_values(root)
    files, writes = [], []
    for one in names:
        data = read(mine[one])
        target = folder / f'{one}{SUFFIX}'
        entry = {'name': one, 'path': target.relative_to(top).as_posix()}
        files.append(entry)
        typed = [str(s.get('text')) for s in data['steps'] if s['action'] == 'type']
        held = [data['steps'], data['mark'], data['title']]
        if (any(library.TOKEN_SHAPE.search(t) for t in typed)
                or any(value in text for text in library._strings(held) for value in values)):
            entry |= {'state': 'refused', 'reason': library.SECRET_WHY}
            continue
        data['sha256'] = replay.digest(data)
        text = json.dumps(data, indent=2, sort_keys=True) + '\n'
        there = None
        if os.path.lexists(target):
            if target.is_symlink() or not target.is_file():
                entry |= {'state': 'refused', 'reason': 'what is there is not a file, so it is not written over'}
                continue
            there = target.read_text(encoding='utf-8', errors='replace')
            if FORMAT not in there:
                entry |= {'state': 'refused', 'reason': "what is there is not a test file of Foundry's"}
                continue
        entry['state'] = 'new' if there is None else 'same' if there == text else 'replaces'
        if entry['state'] != 'same':
            entry['content'] = text
            writes.append((target, text))
    if writes and not asked:
        return {'status': 'ask', 'ask': 'save', 'files': files,
                'line': f'Write {len(writes)} test file(s) into {folder.relative_to(top).as_posix()}/? They hold the '
                        'names and values that were on the screen. Nothing is committed.'}
    for target, text in writes:
        folder.mkdir(parents=True, exist_ok=True)
        library.project_folder(root)  # still inside, now that it is there
        temporary = target.with_name(f'{target.name}.{secrets.token_hex(4)}.tmp')
        try:
            with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644), 'w', encoding='utf-8') as out:
                out.write(text)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
    return {'status': 'ok', 'written': [t.relative_to(top).as_posix() for t, _ in writes], 'files': files}


# ---------- the replay ----------

def _locate(elements: list, target: dict) -> dict | None:
    """The element a recorded tap was on: the one of that type and name, else, where there are several or it had no
    name, the one of that kind at the recorded place. None: it is not there."""
    at = (target['x'], target['y'])

    def holds(e):
        f = e['frame']
        return f['x'] <= at[0] <= f['x'] + f['width'] and f['y'] <= at[1] <= f['y'] + f['height']

    here = [e for e in elements[1:] if e['on_screen'] and e['type'] == target.get('type')]
    if target.get('label'):
        same = [e for e in here if e['label'] == target['label']]
        if len(same) > 1:
            same = [e for e in same if holds(e)]
        return same[0] if len(same) == 1 else None
    if not target.get('type'):
        return {'frame': {'x': at[0], 'y': at[1], 'width': 0, 'height': 0}}  # a bare spot, judged by the guard
    unnamed = [e for e in here if not e['label'] and holds(e)]
    return unnamed[0] if len(unnamed) == 1 else None


def attempt(one, test: dict) -> tuple:
    """`(status, reason)` of one walk through a saved problem on `one`, a tester that is replaying."""
    if test['bundle_id'] != one.bundle:
        return UNSURE, 'the app that was built is not the one this problem was found in'
    one.replaying = True
    one._fresh()
    found, steps = test['mark'], test['steps']
    before = looked = None
    for i, step in enumerate(steps, 1):
        at = f'step {i} of {len(steps)}'
        if not one._alive():
            return UNSURE, f'the screen could not be reached: the app ended before {at}'
        how = {k: step.get(k) for k in HOW}
        last_of_nothing = i == len(steps) and found['kind'] == 'nothing'
        if step['action'] == 'tap':
            target = step['target']
            one._settle()
            elements = one._read()
            element = _locate(elements, target)
            if element is None:
                name = f'"{target["label"]}"' if target.get('label') else 'an unnamed control'
                return UNSURE, f'the screen could not be reached: at {at} there is no {target.get("type")} {name}'
            f = element['frame']
            how['x'], how['y'] = f['x'] + f['width'] / 2, f['y'] + f['height'] / 2
            if last_of_nothing:
                before = signature(elements)
                shown = [p[:2] for p in before]
                missing = [p for p in found['known'] if p not in shown]
                if missing:
                    return UNSURE, f'the screen could not be reached: before {at} it does not show {_said(missing)}'
                looked = shot(one, 'before.png')
        line = one._do(step['action'], **how)
        if 'NOT DONE' in line:
            return UNSURE, f'{at} was not done: {line.split("NOT DONE, ", 1)[-1]}'
    time.sleep(tester.SETTLE if found['kind'] == 'crash' else observe.SETTLE)
    if not one._alive():
        return (STILL, 'the app ended again') if found['kind'] == 'crash' else (
            UNSURE, 'the app ended, which the saved problem was not about')
    if found['kind'] == 'crash':
        return GONE, 'every step was done and the app is still running'
    one._settle()
    elements = one._read()
    if one._elsewhere(elements):
        return UNSURE, 'the app is not in front at the end'
    now, png = signature(elements), shot(one, 'end.png')
    if found['kind'] == 'nothing':
        if now != before:
            return GONE, 'the tap that changed nothing now changes the screen'
        if alike(looked, png, elements[0]['frame']['width']):
            return STILL, 'the tap still changes nothing'
        return UNSURE, 'the screen reads as before the tap, but its picture differs: look at it'
    looks = picture(one, png, elements[0]['frame'])
    if now == found['list']:
        if looks and looks == found['picture']:
            return STILL, 'the screen reads and looks as it did when the problem was noted'
        return UNSURE, 'the screen reads as it did, but its picture differs and code cannot tell why: look at it'
    missing = [p for p in found['list'] if p not in now]
    new = [p for p in now if p not in found['list']]
    return UNSURE, ('the screen was reached but is not as it was, so it may or may not be fixed: look at it. '
                    + '; '.join(filter(None, [missing and f'no longer: {_said(missing)}',
                                              new and f'new: {_said(new)}'])))


def _said(pairs: list) -> str:
    return ', '.join(' '.join(f'{p[0]} {p[1]!r}{f" = {p[2]!r}" if len(p) > 2 and p[2] else ""}'.split())[:60]
                     for p in pairs[:4]) + (f' and {len(pairs) - 4} more' if len(pairs) > 4 else '')


def judge(one, test: dict) -> tuple:
    """One walk, and a second where the first says `still there` or `gone`: they have to agree."""
    first = attempt(one, test)
    if first[0] == UNSURE:
        return first
    second = attempt(one, test)
    if second[0] == first[0]:
        return first
    return UNSURE, f'two tries disagree: {first[0]} ({first[1]}); then {second[0]} ({second[1]})'


def overall(results: list) -> str:
    said = [r['status'] for r in results]
    return STILL if STILL in said else UNSURE if UNSURE in said or not said else GONE


def run(project, name: str, commit: str = 'HEAD', config_file=None, allow_network: bool = False,
        asked: bool = False) -> dict:
    """Replays a saved problem, or `problems`: every one, on one build, with no model."""
    root = library._root(project)
    names = list(_files(root)) if name == ALL else [name]
    if not names:
        raise QaError('there is no saved problem of this project')
    tests, results = [], []
    for each in names:
        try:
            tests.append(read(_named(root, each)))
        except (QaError, OSError) as e:
            results.append({'name': each, 'title': None, 'status': UNSURE, 'reason': str(e)})
    report = None
    if tests:
        one, other = tester.start(root, 'replay saved problems', commit, asked, allow_network,
                                  config_file=config_file)
        if not one:
            # which yes it wants: answering the wrong one would ask for ever
            question = tester.ask_first(root, config.load(root, config_file), commit, asked, allow_network)
            network = question is not None and question[0] == 'allow_network'
            return {'status': 'ask', 'ask': 'network' if network else 'run', 'line': other}
        close = other
        report = str(one.out)
        try:
            for test in tests:
                try:
                    status, reason = judge(one, test)
                except purchase.SheetUp as e:
                    status, reason = UNSURE, str(e)
                except QaError as e:
                    status, reason = UNSURE, f'the screen could not be reached: {e}'
                results.append({'name': test['name'], 'title': test['title'], 'status': status, 'reason': reason})
        finally:
            left = close()
        for entry in results:
            replay._write(library._folder(root, 'results') / f'{entry["name"]}.problem.json',
                          {'when': library.now(), 'status': entry['status'], 'reason': entry['reason']})
        library.remember(root)
        if left:
            return {'status': overall(results), 'problems': results, 'screenshots': report, 'left': left}
    return {'status': overall(results), 'problems': results, 'screenshots': report}
