"""Key the flat magenta background out of the six recipe-gaps dish icons (2026-12-03).

Run from static/packs/storybook/sources:
  originals/item_<id>.jpg -> ../items/<id>.png  (keyed RGBA, 512x512)
Outside the repo layout it writes ./<id>.png instead.
Same method as fish_tiers_key.py: only background connected to the picture edge is
keyed (flood fill on colour distance to the corner colour), the thin rim is softened
and despilled, and the result is cropped and centred on a square with a small margin.
Needs numpy and Pillow.
"""
import os

import numpy as np
from PIL import Image, ImageFilter

IDS = [
    "garden_soup", "rhubarb_jam", "asparagus_and_peas",
    "succotash", "creamed_spinach", "three_sisters",
]


# Dishes with an enclosed hole the edge flood fill cannot reach (the skillet's handle loop):
# every pixel close to the background colour is keyed there, not only the connected ones.
HOLE_IDS = {"succotash"}


def key(path, holes=False):
    img = Image.open(path).convert("RGB")
    im = np.asarray(img).astype(np.float32)
    corners = np.concatenate([im[:40, :40].reshape(-1, 3), im[:40, -40:].reshape(-1, 3),
                              im[-40:, :40].reshape(-1, 3), im[-40:, -40:].reshape(-1, 3)])
    bg = np.median(corners, axis=0)
    dist = np.sqrt(((im - bg) ** 2).sum(2))
    near = dist < 55
    h, w = dist.shape
    bgmask = np.zeros_like(near)
    stack = [(y, x) for y in (0, h - 1) for x in range(w) if near[y, x]]
    stack += [(y, x) for x in (0, w - 1) for y in range(h) if near[y, x]]
    for y, x in stack:
        bgmask[y, x] = True
    while stack:
        y, x = stack.pop()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and near[ny, nx] and not bgmask[ny, nx]:
                bgmask[ny, nx] = True
                stack.append((ny, nx))
    if holes:
        bgmask |= dist < 45
    grown = np.asarray(Image.fromarray((bgmask * 255).astype(np.uint8), "L").filter(ImageFilter.MaxFilter(5))) > 0
    grow = grown & ~bgmask
    a = np.ones(dist.shape, np.float32)
    a[bgmask] = 0.0
    rim = np.clip((dist - 55) / 60, 0, 1)
    a[grow] = rim[grow]
    rimmask = (a < 0.97) & ~bgmask
    c = im.copy()
    af = np.maximum(a, 1e-3)[..., None]
    c[rimmask] = np.clip((im[rimmask] - (1 - a[rimmask][:, None]) * bg) / af[rimmask], 0, 255)
    lim_r = np.minimum(c[..., 0:1], c[..., 1:2] + 60)
    lim_b = np.minimum(c[..., 2:3], c[..., 1:2] + 40)
    c = np.where(rimmask[..., None], np.concatenate([lim_r, c[..., 1:2], lim_b], axis=2), c)
    out = Image.fromarray(np.dstack([c, a * 255]).astype(np.uint8), "RGBA")
    box = out.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
    out = out.crop(box)
    side = int(max(out.size) * 1.08)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(out, ((side - out.width) // 2, (side - out.height) // 2), out)
    return sq.resize((512, 512), Image.LANCZOS), bg, float((a > 0.5).mean())


for name in IDS:
    sq, bg, cover = key(f"originals/item_{name}.jpg", name in HOLE_IDS)
    dest = f"../items/{name}.png" if os.path.isdir("../items") else f"{name}.png"
    sq.save(dest, optimize=True)
    print(name, bg.astype(int), round(cover, 3))
