"""Key the flat magenta background out of the generated sashimi icon.

Run from static/packs/storybook/sources:  originals/fishing_sashimi.jpg -> ../items/sashimi.png
(keyed RGBA, 512x512). Outside the repo layout it writes ./sashimi.png instead.
The red marbling on the slices sits close to the background colour, so this
keys only the background that is connected to the picture edge (flood fill on
colour distance), keeps everything inside the plate fully opaque, and softens
and despills just the thin rim next to the removed background.
Needs numpy and Pillow only.
"""
import os

import numpy as np
from PIL import Image, ImageFilter

img = Image.open("originals/fishing_sashimi.jpg").convert("RGB")
im = np.asarray(img).astype(np.float32)
corners = np.concatenate([im[:40, :40].reshape(-1, 3), im[:40, -40:].reshape(-1, 3),
                          im[-40:, :40].reshape(-1, 3), im[-40:, -40:].reshape(-1, 3)])
bg = np.median(corners, axis=0)
dist = np.sqrt(((im - bg) ** 2).sum(2))
# Background = pixels close to the sampled colour AND connected to the picture edge.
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
out = np.dstack([c, a * 255]).astype(np.uint8)
dest = "../items/sashimi.png" if os.path.isdir("../items") else "sashimi.png"
Image.fromarray(out, "RGBA").resize((512, 512), Image.LANCZOS).save(dest, optimize=True)
print("sashimi", bg.astype(int), round(float((a > 0.5).mean()), 3))
