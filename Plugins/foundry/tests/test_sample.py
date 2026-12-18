import contextlib
import importlib.util
import io
import json
import subprocess
from pathlib import Path

from support import DataDirCase

SEED = Path(__file__).resolve().parent.parent / 'sample' / 'seed.py'


def seed(*argv):
    spec = importlib.util.spec_from_file_location('sample_seed', SEED)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.main(list(argv))


class SampleTest(DataDirCase):
    STARTER = False

    def test_it_writes_nothing_without_the_seed_flag(self):
        self.data.mkdir()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(seed(), 2)
            with self.assertRaises(SystemExit) as cm:
                seed('--help')
        self.assertEqual(cm.exception.code, 0)
        self.assertIn('--seed', out.getvalue())
        self.assertIn(str(self.data), out.getvalue())
        self.assertEqual(list(self.data.iterdir()), [])

    def test_the_demo_seeds_and_reseeds(self):
        mine = self.data / 'runs' / '20250101-000000-mine'
        mine.mkdir(parents=True)
        (mine / 'state.json').write_text('{"mine": true}')
        for _ in range(2):  # reseeding puts it back as it was, and twice is the same as once
            self.assertEqual(seed('--seed', '--data', str(self.data)), 0)
        runs = sorted(p.name for p in (self.data / 'runs').iterdir())
        self.assertEqual(len(runs), 12)
        self.assertEqual((mine / 'state.json').read_text(), '{"mine": true}')  # another review is left alone
        repos = self.data / 'sample' / 'repos'
        self.assertEqual(sorted(p.name for p in repos.iterdir()), ['atlas-api', 'billing-service', 'ios-app'])
        branches = subprocess.run(['git', '-C', str(repos / 'atlas-api'), 'branch', '--format=%(refname:short)'],
                                  capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(sorted(branches), ['feature/sync-retry', 'main', 'release/2.4'])
        for f in (self.data / 'runs').rglob('*.json'):
            self.assertNotIn('@SAMPLE_REPOS@', f.read_text(), f)
        state = json.loads((self.data / 'runs' / '20261209-083000-f6a5' / 'state.json').read_text())
        self.assertTrue(state['repo_root'].startswith(str(repos.resolve())))
        g = json.loads((self.data / 'runs' / '20261211-160300-d4c3' / 'generated.json').read_text())
        self.assertEqual((len(g['reports']), len(g['posts'])), (2, 1))
