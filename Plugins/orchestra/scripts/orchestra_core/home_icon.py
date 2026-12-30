"""The picture Add to Home Screen uses for the phone's page: a white bolt on Ink's accent, drawn here as a PNG. It is
the same for everyone and says nothing about this computer. Standard library only."""

from __future__ import annotations

import struct
import zlib
from functools import lru_cache

SIDE = 180
_BACK, _FORE = bytes((0x5B, 0x4F, 0xD6)), bytes((0xFF, 0xFF, 0xFF))
_BOLT = ((104, 28), (52, 101), (86, 101), (74, 152), (128, 76), (93, 76))


def _inside(x: float, y: float) -> bool:
    found = False
    for (ax, ay), (bx, by) in zip(_BOLT, _BOLT[1:] + _BOLT[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            found = not found
    return found


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


@lru_cache(maxsize=1)
def png() -> bytes:
    rows = b"".join(b"\0" + b"".join(_FORE if _inside(x + 0.5, y + 0.5) else _BACK for x in range(SIDE))
                    for y in range(SIDE))
    header = struct.pack(">IIBBBBB", SIDE, SIDE, 8, 2, 0, 0, 0)  # 8 bits, truecolor, no alpha
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(rows, 9)) + _chunk(b"IEND", b"")
