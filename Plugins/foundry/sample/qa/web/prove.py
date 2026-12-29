#!/usr/bin/env python3
"""`prove.py <empty folder>`: judges the sample page with the installed Playwright and no model, and compares with
`truth.json`. Exits 1 on any wrong pass or wrong fail. CLAUDE_PLUGIN_DATA says where Playwright is."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def compare(truth: dict, results: list) -> list:
    """What is wrong; [] when nothing is. A `could not check` where more was possible is not."""
    got = {r['id']: r['verdict'] for r in results}
    wrong = [f'{key}: not judged' for key in truth if key not in got]
    wrong += [f'{key}: wrong {got[key]}, the best is {best}' for key, best in truth.items()
              if got.get(key) in ('pass', 'fail') and got[key] != best]
    return wrong


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(sys.argv[1]).resolve()
    if out.exists() and any(out.iterdir()):
        print(f'prove: {out} is not empty', file=sys.stderr)
        return 2
    done = subprocess.run([sys.executable, str(HERE.parents[2] / 'scripts' / 'qa.py'), 'web', 'verify',
                           '--dir', str(HERE / 'site'), '--plan', str(HERE / 'plan.json'), '--out', str(out)],
                          capture_output=True, text=True)
    try:
        result = json.loads(done.stdout)
        results = result['results']
    except (ValueError, KeyError, TypeError):
        print(f'prove: nothing was judged: {done.stdout.strip()} {done.stderr.strip()}', file=sys.stderr)
        return 2
    truth = json.loads((HERE / 'truth.json').read_text(encoding='utf-8'))['criteria']
    for r in results:
        print(f'{r["id"]}: {r["verdict"]} (best: {truth.get(r["id"])}): {r["reason"]}')
    wrong = compare(truth, results)
    short = [r['id'] for r in results if r['verdict'] != truth.get(r['id'])]
    print(f'{len(results)} criteria, {len(wrong)} wrong, {len(short)} not the best verdict: {", ".join(short) or "none"}')
    for line in wrong:
        print(f'WRONG {line}', file=sys.stderr)
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main())
