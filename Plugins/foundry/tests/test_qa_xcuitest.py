"""`qa.py export`: the XCUITest of a replay file, with no model, build or simulator."""
import contextlib
import io
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))
sys.path.insert(0, str(HERE.parent / 'sample' / 'qa' / 'xcui'))

from qa_stubs import QaCase  # noqa: E402
from support import write  # noqa: E402
from qa_core import QaError, replay, xcuitest  # noqa: E402
import prove  # noqa: E402
import qa  # noqa: E402

TEXT = "Tapping Go on the Home screen shows 'Done'."
HOSTILE = 'a"b\\(exit(1))\nc\rd\u2028e\u2029f\x00g\u202eh'


def entry(**more):
    base = {'id': 'c01', 'text': TEXT, 'go': [], 'start': [{'visible': {'label': 'Home', 'type': 'Heading'}}],
            'action': [{'tap': {'label': 'Go'}}], 'screen': {'visible': {'label': 'Home', 'type': 'Heading'}},
            'expect': [{'visible': {'label': 'Done'}}]}
    return base | more


def data(*entries, left_out=None):
    return {'bundle_id': 'com.example.app', 'commit': 'abc', 'saved': {e['id']: e for e in entries},
            'left_out': left_out or {}}


def render(loaded, words, **more):
    return xcuitest.render(loaded, words, 'QATicket1Tests', **{'max_steps': 5, 'wait': 10, **more})


def code(swift: str) -> str:
    """The Swift with its string literals and comments taken out."""
    return re.sub(r'"(?:\\.|[^"\\\n])*"|//[^\n]*', '', swift)


class RenderTest(unittest.TestCase):
    def test_one_method_for_each_criterion(self):
        swift, tests, left_out = render(data(entry()), [TEXT])
        self.assertEqual((tests, left_out), (['c01'], []))
        self.assertIn('XCUIApplication(bundleIdentifier: bundle)', swift)
        self.assertIn('private let bundle = "com.example.app"', swift)
        self.assertIn('private let holdSeconds: TimeInterval = 3.0', swift)
        body = swift[swift.index('func test_c01'):swift.index('// MARK')]
        order = ['launch()', 'confirm([.visible(Named(label: "Home", heading: true))], gone: [])',
                 'let wanted: [Wanted] = [.visible(Named(label: "Done"))]', 'notYet(wanted)', 'tap(Named(label: "Go"))',
                 'verify(.visible(Named(label: "Home", heading: true)), wanted, typed: [])']
        self.assertEqual(sorted(order, key=body.index), order, body)

    def test_selectors_and_values(self):
        self.assertEqual(xcuitest._named({'id': 'x', 'type': 'Button'}), 'Named(id: "x", type: .button)')
        self.assertEqual(xcuitest._wanted({'value': {'label': 'T'}, 'equals': '1'}), '.equals(Named(label: "T"), "1")')
        self.assertEqual(xcuitest._wanted({'value': {'label': 'T'}, 'contains': '1'}),
                         '.contains(Named(label: "T"), "1")')
        self.assertEqual(xcuitest._wanted({'gone': {'label': 'T'}}), '.gone(Named(label: "T"))')
        self.assertEqual(xcuitest._wanted({'running': True}), '.running')

    def test_a_scroll_is_tried_alone_first(self):
        swift, _, _ = render(data(entry(action=[{'tap': {'label': 'Go'}}, {'swipe': 'up'}])), [TEXT])
        body = swift[swift.index('func test_c01'):swift.index('// MARK')]
        self.assertLess(body.index('swipe("up")'), body.index('swipe("down")'))
        self.assertLess(body.index('swipe("down")'), body.index('tap(Named(label: "Go"))'))

    def test_left_out_and_refused_are_named(self):
        words = [TEXT, TEXT, TEXT, TEXT]
        refused = entry(id='c03', action=[{'tap_at': [1, 2]}])
        unknown = entry(id='c04', go=[{'tap': {'label': 'Menu', 'type': 'Wheel'}}])
        swift, tests, left_out = render(data(entry(), refused, unknown, left_out={'c02': 'its verdict was fail'}),
                                        words)
        self.assertEqual(tests, ['c01'])
        self.assertEqual([e['id'] for e in left_out], ['c02', 'c03', 'c04'])
        for ident in ('c02', 'c03', 'c04'):
            self.assertIn(f'// Left out {ident}:', swift)
            self.assertNotIn(f'test_{ident}', swift)
        self.assertIn('its verdict was fail', swift)
        self.assertIn('Wheel', swift)

    def test_no_test_is_an_error(self):
        with self.assertRaisesRegex(QaError, xcuitest.NOTHING):
            render(data(left_out={'c01': 'why'}), [TEXT])

    def test_a_literal_holds_no_code(self):
        said = xcuitest.literal(HOSTILE)
        self.assertEqual(said, '"a\\"b\\\\(exit(1))\\u{A}c\\u{D}d\\u{2028}e\\u{2029}f\\u{0}g\\u{202E}h"')
        self.assertEqual(said.splitlines(), [said])

    def test_hostile_data_stays_data(self):
        hostile = 'x\nfatalError()\u2028fatalError()\r*/ \\(fatalError()) "; fatalError() //'
        step = {'type': {'into': {'label': hostile}, 'text': hostile}}
        text = f'Typing in T: {hostile}'  # the guards want what a plan names in the criterion's own words
        loaded = data(entry(text=text, start=[{'visible': {'label': hostile}}], action=[step],
                            expect=[{'value': {'label': 'T'}, 'equals': hostile}]),
                      left_out={'c02': hostile})
        loaded |= {'commit': hostile, 'bundle_id': hostile}
        swift, tests, _ = render(loaded, [text, hostile], launch_args=[hostile], launch_env={hostile: hostile})
        self.assertEqual(tests, ['c01'])
        self.assertIn('type(', swift)
        self.assertNotIn('fatalError', code(swift))
        self.assertNotIn('\u2028', swift)
        self.assertNotIn('\r', swift)

    def test_no_launch_value_is_written(self):
        swift, _, _ = render(data(entry()), [TEXT], launch_args=['-fixed-data', '-Token', 'hush-bare', '--key=hush-key'],
                             launch_env={'SEED': 'hush-env'})
        self.assertNotIn('hush', swift)
        self.assertIn('private var launchArguments: [String] { ["-fixed-data", "-Token", given("QA_ARG_3"), '
                      '"--key=" + given("QA_ARG_4")] }', swift)
        self.assertIn('private var launchEnvironment: [String: String] { ["SEED": given("QA_ENV_SEED")] }', swift)
        for said in ('// QA_ARG_3:', '// QA_ARG_4:', '// QA_ENV_SEED:', 'func given(_ name: String)'):
            self.assertIn(said, swift)
        plain, _, _ = render(data(entry()), [TEXT])
        self.assertIn('private var launchArguments: [String] { [] }', plain)
        self.assertNotIn('TEST_RUNNER_', plain)

    def test_a_placeholder_in_data_is_not_filled(self):
        text = f'{TEXT} __BUNDLE__'
        swift, _, _ = render(data(entry(text=text, action=[{'tap': {'label': '__BUNDLE__'}}])), [text])
        self.assertIn('tap(Named(label: "__BUNDLE__"))', swift)


class ExportTest(QaCase):
    def setUp(self):
        super().setUp()
        write(self.project, 'tickets/1.md', (Path(prove.HERE) / 'export-ticket.md').read_text())

    def save(self):
        saved = prove.save_replay(self.project, 'abc')
        self.assertTrue(saved['file'], saved)
        return Path(saved['file'])

    def files(self):
        return {str(f.relative_to(self.project)): f.read_bytes() for f in self.project.rglob('*')
                if f.is_file() and '.git' not in f.parts}

    def run_export(self, *more):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            status = qa.main(['export', '--project', str(self.project), '--ticket', '1', *more])
        return status, json.loads(printed.getvalue())

    def test_the_sample_plan_is_exported_outside_the_project(self):
        self.save()
        before = self.files()
        status, result = self.run_export()
        self.assertEqual((status, result['status']), (0, 'ok'), result)
        self.assertEqual(result['tests'], ['c01', 'c02', 'c03', 'c04', 'c05'])
        self.assertEqual([e['id'] for e in result['left_out']], ['c06'])
        file = Path(result['file'])
        self.assertTrue(file.is_relative_to(self.data.resolve()), file)
        self.assertEqual(file.name, 'QATicket1Tests.swift')
        self.assertIn('final class QATicket1Tests: XCTestCase', file.read_text())
        self.assertEqual(self.files(), before)
        self.assertEqual(self.stubs.log('xcodebuild'), [])

    def test_out_may_not_be_in_the_project(self):
        self.save()
        other = self.tmp / 'worktree'
        subprocess.run(['git', '-C', str(self.project), 'worktree', 'add', '-q', '--detach', str(other)], check=True,
                       capture_output=True)
        link = self.tmp / 'link'
        link.symlink_to(self.project)
        before = self.files()
        for out in (self.project / 'T.swift', self.project / 'new' / 'T.swift', link / 'T.swift',
                    other / 'T.swift', self.project / '.git' / 'T.swift'):
            with self.subTest(out=out):
                status, result = self.run_export('--out', str(out))
                self.assertEqual((status, result['status']), (2, 'could not check'), result)
                self.assertIn('in the project', result['reason'])
                self.assertFalse(out.exists())
        self.assertEqual(self.files(), before)
        status, result = self.run_export('--out', str(self.tmp / 'ok' / 'T.swift'))
        self.assertEqual(status, 0, result)
        self.assertTrue((self.tmp / 'ok' / 'T.swift').is_file())

    def test_a_missing_or_changed_replay_file_is_replays_error(self):
        status, result = self.run_export()
        self.assertEqual((status, result['reason']), (2, replay.NO_FILE))
        file = self.save()
        file.write_text(file.read_text().replace('Sync finished', 'Sync'))
        status, result = self.run_export()
        self.assertEqual(status, 2)
        self.assertIn('sha256', result['reason'])


if __name__ == '__main__':
    unittest.main()
