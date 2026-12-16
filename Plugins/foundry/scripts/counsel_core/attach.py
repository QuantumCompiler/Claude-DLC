"""Folders and files a person attaches to one prompt: a message in the Create chat, or the context Claude gets
for one finding's comment. Nothing is kept with a routine or a skill.

items() checks what was attached (each must exist, at most 20); bundle() reads the text files in them into one
block for a model's prompt, with limits so a large folder can't swamp it.
"""
import os
from pathlib import Path

from . import runs

MAX_ITEMS = runs.CONTEXT_MAX
FILE_MAX = 100_000      # characters read from one file
TOTAL_MAX = 300_000     # characters in the whole bundle
FILES_MAX = 60          # files read in all
SKIP_DIRS = {'node_modules', '__pycache__', 'build', 'dist', 'target', 'venv'}


def items(raw) -> list:
    """What was attached, checked: [{path, kind}], each a full path that exists. raw: paths, or {path} items."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError('attachments must be a list of full paths')
    paths = []
    for x in raw:
        p = x.get('path') if isinstance(x, dict) else x
        if not isinstance(p, str) or not p:
            raise ValueError('each attachment needs a full path')
        paths.append(p)
    if len(set(paths)) > MAX_ITEMS:
        raise ValueError(f'attach at most {MAX_ITEMS} folders and files')
    try:
        checked = runs.context_items(paths)
    except ValueError as e:
        raise ValueError(str(e).replace('context: ', 'attachment: ', 1)) from None
    return [{'path': c['path'], 'kind': c['kind']} for c in checked]


def _text(p: Path, room: int):
    """A file's text, cut to room characters; None for a file that isn't text."""
    try:
        with open(p, 'rb') as fh:
            raw = fh.read(min(room, FILE_MAX) * 4 + 4)
    except OSError:
        return None
    if b'\0' in raw[:8192]:
        return None
    try:
        text = raw.decode('utf-8', errors='strict')
    except UnicodeDecodeError as e:
        if e.start < len(raw) - 4:  # not just a character cut at the end of what was read
            return None
        text = raw[:e.start].decode('utf-8')
    return text


def _files(item: dict):
    p = Path(item['path'])
    if item['kind'] == 'file':
        yield p
        return
    for root, dirs, fs in os.walk(p):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d not in SKIP_DIRS)
        for f in sorted(fs):
            if not f.startswith('.'):
                yield Path(root) / f


def bundle(raw) -> dict:
    """The attached files' text as one block for a prompt, each file in <file path="...">…</file>.
    Returns {text, read: [paths], skipped: [{path, why}]}; a cut file says so at its end."""
    its = items(raw)
    parts, read, skipped, used = [], [], [], 0
    for it in its:
        for f in _files(it):
            if len(read) >= FILES_MAX or used >= TOTAL_MAX:
                skipped.append({'path': str(f) if it['kind'] == 'file' else f'the rest of {it["path"]}',
                                'why': f'over the limit for one prompt ({FILES_MAX} files, {TOTAL_MAX // 1000}k characters)'})
                break
            room = TOTAL_MAX - used
            text = _text(f, room)
            if text is None:
                skipped.append({'path': str(f), 'why': 'not a text file'})
                continue
            cut = len(text) > min(room, FILE_MAX)
            text = text[:min(room, FILE_MAX)]
            parts.append(f'<file path="{f}">\n{text}' + ('\n[… cut here: the file goes on]' if cut else '') + '\n</file>')
            read.append(str(f))
            used += len(text)
    if len(skipped) > 20:
        skipped = skipped[:20] + [{'path': f'and {len(skipped) - 20} more', 'why': ''}]
    return {'text': '\n'.join(parts), 'read': read, 'skipped': skipped}
