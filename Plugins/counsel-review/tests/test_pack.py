"""The review job pack, driven by Orchestra's own engine with stand-in agents (no model is called)."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import support

ORCHESTRA = Path(__file__).resolve().parents[2] / 'orchestra' / 'scripts'
if (ORCHESTRA / 'orchestra_core' / 'packs.py').is_file():
    sys.path.append(str(ORCHESTRA))
    from orchestra_core import packs
else:
    packs = None


@unittest.skipIf(packs is None, 'Orchestra with job packs is not beside this plugin')
class ReviewPack(support.DataDirCase):
    STARTER = False

    def setUp(self):
        super().setUp()
        config = (self.tmp / 'config').resolve()
        self.data = config / 'plugins' / 'data' / 'counsel-review-local'
        self.work = (self.tmp / 'work').resolve()
        signed_in = support.write(self.tmp, 'claude', '#!/bin/sh\necho \'{"loggedIn": true}\'\n')
        signed_in.chmod(0o755)  # the engine asks `claude auth status` before its first agent
        patched = mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(config), 'CLAUDE_PLUGIN_DATA': str(self.data),
                                               'COUNSEL_WORK_DIR': str(self.work),
                                               'ORCHESTRA_CLAUDE_BIN': str(signed_in)})
        patched.start()
        self.addCleanup(patched.stop)
        support.install_starter(self.data)
        self.repo = support.make_repo(self.tmp / 'repo')
        support.write(self.repo, 'total.py', 'def total(xs):\n    return sum(xs)\n')
        support.commit(self.repo)
        support.git(self.repo, 'checkout', '-q', '-b', 'feature')

    def change(self):
        support.write(self.repo, 'total.py', 'def total(xs):\n    return sum(xs) / len(xs)\n')
        support.commit(self.repo)

    def drive(self, agent_fn, **want):
        engine = (self.tmp / 'engine').resolve()
        folder = packs.run_dir(engine, 't1')
        folder.mkdir(parents=True)
        (folder / 'input.json').write_text(json.dumps({'repo': str(self.repo), 'mode': 'self', 'base': 'main',
                                                       'routine': 'default', **want}))
        state = {'run_id': 't1', 'session': None, 'model': None, 'agents': []}
        packs._patch(folder, **state, status='running', result=None)
        packs.Run(engine, state, packs.load_pack('counsel-review:review'), agent_fn=agent_fn).run()
        return json.loads((folder / 'state.json').read_text())

    def agent(self, fail=()):
        self.seen = []

        def run(cmd, prompt, cwd, env, log, timeout):
            name = cmd[cmd.index('--agent') + 1]
            self.seen.append((name, cmd, prompt, env))
            told = dict(line.split(': ', 1) for line in prompt.splitlines() if ': ' in line)
            run_dir = Path(told['run_dir'])
            if name in fail:
                raise packs.PackError('it failed')
            if name == 'counsel-hunter':
                (run_dir / 'plan.json').write_text(json.dumps(
                    {'run': [{'skill': 'bugs', 'files': ['total.py'], 'why': 'x'}], 'skipped': []}))
            else:
                (run_dir / 'findings' / f"{told['skill']}.json").write_text(json.dumps({'skill': told['skill'], 'findings': [
                    {'level': 'critical', 'title': 'Divides by zero', 'file': 'total.py', 'start_line': 2,
                     'end_line': 2, 'blurb': 'An empty list crashes.', 'evidence': ['no guard'], 'confidence': 'high'}]}))
            return 'done', 's-' + name
        return run

    def run_state(self):
        runs = sorted((self.data / 'runs').iterdir())
        self.assertEqual(len(runs), 1)
        self.assertFalse(runs[0].is_symlink(), 'the run folder moved back into the data folder')
        return json.loads((runs[0] / 'state.json').read_text())

    def test_a_whole_review(self):
        self.change()
        state = self.drive(self.agent())
        self.assertEqual(state['status'], 'pass', state.get('error'))
        self.assertEqual(state['result']['counts'], {'critical': 1, 'medium': 0, 'low': 0})
        self.assertIn('Divides by zero', state['result']['markdown'])
        self.assertEqual(self.run_state()['phase'], 'done')
        self.assertEqual([s[0] for s in self.seen], ['counsel-hunter', 'counsel-reviewer'])
        for name, cmd, prompt, env in self.seen:
            self.assertEqual(env['COUNSEL_AUTO'], '1')
            self.assertFalse([a for a in cmd if a.startswith('Bash(git')])
            self.assertIn('counsel.py" git', prompt)
            self.assertEqual(env['COUNSEL_GIT_ROOTS'], str(self.repo.resolve()), 'their git looks only there')
            added = [cmd[i + 1] for i, a in enumerate(cmd) if a == '--add-dir']
            self.assertFalse([a for a in added if a.startswith(str(self.data))], 'agents never read the data folder')

    def test_nothing_to_review(self):
        state = self.drive(self.agent())
        self.assertEqual(state['status'], 'empty', state.get('error'))
        self.assertEqual(self.seen, [])

    def test_a_failed_hunter_fails_the_run_and_closes_it(self):
        self.change()
        state = self.drive(self.agent(fail=('counsel-hunter',)))
        self.assertEqual(state['status'], 'fail')
        self.assertEqual(self.run_state()['phase'], 'failed')


if __name__ == '__main__':
    unittest.main()
