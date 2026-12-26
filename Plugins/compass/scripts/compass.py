#!/usr/bin/env python3
"""Compass's script (standard library only).

  compass.py draft-check specs [--root DIR]   check the specs a write routine left, new or changed against git HEAD
  compass.py paths [--root DIR]               print the resolved docs paths as JSON

Docs paths come from, in order: `.claude/compass/compass.json` (`docs.dir`, `docs.spec`, `docs.roadmap`, `docs.specs`);
else the `docs` block of the project's `.claude/charter/atlas.json` (`dir`, `spec`, `roadmap`; read as plain JSON);
else the defaults: SPEC.md and ROADMAP.md in the root, specs in docs/specs.
"""
import argparse, json, os, pathlib, posixpath, re, subprocess, sys

SPEC_HEADINGS = ['Goal', 'Scope', 'Acceptance criteria', 'Open questions']
LIST_ITEM = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+\S')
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
    """Problems of the specs under `folder`: at least one is changed, and each changed one has the four sections."""
    ch = changed(root, folder)
    if ch is None: return [f'{folder}: cannot ask git what changed']
    files = sorted(f for f in ch[0] | ch[1] if f.endswith('.md') and posixpath.dirname(f) == folder)
    if not files: return [f'{folder}: no spec is new or changed (a spec is {folder}/<name>.md)']
    probs = []
    for f in files:
        text, err = read(root, f)
        if err: probs.append(err); continue
        for h in SPEC_HEADINGS:
            body = section(text, h)
            if body is None: probs.append(f'{f}: no "## {h}" heading')
            elif not has_text(body): probs.append(f'{f}: no text under "## {h}"')
            elif h == 'Acceptance criteria' and not has_item(body): probs.append(f'{f}: "## {h}" has no list item')
    return probs


def draft_check(args):
    root = pathlib.Path(args.root).resolve()
    try:
        folder = resolve(root)['specs']
    except ValueError as e:
        sys.exit(str(e))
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
    p = sub.add_parser('paths', help='print the resolved docs paths as JSON')
    p.add_argument('--root', default='.')
    args = ap.parse_args(argv)
    return draft_check(args) if args.command == 'draft-check' else paths(args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
