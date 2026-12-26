#!/usr/bin/env python3
"""Compass's script (standard library only).

  compass.py draft-check specs [--root DIR] [--spec FILE]
                                              check the specs a write routine left, new or changed against git HEAD,
                                              or just FILE (a spec that is already committed, or not Compass's)
  compass.py review-start --spec FILE [--root DIR] [--model M] [--max-usd USD] [--session ID]
                                              start the spec review on Orchestra's engine; prints {"run_id"}
  compass.py review-wait --run ID [--wait S]  wait for it; prints the run's result (status, result.findings, cost_usd)
  compass.py fix-start --spec FILE [--root DIR]
                                              before a fix round: remember the spec and the state of every other file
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
  compass.py paths [--root DIR]               print the resolved docs paths as JSON

Docs paths come from, in order: `.claude/compass/compass.json` (`docs.dir`, `docs.spec`, `docs.roadmap`, `docs.specs`,
`docs.research`, `docs.feedback`); else the `docs` block of the project's `.claude/charter/atlas.json` (`dir`, `spec`,
`roadmap`; read as plain JSON); else the defaults: SPEC.md and ROADMAP.md in the root, specs in docs/specs, research in
docs/product/research, feedback files in docs/product/feedback.
"""
import argparse, datetime, hashlib, json, os, pathlib, posixpath, re, subprocess, sys

SPEC_HEADINGS = ['Goal', 'Scope', 'Acceptance criteria', 'Success measures', 'Open questions']
LIST_ITEM = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+\S')
LIST_SECTIONS = ('Acceptance criteria', 'Success measures')
COMPASS_CONFIG = '.claude/compass/compass.json'
ATLAS_CONFIG = '.claude/charter/atlas.json'
DEFAULTS = {'dir': '', 'spec': 'SPEC.md', 'roadmap': 'ROADMAP.md', 'specs': 'docs/specs', 'research': 'docs/product/research',
            'feedback': 'docs/product/feedback'}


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


def resolve(root):
    """The docs paths of the project at root: {"source", "dir", "spec", "roadmap", "specs", "research", "feedback"}, the file
    paths relative to root (with docs.dir in front of spec and roadmap only). `research` and `feedback` come only from
    compass.json. Raises ValueError with the problem when a config file is unreadable."""
    root = pathlib.Path(root)
    docs, source, keys = None, 'defaults', ()
    for rel, ks in ((COMPASS_CONFIG, ('dir', 'spec', 'roadmap', 'specs', 'research', 'feedback')),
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
    for k in ('specs', 'research', 'feedback'):
        out[k] = posixpath.normpath(use.get(k, DEFAULTS[k]).strip('/') or DEFAULTS[k])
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


def path_problem(root, v, banned):
    """Why the project path `v` cannot be a source, or ''."""
    if os.path.isabs(v) or v.startswith(('/', '~', '\\')) or re.match(r'^[A-Za-z]:', v): return 'is an absolute path (use a path inside the project)'
    target = (root / v).resolve()
    if not target.is_relative_to(root): return 'is outside the project'
    if not target.is_file(): return 'is not a file in the project'
    if target in banned: return 'is the research file or its sources log'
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
    f = sub.add_parser('fix-check', help='after a fix round: only the spec changed, and it has its sections')
    f.add_argument('--root', default='.')
    f = sub.add_parser('fix-job', help="write a fix round's job file from a spec-review result")
    f.add_argument('--result', required=True); f.add_argument('--out', required=True)
    p = sub.add_parser('paths', help='print the resolved docs paths as JSON')
    p.add_argument('--root', default='.')
    args = ap.parse_args(argv)
    handlers = {'draft-check': draft_check, 'paths': paths, 'fix-start': fix_start, 'fix-check': fix_check, 'fix-job': fix_job,
                'review-start': review_start, 'review-wait': review_wait, 'research-check': research_check,
                'digest-start': digest_start, 'digest-wait': review_wait, 'digest-save': digest_save}
    return handlers[args.command](args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
