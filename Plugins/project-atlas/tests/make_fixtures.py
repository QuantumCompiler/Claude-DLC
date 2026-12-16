"""Writes the two ticket fixtures the tests build from: the same made-up project as a GitHub-shaped
model and as a Jira search result. Run it only when the fixtures need to change."""
import json, pathlib
H = pathlib.Path(__file__).parent / 'fixtures'
T = [  # letter, title, group, open, in_progress, needs_decision, blocked_by, kind
    ('A', 'Build the index', 'v0.2.0', True, True, False, [], 'story'),
    ('B', 'The query box', 'v0.2.0', True, False, False, ['A'], 'story'),
    ('C', 'Rank results', 'v0.2.0', False, False, False, [], 'task'),
    ('D', 'Share a folder by link', 'v0.3.0', True, False, True, ['B'], 'story'),
    ('M', 'A crash on empty input', 'Maintenance: Backend', False, False, False, [], 'bug'),
    ('N', 'Tidy the logs', 'Maintenance: Backend', True, False, False, [], 'task'),
    ('Z', 'An orphan with no release', '', True, False, False, [], 'task')]
BODY = ('> [!NOTE]\n> ## Description\n> What this is. See {b}.\n\n## Evidence\n\n| Fact | Where |\n|---|---|\n| one | `a.py:1` |\n\n'
        '- [ ] first\n  - nested\n- [x] second\n')
gh = lambda l: '#' + str(ord(l) - 64)
model = {'source': {'kind': 'github', 'name': 'GitHub'}, 'tickets': [], 'groups': {'v0.2.0': {'description': 'Search, release two. Gates #1.'}},
         'merges': [{'name': 'prototype', 'title': 'prototype - The First Prototype', 'number': 1, 'url': 'https://example.test/pr/1', 'merged_at': '2026-01-05T00:00:00Z', 'commits': ['abc1234def'], 'tickets': []},
                    {'name': 'fixes', 'title': 'fixes: upkeep', 'number': 2, 'url': 'https://example.test/pr/2', 'merged_at': '2026-02-05T00:00:00Z', 'commits': ['fff0000aaa'], 'tickets': [gh('M')]}]}
for n, (l, title, g, op, prog, dec, bl, kind) in enumerate(T):
    model['tickets'].append({'key': gh(l), 'title': title, 'url': 'https://example.test/t/' + gh(l)[1:], 'open': op, 'cancelled': False, 'in_progress': prog,
        'needs_decision': dec, 'split_first': False, 'kind': kind, 'priority': 'p2', 'order': [1, n + 1], 'group': g, 'labels': [], 'body': BODY.format(b=gh('A')),
        'blocked_by': [gh(b) for b in bl], 'closed_at': '' if op else '2026-02-01T00:00:00Z', 'updated_at': '2026-02-02T00:00:00Z'})
(H / 'github.model.json').write_text(json.dumps(model, indent=1))
st = lambda k, n: {'name': n, 'statusCategory': {'key': k}}
def node(key, summary, typ, status, parent=None, links=(), labels=(), desc=''):
    f = {'summary': summary, 'issuetype': {'name': typ}, 'status': status, 'labels': list(labels), 'description': desc,
         'issuelinks': [{'type': {'name': 'Blocks'}, 'inwardIssue': {'key': b}} for b in links], 'priority': {'name': 'Medium'}, 'updated': '2026-02-02T00:00:00.000-0700'}
    if parent: f['parent'] = {'key': parent, 'fields': {'summary': '', 'issuetype': {'name': 'Epic'}}}
    return {'key': key, 'fields': f, 'webUrl': 'https://acme.atlassian.net/browse/' + key}
E = {'v0.2.0': 'ACM-100', 'v0.3.0': 'ACM-101', 'Maintenance: Backend': 'ACM-102'}
nodes = [node(k, name, 'Epic', st('new', 'To Do'), desc='## Description\n\nThe epic of ' + name + '.\n\n* a point\n* another') for name, k in E.items()]
jk = lambda l: 'ACM-' + str(ord(l) - 64)
JB = '## Description\n\nWhat this is. See https://acme.atlassian.net/browse/{b} and {b}.\n\n## Acceptance criteria\n\n* **Given** x **then** y\n\n    * nested\n\n## Evidence\n\n| Fact | Where |\n| --- | --- |\n| one | `a.py:1` |\n\n## Notes\n\nUTF-8 and SHA-256 are not tickets.\n'
for l, title, g, op, prog, dec, bl, kind in T:
    status = st('done', 'Done') if not op else st('indeterminate', 'In Progress') if prog else st('new', 'To Do')
    nodes.append(node(jk(l), title, kind.capitalize(), status, E.get(g), [jk(b) for b in bl], ['needs-decision'] if dec else [], JB.format(b=jk('A'))))
nodes.append(node('ACM-50', 'A piece of the index', 'Subtask', st('new', 'To Do'), None, [], [], '<p>An <strong>HTML</strong> body.</p><ul><li>one</li><li>two</li></ul>'))
nodes[-1]['fields']['parent'] = {'key': jk('A'), 'fields': {'summary': 'Build the index', 'issuetype': {'name': 'Story'}}}
half = len(nodes) // 2
(H / 'jira-1.json').write_text(json.dumps({'issues': {'nodes': nodes[:half], 'pageInfo': {'hasNextPage': True}}}, indent=1))
(H / 'jira-2.json').write_text(json.dumps({'issues': {'nodes': nodes[half:], 'pageInfo': {'hasNextPage': False}}}, indent=1))
