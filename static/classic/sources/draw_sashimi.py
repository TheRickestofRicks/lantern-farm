"""Lantern Farm classic sashimi icon, drawn in code (PIL only, no image models).

A wooden plate (same plate as the grilled fish), five fanned slices of pale
pink fish, a small mound of shredded radish, a dab of wasabi and a lemon wedge.
Drawn at 4x, reduced to 256x256 with Lanczos.
Run (from static/classic/sources): python3 draw_sashimi.py -> ../fishing/sashimi.png
Reuses the Cv helper and ink colour from draw_fishing.py / draw_trees.py.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import draw_fishing as df  # noqa: E402
from draw_trees import INK  # noqa: E402

df.OUT = os.path.join(HERE, "..", "fishing")


def sashimi():
    c = df.Cv()
    c.ell(128, 150, 112, 64, (150, 104, 60, 255), INK + (255,), 2)
    c.ell(128, 146, 96, 52, (186, 140, 88, 255))
    # five slices, fanned from left to right, each a rounded slab with a red edge
    for i in range(5):
        x = 62 + i * 20
        y = 148 - i * 4
        pts = [(x, y + 20), (x + 10, y - 20), (x + 30, y - 22), (x + 24, y + 16), (x + 12, y + 24)]
        c.poly(pts, (246, 176, 168, 255), INK + (255,), 1.6)
        c.poly([(x + 10, y - 20), (x + 30, y - 22), (x + 28, y - 12), (x + 11, y - 10)], (226, 108, 110, 255))
        c.line([(x + 8, y + 6), (x + 22, y + 2)], (255, 226, 218, 255), 2)
    # shredded radish
    for k in range(9):
        c.line([(176 + k * 2, 112), (186 + k * 2 - (k % 3) * 3, 132 + (k % 4) * 2)], (246, 242, 226, 255), 2.2)
    # wasabi
    c.ell(196, 154, 9, 7, (130, 176, 74, 255), INK + (255,), 1.2)
    # lemon wedge
    c.poly([(150, 176), (190, 166), (184, 186)], (246, 214, 70, 255), INK + (255,), 1.4)
    c.line([(156, 176), (182, 172)], (252, 240, 170, 255), 2)
    c.save("sashimi")


if __name__ == "__main__":
    sashimi()
