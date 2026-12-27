"""Where a project's source shows that the app uses the network, so that the user can be asked before QA taps in it."""
from __future__ import annotations

import os
import re
from pathlib import Path

CODE = ('.swift', '.m', '.mm', '.h', '.dart', '.kt', '.js', '.ts', '.tsx')
DATA = ('.plist', '.yaml', '.yml', '.json')
SKIPPED = ('.git', 'build', '.build', 'DerivedData', 'Pods', 'node_modules', '.dart_tool')
MOST, LARGEST = 10, 1024 * 1024

WORDS = [(name, re.compile(pattern)) for name, pattern in (
    ('URLSession', r'URLSession'), ('NSURLConnection', r'NSURLConnection'), ('NWConnection', r'NWConnection'),
    ('import Network', r'\bimport\s+Network\b'), ('Alamofire', r'Alamofire'), ('Firebase', r'Firebase'),
    ('Apollo', r'\bApollo'), ('CloudKit', r'CKContainer|\bimport\s+CloudKit\b'),
    ('StoreKit', r'\bimport\s+StoreKit\b'), ('WKWebView', r'WKWebView'), ('AsyncImage', r'AsyncImage'),
    ('WebSocket', r'WebSocket'), ('package:http', r'package:http/'), ('dio', r'package:dio/'))]
FETCH = re.compile(r'\bfetch\(')
URL = re.compile(r'https?://')


def _found(text: str, suffix: str) -> list:
    found = [name for name, pattern in WORDS if pattern.search(text)]
    if suffix in ('.js', '.ts', '.tsx') and FETCH.search(text):
        found.append('fetch(')
    if suffix in CODE and any(URL.search(line) and 'www.apple.com/DTDs' not in line for line in text.splitlines()):
        found.append('an http URL')
    return found


def uses(src_root) -> list:
    """At most 10 `file: what` lines."""
    root, found = Path(src_root), []
    for folder, names, files in os.walk(root):
        names[:] = sorted(n for n in names if n not in SKIPPED)
        for name in sorted(files):
            file = Path(folder) / name
            if file.suffix not in CODE + DATA or file.is_symlink():
                continue
            try:
                if file.stat().st_size > LARGEST:
                    continue
                text = file.read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            found += [f'{file.relative_to(root)}: {what}' for what in _found(text, file.suffix)]
            if len(found) >= MOST:
                return found[:MOST]
    return found
