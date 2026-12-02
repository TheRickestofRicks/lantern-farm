"""Lantern Farm per-kind tree sprites, drawn in code (PIL only, no image models).

Chestnut, oak and maple: sapling, young, grown, stump, plus snow twins.
Everything is hand-authored geometry: leaf outlines, branch skeletons, bark streaks.
Each sprite is drawn at 4x and reduced to 512x512 with Lanczos for clean edges.
Run: python3 draw_trees.py            -> out/tree_<kind>_<stage>[_snow].png and out/sheet.png
The game ships these reduced to 256x256 in static/classic/trees/ (Image.resize LANCZOS).
"""
import math
import os
import random
from PIL import Image, ImageDraw, ImageFilter, ImageFont

S = 4
W = 512
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
GRASS = os.path.join(REPO, "static", "packs", "storybook", "grounds", "hills_grass.png")  # contact sheet only
GRASS_SNOW = os.path.join(REPO, "static", "packs", "storybook", "grounds", "hills_grass_snow.png")
INK = (112, 72, 42)          # warm brown ink, like the existing leaf edges


def mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def shade(c, k):
    """k>0 lighten toward cream, k<0 darken toward deep brown."""
    if k >= 0:
        return mix(c, (250, 244, 205), min(1, k))
    return mix(c, (46, 34, 22), min(1, -k))


class Cv:
    def __init__(self):
        self.img = Image.new("RGBA", (W * S, W * S), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def poly(self, pts, fill, outline=None, ow=1.4):
        p = [(x * S, y * S) for x, y in pts]
        self.d.polygon(p, fill=fill)
        if outline:
            self.d.line(p + [p[0]], fill=outline, width=max(1, int(ow * S)), joint="curve")

    def line(self, pts, fill, w=1.0):
        p = [(x * S, y * S) for x, y in pts]
        self.d.line(p, fill=fill, width=max(1, int(w * S)), joint="curve")

    def ellipse(self, cx, cy, rx, ry, fill, outline=None, ow=1.4):
        box = [(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S]
        self.d.ellipse(box, fill=fill, outline=outline, width=max(1, int(ow * S)) if outline else 0)

    def circle(self, cx, cy, r, fill):
        self.ellipse(cx, cy, r, r, fill)

    def done(self):
        return self.img.resize((W, W), Image.LANCZOS)


# --------------------------------------------------------------------- leaves
def _xf(pts, ox, oy, ang, sc=1.0):
    ca, sa = math.cos(ang), math.sin(ang)
    return [(ox + (x * ca - y * sa) * sc, oy + (x * sa + y * ca) * sc) for x, y in pts]


def outline_chestnut(L, Wd):
    """Long, narrow, serrated blade, widest a little past the middle."""
    n = 11
    up, dn = [], []
    for i in range(n):
        t0, t1 = i / n, (i + 0.55) / n
        for t, notch in ((t0, False), (t1, True)):
            env = math.sin(math.pi * min(1, max(0, t)) ** 0.85)
            w = Wd * 0.5 * env * (0.72 if notch else 1.0)
            x = t * L + (0.012 * L if not notch else 0)
            up.append((x, -w))
            dn.append((x, w))
    up.append((L, 0))
    return [(0, 0)] + up + dn[::-1]


def outline_oak(L, Wd):
    """Rounded lobes, wider toward the tip, short stalk."""
    pts_up, pts_dn = [], []
    steps = 40
    lobes = 3.5
    for i in range(steps + 1):
        t = i / steps
        env = math.sin(math.pi * (0.06 + 0.94 * t) ** 0.8)
        lobe = 0.40 + 0.60 * (0.5 + 0.5 * math.cos(2 * math.pi * lobes * t + 1.2)) ** 0.7
        w = Wd * 0.5 * env * lobe * (0.8 + 0.4 * t)
        pts_up.append((t * L, -w))
        pts_dn.append((t * L, w))
    return pts_up + pts_dn[::-1]


def outline_maple(L, Wd):
    """Five pointed lobes fanning from the stalk (L is leaf radius)."""
    tips = [(0, 1.0), (-56, 0.84), (56, 0.84), (-110, 0.52), (110, 0.52)]
    tips.sort(key=lambda a: a[0])
    pts = [(0, 0)]
    for ai, (a, r) in enumerate(tips):
        ar = math.radians(a - 90)
        if ai > 0:
            pa = math.radians((tips[ai - 1][0] + a) / 2 - 90)
            pts.append((math.cos(pa) * L * 0.42, math.sin(pa) * L * 0.42))
        for da, rr in ((-13, 0.66), (0, 1.0), (13, 0.66)):
            aa = ar + math.radians(da)
            pts.append((math.cos(aa) * L * r * rr, math.sin(aa) * L * r * rr))
    pts.append((0, 0))
    return pts


def draw_leaf(cv, kind, x, y, ang, size, col, light=0.0, veins=True, flip=False):
    """Leaf with a base angle `ang` (radians; 0 = pointing right)."""
    mid = shade(col, light)
    if kind == "chestnut":
        pts = outline_chestnut(size, size * 0.34)
        vein_to = [(size * 0.97, 0)]
    elif kind == "oak":
        pts = outline_oak(size, size * 0.78)
        vein_to = [(size * 0.97, 0)]
    else:
        pts = outline_maple(size, size)
        vein_to = [(math.cos(math.radians(a - 90)) * size * 0.82, math.sin(math.radians(a - 90)) * size * 0.82)
                   for a in (-56, 0, 56, -110, 110)]
    if flip:
        pts = [(px, -py) for px, py in pts]
    ink = mix(mid, INK, 0.55)
    cv.poly(_xf(pts, x, y, ang), mid, ink, ow=1.1)
    # lighter inner wash, nudged up-and-right like the painted leaves
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    inner = [(cx + (px - cx) * 0.62, cy + (py - cy) * 0.62 - size * 0.03) for px, py in pts]
    cv.poly(_xf(inner, x, y, ang), shade(mid, 0.2), None)
    if veins:
        vcol = mix(mid, (250, 240, 180), 0.35)
        for vx, vy in vein_to:
            cv.line(_xf([(0, 0), (vx, vy)], x, y, ang), vcol, 0.9)
        if kind != "maple":
            for k in (0.3, 0.5, 0.7):
                for sgn in (-1, 1):
                    cv.line(_xf([(size * k, 0), (size * (k + 0.14), sgn * size * (0.2 if kind == 'chestnut' else 0.26))], x, y, ang), vcol, 0.7)


# ------------------------------------------------------------- trunk / branches
def bark_palette(kind):
    return {
        "chestnut": ((128, 92, 62), (90, 62, 40)),
        "oak": ((98, 70, 48), (66, 46, 30)),
        "maple": ((142, 112, 86), (98, 74, 54)),
    }[kind]


def taper(cv, p0, p1, w0, w1, col, edge):
    (x0, y0), (x1, y1) = p0, p1
    a = math.atan2(y1 - y0, x1 - x0) + math.pi / 2
    dx0, dy0 = math.cos(a) * w0 / 2, math.sin(a) * w0 / 2
    dx1, dy1 = math.cos(a) * w1 / 2, math.sin(a) * w1 / 2
    cv.poly([(x0 + dx0, y0 + dy0), (x1 + dx1, y1 + dy1), (x1 - dx1, y1 - dy1), (x0 - dx0, y0 - dy0)], col, edge, ow=0.9)
    cv.circle(x1, y1, w1 / 2, col)


def trunk(cv, kind, x0, y0, x1, y1, w_base, w_top, curve=0.0):
    """Curved tapered trunk with a root flare and a few bark streaks."""
    col, dark = bark_palette(kind)
    edge = mix(dark, INK, 0.4)
    n = 14
    pts = []
    for i in range(n + 1):
        t = i / n
        x = x0 + (x1 - x0) * t + math.sin(t * math.pi) * curve
        y = y0 + (y1 - y0) * t
        w = w_top + (w_base - w_top) * (1 - t) ** 1.3
        pts.append((x, y, w))
    left = [(x - w / 2, y) for x, y, w in pts]
    right = [(x + w / 2, y) for x, y, w in pts]
    flare = w_base * 0.55
    poly = [(left[0][0] - flare, y0 + 3), (left[0][0] + 2, y0 - 4)] + left[1:] + right[::-1][:-1] + \
           [(right[0][0] - 2, y0 - 4), (right[0][0] + flare, y0 + 3)]
    cv.poly(poly, col, edge, ow=1.2)
    # lit side and streaks
    lit = [(x + w * 0.05, y) for x, y, w in pts]
    lit2 = [(x + w * 0.38, y) for x, y, w in pts]
    cv.poly([lit[i] for i in range(0, n + 1)] + [lit2[i] for i in range(n, -1, -1)], shade(col, 0.16))
    rng = random.Random(int(x0 * 7 + y1))
    for k in range(5 if kind != "maple" else 3):
        f = rng.uniform(-0.38, 0.38)
        line = []
        for i in range(1, n):
            x, y, w = pts[i]
            line.append((x + w * f + rng.uniform(-0.8, 0.8), y))
        cv.line(line, dark, 0.9)
    if kind == "chestnut":      # spiralling furrows
        for k in range(3):
            line = []
            for i in range(1, n - 1):
                x, y, w = pts[i]
                line.append((x + math.sin(i * 0.7 + k * 2) * w * 0.3, y))
            cv.line(line, dark, 1.1)
    return pts


# Branch skeletons per kind: (spread degrees, shrink, curl, children)
SKEL = {
    "chestnut": dict(spread=(22, 42), shrink=0.74, kids=(2, 3), up=0.55),
    "oak": dict(spread=(38, 62), shrink=0.7, kids=(3, 3), up=0.18),
    "maple": dict(spread=(26, 40), shrink=0.76, kids=(2, 3), up=0.45),
}


def grow_branches(kind, rng, x, y, ang, length, w, depth, out, maxdepth):
    sk = SKEL[kind]
    x2 = x + math.cos(ang) * length
    y2 = y + math.sin(ang) * length
    out.append((x, y, x2, y2, w, w * 0.7, depth))
    if depth >= maxdepth:
        return
    nk = rng.randint(*sk["kids"])
    for k in range(nk):
        off = math.radians(rng.uniform(*sk["spread"])) * (1 if k % 2 == 0 else -1)
        if nk == 3 and k == 2:
            off *= 0.3
        a = ang + off
        # pull branch angles upward so crowns do not droop
        a = a * (1 - sk["up"] * 0.25) + (-math.pi / 2) * sk["up"] * 0.25
        grow_branches(kind, rng, x2, y2, a, length * sk["shrink"] * rng.uniform(0.85, 1.1), w * 0.62, depth + 1, out, maxdepth)


def skeleton(kind, seed, x, y, length, w, depth):
    rng = random.Random(seed)
    segs = []
    grow_branches(kind, rng, x, y, -math.pi / 2 + rng.uniform(-0.05, 0.05), length, w, 0, segs, depth)
    return segs


def draw_skeleton(cv, kind, segs, snow=False):
    col, dark = bark_palette(kind)
    edge = mix(dark, INK, 0.3)
    for x, y, x2, y2, w0, w1, d in sorted(segs, key=lambda s: s[6]):
        c = mix(col, dark, min(0.5, d * 0.1))
        taper(cv, (x, y), (x2, y2), max(1.2, w0), max(1.0, w1), c, edge if w0 > 3 else None)
        if w0 <= 3:
            cv.line([(x, y), (x2, y2)], c, max(1.0, w0 * 0.9))
    if snow:
        for x, y, x2, y2, w0, w1, d in segs:
            if d < 1 or y2 > y + 0.25 * abs(x2 - x):   # skip the trunk line and branches that point down
                continue
            if abs(y2 - y) < abs(x2 - x) * 1.6:
                off = max(0.8, w0 * 0.36)
                cv.line([(x + 1, y - off), (x2 - 1, y2 - off)], (252, 252, 255, 255), max(1.0, w0 * 0.34))


# ------------------------------------------------------------------ colours
LEAF = {
    "chestnut": (124, 164, 56),
    "oak": (88, 140, 52),
    "maple": (112, 168, 62),
}
MAPLE_RED = [(204, 74, 40), (226, 128, 46), (176, 52, 42), (232, 156, 58)]
DEAD = [(176, 124, 70), (150, 100, 56), (196, 146, 84)]


def leaf_colour(kind, rng, ty=0.5, tx=0.5, red=0.0):
    base = LEAF[kind]
    c = shade(base, (0.5 - ty) * 0.35 + (tx - 0.5) * 0.12 + rng.uniform(-0.08, 0.08))
    if kind == "maple" and rng.random() < red:
        c = shade(rng.choice(MAPLE_RED), rng.uniform(-0.05, 0.12))
    return c


# ------------------------------------------------------------------ stages
def husk(cv, x, y, r=7):
    """Spiky green husk, a chestnut hint on the grown tree."""
    for k in range(14):
        a = k / 14 * math.tau
        cv.line([(x + math.cos(a) * r * 0.7, y + math.sin(a) * r * 0.7), (x + math.cos(a) * r * 1.5, y + math.sin(a) * r * 1.5)], (92, 108, 40), 1.5)
    cv.ellipse(x, y, r, r, (150, 160, 70), (92, 108, 40), ow=1.0)
    cv.ellipse(x - r * 0.25, y - r * 0.25, r * 0.5, r * 0.4, (196, 204, 112))


def acorn(cv, x, y):
    cv.ellipse(x, y + 2, 4.2, 5.4, (176, 124, 52), (110, 72, 30), ow=0.8)
    cv.ellipse(x, y - 2.2, 5.2, 3.2, (118, 84, 44), (80, 54, 28), ow=0.8)


def sapling(kind, seed=1):
    cv = Cv()
    rng = random.Random(seed)
    cx = 256
    if kind == "oak":
        top, w0, w1, curve = 285, 9, 5, 5
    elif kind == "chestnut":
        top, w0, w1, curve = 205, 6, 3.4, -6
    else:
        top, w0, w1, curve = 225, 6, 3.4, 4
    pts = trunk(cv, kind, cx, 458, cx, top, w0, w1, curve)
    stem_col = bark_palette(kind)[0] if kind != "maple" else (176, 112, 84)
    # leaves
    n = {"oak": 5, "chestnut": 5, "maple": 6}[kind]
    for i in range(n):
        t = 0.28 + 0.72 * i / (n - 1)
        px, py, pw = pts[min(len(pts) - 1, int(t * (len(pts) - 1)))]
        side = 1 if i % 2 == 0 else -1
        if kind == "oak":
            ang = math.radians(-18 + 36 * (1 if side < 0 else 0) * 0 ) + (0 if side > 0 else math.pi)
            ang += math.radians(-28 if side > 0 else 28)
            size = 54 - i * 3
        elif kind == "chestnut":
            ang = (0 if side > 0 else math.pi) + math.radians(-38 if side > 0 else 38)
            size = 92 - abs(i - 2) * 8
        else:
            ang = (0 if side > 0 else math.pi) + math.radians(-30 if side > 0 else 30)
            size = 50 - i * 3
        col = leaf_colour(kind, rng, ty=0.6 - t * 0.5, red=0.0)
        if kind == "maple" and i == n - 2:
            col = MAPLE_RED[0]
        draw_leaf(cv, kind, px, py, ang, size, col)
    # terminal leaves
    tx, ty, _ = pts[-1]
    if kind == "chestnut":
        draw_leaf(cv, kind, tx, ty + 4, -math.pi / 2 + 0.2, 84, leaf_colour(kind, rng, 0.1))
    elif kind == "oak":
        draw_leaf(cv, kind, tx, ty + 3, -math.pi / 2 - 0.15, 50, leaf_colour(kind, rng, 0.1))
    else:
        draw_leaf(cv, kind, tx, ty + 3, 0, 46, leaf_colour(kind, rng, 0.1))
    return cv.done()


def crown_leaves(cv, kind, rng, cx, cy, rx, ry, n, size, red=0.0, shape_fn=None, hook=None):
    leaves = []
    for _ in range(n):
        for _try in range(30):
            x = rng.uniform(-1, 1)
            y = rng.uniform(-1, 1)
            ang = math.atan2(y, x)
            r = 1.0 + 0.1 * math.sin(ang * 5 + rng.random() * 0.3) + (0.1 if shape_fn is None else shape_fn(ang))
            if x * x + y * y < r * r * 0.96:
                break
        px, py = cx + x * rx, cy + y * ry
        outward = math.atan2(y, x)
        a = outward + rng.uniform(-1.0, 1.0)
        sz = size * rng.uniform(0.82, 1.18)
        depth = math.sqrt(x * x + y * y)
        leaves.append((py, px, a, sz, (y + 1) / 2 + (0.35 - depth * 0.35), (x + 1) / 2, rng.random()))
    leaves.sort()
    for py, px, a, sz, ty, tx, _r in leaves:
        draw_leaf(cv, kind, px, py, a, sz, leaf_colour(kind, rng, ty, tx, red=red * (0.5 + (1 - ty))), veins=sz > size * 0.7)
    return leaves


def mass(cv, kind, rng, cx, cy, rx, ry, col, lumps=14):
    """Dark fill under the leaves so the crown has no holes."""
    for _ in range(lumps):
        a = rng.uniform(0, math.tau)
        d = rng.uniform(0, 0.55)
        r = rng.uniform(0.38, 0.55)
        cv.ellipse(cx + math.cos(a) * rx * d, cy + math.sin(a) * ry * d, rx * r, ry * r, col)


def young(kind, seed=2):
    cv = Cv()
    rng = random.Random(seed)
    base = {"oak": (0.0, 7), "chestnut": (3.0, 5.5), "maple": (-2.0, 5)}[kind]
    top = {"oak": 360, "chestnut": 345, "maple": 350}[kind]
    cvx, cvy, rx, ry = {"oak": (256, 238, 92, 70), "chestnut": (256, 215, 78, 90), "maple": (256, 222, 76, 84)}[kind]
    pts = trunk(cv, kind, 256, 458, 256, top, 22 if kind == "oak" else 17, 10 if kind == "oak" else 7, base[0])
    segs = skeleton(kind, seed + 5, 256, top + 4, 62 if kind != "oak" else 54, 9 if kind != "oak" else 11, 3)
    draw_skeleton(cv, kind, segs)
    mass(cv, kind, rng, cvx, cvy, rx * 0.8, ry * 0.8, shade(LEAF[kind], -0.32), lumps=6)
    size = {"oak": 40, "chestnut": 60, "maple": 36}[kind]
    n = {"oak": 130, "chestnut": 80, "maple": 120}[kind]
    crown_leaves(cv, kind, rng, cvx, cvy, rx, ry, n, size, red=0.08 if kind == "maple" else 0)
    return cv.done()


def grown(kind, seed=3):
    cv = Cv()
    rng = random.Random(seed)
    spec = {
        "oak": dict(c=(256, 206, 172, 134), tw=(46, 22), top=352, curve=3, size=50, n=420, depth=4, sk=(72, 16)),
        "chestnut": dict(c=(256, 196, 140, 150), tw=(36, 17), top=346, curve=-4, size=64, n=360, depth=4, sk=(78, 13)),
        "maple": dict(c=(256, 200, 130, 152), tw=(32, 15), top=348, curve=3, size=46, n=420, depth=4, sk=(76, 12)),
    }[kind]
    cx, cy, rx, ry = spec["c"]
    trunk(cv, kind, 256, 458, 256, spec["top"], spec["tw"][0], spec["tw"][1], spec["curve"])
    segs = skeleton(kind, seed + 9, 256, spec["top"] + 6, spec["sk"][0], spec["sk"][1], spec["depth"])
    draw_skeleton(cv, kind, segs)
    mass(cv, kind, rng, cx, cy, rx * 0.97, ry * 0.97, shade(LEAF[kind], -0.38), lumps=16)
    shape = None
    if kind == "maple":
        shape = lambda a: -0.16 * max(0, -math.sin(a) * 0) + (0.08 if math.sin(a) < -0.6 else 0) - (0.1 if abs(math.cos(a)) > 0.9 else 0)
    leaves = crown_leaves(cv, kind, rng, cx, cy, rx, ry, spec["n"], spec["size"], red=0.22 if kind == "maple" else 0, shape_fn=shape)
    # kind marks
    if kind == "chestnut":
        for hx, hy in [(206, 225), (300, 250), (332, 205), (246, 278), (180, 262), (278, 150)]:
            husk(cv, hx, hy, 7)
    if kind == "oak":
        for hx, hy in [(196, 242), (320, 232), (262, 280), (350, 192)]:
            acorn(cv, hx, hy)
    return cv.done()


def stump(kind, seed=4):
    cv = Cv()
    rng = random.Random(seed)
    col, dark = bark_palette(kind)
    edge = mix(dark, INK, 0.4)
    cx, cy = 256, 372
    rx, ry, h = {"oak": (92, 34, 48), "chestnut": (74, 28, 46), "maple": (66, 25, 44)}[kind]
    face = {"oak": (232, 196, 140), "chestnut": (238, 204, 150), "maple": (246, 226, 184)}[kind]
    # roots / chips on the ground
    cv.ellipse(cx, cy + h + 4, rx + 6, ry * 0.55, (58, 44, 22, 70))
    for dx, dy in [(-rx - 8, h + 8), (rx + 6, h + 6), (-rx + 14, h + 14)]:
        cv.poly([(cx + dx, cy + dy), (cx + dx + 9, cy + dy - 3), (cx + dx + 12, cy + dy + 2), (cx + dx + 3, cy + dy + 4)], shade(face, -0.08), edge, ow=0.8)
    # barrel
    top = cy
    body = [(cx - rx, top)]
    for i in range(0, 41):
        a = math.pi * i / 40
        body.append((cx - rx * math.cos(a), top + h + ry * math.sin(a)))
    body.append((cx + rx, top))
    cv.poly(body, col, edge, ow=1.4)
    # bark furrows follow the cylinder
    for k in range(-9, 10):
        f = k / 9.5
        x = cx + rx * f
        ytop = top + ry * math.sqrt(max(0, 1 - f * f)) * 0.9
        ybot = top + h + ry * math.sqrt(max(0, 1 - f * f)) + rng.uniform(-3, 2)
        c = dark if k % 2 == 0 else shade(col, 0.08)
        cv.line([(x, ytop + 8), (x + rng.uniform(-2, 2), (ytop + ybot) / 2), (x, ybot)], c, 1.6 if kind != "maple" else 1.1)
    # root flare at the bottom
    for sx in (-1, 1):
        cv.poly([(cx + sx * (rx - 4), top + h + ry * 0.35), (cx + sx * (rx + 16), top + h + ry * 0.9),
                 (cx + sx * (rx - 22), top + h + ry * 1.1)], col, edge, ow=1.0)
    # cut face + rings
    cv.ellipse(cx, cy, rx, ry, face, edge, ow=1.4)
    rings = {"oak": 9, "chestnut": 6, "maple": 7}[kind]
    for i in range(1, rings + 1):
        f = i / (rings + 0.6)
        cv.ellipse(cx + rng.uniform(-2, 2), cy + rng.uniform(-1, 1), rx * f, ry * f, None, mix(face, (150, 100, 56), 0.5), ow=0.8)
    cv.ellipse(cx + 3, cy, 3, 1.6, mix(face, (120, 80, 44), 0.6))
    if kind == "oak":                      # radial checks in a broad oak stump
        for a in (0.4, 2.2, 3.7, 5.3):
            cv.line([(cx + math.cos(a) * rx * 0.12, cy + math.sin(a) * ry * 0.12), (cx + math.cos(a) * rx * 0.86, cy + math.sin(a) * ry * 0.86)], mix(face, (110, 70, 40), 0.65), 1.0)
    if kind == "maple":                    # a thin sapwood band
        cv.ellipse(cx, cy, rx * 0.97, ry * 0.97, None, (252, 238, 205), ow=2.4)
    if kind == "chestnut":                 # a single new shoot hint
        cv.line([(cx + rx * 0.7, cy + h * 0.6), (cx + rx * 0.9, cy + h * 0.1)], (96, 128, 48), 2.0)
        draw_leaf(cv, "chestnut", cx + rx * 0.9, cy + h * 0.1 + 2, -0.6, 40, (124, 164, 56))
    return cv.done()


# ------------------------------------------------------------------ snow twins
def snow_cap(cv, cx, cy, rx, ry, thick):
    cv.ellipse(cx, cy - 2, rx * 1.02, ry * 1.02, (252, 252, 255), (206, 218, 236), ow=1.2)
    cv.poly([(cx - rx, cy), (cx - rx * 0.6, cy + thick), (cx - rx * 0.1, cy + thick * 0.4), (cx + rx * 0.4, cy + thick * 1.1), (cx + rx, cy)], (252, 252, 255), (206, 218, 236), ow=1.0)


def snow_base(cv, cx, y, rx):
    cv.ellipse(cx, y, rx, rx * 0.2, (252, 252, 255), (210, 222, 238), ow=1.0)
    cv.ellipse(cx - rx * 0.2, y - 3, rx * 0.55, rx * 0.12, (255, 255, 255))


def sapling_snow(kind, seed=1):
    cv = Cv()
    rng = random.Random(seed)
    top, w0, w1, curve = {"oak": (285, 9, 5, 5), "chestnut": (205, 6, 3.4, -6), "maple": (225, 6, 3.4, 4)}[kind]
    pts = trunk(cv, kind, 256, 458, 256, top, w0, w1, curve)
    # two clinging dead leaves, like the existing winter sapling
    sizes = {"oak": 44, "chestnut": 74, "maple": 40}[kind]
    for i, (t, side) in enumerate(((0.9, -1), (0.72, 1))):
        px, py, _ = pts[int(t * (len(pts) - 1))]
        ang = (0 if side > 0 else math.pi) + math.radians(-42 if side > 0 else 42)
        draw_leaf(cv, kind, px, py, ang, sizes * (1 - i * 0.15), DEAD[i], veins=True)
    # snow on nodes and the tip
    for t in (0.2, 0.45, 0.62):
        px, py, pw = pts[int(t * (len(pts) - 1))]
        cv.ellipse(px, py - 1, pw * 0.9 + 1.5, 2.2, (252, 252, 255))
    tx, ty, tw = pts[-1]
    cv.ellipse(tx, ty - 1, tw * 0.9 + 1.5, 2.6, (252, 252, 255))
    snow_base(cv, 256, 460, 20)
    return cv.done()


def bare_tree(kind, stage, seed):
    cv = Cv()
    rng = random.Random(seed)
    if stage == "young":
        base = {"oak": (22, 10, 3.0), "chestnut": (17, 7, -3.0), "maple": (17, 7, 2.0)}[kind]
        top = {"oak": 360, "chestnut": 345, "maple": 350}[kind]
        trunk(cv, kind, 256, 458, 256, top, base[0], base[1], base[2])
        segs = skeleton(kind, seed + 5, 256, top + 4, 62 if kind != "oak" else 54, 9 if kind != "oak" else 11, 5)
        base_w = 28
    else:
        spec = {"oak": (352, 46, 22, 3, (72, 16)), "chestnut": (346, 36, 17, -4, (78, 13)), "maple": (348, 32, 15, 3, (76, 12))}[kind]
        trunk(cv, kind, 256, 458, 256, spec[0], spec[1], spec[2], spec[3])
        segs = skeleton(kind, seed + 9, 256, spec[0] + 6, spec[4][0], spec[4][1], 5)
        base_w = 52
    draw_skeleton(cv, kind, segs, snow=True)
    # fine twigs at the tips (maples show a lot of them, oaks keep a few brown leaves)
    tips = [s for s in segs if s[6] == max(t[6] for t in segs)]
    for x, y, x2, y2, w0, w1, d in tips:
        a = math.atan2(y2 - y, x2 - x)
        for k in range(4 if kind == "maple" else 3):
            aa = a + math.radians(rng.uniform(-50, 50))
            ln = rng.uniform(12, 24)
            cv.line([(x2, y2), (x2 + math.cos(aa) * ln, y2 + math.sin(aa) * ln)], bark_palette(kind)[1], 1.1)
    if kind == "oak":
        for x, y, x2, y2, w0, w1, d in rng.sample(tips, min(len(tips), 5 if stage == "grown" else 2)):
            draw_leaf(cv, "oak", x2, y2, rng.uniform(1.0, 2.4), 24, DEAD[rng.randrange(3)], veins=False)
    if kind == "chestnut" and stage == "grown":
        for x, y, x2, y2, w0, w1, d in rng.sample(tips, 2):
            cv.ellipse(x2, y2 + 6, 5, 5, (150, 130, 70), (110, 90, 40), ow=0.9)
    snow_base(cv, 256, 460, base_w)
    return cv.done()


def stump_snow(kind, seed=4):
    cv = Cv()
    rng = random.Random(seed)
    col, dark = bark_palette(kind)
    edge = mix(dark, INK, 0.4)
    cx, cy = 256, 372
    rx, ry, h = {"oak": (92, 34, 48), "chestnut": (74, 28, 46), "maple": (66, 25, 44)}[kind]
    body = [(cx - rx, cy)]
    for i in range(0, 41):
        a = math.pi * i / 40
        body.append((cx - rx * math.cos(a), cy + h + ry * math.sin(a)))
    body.append((cx + rx, cy))
    cv.poly(body, col, edge, ow=1.4)
    for k in range(-9, 10):
        f = k / 9.5
        x = cx + rx * f
        ytop = cy + ry * math.sqrt(max(0, 1 - f * f)) * 0.9
        ybot = cy + h + ry * math.sqrt(max(0, 1 - f * f))
        cv.line([(x, ytop + 8), (x, ybot)], dark if k % 2 == 0 else shade(col, 0.08), 1.5)
    snow_cap(cv, cx, cy, rx, ry, 12)
    snow_base(cv, cx, cy + h + ry * 0.9, rx + 14)
    return cv.done()


KINDS = ("chestnut", "oak", "maple")
STAGES = ("sapling", "young", "grown", "stump")


def make(kind, stage, snow):
    seed = {"chestnut": 11, "oak": 22, "maple": 33}[kind]
    if not snow:
        return {"sapling": sapling, "young": young, "grown": grown, "stump": stump}[stage](kind, seed)
    if stage == "sapling":
        return sapling_snow(kind, seed)
    if stage == "stump":
        return stump_snow(kind, seed)
    return bare_tree(kind, stage, seed)


def sheet(images, path):
    cell = 256
    pad_top = 22
    cols = 8
    rows = 3
    grass = Image.open(GRASS).convert("RGBA").resize((cell, cell), Image.LANCZOS)
    snowy = Image.open(GRASS_SNOW).convert("RGBA").resize((cell, cell), Image.LANCZOS)
    sh = Image.new("RGB", (cols * cell, rows * (cell + pad_top)), (30, 26, 20))
    d = ImageDraw.Draw(sh)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
    except Exception:
        font = ImageFont.load_default()
    for r, kind in enumerate(KINDS):
        for i, (stage, snow) in enumerate([(s, sn) for sn in (False, True) for s in STAGES]):
            img = images[(kind, stage, snow)].resize((cell, cell), Image.LANCZOS)
            bg = (snowy if snow else grass).copy()
            bg.alpha_composite(img)
            x, y = i * cell, r * (cell + pad_top)
            sh.paste(bg.convert("RGB"), (x, y + pad_top))
            label = f"{kind} {stage}" + (" snow" if snow else "")
            d.text((x + 6, y + 3), label, fill=(240, 230, 200), font=font)
    sh.save(path)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    only = os.environ.get("ONLY")
    imgs = {}
    for kind in KINDS:
        for snow in (False, True):
            for stage in STAGES:
                if only and only not in f"{kind}_{stage}":
                    pass
                im = make(kind, stage, snow)
                imgs[(kind, stage, snow)] = im
                name = f"tree_{kind}_{stage}" + ("_snow" if snow else "")
                im.save(os.path.join(OUT, name + ".png"))
    sheet(imgs, os.path.join(OUT, "sheet.png"))
    print("ok", len(imgs))


# ------------------------------------------------------------------ harvestable chestnut (fallen nuts)
def fallen_chestnut_draw(img, cx, cy, s=6, flip=False):
    """A tiny glossy chestnut on an existing RGBA image (any size)."""
    d = ImageDraw.Draw(img, "RGBA")
    f = -1 if flip else 1
    nut, ink = (138, 78, 40), (90, 50, 24)
    pale, shine = (226, 198, 150), (196, 140, 90)
    d.ellipse([cx - s, cy - s * 0.85, cx + s, cy + s * 0.95], fill=nut + (255,), outline=ink + (255,), width=1)
    tip = [(cx, cy - s * 1.2), (cx + s * 0.4 * f, cy - s * 0.45), (cx - s * 0.22 * f, cy - s * 0.45)]
    d.polygon(tip, fill=nut + (255,))
    d.line([tip[0], (cx, cy - s * 1.4)], fill=ink + (255,), width=1)
    hx, hy = cx - s * 0.08 * f, cy + s * 0.42
    d.ellipse([hx - s * 0.42, hy - s * 0.26, hx + s * 0.42, hy + s * 0.26], fill=pale + (255,), outline=ink + (220,), width=1)
    d.ellipse([cx - s * 0.5 * f - s * 0.22, cy - s * 0.3, cx - s * 0.5 * f + s * 0.22, cy + s * 0.12], fill=shine + (150,))


def add_fallen_nuts(img, snow=False):
    """Paint three fallen chestnuts at the base of a 256px classic grown chestnut."""
    # Positions are for the shipped 256x256 classic trees.
    if snow:
        spots = [(100, 232, 5.5, False), (122, 235, 5, True), (152, 232, 5.5, True)]
    else:
        spots = [(98, 230, 5.5, False), (118, 234, 5, True), (154, 229, 5.5, True)]
    out = img.convert("RGBA").copy()
    for x, y, s, fl in spots:
        fallen_chestnut_draw(out, x, y, s=s, flip=fl)
    return out
