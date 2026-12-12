"""Shared test helpers: a temporary data folder and throwaway git repositories."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))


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


class DataDirCase(unittest.TestCase):
    """Each test gets its own CLAUDE_PLUGIN_DATA and a scratch folder."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.data = self.tmp / 'data'
        self._old = os.environ.get('CLAUDE_PLUGIN_DATA')
        os.environ['CLAUDE_PLUGIN_DATA'] = str(self.data)

    def tearDown(self):
        if self._old is None:
            os.environ.pop('CLAUDE_PLUGIN_DATA', None)
        else:
            os.environ['CLAUDE_PLUGIN_DATA'] = self._old
        self._tmp.cleanup()
