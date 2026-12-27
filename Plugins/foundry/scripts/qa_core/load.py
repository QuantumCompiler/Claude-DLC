"""Waiting for the Mac to have room before a build or a boot. It only waits; nothing overrides it."""
from __future__ import annotations

import os
import shutil
import tempfile
import time

from . import QaError

MAX_LOAD = 1.5  # per core
MIN_FREE = 15 * 10**9
STEP = 5


def current() -> tuple:
    """`(load per core, free bytes)`. FOUNDRY_QA_LOAD_FILE (tests) holds the load to read, and may hold the free
    gigabytes after it."""
    free = shutil.disk_usage(tempfile.gettempdir()).free
    fake = os.environ.get('FOUNDRY_QA_LOAD_FILE')
    if fake:
        with open(fake) as f:
            words = f.read().split()
        return float(words[0]), float(words[1]) * 10**9 if len(words) > 1 else free
    return os.getloadavg()[0] / (os.cpu_count() or 1), free


def wait_for_room(max_seconds: float, sleep=time.sleep, reading=current) -> None:
    waited = 0
    while True:
        load, free = reading()
        if load <= MAX_LOAD and free >= MIN_FREE:
            return
        if waited >= max_seconds:
            raise QaError(f'the Mac stayed too busy (load per core {load:.1f}, {free / 10**9:.0f} GB free)')
        sleep(STEP)
        waited += STEP
