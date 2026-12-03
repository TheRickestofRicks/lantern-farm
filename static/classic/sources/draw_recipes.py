"""Lantern Farm classic sprites for the six dishes of the recipe gaps pass (2026-12-03),
drawn in code (PIL only, no image models):
  garden_soup         a cream bowl of milky soup with carrot coins, peas, a bean and a potato cube
  rhubarb_jam         a glass jar of rosy jam with a cloth lid and a rhubarb stalk
  asparagus_and_peas  a wooden plate of asparagus spears, peas and a pat of butter
  succotash           an iron skillet of corn kernels, beans and onion
  creamed_spinach     a bowl of thick green creamed spinach with a swirl of cream
  three_sisters       a wooden plate with an ear of corn, green beans and a pumpkin wedge
Drawn at 4x, reduced to 256x256 with Lanczos, in the same ink-outlined style as the fishing dishes.
Run (from static/classic/sources): python3 draw_recipes.py -> ../food/<id>.png
Reuses the Cv helper from draw_fishing.py and the ink colour from draw_trees.py.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import draw_fishing as df  # noqa: E402
from draw_trees import INK  # noqa: E402

df.OUT = os.path.join(HERE, "..", "food")
I = INK + (255,)


def bowl(c, broth, rim=(236, 226, 200, 255), body=(222, 206, 176, 255), spoon=True):
    if spoon:
        c.line([(150, 120), (206, 50)], I, 12)
        c.line([(150, 120), (206, 50)], (176, 126, 74, 255), 8)
    c.poly([(40, 128), (216, 128), (196, 196), (164, 216), (92, 216), (60, 196)], body, I, 2)
    c.ell(128, 128, 88, 28, rim, I, 2)
    c.ell(128, 130, 78, 21, broth)


def spoon_bowl(c):
    c.line([(140, 128), (156, 112)], (176, 126, 74, 255), 8)
    c.ell(140, 130, 10, 5, (170, 120, 70, 255))


def plate(c):
    c.ell(128, 150, 112, 64, (150, 104, 60, 255), I, 2)
    c.ell(128, 146, 96, 52, (186, 140, 88, 255))


def garden_soup():
    c = df.Cv()
    bowl(c, (232, 224, 176, 255))
    c.ell(112, 120, 24, 3, (250, 244, 214, 200))
    for x, y in ((92, 128), (122, 138), (150, 126), (170, 134)):  # carrot coins
        c.ell(x, y, 8, 4.4, (238, 142, 50, 255), (170, 90, 30, 255), 1.1)
        c.ell(x, y, 3, 1.6, (252, 190, 110, 255))
    for x, y in ((104, 124), (134, 124), (160, 140), (110, 138), (142, 136), (176, 124)):  # peas
        c.ell(x, y, 3.8, 3.4, (112, 170, 70, 255), (60, 110, 40, 255), 1)
    c.line([(96, 140), (116, 134)], (96, 154, 60, 255), 3.4)  # a bean
    for x, y in ((84, 124), (128, 130), (164, 128)):  # potato cubes
        c.poly([(x - 5, y - 4), (x + 5, y - 4), (x + 5, y + 4), (x - 5, y + 4)], (236, 206, 120, 255), (190, 150, 80, 255), 1)
    for x, y in ((100, 132), (150, 122), (126, 140)):  # green flecks
        c.ell(x, y, 2.4, 1.6, (70, 130, 60, 255))
    spoon_bowl(c)
    c.save("garden_soup")


def rhubarb_jam():
    c = df.Cv()
    # a rhubarb stalk lying in front
    c.line([(40, 214), (150, 196)], I, 22)
    c.line([(40, 214), (150, 196)], (206, 70, 84, 255), 17)
    c.line([(44, 210), (148, 192)], (232, 124, 130, 255), 4)
    c.poly([(150, 196), (176, 178), (202, 190), (192, 214), (162, 216)], (86, 140, 62, 255), I, 1.6)
    c.line([(158, 200), (190, 196)], (120, 176, 90, 255), 2)
    # the jar
    c.poly([(70, 90), (186, 90), (196, 120), (196, 190), (176, 208), (80, 208), (60, 190), (60, 120)], (210, 226, 232, 200), I, 2.4)
    c.poly([(74, 120), (182, 120), (190, 124), (190, 188), (172, 202), (84, 202), (68, 188), (68, 124)], (196, 52, 88, 255))
    c.poly([(80, 126), (176, 126), (182, 140), (74, 140)], (224, 100, 124, 255))
    for x, y in ((92, 160), (130, 172), (160, 152), (110, 184)):  # jam bubbles / bits
        c.ell(x, y, 5, 3.6, (236, 120, 138, 255))
    c.line([(76, 100), (74, 190)], (255, 255, 255, 150), 3)  # glass shine
    # a label
    c.poly([(94, 150), (162, 150), (162, 182), (94, 182)], (246, 236, 208, 255), I, 1.4)
    c.ell(128, 166, 12, 8, (206, 70, 84, 255))
    c.line([(128, 158), (128, 150)], (86, 140, 62, 255), 3)
    # cloth lid with twine
    c.poly([(58, 72), (198, 72), (208, 104), (176, 96), (128, 102), (80, 96), (48, 104)], (236, 212, 214, 255), I, 2)
    for k in range(6):
        c.ell(70 + k * 24, 82 + (k % 2) * 4, 5, 4, (214, 90, 110, 255))
    c.line([(66, 96), (190, 96)], (176, 130, 74, 255), 3)
    c.save("rhubarb_jam")


def asparagus_and_peas():
    c = df.Cv()
    plate(c)
    spears = ((70, 150, 0), (84, 138, 8), (96, 128, 14), (108, 122, 20), (120, 118, 26))
    for i, (x, y, a) in enumerate(spears):
        x0, y0 = 58 + i * 5, 176 - i * 8
        x1, y1 = 150 + i * 4, 96 + i * 17
        c.line([(x0, y0), (x1, y1)], I, 11)
        c.line([(x0, y0), (x1, y1)], (110, 160, 66, 255), 8)
        c.line([(x0 + 4, y0 - 2), (x1 - 8, y1 + 1)], (150, 196, 100, 255), 2)
        tip = (x1 + 5, y1 - 1)
        c.ell(tip[0], tip[1], 8, 5, (84, 112, 70, 255), I, 1.2)
        c.ell(tip[0] + 2, tip[1] - 1, 4, 2.4, (130, 96, 130, 255))
    for x, y in ((150, 150), (162, 160), (172, 146), (182, 158), (166, 172), (190, 170), (176, 134)):  # peas
        c.ell(x, y, 6.4, 6, (120, 176, 76, 255), (60, 110, 40, 255), 1.3)
        c.ell(x - 2, y - 2, 2, 1.6, (190, 226, 140, 255))
    c.poly([(96, 176), (126, 168), (134, 182), (104, 190)], (252, 226, 120, 255), (190, 150, 60, 255), 1.4)  # butter
    c.line([(100, 178), (126, 172)], (255, 244, 190, 255), 2)
    c.save("asparagus_and_peas")


def succotash():
    c = df.Cv()
    # the skillet handle and pan
    c.line([(186, 168), (244, 206)], I, 20)
    c.line([(186, 168), (244, 206)], (70, 64, 62, 255), 14)
    c.ell(128, 140, 112, 68, I)
    c.ell(128, 138, 106, 62, (74, 68, 66, 255))
    c.ell(128, 138, 92, 50, (150, 106, 56, 255))  # fond
    # onion bits
    for x, y in ((84, 130), (110, 156), (150, 118), (176, 146), (128, 128)):
        c.arc(x, y, 9, 6, 20, 330, (236, 226, 190, 255), 3.2)
    # beans
    for x, y, d in ((96, 140, 1), (130, 150, -1), (164, 130, 1), (116, 114, -1), (150, 160, 1)):
        c.line([(x - 9 * d, y + 3), (x + 9 * d, y - 3)], (84, 142, 54, 255), 5)
        c.line([(x - 9 * d, y + 3), (x + 9 * d, y - 3)], (130, 188, 90, 255), 1.6)
    # corn kernels
    for i in range(46):
        a = i * 2.399
        r = 12 + (i * 29 % 62)
        x = 128 + math.cos(a) * r * 1.2
        y = 140 + math.sin(a) * r * 0.62
        c.ell(x, y, 4.2, 3.6, (250, 206, 70, 255), (200, 150, 30, 255), 0.9)
    c.save("succotash")


def creamed_spinach():
    c = df.Cv()
    bowl(c, (104, 148, 76, 255), (240, 232, 208, 255), (214, 196, 160, 255))
    for x, y, rx in ((100, 128, 12), (130, 138, 16), (158, 126, 12), (118, 120, 9), (172, 138, 10)):
        c.ell(x, y, rx, rx * 0.42, (78, 124, 56, 255))
    c.arc(128, 130, 36, 12, 200, 340, (252, 248, 232, 255), 4)  # the swirl of cream
    c.arc(128, 130, 22, 7, 20, 200, (252, 248, 232, 255), 3)
    c.ell(128, 130, 5, 2.6, (252, 248, 232, 255))
    for x, y in ((92, 136), (146, 144), (164, 132), (108, 142)):
        c.ell(x, y, 3, 1.6, (160, 196, 110, 255))
    spoon_bowl(c)
    c.save("creamed_spinach")


def three_sisters():
    c = df.Cv()
    plate(c)
    # a pumpkin wedge (the squash)
    c.poly([(140, 170), (182, 108), (214, 130), (206, 170), (176, 186)], (232, 138, 40, 255), I, 2)
    c.poly([(148, 166), (182, 116), (204, 134), (198, 166), (176, 178)], (248, 176, 70, 255))
    for k in range(3):
        c.line([(160 + k * 14, 160 - k * 10), (178 + k * 8, 124 + k * 4)], (220, 116, 32, 255), 2.4)
    c.line([(142, 172), (176, 188), (206, 170)], (96, 120, 52, 255), 5)  # the rind
    # an ear of corn with its husk
    c.poly([(40, 148), (118, 98), (136, 122), (60, 172)], (250, 206, 70, 255), I, 2)
    ax, ay, bx, by = 56, 156, 120, 114  # the cob's axis
    px, py = 0.55, 0.84  # across the cob
    for i in range(8):
        t = i / 7
        for j in (-1, 0, 1):
            x = ax + (bx - ax) * t + j * 7 * px
            y = ay + (by - ay) * t + j * 7 * py
            c.ell(x, y, 3.4, 3.0, (232, 160, 30, 255), (200, 130, 20, 255), 0.8)
    c.poly([(44, 150), (30, 170), (56, 182), (74, 168), (60, 170)], (126, 170, 80, 255), I, 1.6)
    c.poly([(60, 170), (84, 188), (110, 172), (86, 160)], (150, 190, 100, 255), I, 1.6)
    # green beans
    for k, (x, y) in enumerate(((94, 176), (106, 188), (122, 180))):
        c.line([(x - 22, y - 4), (x + 22, y + 6 - k * 2)], I, 9)
        c.line([(x - 22, y - 4), (x + 22, y + 6 - k * 2)], (96, 164, 64, 255), 6)
        c.line([(x - 18, y - 5), (x + 16, y + 3 - k * 2)], (150, 206, 110, 255), 1.6)
    c.save("three_sisters")


if __name__ == "__main__":
    garden_soup()
    rhubarb_jam()
    asparagus_and_peas()
    succotash()
    creamed_spinach()
    three_sisters()
