#!/usr/bin/env python3
"""Project Atlas: the plugin's one entry point.

  atlas.py check --config <atlas.json> [--root <dir>]

check  validates the queue of ticket files the config names (source kind "files"): every header,
       the releases, and what ties tickets together. It prints each problem, then
       "<N> tickets, <M> problems", and exits 1 when there are problems.
       --root is the repository the config's paths are relative to (default: the current directory).
Standard library only.
"""
import argparse, json, os, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / 'atlas_core'))
import backlog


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
    args = ap.parse_args(argv)
    return check(args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
