"""A problem the tester found, saved as a test and replayed with no model, on a stand-in app with planted faults."""
from __future__ import annotations

import json
import struct
import subprocess
import unittest
import zlib
from pathlib import Path
from unittest import mock

from support import DataDirCase, commit, make_repo, write

from qa_core import QaError, library, pixels, problems, sim, tester
import qa


def node(kind, label, y, value=None):
    return {'type': kind, 'AXLabel': label, 'AXValue': value, 'children': [],
            'frame': {'x': 20, 'y': y, 'width': 200, 'height': 40}}


class App:
    """`Refresh` does nothing and `Export` ends it, until `fixed`; `Add` shows a total that stays 0 until `fixed`."""

    def __init__(self, fixed=False):
        self.fixed, self.looks = fixed, ''
        self.extra = []  # more on the first screen
        self.start()

    def start(self):
        self.running, self.refreshed, self.added, self.page, self.tapped = True, False, 0, 'home', []

    def describe(self):
        if not self.running:
            children = [node('Button', 'Safari', 100)]
        elif self.page == 'home':
            children = [node('Heading', 'Home', 60), node('Button', 'Refresh', 100), node('Button', 'Export', 150),
                        node('Button', 'Cart', 200), *self.extra]
            if self.refreshed:
                children.append(node('StaticText', 'Updated', 300))
        else:
            total = self.added if self.fixed else 0
            children = [node('Heading', 'Cart', 60), node('Button', 'Add', 100),
                        node('StaticText', f'{self.added} items, total {total}', 300)]
        label = 'Sample' if self.running else 'SpringBoard'
        return [{'type': 'Application', 'AXLabel': label,
                 'frame': {'x': 0, 'y': 0, 'width': 400, 'height': 800}, 'children': children}]

    def tap(self, x, y):
        for child in self.describe()[0]['children']:
            f = child['frame']
            if child['type'] == 'Button' and f['y'] <= y <= f['y'] + f['height']:
                name = child['AXLabel']
                self.tapped.append(name)
                if name == 'Refresh':
                    self.refreshed = self.fixed
                elif name == 'Export':
                    self.running = self.fixed
                elif name == 'Cart':
                    self.page = 'cart'
                elif name == 'Add':
                    self.added += 1

    def screenshot(self, path):
        Path(path).write_text(json.dumps([self.describe(), self.looks]))

    def swipe(self, *line, **how):
        pass

    def run(self, *args):
        pass


class Case(DataDirCase):
    STARTER = False

    def setUp(self):
        super().setUp()
        self.project = make_repo(self.tmp / 'app')
        write(self.project, 'README.md', 'app\n')
        commit(self.project)
        for patch in (mock.patch.object(tester, 'SETTLE', 0), mock.patch.object(problems.observe, 'SETTLE', 0),
                      mock.patch.object(tester.time, 'sleep', lambda s: None),
                      mock.patch.object(problems, 'picture', lambda one, png, screen: png and png.read_text()),
                      mock.patch.object(problems, 'alike', lambda a, b, w: a.read_text() == b.read_text())):
            patch.start()
            self.addCleanup(patch.stop)
        self.closed = 0

    def one(self, app, **more) -> tester.Tester:
        work = self.tmp / f'work-{len(list(self.tmp.glob("work-*")))}'
        (work / 'tmp').mkdir(parents=True)
        (work / 'out').mkdir()
        run = mock.Mock()
        run.work = work
        run.axe.return_value = app

        def on_device(action, *args):
            if action is sim.alive:
                return app.running
            if action is sim.launch:
                app.start()
        run.on_device.side_effect = on_device
        app.describe_ = app.describe
        made = tester.Tester(run, 'com.example.app', work / 'out', 'test it', **more)
        made.root, made.sha = self.project.resolve(), 'a' * 40
        return made

    def found(self, app, taps, title='A problem', **more) -> Path:
        """A run as the tester records it: the taps, the problem noted, tried twice more and seen. Its report folder."""
        one = self.one(app, **more)
        one._fresh()
        for label in taps:
            line = one.act('tap', label=label)
            self.assertNotIn('NOT DONE', line)
        one.problem('broken', title, 'it should not', 'picture')
        for _ in range(tester.TIMES):
            words, _ = self.again(one, 1)
            one.confirm(1, True)
        one.report('done')
        return one.out

    def again(self, one, number):
        with mock.patch.object(tester.Tester, 'look', lambda self: ('', None)):
            return one.again(number)

    def keep(self, app, taps, **how) -> str:
        return problems.keep(self.project, self.found(app, taps, **how), 1)['name']

    def replay(self, app, name, **more) -> dict:
        def start(*args, **kwargs):
            def close():
                self.closed += 1
                return []
            return self.one(app, **more), close
        with mock.patch.object(tester, 'start', start):
            return problems.run(self.project, name)

    def said(self, result) -> list:
        return [(r['status'], r['reason']) for r in result['problems']]


def png(path: Path, width: int, height: int, dark: list) -> Path:
    """A white picture with the pixels of `dark` black."""
    rows = b''.join(b'\x00' + b''.join(b'\x00\x00\x00' if (x, y) in dark else b'\xff\xff\xff' for x in range(width))
                    for y in range(height))

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))
    path.write_bytes(pixels.SIGNATURE + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
                     + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
    return path


class Pictures(DataDirCase):
    STARTER = False

    def test_a_speck_is_the_same_screen_and_a_mark_is_not(self):
        plain = png(self.tmp / 'a.png', 100, 200, [])
        speck = png(self.tmp / 'b.png', 100, 200, [(50, 100), (51, 100), (52, 100)])
        marked = png(self.tmp / 'c.png', 100, 200, [(x, y) for x in range(40, 50) for y in range(100, 110)])
        status = png(self.tmp / 'd.png', 100, 200, [(x, 5) for x in range(40)])
        self.assertTrue(problems.alike(plain, speck, 100))
        self.assertFalse(problems.alike(plain, marked, 100))
        self.assertTrue(problems.alike(plain, status, 100))  # the status bar is left out
        self.assertIsNone(problems.alike(plain, None, 100))


class Replayed(Case):
    def test_the_steps_are_the_recorded_ones_and_not_the_agents_words(self):
        name = self.keep(App(), ['Cart', 'Add'], title='Tap Delete everything to see it')
        test = problems.read(problems._named(self.project.resolve(), name))
        self.assertEqual([(s['action'], s['target']['label']) for s in test['steps']], [('tap', 'Cart'), ('tap', 'Add')])

    def test_a_dead_button_still_there_gone_and_no_model(self):
        name = self.keep(App(), ['Refresh'])
        self.assertEqual(problems.read(problems._named(self.project.resolve(), name))['mark']['kind'], 'nothing')
        with mock.patch.object(subprocess, 'Popen', side_effect=AssertionError('nothing may be started')), \
                mock.patch.object(subprocess, 'run', side_effect=AssertionError('nothing may be started')), \
                mock.patch.object(library, '_root', lambda p: Path(p).resolve()), \
                mock.patch.object(library, '_id', lambda root: problems.replay.digest(
                    str(root.resolve() / '.git'))[:16]), \
                mock.patch.object(library, 'remember', lambda root: None), \
                mock.patch.object(library, 'project_folder', lambda root: None):
            still, gone = self.replay(App(), name), self.replay(App(fixed=True), name)
        self.assertEqual((still['status'], gone['status']), ('still there', 'gone'), (still, gone))
        self.assertEqual(self.closed, 2)
        self.assertNotIn('pass', json.dumps([still, gone]))

    def test_a_crash_still_there_and_gone(self):
        name = self.keep(App(), ['Export'])
        self.assertEqual(self.replay(App(), name)['status'], 'still there')
        self.assertEqual(self.replay(App(fixed=True), name)['status'], 'gone')

    def test_a_wrong_value_still_there_but_changed_is_not_called_gone(self):
        name = self.keep(App(), ['Cart', 'Add'])
        self.assertEqual(self.replay(App(), name)['status'], 'still there')
        result = self.replay(App(fixed=True), name)
        self.assertEqual(result['status'], 'could not check', result)
        self.assertIn('total 1', result['problems'][0]['reason'])

    def test_the_same_words_with_another_picture_cannot_be_told(self):
        name = self.keep(App(), ['Cart', 'Add'])
        app = App()
        app.looks = 'the text is readable now'
        self.assertEqual(self.replay(app, name)['status'], 'could not check')

    def test_a_screen_that_cannot_be_reached(self):
        name = self.keep(App(), ['Cart', 'Add'])
        app = App()
        app.describe = lambda real=app.describe: [dict(real()[0], children=[node('Button', 'Settings', 100)])]
        status, reason = self.said(self.replay(app, name))[0]
        self.assertEqual(status, 'could not check')
        self.assertIn('could not be reached', reason)
        self.assertEqual(app.tapped, [])

    def test_an_app_that_ends_on_the_way_is_not_gone(self):
        name = self.keep(App(), ['Cart', 'Add'])
        app = App()
        tap = app.tap

        def dies(x, y):
            tap(x, y)
            app.running = False
        app.tap = dies
        self.assertEqual(self.replay(app, name)['status'], 'could not check')

    def test_two_tries_that_disagree(self):
        name = self.keep(App(), ['Export'])
        app, starts = App(fixed=True), []

        def start(real=app.start):
            real()
            starts.append(1)
            app.fixed = len(starts) == 1
        app.start = start
        status, reason = self.said(self.replay(app, name))[0]
        self.assertEqual(status, 'could not check')
        self.assertIn('disagree', reason)

    def test_the_last_result_is_listed(self):
        name = self.keep(App(), ['Export'])
        self.replay(App(fixed=True), name)
        entry = library.listing(self.project)['problem_tests'][0]
        self.assertEqual((entry['name'], entry['last']['status']), (name, 'gone'))

    def test_the_user_is_asked_before_anything_is_built(self):
        name = self.keep(App(), ['Export'])
        with mock.patch.object(tester, 'start', lambda *a, **k: (None, 'May it build?')):
            self.assertEqual(problems.run(self.project, name),
                             {'status': 'ask', 'ask': 'run', 'line': 'May it build?'})


class Guarded(Case):
    def rewrite(self, name, change) -> None:
        """A saved file changed by someone who also mended its checksum."""
        file = problems._named(self.project.resolve(), name)
        data = json.loads(file.read_text())
        data.pop('sha256')
        change(data)
        data['sha256'] = problems.replay.digest(data)
        file.write_text(json.dumps(data))

    def test_a_forbidden_step_is_refused(self):
        for label in ('Delete account', 'Buy now', 'Send', 'Sign out'):
            with self.subTest(label):
                name = self.keep(App(), ['Cart', 'Add'])
                self.rewrite(name, lambda d: d['steps'][0]['target'].update(label=label, y=400))
                app = App()
                app.extra = [node('Button', label, 400)]
                status, reason = self.said(self.replay(app, name))[0]
                self.assertEqual(status, 'could not check')
                self.assertIn('was not done', reason)
                self.assertEqual(app.tapped, [])

    def test_a_file_changed_or_of_another_form_is_not_run(self):
        name = self.keep(App(), ['Export'])
        file = problems._named(self.project.resolve(), name)
        file.write_text(file.read_text().replace('Export', 'Delete'))
        app = App()
        status, reason = self.said(self.replay(app, name))[0]
        self.assertEqual(status, 'could not check')
        self.assertIn('sha256', reason)
        self.assertEqual(app.tapped, [])

    def test_a_test_account_is_never_saved(self):
        name = self.keep(App(), ['Export'])
        test = problems.read(problems._named(self.project.resolve(), name))
        test['steps'].append({'action': 'type', 'value': 'account_password'})
        self.assertIn('test account', problems.refused(test))

    def test_another_app_than_the_one_it_was_found_in(self):
        name = self.keep(App(), ['Export'])
        self.rewrite(name, lambda d: d.update(bundle_id='com.other'))
        self.assertEqual(self.replay(App(), name)['status'], 'could not check')


class Saving(Case):
    def files(self) -> list:
        return sorted(str(f.relative_to(self.project)) for f in self.project.rglob('*')
                      if f.is_file() and '.git' not in f.parts)

    def test_nothing_is_written_to_the_project_without_being_asked(self):
        before = self.files()
        out = self.found(App(), ['Export'])
        self.assertEqual(library.listing(self.project)['problem_tests'], [])
        name = problems.keep(self.project, out, 1)['name']
        self.replay(App(), name)
        asked = library.save(self.project, name)
        self.assertEqual(asked['status'], 'ask')
        self.assertEqual(self.files(), before)
        done = library.save(self.project, name, asked=True)
        self.assertEqual(done['written'], [f'qa-tests/{name}.problem.json'])
        self.assertEqual(library.save(self.project, 'problems', asked=True)['written'], [])

    def test_the_projects_copy_is_run_where_there_is_none_of_your_own(self):
        name = self.keep(App(), ['Export'])
        library.save(self.project, name, asked=True)
        library.remove(self.project, name, asked=True)
        entry = library.listing(self.project)['problem_tests'][0]
        self.assertEqual(entry['source'], 'project')
        self.assertEqual(self.replay(App(), name)['status'], 'still there')

    def test_removed_and_brought_back(self):
        name = self.keep(App(), ['Export'])
        self.assertEqual(library.remove(self.project, name)['status'], 'ask')
        library.remove(self.project, name, asked=True)
        self.assertEqual(problems.listing(self.project.resolve()), [])
        library.back(self.project, name)
        self.assertEqual(len(problems.listing(self.project.resolve())), 1)

    def test_only_a_problem_seen_every_time_can_be_saved(self):
        one = self.one(App())
        one._fresh()
        one.act('tap', label='Export')
        one.problem('broken', 'x', '', 'picture')
        one.problem('untried', 'y')
        one.report('done')
        for number in (1, 2, 3):
            with self.subTest(number), self.assertRaises(QaError):
                problems.keep(self.project, one.out, number)

    def test_the_command(self):
        out = self.found(App(), ['Export'])
        with mock.patch('builtins.print'):
            self.assertEqual(qa.main(['tests', 'keep', '1', '--project', str(self.project), '--run', str(out)]), 0)
            self.assertEqual(qa.main(['tests', 'keep', '9', '--project', str(self.project), '--run', str(out)]), 2)


if __name__ == '__main__':
    unittest.main()
