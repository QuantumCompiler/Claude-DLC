"""Which project a review belongs to, and the count of reviews the hub shows for it. Nothing here raises or
fails a review: when the project cannot be worked out, the review simply has none."""
from __future__ import annotations

import json

from . import forge, paths, project_key

PLUGIN = 'counsel-review'


def _from_link(target) -> dict | None:
    """The project of the repository a PR/MR link points at, built as identify() would for a checkout of it
    whose origin is that repository."""
    info = forge.parse_target(target)
    if not info['host'] or not info['repo']:
        return None
    remote = project_key.normalise_remote(f"https://{info['host']}/{info['repo']}")
    if not remote:
        return None
    identity = 'remote:' + remote
    name = remote.rsplit('/', 1)[-1]
    return {'key': project_key._make_key(name, identity), 'name': project_key._slug(name), 'identity': identity,
            'kind': 'remote', 'remote': remote, 'common_dir': None, 'path': '', 'parent': None, 'aliases': []}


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
