"""A callout-format ticket splits into the reference atlas's chips and panels."""
import pathlib, re, sys, unittest

K = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(K / 'scripts/atlas_core'))
import render

BODY = '''> [!NOTE]
> ## Description
> The kettle service boils water on request. It reports the temperature every second. It also logs each boil. Operators read the log. They rely on it.
>
> More about the service.
>
> ### User story
> As a cook I want tea.
>
> ### Extra thing
> Side words.

> [!TIP]
> ## Acceptance criteria
> - **Given** a full kettle **then** it boils in a minute
> - **Given** an empty kettle **then** it refuses
> - Quiet while boiling

> [!WARNING]
> ## Constraints
> - Never above 100 degrees
> - Keep it cheap

> [!IMPORTANT]
> ## Technical approach
> - Use a relay
> - Read a probe

## Open questions
- Which relay?

## Decision log
- We chose a probe

## Testing
Boil a litre.
'''

COMMENTS = '''## Comments

### 2026-01-02 · ada
First words.

### 2026-01-03 · bo
Second words.
'''

def ticket(body):
    return {'key': '#7', 'anchor': 'issue-7', 'title': 'Kettle: boil it', 'url': 'https://example.test/7',
            'open': True, 'kind': '', 'priority': '', 'group': '', 'body': body}

def names(panels):
    return [re.search(r'class="pnn">(.*?)</span>', p).group(1) for p in panels]

class TicketSections(unittest.TestCase):
    def test_chips_in_order(self):
        view = render.main(ticket(BODY))
        labels = re.findall(r'class="chipl c-\w+"><span class="cd"></span>([^<]+)</label>', view)
        self.assertEqual(labels, ['Description', 'Acceptance Criteria', 'Open Questions', 'Notes', 'Model Context', 'Testing'])

    def test_panel_names(self):
        s = render.sections(ticket(BODY))
        self.assertEqual(names(s['desc']), ['Description', 'User story', 'Extra thing'])
        self.assertEqual(names(s['ac']), ['What done looks like', 'All criteria', 'Constraints'])
        self.assertEqual(names(s['oq']), ['Open questions'])
        self.assertEqual(names(s['notes']), ['Decisions'])
        self.assertEqual(names(s['ctx']), ['Approach'])
        self.assertEqual(names(s['test']), ['Testing'])

    def test_contents_and_counts(self):
        s = render.sections(ticket(BODY))
        self.assertIn('<p class="lead">The kettle service boils water on request. It reports the temperature every second.', s['desc'][0])
        self.assertIn('More about the service.', s['desc'][0])
        self.assertNotIn('pnc', s['desc'][0])
        self.assertIn('<td>a full kettle</td><td>it boils in a minute</td>', s['ac'][0])
        self.assertIn('<span class="pnc">2</span>', s['ac'][0])
        self.assertIn('<span class="pnc">3</span>', s['ac'][1])
        self.assertIn('<span class="cn">03</span>', s['ac'][1])
        self.assertIn('<span class="pnc">2</span>', s['ac'][2])
        self.assertIn('<span class="pnc">1</span>', s['oq'][0])
        self.assertNotIn('pnc', s['test'][0])
        self.assertNotIn('pnc', s['ctx'][0])

    def test_no_callout_is_unchanged(self):
        s = render.sections(ticket('Intro.\n\n## Acceptance criteria\n- Given a, then b\n\n## Description\nx\n'))
        self.assertEqual(names(s['desc']), ['Overview', 'Description'])
        self.assertEqual(names(s['ac']), ['What done looks like'])

    def test_comments_section(self):
        s = render.sections(ticket(BODY + '\n' + COMMENTS))
        self.assertEqual(names(s['notes']), ['Decisions', 'Comments'])
        self.assertIn('<span class="pnc">2</span>', s['notes'][1])
        self.assertIn('<p class="cmh">2026-01-03 · bo</p>', s['notes'][1])
        self.assertIn('Second words.', s['notes'][1])

if __name__ == '__main__':
    unittest.main()
