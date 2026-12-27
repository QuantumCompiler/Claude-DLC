"""The replay file a `qa.py run` leaves, and `qa.py replay`: end to end on the stand-ins, and the rules on their own."""
import contextlib
import io
import json
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from support import write  # noqa: E402
from qa_core import plan, replay, session  # noqa: E402
import qa  # noqa: E402
import test_qa_session  # noqa: E402  (its classes are reached through it, so their tests run once)

FIRST = "Tapping Go on the Home screen shows 'Done'."
SECOND = "Tapping Go on the Home screen shows the 'Go' button."


def files(folder: Path) -> dict:
    return {str(f.relative_to(folder)): f.read_bytes() for f in folder.rglob('*') if f.is_file()}


class ReplayRunTest(test_qa_session.SessionCase):
    def replays(self) -> list:
        return list((self.data / 'qa' / 'replays').rglob('*.json'))

    def test_a_good_run_is_saved_outside_the_project(self):
        self.claude()
        before = files(self.project)
        result = self.run_qa()
        self.assertEqual(result['status'], 'pass', result)
        self.assertEqual(files(self.project), before)
        file = Path(result['replay']['file'])
        self.assertTrue(file.resolve().is_relative_to(self.data.resolve()))
        self.assertEqual((file.name, stat.S_IMODE(file.stat().st_mode)), ('1.json', 0o600))
        data = json.loads(file.read_text())
        self.assertEqual((data['format'], data['version'], data['bundle_id'], data['commit']),
                         ('foundry-qa-replay', 1, 'com.example.app', result['commit']))
        self.assertEqual(data['criteria_sha256'], replay.digest([FIRST]))
        self.assertEqual(data.pop('sha256'), replay.digest(data))
        self.assertEqual(data['left_out'], [])
        entry = data['criteria'][0]
        self.assertEqual((entry['id'], entry['go'], entry['action']), ('c01', [], [{'tap': {'label': 'Go'}}]))
        self.assertEqual(entry['expect'], [{'visible': {'label': 'Done'}}])
        self.assertIn('## Replay', Path(result['report']).read_text())

    def test_a_step_by_position_is_left_out(self):
        write(self.project, 'docs/queue/tickets/001.md',
              f'# T\n\n## Acceptance criteria\n\n- {FIRST}\n- {SECOND}\n')
        fake = self.claude()
        said = test_qa_session.answers()
        entry = json.loads(said['You plan'])['criteria'][0]
        by_position = entry | {'id': 'c02', 'action': [{'tap_at': [60, 170]}], 'expect': [{'visible': {'label': 'Go'}}]}
        said['You plan'] = json.dumps({'criteria': [entry, by_position]})
        test_qa_session.FakeClaude(fake.path.parent, said)
        result = self.run_qa()
        self.assertEqual([c['verdict'] for c in result['criteria']], ['pass', 'could not check'], result)
        self.assertEqual(result['replay']['saved'], ['c01'])
        data = json.loads(Path(result['replay']['file']).read_text())
        self.assertEqual([c['id'] for c in data['criteria']], ['c01'])
        self.assertEqual([(c['id'], c['reason']) for c in data['left_out']], [('c02', replay.BY_POSITION)])
        self.assertNotIn('tap_at', json.dumps(data))
        self.assertIn(f'Left out c02: `{replay.BY_POSITION}`', Path(result['report']).read_text())

    def test_a_failed_run_keeps_the_earlier_file(self):
        self.claude()
        earlier = Path(self.run_qa()['replay']['file']).read_bytes()
        self.ticket('Finished')
        self.claude(expected='Finished')
        result = self.run_qa()
        self.assertEqual(result['status'], 'fail', result)
        self.assertEqual((result['replay']['file'], result['replay']['why']), (None, 'a criterion failed'))
        self.assertEqual([f.read_bytes() for f in self.replays()], [earlier])

    def test_nothing_passed_writes_nothing(self):
        self.claude(ok=False)
        result = self.run_qa()
        self.assertIsNone(result['replay']['file'])
        self.assertEqual(self.replays(), [])


class ReplayAgainTest(test_qa_session.SessionCase):
    def saved(self):
        self.fake = self.claude()
        result = self.run_qa()
        self.assertEqual(result['status'], 'pass', result)
        return Path(result['replay']['file'])

    def rerun(self, **more):
        return session.rerun(self.project, '001', out=self.tmp / 'again', **{'asked': True, **more})

    def change(self, file, edit, sign=True):
        data = json.loads(file.read_text())
        old = data.pop('sha256')
        edit(data)
        file.write_text(json.dumps(data | {'sha256': replay.digest(data) if sign else old}))

    def app_taps(self) -> list:
        return [t for t in self.stubs.state()['taps'] if t[0] == 'com.example.app']

    def test_it_passes_with_no_model_and_changes_nothing(self):
        file = self.saved()
        before, kept, calls = files(self.project), file.read_bytes(), len(self.fake.calls())
        printed = io.StringIO()
        with mock.patch.object(session.model, 'call') as call, mock.patch.object(session.drive, 'Driver') as driver, \
                mock.patch.object(session.plan, 'make_plan') as planner, \
                mock.patch.object(session.plan, 'check_plan') as checker, \
                mock.patch.object(session.findings, 'look') as looker, contextlib.redirect_stdout(printed):
            code = qa.main(['replay', '--project', str(self.project), '--ticket', '001', '--out',
                            str(self.tmp / 'again'), '--asked'])
        for used in (call, driver, planner, checker, looker):
            used.assert_not_called()
        result = json.loads(printed.getvalue())
        self.assertEqual((code, result['status'], result['cost'], result['replay']), (0, 'pass', None, None), result)
        self.assertEqual(len(self.fake.calls()), calls)
        self.assertEqual((files(self.project), file.read_bytes()), (before, kept))
        self.assertIn('no model was called', Path(result['report']).read_text())
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()

    def test_a_changed_app_fails(self):
        file = self.saved()
        kept = file.read_bytes()
        self.stubs.switch(verify=True, done_label='Finished')
        result = self.rerun()
        self.assertEqual(result['status'], 'fail', result)
        self.assertEqual(file.read_bytes(), kept)

    def refused(self, why):
        result = self.rerun()
        self.assertEqual(result['status'], 'could not check', result)
        self.assertIn(why, result['reason'])
        self.assertNotIn('pass', [c['verdict'] for c in result['criteria']])
        self.assertEqual(self.left_over(), [])

    def test_no_file_is_an_error(self):
        self.claude()
        self.refused('there is no replay file')
        self.assertEqual(self.stubs.log('xcodebuild'), [])

    def test_a_bad_file_is_an_error(self):
        file = self.saved()
        good = file.read_bytes()
        cases = (
            ('could not be read', lambda: file.write_bytes(good[:40])),
            ('sha256', lambda: self.change(file, lambda d: d['criteria'][0].update(expect=[]), sign=False)),
            ('another version', lambda: self.change(file, lambda d: d.update(version=2))),
            ('is of the app com.example.other', lambda: self.change(
                file, lambda d: d.update(bundle_id='com.example.other'))),
            ('each of', lambda: self.change(file, lambda d: d['criteria'].append(d['criteria'][0]))),
        )
        for why, damage in cases:
            with self.subTest(why):
                file.write_bytes(good)
                damage()
                self.refused(why)

    def test_other_criteria_are_an_error(self):
        self.saved()
        self.ticket('Finished')
        self.refused('criteria changed')

    def test_what_was_left_out_is_not_passed(self):
        write(self.project, 'docs/queue/tickets/001.md',
              f'# T\n\n## Acceptance criteria\n\n- {FIRST}\n- {SECOND}\n')
        fake = self.claude()
        said = test_qa_session.answers()
        entry = json.loads(said['You plan'])['criteria'][0]
        by_position = entry | {'id': 'c02', 'action': [{'tap_at': [60, 170]}], 'expect': [{'visible': {'label': 'Go'}}]}
        said['You plan'] = json.dumps({'criteria': [entry, by_position]})
        test_qa_session.FakeClaude(fake.path.parent, said)
        self.assertEqual(self.run_qa()['replay']['saved'], ['c01'])
        result = self.rerun()
        self.assertEqual([c['verdict'] for c in result['criteria']], ['pass', 'could not check'], result)
        self.assertEqual(result['status'], 'could not check')
        self.assertIn(replay.BY_POSITION, result['criteria'][1]['reason'])

    def test_a_step_the_guards_refuse_is_not_run(self):
        file = self.saved()
        good = file.read_bytes()
        edits = ({'action': [{'tap_at': [60, 170]}]}, {'go': [{'tap_at': [60, 170]}]},
                 {'go': [{'tap': {'label': 'Go', 'type': 'Button'}}]},  # the action itself
                 {'action': [{'tap': {'label': 'Delete everything'}}]}, {'picture': True})
        taps = self.app_taps()
        for edit in edits:
            with self.subTest(edit=edit):
                file.write_bytes(good)
                self.change(file, lambda d: d['criteria'][0].update(edit))
                result = self.rerun()
                self.assertEqual(result['status'], 'could not check', result)
                self.assertIn('not run', result['criteria'][0]['reason'])
                self.assertEqual(self.app_taps(), taps)

    def test_consent_is_asked_first(self):
        self.saved()
        builds = len(self.stubs.log('xcodebuild'))
        result = self.rerun(asked=False)
        self.assertEqual((result['status'], result['ask']), ('ask', 'run'))
        self.assertEqual(len(self.stubs.log('xcodebuild')), builds)


class ReplayRulesTest(test_qa_session.QaCase):
    def test_the_first_screen_passes_the_guards_again(self):
        text = 'Tapping Back returns to the home screen.'
        start, action = [{'visible': {'label': 'Detail', 'type': 'Heading'}}], [{'tap': {'label': 'Back'}}]
        heading = {'visible': {'label': 'Home', 'type': 'Heading'}}
        planned = {'start': start, 'action': action, 'screen': plan.FIRST, 'expect': [plan.FIRST]}
        ran = planned | {'go': [], 'screen': heading, 'expect': [{'visible': {'label': 'Go', 'type': 'Button'}}]}
        result = {'reason': None, 'commit': 'abc', 'criteria': [{'id': 'c01', 'text': text, 'verdict': 'pass'}]}
        ticket = write(self.project, 'tickets/8.md', 't')
        replay.save(result, self.project, ticket, [text], 'com.example.app', {'c01': planned}, {'c01': ran})
        saved = replay.load(self.project, ticket, [text])['saved']['c01']
        self.assertIsNone(replay.refused(saved, 5))
        self.assertEqual(replay.run_plan(saved)['expect'], ran['expect'])
        self.assertIn('not in the words', replay.refused({k: v for k, v in saved.items() if k != replay.MARKS}, 5))

    def save(self, verdicts, ran, reason=None):
        result = {'reason': reason, 'commit': 'abc',
                  'criteria': [{'id': f'c{n:02d}', 'text': 't', 'verdict': v} for n, v in enumerate(verdicts, 1)]}
        ticket = write(self.project, 'tickets/7.md', 't')
        return replay.save(result, self.project, ticket, ['t'], 'com.example.app', {}, ran)

    def test_only_what_passed_by_name_is_saved(self):
        tap = {'tap': {'label': 'Go'}}
        ran = {'c01': {'go': [tap], 'action': [tap]}, 'c02': {'go': [{'tap_at': [1, 2]}], 'action': [tap]},
               'c03': {'go': [], 'action': [tap]}}
        out = self.save(['pass', 'pass', 'could not check'], ran)
        self.assertEqual(out['saved'], ['c01'])
        self.assertEqual([e['id'] for e in out['left_out']], ['c02', 'c03'])
        data = json.loads(Path(out['file']).read_text())
        self.assertEqual(data['criteria'][0]['go'], [tap])

    def test_a_run_cut_short_writes_nothing(self):
        out = self.save(['pass'], {'c01': {'action': []}}, reason='the simulator went away')
        self.assertEqual((out['file'], out['why']), (None, 'the run did not go to its end'))

    def test_a_worktree_shares_the_file(self):
        other = self.tmp / 'worktree'
        subprocess.run(['git', '-C', str(self.project), 'worktree', 'add', '-q', '--detach', str(other)], check=True,
                       capture_output=True)
        here = replay.file_for(self.project, self.project / 'tickets' / '007.md')
        self.assertEqual(here, replay.file_for(other, other / 'tickets' / '7.md'))


if __name__ == '__main__':
    unittest.main()
