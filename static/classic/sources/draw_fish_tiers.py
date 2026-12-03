"""Lantern Farm classic fish-tier dish sprites, drawn in code (PIL only, no image models).

One sprite per fish tier for each of the three dishes (sashimi, grilled fish,
chowder), nine in all. The tiers read at a glance:
  small    tiny silvery whole fish, thin pale slices, a thin pale broth with little fish
  protein  a plain tan-white fillet, plain white slices, a creamy white chowder
  fatty    a rich pink-orange marbled fillet, vivid pink slices, an orange chowder with pink chunks
Drawn at 4x, reduced to 256x256 with Lanczos.
Run (from static/classic/sources): python3 draw_fish_tiers.py -> ../fishing/<id>.png
Reuses the Cv helper and the fish shape from draw_fishing.py and the ink colour from draw_trees.py.
"""
import math
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import draw_fishing as df  # noqa: E402
from draw_trees import INK  # noqa: E402

df.OUT = os.path.join(HERE, "..", "fishing")
I = INK + (255,)


def plate(c):
    # The same wooden plate as the grilled fish and the sashimi.
    c.ell(128, 150, 112, 64, (150, 104, 60, 255), I, 2)
    c.ell(128, 146, 96, 52, (186, 140, 88, 255))


def lemon(c, x=176, y=168):
    c.poly([(x, y), (x + 36, y - 18), (x + 30, y + 10)], (246, 214, 70, 255), I, 1.4)
    c.line([(x + 6, y - 2), (x + 30, y - 12)], (252, 240, 170, 255), 2)


def herb(c, x, y, col=(80, 140, 60, 255)):
    c.line([(x, y), (x + 26, y - 10)], col, 2)
    for k in range(4):
        c.ell(x + 6 + k * 6, y - 3 - k * 2.4, 4, 2.4, col)


def small_fish(c, cx, cy, scale, body, belly):
    f = df.fish("tiny", body, belly, (90, 100, 110), "scales", 80, 32, save=False)
    side = int(df.SZ * df.S * scale)
    im = f.img.resize((side, side), Image.LANCZOS)
    c.img.alpha_composite(im, (int((cx - df.SZ * scale / 2) * df.S), int((cy - df.SZ * scale / 2) * df.S)))


def grilled_small_fish():
    c = df.Cv()
    plate(c)
    for k, (x, y) in enumerate(((118, 106), (126, 128), (134, 150))):
        small_fish(c, x, y, 0.56, (150, 150, 140), (214, 208, 190))
        for i in range(4):
            c.line([(x - 16 + i * 11, y - 7), (x - 11 + i * 11, y + 9)], (78, 50, 28, 200), 2.4)
    lemon(c, 176, 170)
    herb(c, 70, 176)
    c.save("grilled_small_fish")


def grilled_protein_fish():
    c = df.Cv()
    plate(c)
    pts = [(58, 150), (84, 104), (178, 96), (196, 132), (176, 168), (92, 176)]
    c.poly(pts, (232, 206, 156, 255), I, 2)
    c.poly([(66, 148), (86, 112), (176, 106), (190, 132), (172, 160), (94, 166)], (246, 228, 188, 255))
    for i in range(5):
        x = 92 + i * 18
        c.line([(x, 112), (x - 10, 160)], (110, 66, 32, 220), 5)
    c.line([(70, 156), (172, 166)], (200, 160, 100, 255), 2)
    lemon(c, 176, 172)
    herb(c, 66, 182)
    c.save("grilled_protein_fish")


def grilled_fatty_fish():
    c = df.Cv()
    plate(c)
    pts = [(58, 150), (84, 104), (178, 96), (196, 132), (176, 168), (92, 176)]
    c.poly(pts, (226, 118, 74, 255), I, 2)
    c.poly([(66, 148), (86, 112), (176, 106), (190, 132), (172, 160), (94, 166)], (248, 150, 96, 255))
    for i in range(6):
        y = 120 + i * 8
        c.line([(84 + i * 3, y), (176 - i * 2, y + 6)], (254, 214, 180, 255), 2.2)
    for i in range(5):
        x = 94 + i * 18
        c.line([(x, 110), (x - 9, 150)], (140, 60, 28, 190), 4.5)
    c.line([(70, 158), (172, 168)], (150, 70, 36, 255), 3)
    lemon(c, 176, 172)
    herb(c, 66, 182, (60, 120, 70, 255))
    c.save("grilled_fatty_fish")


def bowl(c, broth, rim, spoon=True):
    if spoon:
        c.line([(150, 120), (206, 50)], I, 12)
        c.line([(150, 120), (206, 50)], (176, 126, 74, 255), 8)
    c.poly([(40, 128), (216, 128), (196, 196), (164, 216), (92, 216), (60, 196)], (222, 206, 176, 255), I, 2)
    c.ell(128, 128, 88, 28, (236, 226, 200, 255), I, 2)
    c.ell(128, 130, 78, 21, broth)


def spoon_bowl(c):
    c.line([(140, 128), (156, 112)], (176, 126, 74, 255), 8)
    c.ell(140, 130, 10, 5, (170, 120, 70, 255))


def potatoes(c, spots):
    for x, y in spots:
        c.poly([(x - 5, y - 4), (x + 5, y - 4), (x + 5, y + 4), (x - 5, y + 4)], (236, 200, 110, 255))


def chowder_small_fish():
    c = df.Cv()
    bowl(c, (226, 224, 190, 255), None)
    for x, y, a in ((96, 126, 0), (122, 134, 1), (146, 124, 0), (166, 134, 1), (110, 120, 1), (134, 140, 0)):
        c.ell(x, y, 12, 4.6, (196, 198, 198, 255), (110, 114, 120, 255), 1.2)
        d = -1 if a else 1
        c.poly([(x + d * 11, y), (x + d * 19, y - 5), (x + d * 19, y + 5)], (170, 174, 176, 255))
        c.ell(x - d * 5, y - 1, 1, 1, (30, 30, 30, 255))
    potatoes(c, ((84, 132), (156, 140), (118, 118)))
    for x, y in ((94, 120), (130, 130), (150, 126), (168, 130)):
        c.ell(x, y, 2.6, 2, (80, 140, 60, 255))
    spoon_bowl(c)
    c.save("small_fish_chowder")


def chowder_protein_fish():
    c = df.Cv()
    bowl(c, (240, 228, 180, 255), None)
    for x, y in ((100, 126), (140, 122), (122, 136), (162, 134)):
        c.ell(x, y, 11, 6, (250, 246, 236, 255), (200, 186, 160, 255), 1)
    potatoes(c, ((84, 132), (152, 138), (116, 120), (172, 124)))
    for x, y in ((94, 120), (130, 130), (150, 126), (110, 138), (168, 130)):
        c.ell(x, y, 2.6, 2, (80, 140, 60, 255))
    spoon_bowl(c)
    c.save("protein_fish_chowder")


def chowder_fatty_fish():
    c = df.Cv()
    bowl(c, (246, 190, 100, 255), None)
    c.ell(112, 120, 20, 3, (255, 224, 150, 200))
    for x, y in ((100, 126), (140, 122), (122, 136), (162, 134)):
        c.ell(x, y, 12, 7, (250, 140, 96, 255), (190, 90, 60, 255), 1.2)
        c.line([(x - 6, y - 1), (x + 6, y - 1)], (254, 212, 180, 255), 1.4)
    potatoes(c, ((84, 132), (152, 138), (116, 120), (172, 124)))
    for x, y in ((94, 120), (130, 130), (150, 126), (110, 138), (168, 130)):
        c.ell(x, y, 2.6, 2, (60, 120, 70, 255))
    spoon_bowl(c)
    c.save("fatty_fish_chowder")


def slices(c, n, base, edge, shine, thin=False):
    for i in range(n):
        step = 14 if thin else 20
        x = 62 + i * step
        y = 148 - i * (3 if thin else 4)
        w = 20 if thin else 30
        pts = [(x, y + 20), (x + 10, y - 20), (x + w, y - 22), (x + w - 6, y + 16), (x + 12, y + 24)]
        c.poly(pts, base, I, 1.6)
        c.poly([(x + 10, y - 20), (x + w, y - 22), (x + w - 2, y - 12), (x + 11, y - 10)], edge)
        c.line([(x + 8, y + 6), (x + w - 8, y + 2)], shine, 2)


def extras(c, radish):
    for k in range(9):
        c.line([(176 + k * 2, 112), (186 + k * 2 - (k % 3) * 3, 132 + (k % 4) * 2)], radish, 2.2)
    c.ell(196, 154, 9, 7, (130, 176, 74, 255), I, 1.2)
    lemon(c, 150, 178)


def sashimi_small():
    c = df.Cv()
    plate(c)
    slices(c, 7, (236, 238, 232, 255), (170, 178, 186, 255), (255, 255, 255, 255), thin=True)
    extras(c, (246, 242, 226, 255))
    c.save("small_fish_sashimi")


def sashimi_protein():
    c = df.Cv()
    plate(c)
    slices(c, 5, (246, 176, 168, 255), (226, 108, 110, 255), (255, 226, 218, 255))
    extras(c, (246, 242, 226, 255))
    c.save("protein_fish_sashimi")


def sashimi_fatty():
    c = df.Cv()
    plate(c)
    slices(c, 5, (250, 138, 104, 255), (222, 70, 60, 255), (255, 214, 190, 255))
    for i in range(5):
        x = 62 + i * 20
        y = 148 - i * 4
        for k in range(3):
            c.line([(x + 6, y - 8 + k * 9), (x + 22, y - 12 + k * 9)], (255, 224, 206, 255), 1.6)
    extras(c, (250, 214, 210, 255))
    c.save("fatty_fish_sashimi")


if __name__ == "__main__":
    for fn in (grilled_small_fish, grilled_protein_fish, grilled_fatty_fish,
               chowder_small_fish, chowder_protein_fish, chowder_fatty_fish,
               sashimi_small, sashimi_protein, sashimi_fatty):
        fn()
    print("wrote 9 sprites to", os.path.abspath(df.OUT))
