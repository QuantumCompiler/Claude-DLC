#!/usr/bin/env python3
"""Project Atlas: the plugin's one entry point.

  atlas.py check --config <atlas.json> [--root <dir>]
  atlas.py gate --config <atlas.json> [--root <dir>] [--live <built-files.json>] [--diverged] [--tickets <file>...] [--data <dir>]
  atlas.py plan --config <atlas.json> [--root <dir>] [--live-files <json>]
  atlas.py published --config <atlas.json> --version <id> [--root <dir>] [--data <dir>]
  atlas.py status --config <atlas.json> [--root <dir>] [--data <dir>]
  atlas.py build --config <atlas.json> [--root <dir>] [--tickets <file>...] [--data <dir>]
  atlas.py serve --config <atlas.json> [--root <dir>] [--port N] [--background] [--data <dir>]
  atlas.py entry --config <atlas.json> [--root <dir>]
  atlas.py library [--data <dir>] [--set --slug S --url U | --page]
  atlas.py phone-card --addresses <file>
  atlas.py queue next|init --config <atlas.json> [--root <dir>]
  atlas.py queue new --config <atlas.json> [--root <dir>] --title T --type X [--release R] [--priority p1|p2|p3] [--body-file F]
  atlas.py queue priorities --config <atlas.json> [--root <dir>] [--file F]
  atlas.py queue apply-priorities --config <atlas.json> [--root <dir>] [--file F] --token <hex>

check  validates the queue of ticket files the config names (source kind "files"): every header,
       the releases, and what ties tickets together. It prints each problem, then
       "<N> tickets, <M> problems" ("<N> tickets, <C> cancelled, <M> problems" when any are cancelled, N leaving them
       out), and exits 1 when there are problems.
       --root is the repository the config's paths are relative to (default: the current directory).
draft-check tickets  checks what the write routine (charter:spec-to-tickets) left, "new" meaning untracked or added
       since git HEAD, under --root (default: the current directory).
       Usage: atlas.py draft-check tickets --config <atlas.json> [--root <dir>]. It needs a files queue in the config;
       the queue's own check has no problems, at least one ticket file is new, and each new one has
       "## Acceptance criteria" (or "> ## Acceptance criteria") with a list item. It prints one line per problem, then
       "<N> problems", and exits 1 on any.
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
published  records what went out (version, commit, plugin version, UTC time, hash of the sources, project key) in
       <data>/published/. --data defaults to $CLAUDE_PLUGIN_DATA. It also registers the project in the shared hub
       (serve does too, when it has a data folder); a hub that cannot be written never fails the command.
status prints "current", "stale: <what changed>" or "never published": the config, the documents, the queue
       folder and the git tags against the record. A github or jira tracker is not fetched, and the line says so.
build  runs the builder into <root>/<out> (--tickets: saved Jira results), prints its report and exits with its code.
       --data (default $CLAUDE_PLUGIN_DATA; gate takes it too) is where library.json is read: the top bar gets a
       "← Library" link when it records an https://claude.ai/ url, and none otherwise.
serve  serves <root>/<out> on 127.0.0.1 only (--port, default any free one) and prints "http://127.0.0.1:<port>/index.html".
       Nothing outside the folder is served (404). --background starts it detached, prints the same line and returns;
       a server already answering for the folder is reused (its state is kept in <--data>/serve/, default
       $CLAUDE_PLUGIN_DATA). No built index.html: it stops saying so.
queue  next: the ready tickets in build order, "#<n> <priority> <release> <title>" each, or "nothing ready".
       init: writes an empty queue (releases.md, tickets/) where source.dir points; refuses if one is there.
       new --title T --type story|task|bug [--release R] [--priority p1|p2|p3] [--body-file F]: writes the next
       tickets/<n>.md (release default: the first release not shipped; priority p2) and prints its path; an invalid
       value or a resulting queue problem writes nothing. With a github or jira source the queue belongs to the tracker.
       priorities: writes nothing; reads a priorities file (--file, inside the root; default docs.priorities of
       .claude/compass/compass.json, else docs/product/priorities.md) and prints its status line, each ticket's old and
       new priority and release with the reason, "<k> of <m> tickets change." and, when k > 0, "token: <hex>".
       apply-priorities --token <hex>: the same checks again; refuses unless the token matches (the priorities file,
       releases.md and the named tickets are as listed); writes only the priority and release lines of those tickets, all
       or nothing, checks the queue, and prints the changed numbers and "0 problems".
entry  prints one JSON object {"path": "atlases/<id>", "data": {name, url, published, closed, total, building, needs_you},
       "replaces": [paths]}: this atlas's row in the Library. name is the config's "project"; url is artifact.url;
       published is now (UTC); the figures are the build record's summary. <id> is the project key
       (identify(<root>)["key"]). replaces holds the paths the row may have had before: owner-name from the origin
       remote (else the first), the id from "project", and atlases/<alias> for each alias of the key. It stops when
       there is no artifact.url, the atlas is not built, or the record has no summary (an older build: build again).
library  prints the recorded Library as {"slug", "url"} or "none" (kept in <--data>/library.json, default
       $CLAUDE_PLUGIN_DATA). --set --slug S --url U records it. --page prints {"path", "version"}: the plugin's
       Library page (assets/library.html) and its version.
phone-card  reads what Orchestra's phone-addresses printed and prints what to do with the Library's Orchestra card:
       {"path": "phone/orchestra", "set": {home, away}}, {"path", "delete": true}, or {"keep": true} when the file
       cannot be read as that answer. An address that is not plain http on the user's own networks is left out and
       named under "refused". Always exits 0.
The build records its plugin version, commit and summary (closed, total, building, needs_you: what the home page
shows) in <out>/tickets/built-files.json. Cancelled tickets are not in "total"; "cancelled" counts them, in the
summary and the row, only when above 0.
Standard library only.
"""
import argparse, importlib.util, json, os, pathlib, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / 'atlas_core'))
import backlog, drafts, gate, library, plan, serve

# atlas_core/queue.py shares its name with the standard library's queue: load it by path, under another name
_spec = importlib.util.spec_from_file_location('atlas_queue', pathlib.Path(__file__).resolve().parent / 'atlas_core' / 'queue.py')
queue = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(queue)


def build(args):
    try:
        cfg = json.loads(pathlib.Path(args.config).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        sys.exit(f'{args.config}: cannot be read: {e}')
    if not isinstance(cfg, dict) or not cfg.get('out'):
        sys.exit('the config has no "out" folder')
    root = pathlib.Path(args.root).resolve()
    cmd = [sys.executable, str(gate.BUILD), '--config', args.config, '--root', str(root), '--out', str(root / cfg['out'])]
    if args.tickets: cmd += ['--tickets', *args.tickets]
    data = args.data or os.environ.get('CLAUDE_PLUGIN_DATA')
    if data: cmd += ['--data', data]
    sys.stdout.flush()
    return subprocess.run(cmd).returncode


def check(args):
    try:
        cfg = json.loads(pathlib.Path(args.config).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        sys.exit(f'{args.config}: cannot be read: {e}')
    src = cfg.get('source') or {}
    if src.get('kind') != 'files' or not src.get('dir'):
        sys.exit('check reads a queue of ticket files: the config needs "source": {"kind": "files", "dir": "<queue folder>"}')
    qdir = os.path.join(str(pathlib.Path(args.root).resolve()), src['dir'])
    T, probs = backlog.scan(qdir)
    for p in probs: print(p)
    gone = sum(1 for t in backlog.drop_cancelled_releases(T, qdir).values() if t['state'] == 'cancelled')
    print(f'{len(T) - gone} tickets, ' + (f'{gone} cancelled, ' if gone else '') + f'{len(probs)} problems')
    return 1 if probs else 0


def draft_check(args):
    root = pathlib.Path(args.root).resolve()
    if not args.config: sys.exit('draft-check tickets needs --config')
    try:
        cfg = json.loads(pathlib.Path(args.config).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        sys.exit(f'{args.config}: cannot be read: {e}')
    src = cfg.get('source') if isinstance(cfg, dict) else None
    src = src or {}
    if src.get('kind') != 'files' or not src.get('dir'):
        sys.exit('draft-check tickets reads a queue of ticket files: the config needs "source": {"kind": "files", "dir": "<queue folder>"}')
    probs = drafts.tickets(root, src['dir'], lambda qdir: backlog.scan(qdir)[1])
    for p in probs: print(p)
    print(f'{len(probs)} problems')
    return 1 if probs else 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='command', required=True)
    c = sub.add_parser('check', help="validate the queue's ticket files")
    c.add_argument('--config', required=True); c.add_argument('--root', default='.')
    d = sub.add_parser('draft-check', help='check the new tickets the write routine left, against git HEAD')
    d.add_argument('what', choices=['tickets'])
    d.add_argument('--config', help='required: the config of a files queue'); d.add_argument('--root', default='.')
    g = sub.add_parser('gate', help='refuse unless the build may be published')
    g.add_argument('--config', required=True); g.add_argument('--root', default='.')
    g.add_argument('--live', help="the live page's tickets/built-files.json, as read from the artifact")
    g.add_argument('--diverged', action='store_true', help="publish although the live page's plugin or commit is not behind this one")
    g.add_argument('--tickets', nargs='*', help='saved Jira search results, passed to the build')
    g.add_argument('--data', help='default: $CLAUDE_PLUGIN_DATA; passed to the build for the ← Library link')
    p = sub.add_parser('plan', help='print the files to publish, in batches, and the files to remove')
    p.add_argument('--config', required=True); p.add_argument('--root', default='.')
    p.add_argument('--live-files', help="the artifact's file list, as JSON; without it everything is new")
    u = sub.add_parser('published', help='record what was published')
    u.add_argument('--config', required=True); u.add_argument('--root', default='.')
    u.add_argument('--version', required=True, help="the artifact's version id"); u.add_argument('--data', help='default: $CLAUDE_PLUGIN_DATA')
    s = sub.add_parser('status', help='say whether what was published is current')
    s.add_argument('--config', required=True); s.add_argument('--root', default='.'); s.add_argument('--data', help='default: $CLAUDE_PLUGIN_DATA')
    b = sub.add_parser('build', help='build the atlas into <root>/<out>')
    b.add_argument('--config', required=True); b.add_argument('--root', default='.')
    b.add_argument('--tickets', nargs='*', help='saved Jira search results')
    b.add_argument('--data', help='default: $CLAUDE_PLUGIN_DATA')
    v = sub.add_parser('serve', help='serve the built folder on 127.0.0.1')
    v.add_argument('--config', required=True); v.add_argument('--root', default='.')
    v.add_argument('--port', type=int, default=0, help='default: any free port')
    v.add_argument('--background', action='store_true', help='start detached, print the address and return; reuse a running one')
    v.add_argument('--data', help='where the server state is kept; default: $CLAUDE_PLUGIN_DATA')
    e = sub.add_parser('entry', help="print this atlas's Library row as JSON")
    e.add_argument('--config', required=True); e.add_argument('--root', default='.')
    l = sub.add_parser('library', help='the recorded Library, or its page')
    l.add_argument('--data', help='default: $CLAUDE_PLUGIN_DATA')
    l.add_argument('--set', action='store_true', help='record the Library (with --slug and --url)')
    l.add_argument('--slug'); l.add_argument('--url')
    l.add_argument('--page', action='store_true', help="print the path and version of the plugin's Library page")
    h = sub.add_parser('phone-card', help="what to write in the Library for Orchestra's phone page")
    h.add_argument('--addresses', required=True, help="a file with what orchestra.py phone-addresses printed")
    q = sub.add_parser('queue', help='the queue of ticket files: next, init, new, priorities, apply-priorities')
    qs = q.add_subparsers(dest='action', required=True)
    for name, text in (('next', 'list the tickets ready to build'), ('init', 'write an empty queue'), ('new', 'write the next ticket'),
                       ('priorities', 'show what a priorities file would change'), ('apply-priorities', 'write what priorities showed')):
        x = qs.add_parser(name, help=text)
        x.add_argument('--config', required=True); x.add_argument('--root', default='.')
        if name in ('priorities', 'apply-priorities'):
            x.add_argument('--file', help='default: docs.priorities of compass.json, else docs/product/priorities.md')
        if name == 'apply-priorities':
            x.add_argument('--token', required=True, help='the token queue priorities printed')
        if name == 'new':
            x.add_argument('--title', required=True); x.add_argument('--type', required=True)
            x.add_argument('--release', help="default: the first release of releases.md not shipped")
            x.add_argument('--priority', default='p2'); x.add_argument('--body-file')
    args = ap.parse_args(argv)
    return {'check': check, 'draft-check': draft_check, 'gate': gate.gate, 'plan': plan.plan, 'published': plan.published, 'status': plan.status,
            'build': build, 'serve': serve.serve, 'entry': library.entry, 'library': library.library, 'phone-card': library.phone_card, 'queue': queue.run}[args.command](args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
