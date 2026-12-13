"""counsel-review's store: review skills and routines shared in this plugin's repository (Store/counsel-review/),
installed by choice, pinned to one commit and checked byte for byte.

KINDS is the one table that knows what a kind is. Everything else here (the index, fetching, the lock,
install, update, remove, copy) works the same for every kind; a new kind is a row: a store folder, a file
extension, a validator over the file's text, a reader for its store keys, and where it installs."""
import hashlib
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


def _builtin_skills() -> set:
    return {f.stem for f in paths.builtin_skills_dir().glob('*.md')}


def _builtin_routines() -> set:
    return {f.stem for f in paths.builtin_routines_dir().glob('*.toml')}


KINDS = {
    'skill': {'folder': 'skills', 'ext': '.md', 'validate': validate.skill_file, 'meta': _skill_meta,
              'builtins': _builtin_skills, 'label': 'review skill'},
    'routine': {'folder': 'routines', 'ext': '.toml', 'validate': validate.routine_file, 'meta': _routine_meta,
                'builtins': _builtin_routines, 'label': 'routine'},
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
    meta = k['meta'](text)
    out += validate.store_meta(meta)
    if not validate.NAME.match(name):
        out.append(f'the file name {name!r} must be lowercase letters, digits and dashes')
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
    the store keys; names are unique per kind and no built-in's; a changed file has a higher version than on
    main (the store folder as it is on main, when given); a routine's skills exist in the store or among the
    built-ins; store.json is up to date."""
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
        if name in k['builtins']():
            out.append(f"{where}: {name} is the name of a built-in {k['label']}; pick another name")
        seen.setdefault(kind, set()).add(name)
        if main is not None:
            old = Path(main) / where
            if old.is_file() and old.read_bytes() != f.read_bytes():
                new_v, old_v = k['meta'](text)['version'], k['meta'](old.read_text())['version']
                if validate.semver(new_v) <= validate.semver(old_v):
                    out.append(f'{where}: it changed, so its version must go up from {old_v} (it is {new_v})')
    skills = seen.get('skill', set()) | _builtin_skills()
    for kind, name, f in _files(folder):
        if kind == 'routine' and f.suffix == '.toml':
            missing = [s for s in KINDS['routine']['meta'](f.read_text())['requires'] if s not in skills]
            if missing:
                out.append(f"routines/{f.name}: no review skill named {', '.join(missing)} in the store or built in")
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
