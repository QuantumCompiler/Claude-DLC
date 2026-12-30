"""`qa.py run` end to end on the stand-ins, with a stand-in `claude`."""
import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from qa_stubs import FakeClaude, QaCase  # noqa: E402
from support import commit, write  # noqa: E402
from qa_core import QaError, Stopped, gate, session, sim  # noqa: E402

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

    def launched(self) -> list:
        return [line for line in self.stubs.log('xcrun') if line[1:3] == ['simctl', 'launch']]

    def test_the_launch_settings_are_used_and_said_without_values(self):
        self.config('sweep = false\n[launch]\nargs = ["-fixed-data"]\nenv = { SEED = "hush-7" }')
        self.claude()
        result = self.run_qa()
        self.assertEqual(result['status'], 'pass', result)
        self.assertTrue(any('-fixed-data' in line for line in self.launched()))
        self.assertEqual(result['launch'], {'args': ['-fixed-data'], 'env': ['SEED']})
        report = Path(result['report']).read_text()
        self.assertIn('- Launch arguments: `-fixed-data`; environment variables set (names only): `SEED`', report)
        self.assertNotIn('hush-7', report + (self.out / 'result.json').read_text())

    def test_no_launch_value_is_in_any_file_the_run_saves(self):
        self.config('sweep = false\n[launch]\nargs = ["-Token", "hush-bare", "--key=hush-joined", "hush-alone"]\n'
                    'env = { SEED = "hush-env" }')
        self.claude()
        result = self.run_qa()
        self.assertEqual(result['status'], 'pass', result)
        self.assertTrue(any('hush-joined' in ' '.join(line) for line in self.launched()))  # the app still gets it
        self.assertEqual(result['launch']['args'], ['-Token', '…', '--key=…', '…'])
        self.assertIn('- Launch arguments: `-Token`, `…`, `--key=…`, `…`;', Path(result['report']).read_text())
        saved = [f for folder in (self.out, self.data) for f in folder.rglob('*') if f.is_file()]
        self.assertTrue(any(f.name == 'trace-c01-1.json' for f in saved))
        for file in saved:
            self.assertNotIn(b'hush-', file.read_bytes(), file.name)

    def test_a_launch_that_fails_says_no_value(self):
        for answer in (subprocess.TimeoutExpired(['xcrun', 'simctl', 'launch', 'u', 'b', 'hush-arg'], 120),
                       subprocess.CompletedProcess([], 1, '', 'bad argument hush-arg near hush-env')):
            given = {'side_effect': answer} if isinstance(answer, Exception) else {'return_value': answer}
            with mock.patch.object(sim.proc, 'run', **given), self.assertRaises(QaError) as raised:
                sim.launch('u', 'b', ['-Token', 'hush-arg'], {'SEED': 'hush-env'})
            self.assertIn('simctl launch', str(raised.exception))
            self.assertNotIn('hush-', str(raised.exception))

    def test_nothing_is_set_on_its_own(self):
        self.claude()
        result = self.run_qa()
        self.assertEqual(result['launch'], {'args': [], 'env': []})
        self.assertFalse(any('-fixed-data' in line for line in self.launched()))
        self.assertIn('Launch arguments: none', Path(result['report']).read_text())

    def test_the_skill_asks_before_it_writes_a_switch(self):
        text = ' '.join((HERE.parent / 'skills' / 'run' / 'references' / 'qa.md').read_text().split())
        for said in ('look in the project\'s code for a switch', 'show the file and line', 'Write them only on a yes',
                     'Never guess an argument or a value'):
            self.assertIn(said, text)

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

    def two_criteria(self, **more):
        """c01 holds on the first screen; c02's plan is refused, and its screen would take the driver to find."""
        second = "Tapping Go on the Settings screen shows the 'Go' button."
        write(self.project, 'docs/queue/tickets/001.md',
              f"# T\n\n## Acceptance criteria\n\n- Tapping Go on the Home screen shows 'Done'.\n- {second}\n")
        fake = self.claude(**more)
        said = answers()
        entry = json.loads(said['You plan'])['criteria'][0]
        away = [{'visible': {'label': 'Settings', 'type': 'Heading'}}]
        other = entry | {'id': 'c02', 'goal': 'the Settings screen', 'start': away, 'screen': away[0],
                         'expect': [{'visible': {'label': 'Go', 'type': 'Button'}}]}
        said['You plan'] = json.dumps({'criteria': [entry, other]})
        said['You check'] = json.dumps({'criteria': [{'id': 'c01', 'ok': True},
                                                     {'id': 'c02', 'ok': False, 'reason': 'no tap shows it'}]})
        FakeClaude(fake.path.parent, said, cost=more.get('cost', 0.01))
        return fake

    def calls_of(self, fake, kind):
        return [c for c in fake.calls() if any(a.startswith(kind) for a in c['argv'])]

    def test_nothing_is_spent_on_a_ruled_out_criterion(self):
        fake = self.two_criteria()
        result = self.run_qa()
        self.assertEqual([c['verdict'] for c in result['criteria']], ['pass', 'could not check'], result)
        self.assertEqual(self.calls_of(fake, 'You drive'), [])
        self.assertFalse((self.out / 'trace-c02-1.json').exists())
        self.assertEqual((result['criteria'][1]['steps'], result['criteria'][1]['screenshot']), ([], None))
        self.assertIn('no tap shows it', result['criteria'][1]['reason'])

    def test_with_every_criterion_ruled_out_no_simulator_is_made(self):
        fake = self.claude(ok=False)
        result = self.run_qa()
        self.assertEqual(result['checkable']['criteria'], 0)
        self.assertEqual(self.calls_of(fake, 'You drive') + self.calls_of(fake, 'You look'), [])
        self.assertEqual([line for line in self.stubs.log('xcrun') if line[1:3] == ['simctl', 'create']], [])

    def test_the_count_is_said_before_the_rest_and_first_in_the_report(self):
        fake = self.two_criteria()
        err, then = io.StringIO(), []
        prepare = session.smoke.prepare

        def preparing(*args):
            then.append((err.getvalue(), len(fake.calls())))
            return prepare(*args)

        with mock.patch.object(session.smoke, 'prepare', preparing), contextlib.redirect_stderr(err):
            result = self.run_qa()
        line = 'QA can check 1 of 2 criteria; 1 ruled out by the plan'
        ((said, calls),) = then
        self.assertIn(f'qa: {line}\n', said)
        self.assertEqual(calls, 2)  # the plan and its check alone
        self.assertEqual(result['checkable'], {'criteria': 1, 'of': 2, 'picture': 0, 'ruled_out': 1, 'line': line})
        self.assertEqual(Path(result['report']).read_text().splitlines()[2], f'{line}.')

    def test_shown_with_a_stand_in_at_no_cost(self):
        self.two_criteria(cost=0)
        result = self.run_qa()
        self.assertEqual(float(result['cost']['spent']), 0)
        self.assertEqual(result['checkable']['criteria'], 1)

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
