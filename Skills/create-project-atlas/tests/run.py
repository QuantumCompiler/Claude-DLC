"""The skill's own tests: build the made-up project both ways and check the page. No network.
Usage: python3 tests/run.py   (exit code 0 when everything passes)"""
import json, pathlib, re, subprocess, sys, tempfile
K = pathlib.Path(__file__).resolve().parent.parent; F = K / 'tests/fixtures'; B = K / 'assets/atlas/build.py'
tmp = pathlib.Path(tempfile.mkdtemp()); fails = []
def build(name, cfg, *extra):
    """The documents name tickets as KEY-A, KEY-B...: write them with this tracker's own keys first."""
    key = (lambda m: '#' + str(ord(m.group(1)) - 64)) if cfg['source']['kind'] == 'github' else (lambda m: 'ACM-' + str(ord(m.group(1)) - 64))
    root = tmp / name; (root / 'docs').mkdir(parents=True, exist_ok=True)
    for d in (F / 'docs').iterdir(): (root / 'docs' / d.name).write_text(re.sub(r'KEY-([A-Z])', key, d.read_text()))
    c = tmp / f'{name}.json'; c.write_text(json.dumps(cfg)); out = tmp / f'{name}.html'
    r = subprocess.run([sys.executable, str(B), '--config', str(c), '--root', str(root), '--out', str(out), *extra], capture_output=True, text=True)
    return r, (out.read_text() if out.exists() else '')
def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok: fails.append(name)
base = {'project': 'Acme', 'docs': {'dir': 'docs'}, 'links': {'blob_base': 'https://example.test/blob/main/'}}

r, h = build('github', {**base, 'source': {'kind': 'github', 'repo': 'acme/acme'}}, '--model', str(F / 'github.model.json'))
check('github: the build passes its own checks', r.returncode == 0 and 'checks passed' in r.stdout)
check('github: the page follows its own #links, so viewers that catch link clicks (VS Code) still navigate', "addEventListener('click'" in h and 'route(id)' in h and "addEventListener('popstate',route)" in h)
check('github: six pages (home and five sections)', len(re.findall(r'<section class="page"', h)) == 6)
check('github: every ticket has one card', all(h.count(f'id="issue-{n}"') == 1 for n in (1, 2, 3, 4, 13, 14, 26)))
check('github: a ticket named by two roadmap items is drawn once, then referenced', h.count('class="seen"') == 1)
check('github: states', all(x in h for x in ('pill prog">In progress', 'pill blocked">Blocked', 'pill decide">Needs a decision', 'pill ready">Ready', 'pill done">Closed')))
check('github: the goal comes from the spec, without its dated note', 'Acme finds anything a person owns' in h and 'Set 2026-01-02' not in h)
check('github: a release before the one being built, with no ticket, is history', 'id="history-v0-1-0"' in h and 'id="future-v0-1-0"' not in h)
check('github: the release being built is Current, the next is Planned', '<section class="page" id="current"' in h and h.index('id="release-v0-2-0"') < h.index('<section class="page" id="planned"') < h.index('id="release-v0-3-0"'))
check('github: closed maintenance sits under the branch that shipped it, with its record', 'id="maintenance-fixes"' in h and 'What shipped' in h)
check('github: a record with no ticket sits under its merged branch', 'id="shipped-prototype"' in h and 'The first prototype' in h)
check('github: an open ticket with no release is shown', 'An orphan with no release' in h and 'id="current-no-release"' in h)
check('github: callout, table, nested list and task boxes are rendered', all(x in h for x in ('class="callout note"', '<table>', '<ul><li>nested</li></ul>', 'class="box done"')))
check('github: a relative link goes to the code host, a fragment link is plain text', 'https://example.test/blob/main/docs/SPEC.md#sharing' in h and 'href="#later"' not in h)
check('github: a way home on every section page', h.count('class="home" href="#home"') == 10)
check('github: no markdown left in the cards', not re.search(r'\*\*[A-Za-z]', re.sub(r'<pre>.*?</pre>', '', h, flags=re.S)))

r, j = build('jira', {**base, 'source': {'kind': 'jira'}, 'theme': 'light'}, '--tickets', str(F / 'jira-1.json'), str(F / 'jira-2.json'))
check('jira: the build passes its own checks', r.returncode == 0 and 'checks passed' in r.stdout)
check('jira: every ticket has one card, epics have none', all(j.count(f'id="issue-acm-{n}"') == 1 for n in (1, 2, 3, 4, 13, 14, 26, 50)) and 'id="issue-acm-100"' not in j)
check('jira: a subtask takes its parent story\'s release', j.index('id="release-v0-2-0"') < j.index('id="issue-acm-50"') < j.index('<section class="page" id="planned"'))
check('jira: panel headings become coloured callouts', 'class="callout note"><h3>Description' in j and 'class="callout tip"><h3>Acceptance criteria' in j and 'class="callout imp"><h3>Notes' in j)
check('jira: a browse link and a bare key both point at the card', j.count('<a class="ref" href="#issue-acm-1">ACM-1</a>') >= 2)
check('jira: words that only look like keys stay words', 'UTF-8 and SHA-256 are not tickets' in j)
check('jira: an HTML body is read', '<strong>HTML</strong> body' in j and '<li>one</li>' in j)
check('jira: in progress comes from the status, blocked from a Blocks link', 'pill prog">In progress' in j and 'Blocked by <a class="chip" href="#issue-acm-1">' in j)
check('jira: the roadmap\'s features hold their tickets, and a closed one has its record', j.index('Full-text search') < j.index('id="issue-acm-1"') and 'What shipped' in j)
check('jira: the light theme is applied', 'color-scheme:light' in j)
check('jira: the page names its authority', 'Jira is the authority on every ticket' in j)

r, _ = build('nojira', {**base, 'source': {'kind': 'jira'}})
check('a Jira source with no saved results stops with the reason', r.returncode != 0 and 'saved search results' in (r.stderr + r.stdout))
print(f'\n{len(fails)} failed' if fails else '\nall passed'); sys.exit(1 if fails else 0)
