"""The idea-to-results flow, run by Orchestra's real engine on a temporary project, with the real check commands.

No model and no network: the drive function runs a build with a fake agent that writes what each step would write, and
the pack and price functions are fakes.
"""
import json, os, pathlib, subprocess, sys, tempfile, unittest, unittest.mock
from decimal import Decimal

from test_draft_check import GIT_ENV, SPEC, run

K = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(K.parent / 'orchestra' / 'scripts'))
from orchestra_core import flows, personas, runner  # noqa: E402
from orchestra_core import playbook as pb  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

FLOW = 'compass:idea-to-results'
SPEC_FILE = 'docs/specs/kettle.md'
STRATEGY_FILE, PRIORITIES_FILE = 'docs/product/strategy.md', 'docs/product/priorities.md'
NOTES, ANNOUNCEMENT = 'docs/product/launch/product-1.0.md', 'docs/product/launch/product-1.0-announcement.md'
NEW_TICKETS = ['docs/queue/tickets/3.md', 'docs/queue/tickets/4.md']

STRATEGY = '''# Strategy

Status: proposal, not decided

## Goals
- The kettle boils fast
  - Source: docs/product/goals.md
  - Evidence: none

## Next
- A faster element
  - Why: it serves the goal.
  - Source: docs/product/goals.md

## Dropped
None.

## Not known
- Whether anything shows that the goal is needed.
'''

PRIORITIES = '''# Priorities

Status: proposal, not decided

| Ticket | Priority | Release | Reason | Source |
| --- | --- | --- | --- | --- |
| #1 | p1 | Product 1.0 | It serves the goal | docs/product/goals.md |
'''


DESIGN = '''
## Design

- **Screens:** today's list.
- **Ink parts:** Card, Button.
- **States:** empty, loading, error, filled.
- **Checked at:** desktop, iPhone Duo both ways, iPhone, light and dark.
'''

DIRECTIONS = '''# Mockups

## A: Today list
For: A quick look in the morning.
Differs: One list, oldest first.

## B: Rooms
For: Someone watering room by room.
Differs: Cards grouped by room.
'''


def ticket(n, state='open', priority='p2', release='Product 1.0'):
    closed = '2026-12-20' if state == 'closed' else ''
    return (f'---\nnumber: {n}\ntitle: "Ticket {n}"\ntype: story\npriority: {priority}\nrelease: {release}\n'
            f'state: {state}\nflags: []\nblocked_by: []\nparent: \ncreated: 2026-12-01\nclosed: {closed}\n---\n\n'
            '## Acceptance criteria\n\n- It works.\n')


class Flow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = pathlib.Path(tmp.name).resolve()
        self.root, self.data, self.config = self.base / 'project', self.base / 'data', self.base / 'config'
        for d in (self.root, self.data, self.config):
            d.mkdir()
        env = unittest.mock.patch.dict(os.environ, {**GIT_ENV, 'CLAUDE_HUB_DIR': str(self.base / 'hub'),
                                                    'CLAUDE_CONFIG_DIR': str(self.config),
                                                    'CLAUDE_PLUGIN_DATA': str(self.data)})
        env.start()
        self.addCleanup(env.stop)
        launch = unittest.mock.patch.object(flows, 'launch')
        launch.start()
        self.addCleanup(launch.stop)
        self.switch(['compass', 'charter'])
        self.put('.claude/charter/atlas.json', json.dumps({'source': {'kind': 'files', 'dir': 'docs/queue'},
                                                           'goal': 'A good kettle.'}))
        self.put('.claude/orchestra/routines/ticket.toml',
                 'check = ["test -f built.txt"]\ninventory = "skip"\nreview = "skip"\nfiles = ["built.txt"]\n')
        self.put('docs/queue/releases.md', '# Releases\n\n## Product 1.0\nstate: current\n\n## Old\nstate: current\n')
        self.put('docs/queue/tickets/1.md', ticket(1))
        self.put('docs/queue/tickets/2.md', ticket(2, 'closed', release='Old'))
        self.put('docs/product/goals.md', '# Goals\n\nThe kettle boils fast.\n')
        self.put('README.md', '# Kettle\n')
        self.put('built.txt', '')  # a routine's files need one that exists, for the inventory to have something to read
        for cmd in (['init', '-q'], ['add', '-A'], ['commit', '-q', '-m', 'x']):
            subprocess.run(['git', '-C', str(self.root), *cmd], check=True, capture_output=True, env=GIT_ENV)
        self.log, self.asked, self.sessions = [], [], 0
        self.pack_cost = Decimal('0.1')

    def put(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def text(self, path):
        return (self.root / path).read_text(encoding='utf-8')

    def switch(self, ids):
        (self.data / 'settings.json').write_text(json.dumps({'personas.enabled': ids}))

    def atelier(self):
        """A persona `atelier` with a `screen-design` routine. It stands in for the Atelier beside Orchestra, which is
        found before any installed copy and has no such routine."""
        plugin = self.base / 'atelier'
        (plugin / 'routines').mkdir(parents=True)
        (plugin / 'persona.json').write_text(json.dumps({'id': 'atelier'}))
        (plugin / 'routines' / 'screen-design.toml').write_text(
            'check = ["true"]\ninventory = "skip"\nreview = "skip"\nfiles = ["docs/design/screen.md"]\n')
        real = personas.find
        found = unittest.mock.patch.object(personas, 'find', lambda pid: plugin if pid == 'atelier' else real(pid))
        found.start()
        self.addCleanup(found.stop)
        self.switch(['compass', 'charter', 'atelier'])

    # -- the fakes

    def write_for(self, routine):
        """What a step's agent would write."""
        if routine == 'atelier:ui-spec':  # a complete `## Design` in the run's ticket
            ticket_file = next(p for p in self.area if '/tickets/' in p)
            self.put(ticket_file, self.text(ticket_file) + DESIGN)
        elif routine == 'atelier:flows':  # a flows document that passes the real check
            path = next(p for p in self.area if p.startswith('docs/design/flows/'))
            name = path.rsplit('/', 1)[1].removesuffix('.md')
            source = next(p for p in self.area if '/tickets/' in p)
            self.put(path, f'# Flows: {name}\n\n## Sources\n- {source}\n\n## Who\nNo user data.\n\n'
                           '## Journeys\n### Boil\n1. The person opens Today.\n\n## Screen map\n- Today\n\n'
                           '## States\n### Today\n- Empty: Nothing yet. Add one.\n- Loading: Fetching.\n'
                           '- Error: Could not load. Try again.\n- Filled: The list.\n')
        elif routine == 'atelier:mockups':  # the two sample directions and a filled README
            readme = next(p for p in self.area if p.startswith('docs/design/') and p.endswith('README.md'))
            folder = readme.rsplit('/', 1)[0]
            self.put(readme, DIRECTIONS)
            for x in 'ab':
                self.put(f'{folder}/direction-{x}.html',
                         (K.parent / f'atelier/tests/fixtures/mockups/direction-{x}.html').read_text(encoding='utf-8'))
        elif routine == 'compass:strategy':
            self.put(STRATEGY_FILE, STRATEGY)
            self.put(PRIORITIES_FILE, PRIORITIES)
        elif routine == 'compass:idea-to-spec':
            self.put(SPEC_FILE, SPEC)
        elif routine == 'compass:spec-fix':
            self.put(SPEC_FILE, SPEC.replace('None.\n', '- Which kettle first?\n'))
        elif routine == 'charter:spec-to-tickets':
            for n in (3, 4):
                self.put(f'docs/queue/tickets/{n}.md', ticket(n))
        elif routine in ('ticket', 'atelier:screen-design'):
            path = self.root / ('built.txt' if routine == 'ticket' else 'docs/design/screen.md')
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, 'a') as f:
                f.write(f'{len(self.log)}\n')
        elif routine == 'compass:release-notes':
            self.put(NOTES, '# Product 1.0\n\nStatus: draft, not sent\n\n## New\n- It boils (#3).\n')
            self.put(ANNOUNCEMENT, '# A kettle\n\nStatus: draft, not sent\n\nIt boils (ticket 3).\n')

    def drive(self, data_dir, session, run_id, review_model):
        def agent(agent_name, prompt, cwd, model, log_path):
            state = pb.load(data_dir, session)
            mode, routine = state['pending_agent']['mode'], state['routine']['name']
            self.sessions += 1
            if mode == 'review':
                return 'VERDICT: pass\nISSUES:\nnone', f'h{self.sessions}'
            if mode != 'inventory':
                self.area = [*state.get('area', []), *state.get('area_new', [])]
                self.log.append(routine)
                self.write_for(routine)
            return 'FILES:\n- as asked\nNOTES: none', f'h{self.sessions}'
        return runner.drive(data_dir, session, run_id, review_model, agent_fn=agent, spent_fn=lambda st: Decimal(0))

    def pack(self, data_dir, pack, input_file, session, model, project, max_usd, started):
        self.log.append(f'pack {pack}')
        self.pack_input = json.loads(pathlib.Path(input_file).read_text())
        started('run-1')
        finding = {'level': 'medium', 'kind': 'untestable', 'title': 'Vague', 'blurb': 'Say how fast.'}
        return {'status': 'pass', 'sessions': ['pack-1'],
                'result': {'spec': str(self.root / SPEC_FILE), 'findings': [finding], 'outputs': [SPEC_FILE]}}

    def price(self, headless):
        return sum((self.pack_cost if h['session'].startswith('pack') else Decimal('0.1') for h in headless),
                   Decimal(0)), []

    # -- running it

    def inputs(self, skip_research='no', skip_design='no'):
        code, out, err = run(self.root, 'flow-inputs', '--name', 'kettle', '--release', 'Product 1.0')
        self.assertEqual(code, 0, err)
        return {**json.loads(out), 'idea': 'A faster kettle; $(touch owned)', 'skip_research': skip_research,
                'skip_design': skip_design}

    def settings(self):
        return cfg.load(self.data, self.root)['values']

    def start(self, **skip):
        self.rid = flows.create(self.data, self.root, 'sess', FLOW, self.inputs(**skip), self.settings())['run_id']
        return self.go()

    def go(self):
        state = flows.execute(self.data, self.rid, self.settings(), drive_fn=self.drive, pack_fn=self.pack,
                              price_fn=self.price)
        if state['status'] == 'paused':
            self.asked.append(state['question']['path'])
        return state

    def answer(self, word):
        state = flows.resume(self.data, self.rid, word)
        return state if state['status'] == 'stopped' else self.go()

    def close_tickets(self):
        for n in (3, 4):
            self.put(f'docs/queue/tickets/{n}.md', ticket(n, 'closed'))

    def walk(self, state, until=None):
        """Say the approving word at each question up to `until`, closing the built tickets when the notes need them."""
        for _ in range(20):
            if until and state['status'] != 'paused' and self.status(state, 'notes_start') != 'fail':
                self.fail(f'the flow ended before {until}\n{self.why(state)}')
            if state['status'] == 'paused':
                if state['question']['path'] == until:
                    return state
                state = self.answer(state['question']['options'][0])
            elif state['status'] == 'fail' and self.status(state, 'notes_start') == 'fail':
                self.assertIn('no closed ticket', flows.find(state['tree'], 'notes_start')['note'])
                self.close_tickets()
                state = self.answer(None)
            else:
                return state
        self.fail('the flow did not end')

    def status(self, state, path):
        return flows.find(state['tree'], path)['status']

    def why(self, state):
        """The report, then each failed step and its note, last, where a cut-off log still shows them."""
        def failed(node):
            own = [f"FAILED {node['path']}: {node['note']}"] if node['status'] == 'fail' and node['path'] else []
            return own + [line for c in node['children'] for line in failed(c)]
        return '\n'.join([flows.report_text(state), *failed(state['tree'])])

    def passed(self, state):
        self.assertEqual(state['status'], 'pass', self.why(state))

    # -- the tests

    def test_flow_inputs_writes_nothing_and_refuses_what_is_not_there(self):
        given = self.inputs()
        self.assertEqual(given['spec_file'], SPEC_FILE)
        self.assertEqual(given['ticket_files'], 'docs/queue/releases.md,docs/queue/tickets/1.md')
        self.assertEqual(given['launch_files'], f'{NOTES},{ANNOUNCEMENT},docs/queue/releases.md')
        self.assertEqual(given['strategy_writes'], f'{STRATEGY_FILE},{PRIORITIES_FILE}')
        self.assertTrue(all(isinstance(v, str) for v in given.values()))
        for name, release in (('Kettle', 'Product 1.0'), ('kettle', 'Product 9.0')):
            self.assertNotEqual(run(self.root, 'flow-inputs', '--name', name, '--release', release)[0], 0)
        out = subprocess.run(['git', '-C', str(self.root), 'status', '--porcelain'], capture_output=True, text=True)
        self.assertEqual(out.stdout, '')

    def test_the_steps_run_in_order_and_stop_at_each_question(self):
        self.atelier()
        state = self.start()
        self.assertEqual(state['question']['options'], ['continue', 'stop'])
        state = self.walk(state, 'priorities/confirm')
        self.assertIn('#1 Ticket 1: priority p2 -> p1', state['question']['text'])
        self.assertIn('decided by the user', state['question']['text'])
        self.assertIn('token: ', state['question']['text'])
        self.assertIn('priority: p2', self.text('docs/queue/tickets/1.md'))   # nothing before apply
        state = self.answer('apply')
        self.assertIn('priority: p1', self.text('docs/queue/tickets/1.md'))
        state = self.walk(state, 'approve_build')
        for path in NEW_TICKETS:
            self.assertIn(path, state['question']['text'])
        self.passed(self.walk(state))
        self.assertEqual(self.asked, ['research_ask', 'decide', 'approve_spec', 'priorities/confirm', 'design_choice',
                                      'approve_build', 'read_drafts'])
        self.assertEqual(self.log, ['compass:strategy', 'compass:idea-to-spec', 'pack compass:challenge', 'compass:spec-fix',
                                    'charter:spec-to-tickets', 'atelier:screen-design', 'atelier:screen-design',
                                    'ticket', 'ticket', 'compass:release-notes'])
        self.assertEqual(self.pack_input, {'spec': SPEC_FILE, 'root': str(self.root)})
        self.assertFalse((self.root / 'owned').exists())   # the idea is text, never run

    def test_stop_at_each_question_ends_the_run_and_keeps_the_files(self):
        self.atelier()
        kept = {'research_ask': [], 'decide': [STRATEGY_FILE], 'approve_spec': [SPEC_FILE],
                'priorities/confirm': NEW_TICKETS, 'design_choice': ['docs/design/screen.md'],
                'approve_build': NEW_TICKETS, 'read_drafts': [NOTES, ANNOUNCEMENT]}
        for ask, files in kept.items():
            with self.subTest(ask=ask):
                subprocess.run(['git', '-C', str(self.root), 'checkout', '-q', '.'], check=True, capture_output=True)
                subprocess.run(['git', '-C', str(self.root), 'clean', '-qfd'], check=True, capture_output=True)
                state = self.walk(self.start(), ask)
                self.assertEqual(state['question']['path'], ask, flows.report_text(state))
                state = self.answer('stop')
                self.assertEqual(state['status'], 'stopped')
                for f in files:
                    self.assertTrue((self.root / f).is_file(), f)

    def test_the_real_atelier_asks_which_direction_for_each_ticket(self):
        self.switch(['compass', 'charter', 'atelier'])   # the Atelier beside Orchestra, no stand-in
        state = self.walk(self.start(), 'design[1]/choose')
        for i, (path, letter) in enumerate(zip(NEW_TICKETS, 'AB'), 1):
            question = state.get('question') or {}
            self.assertEqual(question.get('path'), f'design[{i}]/choose', self.why(state))
            self.assertIn('which direction', question['text'].lower())
            self.assertEqual(question['options'], ['A', 'B'])
            state = self.answer(letter)
            self.assertIn(f'**Chosen:** {letter}, ', self.text(path), self.why(state))
        self.assertEqual(state['question']['path'], 'design_choice', self.why(state))
        self.assertNotIn('instead of', flows.find(state['tree'], 'design[1]')['note'])  # screen-design, not ui-spec
        self.assertEqual([x for x in self.log if x.startswith('atelier:')],
                         ['atelier:ui-spec', 'atelier:flows', 'atelier:mockups'] * 2)
        self.passed(self.walk(state))

    def test_stop_at_the_direction_question_ends_the_run_and_keeps_the_files(self):
        self.switch(['compass', 'charter', 'atelier'])
        state = self.walk(self.start(), 'design[1]/choose')
        self.assertEqual(state['question']['path'], 'design[1]/choose', self.why(state))
        state = self.answer('stop')
        self.assertEqual(state['status'], 'stopped')
        for name in ('README.md', 'direction-a.html', 'direction-b.html'):
            self.assertTrue((self.root / 'docs/design/3' / name).is_file(), name)
        self.assertNotIn('**Chosen:**', self.text(NEW_TICKETS[0]))

    def test_skip_research_skips_step_1(self):
        state = self.start(skip_research='yes')
        self.assertEqual(state['question']['path'], 'decide', flows.report_text(state))
        self.assertEqual(self.status(state, 'research_ask'), 'not run')

    def test_a_budget_that_runs_out_stops_before_the_next_step(self):
        self.pack_cost = Decimal('25')
        state = self.walk(self.start())
        self.assertEqual(state['status'], 'stopped', flows.report_text(state))
        self.assertTrue(state['tree']['note'].startswith('budget:'))
        self.assertEqual(self.status(state, 'fix_start'), 'pending')
        self.assertEqual(self.log[-1], 'pack compass:challenge')

    def test_without_atelier_the_design_is_not_run(self):
        state = self.walk(self.start())
        self.passed(state)
        for path in ('design', 'design_choice'):
            self.assertEqual(self.status(state, path), 'not run')
        self.assertIn('atelier', flows.find(state['tree'], 'design')['note'])
        self.assertIn('did not run', state['tree']['note'])
        self.assertEqual(self.status(state, 'build'), 'pass')

    def test_without_charter_its_steps_and_what_needs_them_are_not_run(self):
        self.switch(['compass'])
        state = self.walk(self.start())
        self.passed(state)
        for path in ('tickets', 'tickets_only', 'priorities', 'design', 'approve_build', 'build', 'atlas', 'notes_start',
                     'release_notes', 'read_drafts'):
            self.assertEqual(self.status(state, path), 'not run', path)
        self.assertIn('charter', flows.find(state['tree'], 'tickets')['note'])
        self.assertEqual(self.asked, ['research_ask', 'decide', 'approve_spec'])


if __name__ == '__main__':
    unittest.main()
