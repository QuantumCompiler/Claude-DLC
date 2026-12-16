"""The check of a draft: the specs and the tickets that Charter's write routines (`charter:idea-to-spec`,
`charter:spec-to-tickets`) leave in a repository, before anyone builds from them.

"Changed" means new or modified against git HEAD, untracked files included, under the root. Every function here
returns a list of problems (empty when the draft is sound); it never writes a file.
"""
import os, re, subprocess

SPEC_HEADINGS = ['Goal', 'Scope', 'Acceptance criteria', 'Open questions']
LIST_ITEM = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+\S')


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


def specs(root):
    """Problems of the specs under docs/specs: at least one is changed, and each changed one has the four sections."""
    ch = changed(root, 'docs/specs')
    if ch is None: return ['docs/specs: cannot ask git what changed']
    files = sorted(f for f in ch[0] | ch[1] if f.endswith('.md') and f.count('/') == 2)
    if not files: return ['docs/specs: no spec is new or changed (a spec is docs/specs/<name>.md)']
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


def tickets(root, qdir, check):
    """Problems of the queue folder `qdir` (relative to root): its own check (`check(path)` gives the problems),
    at least one new ticket, and in each new ticket an Acceptance criteria list."""
    probs = list(check(os.path.join(str(root), qdir)))
    tdir = os.path.normpath(os.path.join(qdir, 'tickets')).replace(os.sep, '/')
    ch = changed(root, tdir)
    if ch is None: return probs + [f'{tdir}: cannot ask git what changed']
    new = sorted(f for f in ch[0] if f.endswith('.md'))
    if not new: probs.append(f'{tdir}: no ticket file is new')
    for f in new:
        text, err = read(root, f)
        if err: probs.append(err); continue
        body = section(text, 'Acceptance criteria')
        if body is None: probs.append(f'{f}: no "## Acceptance criteria" heading')
        elif not has_item(body): probs.append(f'{f}: "## Acceptance criteria" has no list item')
    return probs
