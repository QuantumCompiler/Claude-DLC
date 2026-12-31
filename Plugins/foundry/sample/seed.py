#!/usr/bin/env python3
"""Seeds Foundry's data folder with the demo: 11 sample reviews, the three sample repositories they
point at, the history of the PR #482 review (two reports, an earlier post, a post with replies) and three
made-up QA runs.

    python3 sample/seed.py --seed

Rerun it any time to put the demo back as it was. It writes only the demo's own reviews (the run folders in
sample/runs), sample/repos and its own QA runs (qa/reports/de3…) in the data folder; every other review, QA
run, routine, skill and setting is left alone. The data folder is --data when given, else CLAUDE_PLUGIN_DATA when set, else Foundry's usual one.
Without --seed it writes nothing. Standard library only.
"""
import argparse
import json
import os
import shutil
import struct
import sys
import tarfile
import tempfile
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'scripts'))
from counsel_core import comments, generated, paths, triage  # noqa: E402
from qa_core import library, replay  # noqa: E402
from qa_core import record as qa_record  # noqa: E402
from qa_core import report as qa_report  # noqa: E402
from qa_core import verdict as qa_verdict  # noqa: E402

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


def png(rows: list) -> bytes:
    """A small made-up screenshot: rows of (height, [(width, (r, g, b)), ...]), as an RGB PNG."""
    width = sum(w for w, _ in rows[0][1])
    lines = b''.join((b'\x00' + b''.join(bytes(colour) * w for w, colour in parts)) * height for height, parts in rows)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))

    head = struct.pack('>IIBBBBB', width, sum(h for h, _ in rows), 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', head) + chunk(b'IDAT', zlib.compress(lines)) + chunk(b'IEND', b'')


def screen(dark: bool = False, buttons: int = 1) -> bytes:
    """A made-up phone screen: a title bar, a few lines of a list and one or two buttons."""
    back, ink = ((28, 28, 30), (90, 90, 96)) if dark else ((245, 245, 247), (190, 190, 196))
    full = [(195, back)]
    rows = [(30, full), (24, [(16, back), (90, ink), (89, back)]), (20, full)]
    for n in range(4):
        rows += [(14, [(16, back), (120 + 10 * (n % 2), ink), (59 - 10 * (n % 2), back)]), (18, full)]
    button = (10, 110, 235)
    if buttons == 2:  # two drawn over one another
        rows += [(60, full), (20, [(30, back), (90, button), (75, back)]),
                 (14, [(30, back), (60, button), (30, (200, 60, 60)), (75, back)]),
                 (20, [(90, back), (75, (200, 60, 60)), (30, back)])]
    else:
        rows += [(70, full), (36, [(30, back), (135, button), (30, back)])]
    return png(rows + [(422 - sum(h for h, _ in rows), full)])


def qa_runs(data: Path) -> list:
    """Three made-up QA runs in <data>/qa/reports, replacing the demo's own by their ids; every other run is left
    alone. Returns the run ids."""
    def criterion(n, text, verdict, reason, observed=None, steps=(), evidence=(), shot=None, opinion=None):
        return {'id': f'c{n:02d}', 'text': text, 'verdict': verdict, 'reason': reason, 'evidence': list(evidence),
                'screenshot': shot, 'observed': observed, 'opinion': opinion,
                'steps': [{'phase': phase, 'step': step, 'done': done} for phase, step, done in steps]}

    def finding(status, level, kind, screen_name, what, evidence, shot, **more):
        return {'kind': kind, 'level': level, 'status': status, 'screen': screen_name, 'what': what,
                'evidence': evidence, 'screenshot': shot, **more}

    held = 'it held on the named screen for 3 seconds, to the last read'
    add = ('go', {'tap': {'label': 'Add item', 'type': 'Button'}}, True)
    save = ('action', {'tap': {'label': 'Save', 'type': 'Button'}}, True)
    cost = {'cap': 5.0, 'reserve': 0.5, 'spent': 0.19, 'unknown_cost': False, 'stopped_at_cap': False,
            'calls': [{'stage': 'plan', 'limit': 0.5, 'cost': 0.12, 'over': 0.0, 'error': None},
                      {'stage': 'look', 'limit': 0.3, 'cost': 0.07, 'over': 0.0, 'error': None}]}
    oats = {'type': 'StaticText', 'label': 'Oats', 'value': None, 'on_screen': True}
    seen = qa_verdict._evidence({'elements': [oats]}, {'visible': {'label': 'Oats'}})  # as a run writes it
    listed = criterion(1, 'Saving a new item shows it in the Pantry list.', 'pass', held,
                       steps=[add, save], evidence=[seen], shot='c01.png')
    made = [
        ('de30000000000001', 26, '012', 'fail', None, [
            listed,
            criterion(2, 'The Pantry title shows how many items there are.', 'fail',
                      'still false after 10 seconds: {"visible": {"label": "3 items"}}',
                      observed={'screen': {'visible': {'label': 'Pantry', 'type': 'Heading'}}},
                      steps=[add, save], shot='c02.png', opinion='The title reads "2 items" after the third was added.'),
            criterion(3, 'The empty list looks friendly.', 'could not check',
                      'only a picture can settle this: look at the screenshot', shot='c03.png'),
            criterion(4, 'Deleting an item removes it.', 'could not check', '{"label": "Delete"} is absent',
                      steps=[('go', {'swipe': 'up'}, True), ('action', {'tap': {'label': 'Delete'}}, False)]),
        ], [
            finding('proven', 'Medium', 'overlap', 'Pantry', "the buttons 'Add item' and 'Sort' overlap",
                    'their frames overlap by 30 by 14 points', 'sweep-01-duo-closed-light.png',
                    variants=['duo-closed-light', 'duo-closed-dark']),
            finding('suspected', 'Medium', 'cut off', 'New item', 'the Quantity label is cut off',
                    'a model saw it in the dark screenshot', 'screen-02-dark.png', variants=['dark']),
        ]),
        ('de30000000000002', 5, '011', 'pass', None, [dict(listed)], []),  # its own copy: paths are filled in below
        ('de30000000000003', 1, '013', 'could not check', 'the build failed', [
            criterion(1, 'A reminder can be set for an item.', 'could not check', 'the build failed'),
        ], []),
    ]
    reports = qa_record.private_dir(qa_record.private_dir(data / 'qa') / 'reports')
    now = time.time()
    for run, hours, ticket, status, reason, criteria, findings in made:
        dest, tmp = reports / run, reports / f'{run}.seeding'
        if tmp.exists():
            shutil.rmtree(tmp)
        qa_record.private_dir(tmp)
        shots = {e['screenshot'] for e in criteria + findings if e['screenshot']}
        sweep = None
        if findings:
            checked = [{'screen': 'Pantry', 'variant': v, 'screenshot': f'sweep-01-{v}.png', 'looked': True}
                       for v in ('duo-closed-light', 'duo-closed-dark')]
            shots |= {c['screenshot'] for c in checked}
            for c in checked:
                c['screenshot'] = str(dest / c['screenshot'])
            sweep = {'off': False, 'checked': checked, 'not_checked': [
                {'screen': 'Pantry', 'variant': 'duo-open-light', 'reason': 'the hinge did not move'}]}
        for name in sorted(shots):
            (tmp / name).write_bytes(screen(dark='dark' in name, buttons=2 if 'duo-closed' in name else 1))
            os.chmod(tmp / name, 0o600)
        for entry in criteria + findings:  # as a run writes them: the whole path into its own folder
            if entry['screenshot']:
                entry['screenshot'] = str(dest / entry['screenshot'])
        result = {'run': run, 'commit': 'a1b2c3d4e5f60718293a4b5c6d7e8f9012345678', 'project': 'pocket-pantry',
                  'ticket': ticket, 'status': status, 'ask': None, 'line': None, 'reason': reason,
                  'criteria': criteria, 'findings': findings, 'unnamed': [], 'cost': cost, 'problems': [],
                  'seconds': 94.2, 'report': str(dest / 'report.md'), 'result_file': str(dest / 'result.json'),
                  'gate': None, 'replay': None, 'replayed': None, 'sweep': sweep}
        for name, text in (('report.md', qa_report.markdown(result)), ('result.json', json.dumps(result, indent=2))):
            (tmp / name).write_text(text, encoding='utf-8')
            os.chmod(tmp / name, 0o600)
        os.utime(tmp / 'result.json', (now - hours * HOUR, now - hours * HOUR))
        if dest.is_symlink():
            dest.unlink()
        elif dest.exists():
            shutil.rmtree(dest)
        tmp.rename(dest)
    return [m[0] for m in made]


def qa_tests(data: Path, repo_dir: Path) -> int:
    """A few made-up saved tests in the first sample repository, for the app's Tests page. Only the files of tickets
    11 and 12 of that repository are written. Returns how many tickets."""
    root = library._root(sorted(p for p in repo_dir.iterdir() if (p / '.git').exists())[0])
    commit = '0' * 40
    when = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 3 * HOUR))

    def button(label):
        return {'label': label, 'type': 'Button'}

    saved = {'11': [{'id': 'c01', 'text': 'Saving a new item shows it in the Pantry list.',
                     'go': [{'tap': button('Add item')}], 'start': [{'visible': button('Save')}],
                     'action': [{'type': {'into': {'label': 'Name', 'type': 'TextField'}, 'text': 'Oats'}},
                                {'tap': button('Save')}],
                     'expect': [{'visible': {'label': 'Oats'}}]}],
             '12': [{'id': 'c01', 'text': 'The Pantry opens on launch.', 'action': 'launch',
                     'expect': [{'visible': {'label': 'Pantry', 'type': 'Heading'}}]}]}
    for key, criteria in saved.items():
        replayed = {'format': replay.FORMAT, 'version': replay.VERSION, 'bundle_id': 'com.example.pantry',
                    'commit': commit, 'criteria_sha256': replay.digest([c['text'] for c in criteria]),
                    'criteria': criteria, 'ticket': f'docs/queue/tickets/{key}.md', 'saved_at': when,
                    'left_out': [{'id': 'c02', 'text': 'The empty list looks friendly.',
                                  'reason': 'its verdict was could not check'}] if key == '11' else []}
        replayed['sha256'] = replay.digest(replayed)
        replay._write(library._files(root, key)[library.CRITERIA], replayed)
        passed = {'when': when, 'commit': commit}
        entry = passed | {'kind': 'replay', 'status': 'pass', 'pass': 1, 'fail': 0, 'could_not_check': 0,
                          'screens': None}
        if (data / 'qa' / 'reports' / 'de30000000000001' / 'c01.png').is_file() and key == '11':
            entry['shot'] = 'de30000000000001/c01.png'
        replay._write(library._folder(root, 'results') / f'{key}.json', [entry])
        replay._write(library._folder(root, 'results') / f'{key}.passed.json',
                      {'ticket': passed, 'screens': {}, 'criteria': {c['text']: passed for c in criteria}})
    screens = {'format': library.FORMAT, 'version': library.VERSION, 'bundle_id': 'com.example.pantry',
               'commit': commit, 'ticket': 'docs/queue/tickets/11.md', 'saved_at': when,
               'screens': [{'screen': 'New item', 'way': [{'tap': button('Add item')}],
                            'known': [['Heading', 'New item'], ['Button', 'Save']]}]}
    screens['sha256'] = replay.digest(screens)
    replay._write(library._files(root, '11')[library.SCREENS], screens)
    library.remember(root)
    return len(saved)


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
    checked = qa_runs(data)
    qa_tests(data, repo_dir)
    print(f'Seeded {len(ids)} sample reviews, {len(list(repo_dir.iterdir()))} sample repositories and '
          f'{len(checked)} sample QA runs in {data}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
