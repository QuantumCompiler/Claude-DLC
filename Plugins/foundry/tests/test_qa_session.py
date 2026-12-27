"""`qa.py run` end to end on the stand-ins, with a stand-in `claude`."""
import contextlib
import io
import json
import os
import stat
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from qa_stubs import FakeClaude, QaCase  # noqa: E402
from support import commit, write  # noqa: E402
from qa_core import QaError, Stopped, gate, session  # noqa: E402

import qa  # noqa: E402


def answers(expected='Done', ok=True):
    entry = {'id': 'c01', 'goal': 'the first screen', 'picture': False,
             'start': [{'visible': {'label': 'Home', 'type': 'Heading'}}], 'action': [{'tap': {'label': 'Go'}}],
             'screen': {'visible': {'label': 'Home', 'type': 'Heading'}},
             'expect': [{'visible': {'label': expected}}]}
    return {'You plan': json.dumps({'criteria': [entry]}),
            'You check': json.dumps({'criteria': [{'id': 'c01', 'ok': ok, 'reason': 'not enough'}]}),
            'You drive': json.dumps({'step': 'give_up'}),
            'You look': json.dumps({'findings': [], 'notes': []})}


class SessionCase(QaCase):
    """The stand-ins set up for a run; it has no tests of its own, so others can build on it."""

    def setUp(self):
        super().setUp()
        os.environ['FOUNDRY_QA_SIPS'] = '/usr/bin/false'
        self.stubs.switch(verify=True)
        self.config('sweep = false')  # test_qa_sweep has its own: it takes a while
        self.out = self.tmp / 'out'
        self.ticket('Done')

    def ticket(self, expected):
        write(self.project, 'docs/queue/tickets/001.md',
              f"# T\n\n## Acceptance criteria\n\n- Tapping Go on the Home screen shows '{expected}'.\n")

    def claude(self, **more):
        cost = more.pop('cost', 0.01)
        fake = FakeClaude(self.tmp / 'claude', answers(**more), cost=cost)
        os.environ['FOUNDRY_QA_CLAUDE_BIN'] = str(fake.path)
        return fake

    def run_qa(self, **more):
        return session.qa(self.project, '001', out=self.out, **{'asked': True, **more})


class SessionTest(SessionCase):
    def test_consent_is_asked_first(self):
        fake = self.claude()
        result = self.run_qa(asked=False)
        self.assertEqual((result['status'], result['ask']), ('ask', 'run'))
        self.assertIn('runs its app on this Mac', result['line'])
        self.assertEqual((fake.calls(), self.stubs.log('xcodebuild')), ([], []))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(qa.main(['allow', '--project', str(self.project)]), 0)
        self.assertEqual(self.run_qa(asked=False)['status'], 'pass')

    def test_the_network_is_asked_about(self):
        fake = self.claude()
        write(self.project, 'Sources/Api.swift', 'let s = URLSession.shared\n')
        commit(self.project, 'network')
        result = self.run_qa()
        self.assertEqual((result['status'], result['ask']), ('ask', 'network'))
        self.assertEqual(result['found'], ['Sources/Api.swift: URLSession'])
        self.assertEqual((fake.calls(), self.stubs.log('xcodebuild')), ([], []))
        self.assertEqual(self.run_qa(allow_network=True)['status'], 'pass')

    def test_a_pass_from_observation(self):
        self.claude()
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = qa.main(['run', '--project', str(self.project), '--ticket', '001', '--out', str(self.out),
                            '--asked'])
        result = json.loads(printed.getvalue())
        self.assertEqual((code, result['status']), (0, 'pass'), result)
        self.assertTrue(result['criteria'][0]['evidence'])
        for name in ('plan.json', 'result.json', 'report.md', 'trace-c01-1.json'):
            self.assertEqual(stat.S_IMODE((self.out / name).stat().st_mode), 0o600, name)
        self.assertIn('pass', (self.out / 'report.md').read_text())
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()

    def test_what_is_not_seen_does_not_pass(self):
        self.ticket('Finished')
        self.claude(expected='Finished')
        result = self.run_qa()
        self.assertEqual(result['status'], 'fail', result)

    def test_a_veto_is_not_passed(self):
        self.claude(ok=False)
        result = self.run_qa()
        self.assertEqual(result['status'], 'could not check', result)
        self.assertIn('plan check', result['criteria'][0]['reason'])

    def test_the_plan_is_written_before_the_build(self):
        self.claude()
        self.stubs.switch(verify=True, fail=['build'])
        result = self.run_qa()
        self.assertEqual(result['status'], 'could not check')
        self.assertIn('the build failed', result['reason'])
        self.assertTrue((self.out / 'plan.json').is_file())
        self.assertEqual(self.left_over(), [])

    def test_a_stop_looks_at_nothing(self):
        for stop in (Stopped('SIGTERM'), KeyboardInterrupt()):
            fake = self.claude()

            def stopping(run, bundle, cfg, paths, folder, seen):
                self.assertTrue(seen.shots)  # there was something to look at
                raise stop

            with mock.patch.object(session.findings, 'explore', stopping), \
                    mock.patch.object(session.findings, 'look') as look:
                with self.assertRaises(type(stop)):
                    self.run_qa()
            look.assert_not_called()
            self.assertEqual([c for c in fake.calls() if 'You look' in ' '.join(c['argv'])], [])
            self.assertEqual(self.left_over(), [])

    def test_a_cap_reached_still_reports(self):
        fake = self.claude()
        result = self.run_qa(max_usd=0.6)
        self.assertEqual(result['status'], 'could not check', result)
        self.assertIn('cap', result['criteria'][0]['reason'])
        self.assertTrue(result['cost']['stopped_at_cap'])
        self.assertEqual(fake.calls(), [])
        self.assertTrue(Path(result['report']).is_file())


class GateTest(unittest.TestCase):
    def test_what_it_did_is_said_and_a_refusal_stops(self):
        for answer, said in (({'lease': 'simulator-000000000000', 'off': False}, 'a slot was held'),
                             ({'lease': None, 'off': True}, 'off'), (None, 'not asked: no Orchestra, or one without `slot`')):
            with mock.patch.object(gate, '_engine', return_value=answer):
                with gate.slot('o', 1, 0) as held:
                    self.assertEqual(held, said)
        with mock.patch.object(gate, '_engine', return_value={'lease': None, 'off': False, 'reason': 'busy'}):
            with self.assertRaisesRegex(QaError, 'busy'):
                with gate.slot('o', 1, 0):
                    self.fail('ran past a refusal')


if __name__ == '__main__':
    unittest.main()
