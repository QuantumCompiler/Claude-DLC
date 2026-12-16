"""The `ticket` routine's check: the checks of whichever projects have uncommitted changes.

Each changed project runs the `check` commands of its own routine in ../routines, so they are written once. The
queue is always checked. A changed file of a project with no routine here fails. Standard library only.
"""
import pathlib
import subprocess
import sys
import tomllib

PROJECTS = {
    'Plugins/charter/': 'charter', 'Plugins/orchestra/': 'orchestra', 'Plugins/foundry/': 'foundry',
    'Ink/': 'ink', 'Store/counsel-review/': 'store',
}
SHARED = 'python3 -m unittest discover -s Shared/projects'
QUEUE = 'python3 Plugins/charter/scripts/atlas.py check --config .claude/charter/atlas.json'
ROUTINES = pathlib.Path(__file__).resolve().parent.parent / 'routines'


def git(*args):
    out = subprocess.run(['git', *args, '-z'], capture_output=True, text=True, check=True).stdout
    return [p for p in out.split('\0') if p]


def commands(changed, untracked):
    """(the commands to run, the changed files nothing here can check)."""
    names, shared, unknown = [], False, []
    for path in sorted({*changed, *untracked}):
        # someone else's untracked work, left alone
        if path in untracked and path.startswith('Plugins/counsel-review/'):
            continue
        project = next((r for prefix, r in PROJECTS.items() if path.startswith(prefix)), None)
        if project:
            if project not in names:
                names.append(project)
        elif path.startswith('Shared/'):
            shared = True
        elif path.startswith(('Plugins/', 'MCP/', 'Skills/', 'Store/')):
            unknown.append(path)
    run = [c for n in names for c in tomllib.loads((ROUTINES / f'{n}.toml').read_text())['check']]
    return run + ([SHARED] if shared else []) + [QUEUE], unknown


def main():
    run, unknown = commands(git('diff', '--name-only', 'HEAD'), git('ls-files', '--others', '--exclude-standard'))
    if unknown:
        print('no check is known for: ' + ', '.join(unknown[:10]))
        return 1
    for c in run:
        print(f'$ {c}', flush=True)
        code = subprocess.run(c, shell=True).returncode
        if code:
            print(f'failed (exit {code}): {c}')
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
