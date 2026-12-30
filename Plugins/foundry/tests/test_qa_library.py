"""The saved tests of a project (`qa tests`): listed, run, removed, stepped back, and the screen tests. No model, no
simulator and no network; the end to end ones use the stand-ins."""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from support import write  # noqa: E402
from qa_core import QaError, findings, library, purchase, replay, report, session, sweep  # noqa: E402
import qa  # noqa: E402
import test_qa_session  # noqa: E402  (its classes are reached through it, so their tests run once)

WORDS = ["Tapping Go on the Home screen shows 'Done'."]
TAP = {'tap': {'label': 'Go', 'type': 'Button'}}
KNOWN = [['Heading', 'Home'], ['Button', 'Go']]


def element(kind, label, y=0, value=None):
    return {'type': kind, 'label': label, 'value': value, 'id': None, 'enabled': True, 'on_screen': True,
            'frame': {'x': 0, 'y': y, 'width': 100, 'height': 40}}


def app(*more):
    return [element('Application', 'App') | {'frame': {'x': 0, 'y': 0, 'width': 400, 'height': 800}}, *more]


HOME = app(element('Heading', 'Home', 10), element('Button', 'Go', 100))


class Case(test_qa_session.QaCase):
    def setUp(self):
        super().setUp()
        self.file = write(self.project, 'docs/queue/tickets/001.md',
                          f'# T\n\n## Acceptance criteria\n\n- {WORDS[0]}\n')

    def good_run(self, commit='aaa', label='Go'):
        result = {'reason': None, 'commit': commit, 'criteria': [{'id': 'c01', 'text': WORDS[0], 'verdict': 'pass'}]}
        ran = {'c01': {'go': [], 'action': [{'tap': {'label': label}}]}}
        return Path(replay.save(result, self.project, self.file, WORDS, 'com.example.app', {}, ran)['file'])

    def screens_run(self, screens, commit='aaa', reason=None):
        seen = mock.Mock(swept=screens)
        return library.save_screens({'reason': reason, 'commit': commit}, self.project, self.file,
                                    {'bundle': 'com.example.app'}, seen)

    def commit_of(self, file):
        return json.loads(file.read_text())['commit']

    def one(self, kind='tickets'):
        (entry,) = library.listing(self.project)[kind]
        return entry


class LibraryTest(Case):
    def test_a_saved_test_is_listed_with_what_it_holds_and_its_results(self):
        self.assertEqual(library.listing(self.project)['tickets'], [])
        self.good_run('abc')
        entry = self.one()
        self.assertEqual((entry['ticket'], entry['commit'], entry['last'], entry['earlier_version']),
                         ('1', 'abc', None, False))
        self.assertEqual(entry['saved'], [{'id': 'c01', 'text': WORDS[0]}])
        self.assertEqual(entry['left_out'], [])
        for verdicts in (['pass'], ['fail', 'could not check']):
            library.note({'commit': 'def', 'status': verdicts[0], 'replayed': {'file': 'x'}, 'screens': None,
                          'criteria': [{'verdict': v} for v in verdicts]}, self.project, self.file)
        last = self.one()['last']
        self.assertEqual({k: last[k] for k in ('commit', 'kind', 'status', 'pass', 'fail', 'could_not_check')},
                         {'commit': 'def', 'kind': 'replay', 'status': 'fail', 'pass': 0, 'fail': 1,
                          'could_not_check': 1})
        self.assertTrue(last['when'].endswith('Z'))
        self.assertEqual(len(self.one()['results']), 2)

    def test_a_file_saved_before_the_library_appears_by_itself(self):
        data = {'format': replay.FORMAT, 'version': replay.VERSION, 'bundle_id': 'a.b', 'commit': 'old',
                'criteria_sha256': replay.digest(WORDS), 'left_out': [],
                'criteria': [{'id': 'c01', 'text': WORDS[0], 'go': [], 'action': [TAP]}]}
        data['sha256'] = replay.digest(data)
        write(replay.file_for(self.project, self.file).parent, '1.json', json.dumps(data))
        entry = self.one()
        self.assertEqual((entry['ticket'], entry['commit']), ('1', 'old'))
        self.assertTrue(entry['saved_at'])

    def test_a_damaged_file_is_listed_as_one(self):
        file = self.good_run()
        file.write_text('{')
        self.assertIn('could not be read', self.one()['problem'])

    def test_a_new_good_run_keeps_the_version_before(self):
        file = self.good_run('one')
        self.good_run('two')
        self.assertEqual((self.commit_of(file), self.commit_of(replay.previous_of(file))), ('two', 'one'))
        self.good_run('three')
        self.assertEqual(self.commit_of(replay.previous_of(file)), 'two')
        older = [self.commit_of(f) for f in (file.parent / 'older').glob('*.json')]
        self.assertEqual(older, ['one'])  # moved, not deleted
        library.back(self.project, '001')
        self.assertEqual((self.commit_of(file), self.commit_of(replay.previous_of(file))), ('two', 'three'))
        library.back(self.project, '1')
        self.assertEqual(self.commit_of(file), 'three')
        self.assertEqual(replay.load(self.project, self.file, WORDS)['commit'], 'three')

    def test_there_is_no_step_back_from_a_first_version(self):
        self.good_run()
        with self.assertRaisesRegex(QaError, 'no earlier version'):
            library.back(self.project, '1')

    def test_remove_asks_first_and_can_be_undone(self):
        file = self.good_run('one')
        self.good_run('two')
        self.screens_run([{'name': 'Home', 'elements': HOME, 'way': []}])
        asked = library.remove(self.project, '1')
        self.assertEqual((asked['status'], asked['ask']), ('ask', 'remove'))
        self.assertIn('qa tests back 1', asked['line'])
        self.assertTrue(file.is_file())
        done = library.remove(self.project, '1', asked=True)
        folder = Path(done['moved_to'])
        self.assertEqual(sorted(f.name for f in folder.iterdir()),
                         ['replay.json', 'replay.previous.json', 'screens.json'])
        listed = library.listing(self.project)
        self.assertEqual((listed['tickets'], listed['screen_tests']), ([], []))
        with self.assertRaisesRegex(QaError, 'no saved tests'):
            library.remove(self.project, '1', asked=True)
        library.back(self.project, '1')
        self.assertEqual((self.commit_of(file), self.commit_of(replay.previous_of(file))), ('two', 'one'))
        self.assertEqual(self.one('screen_tests')['screens'], ['Home'])

    def test_a_ticket_that_is_no_number_is_found_again_from_its_file(self):
        self.file = write(self.project, 'notes/login.md', f'# T\n\n## Acceptance criteria\n\n- {WORDS[0]}\n')
        file = self.good_run()
        key = file.stem
        self.assertEqual(library.key_of(self.project.resolve(), key), key)
        self.assertEqual(library.key_of(self.project.resolve(), self.file), key)
        self.assertEqual(library._ticket_of(self.project.resolve(), key, None),
                         str(self.project.resolve() / 'notes' / 'login.md'))
        # a path in the file that is not this ticket's is not followed
        data = json.loads(file.read_text())
        del data['sha256']
        data['ticket'] = '/etc/hosts'
        file.write_text(json.dumps(data | {'sha256': replay.digest(data)}))
        self.assertIsNone(library._ticket_of(self.project.resolve(), key, None))

    def test_the_command_lists_and_asks(self):
        self.good_run()
        for argv, code, key in ((['tests'], 0, 'tickets'), (['tests', 'remove', '1'], 3, 'line')):
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                self.assertEqual(qa.main([*argv, '--project', str(self.project)]), code)
            self.assertIn(key, json.loads(printed.getvalue()))

    def test_run_all_takes_them_one_after_another(self):
        self.good_run()
        write(self.project, 'docs/queue/tickets/002.md', f'# T\n\n## Acceptance criteria\n\n- {WORDS[0]}\n')
        self.file = self.project / 'docs' / 'queue' / 'tickets' / '002.md'
        self.good_run()

        def said(status, screens=None):
            return {'status': status, 'reason': None, 'report': 'r', 'criteria': [{'verdict': status}],
                    'screens': screens}

        with mock.patch.object(session, 'rerun', side_effect=[said('pass'), said('pass')]) as rerun:
            out = library.run(self.project, 'all', asked=True)
        self.assertEqual((out['status'], [t['ticket'] for t in out['tickets']]), ('pass', ['1', '2']))
        self.assertEqual([c.kwargs['screens'] for c in rerun.call_args_list], [True, True])
        # a screen test that fails is a failure; one that passes adds no pass
        for results, status in (((said('pass', [{'verdict': 'fail'}]), said('pass')), 'fail'),
                                ((said('could not check', [{'verdict': 'pass'}]), said('pass')), 'could not check')):
            with mock.patch.object(session, 'rerun', side_effect=results):
                self.assertEqual(library.run(self.project, 'all', asked=True)['status'], status)
        with mock.patch.object(session, 'rerun', return_value={'status': 'ask', 'ask': 'run', 'line': 'l'}) as rerun:
            self.assertEqual(library.run(self.project, 'all')['ask'], 'run')
        rerun.assert_called_once()
        with self.assertRaisesRegex(QaError, 'no saved tests'):
            library.run(self.project, '9', asked=True)


class ScreenTest(Case):
    def test_only_what_is_steady_and_no_secret_is_kept(self):
        elements = app(element('Heading', 'Account', 10), element('Button', 'Edit', 60, value='hunter2'),
                       element('Button', '3 unread', 110), element('Button', 'ann@example.com', 160),
                       element('Button', 'Ann Smith, 5 messages', 210), element('StaticText', 'token abc', 260),
                       element('SecureTextField', 'Password', 310))
        self.assertEqual(library.known(elements), [['Heading', 'Account'], ['Button', 'Edit']])

    def test_a_way_that_cannot_be_taken_again_is_not_saved(self):
        screens = [{'name': 'Home', 'elements': HOME, 'way': [TAP, {'swipe': 'up'}]}]
        for n, step in enumerate(({'tap_at': [1, 2]}, {'type': {'into': {'label': 'Name'}, 'text': 'x'}},
                                  {'tap': {'label': 'Delete'}}, {'tap': {'label': 'ann@example.com'}})):
            screens.append({'name': f'Screen {"abcd"[n]}', 'elements': HOME, 'way': [step]})
        saved = self.screens_run(screens)
        self.assertEqual(saved['saved'], ['Home'])
        self.assertEqual([e['reason'] for e in saved['left_out']][0], replay.BY_POSITION)
        self.assertEqual(len(saved['left_out']), 4)
        data = json.loads(Path(saved['file']).read_text())
        self.assertNotIn('tap_at', json.dumps(data))
        self.assertEqual(data['screens'], [{'screen': 'Home', 'way': [TAP, {'swipe': 'up'}], 'known': KNOWN}])
        self.assertEqual(sorted(data), ['bundle_id', 'commit', 'format', 'saved_at', 'screens', 'sha256', 'ticket',
                                        'version'])  # no allowance, launch argument or environment

    def test_a_run_cut_short_or_with_no_screen_keeps_the_file(self):
        file = Path(self.screens_run([{'name': 'Home', 'elements': HOME, 'way': []}])['file'])
        kept = file.read_bytes()
        self.assertIsNone(self.screens_run([], commit='b'))
        self.assertIsNone(self.screens_run([{'name': 'Home', 'elements': HOME, 'way': []}], reason='stopped'))
        self.assertEqual(file.read_bytes(), kept)
        self.screens_run([{'name': 'Home', 'elements': HOME, 'way': []}], commit='c')
        self.assertEqual(self.commit_of(replay.previous_of(file)), 'aaa')
        library.back(self.project, '1', screens=True)
        self.assertEqual(self.commit_of(file), 'aaa')

    def test_they_are_listed_apart(self):
        self.screens_run([{'name': 'Home', 'elements': HOME, 'way': []}])
        listed = library.listing(self.project)
        self.assertEqual(listed['tickets'], [])
        self.assertEqual(listed['screen_tests'][0]['screens'], ['Home'])

    def test_what_is_read_back_is_checked_again(self):
        good = {'screen': 'Home', 'way': [TAP], 'known': KNOWN}
        self.assertIsNone(library.refused_screen(good))
        for more in ({'allow': ['Go']}, {'launch_env': {}}, {'way': [{'tap_at': [1, 1]}]},
                     {'way': [{'tap': {'label': 'Go', 'frame': 'x'}}]}, {'known': []},
                     {'known': [['StaticText', 'x']]}):
            with self.subTest(more=more):
                self.assertIsNotNone(library.refused_screen(good | more))
        file = Path(self.screens_run([{'name': 'Home', 'elements': HOME, 'way': []}])['file'])
        file.write_text(file.read_text().replace('"Go"', '"No"'))
        with self.assertRaisesRegex(QaError, 'sha256'):
            library.screen_tests(self.project, self.file)

    def walk(self, screen, way=(TAP,), alive=True, known=KNOWN):
        driver = mock.Mock(spec=['tap', 'swipe', 'type'])
        run = mock.Mock(axe=lambda: driver, on_device=lambda *a: alive)
        read = {'elements': HOME, 'seen': {str(i): {'hit': True, 'drawn': True} for i in range(len(HOME))}}
        with mock.patch.object(library.observe, 'first_screen'), mock.patch.object(library.observe, 'SETTLE', 0), \
                mock.patch.object(library.observe, 'read', return_value=read), \
                mock.patch.object(library.observe, 'settled', return_value=screen):
            answer = library.walk(run, 'app', None, {'screen': 'Home', 'way': list(way), 'known': known}, Path('x'))
        return answer, driver

    def test_a_walk_passes_fails_or_cannot_be_told(self):
        (said, why), driver = self.walk(HOME)
        self.assertEqual((said, why, driver.tap.call_count), ('pass', library.PASSED, 1))
        self.assertEqual(self.walk(app(element('Heading', 'Home', 10)))[0][0], 'fail')
        self.assertEqual(self.walk(app(element('Heading', 'Other', 10)))[0][0], 'could not check')
        self.assertEqual(self.walk(HOME, alive=False)[0][0], 'fail')

    def test_a_walk_never_taps_a_purchase(self):
        for label in ('Unlock Pro', 'Bet $5'):
            shown = app(element('Button', label, 100))
            driver = mock.Mock(spec=['tap'])
            run = mock.Mock(axe=lambda: driver, on_device=lambda *a: True)
            read = {'elements': shown, 'seen': {'1': {'hit': True, 'drawn': True}}}
            with mock.patch.object(library.observe, 'first_screen'), \
                    mock.patch.object(library.observe, 'read', return_value=read):
                said, why = library.walk(run, 'app', None, {
                    'screen': 'x', 'way': [{'tap': {'label': label}}], 'known': KNOWN}, Path('x'))
            self.assertEqual(said, 'could not check')
            self.assertIn(purchase.MARK, why)
            driver.tap.assert_not_called()

    def test_the_sweep_notes_each_screen_it_reached(self):
        seen = findings.Visits(findings.Findings(), self.tmp)
        screens = [{'name': 'Home', 'elements': HOME, 'way': []}, {'name': 'Gone', 'elements': HOME, 'way': [TAP]}]
        one = sweep._Sweep(mock.Mock(device='iPhone'), 'app', screens, self.tmp, seen)
        with mock.patch.object(one, 'reach', side_effect=[HOME, QaError('no')]), \
                mock.patch.object(one, 'appearances'):
            one.normal()
        self.assertEqual([s['name'] for s in seen.swept], ['Home'])

    def test_the_report_keeps_them_apart_from_the_criteria(self):
        said = report.markdown({'status': 'pass', 'screens': [{'screen': 'Home', 'verdict': 'pass', 'reason': 'ok'}],
                                'screens_saved': {'file': 'f', 'saved': ['Home'], 'left_out': []}})
        self.assertIn('## Screen tests\n', said)
        self.assertIn('None of these is a criterion', said)
        self.assertLess(said.index('## Criteria'), said.index('## Screen tests'))


class EndToEndTest(test_qa_session.SessionCase):
    def screens(self):
        seen = mock.Mock(swept=[{'name': 'Home', 'elements': HOME, 'way': []}])
        file = self.project / 'docs' / 'queue' / 'tickets' / '001.md'
        library.save_screens({'reason': None, 'commit': 'abc'}, self.project, file, {'bundle': 'com.example.app'},
                             seen)

    def test_a_run_is_listed_and_run_again(self):
        self.claude()
        self.assertEqual(self.run_qa()['status'], 'pass')
        self.screens()
        with mock.patch.object(session.model, 'call') as call:
            out = library.run(self.project, '1', out=self.tmp / 'again', asked=True)
        call.assert_not_called()
        self.assertEqual(out['status'], 'pass', out)
        self.assertEqual(out['tickets'][0]['screens'], {'pass': 1, 'fail': 0, 'could_not_check': 0}, out)
        listed = library.listing(self.project)
        self.assertEqual([r['kind'] for r in listed['tickets'][0]['results']], ['replay', 'run'])
        self.assertEqual(listed['screen_tests'][0]['last']['screens']['pass'], 1)

    def test_screen_tests_alone_pass_no_criterion(self):
        self.screens()
        out = library.run(self.project, 'all', out=self.tmp / 'again', asked=True)
        self.assertEqual(out['status'], 'could not check', out)
        self.assertEqual(out['tickets'][0]['criteria'], {'pass': 0, 'fail': 0, 'could_not_check': 1})
        self.assertEqual(out['tickets'][0]['screens']['pass'], 1, out)


if __name__ == '__main__':
    unittest.main()
