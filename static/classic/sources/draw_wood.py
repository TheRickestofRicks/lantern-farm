"""Lantern Farm per-kind wood: log bundles and cabin floors, drawn in code (PIL only, no image models).

Chestnut, oak and maple. Each sprite is drawn at 4x and reduced with Lanczos.
Run: python3 draw_wood.py  -> out/<kind>_wood.png (item icon, 256x256, transparent),
                              out/cabin_floor_<kind>.png (opaque 256x256 plank floor)
The game ships these files in static/classic/wood/ (copied straight from out/).
Needs draw_trees.py (same folder) for the shared colour helpers.
"""
import math
import os
import random
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draw_trees import mix, shade, INK  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
SZ = 256
S = 4

KINDS = ("chestnut", "oak", "maple")
# bark, cut face, ring ink, floor plank base
PAL = {
    "chestnut": dict(bark=(120, 78, 52), cut=(226, 168, 128), ring=(168, 104, 70), floor=(176, 98, 52)),
    "oak": dict(bark=(82, 66, 52), cut=(222, 186, 132), ring=(150, 112, 70), floor=(86, 56, 34)),
    "maple": dict(bark=(150, 128, 104), cut=(244, 226, 186), ring=(200, 170, 124), floor=(232, 206, 150)),
}


def _ell(d, cx, cy, rx, ry, fill, outline=None, w=1):
    d.ellipse([(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S], fill=fill,
              outline=outline, width=max(1, int(w * S)) if outline else 0)


def _line(d, pts, fill, w=1.0):
    d.line([(x * S, y * S) for x, y in pts], fill=fill, width=max(1, int(w * S)), joint="curve")


def _log(d, kind, rng, cx, cy, length, r):
    pal = PAL[kind]
    bark, cut, ring = pal["bark"], pal["cut"], pal["ring"]
    ink = mix(bark, INK, 0.6)
    left, right = cx - length / 2, cx + length / 2
    cap = r * 0.46
    # right end cap (bark side), then body, then the cut face on the left
    _ell(d, right, cy, cap, r, shade(bark, -0.15), ink, 1.2)
    d.rectangle([left * S, (cy - r) * S, right * S, (cy + r) * S], fill=bark)
    _line(d, [(left, cy - r), (right, cy - r)], ink, 1.2)
    _line(d, [(left, cy + r), (right, cy + r)], ink, 1.2)
    # bark texture along the length
    n = 14 if kind == "oak" else 10
    for i in range(n):
        y = cy - r + (i + 0.5) * (2 * r) / n + rng.uniform(-1, 1)
        x0 = left + rng.uniform(0, length * 0.35)
        x1 = min(right, x0 + rng.uniform(length * 0.25, length * 0.7))
        tone = rng.choice([-0.28, -0.16, 0.12, 0.2])
        col = shade(bark, tone)
        if kind == "chestnut":
            _line(d, [(x0, y + 2), (x1, y - 2)], col, 1.5)      # slanting, spiral furrows
        elif kind == "oak":
            _line(d, [(x0, y), (x1, y + rng.uniform(-1, 1))], shade(bark, -0.3), 2.0)  # deep ridges
            _line(d, [(x0 + 3, y + 1.6), (x1 - 3, y + 1.6)], shade(bark, 0.14), 0.9)
        else:
            _line(d, [(x0, y), (x1, y)], col, 0.8)              # smooth bark
            if rng.random() < 0.6:
                xs = rng.uniform(left + 4, right - 8)
                _line(d, [(xs, y), (xs + 5, y)], shade(bark, -0.3), 1.0)  # lenticels
    # cut face
    _ell(d, left, cy, cap, r, cut, ink, 1.4)
    for k in range(1, 6):
        f = k / 5.5
        _ell(d, left, cy, cap * f, r * f, None, mix(cut, ring, 0.9), 0.8)
    _ell(d, left, cy, cap * 0.08, r * 0.08, mix(cut, ring, 0.9))
    for a in (20, 140, 250):
        ar = math.radians(a)
        _line(d, [(left, cy), (left + math.cos(ar) * cap * 0.9, cy + math.sin(ar) * r * 0.9)],
              mix(cut, ring, 0.75), 0.7)


def _rope(d, x, y0, y1, tilt=6):
    col = (206, 180, 130)
    dark = (140, 112, 70)
    _line(d, [(x - tilt, y0), (x + tilt, y1)], dark, 3.4)
    _line(d, [(x - tilt, y0), (x + tilt, y1)], col, 2.2)
    n = 9
    for i in range(n):
        t = i / (n - 1)
        px, py = x - tilt + 2 * tilt * t, y0 + (y1 - y0) * t
        _line(d, [(px - 1.6, py - 1.2), (px + 1.6, py + 1.2)], dark, 0.9)


def log_bundle(kind, seed):
    rng = random.Random(seed)
    img = Image.new("RGBA", (SZ * S, SZ * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    # soft ground shadow
    _ell(d, 128, 226, 108, 12, (60, 40, 20, 60))
    _log(d, kind, rng, 90, 198, 132, 30)    # bottom left
    _log(d, kind, rng, 158, 200, 136, 30)   # bottom right
    _log(d, kind, rng, 124, 148, 136, 30)   # top
    _rope(d, 148, 118, 228, tilt=10)
    _rope(d, 178, 134, 226, tilt=-8)
    # knot and tails
    twine = (206, 180, 130)
    for dx in (-12, 0, 12):
        _line(d, [(148, 120), (148 + dx, 100 - abs(dx) * 0.3)], twine, 2.2)
    _ell(d, 148, 119, 5.2, 4.2, twine, (140, 112, 70), 1.0)
    return img.resize((SZ, SZ), Image.LANCZOS)


def floor_tile(kind, seed):
    rng = random.Random(seed)
    base = PAL[kind]["floor"]
    img = Image.new("RGBA", (SZ * S, SZ * S), base + (255,))
    d = ImageDraw.Draw(img, "RGBA")
    planks = 8
    ph = SZ / planks
    seam = mix(base, (30, 18, 10), 0.6)
    for p in range(planks):
        y0, y1 = p * ph, (p + 1) * ph
        col = shade(base, rng.uniform(-0.1, 0.1))
        d.rectangle([0, y0 * S, SZ * S, y1 * S], fill=col)
        # grain
        for _ in range(9):
            gy = rng.uniform(y0 + 3, y1 - 3)
            gx = rng.uniform(-20, SZ - 40)
            gl = rng.uniform(40, 150)
            pts, amp = [], rng.uniform(0.3, 1.1)
            for i in range(9):
                t = i / 8
                pts.append((gx + gl * t, gy + math.sin(t * 5 + rng.random()) * amp))
            _line(d, pts, shade(col, rng.choice([-0.18, -0.1, 0.1])) + (140,), 0.8)
        # knot
        if rng.random() < 0.55:
            kx, ky = rng.uniform(20, SZ - 20), rng.uniform(y0 + 8, y1 - 8)
            kc = mix(col, (40, 22, 10), 0.55)
            _ell(d, kx, ky, 4.5, 2.8, mix(col, (40, 22, 10), 0.2), kc, 0.9)
            _ell(d, kx, ky, 2.2, 1.3, kc)
        # butt joint
        jx = rng.uniform(40, SZ - 40)
        _line(d, [(jx, y0), (jx, y1)], seam + (200,), 1.0)
        # seam under the plank
        _line(d, [(0, y1), (SZ, y1)], seam, 1.4)
        _line(d, [(0, y0 + 1.2), (SZ, y0 + 1.2)], shade(col, 0.2) + (110,), 0.8)
    return img.resize((SZ, SZ), Image.LANCZOS).convert("RGB")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for i, kind in enumerate(KINDS):
        log_bundle(kind, 10 + i).save(os.path.join(OUT, f"{kind}_wood.png"), optimize=True)
        floor_tile(kind, 20 + i).save(os.path.join(OUT, f"cabin_floor_{kind}.png"), optimize=True)
    print("ok")
