"""Makes luna_face.ico, the launcher icon: Luna's face on a sunset tile, in every size Windows asks for.

Only needed when changing how the icon looks: python draw_icon.py
"""
import os
import struct
import zlib
from math import hypot

from draw_cat import HERE, read_png

BIG = 512                                     # drawn at this size, then shrunk
FACE = 255.5, 52                              # middle of her head and top of her ears in react.png
TOP, BOTTOM = (255, 190, 98), (255, 92, 118)  # sunset, like the wallpaper
GLOW, FRAME = (255, 224, 168), (255, 236, 206)


def face(rows, n, x, y):
    """One point of the picture without its green background: r, g, b, a."""
    def point(px):
        r, g, b = rows[int(y)][px * n:px * n + 3]
        most = max(r, b)
        a = 1 - (g - most) / 255 if g > most else 1
        return r, min(g, most), b, 0 if a < .3 else 1 if a > .8 else (a - .3) / .5
    here = point(int(x))
    if here[3] < 1 and abs(x - FACE[0]) < 6:  # the outline has a small gap on top of her head
        left, right = point(int(x) - 7), point(int(x) + 7)
        if left[3] == right[3] == 1:
            return left
    return here


def tile(picture, zoom, ears, edge):
    """Her head and shoulders rising inside a framed, rounded square."""
    n, rows = picture
    size, r, k, out = BIG / 2 - 8, 112, zoom * 2, []
    for v in range(BIG):
        line = []
        for u in range(BIG):
            x, y = u + .5 - BIG / 2, v + .5 - BIG / 2
            inside = r - hypot(max(abs(x) - size + r, 0), max(abs(y) - size + r, 0))  # distance to the rim
            if abs(x) > size - r > abs(y):
                inside = size - abs(x)
            elif abs(y) > size - r > abs(x):
                inside = size - abs(y)
            cover = max(0, min(1, inside + .5))
            if not cover:
                line.append((0, 0, 0, 0))
                continue
            t, glow = v / BIG, max(0, 1 - hypot(x, y) / 270) ** 1.3 * .8
            back = [(a + (b - a) * t) * (1 - glow) + c * glow for a, b, c in zip(TOP, BOTTOM, GLOW)]
            cat = face(rows, n, FACE[0] + x / k, max(30, FACE[1] + (v + .5 - ears * 2) / k))
            colour = [c * cat[3] + b * (1 - cat[3]) for c, b in zip(cat, back)]
            rim = max(0, min(1, edge - inside + .5))
            line.append((*[c * (1 - rim) + f * rim for c, f in zip(colour, FRAME)], cover))
        out.append(line)
    return out


def shrink(image, size):
    """Each new point is the average of the points it covers."""
    k, out = BIG / size, []
    spans = [[(p, min((i + 1) * k, p + 1) - max(i * k, p)) for p in range(int(i * k), min(BIG, int((i + 1) * k) + 1))
              if min((i + 1) * k, p + 1) > max(i * k, p)] for i in range(size)]
    for ys in spans:
        line = []
        for xs in spans:
            r = g = b = a = 0
            for y, wy in ys:
                row = image[y]
                for x, wx in xs:
                    p = row[x]
                    w = wy * wx * p[3]
                    r, g, b, a = r + p[0] * w, g + p[1] * w, b + p[2] * w, a + w
            line.append((r / a, g / a, b / a, a / (k * k)) if a else (0, 0, 0, 0))
        out.append(line)
    return out


def brighten(image):
    """Tiny sizes blur her pupils into the yellow, so give the eyes their shine back."""
    top, bottom, side = len(image) * .3, len(image) * .62, len(image) * .14
    return [[(min(255, r * 1.5), min(255, g * 1.45), b, a)
             if top < y < bottom and side < x < len(row) - side and r > b + 40 else (r, g, b, a)
             for x, (r, g, b, a) in enumerate(row)] for y, row in enumerate(image)]


def png(image):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\0" + bytes(round(c) for r, g, b, a in row for c in (r, g, b, a * 255)) for row in image)
    head = struct.pack(">IIBBBBB", len(image), len(image), 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def bitmap(image):
    """The older format that every part of Windows can read for small icons."""
    size = len(image)
    head = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    colours = b"".join(bytes(round(c) for r, g, b, a in row for c in (b, g, r, a * 255)) for row in reversed(image))
    return head + colours + bytes((size + 31) // 32 * 4 * size)


def all_sizes():
    picture = read_png(os.path.join(HERE, "art", "react.png"))
    near, far = tile(picture, 1.36, 21, 13), tile(picture, 1.2, 32, 9)
    small = {s: brighten(shrink(near, s)) for s in (16, 20, 24, 30, 32)}
    return small | {s: shrink(far, s) for s in (40, 48, 60, 64, 72, 80, 96, 128, 256)}  # 60: medium icons at 125%


def main():
    images = all_sizes()
    data = {s: png(im) if s > 96 else bitmap(im) for s, im in images.items()}
    at, table = 6 + 16 * len(data), b""
    for s, d in data.items():
        table += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(d), at)
        at += len(d)
    with open(os.path.join(HERE, "luna_face.ico"), "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, len(data)) + table + b"".join(data.values()))
    return images


if __name__ == "__main__":
    main()
