import contextlib
import io
import json

from support import DataDirCase

import counsel
from counsel_core import catalog, create, paths, routines


def skill(name='api-contracts', **over):
    s = {
        'name': name,
        'title': 'API contracts',
        'applies': 'Changes to HTTP handlers, request or response types',
        'summary': 'Find changes that break what API clients rely on.',
        'investigate': ['Compare the old and new response shapes.', 'Grep the clients for each changed field.'],
        'levels': {'critical': 'A field clients read is removed.', 'medium': 'A field changes meaning.',
                   'low': 'An undocumented field changes.'},
        'not_a_finding': ['Internal handlers no client calls.'],
        'example': {'level': 'critical', 'title': 'Removes `total` from the list response', 'file': 'api/list.go',
                    'start_line': 40, 'end_line': 42, 'blurb': 'Clients page with it.', 'confidence': 'high'},
    }
    s.update(over)
    return s


def routine(**over):
    r = {'name': 'api-release', 'title': 'API release', 'skills': ['security', 'api-contracts'], 'hunter': False,
         'min_level': 'medium', 'notes': 'Treat any public API change as Critical.'}
    r.update(over)
    return r


class CreateTest(DataDirCase):
    def test_new_skill_is_written_like_a_builtin(self):
        out = create.save({'skills': [skill()], 'routine': None})
        f = paths.local_dir('skills') / 'api-contracts.md'
        self.assertEqual(out['written'], [str(f)])
        text = f.read_text()
        for part in ('name: api-contracts', 'enabled: true', '# API contracts', '## Investigate', '## Levels',
                     '- **Critical**: A field clients read is removed.', '## Not a finding', '## Example', '"level": "critical"'):
            self.assertIn(part, text)
        s = catalog.skills()['api-contracts']
        self.assertTrue(s['local'] and s['enabled'])
        self.assertEqual(s['applies'], 'Changes to HTTP handlers, request or response types')

    def test_mixed_routine_with_a_new_skill(self):
        create.save({'skills': [skill()], 'routine': routine()})
        r = routines.load('api-release')
        self.assertEqual((r['skills'], r['hunter'], r['min_level'], r['title']),
                         (['security', 'api-contracts'], False, 'medium', 'API release'))
        self.assertEqual(r['notes'], 'Treat any public API change as Critical.')
        self.assertEqual([s['name'] for s in catalog.pool(r)], ['security', 'api-contracts'])

    def test_routine_of_all_skills(self):
        create.save({'skills': [], 'routine': routine(skills='all', hunter=True)})
        self.assertEqual(routines.load('api-release')['skills'], 'all')

    def test_problems_are_listed_and_nothing_is_written(self):
        bad = {'skills': [skill(name='Bad Name'), skill(name='bugs')],
               'routine': routine(name='default', skills=['nosuch'], min_level='high', hunter='yes')}
        problems = create.check(bad)
        joined = ' | '.join(problems)
        for part in ('Bad Name', 'bugs', 'default', 'nosuch', 'min_level', 'hunter'):
            self.assertIn(part, joined)
        with self.assertRaises(ValueError):
            create.save(bad)
        self.assertFalse((paths.local_dir('skills')).exists() and any(paths.local_dir('skills').iterdir()))

    def test_empty_or_incomplete_drafts(self):
        self.assertTrue(create.check({'skills': [], 'routine': None}))
        self.assertTrue(any('investigate' in p for p in create.check({'skills': [skill(investigate=[])], 'routine': None})))
        self.assertTrue(any('example' in p for p in create.check({'skills': [skill(example={'level': 'huge'})], 'routine': None})))

    def test_names_already_taken(self):
        create.save({'skills': [skill()], 'routine': routine()})
        problems = ' | '.join(create.check({'skills': [skill()], 'routine': routine()}))
        self.assertIn('api-contracts', problems)
        self.assertIn('api-release', problems)

    def test_cli(self):
        def run(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = counsel.main(list(args))
            return code, json.loads(out.getvalue())
        code, out = run('create', 'check', '--draft', json.dumps({'skills': [skill()], 'routine': None}))
        self.assertEqual((code, out['problems']), (0, []))
        code, out = run('create', 'show-skill', '--name', 'bugs')
        self.assertIn('## Investigate', out['text'])
        code, out = run('create', 'save', '--draft', json.dumps({'skills': [], 'routine': routine(skills=['nosuch'])}))
        self.assertEqual(code, 1)
        self.assertIn('nosuch', out['error'])
