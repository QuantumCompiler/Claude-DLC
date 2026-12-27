"""Ticket 75: the `challenge` pack, `spec-review`, `## Success measures`, the fix round. No model, no network."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

K = pathlib.Path(__file__).resolve().parent.parent
PLUGINS = K.parent
sys.path.insert(0, str(PLUGINS / 'orchestra' / 'scripts'))
sys.path.insert(0, str(K / 'scripts'))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_draft_check import GIT_ENV, SPEC, Repo, run  # noqa: E402
import compass  # noqa: E402
from orchestra_core import packs, personas, routines  # noqa: E402

PACK = K / 'scripts' / 'pack.py'
FOUR = SPEC.replace('## Success measures\n- Boil time, read from the kettle\'s log, is under a minute for nine in ten boils, checked on 2027-01-31.\n\n', '')
FINDING = {'level': 'medium', 'kind': 'untestable', 'title': 'Criterion is a wish', 'section': 'Acceptance criteria',
           'quote': 'It boils in a minute.', 'line': 10, 'blurb': 'Nobody can say what counts as a minute.', 'needs_decision': False}


def step(name, data):
    r = subprocess.run([sys.executable, str(PACK), name], input=json.dumps(data), capture_output=True, text=True)
    return r.returncode, (json.loads(r.stdout) if r.stdout.strip() else None), r.stderr


class SuccessMeasures(Repo):
    def test_a_spec_with_no_success_measures_fails(self):
        self.put('docs/specs/kettle.md', FOUR)
        code, out, _ = run(self.root, 'draft-check', 'specs')
        self.assertEqual(code, 1)
        self.assertIn('no "## Success measures" heading', out)

    def test_empty_success_measures_fail_and_a_full_one_passes(self):
        self.put('docs/specs/kettle.md', SPEC.replace("- Boil time, read from the kettle's log, is under a minute for nine in ten boils, checked on 2027-01-31.", 'Better.'))
        out = run(self.root, 'draft-check', 'specs')[1]
        self.assertIn('"## Success measures" has no list item', out)
        self.put('docs/specs/kettle.md', SPEC)
        self.assertEqual(run(self.root, 'draft-check', 'specs')[0], 0)

    def test_one_committed_spec_can_be_checked_by_name(self):
        self.put('docs/specs/kettle.md', FOUR); self.commit()
        code, out, _ = run(self.root, 'draft-check', 'specs', '--spec', 'docs/specs/kettle.md')
        self.assertEqual(code, 1); self.assertIn('Success measures', out)


class FixRound(Repo):
    def start(self):
        self.put('docs/specs/kettle.md', SPEC); self.put('other.txt', 'a'); self.commit()
        return run(self.root, 'fix-start', '--spec', 'docs/specs/kettle.md')

    def test_a_round_that_edits_only_the_spec_passes(self):
        self.assertEqual(self.start()[0], 0)
        self.put('docs/specs/kettle.md', SPEC.replace('None.', '- Which kettle?'))
        self.assertEqual(run(self.root, 'fix-check')[:2], (0, '0 problems\n'))

    def test_a_round_that_edits_another_file_fails(self):
        self.start()
        self.put('other.txt', 'b'); self.put('new.md', 'x')
        code, out, _ = run(self.root, 'fix-check')
        self.assertEqual(code, 1); self.assertIn('other.txt: changed', out); self.assertIn('new.md: changed', out)

    def test_files_dirty_before_the_round_do_not_count_but_a_commit_does(self):
        self.put('docs/specs/kettle.md', SPEC); self.put('other.txt', 'a'); self.commit()
        self.put('other.txt', 'dirty before')
        run(self.root, 'fix-start', '--spec', 'docs/specs/kettle.md')
        self.assertEqual(run(self.root, 'fix-check')[0], 0)
        self.commit()
        self.assertIn('HEAD: changed', run(self.root, 'fix-check')[1])

    def test_a_round_that_breaks_the_spec_fails(self):
        self.start()
        self.put('docs/specs/kettle.md', FOUR)
        self.assertIn('Success measures', run(self.root, 'fix-check')[1])

    def test_no_round_started_is_a_failure(self):
        self.put('a.md', 'x'); self.commit()
        self.assertEqual(run(self.root, 'fix-check')[0], 1)

    def result(self, **kw):
        res = {'status': 'pass', 'result': {'spec': 'docs/specs/kettle.md', 'findings': [
            FINDING, {**FINDING, 'level': 'critical', 'kind': 'no-source', 'needs_decision': True},
            {**FINDING, 'level': 'low'}]}}
        res.update(kw)
        p = self.root / 'res.json'; p.write_text(json.dumps(res)); return p

    def fixjob(self, p):
        r = subprocess.run([sys.executable, str(K / 'scripts' / 'compass.py'), 'fix-job', '--result', str(p), '--out', str(self.root / 'job.md')],
                           capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr

    def test_the_job_splits_fixes_from_decisions(self):
        code, out, _ = self.fixjob(self.result())
        self.assertEqual((code, json.loads(out)['fix'], json.loads(out)['decision'], json.loads(out)['low']), (0, 1, 1, 1))
        job = (self.root / 'job.md').read_text()
        self.assertIn('Never invent a source, a number', job); self.assertIn('## Needs a decision', job)

    def test_a_review_that_did_not_pass_or_has_no_list_is_no_pass(self):
        for p in (self.result(status='fail'), self.result(result={'spec': 'x'}), self.result(result={'findings': 'none'})):
            code, _, err = self.fixjob(p)
            self.assertEqual(code, 1); self.assertIn('not a pass', err)


class PackSteps(unittest.TestCase):
    """The pack's script steps with a fake reviewer: the test writes (or does not write) the findings file."""
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'project'; (self.root / 'docs/specs').mkdir(parents=True)
        (self.root / 'docs/specs/kettle.md').write_text(SPEC); (self.root / 'ROADMAP.md').write_text('# Roadmap\n')
        subprocess.run(['git', '-C', str(self.root), 'init', '-q'], check=True, capture_output=True, env=GIT_ENV)
        code, self.prep, err = step('prepare', {'input': {'spec': 'docs/specs/kettle.md', 'root': str(self.root)}})
        self.assertEqual(code, 0, err)
        self.run_dir = pathlib.Path(self.prep['result']['run_dir'])
        self.addCleanup(shutil.rmtree, self.run_dir, True)

    def check(self):
        return step('check', {'steps': {'prepare': self.prep}})

    def findings(self, body): (self.run_dir / 'findings.json').write_text(body if isinstance(body, str) else json.dumps(body))

    def test_prepare_lists_one_strong_reviewer_that_reads_the_project_and_writes_only_the_run(self):
        agent, = self.prep['agents']
        self.assertEqual((agent['agent'], agent['required'], agent['model']), ('challenge', True, 'opus'))
        self.assertEqual(self.prep['write_dir'], str(self.run_dir))
        self.assertEqual(self.prep['read_dirs'], [str(self.root.resolve())])   # the engine refuses the write folder as a read folder too
        self.assertTrue(str(self.run_dir / 'findings.json') in agent['prompt'])
        self.assertFalse(self.run_dir.is_relative_to(self.root))

    def test_findings_are_kept_sorted_and_counted(self):
        self.findings({'findings': [{**FINDING, 'level': 'low'}, {**FINDING, 'level': 'critical', 'kind': 'open-question'}, 'junk']})
        code, out, err = self.check()
        self.assertEqual(code, 0, err)
        r = out['result']
        self.assertEqual([f['level'] for f in r['findings']], ['critical', 'low'])
        self.assertEqual((r['counts'], r['rejected']), ({'critical': 1, 'medium': 0, 'low': 1}, 1))
        self.assertTrue(r['findings'][0]['needs_decision'])   # an open question is a decision by its nature

    def test_an_empty_findings_list_is_a_pass_with_none(self):
        self.findings({'findings': []})
        code, out, _ = self.check()
        self.assertEqual((code, out['result']['findings']), (0, []))

    def test_no_file_unreadable_file_or_no_list_is_never_a_pass(self):
        self.assertEqual(self.check()[0], 1)
        for body in ('not json', {'findings': 'none'}, {}, [], {'findings': [{'level': 'huge'}]}):
            self.findings(body)
            code, _, err = self.check()
            self.assertEqual(code, 1, body); self.assertIn('error:', err)

    def test_a_reviewer_that_changes_a_file_outside_the_run_fails_the_run(self):
        self.findings({'findings': []})
        (self.root / 'ROADMAP.md').write_text('# changed\n')
        code, _, err = self.check()
        self.assertEqual(code, 1); self.assertIn('ROADMAP.md', err)

    def test_a_reviewer_that_changes_the_spec_or_adds_a_file_fails_the_run(self):
        self.findings({'findings': []})
        (self.root / 'docs/specs/kettle.md').write_text(FOUR)
        self.assertIn('changed the spec', self.check()[2])
        (self.root / 'docs/specs/kettle.md').write_text(SPEC)
        (self.root / 'new.txt').write_text('x')
        self.assertIn('new.txt', self.check()[2])

    def test_cleanup_removes_the_run_folder_unless_kept(self):
        self.assertEqual(step('cleanup', {'steps': {'prepare': self.prep}})[0], 0)
        self.assertFalse(self.run_dir.exists())

    def test_a_missing_spec_or_folder_stops_before_any_agent(self):
        self.assertEqual(step('prepare', {'input': {'spec': 'nope.md', 'root': str(self.root)}})[0], 1)
        self.assertEqual(step('prepare', {'input': {'spec': 'x.md', 'root': str(self.tmp / 'gone')}})[0], 1)

    def test_a_spec_with_no_compass_sections_can_be_reviewed(self):
        (self.root / 'plain.md').write_text('# Plain\nJust some words.\n')
        code, out, err = step('prepare', {'input': {'spec': 'plain.md', 'root': str(self.root)}})
        self.assertEqual(code, 0, err)
        shutil.rmtree(out['result']['run_dir'], True)


class Engine(unittest.TestCase):
    def test_the_engine_accepts_the_pack_and_its_agent_and_rules(self):
        found = {'name': 'compass', 'root': K, 'data': pathlib.Path('/nonexistent')}
        raw = json.loads((K / 'packs' / 'challenge.json').read_text())
        pack = packs.check_pack(raw, found, 'compass:challenge')
        self.assertEqual([s['id'] for s in pack['steps']], ['prepare', 'review', 'check'])
        for name in raw['agents']: self.assertTrue((K / 'agents' / f'{name}.md').is_file())
        # the only write rule is inside the run folder
        self.assertEqual([r for r in raw['allow'] if not r.startswith('Edit(/{write_dir}/')], [])

    def test_the_reviewer_agent_has_no_shell_and_names_the_five_kinds(self):
        text = (K / 'agents' / 'challenge.md').read_text()
        tools = [l for l in text.splitlines() if l.startswith('tools:')][0]
        self.assertNotIn('Bash', tools); self.assertNotIn('Edit', tools)
        for kind in compass.KINDS: self.assertIn(f'`{kind}`', text)
        self.assertEqual(len(compass.KINDS), 5)

    def test_agent_descriptions_are_the_short_text(self):
        for f in (K / 'agents').glob('*.md'):
            self.assertIn('description: Playbook stage; never call directly.\n', f.read_text(), f.name)

    def test_orchestra_reads_the_fix_routine(self):
        path = K / 'routines' / 'spec-fix.toml'
        r = routines.parse_routine(path.read_text(), path)
        self.assertEqual((r['pack'], r['skills']), ('compass:write', ['spec-format']))
        self.assertEqual(r['check'], ['python3 {persona}/scripts/compass.py fix-check'])
        self.assertIn('spec-format', personas.skill_files('compass'))


class RunSkill(unittest.TestCase):
    def test_run_offers_eight_jobs(self):
        text = (K / 'skills/run/SKILL.md').read_text()
        rows = [l for l in text.splitlines() if l.startswith('| ') and 'references/' in l]
        self.assertEqual(len(rows), 8)
        for name in ('spec', 'review', 'research', 'digest', 'strategy', 'launch', 'results', 'flow'):
            self.assertTrue(any(f'references/{name}.md' in r for r in rows), name)
            self.assertTrue((K / f'skills/run/references/{name}.md').is_file(), name)
        self.assertNotIn('not built yet', text)

    def test_the_review_steps_never_call_a_failed_review_a_pass(self):
        text = (K / 'skills/run/references/review.md').read_text()
        self.assertIn('not a pass', text); self.assertIn('max_fix_rounds', text); self.assertIn('fix-check', text)


if __name__ == '__main__':
    unittest.main()
