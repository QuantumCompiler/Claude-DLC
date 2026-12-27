#!/usr/bin/env python3
"""Sample data for Compass's own page, all of it made up (standard library only).

    load.py DEST        copy the sample into the new or empty folder DEST and print what to pass to page_data

A run record names its spec by an absolute path, so the records in runs/ hold "{root}" and are written out here with
the copied project's path. The sample has no .claude folder: pass queue="docs/queue" to page_data."""
import json, pathlib, shutil, sys

HERE = pathlib.Path(__file__).resolve().parent
QUEUE = 'docs/queue'


def load(dest):
    """Copy the sample into `dest`; {"root", "data", "queue"} for page_data."""
    dest = pathlib.Path(dest).resolve()
    if dest.exists() and any(dest.iterdir()): raise ValueError(f'{dest}: not empty')
    root, data = dest / 'project', dest / 'data'
    shutil.copytree(HERE / 'project', root)
    for src in sorted((HERE / 'runs').glob('*/*.json')):
        out = data / 'runs' / src.parent.name / src.name
        out.parent.mkdir(parents=True, exist_ok=True)
        # the path as it reads inside a JSON string
        out.write_text(src.read_text(encoding='utf-8').replace('{root}', json.dumps(str(root))[1:-1]), encoding='utf-8')
    return {'root': str(root), 'data': str(data), 'queue': QUEUE}


if __name__ == '__main__':
    if len(sys.argv) != 2: sys.exit('Usage: load.py DEST')
    try:
        print(json.dumps(load(sys.argv[1])))
    except (OSError, ValueError) as e:
        sys.exit(str(e))
