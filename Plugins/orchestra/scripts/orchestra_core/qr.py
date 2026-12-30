"""A small QR code writer (ISO/IEC 18004) for a short address: byte mode, error correction level M, versions 1 to 10
(up to 213 bytes), as an SVG picture. Drawn here, with no request to anything.

`text` must hold nothing secret: whoever sees the screen can read it.

Standard library only. No model calls.
"""

from __future__ import annotations

import base64
from functools import lru_cache

# version: (error correction codewords per block, data codewords of each block)
BLOCKS = {1: (10, [16]), 2: (16, [28]), 3: (26, [44]), 4: (18, [32] * 2), 5: (24, [43] * 2), 6: (16, [27] * 4),
          7: (18, [31] * 4), 8: (22, [38] * 2 + [39] * 2), 9: (22, [36] * 3 + [37] * 2), 10: (26, [43] * 4 + [44])}
ALIGNMENT = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
             9: [6, 26, 46], 10: [6, 28, 50]}
QUIET = 4  # light modules around the code

_EXP = [0] * 512
_LOG = [0] * 256
_value = 1
for _power in range(255):
    _EXP[_power] = _value
    _LOG[_value] = _power
    _value <<= 1
    if _value & 0x100:
        _value ^= 0x11D
for _power in range(255, 512):
    _EXP[_power] = _EXP[_power - 255]


def _times(a: int, b: int) -> int:
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def reed_solomon(data: list, count: int) -> list:
    """The `count` error correction codewords of `data`."""
    generator = [1]
    for i in range(count):
        longer = generator + [0]
        for j, term in enumerate(generator):
            longer[j + 1] ^= _times(term, _EXP[i])
        generator = longer
    rest = [0] * count
    for byte in data:
        factor = byte ^ rest[0]
        rest = rest[1:] + [0]
        for j in range(count):
            rest[j] ^= _times(generator[j + 1], factor)
    return rest


def data_codewords(given: bytes) -> tuple:
    """(the smallest version that holds `given`, its data codewords); ValueError when none does."""
    for version, (_, sizes) in BLOCKS.items():
        room = sum(sizes) * 8
        count = 8 if version < 10 else 16
        bits = "0100" + format(len(given), f"0{count}b") + "".join(format(byte, "08b") for byte in given)
        if len(bits) > room:
            continue
        bits += "0" * min(4, room - len(bits))
        bits += "0" * (-len(bits) % 8)
        words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
        pad = 0
        while len(words) < sum(sizes):
            words.append((0xEC, 0x11)[pad % 2])
            pad += 1
        return version, words
    raise ValueError("too long for a QR code here")


def interleaved(version: int, words: list) -> list:
    """The data split into blocks, each with its error correction, in the order they are placed."""
    check, sizes = BLOCKS[version]
    blocks, at = [], 0
    for size in sizes:
        blocks.append(words[at:at + size])
        at += size
    checks = [reed_solomon(block, check) for block in blocks]
    out = [block[i] for i in range(max(sizes)) for block in blocks if i < len(block)]
    return out + [block[i] for i in range(check) for block in checks]


def format_bits(mask: int) -> int:
    """The 15 bits that say level M and the mask."""
    value = mask  # level M's two bits are 00
    rest = value
    for _ in range(10):
        rest = (rest << 1) ^ ((rest >> 9) * 0x537)
    return ((value << 10) | rest) ^ 0x5412


def version_bits(version: int) -> int:
    """The 18 bits a code of version 7 and up states its version with."""
    rest = version
    for _ in range(12):
        rest = (rest << 1) ^ ((rest >> 11) * 0x1F25)
    return (version << 12) | rest


def _put_format(modules: list, mask: int) -> None:
    size = len(modules)
    bits = format_bits(mask)

    def put(x, y, i):
        modules[y][x] = bool(bits >> i & 1)

    for i in range(6):
        put(8, i, i)
    put(8, 7, 6)
    put(8, 8, 7)
    put(7, 8, 8)
    for i in range(9, 15):
        put(14 - i, 8, i)
    for i in range(8):
        put(size - 1 - i, 8, i)
    for i in range(8, 15):
        put(8, size - 15 + i, i)
    modules[size - 8][8] = True  # always dark


def _patterns(version: int) -> list:
    """The modules every code of this version has, as rows of True, False, or None where data goes."""
    size = 17 + 4 * version
    modules = [[None] * size for _ in range(size)]
    for i in range(size):
        modules[6][i] = modules[i][6] = i % 2 == 0
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                if 0 <= cx + dx < size and 0 <= cy + dy < size:
                    modules[cy + dy][cx + dx] = max(abs(dx), abs(dy)) not in (2, 4)
    places = ALIGNMENT[version]
    for cx in places:
        for cy in places:
            if (cx, cy) in ((6, 6), (6, places[-1]), (places[-1], 6)):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    modules[cy + dy][cx + dx] = max(abs(dx), abs(dy)) != 1
    _put_format(modules, 0)  # holds the places; the chosen mask's bits are written over them
    if version >= 7:
        bits = version_bits(version)
        for i in range(18):
            a, b = size - 11 + i % 3, i // 3
            modules[b][a] = modules[a][b] = bool(bits >> i & 1)
    return modules


def layout(version: int, words: list) -> tuple:
    """(the unmasked modules as rows of True and False, the patterns): the codewords' bits placed two columns at a time,
    from the bottom right, up then down."""
    patterns = _patterns(version)
    size = len(patterns)
    modules = [[bool(cell) for cell in row] for row in patterns]
    bits = [word >> i & 1 for word in words for i in range(7, -1, -1)]
    at, right = 0, size - 1
    while right > 0:
        if right == 6:  # the timing column is passed over
            right = 5
        upward = (right + 1) & 2 == 0
        for step in range(size):
            y = size - 1 - step if upward else step
            for x in (right, right - 1):
                if patterns[y][x] is None:
                    modules[y][x] = at < len(bits) and bits[at] == 1
                    at += 1
        right -= 2
    return modules, patterns


_MASKS = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
          lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
          lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
          lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)


def _penalty(modules: list) -> int:
    size = len(modules)
    lines = ["".join("1" if cell else "0" for cell in row) for row in modules]
    lines += ["".join(column) for column in zip(*lines)]
    score = 0
    for line in lines:
        run = 1
        for i in range(1, size + 1):
            if i < size and line[i] == line[i - 1]:
                run += 1
                continue
            if run >= 5:
                score += run - 2
            run = 1
        for i in range(size - 10):
            if line[i:i + 11] in ("10111010000", "00001011101"):
                score += 40
    for y in range(size - 1):
        for x in range(size - 1):
            if modules[y][x] == modules[y][x + 1] == modules[y + 1][x] == modules[y + 1][x + 1]:
                score += 3
    dark = sum(map(sum, modules))
    return score + 10 * (abs(dark * 20 - size * size * 10) // (size * size))


def encode(text: str) -> list:
    """The code's modules, rows of True (dark) and False, without the quiet zone."""
    version, words = data_codewords(text.encode("utf-8"))
    modules, patterns = layout(version, interleaved(version, words))
    best = None
    for mask, hit in enumerate(_MASKS):
        found = [[cell != (patterns[y][x] is None and hit(x, y)) for x, cell in enumerate(row)]
                 for y, row in enumerate(modules)]
        _put_format(found, mask)
        score = _penalty(found)
        if best is None or score < best[0]:
            best = (score, found)
    return best[1]


@lru_cache(maxsize=8)
def data_url(text: str) -> str:
    """The code as an SVG picture in a data: address, black on white with its quiet zone."""
    modules = encode(text)
    side = len(modules) + 2 * QUIET
    path = "".join(f"M{x + QUIET} {y + QUIET}h1v1h-1z" for y, row in enumerate(modules)
                   for x, dark in enumerate(row) if dark)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {side} {side}" shape-rendering="crispEdges">'
           f'<rect width="{side}" height="{side}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
