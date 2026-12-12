#!/usr/bin/env python3
"""counsel-review's helper. Every subcommand prints one JSON object; a failure prints {"error": ...} and exits 1."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from counsel_core import catalog, routines  # noqa: E402

COMMANDS = {}


def command(name):
    def wrap(fn):
        COMMANDS[name] = fn
        return fn
    return wrap


@command('routines')
def cmd_routines(a):
    if a.action == 'list':
        out = []
        for n in routines.names():
            r = routines.load(n)
            out.append({'name': n, 'skills': r['skills'], 'hunter': r['hunter'], 'min_level': r['min_level']})
        return {'routines': out}
    if a.action == 'show':
        if not a.name:
            raise ValueError('routines show needs a routine name')
        r = routines.load(a.name)
        r['pool'] = [s['name'] for s in catalog.pool(r)]
        return r
    raise ValueError(f'unknown routines action {a.action!r}')


@command('skills')
def cmd_skills(a):
    return {'skills': list(catalog.skills().values())}


def parser():
    p = argparse.ArgumentParser(prog='counsel.py')
    sub = p.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('routines')
    r.add_argument('action', choices=['list', 'show'])
    r.add_argument('name', nargs='?')
    sub.add_parser('skills')
    return p, sub


def main(argv=None):
    p, _ = parser()
    try:
        a = p.parse_args(argv)
        out = COMMANDS[a.cmd](a)
    except SystemExit:
        raise
    except Exception as e:  # every failure is reported as JSON for the skill to relay
        print(json.dumps({'error': str(e)}))
        return 1
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
