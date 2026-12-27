"""The usability-review pack's steps as processes, with a written findings file in the reviewer's place. No model."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts' / 'usability.py'
sys.path.insert(0, str(ROOT.parent / 'orchestra' / 'scripts'))
SUMMARY = 'docs/design/reviews/today.md'
ENV = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't',
       'GIT_COMMITTER_EMAIL': 't@t', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}


def finding(**changes):
    return {'level': 'medium', 'title': 'No way back', 'file': 'app/screen.tsx', 'start_line': 2, 'end_line': 3,
            'blurb': 'The person is stuck.', 'fix': 'Add Back.', **changes}


class Pack(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        self.put('app/screen.tsx', 'one\ntwo\nthree\n')
        for cmd in (['init', '-q'], ['add', '-A'], ['commit', '-q', '-m', 'x']):
            subprocess.run(['git', '-C', str(self.root), *cmd], check=True, capture_output=True, env=ENV)

    def put(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def step(self, name, data):
        return subprocess.run([sys.executable, str(SCRIPT), name], input=json.dumps(data), capture_output=True,
                              text=True, env=ENV)

    def prepare(self, **changes):
        want = {'root': str(self.root), 'files': ['app/screen.tsx'], 'name': 'today', **changes}
        done = self.step('prepare', {'input': want})
        if done.returncode:
            return done
        out = json.loads(done.stdout)
        self.addCleanup(shutil.rmtree, out['write_dir'], True)
        return out

    def check(self, out, findings):
        if findings is not None:
            (pathlib.Path(out['write_dir']) / 'findings.json').write_text(json.dumps({'findings': findings}))
        return self.step('check', {'steps': {'prepare': out}})

    def test_findings_are_kept_in_the_gates_shape_and_summed_up(self):
        out = self.prepare()
        self.assertEqual((out['agents'][0]['agent'], out['agents'][0]['model']), ('usability', 'opus'))
        bad = [finding(level='high'), finding(file='other'), finding(end_line=9), finding(start_line=3, end_line=2),
               finding(fix=''), 'text']
        done = self.check(out, [finding(level='low', extra=1), finding(level='critical'), *bad])
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)['result']
        self.assertEqual([f['level'] for f in result['findings']], ['critical', 'low'])
        self.assertEqual(set(result['findings'][1]), set(finding()))
        self.assertEqual(result['counts'], {'critical': 1, 'medium': 0, 'low': 1})
        self.assertEqual((result['rejected'], result['outputs']), (len(bad), [SUMMARY]))
        text = (self.root / SUMMARY).read_text()
        for part in ('# Usability review: today', '`app/screen.tsx`', '`app/screen.tsx:2-3`', 'No way back',
                     'The person is stuck.', 'Fix: Add Back.'):
            self.assertIn(part, text)
        self.step('cleanup', {'steps': {'prepare': out}})
        self.assertFalse(pathlib.Path(out['write_dir']).exists())

    def test_no_findings_says_so(self):
        done = self.check(self.prepare(), [])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('No findings.', (self.root / SUMMARY).read_text())

    def test_no_file_or_no_kept_finding_fails(self):
        for findings in (None, [finding(level='high')]):
            done = self.check(self.prepare(), findings)
            self.assertEqual(done.returncode, 1, findings)
            self.assertFalse((self.root / SUMMARY).exists())

    def test_a_changed_project_fails(self):
        out = self.prepare()
        self.put('app/new.tsx', 'x\n')
        done = self.check(out, [])
        self.assertEqual(done.returncode, 1)
        self.assertIn('app/new.tsx', done.stderr)

    def test_a_linked_summary_folder_is_refused(self):
        out = self.prepare()
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        (self.root / 'docs').symlink_to(other.name)
        self.assertEqual(self.check(out, []).returncode, 1)
        self.assertEqual(os.listdir(other.name), [])

    def test_prepare_refuses(self):
        for changes in ({'files': []}, {'files': ['none.tsx']}, {'files': ['../x']}, {'name': 'To Day'},
                        {'files': ['app/screen.tsx'] + [f'f{i}' for i in range(20)]}):
            self.assertEqual(self.prepare(**changes).returncode, 1, changes)
        self.put('big.txt', 'x' * 300_001)
        self.assertEqual(self.prepare(files=['big.txt']).returncode, 1)

    def test_orchestra_accepts_the_pack(self):
        from orchestra_core import packs
        pack = packs.check_pack(json.loads((ROOT / 'packs' / 'usability-review.json').read_text()),
                                {'root': ROOT, 'name': 'atelier'}, 'atelier:usability-review')
        self.assertEqual(([s['id'] for s in pack['steps']], pack['max_usd']), (['prepare', 'review', 'check'], 2))


if __name__ == '__main__':
    unittest.main()
