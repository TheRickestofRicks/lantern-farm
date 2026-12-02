"""Lantern Farm tree-seed item icons, drawn in code (PIL only, no image models).

Acorn, chestnut and maple seed. Each sprite is drawn at 4x and reduced with Lanczos.
Run: python3 draw_seeds.py  -> out/acorn.png, out/chestnut.png, out/maple_seed.png (256x256, transparent)
The game ships these files in static/classic/seeds/.
Needs draw_trees.py (same folder) for the shared colour helpers.
"""
import math
import os
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draw_trees import mix, shade, INK  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
SZ = 256
S = 4


def _ell(d, cx, cy, rx, ry, fill, outline=None, w=1):
    d.ellipse(
        [(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S],
        fill=fill,
        outline=outline,
        width=max(1, int(w * S)) if outline else 0,
    )


def _line(d, pts, fill, w=1.0):
    d.line([(x * S, y * S) for x, y in pts], fill=fill, width=max(1, int(w * S)), joint="curve")


def _poly(d, pts, fill, outline=None, w=1.2):
    p = [(x * S, y * S) for x, y in pts]
    d.polygon(p, fill=fill)
    if outline:
        d.line(p + [p[0]], fill=outline, width=max(1, int(w * S)), joint="curve")


def _shadow(d):
    _ell(d, 128, 226, 70, 12, (60, 40, 20, 55))


def acorn():
    img = Image.new("RGBA", (SZ * S, SZ * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    _shadow(d)
    nut, nut_dk, nut_lt = (196, 140, 64), (140, 90, 36), (232, 196, 120)
    ink = mix(nut, INK, 0.55)
    # nut body
    _ell(d, 128, 160, 52, 64, nut, ink, 1.6)
    _ell(d, 112, 148, 18, 28, nut_lt + (140,))
    _line(d, [(128, 210), (128, 222)], ink, 2.0)  # tiny point
    # cap
    cap, cap_dk = (150, 112, 64), (96, 68, 36)
    cap_pts = []
    for i in range(13):
        t = i / 12
        ang = math.pi * (0.12 + 0.76 * t)
        rx, ry = 64, 38
        cap_pts.append((128 + math.cos(ang) * rx, 118 + math.sin(ang) * ry * 0.15))
    # bottom scalloped rim of the cap
    rim = []
    for i in range(9):
        t = i / 8
        x = 128 - 62 + 124 * t
        y = 118 + (8 if i % 2 else 0)
        rim.append((x, y))
    # simpler cap: ellipse + zigzag
    _ell(d, 128, 98, 62, 36, cap, mix(cap, INK, 0.6), 1.6)
    # flatten the bottom of the cap with a scalloped band
    for i in range(8):
        x = 80 + i * 13.5
        _ell(d, x, 122, 9, 8, cap if i % 2 == 0 else shade(cap, -0.12), None, 0)
    _line(d, [(70, 118), (84, 128), (98, 116), (112, 128), (128, 116), (144, 128), (158, 116), (172, 128), (186, 118)], mix(cap, INK, 0.65), 1.4)
    # cap scales
    for row, y in enumerate((86, 100, 112)):
        n = 6 - row
        for i in range(n):
            x = 128 - (n - 1) * 9 + i * 18
            _ell(d, x, y, 8, 6, shade(cap, 0.08 if (i + row) % 2 else -0.1), cap_dk, 0.7)
    # stem
    _line(d, [(132, 66), (148, 46)], mix(cap, INK, 0.4), 3.4)
    _line(d, [(132, 66), (148, 46)], shade(cap, 0.15), 2.2)
    return img.resize((SZ, SZ), Image.LANCZOS)


def chestnut():
    img = Image.new("RGBA", (SZ * S, SZ * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    _shadow(d)
    nut, ink = (138, 78, 40), mix((138, 78, 40), INK, 0.55)
    lt, pale = (196, 132, 80), (226, 198, 150)
    # teardrop body: wide ellipse plus a blended point
    _ell(d, 128, 148, 60, 66, nut, ink, 1.6)
    _poly(d, [(128, 70), (150, 112), (106, 112)], nut)
    _line(d, [(106, 108), (128, 70), (150, 108)], ink, 1.6)
    _line(d, [(128, 70), (128, 58)], ink, 2.2)
    # pale hilum at the lower front
    _ell(d, 128, 196, 28, 14, pale, mix(pale, INK, 0.5), 1.2)
    _ell(d, 124, 194, 12, 5, shade(pale, -0.1))
    # shine
    _ell(d, 104, 128, 16, 22, lt + (150,))
    return img.resize((SZ, SZ), Image.LANCZOS)


def maple_seed():
    img = Image.new("RGBA", (SZ * S, SZ * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    _shadow(d)
    wing, vein, seed = (214, 170, 100), (150, 108, 58), (122, 78, 42)
    ink = mix(wing, INK, 0.5)

    def wing_poly(cx, cy, flip):
        # a papery teardrop wing in a wide, shallow V
        s = 1 if flip > 0 else -1
        pts = [
            (cx, cy),
            (cx + s * 24, cy - 6),
            (cx + s * 86, cy + 6),
            (cx + s * 108, cy + 28),
            (cx + s * 96, cy + 48),
            (cx + s * 40, cy + 28),
            (cx + s * 8, cy + 10),
        ]
        _poly(d, pts, wing, ink, 1.4)
        _line(d, [(cx + s * 4, cy + 2), (cx + s * 98, cy + 30)], vein, 1.1)
        _line(d, [(cx + s * 20, cy + 4), (cx + s * 86, cy + 42)], mix(vein, wing, 0.4), 0.8)
        _line(d, [(cx + s * 28, cy - 2), (cx + s * 102, cy + 18)], mix(vein, wing, 0.4), 0.8)

    wing_poly(116, 128, -1)
    wing_poly(140, 128, 1)
    # joined seeds
    _ell(d, 116, 128, 16, 14, seed, mix(seed, INK, 0.5), 1.3)
    _ell(d, 140, 128, 16, 14, seed, mix(seed, INK, 0.5), 1.3)
    _ell(d, 110, 124, 5, 4, shade(seed, 0.25) + (150,))
    _ell(d, 134, 124, 5, 4, shade(seed, 0.25) + (150,))
    # stem
    _line(d, [(128, 116), (138, 86)], mix(seed, INK, 0.3), 2.6)
    return img.resize((SZ, SZ), Image.LANCZOS)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    acorn().save(os.path.join(OUT, "acorn.png"), optimize=True)
    chestnut().save(os.path.join(OUT, "chestnut.png"), optimize=True)
    maple_seed().save(os.path.join(OUT, "maple_seed.png"), optimize=True)
    print("ok")
