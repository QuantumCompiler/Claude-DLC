"""What the phone reads of the other plugins (page_server.py): the named read routes below, and nothing else.

A plugin, or a route of one, that is not listed here is not on the phone. Every answer is JSON and goes out with no
folder of this computer in it. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import unquote

SHOWN = frozenset({'atelier', 'charter', 'compass', 'foundry'})  # in the phone's navigation
# The routes each plugin's app may be asked, exactly as written. Charter has no app, so no route.
READS = {
    'atelier': frozenset({'api/ping', 'api/projects', 'api/listing', 'api/item'}),
    'compass': frozenset({'api/projects', 'api/listing', 'api/item'}),
    # A part of what Foundry's own phone may read (counsel_core/phone.py). Not its two polls, api/ping and api/state:
    # its page works without them.
    'foundry': frozenset({
        'api/overview','api/search', 'api/reviews', 'api/review', 'api/review/markdown',
        'api/starter', 'api/routines', 'api/routine', 'api/skill', 'api/settings', 'api/create/kinds', 'api/projects',
        'api/implementations', 'api/implementation', 'api/builds', 'api/build', 'api/library',
    }),
}
READ_ONLY = 'Read only on your phone: do this on your Mac.'
NOT_READ = 'This could not be read here: open it on your Mac.'
# Fields that hold a path: one given whole is cut to its last name, whatever folder it starts at.
PATH_KEYS = frozenset({'attach', 'clone', 'context', 'cwd', 'dir', 'file', 'folder', 'markdown', 'out', 'path',
                       'project', 'repo', 'repo_root', 'root'})


def _top_folders() -> list:
    """The names an absolute path starts with: the usual ones, and what is at the top of this computer's disk."""
    names = {'Applications', 'Library', 'System', 'Users', 'Volumes', 'bin', 'cores', 'dev', 'etc', 'home', 'mnt',
             'opt', 'private', 'sbin', 'srv', 'tmp', 'usr', 'var'}
    try:
        names.update(os.listdir('/'))
    except OSError:
        pass
    return sorted(names, key=len, reverse=True)


# One folder of a path and its "/". Spaces and brackets are part of a name; "and/or" is two words.
FOLDER = r'''(?:[^/\n\r"`<>|:']|'(?![\s),.\]]|$))*(?!(?<= and)/or\b)/'''
# Not a part of a web address or of a relative path.
ABSOLUTE = re.compile(r'(?<![\w.~%/-])/(?:' + '|'.join(map(re.escape, _top_folders())) + r')/(?:' + FOLDER + r')*')
FROM_HOME = re.compile(r'(?<![\w./-])~[\w-]*/(?:' + FOLDER + r')*')
FILE_ADDRESS = re.compile(r'\b(?:file:/{1,3}(?:localhost/)?|[a-z][a-z0-9+.-]{0,30}://file/+)(?:' + FOLDER + r')*', re.I)
WORD = re.compile(r'''[^\s"'`<>]+''')  # where an encoded path ("%2F" for "/") is looked for
# The name Claude gives a folder's transcripts: the path with "-" for each "/".
TRANSCRIPTS = re.compile(r'(?<![\w-])-(?:Users|home|private|Volumes|var|tmp|opt)-[\w.-]+')


def listed(name: str, rest: str) -> bool:
    """Whether GET /p/<name>/<rest> is one the phone may make: the app's page, its look, its built files, or a
    named read route."""
    if name not in READS:
        return False
    if rest in ('', 'custom.css') or rest in READS[name]:
        return True
    plain = unquote(rest)
    return (rest.startswith('assets/') and '..' not in plain.split('/')
            and not any(ord(c) < 32 or ord(c) == 127 for c in plain))


def _last(path: str) -> str:
    return path.rstrip('/').rsplit('/', 1)[-1]


def _cut(found: re.Match) -> str:
    """Nothing of the folders matched, so what follows them, the last name, is left; of a path that ended in "/",
    its last name."""
    after = found.string[found.end():found.end() + 1]
    if after and not after.isspace() and after not in '"\'`<>|:;,)]}':
        return ''
    return _last(found[0])


def _encoded(found: re.Match) -> str:
    word = found[0]
    if '%2f' not in word.lower() and '%252f' not in word.lower():
        return word
    plain = unquote(unquote(word))
    short = _reduced(plain)
    return word if short == plain else short


def _reduced(s: str) -> str:
    """`s` with each path in it cut to its last name."""
    for pattern in (FILE_ADDRESS, ABSOLUTE, FROM_HOME):
        s = pattern.sub(_cut, s)
    s = TRANSCRIPTS.sub(lambda m: m[0].rstrip('-').rsplit('-', 1)[-1], s)
    return WORD.sub(_encoded, s)


def clean(value, folders: list):
    """`value` with no folder of this computer in it: a registered project's becomes its name, the home folder "~",
    and any other path its last name. `folders` is [(folder, what stands for it)]."""
    known = {}
    for folder, short in [*folders, (str(Path.home()), '~')]:
        if not os.path.isabs(folder) or len(folder.rstrip('/')) < 2:
            continue
        for form in (folder.rstrip('/'), os.path.realpath(folder)):
            known.setdefault(form.lower(), short)  # macOS takes a folder's name in either case
    order = sorted(known, key=len, reverse=True)

    def text(s: str) -> str:
        s = FILE_ADDRESS.sub(_cut, s)  # before a folder inside one is given its short name
        for folder in order:
            s = re.sub(r'(?<![\w.~%-])' + re.escape(folder) + r'(?![\w-])(?!\.\w)', lambda _: known[folder], s,
                       flags=re.I)
        return _reduced(s)

    def walk(v, key=None):
        if isinstance(v, str):
            if key in PATH_KEYS and v.startswith(('/', '~/', 'file:')) and '\n' not in v:
                return known.get(v.rstrip('/').lower()) or _last(v)
            return text(v)
        if isinstance(v, list):
            return [walk(x, key) for x in v]
        if isinstance(v, dict):
            return {walk(k): walk(x, k) for k, x in v.items()}
        return v

    return walk(value)


def answer(name: str, rest: str, kind: str, body: bytes, folders: list) -> bytes | None:
    """A plugin's answer as the phone gets it, or None when it is not JSON."""
    if not kind.lower().startswith('application/json'):
        return None
    try:
        value = json.loads(body)
        if name == 'foundry' and rest == 'api/settings' and isinstance(value, dict) and 'error' not in value:
            value = {**value, 'phone': None, 'remote': True}  # what Foundry's own phone is told
        return json.dumps(clean(value, folders)).encode()
    except (ValueError, RecursionError):
        return None
