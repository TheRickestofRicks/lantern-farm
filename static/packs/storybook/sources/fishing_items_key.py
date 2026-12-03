"""Key the flat magenta background out of the fishing item icons, and size the pond grounds.

Run from this folder (static/packs/storybook/sources):
  originals/fishing_hills_pond*.jpg -> ../grounds/hills_pond*.png (opaque, 512x512)
  originals/fishing_<item>.jpg      -> ../items/<item>.png        (keyed, 512x512)
Fish have pink and rose markings, so this keys on colour distance from the
sampled background rather than on red-minus-green, and only despills the
semi-transparent edge.
"""
import glob
import os

import numpy as np
from PIL import Image

GROUNDS = ("hills_pond", "hills_pond_frozen")
for f in sorted(glob.glob("originals/fishing_*.jpg")):
    name = os.path.basename(f)[len("fishing_"):-4]
    img = Image.open(f).convert("RGB")
    if name in GROUNDS:
        img.resize((512, 512), Image.LANCZOS).save(f"../grounds/{name}.png", optimize=True)
        print(name, "ground")
        continue
    im = np.asarray(img).astype(np.float32)
    corners = np.concatenate([im[:40, :40].reshape(-1, 3), im[:40, -40:].reshape(-1, 3),
                              im[-40:, :40].reshape(-1, 3), im[-40:, -40:].reshape(-1, 3)])
    bg = np.median(corners, axis=0)
    dist = np.sqrt(((im - bg) ** 2).sum(2))
    a = np.clip((dist - 38) / 70, 0, 1)
    af = np.maximum(a, 1e-3)[..., None]
    c = np.clip((im - (1 - a[..., None]) * bg) / af, 0, 255)
    edge = (a < 0.97)[..., None]
    lim_r = np.minimum(c[..., 0:1], c[..., 1:2] + 40)
    lim_b = np.minimum(c[..., 2:3], c[..., 1:2] + 40)
    c = np.where(edge, np.concatenate([lim_r, c[..., 1:2], lim_b], axis=2), c)
    out = np.dstack([c, a * 255]).astype(np.uint8)
    Image.fromarray(out, "RGBA").resize((512, 512), Image.LANCZOS).save(f"../items/{name}.png", optimize=True)
    print(name, bg.astype(int), round(float((a > 0.5).mean()), 3))
