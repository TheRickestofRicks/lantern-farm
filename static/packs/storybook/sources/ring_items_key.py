"""Key a flat magenta/rose background out of an image-generated item icon.

Unlike tree_kinds_key.py (which keys on blue-minus-green and so eats blue subjects),
this keys on red-minus-green, so slate-blue and pearl-blue stones keep their colour.
Alpha = (bg_rg - px_rg) / (bg_rg - fg_rg); fg_rg is the typical R-G of the subject.
"""
import numpy as np, glob, os, sys
from PIL import Image
FG_RG = {'promise_ring': 24, 'pure_runestone_ore': 4, 'ring_of_self_reliance': 0}
# Run from this folder: originals/ring_<item>.jpg -> ../items/<item>.png (512x512).
for f in sorted(glob.glob('originals/ring_*.jpg')):
    n = os.path.basename(f)[len('ring_'):-4]
    im = np.asarray(Image.open(f).convert('RGB')).astype(np.float32)
    corners = np.concatenate([im[:40,:40].reshape(-1,3), im[:40,-40:].reshape(-1,3), im[-40:,:40].reshape(-1,3), im[-40:,-40:].reshape(-1,3)])
    bg = np.median(corners, axis=0)
    bgd = bg[0] - bg[1]
    fgd = FG_RG.get(n, 0)
    rg = im[...,0] - im[...,1]
    a = np.clip((bgd - rg) / (bgd - fgd), 0, 1)
    a = np.clip((a - 0.08) / 0.84, 0, 1)
    dist = np.sqrt(((im - bg)**2).sum(2))
    a = np.where(dist < 22, 0, a)
    af = np.maximum(a, 1e-3)[..., None]
    c = np.clip((im - (1 - a[..., None]) * bg) / af, 0, 255)
    # clamp any leftover magenta fringe on partially transparent pixels
    edge = (a < 0.97)[..., None]
    lim = np.minimum(c[..., 0:1], c[..., 1:2] + 30)
    c = np.where(edge, np.concatenate([lim, c[..., 1:2], np.minimum(c[..., 2:3], c[..., 1:2] + 30)], axis=2), c)
    out = np.dstack([c, a * 255]).astype(np.uint8)
    Image.fromarray(out, 'RGBA').resize((512, 512), Image.LANCZOS).save(f'../items/{n}.png', optimize=True)
    print(n, bg.astype(int), round(float((a > 0.5).mean()), 3))
