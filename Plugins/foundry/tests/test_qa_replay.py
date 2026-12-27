"""The replay file a `qa.py run` leaves: end to end on the stand-ins, and its rules on their own."""
import json
import stat
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from support import write  # noqa: E402
from qa_core import replay  # noqa: E402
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


class ReplayRulesTest(test_qa_session.QaCase):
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
