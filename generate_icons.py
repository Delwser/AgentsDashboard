"""Generate the logo for the page, the Chrome extension and the Windows program (no external deps).

The logo is a folded letter A in vivid red with a white diamond, on a black tile with two cut
corners. Its shapes live only here: logo.svg, the PNGs and the .ico are all drawn from them.
"""
import math, os, struct, zlib

BLACK, WHITE = (10, 10, 11), (255, 255, 255)
RED, DARK_RED = (255, 26, 43), (196, 0, 15)
MIC = (61, 255, 176)  # green: a red dot would disappear over the red logo

# (color, points) on a 64x64 canvas, from back to front.
LOGO = [
    (BLACK,    [(14, 0), (64, 0), (64, 50), (50, 64), (0, 64), (0, 14)]),
    (RED,      [(32, 9), (32, 32), (20.5, 54), (8, 54)]),
    (DARK_RED, [(32, 9), (56, 54), (43.5, 54), (32, 32)]),
    (WHITE,    [(32, 40), (39, 48), (32, 56), (25, 48)]),
]


def _circle(cx, cy, r, n=48):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


MIC_DOT = [(BLACK, _circle(52, 52, 12)), (MIC, _circle(52, 52, 9))]


def _coverage(points, size, rows=16):
    """How much of each pixel the polygon covers, 0 to 1 (smooth edges)."""
    pts = [(x * size / 64, y * size / 64) for x, y in points]
    cov = [[0.0] * size for _ in range(size)]
    for i in range(size * rows):
        y = (i + .5) / rows
        xs = sorted(x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]) if (y1 <= y) != (y2 <= y))
        line = cov[i // rows]
        for a, b in zip(xs[::2], xs[1::2]):
            for x in range(max(0, int(a)), min(size, math.ceil(b))):
                line[x] += max(0.0, min(b, x + 1) - max(a, x)) / rows
    return cov


def draw(size, mic=False):
    """Logo as rows of (r, g, b, a); with a green dot in the corner when the microphone is open."""
    img = [[(0, 0, 0, 0.0)] * size for _ in range(size)]
    for color, points in LOGO + (MIC_DOT if mic else []):
        for row, line in zip(img, _coverage(points, size)):
            for x, c in enumerate(line):
                if c > 0:
                    *under, ua = row[x]
                    c = min(c, 1.0)
                    a = c + ua * (1 - c)
                    row[x] = (*((n * c + u * ua * (1 - c)) / a for n, u in zip(color, under)), a)
    return [[(round(r), round(g), round(b), round(a * 255)) for r, g, b, a in row] for row in img]


def write_svg(path):
    shapes = ''.join('<path d="M{}Z" fill="#{:02x}{:02x}{:02x}"/>'.format(
        'L'.join(f'{x} {y}' for x, y in points), *color) for color, points in LOGO)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{shapes}</svg>\n')
    print(f"  Created {path}")


def png_bytes(img):
    size = len(img)

    def row_bytes(row):
        return b'\x00' + bytes([c for px in row for c in px])

    raw = b''.join(row_bytes(row) for row in img)
    compressed = zlib.compress(raw, 9)

    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', compressed) + chunk(b'IEND', b'')


def write_png(path, size, mic=False):
    with open(path, 'wb') as f:
        f.write(png_bytes(draw(size, mic)))
    print(f"  Created {path} ({size}x{size})")


def write_ico(path, sizes=(16, 24, 32, 48, 64, 256)):
    """Plain bitmaps for the small sizes (some parts of Windows can't read PNG there), PNG for 256."""
    entries, blobs, offset = b'', b'', 6 + 16 * len(sizes)
    for s in sizes:
        img = draw(s)
        if s == 256:
            blob = png_bytes(img)
        else:
            header = struct.pack('<IiiHHIIiiII', 40, s, s * 2, 1, 32, 0, 0, 0, 0, 0, 0)
            pixels = b''.join(bytes([b, g, r, a]) for row in reversed(img) for r, g, b, a in row)
            blob = header + pixels + bytes((s + 31) // 32 * 4 * s)
        entries += struct.pack('<BBBBHHII', s % 256, s % 256, 0, 0, 1, 32, len(blob), offset)
        blobs += blob
        offset += len(blob)
    with open(path, 'wb') as f:
        f.write(struct.pack('<HHH', 0, 1, len(sizes)) + entries + blobs)
    print(f"  Created {path}")


if __name__ == '__main__':
    dirs = [
        'extension/icons',
        'frontend/static/icons',
    ]
    sizes = [16, 32, 48, 128]

    for d in dirs:
        os.makedirs(d, exist_ok=True)
        for s in sizes:
            write_png(os.path.join(d, f'icon{s}.png'), s)

    write_svg('frontend/static/icons/logo.svg')

    os.makedirs('desktop/icones', exist_ok=True)
    write_png('desktop/icones/relogio.png', 32)
    write_png('desktop/icones/relogio-mic.png', 32, mic=True)
    write_ico('desktop/icones/AgentsDashboard.ico')

    print("Icons generated.")
