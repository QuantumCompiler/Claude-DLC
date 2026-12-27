#!/usr/bin/env python3
"""The script steps of the `challenge` job pack (packs/challenge.json), run by Orchestra's engine (standard library only).

    pack.py prepare|check|cleanup     one JSON object on stdin; `prepare` and `check` print one

`prepare` copies the spec into a new run folder, notes the state of the project, and lists the one reviewer. `check` reads
the findings file the reviewer wrote and fails the run unless it is a findings list, and fails it if the reviewer changed
anything outside the run folder. The input is {"spec": "<path>", "root": "<project folder, default the current one>",
"model": "<optional>", "keep": false}. The result is {"spec", "findings": [...], "counts": {...}, "outputs": [...]};
`outputs` is the spec's path in the project when there is a finding, else empty."""
import json, os, pathlib, shutil, sys, tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import compass  # noqa: E402

MAX_SPEC_BYTES = 300_000
MAX_FINDINGS = 20
MODEL = 'opus'
FIELDS = ('title', 'blurb')
AGENT_KEYS = {'level', 'kind', 'title', 'section', 'quote', 'line', 'blurb', 'fix', 'needs_decision'}


def readable(path):
    """Whether the engine lets an agent read this folder: not the home folder or above it, nor in or around the config folder."""
    home = pathlib.Path.home().resolve()
    config = pathlib.Path(os.environ.get('CLAUDE_CONFIG_DIR') or home / '.claude').resolve()
    p = path.resolve()
    return not (p == home or p in home.parents or p == config or config.is_relative_to(p) or p.is_relative_to(config))


def sha(path):
    import hashlib
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def prepare(data):
    want = data.get('input') or {}
    root = pathlib.Path(want.get('root') or '.').resolve()
    if not root.is_dir(): raise ValueError(f'{root}: not a folder')
    if not readable(root): raise ValueError(f'the agents may not read {root}: use a project folder below your home folder')
    spec = pathlib.Path(str(want.get('spec') or ''))
    spec = spec if spec.is_absolute() else root / spec
    if not str(want.get('spec') or '').strip() or not spec.is_file(): raise ValueError(f'{want.get("spec")!r}: no such spec file')
    if spec.stat().st_size > MAX_SPEC_BYTES: raise ValueError(f'{spec.name}: larger than {MAX_SPEC_BYTES} bytes')
    snap = compass.snapshot(root)
    try:
        docs = compass.resolve(root)
    except ValueError:
        docs = {}
    run = pathlib.Path(tempfile.mkdtemp(prefix='compass-challenge-')).resolve()
    shutil.copyfile(spec, run / 'spec.md')
    (run / 'before.json').write_text(json.dumps({'root': str(root), 'spec': str(spec), 'spec_sha': sha(spec), 'snapshot': snap}))
    out = str(run / 'findings.json')
    lines = [('spec to review (read this copy)', run / 'spec.md'), ('where the spec lives', spec), ('project folder', root),
             ('project goal file', docs.get('spec')), ('project roadmap file', docs.get('roadmap')),
             ('specs folder', docs.get('specs')), ('findings file to write', out)]
    prompt = '\n'.join(f'{k}: {v}' for k, v in lines if v) + (
        '\nThe goal, roadmap and specs paths are relative to the project folder; some may not exist.\n'
        'Write only the findings file, and change no other file.\n')
    return {'agents': [{'id': 'challenge', 'agent': 'challenge', 'prompt': prompt, 'required': True,
                        'model': want.get('model') or MODEL}],
            'read_dirs': [str(root)], 'write_dir': str(run),
            'result': {'run_dir': str(run), 'spec': str(spec), 'keep': bool(want.get('keep'))}}


def clean(f):
    """A finding as the pack keeps it, or None when it is not one."""
    if not isinstance(f, dict): return None
    if f.get('level') not in compass.LEVELS or f.get('kind') not in compass.KINDS: return None
    if any(not isinstance(f.get(k), str) or not f[k].strip() for k in FIELDS): return None
    out = {k: f[k].strip() if isinstance(f[k], str) else f[k] for k in AGENT_KEYS if k in f and f[k] not in (None, '')}
    out['needs_decision'] = bool(f.get('needs_decision')) or f['kind'] == 'open-question'
    if not isinstance(out.get('line'), int) or isinstance(out.get('line'), bool): out.pop('line', None)
    return out


def check(data):
    prep = (data.get('steps') or {}).get('prepare') or {}
    result = prep.get('result') or {}
    run = pathlib.Path(result['run_dir'])
    before = json.loads((run / 'before.json').read_text())
    # the reviewer reads and reports: nothing outside the run folder may have changed
    root = pathlib.Path(before['root'])
    if sha(before['spec']) != before['spec_sha']: raise ValueError('the reviewer changed the spec')
    after = compass.snapshot(root)
    if before['snapshot'] is not None and after is not None:
        moved = compass.moved(before['snapshot'], after)
        if moved: raise ValueError('the reviewer changed files outside the run: ' + ', '.join(moved[:5]))
    try:
        raw = json.loads((run / 'findings.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise ValueError(f'the reviewer wrote no readable findings file: {e}') from None
    listed = raw.get('findings') if isinstance(raw, dict) else None
    if not isinstance(listed, list): raise ValueError('the findings file has no findings list')
    kept = [c for c in (clean(f) for f in listed[:MAX_FINDINGS]) if c]
    if listed and not kept: raise ValueError('none of the findings has a level, a kind, a title and a blurb')
    order = {lv: i for i, lv in enumerate(compass.LEVELS)}
    kept.sort(key=lambda f: order[f['level']])
    counts = {lv: sum(1 for f in kept if f['level'] == lv) for lv in compass.LEVELS}
    # the spec, for a flow's next step to repeat over: only when there is something to fix
    spec = pathlib.Path(before['spec']).resolve()
    outputs = [spec.relative_to(root).as_posix()] if kept and spec.is_relative_to(root) else []
    return {'result': {'spec': result.get('spec'), 'findings': kept, 'counts': counts, 'rejected': len(listed[:MAX_FINDINGS]) - len(kept),
                       'run_dir': str(run) if result.get('keep') else None, 'outputs': outputs}}


def cleanup(data):
    result = ((data.get('steps') or {}).get('prepare') or {}).get('result') or {}
    if result.get('run_dir') and not result.get('keep'):
        shutil.rmtree(result['run_dir'], ignore_errors=True)
    return {}


STEPS = {'prepare': prepare, 'check': check, 'cleanup': cleanup}


def main(argv):
    if len(argv) != 1 or argv[0] not in STEPS:
        print(f"Usage: pack.py {'|'.join(STEPS)}", file=sys.stderr); return 2
    data = json.load(sys.stdin)
    try:
        out = STEPS[argv[0]](data)
    except Exception as e:
        print(f'error: {e}', file=sys.stderr); return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
