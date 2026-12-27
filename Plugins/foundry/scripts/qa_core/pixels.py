"""What a screenshot shows: whether something is drawn in a place, and whether something is drawn where the
accessibility tree has nothing. Only the PNGs a simulator writes are read."""
from __future__ import annotations

import struct
import zlib
from collections import Counter
from itertools import accumulate
from pathlib import Path

from . import QaError

SIGNATURE = b'\x89PNG\r\n\x1a\n'
MARGIN = 6  # points left out at each side of a box, so row separators do not count
DIFFERENT, ENOUGH = 24, 12  # drawn: this many pixels this far in luminance from the commonest colour
CELL, STRONG, CELLS = 16, 60, 3  # unexplained: cells of so many points, their contrast, and how many it takes
TOP, BOTTOM = 62, 40  # points of status bar and home indicator


def _paeth(line: bytes, prev: bytes, bpp: int) -> bytearray:
    row = bytearray(line)
    for i in range(len(row)):
        a, c = (row[i - bpp], prev[i - bpp]) if i >= bpp else (0, 0)
        b = prev[i]
        pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - c - c)
        row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
    return row


def _average(line: bytes, prev: bytes, bpp: int) -> bytearray:
    row = bytearray(line)
    for i in range(len(row)):
        row[i] = (row[i] + (((row[i - bpp] if i >= bpp else 0) + prev[i]) >> 1)) & 255
    return row


def _add(a: int, b: int) -> int:
    return (a + b) & 255


class _Rows:
    """The pixel rows, unfiltered only as far down as one is asked for."""

    def __init__(self, data: bytes, width: int, height: int, bpp: int):
        self.data, self.height, self.bpp = data, height, bpp
        self.stride = width * bpp
        self.z, self.at, self.tail, self.rows = zlib.decompressobj(), 0, b'', []

    def __len__(self) -> int:
        return self.height

    def __getitem__(self, y: int) -> bytes:
        if not 0 <= y < self.height:
            raise IndexError(y)
        while len(self.rows) <= y:
            self._next()
        return self.rows[y]

    def _inflate(self, size: int) -> bytes:
        out = b''
        while len(out) < size:
            if not self.tail:
                self.tail = self.data[self.at:self.at + 4096]
                self.at += len(self.tail)
            try:
                part = self.z.decompress(self.tail, size - len(out))
            except zlib.error:
                raise QaError('the PNG is broken') from None
            self.tail = self.z.unconsumed_tail
            out += part
            if not part and (self.z.eof or (not self.tail and self.at >= len(self.data))):
                raise QaError('the PNG ends early')
        return out

    def _next(self) -> None:
        raw = self._inflate(self.stride + 1)
        kind, line, bpp = raw[0], raw[1:], self.bpp
        prev = self.rows[-1] if self.rows else bytes(self.stride)
        if kind == 0:
            row = line
        elif kind == 1:
            row = bytearray(self.stride)
            for c in range(bpp):
                row[c::bpp] = bytes(accumulate(line[c::bpp], _add))
        elif kind in (2, 4) and not any(line):
            row = prev  # both come to the row above
        elif kind == 2:
            row = bytes((a + b) & 255 for a, b in zip(line, prev))
        elif kind == 3:
            row = _average(line, prev, bpp)
        elif kind == 4:
            row = _paeth(line, prev, bpp)
        else:
            raise QaError(f'the PNG has an unknown filter {kind}')
        self.rows.append(bytes(row))


def read_png(path) -> tuple:
    """`(width, height, rows)` of an 8-bit RGB or RGBA PNG that is not interlaced."""
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        raise QaError(f'the screenshot could not be read: {e}') from None
    if not data.startswith(SIGNATURE):
        raise QaError('the screenshot is not a PNG')
    at, header, body = len(SIGNATURE), None, []
    while at + 8 <= len(data):
        size, kind = struct.unpack('>I4s', data[at:at + 8])
        chunk = data[at + 8:at + 8 + size]
        if len(chunk) != size:
            raise QaError('the PNG ends early')
        if kind == b'IHDR' and size == 13:
            header = struct.unpack('>IIBBBBB', chunk)
        elif kind == b'IDAT':
            body.append(chunk)
        elif kind == b'IEND':
            break
        at += 12 + size
    if not header or not body:
        raise QaError('the PNG has no picture')
    width, height, depth, colour, compression, filtering, interlace = header
    if (depth, compression, filtering, interlace) != (8, 0, 0, 0) or colour not in (2, 6):
        raise QaError('only 8-bit RGB or RGBA PNGs that are not interlaced are read')
    if not 0 < width <= 10000 or not 0 < height <= 10000:
        raise QaError('the PNG has an impossible size')
    return width, height, _Rows(b''.join(body), width, height, 3 if colour == 2 else 4)


def _luminance(r: int, g: int, b: int) -> int:
    return (299 * r + 587 * g + 114 * b) // 1000


def drawn(image: tuple, box: tuple, scale: float = 1.0) -> bool:
    """Whether something is drawn inside `box`, `(x, y, width, height)` in pixels. `scale` is pixels to a point."""
    width, height, rows = image
    x, y, w, h = box
    if w <= 0 or h <= 0:
        return False
    dx, dy = min(MARGIN * scale, w * 3 / 8), min(MARGIN * scale, h * 3 / 8)
    left, right = max(0, round(x + dx)), min(width, round(x + w - dx))
    top, bottom = max(0, round(y + dy)), min(height, round(y + h - dy))
    if left >= right or top >= bottom:
        return False
    colours = Counter()
    for line in range(top, bottom):
        row = rows[line]
        bpp = len(row) // width
        part = row[left * bpp:right * bpp]
        colours.update(zip(part[0::bpp], part[1::bpp], part[2::bpp]))
    usual = _luminance(*colours.most_common(1)[0][0])
    return sum(n for c, n in colours.items() if abs(_luminance(*c) - usual) >= DIFFERENT) >= ENOUGH


def _frames(width: float, height: float, elements: list) -> list:
    """The frames that account for what is drawn in them."""
    kept = []
    for e in elements:
        f = e['frame']
        if f['width'] <= 0 or f['height'] <= 0 or f['width'] * f['height'] > width * height / 2:
            continue  # nothing, or so large that it says nothing about what is in it
        if e.get('type') == 'Slider' and 'scroll bar' in str(e.get('label')).lower():
            continue
        kept.append(f)
    return kept


def unexplained(image: tuple, elements: list, scale: float) -> bool:
    """Whether something is drawn that no element's frame touches."""
    width, height, rows = image
    frames = [(f['x'] * scale, f['y'] * scale, (f['x'] + f['width']) * scale, (f['y'] + f['height']) * scale)
              for f in _frames(width / scale, height / scale, elements)]
    cell = max(1, round(CELL * scale))
    bottom, found = height - round(BOTTOM * scale), 0
    for y in range(round(TOP * scale), bottom, cell):
        y2 = min(y + cell, bottom)
        for x in range(0, width, cell):
            x2 = min(x + cell, width)
            if any(x < right and x2 > left and y < low and y2 > high for left, high, right, low in frames):
                continue
            low, high = 255, 0
            for line in range(y, y2):
                row = rows[line]
                bpp = len(row) // width
                part = row[x * bpp:x2 * bpp]
                if part == part[:bpp] * (x2 - x):
                    part = part[:bpp]
                for i in range(0, len(part), bpp):
                    light = _luminance(part[i], part[i + 1], part[i + 2])
                    low, high = min(low, light), max(high, light)
                if high - low >= STRONG:
                    found += 1
                    break
            if found >= CELLS:
                return True
    return False
