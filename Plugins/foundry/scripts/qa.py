#!/usr/bin/env python3
"""The QA simulator runner's command line: `check`, `smoke` and `cleanup`. Plain code, no model."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qa_core import Stopped, axe, record, smoke  # noqa: E402

EXIT = {'ok': 0, 'crashed': 1, 'failed': 1, 'could not check': 2}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='qa.py', description='Build an iOS app and try it in a simulator of its own.')
    sub = parser.add_subparsers(dest='command', required=True, metavar='{check,smoke,cleanup}')
    sub.add_parser('check', help="print AXe's state")
    s = sub.add_parser('smoke', help='build a commit, launch it and look at it')
    s.add_argument('--project', required=True)
    s.add_argument('--commit', default='HEAD')
    s.add_argument('--config', help='a qa.toml other than the project\'s')
    s.add_argument('--out', help='where the screenshots and result.json go')
    sub.add_parser('cleanup', help='remove what dead runs left')
    sub.add_parser('_watch').add_argument('run')
    args = parser.parse_args(argv)

    if args.command == 'check':
        print(json.dumps(axe.state(), indent=2))
        return 0
    if args.command == '_watch':
        record.watch(args.run)
        return 0
    if args.command == 'cleanup':
        done = record.sweep()
        print(json.dumps({'removed': [d['run'] for d in done if not d['problems']],
                          'kept': [d for d in done if d['problems']]}, indent=2))
        return 0
    try:
        result = smoke.run(args.project, args.commit, args.config, args.out)
    except (Stopped, KeyboardInterrupt):
        print('qa: stopped', file=sys.stderr)
        return 130
    print(json.dumps(result, indent=2))
    return EXIT[result['status']]


if __name__ == '__main__':
    sys.exit(main())
