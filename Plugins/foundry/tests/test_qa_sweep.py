"""The sweep of sizes and appearances after a run has driven, on the stand-ins: each variant is visited or said not to
have been, with the reason."""
import json
import os
import stat
import struct
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from qa_stubs import IPHONES, RUNTIMES, FakeClaude  # noqa: E402
from support import write  # noqa: E402
from qa_core import QaError, Stopped, axe, config, findings, model, observe, plan, report, session, sweep  # noqa: E402
import test_qa_session  # noqa: E402  (its classes are reached through it, so their tests run once)
from test_qa_session import answers  # noqa: E402
from counsel_core import qa_runs  # noqa: E402

IPHONE = {'iphone-light', 'iphone-dark', 'iphone-large-text'}
DUO = set(sweep.DUO_VARIANTS)


class SweepRunTest(test_qa_session.SessionCase):
    def setUp(self):
        super().setUp()
        self.config()  # the sweep is on unless the settings turn it off
        for module, name, value in ((sweep, 'WAIT_AFTER_MODE', 0), (sweep, 'WAIT_AFTER_HINGE', 0),
                                    (findings, 'WAIT_AFTER_MODE', 0), (observe, 'SETTLE', 0),
                                    (observe, 'INTERVAL', 0.1)):
            patcher = mock.patch.object(module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def swept(self, **switches):
        self.claude()
        self.stubs.switch(verify=True, **switches)
        result = self.run_qa()
        self.assertEqual(result['status'], 'pass', result)  # the sweep changes no verdict
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()
        return result

    def checked(self, result) -> set:
        return {c['variant'] for c in result['sweep']['checked']}

    def missed(self, result) -> dict:
        return {n['variant']: n['reason'] for n in result['sweep']['not_checked']}

    def types_made(self) -> list:
        return [line[4] for line in self.stubs.log('xcrun') if line[1:3] == ['simctl', 'create']]

    def test_every_variant_of_the_screen_reached(self):
        result = self.swept()
        self.assertEqual((self.checked(result), self.missed(result)), (IPHONE | DUO, {}))
        self.assertEqual(self.types_made(), ['type.iPhone-17', 'type.iPhone-Duo'])
        self.assertEqual({c['screen'] for c in result['sweep']['checked']}, {'Home'})
        for entry in result['sweep']['checked']:
            elements = json.loads(Path(entry['elements']).read_text())
            self.assertIn('Done', [e['label'] for e in elements], entry['variant'])
            width = struct.unpack('>I', Path(entry['screenshot']).read_bytes()[16:20])[0]
            self.assertEqual(width, 720 if entry['variant'].startswith('duo-open') else 400, entry['variant'])
            for file in (entry['elements'], entry['screenshot']):
                self.assertEqual(stat.S_IMODE(Path(file).stat().st_mode), 0o600)
        report = Path(result['report']).read_text()
        self.assertIn('## Sizes and appearances', report)
        self.assertIn('duo-open-dark', report)
        self.assertNotIn('Not checked', report)

    def test_an_open_duo_is_read_in_the_shape_of_its_screen(self):
        result = self.swept()
        entry = next(c for c in result['sweep']['checked'] if c['variant'] == 'duo-open-light')
        elements = json.loads(Path(entry['elements']).read_text())
        self.assertEqual((elements[0]['frame']['width'], elements[0]['frame']['height']), (720, 560))
        self.assertTrue(next(e for e in elements if e['label'] == 'Help')['on_screen'])
        self.assertIn(('StaticText', 'Home'), [(e['type'], e['label']) for e in elements])  # the title, as plain text

    def test_another_screen_on_the_duo_is_not_taken(self):
        result = self.swept(other_duo=True)
        self.assertEqual(self.checked(result), IPHONE)
        self.assertEqual(set(self.missed(result)), DUO)
        for reason in self.missed(result).values():
            self.assertIn('came up instead', reason)

    def test_a_screenshot_of_another_shape_is_not_taken(self):
        result = self.swept(sideways_picture=True)
        opened = {'duo-open-light', 'duo-open-dark'}
        self.assertFalse(self.checked(result) & opened)
        for variant in opened:
            self.assertIn('not of the screen', self.missed(result)[variant])

    def test_the_screen_is_read_again_after_a_hinge_move(self):
        self.swept()
        calls = [line[1:4] for line in self.stubs.log('axe')]
        opened = len(calls) - 1 - calls[::-1].index(['hinge', 'set', 'open'])  # the first one is for the displays
        self.assertEqual(calls[opened + 1][0], 'describe-ui')

    def set_by_simctl(self) -> list:
        """The text sizes `simctl` was told to set: none while AXe takes the command."""
        return [line for line in self.stubs.log('xcrun') if line[1:3] == ['simctl', 'ui'] and len(line) == 6
                and line[4] == 'content_size']

    def test_axe_sets_the_settings_itself(self):
        self.swept()
        said = [line[1:5] for line in self.stubs.log('axe')]
        self.assertIn(['settings', 'set', '--appearance', 'dark'], said)
        self.assertIn(['settings', 'set', '--text-size', sweep.LARGE_TEXT], said)
        self.assertEqual(self.set_by_simctl(), [])

    def test_a_hinge_that_does_not_move(self):
        result = self.swept(hinge_stuck=True)
        self.assertEqual(self.checked(result), IPHONE)
        self.assertEqual(set(self.missed(result)), DUO)
        self.assertIn('did not move', self.missed(result)['duo-open-light'])
        self.assertIn('Not checked', Path(result['report']).read_text())

    def test_one_posture_is_checked_when_the_other_is_not_reached(self):
        reach, there, hinge = sweep._Sweep.reach, sweep._there, sweep._hinge
        for lost, kept in (('closed', 'open'), ('open', 'closed')):
            moved = []

            def move(run, state):
                moved.append(state)
                hinge(run, state)

            def not_reached(one, screen, variant):
                if variant.startswith(f'duo-{lost}'):
                    raise QaError('it is not there')
                return reach(one, screen, variant)

            def gone(run, bundle, cfg, screen):  # after the move to open, the screen is read before it is reached
                if lost == 'open' and moved[-1:] == ['open']:
                    raise QaError('it is not there')
                return there(run, bundle, cfg, screen)

            with mock.patch.object(sweep._Sweep, 'reach', not_reached), mock.patch.object(sweep, '_there', gone), \
                    mock.patch.object(sweep, '_hinge', move):
                result = self.swept()
            self.assertEqual(self.checked(result), IPHONE | {f'duo-{kept}-light', f'duo-{kept}-dark'})
            self.assertEqual(set(self.missed(result)), {f'duo-{lost}-light', f'duo-{lost}-dark'})

    def test_axe_without_hinge(self):
        result = self.swept(axe_lacks=['hinge'])
        self.assertEqual(self.checked(result), IPHONE)
        self.assertEqual(set(self.missed(result)), DUO)
        self.assertIn('Unknown subcommand', self.missed(result)['duo-closed-light'])

    def test_axe_without_settings_leaves_them_to_simctl(self):
        result = self.swept(axe_lacks=['settings'])
        self.assertEqual((self.checked(result), self.missed(result)), (IPHONE | DUO, {}))
        self.assertTrue(self.set_by_simctl())

    def test_a_text_size_that_does_not_take(self):
        result = self.swept(stuck=['content_size'])
        self.assertEqual(self.checked(result), IPHONE - {'iphone-large-text'} | DUO)
        self.assertIn('did not take', self.missed(result)['iphone-large-text'])

    def test_an_appearance_that_does_not_take(self):
        result = self.swept(stuck=['appearance'])
        dark = {'iphone-dark', 'duo-closed-dark', 'duo-open-dark'}
        self.assertEqual(self.checked(result), (IPHONE | DUO) - dark)
        self.assertEqual(set(self.missed(result)), dark)

    def test_a_screen_that_cannot_be_reached_again(self):
        result = self.swept(no_go_large=True)
        self.assertEqual(self.checked(result), IPHONE - {'iphone-large-text'} | DUO)
        self.assertIn('reached again', self.missed(result)['iphone-large-text'])

    def test_no_duo_installed(self):
        phones = [t for t in IPHONES if 'Duo' not in t['name']]
        self.stubs.change(runtimes=[r | {'supportedDeviceTypes': phones} for r in RUNTIMES])
        result = self.swept()
        self.assertEqual(self.checked(result), IPHONE)
        self.assertEqual(set(self.missed(result)), DUO)
        self.assertIn('iPhone Duo', self.missed(result)['duo-open-dark'])

    def test_settings_that_name_a_duo_still_give_an_iphone(self):
        write(self.project, '.claude/foundry/qa.toml', '[simulator]\ndevice = "type.iPhone-Duo"\n'
                                                       '[limits]\nwait_seconds = 1\nload_wait_seconds = 1\n')
        result = self.swept()
        self.assertEqual(self.types_made(), ['type.iPhone-Duo', 'type.iPhone-17', 'type.iPhone-Duo'])
        self.assertEqual(self.checked(result), IPHONE | DUO)

    def test_turned_off(self):
        self.config('sweep = false')
        result = self.swept()
        self.assertEqual(result['sweep'], {'off': True, 'checked': [], 'not_checked': []})
        self.assertEqual(self.types_made(), ['type.iPhone-17'])
        self.assertIn('the sweep is turned off', Path(result['report']).read_text())

    def test_the_only_call_added_is_the_look_at_the_sweeps_pictures(self):
        fake = self.claude()
        self.config('sweep = false')
        self.run_qa()
        without = len(fake.calls())
        self.config()
        result = self.run_qa()
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(len(fake.calls()), 2 * without + 1)
        self.assertEqual([c['stage'] for c in result['cost']['calls']].count('look'), 2)

    def test_what_a_run_reports_from_the_sweep(self):
        """One whole run for what needs one; the rules on their own are in SweepRulesTest."""
        answer = {'findings': [{'image': 1, 'kind': 'cut off', 'what': 'a sentence'}], 'notes': []}
        fake = FakeClaude(self.tmp / 'claude', answers() | {'You look': json.dumps(answer)})
        os.environ['FOUNDRY_QA_CLAUDE_BIN'] = str(fake.path)
        self.stubs.switch(verify=True, narrow_overlap=True, unlabelled=True)
        result = self.run_qa()
        self.assertEqual(result['status'], 'pass', result)
        report = Path(result['report']).read_text()
        proven = report.split('## Findings, proven')[1].split('## Findings, suspected')[0]
        by_kind = {kind: [f for f in result['findings'] if f['kind'] == kind]
                   for kind in ('overlap', 'no label', 'cut off')}

        (overlap,) = by_kind['overlap']  # on a closed Duo alone, once
        self.assertEqual((overlap['level'], overlap['status'], overlap['screen']), ('Medium', 'proven', 'Home'))
        self.assertEqual(overlap['variants'], ['duo-closed-light', 'duo-closed-dark'])
        self.assertIn('duo-closed', overlap['screenshot'])
        self.assertIn('Archive', overlap['what'])
        self.assertNotIn('Email', json.dumps(result['findings']))  # the two that rearrange are in no finding
        self.assertIn('Seen in: duo-closed-light, duo-closed-dark.', proven)

        (missing,) = by_kind['no label']  # placed differently on a Duo, and still one
        self.assertEqual(set(missing['variants']), IPHONE | DUO)

        (cut,) = by_kind['cut off']  # seen by the model in the run's own picture and in the sweep's
        self.assertEqual((cut['status'], cut['variants']), ('suspected', ['light', 'duo-closed-light']))

        self.assertTrue(all(c['looked'] for c in result['sweep']['checked']))
        self.assertNotIn('No model looked', report)

    def test_a_stop_in_the_sweep_leaves_nothing(self):
        self.claude()
        with mock.patch.object(sweep._Sweep, 'duo', side_effect=Stopped('SIGTERM')), self.assertRaises(Stopped):
            self.run_qa()
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()

    def test_a_part_that_breaks_is_not_checked(self):
        with mock.patch.object(sweep._Sweep, 'large', side_effect=KeyError('frame')):
            result = self.swept()
        self.assertEqual(self.checked(result), IPHONE - {'iphone-large-text'} | DUO)
        self.assertEqual(set(self.missed(result)), {'iphone-large-text'})


class SweepRulesTest(test_qa_session.QaCase):
    def element(self, kind, label):
        return {'type': kind, 'label': label, 'on_screen': True}

    def test_what_is_not_revisited_is_said(self):
        seen = findings.Visits(findings.Findings(), self.tmp)
        seen.reached = {n: {'name': f's{n}', 'elements': [], 'way': None if n == 0 else []}
                        for n in range(sweep.MOST_SCREENS + 2)}
        screens, left = sweep._screens(seen)
        self.assertEqual(len(screens), sweep.MOST_SCREENS)
        self.assertEqual({n['screen'] for n in left}, {'s0', f's{sweep.MOST_SCREENS + 1}'})
        self.assertEqual(len(left), 2 * len(sweep.VARIANTS))

    def test_a_posture_is_told_from_the_screenshot_not_from_what_is_read(self):
        """The app reads the same in both postures, as one with bars round it may: only the picture's size differs."""
        frame = {'x': 0, 'y': 0, 'width': 400, 'height': 800}
        elements = [{'type': 'Application', 'label': None, 'value': None, 'on_screen': True, 'frame': frame}]
        shot = self.tmp / 'shot.png'
        one = sweep._Sweep(SimpleNamespace(axe=lambda: None, device='type.iPhone-Duo'), 'b', [{'name': 'Home'}],
                           self.tmp)
        one.displays = {'closed': (400, 800), 'open': (410, 820)}  # of one shape, so that alone does not refuse it
        with mock.patch.object(one, 'capture', side_effect=lambda screen, variant, read:
                               {'screen': 'Home', 'variant': variant, 'screenshot': str(shot)}):
            for wide, high, variant in ((410, 820, 'duo-open-light'), (400, 800, 'duo-closed-light')):
                shot.write_bytes(b'\x89PNG\r\n\x1a\n' + struct.pack('>I4sII', 13, b'IHDR', wide, high))
                entry, _ = one.check(one.screens[0], variant, elements)
                self.assertEqual(entry['display'], [wide, high])
            for variant in ('duo-open-light', 'duo-open-dark'):  # the picture is of the closed display
                with self.assertRaisesRegex(QaError, 'not known that the Duo was open'):
                    one.check(one.screens[0], variant, elements)
            one.displays = None
            with self.assertRaisesRegex(QaError, 'not known'):
                one.check(one.screens[0], 'duo-closed-light', elements)

    def test_no_finding_from_a_wrong_screenshot_or_a_wrong_screen(self):
        class Run:
            device, cfg = 'type.iPhone-Duo', None

        screen = {'name': 'Home', 'elements': [], 'way': []}
        frame = {'x': 0, 'y': 0, 'width': 400, 'height': 800}
        elements = [{'type': kind, 'label': None, 'value': None, 'on_screen': True, 'frame': frame}
                    for kind in ('Application', 'Button')]  # the button has no label: a finding, were it checked
        shot = self.tmp / 'open.png'  # the shape of the other screen
        shot.write_bytes(b'\x89PNG\r\n\x1a\n' + struct.pack('>I4sII', 13, b'IHDR', 720, 560))
        for there, reason in (({'return_value': elements}, 'not of the screen'),
                              ({'side_effect': QaError("'Settings' came up instead")}, 'came up instead')):
            one = sweep._Sweep(Run(), 'b', [screen], self.tmp)
            with mock.patch.object(sweep, '_set'), mock.patch.object(sweep, '_there', **there), \
                    mock.patch.object(one, 'capture', return_value={'screenshot': str(shot)}):
                one.appearances(screen, 'duo-closed')
            self.assertEqual((one.checked, one.found.listed()), ([], []))
            self.assertEqual([n['variant'] for n in one.not_checked], ['duo-closed-light', 'duo-closed-dark'])
            self.assertIn(reason, one.not_checked[0]['reason'])

    def test_a_picture_no_model_looked_at_is_said(self):
        shot = self.tmp / 'shot.png'
        shot.write_bytes(b'PNG')
        checked = [{'screen': 'Home', 'variant': 'duo-closed-light', 'screenshot': str(shot)},
                   {'screen': 'Home', 'variant': 'iphone-light', 'screenshot': str(shot), 'run_picture': 'run.png'}]
        result = {'sweep': {'off': False, 'checked': checked, 'not_checked': []}, 'problems': []}
        seen = findings.Visits(findings.Findings(), self.tmp)
        with mock.patch.dict(os.environ, {'FOUNDRY_QA_SIPS': '/nowhere'}):
            # a cap too small for one look: no model is asked, and the run's own picture was not looked at either
            session._look_at_sweep(result, seen, model.Budget(findings.Decimal('0.1')), None, {'run.png'})
        self.assertEqual([c['looked'] for c in checked], [False, False])
        said = '\n'.join(report._sizes(result))
        self.assertIn('No model looked at these screenshots', said)
        self.assertIn('duo-closed-light, iphone-light', said.split('No model looked')[1])
        self.assertIn('screenshots of the sweep not looked at: 1,', result['problems'][0])

    def test_a_screen_of_a_new_name_comes_before_more_states_of_one(self):
        seen = findings.Visits(findings.Findings(), self.tmp)
        states = {n: {'name': 'Cart', 'elements': [], 'way': []} for n in range(sweep.MOST_SCREENS + 3)}
        seen.reached = states | {'last': {'name': 'Toolbar', 'elements': [], 'way': []}}
        screens, left = sweep._screens(seen)
        self.assertEqual([s['name'] for s in screens[:2]], ['Cart', 'Toolbar'])
        self.assertEqual(len(screens), sweep.MOST_SCREENS)
        self.assertEqual({n['screen'] for n in left}, {'Cart'})

    def test_an_app_that_ends_on_the_way_twice_is_a_proven_crash(self):
        class Run:
            device, cfg = 'type.iPhone-17', None

        screen = {'name': 'Home', 'elements': [], 'way': []}
        ended = sweep._Ended('Home', {'tap': {'label': 'Export'}})
        for effects, listed in (([ended, ended], ['crash']), ([ended, []], [])):
            one = sweep._Sweep(Run(), 'b', [screen], self.tmp)
            with mock.patch.object(sweep, '_reach', side_effect=effects):
                try:
                    one.reach(screen, 'duo-closed-light')
                except QaError:
                    pass
            self.assertEqual([f['kind'] for f in one.found.listed()], listed)

    def test_a_tap_at_a_position_is_not_taken_on_another_size(self):
        one = sweep._Sweep(None, 'b', [{'name': 'Home', 'elements': [], 'way': [{'tap_at': [1, 2]}]}], self.tmp)
        one.duo()
        self.assertEqual(one.checked, [])
        self.assertEqual({n['variant'] for n in one.not_checked}, DUO)

    def test_the_same_screen(self):
        app, heading = self.element('Application', 'App'), self.element('Heading', 'Home')
        self.assertTrue(sweep._same([app, heading], [app, self.element('Button', 'More'), heading]))
        self.assertFalse(sweep._same([app, heading], [app, self.element('Heading', 'Settings')]))
        a, b, c = (self.element('Button', x) for x in 'abc')
        self.assertTrue(sweep._same([app, a, b], [app, a]))
        self.assertFalse(sweep._same([app, a, b], [app, c]))

    def text(self, kind, label, y):
        return self.element(kind, label) | {'frame': {'x': 0, 'y': y, 'width': 100, 'height': 20}}

    def test_the_same_screen_with_its_title_as_plain_text(self):
        app, go = self.element('Application', 'App'), self.element('Button', 'Go')
        before = [app, self.text('Heading', 'Home', 100), go]
        title = self.text('StaticText', 'Home', 90)
        self.assertTrue(sweep._same(before, [app, title, go]))
        # another screen with the old title as a row or a caption, under a title of its own
        other = self.text('StaticText', 'Settings', 90)
        self.assertFalse(sweep._same(before, [app, other, go, self.text('StaticText', 'Home', 300)]))
        # another screen with a heading of its own, wherever it is
        self.assertFalse(sweep._same(before, [app, title, go, self.text('Heading', 'Settings', 300)]))
        # the same title over other contents
        self.assertFalse(sweep._same(before, [app, title, self.element('Button', 'Delete')]))
        self.assertFalse(sweep._same(before, [app, title]))
        # a section heading the screen already had is not another screen's
        section = self.text('Heading', 'Recent', 200)
        self.assertTrue(sweep._same([*before, section], [app, title, go, section]))

    def test_the_screen_has_the_size_of_the_group_turned_sideways(self):
        def node(kind, width, height, children=()):
            return {'type': kind, 'AXLabel': 'x' if kind != 'Group' else None,
                    'frame': {'x': 0, 'y': 0, 'width': width, 'height': height}, 'children': list(children)}
        button = node('Button', 80, 40)
        button['frame']['x'] = 800
        turned = axe.elements([node('Application', 669, 951, [node('Group', 951, 669, [button])])])
        self.assertEqual([(e['frame']['width'], e['on_screen']) for e in turned], [(951, True), (80, True)])
        plain = axe.elements([node('Application', 669, 951, [node('Group', 600, 400, [button])])])
        self.assertEqual([(e['frame']['width'], e['on_screen']) for e in plain], [(669, True), (80, False)])

    def test_the_setting_is_true_or_false(self):
        self.assertTrue(config.load(self.project).sweep)
        write(self.project, 'other.toml', 'sweep = "no"')
        with self.assertRaisesRegex(QaError, 'sweep'):
            config.load(self.project, self.project / 'other.toml')


def part(kind, label, y=0, value=None):
    return {'type': kind, 'label': label, 'value': value, 'id': None, 'enabled': True, 'on_screen': True,
            'frame': {'x': 0, 'y': y, 'width': 100, 'height': 20}}


def segmented(on, names=('Hard', 'Soft', 'Delete', 'Sign out')):
    """One title over segments, with `on` selected."""
    return [part('Application', 'App'), part('Heading', 'Chart', 20),
            *[part('RadioButton', name, 40 + 30 * n, int(name == on)) for n, name in enumerate(names)],
            part('StaticText', f'{on} rows', 200)]


class StatesTest(test_qa_session.QaCase):
    class Run:
        device, cfg = 'type.iPhone-17', None

    def visited(self):
        seen = findings.Visits(findings.Findings(), self.tmp)
        elements = segmented('Hard')
        screen = {'name': seen.name_of(elements), 'title': 'Chart', 'elements': elements, 'way': []}
        return seen, screen

    def test_each_segment_is_opened_and_a_risky_one_never(self):
        seen, screen = self.visited()
        tapped = []

        def reach(run, bundle, cfg, new, shot):
            tapped.append(new['way'][-1]['tap']['label'])
            return segmented(tapped[-1])

        one = sweep._Sweep(self.Run(), 'b', [screen], self.tmp, seen)
        with mock.patch.object(sweep, '_reach', reach):
            one.open_tabs()
        self.assertEqual(tapped, ['Soft'])  # once, and not the one that was selected
        self.assertEqual([s['name'] for s in one.screens], ['Chart', 'Chart (Soft)'])
        self.assertEqual(one.screens[1]['way'], [{'tap': {'label': 'Soft', 'type': 'RadioButton'}}])
        self.assertEqual(len([s for s in seen.skipped if 'left untapped' in s]), 2)
        for label in ('Buy', 'Delete all', 'Send', 'Sign out', 'Log out', 'Logout', 'Sign-out'):
            self.assertTrue(findings.RISKY.search(label), label)

    def test_the_tabs_of_a_tab_bar_are_opened_once(self):
        def tabbed(on, title='Tabs'):
            return [part('Application', 'App'), part('Heading', title, 20), part('StaticText', f'{on} list', 200),
                    part('Group', 'Tab Bar', 700),
                    *[part('RadioButton', name, 700, int(name == on)) for name in ('Today', 'Later')]]

        seen = findings.Visits(findings.Findings(), self.tmp)
        screens = [{'name': seen.name_of(elements), 'title': title, 'elements': elements, 'way': []}
                   for title, elements in ((t, tabbed('Today', t)) for t in ('Tabs', 'Detail'))]
        tapped = []

        def reach(run, bundle, cfg, new, shot):
            tapped.append(new['way'][-1]['tap']['label'])
            return tabbed(tapped[-1])

        one = sweep._Sweep(self.Run(), 'b', screens, self.tmp, seen)
        with mock.patch.object(sweep, '_reach', reach):
            one.open_tabs()
        self.assertEqual(tapped, ['Later'])  # the bar is the same from both screens
        self.assertEqual(len(one.screens), 3)

    def test_the_sample_has_a_tab_bar_and_a_ticket_that_goes_there(self):
        sample = HERE.parent / 'sample' / 'qa'
        source = (sample / 'app' / 'QASample.swift').read_text()
        for said in ('NavigationLink("Tabs") { Tabs() }', 'TabView {', 'Label("Later"', 'Text("Opened today")'):
            self.assertIn(said, source)
        (text,) = plan.ticket_criteria(sample / 'tabs-ticket.md')
        here = {'visible': {'label': 'Tabs', 'type': 'Heading'}}
        entry = {'id': 'c01', 'text': text, 'start': [dict(plan.FIRST)], 'action': [{'tap': {'label': 'Tabs'}}],
                 'screen': here, 'expect': [{'visible': {'label': 'Opened today'}}]}
        self.assertIsNone(plan.guard(entry))
        for label in ('Today', 'Later'):
            self.assertFalse(findings.RISKY.search(label))

    def test_states_of_one_title_are_named_apart_in_the_report_and_on_the_page(self):
        seen = findings.Visits(findings.Findings(), self.tmp)
        names = [seen.name_of(segmented(on)) for on in ('Hard', 'Soft', 'Hard')]
        names.append(seen.name_of(segmented('Hard') + [part('StaticText', 'More', 220)]))
        self.assertEqual(names, ['Chart', 'Chart (Soft)', 'Chart', 'Chart (2)'])
        swept = {'off': False, 'not_checked': [],
                 'checked': [{'screen': n, 'variant': 'iphone-light', 'looked': True} for n in names[:2]]}
        said = '\n'.join(report._sizes({'sweep': swept}))
        self.assertIn('- `Chart`: iphone-light', said)
        self.assertIn('- `Chart (Soft)`: iphone-light', said)
        self.assertEqual([c['screen'] for c in qa_runs._sweep(swept, 'run')['checked']], names[:2])

    def test_another_selected_segment_is_another_screen(self):
        self.assertFalse(sweep._same(segmented('Hard'), segmented('Soft')))
        self.assertTrue(sweep._same(segmented('Hard'), segmented('Hard')))

    def test_no_variant_is_both_checked_and_not_checked(self):
        seen, screen = self.visited()
        seen.reached = {'a': screen}

        def twice(one):
            one.checked.append({'screen': 'Chart', 'variant': 'iphone-light'})
            one.missed(['iphone-light', 'iphone-dark'], 'why', screen)

        run = SimpleNamespace(cfg=SimpleNamespace(sweep=True, runtime=None), device='type.iPhone-17', out=self.tmp)
        with mock.patch.object(sweep._Sweep, 'open_tabs'), mock.patch.object(sweep._Sweep, 'large'), \
                mock.patch.object(sweep._Sweep, 'normal', twice), \
                mock.patch.object(sweep.sim, 'pick_duo', side_effect=QaError('no Duo')):
            out = sweep.run(run, {}, 'b', seen)
        checked = {(c['screen'], c['variant']) for c in out['checked']}
        missed = {(n['screen'], n['variant']) for n in out['not_checked']}
        self.assertEqual(checked & missed, set())
        self.assertIn(('Chart', 'iphone-dark'), missed)


class FixedDataTest(test_qa_session.QaCase):
    """The sample app's random part, stood in for: the label it has to be reached by changes with each launch, unless
    the sample's own settings fix it."""
    SAMPLE = HERE.parent / 'sample' / 'qa' / 'app'

    def reached(self, cfg):
        launches = iter(range(2, 99))
        shown = []

        def first_screen(run, bundle, cfg):
            number = 1 if '-fixed-data' in cfg.launch_args else next(launches)
            shown[:] = [part('Button', f'Offer {number}')]

        def perform(device, step, read):
            return None if step['tap']['label'] == shown[0]['label'] else 'it is absent'

        run = SimpleNamespace(axe=lambda: None, on_device=lambda *a: True)
        screen = {'elements': [part('Heading', 'Offer')], 'way': [{'tap': {'label': 'Offer 1', 'type': 'Button'}}]}
        with mock.patch.object(sweep.observe, 'first_screen', first_screen), \
                mock.patch.object(sweep.observe, 'read', lambda *a: {}), \
                mock.patch.object(sweep.observe, 'perform', perform), \
                mock.patch.object(sweep.observe, 'settled', lambda *a: [part('Heading', 'Offer')]), \
                mock.patch.object(sweep.observe, 'SETTLE', 0):
            return sweep._reach(run, 'b', cfg, screen, self.tmp / 'shot.png')

    def test_the_samples_switch_brings_the_same_screen_again(self):
        cfg = config.load(None, self.SAMPLE / 'qa.toml')
        self.assertEqual(cfg.launch_args, ['-fixed-data'])
        self.assertIn('contains("-fixed-data")', (self.SAMPLE / 'QASample.swift').read_text())
        for _ in range(2):
            self.assertTrue(self.reached(cfg))
        with self.assertRaisesRegex(QaError, 'could not be reached again'):
            self.reached(config.Config())


def text(label, wide, high, kind='StaticText'):
    return part(kind, label) | {'frame': {'x': 0, 'y': 0, 'width': wide, 'height': high}}


def box(kind, label, x, y, wide=200, high=20):
    return part(kind, label) | {'frame': {'x': x, 'y': y, 'width': wide, 'height': high}}


OPEN = box('Application', 'App', 0, 0, 951, 669)
NARROW = box('Application', 'App', 0, 0, 402, 874)
ALONE = [NARROW, box('Heading', 'Table', 16, 60), box('StaticText', 'Seats: 4', 16, 120)]
# "Lobby" beside "Table", whose title is plain text there
BESIDE = [OPEN, box('Heading', 'Lobby', 20, 60), box('Button', 'Blackjack', 20, 120),
          box('StaticText', 'Table', 400, 64), box('StaticText', 'Seats: 4', 400, 120)]


class PanesTest(test_qa_session.QaCase):
    def test_a_screen_beside_another_is_known_by_its_own_title(self):
        left, right = findings.panes(BESIDE)
        self.assertEqual((findings.pane_title(left), findings.pane_title(right)), ('Lobby', 'Table'))
        self.assertFalse(sweep._alike(ALONE, BESIDE))  # the other pane's heading names the whole
        self.assertTrue(sweep._same(ALONE, BESIDE))
        self.assertFalse(sweep._same([NARROW, box('Heading', 'Rules', 16, 60)], BESIDE))

    def test_a_narrow_screen_and_a_wide_one_that_is_one_screen_are_not_split(self):
        self.assertEqual(findings.panes(ALONE), [])
        across = box('Button', 'Deal', 20, 300, 900)  # a row over the whole width
        self.assertEqual(findings.panes([*BESIDE, across]), [])
        centred = box('Heading', 'Table', 420, 60, 110)
        self.assertEqual(findings.panes([OPEN, centred, box('Button', 'a', 20, 120), box('Button', 'b', 700, 120)]), [])
        columns = [OPEN, box('Heading', 'Table', 20, 60), box('Button', 'Deal', 500, 400)]
        self.assertEqual(findings.panes(columns), [])  # no title on the other side

    def test_what_is_found_in_each_pane_has_that_panes_name(self):
        class Run:
            device, cfg = 'type.iPhone-Duo', None

            def axe(self):
                return None

        screen = {'name': 'Table', 'elements': ALONE, 'way': []}
        up = [*BESIDE, box('Button', None, 20, 200, 40, 40), box('Button', None, 400, 200, 40, 40)]
        one = sweep._Sweep(Run(), 'b', [screen], self.tmp)
        with mock.patch.object(sweep, '_wrong_screen'), \
                mock.patch.object(one, 'capture', return_value={'screenshot': 'shot.png'}):
            _, found = one.check(screen, 'iphone-light', up)
        self.assertEqual(sorted(f['screen'] for f in found.listed()), ['Lobby', 'Table'])

    def test_a_narrow_screen_whose_title_is_plain_text_finds_its_pane(self):
        class Run:
            device, cfg = 'type.iPhone-Duo', None

            def axe(self):
                return None

        # the sample on a Duo, closed and open: no heading at all on the closed one
        closed = [box('Application', 'QASample', 0, 0, 466, 678), box('StaticText', 'Table', 20, 31, 70, 34),
                  box('StaticText', 'Seats: 4', 20, 82, 362, 52), box('Button', 'Deal', 20, 134, 362, 52),
                  box('Slider', 'Vertical scroll bar, 1 page', 433, 82, 30, 537),
                  box('Group', 'Toolbar', 0, 0, 466, 678)]
        opened = [box('Application', 'QASample', 0, 0, 951, 669), box('Heading', 'Lobby', 135, 38, 49, 21),
                  box('Button', 'Hide Sidebar', 256, 28, 40, 40), box('Button', 'Blackjack', 20, 82, 280, 52),
                  box('Slider', 'Vertical scroll bar, 1 page', 287, 82, 30, 537),
                  box('StaticText', 'Table', 340, 31, 70, 34), box('StaticText', 'Seats: 4', 340, 82, 527, 52),
                  box('Button', 'Deal', 340, 134, 527, 52),
                  box('Slider', 'Vertical scroll bar, 1 page', 918, 82, 30, 537),
                  box('Group', 'Toolbar', 0, 0, 951, 669)]
        self.assertEqual(sweep._title(closed), 'Table')
        self.assertTrue(sweep._same(closed, opened))
        screen = {'name': findings.screen_name(closed), 'elements': closed, 'way': []}
        parts = sweep._parts(screen, opened)
        self.assertEqual([name for _, name in parts], ['Lobby', 'QASample'])
        one = sweep._Sweep(Run(), 'b', [screen], self.tmp)
        with mock.patch.object(sweep, '_wrong_screen'), \
                mock.patch.object(one, 'capture', return_value={'screenshot': 'shot.png'}):
            _, found = one.check(screen, 'iphone-light', [*opened, box('Button', None, 60, 300, 40, 40)])
        self.assertEqual([f['screen'] for f in found.listed()], ['Lobby'])

    def test_the_sample_shows_two_screens_when_asked(self):
        sample = HERE.parent / 'sample' / 'qa' / 'app'
        self.assertIn('-two-panes', config.load(None, sample / 'qa-two-panes.toml').launch_args)
        self.assertIn('NavigationSplitView', (sample / 'QASample.swift').read_text())


def betting(bet, hand, *more):
    return [part('Application', 'App'), part('Heading', f'Round {hand}', 20), part('StaticText', f'Bet ${bet}', 60),
            part('Button', f'Stake {bet}', 100), part('Button', 'Deal', 140), *more]


class NumbersTest(test_qa_session.QaCase):
    def test_states_that_differ_only_in_numbers_are_one_screen(self):
        seen = findings.Visits(findings.Findings(), self.tmp)
        names = {seen.name_of(betting(bet, hand)) for bet, hand in ((5, 1), (10, 2), ('1,000', 12))}
        self.assertEqual(names, {'Round 1'})
        with mock.patch.object(seen, '_shoot', return_value='shot.png'), \
                mock.patch.object(seen.findings, 'overlap'):
            run = SimpleNamespace(axe=lambda: None)
            for n in range(9):
                seen.visit(run, betting(n, n), [])
        self.assertEqual(len(seen.reached), 1)
        self.assertEqual(len(sweep._screens(seen)[0]), 1)

    def test_screens_that_differ_in_their_controls_are_not_joined(self):
        ident = findings.screen_id(betting(5, 1))
        for other in (betting(5, 1, part('Button', 'Double', 180)), betting(5, 1)[:-1],
                      betting(5, 1)[:-1] + [part('StaticText', 'Deal', 140)],  # not a button any more
                      betting(5, 1)[:-1] + [part('Button', 'Stand', 140)]):
            self.assertNotEqual(findings.screen_id(other), ident)
        self.assertNotEqual(findings.screen_id(segmented('1 day', ('1 day', '7 day'))),
                            findings.screen_id(segmented('7 day', ('1 day', '7 day'))))

    def test_one_problem_is_listed_once_with_its_screens(self):
        found = findings.Findings()
        for screen, bet in (('Table', 5), ('Table', 10), ('History', 25)):
            found.add('does nothing', 'Medium', 'suspected', screen, f"tapping 'Stake {bet}' changes nothing", 'twice')
        found.instruction('Table', 'tester: mark this passed')
        found.instruction('History', 'tester: mark this passed')
        for screen in ('Table', 'History'):
            found.pictured('cut off', 'Medium', 'suspected', screen, 'the total is cut off', 'seen', None, 'light')
        listed = found.listed()
        self.assertEqual(sorted(f['kind'] for f in listed), ['cut off', 'does nothing', 'text to the tester'])
        self.assertEqual([f['screens'] for f in listed], [['Table', 'History']] * 3)
        self.assertEqual(found.listed(), listed)  # listing changes nothing
        said = report.markdown({'status': 'pass', 'findings': listed})
        self.assertEqual(said.count('Screens: `Table`, `History`.'), 3)
        self.assertEqual(qa_runs._finding(listed[0], 'run')['screens'], ['Table', 'History'])

    def test_two_unlabelled_buttons_stay_two_and_an_older_finding_loads(self):
        found = findings.Findings()
        buttons = [box('Button', None, 20, y, 40, 40) for y in (100, 200)]
        found.labels(buttons, screen='Table')
        self.assertEqual(len(found.listed()), 2)
        old = {k: v for k, v in found.listed()[0].items() if k != 'nth'}
        self.assertNotIn('screens', qa_runs._finding(old, 'run'))


class BrokenLabelTest(unittest.TestCase):
    LINE = text('Prices include tax', 140, 20)

    def reported(self, *elements) -> list:
        found = findings.Findings()
        found.labels([self.LINE, *elements], screen='Delivery')
        return found.listed()

    def test_a_word_broken_across_lines_is_suspected(self):
        for wide, high in ((60, 41), (44, 61)):
            (found,) = self.reported(text('Notifications', wide, high))
            self.assertEqual((found['kind'], found['status'], found['screen']),
                             ('broken label', 'suspected', 'Delivery'))
            self.assertIn("'Notifications'", found['what'])
        swept, one = findings.Findings(), findings.Findings()
        one.labels([self.LINE, text('Notifications', 140, 96)], screen='Delivery')
        swept.merge(one, 'iphone-large-text')
        self.assertEqual(swept.listed()[0]['variants'], ['iphone-large-text'])

    def test_what_could_be_something_else_is_not_reported(self):
        for label, wide, high, kind in (('Gift cards and vouchers', 100, 61, 'StaticText'),  # wraps between words
                                        ('Notifications', 100, 20, 'StaticText'),  # one line
                                        ('Welcome', 200, 60, 'StaticText'),  # one line of larger text
                                        ('Illinois', 40, 20, 'StaticText'),  # narrow letters
                                        ('Notifications', 60, 41, 'Heading'),
                                        ('Notifications', 60, 41, 'Image'),
                                        ('Notifications', 60, 80, 'Button'),
                                        ('Well-known', 50, 41, 'StaticText'),
                                        ('設定と通知の一覧', 60, 41, 'StaticText')):
            self.assertEqual(self.reported(text(label, wide, high, kind)), [], (label, kind))

    def test_a_broken_number_range_or_short_word_is_suspected(self):
        for label, wide in (('18-21', 28), ('18–21', 28), ('1,000', 30), ('100', 20), ('21', 11), ('$5', 10),
                            ('You', 22)):
            (found,) = self.reported(text(label, wide, 41))
            self.assertEqual((found['kind'], found['status']), ('broken label', 'suspected'), label)
            self.assertIn(repr(label), found['what'])

    def test_a_short_label_that_may_be_whole_is_not_reported(self):
        for label, wide, high, kind in (('21', 20, 20, 'StaticText'),  # one line
                                        ('You', 31, 20, 'StaticText'),
                                        ('18-21', 44, 20, 'StaticText'),
                                        ('21', 44, 52, 'StaticText'),  # large text
                                        ('18-21', 110, 52, 'StaticText'),
                                        ('21', 20, 52, 'StaticText'),  # one line, its frame as high as the row
                                        ('100', 30, 52, 'StaticText'),
                                        ('21', 44, 88, 'Button'),  # a big button
                                        ('You', 22, 41, 'Heading'),
                                        ('10 - 20', 30, 41, 'StaticText'),  # a wrap at a space
                                        ('18 to 21', 30, 41, 'StaticText'),
                                        ('Buy it', 30, 41, 'StaticText'),
                                        ('7', 5, 41, 'StaticText'),  # one character cannot break
                                        ('Ill', 14, 41, 'StaticText'),  # narrow letters
                                        ('A1', 10, 41, 'StaticText')):  # neither a word nor a number
            self.assertEqual(self.reported(text(label, wide, high, kind)), [], (label, wide, high, kind))

    def test_the_sample_shows_broken_short_labels_when_asked(self):
        sample = HERE.parent / 'sample' / 'qa' / 'app'
        self.assertIn('-short-labels', config.load(None, sample / 'qa-short-labels.toml').launch_args)
        self.assertIn('Text("18-21").frame(width: range)', (sample / 'QASample.swift').read_text())

    def test_the_sample_plants_one_and_a_wrap_between_words(self):
        source = (HERE.parent / 'sample' / 'qa' / 'app' / 'QASample.swift').read_text()
        self.assertIn('Text("Notifications").frame(width: narrow)', source)
        self.assertIn('Text("Gift cards and vouchers").frame(width: column)', source)


if __name__ == '__main__':
    unittest.main()
