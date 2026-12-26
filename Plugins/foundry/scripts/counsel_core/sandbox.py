"""What a Claude Code run of its own may touch. It reads other people's code with nobody watching, so it gets
the folders its job needs and nothing else: none of your or the project's Claude Code settings (their allow rules,
hooks and plugins would reach it), Foundry's agents given on the command line, and no permission to ask for."""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import catalog, paths


def _around(path: Path, folder: Path) -> bool:
    """Whether path is the folder or one above it."""
    return path == folder or path in folder.parents


def readable(path) -> bool:
    """Whether something a person attached may be read: not the home folder or above it, and nothing in or
    around the Claude Code settings folder or Foundry's data."""
    p = Path(path).resolve()
    home = Path.home().resolve()
    config = Path(os.environ.get('CLAUDE_CONFIG_DIR') or home / '.claude').resolve()
    data = paths.data_dir().resolve()
    return not (_around(p, home) or _around(p, config) or _around(p, data)
                or p.is_relative_to(config) or p.is_relative_to(data))


def skill_folders(skill_paths) -> list:
    """The folders the review skill files sit in, never one holding the whole home or data folder."""
    home, data = Path.home().resolve(), paths.data_dir().resolve()
    out = []
    for s in skill_paths:
        d = Path(s).resolve().parent
        if not (_around(d, home) or _around(d, data)) and str(d) not in out:
            out.append(str(d))
    return out


def agents() -> str:
    """Foundry's review agents as --agents takes them, named as the review's steps name them. Passed this
    way because a run without your settings has no installed plugins."""
    out = {}
    for f in sorted((paths.PLUGIN_ROOT / 'agents').glob('counsel-*.md')):
        text = f.read_text()
        meta = catalog.frontmatter(text)
        d = {'description': meta.get('description', f.stem), 'prompt': text.split('\n---\n', 1)[-1].strip(),
             'tools': [t.strip() for t in meta.get('tools', '').split(',') if t.strip()]}
        if meta.get('maxTurns'):
            d['maxTurns'] = int(meta['maxTurns'])
        out[f'foundry:{f.stem}'] = d
    return json.dumps(out)


def command(claude: str, prompt: str, tools: list, folders: list, files: list = (), edit: list = ()) -> list:
    """The command line: dontAsk, so only what is under the working folder, `folders` and `files` can be read,
    `edit` written (Edit rules cover every file-writing tool), and Foundry's own script run."""
    script = paths.PLUGIN_ROOT / 'scripts' / 'counsel.py'
    allowed = (['Agent'] if 'Agent' in tools else []) + [f'Edit(/{d}/**)' for d in edit] \
        + [f'Read(/{f})' for f in files] + [f'Bash(python3 "{script}" *)', f'Bash(python3 {script} *)']
    argv = [claude, '-p', prompt, '--permission-mode', 'dontAsk', '--setting-sources', '',
            '--tools', ','.join(tools)]
    if 'Agent' in tools:
        argv += ['--agents', agents()]
    for d in folders:
        argv += ['--add-dir', str(d)]
    return argv + ['--allowedTools', *allowed, '--strict-mcp-config', '--no-session-persistence',
                   '--output-format', 'text']
