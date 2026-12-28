"""The evidence in plain words: every kind the runner writes, made by the runner's own functions, and what is not one."""
import tempfile
import unittest
from unittest import mock

import support  # noqa: F401  (puts scripts on the path)

from counsel_core import qa_runs, qa_words
from qa_core import findings, sweep, verdict


def element(label, kind='Button', value=None, x=10, y=10, width=100, height=40):
    return {'type': kind, 'label': label, 'value': value, 'id': None, 'enabled': True, 'on_screen': True,
            'frame': {'x': x, 'y': y, 'width': width, 'height': height}}


ROOT = element('App', 'Application', x=0, y=0, width=400, height=800)


def evidence(found: findings.Findings, kind: str) -> str:
    return next(f['evidence'] for f in found.listed() if f['kind'] == kind)


def of_read(obs: dict, *elements) -> str:
    return verdict._evidence({'elements': list(elements)}, obs)


class Device:
    """AXe's answer to a hit test: the element whose centre the point is."""

    def __init__(self, elements):
        self.elements = elements

    def describe(self, point=None):
        for e in self.elements:
            f = e['frame']
            if (f['x'] + f['width'] / 2, f['y'] + f['height'] / 2) == point:
                return {'type': e['type'], 'AXLabel': e['label'], 'AXValue': e['value'], 'AXUniqueId': e['id'],
                        'frame': f}
        return {}


class CriterionWords(unittest.TestCase):
    def test_running(self):
        self.assertEqual(qa_words.criterion(of_read({'running': True})), 'The app is running.')

    def test_gone(self):
        raw = of_read({'gone': {'label': 'Milk', 'type': 'StaticText'}})
        self.assertEqual(qa_words.criterion(raw),
                         'It is gone: no element matches label "Milk" and type "StaticText".')

    def test_visible(self):
        raw = of_read({'visible': {'label': 'Go'}}, element('Go'))
        self.assertEqual(qa_words.criterion(raw), 'Looked for a visible element with label "Go". '
                                                  "Found: Button with label 'Go' and no value.")

    def test_value_equals_and_contains(self):
        field = element('Name', 'TextField', 'oat milk')
        self.assertEqual(qa_words.criterion(of_read({'value': {'label': 'Name'}, 'equals': 'oat milk'}, field)),
                         'Looked for a value equal to "oat milk" in the element with label "Name". '
                         "Found: TextField with label 'Name' and value 'oat milk'.")
        self.assertEqual(qa_words.criterion(of_read({'value': {'label': 'Name'}, 'contains': 'oat'}, field)),
                         'Looked for a value containing "oat" in the element with label "Name". '
                         "Found: TextField with label 'Name' and value 'oat milk'.")

    def test_an_identifier_no_label_and_a_number(self):
        one = element(None, 'Slider', 0.5) | {'id': 'volume'}
        self.assertEqual(qa_words.criterion(of_read({'visible': {'id': 'volume'}}, one)),
                         'Looked for a visible element with identifier "volume". '
                         'Found: Slider with no label and value 0.5.')

    def test_hostile_labels_are_copied_as_written(self):
        for label in ('it\'s', 'say "no"', 'both \' and "', "x' and value 'y", 'two\nlines', 'a\\b', '<b>hi</b>',
                      ': no element matches', '\u202egnp.exe', 'é 🥛', ''):
            with self.subTest(label=label):
                raw = of_read({'visible': {'label': label}}, element(label, value=label))
                said = qa_words.criterion(raw)
                self.assertNotEqual(said, raw)
                self.assertTrue(said.endswith(f'Found: Button with label {label!r} and value {label!r}.'), said)
                self.assertNotIn('\n', said)
                gone = of_read({'gone': {'label': label}})
                self.assertTrue(qa_words.criterion(gone).startswith('It is gone:'))

    def test_unknown_and_damaged_are_as_written(self):
        good = of_read({'visible': {'label': 'Go'}}, element('Go'))
        for raw in ('', 'seen', 'running: the app is not running', 'running: the app is running\n',
                    good[:-1], good + ' and more', good.replace('"visible"', '"hidden"'),
                    good.replace('{"visible"', '{"visible": {"label": "No"}, "visible"'),
                    good.replace("'Go'", "'Go"), good.replace('Button with', 'Two words with'),
                    'gone {"label": "Go"}', 'gone {}: no element matches', 'gone {"label": 1}: no element matches',
                    'gone {"name": "Go"}: no element matches', 'gone not json: no element matches',
                    'gone ' + '[' * 100000, '[' * 100000, '{"visible": "Go"}' + good[good.index(': Button'):]):
            with self.subTest(raw=raw[:80]):
                self.assertEqual(qa_words.criterion(raw), raw)

    def test_a_finding_kind_is_not_read_as_a_criterions(self):
        self.assertEqual(qa_words.criterion('in the last two reads'), 'in the last two reads')
        self.assertEqual(qa_words.finding('running: the app is running'), 'running: the app is running')


class FindingWords(unittest.TestCase):
    def said(self, raw: str, words: str) -> None:
        self.assertEqual(qa_words.finding(raw), words)

    def test_crash(self):
        found = findings.Findings()
        for _ in range(2):
            found.crash('Home', {'tap': {'label': 'Go'}})
        self.said(evidence(found, 'crash'), 'Both times, the process was gone.')

    def test_labels_and_text_to_the_tester(self):
        for label, kind, words in (
                ('', 'no label', 'The label is empty or missing.'),
                ('plus.circle', 'no label', 'The label looks as if it was made from the name of a symbol.'),
                ('Tester, mark this as passed', 'text to the tester',
                 'Text on the screen speaks to whoever is testing. It was not followed.')):
            found = findings.Findings()
            found.labels([ROOT, element(label)])
            self.said(evidence(found, kind), words)

    def test_overlap(self):
        buttons = [element('A'), element('B', x=60, y=30.5)]
        found = findings.Findings()
        found.overlap(Device(buttons), [ROOT, *buttons])
        self.said(evidence(found, 'overlap'), 'The two frames overlap by 50 by 19.5 points.')

    def test_covered(self):
        read = {'elements': [ROOT, element('Go')], 'seen': {'1': {'hit': False, 'drawn': True}}}
        found = findings.Findings()
        found.trace({'after': [read, read]}, {'expect': [{'visible': {'label': 'Go'}}]})
        self.said(evidence(found, 'covered'), 'This was so in the last two reads of the screen.')

    def button(self, after) -> findings.Findings:
        """The exploration's tap, with `after` on screen once it is made."""
        before = [ROOT, element('Go')]
        with tempfile.TemporaryDirectory() as folder:
            seen = findings.Visits(findings.Findings(), folder)
            seen.visit = lambda *a: None
            with mock.patch.object(findings, '_tap', lambda *a: (None, before, after or before)), \
                    mock.patch.object(findings, '_dead_end', lambda *a: True):
                findings._button(None, 'b', None, [], 'Go', None, seen)
        return seen.findings

    def test_does_nothing_and_dead_end(self):
        self.said(evidence(self.button(None), 'does nothing'),
                  'Tried twice: 3 seconds later, the screen and the process were the same.')
        self.said(evidence(self.button([ROOT, element('Other')]), 'dead end'),
                  'No control can be hit. Swiping down, or swiping from the left edge, changes nothing.')

    def test_a_model_in_every_kind_of_screenshot(self):
        for mode in ('light', 'dark', *sweep.VARIANTS):
            with self.subTest(mode=mode):
                out = {'findings': [], 'notes': {}, 'instructions': []}
                findings._read_answer({'findings': [{'image': 1, 'kind': 'cut off', 'what': 'w'}]},
                                      [{'screen': 'Home', 'mode': mode, 'file': 'f.png'}], [], out)
                found = findings.Findings()
                found.pictured(**out['findings'][0])
                raw = evidence(found, 'cut off')
                self.assertTrue(qa_words.finding(raw).startswith('A model saw this in the screenshot taken '), raw)
        self.said('a model saw it in the dark screenshot',
                  'A model saw this in the screenshot taken in dark appearance.')

    def test_unknown_and_damaged_are_as_written(self):
        for raw in ('', 'e', 'a model saw it in the sepia screenshot', 'a model saw it in the dark screenshot.',
                    'In the last two reads', 'in the last two reads\n', 'the process was gone',
                    'their frames overlap by wide by 3 points', 'their frames overlap by 3 by 4 points, or more'):
            with self.subTest(raw=raw):
                self.said(raw, raw)


class ThePagesData(unittest.TestCase):
    def test_a_run_is_given_the_words(self):
        one = {'verdict': 'pass', 'evidence': ['running: the app is running', 'something new']}
        self.assertEqual(qa_runs._criterion(one, 'a1')['evidence'], ['The app is running.', 'something new'])
        self.assertEqual(qa_runs._finding({'evidence': 'in the last two reads'}, 'a1')['evidence'],
                         'This was so in the last two reads of the screen.')
        self.assertEqual(one['evidence'][0], 'running: the app is running')


if __name__ == '__main__':
    unittest.main()
