"""Key the flat magenta background out of the fish-tier dish icons.

Run from static/packs/storybook/sources:
  originals/fishing_<id>.jpg -> ../items/<id>.png  (keyed RGBA, 512x512)
Outside the repo layout it writes ./<id>.png instead.
Only background connected to the picture edge is keyed (flood fill on colour
distance to the corner colour), so the marbled pink and orange fish stays
fully opaque. The thin rim is softened and despilled. The result is cropped to
the picture and centred on a square with a small margin. Needs numpy and Pillow.
"""
import os

import numpy as np
from PIL import Image, ImageFilter

IDS = [
    "grilled_small_fish", "grilled_protein_fish", "grilled_fatty_fish",
    "small_fish_chowder", "protein_fish_chowder", "fatty_fish_chowder",
    "small_fish_sashimi", "protein_fish_sashimi", "fatty_fish_sashimi",
]


def key(path):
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
    sq, bg, cover = key(f"originals/fishing_{name}.jpg")
    dest = f"../items/{name}.png" if os.path.isdir("../items") else f"{name}.png"
    sq.save(dest, optimize=True)
    print(name, bg.astype(int), round(cover, 3))
