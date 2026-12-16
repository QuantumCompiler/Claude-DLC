"""Which project a review belongs to, and the count of reviews the hub shows for it. Nothing here raises or
fails a review: when the project cannot be worked out, the review simply has none."""
from __future__ import annotations

import json
from pathlib import Path

from . import forge, paths, project_key

PLUGIN = 'foundry'


def _from_link(target) -> dict | None:
    """The project of the repository a PR/MR link points at."""
    info = forge.parse_target(target)
    if not info['host'] or not info['repo']:
        return None
    return project_key.from_remote(f"https://{info['host']}/{info['repo']}")


def of_review(root, target=None, clone=False, diff_only=False) -> dict | None:
    """The project of the repository being reviewed, never of a temporary checkout. root: the user's repository,
    or the fresh clone when clone is set; None for a diff-only review, which is built from the PR/MR link."""
    try:
        if diff_only or root is None:
            return _from_link(target)
        project = project_key.identify(root)
        if not clone:
            return project
        project = dict(project, path='', common_dir=None, parent=None, aliases=[])
        if project.get('kind') in ('id', 'remote'):
            return project
        return _from_link(target)
    except Exception:
        return None


def is_clone(root) -> bool:
    """Whether a review's folder is one of the fresh clones made for a review."""
    try:
        return bool(root) and Path(root).resolve().is_relative_to(paths.local_dir('clones').resolve())
    except OSError:
        return False


class Keys:
    """The project of a saved review: the one it carries; else, for an older one, that of its folder (if still
    there) or of its PR/MR link; else none. What is worked out is written into the review, once."""

    def __init__(self):
        self.seen: dict = {}
        self.new: dict = {}  # projects given to older reviews just now: the hub is told of them

    def __call__(self, d, state: dict) -> tuple[str, str]:
        key = state.get('project_key')
        if key:
            return key, (state.get('project') or {}).get('name') or key
        i = state.get('inputs') or {}
        root = state.get('repo_root') or ''
        at = (root, i.get('target') if i.get('mode') == 'peer' else None)
        if at not in self.seen:
            found = None
            if root and Path(root).is_dir():
                found = of_review(root, at[1], clone=is_clone(root))
            if found is None and at[1]:
                found = of_review(None, at[1], diff_only=True)
            self.seen[at] = found
        found = self.seen[at]
        if not found or not found.get('key'):
            return '', ''
        try:
            tmp = d / 'state.json.tmp'
            tmp.write_text(json.dumps(state | {'project_key': found['key'], 'project': found}, indent=2))
            tmp.replace(d / 'state.json')
            self.new[found['key']] = found
        except OSError:
            pass
        return found['key'], found.get('name') or found['key']


def here(cwd) -> str:
    """The key of the project the session's folder is in; '' without one."""
    try:
        return project_key.identify(cwd).get('key') or '' if cwd else ''
    except Exception:
        return ''


def _count(key: str) -> int:
    n = 0
    for d in paths.local_dir('runs').iterdir():
        try:
            if json.loads((d / 'state.json').read_text()).get('project_key') == key:
                n += 1
        except (OSError, ValueError, AttributeError):
            continue
    return n


def register(project) -> None:
    """Writes the project's entry for this plugin in the hub: the number of its reviews, nothing else."""
    try:
        if not project:
            return
        hub = project_key.hub_root(paths.data_dir())
        if hub is None:
            return
        project_key.register(hub, PLUGIN, project, summary=[{'label': 'reviews', 'value': _count(project['key'])}],
                             route='reviews')
    except Exception:
        return
