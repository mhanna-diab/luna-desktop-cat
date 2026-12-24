"""Turns the pictures in the art folder into the cat's animation frames (sprites.bin).

Each picture is a sheet of cats on green. In all of them she keeps to the same spot of her cell, so
poses follow each other without a jump. Her walk is made from one standing picture, by moving the
four legs in the order and rhythm of a real cat. Only needed when changing how she looks:
python draw_cat.py [preview.png]
"""
import json
import os
import struct
import sys
import zlib
from math import cos, floor, pi, sin

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FEET = 264, 204, 6            # frame size, and empty rows under her paws
SIZE = 160 / 368                    # she sits 160 pixels high; in the sheets that is 368
SPOT = 245, 455                     # where she stands inside a cell of a sheet
DOT = 2                             # she is drawn in pixels this many screen dots wide
FUR = 29, 31, 36                    # the pictures differ a little in colour: bring them all to this black
RIM = (176, 168, 188, 105)          # faint light edge, so a black cat still shows on a dark screen
# corners of the cells, where a sheet differs from the usual (0 or 501, 0 or 511)
CELLS = {"pick": ((28, 540), (20, 532)), "lie": ((0, 485), (0, 512)), "rest": ((0, 643), (0, 337)), "belly": ((0, 512), (0, 489))}


def read_png(path_):
    """Bytes per pixel and rows of an 8-bit RGB or RGBA PNG."""
    data, pos, packed = open(path_, "rb").read(), 8, b""
    while pos < len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + size]
        if kind == b"IHDR":
            width, height, depth, color = struct.unpack(">IIBB", body[:10])
        elif kind == b"IDAT":
            packed += body
        pos += size + 12
    if depth != 8 or color not in (2, 6):
        raise SystemExit("save the picture as a normal colour PNG first")
    n = 4 if color == 6 else 3
    raw, stride, prev, rows = zlib.decompress(packed), width * n, bytearray(width * n), []
    for y in range(height):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a, b, c = (line[i - n] if i >= n else 0), prev[i], (prev[i - n] if i >= n else 0)
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        prev = line
    return n, rows


# ---------- cutting out ----------
SHEETS = {}


def cat(sheet, number=0, box=(-20, -10, 511, 520)):
    """One cat of a sheet (0 to 3) as {(x, y): (r, g, b, a)}, counted from the corner of her cell."""
    if sheet not in SHEETS:
        SHEETS[sheet] = read_png(os.path.join(HERE, "art", sheet + ".png"))
    n, rows = SHEETS[sheet]
    xs, ys = CELLS.get(sheet, ((0, 501), (0, 511)))
    ox, oy, out = xs[number % 2], ys[number // 2], {}
    for y in range(max(box[1], -oy), min(box[3], len(rows) - oy)):
        line = rows[y + oy]
        for x in range(max(box[0], -ox), min(box[2], len(line) // n - ox)):
            r, g, b = line[(x + ox) * n:(x + ox) * n + 3]
            most = max(r, b)
            a = 1 - (g - most) / 255 if g > most else 1
            if a > .3:
                g = min(g, most)
                if sheet in ("pick", "lie") and 55 < r < 150 and b < g * .8:  # their ears came out too yellow
                    g, b = r * .7, r * .58
                out[x, y] = (r, g, b, 1 if a > .8 else (a - .3) / .5)
    # specks and pieces of a neighbour touch the edge or are small: keep the biggest connected part
    left, best = set(out), set()
    while left:
        part, stack = set(), [left.pop()]
        while stack:
            x, y = stack.pop()
            part.add((x, y))
            for p in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1), (x + 1, y + 1), (x - 1, y - 1), (x + 1, y - 1), (x - 1, y + 1)):
                if p in left:
                    left.remove(p)
                    stack.append(p)
        if len(part) > len(best):
            best = part
    return {p: out[p] for p in best}


def gold(pic):
    """Every open eye of a cut-out: left, top, right, bottom, and where her pupil looks (-1 to 1)."""
    left, found = {p for p, (r, g, b, a) in pic.items() if r > 150 and 80 < g < 225 and b < 125 and r > g + 12 and g > b + 30}, []
    while left:
        part, stack = [], [left.pop()]
        while stack:
            x, y = stack.pop()
            part.append((x, y))
            for q in [(x + i, y + j) for i in range(-9, 10) for j in range(-5, 6)]:
                if q in left:
                    left.remove(q)
                    stack.append(q)
        if len(part) > 24:
            l, r = min(q[0] for q in part), max(q[0] for q in part) + 1
            t, b = min(q[1] for q in part), max(q[1] for q in part) + 1
            pupil = [(x, y) for x in range(l + 2, r - 2) for y in range(t + 2, b - 2) if max(pic.get((x, y), (255,))[:3]) < 60]
            look = [sum(q[i] for q in pupil) / len(pupil) + .5 for i in (0, 1)] if pupil else [(l + r) / 2, (t + b) / 2]
            found.append((l, t, r, b, (2 * look[0] - l - r) / (r - l), (2 * look[1] - t - b) / (b - t)))
    return found


AMBER = {"a": (250, 188, 56), "g": (214, 138, 30), "P": (9, 9, 10), "W": (252, 248, 236)}


def eye(wide, high, right, down):
    """A round eye in whole pixels: amber, darker below, with a pupil and a shine."""
    rows = [["a" if y < high / 2 else "g" for _ in range(wide)] for y in range(high)]
    for y in (0, high - 1):
        for x in (0, wide - 1):
            rows[y][x] = "P"
    thick = 2 if wide % 2 == 0 else 3 if wide > 4 else 1
    x0 = min(max((wide - thick) // 2 + right, thick == 2), wide - thick - (thick == 2))
    y0 = min(max(1 + down, 0), 2)
    for y in range(y0, min(high - 1, y0 + high - 2)):
        for x in range(x0, x0 + thick):
            rows[y][x] = "P"
    rows[y0][x0] = "W"
    return rows


def grey(c):
    """Whisker coloured: lighter than fur, without the pink of her paws or the white of paper."""
    return min(c[:3]) > 68 and max(c[:3]) < 190 and max(c[:3]) - min(c[:3]) < 42 and c[0] - c[1] < 14


def smooth(art):
    """Clean the outline: no single pixels on or in a straight edge, and no pinholes."""
    for x, y in list(art):
        for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)):  # sticking out in this direction from a flat edge
            foot = [(x - i + n * j, y - j + n * i) in art for n in (-1, 0, 1)] + [(x - 2 * i + n * j, y - 2 * j + n * i) in art for n in range(-4, 5)]
            beside = [(x + n * j, y + n * i) in art for n in (-1, 1)]
            if all(foot) and not any(beside) and (x + i, y + j) not in art:
                art.pop((x, y), None)
    for x, y in list(art):  # and a pair of them on top of her head
        if ((x + 1, y) in art and not any((q, y) in art for q in (x - 1, x + 2)) and not any((q, y - 1) in art for q in (x, x + 1))
                and all((q, y + 1) in art for q in range(x - 1, x + 3)) and all((q, y + 2) in art for q in range(x - 4, x + 6))):
            art.pop((x, y), None)
            art.pop((x + 1, y), None)
    for x, y in {(x + i, y + j) for x, y in art for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))} - art.keys():
        near = [art[q] for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if q in art]
        if len(near) >= 3:
            art[x, y] = min(near)


def sleepy(wide):
    """A half-closed eye: a level lid, so she looks drowsy and not angry."""
    middle = "g" + "P" * (wide - 2) + "g"
    return "P" * wide, middle, " " + "g" * (wide - 2) + " "


def fit(pic, size=SIZE, spot=SPOT, mirror=False, look=None):
    """Shrink to desktop size as pixel art, with her spot at (0, 0), and give her fur the common colour.

    Averaging would blur her eyes and whiskers, so every pixel takes the colour that fills most of it.
    """
    cells, (sx, sy), k = {}, spot, size / DOT
    for (x, y), c in pic.items():
        at = floor((sx - x - .5 if mirror else x + .5 - sx) * k), floor((y + .5 - sy) * k)
        cells.setdefault(at, []).append(c)
    full, art = 1 / k / k, {}
    for p, part in cells.items():
        if sum(c[3] for c in part) < .5 * full:
            continue
        light = [c for c in part if max(c[:3]) > 78 and not grey(c)]  # her whiskers are thinner than a pixel: they would only leave dots
        chosen = light if len(light) >= .36 * len(part) else [c for c in part if max(c[:3]) <= 78] or part
        shine = [c for c in chosen if min(c[:3]) > 170]
        if len(shine) >= .3 * len(part):
            chosen = shine
        art[p] = tuple(sum(c[i] for c in chosen) / len(chosen) for i in range(3)) + (1,)
        if grey(art[p]):
            art[p] = tuple(v * .9 for v in FUR) + (1,)
    smooth(art)
    dark = [c for c in art.values() if c[3] == 1 and max(c[:3]) <= 78]
    mean = [sum(c[i] for c in dark) / len(dark) for i in range(3)]
    for l, t, r, b, right, down in gold(pic):  # averaged eyes come out lopsided, so set each one in whole pixels
        l, r = ((sx - r) * k, (sx - l) * k) if mirror else ((l - sx) * k, (r - sx) * k)
        t, b = (t - sy) * k, (b - sy) * k
        wide, high = round(r - l), round(b - t)
        if wide < 3:
            continue
        shape = eye(wide, high, round(right * 1.4) * (-1 if mirror else 1) if look is None else look, round(down * 1.4)) if high >= 4 else sleepy(max(4, wide))
        wide, high = len(shape[0]), len(shape)
        x0, y0 = round((l + r - wide) / 2), round((t + b - high) / 2)
        for x in range(x0 - 2, x0 + wide + 2):  # leftovers of the drawn eye
            for y in range(y0 - 2, y0 + high + 2):
                c = art.get((x, y))
                if c and c[0] > 78 and c[0] > c[2] + 30:
                    art[x, y] = tuple(mean) + (1,)
        for y, row in enumerate(shape):
            for x, c in enumerate(row):
                if c != " ":
                    art[x0 + x, y0 + y] = AMBER[c] + (1,)
    out = {}
    for (x, y), c in art.items():
        if max(c[:3]) <= 78:  # the common black, with a little more contrast so her fur keeps its texture
            c = tuple(max(3, want + (v - m) * 1.3 * want / m) for v, m, want in zip(c, mean, FUR)) + (c[3],)
        for i in range(DOT):
            for j in range(DOT):
                out[x * DOT + i, y * DOT + j] = c
    return out


# ---------- the walk ----------
#        area of the leg            top  sole  in front  starts its step
LEGS = ((100, 174, lambda y: 174, 364, 431, True, 0),                            # back leg on our side
        (174, 246, lambda y: 246, 364, 422, False, .5),                          # back leg behind
        (246, 0, lambda y: 328 + max(0, y - 408) * .65, 370, 442, True, .25),    # front leg on our side
        (0, 392, None, 370, 433, False, .75))                                    # front leg behind
REACH, LIFT, GROUND = 46, 17, .62   # how far and high a paw moves, and the part of a step it stays down
STRIDE = 2 * REACH / GROUND * SIZE  # pixels she moves in one full walk, so no paw ever slides


def paw(t):
    """Where a paw is at moment t of its step: forward (+1) to back (-1), and how high."""
    t %= 1
    if t < GROUND:
        return 1 - 2 * t / GROUND, 0
    u = (t - GROUND) / (1 - GROUND)
    return -1 + 2 * u * u * (3 - 2 * u), sin(pi * u)


def step(pic, t):
    """The standing cat at moment t (0 to 1) of a full walk."""
    bob = 0 if cos(4 * pi * t) < 0 else DOT / SIZE  # her body rises by one whole pixel, twice a step
    body, legs, edge = {}, [{}, {}, {}, {}], LEGS[2][2]
    for (x, y), c in pic.items():
        if y < 364 or (y < 370 and x >= 246):
            if x < 106:  # the tail swings softly with the walk
                y += round(6 * ((106 - x) / 80) ** 1.5 * sin(2 * pi * t))
            body[x, round(y - bob)] = c
        else:
            legs[0 if x < 174 else 1 if x < 246 else 2 if x <= edge(y) else 3][x, y] = c
    out = {}
    for front in (False, True):
        for pixels, (_, _, _, top, sole, near, start) in zip(legs, LEGS):
            if near != front:
                continue
            swing, up = paw(t - start)
            high, low = top - bob, sole - LIFT * up
            back = {}
            for (x, y), c in pixels.items():
                back.setdefault(y, []).append((x, c))
            for y in range(floor(high) - 1, floor(low) + 1):
                far = min(1, max(0, (y - high) / (low - high)))
                line = back.get(min(sole, round(top + far * (sole - top))), ())
                bend = (7 if top == 370 else -6) * up * sin(pi * far)  # wrists fold forward, hocks back
                shift = round(REACH * swing * far ** 1.15 + bend)
                for x, c in line:
                    out[x + shift, y] = c
        if not front:
            out.update(body)
    return out


# ---------- small movements: whole pixels only, so she stays crisp ----------
def breathe(art, line, up):
    """Everything above the line rises by 'up' pixels; the row at the line fills the gap."""
    if not up:
        return art
    out = {}
    for (x, y), c in art.items():
        if y > line:
            out[x, y] = c
        else:
            out[x, y - up] = c
            if y == line:
                for k in range(up):
                    out[x, y - k] = c
    return out


def curl(art, amount=0, height=1):
    """Swing the lifted tail (left of her) sideways, most at its tip, or hold it lower."""
    out = {p: c for p, c in art.items() if p[0] >= -52}
    for (x, y), c in art.items():
        if x < -52:
            lower = 1 - (1 - height) * min(1, (-52 - x) / 14)
            shift = round(amount * (max(0, -8 - y) / 62) ** 1.3)
            if x >= -53 - abs(shift):  # no gap where the tail begins
                out.setdefault((x, round(y * lower)), c)
            out.setdefault((x + shift, round(y * lower)), c)
    return out


def twitch(art, left, top, low, amount):
    """Tilt an ear (right of 'left', between rows top and low) sideways."""
    out = {}
    for (x, y), c in art.items():
        if x >= left and top <= y < low:
            shift = round(amount * (low - y) / (low - top))
            if x - left < shift:  # no gap where the ear begins
                out[x, y] = c
            x += shift
        out[x, y] = c
    return out


def wiggle(art, amount):
    """Shake her behind before a jump."""
    out = {}
    for (x, y), c in art.items():
        if x < 20:
            y += round(amount * min(1, (20 - x) / 70))
        out[x, y] = c
    return out


def sway(art, amount):
    """Swing sideways from the top, like something held by the scruff."""
    top = min(y for _, y in art)
    return {(x + round(amount * ((y - top) / -top) ** 1.5), y): c for (x, y), c in art.items()}


def tilt(pic, degrees):
    """Turn a cut-out clockwise around its middle."""
    c, s = cos(degrees * pi / 180), sin(degrees * pi / 180)
    xs, ys = [p[0] for p in pic], [p[1] for p in pic]
    mx, my, out = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, {}
    for x in range(min(xs) - 40, max(xs) + 41):
        for y in range(min(ys) - 60, max(ys) + 61):
            at = round(mx + (x - mx) * c + (y - my) * s), round(my - (x - mx) * s + (y - my) * c)
            if at in pic:
                out[x, y] = pic[at]
    return out


def squash(pic, drop, neck, ground, middle=245):
    """Sink by 'drop' as a body does before a jump: below the neck she gets flatter and wider, her head keeps its shape."""
    xs, top, out, k = [p[0] for p in pic], min(p[1] for p in pic), {}, (ground - neck) / (ground - neck - drop)
    for y in range(top + drop, max(p[1] for p in pic) + 1):
        from_y = y - drop if y < neck + drop else ground - (ground - y) * k if y < ground else y
        wide = 1 + .0011 * drop * min(1, max(0, (from_y - neck) / (ground - neck)))
        for x in range(min(xs) - 30, max(xs) + 31):
            at = round(middle + (x - middle) / wide), round(from_y)
            if at in pic:
                out[x, y] = pic[at]
    return out


def squint(art):
    """Lower the lids halfway over both open eyes."""
    out = dict(art)
    left = {p for p, (r, g, b, a) in art.items() if r > 120 and r - b > 50}
    while left:
        part, stack = [], [left.pop()]
        while stack:
            x, y = stack.pop()
            part.append((x, y))
            for p in [(x + i, y + j) for i in (-2, -1, 0, 1, 2) for j in (-2, -1, 0, 1, 2)]:
                if p in left:
                    left.remove(p)
                    stack.append(p)
        if len(part) < 12:
            continue
        l, r = min(p[0] for p in part) - 1, max(p[0] for p in part) + 1
        t, b = min(p[1] for p in part) - 1, max(p[1] for p in part)
        for x in range(l, r + 1):
            for y in range(t, (t + b) // 2 + 1):
                if ((x - (l + r) / 2) / ((r - l) / 2 + .3)) ** 2 + ((y - (t + b) / 2) / ((b - t) / 2 + .6)) ** 2 <= 1:
                    out[x, y] = (8, 9, 11, 1) if y // DOT == (t + b) // 2 // DOT else FUR + (1,)
    return out


# ---------- the paper she carries, hearts and sleepy z's ----------
def paper():
    """The sheet of paper from the picture where she holds one."""
    pic = cat("pick", 3)
    white = {p for p, c in pic.items() if min(c[:3]) > 150 and p[0] > 330 and p[1] > 205}
    return {(x + i, y + j): pic[x + i, y + j] for x, y in white for i in range(-3, 4) for j in range(-3, 4) if (x + i, y + j) in pic}


def eyes(pic):
    """The middle of her two yellow eyes."""
    gold = [p for p, (r, g, b, a) in pic.items() if r > 170 and 90 < g < 215 and b < 110]
    return sum(p[0] for p in gold) / len(gold), sum(p[1] for p in gold) / len(gold)


def holding(pic, note, home):
    """Put the paper in her mouth, wherever her head is."""
    (x, y), (hx, hy) = eyes(pic), home
    dx, dy = round(x - hx), round(y - hy)
    return pic | {(u + dx, v + dy): c for (u, v), c in note.items()}


HEART = ("hh.hh", "hHhhh", "hhhhh", ".hhh.", "..h..")
ZED = ("zzzz", "..z.", ".z..", "zzzz")
INK = {"h": (236, 92, 118), "H": (255, 176, 190), "z": (238, 234, 246)}


def floating(shape, places, t, rise, size=2 * DOT):
    out = {}
    for k, (left, top) in enumerate(places):
        p = (t + k / len(places)) % 1
        for j, row in enumerate(shape):
            for i, c in enumerate(row):
                if c != ".":
                    for u in range(size):
                        for v in range(size):
                            at = int(left + p * 6) // DOT * DOT + i * size + u, int(top - p * rise) // DOT * DOT + j * size + v
                            out[at] = INK[c] + (min(1, 3 * p, 3 * (1 - p)) or .01,)
    return out


def finish(art, extra=None, shadow=True):
    """Bytes of one frame: BGRA with colour multiplied by alpha, as Windows wants."""
    # after any movement, put her back on the grid of whole pixels
    art = {(x, y): art[at] for x, y in {(x // DOT * DOT + i, y // DOT * DOT + j) for x, y in art for i in range(DOT) for j in range(DOT)}
           if (at := (x // DOT * DOT, y // DOT * DOT)) in art}
    rim, ground = {}, {}
    for (x, y), c in art.items():
        if c[3] > .5:
            for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if art.get((x + i, y + j), (0, 0, 0, 0))[3] < .5:
                    rim[x + i, y + j] = RIM[:3] + (RIM[3] / 255,)
    if shadow:
        feet = shadow if type(shadow) is tuple else [x for (x, y), c in art.items() if y > (-10 if shadow is True else shadow) and c[3] > .5]
        l, r = min(feet) - 6, max(feet) + 7
        for y in range(-5, FEET):
            for x in range(l, r):
                d = ((x - (l + r) / 2) / ((r - l) / 2)) ** 2 + (y / FEET) ** 2
                if d < 1:
                    ground[x, y] = (0, 0, 0, .38 * (1 - d))
    out = bytearray(W * H * 4)
    for layer in (ground, rim, art, extra or {}):
        for (x, y), (r, g, b, a) in layer.items():
            px, py = x + W // 2, y + H - FEET
            if 0 <= px < W and 0 <= py < H:
                i = (py * W + px) * 4
                for k, v in enumerate((b, g, r, 255)):
                    out[i + k] = min(255, round(v * a + out[i + k] * (1 - a)))
    return bytes(out)


# ---------- the poses ----------
def all_frames():
    stand, low, big = (245, 444), (245, 434), (0, 0, 560, 540)
    sit = [fit(cat("sit", k)) for k in range(4)]
    watch = [fit(cat("sit", 0), look=way) for way in (-1, 0, 1)]  # her eyes follow the mouse
    wave = [fit(cat("wave", k)) for k in range(4)]
    yawn = [fit(cat("yawn", k)) for k in range(4)]
    wash = [fit(cat("groom", k)) for k in range(4)]
    belly = [fit(tilt(cat("belly", k), 6), spot=low) for k in range(4)]  # so she lies flat on her back
    stretch = [fit(cat("stretch", k), spot=stand) for k in range(4)]
    sinking = [fit(cat("down", 1), spot=(245, 453)), fit(cat("down", 2))]
    lying = [fit(squash(cat("sit", 0), 46, 250, 455)), fit(squash(cat("sit", 0), 88, 250, 455)), fit(cat("lie", 1, big), SIZE * .82, (194, 454))]
    rest = cat("rest", 0, big), SIZE * .95, (399, 331), True
    gaze = [fit(*rest, look=way) for way in (-1, 0, 1)]
    loaf, closed = gaze[1], fit(cat("rest", 1, big), *rest[1:])
    curled = fit(cat("rest", 2, big), SIZE * .95, (373, 350), True)
    held, up = fit(cat("react", 0), spot=(255, 491)), fit(cat("react", 2))
    crouch = fit(cat("pounce", 0), spot=(245, 446))

    note, still = paper(), cat("down", 0)
    home = eyes(still)
    walk = [step(still, i / 12) for i in range(12)]
    carry = [step(still | note, i / 12) for i in range(12)]
    jump = [(cat("pounce", k), (245, y)) for k, y in ((1, 444), (2, 411), (3, 444))]
    gather = squash(jump[0][0], 46, 262, 444), (245, 444)  # legs under her, ready to push off
    run = [fit(pic, spot=at) for pic, at in (*jump, gather)]
    dash = [fit(holding(pic, note, home), spot=at) for pic, at in (*jump, gather)]
    leap = [run[3], *run[:3], fit(squash(jump[2][0], 40, 336, 444), spot=stand)]
    duck = [fit(squash(still, 60, 278, 444), spot=stand)]
    pick = [fit(cat("pick", k), spot=stand) for k in range(3)]

    turn = lambda i, n: sin(2 * pi * i / n)
    rise = lambda i, n, most: round((1 - cos(2 * pi * i / n)) / 2 * most / DOT) * DOT
    chest = lambda art, i, n: breathe(art, -62, rise(i, n, 2))
    order = lambda frames, numbers: [frames[i] for i in numbers]
    hearts = [floating(HEART, ((-50, -122), (86, -120)), i / 8, 46) for i in range(8)]
    zs = [floating(ZED, ((62, -84), (74, -98)), i / 8, 44) for i in range(8)]
    lifting = curl(sit[3], height=.45)
    poses = {  # "sit" and "loaf" only breathe; the app mixes in the "_" extras at random moments
        "sit": [chest(watch[1], i, 8) for i in range(8)],
        "sit_left": [chest(watch[0], i, 8) for i in range(8)],
        "sit_right": [chest(watch[2], i, 8) for i in range(8)],
        "sit_blink": [squint(sit[0]), sit[2], squint(sit[0])],
        "sit_tail": [lifting] + [curl(sit[3], a) for a in (0, -4, -6, -4, 0, 4, 5, 3, 0, -4, -5, -2, 0)] + [lifting],
        "sit_ear": [twitch(sit[0], 42, -160, -134, 2), sit[0]] * 2,
        "loaf": [breathe(loaf, -30, rise(i, 8, 2)) for i in range(8)],
        "loaf_left": [breathe(gaze[0], -30, rise(i, 8, 2)) for i in range(8)],
        "loaf_right": [breathe(gaze[2], -30, rise(i, 8, 2)) for i in range(8)],
        "loaf_blink": [squint(loaf), closed, squint(loaf)],
        "sitdown": sinking,
        "standup": sinking[::-1],
        "liedown": lying,
        "getup": lying[::-1],
        "duck": duck,
        "walk": [fit(w, spot=stand) for w in walk],
        "carry": [fit(c, spot=stand) for c in carry],
        "pick": pick,
        "groom": order(wash, (0, 1, 0, 1, 0, 1, 2, 3, 2, 3, 2, 3)),
        "stretch": order(stretch, (0, 0, 1, 2, 2, 2, 2, 2, 1, 0, 3, 3, 3, 3, 0, 0)),
        "yawn": order(yawn, (0, 1, 2, 2, 2, 2, 2, 1, 3, 3)) + [sit[2]],
        "crouch": [wiggle(crouch, a) for a in (0, 2, 0, -2)],
        "belly": order(belly, (0, 0, 1, 0, 1, 1, 2, 0, 2, 0, 3, 3, 3, 1, 0)),
        "wave": order(wave, (0,) + (2, 2, 3, 3) * 6 + (2, 0)),
        "up": [breathe(up, -62, rise(i, 8, 2)) for i in range(8)],
    }
    under = {"belly": -45, "walk": (-60, 62), "carry": (-60, 62), "pick": (-60, 62), "sit_tail": (-56, 44)}
    done = {name: [finish(f, shadow=under.get(name, True)) for f in frames] for name, frames in poses.items()}
    done["happy"] = [finish(chest(sit[2], i, 8), hearts[i]) for i in range(8)]
    done["sleep"] = [finish(breathe(curled, -34, rise(i, 8, 2)), zs[i]) for i in range(8)]
    done["hang"] = [finish(sway(held, 8 * turn(i, 12)), shadow=False) for i in range(12)]
    done["leap"] = [finish(f, shadow=False) for f in leap]
    done["run"] = [finish(f, shadow=-60) for f in run]
    done["dash"] = [finish(f, shadow=-60) for f in dash]
    return done


def pack(poses):
    """Every different frame once, and only the part of it that holds something."""
    index, boxes, data, lists = {}, [], [], {}
    for name, frames in poses.items():
        for f in frames:
            if f not in index:
                rows = [f[y * W * 4:(y + 1) * W * 4] for y in range(H)]
                used = [y for y, r in enumerate(rows) if any(r)]
                left = min((len(rows[y]) - len(rows[y].lstrip(b"\0"))) // 4 for y in used)
                right = max((len(rows[y].rstrip(b"\0")) + 3) // 4 for y in used)
                index[f] = len(boxes)
                boxes.append((left, used[0], right - left, used[-1] - used[0] + 1))
                data.append(b"".join(r[left * 4:right * 4] for r in rows[used[0]:used[-1] + 1]))
        lists[name] = [index[f] for f in frames]
    head = {"w": W, "h": H, "stride": round(STRIDE / 12, 3), "boxes": boxes, "poses": lists}
    return json.dumps(head).encode() + b"\n" + zlib.compress(b"".join(data), 9), sum(map(len, data))


def main(sheet=None):
    frames = all_frames()
    packed, size = pack(frames)
    with open(os.path.join(HERE, "sprites.bin"), "wb") as f:
        f.write(packed)
    if sheet:
        preview(frames, sheet)
    print({k: len(v) for k, v in frames.items()})
    print(len(set(f for v in frames.values() for f in v)), "different frames,", size // 1024, "KB in memory,", len(packed) // 1024, "KB on disk")


def preview(frames, name, across=6):
    """A PNG with the different frames of every pose on dark, light and blue, to check the result."""
    pick = [f for v in frames.values() for f in dict.fromkeys(v)]
    backs, raw = ((40, 24, 58), (240, 240, 240), (120, 170, 195)), b""
    pick += [bytes(W * H * 4)] * (-len(pick) % across)
    for r in range(0, len(pick), across):
        for y in range(H):
            line = bytearray()
            for c, art in enumerate(pick[r:r + across]):
                back = backs[(c + r // across) % 3]
                for i in range(y * W * 4, (y + 1) * W * 4, 4):
                    b, g, d, a = art[i:i + 4]
                    line += bytes(min(255, v + k * (255 - a) // 255) for v, k in zip((d, g, b), back))
            raw += b"\0" + bytes(line)
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    size = struct.pack(">IIBBBBB", W * across, H * (len(pick) // across), 8, 2, 0, 0, 0)
    with open(name, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", size) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
