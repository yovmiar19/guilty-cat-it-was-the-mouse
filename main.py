#!/usr/bin/env python3
"""It Was the Mouse - a guilty cat caught red-handed (well, coffee-pawed).

Pure Python standard library. A small scanline rasterizer draws the scene
at twice the final size, then a box filter downscales it to a single
1024x1024 PNG written to /output/entry.png (override with ENTRY_OUT).
"""
import math
import os
import struct
import zlib

SS = 2                     # supersampling factor
SIZE = 1024
W = H = SIZE * SS
pixels = bytearray(W * H * 3)

INK = (44, 32, 40)
WALL = (178, 226, 216)
WALL_D = (140, 200, 192)
CREAM = (255, 246, 224)
FLOOR = (222, 168, 104)
FLOOR_D = (196, 138, 80)
ORANGE = (246, 140, 42)
ORANGE_D = (214, 102, 26)
ORANGE_L = (255, 176, 84)
PINK = (248, 130, 150)
RED = (214, 40, 52)
RED_D = (168, 26, 40)
COFFEE = (96, 52, 28)
COFFEE_L = (140, 84, 44)
GREY = (150, 154, 168)
GREY_D = (112, 116, 134)
WHITE = (255, 255, 255)


def _span(y, x0, x1, colour, alpha=255):
    y = int(y)
    x0 = max(0, int(x0))
    x1 = min(W - 1, int(x1))
    if x1 < x0 or not 0 <= y < H:
        return
    start = (y * W + x0) * 3
    end = (y * W + x1 + 1) * 3
    if alpha >= 255:
        pixels[start:end] = bytes(colour) * (x1 - x0 + 1)
    else:
        keep = 1.0 - alpha / 255.0
        gain = alpha / 255.0
        for ch in range(3):
            seg = pixels[start + ch:end:3]
            pixels[start + ch:end:3] = bytes(
                int(v * keep + colour[ch] * gain) for v in seg)


def rect(x0, y0, x1, y1, colour, alpha=255):
    for y in range(max(0, int(y0 * SS)), min(H, int(y1 * SS))):
        _span(y, x0 * SS, x1 * SS - 1, colour, alpha)


def _row_extent(dy, rx, ry, cos_r, sin_r):
    """Half-chord of a rotated ellipse on the scanline offset dy."""
    a = (cos_r / rx) ** 2 + (sin_r / ry) ** 2
    b = 2 * dy * cos_r * sin_r * (1 / rx ** 2 - 1 / ry ** 2)
    c = (dy * sin_r / rx) ** 2 + (dy * cos_r / ry) ** 2 - 1
    disc = b * b - 4 * a * c
    if disc < 0:
        return None
    root = math.sqrt(disc)
    return (-b - root) / (2 * a), (-b + root) / (2 * a)


def ellipse(cx, cy, rx, ry, colour, alpha=255, rot=0.0, outline=None, ow=5):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    reach = max(rx, ry) + 2
    cos_r, sin_r = math.cos(rot), math.sin(rot)
    inner_rx = max(1.0, rx - ow * SS)
    inner_ry = max(1.0, ry - ow * SS)
    for y in range(max(0, int(cy - reach)), min(H, int(cy + reach) + 1)):
        ext = _row_extent(y - cy, rx, ry, cos_r, sin_r)
        if ext is None:
            continue
        left, right = cx + ext[0], cx + ext[1]
        if outline is None:
            _span(y, left, right, colour, alpha)
            continue
        inner = _row_extent(y - cy, inner_rx, inner_ry, cos_r, sin_r)
        if inner is None:
            _span(y, left, right, outline, alpha)
        else:
            _span(y, left, cx + inner[0], outline, alpha)
            _span(y, cx + inner[1], right, outline, alpha)
            _span(y, cx + inner[0], cx + inner[1], colour, alpha)


def disc(cx, cy, r, colour, alpha=255, outline=None, ow=4):
    ellipse(cx, cy, r, r, colour, alpha=alpha, outline=outline, ow=ow)


def stroke(p, q, colour, width=6, alpha=255):
    """Thick line segment stamped with round caps."""
    px, py, qx, qy = p[0] * SS, p[1] * SS, q[0] * SS, q[1] * SS
    radius = width * SS / 2
    steps = max(1, int(math.hypot(qx - px, qy - py) / max(2.0, radius * 0.5)))
    for i in range(steps + 1):
        cx = px + (qx - px) * i / steps
        cy = py + (qy - py) * i / steps
        for y in range(int(cy - radius), int(cy + radius) + 1):
            dy = y - cy
            if abs(dy) <= radius:
                dx = math.sqrt(radius * radius - dy * dy)
                _span(y, cx - dx, cx + dx, colour, alpha)


def polyline(points, colour, width=6, alpha=255):
    for p, q in zip(points, points[1:]):
        stroke(p, q, colour, width, alpha)


def bezier(p, ctrl, q, colour, width=6, alpha=255):
    prev = p
    for i in range(1, 41):
        t = i / 40
        point = ((1 - t) ** 2 * p[0] + 2 * (1 - t) * t * ctrl[0] + t * t * q[0],
                 (1 - t) ** 2 * p[1] + 2 * (1 - t) * t * ctrl[1] + t * t * q[1])
        stroke(prev, point, colour, width, alpha)
        prev = point


def arc(cx, cy, rx, ry, start, end, colour, width=6):
    steps = max(24, int(abs(end - start) * max(rx, ry)))
    prev = (cx + rx * math.cos(start), cy + ry * math.sin(start))
    for i in range(1, steps + 1):
        t = start + (end - start) * i / steps
        point = (cx + rx * math.cos(t), cy + ry * math.sin(t))
        stroke(prev, point, colour, width)
        prev = point


def polygon(points, colour, alpha=255, outline=INK, ow=5):
    ys = [p[1] for p in points]
    for yy in range(max(0, int(min(ys) * SS)), min(H - 1, int(max(ys) * SS)) + 1):
        y = yy / SS
        nodes = []
        for i in range(len(points)):
            x0, y0 = points[i]
            x1, y1 = points[(i + 1) % len(points)]
            if (y0 <= y < y1) or (y1 <= y < y0):
                nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            _span(yy, nodes[i] * SS, nodes[i + 1] * SS, colour, alpha)
    if outline is not None:
        for i in range(len(points)):
            stroke(points[i], points[(i + 1) % len(points)], outline, ow)


def limb(p, ctrl, q, colour, width):
    """An outlined limb: fat ink pass underneath, colour pass on top."""
    bezier(p, ctrl, q, INK, width + 11)
    bezier(p, ctrl, q, colour, width)


def paw_print(cx, cy, scale, rot, colour=COFFEE, alpha=235):
    """One coffee paw print: main pad plus four toe beans."""
    cos_r, sin_r = math.cos(rot), math.sin(rot)

    def place(dx, dy):
        return (cx + (dx * cos_r - dy * sin_r) * scale,
                cy + (dx * sin_r + dy * cos_r) * scale)

    x, y = place(0, 6)
    ellipse(x, y, 17 * scale, 13 * scale, colour, alpha=alpha, rot=rot)
    for dx, dy in [(-19, -8), (-7, -15), (7, -15), (19, -8)]:
        x, y = place(dx, dy)
        ellipse(x, y, 6.5 * scale, 9 * scale, colour, alpha=alpha, rot=rot)


# ---------------------------------------------------------------- caption font
# Hand-drawn 5x7 bitmap glyphs, only the letters the caption needs.
GLYPHS = {
    "I": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    "t": ["..#..", "..#..", ".###.", "..#..", "..#..", "..#..", "..##."],
    "w": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
    "a": [".###.", "#...#", "....#", ".####", "#...#", "#...#", ".####"],
    "s": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "h": ["#....", "#....", "#.##.", "##..#", "#...#", "#...#", "#...#"],
    "e": [".###.", "#...#", "#....", "#####", "#....", "#...#", ".###."],
    "m": ["##.##", "#.#.#", "#.#.#", "#.#.#", "#.#.#", "#.#.#", "#.#.#"],
    "o": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "u": ["#...#", "#...#", "#...#", "#...#", "#...#", "#..##", ".##.#"],
    ".": [".....", ".....", ".....", ".....", ".....", ".##..", ".##.."],
    " ": ["....."] * 7,
}


def draw_text(text, cx, cy, cell=10, colour=INK):
    advance = cell * 6
    width = advance * len(text) - cell
    x_start = cx - width / 2
    y_start = cy - cell * 7 / 2
    for n, ch in enumerate(text):
        glyph = GLYPHS[ch]
        for row, line in enumerate(glyph):
            for col, mark in enumerate(line):
                if mark == "#":
                    x = x_start + n * advance + col * cell
                    y = y_start + row * cell
                    # Slightly overdrawn cells make the strokes read bold.
                    rect(x - 1.5, y - 1.5, x + cell + 1.5, y + cell + 1.5, colour)


# ---------------------------------------------------------------- the room
rect(0, 0, 1024, 1024, WALL)
# wall tiles, faint
for x in range(0, 1025, 128):
    stroke((x, 150), (x, 742), WALL_D, 4, alpha=110)
for y in range(278, 743, 128):
    stroke((0, y), (1024, y), WALL_D, 4, alpha=110)
# a little window with morning light, top right behind the mouse
polygon([(742, 196), (966, 196), (966, 430), (742, 430)], CREAM, ow=7)
rect(758, 212, 950, 414, (186, 228, 248))
disc(892, 272, 34, (255, 214, 92), outline=INK, ow=4)
ellipse(812, 292, 44, 20, WHITE)
ellipse(848, 278, 36, 22, WHITE)
stroke((854, 212), (854, 414), CREAM, 14)
stroke((758, 313), (950, 313), CREAM, 14)
polygon([(742, 196), (966, 196), (966, 430), (742, 430)], (0, 0, 0),
        alpha=0, ow=7)
# hanging pan rail, top left
stroke((36, 226), (238, 226), INK, 7)
for hx, hr in [(86, 34), (168, 27)]:
    stroke((hx, 226), (hx, 258), INK, 6)
    disc(hx, 258 + hr, hr, (96, 104, 122), outline=INK, ow=5)
    disc(hx, 258 + hr, hr * 0.62, (140, 148, 166))
# skirting + wooden floor
rect(0, 742, 1024, 1024, FLOOR)
rect(0, 726, 1024, 750, CREAM)
stroke((0, 750), (1024, 750), INK, 6)
for i, y in enumerate(range(812, 1024, 70)):
    stroke((0, y), (1024, y), FLOOR_D, 5, alpha=170)
for x, y0 in [(180, 750), (560, 750), (900, 750), (360, 882), (760, 882)]:
    stroke((x, y0), (x - 26, y0 + 70), FLOOR_D, 5, alpha=150)

# soft shadows under the actors
ellipse(372, 932, 300, 46, (176, 116, 64), alpha=190)
ellipse(866, 918, 112, 28, (176, 116, 64), alpha=190)

# ---------------------------------------------------------------- coffee spill
# The puddle: overlapping blobs so it looks poured, not stamped.
ellipse(512, 922, 318, 62, COFFEE, outline=INK, ow=5)
ellipse(360, 898, 190, 48, COFFEE)
ellipse(668, 906, 180, 44, COFFEE)
ellipse(520, 906, 250, 40, COFFEE_L, alpha=150)
ellipse(430, 896, 110, 20, (176, 118, 70), alpha=170)
# splash droplets flying off the puddle edge
for x, y, r in [(196, 862, 13), (238, 838, 9), (792, 858, 12), (832, 884, 9),
                (700, 838, 8), (300, 966, 10), (742, 962, 11), (150, 912, 9)]:
    disc(x, y, r, COFFEE, outline=INK, ow=3)
# paw-print trail: from the mug, curving right past the cat toward the mouse
paw_print(566, 938, 1.0, 1.2, colour=(205, 150, 96))
paw_print(656, 908, 0.95, 1.5, colour=(205, 150, 96))
paw_print(736, 940, 0.9, 1.2, colour=(205, 150, 96))

# ---------------------------------------------------------------- the cat
CAT_X = 372
# tail curling around the right side, tip flicking up with a coffee dip
limb((540, 880), (680, 920), (660, 790), ORANGE, 52)
limb((660, 790), (652, 716), (700, 678), ORANGE, 44)
disc(706, 668, 30, ORANGE, outline=INK, ow=6)
disc(714, 656, 17, COFFEE)                      # tail tip dunked in coffee
for tx, ty in [(622, 866), (662, 824), (668, 748)]:
    stroke((tx - 16, ty - 14), (tx + 18, ty + 16), ORANGE_D, 13)

# haunches + sitting body (prim, upright, totally innocent posture)
ellipse(196, 862, 118, 86, ORANGE, outline=INK, ow=7, rot=0.25)
ellipse(548, 862, 118, 86, ORANGE, outline=INK, ow=7, rot=-0.25)
ellipse(CAT_X, 700, 218, 216, ORANGE, outline=INK, ow=8)
ellipse(CAT_X, 742, 128, 152, CREAM)           # belly
ellipse(CAT_X, 742, 128, 152, CREAM, outline=(232, 204, 160), ow=4)
# back feet poking out either side, toes up
for fx, flip in [(168, 1), (576, -1)]:
    ellipse(fx, 930, 74, 40, ORANGE, outline=INK, ow=6, rot=0.12 * flip)
    for t in (-1, 0, 1):
        stroke((fx + t * 34, 908), (fx + t * 34, 934), INK, 5)
disc(196, 918, 15, COFFEE, alpha=200)           # coffee on the left foot too

# flattened guilty ears, stuck out sideways like aeroplane wings
polygon([(196, 300), (58, 368), (84, 448), (222, 428)], ORANGE, ow=8)
polygon([(548, 300), (686, 368), (660, 448), (522, 428)], ORANGE, ow=8)
polygon([(190, 336), (104, 380), (118, 420), (214, 408)], PINK, outline=None)
polygon([(554, 336), (640, 380), (626, 420), (530, 408)], PINK, outline=None)

# the huge head
ellipse(CAT_X, 408, 232, 196, ORANGE, outline=INK, ow=9)
# forehead + cheek stripes
for dx, tilt in [(-64, -14), (0, 0), (64, 14)]:
    stroke((CAT_X + dx, 232), (CAT_X + dx + tilt, 292), ORANGE_D, 17)
for sx, sy, ex, ey in [(168, 452, 226, 466), (176, 500, 232, 502),
                       (576, 452, 518, 466), (568, 500, 512, 502)]:
    stroke((sx, sy), (ex, ey), ORANGE_D, 15)
# cream muzzle
ellipse(CAT_X, 522, 118, 74, CREAM)
ellipse(CAT_X - 58, 500, 62, 52, CREAM)
ellipse(CAT_X + 58, 500, 62, 52, CREAM)

# raised innocent brows, high and arched
arc(CAT_X - 96, 348, 62, 34, math.pi * 1.12, math.pi * 1.88, INK, 13)
arc(CAT_X + 96, 348, 62, 34, math.pi * 1.12, math.pi * 1.88, INK, 13)
# wide eyes, pupils slid hard right toward the mouse (the side-eye)
for ex in (CAT_X - 96, CAT_X + 96):
    ellipse(ex, 410, 58, 68, WHITE, outline=INK, ow=7)
    disc(ex + 30, 398, 27, INK)
    disc(ex + 39, 388, 9, WHITE)
    disc(ex + 20, 414, 5, WHITE)
# nose + tiny whistling "o" mouth, off to one side, pure innocence
polygon([(CAT_X - 26, 486), (CAT_X + 26, 486), (CAT_X, 514)], PINK, ow=5)
ellipse(CAT_X + 34, 552, 19, 24, (120, 44, 52), outline=INK, ow=6)
ellipse(CAT_X + 34, 560, 10, 12, PINK)
arc(CAT_X - 8, 528, 46, 30, math.pi * 0.15, math.pi * 0.75, INK, 7)
# whistle notes drifting from the mouth
for nx, ny, s in [(712, 312, 1.0)]:
    ellipse(nx, ny, 15 * s, 11 * s, INK, rot=-0.35)
    stroke((nx + 13 * s, ny - 4), (nx + 13 * s, ny - 52 * s), INK, 7)
    bezier((nx + 13 * s, ny - 52 * s), (nx + 38 * s, ny - 44 * s),
           (nx + 34 * s, ny - 22 * s), INK, 7)
# whiskers, drooping guiltily
for sx, sy, ex, ey in [(268, 500, 150, 478), (266, 528, 146, 540),
                       (476, 500, 594, 478), (478, 528, 598, 540)]:
    bezier((sx, sy), ((sx + ex) / 2, (sy + ey) / 2 + 16), (ex, ey), INK, 5)
# blush of shame
disc(CAT_X - 156, 492, 30, PINK, alpha=130)
disc(CAT_X + 156, 492, 30, PINK, alpha=130)

# left front leg: straight down, paw STILL planted on the fallen mug
limb((262, 640), (232, 748), (268, 842), ORANGE, 62)
# right front leg: stretched out, accusing finger aimed at the mouse
limb((492, 626), (612, 572), (716, 548), ORANGE, 60)

# ---------------------------------------------------------------- fallen mug
# Knocked onto its side in front of the cat: round open rim facing right
# (coffee still inside), flat base to the left, handle flipped up on top.
arc(408, 850, 48, 40, math.pi * 0.95, math.pi * 2.0, INK, 34)   # handle outline
arc(408, 850, 48, 40, math.pi * 0.95, math.pi * 2.0, RED, 22)   # handle flipped up
ellipse(362, 902, 136, 64, RED, outline=INK, ow=8, rot=0.10)     # mug body
ellipse(362, 902, 136, 64, RED, alpha=0, outline=INK, ow=8, rot=0.10)
ellipse(240, 914, 26, 52, RED, outline=INK, ow=7, rot=0.10)      # flat base
ellipse(240, 914, 13, 36, RED_D, rot=0.10)
ellipse(484, 888, 42, 60, CREAM, outline=INK, ow=7, rot=0.10)    # rim ring
ellipse(484, 888, 29, 46, COFFEE, rot=0.10)                      # coffee inside
ellipse(476, 872, 12, 20, COFFEE_L, rot=0.10)
# cream band + heart printed on the mug so it reads instantly as a mug
disc(376, 892, 15, CREAM)
disc(404, 892, 15, CREAM)
polygon([(362, 900), (418, 900), (390, 934)], CREAM, outline=None)
# last drips pouring from the rim into the puddle
bezier((510, 918), (532, 938), (546, 950), COFFEE, 13)
disc(532, 944, 9, COFFEE)
disc(562, 958, 7, COFFEE)

# the incriminating paw, resting on top of the mug, toes spread
ellipse(282, 836, 58, 42, ORANGE, outline=INK, ow=7, rot=-0.15)
for tx in (240, 270, 300, 326):
    ellipse(tx, 866, 15, 20, ORANGE, outline=INK, ow=5)
    disc(tx, 878, 8, COFFEE, alpha=220)          # coffee-soaked toe beans
disc(282, 828, 20, COFFEE, alpha=190)            # coffee stain on the paw

# the accusing paw: one toe extended, pointing straight at the mouse,
# coffee dripping off it (the real culprit, mid-denial)
ellipse(734, 544, 48, 40, ORANGE, outline=INK, ow=7, rot=-0.2)
stroke((764, 532), (824, 520), INK, 34)
stroke((764, 532), (824, 520), ORANGE, 23)
disc(828, 519, 14, ORANGE, outline=INK, ow=5)
for tx, ty in [(742, 500), (716, 506)]:
    ellipse(tx, ty, 14, 18, ORANGE, outline=INK, ow=5)
disc(756, 562, 16, COFFEE, alpha=210)            # stained pointing paw
stroke((744, 584), (744, 606), COFFEE, 7)
for dx, dy, r in [(744, 622, 11), (744, 668, 9), (744, 708, 7)]:
    disc(dx, dy, r, COFFEE, outline=INK, ow=3)   # drip... drip... drip

# ---------------------------------------------------------------- the mouse
MX, MY = 884, 806
# tail curling away behind it
bezier((MX + 66, MY + 96), (1006, 918), (968, 838), PINK, 13)
bezier((MX + 66, MY + 96), (1006, 918), (968, 838), INK, 3)
# shrug: both tiny arms thrown up, palms out - "wasn't me!"
limb((MX - 52, MY + 6), (MX - 118, MY - 24), (MX - 128, MY - 92), GREY, 26)
limb((MX + 52, MY + 6), (MX + 112, MY - 28), (MX + 116, MY - 96), GREY, 26)
for hx, hy in [(MX - 130, MY - 106), (MX + 118, MY - 110)]:
    disc(hx, hy, 19, PINK, outline=INK, ow=5)
    for fx in (-11, 0, 11):
        stroke((hx + fx, hy - 12), (hx + fx * 1.5, hy - 30), INK, 5)
# body + belly + feet
ellipse(MX, MY + 44, 76, 84, GREY, outline=INK, ow=7)
ellipse(MX, MY + 66, 44, 54, CREAM)
for fx in (MX - 46, MX + 46):
    ellipse(fx, MY + 126, 34, 17, PINK, outline=INK, ow=5)
# big round ears
for ex, tilt in [(MX - 58, -0.4), (MX + 58, 0.4)]:
    disc(ex, MY - 96, 42, GREY, outline=INK, ow=6)
    disc(ex, MY - 96, 25, PINK)
# head, eyes wide and locked on the cat, mouth a tiny shocked o
ellipse(MX, MY - 34, 72, 62, GREY, outline=INK, ow=7)
ellipse(MX - 34, MY - 6, 34, 26, (206, 208, 220))
for ex in (MX - 30, MX + 28):
    ellipse(ex, MY - 52, 19, 23, WHITE, outline=INK, ow=5)
    disc(ex - 8, MY - 56, 10, INK)
    disc(ex - 5, MY - 60, 3.5, WHITE)
arc(MX - 30, MY - 88, 22, 12, math.pi * 1.1, math.pi * 1.9, INK, 6)
arc(MX + 28, MY - 88, 22, 12, math.pi * 1.1, math.pi * 1.9, INK, 6)
disc(MX - 58, MY - 14, 11, PINK, outline=INK, ow=4)      # nose, pointing left
ellipse(MX - 34, MY + 16, 11, 14, (120, 44, 52), outline=INK, ow=5)
for sx, sy, ex, ey in [(MX - 52, MY - 22, MX - 116, MY - 36),
                       (MX - 52, MY - 8, MX - 114, MY + 2)]:
    stroke((sx, sy), (ex, ey), INK, 4)
# a wedge of cheese it was minding its own business with
polygon([(742, 956), (842, 956), (842, 892)], (255, 196, 64), ow=6)
for hx, hy, r in [(818, 936, 12), (786, 944, 9), (828, 912, 8)]:
    disc(hx, hy, r, (232, 160, 40), outline=INK, ow=3)

# motion / shock marks around the mouse
for sx, sy, ex, ey in [(752, 632, 722, 600), (884, 588, 884, 548),
                       (990, 636, 1014, 606)]:
    stroke((sx, sy), (ex, ey), INK, 8)

# ---------------------------------------------------------------- caption
# Speech-bubble banner across the top; tail points down at the cat.
polygon([(36, 30), (988, 30), (988, 148), (478, 148), (396, 212),
         (372, 148), (36, 148)], WHITE, ow=8)
draw_text("It was the mouse.", 512, 89, cell=8.4, colour=INK)

# ---------------------------------------------------------------- output
out = bytearray(SIZE * SIZE * 3)
for y in range(SIZE):
    row0 = (2 * y) * W * 3
    row1 = (2 * y + 1) * W * 3
    dest = y * SIZE * 3
    for x in range(SIZE):
        i0 = row0 + 6 * x
        i1 = row1 + 6 * x
        j = dest + 3 * x
        out[j] = (pixels[i0] + pixels[i0 + 3] + pixels[i1] + pixels[i1 + 3]) >> 2
        out[j + 1] = (pixels[i0 + 1] + pixels[i0 + 4] +
                      pixels[i1 + 1] + pixels[i1 + 4]) >> 2
        out[j + 2] = (pixels[i0 + 2] + pixels[i0 + 5] +
                      pixels[i1 + 2] + pixels[i1 + 5]) >> 2


def chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data +
            struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


raw = b"".join(b"\x00" + bytes(out[y * SIZE * 3:(y + 1) * SIZE * 3])
               for y in range(SIZE))
png = (b"\x89PNG\r\n\x1a\n"
       + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
       + chunk(b"IDAT", zlib.compress(raw, 9))
       + chunk(b"IEND", b""))

dest = os.environ.get("ENTRY_OUT", "/output/entry.png")
os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
with open(dest, "wb") as fh:
    fh.write(png)
print(dest, len(png))
