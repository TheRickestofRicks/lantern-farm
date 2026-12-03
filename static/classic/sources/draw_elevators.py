"""Lantern Farm Classic mine elevator sprites, drawn in code (PIL only, no image models).

Two top-down tiles in the flat Classic mine palette (the same browns as the
ladder and shaft overlays in sprites.py):

* mine_elevator_stop.png     a plank landing with safety rails around an open
                             shaft (the way down, with two guide rails in it)
                             and a wide open front gate so you can walk in.
* mine_elevator_platform.png  the final platform: the same rails, open front
                             gate, and landing, solid boards and no shaft.

Everything is laid out on the 160 unit grid the SVG overlays use, drawn at 4x
and reduced with Lanczos to 256x256 with a transparent background.
Run: python3 draw_elevators.py  -> ../mine/mine_elevator_stop.png and
../mine/mine_elevator_platform.png
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "mine")
SZ = 256
S = 4
K = SZ / 160.0  # 160 grid unit -> output pixels (before supersampling)

DARK = (26, 20, 16, 255)        # #1a1410 shaft dark
BEAM = (107, 74, 43, 255)       # #6b4a2b beams
PLANK = (138, 106, 68, 255)     # #8a6a44 planks
LIGHT = (196, 165, 116, 255)    # #c4a574 highlights
GOLD = (201, 162, 39, 255)      # #c9a227 hazard trim
SHADOW = (20, 14, 8, 70)


def _px(v):
    return v * K * S


def _rect(d, x0, y0, x1, y1, fill, outline=None, w=1.0):
    d.rectangle([_px(x0), _px(y0), _px(x1), _px(y1)], fill=fill,
                outline=outline, width=max(1, int(w * K * S)) if outline else 0)


def _line(d, x0, y0, x1, y1, fill, w):
    d.line([_px(x0), _px(y0), _px(x1), _px(y1)], fill=fill, width=max(1, int(w * K * S)))


def _landing(d):
    """Soft shadow, then the square plank landing with plank seams."""
    _rect(d, 20, 24, 144, 146, SHADOW)
    _rect(d, 18, 18, 142, 142, BEAM)
    _rect(d, 22, 22, 138, 138, PLANK)
    for y in range(30, 138, 14):
        _line(d, 22, y, 138, y, BEAM, 0.9)
    for x in range(32, 138, 24):
        _line(d, x, 22, x, 138, (118, 88, 56, 255), 0.6)


def _rails(d):
    """Safety rails on three sides and a wide open south gate you walk in through."""
    rail, cap = BEAM, LIGHT
    # north, west, east rails: dark bar with a light top edge
    for (x0, y0, x1, y1) in ((20, 20, 140, 20), (20, 20, 20, 140), (140, 20, 140, 140)):
        _line(d, x0, y0, x1, y1, rail, 5.0)
        _line(d, x0, y0, x1, y1, PLANK, 2.2)
    # short stubs on the south corners only — the front is an open walk-in gate
    for (x0, x1) in ((20, 36), (124, 140)):
        _line(d, x0, 140, x1, 140, rail, 5.0)
        _line(d, x0, 140, x1, 140, PLANK, 2.2)
    # corner posts and wide-set front gate posts (no rail across the opening)
    gate_w, gate_e = 48, 112
    for (x, y) in ((20, 20), (140, 20), (20, 140), (140, 140), (gate_w, 140), (gate_e, 140)):
        _rect(d, x - 5, y - 5, x + 5, y + 5, BEAM)
        _rect(d, x - 3.4, y - 3.4, x + 3.4, y + 3.4, cap)
    # gold threshold markers on the floor in the opening, not a closed rail
    for x in (64, 80, 96):
        _rect(d, x - 2, 134, x + 2, 138, GOLD)


def _shaft(d):
    """Open shaft: dark hole, a lip of beams, two guide rails going down."""
    _rect(d, 48, 44, 112, 112, BEAM)
    _rect(d, 53, 49, 107, 107, DARK)
    _rect(d, 58, 54, 62, 104, BEAM)     # guide rails
    _rect(d, 98, 54, 102, 104, BEAM)
    _rect(d, 58, 54, 62, 58, LIGHT)
    _rect(d, 98, 54, 102, 58, LIGHT)
    for y in (66, 82, 96):               # crossbars falling away into the dark
        _line(d, 62, y, 98, y, (60, 42, 24, 255), 1.4)
    # gold warning edge on the near side of the opening
    _line(d, 50, 114, 110, 114, GOLD, 2.0)


def _plate(d):
    """The end-of-line plate on the final platform: solid boards, a gold stop plate."""
    _rect(d, 56, 54, 104, 102, (118, 88, 56, 255), BEAM, 1.2)
    _rect(d, 60, 58, 100, 98, PLANK)
    for y in (70, 82, 94):
        _line(d, 60, y, 100, y, BEAM, 0.9)
    _rect(d, 70, 74, 90, 86, GOLD, BEAM, 1.0)
    _line(d, 74, 80, 86, 80, BEAM, 1.6)


def _finish(img):
    return img.resize((SZ, SZ), Image.LANCZOS)


def stop():
    img = Image.new("RGBA", (SZ * S, SZ * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    _landing(d)
    _shaft(d)
    _rails(d)
    return _finish(img)


def platform():
    img = Image.new("RGBA", (SZ * S, SZ * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    _landing(d)
    _plate(d)
    _rails(d)
    return _finish(img)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    stop().save(os.path.join(OUT, "mine_elevator_stop.png"), optimize=True)
    platform().save(os.path.join(OUT, "mine_elevator_platform.png"), optimize=True)
    print("ok")
