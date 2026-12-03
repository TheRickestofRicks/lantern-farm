"""Lantern Farm fishing sprites, drawn in code (PIL only, no image models).

The hills pond (open water, and frozen with an ice-fishing hole) as overlays
for the grass tile, the fishing rod, the two baits, one icon per fish, and
the two fish dishes (grilled fish, fish chowder).
Each sprite is drawn at 4x and reduced to 256x256 with Lanczos.
Run: python3 draw_fishing.py  -> ../fishing/<name>.png (the game reads them
from static/classic/fishing/). Needs draw_trees.py (same folder) for colours.
"""
import math
import os
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draw_trees import shade, INK  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fishing")
SZ = 256
S = 4


class Cv:
    def __init__(self):
        self.img = Image.new("RGBA", (SZ * S, SZ * S), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def poly(self, pts, fill, outline=None, ow=1.6):
        p = [(x * S, y * S) for x, y in pts]
        self.d.polygon(p, fill=fill)
        if outline:
            self.d.line(p + [p[0]], fill=outline, width=max(1, int(ow * S)), joint="curve")

    def line(self, pts, fill, w=1.5):
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=max(1, int(w * S)), joint="curve")

    def ell(self, cx, cy, rx, ry, fill, outline=None, ow=1.6):
        box = [(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S]
        self.d.ellipse(box, fill=fill, outline=outline, width=max(1, int(ow * S)) if outline else 0)

    def arc(self, cx, cy, rx, ry, a0, a1, fill, w=1.6):
        box = [(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S]
        self.d.arc(box, a0, a1, fill=fill, width=max(1, int(w * S)))

    def save(self, name):
        os.makedirs(OUT, exist_ok=True)
        self.img.resize((SZ, SZ), Image.LANCZOS).save(os.path.join(OUT, name + ".png"), optimize=True)


def _blob(cx, cy, rx, ry, n=90, wob=0.05, seed=0.0):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        k = 1 + wob * math.sin(3 * t + seed) + wob * 0.6 * math.cos(5 * t - seed)
        pts.append((cx + rx * k * math.cos(t), cy + ry * k * math.sin(t)))
    return pts


def pond(frozen=False):
    c = Cv()
    # A muddy bank, then open water or ice.
    c.poly(_blob(128, 136, 104, 78, wob=0.06, seed=0.7), (122, 98, 62, 255), INK + (255,), 2.0)
    if frozen:
        c.poly(_blob(128, 136, 92, 66, wob=0.05, seed=1.3), (206, 226, 238, 255))
        for x, y, ln in ((84, 112, 40), (150, 120, 46), (110, 160, 52), (168, 158, 30)):
            c.line([(x, y), (x + ln * 0.7, y + ln * 0.25)], (255, 255, 255, 200), 3)
        c.line([(96, 150), (120, 142), (134, 152)], (150, 180, 200, 255), 1.6)
        # the ice-fishing hole
        c.ell(150, 140, 15, 9, (40, 72, 104, 255), (238, 246, 252, 255), 3)
        c.ell(150, 138, 10, 4, (70, 108, 140, 255))
        for x, y in ((60, 92), (196, 100), (70, 186), (190, 184)):
            c.ell(x, y, 7, 4, (248, 250, 252, 255))
    else:
        c.poly(_blob(128, 136, 92, 66, wob=0.05, seed=1.3), (62, 118, 150, 255))
        c.poly(_blob(122, 128, 72, 46, wob=0.05, seed=2.1), (84, 146, 176, 255))
        for x, y, ln in ((90, 116, 34), (140, 112, 26), (118, 150, 40)):
            c.line([(x, y), (x + ln, y)], (200, 230, 240, 200), 2.2)
        # a lily pad and reeds
        c.poly([(162, 154), (186, 148), (192, 162), (176, 172), (158, 166)], (76, 132, 62, 255), INK + (255,), 1.2)
        c.ell(176, 158, 4, 3, (240, 200, 210, 255))
        for i, x in enumerate((48, 56, 64, 202, 210)):
            top = 70 + (i % 3) * 8
            c.line([(x, 130), (x + 3, top)], (70, 110, 50, 255), 3)
            c.ell(x + 3, top + 6, 3.2, 9, (120, 80, 44, 255))
    c.save("hills_pond_frozen" if frozen else "hills_pond")


def rod():
    c = Cv()
    c.line([(54, 214), (198, 44)], (122, 82, 44, 255), 6)
    c.line([(54, 214), (90, 172)], (70, 46, 26, 255), 9)
    c.ell(92, 176, 13, 13, (180, 182, 188, 255), INK + (255,), 1.6)
    c.ell(92, 176, 5, 5, (120, 120, 128, 255))
    c.line([(198, 44), (206, 120), (204, 160)], (230, 230, 230, 255), 1.4)
    c.ell(204, 140, 7, 9, (220, 70, 60, 255), INK + (255,), 1.2)
    c.ell(204, 136, 7, 4, (250, 250, 250, 255))
    c.line([(204, 162), (204, 176), (196, 180), (192, 172)], (140, 140, 150, 255), 2)
    c.save("fishing_rod")


def worm():
    c = Cv()
    pts = [(56 + i * 5, 150 + 26 * math.sin(i / 4.2)) for i in range(30)]
    c.line(pts, INK + (255,), 26)
    c.line(pts, (214, 132, 128, 255), 20)
    for i in range(3, 28, 4):
        x, y = pts[i]
        c.line([(x, y - 9), (x + 1, y + 9)], (176, 96, 96, 255), 2)
    c.ell(pts[-1][0] + 2, pts[-1][1], 9, 9, (226, 146, 140, 255))
    c.save("worm")


def dough_bait():
    c = Cv()
    c.poly(_blob(128, 150, 74, 46, wob=0.04), (196, 170, 120, 255), INK + (255,), 2)
    c.poly(_blob(128, 142, 62, 34, wob=0.03, seed=1), (214, 192, 148, 255))
    for x, y in ((100, 120), (140, 112), (122, 132), (156, 136)):
        c.ell(x, y, 13, 10, (246, 232, 196, 255), (170, 140, 96, 255), 1.2)
    c.save("dough_bait")


# body, belly, accent, pattern, half-length, half-height
FISH = {
    "minnow": ((168, 176, 184), (226, 230, 232), (120, 132, 150), "stripe", 70, 18),
    "sunfish": ((96, 140, 110), (236, 150, 60), (60, 110, 150), "bars", 66, 44),
    "rainbow_trout": ((120, 150, 116), (232, 226, 210), (222, 112, 134), "rainbow", 92, 28),
    "golden_carp": ((232, 176, 52), (250, 222, 130), (200, 110, 30), "scales", 88, 38),
    "bluegill": ((80, 112, 140), (224, 196, 120), (40, 70, 120), "bars", 68, 42),
    "catfish": ((102, 96, 84), (206, 196, 176), (60, 54, 46), "whiskers", 96, 30),
    "largemouth_bass": ((98, 134, 70), (222, 222, 180), (52, 80, 40), "blotch", 92, 36),
    "sturgeon": ((110, 116, 120), (200, 200, 196), (72, 76, 80), "plates", 104, 24),
    "perch": ((196, 176, 70), (236, 222, 170), (70, 90, 50), "bars", 80, 32),
    "carp": ((176, 132, 72), (226, 196, 140), (130, 92, 48), "scales", 90, 36),
    "pike": ((106, 132, 80), (220, 216, 170), (226, 232, 190), "spots", 106, 22),
    "salmon": ((150, 160, 176), (236, 214, 210), (210, 110, 100), "spots_dark", 98, 30),
    "smelt": ((190, 206, 210), (240, 246, 246), (130, 170, 180), "stripe", 76, 18),
    "burbot": ((120, 108, 70), (210, 200, 160), (80, 70, 40), "mottle", 100, 24),
    "lake_trout": ((112, 124, 120), (226, 228, 216), (232, 236, 220), "spots", 96, 28),
    "aurora_char": ((90, 120, 140), (120, 220, 170), (230, 120, 170), "aurora", 94, 30),
}


def fish(name, body, belly, accent, pattern, L, H, save=True):
    c = Cv()
    # Fish fill most of the icon, nose left; long fish are scaled to fit.
    k = min(1.0, 96 / L)
    L, H = L * k, H * k
    cx, cy = 116, 132
    tx = cx + L
    c.poly([(tx - 8, cy), (tx + 30, cy - H * 0.9 - 6), (tx + 20, cy), (tx + 30, cy + H * 0.9 + 6)],
           body + (255,), INK + (255,), 1.6)
    c.poly([(cx - L * 0.1, cy - H + 2), (cx + L * 0.25, cy - H - 18), (cx + L * 0.5, cy - H * 0.7)],
           shade(body, -0.2) + (255,), INK + (255,), 1.2)
    c.poly([(cx + L * 0.05, cy + H - 4), (cx + L * 0.25, cy + H + 12), (cx + L * 0.4, cy + H * 0.6)],
           shade(body, -0.2) + (255,), INK + (255,), 1.2)
    pts = []
    for i in range(80):
        t = 2 * math.pi * i / 80
        x = cx + L * math.cos(t)
        squeeze = 1.0 if math.cos(t) < 0 else (1 - 0.35 * math.cos(t) ** 2)
        pts.append((x, cy + H * squeeze * math.sin(t)))
    c.poly(pts, body + (255,), INK + (255,), 2)
    belly_pts = [(x, max(y, cy + H * 0.15)) for x, y in pts if y >= cy]
    if len(belly_pts) > 3:
        c.poly(belly_pts, belly + (255,))
    if pattern == "stripe":
        c.line([(cx - L * 0.7, cy), (cx + L * 0.9, cy)], accent + (255,), 4)
    elif pattern == "rainbow":
        c.line([(cx - L * 0.75, cy + 2), (cx + L * 0.9, cy + 2)], accent + (255,), 8)
        for i in range(12):
            c.ell(cx - L * 0.5 + i * L * 0.12, cy - H * 0.45 + (i % 2) * 4, 2.4, 2.4, (50, 60, 40, 255))
    elif pattern == "bars":
        for i in range(5):
            x = cx - L * 0.45 + i * L * 0.25
            c.line([(x, cy - H * 0.75), (x - 3, cy + H * 0.45)], shade(accent, -0.1) + (150,), 6)
    elif pattern == "scales":
        for row in range(3):
            for i in range(6):
                x = cx - L * 0.5 + i * L * 0.22 + (row % 2) * 8
                y = cy - H * 0.5 + row * H * 0.38
                c.arc(x, y, 8, 7, 200, 340, accent + (255,))
    elif pattern == "whiskers":
        for dy in (-6, 0, 6):
            c.line([(cx - L + 6, cy + 2), (cx - L - 20, cy + dy * 3 + 8)], INK + (255,), 1.6)
    elif pattern == "blotch":
        c.line([(cx - L * 0.6, cy), (cx - L * 0.2, cy + 4), (cx + L * 0.2, cy - 3), (cx + L * 0.8, cy + 2)],
               accent + (255,), 9)
    elif pattern == "plates":
        for i in range(8):
            x = cx - L * 0.6 + i * L * 0.2
            c.poly([(x - 5, cy - H * 0.55), (x, cy - H * 0.8), (x + 5, cy - H * 0.55)], (230, 230, 220, 255))
    elif pattern in {"spots", "spots_dark"}:
        col = accent if pattern == "spots" else (60, 60, 70)
        for i in range(14):
            x = cx - L * 0.6 + (i * 37 % 100) / 100 * L * 1.4
            y = cy - H * 0.55 + (i * 53 % 100) / 100 * H * 0.9
            c.ell(x, y, 3.4, 2.6, col + (255,))
    elif pattern == "mottle":
        for i in range(10):
            x = cx - L * 0.6 + (i * 41 % 100) / 100 * L * 1.4
            y = cy - H * 0.5 + (i * 67 % 100) / 100 * H * 0.8
            c.ell(x, y, 8, 5, accent + (150,))
    elif pattern == "aurora":
        c.line([(cx - L * 0.7, cy + 4), (cx + L * 0.85, cy + 4)], (110, 230, 170, 230), 6)
        c.line([(cx - L * 0.6, cy - 6), (cx + L * 0.8, cy - 6)], accent + (220,), 4)
        for i in range(9):
            c.ell(cx - L * 0.5 + i * L * 0.15, cy - H * 0.5, 2.6, 2.6, (250, 240, 200, 255))
    c.arc(cx - L * 0.7, cy, 10, H * 0.6, 300, 60, INK + (255,))
    ex, ey = cx - L * 0.78, cy - H * 0.22
    c.ell(ex, ey, 6, 6, (250, 248, 240, 255), INK + (255,), 1.2)
    c.ell(ex - 1, ey, 3, 3, (30, 24, 20, 255))
    c.line([(cx - L + 2, cy + 4), (cx - L + 10, cy + 6)], INK + (255,), 1.6)
    if not save:
        return c
    c.save(name)


def grilled_fish():
    # A wooden plate, a char-striped fish (the perch shape, browned), and a lemon wedge.
    c = Cv()
    c.ell(128, 150, 112, 64, (150, 104, 60, 255), INK + (255,), 2)
    c.ell(128, 146, 96, 52, (186, 140, 88, 255))
    f = fish("grilled", (176, 128, 70), (226, 196, 140), (110, 70, 36), "scales", 80, 32, save=False)
    small = f.img.resize((int(SZ * S * 0.78), int(SZ * S * 0.78)), Image.LANCZOS)
    c.img.alpha_composite(small, (int(26 * S), int(40 * S)))
    for i in range(5):
        x = 82 + i * 22
        c.line([(x, 122), (x + 14, 160)], (78, 44, 22, 210), 4)
    c.poly([(176, 168), (212, 150), (206, 178)], (246, 214, 70, 255), INK + (255,), 1.4)
    c.line([(182, 166), (206, 156)], (252, 240, 170, 255), 2)
    c.save("grilled_fish")


def fish_chowder():
    # A cream bowl of chowder with fish flakes, potato cubes, herbs, and a spoon.
    c = Cv()
    c.line([(150, 120), (206, 50)], INK + (255,), 12)
    c.line([(150, 120), (206, 50)], (176, 126, 74, 255), 8)
    c.poly([(40, 128), (216, 128), (196, 196), (164, 216), (92, 216), (60, 196)], (222, 206, 176, 255), INK + (255,), 2)
    c.ell(128, 128, 88, 28, (236, 226, 200, 255), INK + (255,), 2)
    c.ell(128, 130, 78, 21, (240, 228, 180, 255))
    for x, y in ((100, 126), (140, 122), (122, 136), (162, 134)):
        c.ell(x, y, 11, 6, (250, 246, 236, 255), (200, 186, 160, 255), 1)
    for x, y in ((84, 132), (152, 138), (116, 120), (172, 124)):
        c.poly([(x - 5, y - 4), (x + 5, y - 4), (x + 5, y + 4), (x - 5, y + 4)], (236, 200, 110, 255))
    for x, y in ((94, 120), (130, 130), (150, 126), (110, 138), (168, 130)):
        c.ell(x, y, 2.6, 2, (80, 140, 60, 255))
    c.line([(140, 128), (156, 112)], (176, 126, 74, 255), 8)
    c.ell(140, 130, 10, 5, (170, 120, 70, 255))
    c.save("fish_chowder")


if __name__ == "__main__":
    pond(False)
    pond(True)
    rod()
    worm()
    dough_bait()
    for key, args in FISH.items():
        fish(key, *args)
    grilled_fish()
    fish_chowder()
    print("wrote", len(FISH) + 7, "sprites to", os.path.abspath(OUT))
