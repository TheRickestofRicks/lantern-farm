"""Key the magenta background out of originals/forage_chestnut_painted.jpg and place the
cluster in the bottom-left of a 512x512 overlay (clear of the tree stump in the middle).
Run from this folder (static/packs/storybook/sources): writes ../overlays/forage_chestnut_painted.png
"""
import numpy as np
from PIL import Image

img = Image.open("originals/forage_chestnut_painted.jpg").convert("RGB")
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
out = Image.fromarray(np.dstack([c, a * 255]).astype(np.uint8), "RGBA")
out = out.crop(out.getbbox())
w = 170
out = out.resize((w, round(out.height * w / out.width)), Image.LANCZOS)
canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
canvas.alpha_composite(out, (56, 490 - out.height))
canvas.save("../overlays/forage_chestnut_painted.png", optimize=True)
print("bbox", canvas.getbbox())
