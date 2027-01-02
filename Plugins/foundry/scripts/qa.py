#!/usr/bin/env python3
"""The QA command line: `run` (a ticket's criteria, with a model to plan, drive and look), `replay` (what a good run
saved, again), `tests` (every saved test of a project: list, run, remove, back, save into the project, use), `export` (a replay file as an XCUITest
file), `allow`, `check`, `smoke`, `verify` and `cleanup`. Only `run` calls a model; verdicts are always plain code."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from counsel_core import paths  # noqa: E402
from qa_core import QaError, Stopped, axe, background, library, observe, problems, record, session, smoke, xcuitest  # noqa: E402

EXIT = {'ok': 0, 'pass': 0, 'gone': 0, 'crashed': 1, 'failed': 1, 'fail': 1, 'still there': 1, 'could not check': 2,
        'ask': 3}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['web']:  # web pages have commands of their own, with a parser of their own
        from qa_core import web
        return web.main(argv[1:])
    parser = argparse.ArgumentParser(prog='qa.py', description='Build an iOS app and try it in a simulator of its own.')
    sub = parser.add_subparsers(dest='command', required=True, metavar='{run,replay,tests,export,allow,check,smoke,verify,cleanup}')
    t = sub.add_parser('tests', help="a project's saved tests: list them, run them, remove one, step back, or keep a tester's problem")
    t.add_argument('action', nargs='?', choices=('list', 'run', 'remove', 'back', 'save', 'use', 'keep'), default='list')
    t.add_argument('ticket', nargs='?', help='a ticket number, a name from the list or a file; `run` and `save` take `all`, or `problems` for '
                   'every saved problem; `keep`: the number of a problem in the report')
    t.add_argument('--copy', choices=('mine', 'project'), help='use: which of two differing copies counts')
    t.add_argument('--project', required=True)
    t.add_argument('--run', help="keep: the folder of the tester's report")
    t.add_argument('--commit', default='HEAD')
    t.add_argument('--config', help='a qa.toml other than the project\'s')
    t.add_argument('--out', help='run: where the reports go')
    t.add_argument('--allow-network', action='store_true', help='the user said yes to an app that uses the network')
    t.add_argument('--asked', action='store_true', help='the user said yes: to building and running, to removing, or to saving')
    t.add_argument('--screens', action='store_true', help='back: the screen tests, not the criterion tests')
    x = sub.add_parser('export', help="write a ticket's replay file as an XCUITest, with no model and no simulator")
    x.add_argument('--project', required=True)
    x.add_argument('--ticket', required=True, help='a ticket number or a file')
    x.add_argument('--config', help='a qa.toml other than the project\'s')
    x.add_argument('--out', help='the Swift file, outside the project; default: in Foundry\'s data folder')
    r = sub.add_parser('run', help="test a ticket's acceptance criteria in the app")
    again = sub.add_parser('replay', help="run a ticket's replay file again, with no model")
    for p in (r, again):
        p.add_argument('--project', required=True)
        p.add_argument('--ticket', required=True, help='a ticket number or a file')
        p.add_argument('--commit', default='HEAD')
        p.add_argument('--config', help='a qa.toml other than the project\'s')
        p.add_argument('--out', help='where the report, traces and screenshots go')
        p.add_argument('--allow-network', action='store_true', help='the user said yes to an app that uses the network')
        p.add_argument('--asked', action='store_true', help='the user said yes to building and running this project')
    r.add_argument('--max-usd', type=float, help='the run\'s cap for model calls')
    sub.add_parser('allow', help='record the user\'s yes to building and running a project, in every working '
                   'copy of its repository on this Mac').add_argument(
        '--project', required=True)
    sub.add_parser('check', help="print AXe's state")
    s = sub.add_parser('smoke', help='build a commit, launch it and look at it')
    s.add_argument('--project', required=True)
    s.add_argument('--commit', default='HEAD')
    s.add_argument('--config', help='a qa.toml other than the project\'s')
    s.add_argument('--out', help='where the screenshots and result.json go')
    v = sub.add_parser('verify', help='build a commit and judge a plan\'s criteria in it')
    v.add_argument('--project', required=True)
    v.add_argument('--plan', required=True, help='the criteria, as JSON')
    v.add_argument('--commit', default='HEAD')
    v.add_argument('--config', help='a qa.toml other than the project\'s')
    v.add_argument('--out', help='where the traces, screenshots and result.json go')
    sub.add_parser('cleanup', help='remove what dead runs left')
    sub.add_parser('_watch').add_argument('run')
    sub.add_parser('_tester').add_argument('folder')  # the app's tester run, in a process of its own
    args = parser.parse_args(argv)

    if args.command == 'check':
        print(json.dumps(axe.state(), indent=2))
        return 0
    if args.command == '_tester':
        return 0 if background.run(args.folder, paths.data_dir())['status'] != 'could not run' else 1
    if args.command == '_watch':
        record.watch(args.run)
        return 0
    if args.command == 'cleanup':
        done = record.sweep()
        print(json.dumps({'removed': [d['run'] for d in done if not d['problems']],
                          'kept': [d for d in done if d['problems']]}, indent=2))
        return 0
    if args.command == 'allow':
        try:
            print(json.dumps({'allowed': session.allow(args.project)}, indent=2))
        except (QaError, OSError) as e:
            print(f'qa: {e}', file=sys.stderr)
            return 2
        return 0
    if args.command == 'tests':
        if args.action != 'list' and not args.ticket:
            parser.error(f'tests {args.action} needs a ticket')
        try:
            if args.action == 'keep':
                if not args.run:
                    parser.error('tests keep needs --run, the folder of the report')
                result = problems.keep(args.project, args.run, args.ticket)
            elif args.action == 'list':
                result = library.listing(args.project)
            elif args.action == 'run':
                result = library.run(args.project, args.ticket, args.commit, args.config, args.out,
                                     args.allow_network, args.asked)
            elif args.action == 'remove':
                result = library.remove(args.project, args.ticket, args.asked)
            elif args.action == 'save':
                result = library.save(args.project, args.ticket, args.asked)
            elif args.action == 'use':
                result = library.use(args.project, args.ticket, args.copy)
            else:
                result = library.back(args.project, args.ticket, args.screens)
        except (Stopped, KeyboardInterrupt):
            print('qa: stopped', file=sys.stderr)
            return 130
        except (QaError, OSError) as e:
            result = {'status': 'could not check', 'reason': str(e)}
        print(json.dumps(result, indent=2))
        return EXIT[result['status']]
    if args.command == 'export':
        try:
            result = xcuitest.export(args.project, args.ticket, args.out, args.config)
        except (QaError, OSError) as e:
            result = {'status': 'could not check', 'reason': str(e)}
        print(json.dumps(result, indent=2))
        return EXIT[result['status']]
    try:
        if args.command == 'run':
            result = session.qa(args.project, args.ticket, args.commit, args.config, args.out, args.max_usd,
                                args.allow_network, args.asked)
        elif args.command == 'replay':
            result = session.rerun(args.project, args.ticket, args.commit, args.config, args.out,
                                   args.allow_network, args.asked)
        elif args.command == 'verify':
            result = observe.check(args.project, args.plan, args.commit, args.config, args.out)
        else:
            result = smoke.run(args.project, args.commit, args.config, args.out)
    except (Stopped, KeyboardInterrupt):
        print('qa: stopped', file=sys.stderr)
        return 130
    print(json.dumps(result, indent=2))
    return EXIT[result['status']]


if __name__ == '__main__':
    sys.exit(main())
