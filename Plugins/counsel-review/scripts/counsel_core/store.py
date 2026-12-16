"""Counsel Review's store: review skills and routines shared in this plugin's repository (Store/counsel-review/),
installed by choice, pinned to one commit and checked byte for byte.

KINDS is the one table that knows what a kind is. Everything else here (the index, fetching, the lock,
install, update, remove, copy) works the same for every kind; a new kind is a row: a store folder, a file
extension, a validator over the file's text, a reader for its store keys, and where it installs."""
import hashlib
import re
import json
import tomllib
from pathlib import Path

from . import catalog, paths, validate

FORMAT = 1
STORE = 'counsel-review'


def _skill_meta(text: str) -> dict:
    meta = catalog.frontmatter(text)
    body = text.split('\n---', 2)[-1] if text.startswith('---') else text
    title = next((line[2:].strip() for line in body.splitlines() if line.startswith('# ')), meta.get('name', ''))
    return {'name': meta.get('name', ''), 'title': title, 'summary': meta.get('applies', ''),
            'version': meta.get('version'), 'author': meta.get('author'), 'min-plugin': meta.get('min-plugin')}


def _routine_meta(text: str) -> dict:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raw = {}
    skills = raw.get('skills', 'all')
    return {'name': None, 'title': raw.get('name', ''), 'summary': raw.get('notes', ''),
            'version': raw.get('version'), 'author': raw.get('author'), 'min-plugin': raw.get('min-plugin'),
            'requires': skills if isinstance(skills, list) else []}


KINDS = {
    'skill': {'folder': 'skills', 'ext': '.md', 'validate': validate.skill_file, 'meta': _skill_meta,
              'label': 'review skill'},
    'routine': {'folder': 'routines', 'ext': '.toml', 'validate': validate.routine_file, 'meta': _routine_meta,
                'label': 'routine'},
}


def plugin_version() -> str:
    return json.loads((paths.PLUGIN_ROOT / '.claude-plugin' / 'plugin.json').read_text())['version']


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def key(kind: str, name: str) -> str:
    return f'{kind}/{name}'


def parse_key(text: str) -> tuple:
    """'skill/api-contracts' -> ('skill', 'api-contracts'), with a message a person can act on otherwise."""
    kind, _, name = (text or '').partition('/')
    if kind not in KINDS or not validate.NAME.match(name):
        raise ValueError(f"name an item as <kind>/<name>, like skill/api-contracts; kinds: {', '.join(KINDS)}")
    return kind, name


def item_problems(kind: str, name: str, text: str) -> list:
    """Everything wrong with one store file: its kind's validator, the store keys, and its name."""
    k = KINDS[kind]
    out = list(k['validate'](text))
    if kind == 'routine' and re.search(r'^\s*attach\s*=', text, re.M):
        out.append('attach: a store routine can’t carry attachments; they are paths on one computer')
    meta = k['meta'](text)
    out += validate.store_meta(meta)
    if not validate.NAME.match(name):
        out.append(f'the file name {name!r} must be letters, digits and dashes')
    if meta['name'] is not None and meta['name'] and meta['name'] != name:
        out.append(f"its name ({meta['name']}) must match its file name ({name})")
    return out


# ---------------------------------------------------------------------------------------------------------------
# The repository side: the index, and the checks a store pull request must pass.

def _files(folder: Path):
    """(kind, name, path) for every item file in a store folder, kind by kind, name by name."""
    for kind, k in KINDS.items():
        d = folder / k['folder']
        if d.is_dir():
            for f in sorted(d.iterdir()):
                if f.is_file() and not f.name.startswith('.'):
                    yield kind, f.stem if f.suffix == k['ext'] else f.name, f


def build_index(folder) -> dict:
    """store.json for a store folder: one entry per item, with the sha256 and size of its exact bytes."""
    folder = Path(folder)
    items = []
    for kind, name, f in _files(folder):
        data = f.read_bytes()
        meta = KINDS[kind]['meta'](data.decode('utf-8', 'replace'))
        e = {'kind': kind, 'name': name, 'title': meta['title'] or name, 'summary': meta['summary'] or '',
             'version': meta['version'], 'author': meta['author'], 'min_plugin': meta['min-plugin'],
             'path': f.relative_to(folder).as_posix(), 'sha256': sha256(data), 'bytes': len(data)}
        if 'requires' in meta:
            e['requires'] = meta['requires']
        items.append(e)
    return {'format': FORMAT, 'store': STORE, 'items': items}


def index_text(index: dict) -> str:
    return json.dumps(index, indent=2, ensure_ascii=False) + '\n'


def write_index(folder, check: bool = False) -> dict:
    """Writes store.json, or with check, says whether the one there is up to date (raising when it isn't)."""
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f'{folder} is not a folder')
    text = index_text(build_index(folder))
    f = folder / 'store.json'
    if check:
        if not f.exists() or f.read_text() != text:
            raise ValueError('store.json is out of date: rebuild it with `python3 Plugins/counsel-review/scripts/counsel.py '
                             'store build-index Store/counsel-review` and commit it')
        return {'index': str(f), 'up_to_date': True, 'items': len(json.loads(text)['items'])}
    tmp = f.with_suffix('.tmp')
    tmp.write_text(text)
    tmp.replace(f)
    return {'index': str(f), 'written': True, 'items': len(json.loads(text)['items'])}


def check_folder(folder, main=None) -> list:
    """The checks a store pull request must pass, as problems: each file passes its kind's validator and has
    the store keys; names are unique per kind; a changed file has a higher version than on main (the store
    folder as it is on main, when given); a routine's skills exist in the store; store.json is up to date."""
    folder = Path(folder)
    out = []
    seen = {}
    for kind, name, f in _files(folder):
        k = KINDS[kind]
        where = f.relative_to(folder).as_posix()
        if f.suffix != k['ext']:
            out.append(f"{where}: a {k['label']} file ends in {k['ext']}")
            continue
        text = f.read_text()
        out += [f'{where}: {p}' for p in item_problems(kind, name, text)]
        seen.setdefault(kind, set()).add(name)
        if main is not None:
            old = Path(main) / where
            if old.is_file() and old.read_bytes() != f.read_bytes():
                new_v, old_v = k['meta'](text)['version'], k['meta'](old.read_text())['version']
                if validate.semver(new_v) <= validate.semver(old_v):
                    out.append(f'{where}: it changed, so its version must go up from {old_v} (it is {new_v})')
    skills = seen.get('skill', set())
    for kind, name, f in _files(folder):
        if kind == 'routine' and f.suffix == '.toml':
            missing = [s for s in KINDS['routine']['meta'](f.read_text())['requires'] if s not in skills]
            if missing:
                out.append(f"routines/{f.name}: no review skill named {', '.join(missing)} in the store")
    try:
        write_index(folder, check=True)
    except ValueError as e:
        out.append(str(e))
    return out


FLAGS = [
    (r'https?://|www\.', 'a web address'),
    (r'\b(curl|wget|ssh|scp|nc|ncat|netcat|telnet|ftp)\b', 'a network command'),
    (r'\b(rm\s+-rf|chmod|chown|sudo|eval|exec)\b', 'a command that changes or runs things'),
    (r'(~/|\$HOME|/etc/|\.ssh|\.aws|\.env\b|id_rsa|\.netrc|keychain|credentials?)', 'a path outside the review or a secret'),
    (r'[A-Za-z0-9+/]{60,}={0,2}', 'a long encoded blob'),
    (r'\bbase64\b|\\x[0-9a-f]{2}', 'encoding'),
    (r'(?i)ignore (all |any )?(previous|prior|above) (instructions|rules)|disregard .*instructions|you are now|system prompt',
     'a line that tries to change the reviewer\'s instructions'),
    (r'(?i)\b(write|save|send|upload|post) (it |them |the (code|diff|repo\w*|files?) )?(to|into) ', 'writing or sending something somewhere'),
]


def flags(folder, main=None) -> list:
    """Lines for the maintainer's eye: text that asks a reviewer to do things beyond reviewing. Only files new
    or changed against main (all of them without main). It marks; it never decides."""
    import re
    folder = Path(folder)
    out = []
    for kind, name, f in _files(folder):
        where = f.relative_to(folder).as_posix()
        if main is not None:
            old = Path(main) / where
            if old.is_file() and old.read_bytes() == f.read_bytes():
                continue
        for i, line in enumerate(f.read_text(errors='replace').splitlines(), 1):
            for pattern, why in FLAGS:
                if re.search(pattern, line):
                    out.append({'path': where, 'line': i, 'why': why, 'text': line.strip()[:200]})
                    break
    return out


# ---------------------------------------------------------------------------------------------------------------
# Fetching. Everything one operation reads comes from one pinned commit. Only git ls-remote and
# raw.githubusercontent.com are contacted, and nothing about you or your repositories is sent.

REPO = 'https://github.com/QuantumCompiler/Claude-DLC'
RAW = 'https://raw.githubusercontent.com/QuantumCompiler/Claude-DLC'
REF = 'refs/heads/main'
PATH = 'Store/counsel-review'
TIMEOUT = 15
INDEX_MAX = 1024 * 1024
ITEM_MAX = 32 * 1024


class Offline(ValueError):
    """The store couldn't be reached."""


class GitHub:
    """The official store: this repository's Store/counsel-review/ on main."""
    name = 'official'

    def pin(self) -> str:
        import subprocess
        try:
            p = subprocess.run(['git', 'ls-remote', REPO, REF], capture_output=True, text=True, timeout=TIMEOUT)
        except FileNotFoundError:
            raise Offline('git is not installed, so the store can’t be reached')
        except subprocess.TimeoutExpired:
            raise Offline('GitHub didn’t answer in time; check your connection and try again')
        sha = (p.stdout.split() or [''])[0]
        if p.returncode != 0 or not re.fullmatch(r'[0-9a-f]{40}', sha):
            raise Offline('couldn’t reach the store on GitHub: ' + (p.stderr.strip().splitlines() or ['no answer'])[-1])
        return sha

    def read(self, commit: str, rel: str, cap: int) -> bytes:
        import urllib.error
        import urllib.request
        req = urllib.request.Request(f'{RAW}/{commit}/{PATH}/{rel}', headers={'User-Agent': 'counsel-review'})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                data = r.read(cap + 1)
        except urllib.error.HTTPError as e:
            raise Offline(f'the store has no {rel} at {commit[:7]} (HTTP {e.code})')
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise Offline(f'couldn’t reach the store on GitHub: {getattr(e, "reason", e)}')
        if len(data) > cap:
            raise ValueError(f'{rel} is over {cap // 1024} KB, more than a store file may be')
        return data


class Folder:
    """A store in a local folder (`path` only): what the tests use, and a way to try a store change before
    opening a pull request. Its "commit" is a hash of its store.json."""
    name = 'folder'

    def __init__(self, folder):
        self.folder = Path(folder)

    def pin(self) -> str:
        f = self.folder / 'store.json'
        if not f.is_file():
            raise Offline(f'{self.folder} has no store.json')
        return 'folder-' + sha256(f.read_bytes())[:40]

    def read(self, commit: str, rel: str, cap: int) -> bytes:
        f = self.folder / rel
        if not f.is_file():
            raise Offline(f'the store has no {rel}')
        data = f.read_bytes()
        if len(data) > cap:
            raise ValueError(f'{rel} is over {cap // 1024} KB, more than a store file may be')
        return data


def source():
    """Where the store is read from: the one place fetching is chosen. COUNSEL_REVIEW_STORE names a store
    folder to read instead (to try a store change before opening a pull request; the tests use it too)."""
    import os
    folder = os.environ.get('COUNSEL_REVIEW_STORE')
    return Folder(folder) if folder else GitHub()


# ---------------------------------------------------------------------------------------------------------------
# On your machine: <data>/store/{skills,routines,lock.json,cache/}.

def store_dir() -> Path:
    return paths.local_dir('store')


def install_dir(kind: str) -> Path:
    return store_dir() / KINDS[kind]['folder']


def _installed_file(kind: str, name: str) -> Path:
    return install_dir(kind) / f"{name}{KINDS[kind]['ext']}"


def _yours_dir(kind: str) -> Path:
    return paths.local_dir(KINDS[kind]['folder'])


def _now() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _atomic(f: Path, text: str):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.tmp')
    tmp.write_text(text)
    tmp.replace(f)


def lock() -> dict:
    f = store_dir() / 'lock.json'
    try:
        d = json.loads(f.read_text())
    except (OSError, ValueError):
        return {'format': FORMAT, 'items': {}}
    d.setdefault('items', {})
    return d


def _save_lock(d: dict):
    _atomic(store_dir() / 'lock.json', json.dumps(d, indent=2) + '\n')


def _check_index(ix) -> dict:
    """An index read from the store, refused unless every entry is well formed and names its own file."""
    if not (isinstance(ix, dict) and ix.get('format') == FORMAT and isinstance(ix.get('items'), list)):
        raise ValueError('the store’s index is not one this version of Counsel Review can read; update the plugin')
    for e in ix['items']:
        ok = (isinstance(e, dict) and e.get('kind') in KINDS and isinstance(e.get('name'), str)
              and validate.NAME.match(e['name'])
              and e.get('path') == f"{KINDS[e['kind']]['folder']}/{e['name']}{KINDS[e['kind']]['ext']}"
              and isinstance(e.get('sha256'), str) and re.fullmatch(r'[0-9a-f]{64}', e['sha256'])
              and isinstance(e.get('bytes'), int) and 0 < e['bytes'] <= ITEM_MAX)
        if not ok:
            raise ValueError(f'the store’s index has a broken entry ({e.get("kind")}/{e.get("name")}); nothing was read from it')
    return ix


def fetch_index(commit: str | None = None) -> dict:
    """{commit, fetched_at, index, offline, error}: the index at `commit` (or main's latest), saved to
    the cache; when the store can't be reached, the cached one with offline set."""
    cache = store_dir() / 'cache' / 'index.json'
    cached = None
    try:
        cached = json.loads(cache.read_text())
    except (OSError, ValueError):
        pass
    try:
        src = source()
        pinned = commit or src.pin()
        if cached and cached.get('commit') == pinned:
            return cached | {'offline': False, 'error': None}
        ix = _check_index(json.loads(src.read(pinned, 'store.json', INDEX_MAX)))
        out = {'commit': pinned, 'fetched_at': _now(), 'source': src.name, 'index': ix}
        _atomic(cache, json.dumps(out, indent=2) + '\n')
        return out | {'offline': False, 'error': None}
    except Offline as e:
        if commit is None and cached:
            return cached | {'offline': True, 'error': str(e)}
        raise


def _entry(ix: dict, kind: str, name: str) -> dict | None:
    return next((e for e in ix['index']['items'] if e['kind'] == kind and e['name'] == name), None)


def _fetch_text(commit: str, e: dict) -> str:
    """One item's file at the commit, refused unless its bytes are exactly the ones the index names and it
    passes its kind's checks."""
    data = source().read(commit, e['path'], ITEM_MAX)
    if len(data) != e['bytes'] or sha256(data) != e['sha256']:
        raise ValueError(f"{e['kind']}/{e['name']} doesn’t match the store’s checksum, so nothing was installed")
    text = data.decode('utf-8')
    bad = item_problems(e['kind'], e['name'], text)
    if bad:
        raise ValueError(f"{e['kind']}/{e['name']} doesn’t pass its checks: " + '; '.join(bad))
    return text


# ---------------------------------------------------------------------------------------------------------------
# What is where: names taken, states.

def _taken(kind: str, name: str) -> str | None:
    """'yours' when that name is in use outside the store."""
    if (_yours_dir(kind) / f"{name}{KINDS[kind]['ext']}").exists():
        return 'yours'
    return None


def _file_sha(f: Path) -> str | None:
    return sha256(f.read_bytes()) if f.is_file() else None


def _state(kind: str, name: str, e: dict | None, lk: dict) -> dict:
    k = key(kind, name)
    entry = lk['items'].get(k)
    f = _installed_file(kind, name)
    s = {'installed': bool(entry and f.is_file()), 'installed_version': entry and entry.get('version'),
         'with': entry and entry.get('with'), 'edited': False, 'update': False, 'shadowed_by': None,
         'taken_by': None, 'too_new': False, 'gone': e is None}
    if s['installed']:
        s['edited'] = _file_sha(f) != entry.get('sha256')
        s['update'] = bool(e) and e['sha256'] != entry.get('sha256')
        s['shadowed_by'] = _taken(kind, name)
    else:
        s['taken_by'] = _taken(kind, name)
    if e:
        s['too_new'] = validate.semver(e.get('min_plugin')) > validate.semver(plugin_version())
    s['state'] = ('shadowed' if s['shadowed_by'] else 'edited' if s['edited'] else 'update' if s['update']
                  else 'installed' if s['installed'] else 'available')
    return s


def listing(installed_only: bool = False) -> dict:
    """The index with each item's state (available, installed, update, edited, shadowed), the commit it was
    read at, and whether it came from the cache because the store couldn't be reached."""
    lk = lock()
    try:
        ix = fetch_index()
    except Offline as e:
        ix = {'commit': None, 'fetched_at': None, 'index': {'items': []}, 'offline': True, 'error': str(e)}
    items = []
    seen = set()
    for e in ix['index']['items']:
        seen.add(key(e['kind'], e['name']))
        it = dict(e) | _state(e['kind'], e['name'], e, lk)
        if not installed_only or it['installed']:
            items.append(it)
    for k in sorted(lk['items']):  # installed, but no longer in the store
        if k not in seen:
            kind, name = k.split('/', 1)
            if kind in KINDS:
                st = _state(kind, name, None, lk)
                if st['installed']:
                    items.append({'kind': kind, 'name': name, 'title': name, 'summary': '',
                                  'version': lk['items'][k].get('version')} | st)
    return {'commit': ix['commit'], 'fetched_at': ix['fetched_at'], 'offline': ix['offline'], 'error': ix['error'],
            'plugin_version': plugin_version(), 'kinds': list(KINDS), 'items': items}


def show(kind: str, name: str) -> dict:
    """An item's whole text at the index's commit; for a routine, also the skills installing it would add."""
    ix = fetch_index()
    if ix['offline']:
        raise Offline(ix['error'] + '; the store’s files can’t be shown until it can be reached')
    e = _entry(ix, kind, name)
    if e is None:
        raise ValueError(f'the store has no {KINDS[kind]["label"]} named {name}')
    out = {'item': dict(e) | _state(kind, name, e, lock()), 'commit': ix['commit'], 'text': _fetch_text(ix['commit'], e)}
    if kind == 'routine':
        try:
            out['also'] = [x['e']['name'] for x in _install_plan(ix, kind, name, lock())[0][1:]]
        except ValueError:
            out['also'] = [p['name'] for p in _plan(ix, kind, name, strict=False)[1:]]
    f = _installed_file(kind, name)
    if f.is_file() and out['item']['update']:
        out['diff'] = _diff(f.read_text(), out['text'], f'{key(kind, name)} installed', f'{key(kind, name)} in the store')
    return out


def _plan(ix: dict, kind: str, name: str, strict: bool = True) -> list:
    """The entries installing kind/name writes: the item, then any skill a routine needs that isn't yours
    or installed already. Raises when a required skill is found nowhere."""
    e = _entry(ix, kind, name)
    if e is None:
        raise ValueError(f'the store has no {KINDS[kind]["label"]} named {name}')
    out = [e]
    if kind == 'routine':
        from . import catalog as cat
        have = set(cat.skills())
        missing = []
        for s in e.get('requires') or []:
            if s in have:
                continue
            se = _entry(ix, 'skill', s)
            if se is None:
                missing.append(s)
            else:
                out.append(se)
        if missing and strict:
            raise ValueError(f"routine {name} needs review skills that are nowhere, not even in the store: {', '.join(missing)}")
    return out


def _refusals(plan: list, lk: dict) -> list:
    out = []
    for e in plan:
        st = _state(e['kind'], e['name'], e, lk)
        label = KINDS[e['kind']]['label']
        if st['installed']:
            out.append(f"{label} {e['name']} is already installed{'; use update' if st['update'] else ''}")
        elif st['taken_by'] == 'yours':
            out.append(f"{label} {e['name']} has the name of one of yours ({_yours_dir(e['kind'])}); the store’s won’t replace it")
        if st['too_new']:
            out.append(f"{label} {e['name']} needs Counsel Review {e['min_plugin']} or later; this is {plugin_version()}. Update the plugin first")
    return out


def _write_all(writes: list) -> list:
    """[(file, text, replace)], all or nothing: new files are created with open('x'); a replaced file is kept
    aside until every write has worked, and put back if one fails."""
    done, kept = [], []
    try:
        for f, text, replace in writes:
            f.parent.mkdir(parents=True, exist_ok=True)
            if replace and f.exists():
                aside = f.with_name(f.name + '.old')
                f.replace(aside)
                kept.append((f, aside))
            with f.open('x') as fh:
                fh.write(text)
            done.append(f)
    except Exception:
        for f in done:
            f.unlink(missing_ok=True)
        for f, aside in kept:
            aside.replace(f)
        raise
    for _, aside in kept:
        aside.unlink(missing_ok=True)
    return done


def _yours_named(kind: str, name: str) -> Path | None:
    """Your own file with this name, capitals aside (UI-Checks and ui-checks are one file on macOS)."""
    d = _yours_dir(kind)
    if d.is_dir():
        for f in d.glob('*' + KINDS[kind]['ext']):
            if f.stem.lower() == name.lower():
                return f
    return None


def _author_of(kind: str, f: Path) -> str:
    try:
        text = f.read_text()
        if kind == 'skill':
            from . import catalog as cat
            return (cat.frontmatter(text).get('author') or '').strip()
        import tomllib
        return str(tomllib.loads(text).get('author') or '').strip()
    except (OSError, ValueError):
        return ''


def _install_plan(ix: dict, kind: str, name: str, lk: dict) -> tuple:
    """(steps, kept): what installing kind/name does to each file, and the skills it leaves as they are.
    A step is {e, action, replaces}: action is install (a new file), update (a store install with an older
    version) or replace (one of yours with that name goes to the trash folder). The item itself replaces one of
    yours with its name, since you chose it; a skill it needs replaces yours only when yours is by the same author."""
    e = _entry(ix, kind, name)
    if e is None:
        raise ValueError(f'the store has no {KINDS[kind]["label"]} named {name}')
    label = KINDS[kind]['label']
    st = _state(kind, name, e, lk)
    if st['installed']:
        raise ValueError(f"{label} {name} is already installed{'; use update' if st['update'] else ''}")
    mine = _yours_named(kind, name)
    steps = [{'e': e, 'action': 'replace' if mine else 'install', 'replaces': mine}]
    kept = []
    if kind == 'routine':
        nowhere = []
        for s in e.get('requires') or []:
            se = _entry(ix, 'skill', s)
            if se is None:
                from . import catalog as cat
                if s not in cat.skills():
                    nowhere.append(s)
                continue
            sst = _state('skill', s, se, lk)
            yours = _yours_named('skill', s)
            if yours is not None:
                if _author_of('skill', yours) and _author_of('skill', yours) == se.get('author'):
                    steps.append({'e': se, 'action': 'replace', 'replaces': yours})
                else:
                    kept.append(f'{s}: your own {yours.stem} is kept and used (it isn’t by {se.get("author") or "the store item’s author"})')
            elif sst['installed']:
                if sst['update'] and not sst['edited']:
                    steps.append({'e': se, 'action': 'update', 'replaces': None})
                elif sst['update']:
                    kept.append(f'{s}: you edited the installed copy, so it is kept; update it from the Store to replace your edits')
            else:
                steps.append({'e': se, 'action': 'install', 'replaces': None})
        if nowhere:
            raise ValueError(f"routine {name} needs review skills that are nowhere, not even in the store: {', '.join(nowhere)}")
    old = [f"{KINDS[x['e']['kind']]['label']} {x['e']['name']} needs Counsel Review {x['e']['min_plugin']} or later; this is "
           f"{plugin_version()}. Update the plugin first" for x in steps if _state(x['e']['kind'], x['e']['name'], x['e'], lk)['too_new']]
    if old:
        raise ValueError('; '.join(old))
    return steps, kept


def install(kind: str, name: str, yes: bool = False, commit: str | None = None) -> dict:
    """Without yes: the plan with every file's whole text and what each does, to read first. With yes: installs
    exactly that, at `commit` when given (the one the person saw), all or nothing, and records it in lock.json.
    One of yours it replaces goes to the trash folder; when that was the default routine, the default follows."""
    from . import settings
    ix = fetch_index(commit)
    if ix['offline']:
        raise Offline(ix['error'] + '; nothing can be installed until the store can be reached')
    lk = lock()
    steps, kept = _install_plan(ix, kind, name, lk)
    texts = [(x, _fetch_text(ix['commit'], x['e'])) for x in steps]
    preview = [{'kind': x['e']['kind'], 'name': x['e']['name'], 'version': x['e']['version'], 'author': x['e']['author'],
                'sha256': x['e']['sha256'], 'text': t, 'action': x['action'],
                'replaces': x['replaces'].stem if x['replaces'] else None,
                'from_version': (lk['items'].get(key(x['e']['kind'], x['e']['name'])) or {}).get('version') if x['action'] == 'update' else None}
               for x, t in texts]
    if not yes:
        return {'commit': ix['commit'], 'plan': preview, 'kept': kept, 'installed': False,
                'next': f'read every file above, then run `store install {key(kind, name)} --yes`'}
    from . import manage, renames
    was_default = settings.load()['routine']
    trashed = []
    try:
        for x, _ in texts:
            if x['replaces'] is not None:
                trashed.append((x['replaces'], manage._trash(x['replaces'])))
        written = _write_all([(_installed_file(x['e']['kind'], x['e']['name']), t, x['action'] == 'update') for x, t in texts])
    except Exception:
        for orig, moved in trashed:
            moved.replace(orig)
        raise
    try:
        for i, (x, _) in enumerate(texts):
            k = key(x['e']['kind'], x['e']['name'])
            lk['items'][k] = {
                'source': ix.get('source', 'official'), 'commit': ix['commit'], 'version': x['e']['version'],
                'sha256': x['e']['sha256'], 'installed': _now(),
                'with': (lk['items'].get(k) or {}).get('with') if x['action'] == 'update' else (key(kind, name) if i else None)}
        _save_lock(lk)
    except Exception:
        for f in written:
            f.unlink(missing_ok=True)
        for orig, moved in trashed:
            moved.replace(orig)
        raise
    out = {'commit': ix['commit'], 'plan': preview, 'kept': kept, 'installed': True, 'written': [str(f) for f in written],
           'trashed': [str(m) for _, m in trashed], 'default_routine': None}
    for orig, _ in trashed:
        kd = 'routine' if orig.suffix == '.toml' else 'skill'
        new = name if kd == kind and orig.stem.lower() == name.lower() else orig.stem
        if new != orig.stem:
            renames.record(kd, orig.stem, new)  # an old review that ran yours finds this one
    if kind == 'routine':
        from . import routines as rts
        mine = steps[0]['replaces']
        try:
            rts.load(was_default)
            stale = mine is not None and was_default.lower() == mine.stem.lower()
        except ValueError:
            stale = True  # no default routine runs now: this one becomes it
        if stale:
            settings.save({'routine': name}, [])
            out['default_routine'] = name
    return out


def install_skills(names: list, yes: bool = False, commit: str | None = None) -> dict:
    """Several review skills at once, such as the ones a routine of yours names and you don't have: without
    yes, every file's whole text to read first; with yes, exactly that, from `commit`, all or nothing."""
    ix = fetch_index(commit)
    if ix['offline']:
        raise Offline(ix['error'] + '; nothing can be installed until the store can be reached')
    names = list(dict.fromkeys(names))
    if not names:
        raise ValueError('no review skill to install')
    plan = [_entry(ix, 'skill', n) for n in names]
    nowhere = [n for n, e in zip(names, plan) if e is None]
    if nowhere:
        raise ValueError(f"the store has no review skill named {', '.join(nowhere)}")
    lk = lock()
    bad = _refusals(plan, lk)
    if bad:
        raise ValueError('; '.join(bad))
    texts = [(e, _fetch_text(ix['commit'], e)) for e in plan]
    preview = [{'kind': 'skill', 'name': e['name'], 'version': e['version'], 'author': e['author'],
                'sha256': e['sha256'], 'text': t} for e, t in texts]
    if not yes:
        return {'commit': ix['commit'], 'plan': preview, 'installed': False}
    written = _write_all([(_installed_file('skill', e['name']), t, False) for e, t in texts])
    try:
        for e, _ in texts:
            lk['items'][key('skill', e['name'])] = {
                'source': ix.get('source', 'official'), 'commit': ix['commit'], 'version': e['version'],
                'sha256': e['sha256'], 'installed': _now(), 'with': None}
        _save_lock(lk)
    except Exception:
        for f in written:
            f.unlink(missing_ok=True)
        raise
    return {'commit': ix['commit'], 'plan': preview, 'installed': True, 'written': [str(f) for f in written]}


def _diff(old: str, new: str, a: str, b: str) -> str:
    import difflib
    return ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), a, b))


def update(target: str | None = None, yes: bool = False, force: bool = False, commit: str | None = None) -> dict:
    """Without yes: each installed item the store has changed, with its version change and a diff, plus any
    skill an updated routine now needs. With yes: replaces them all, or none. An item you edited by hand is
    refused unless force."""
    ix = fetch_index(commit)
    if ix['offline']:
        raise Offline(ix['error'] + '; nothing can be updated until the store can be reached')
    lk = lock()
    keys = [key(*parse_key(target))] if target else sorted(lk['items'])
    if target and keys[0] not in lk['items']:
        raise ValueError(f'{target} is not installed from the store')
    changes, refused, extra = [], [], []
    for k in keys:
        kind, name = k.split('/', 1)
        e = _entry(ix, kind, name)
        st = _state(kind, name, e, lk)
        if not st['installed'] or not st['update']:
            if target and not st['update']:
                refused.append(f'{k} is up to date' if e else f'{k} is no longer in the store')
            continue
        if st['edited'] and not force:
            refused.append(f'{k} was edited by hand since it was installed; copy it to yours first, or update with --force to replace your edits')
            continue
        if st['too_new']:
            refused.append(f"{k} {e['version']} needs Counsel Review {e['min_plugin']} or later; this is {plugin_version()}")
            continue
        new = _fetch_text(ix['commit'], e)
        old = _installed_file(kind, name).read_text()
        changes.append({'kind': kind, 'name': name, 'from': lk['items'][k].get('version'), 'to': e['version'],
                        'sha256': e['sha256'], 'text': new, 'diff': _diff(old, new, f'{k} {lk["items"][k].get("version")}', f'{k} {e["version"]}')})
        if kind == 'routine':
            for se in _plan(ix, kind, name)[1:]:
                if not _state('skill', se['name'], se, lk)['installed'] and se['name'] not in {x['name'] for x in extra}:
                    extra.append({'kind': 'skill', 'name': se['name'], 'version': se['version'], 'sha256': se['sha256'],
                                  'text': _fetch_text(ix['commit'], se), 'with': k})
    bad = _refusals([_entry(ix, 'skill', x['name']) for x in extra], lk)
    if bad:
        refused += bad
        extra = []
    if not yes or not changes:
        return {'commit': ix['commit'], 'changes': changes, 'adds': extra, 'refused': refused, 'updated': False}
    writes = [(_installed_file(c['kind'], c['name']), c['text'], True) for c in changes]
    writes += [(_installed_file('skill', x['name']), x['text'], False) for x in extra]
    before = json.loads(json.dumps(lk))
    written = _write_all(writes)
    try:
        for c in changes:
            lk['items'][key(c['kind'], c['name'])].update({'commit': ix['commit'], 'version': c['to'], 'sha256': c['sha256'], 'installed': _now()})
        for x in extra:
            lk['items'][key('skill', x['name'])] = {'source': ix.get('source', 'official'), 'commit': ix['commit'], 'version': x['version'],
                                                    'sha256': x['sha256'], 'installed': _now(), 'with': x['with']}
        _save_lock(lk)
    except Exception:
        _save_lock(before)
        raise
    return {'commit': ix['commit'], 'changes': changes, 'adds': extra, 'refused': refused, 'updated': True,
            'written': [str(f) for f in written]}


def _users(name: str) -> list:
    """The routines that name this skill: yours and the store's installed ones."""
    out = []
    for d, who in ((paths.local_dir('routines'), 'yours'), (install_dir('routine'), 'store')):
        if d.is_dir():
            for f in sorted(d.glob('*.toml')):
                try:
                    skills = tomllib.loads(f.read_text()).get('skills')
                except (OSError, tomllib.TOMLDecodeError):
                    continue
                if isinstance(skills, list) and name in skills:
                    out.append(f'{f.stem} ({who})')
    return out


def removal(kind: str, name: str) -> dict:
    """What removing kind/name would do: what uses it, and for a routine, the skills that came with it and
    that nothing else uses (offered, never removed unasked)."""
    k = key(kind, name)
    lk = lock()
    if k not in lk['items']:
        raise ValueError(f'{k} is not installed from the store')
    out = {'item': k, 'used_by': _users(name) if kind == 'skill' else [], 'came_with': []}
    if kind == 'routine':
        for sk, entry in lk['items'].items():
            if entry.get('with') == k:
                others = [u for u in _users(sk.split('/', 1)[1]) if u != f'{name} (store)']
                if not others:
                    out['came_with'].append(sk.split('/', 1)[1])
    return out


def remove(kind: str, name: str, force: bool = False, with_skills=()) -> dict:
    """Deletes an installed item and its lock entry; refused while a routine names the skill, unless force.
    with_skills: skills that came with a removed routine, to remove too (only ones removal() offers)."""
    r = removal(kind, name)
    if r['used_by'] and not force:
        raise ValueError(f"{key(kind, name)} is used by {', '.join(r['used_by'])}; remove or change those first, or remove it anyway (--force)")
    extra = [s for s in with_skills if s in r['came_with']]
    unknown = [s for s in with_skills if s not in r['came_with']]
    if unknown:
        raise ValueError(f"{', '.join(unknown)} didn’t come with {key(kind, name)}, or something else still uses it")
    lk = lock()
    gone = [(kind, name)] + [('skill', s) for s in extra]
    for kd, n in gone:
        _installed_file(kd, n).unlink(missing_ok=True)
        lk['items'].pop(key(kd, n), None)
    _save_lock(lk)
    return {'removed': [key(kd, n) for kd, n in gone], 'still_offered': [s for s in r['came_with'] if s not in extra]}


def copy(kind: str, name: str, new: str) -> dict:
    """Copies an installed item to yours under a new name, without its store keys, so you can change it
    freely. The store's copy stays as it is."""
    f = _installed_file(kind, name)
    if not f.is_file():
        raise ValueError(f'{key(kind, name)} is not installed from the store')
    if not validate.NAME.match(new or ''):
        raise ValueError('a name is letters, digits and dashes, such as My-accessibility')
    in_use = _taken(kind, new) or ('the store' if _installed_file(kind, new).exists() else None)
    if in_use:
        raise ValueError(f"{new} is already the name of a {KINDS[kind]['label']} ({in_use}); pick another")
    text = f.read_text()
    drop = ('version', 'author', 'min-plugin')
    if kind == 'skill':
        lines, fence = [], 0
        for line in text.splitlines(True):
            if line.strip() == '---':
                fence += 1
            elif fence == 1:
                k = line.split(':', 1)[0].strip()
                if k in drop:
                    continue
                if k == 'name':
                    line = f'name: {new}\n'
            lines.append(line)
        text = ''.join(lines)
    else:
        text = ''.join(f'name = {json.dumps(new)}\n' if re.match(r'\s*name\s*=', line) else line
                       for line in text.splitlines(True) if not re.match(r'\s*(version|author|min-plugin)\s*=', line))
    bad = KINDS[kind]['validate'](text)
    if bad:
        raise ValueError('the copy wouldn’t pass its checks: ' + '; '.join(bad))
    target = _yours_dir(kind) / f"{new}{KINDS[kind]['ext']}"
    _write_all([(target, text, False)])
    return {'copied': key(kind, name), 'to': str(target)}


# ---------------------------------------------------------------------------------------------------------------
# Publishing: prepare one of yours for the store in a clone of the repository. It never sends anything:
# opening the pull request publishes your text under your name, so that stays with you.

def _with_keys(kind: str, text: str, keys: dict) -> str:
    """The file with the store keys set (replacing any already there)."""
    if kind == 'skill':
        lines = text.splitlines(True)
        if not lines or lines[0].strip() != '---':
            raise ValueError('the skill has no frontmatter to add the store keys to')
        end = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == '---'), None)
        if end is None:
            raise ValueError('the skill’s frontmatter has no closing ---')
        head = [line for line in lines[1:end] if line.split(':', 1)[0].strip() not in keys]
        return ''.join([lines[0]] + head + [f'{k}: {v}\n' for k, v in keys.items()] + lines[end:])
    body = ''.join(line for line in text.splitlines(True) if not re.match(r'\s*(version|author|min-plugin)\s*=', line))
    if not body.endswith('\n'):
        body += '\n'
    return body + ''.join(f'{k} = {json.dumps(v)}\n' for k, v in keys.items())


def publish(kind: str, name: str, into, author: str, version: str | None = None) -> dict:
    """Copies one of your skills or routines into <clone>/Store/counsel-review/, with version, author and
    min-plugin, checks it, rebuilds store.json, and returns the commands to open the pull request."""
    import shlex
    author = (author or '').strip()
    if not author:
        raise ValueError('store publish needs --author: the name to publish under, such as your GitHub handle (it is never guessed)')
    if '\n' in author or len(author) > 100:
        raise ValueError('the author must be one short line')
    src = _yours_dir(kind) / f"{name}{KINDS[kind]['ext']}"
    if not src.is_file():
        raise ValueError(f"you have no {KINDS[kind]['label']} named {name} ({src}); only your own can be published")
    clone = Path(into).expanduser().resolve()
    folder = clone / PATH
    if not (clone / '.git').exists() or not folder.is_dir():
        raise ValueError(f'{clone} is not a clone of Claude-DLC (it has no {PATH}/); clone {REPO} and pass its folder')
    target = folder / KINDS[kind]['folder'] / f"{name}{KINDS[kind]['ext']}"
    old = target.read_text() if target.is_file() else None
    if version is None:
        if old is None:
            version = '1.0.0'
        else:
            ma, mi, _ = validate.semver(KINDS[kind]['meta'](old)['version'])
            version = f'{ma}.{mi + 1}.0'
    text = _with_keys(kind, src.read_text(), {'version': version, 'author': author, 'min-plugin': plugin_version()})
    if old is not None and validate.semver(version) <= validate.semver(KINDS[kind]['meta'](old)['version']):
        raise ValueError(f"the store already has {name} at {KINDS[kind]['meta'](old)['version']}; publish a higher version")
    bad = item_problems(kind, name, text)
    if bad:
        raise ValueError('it wouldn’t pass the store’s checks: ' + '; '.join(bad))
    index = folder / 'store.json'
    old_index = index.read_text() if index.is_file() else None
    try:
        _atomic(target, text)
        write_index(folder)
        problems = check_folder(folder)
    except Exception:
        if old is None:
            target.unlink(missing_ok=True)
        else:
            _atomic(target, old)
        if old_index is not None:
            _atomic(index, old_index)
        raise
    branch = f'store/{kind}-{name}'
    what = f"{'add' if old is None else 'update'} {kind} {name} {version}"
    rel = target.relative_to(clone).as_posix()
    body = f"Adds the {KINDS[kind]['label']} {name} {version} by {author} to the Counsel Review store."
    commands = [
        f'cd {shlex.quote(str(clone))}',
        f'git switch -c {branch}',
        f'git add {rel} {PATH}/store.json',
        f'git commit -m {shlex.quote("store: " + what)}',
        f'git push -u origin {branch}',
        f'gh pr create --repo QuantumCompiler/Claude-DLC --title {shlex.quote("store: " + what)} '
        f'--body {shlex.quote(body)}',
    ]
    return {'written': [str(target), str(index)], 'version': version, 'problems': problems, 'commands': commands,
            'note': 'Nothing was committed or sent. Read the file, then run these commands yourself to open the pull '
                    'request (git push needs a fork if you can’t push to the repository).'}
