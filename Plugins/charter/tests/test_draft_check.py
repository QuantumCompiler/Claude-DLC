"""`atlas.py draft-check`, the `## Design` section (the queue's check and the page), and the job pack: its routines,
implementation skills, agents and prompts. Temporary folders only; the git repositories are made in them, with no global git
settings and no network. The pack's prompts are compared with Foundry's, and its routines parsed by Orchestra's own
loader, when those plugins sit beside Charter (else those tests are skipped)."""
import json, pathlib, re, shutil, string, subprocess, sys, tempfile, unittest

K = pathlib.Path(__file__).resolve().parent.parent
ATLAS = K / 'scripts/atlas.py'
sys.path.insert(0, str(K / 'scripts/atlas_core'))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import backlog, render
from test_files_source import GIT_ENV, RELEASES, git, ticket, write_queue
from test_ticket_sections import BODY, names, ticket as view_ticket

FOUNDRY = K.parent / 'foundry'
ORCHESTRA = K.parent / 'orchestra'

SPEC = '''# Kettle

## Goal
Boil water on request.

## Scope
In: boiling. Out: tea.

## Acceptance criteria
- It boils in a minute.
- It refuses when empty.

## Open questions
None.
'''
GOOD_TICKET = 'What and why.\n\n## Acceptance criteria\n\n- It works.\n\nSource: `docs/specs/kettle.md`\n'


def draft_check(root, what, config=None):
    cmd = [sys.executable, str(ATLAS), 'draft-check', what, '--root', str(root)] + (['--config', str(config)] if config else [])
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'repo'
        self.root.mkdir()
        git(self.root, 'init', '-q')

    def put(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def commit(self):
        git(self.root, 'add', '-A')
        subprocess.run(['git', '-C', str(self.root), 'commit', '-q', '-m', 'x'], check=True, capture_output=True, env=GIT_ENV)


class SpecChecks(Repo):
    def test_a_sound_new_spec_has_no_problems(self):
        self.put('docs/specs/kettle.md', SPEC)
        code, out, _ = draft_check(self.root, 'specs')
        self.assertEqual((code, out), (0, '0 problems\n'))

    def test_no_changed_spec_is_a_problem(self):
        self.put('docs/specs/kettle.md', SPEC)
        self.commit()
        code, out, _ = draft_check(self.root, 'specs')
        self.assertEqual(code, 1)
        self.assertIn('no spec is new or changed', out)
        self.assertTrue(out.endswith('1 problems\n'))

    def test_a_modified_spec_is_checked(self):
        self.put('docs/specs/kettle.md', SPEC)
        self.commit()
        self.put('docs/specs/kettle.md', SPEC.replace('## Scope\nIn: boiling. Out: tea.\n\n', ''))
        code, out, _ = draft_check(self.root, 'specs')
        self.assertEqual(code, 1)
        self.assertIn('docs/specs/kettle.md: no "## Scope" heading', out)

    def test_headings_text_and_list_items(self):
        self.put('docs/specs/kettle.md', SPEC.replace('Boil water on request.\n', '').replace('None.\n', '')
                 .replace('- It boils in a minute.\n- It refuses when empty.', 'It boils.'))
        code, out, _ = draft_check(self.root, 'specs')
        self.assertEqual(code, 1)
        for line in ('no text under "## Goal"', 'no text under "## Open questions"', '"## Acceptance criteria" has no list item'):
            self.assertIn(line, out)
        self.assertTrue(out.endswith('3 problems\n'))

    def test_specs_need_no_config(self):
        self.put('docs/specs/kettle.md', SPEC)
        self.assertEqual(draft_check(self.root, 'specs')[0], 0)


class TicketChecks(Repo):
    def setUp(self):
        super().setUp()
        write_queue(self.root / 'backlog', {1: ticket(1, body=GOOD_TICKET)})
        self.commit()
        self.config = self.tmp / 'atlas.json'
        self.config.write_text(json.dumps({'project': 'Acme', 'source': {'kind': 'files', 'dir': 'backlog'}}))

    def run_check(self):
        return draft_check(self.root, 'tickets', self.config)

    def add(self, n, body=GOOD_TICKET, **kw):
        self.put(f'backlog/tickets/{n}.md', ticket(n, body=body, **kw))

    def test_a_new_sound_ticket_has_no_problems(self):
        self.add(2, blocked_by='[1]')
        self.assertEqual(self.run_check()[:2], (0, '0 problems\n'))

    def test_no_new_ticket_is_a_problem(self):
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('backlog/tickets: no ticket file is new', out)

    def test_a_modified_ticket_is_not_a_new_one(self):
        self.add(1, body=GOOD_TICKET + '\nMore.\n')
        self.assertIn('no ticket file is new', self.run_check()[1])

    def test_a_new_ticket_needs_acceptance_criteria_with_a_list(self):
        self.add(2, body='Words.\n')
        self.add(3, body='Words.\n\n## Acceptance criteria\n\nIt works.\n')
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('backlog/tickets/2.md: no "## Acceptance criteria" heading', out)
        self.assertIn('backlog/tickets/3.md: "## Acceptance criteria" has no list item', out)

    def test_the_callout_form_counts(self):
        self.add(2, body='> [!NOTE]\n> ## Description\n> Words.\n\n> [!TIP]\n> ## Acceptance criteria\n> - It works.\n')
        self.assertEqual(self.run_check()[:2], (0, '0 problems\n'))

    def test_the_queues_own_problems_are_reported(self):
        self.add(2, release='nowhere')
        code, out, _ = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("2.md: release: 'nowhere' not in releases.md", out)

    def test_a_config_without_a_files_queue_is_said(self):
        self.config.write_text(json.dumps({'project': 'Acme', 'source': {'kind': 'github', 'repo': 'a/b'}}))
        code, out, err = self.run_check()
        self.assertNotEqual(code, 0)
        self.assertIn('a queue of ticket files', err)
        self.assertEqual(draft_check(self.root, 'tickets')[0] != 0, True)


class DesignSection(unittest.TestCase):
    def problems(self, body):
        tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        write_queue(tmp / 'q', {1: ticket(1, body=body)})
        return backlog.scan(str(tmp / 'q'))[1]

    def test_a_design_with_text_is_sound(self):
        self.assertEqual(self.problems('Words.\n\n## Design\n\nUse a relay.\n'), [])
        self.assertEqual(self.problems('> [!NOTE]\n> ## Design\n> Use a relay.\n'), [])

    def test_a_design_needs_text(self):
        self.assertEqual(self.problems('Words.\n\n## Design\n\n## Notes\nx\n'), ['1.md: ## Design: no text under the heading'])
        self.assertEqual(self.problems('> [!NOTE]\n> ## Design\n>\n\n> [!TIP]\n> ## Acceptance criteria\n> - x\n'),
                         ['1.md: ## Design: no text under the heading'])

    def test_only_one_design(self):
        self.assertEqual(self.problems('## Design\nA.\n\n## Design\nB.\n'), ['1.md: ## Design: more than one Design section'])

    def test_a_heading_in_a_fenced_block_does_not_count(self):
        self.assertEqual(self.problems('## Design\nA.\n\n```\n## Design\n```\n'), [])
        self.assertEqual(self.problems('Words.\n\n```\n## Design\n```\n'), [])


class DesignPanel(unittest.TestCase):
    def test_a_heading_ticket_shows_design_after_the_description(self):
        s = render.sections(view_ticket('Intro.\n\n## Background\nb\n\n## Design\nUse a relay.\n\n## Testing\nt\n'))
        self.assertEqual(names(s['desc']), ['Description', 'Design', 'Background'])
        self.assertEqual(names(s['ctx']), [])
        self.assertIn('Use a relay.', s['desc'][1])

    def test_a_callout_ticket_shows_design_after_the_description(self):
        for design in ('\n## Design\n- A relay\n', '\n> [!NOTE]\n> ## Design\n> - A relay\n'):
            s = render.sections(view_ticket(BODY + design))
            self.assertEqual(names(s['desc']), ['Description', 'Design', 'User story', 'Extra thing'])
            self.assertEqual(names(s['ctx']), ['Approach'])
            self.assertIn('A relay', s['desc'][1])

    def test_no_new_chip(self):
        view = render.main(view_ticket(BODY + '\n## Design\n- A relay\n'))
        self.assertEqual(len(re.findall(r'class="chipl ', view)), 6)


class Pack(unittest.TestCase):
    def test_the_persona_names_the_pack_and_the_pack_its_files(self):
        persona = json.loads((K / 'persona.json').read_text())
        self.assertEqual(persona['jobs'], {'write': 'packs/write.json'})
        self.assertIn('app', persona)
        pack = json.loads((K / 'packs/write.json').read_text())
        self.assertEqual(pack['agents'], {'inventory': 'inventory', 'draft': 'draft', 'step_up': 'draft-strong', 'review': 'review'})
        self.assertEqual(set(pack['defaults']), {'inventory', 'rules', 'review'})
        self.assertTrue((K / pack['prompts']).is_dir())
        for agent in pack['agents'].values():
            text = (K / 'agents' / f'{agent}.md').read_text()
            self.assertIn(f'name: {agent}\n', text)
            self.assertIn('description: Orchestra playbook stage only; never call directly.\n', text)

    def test_the_manifests_depend_on_orchestra(self):
        plugin = json.loads((K / '.claude-plugin/plugin.json').read_text())
        self.assertEqual(plugin['dependencies'], [{'name': 'orchestra', 'marketplace': 'orchestra-local', 'version': '>=0.76.0'}])
        market = json.loads((K / '.claude-plugin/marketplace.json').read_text())
        self.assertEqual(market['allowCrossMarketplaceDependenciesOn'], ['orchestra-local'])

    @unittest.skipUnless((FOUNDRY / 'prompts/implement').is_dir(), 'Foundry is not beside Charter')
    def test_the_prompts_have_the_names_and_slots_of_foundrys(self):
        theirs = {p.name: p for p in (FOUNDRY / 'prompts/implement').glob('*.md')}
        ours = {p.name: p for p in (K / 'prompts/write').glob('*.md')}
        self.assertEqual(sorted(ours), sorted(theirs))
        for name, p in ours.items():
            self.assertEqual(sorted(string.Template(p.read_text()).get_identifiers()),
                             sorted(string.Template(theirs[name].read_text()).get_identifiers()), name)

    @unittest.skipUnless((FOUNDRY / 'agents').is_dir(), 'Foundry is not beside Charter')
    def test_the_agents_have_foundrys_front_matter(self):
        for ours, theirs in (('inventory', 'inventory'), ('draft', 'implement'), ('draft-strong', 'implement-strong'), ('review', 'implement-review')):
            def head(path):
                lines = path.read_text().split('---\n')[1].splitlines()
                return [l for l in lines if not l.startswith('name:')]
            self.assertEqual(head(K / 'agents' / f'{ours}.md'), head(FOUNDRY / 'agents' / f'{theirs}.md'), ours)

    @unittest.skipUnless((ORCHESTRA / 'scripts/orchestra_core/routines.py').is_file(), 'Orchestra is not beside Charter')
    def test_the_routines_and_build_skills_parse(self):
        sys.path.insert(0, str(ORCHESTRA / 'scripts'))
        from orchestra_core import routines
        skills = {}
        for f in sorted((K / 'implementation-skills').glob('*.md')):
            s = routines.parse_skill(f.read_text(), f)
            self.assertEqual(s['name'], f.stem)
            self.assertTrue(s['draft'] and s['review'], f.name)
            skills[s['name']] = s
        self.assertEqual(sorted(skills), ['spec-format', 'ticket-format'])
        for name, skill, what in (('idea-to-spec', 'spec-format', 'specs'), ('spec-to-tickets', 'ticket-format', 'tickets')):
            r = routines.parse_routine((K / 'routines' / f'{name}.toml').read_text(), K / 'routines' / f'{name}.toml')
            self.assertEqual((r['pack'], r['kind'], r['skills']), ('charter:write', 'build', [skill]))
            self.assertTrue(r['description'] and r['notes'])
            self.assertEqual(r['check'], [f'python3 {{persona}}/scripts/atlas.py draft-check {what} --config .claude/charter/atlas.json'])

    @unittest.skipUnless((ORCHESTRA / 'scripts/orchestra_core/flows.py').is_file(), 'Orchestra is not beside Charter')
    def test_the_idea_to_publish_flow_parses_and_needs_the_projects_ticket_routine(self):
        sys.path.insert(0, str(ORCHESTRA / 'scripts'))
        from orchestra_core import flows, routines
        from orchestra_core import settings as cfg
        f = K / 'routines' / 'idea-to-publish.toml'
        r = routines.parse_routine(f.read_text(), f)
        self.assertEqual((r['kind'], r['budget_usd']), ('flow', 15))
        self.assertEqual([s['id'] for s in r['step']], ['spec', 'write_tickets', 'tickets', 'implement_tickets', 'implement', 'atlas'])
        spec, ask1, tickets, ask2, implement, atlas = r['step']
        self.assertEqual((spec['run'], spec['input']),
                         ('compass:idea-to-spec', {'idea': '{idea}', 'files': 'docs/specs/{name}.md,.claude/charter/atlas.json,{files}'}))
        self.assertEqual(spec['else_run'], 'charter:idea-to-spec')
        # {persona} in the atlas check is filled in by Orchestra, not given by the user.
        self.assertEqual([m for m in flows.missing_inputs(r, {}) if m != 'persona'], ['files', 'idea', 'latest', 'name', 'release'])
        given = dict(idea='i', name='n', latest='q/tickets/1.md', release='r', files='a,b')
        self.assertEqual([m for m in flows.missing_inputs(r, given) if m != 'persona'], [])
        # every implementation step gives files
        self.assertEqual([s['id'] for s in r['step'] if s.get('run') and 'files' not in s.get('input', {})], [])
        self.assertIn('{spec.outputs}', ask1['ask'])
        self.assertEqual((ask1['needs'], ask2['needs']), (['spec'], ['tickets']))
        self.assertEqual((tickets['run'], tickets['input'], tickets['needs']),
                         ('charter:spec-to-tickets',
                          {'job': '{spec.outputs}', 'release': '{release}', 'files': '{spec.outputs},{latest}'},
                          ['write_tickets']))
        self.assertIn('{tickets.outputs}', ask2['ask'])
        self.assertEqual((implement['run'], implement['for_each'], implement['input'], implement['needs']),
                         ('ticket', 'tickets.outputs', {'job': '{item}', 'files': '{item},{files}'}, ['implement_tickets', 'tickets']))
        self.assertEqual(atlas['check'], ['python3 {persona}/scripts/atlas.py check --config .claude/charter/atlas.json'])
        self.assertEqual(atlas['needs'], ['implement'])
        # the check's command is one atlas.py really has
        self.assertIn('check', subprocess.run([sys.executable, str(ATLAS), 'check', '--help'], capture_output=True, text=True).stdout)

        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            data, with_ticket, without = base / 'data', base / 'with', base / 'without'
            for d in (data, with_ticket, without):
                d.mkdir()
            (with_ticket / '.claude/orchestra/routines').mkdir(parents=True)
            (with_ticket / '.claude/orchestra/routines/ticket.toml').write_text('check = ["true"]\n')
            settings = cfg.load_defaults()
            table = flows.graph('charter:idea-to-publish', with_ticket, data, settings)
            self.assertEqual(sorted(table), ['charter:idea-to-publish', 'charter:idea-to-spec', 'charter:spec-to-tickets', 'ticket'])
            with self.assertRaises(flows.FlowError) as ctx:
                flows.graph('charter:idea-to-publish', without, data, settings)
            self.assertIn('ticket', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
