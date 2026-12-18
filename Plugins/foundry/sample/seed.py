#!/usr/bin/env python3
"""Seeds Foundry's data folder with the demo: 11 sample reviews, the three sample repositories they
point at, and the history of the PR #482 review (two reports, an earlier post, a post with replies).

    python3 sample/seed.py --seed

Rerun it any time to put the demo back as it was. It writes only the demo's own reviews (the run folders in
sample/runs) and sample/repos in the data folder; every other review, routine, skill and setting is left
alone. The data folder is --data when given, else CLAUDE_PLUGIN_DATA when set, else Foundry's usual one.
Without --seed it writes nothing. Standard library only.
"""
import argparse
import json
import os
import shutil
import sys
import tarfile
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'scripts'))
from counsel_core import comments, generated, paths, triage  # noqa: E402

PLACEHOLDER = '@SAMPLE_REPOS@'   # sample/runs name the sample repositories by this; seeding writes the real path
HISTORY_RUN = '20261211-160300-d4c3'
HOUR = 3600


def repos(data: Path) -> Path:
    """sample/repos.tar.gz unpacked to <data>/sample/repos, replacing what was there."""
    dest = data / 'sample' / 'repos'
    with tempfile.TemporaryDirectory(dir=data) as tmp:
        with tarfile.open(HERE / 'repos.tar.gz') as t:
            t.extractall(tmp, filter='data')
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        (Path(tmp) / 'repos').rename(dest)
    return dest


def runs(data: Path, repo_dir: Path) -> list:
    """Each review in sample/runs copied to <data>/runs, replacing the demo's own copy, with the repository
    paths filled in. Returns the run ids."""
    done = []
    for src in sorted(p for p in (HERE / 'runs').iterdir() if p.is_dir()):
        dest = data / 'runs' / src.name
        tmp = dest.with_name(dest.name + '.seeding')
        if tmp.exists():
            shutil.rmtree(tmp)
        shutil.copytree(src, tmp)
        for f in tmp.rglob('*.json'):
            text = f.read_text()
            if PLACEHOLDER in text:
                f.write_text(text.replace(PLACEHOLDER, str(repo_dir)))
        if dest.exists():
            shutil.rmtree(dest)
        tmp.rename(dest)
        done.append(src.name)
    return done


def history(d: Path) -> None:
    """The PR #482 review's reports, posts and replies, dated relative to now."""
    now = time.time()
    # Report 1: the tax constant, request changes. Posted as "Post 2".
    triage.save(d, 'f2', verdict='valid', added=True, write='typed', note='Could this read VAT_STANDARD from config/tax.ts?')
    triage.save_review(d, comment='The rounding fix is right; one tax constant should move to config.',
                       decision='request_changes', stage='ready')
    generated.generate(d)
    view = comments.report_view(d)
    sent = {'summary': view['summary'],
            'inline': [{k: c[k] for k in ('id', 'path', 'start_line', 'line', 'body')} for c in view['inline']]}
    generated.record_post(d, 1, ['f2'], url='https://github.com/example/billing-service/pull/482#pullrequestreview-1',
                          forge='github', number=482, decision='request_changes', sent=sent, refs={'review': 1})
    # Report 2: adds the rounding finding, comment only. Not posted yet, so Post is offered for it.
    triage.save(d, 'f1', verdict='valid', added=True, write='typed', note='Seen this in prod last month; worth a test with 3 lines.')
    triage.save_review(d, decision='comment')
    generated.generate(d)
    # Times and replies, spread out so the history reads naturally.
    g = generated.load(d)
    g['reports'][0]['at'] = now - 26 * HOUR
    g['reports'][1]['at'] = now - 2 * HOUR
    g['posts'][0]['at'] = now - 25 * HOUR
    g['posts'][0]['replies'] = {
        'f2': [{'author': 'riley', 'at': now - 23 * HOUR, 'body': 'Good call. Moved it to `config/tax.ts` in a1b2c3e.',
                'url': 'https://github.com/example/billing-service/pull/482#discussion_r2'},
               {'author': 'priya', 'at': now - 20 * HOUR, 'body': '+1, and please add a test for the zero-rated case.', 'url': None}],
        'summary': [{'author': 'riley', 'at': now - 22 * HOUR, 'body': 'Thanks for the review! Pushed fixes for both.', 'url': None}],
    }
    g['posts'][0]['replies_at'] = now + 365 * 24 * HOUR  # never re-checked: the demo PR doesn't exist on GitHub
    (d / 'generated.json').write_text(json.dumps(g, indent=2, ensure_ascii=False))
    # The earlier post (from before reports were kept) lives in comments.json.
    c = json.loads((d / 'comments.json').read_text())
    c['replies'] = {'f1': [{'author': 'riley', 'at': now - 40 * HOUR, 'body': 'Fixed: sums first, then rounds once.', 'url': None}]}
    c['replies_at'] = now + 365 * 24 * HOUR
    (d / 'comments.json').write_text(json.dumps(c, indent=2, ensure_ascii=False))
    os.utime(d / 'comments.json', (now - 48 * HOUR, now - 48 * HOUR))  # the earlier post's time


def parser() -> argparse.ArgumentParser:
    """The command line. The help names the folder that would be seeded, without creating it."""
    usual = os.environ.get('CLAUDE_PLUGIN_DATA') or paths.DEFAULT_DATA
    p = argparse.ArgumentParser(prog='sample/seed.py', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog=f'Without --data it would seed: {usual}')
    p.add_argument('--seed', action='store_true', help='seed the demo (without it, nothing is written)')
    p.add_argument('--data', metavar='FOLDER',
                   help='a data folder to seed instead of CLAUDE_PLUGIN_DATA / the usual one (created if missing)')
    return p


def main(argv: list | None = None) -> int:
    p = parser()
    args = p.parse_args(argv)
    if not args.seed:
        p.print_help()
        return 2
    if args.data:
        os.environ['CLAUDE_PLUGIN_DATA'] = str(Path(args.data).expanduser().resolve())
    data = paths.data_dir()
    (data / 'runs').mkdir(parents=True, exist_ok=True)
    repo_dir = repos(data)
    ids = runs(data, repo_dir)
    history(data / 'runs' / HISTORY_RUN)
    print(f'Seeded {len(ids)} sample reviews and {len(list(repo_dir.iterdir()))} sample repositories in {data}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
