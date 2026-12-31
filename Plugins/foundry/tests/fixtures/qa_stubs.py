"""Stand-ins for axe, xcrun (simctl and swiftc), xcodebuild and codesign, and the test case that uses them.

Each stand-in is a script that keeps its state (devices, installed apps, taps, every command line) in a JSON file
whose path is written into it, since the build's environment carries nothing over."""
import json
import os
import shutil
import signal
import sys
import tempfile
from pathlib import Path

from support import DataDirCase, commit, make_repo, write

SCRIPT = r'''
import fcntl, json, os, plistlib, struct, subprocess, sys, time, uuid, zlib
from contextlib import contextmanager

STATE = @STATE@
PROG = os.path.basename(sys.argv[0])
ARGS = sys.argv[1:]
CHECK = 'dev.foundry.qacheck'


@contextmanager
def state():
    with open(STATE + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with open(STATE) as f:
            s = json.load(f)
        try:
            yield s
        finally:
            with open(STATE + '.tmp', 'w') as f:
                json.dump(s, f)
            os.replace(STATE + '.tmp', STATE)


def switch(name, default=None):
    with state() as s:
        return s['switches'].get(name, default)


def die(message, code=1):
    print(message, file=sys.stderr)
    sys.exit(code)


def fail(step):
    if step in switch('fail', []):
        die('stub: %s failed' % step)


def hang(step):
    if switch('hang') != step:
        return
    with state() as s:
        s['hanging'] = step
        s['hung'].append(os.getpid())
        if step == 'build':  # a child of the build that names no work folder: only killing the group reaches it
            s['hung'].append(subprocess.Popen(['sleep', '60']).pid)
    time.sleep(60)


def device(s, udid):
    for d in s['devices']:
        if d['udid'] == udid:
            return d
    die('stub: no such device ' + udid)


def bundle_of(app):
    with open(os.path.join(app, 'Info.plist'), 'rb') as f:
        return plistlib.load(f)['CFBundleIdentifier']


def arg_after(flag):
    return ARGS[ARGS.index(flag) + 1]


def picture(path):
    fail('screenshot')
    with open(path, 'wb') as f:
        f.write(b'PNG')
    hang('screenshot')


def ui(udid, key, value):
    """A setting of one simulator; one named in the `stuck` switch is accepted and does not take."""
    if key not in switch('stuck', []):
        with state() as s:
            s['ui'].setdefault(udid, {})[key] = value


def simctl(sub, rest):
    if sub == 'list':
        with state() as s:
            if rest[0] == 'devices':
                print(json.dumps({'devices': {'iOS': s['devices']}}))
            else:
                print(json.dumps({'runtimes': s['runtimes']}))
        return
    if sub == 'create':
        fail('create')
        late = switch('create_late')
        if late:
            with state() as s:
                s['hanging'] = 'create'
            time.sleep(late)
        udid = str(uuid.uuid4()).upper()
        with state() as s:
            s['devices'].append({'udid': udid, 'name': rest[0], 'state': 'Shutdown', 'type': rest[1]})
            s['created'].append(udid)
        hang('create')
        print(udid)
        return
    udid = rest[0]
    with state() as s:
        device(s, udid)
    if sub in ('boot', 'bootstatus'):
        fail('boot')
        with state() as s:
            device(s, udid)['state'] = 'Booted'
        if sub == 'bootstatus':
            hang('boot')
    elif sub == 'shutdown':
        with state() as s:
            device(s, udid)['state'] = 'Shutdown'
    elif sub == 'delete':
        fail('delete')
        with state() as s:
            s['devices'].remove(device(s, udid))
    elif sub == 'install':
        bundle = bundle_of(rest[1])
        if bundle != CHECK:
            fail('install')
        with state() as s:
            s['installed'].append(bundle)
    elif sub == 'uninstall':
        with state() as s:
            s['installed'] = [b for b in s['installed'] if b != rest[1]]
            s['running'] = [b for b in s['running'] if b != rest[1]]
    elif sub in ('keychain', 'privacy'):
        pass
    elif sub == 'launch':
        bundle = rest[1]
        if bundle != CHECK:
            fail('launch')
        with state() as s:
            s['front'], s['tapped'] = bundle, False
            s['running'] = sorted(set(s['running']) | {bundle})
            if bundle != CHECK:
                s['launched_at'] = time.time()
                s['app_env'] = {k: v for k, v in os.environ.items() if k.startswith('SIMCTL_CHILD_')}
                s['app_args'] = rest[2:]
        print('%s: 4242' % bundle)
    elif sub == 'terminate':
        with state() as s:
            s['running'] = [b for b in s['running'] if b != rest[1]]
    elif sub == 'spawn':
        with state() as s:
            if s['front'] != CHECK and s['switches'].pop('sim_dies', False):
                device(s, udid)['state'], s['running'] = 'Shutdown', []  # once, under the app under test
            after = s['switches'].get('crash_after')
            crashed = s['switches'].get('crash') or (after and time.time() - s.get('launched_at', 0) > after)
            for b in s['running']:
                if b == CHECK or not crashed:
                    print('4242\t0\tUIKitApplication:%s[1a2b][rb-legacy]' % b)
    elif sub == 'io':
        picture(rest[2])
    elif sub == 'ui':
        if len(rest) == 2:
            with state() as s:
                print(s['ui'].get(udid, {}).get(rest[1], {'appearance': 'light', 'content_size': 'large'}[rest[1]]))
        else:
            ui(udid, rest[1], rest[2])
    else:
        die('stub: unknown simctl ' + sub)


def xcrun():
    if ARGS[0] == 'simctl':
        simctl(ARGS[1], ARGS[2:])
    elif 'swiftc' in ARGS:
        fail('swiftc')
        with open(arg_after('-o'), 'w') as f:
            f.write('binary')
    else:
        die('stub: unknown xcrun')


def xcodebuild():
    if '-list' in ARGS:
        targets = ['App'] + (['AppUITests'] if switch('uitests') else [])
        print(json.dumps({'project': {'schemes': ['App'], 'targets': targets}}))
    elif ARGS[0] == 'test':
        sys.exit(65 if switch('uitests') == 'fail' else 0)
    else:
        with state() as s:
            s['build_env'] = dict(os.environ)
        if 'build' in switch('fail', []):
            die('error: stub: the build failed', 65)
        hang('build')
        configuration = arg_after('-configuration') if '-configuration' in ARGS else 'Debug'
        app = os.path.join(arg_after('-derivedDataPath'), 'Build', 'Products',
                           configuration + '-iphonesimulator', 'App.app')
        os.makedirs(app, exist_ok=True)
        with open(os.path.join(app, 'Info.plist'), 'wb') as f:
            plistlib.dump({'CFBundleIdentifier': 'com.example.app', 'CFBundleExecutable': 'App'}, f)


def node(kind, label, frame, children=()):
    return {'type': kind, 'AXLabel': label, 'AXValue': None, 'AXUniqueId': None, 'enabled': True,
            'frame': dict(zip(('x', 'y', 'width', 'height'), frame)), 'children': list(children)}


def verify_tree(tapped, mine, large=False):
    """The app under `qa.py verify`: a tap brings up `Done`. With the `no_go_large` switch, larger text pushes the
    button away. `(tree, screen size, elements)`.

    As a real iPhone Duo does: open, the root's frame is turned sideways and a group under it has the size of the
    screen; after a hinge move, the title is plain text. With the `other_duo` switch a Duo shows another screen, which
    has `Home` as a row."""
    duo = 'Duo' in mine.get('type', '')
    opened = duo and mine.get('hinge') == 'open'
    width, height = (720, 560) if opened else (400, 800)
    title = 'StaticText' if duo and 'hinge' in mine else 'Heading'
    if duo and switch('other_duo'):
        inside = [node(title, 'Settings', (20, 100, 200, 30)), node('StaticText', 'Home', (20, 300, 200, 30))]
    else:
        inside = [node(title, 'Home', (20, 100, 200, 30))]
    if not (large and switch('no_go_large')):
        inside.append(node('Button', 'Go', (20, 150, 80, 40)))
    if tapped:
        inside.append(node('StaticText', switch('done_label', 'Done'), (20, 220, 100, 30)))  # another: a changed app
    if switch('narrow_overlap'):  # two buttons overlap on a closed Duo alone, where another two rearrange
        narrow = duo and not opened
        inside += [node('Button', 'Archive', (20, 300, 220, 40)),
                   node('Button', 'Drafts', (200 if narrow else 260, 300, 120, 40)),
                   node('Button', 'Print', (20, 400, 150, 40)),
                   node('Button', 'Email', (20, 450, 150, 40) if narrow else (200, 400, 150, 40))]
    if switch('unlabelled'):  # a button with no label, placed differently on a Duo
        inside.append(node('Button', None, (20, 520 if duo else 500, 40, 40)))
    if not opened:
        return node('Application', 'App', (0, 0, width, height), inside), (width, height), inside
    inside.append(node('Button', 'Help', (600, 150, 80, 40)))  # further right than the root's frame reaches
    group = node('Group', None, (0, 0, width, height), inside)
    return node('Application', 'App', (0, 0, height, width), [group]), (width, height), inside


def verify_png(path, size, inside):
    """A white screen with a black mark in the middle of each element."""
    width, height = size
    rows = [bytearray(b'\xff' * width * 3) for _ in range(height)]
    for e in inside:
        f = e['frame']
        x, y = f['x'] + f['width'] // 2, f['y'] + f['height'] // 2
        for row in rows[y - 3:y + 3] if x + 5 <= width else []:
            row[(x - 5) * 3:(x + 5) * 3] = bytes(30)

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(b''.join(b'\0' + bytes(r) for r in rows))) + chunk(b'IEND', b''))


def axe():
    if ARGS[0] == '--version':
        version = switch('axe_version', '2.3.0')
        if version == 'fail':
            die('stub: broken')
        print(version)
        return
    command = ARGS[0]
    udid = arg_after('--udid') if '--udid' in ARGS else None
    with state() as s:
        mine = device(s, udid)
        front, tapped = s['front'], s['tapped']
        large = s['ui'].get(udid, {}).get('content_size', 'large') != 'large'
    verify = front != CHECK and switch('verify')
    if command in switch('axe_lacks', []):
        die('Error: Unknown subcommand ' + command, 64)
    # the forms of AXe 2.3.0, and no other
    given = ARGS[1:ARGS.index('--udid')] if '--udid' in ARGS else ARGS[1:]
    if command == 'settings':
        flags = {'--appearance': 'appearance', '--text-size': 'content_size'}
        if len(given) != 3 or given[0] != 'set' or given[1] not in flags:
            die('Error: Unexpected argument for settings: ' + ' '.join(given), 64)
        ui(udid, flags[given[1]], given[2])
    elif command == 'hinge':
        if len(given) != 2 or given[0] != 'set' or given[1] not in ('closed', 'open'):
            die('Error: Unexpected argument for hinge: ' + ' '.join(given), 64)
        if not switch('hinge_stuck'):
            with state() as s:
                device(s, udid)['hinge'] = given[1]
    elif command == 'doctor':
        fail('doctor')
    elif command == 'describe-ui' and verify:
        tree, _, inside = verify_tree(tapped, mine, large)
        if '--point' not in ARGS:
            print(json.dumps([tree]))
            return
        x, y = (float(v) for v in arg_after('--point').split(','))
        for e in inside:
            f = e['frame']
            if f['x'] <= x <= f['x'] + f['width'] and f['y'] <= y <= f['y'] + f['height']:
                print(json.dumps(e))
                return
        die('stub: nothing there')
    # a Duo's screenshot has the size of its display whatever app is up
    elif command == 'screenshot' and (verify or ('Duo' in mine.get('type', '') and switch('verify'))):
        tree, size, inside = verify_tree(tapped, mine, large)
        # the sweep's own pictures in the shape of the root's frame, which an open Duo's screen does not have
        if switch('sideways_picture') and os.path.basename(arg_after('--output')).startswith('sweep-0'):
            size = tree['frame']['width'], tree['frame']['height']
        verify_png(arg_after('--output'), size, inside)
    elif command == 'describe-ui':
        if front == CHECK:
            inside = [node('StaticText', 'QA check tapped' if tapped else 'QA check ready', (10, 10, 100, 20)),
                      node('Button', 'QA check button', (10, 40, 100, 40))]
        else:
            inside = [node('Group', None, (0, 0, 400, 800), [node('Button', 'Go', (10, 10, 80, 40))]),
                      node('StaticText', 'Off screen', (0, 0, 0, 0))]
        print(json.dumps([node('Application', 'App', (0, 0, 400, 800), inside)]))
    elif command == 'tap':
        with state() as s:
            s['taps'].append([front] + ARGS[1:])
            if (front == CHECK and not s['switches'].get('tap_dead')) or verify:
                s['tapped'] = True
    elif command == 'screenshot':
        picture(arg_after('--output'))


with state() as s:
    s['log'].append([PROG] + ARGS)
if PROG == 'xcrun':
    xcrun()
elif PROG == 'xcodebuild':
    xcodebuild()
elif PROG == 'axe':
    axe()
'''

IPHONES = [{'identifier': f'type.{n.replace(" ", "-")}', 'name': n, 'productFamily': 'iPhone'}
           for n in ('iPhone Duo', 'iPhone 16', 'iPhone 17 Pro', 'iPhone 17')]
RUNTIMES = [{'platform': 'iOS', 'version': v, 'identifier': f'iOS-{v}', 'isAvailable': True,
             'supportedDeviceTypes': IPHONES} for v in ('26.0', '27.1', '27.0')]
USERS = [{'udid': '11111111-1111-1111-1111-111111111111', 'name': 'My iPhone', 'state': 'Booted'},
         {'udid': '22222222-2222-2222-2222-222222222222', 'name': 'foundry-qa-something', 'state': 'Shutdown'}]


CLAUDE = r'''
import json, os, sys

CONFIG = @CONFIG@
with open(CONFIG) as f:
    config = json.load(f)
system = sys.argv[sys.argv.index('--system-prompt') + 1]
with open(config['log'], 'a') as f:
    f.write(json.dumps({'argv': sys.argv[1:], 'env': dict(os.environ), 'cwd': os.getcwd(),
                        'files': os.listdir('.'), 'stdin': sys.stdin.read()}) + '\n')
text = next((v for k, v in config['answers'].items() if system.startswith(k)), '')
line = {'type': 'result', 'subtype': config['subtype'], 'is_error': False, 'result': text}
if config['cost'] is not None:
    line['total_cost_usd'] = config['cost']
print(json.dumps({'type': 'system'}))
print(json.dumps(line))
'''


class FakeClaude:
    """A `claude` that answers by how the system prompt starts, and keeps what it was given."""

    def __init__(self, folder, answers=None, cost=0.01, subtype='success'):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        config, self.log = folder / 'claude.json', folder / 'claude.log'
        config.write_text(json.dumps({'log': str(self.log), 'cost': cost, 'subtype': subtype,
                                      'answers': answers or {}}))
        self.path = folder / 'claude'
        self.path.write_text(f'#!{sys.executable}\n' + CLAUDE.replace('@CONFIG@', repr(str(config))))
        self.path.chmod(0o755)

    def calls(self) -> list:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []


class Stubs:
    def __init__(self, folder):
        self.bin = Path(folder) / 'bin'
        self.bin.mkdir(parents=True)
        self.file = Path(folder) / 'stubs.json'
        self.file.write_text(json.dumps({
            'devices': USERS, 'runtimes': RUNTIMES, 'created': [], 'installed': [], 'running': [], 'front': None,
            'tapped': False, 'taps': [], 'log': [], 'hung': [], 'hanging': None, 'switches': {}, 'ui': {}}))
        source = f'#!{sys.executable}\n' + SCRIPT.replace('@STATE@', repr(str(self.file)))
        for name in ('axe', 'xcrun', 'xcodebuild', 'codesign'):
            script = self.bin / name
            script.write_text(source)
            script.chmod(0o755)

    def state(self) -> dict:
        return json.loads(self.file.read_text())  # always whole: it is replaced, never rewritten

    def change(self, **values):
        data = self.state() | values
        tmp = self.file.with_suffix('.new')
        tmp.write_text(json.dumps(data))
        os.replace(tmp, self.file)

    def switch(self, **switches):
        self.change(switches=switches)

    def log(self, program=None) -> list:
        return [line for line in self.state()['log'] if program is None or line[0] == program]


class QaCase(DataDirCase):
    """A project, the stand-ins first on PATH, and a home and temporary folder of the test's own."""
    STARTER = False

    def setUp(self):
        super().setUp()
        self._environ = dict(os.environ)
        self._tempdir = tempfile.tempdir
        self.stubs = Stubs(self.tmp / 'stubs')
        for name in ('home', 't'):
            (self.tmp / name).mkdir()
        load_file = self.tmp / 'load'
        load_file.write_text('0 1000')
        os.environ.update(PATH=f'{self.stubs.bin}:/usr/bin:/bin', HOME=str(self.tmp / 'home'),
                          TMPDIR=str(self.tmp / 't'), FOUNDRY_QA_LOAD_FILE=str(load_file),
                          FOUNDRY_QA_NO_WATCHDOG='1')
        for name in ('CLAUDE_HUB_DIR', 'CLAUDE_CONFIG_DIR'):  # either would lead to the user's own Orchestra
            os.environ.pop(name, None)
        tempfile.tempdir = str(self.tmp / 't')
        self.project = make_repo(self.tmp / 'project')
        write(self.project, 'App.xcodeproj/project.pbxproj', '// stub\n')
        commit(self.project, 'app')
        self.config()

    def tearDown(self):
        for pid in self.stubs.state()['hung']:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        os.environ.clear()
        os.environ.update(self._environ)
        tempfile.tempdir = self._tempdir
        shutil.rmtree(self.tmp / 't', ignore_errors=True)
        super().tearDown()

    def config(self, more=''):
        write(self.project, '.claude/foundry/qa.toml',
              f'{more}\n[limits]\nwait_seconds = 1\nload_wait_seconds = 1\n')

    def left_over(self) -> list:
        """What runs have left: devices beyond the user's, work folders, records."""
        work = Path(self.tmp / 't').resolve() / 'foundry-qa'
        return ([d['name'] for d in self.stubs.state()['devices'] if d not in USERS]
                + [str(p) for p in (work.iterdir() if work.is_dir() else [])]
                + [str(p) for p in (self.data / 'qa' / 'runs').glob('*.json')])

    def assert_users_untouched(self):
        devices = self.stubs.state()['devices']
        for mine in USERS:
            self.assertIn(mine, devices)
            for line in self.stubs.log():
                self.assertNotIn(mine['udid'], line)
