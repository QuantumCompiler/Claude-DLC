#!/usr/bin/env python3
"""Compass's script (standard library only).

  compass.py draft-check specs [--root DIR] [--spec FILE]
                                              check the specs a write routine left, new or changed against git HEAD,
                                              or just FILE (a spec that is already committed, or not Compass's)
  compass.py review-start --spec FILE [--root DIR] [--model M] [--session ID]
                                              start the spec review on Orchestra's engine; prints {"run_id"}
  compass.py review-wait --run ID [--wait S]  wait for it; prints the run's result (status, result.findings, cost_usd)
  compass.py fix-start --spec FILE [--root DIR]
                                              before a fix round: remember the spec and the state of every other file
  compass.py fix-check [--root DIR]           after a round: only the spec changed, and it still has its sections
  compass.py fix-job --result FILE --out FILE print how many findings need a fix and how many a decision; write the
                                              fix round's job file from a spec-review result
  compass.py paths [--root DIR]               print the resolved docs paths as JSON

Docs paths come from, in order: `.claude/compass/compass.json` (`docs.dir`, `docs.spec`, `docs.roadmap`, `docs.specs`);
else the `docs` block of the project's `.claude/charter/atlas.json` (`dir`, `spec`, `roadmap`; read as plain JSON);
else the defaults: SPEC.md and ROADMAP.md in the root, specs in docs/specs.
"""
import argparse, hashlib, json, os, pathlib, posixpath, re, subprocess, sys

SPEC_HEADINGS = ['Goal', 'Scope', 'Acceptance criteria', 'Success measures', 'Open questions']
LIST_ITEM = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+\S')
LIST_SECTIONS = ('Acceptance criteria', 'Success measures')
COMPASS_CONFIG = '.claude/compass/compass.json'
ATLAS_CONFIG = '.claude/charter/atlas.json'
DEFAULTS = {'dir': '', 'spec': 'SPEC.md', 'roadmap': 'ROADMAP.md', 'specs': 'docs/specs'}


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
    """The docs paths of the project at root: {"source", "dir", "spec", "roadmap", "specs"}, the file paths relative to root
    (with docs.dir in front). Raises ValueError with the problem when a config file is unreadable."""
    root = pathlib.Path(root)
    docs, source, keys = None, 'defaults', ()
    for rel, ks in ((COMPASS_CONFIG, ('dir', 'spec', 'roadmap', 'specs')), (ATLAS_CONFIG, ('dir', 'spec', 'roadmap'))):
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
    out['specs'] = posixpath.normpath(use.get('specs', DEFAULTS['specs']).strip('/') or DEFAULTS['specs'])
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


def review_start(args):
    import tempfile
    want = {'spec': os.path.abspath(args.spec), 'root': os.path.abspath(args.root)}
    if args.model: want['model'] = args.model
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f: json.dump(want, f)
    try:
        cmd = ['pack-start', '--pack', 'compass:challenge', '--input', f.name] + (['--session', args.session] if args.session else [])
        out = engine_call(cmd, 60)
    finally:
        os.unlink(f.name)
    print(json.dumps(out))
    return 1 if out.get('error') else 0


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
    f = sub.add_parser('review-wait', help='wait for the spec review; prints its result')
    f.add_argument('--run', required=True); f.add_argument('--wait', type=float, default=30)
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
                'review-start': review_start, 'review-wait': review_wait}
    return handlers[args.command](args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
