"""The only git a review agent runs: `counsel.py git [-C <folder>] <subcommand> …`, read-only subcommands.

A reviewer reads other people's code, so what it runs may be chosen by that code (a prompt injection). Plain
`git *` lets such a command run anything (`-c core.pager=…`, aliases, `config`, hooks). Here the only option
before the subcommand is -C, the subcommand is one that reads, options that write a file or start another program
are refused, and git runs with the repository's helpers switched off. In a job pack run COUNSEL_GIT_ROOTS lists
the folders the agents may read, and -C must name one of them or a folder inside."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

SUBCOMMANDS = ('diff', 'log', 'show', 'blame', 'ls-files', 'rev-parse', 'cat-file', 'merge-base')
# git accepts any unambiguous start of a long option, so the start of one of these is refused too
BANNED = ('--output', '--output-directory', '--ext-diff', '--textconv', '--filters', '--open-files-in-pager',
          '--no-index', '--show-signature', '--contents')
# no helper the repository's settings could name; and no bare repository that a change carries as plain files
SAFE = ('--no-pager', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null',
        '-c', 'safe.bareRepository=explicit')
DIFFING = {'diff': ('--no-ext-diff', '--no-textconv'), 'log': ('--no-ext-diff', '--no-textconv'),
           'show': ('--no-ext-diff', '--no-textconv'), 'blame': ('--no-textconv',)}
TIMEOUT = 120
# `git diff` given a file outside the repository compares it as if --no-index were there, so no argument may point
# outside: not absolute (alone or attached to an option) and with no `..` step. Revisions like a..b are fine.
OUTSIDE = re.compile(r'^/|^-[A-Za-z]/|=/|(^|[/=])\.\.(/|$)|^-[A-Za-z]\.\.(/|$)')


def _allowed_folder(folder: list) -> None:
    roots = os.environ.get('COUNSEL_GIT_ROOTS')
    if roots is None:
        return
    allowed = [Path(r).resolve() for r in roots.split(os.pathsep) if r]
    path = Path(folder[1]).resolve() if folder else None
    if path is None or not any(path == r or path.is_relative_to(r) for r in allowed):
        raise ValueError('git here needs -C with the folder under review (or one inside it)')
    # git looks upward for the repository: the one it opens must be readable too
    top = subprocess.run(['git', *SAFE, '-C', str(path), 'rev-parse', '--show-toplevel'], capture_output=True,
                         text=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT).stdout.strip()
    if top and not any(Path(top).resolve().is_relative_to(r) for r in allowed):
        raise ValueError('that folder belongs to a repository outside the review; read its files directly')


def command(args: list) -> list:
    """The git command line for these arguments, or ValueError saying what is refused."""
    rest = list(args)
    folder = []
    if len(rest) >= 2 and rest[0] == '-C':
        folder, rest = rest[:2], rest[2:]
    if not rest or rest[0] not in SUBCOMMANDS:
        raise ValueError(f"git here runs only {', '.join(SUBCOMMANDS)}, with at most -C <folder> before it")
    _allowed_folder(folder)
    sub, options = rest[0], rest[1:]
    for a in options:
        if OUTSIDE.search(a):
            raise ValueError(f'git {sub}: {a} points outside the repository; give paths relative to it')
    for a in options:
        if a == '--':
            break
        name = a.split('=', 1)[0]
        if name.startswith('--') and len(name) > 2 and any(b.startswith(name) for b in BANNED):
            raise ValueError(f'git {sub}: {a} is not allowed in a review')
    return ['git', *SAFE, *folder, sub, *DIFFING.get(sub, ()), *options]


def run(args: list) -> str:
    env = {k: v for k, v in os.environ.items() if k not in ('GIT_EXTERNAL_DIFF', 'GIT_CONFIG_PARAMETERS')}
    env |= {'GIT_PAGER': 'cat', 'PAGER': 'cat'}
    p = subprocess.run(command(args), capture_output=True, text=True, errors='replace', env=env,
                       timeout=TIMEOUT, stdin=subprocess.DEVNULL)
    if p.returncode and p.stderr.strip():
        raise ValueError(p.stderr.strip()[-600:])
    return p.stdout.rstrip('\n')
