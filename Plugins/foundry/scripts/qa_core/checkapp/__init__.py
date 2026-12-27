"""Foundry's own tiny app: a tap on it that has an effect shows that AXe works on this Mac and Xcode."""
from __future__ import annotations

import platform
import shutil
from pathlib import Path

from .. import QaError, proc

BUNDLE_ID = 'dev.foundry.qacheck'
READY, BUTTON, TAPPED = 'QA check ready', 'QA check button', 'QA check tapped'
HERE = Path(__file__).resolve().parent


def build(out_dir, on_start=None) -> Path:
    """Builds `out_dir/QACheck.app` for the simulator, signed ad hoc."""
    app = Path(out_dir) / 'QACheck.app'
    app.mkdir(parents=True, exist_ok=True)
    for command in (['xcrun', '-sdk', 'iphonesimulator', 'swiftc', '-parse-as-library', '-target',
                     f'{platform.machine()}-apple-ios17.0-simulator', '-emit-executable', HERE / 'QACheck.swift',
                     '-o', app / 'QACheck'],
                    ['codesign', '--force', '--sign', '-', app]):
        if command[0] == 'codesign':
            shutil.copyfile(HERE / 'Info.plist', app / 'Info.plist')
        done = proc.run(command, timeout=600, on_start=on_start)
        if done.returncode:
            raise QaError(f'the check app did not build: {(done.stderr or done.stdout).strip()[-800:]}')
    return app
