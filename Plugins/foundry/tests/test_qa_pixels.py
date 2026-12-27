"""Reading PNGs written here, and what counts as drawn."""
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

from qa_core import QaError, pixels  # noqa: E402

WHITE, BLACK = (255, 255, 255), (0, 0, 0)


def canvas(width, height, *blocks, colour=WHITE):
    """Rows of pixels, with `(x, y, width, height, colour)` blocks on them."""
    rows = [[colour] * width for _ in range(height)]
    for x, y, w, h, c in blocks:
        for row in rows[y:y + h]:
            row[x:x + w] = [c] * w
    return rows


def _predict(kind, a, b, c):
    if kind == 4:
        p = a + b - c
        return min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
    return (0, a, b, (a + b) // 2)[kind]


def png(path, rows, filters=(0,), alpha=False, header=None):
    bpp = 4 if alpha else 3
    body, prev = b'', bytes(len(rows[0]) * bpp)
    for y, row in enumerate(rows):
        raw = bytes(v for p in row for v in (*p, 255)[:bpp])
        kind = filters[y % len(filters)]
        body += bytes([kind]) + bytes(
            (raw[i] - _predict(kind, raw[i - bpp] if i >= bpp else 0, prev[i], prev[i - bpp] if i >= bpp else 0)) & 255
            for i in range(len(raw)))
        prev = raw

    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))

    header = header or (len(rows[0]), len(rows), 8, 6 if alpha else 2, 0, 0, 0)
    Path(path).write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', *header))
                           + chunk(b'IDAT', zlib.compress(body)) + chunk(b'IEND', b''))


class PixelsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / 'shot.png'

    def image(self, rows, **more):
        png(self.file, rows, **more)
        return pixels.read_png(self.file)

    def test_all_five_filters(self):
        rows = [[((x * 37 + y) % 256, (y * 91) % 256, (x * y) % 256) for x in range(13)] for y in range(11)]
        for alpha in (False, True):
            for filters in ((0,), (1,), (2,), (3,), (4,), (0, 1, 2, 3, 4)):
                with self.subTest(filters=filters, alpha=alpha):
                    width, height, got = self.image(rows, filters=filters, alpha=alpha)
                    self.assertEqual((width, height), (13, 11))
                    bpp = 4 if alpha else 3
                    self.assertEqual([[tuple(got[y][x * bpp:x * bpp + 3]) for x in range(13)] for y in range(11)],
                                     rows)

    def test_decodes_no_further_than_asked(self):
        rows = self.image(canvas(10, 50))[2]
        rows[4]
        self.assertEqual(len(rows.rows), 5)

    def test_other_files_are_refused(self):
        for header in ((2, 2, 16, 2, 0, 0, 0), (2, 2, 8, 0, 0, 0, 0), (2, 2, 8, 2, 0, 0, 1)):
            png(self.file, canvas(2, 2), header=header)
            with self.assertRaises(QaError):
                pixels.read_png(self.file)
        self.file.write_bytes(b'PNG')
        with self.assertRaises(QaError):
            pixels.read_png(self.file)

    def test_drawn(self):
        box = (0, 0, 100, 40)
        self.assertFalse(pixels.drawn(self.image(canvas(100, 40)), box))
        self.assertTrue(pixels.drawn(self.image(canvas(100, 40, (40, 15, 10, 4, BLACK))), box))
        self.assertFalse(pixels.drawn(self.image(canvas(100, 40, (40, 15, 11, 1, BLACK))), box))  # too few
        self.assertFalse(pixels.drawn(self.image(canvas(100, 40, (0, 0, 100, 2, BLACK))), box))  # a separator
        self.assertFalse(pixels.drawn(self.image(canvas(100, 40, (40, 15, 10, 4, (240, 240, 240)))), box))
        self.assertFalse(pixels.drawn(self.image(canvas(100, 40)), (200, 200, 10, 10)))

    def test_unexplained(self):
        stripes = [(x, 100, 2, 4, BLACK) for x in (10, 50, 90)]
        image = self.image(canvas(200, 300, *stripes))
        whole = {'type': 'Application', 'label': 'App', 'frame': {'x': 0, 'y': 0, 'width': 200, 'height': 300}}
        text = {'type': 'StaticText', 'label': 'a', 'frame': {'x': 0, 'y': 90, 'width': 120, 'height': 30}}
        bar = text | {'type': 'Slider', 'label': 'Horizontal scroll bar, 1 page'}
        self.assertTrue(pixels.unexplained(image, [whole], 1))
        self.assertTrue(pixels.unexplained(image, [whole, bar], 1))
        self.assertFalse(pixels.unexplained(image, [whole, text], 1))
        self.assertFalse(pixels.unexplained(self.image(canvas(200, 300, (10, 5, 100, 20, BLACK))), [], 1))


if __name__ == '__main__':
    unittest.main()
