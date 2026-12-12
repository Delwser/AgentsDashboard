"""Generate simple PNG icons for the Chrome extension (no external deps)."""
import struct, zlib, math, os

def write_png(path, size):
    """Draw a simple robot/agent icon in pure PNG bytes (no Pillow needed)."""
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

    # Encode PNG
    def row_bytes(row):
        return b'\x00' + bytes([c for px in row for c in px])

    raw = b''.join(row_bytes(row) for row in img)
    compressed = zlib.compress(raw, 9)

    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', compressed) + chunk(b'IEND', b'')

    with open(path, 'wb') as f:
        f.write(png)
    print(f"  Created {path} ({size}x{size})")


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

    print("Icons generated.")
