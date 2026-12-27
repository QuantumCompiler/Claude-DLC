"""Shared test helpers: a temporary data folder and throwaway git repositories."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
# no test may find the real engine: it would run reviews with the user's own data
os.environ['CLAUDE_HUB_DIR'] = str(Path(tempfile.gettempdir()) / 'counsel-review-tests-no-hub')
# nor the real data folder: a test that names none would copy the old plugin's data into Foundry's
os.environ.setdefault('CLAUDE_PLUGIN_DATA', str(Path(tempfile.gettempdir()) / 'counsel-review-tests-data'))


def git(cwd, *args):
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def make_repo(path, branch='main'):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    git(path, 'init', '-q', '-b', branch)
    git(path, 'config', 'user.email', 'test@example.com')
    git(path, 'config', 'user.name', 'Test')
    git(path, 'config', 'commit.gpgsign', 'false')
    return path


def write(repo, rel, text):
    p = Path(repo) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def commit(repo, message='change'):
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', message)


STORE = ROOT.parent.parent / 'Store' / 'counsel-review'
STARTER_SKILLS = ('bugs', 'security', 'missing-tests', 'breaking-changes', 'error-handling', 'concurrency',
                  'performance', 'data-and-migrations', 'dependencies', 'project-rules')


def install_starter(data, src_folder=None):
    """Installs the store's default routine and its ten skills into a data folder, as `store install
    routine/default --yes` would (files under store/, entries in lock.json), without a network."""
    import hashlib
    import json
    data, base = Path(data), Path(src_folder or STORE)
    items = {}
    for kind, name, folder, ext in [('routine', 'default', 'routines', '.toml')] + [('skill', n, 'skills', '.md') for n in STARTER_SKILLS]:
        src = base / folder / f'{name}{ext}'
        dst = data / 'store' / folder / f'{name}{ext}'
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        items[f'{kind}/{name}'] = {'source': 'official', 'commit': 'test', 'version': '1.0.0',
                                   'sha256': hashlib.sha256(src.read_bytes()).hexdigest(), 'installed': '2026-12-12T00:00:00Z',
                                   'with': None if kind == 'routine' else 'routine/default'}
    (data / 'store' / 'lock.json').write_text(json.dumps({'items': items}, indent=2))


class DataDirCase(unittest.TestCase):
    """Each test gets its own CLAUDE_PLUGIN_DATA and a scratch folder, with the starter installed from the
    store (the default routine and its ten skills) unless the class sets STARTER = False."""
    STARTER = True

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.data = self.tmp / 'data'
        self._old = os.environ.get('CLAUDE_PLUGIN_DATA')
        os.environ['CLAUDE_PLUGIN_DATA'] = str(self.data)
        # not inside this repository: its own .claude/foundry routines would join the ones a test makes
        self._cwd = os.getcwd()
        os.chdir(self.tmp)
        if self.STARTER:
            install_starter(self.data)

    def tearDown(self):
        os.chdir(self._cwd)
        if self._old is None:
            os.environ.pop('CLAUDE_PLUGIN_DATA', None)
        else:
            os.environ['CLAUDE_PLUGIN_DATA'] = self._old
        self._tmp.cleanup()
