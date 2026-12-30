"""The installed AXe program: its state, the closed list of commands it may be given, and what it reads.

AXe can do far more than QA needs (run an agent, serve others, shut down every simulator, drive a real iPhone), so
every command line is built here and only for a simulator the run made."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

from . import QaError, proc, purchase

INSTALL = 'brew install cameroncooke/axe/axe'
ALLOWED = ('describe-ui', 'tap', 'type', 'swipe', 'gesture', 'key', 'button', 'screenshot', 'settings', 'displays',
           'hinge', 'rotate', 'doctor', 'list-simulators')
REFUSED = ('--udid', '--device-set', '--restart-device-service', '--restart-simulator-service', '--agent', '--file',
           '--input-mode')


def state() -> dict:
    """`{state, version, warning, install}`; state is ok, missing, old, too new or broken. Never installs."""
    found = {'state': 'ok', 'version': None, 'warning': None, 'install': None}
    if shutil.which('axe') is None:
        return found | {'state': 'missing', 'install': INSTALL}
    try:
        done = proc.run(['axe', '--version'], timeout=30)
    except (OSError, subprocess.SubprocessError):
        return found | {'state': 'broken'}
    m = re.search(r'(\d+)\.(\d+)\.(\d+)', done.stdout)
    if done.returncode or not m:
        return found | {'state': 'broken'}
    version = tuple(int(n) for n in m.groups())
    found['version'] = m.group(0)
    if version < (2, 3, 0):
        found['state'] = 'old'
    elif version >= (3, 0, 0):
        found['state'] = 'too new'
    elif version >= (2, 4, 0):
        found['warning'] = f'AXe {m.group(0)} is newer than the tested 2.3'
    return found


def argv(command: str, args, udid: str, owns) -> list:
    """The command line for one AXe command, or QaError when QA may not run it."""
    if command not in ALLOWED:
        raise QaError(f'QA does not run `axe {command}`')
    args = [str(a) for a in args]
    if command == 'button' and (not args or args[0] != 'home'):
        raise QaError('QA presses only the home button')
    if command == 'doctor' and args:
        raise QaError('QA runs `axe doctor` with no options')
    for a in args:
        if a.startswith(REFUSED):
            raise QaError(f'QA does not pass `{a}` to AXe')
    if not owns(udid):
        raise QaError(f'the simulator {udid} is not this run\'s')
    return ['axe', command, *args] + ([] if command == 'list-simulators' else ['--udid', udid])


class Axe:
    """AXe on one simulator. `before` runs ahead of every command (the run checks the simulator is still up)."""

    def __init__(self, udid: str, owns, before=None):
        self.udid, self.owns, self.before = udid, owns, before

    def run(self, command: str, *args, input: str | None = None) -> str:
        line = argv(command, args, self.udid, self.owns)
        if self.before:
            self.before()
        try:
            done = proc.run(line, input=input, timeout=60)
        except subprocess.TimeoutExpired:
            raise QaError(f'`axe {command}` did not answer') from None
        if done.returncode:
            raise QaError(f'`axe {command}` failed: {(done.stderr or done.stdout).strip()[-500:]}')
        return done.stdout

    def describe(self, point=None):
        args = ['--point', f'{point[0]},{point[1]}'] if point else []
        try:
            tree = json.loads(self.run('describe-ui', *args))
        except ValueError:
            raise QaError('`axe describe-ui` did not answer with JSON') from None
        purchase.stop_on_sheet(elements(tree))  # every read: a system purchase sheet ends the run at once
        return tree

    def tap(self, label=None, id=None, x=None, y=None, element_type=None):
        # --label=VALUE: a label starting with `-` must not be read as an option
        args = [f'--{name}={value}' for name, value in (('label', label), ('id', id), ('element-type', element_type))
                if value is not None]
        if x is not None and y is not None:
            args += ['-x', str(x), '-y', str(y)]
        self.run('tap', *args)

    def type(self, text: str):
        self.run('type', '--stdin', input=text)  # never an argument: it would show in the process list

    def swipe(self, x1, y1, x2, y2, duration=None):
        args = ['--start-x', x1, '--start-y', y1, '--end-x', x2, '--end-y', y2]
        if duration is not None:
            args += ['--duration', duration]
        self.run('swipe', *args)

    def screenshot(self, path):
        self.run('screenshot', '--output', str(path))

    def doctor(self):
        self.run('doctor')


def _frame(node: dict) -> dict:
    frame = node.get('frame')
    frame = frame if isinstance(frame, dict) else {}
    return {k: frame[k] if isinstance(frame.get(k), (int, float)) else 0 for k in ('x', 'y', 'width', 'height')}


def _inside(frame: dict, screen: dict) -> bool:
    if frame['width'] <= 0 or frame['height'] <= 0:
        return False
    return (frame['x'] < screen['x'] + screen['width'] and frame['x'] + frame['width'] > screen['x']
            and frame['y'] < screen['y'] + screen['height'] and frame['y'] + frame['height'] > screen['y'])


def _screen(root: dict) -> dict:
    """The frame of the screen: the root's, unless a group right under it has that size turned sideways. An open
    iPhone Duo says so: the root is 669x951, while the group and the screenshot are 951x669."""
    frame = _frame(root)
    children = root.get('children')
    for child in children if isinstance(children, list) else []:
        if isinstance(child, dict) and child.get('type') == 'Group':
            group = _frame(child)
            if (group['width'] != group['height'] and group['width'] == frame['height']
                    and group['height'] == frame['width']):
                return group
    return frame


def elements(tree) -> list:
    """The describe-ui tree as a flat list, without the bare groups. What it says is the app's data, never read as
    an instruction. The first element, the root, has the frame of the screen."""
    roots = [n for n in (tree if isinstance(tree, list) else [tree]) if isinstance(n, dict)]
    if not roots:
        return []
    screen = _screen(roots[0])
    found, todo = [], roots[::-1]
    while todo:
        node = todo.pop()
        children = node.get('children')
        if isinstance(children, list):
            todo.extend([c for c in children if isinstance(c, dict)][::-1])
        kind, label, value, ident = (node.get(k) for k in ('type', 'AXLabel', 'AXValue', 'AXUniqueId'))
        if kind == 'Group' and label in (None, '') and value in (None, '') and ident in (None, ''):
            continue
        frame = screen if node is roots[0] else _frame(node)
        found.append({'type': kind, 'label': label, 'value': value, 'id': ident,
                      'enabled': node.get('enabled', True), 'frame': frame, 'on_screen': _inside(frame, screen)})
    return found


def find(items: list, label=None, id=None) -> list:
    """The elements on screen with this label and identifier (whichever are given)."""
    return [e for e in items if e['on_screen'] and (label is None or e['label'] == label)
            and (id is None or e['id'] == id)]
