"""counsel.py gate: a self review that a script runs and waits for (Orchestra's review stage)."""
import json
import os
import unittest
from pathlib import Path

from support import DataDirCase, commit, make_repo, write

from counsel_core import gate, runs


class GateTest(DataDirCase):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp / 'repo')
        write(self.repo, 'a.py', 'one\n')
        commit(self.repo, 'base')
        self.base = os.popen(f'git -C "{self.repo}" rev-parse HEAD').read().strip()
        write(self.repo, 'a.py', 'one\ntwo\n')  # uncommitted: what the gate reviews

    def fake(self, found=(), phase='done'):
        """Stands in for the headless review skill: starts the run (with the gate id from the env) and ends it."""
        def launch(cmd):
            self.cmd = cmd
            old = os.environ.get('COUNSEL_GATE_ID')
            os.environ['COUNSEL_GATE_ID'] = cmd['env']['COUNSEL_GATE_ID']
            try:
                r = runs.start(self.repo, mode='self', target=None, routine='default', base=self.base)
            finally:
                if old is None:
                    os.environ.pop('COUNSEL_GATE_ID', None)
                else:
                    os.environ['COUNSEL_GATE_ID'] = old
            d = Path(r['run_dir'])
            counts = {lv: sum(1 for f in found if f['level'] == lv) for lv in gate.LEVELS}
            (d / 'findings.json').write_text(json.dumps({'findings': list(found), 'rejected': [], 'counts': counts}))
            runs.set_phase(r['run_id'], phase)
            return 0, 'ok'
        return launch

    def test_runs_waits_and_returns_findings(self):
        f = {'level': 'critical', 'title': 'x', 'file': 'a.py', 'start_line': 2, 'end_line': 2}
        out = gate.run(self.repo, self.base, 'default', context=['/tmp/inventory.md'], model='claude-sonnet-5-5',
                       session_id='11111111-2222-3333-4444-555555555555', launch=self.fake([f]))
        self.assertIsNone(out['error'])
        self.assertEqual(out['counts'], {'critical': 1, 'medium': 0, 'low': 0})
        self.assertEqual(out['findings'], [f])
        self.assertEqual(out['session_id'], '11111111-2222-3333-4444-555555555555')
        argv = self.cmd['argv']
        self.assertEqual(argv[argv.index('--session-id') + 1], out['session_id'])
        self.assertNotIn('--no-session-persistence', argv)
        self.assertEqual(argv[argv.index('--model') + 1], 'claude-sonnet-5-5')
        self.assertEqual(argv[argv.index('--permission-mode') + 1], 'dontAsk')
        self.assertFalse([a for a in argv if a in ('Bash', 'Bash(*)', 'Bash(gh *)') or a.startswith('Bash(git')])
        prompt = argv[2]
        for part in ('Arguments: `self --repo', f'--base {self.base}', '--context /tmp/inventory.md'):
            self.assertIn(part, prompt)
        self.assertEqual(runs.load_state(out['run_id'])['inputs']['gate_id'], self.cmd['env']['COUNSEL_GATE_ID'])

    def test_rerun_args(self):
        args = gate.review_args('/r', 'abc', 'sovereign', skills=['bugs', 'security'], previous='run1', carry=True)
        self.assertEqual(args[-5:], ['--skills', 'bugs,security', '--from', 'run1', '--carry'])

    def test_unfinished_review_is_an_error(self):
        out = gate.run(self.repo, self.base, 'default', launch=self.fake(phase='reviewing'))
        self.assertIn('reviewing phase', out['error'])

    def test_no_run_started_is_an_error(self):
        out = gate.run(self.repo, self.base, 'default', launch=lambda cmd: (1, 'not signed in'))
        self.assertIsNone(out['run_id'])
        self.assertIn('not signed in', out['error'])


class WorkDirTest(DataDirCase):
    """A headless run writes its review outside ~/.claude, then the review moves into the data folder."""

    def test_run_made_in_work_folder_then_settled(self):
        repo = make_repo(self.tmp / 'repo')
        write(repo, 'a.py', 'one\n')
        commit(repo, 'base')
        write(repo, 'a.py', 'one\ntwo\n')
        work = self.tmp / 'work'
        os.environ['COUNSEL_WORK_DIR'] = str(work)
        try:
            r = runs.start(repo, mode='self', target=None, routine='default', base='HEAD')
        finally:
            os.environ.pop('COUNSEL_WORK_DIR')
        self.assertEqual(Path(r['run_dir']), work / r['run_id'])  # where the agents are told to write
        link = runs.runs_dir() / r['run_id']
        self.assertTrue(link.is_symlink())
        (Path(r['run_dir']) / 'plan.json').write_text('{}')
        self.assertEqual(runs.load_state(r['run_id'])['phase'], 'collecting')  # read through the link
        runs.set_phase(r['run_id'], 'done')
        self.assertFalse(link.is_symlink())
        self.assertTrue((link / 'plan.json').is_file())
        self.assertFalse((work / r['run_id']).exists())

    def test_headless_commands_allow_the_work_folder(self):
        from counsel_core import paths
        cmd = gate.headless(['self'], str(self.tmp))
        work = Path(cmd['env']['COUNSEL_WORK_DIR'])  # a folder of this run's own
        self.assertEqual(work.parent, paths.default_work_dir())
        self.assertIn(f'Edit(/{work}/**)', cmd['argv'])
        self.assertNotIn('/.claude', str(paths.default_work_dir()))

    def test_every_headless_argv_is_strict_about_mcp(self):
        from counsel_core import auto
        argvs = [gate.headless(['self'], str(self.tmp))['argv'],
                 gate.command(['self'], str(self.tmp), 'gid', 'sid', model='m')['argv'],
                 auto.write_command('20261212-1-abcd', 'claude')]
        for argv in argvs:
            self.assertIn('-p', argv)
            self.assertIn('--strict-mcp-config', argv)


if __name__ == '__main__':
    unittest.main()
