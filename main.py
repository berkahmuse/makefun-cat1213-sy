#!/usr/bin/env python3
"""He Moved In Voluntarily.

A tuxedo cat sits upright like a butler, wide-eyed and blameless, one ear
still dripping. In front of him his big water bowl holds a live orange
goldfish, swimming happily and staring at the camera. Behind, the round
glass fishbowl sits empty and tipped, a small spill trailing toward the
cat's bowl. One clue, no caption: the fish has moved in.

Pure stdlib. Hand-written rasterizer (scanline polygons, ellipses,
capsules, sampled beziers), 2x supersampling, deterministic.
Writes /output/entry.png (fallback ./entry.png), 1024x1024.
"""
import math
import os
import struct
import zlib

S = 1024          # final size
SS = 2            # supersampling factor
W = H = S * SS    # working buffer
buf = bytearray(W * H * 3)


def C(hexs):
    return (int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16))


def lerp(a, b, t):
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


# ---------------------------------------------------------------- raster core
def span(y, x0, x1, col):
    if y < 0 or y >= H:
        return
    x0 = max(0, int(x0))
    x1 = min(W - 1, int(x1))
    if x1 < x0:
        return
    i = (y * W + x0) * 3
    n = x1 - x0 + 1
    buf[i:i + n * 3] = bytes(col) * n


def rect(x0, y0, x1, y1, col):
    for y in range(int(y0 * SS), int(y1 * SS)):
        span(y, x0 * SS, x1 * SS, col)


def grad_rect(x0, y0, x1, y1, top, bot):
    ya, yb = int(y0 * SS), int(y1 * SS)
    for y in range(ya, yb):
        t = (y - ya) / max(1, yb - ya)
        span(y, x0 * SS, x1 * SS, lerp(top, bot, t))


def ellipse(cx, cy, rx, ry, col, top=None, bot=None):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    ya, yb = int(cy - ry), int(cy + ry)
    for y in range(ya, yb + 1):
        t = (y - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        c = col
        if top is not None:
            c = lerp(top, bot, (y - ya) / max(1, yb - ya))
        span(y, cx - dx, cx + dx, c)


def ring(cx, cy, rx, ry, wdt, col):
    ellipse(cx, cy, rx, ry, col)
    # punch interior by caller overpainting; here approximate with arc strokes
    pts = []
    for i in range(97):
        a = i / 96 * 2 * math.pi
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    polyline(pts, wdt, col, closed=True)


def polygon(pts, col, top=None, bot=None):
    P = [(x * SS, y * SS) for x, y in pts]
    ys = [p[1] for p in P]
    ya, yb = int(min(ys)), int(max(ys))
    n = len(P)
    for y in range(ya, yb + 1):
        xs = []
        yy = y + 0.5
        for i in range(n):
            x1, y1 = P[i]
            x2, y2 = P[(i + 1) % n]
            if (y1 <= yy < y2) or (y2 <= yy < y1):
                xs.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        c = col
        if top is not None:
            c = lerp(top, bot, (y - ya) / max(1, yb - ya))
        for i in range(0, len(xs) - 1, 2):
            span(y, xs[i], xs[i + 1], c)


def thick_line(p1, p2, wdt, col):
    (x1, y1), (x2, y2) = p1, p2
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L * wdt / 2, dx / L * wdt / 2
    polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
             (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col)
    ellipse(x1, y1, wdt / 2, wdt / 2, col)
    ellipse(x2, y2, wdt / 2, wdt / 2, col)


def polyline(pts, wdt, col, closed=False):
    seq = list(pts) + ([pts[0]] if closed else [])
    for i in range(len(seq) - 1):
        thick_line(seq[i], seq[i + 1], wdt, col)


def bez(p0, p1, p2, p3, n=28):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u**3 * p0[0] + 3 * u * u * t * p1[0] +
                    3 * u * t * t * p2[0] + t**3 * p3[0],
                    u**3 * p0[1] + 3 * u * u * t * p1[1] +
                    3 * u * t * t * p2[1] + t**3 * p3[1]))
    return out


def arc(cx, cy, rx, ry, a0, a1, wdt, col, n=40):
    pts = []
    for i in range(n + 1):
        a = a0 + (a1 - a0) * i / n
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    polyline(pts, wdt, col)


def blob(cx, cy, rx, ry, wobble, col, seed=0):
    pts = []
    for i in range(48):
        a = i / 48 * 2 * math.pi
        r = 1 + wobble * math.sin(3 * a + seed) + wobble * 0.6 * math.sin(5 * a + seed * 2)
        pts.append((cx + rx * r * math.cos(a), cy + ry * r * math.sin(a)))
    polygon(pts, col)


def droplet(x, y, s, col):
    pts = bez((x, y - s * 1.6), (x + s * 0.9, y - s * 0.2),
              (x + s * 0.75, y + s * 0.8), (x, y + s * 0.85), 16)
    pts += bez((x, y + s * 0.85), (x - s * 0.75, y + s * 0.8),
               (x - s * 0.9, y - s * 0.2), (x, y - s * 1.6), 16)
    polygon(pts, col)
    ellipse(x - s * 0.28, y + s * 0.25, s * 0.18, s * 0.3, C("#ffffff"))


# ---------------------------------------------------------------- palette
INK = C("#2b2438")
WALL_T, WALL_B = C("#f9ecd4"), C("#f0d9ae")
FLOOR_T, FLOOR_B = C("#c98d54"), C("#a96f3c")
RUG, RUG_D, CREAM = C("#b5502f"), C("#96401f"), C("#f6e3c2")
BLACK, BLACK_L, BLACK_LL = C("#23222e"), C("#34344a"), C("#4a4d6b")
WHITE, WHITE_SH = C("#ffffff"), C("#e8e2d4")
PINK, PINK_D = C("#f2a0a8"), C("#e07f8c")
AMBER, AMBER_D = C("#f5b53f"), C("#d98a1d")
GLASS, GLASS_D, GLASS_L = C("#d7eef2"), C("#7fb6c4"), C("#ffffff")
WATER_T, WATER_B = C("#6fc7ef"), C("#1e7fc2")
BOWL, BOWL_D = C("#14606e"), C("#0d4754")
FISH_T, FISH_B, FISH_D = C("#ffb03a"), C("#f2761d"), C("#d95d10")
GREEN, GREEN_D = C("#4da35c"), C("#357a42")
RED = C("#c93b3b")
GOLD = C("#d9a441")


def draw():
    # ---- room: wall, floor, baseboard
    grad_rect(0, 0, S, 705, WALL_T, WALL_B)
    grad_rect(0, 705, S, S, FLOOR_T, FLOOR_B)
    rect(0, 688, S, 718, C("#e6cf9f"))
    rect(0, 688, S, 696, C("#d9bd85"))
    for i, y in enumerate(range(760, 1024, 58)):       # plank seams
        rect(0, y, S, y + 4, C("#96622f"))
        x = (i * 317) % 900 + 60
        rect(x, y - 54, x + 4, y, C("#96622f"))

    # ---- window (top left) + light shaft + pool of light
    shaft = [(300, 330), (470, 705), (150, 705), (90, 330)]
    polygon(shaft, C("#f8e8c8"))
    rect(58, 62, 308, 342, C("#8a5a33"))
    rect(74, 78, 292, 326, C("#bfe3f2"))
    grad_rect(74, 78, 292, 326, C("#d8f1fa"), C("#a8d8ee"))
    ellipse(238, 140, 34, 34, C("#ffd95e"))            # sun
    blob(140, 150, 52, 20, 0.18, C("#ffffff"), 1)      # cloud
    blob(180, 132, 40, 17, 0.18, C("#ffffff"), 4)
    rect(176, 78, 190, 326, C("#8a5a33"))
    rect(74, 194, 292, 208, C("#8a5a33"))
    rect(46, 336, 320, 356, C("#a06a3a"))              # sill
    blob(300, 800, 240, 62, 0.10, C("#e0aa68"), 2)     # light pool on floor

    # ---- framed goldfish portrait on the wall (the household fish)
    rect(428, 96, 588, 244, C("#8a5a33"))
    rect(442, 110, 574, 230, C("#fdf3dc"))
    body = bez((468, 170), (500, 138), (532, 138), (552, 170))
    body += bez((552, 170), (532, 202), (500, 202), (468, 170))
    polygon(body, FISH_B)
    polygon([(470, 170), (446, 148), (450, 170), (446, 192)], FISH_D)
    ellipse(536, 162, 6, 6, INK)

    # ---- rug
    ellipse(545, 868, 445, 138, RUG_D)
    ellipse(545, 860, 445, 138, RUG)
    arc(545, 860, 405, 112, 0, 2 * math.pi, 7, CREAM, 90)
    for i in range(28):                                # dotted ring
        a = i / 28 * 2 * math.pi
        ellipse(545 + 360 * math.cos(a), 860 + 92 * math.sin(a), 7, 5, CREAM)

    # ---- soft shadows
    blob(270, 742, 165, 30, 0.06, C("#8f5a2b"), 3)
    ellipse(470, 948, 225, 34, RUG_D)
    ellipse(765, 905, 215, 40, RUG_D)

    # ---- empty tipped fishbowl (left, behind)
    bx, by, br = 258, 572, 148
    ellipse(bx, by, br, br, GLASS_D)                   # glass outline mass
    ellipse(bx, by, br - 9, br - 9, GLASS)
    # pebbles settled on the low side
    for (px, py, pr, pc) in [(190, 680, 20, "#c9b8a3"), (228, 696, 24, "#a8c8c0"),
                             (272, 700, 22, "#e3b7b0"), (312, 688, 18, "#c9b8a3"),
                             (158, 652, 15, "#a8c8c0"), (340, 662, 14, "#e3b7b0")]:
        ellipse(px, py, pr, pr * 0.62, C(pc))
    # little plant, still in the bowl (the fish is not)
    for k, sway in enumerate([-26, 0, 26]):
        pts = bez((205 + k * 22, 688), (198 + k * 22 + sway, 610),
                  (214 + k * 22 - sway, 560), (206 + k * 22 + sway * 1.4, 505), 24)
        polyline(pts, 11, GREEN if k % 2 == 0 else GREEN_D)
    # tipped opening, leaning toward the cat's bowl: thick dark rim,
    # deep hollow inside so it reads as the bowl's mouth, not a balloon
    ox, oy = 378, 528
    rim = []
    for i in range(49):
        a = i / 48 * 2 * math.pi
        ex, ey = 40 * math.cos(a), 84 * math.sin(a)
        ca, sa = math.cos(-0.55), math.sin(-0.55)
        rim.append((ox + ex * ca - ey * sa, oy + ex * sa + ey * ca))
    polygon(rim, C("#4d8b9c"))
    inner = [(ox + (x - ox) * 0.72, oy + (y - oy) * 0.84) for x, y in rim]
    polygon(inner, C("#8fc3d2"))
    core = [(ox + (x - ox) * 0.45, oy + (y - oy) * 0.62) for x, y in rim]
    polygon(core, C("#5d97a8"))
    arc(bx, by, br - 26, br - 26, math.pi * 0.95, math.pi * 1.45, 15, GLASS_L)
    arc(bx, by, br - 48, br - 48, math.pi * 1.02, math.pi * 1.3, 8, GLASS_L)
    droplet(430, 610, 13, WATER_T)
    droplet(452, 668, 10, WATER_T)

    # ---- spill: puddles on the rug trailing from fishbowl to the bowl
    ellipse(238, 856, 64, 17, WATER_B)
    ellipse(238, 851, 64, 17, WATER_T)
    ellipse(218, 847, 30, 8, C("#a8ddf7"))
    ellipse(312, 958, 58, 13, WATER_T)
    ellipse(298, 954, 28, 6, C("#a8ddf7"))
    ellipse(292, 812, 16, 7, WATER_T)
    ellipse(352, 826, 12, 6, WATER_T)
    droplet(452, 700, 9, WATER_T)
    droplet(486, 736, 8, WATER_T)

    # ================================================================ the cat
    cx = 762
    # tail curling round the front, white tip
    tail = bez((905, 800), (955, 880), (880, 945), (745, 938), 30)
    tail += bez((745, 938), (660, 934), (628, 905), (640, 878), 20)
    polyline(tail, 46, BLACK)
    polyline(tail[-9:], 46, WHITE)
    # haunches + sitting body (upright, butler-straight)
    ellipse(cx - 128, 800, 92, 118, BLACK)
    ellipse(cx + 128, 800, 92, 118, BLACK)
    body = bez((cx - 118, 452), (cx - 168, 640), (cx - 172, 800), (cx - 150, 892), 30)
    body += bez((cx - 150, 892), (cx - 60, 916), (cx + 60, 916), (cx + 150, 892), 20)
    body += bez((cx + 150, 892), (cx + 172, 800), (cx + 168, 640), (cx + 118, 452), 30)
    body += bez((cx + 118, 452), (cx + 50, 418), (cx - 50, 418), (cx - 118, 452), 20)
    polygon(body, BLACK, top=BLACK_L, bot=BLACK)
    # white shirt-front bib
    bib = bez((cx - 62, 470), (cx - 78, 620), (cx - 66, 760), (cx - 34, 856), 26)
    bib += bez((cx - 34, 856), (cx, 872), (cx + 34, 856), (cx + 34, 856), 8)
    bib += bez((cx + 34, 856), (cx + 66, 760), (cx + 78, 620), (cx + 62, 470), 26)
    bib += bez((cx + 62, 470), (cx + 26, 500), (cx - 26, 500), (cx - 62, 470), 16)
    polygon(bib, WHITE, top=WHITE, bot=WHITE_SH)
    # fur texture strokes on the black coat
    for (fx, fy, fa) in [(cx - 140, 560, 0.5), (cx - 152, 650, 0.4), (cx - 148, 745, 0.3),
                         (cx + 140, 560, -0.5), (cx + 152, 650, -0.4), (cx + 148, 745, -0.3),
                         (cx - 108, 500, 0.7), (cx + 108, 500, -0.7)]:
        arc(fx, fy, 26, 40, math.pi * (0.5 - fa), math.pi * (0.9 - fa), 5, BLACK_LL, 12)
    # front legs, perfectly parallel, white paws side by side
    for lx in (cx - 58, cx + 58):
        thick_line((lx, 640), (lx, 848), 56, BLACK)
        ellipse(lx, 862, 40, 26, WHITE)
        thick_line((lx - 13, 848), (lx - 13, 870), 4, C("#cbbfa8"))
        thick_line((lx + 13, 848), (lx + 13, 870), 4, C("#cbbfa8"))
    # red bowtie on the white chest
    polygon([(cx, 512), (cx - 52, 486), (cx - 52, 538)], RED)
    polygon([(cx, 512), (cx + 52, 486), (cx + 52, 538)], RED)
    polygon([(cx, 512), (cx - 52, 486), (cx - 40, 512), (cx - 52, 538)], C("#a92e2e"))
    ellipse(cx, 512, 15, 15, C("#a92e2e"))

    # ears: right ear crisp, left ear (toward the bowl) wet and drooping
    polygon([(cx + 66, 252), (cx + 128, 128), (cx + 152, 268)], BLACK)
    polygon([(cx + 92, 240), (cx + 122, 162), (cx + 136, 252)], PINK)
    wet = bez((cx - 152, 268), (cx - 168, 180), (cx - 150, 140), (cx - 118, 150), 18)
    wet += bez((cx - 118, 150), (cx - 96, 196), (cx - 76, 232), (cx - 66, 252), 18)
    wet += bez((cx - 66, 252), (cx - 108, 272), (cx - 132, 272), (cx - 152, 268), 12)
    polygon(wet, BLACK)
    polygon([(cx - 132, 248), (cx - 140, 178), (cx - 112, 172), (cx - 94, 238)], PINK_D)
    arc(cx - 126, 196, 20, 44, math.pi * 0.9, math.pi * 1.5, 6, WATER_T, 14)
    # head
    ellipse(cx, 338, 152, 138, BLACK, top=BLACK_L, bot=BLACK)
    for (fx, fy) in [(cx - 96, 262), (cx + 96, 262), (cx, 228)]:
        arc(fx, fy, 30, 22, math.pi * 1.15, math.pi * 1.85, 5, BLACK_LL, 12)
    # warm rim light down the window side of head and body
    arc(cx, 338, 146, 132, math.pi * 0.78, math.pi * 1.28, 9, C("#ffcf96"), 30)
    # white muzzle
    ellipse(cx, 412, 82, 56, WHITE)
    ellipse(cx, 392, 46, 34, WHITE)
    # huge innocent eyes, straight at the camera
    for ex in (cx - 58, cx + 58):
        ellipse(ex, 336, 37, 41, AMBER_D)
        ellipse(ex, 336, 33, 37, AMBER, top=C("#ffc95e"), bot=AMBER)
        ellipse(ex, 340, 16, 20, INK)
        ellipse(ex - 11, 322, 9, 9, WHITE)
        ellipse(ex + 12, 352, 5, 5, WHITE)
        arc(ex, 330, 38, 42, math.pi * 1.08, math.pi * 1.92, 7, INK, 24)
    # brows raised a touch: pure innocence
    arc(cx - 58, 282, 34, 16, math.pi * 1.15, math.pi * 1.85, 6, BLACK_LL, 16)
    arc(cx + 58, 282, 34, 16, math.pi * 1.15, math.pi * 1.85, 6, BLACK_LL, 16)
    # nose + tiny mouth
    polygon([(cx - 17, 388), (cx + 17, 388), (cx, 406)], PINK_D)
    arc(cx - 15, 406, 15, 11, math.pi * 0.1, math.pi * 0.95, 5, INK, 14)
    arc(cx + 15, 406, 15, 11, math.pi * 0.05, math.pi * 0.9, 5, INK, 14)
    # whiskers
    for sgn in (-1, 1):
        for k, dy in enumerate([-16, 2, 20]):
            p1 = (cx + sgn * 52, 402 + dy)
            p2 = (cx + sgn * 196, 388 + dy * 2.1)
            mid = (cx + sgn * 128, 392 + dy * 1.5)
            polyline(bez(p1, mid, mid, p2, 14), 4, C("#f4efe2"))
    # the dripping wet ear gives him away
    droplet(cx - 138, 196, 12, WATER_T)
    droplet(cx - 146, 262, 10, WATER_T)
    droplet(cx - 140, 330, 8, WATER_T)

    # ================================================================ the bowl
    gx, gy = 452, 782                       # water surface centre
    bowl = bez((gx - 228, gy - 6), (gx - 214, gy + 96), (gx - 150, gy + 152),
               (gx - 84, gy + 162), 26)
    bowl += bez((gx - 84, gy + 162), (gx, gy + 172), (gx + 84, gy + 162),
                (gx + 84, gy + 162), 10)
    bowl += bez((gx + 84, gy + 162), (gx + 150, gy + 152), (gx + 214, gy + 96),
                (gx + 228, gy - 6), 26)
    bowl += bez((gx + 228, gy - 6), (gx + 120, gy + 26), (gx - 120, gy + 26),
                (gx - 228, gy - 6), 20)
    polygon(bowl, BOWL, top=BOWL, bot=BOWL_D)
    arc(gx, gy + 52, 188, 78, math.pi * 0.18, math.pi * 0.82, 7, C("#2a7d8f"), 40)
    # little cream paw print on the bowl front
    ellipse(gx, gy + 118, 26, 20, CREAM)
    for dx, dy in [(-34, -16), (-12, -26), (12, -26), (34, -16)]:
        ellipse(gx + dx, gy + 118 + dy, 10, 13, CREAM)
    # water
    ellipse(gx, gy, 228, 82, WATER_B)
    ellipse(gx, gy - 4, 216, 74, WATER_B, top=WATER_T, bot=WATER_B)
    arc(gx, gy - 4, 216, 74, math.pi * 1.02, math.pi * 1.98, 8, C("#bfe8fb"), 50)

    # ---- the goldfish: big, orange, alive, staring at the camera too
    fx, fy = 448, 768
    # flowing tail fan (left)
    for (tx, ty, tc) in [(fx - 196, fy - 62, "#ffbe55"), (fx - 214, fy, "#ffa63e"),
                         (fx - 196, fy + 62, "#ffbe55")]:
        lobe = bez((fx - 118, fy), (fx - 170, fy - 18), (tx + 26, ty - 14), (tx, ty), 18)
        lobe += bez((tx, ty), (tx + 30, ty + 20), (fx - 168, fy + 20), (fx - 118, fy), 18)
        polygon(lobe, C(tc))
    polyline(bez((fx - 118, fy), (fx - 176, fy - 30), (fx - 196, fy - 56),
                 (fx - 196, fy - 62), 16), 5, FISH_D)
    polyline(bez((fx - 118, fy), (fx - 176, fy + 30), (fx - 196, fy + 56),
                 (fx - 196, fy + 62), 16), 5, FISH_D)
    # body
    fbody = bez((fx - 132, fy), (fx - 96, fy - 66), (fx + 40, fy - 78), (fx + 118, fy - 30), 30)
    fbody += bez((fx + 118, fy - 30), (fx + 150, fy - 6), (fx + 150, fy + 10), (fx + 118, fy + 34), 16)
    fbody += bez((fx + 118, fy + 34), (fx + 40, fy + 78), (fx - 96, fy + 66), (fx - 132, fy), 30)
    polygon(fbody, FISH_B, top=FISH_T, bot=FISH_B)
    ellipse(fx + 26, fy + 38, 96, 34, C("#ffd9a0"))      # pale belly
    # dorsal + pectoral fins
    fin = bez((fx - 66, fy - 58), (fx - 30, fy - 92), (fx + 34, fy - 92), (fx + 62, fy - 62), 20)
    fin += bez((fx + 62, fy - 62), (fx + 10, fy - 76), (fx - 40, fy - 74), (fx - 66, fy - 58), 16)
    polygon(fin, C("#ffbe55"))
    for k in range(3):                                   # dorsal fin rays
        polyline(bez((fx - 44 + k * 34, fy - 66), (fx - 36 + k * 34, fy - 80),
                     (fx - 26 + k * 34, fy - 86), (fx - 16 + k * 34, fy - 87), 12),
                 4, FISH_D)
    pfin = bez((fx + 52, fy + 22), (fx + 22, fy + 66), (fx - 16, fy + 74), (fx - 30, fy + 52), 16)
    pfin += bez((fx - 30, fy + 52), (fx + 6, fy + 34), (fx + 34, fy + 26), (fx + 52, fy + 22), 14)
    polygon(pfin, C("#ffa63e"))
    # scale arcs
    for row, yy in enumerate([-34, -6, 22]):
        for k in range(4):
            arc(fx - 78 + k * 44 + (row % 2) * 20, fy + yy, 24, 20,
                math.pi * 0.15, math.pi * 0.85, 5, FISH_D, 14)
    # gill curve + stripes
    arc(fx + 78, fy, 30, 52, math.pi * 0.62, math.pi * 1.38, 6, FISH_D, 20)
    # eye, looking straight out at the viewer, perfectly unbothered
    ellipse(fx + 106, fy - 16, 21, 21, WHITE)
    ellipse(fx + 106, fy - 16, 11, 11, INK)
    ellipse(fx + 100, fy - 23, 5, 5, WHITE)
    # little round mouth
    arc(fx + 140, fy + 14, 11, 11, 0, 2 * math.pi, 5, FISH_D, 24)
    # ripples inside the water + bubbles + splash droplets
    arc(fx - 150, fy + 34, 62, 20, math.pi * 0.1, math.pi * 0.9, 6, C("#dff4fd"), 24)
    arc(fx + 128, fy + 40, 54, 17, math.pi * 0.1, math.pi * 0.9, 6, C("#dff4fd"), 24)
    for (px, py, pr) in [(fx + 116, fy - 66, 11), (fx + 82, fy - 94, 8),
                         (fx + 128, fy - 100, 6)]:
        arc(px, py, pr, pr, 0, 2 * math.pi, 4, C("#eaf8ff"), 24)
        ellipse(px - pr * 0.35, py - pr * 0.35, pr * 0.22, pr * 0.22, WHITE)
    droplet(fx - 206, fy - 104, 10, WATER_T)
    droplet(fx - 160, fy - 122, 8, WATER_T)
    droplet(fx + 168, fy - 40, 9, WATER_T)


def downsample():
    out = bytearray(S * S * 3)
    row = W * 3
    for y in range(S):
        a = (2 * y) * row
        b = a + row
        o = y * S * 3
        for x in range(S):
            i = a + 6 * x
            j = b + 6 * x
            out[o] = (buf[i] + buf[i + 3] + buf[j] + buf[j + 3] + 2) >> 2
            out[o + 1] = (buf[i + 1] + buf[i + 4] + buf[j + 1] + buf[j + 4] + 2) >> 2
            out[o + 2] = (buf[i + 2] + buf[i + 5] + buf[j + 2] + buf[j + 5] + 2) >> 2
            o += 3
    return bytes(out)


def write_png(path, rgb):
    raw = bytearray()
    stride = S * 3
    for y in range(S):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", S, S, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    draw()
    rgb = downsample()
    path = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        n = write_png(path, rgb)
    except OSError:
        path = "./entry.png"
        n = write_png(path, rgb)
    print(f"wrote {path} {n} bytes {S}x{S}")


if __name__ == "__main__":
    main()
