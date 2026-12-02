GenerateImage, 1:1 (1024), refs = existing overlay_tree_<stage>.jpg (summer); summer + keyed tree_grown_snow.png/tree_stump_snow.png (snow).
Summer: "[subject]. Top-down game tile overlay, painted in a soft parchment ink-and-watercolour style: warm brown inks, gentle pigment blooms, fine hatching, no thick comic outline. Subject only, centered, filling the cell comfortably, on a flat vivid magenta/rose background, no ground, no soil, no text, no frame, no signature. Match the style, line quality, framing and scale of the reference painting."
Snow: "A winter version of the [kind stage] in the reference: same size/trunk/shape, bare (dried leaves clinging for sapling/oak), light dusting of white snow on upper sides of branches, snow mound at base. Same style. Subject only, centered, same framing, flat vivid magenta/rose background..."
Key: key.py (alpha from B-G channel vs bg, unpremultiply, pink despill), resize 512 LANCZOS.

Maple stump (summer) was regenerated 2026-12-02 so it matches the snow one: reference = tree_maple_stump_snow.png, prompt "The exact same maple stump as the reference image ... but with all the snow removed" (same flat magenta/rose background, then keyed like the rest).

## Wood logs and cabin floors (2026-12-02)

All made with GenerateImage at 1024x1024, then keyed (logs) or just resized to 512 (floors). The style reference for the logs was the existing `items/wood.png`; the floor reference was `grounds/cabin_floor.png`.

- Logs: "A small bundle of {chestnut|oak|maple} firewood logs tied with rope, matching the reference icon's parchment ink-and-watercolour style, wood colour {warm reddish chestnut | heavy dark oak with tight grain | pale smooth maple}, subject only, centred, flat magenta/rose background."
- Floors: "A flat top-down tile of {chestnut|oak|maple} wooden floor planks, parchment ink-and-watercolour style matching the reference cabin floor, same plank width and framing, edge to edge, no furniture, no vignette."
- The oak floor took three tries: the first had dark vignetted ragged edges, the second looked too close to the default honey floor. The third is a dark walnut brown. It is flatter than the other two (less painterly edge detail).


## Tree seed item icons (2026-12-02)

Acorn, chestnut and maple seed inventory icons. Generated with GenerateImage at 1024x1024 on a flat magenta/rose background, then keyed like the trees (B-G alpha, un-premultiply, pink despill) and resized to 512. Style references were the existing `items/wood.png` and `items/wild_berry.png`. These replace the earlier flat vector placeholders (kept as `static/packs/storybook/sources/item_acorn.svg` and friends).

- Acorn: "A single oak acorn as an inventory item icon, slightly three-quarter view, a glossy golden-brown nut with a textured scaly cap and a short curved stem. Soft parchment ink-and-watercolour style ... subject only, centered, flat vivid magenta/rose background."
- Chestnut: "A single sweet chestnut nut ... plump glossy rich reddish-brown, pointed tip, pale creamy oval hilum at the base, no spiky green husk. Same style and magenta field."
- Maple seed: "A maple samara, the double helicopter seed ... two papery tan-gold wings joined at a small brown seed, slightly tilted, fine vein hatching. Same style and magenta field."


## Harvestable chestnut (2026-12-02)

A grown chestnut with a dropped chestnut is one sprite, `tree_chestnut_grown_nuts` (and `_snow`), instead of the tree plus a separate `forage_chestnut` overlay. The dropped nut is autumn-only, but autumn can snow (4% in rules), so a snow twin is included.

The tree itself is the existing `tree_chestnut_grown` / `_snow` painting. Fallen nuts were generated on a magenta field with the tree and the chestnut item icon as references, keyed like the other trees, then composited onto the original paintings so only the nuts differ. Three tiny glossy reddish-brown chestnuts with pale hilums sit at the base of the trunk (on or just in front of the snow mound in winter).
