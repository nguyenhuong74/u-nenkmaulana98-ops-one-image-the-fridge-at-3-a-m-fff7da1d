#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

A pure-stdlib (Python 3.13) program that draws one 1024x1024 PNG:
the inside of a fridge at 3 a.m., where the food is living its secret
night life. The leftovers hold a secret meeting around a tiny table on
the middle shelf, the milk carton stands guard with a flashlight, and
the cake slice -- already bitten -- hides behind a jar pretending it
was never touched. A little green clock on the back wall reads 3:00.

No third-party libraries, no network, no external files: the PNG is
encoded by hand (zlib + struct) and the scene is drawn with a small
software rasterizer (rectangles, ellipses, polygons, lines, glows).
Deterministic: the same bytes come out on every run.

Usage:
    python3 main.py            # writes /output/entry.png
"""

import math
import os
import struct
import zlib

W = 1024
H = 1024
OUT = "/output/entry.png"


# ---------------------------------------------------------------- PNG encoder

def _chunk(kind, data):
    """One PNG chunk: length, type, data, CRC32 over type+data."""
    out = struct.pack(">I", len(data)) + kind + data
    out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return out


def write_png(path, rgb, width, height):
    """Write raw RGB bytes (width*height*3) as a PNG, filter 0 rows."""
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # filter type: None
        raw += rgb[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += _chunk(b"IHDR", ihdr)
    png += _chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    png += _chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


# ---------------------------------------------------------------- colours

def rgb(r, g, b):
    return (r, g, b)


def shade(c, f):
    """Scale a colour by f (f < 1 darkens, f > 1 lightens, clamped)."""
    return tuple(max(0, min(255, int(v * f))) for v in c)


def mix(c1, c2, t):
    """Linear blend c1 -> c2, t in [0, 1]."""
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


# ---------------------------------------------------------------- canvas

class Canvas:
    def __init__(self, width, height, fill=(0, 0, 0)):
        self.w = width
        self.h = height
        self.px = bytearray(bytes(fill) * (width * height))

    def _rowfill(self, y, x0, x1, c):
        """Fill pixels [x0, x1) on row y with colour c (C-speed slice)."""
        n = x1 - x0
        if n <= 0:
            return
        i = (y * self.w + x0) * 3
        self.px[i:i + 3 * n] = bytes(c) * n

    def set(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i], self.px[i + 1], self.px[i + 2] = c

    def get(self, x, y):
        i = (y * self.w + x) * 3
        return (self.px[i], self.px[i + 1], self.px[i + 2])

    def blend(self, x, y, c, a):
        """Alpha-blend colour c over pixel (x, y); a in [0, 1]."""
        if 0 <= x < self.w and 0 <= y < self.h and a > 0:
            i = (y * self.w + x) * 3
            for k in range(3):
                self.px[i + k] = int(self.px[i + k] * (1 - a) + c[k] * a)

    def rect(self, x0, y0, x1, y1, c, a=1.0):
        x0 = max(0, int(x0)); y0 = max(0, int(y0))
        x1 = min(self.w, int(x1)); y1 = min(self.h, int(y1))
        if a >= 1.0:
            for y in range(y0, y1):
                self._rowfill(y, x0, x1, c)
        else:
            for y in range(y0, y1):
                for x in range(x0, x1):
                    self.blend(x, y, c, a)

    def vgrad(self, c_top, c_bottom):
        for y in range(self.h):
            t = y / max(1, self.h - 1)
            self.rect(0, y, self.w, y + 1, mix(c_top, c_bottom, t))

    def ellipse(self, cx, cy, rx, ry, c, a=1.0):
        rx = max(1, int(rx)); ry = max(1, int(ry))
        for y in range(int(cy - ry), int(cy + ry) + 1):
            dy = (y - cy) / ry
            if abs(dy) > 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            x0, x1 = int(cx - dx), int(cx + dx) + 1
            if a >= 1.0:
                self._rowfill(y, x0, x1, c)
            else:
                for x in range(x0, x1):
                    self.blend(x, y, c, a)

    def circle(self, cx, cy, r, c, a=1.0):
        self.ellipse(cx, cy, r, r, c, a)

    def polygon(self, pts, c, a=1.0):
        """Scanline fill of a simple polygon (list of (x, y))."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(pts)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    t = (y - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                x0, x1 = int(xs[j]), int(xs[j + 1]) + 1
                if a >= 1.0:
                    self._rowfill(y, x0, x1, c)
                else:
                    for x in range(x0, x1):
                        self.blend(x, y, c, a)

    def line(self, x0, y0, x1, y1, c, w=1, a=1.0):
        """Bresenham line with a square brush of width w."""
        # Cast endpoints to ints FIRST: Bresenham's error term only
        # terminates with integer deltas (float deltas can overshoot
        # and loop forever).
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        dx = abs(x1 - x0); dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        x, y = x0, y0
        r = max(0, w // 2)
        while True:
            for oy in range(-r, r + 1):
                for ox in range(-r, r + 1):
                    if a >= 1.0:
                        self.set(x + ox, y + oy, c)
                    else:
                        self.blend(x + ox, y + oy, c, a)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy; x += sx
            if e2 < dx:
                err += dx; y += sy

    def arc(self, cx, cy, r, a0, a1, c, w=3):
        """Arc from angle a0 to a1 (radians), drawn as short line steps."""
        steps = max(8, int(abs(a1 - a0) * r / 3))
        px = py = None
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            x = cx + r * math.cos(t)
            y = cy + r * math.sin(t)
            if px is not None:
                self.line(px, py, x, y, c, w)
            px, py = x, y

    def glow(self, cx, cy, radius, c, strength=1.0):
        """Soft radial glow: additive-ish falloff over a square region."""
        px = self.px
        w, h = self.w, self.h
        r = int(radius)
        cr, cg, cb = c
        base = 0.55 * strength
        x0 = max(0, int(cx - r)); x1 = min(w, int(cx + r) + 1)
        y0 = max(0, int(cy - r)); y1 = min(h, int(cy + r) + 1)
        for y in range(y0, y1):
            dy = (y - cy) / radius
            for x in range(x0, x1):
                dx = (x - cx) / radius
                d2 = dx * dx + dy * dy
                if d2 >= 1:
                    continue
                d = math.sqrt(d2)
                a = (1 - d) * (1 - d) * base
                i = (y * w + x) * 3
                px[i] = int(px[i] * (1 - a) + cr * a)
                px[i + 1] = int(px[i + 1] * (1 - a) + cg * a)
                px[i + 2] = int(px[i + 2] * (1 - a) + cb * a)

    def vignette(self, strength=0.45):
        px = self.px
        w, h = self.w, self.h
        cx, cy = w / 2, h / 2
        maxd = math.hypot(cx, cy)
        for y in range(0, h, 2):
            dy = (y - cy) / maxd
            for x in range(0, w, 2):
                dx = (x - cx) / maxd
                d2 = dx * dx + dy * dy
                a = d2 * strength
                if a <= 0:
                    continue
                i = (y * w + x) * 3
                px[i] = int(px[i] * (1 - a) + 2 * a)
                px[i + 1] = int(px[i + 1] * (1 - a) + 4 * a)
                px[i + 2] = int(px[i + 2] * (1 - a) + 10 * a)


# ---------------------------------------------------------------- faces & food

def eyes(cv, cx, cy, dx, r, look=(0, 0), nervous=False):
    """Two eyes, dx apart, pupils looking toward `look`."""
    for sx in (-1, 1):
        ex = cx + sx * dx
        cv.circle(ex, cy, r, (255, 255, 255))
        px = ex + look[0] * r * 0.4
        py = cy + look[1] * r * 0.4
        cv.circle(px, py, max(2, int(r * 0.55)), (20, 20, 28))
        cv.circle(px - 1, py - 1, max(1, int(r * 0.2)), (255, 255, 255))
    if nervous:  # worried brows: two short slanted lines above the eyes
        cv.line(cx - dx - r, cy - r - 7, cx - dx + r, cy - r - 2, (30, 30, 38), 3)
        cv.line(cx + dx - r, cy - r - 2, cx + dx + r, cy - r - 7, (30, 30, 38), 3)


def smile(cv, cx, cy, r, open_mouth=False):
    if open_mouth:
        cv.ellipse(cx, cy + 2, r, int(r * 0.7), (90, 30, 35))
    else:
        cv.arc(cx, cy - r * 0.4, r, 0.15 * math.pi, 0.85 * math.pi, (40, 25, 25), 3)


def ooh(cv, cx, cy, r):
    cv.circle(cx, cy, r, (70, 25, 30))


def shadow(cv, cx, cy, rx, ry=10):
    cv.ellipse(cx, cy, rx, ry, (0, 0, 0), a=0.30)


# --- the meeting table -----------------------------------------------------

def draw_table(cv, cx, top_y):
    """A tiny round table with a warm lamp: the meeting's focal point."""
    cv.rect(cx - 6, top_y + 18, cx + 6, top_y + 118, (122, 82, 46))   # leg
    cv.ellipse(cx, top_y + 122, 46, 8, (96, 62, 34))                  # foot
    cv.ellipse(cx, top_y + 6, 128, 20, (168, 118, 66))                # top
    cv.ellipse(cx, top_y + 2, 128, 16, (196, 144, 84))                # top highlight
    # little lamp on the table: warm pool of light for the conspirators
    cv.rect(cx - 3, top_y - 34, cx + 3, top_y - 4, (60, 45, 30))
    cv.polygon([(cx - 20, top_y - 30), (cx + 20, top_y - 30),
                (cx + 12, top_y - 52), (cx - 12, top_y - 52)], (255, 196, 110))
    cv.glow(cx, top_y - 40, 90, (255, 200, 120), 0.8)


def draw_pizza(cv, cx, cy, s=1.0, tilt=-0.15):
    """A pizza slice, seated at the meeting, listening intently."""
    w, h = int(74 * s), int(86 * s)
    pts = [(cx - w // 2, cy - h // 2), (cx + w // 2, cy - h // 2),
           (cx + int(10 * s), cy + h // 2)]
    cv.polygon(pts, (232, 176, 92))
    # crust along the wide top edge
    cv.line(cx - w // 2, cy - h // 2, cx + w // 2, cy - h // 2, (196, 128, 62), 12)
    # pepperoni
    for px, py, pr in ((cx - 14, cy - 8, 9), (cx + 16, cy - 2, 8), (cx + 2, cy + 22, 7)):
        cv.circle(int(px * s + cx * (1 - s)), int(py), int(pr * s), (178, 62, 52))
    eyes(cv, cx, cy - 6, 15, 7, look=(0, -1))
    smile(cv, cx, cy + 12, 9)


def draw_broccoli(cv, cx, cy, s=1.0):
    """A broccoli floret, arms folded, nodding along."""
    cv.rect(cx - 5, cy + 6, cx + 5, cy + 42, (196, 214, 130))         # stem
    for ox, oy, r in ((-24, -16, 22), (0, -30, 26), (24, -16, 22),
                      (-12, -6, 18), (14, -6, 18)):
        cv.circle(cx + int(ox * s), cy + int(oy * s), int(r * s), (74, 148, 66))
    for ox, oy, r in ((-24, -16, 22), (0, -30, 26), (24, -16, 22)):
        cv.circle(cx + int(ox * s), cy + int(oy * s) - 4, int(r * s * 0.7),
                  (96, 176, 84))
    eyes(cv, cx, cy - 4, 14, 7, look=(0, -1))
    smile(cv, cx, cy + 12, 8)


def draw_carrot(cv, cx, cy, s=1.0, presenting=False):
    """A carrot. When presenting, it stands on the table, arm raised."""
    # leafy top
    for ox, oy in ((-12, -52), (0, -60), (12, -52)):
        cv.line(cx, cy - 40, cx + ox, cy + oy, (64, 150, 70), 5)
    pts = [(cx - 16, cy - 40), (cx + 16, cy - 40), (cx, cy + 46)]
    cv.polygon(pts, (238, 128, 44))
    for ly in (-18, 2, 20):
        cv.line(cx - 10, cy + ly, cx + 10, cy + ly, (214, 104, 30), 2)
    if presenting:
        # one arm raised, pointing at the (imaginary) plan
        cv.line(cx + 12, cy - 10, cx + 34, cy - 38, (238, 128, 44), 6)
        cv.circle(cx + 36, cy - 40, 5, (238, 128, 44))
        eyes(cv, cx, cy - 12, 10, 6, look=(0, -1))
        smile(cv, cx, cy + 4, 7, open_mouth=True)
    else:
        eyes(cv, cx, cy - 8, 10, 6, look=(0, -1))
        smile(cv, cx, cy + 6, 7)


def draw_egg(cv, cx, cy, s=1.0):
    """A boiled egg, the meeting's nervous note-taker, holding a tiny pad."""
    cv.ellipse(cx, cy, int(30 * s), int(38 * s), (248, 244, 228))
    cv.ellipse(cx, cy - 6, int(24 * s), int(30 * s), (255, 252, 240))
    eyes(cv, cx, cy - 6, 11, 6, look=(0, -1), nervous=True)
    ooh(cv, cx, cy + 12, 5)
    # tiny notepad in front
    cv.polygon([(cx - 22, cy + 34), (cx + 22, cy + 34),
                (cx + 18, cy + 58), (cx - 18, cy + 58)], (255, 255, 255))
    cv.line(cx - 14, cy + 42, cx + 14, cy + 42, (120, 120, 130), 2)
    cv.line(cx - 14, cy + 50, cx + 10, cy + 50, (120, 120, 130), 2)


def draw_pickle_jar(cv, cx, cy, s=1.0):
    """A jar of pickles, leaning in, whispering."""
    cv.rect(cx - 34, cy - 34, cx + 34, cy + 44, (168, 208, 120), a=0.92)
    cv.rect(cx - 34, cy - 34, cx + 34, cy - 14, (120, 160, 90), a=0.92)
    cv.rect(cx - 38, cy - 46, cx + 38, cy - 32, (190, 60, 60))        # lid
    for ox, oy in ((-14, 6), (10, 14), (-2, 26)):
        cv.ellipse(cx + ox, cy + oy, 10, 16, (96, 150, 52))
    eyes(cv, cx, cy - 2, 13, 6, look=(1, 0))
    smile(cv, cx, cy + 14, 7)


def draw_takeout_box(cv, cx, cy, s=1.0):
    """A white leftover takeout box, lid half open, chairing the meeting."""
    cv.polygon([(cx - 44, cy - 6), (cx + 44, cy - 6),
                (cx + 34, cy + 40), (cx - 34, cy + 40)], (240, 238, 230))
    cv.polygon([(cx - 44, cy - 6), (cx + 44, cy - 6),
                (cx + 52, cy - 30), (cx - 52, cy - 30)], (250, 248, 242))
    cv.rect(cx - 46, cy - 10, cx + 46, cy - 2, (200, 196, 188))
    # a little flag on a toothpick: the meeting's agenda
    cv.line(cx, cy - 30, cx, cy - 62, (120, 90, 60), 3)
    cv.polygon([(cx, cy - 62), (cx + 26, cy - 56), (cx, cy - 48)], (226, 70, 60))
    eyes(cv, cx, cy + 12, 14, 7, look=(0, -1))
    smile(cv, cx, cy + 26, 8)


# --- the guard and the hider ----------------------------------------------

def draw_milk(cv, cx, cy):
    """The milk carton on guard duty, flashlight sweeping the dark."""
    # body
    cv.polygon([(cx - 42, cy - 60), (cx + 42, cy - 60),
                (cx + 42, cy + 96), (cx - 42, cy + 96)], (244, 246, 248))
    # gable top
    cv.polygon([(cx - 42, cy - 60), (cx + 42, cy - 60),
                (cx + 26, cy - 104), (cx - 26, cy - 104)], (226, 230, 234))
    cv.rect(cx - 26, cy - 112, cx + 26, cy - 100, (70, 120, 200))
    # label stripe
    cv.rect(cx - 42, cy - 6, cx + 42, cy + 34, (70, 120, 200))
    cv.circle(cx, cy + 14, 15, (255, 255, 255))
    cv.circle(cx, cy + 14, 9, (70, 120, 200))
    eyes(cv, cx, cy - 34, 16, 8, look=(-1, 0))
    cv.line(cx - 10, cy - 18, cx + 10, cy - 18, (40, 40, 48), 3)     # stern mouth
    # arm holding the flashlight, beam sweeping left toward the meeting
    cv.line(cx - 40, cy + 10, cx - 78, cy - 18, (226, 230, 234), 10)
    cv.polygon([(cx - 92, cy - 30), (cx - 70, cy - 30),
                (cx - 70, cy - 6), (cx - 92, cy - 6)], (60, 60, 70))
    cv.circle(cx - 94, cy - 18, 8, (255, 240, 180))
    cv.polygon([(cx - 100, cy - 26), (cx - 100, cy - 10),
                (cx - 330, cy + 60), (cx - 330, cy - 90)],
               (255, 240, 160), a=0.20)
    cv.polygon([(cx - 100, cy - 22), (cx - 100, cy - 14),
                (cx - 330, cy + 30), (cx - 330, cy - 60)],
               (255, 244, 190), a=0.22)


def draw_cake(cv, cx, cy):
    """The cake slice, already bitten, hiding behind a jam jar."""
    # jam jar in front of it
    cv.rect(cx - 40, cy - 30, cx + 40, cy + 52, (150, 60, 70), a=0.95)
    cv.rect(cx - 40, cy - 30, cx + 40, cy - 8, (190, 90, 100), a=0.95)
    cv.rect(cx - 44, cy - 44, cx + 44, cy - 30, (210, 190, 90))
    # the cake peeking out from behind the jar: frosting + two wide eyes
    cv.polygon([(cx + 34, cy - 70), (cx + 96, cy - 70),
                (cx + 96, cy + 10), (cx + 34, cy + 10)], (248, 214, 226))
    cv.polygon([(cx + 34, cy - 70), (cx + 96, cy - 70),
                (cx + 96, cy - 52), (cx + 34, cy - 52)], (255, 170, 200))
    cv.circle(cx + 58, cy - 34, 7, (255, 255, 255))   # cherry
    # the bite: a chunk missing from the cake's right edge
    cv.circle(cx + 96, cy - 20, 14, (16, 26, 42))
    eyes(cv, cx + 64, cy - 38, 12, 6, look=(1, 0), nervous=True)
    # crumbs on the shelf below: the evidence
    for ox, oy, r in ((-8, 66, 3), (6, 70, 2), (20, 64, 3), (-20, 70, 2)):
        cv.circle(cx + ox, cy + oy, r, (248, 214, 226))


# --- fridge furniture ------------------------------------------------------

def draw_clock(cv, cx, cy):
    """A small glowing wall clock reading 3:00."""
    cv.rect(cx - 52, cy - 26, cx + 52, cy + 26, (24, 30, 38))
    cv.rect(cx - 46, cy - 20, cx + 46, cy + 20, (10, 40, 22))
    cv.glow(cx, cy, 60, (90, 255, 150), 0.5)
    # seven-seg-ish digits: "3:00" drawn as block segments
    seg = {
        "3": [(0, 0, 14, 3), (14, 0, 17, 12), (0, 10, 14, 3),
              (14, 10, 17, 12), (0, 20, 14, 3), (14, 20, 17, 12)],
        "0": [(0, 0, 14, 3), (0, 0, 3, 12), (14, 0, 17, 12),
              (0, 10, 3, 12), (14, 10, 17, 12), (0, 20, 14, 3)],
    }
    def digit(dx, ch):
        for (sx, sy, w, h) in seg[ch]:
            cv.rect(cx + dx + sx, cy - 12 + sy, cx + dx + sx + w,
                    cy - 12 + sy + h, (120, 255, 170))
    digit(-40, "3")
    cv.circle(cx - 18, cy - 5, 2, (120, 255, 170))
    cv.circle(cx - 18, cy + 5, 2, (120, 255, 170))
    digit(-10, "0")
    digit(12, "0")


def draw_bulb(cv, cx, cy):
    """The fridge bulb: the one light on at 3 a.m."""
    cv.glow(cx, cy, 260, (255, 214, 140), 1.0)
    cv.glow(cx, cy, 120, (255, 236, 190), 1.0)
    cv.rect(cx - 26, cy - 10, cx + 26, cy + 2, (90, 80, 70))
    cv.ellipse(cx, cy + 22, 20, 28, (255, 244, 200))
    cv.ellipse(cx, cy + 18, 12, 20, (255, 252, 230))
    # light cone spilling down over the meeting
    cv.polygon([(cx - 18, cy + 40), (cx + 18, cy + 40),
                (cx + 190, cy + 520), (cx - 190, cy + 520)],
               (255, 226, 150), a=0.10)


def draw_shelf(cv, y):
    cv.rect(28, y, 996, y + 14, (52, 66, 88))
    cv.rect(28, y, 996, y + 4, (96, 116, 142))
    cv.rect(28, y + 14, 996, y + 18, (20, 28, 44))


# ---------------------------------------------------------------- the scene

def draw_top_shelf_props(cv):
    """Sleeping props on the top shelf: eggs, a bottle, quiet jars."""
    # egg carton, left
    cv.polygon([(120, 296), (300, 296), (286, 262), (134, 262)], (178, 150, 110))
    cv.rect(120, 296, 300, 302, (150, 124, 88))
    for ex in (155, 200, 245):
        cv.ellipse(ex, 256, 22, 26, (248, 242, 226))
        cv.ellipse(ex, 250, 16, 20, (255, 252, 240))
    # tall bottle, right
    cv.rect(800, 170, 846, 300, (46, 96, 58), a=0.95)
    cv.rect(812, 138, 834, 172, (40, 84, 50))
    cv.rect(800, 226, 846, 262, (232, 226, 200))
    # a jar dozing in the middle
    cv.rect(560, 226, 626, 300, (120, 110, 88), a=0.9)
    cv.rect(556, 212, 630, 228, (150, 140, 110))
    cv.ellipse(593, 214, 20, 5, (190, 180, 140))


def draw_bottom_shelf_props(cv):
    """A yogurt cup and an apple keeping to themselves on the bottom shelf."""
    # yogurt cup
    cv.polygon([(470, 800), (530, 800), (522, 860), (478, 860)], (236, 240, 244))
    cv.rect(464, 790, 536, 802, (226, 80, 110))
    cv.circle(500, 830, 12, (226, 80, 110))
    # apple, asleep on its side
    cv.circle(640, 836, 26, (198, 52, 48))
    cv.circle(632, 828, 9, (226, 90, 80))
    cv.line(648, 812, 664, 796, (90, 130, 70), 4)
    cv.ellipse(668, 800, 12, 6, (90, 130, 70))


def draw_scene(cv):
    # --- fridge interior: cold dark blue, warm light in the middle -------
    cv.vgrad((10, 18, 34), (20, 30, 52))
    # back-wall panels and side walls
    cv.rect(28, 0, 34, H, (30, 42, 64))
    cv.rect(990, 0, 996, H, (30, 42, 64))
    cv.rect(0, 0, 28, H, (8, 12, 24))
    cv.rect(996, 0, W, H, (8, 12, 24))
    cv.rect(0, 0, W, 10, (8, 12, 24))
    cv.rect(0, 1014, W, H, (8, 12, 24))

    draw_bulb(cv, 512, 62)
    draw_clock(cv, 852, 100)

    # --- top shelf: the sleepers -----------------------------------------
    draw_top_shelf_props(cv)
    draw_shelf(cv, 300)

    # --- middle shelf: the secret meeting --------------------------------
    shadow(cv, 512, 600, 300, 12)
    draw_table(cv, 512, 480)
    draw_carrot(cv, 468, 432, presenting=True)   # chairing, on the table
    draw_pizza(cv, 360, 555)                     # listening, left
    draw_broccoli(cv, 662, 548)                  # nodding along, right
    draw_pickle_jar(cv, 252, 556)                # whispering, far left
    draw_takeout_box(cv, 768, 556)               # flag planted, far right
    draw_egg(cv, 445, 548)                       # note-taker, front
    draw_shelf(cv, 600)

    # --- bottom shelf: the guard and the hider ---------------------------
    shadow(cv, 820, 860, 120, 10)
    shadow(cv, 210, 858, 130, 10)
    draw_cake(cv, 210, 780)                      # bitten, hiding, left
    draw_bottom_shelf_props(cv)
    draw_milk(cv, 820, 760)                      # on guard, flashlight, right
    draw_shelf(cv, 860)

    cv.vignette(0.42)
    return cv


def main():
    cv = Canvas(W, H)
    draw_scene(cv)
    size = write_png(OUT, bytes(cv.px), W, H)
    print(f"wrote {OUT} ({W}x{H}, {size} bytes)")


if __name__ == "__main__":
    main()
