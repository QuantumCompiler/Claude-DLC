"""`qa tests run all`: one build and simulator, a clean start and a time limit for each test, one report of what broke.
No model, simulator or network: the run, the build and the tests are stood in for, or the stand-ins are used."""
import contextlib
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from support import write  # noqa: E402
from qa_core import QaError, Stopped, library, replay, session, sim, smoke, suite  # noqa: E402
import test_qa_session  # noqa: E402  (its classes are reached through it, so their tests run once)

BUNDLE = 'com.example.app'


def words(n):
    return f"Tapping Go {n} on the Home screen shows 'Done'."


def element(kind, label):
    return {'type': kind, 'label': label, 'value': None, 'id': None, 'on_screen': True,
            'frame': {'x': 0, 'y': 0, 'width': 10, 'height': 10}}


class Case(test_qa_session.QaCase):
    def saved(self, ticket, *numbers, commit='good'):
        texts = [words(n) for n in numbers]
        file = write(self.project, f'docs/queue/tickets/{ticket}.md',
                     '# T\n\n## Acceptance criteria\n\n' + ''.join(f'- {t}\n' for t in texts))
        result = {'reason': None, 'commit': commit,
                  'criteria': [{'id': f'c{i:02d}', 'text': t, 'verdict': 'pass'} for i, t in enumerate(texts, 1)]}
        home = {'visible': {'label': 'Home', 'type': 'Heading'}}
        ran = {f'c{i:02d}': {'go': [], 'start': [home], 'action': [{'tap': {'label': f'Go {n}'}}], 'screen': home,
                             'expect': [{'visible': {'label': 'Done', 'type': 'StaticText'}}]}
               for i, n in enumerate(numbers, 1)}
        replay.save(result, self.project, file, texts, BUNDLE, {}, ran)
        return file

    def run_all(self, verdicts=None, *, cfg_seconds=60, clean=None, **more):
        """Runs all with the simulator stood in for. `verdicts` maps a criterion's number to what its test does."""
        self.done, self.order = verdicts or {}, []
        one = mock.MagicMock(out=self.tmp / 'set', problems=[])
        one.__enter__.return_value = one
        one.cfg.test_seconds = cfg_seconds
        one.taps.summary.return_value = None

        def test(run, bundle, kind, entry, out):
            number = int(entry['text'].split()[2])
            self.order.append(f'test {number}')
            act = self.done.get(number, 'pass')
            if callable(act):
                act = act()
            out['verdict'], out['reason'] = act, f'said {act}'

        def cleaned(*a):
            self.order.append('clean')
            if clean:
                clean()

        with mock.patch.object(suite.axe, 'state', return_value={'state': 'ok'}), \
                mock.patch.object(suite, 'Run', return_value=one) as self.made, \
                mock.patch.object(suite.smoke, 'prepare', return_value={'bundle': BUNDLE, 'app': 'a'}) as self.build, \
                mock.patch.object(session, '_on_slot', side_effect=lambda one, root, result, work: work()), \
                mock.patch.object(session, '_simulator', side_effect=lambda *a: self.order.append('new') or BUNDLE), \
                mock.patch.object(suite, 'clean', side_effect=cleaned), \
                mock.patch.object(suite, '_one_test', side_effect=test), \
                mock.patch.object(session.model, 'call') as model:
            out = suite.run_all(self.project, out=self.tmp / 'set', **{'asked': True, **more})
        model.assert_not_called()
        return out


class SetTest(Case):
    def test_one_build_and_one_simulator_and_each_starts_clean(self):
        self.saved('001', 1, 2)
        self.saved('002', 3)
        out = self.run_all()
        self.assertEqual(out['status'], 'pass', out)
        self.assertEqual((self.made.call_count, self.build.call_count), (1, 1))
        self.assertEqual(self.order, ['new', 'test 1', 'clean', 'test 2', 'clean', 'test 3'])

    def test_the_clean_start_empties_the_app_and_the_keychain(self):
        one, done = mock.Mock(), []
        one.on_device.side_effect = lambda action, *args: done.append(action)
        suite.clean(one, BUNDLE, 'app')
        self.assertEqual(done, [sim.terminate, sim.reset_privacy, sim.uninstall, sim.reset_keychain, sim.install,
                                sim.appearance])

    def test_a_reset_that_fails_gets_a_new_simulator(self):
        self.saved('001', 1, 2)

        def broken():
            raise QaError('uninstall failed')

        out = self.run_all(clean=broken)
        self.assertEqual(self.order, ['new', 'test 1', 'clean', 'new', 'test 2'])
        self.assertEqual(out['status'], 'pass')
        self.assertIn('uninstall failed', out['problems'][0])

    def test_the_report_says_what_broke_since_it_last_passed(self):
        self.saved('001', 1, 2, 3)
        out = self.run_all({2: 'fail', 3: 'could not check'})
        self.assertEqual(out['status'], 'fail')
        (failing,), (unsure,) = out['broke']['newly_failing'], out['broke']['not_checked']
        self.assertEqual((failing['name'], failing['ticket'], failing['last_pass']['commit']), (words(2), '1', 'good'))
        self.assertEqual(unsure['name'], words(3))
        report = (self.tmp / 'set' / 'report.md').read_text()
        for said in ('## What broke since it last passed', '### Newly failing', words(2), 'last passed', '`good`',
                     '## Ticket `1`: fail'):
            self.assertIn(said, report)
        self.assertEqual(json.loads((self.tmp / 'set' / 'result.json').read_text())['broke'], out['broke'])
        # the pass of this run is the newest one for the next, and the results are kept per ticket
        again = self.run_all({1: 'fail'})
        (failing,) = again['broke']['newly_failing']
        self.assertEqual((failing['name'], failing['last_pass']['commit']), (words(1), out['commit']))
        results = library.results(self.project.resolve(), '1')
        self.assertEqual([r['fail'] for r in results], [1, 1])

    def test_consent_and_the_network_are_asked_once_before_anything(self):
        self.saved('001', 1)
        self.saved('002', 2)
        out = self.run_all(asked=False)
        self.assertEqual((out['status'], out['ask']), ('ask', 'run'))
        self.assertEqual((self.build.call_count, self.order), (0, []))

        def asked(probe, root, cfg, allowed):
            probe.update(ask='network', app='App', found=['x'], line='l')
            return True

        with mock.patch.object(session, '_network_asked', side_effect=asked) as network:
            out = self.run_all()
        network.assert_called_once()
        self.assertEqual((out['ask'], self.build.call_count), ('network', 0))

    def test_a_test_that_hangs_or_breaks_does_not_stop_the_others(self):
        self.saved('001', 1, 2, 3)

        def crash():
            raise RuntimeError('boom')

        started = time.monotonic()
        out = self.run_all({1: lambda: time.sleep(30), 2: crash}, cfg_seconds=0.2)
        self.assertLess(time.monotonic() - started, 20)
        first, second, third = out['tickets'][0]['tests']
        self.assertEqual((first['verdict'], first['reason']), ('could not check', 'it took longer than 0.2 s and was '
                                                                                 'ended'))
        self.assertEqual((second['verdict'], second['reason']), ('could not check', 'boom'))
        self.assertEqual(third['verdict'], 'pass')
        # the simulator a hang may have left stuck is replaced
        self.assertEqual(self.order, ['new', 'test 1', 'new', 'test 2', 'clean', 'test 3'])

    def test_a_stop_stops_everything(self):
        self.saved('001', 1, 2)

        def stop():
            raise Stopped('SIGINT')

        with self.assertRaises(Stopped):
            self.run_all({1: stop})
        self.assertEqual(self.order, ['new', 'test 1'])

    def test_what_is_read_is_guarded_and_said(self):
        self.saved('001', 1)
        file = self.saved('002', 2)
        file.write_text(file.read_text().replace('Go 2', 'Go 9'))  # the ticket changed since it was saved
        out = self.run_all()
        self.assertEqual(out['status'], 'could not check')
        self.assertIn('criteria changed', out['tickets'][1]['tests'][0]['reason'])
        self.assertEqual(self.order, ['new', 'test 1'])


class NotFoundTest(unittest.TestCase):
    def read(self, *elements):
        return {'elements': list(elements), 'seen': {str(i): {'hit': True, 'drawn': True}
                                                     for i in range(len(elements))}}

    def test_a_step_or_a_screen_that_is_not_there_asks_about_the_test(self):
        plan = {'start': [{'visible': {'label': 'Home', 'type': 'Heading'}}],
                'screen': {'visible': {'label': 'Home', 'type': 'Heading'}}}
        home = self.read(element('Heading', 'Home'), element('Button', 'Go'))
        step = {'step': {'tap': {'label': 'Old'}}, 'done': False, 'read': home}
        self.assertTrue(library.not_found(plan, {'steps': [step]}))
        self.assertTrue(library.not_found(plan, {'before': [self.read(element('Heading', 'New'))]}))
        self.assertTrue(library.not_found(plan, {'after': [self.read()]}))
        self.assertFalse(library.not_found(plan, {'steps': [step | {'done': True}], 'before': [home],
                                                  'after': [home]}))
        for said, kept in (('could not check', 'x; test out of date?'), ('pass', 'x'), ('fail', 'x')):
            out = {'verdict': said, 'reason': 'x'}
            library.ask_if_old(out, True)
            self.assertEqual(out['reason'], kept)


class StandInsTest(test_qa_session.SessionCase):
    def test_two_saved_tests_run_on_one_simulator(self):
        self.claude()
        self.assertEqual(self.run_qa()['status'], 'pass')
        seen = mock.Mock(swept=[{'name': 'Home', 'way': [], 'elements': [
            element('Application', 'App'), element('Heading', 'Home'), element('Button', 'Go')]}])
        library.save_screens({'reason': None, 'commit': 'abc'}, self.project,
                             self.project / 'docs' / 'queue' / 'tickets' / '001.md', {'bundle': BUNDLE}, seen)
        created = len(self.stubs.state()['created'])
        builds = len([b for b in self.stubs.log('xcodebuild') if '-derivedDataPath' in b])
        out = library.run(self.project, 'all', out=self.tmp / 'set', asked=True)
        self.assertEqual(out['status'], 'pass', out)
        self.assertEqual(len(self.stubs.state()['created']) - created, 1)
        self.assertEqual(len([b for b in self.stubs.log('xcodebuild') if '-derivedDataPath' in b]) - builds, 1)
        self.assertEqual(len([x for x in self.stubs.log('xcrun') if x[1:3] == ['simctl', 'uninstall']]), 1)
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()


if __name__ == '__main__':
    unittest.main()
