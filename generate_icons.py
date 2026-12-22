"""Generate simple icons for the Chrome extension and the Windows program (no external deps)."""
import struct, zlib, math, os

def draw(size, mic=False):
    """Draw a simple robot/agent icon; with a red dot in the corner when the microphone is open."""
    img = [[(0, 13, 23)] * size for _ in range(size)]  # dark background

    def draw_rect(img, x1, y1, x2, y2, color):
        for y in range(max(0, y1), min(size, y2)):
            for x in range(max(0, x1), min(size, x2)):
                img[y][x] = color

    def draw_circle(img, cx, cy, r, color):
        for y in range(size):
            for x in range(size):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r ** 2:
                    img[y][x] = color

    s = size
    accent = (88, 166, 255)
    green  = (63, 185, 80)
    white  = (230, 237, 243)

    # Head
    draw_rect(img, s//4, s//8, 3*s//4, 5*s//8, accent)
    # Eyes
    draw_circle(img, s*3//8, s*5//16, s//12, white)
    draw_circle(img, s*5//8, s*5//16, s//12, white)
    # Pupils
    draw_circle(img, s*3//8, s*5//16, s//20, (0, 13, 23))
    draw_circle(img, s*5//8, s*5//16, s//20, (0, 13, 23))
    # Mouth
    draw_rect(img, s*3//8, s*4//8, s*5//8, s*4//8 + max(1, s//16), green)
    # Body
    draw_rect(img, s*3//10, s*5//8, 7*s//10, 7*s//8, (31, 41, 55))
    # Antenna
    draw_rect(img, s//2 - max(1, s//32), s//16, s//2 + max(1, s//32), s//8, white)
    draw_circle(img, s//2, s//16, max(1, s//16), green)

    if mic:
        draw_circle(img, s*25//32, s*25//32, s*7//32, (0, 13, 23))
        draw_circle(img, s*25//32, s*25//32, s*5//32, (255, 59, 72))
    return img


def png_bytes(img):
    size = len(img)

    def row_bytes(row):
        return b'\x00' + bytes([c for px in row for c in px])

    raw = b''.join(row_bytes(row) for row in img)
    compressed = zlib.compress(raw, 9)

    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)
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
            pixels = b''.join(bytes([b, g, r, 255]) for row in reversed(img) for r, g, b in row)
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

    os.makedirs('desktop/icones', exist_ok=True)
    write_png('desktop/icones/relogio.png', 32)
    write_png('desktop/icones/relogio-mic.png', 32, mic=True)
    write_ico('desktop/icones/AgentsDashboard.ico')

    print("Icons generated.")
