#!/usr/bin/env python3
"""Project Atlas: the plugin's one entry point.

  atlas.py check --config <atlas.json> [--root <dir>]
  atlas.py gate --config <atlas.json> [--root <dir>] [--live <built-files.json>] [--diverged] [--tickets <file>...]
  atlas.py plan --config <atlas.json> [--root <dir>] [--live-files <json>]
  atlas.py published --config <atlas.json> --version <id> [--root <dir>] [--data <dir>]
  atlas.py status --config <atlas.json> [--root <dir>] [--data <dir>]

check  validates the queue of ticket files the config names (source kind "files"): every header,
       the releases, and what ties tickets together. It prints each problem, then
       "<N> tickets, <M> problems", and exits 1 when there are problems.
       --root is the repository the config's paths are relative to (default: the current directory).
gate   decides whether a build may be published. In order, it stops at the first "refuse: <why>" (exit 1): HEAD
       detached; no upstream; upstream cannot be fetched; checkout behind it; a change under the config's
       gate.clean paths; the plugin older than the config's "requires"; with --live (the live page's
       tickets/built-files.json), the plugin older than the one that built it, or its commit not an ancestor of HEAD
       (--diverged overrides these two); the build into <root>/<out> failing or printing CHECKS FAILED.
       An old bare-list live record has no version or commit: a "note:" says so. Success: one "ok:" line, exit 0.
plan   prints one JSON object {"batches", "remove", "unchanged", "bytes"}: the built files that differ from the
       artifact's file list (--live-files: an array, or an object with "files", of {"path", "sha256", "size"}), in
       batches that each fit a publish call (256 files, 64 MiB, 32 MiB a file), and the live tickets/ files the
       build no longer has. Without --live-files everything is new, index.html in the first batch; otherwise
       index.html is in the last.
published  records what went out (version, commit, plugin version, UTC time, hash of the sources) in
       <data>/published/. --data defaults to $CLAUDE_PLUGIN_DATA.
status prints "current", "stale: <what changed>" or "never published": the config, the documents, the queue
       folder and the git tags against the record. A github or jira tracker is not fetched, and the line says so.
The build records its plugin version and commit in <out>/tickets/built-files.json.
Standard library only.
"""
import argparse, json, os, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / 'atlas_core'))
import backlog, gate, plan


def check(args):
    try:
        cfg = json.loads(pathlib.Path(args.config).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        sys.exit(f'{args.config}: cannot be read: {e}')
    src = cfg.get('source') or {}
    if src.get('kind') != 'files' or not src.get('dir'):
        sys.exit('check reads a queue of ticket files: the config needs "source": {"kind": "files", "dir": "<queue folder>"}')
    T, probs = backlog.scan(os.path.join(str(pathlib.Path(args.root).resolve()), src['dir']))
    for p in probs: print(p)
    print(f'{len(T)} tickets, {len(probs)} problems')
    return 1 if probs else 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='command', required=True)
    c = sub.add_parser('check', help="validate the queue's ticket files")
    c.add_argument('--config', required=True); c.add_argument('--root', default='.')
    g = sub.add_parser('gate', help='refuse unless the build may be published')
    g.add_argument('--config', required=True); g.add_argument('--root', default='.')
    g.add_argument('--live', help="the live page's tickets/built-files.json, as read from the artifact")
    g.add_argument('--diverged', action='store_true', help="publish although the live page's plugin or commit is not behind this one")
    g.add_argument('--tickets', nargs='*', help='saved Jira search results, passed to the build')
    p = sub.add_parser('plan', help='print the files to publish, in batches, and the files to remove')
    p.add_argument('--config', required=True); p.add_argument('--root', default='.')
    p.add_argument('--live-files', help="the artifact's file list, as JSON; without it everything is new")
    u = sub.add_parser('published', help='record what was published')
    u.add_argument('--config', required=True); u.add_argument('--root', default='.')
    u.add_argument('--version', required=True, help="the artifact's version id"); u.add_argument('--data', help='default: $CLAUDE_PLUGIN_DATA')
    s = sub.add_parser('status', help='say whether what was published is current')
    s.add_argument('--config', required=True); s.add_argument('--root', default='.'); s.add_argument('--data', help='default: $CLAUDE_PLUGIN_DATA')
    args = ap.parse_args(argv)
    return {'check': check, 'gate': gate.gate, 'plan': plan.plan, 'published': plan.published, 'status': plan.status}[args.command](args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
