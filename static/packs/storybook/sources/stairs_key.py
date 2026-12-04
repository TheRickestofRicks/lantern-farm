"""Key the flat magenta background out of the cellar stair overlays.

Run from this folder (static/packs/storybook/sources):
  originals/cabin_stairs.jpg  -> ../overlays/cabin_stairs.png
  originals/cellar_stairs.jpg -> ../overlays/cellar_stairs.png

Both are 1024 paintings on rose-magenta, written as 512x512 RGBA overlays so
the cabin floor and cellar cobblestone stay visible underneath.
"""
import os

import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
PAIRS = (
    ("originals/cabin_stairs.jpg", "../overlays/cabin_stairs.png"),
    ("originals/cellar_stairs.jpg", "../overlays/cellar_stairs.png"),
)


def key_overlay(src: str, dst: str) -> None:
    img = Image.open(src).convert("RGB")
    im = np.asarray(img).astype(np.float32)
    corners = np.concatenate([
        im[:50, :50].reshape(-1, 3),
        im[:50, -50:].reshape(-1, 3),
        im[-50:, :50].reshape(-1, 3),
        im[-50:, -50:].reshape(-1, 3),
    ])
    bg = np.median(corners, axis=0)
    dist = np.sqrt(((im - bg) ** 2).sum(2))
    a = np.clip((dist - 28) / 50, 0, 1)
    r, g, b = im[..., 0], im[..., 1], im[..., 2]
    magentaish = (r > 150) & (g < 70) & (b > 50) & ((r - g) > 90)
    a = np.where(magentaish, 0.0, a)

    af = np.maximum(a, 1e-3)[..., None]
    c = np.clip((im - (1 - a[..., None]) * bg) / af, 0, 255)

    cr, cg, cb = c[..., 0], c[..., 1], c[..., 2]
    leftover = ((cr - cg) > 48) & (cg < 38) & (cb > 20)
    leftover = leftover | (((cr - cg) > 70) & (cg < 50) & (a < 0.95))
    leftover = leftover | ((a < 0.85) & ((cr - cg) > 40) & (cg < 45))
    a = np.where(leftover, 0.0, a)

    a_img = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "L")
    a_erode = np.asarray(a_img.filter(ImageFilter.MinFilter(3))).astype(np.float32) / 255.0
    a = np.where(a < 0.995, np.minimum(a, a_erode), a)

    edge = a < 0.99
    c = c.copy()
    c[..., 0] = np.where(edge, np.minimum(c[..., 0], c[..., 1] + 22), c[..., 0])
    c[..., 2] = np.where(edge, np.minimum(c[..., 2], c[..., 1] + 6), c[..., 2])

    out = np.dstack([c, np.clip(a, 0, 1) * 255]).astype(np.uint8)
    rgba = Image.fromarray(out, "RGBA").resize((512, 512), Image.LANCZOS)
    arr = np.asarray(rgba).copy()
    r, g, b, al = arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3]
    leftover = (al > 0) & (((r.astype(int) - g.astype(int)) > 48) & (g < 40))
    leftover = leftover | ((al < 200) & ((r.astype(int) - g.astype(int)) > 40) & (g < 48))
    arr[..., 3] = np.where(leftover, 0, al)
    Image.fromarray(arr, "RGBA").save(dst, optimize=True)
    a512 = arr[..., 3]
    print(os.path.basename(dst), "opaque=%.3f" % (a512 > 250).mean())


def main() -> None:
    os.chdir(HERE)
    for src, dst in PAIRS:
        key_overlay(src, dst)


if __name__ == "__main__":
    main()
