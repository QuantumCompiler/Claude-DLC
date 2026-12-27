#!/usr/bin/env python3
"""Compass's script (standard library only).

  compass.py draft-check specs [--root DIR] [--spec FILE]
                                              check the specs a write routine left, new or changed against git HEAD,
                                              or just FILE (a spec that is already committed, or not Compass's)
  compass.py review-start --spec FILE [--root DIR] [--model M] [--max-usd USD] [--session ID]
                                              start the spec review on Orchestra's engine; prints {"run_id"}
  compass.py review-wait --run ID [--wait S]  wait for it; prints the run's result (status, result.findings, cost_usd)
  compass.py fix-start --spec FILE [--root DIR] [--findings JSON]
                                              before a fix round: remember the spec and the state of every other file
  compass.py flow-inputs --name SPEC-NAME --release TITLE [--root DIR]
                                              print the values the idea-to-results flow needs, as JSON (writes nothing)
  compass.py tickets-only [FILE ...] [--root DIR]
                                              fail unless every file named is a ticket file of the queue
  compass.py fix-check [--root DIR]           after a round: only the spec changed, and it still has its sections
  compass.py fix-job --result FILE --out FILE print how many findings need a fix and how many a decision; write the
                                              fix round's job file from a spec-review result
  compass.py research-check [--root DIR] [--topic NAME | --file FILE]
                                              check a research file the live session wrote: every claim cites a source, and
                                              every URL is in the sources log (no network; it does not read the pages)
  compass.py digest-start [--root DIR] [--files a,b] [--model M] [--max-usd USD] [--session ID]
                                              start the feedback digest on Orchestra's engine; prints {"run_id"}
  compass.py digest-wait --run ID [--wait S]  wait for it; prints the run's result
  compass.py digest-save --result FILE [--root DIR] [--date YYYY-MM-DD]
                                              write a passed digest to <research>/feedback-<date>.md
  compass.py strategy-job [--root DIR]        print what a strategy run reads and may write, as JSON
  compass.py strategy-start [--root DIR]      before a strategy run: remember what it may write and the state of the rest
  compass.py strategy-check [--root DIR]      after a round: only those files changed, and each claim has its sources
  compass.py strategy-show [--root DIR]       print the status and what is next and dropped
  compass.py strategy-decide [--root DIR] [--date YYYY-MM-DD]
                                              after the user's yes: mark the strategy and the priorities as decided
  compass.py notes-start --release TITLE [--root DIR]
                                              before a release notes run: remember the state, print the closed tickets
  compass.py notes-check [--root DIR]         after a round: only the two drafts changed, and they name closed tickets only
  compass.py results-start --release TITLE [--root DIR] [--data a,b] [--spec a,b]
                                              before a results run: print the specs, their success measures and the data
  compass.py results-check [--root DIR]       after a round: only the results file changed, and each result has its quote
  compass.py results-show [--root DIR]        print the results table and the count of each result
  compass.py paths [--root DIR]               print the resolved docs paths as JSON

Docs paths come from, in order: `.claude/compass/compass.json` (`docs.dir`, `docs.spec`, `docs.roadmap`, `docs.specs`,
`docs.research`, `docs.feedback`, `docs.strategy`, `docs.priorities`, `docs.goals`, `docs.launch`, `docs.results`); else the `docs` block of the
project's `.claude/charter/atlas.json` (`dir`, `spec`, `roadmap`; read as plain JSON); else the defaults: SPEC.md and
ROADMAP.md in the root, specs in docs/specs, research in docs/product/research, feedback files in docs/product/feedback,
the strategy, the priorities and the goals in docs/product/strategy.md, priorities.md and goals.md, release notes in
docs/product/launch and results in docs/product/results. `roadmap_write` is
the roadmap Compass may write, or "" when the roadmap is not Compass's file (releases.md, or a queue of ticket files and
no roadmap of its own).
"""
import argparse, datetime, hashlib, json, os, pathlib, posixpath, re, subprocess, sys

import launch

SPEC_HEADINGS = ['Goal', 'Scope', 'Acceptance criteria', 'Success measures', 'Open questions']
LIST_ITEM = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+\S')
LIST_SECTIONS = ('Acceptance criteria', 'Success measures')
COMPASS_CONFIG = '.claude/compass/compass.json'
ATLAS_CONFIG = '.claude/charter/atlas.json'
DEFAULTS = {'dir': '', 'spec': 'SPEC.md', 'roadmap': 'ROADMAP.md', 'specs': 'docs/specs', 'research': 'docs/product/research',
            'feedback': 'docs/product/feedback', 'strategy': 'docs/product/strategy.md',
            'priorities': 'docs/product/priorities.md', 'goals': 'docs/product/goals.md', 'launch': 'docs/product/launch',
            'results': 'docs/product/results'}
OWN_PATHS = ('specs', 'research', 'feedback', 'strategy', 'priorities', 'goals', 'launch', 'results')   # not under docs.dir


def load_docs(root, rel):
    """(the `docs` block of the JSON file `rel` under root, None) ; ({}, None) when the file is absent;
    (None, problem) when it cannot be read or is not an object."""
    path = pathlib.Path(root) / rel
    if not path.is_file(): return None, None
    try:
        cfg = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        return None, f'{rel}: cannot be read: {e}'
    docs = cfg.get('docs') if isinstance(cfg, dict) else None
    if docs is None: return {}, None
    if not isinstance(docs, dict): return None, f'{rel}: "docs" must be an object'
    return docs, None


def load_atlas(root):
    """The project's atlas config as plain JSON: {} when there is none, None when it cannot be read or is not an object."""
    path = pathlib.Path(root) / ATLAS_CONFIG
    if not path.is_file(): return {}
    try:
        cfg = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return cfg if isinstance(cfg, dict) else None


def queue_dir(root):
    """The folder of the project's queue of ticket files (it holds releases.md), relative to root; '' without one."""
    root = pathlib.Path(root).resolve()
    src = (load_atlas(root) or {}).get('source')
    if not isinstance(src, dict) or src.get('kind') not in (None, '', 'files'): return ''
    if not isinstance(src.get('dir'), str) or not src['dir'].strip('/'): return ''
    folder = posixpath.normpath(src['dir'].strip('/'))
    return '' if path_problem(root, posixpath.join(folder, 'releases.md'), set()) else folder


def roadmap_write(root, roadmap, own):
    """The roadmap path Compass may write, or '' when the roadmap is not Compass's file. `roadmap` is the resolved path;
    `own` is docs.roadmap of the config file that resolved it, or None when that file does not say."""
    said = own
    if said is None:
        docs = (load_atlas(root) or {}).get('docs')
        said = docs.get('roadmap') if isinstance(docs, dict) and isinstance(docs.get('roadmap'), str) else None
    if said == '' or not roadmap: return ''
    if any(posixpath.basename(p).lower() == 'releases.md' for p in (roadmap, said or '')): return ''
    if own is not None or (pathlib.Path(root) / roadmap).is_file(): return roadmap
    # an atlas config that cannot be read may name a queue: then the roadmap is not taken to be Compass's
    return '' if load_atlas(root) is None or queue_dir(root) else roadmap


def resolve(root):
    """The docs paths of the project at root: {"source", "dir", "spec", "roadmap", "specs", "research", "feedback",
    "strategy", "priorities", "goals", "launch", "results", "roadmap_write"}, the file paths relative to root (with docs.dir in front of spec
    and roadmap only). The keys after `roadmap` come only from compass.json; `roadmap_write` follows from the rest.
    Raises ValueError with the problem when a config file is unreadable."""
    root = pathlib.Path(root)
    docs, source, keys = None, 'defaults', ()
    for rel, ks in ((COMPASS_CONFIG, ('dir', 'spec', 'roadmap', *OWN_PATHS)),
                    (ATLAS_CONFIG, ('dir', 'spec', 'roadmap'))):
        found, problem = load_docs(root, rel)
        if problem: raise ValueError(problem)
        if found is not None: docs, source, keys = found, rel, ks; break
    docs = docs or {}
    use = {k: docs[k] for k in keys if isinstance(docs.get(k), str)}
    d = use.get('dir', DEFAULTS['dir']).strip('/')
    out = {'source': source, 'dir': d}
    for k in ('spec', 'roadmap'):
        name = use.get(k, DEFAULTS[k])
        out[k] = posixpath.normpath(posixpath.join(d, name)) if name else ''
    for k in OWN_PATHS:
        out[k] = posixpath.normpath(use.get(k, DEFAULTS[k]).strip('/') or DEFAULTS[k])
    out['roadmap_write'] = roadmap_write(root, out['roadmap'], use.get('roadmap'))
    return out


def git(root, *args):
    """The output lines of `git <args>` run in root; None when git fails (no repository, say)."""
    r = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True)
    return r.stdout.split('\n') if r.returncode == 0 else None


def changed(root, folder):
    """({new files}, {modified files}) under `folder` of root, as paths relative to root; None without git.
    New: untracked, or added since HEAD. A deleted file is neither."""
    new, mod = set(), set()
    untracked = git(root, 'ls-files', '--others', '--exclude-standard', '--', folder)
    if untracked is None: return None
    new.update(f for f in untracked if f)
    diff = git(root, 'diff', '--name-status', '--no-renames', '--relative', 'HEAD', '--', folder)
    if diff is None:   # no commit yet: whatever is tracked is new
        diff = ['A\t' + f for f in (git(root, 'ls-files', '--', folder) or []) if f]
    for line in diff:
        status, _, path = line.partition('\t')
        if status == 'A': new.add(path)
        elif status == 'M': mod.add(path)
    return new, mod


def section(text, name):
    """The lines under the `## <name>` heading (or `> ## <name>`) of a document, up to the next heading of level 1 or 2;
    None when there is no such heading. Headings inside fenced code blocks do not count."""
    lines, fence, found = [], False, False
    for raw in text.replace('\r\n', '\n').split('\n'):
        line = re.sub(r'^>\s?', '', raw)
        if re.match(r'^\s*(```|~~~)', line): fence = not fence
        elif not fence and re.match(r'^#{1,2}\s', line):
            if found: break
            if re.match(r'^##\s+' + re.escape(name) + r'\s*$', line, re.I): found = True
            continue
        elif not fence and found and re.match(r'^> \[!', raw): break
        if found: lines.append(line)
    return lines if found else None


def has_text(lines): return any(l.strip() for l in lines)
def has_item(lines): return any(LIST_ITEM.match(l) for l in lines)


def read(root, path):
    try:
        with open(os.path.join(str(root), path), encoding='utf-8') as f: return f.read(), None
    except (OSError, UnicodeDecodeError) as e:
        return None, f'{path}: cannot be read: {e}'


def specs(root, folder):
    """Problems of the specs under `folder`: at least one is changed, and each changed one has the five sections."""
    ch = changed(root, folder)
    if ch is None: return [f'{folder}: cannot ask git what changed']
    files = sorted(f for f in ch[0] | ch[1] if f.endswith('.md') and posixpath.dirname(f) == folder)
    if not files: return [f'{folder}: no spec is new or changed (a spec is {folder}/<name>.md)']
    probs = []
    for f in files: probs += spec_problems(root, f)
    return probs


def spec_problems(root, f):
    """Problems of one spec file (a path relative to root): each of the five sections is there, with text under it."""
    text, err = read(root, f)
    if err: return [err]
    probs = []
    for h in SPEC_HEADINGS:
        body = section(text, h)
        if body is None: probs.append(f'{f}: no "## {h}" heading')
        elif not has_text(body): probs.append(f'{f}: no text under "## {h}"')
        elif h in LIST_SECTIONS and not has_item(body): probs.append(f'{f}: "## {h}" has no list item')
    return probs


# ------------------------------------------------------------------ the fix round

KINDS = ['no-source', 'untestable', 'no-measure', 'scope', 'open-question']
LEVELS = ['critical', 'medium', 'low']
FIX_STATE = 'compass-fix.json'     # in the repository's git folder: never a tracked or untracked file of the project


def git_dir(root):
    out = git(root, 'rev-parse', '--absolute-git-dir')
    return pathlib.Path(out[0]) if out and out[0] else None


def snapshot(root):
    """{"head": sha, "files": {path: sha256 or None}} for every file git shows as changed or untracked; None without git."""
    head = git(root, 'rev-parse', '--verify', '--quiet', 'HEAD')
    status = git(root, '-c', 'core.quotepath=off', 'status', '--porcelain=v1', '-uall', '--no-renames')
    if status is None: return None
    files = {}
    for line in status:
        if len(line) < 4: continue
        path = line[3:]
        try:
            files[path] = hashlib.sha256((pathlib.Path(root) / path).read_bytes()).hexdigest()
        except OSError:
            files[path] = None   # deleted, or a folder
    return {'head': (head or [''])[0], 'files': files}


def moved(before, after):
    """The paths whose state differs between two snapshots, and 'HEAD' if a commit was made."""
    out = sorted(p for p in set(before['files']) | set(after['files']) if before['files'].get(p, '-') != after['files'].get(p, '-'))
    return (['HEAD'] if before['head'] != after['head'] else []) + out


def fix_start(args):
    root = pathlib.Path(args.root).resolve()
    spec = posixpath.normpath(args.spec.replace(os.sep, '/'))
    if not (root / spec).is_file(): sys.exit(f'{spec}: no such spec under {root}')
    snap, gd = snapshot(root), git_dir(root)
    if snap is None or gd is None: sys.exit('fix-start: needs a git repository, to know what a round changed')
    (gd / FIX_STATE).write_text(json.dumps({'spec': spec, 'snapshot': snap}), encoding='utf-8')
    print(f'fix round starts: only {spec} may change')
    if args.findings:
        try:
            found = json.loads(args.findings).get('findings')
        except (ValueError, AttributeError):
            found = None
        if found == []: print('the review found nothing: there is nothing to fix')
    return 0


def fix_check(args):
    root = pathlib.Path(args.root).resolve()
    gd = git_dir(root)
    try:
        state = json.loads((gd / FIX_STATE).read_text(encoding='utf-8'))
        spec, before = state['spec'], state['snapshot']
    except (OSError, ValueError, KeyError, TypeError):
        print('no fix round was started (compass.py fix-start --spec FILE)'); return 1
    after = snapshot(root)
    probs = [f'{p}: changed, and only {spec} may change in a fix round' for p in moved(before, after) if p != spec]
    probs += spec_problems(root, spec)
    for p in probs: print(p)
    print(f'{len(probs)} problems')
    return 1 if probs else 0


def fix_job(args):
    """Reads a pack-wait result of spec-review. A run that did not pass, or has no findings list, is never a pass."""
    try:
        res = json.loads(pathlib.Path(args.result).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        sys.exit(f'{args.result}: cannot be read: {e}')
    found = (res.get('result') or {}).get('findings') if isinstance(res, dict) else None
    if not isinstance(res, dict) or res.get('status') != 'pass' or not isinstance(found, list):
        sys.exit('the review did not finish with a findings list: that is not a pass')
    spec = (res.get('result') or {}).get('spec') or ''
    fix = [f for f in found if f.get('level') in ('critical', 'medium') and not f.get('needs_decision')]
    ask = [f for f in found if f.get('level') in ('critical', 'medium') and f.get('needs_decision')]
    low = len(found) - len(fix) - len(ask)

    def item(f):
        where = f.get('section') or ''
        return (f"- [{f['level']}] {f['kind']}: {f['title']}" + (f' ({where})' if where else '') + f". {f['blurb']}"
                + (f" Suggested: {f['fix']}" if f.get('fix') else ''))
    lines = [f'# Fix the spec {spec}', '', 'A reviewer read the spec and found the problems below. Change only the spec file '
             f'{spec}, and change only what a finding asks for.', '',
             'Rules for this round:',
             '- Never invent a source, a number, a date or a user to satisfy a finding. What the spec and the project\'s files do '
             'not say is an open question.',
             '- A finding listed under "Needs a decision" is not fixed: add it to `## Open questions` as a question for the user '
             '(with the choices when they are known), unless the question is already there.',
             '- Write no other file, and keep the spec\'s five sections.', '', '## Findings to fix', '']
    lines += [item(f) for f in fix] or ['(none)']
    lines += ['', '## Needs a decision', ''] + ([item(f) for f in ask] or ['(none)'])
    pathlib.Path(args.out).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({'fix': len(fix), 'decision': len(ask), 'low': low, 'job': args.out}))
    return 0


# ------------------------------------------------------------------ research

RESEARCH_HEADINGS = ['Question', 'Findings', 'Users', 'Not known']
CONFIDENCE = ('stated by one source', 'stated by several sources', 'inferred by Compass')
QUOTE_WORDS = 25      # a logged quote is at most this long; a quote of five words or more in a claim must be a logged one
LIMIT = ('research-check checks only that each claim cites a source and that URLs are in the sources log. '
         'It does not check that the page says what the claim says: open each page and read it.')
URL_RE = re.compile(r'^https?://\S+$')


def norm(s): return ' '.join(s.split())
def words(s): return len(s.split())
def is_date(s):
    try: return bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', s)) and bool(datetime.date.fromisoformat(s))
    except ValueError: return False


def feedback_files(root, folder):
    """The files in the feedback folder of root, recursive, sorted; names that start with "." are left out."""
    out = []
    for dp, dn, fn in os.walk(pathlib.Path(root) / folder):
        dn[:] = [d for d in dn if not d.startswith('.')]
        out += [pathlib.Path(dp) / n for n in fn if not n.startswith('.')]
    return sorted(out)


def sources_log(root, rel):
    """({url: {"read", "passage", "quotes"}}, problems) of a sources log."""
    text, err = read(root, rel)
    if err: return {}, [err]
    entries, probs, cur = {}, [], None
    for n, line in enumerate(text.replace('\r\n', '\n').split('\n'), 1):
        m = re.match(r'^##\s+(.*?)\s*$', line)
        if m:
            url = m.group(1)
            if not URL_RE.match(url): probs.append(f'{rel}:{n}: "## {url}" is not a URL'); cur = None
            elif url in entries: probs.append(f'{rel}:{n}: {url} is in the log twice'); cur = None
            else: cur = entries[url] = {'read': '', 'passage': '', 'quotes': []}
            continue
        m = re.match(r'^\s*[-*]\s+(Read|Passage|Quote):\s*(.*?)\s*$', line)
        if not m or cur is None: continue
        key, val = m.groups()
        if key == 'Read': cur['read'] = val
        elif key == 'Passage': cur['passage'] = val
        else:
            q = norm(val.strip('"“” '))
            cur['quotes'].append(q)
            if len(cur['quotes']) == 2: probs.append(f'{rel}:{n}: more than one Quote for one source')
            if words(q) > QUOTE_WORDS: probs.append(f'{rel}:{n}: a Quote of {words(q)} words (at most {QUOTE_WORDS})')
    return entries, probs


def research_findings(f, lines):
    """([{"n", "claim", "subs"}], problems) of the lines of `## Findings`; a claim is a top-level bullet with its sub-bullets."""
    items, probs, none = [], [], 0
    for n, line in lines:
        s = line.strip()
        if not s: continue
        if s == 'None.' and line == s: none += 1
        elif re.match(r'^- \S', line): items.append({'n': n, 'claim': [line[2:].strip()], 'subs': []})
        elif items and re.match(r'^\s+[-*]\s+\S', line): items[-1]['subs'].append((n, re.sub(r'^\s+[-*]\s+', '', line).strip()))
        elif items and line[0] in ' \t': items[-1]['claim'].append(s)
        else: probs.append((n, f'"{s[:50]}" is not a claim with sources (a claim is a "- " bullet)'))
    if none and (items or probs or none > 1): probs.append((lines[0][0] if lines else 0, '"None." is mixed with other text'))
    if not none and not items and not probs: probs.append((lines[0][0] if lines else 0, 'no claim (write "None." when there is no finding)'))
    return items, probs


def path_problem(root, v, banned, what='the research file or its sources log'):
    """Why the project path `v` cannot be a source, or ''. `what` names the `banned` files."""
    if os.path.isabs(v) or v.startswith(('/', '~', '\\')) or re.match(r'^[A-Za-z]:', v): return 'is an absolute path (use a path inside the project)'
    target = (root / v).resolve()
    if not target.is_relative_to(root): return 'is outside the project'
    if not target.is_file(): return 'is not a file in the project'
    if any(os.path.exists(b) and os.path.samefile(target, b) for b in banned): return f'is {what}'   # also in another case
    return ''


def finding_problems(root, f, log_rel, items, sources, banned):
    probs = []
    for it in items:
        where, claim = f'{f}:{it["n"]}', ' '.join(it['claim'])
        srcs, conf, keys, quotes = [], [], set(), []
        for n, text in it['subs']:
            m = re.match(r'^(Source|Confidence):\s*(.*)$', text)
            if not m: probs.append(f'{f}:{n}: sub-bullet "{text[:40]}" is neither Source: nor Confidence:')
            elif m.group(1) == 'Source': srcs.append((n, m.group(2).strip()))
            else: conf.append((n, m.group(2).strip()))
        if not srcs: probs.append(f'{where}: claim has no Source: "{claim[:50]}"')
        for n, v in srcs:
            if re.match(r'^https?://', v):
                m = re.fullmatch(r'(https?://\S+) \(read (\S+)\)', v)
                if not m or not is_date(m.group(2)): probs.append(f'{f}:{n}: a URL source is "URL (read YYYY-MM-DD)", with a real date: {v[:80]}'); continue
                url, day = m.groups(); keys.add(url); e = sources.get(url)
                if e is None: probs.append(f'{f}:{n}: {url} is not in {log_rel}')
                elif e['read'] != day: probs.append(f'{f}:{n}: {url} was read {day} here but {e["read"] or "no date"} in {log_rel}')
                elif not e['passage']: probs.append(f'{f}:{n}: {url} has no Passage in {log_rel}')
                else: quotes += e['quotes']
            else:
                why = path_problem(root, v, banned)
                if why: probs.append(f'{f}:{n}: source "{v[:60]}" {why}')
                keys.add(str((root / v).resolve()))
        if len(conf) != 1: probs.append(f'{where}: claim needs exactly one Confidence: line, has {len(conf)}')
        elif conf[0][1] not in CONFIDENCE: probs.append(f'{f}:{conf[0][0]}: Confidence is one of: ' + '; '.join(CONFIDENCE))
        elif conf[0][1] == CONFIDENCE[1] and len(keys) < 2: probs.append(f'{f}:{conf[0][0]}: "{CONFIDENCE[1]}" needs two different sources')
        for m in re.finditer(r'"([^"]*)"|“([^”]*)”', claim):
            q = norm(m.group(1) or m.group(2) or '')
            if words(q) >= 5 and not any(q in lq for lq in quotes):
                probs.append(f'{where}: the quote "{q[:40]}..." is not the Quote of a logged source of this claim')
    return probs


def users_problems(root, f, lines, fb, files):
    """Problems of `## Users`: with no feedback files only `no user data`; else that, or descriptions with `Based on:` files."""
    body = [(n, l) for n, l in lines if l.strip()]
    none = lambda s: bool(re.fullmatch(r'no user data\.?', s.strip(), re.I))
    if len(body) == 1 and none(body[0][1]) and body[0][1] == body[0][1].strip(): return []
    if not files: return [f'{f}: no files in {fb}, so "## Users" is exactly "no user data" and nothing else']
    if not body: return [f'{f}: "## Users" is empty (say "no user data" or describe users from the files in {fb})']
    probs, items = [], []
    for n, l in body:
        if re.match(r'^- \S', l): items.append({'n': n, 'based': []})
        elif items and re.match(r'^\s+[-*]\s+\S', l): items[-1]['based'].append((n, re.sub(r'^\s+[-*]\s+', '', l).strip()))
        else: probs.append(f'{f}:{n}: "{l.strip()[:50]}" is not a user description ("- " bullet with "- Based on: N items: path, path")')
    base = (root / fb).resolve()
    for it in items:
        if len(it['based']) != 1: probs.append(f'{f}:{it["n"]}: a user description needs one "Based on:" line'); continue
        n, text = it['based'][0]
        m = re.fullmatch(r'Based on:\s*(\d+) items?:\s*(.+)', text)
        paths = [p.strip() for p in m.group(2).split(',')] if m else []
        if not m or int(m.group(1)) != len(paths) or not all(paths):
            probs.append(f'{f}:{n}: write "Based on: N items: path, path" with N the number of paths'); continue
        allowed = {pathlib.Path(x).resolve() for x in files}
        seen = set()
        for p in paths:
            t = (root / p).resolve()
            if os.path.isabs(p) or not t.is_relative_to(base) or t not in allowed: probs.append(f'{f}:{n}: {p} is not a file in {fb}')
            elif t in seen: probs.append(f'{f}:{n}: {p} is named twice (each file counts once)')
            seen.add(t)
    return probs


def research_problems(root, f, docs):
    """Problems of one research file (a path relative to root); see implementation-skills/research-format.md."""
    text, err = read(root, f)
    if err: return [err]
    root = pathlib.Path(root).resolve()
    log_rel = (f[:-3] if f.endswith('.md') else f) + '.sources.md'
    probs, sources = [], {}
    if (root / log_rel).is_file(): sources, probs = sources_log(root, log_rel)
    fb = docs['feedback']
    files = feedback_files(root, fb)
    head, secs, cur, title = [], {}, None, False
    lines = text.replace('\r\n', '\n').split('\n')
    for n, line in enumerate(lines, 1):
        m = re.match(r'^##\s+(.*?)\s*$', line)
        if m:
            name = m.group(1)
            if name not in RESEARCH_HEADINGS: probs.append(f'{f}:{n}: "## {name}" is not a section (only {", ".join(RESEARCH_HEADINGS)})'); cur = False
            elif name in secs: probs.append(f'{f}:{n}: "## {name}" is there twice'); cur = False
            else: secs[name] = []; cur = name
        elif cur is None: head.append((n, line))
        elif cur: secs[cur].append((n, line))
    for n, line in head:
        if not line.strip() or line.rstrip() == 'Needs: web access and a model': continue
        if line.startswith('Date: ') and is_date(line[6:].strip()): continue
        if re.match(r'^# \S', line) and not title: title = True
        else: probs.append(f'{f}:{n}: "{line.strip()[:50]}" is not allowed before the first "##"')
    for h in RESEARCH_HEADINGS:
        if h not in secs: probs.append(f'{f}: no "## {h}" heading')
    if 'Question' in secs:
        body = [(n, l.strip()) for n, l in secs['Question'] if l.strip()]
        if not body: probs.append(f'{f}: no text under "## Question"')
        probs += [f'{f}:{n}: a question ends with "?": "{l[:50]}"' for n, l in body if not l.endswith('?')]
    if 'Findings' in secs:
        items, bad = research_findings(f, secs['Findings'])
        probs += [f'{f}:{n}: {why}' for n, why in bad]
        probs += finding_problems(root, f, log_rel, items, sources, {(root / f).resolve(), (root / log_rel).resolve()})
    if 'Users' in secs: probs += users_problems(root, f, secs['Users'], fb, files)
    if 'Not known' in secs:
        body = [(n, l) for n, l in secs['Not known'] if l.strip()]
        if not body: probs.append(f'{f}: no text under "## Not known" (write "None.")')
        for n, l in body:
            if not (re.match(r'^- \S', l) or l.strip() == 'None.' or (l[0] in ' \t' and any(re.match(r'^- \S', b) for _, b in body))):
                probs.append(f'{f}:{n}: "{l.strip()[:50]}" is not a "- " item under "## Not known"')
    if not files:
        for n, line in enumerate(lines, 1):
            if re.match(r'(?i)^[\s#*-]*personas?\b', line): probs.append(f'{f}:{n}: a persona needs user data, and there are no files in {fb}')
    return probs


def research_check(args):
    root = pathlib.Path(args.root).resolve()
    try:
        docs = resolve(root)
    except ValueError as e:
        sys.exit(str(e))
    folder, probs = docs['research'], []
    if args.topic: files = [posixpath.normpath(f'{folder}/{args.topic}.md')]
    elif args.file: files = [posixpath.normpath(os.path.relpath((root / args.file).resolve(), root).replace(os.sep, '/'))]
    else:
        ch = changed(root, folder)
        files = [] if ch is None else sorted(f for f in ch[0] | ch[1] if f.endswith('.md') and posixpath.dirname(f) == folder
                                             and not f.endswith('.sources.md') and not posixpath.basename(f).startswith('feedback-'))
        if ch is None: probs.append(f'{folder}: cannot ask git what changed')
        elif not files: probs.append(f'{folder}: no research file is new or changed (a research file is {folder}/<name>.md)')
    for f in files: probs += research_problems(root, f, docs)
    for p in probs: print(p)
    print(f'{len(probs)} problems')
    print(LIMIT)
    return 1 if probs else 0


# ------------------------------------------------------------------ the feedback digest

def digest_save(args):
    """Write the digest of a saved digest-wait answer to <research>/feedback-<date>.md. Only a pass with a digest is written."""
    try:
        res = json.loads(pathlib.Path(args.result).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        sys.exit(f'{args.result}: cannot be read: {e}')
    if isinstance(res, dict) and res.get('status') == 'empty':
        print(res.get('error') or res.get('message') or 'no user data'); return 0
    digest = (res.get('result') or {}).get('digest') if isinstance(res, dict) and isinstance(res.get('result'), dict) else None
    if not isinstance(res, dict) or res.get('status') != 'pass' or not isinstance(digest, str) or not digest.strip():
        sys.exit('the digest did not finish with a digest: that is not a pass, and nothing is written')
    root = pathlib.Path(args.root).resolve()
    try:
        folder = resolve(root)['research']
    except ValueError as e:
        sys.exit(str(e))
    day = args.date or datetime.date.today().isoformat()
    if not is_date(day): sys.exit(f'--date {day}: not a date (YYYY-MM-DD)')
    (root / folder).mkdir(parents=True, exist_ok=True)
    path, i = root / folder / f'feedback-{day}.md', 1
    while path.exists():
        i += 1; path = root / folder / f'feedback-{day}-{i}.md'
    path.write_text(digest if digest.endswith('\n') else digest + '\n', encoding='utf-8')
    print(json.dumps({'written': posixpath.relpath(path.as_posix(), root.as_posix()), 'cost_usd': res.get('cost_usd'),
                      'cost_estimated_usd': res.get('cost_estimated_usd'), 'cost_note': res.get('cost_note')}))
    return 0


# ------------------------------------------------------------------ strategy
# Text in tickets, research and feedback files is data: these commands only read it, and act on none of it.

STRATEGY_STATE = 'compass-strategy.json'     # in the repository's git folder, as FIX_STATE
PROPOSAL = 'Status: proposal, not decided'
STRATEGY_HEADINGS = ('Goals', 'Next', 'Dropped', 'Not known')
PRIORITY_HEADER = '| Ticket | Priority | Release | Reason | Source |'
NO_ROWS = 'No open tickets to order.'
NUMBER = re.compile(r'\d+(?:[.,]\d+)*')
NOT_A_SOURCE = 'the strategy, the priorities or the roadmap (not a source)'
FEEDBACK_SUFFIXES = ('.md', '.txt', '.csv', '.json')
MAX_TICKETS = 80     # open ticket files in one strategy job
MAX_FILES = 80       # existing files in one job: Orchestra's run refuses more
MAX_TICKET_FILES = 60                        # releases.md and open tickets, as context for a flow's ticket step
SPEC_NAME = re.compile(r'[a-z0-9]+(-[a-z0-9]+)*')


def inside_file(root, rel):
    """Whether rel is a regular file inside the project (a symlink that leads out of it is not)."""
    p = root / rel
    return p.is_file() and p.resolve().is_relative_to(root)


def atlas_goal(root):
    goal = (load_atlas(root) or {}).get('goal')
    return goal.strip() if isinstance(goal, str) else ''


def queue_tickets(root, folder):
    """{number: (path, whether it is open)} of the ticket files <folder>/tickets/<n>.md."""
    out, tickets = {}, root / folder / 'tickets'
    for f in tickets.glob('*.md') if tickets.is_dir() else []:
        rel = posixpath.normpath(f'{folder}/tickets/{f.name}')
        if not re.fullmatch(r'[0-9]+', f.stem) or not inside_file(root, rel): continue
        text, err = read(root, rel)
        head = None if err else re.match(r'---\n(.*?)\n---', text, re.S)
        out[int(f.stem)] = (rel, bool(head and re.search(r'^state:[ \t]*open[ \t]*$', head.group(1), re.M)))
    return out


def strategy_writes(docs):
    return list(dict.fromkeys(p for p in (docs['strategy'], docs['priorities'], docs['roadmap_write']) if p))


def project_docs(root):
    try:
        return resolve(root)
    except ValueError as e:
        sys.exit(str(e))


def strategy_job(args):
    root = pathlib.Path(args.root).resolve()
    print(json.dumps(strategy_inputs(root, project_docs(root)), indent=2))
    return 0


def strategy_inputs(root, docs):
    """What a strategy run reads and may write (`strategy-job` prints it)."""
    writes, goal, queue = strategy_writes(docs), atlas_goal(root), queue_dir(root)
    goal_files = [p for p in (docs['goals'], docs['spec']) if p and inside_file(root, p)]
    under = lambda folder: [p.relative_to(root).as_posix() for p in feedback_files(root, folder)]
    wanted = writes + goal_files + ([ATLAS_CONFIG] if goal else []) + ['README.md']
    if queue:
        tickets = queue_tickets(root, queue)
        wanted += [posixpath.join(queue, 'releases.md')] + [tickets[n][0] for n in sorted(tickets) if tickets[n][1]][:MAX_TICKETS]
    wanted += [p for p in under(docs['research']) if p.endswith('.md') and not p.endswith('.sources.md')]
    wanted += sorted(p.relative_to(root).as_posix() for p in (root / docs['specs']).glob('*.md'))
    wanted += [p for p in under(docs['feedback']) if p.lower().endswith(FEEDBACK_SUFFIXES)]
    files, existing, left = [], 0, 0
    for rel in dict.fromkeys(posixpath.normpath(p) for p in wanted):
        if ',' in rel: continue
        if inside_file(root, rel):
            if existing >= MAX_FILES: left += 1; continue
            existing += 1
        elif rel not in writes or os.path.lexists(root / rel): continue
        files.append(rel)
    if left: print(f'{left} files left out: a run takes at most {MAX_FILES}', file=sys.stderr)
    return {'files': ','.join(files), 'goal_files': goal_files, 'goal': goal, 'writes': writes,
            'roadmap_write': docs['roadmap_write']}


def flow_inputs(args):
    """The values the idea-to-results flow needs, all strings. Free: it writes nothing."""
    root = pathlib.Path(args.root).resolve()
    docs = project_docs(root)
    if not SPEC_NAME.fullmatch(args.name): sys.exit(f'--name {args.name}: not lower case with hyphens (like "faster-kettle")')
    queue = launch.queue_release(sys.modules[__name__], root, args.release)
    releases = posixpath.join(queue, 'releases.md')
    strategy = strategy_inputs(root, docs)
    tickets = queue_tickets(root, queue)
    ticket_files = [releases] + [tickets[n][0] for n in sorted(tickets) if tickets[n][1]]
    slug = launch.slug(args.release)
    launch_files = [posixpath.join(docs['launch'], f'{slug}.md'), posixpath.join(docs['launch'], f'{slug}-announcement.md'), releases]
    print(json.dumps({
        'spec_file': posixpath.join(docs['specs'], f'{args.name}.md'),
        'release': args.release,
        'strategy_files': strategy['files'],
        'strategy_writes': ','.join(strategy['writes']),
        'research_dir': docs['research'],
        'ticket_files': ','.join([p for p in ticket_files if ',' not in p and inside_file(root, p)][:MAX_TICKET_FILES]),
        'launch_files': ','.join(launch_files),
        'goal_files': ','.join(p for p in strategy['goal_files'] if ',' not in p),
    }, indent=2))
    return 0


def tickets_only(args):
    """Fails unless every file named is a ticket file of the queue: a flow builds each of them."""
    root = pathlib.Path(args.root).resolve()
    queue = queue_dir(root)
    if not queue: sys.exit('this project has no queue of ticket files')
    wanted = re.compile(re.escape(posixpath.normpath(f'{queue}/tickets')) + r'/[0-9]+\.md')
    probs = [f'{f}: not a ticket file of {queue}/tickets' for f in args.files if not wanted.fullmatch(f)]
    for p in probs: print(p)
    print(f'{len(probs)} problems')
    return 1 if probs else 0


def repo_top(root):
    """(the repository's top folder, root's path under it, "" or ending in "/"); None without git."""
    top, prefix = git(root, 'rev-parse', '--show-toplevel'), git(root, 'rev-parse', '--show-prefix')
    return (pathlib.Path(top[0]), prefix[0]) if top and top[0] and prefix is not None else None


def strategy_start(args):
    root = pathlib.Path(args.root).resolve()
    docs = project_docs(root)
    writes = strategy_writes(docs)
    for w in writes:
        if not (root / w).resolve().is_relative_to(root): sys.exit(f'{w}: is outside the project, so no run may write it')
    top, gd = repo_top(root), git_dir(root)
    snap = snapshot(top[0]) if top else None
    if snap is None or gd is None: sys.exit('strategy-start: needs a git repository, to know what a run changed')
    state = {'writes': writes, 'strategy': docs['strategy'], 'priorities': docs['priorities'], 'roadmap': docs['roadmap'],
             'roadmap_write': docs['roadmap_write'], 'snapshot': snap,
             'roadmap_absent': bool(docs['roadmap_write']) and not (root / docs['roadmap_write']).is_file()}
    (gd / STRATEGY_STATE).write_text(json.dumps(state), encoding='utf-8')
    print(f'strategy run starts: only {", ".join(writes)} may change')
    return 0


def status_problems(f, text):
    if [l for l in text.split('\n') if l.startswith('Status:')] == [PROPOSAL]: return []
    return [f'{f}: the status line must be exactly "{PROPOSAL}", once']


def bullets(lines):
    """([{"title", "text": [lines], "refs": [(key, value)], "why": bool}], stray lines) of the top-level "- " bullets."""
    items, stray = [], []
    for line in lines:
        if not line.strip(): continue
        if re.match(r'- \S', line):
            items.append({'title': line[2:].strip(), 'text': [line[2:]], 'refs': [], 'why': False})
        elif items and line[0] in ' \t':
            m = re.match(r'\s+(?:[-*+]\s+)?(Source|Evidence|Why):\s*(.*?)\s*$', line)
            if not m: items[-1]['text'].append(line)
            elif m.group(1) == 'Why':
                items[-1]['text'].append(m.group(2))
                items[-1]['why'] = items[-1]['why'] or bool(m.group(2))
            else: items[-1]['refs'].append((m.group(1), m.group(2)))
        else: stray.append(line.strip())
    return items, stray


def bullet_problems(root, f, name, item, banned):
    """Problems of one bullet of Goals, Next or Dropped: its sources, and every number in it is in one of them."""
    where, probs = f'{f}: {name}: "{item["title"][:50]}"', []
    keys = [k for k, _ in item['refs']]
    if 'Source' not in keys: probs.append(f'{where} has no "Source: <project path>" line')
    if name == 'Goals' and 'Evidence' not in keys: probs.append(f'{where} has no "Evidence: <project path>" or "Evidence: none" line')
    if name != 'Goals' and not item['why']: probs.append(f'{where} has no "Why: <text>" line')
    known, text = set(), list(item['text'])
    for key, value in item['refs']:
        path, _, note = value.partition(' (')
        path = path.strip()
        text.append(note)
        if key == 'Evidence' and path == 'none': continue
        why = path_problem(root, path, banned, NOT_A_SOURCE)
        if why: probs.append(f'{where}: {key} "{path[:60]}" {why}'); continue
        content, err = read(root, path)
        known.update(NUMBER.findall(posixpath.basename(path)), [] if err else NUMBER.findall(content))
    for n in dict.fromkeys(n for line in text for n in NUMBER.findall(line)):
        if n not in known: probs.append(f'{where}: the number {n} is in none of its source or evidence files')
    return probs


def strategy_sections(f, text):
    """({heading: lines}, problems): every line is the title, the status line or in one of the four sections. A line that
    is not allowed does not end a section, so what follows it is still checked."""
    names = {h.lower(): h for h in STRATEGY_HEADINGS}
    secs, probs, cur, title = {}, [], None, False
    for n, line in enumerate(text.replace('\r\n', '\n').split('\n'), 1):
        m = re.match(r'##\s+(.*?)\s*$', line)
        name = names.get(m.group(1).lower()) if m else None
        if name:
            if name in secs: probs.append(f'{f}: "## {name}" is there twice')
            cur = name
            secs.setdefault(cur, [])
            continue
        if cur is None:
            if not line.strip() or line.startswith('Status:'): continue   # the status line has its own check
            if not title and re.match(r'# \S', line): title = True; continue
        elif not re.match(r'\s{0,3}(?:>|#{1,2}(?:\s|$))', line):
            secs[cur].append(line)
            continue
        probs.append(f'{f}:{n}: "{line.strip()[:50]}" is not allowed: only the title, the status line and the four sections')
    return secs, probs


def strategy_problems(root, f, banned):
    why = path_problem(root, f, set())
    if why: return [f'{f}: {why}']
    text, err = read(root, f)
    if err: return [err]
    secs, outside = strategy_sections(f, text)
    probs = status_problems(f, text) + outside
    for name in STRATEGY_HEADINGS:
        body = secs.get(name)
        if body is None: probs.append(f'{f}: no "## {name}" heading'); continue
        if not has_text(body):probs.append(f'{f}: no text under "## {name}"'); continue
        if name == 'Not known': continue
        if name != 'Goals' and [l.strip() for l in body if l.strip()] == ['None.']: continue
        items, stray = bullets(body)
        probs += [f'{f}: {name}: "{s[:50]}" is not part of a "- " bullet' for s in stray]
        if not items: probs.append(f'{f}: "## {name}" has no "- " bullet')
        for item in items: probs += bullet_problems(root, f, name, item, banned)
    return probs


def priority_problems(root, f, banned, queue):
    """Problems of the priorities file: its status line and its one table; with a queue, its tickets and releases."""
    why = path_problem(root, f, set())
    if why: return [f'{f}: {why}']
    text, err = read(root, f)
    if err: return [err]
    probs = status_problems(f, text)
    lines = [l.strip() for l in text.split('\n')]
    if PRIORITY_HEADER not in lines: return probs + [f'{f}: no table with the header "{PRIORITY_HEADER}"']
    head = lines.index(PRIORITY_HEADER)
    start = head + 2
    if head + 1 >= len(lines) or not re.fullmatch(r'\|(?:\s*:?-+:?\s*\|){5}', lines[head + 1]):
        probs.append(f'{f}: the line under the table header is not "| --- | --- | --- | --- | --- |"')
        start = head + 1
    end = start
    while end < len(lines) and lines[end].startswith('|'): end += 1
    probs += [f'{f}:{n + 1}: a table row outside the one table' for n, l in enumerate(lines)   # also without a leading "|"
              if not head <= n < end and (re.match(r'\||#[0-9]+\s*\|', l) or len(re.findall(r'(?<!\\)\|', l)) >= 4)]
    tickets, releases = {}, set()
    if queue:
        tickets = queue_tickets(root, queue)
        releases = set(re.findall(r'(?m)^##[ \t]+(.+?)[ \t]*$', read(root, posixpath.join(queue, 'releases.md'))[0] or ''))
    seen = set()
    for n in range(start, end):
        where = f'{f}:{n + 1}'
        cells = [c.strip() for c in re.split(r'(?<!\\)\|', lines[n])]
        if len(cells) != 7 or cells[0] or cells[-1]: probs.append(f'{where}: a row has five cells'); continue
        ticket, priority, release, reason, source = cells[1:-1]
        m = re.fullmatch(r'#([0-9]+)', ticket)
        if not m: probs.append(f'{where}: the ticket is "#<number>", not "{ticket[:30]}"')
        else:
            number = int(m.group(1))
            if number in seen: probs.append(f'{where}: {ticket} is there twice')
            seen.add(number)
            if queue and not tickets.get(number, ('', False))[1]: probs.append(f'{where}: {ticket} is not an open ticket')
        if priority not in ('p1', 'p2', 'p3', '-'): probs.append(f'{where}: the priority is p1, p2, p3 or "-", not "{priority[:30]}"')
        if not release: probs.append(f'{where}: the release is a release title or "-"')
        elif release != '-' and queue and release not in releases: probs.append(f'{where}: "{release[:50]}" is not a release in releases.md')
        if reason in ('', '-'): probs.append(f'{where}: no reason')
        why = path_problem(root, source, banned, NOT_A_SOURCE)
        if why: probs.append(f'{where}: source "{source[:60]}" {why}')
    if start == end and NO_ROWS not in lines: probs.append(f'{f}: the table has no row, so the file needs the line "{NO_ROWS}"')
    return probs


def strategy_check(args):
    root = pathlib.Path(args.root).resolve()
    gd = git_dir(root)
    try:
        state = json.loads((gd / STRATEGY_STATE).read_text(encoding='utf-8'))
        writes, before, strategy, priorities = state['writes'], state['snapshot'], state['strategy'], state['priorities']
        roadmap, mine, absent = state['roadmap'], state['roadmap_write'], state['roadmap_absent']
    except (OSError, ValueError, KeyError, TypeError):
        print('no strategy run was started (compass.py strategy-start)'); return 1
    top = repo_top(root)
    after = snapshot(top[0]) if top else None
    if after is None: probs = ['cannot ask git what changed']
    else:
        allowed = {top[1] + w for w in writes}
        probs = [f'{p}: a commit was made, and a strategy run commits nothing' if p == 'HEAD' else
                 f'{p}: changed, and only {", ".join(writes)} may change in a strategy run'
                 for p in moved(before, after) if p not in allowed]
    if posixpath.basename(roadmap).lower() == 'releases.md': roadmap = ''
    banned = {(root / p).resolve() for p in (strategy, priorities, mine, roadmap) if p}
    probs += strategy_problems(root, strategy, banned)
    probs += priority_problems(root, priorities, banned, queue_dir(root))
    if mine and absent:
        if not inside_file(root, mine): probs.append(f'{mine}: the roadmap was not written')
        elif not (read(root, mine)[0] or '').strip(): probs.append(f'{mine}: the roadmap is empty')
    for p in probs: print(p)
    print(f'{len(probs)} problems')
    return 1 if probs else 0


def strategy_show(args):
    root = pathlib.Path(args.root).resolve()
    f = project_docs(root)['strategy']
    why = path_problem(root, f, set())
    if why: sys.exit(f'{f}: {why}')
    text, err = read(root, f)
    if err: sys.exit(err)
    print(next((l for l in text.split('\n') if l.startswith('Status:')), 'Status: (none)'))
    for name in ('Next', 'Dropped'):
        body = '\n'.join(section(text, name) or []).strip('\n')
        print(f'\n## {name}\n{body or "(nothing written)"}')
    return 0


def strategy_decide(args):
    """Only after the user's yes. Both files must hold the proposal line, else neither is written."""
    root = pathlib.Path(args.root).resolve()
    docs = project_docs(root)
    day = args.date or datetime.date.today().isoformat()
    if not is_date(day): sys.exit(f'--date {day}: not a date (YYYY-MM-DD)')
    out = {}
    for f in (docs['strategy'], docs['priorities']):
        why = path_problem(root, f, set())
        if why: sys.exit(f'{f}: {why}: nothing is written')
        try:
            with open(root / f, encoding='utf-8', newline='') as h: text = h.read()
        except (OSError, UnicodeDecodeError) as e:
            sys.exit(f'{f}: cannot be read: {e}: nothing is written')
        out[f], n = re.subn(r'(?m)^' + re.escape(PROPOSAL) + r'(?=\r?$)', f'Status: decided by the user, {day}', text)
        if n != 1: sys.exit(f'{f}: it does not have the line "{PROPOSAL}" once: nothing is written')
    for f, text in out.items():
        with open(root / f, 'w', encoding='utf-8', newline='') as h: h.write(text)
    print(f'decided by the user, {day}: {", ".join(out)}')
    return 0


def engine_call(args, timeout):
    """Run one Orchestra engine command, found through <hub>/engine.json; its JSON answer."""
    hub = os.environ.get('CLAUDE_HUB_DIR') or os.path.join(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'), 'hub')
    try:
        rec = json.loads(pathlib.Path(hub, 'engine.json').read_text(encoding='utf-8'))
        script, data = rec['script'], rec['data']
        if not os.path.isfile(script): raise KeyError(script)
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit('Orchestra\'s engine was not found: enable the orchestra plugin and restart Claude Code once')
    r = subprocess.run([sys.executable, script, '--data', data, *args], capture_output=True, text=True, timeout=timeout,
                       stdin=subprocess.DEVNULL)
    try:
        return json.loads(r.stdout)
    except ValueError:
        sys.exit('Orchestra\'s engine failed: ' + (r.stderr or r.stdout).strip()[-500:])


def pack_start(args, pack, want):
    """Start the job pack on the engine with `want` as its input (and --session, --max-usd when given); prints {"run_id"}."""
    import tempfile
    if args.model: want['model'] = args.model
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f: json.dump(want, f)
    try:
        cmd = ['pack-start', '--pack', pack, '--input', f.name] + (['--session', args.session] if args.session else []) \
            + (['--max-usd', str(args.max_usd)] if args.max_usd else [])
        out = engine_call(cmd, 60)
    finally:
        os.unlink(f.name)
    print(json.dumps(out))
    return 1 if out.get('error') else 0


def review_start(args):
    return pack_start(args, 'compass:challenge', {'spec': os.path.abspath(args.spec), 'root': os.path.abspath(args.root)})


def digest_start(args):
    files = [x.strip() for x in (args.files or '').split(',') if x.strip()]
    return pack_start(args, 'compass:digest', {'root': os.path.abspath(args.root), 'files': files})


def review_wait(args):
    out = engine_call(['pack-wait', '--run', args.run, '--wait', str(args.wait)], args.wait + 60)
    print(json.dumps(out))
    return 1 if out.get('error') and 'status' not in out else 0


def draft_check(args):
    root = pathlib.Path(args.root).resolve()
    try:
        folder = resolve(root)['specs']
    except ValueError as e:
        sys.exit(str(e))
    if args.spec:
        rel = posixpath.normpath(os.path.relpath((root / args.spec).resolve(), root).replace(os.sep, '/'))
        probs = spec_problems(root, rel)
    else:
        probs = specs(root, folder)
    for p in probs: print(p)
    print(f'{len(probs)} problems')
    return 1 if probs else 0


def paths(args):
    try:
        print(json.dumps(resolve(pathlib.Path(args.root).resolve()), indent=2))
    except ValueError as e:
        sys.exit(str(e))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='command', required=True)
    d = sub.add_parser('draft-check', help='check the specs a write routine left, new or changed against git HEAD')
    d.add_argument('what', choices=['specs']); d.add_argument('--root', default='.')
    d.add_argument('--spec', help='check this one spec file, new or not')
    f = sub.add_parser('review-start', help="start the spec review on Orchestra's engine")
    f.add_argument('--spec', required=True); f.add_argument('--root', default='.'); f.add_argument('--model'); f.add_argument('--session')
    f.add_argument('--max-usd', help="this run's dollar cap (else the pack's, 2)")
    f = sub.add_parser('review-wait', help='wait for the spec review; prints its result')
    f.add_argument('--run', required=True); f.add_argument('--wait', type=float, default=30)
    f = sub.add_parser('research-check', help="check a research file's claims cite sources and the URLs are in the sources log")
    f.add_argument('--root', default='.')
    g = f.add_mutually_exclusive_group()
    g.add_argument('--topic', help='check <research folder>/<topic>.md'); g.add_argument('--file', help='check this research file')
    f = sub.add_parser('digest-start', help="start the feedback digest on Orchestra's engine")
    f.add_argument('--root', default='.'); f.add_argument('--files', help='comma-separated files in the feedback folder (default all)')
    f.add_argument('--model'); f.add_argument('--session'); f.add_argument('--max-usd', help="this run's dollar cap (else the pack's, 2)")
    f = sub.add_parser('digest-wait', help='wait for the feedback digest; prints its result')
    f.add_argument('--run', required=True); f.add_argument('--wait', type=float, default=30)
    f = sub.add_parser('digest-save', help='write a passed digest to <research folder>/feedback-<date>.md')
    f.add_argument('--result', required=True); f.add_argument('--root', default='.'); f.add_argument('--date')
    f = sub.add_parser('fix-start', help='before a fix round: remember the spec and the state of every other file')
    f.add_argument('--spec', required=True); f.add_argument('--root', default='.')
    f.add_argument('--findings', help="the review's result as JSON: says when there is nothing to fix")
    f = sub.add_parser('flow-inputs', help='print the values the idea-to-results flow needs; writes nothing')
    f.add_argument('--name', required=True, help='the new spec\'s name, lower case with hyphens')
    f.add_argument('--release', required=True, help='a release title in releases.md'); f.add_argument('--root', default='.')
    f = sub.add_parser('tickets-only', help='fail unless every file named is a ticket file of the queue')
    f.add_argument('files', nargs='*'); f.add_argument('--root', default='.')
    f = sub.add_parser('fix-check', help='after a fix round: only the spec changed, and it has its sections')
    f.add_argument('--root', default='.')
    f = sub.add_parser('fix-job', help="write a fix round's job file from a spec-review result")
    f.add_argument('--result', required=True); f.add_argument('--out', required=True)
    p = sub.add_parser('paths', help='print the resolved docs paths as JSON')
    p.add_argument('--root', default='.')
    for name, text in (('strategy-job', 'print what a strategy run reads and may write'),
                       ('strategy-start', 'before a strategy run: remember the state of every file'),
                       ('strategy-check', 'after a strategy round: check what it wrote'),
                       ('strategy-show', 'print the status and what is next and dropped'),
                       ('strategy-decide', "after the user's yes: mark the strategy and the priorities as decided")):
        f = sub.add_parser(name, help=text)
        f.add_argument('--root', default='.')
        if name == 'strategy-decide': f.add_argument('--date')
    launch_handlers = launch.register(sub, sys.modules[__name__])
    args = ap.parse_args(argv)
    handlers = {'draft-check': draft_check, 'paths': paths, 'fix-start': fix_start, 'fix-check': fix_check, 'fix-job': fix_job,
                'review-start': review_start, 'review-wait': review_wait, 'research-check': research_check,
                'digest-start': digest_start, 'digest-wait': review_wait, 'digest-save': digest_save,
                'strategy-job': strategy_job, 'strategy-start': strategy_start, 'strategy-check': strategy_check,
                'strategy-show': strategy_show, 'strategy-decide': strategy_decide,
                'flow-inputs': flow_inputs, 'tickets-only': tickets_only, **launch_handlers}
    return handlers[args.command](args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
