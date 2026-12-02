"""Lantern Farm ring and pure-runestone icons, drawn in code (PIL only, no image models).

Pure Runestone Ore (a perfectly smooth, unmarked stone), the Promise Ring and the
ring of self-reliance. Each sprite is drawn at 4x and reduced with Lanczos.
Run: python3 draw_rings.py  -> out/pure_runestone_ore.png, out/promise_ring.png,
out/ring_of_self_reliance.png (256x256, transparent). The game ships them in
static/classic/rings/. Needs draw_trees.py (same folder) for the colour helpers.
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


def _arc(d, cx, cy, rx, ry, a0, a1, fill, w=1.0):
    d.arc(
        [(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S],
        a0, a1, fill=fill, width=max(1, int(w * S)),
    )


def _shadow(d, cy=226, rx=70):
    _ell(d, 128, cy, rx, 12, (60, 40, 20, 55))


def _pebble_points(cx=128, cy=136, rx=82, ry=66, n=120):
    """A smooth, slightly lopsided pebble outline (a gently squashed egg)."""
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        wob = 1 + 0.06 * math.sin(t + 0.6) + 0.035 * math.cos(2 * t - 0.4)
        pts.append((cx + rx * wob * math.cos(t), cy + ry * wob * math.sin(t)))
    return pts


def pure_runestone_ore():
    """A smooth, pearly pebble with no markings at all, just a soft highlight."""
    import numpy as np

    pts = _pebble_points()
    big = (SZ * S, SZ * S)
    mask = Image.new("L", big, 0)
    ImageDraw.Draw(mask).polygon([(x * S, y * S) for x, y in pts], fill=255)
    # shading: light from the upper left, cool lavender in the shadow
    yy, xx = np.mgrid[0:big[1], 0:big[0]].astype(np.float32)
    lx, ly = 100 * S, 104 * S
    dist = np.sqrt(((xx - lx) / (150 * S)) ** 2 + ((yy - ly) / (120 * S)) ** 2)
    t = np.clip(dist, 0, 1)[..., None]
    light, dark = np.array([246, 246, 252], np.float32), np.array([164, 170, 206], np.float32)
    rgb = light * (1 - t) + dark * t
    img = Image.fromarray(rgb.astype(np.uint8), "RGB").convert("RGBA")
    img.putalpha(mask)
    d = ImageDraw.Draw(img, "RGBA")
    ink = mix((226, 228, 240), INK, 0.5)
    q = [(x * S, y * S) for x, y in pts]
    d.line(q + [q[0]], fill=ink + (255,), width=int(1.5 * S), joint="curve")
    # soft highlight and a faint cool glint low on the stone (no lines or marks)
    _ell(d, 96, 106, 24, 14, (255, 255, 255, 170))
    _ell(d, 90, 102, 10, 6, (255, 255, 255, 235))
    # shadow under the stone, drawn behind it
    out = Image.new("RGBA", big, (0, 0, 0, 0))
    sd = ImageDraw.Draw(out, "RGBA")
    _ell(sd, 128, 214, 76, 11, (60, 40, 20, 55))
    out.alpha_composite(img)
    return out.resize((SZ, SZ), Image.LANCZOS)


def _ring(body, glint, inner, mark=None):
    """A band seen from a shallow three-quarter angle. `mark` draws on the front wall."""
    img = Image.new("RGBA", (SZ * S, SZ * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    _shadow(d, 224, 84)
    ink = mix(body, INK, 0.55)
    dark = shade(body, -0.32)
    cx, cy = 128, 112
    rx, ry, drop = 86, 56, 30
    hrx, hry = 58, 29
    # outer wall: the top ellipse pushed down, joined by a rectangle
    _ell(d, cx, cy + drop, rx, ry, dark, ink, 1.4)
    d.rectangle([(cx - rx) * S, cy * S, (cx + rx) * S, (cy + drop) * S], fill=dark)
    d.line([((cx - rx) * S, cy * S), ((cx - rx) * S, (cy + drop) * S)], fill=ink, width=int(1.4 * S))
    d.line([((cx + rx) * S, cy * S), ((cx + rx) * S, (cy + drop) * S)], fill=ink, width=int(1.4 * S))
    _ell(d, cx, cy + drop, rx, ry, dark, None)
    d.arc([(cx - rx) * S, (cy + drop - ry) * S, (cx + rx) * S, (cy + drop + ry) * S], 0, 180, fill=ink, width=int(1.4 * S))
    # top face and the inner wall at the back of the hole
    _ell(d, cx, cy, rx, ry, body, ink, 1.4)
    _ell(d, cx, cy + 3, hrx + 3, hry + 3, mix(body, INK, 0.25), None)
    _ell(d, cx, cy + 4, hrx, hry, inner, None)
    # cut the hole so the ring reads as a ring on any floor
    hole = Image.new("L", img.size, 0)
    hd = ImageDraw.Draw(hole)
    hd.ellipse([(cx - hrx + 3) * S, (cy + 14 - hry + 4) * S, (cx + hrx - 3) * S, (cy + 14 + hry - 4) * S], fill=255)
    alpha = Image.composite(Image.new("L", img.size, 0), img.getchannel("A"), hole)
    img.putalpha(alpha)
    d = ImageDraw.Draw(img, "RGBA")
    _arc(d, cx, cy, rx - 14, ry - 10, 200, 262, glint + (230,), 3.0)
    _arc(d, cx, cy, rx - 6, ry - 4, 205, 250, shade(body, 0.35) + (150,), 1.8)
    # glint down the front wall
    d.line([((cx - 44) * S, (cy + ry + 6) * S), ((cx - 30) * S, (cy + ry + 14) * S)], fill=shade(body, 0.3) + (160,), width=int(2.4 * S))
    if mark:
        mark(d, cx, cy + ry + 14)
    return img.resize((SZ, SZ), Image.LANCZOS)


def promise_ring():
    body, glint, inner = (214, 196, 150), (252, 244, 214), (150, 190, 130)

    def aurora(d, cx, cy):
        # a faint green aurora shimmer on the inside wall
        # absolute coordinates: the inner wall sits at the back of the hole
        _arc(d, 128, 119, 54, 25, 208, 332, (176, 240, 150, 235), 2.6)
        _arc(d, 128, 122, 49, 21, 216, 324, (120, 214, 170, 200), 1.8)

    return _ring(body, glint, inner, aurora)


def ring_of_self_reliance():
    body, glint, inner = (88, 104, 130), (190, 206, 232), (46, 58, 84)

    def crescent(d, cx, cy):
        # a small new-moon crescent notch on the front of the band
        x, y = cx, cy - 6
        _ell(d, x, y, 9, 9, (200, 222, 246, 255), (30, 40, 60, 255), 1.2)
        _ell(d, x + 4.5, y - 1.5, 8, 8, shade((88, 104, 130), -0.32) + (255,))

    return _ring(body, glint, inner, crescent)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    pure_runestone_ore().save(os.path.join(OUT, "pure_runestone_ore.png"), optimize=True)
    promise_ring().save(os.path.join(OUT, "promise_ring.png"), optimize=True)
    ring_of_self_reliance().save(os.path.join(OUT, "ring_of_self_reliance.png"), optimize=True)
    print("ok")
