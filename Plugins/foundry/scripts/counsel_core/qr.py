"""A QR code for a short text (a link), in byte mode at error-correction level M, versions 1 to 9.
Standard library only: the page draws the modules this returns.
"""

ECC_PER_BLOCK = (None, 10, 16, 26, 18, 24, 16, 18, 22, 22)  # level M, by version
BLOCKS = (None, 1, 1, 1, 2, 2, 4, 4, 4, 5)
MAX_VERSION = 9


def _raw_modules(ver: int) -> int:
    n = (16 * ver + 128) * ver + 64
    if ver >= 2:
        align = ver // 7 + 2
        n -= (25 * align - 10) * align - 55
        if ver >= 7:
            n -= 36
    return n


def _data_codewords(ver: int) -> int:
    return _raw_modules(ver) // 8 - ECC_PER_BLOCK[ver] * BLOCKS[ver]


def _mul(x: int, y: int) -> int:
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _divisor(degree: int) -> list:
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _mul(root, 0x02)
    return result


def _remainder(data: list, divisor: list) -> list:
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= _mul(coef, factor)
    return result


def _codewords(text: bytes) -> tuple:
    """(version, every codeword with its error correction, interleaved)."""
    for ver in range(1, MAX_VERSION + 1):
        if 4 + 8 + 8 * len(text) <= _data_codewords(ver) * 8:
            break
    else:
        raise ValueError(f'too long for a QR code here ({len(text)} bytes)')
    bits = [0, 1, 0, 0] + [(len(text) >> i) & 1 for i in reversed(range(8))]
    for b in text:
        bits += [(b >> i) & 1 for i in reversed(range(8))]
    cap = _data_codewords(ver) * 8
    bits += [0] * min(4, cap - len(bits))
    bits += [0] * (-len(bits) % 8)
    data = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(data) < cap // 8:
        data.append(pad)
        pad ^= 0xEC ^ 0x11
    blocks_n, ecc_n = BLOCKS[ver], ECC_PER_BLOCK[ver]
    raw = _raw_modules(ver) // 8
    short_n = blocks_n - raw % blocks_n
    short_len = raw // blocks_n
    div = _divisor(ecc_n)
    blocks, k = [], 0
    for i in range(blocks_n):
        dat = data[k:k + short_len - ecc_n + (0 if i < short_n else 1)]
        k += len(dat)
        ecc = _remainder(dat, div)
        if i < short_n:
            dat = dat + [0]
        blocks.append(dat + ecc)
    out = []
    for i in range(len(blocks[0])):
        for j, blk in enumerate(blocks):
            if i != short_len - ecc_n or j >= short_n:
                out.append(blk[i])
    return ver, out


def encode(text: str) -> list:
    """The QR code of text, as rows of '1' (dark) and '0' (light), without the quiet zone around it."""
    ver, words = _codewords(text.encode('utf-8'))
    size = ver * 4 + 17
    dark = [[False] * size for _ in range(size)]
    fixed = [[False] * size for _ in range(size)]

    def put(x, y, v):
        dark[y][x] = v
        fixed[y][x] = True

    for i in range(size):  # timing
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):  # finders and their separators
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    if ver >= 2:  # alignment
        n = ver // 7 + 2
        step = (ver * 8 + n * 3 + 5) // (n * 4 - 4) * 2
        pos = list(reversed([size - 7 - i * step for i in range(n - 1)] + [6]))
        for i, ax in enumerate(pos):
            for j, ay in enumerate(pos):
                if (i, j) in ((0, 0), (0, n - 1), (n - 1, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        put(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)

    def format_bits(mask):
        data = (0 << 3) | mask  # level M is 00
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = ((data << 10) | rem) ^ 0x5412
        b = lambda i: (bits >> i) & 1 == 1
        for i in range(6):
            put(8, i, b(i))
        put(8, 7, b(6))
        put(8, 8, b(7))
        put(7, 8, b(8))
        for i in range(9, 15):
            put(14 - i, 8, b(i))
        for i in range(8):
            put(size - 1 - i, 8, b(i))
        for i in range(8, 15):
            put(8, size - 15 + i, b(i))
        put(8, size - 8, True)

    format_bits(0)  # reserves the format areas
    if ver >= 7:
        rem = ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = (ver << 12) | rem
        for i in range(18):
            v = (bits >> i) & 1 == 1
            a, b = size - 11 + i % 3, i // 3
            put(a, b, v)
            put(b, a, v)

    i, right = 0, size - 1
    while right >= 1:  # the codewords, in the zigzag
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                up = ((right + 1) & 2) == 0
                y = size - 1 - vert if up else vert
                if not fixed[y][x] and i < len(words) * 8:
                    dark[y][x] = (words[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1
        right -= 2

    masks = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
             lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
             lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
             lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)

    def apply(m):
        for y in range(size):
            for x in range(size):
                if not fixed[y][x] and masks[m](x, y):
                    dark[y][x] = not dark[y][x]

    def penalty():
        p = 0
        for grid in (dark, [list(c) for c in zip(*dark)]):
            for row in grid:
                run = 1
                for a, b in zip(row, row[1:]):
                    if a == b:
                        run += 1
                    else:
                        p += run - 2 if run >= 5 else 0
                        run = 1
                p += run - 2 if run >= 5 else 0
        for y in range(size - 1):
            for x in range(size - 1):
                if dark[y][x] == dark[y][x + 1] == dark[y + 1][x] == dark[y + 1][x + 1]:
                    p += 3
        total = sum(map(sum, dark))
        p += abs(total * 20 - size * size * 10) // (size * size) * 10
        return p

    best = None
    for m in range(8):
        apply(m)
        format_bits(m)
        score = penalty()
        if best is None or score < best[0]:
            best = (score, m)
        apply(m)  # undo
    apply(best[1])
    format_bits(best[1])
    return [''.join('1' if v else '0' for v in row) for row in dark]
