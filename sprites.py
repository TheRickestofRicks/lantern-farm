"""Shared tile -> sprite-key mapping, plus cozy SVG tiles generated in code."""

from __future__ import annotations

import base64
import functools
from pathlib import Path

SIZE = 160

# Tree species that have their own sprites (hills.TREE_SPECIES must match; a test checks).
# Stages that carry a species in the sprite key. Mushroom logs stay generic.
TREE_KINDS = ("chestnut", "oak", "maple")
TREE_KIND_STAGES = ("sapling", "young", "grown", "stump")
CLASSIC_TREES = Path(__file__).resolve().parent / "static" / "classic" / "trees"
CLASSIC_WOOD = Path(__file__).resolve().parent / "static" / "classic" / "wood"
CLASSIC_SEEDS = Path(__file__).resolve().parent / "static" / "classic" / "seeds"
CLASSIC_RINGS = Path(__file__).resolve().parent / "static" / "classic" / "rings"
CLASSIC_MINE = Path(__file__).resolve().parent / "static" / "classic" / "mine"
CLASSIC_FISHING = Path(__file__).resolve().parent / "static" / "classic" / "fishing"
CLASSIC_FOOD = Path(__file__).resolve().parent / "static" / "classic" / "food"
# The six cooked dishes from the recipe gaps pass have drawn classic sprites
# (static/classic/sources/draw_recipes.py). The older dishes are still lettered placeholders.
FOOD_ICON_ITEMS = (
    "garden_soup", "rhubarb_jam", "asparagus_and_peas", "succotash", "creamed_spinach", "three_sisters",
)
WOOD_KINDS = TREE_KINDS
TREE_SEED_ITEMS = ("chestnut", "acorn", "maple_seed")
RING_ITEMS = ("pure_runestone_ore", "promise_ring", "ring_of_self_reliance")
# Fishing icons drawn by static/classic/sources/draw_fishing.py.
from fishing import FISH as _FISH  # noqa: E402

# The nine tier dishes (sashimi, grilled fish, chowder per fish tier) each have their own sprite.
_TIER_DISHES = tuple(f"{t}_fish_sashimi" for t in ("small", "protein", "fatty")) + tuple(
    f"grilled_{t}_fish" for t in ("small", "protein", "fatty")
) + tuple(f"{t}_fish_chowder" for t in ("small", "protein", "fatty"))
FISHING_ICON_ITEMS = ("fishing_rod", "worm", "dough_bait") + _TIER_DISHES + tuple(_FISH)


VINE_STAGES = frozenset({"seed", "sprouting", "seedling"})
# Longest names first so parse_sprite_key can strip suffixes unambiguously.
VINE_DIRECTIONS = (
    "northwest",
    "northeast",
    "southwest",
    "southeast",
    "north",
    "south",
    "east",
    "west",
)


def parse_runner_from(crop: dict | None) -> tuple[int, int] | None:
    """Return the parent plot (1-indexed row, col) a runner came from, if recorded."""
    raw = (crop or {}).get("runner_from")
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        try:
            return int(raw[0]), int(raw[1])
        except (TypeError, ValueError):
            return None
    return None


def runner_vine_visible(crop: dict | None) -> bool:
    """The vine shows only while the new plant is still establishing."""
    if not crop or not parse_runner_from(crop):
        return False
    return str(crop.get("stage") or "") in VINE_STAGES


def _vine_cardinal(dr: int, dc: int) -> str | None:
    """Map a row/col delta to a named vine direction."""
    if dr == 0 and dc == 0:
        return None
    ns = "north" if dr < 0 else ("south" if dr > 0 else "")
    ew = "west" if dc < 0 else ("east" if dc > 0 else "")
    name = ns + ew
    return name if name in set(VINE_DIRECTIONS) else None


def runner_vine_direction(crop: dict | None, row: int | None = None, col: int | None = None) -> str | None:
    """Direction of the parent from this plot, or None if the vine is gone."""
    if not runner_vine_visible(crop) or row is None or col is None:
        return None
    pr, pc = parse_runner_from(crop)
    return _vine_cardinal(pr - int(row), pc - int(col))


def runner_vine_out_directions(state: dict | None, row: int | None, col: int | None) -> list[str]:
    """Directions toward children still joined by a visible vine, mother to child."""
    if not state or row is None or col is None:
        return []
    parent = (int(row), int(col))
    found: list[str] = []
    for r, rowt in enumerate(state.get("tiles") or []):
        for c, tile in enumerate(rowt or []):
            crop = (tile or {}).get("crop")
            if not runner_vine_visible(crop):
                continue
            if parse_runner_from(crop) != parent:
                continue
            name = _vine_cardinal((r + 1) - parent[0], (c + 1) - parent[1])
            if name and name not in found:
                found.append(name)
    return found


# Plant sits near (80, 100). Complementary tiles share the same edge coordinate
# so a mother's outgoing half meets the child's incoming half.
# y=110 on the west/east edges, x=80 on the north/south edges.
_INCOMING_STEMS = {
    "west": [(0, 110), (28, 108), (52, 104), (70, 101), (80, 100)],
    "east": [(160, 110), (132, 108), (108, 104), (90, 101), (80, 100)],
    "north": [(80, 0), (79, 24), (78, 48), (79, 76), (80, 100)],
    "south": [(80, 160), (81, 140), (80, 124), (80, 110), (80, 100)],
    "northwest": [(0, 0), (24, 24), (48, 52), (66, 78), (80, 100)],
    "northeast": [(160, 0), (136, 24), (112, 52), (94, 78), (80, 100)],
    "southwest": [(0, 160), (24, 136), (48, 124), (66, 110), (80, 100)],
    "southeast": [(160, 160), (136, 136), (112, 124), (94, 110), (80, 100)],
}


def vine_stem_points(direction: str, outgoing: bool = False) -> list[tuple[float, float]]:
    """Polyline for a vine half: incoming from that edge, or outgoing toward it."""
    pts = list(_INCOMING_STEMS.get(direction) or _INCOMING_STEMS["west"])
    if outgoing:
        pts = list(reversed(pts))
    return pts


def sprite_key(tile: dict, weather: str | None = None, row: int | None = None, col: int | None = None, floor: int | None = None, state: dict | None = None) -> str:
    """Map a state.json tile to a sprite key. Used by both renderers."""
    typ = (tile or {}).get("type")
    if typ in {"town_grass", "town_stall", "town_store", "town_forge"}:
        key = typ
        if (weather or "").strip().lower() == "snow":
            key += "_snow"
        return key
    if typ in {"mine_floor", "mine_safe"}:
        key = "mine_safe" if typ == "mine_safe" else "mine_floor"
        rock = tile.get("rock")
        if rock:
            if rock in {"copper_ore", "iron_ore", "gold_ore", "runestone_ore"}:
                key += "_rock_" + rock.replace("_ore", "")
            else:
                key += "_rock"
        else:
            if tile.get("ladder") == "open":
                key += "_ladder"
            if tile.get("exit"):
                try:
                    fl = int(floor) if floor is not None else 0
                except (TypeError, ValueError):
                    fl = 0
                if fl >= 2:
                    key += "_ladder_up"
                else:
                    key += "_shaft"
            if tile.get("lantern"):
                key += "_lantern"
            key += _elevator_key_suffix(tile)
        if tile.get("slime"):
            key += "_slime_" + str(tile.get("slime") or "grey").replace(" ", "_")
        if tile.get("drop"):
            key += "_drop_" + str(tile.get("drop"))
        return key
    if typ in {"cellar_floor", "cellar_stairs"}:
        kind = typ[len("cellar_"):]
        return f"cellar_interior_{kind}"
    if typ in {"cabin_floor", "cabin_bed", "cabin_chest", "cabin_table", "cabin_fireplace", "cabin_door", "cabin_kitchen", "cabin_stairs", "cabin_kotatsu", "cabin_kotatsu_cat"}:
        kind = typ[len("cabin_"):]
        on = str(tile.get("floor_kind") or "").strip().lower()
        on = f"_on_{on}" if on in TREE_KINDS else ""
        if typ in {"cabin_fireplace", "cabin_kitchen"} and tile.get("fire"):
            pantry_bit = "_pantry" if typ == "cabin_kitchen" and tile.get("pantry") else ""
            return f"cabin_interior_{kind}_lit{pantry_bit}{on}"
        if typ == "cabin_kitchen" and tile.get("pantry"):
            return f"cabin_interior_kitchen_pantry{on}"
        if typ == "cabin_chest":
            tier = str(tile.get("chest_tier") or "").strip().lower()
            if tier in {"copper", "iron", "gold"}:
                return f"cabin_interior_chest_{tier}{on}"
        if typ == "cabin_table":
            stage = str(tile.get("table_stage") or "").strip().lower()
            if stage in {"crafting", "basic", "plain"}:
                return f"cabin_interior_table_crafting{on}"
        if typ == "cabin_bed":
            bed = str(tile.get("bed_kind") or "").strip().lower()
            if bed in {"single", "singles"}:
                return f"cabin_interior_bed_single{on}"
        return f"cabin_interior_{kind}{on}"
    if typ == "pond":
        # The centre hills pond; it freezes for ice fishing all winter.
        season = str((state or {}).get("season") or "").strip().lower()
        return "hills_pond_frozen" if season == "winter" else "hills_pond"
    if typ in {"grass", "hillside", "mine_entrance"}:
        if typ == "mine_entrance":
            key = "mine_entrance_closed" if tile.get("closed", True) else "mine_entrance"
        else:
            key = typ if typ != "grass" else "hills_grass"
        if (weather or "").strip().lower() == "snow":
            key += "_snow"
        tree = tile.get("tree") if isinstance(tile.get("tree"), dict) else None
        species = None
        if tree and tree.get("stage"):
            species = str(tree.get("species") or "").strip().lower()
            if species in TREE_KINDS and tree["stage"] in TREE_KIND_STAGES:
                key += f"_tree_{species}_{tree['stage']}"
            else:
                key += f"_tree_{tree['stage']}"
        forage = tile.get("forage") if isinstance(tile.get("forage"), dict) else None
        if forage and forage.get("kind"):
            # A grown chestnut with a dropped chestnut is one harvestable tree, not a separate overlay.
            if tree and tree.get("stage") == "grown" and species == "chestnut" and forage.get("kind") == "chestnut":
                key += "_nuts"
            else:
                key += f"_forage_{forage['kind']}"
        return key
    if not tile or tile.get("type") == "cabin":
        w = (weather or "").strip().lower()
        if w in {"rain", "snow", "storm", "cloud"}:
            key = f"cabin_{w}"
        else:
            key = "cabin"
        if tile and tile.get("fire"):
            key += "_fire"
        import porch
        if porch.porch_light_is_lit(state or {}):
            key += "_porch"
        return key
    watered = bool(tile.get("watered"))
    tilled = bool(tile.get("tilled"))
    crop = tile.get("crop")
    if crop and crop.get("kind") and crop.get("stage"):
        moist = "wet" if watered else "dry"
        key = f"{crop['kind']}_{crop['stage']}_{moist}"
    elif watered and tilled:
        key = "soil_watered"
    elif watered:
        key = "soil_wet"
    elif tilled:
        key = "soil_tilled"
    else:
        key = "soil"
    if (weather or "").strip().lower() == "snow":
        key += "_snow"
    if tile.get("weedy"):
        key += "_weedy"
    elif tile.get("weed"):
        key += "_weed"
    fert = tile.get("fertilizer") if isinstance(tile.get("fertilizer"), dict) else None
    if fert and fert.get("kind") in {"general", "yield", "growth"}:
        key += f"_fert_{fert['kind']}"
    if isinstance(tile, dict) and tile.get("herbicide"):
        key += "_herbicide"
    import sprinklers as _spr
    key += _spr.sprite_suffix(tile)
    vine = runner_vine_direction(crop, row, col)
    if vine:
        key += f"_vine_{vine}"
    for direction in runner_vine_out_directions(state, row, col):
        key += f"_vine_out_{direction}"
    return key



def _parse_hills_sprite_key(key: str) -> dict | None:
    """Parse hills / mine-entrance sprite keys. Returns None if it is not one."""
    raw = key
    if raw in {"hills_pond", "hills_pond_frozen"}:
        frozen = raw.endswith("_frozen")
        return {
            "kind": "pond", "type": "pond", "frozen": frozen, "closed": False,
            "tree": None, "tree_kind": None, "forage": None, "nuts": False,
            "snow": frozen, "hills": True,
        }
    forage = None
    tree = None
    tree_kind = None
    snow = False
    nuts = False
    if raw.endswith("_nuts"):
        nuts = True
        forage = "chestnut"
        raw = raw[: -len("_nuts")]
    # forage and tree suffixes, longest first
    for kind in ("oyster_mushroom", "wild_mushroom", "wild_onion", "wild_berry", "chestnut", "prairie_crocus", "dandelion"):
        suffix = "_forage_" + kind
        if raw.endswith(suffix):
            forage = kind
            raw = raw[: -len(suffix)]
            break
    for kind_name in TREE_KINDS:
        for stage in TREE_KIND_STAGES:
            suffix = f"_tree_{kind_name}_{stage}"
            if raw.endswith(suffix):
                tree = stage
                tree_kind = kind_name
                raw = raw[: -len(suffix)]
                break
        if tree:
            break
    if not tree:
        for stage in ("mushroom_log", "sapling", "young", "grown", "stump"):
            suffix = "_tree_" + stage
            if raw.endswith(suffix):
                tree = stage
                raw = raw[: -len(suffix)]
                break
    if raw.endswith("_snow"):
        snow = True
        raw = raw[: -len("_snow")]
    grounds = {
        "hills_grass": "grass",
        "grass": "grass",
        "hillside": "hillside",
        "mine_entrance": "mine_entrance",
        "mine_entrance_closed": "mine_entrance",
    }
    typ = grounds.get(raw)
    if not typ:
        return None
    return {
        "kind": typ,
        "type": typ,
        "closed": raw.endswith("closed"),
        "tree": tree,
        "tree_kind": tree_kind,
        "forage": forage,
        "nuts": nuts,
        "snow": snow,
        "hills": True,
    }


def _parse_town_sprite_key(key: str) -> dict | None:
    raw = (key or "").strip().lower()
    snow = False
    body = raw
    if body.endswith("_snow"):
        snow = True
        body = body[: -len("_snow")]
    if body in {"town_grass", "town_stall", "town_store", "town_forge"}:
        return {
            "kind": "town",
            "tile": body[len("town_"):],
            "type": body,
            "snow": snow,
            "town": True,
            "raw": raw,
        }
    return None


def parse_sprite_key(key: str) -> dict:
    """Inverse of sprite_key, for the SVG generator."""
    key = (key or "").strip().lower()
    mine = _parse_mine_sprite_key(key)
    if mine:
        return mine
    town = _parse_town_sprite_key(key)
    if town:
        return town
    hills = _parse_hills_sprite_key(key)
    if hills:
        return hills
    interior = _parse_cabin_interior_sprite_key(key)
    if interior:
        return interior
    cellar = _parse_cellar_interior_sprite_key(key)
    if cellar:
        return cellar
    if key == "cabin" or key.startswith("cabin_"):
        weather = "sun"
        fire = False
        tail = key[6:] if key.startswith("cabin_") else ""
        parts = [p for p in tail.split("_") if p]
        porch_lit = False
        if parts and parts[-1] == "porch":
            porch_lit = True
            parts = parts[:-1]
        if parts and parts[-1] == "fire":
            fire = True
            parts = parts[:-1]
        if parts and parts[0] in {"rain", "snow", "storm", "cloud", "sun"}:
            weather = parts[0]
        return {"kind": "cabin", "weather": weather, "fire": fire, "porch": porch_lit}
    weedy = False
    weed = False
    snow = False
    fertilizer = None
    herbicide = False
    sprinkler = None
    vine = None
    vine_out: list[str] = []
    changed = True
    while changed:
        changed = False
        for direction in VINE_DIRECTIONS:
            suffix = "_vine_out_" + direction
            if key.endswith(suffix):
                vine_out.append(direction)
                key = key[: -len(suffix)]
                changed = True
                break
    for direction in VINE_DIRECTIONS:
        suffix = "_vine_" + direction
        if key.endswith(suffix):
            vine = direction
            key = key[: -len(suffix)]
            break
    import sprinklers as _spr
    key, sprinkler = _spr.parse_sprite_suffix(key)
    if key.endswith("_herbicide"):
        herbicide = True
        key = key[: -len("_herbicide")]
    for kind in ("general", "yield", "growth"):
        suffix = "_fert_" + kind
        if key.endswith(suffix):
            fertilizer = kind
            key = key[: -len(suffix)]
            break
    if key.endswith("_weedy"):
        weedy = True
        key = key[: -len("_weedy")]
    elif key.endswith("_weed"):
        weed = True
        key = key[: -len("_weed")]
    if key.endswith("_snow"):
        snow = True
        key = key[: -len("_snow")]
    soil_keys = {
        "soil": {"tilled": False, "watered": False},
        "soil_tilled": {"tilled": True, "watered": False},
        "soil_watered": {"tilled": True, "watered": True},
        "soil_wet": {"tilled": False, "watered": True},
    }
    if key in soil_keys:
        return {"kind": "soil", "weed": weed, "weedy": weedy, "snow": snow, "fertilizer": fertilizer, "herbicide": herbicide, "sprinkler": sprinkler, "vine": vine, "vine_out": vine_out, **soil_keys[key]}
    parts = key.split("_")
    if len(parts) >= 3 and parts[-1] in {"wet", "dry"}:
        moist = parts[-1]
        stage = parts[-2]
        kind = "_".join(parts[:-2])
        return {
            "kind": kind,
            "stage": stage,
            "watered": moist == "wet",
            "tilled": True,
            "weed": weed,
            "weedy": weedy,
            "snow": snow,
            "fertilizer": fertilizer,
            "herbicide": herbicide,
            "sprinkler": sprinkler,
            "vine": vine,
            "vine_out": vine_out,
        }
    if weed or weedy:
        return {"kind": "unknown", "raw": key, "weed": weed, "weedy": weedy, "snow": snow, "fertilizer": fertilizer, "herbicide": herbicide, "sprinkler": sprinkler, "vine": vine, "vine_out": vine_out}
    return {"kind": "unknown", "raw": key, "snow": snow, "fertilizer": fertilizer, "herbicide": herbicide, "sprinkler": sprinkler, "vine": vine, "vine_out": vine_out}


# Warm, slightly dusk palette — lantern light on earth.
P = {
    "sky": "#c9b898",
    "edge": "#2a1c12",
    "soil": "#7a4f2e",
    "soil_dark": "#5a351c",
    "soil_deep": "#3d2414",
    "soil_light": "#9a6a40",
    "tilled": "#623c20",
    "wet": "#3a2a1c",
    "wet_top": "#4a3824",
    "sheen": "#8eb8c4",
    "pebble": "#b08a62",
    "pebble2": "#4a301c",
    "tuft": "#4a6b38",
    "weed": "#5a8a48",
    "weed2": "#3d6b38",
    "weed_tip": "#8fbf5a",
    "weed_flower": "#c9d47a",
    "cabin_wall": "#7a4a28",
    "cabin_wall_d": "#5c3418",
    "cabin_trim": "#3a2414",
    "roof": "#3a2a28",
    "roof_ridge": "#2a1c1c",
    "door": "#4a2c18",
    "step": "#6a4630",
    "glow": "#ffcc66",
    "glow2": "#ffb347",
    "glow_soft": "#ffe2a0",
    "window_in": "#6a3a10",
    "chimney": "#4a3838",
    "smoke": "#d8d0c4",
    "leaf": "#3d6b3a",
    "leaf2": "#2a4a28",
    "leaf3": "#6a9a48",
    "stem": "#3a5a28",
    "kabocha": "#3a6b2a",
    "kabocha_hi": "#5a8a3a",
    "kabocha_stripe": "#c8d48a",
    "kabocha_stem": "#5a4020",
    "turnip": "#f2e6d8",
    "turnip_top": "#7a4d8a",
    "turnip_hi": "#fff8f0",
    "carrot": "#e07a3d",
    "carrot_d": "#c45a22",
    "carrot_hi": "#f0a060",
    "radish": "#d0506a",
    "radish_tip": "#f2e6d8",
    "lettuce": "#6aaa4a",
    "lettuce_hi": "#c6e08a",
    "spinach": "#2f6b38",
    "pea": "#7a9a40",
    "pea_pod": "#5a8a38",
    "beet": "#7a2040",
    "beet_hi": "#c05070",
    "potato": "#d2b07a",
    "potato_d": "#8a6840",
    "bean": "#3d8a3a",
    "bean_pod": "#5aaa48",
    "cucumber": "#3d8a4a",
    "cucumber_stripe": "#c8e0a0",
    "zucchini": "#4a8a28",
    "zucchini_hi": "#8aba50",
    "tomato": "#c43c28",
    "tomato_hi": "#e87850",
    "pumpkin": "#e07a28",
    "pumpkin_hi": "#f0a050",
    "pumpkin_rib": "#b85a18",
    "corn": "#e8c84a",
    "corn_husk": "#5a8a38",
    "onion": "#d8c078",
    "onion_skin": "#c9a050",
    "rhubarb": "#c04048",
    "rhubarb_leaf": "#3d6b3a",
    "asparagus": "#4a7a38",
    "asparagus_tip": "#6a9a48",
    "berry": "#c43c3c",
    "berry_hi": "#e07060",
    "berry_seed": "#f2e6c8",
    "berry_unripe": "#7a9a48",
    "berry_flower": "#f4efe6",
    "seed": "#d8c070",
    "seed_d": "#8a7030",
    "mound": "#8a5a30",
    "wither": "#8a7a54",
    "wither_d": "#5a4a30",
}


def _svg(body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" '
        f'width="{SIZE}" height="{SIZE}">\n{body}\n</svg>\n'
    )


def _soil_layer(tilled: bool, watered: bool) -> str:
    if watered:
        base, top, edge = P["wet"], P["wet_top"], P["soil_deep"]
    elif tilled:
        base, top, edge = P["tilled"], P["soil_dark"], P["soil_deep"]
    else:
        base, top, edge = P["soil"], P["soil_light"], P["soil_dark"]
    parts = [
        f'<rect width="{SIZE}" height="{SIZE}" fill="{top}"/>',
        f'<ellipse cx="80" cy="92" rx="74" ry="58" fill="{base}"/>',
        f'<ellipse cx="80" cy="96" rx="70" ry="50" fill="{base}"/>',
        f'<path d="M8,100 Q40,86 80,92 Q120,98 152,88 L152,160 L8,160 Z" '
        f'fill="{edge}" opacity="0.35"/>',
    ]
    if tilled:
        furrow = P["soil_deep"] if not watered else "#241810"
        for y, dx in ((70, 0), (86, 6), (102, -4), (118, 5)):
            parts.append(
                f'<path d="M18,{y} Q50,{y-8+dx} 80,{y+2} Q110,{y+8} 142,{y-2}" '
                f'stroke="{furrow}" stroke-width="4" fill="none" '
                f'stroke-linecap="round" opacity="0.7"/>'
            )
    else:
        parts.append(f'<circle cx="36" cy="108" r="4" fill="{P["pebble"]}" opacity="0.7"/>')
        parts.append(f'<circle cx="118" cy="96" r="3" fill="{P["pebble2"]}" opacity="0.55"/>')
        parts.append(f'<circle cx="96" cy="124" r="3.5" fill="{P["pebble"]}" opacity="0.45"/>')
        parts.append(
            f'<path d="M24,78 c4,-10 10,-8 8,0" fill="{P["tuft"]}" opacity="0.8"/>'
        )
        parts.append(
            f'<path d="M132,84 c3,-8 8,-6 6,1" fill="{P["tuft"]}" opacity="0.7"/>'
        )
    if watered:
        parts.append(
            f'<ellipse cx="58" cy="110" rx="18" ry="7" fill="{P["sheen"]}" opacity="0.28"/>'
        )
        parts.append(
            f'<ellipse cx="108" cy="122" rx="14" ry="5" fill="{P["sheen"]}" opacity="0.22"/>'
        )
        parts.append(
            f'<path d="M44,104 q8,-6 16,0" stroke="{P["sheen"]}" stroke-width="1.4" '
            f'fill="none" opacity="0.45"/>'
        )
    return "\n".join(parts)


def _snow_ground_overlay(tilled: bool) -> str:
    """A soft snow blanket for Classic SVG tiles, with earth still showing through."""
    patches = [
        (24, 28, 20, 12, 0.62),
        (70, 22, 22, 12, 0.58),
        (118, 26, 20, 11, 0.64),
        (146, 48, 16, 10, 0.55),
        (18, 70, 18, 11, 0.6),
        (60, 66, 20, 12, 0.52),
        (104, 72, 22, 12, 0.58),
        (142, 88, 16, 10, 0.56),
        (28, 108, 22, 12, 0.64),
        (76, 112, 22, 12, 0.55),
        (122, 118, 20, 11, 0.6),
        (48, 142, 20, 10, 0.58),
        (100, 146, 18, 10, 0.54),
        (140, 140, 14, 8, 0.5),
    ]
    if tilled:
        # Sit the snow more in the hollows, leave clod tops browner.
        patches = [
            (36, 78, 28, 8, 0.7),
            (86, 70, 32, 9, 0.62),
            (124, 86, 24, 8, 0.66),
            (48, 100, 30, 8, 0.6),
            (100, 110, 28, 9, 0.68),
            (30, 122, 22, 8, 0.58),
            (78, 132, 26, 8, 0.64),
            (130, 124, 18, 7, 0.55),
        ]
    parts = []
    for x, y, rx, ry, op in patches:
        parts.append(
            f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" '
            f'fill="#f2efe8" opacity="{op}"/>'
        )
        parts.append(
            f'<ellipse cx="{x-4}" cy="{y-2}" rx="{int(rx*0.45)}" ry="{int(ry*0.45)}" '
            f'fill="#ffffff" opacity="0.35"/>'
        )
    return "\n".join(parts)


def _seed_sprout_xy() -> tuple[int, int]:
    return 80, 96


def _draw_seed(x: int, y: int) -> str:
    return (
        f'<ellipse cx="{x}" cy="{y+8}" rx="16" ry="7" fill="{P["mound"]}"/>'
        f'<ellipse cx="{x}" cy="{y+2}" rx="7" ry="5" fill="{P["seed"]}" '
        f'stroke="{P["seed_d"]}" stroke-width="1"/>'
        f'<path d="M{x-3},{y+2} q3,-3 6,0" stroke="{P["seed_d"]}" '
        f'stroke-width="0.8" fill="none"/>'
    )


def _sprout(x: int, y: int, leaf: str) -> str:
    return (
        f'<path d="M{x},{y+14} C{x},{y+4} {x},{y-4} {x},{y-10}" '
        f'stroke="{P["stem"]}" stroke-width="2.4" fill="none" stroke-linecap="round"/>'
        f'<ellipse cx="{x-8}" cy="{y-8}" rx="8" ry="5" fill="{leaf}" '
        f'transform="rotate(-30 {x-8} {y-8})"/>'
        f'<ellipse cx="{x+8}" cy="{y-7}" rx="8" ry="5" fill="{P["leaf3"]}" '
        f'transform="rotate(25 {x+8} {y-7})"/>'
    )


def _growing_leaves(x: int, y: int, extra: str = "") -> str:
    return (
        f'<path d="M{x},{y+16} C{x-2},{y} {x-1},{y-20} {x},{y-28}" '
        f'stroke="{P["stem"]}" stroke-width="3" fill="none" stroke-linecap="round"/>'
        f'<ellipse cx="{x-14}" cy="{y-10}" rx="12" ry="7" fill="{P["leaf"]}" '
        f'transform="rotate(-35 {x-14} {y-10})"/>'
        f'<ellipse cx="{x+14}" cy="{y-12}" rx="13" ry="7" fill="{P["leaf3"]}" '
        f'transform="rotate(30 {x+14} {y-12})"/>'
        f'<ellipse cx="{x-8}" cy="{y-24}" rx="9" ry="5" fill="{P["leaf2"]}" '
        f'transform="rotate(-15 {x-8} {y-24})"/>'
        f"{extra}"
    )


def _kabocha_fruit(x: int, y: int, scale: float = 1.0) -> str:
    rx, ry = 22 * scale, 18 * scale
    return (
        f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="{P["kabocha"]}"/>'
        f'<ellipse cx="{x-4}" cy="{y-3}" rx="{rx*0.45}" ry="{ry*0.4}" '
        f'fill="{P["kabocha_hi"]}" opacity="0.45"/>'
        f'<path d="M{x},{y-ry} Q{x-8},{y} {x},{y+ry}" stroke="{P["kabocha_stripe"]}" '
        f'stroke-width="{1.6*scale}" fill="none" opacity="0.7"/>'
        f'<path d="M{x-10*scale},{y-ry+3} Q{x-14*scale},{y} {x-8*scale},{y+ry-2}" '
        f'stroke="{P["kabocha_stripe"]}" stroke-width="{1.4*scale}" fill="none" opacity="0.55"/>'
        f'<path d="M{x+10*scale},{y-ry+3} Q{x+14*scale},{y} {x+8*scale},{y+ry-2}" '
        f'stroke="{P["kabocha_stripe"]}" stroke-width="{1.4*scale}" fill="none" opacity="0.55"/>'
        f'<rect x="{x-2*scale}" y="{y-ry-6*scale}" width="{4*scale}" height="{8*scale}" '
        f'rx="1.5" fill="{P["kabocha_stem"]}"/>'
    )


def _turnip_fruit(x: int, y: int, scale: float = 1.0) -> str:
    return (
        f'<ellipse cx="{x}" cy="{y+2}" rx="{16*scale}" ry="{14*scale}" fill="{P["turnip"]}"/>'
        f'<path d="M{x-16*scale},{y} Q{x},{y-8*scale} {x+16*scale},{y} '
        f'Q{x},{y+4*scale} {x-16*scale},{y}" fill="{P["turnip_top"]}"/>'
        f'<ellipse cx="{x-5}" cy="{y+4}" rx="{5*scale}" ry="{4*scale}" '
        f'fill="{P["turnip_hi"]}" opacity="0.7"/>'
        f'<path d="M{x},{y-10*scale} C{x-10},{y-22*scale} {x-18},{y-18*scale} {x-16},{y-12*scale}" '
        f'stroke="{P["leaf"]}" stroke-width="2" fill="none"/>'
        f'<path d="M{x},{y-10*scale} C{x+4},{y-24*scale} {x+14},{y-22*scale} {x+12},{y-12*scale}" '
        f'stroke="{P["leaf3"]}" stroke-width="2" fill="none"/>'
        f'<path d="M{x},{y-10*scale} C{x-2},{y-26*scale} {x+6},{y-28*scale} {x+2},{y-16*scale}" '
        f'stroke="{P["leaf2"]}" stroke-width="2" fill="none"/>'
    )


def _carrot_fruit(x: int, y: int, scale: float = 1.0) -> str:
    return (
        f'<path d="M{x},{y-6*scale} L{x+8*scale},{y+2*scale} L{x},{y+26*scale} '
        f'L{x-8*scale},{y+2*scale} Z" fill="{P["carrot"]}"/>'
        f'<path d="M{x-2*scale},{y-2*scale} L{x},{y+16*scale}" stroke="{P["carrot_hi"]}" '
        f'stroke-width="1.2" opacity="0.7"/>'
        f'<path d="M{x},{y-6*scale} C{x-8},{y-22*scale} {x-18},{y-16*scale} {x-14},{y-8*scale}" '
        f'stroke="{P["leaf"]}" stroke-width="2" fill="none"/>'
        f'<path d="M{x},{y-6*scale} C{x+2},{y-24*scale} {x-4},{y-28*scale} {x},{y-16*scale}" '
        f'stroke="{P["leaf3"]}" stroke-width="2" fill="none"/>'
        f'<path d="M{x},{y-6*scale} C{x+10},{y-22*scale} {x+16},{y-14*scale} {x+12},{y-6*scale}" '
        f'stroke="{P["leaf2"]}" stroke-width="2" fill="none"/>'
    )


def _round_root(x: int, y: int, fill: str, hi: str, scale: float = 1.0, leaves: bool = True) -> str:
    body = (
        f'<ellipse cx="{x}" cy="{y+4}" rx="{15*scale}" ry="{13*scale}" fill="{fill}"/>'
        f'<ellipse cx="{x-4}" cy="{y+2}" rx="{5*scale}" ry="{4*scale}" fill="{hi}" opacity="0.55"/>'
    )
    if leaves:
        body += (
            f'<path d="M{x},{y-8*scale} C{x-10},{y-20*scale} {x-16},{y-16*scale} {x-14},{y-10*scale}" '
            f'stroke="{P["leaf"]}" stroke-width="2" fill="none"/>'
            f'<path d="M{x},{y-8*scale} C{x+8},{y-22*scale} {x+16},{y-16*scale} {x+12},{y-8*scale}" '
            f'stroke="{P["leaf3"]}" stroke-width="2" fill="none"/>'
        )
    return body


def _leafy_head(x: int, y: int, fill: str, hi: str, scale: float = 1.0) -> str:
    return (
        f'<ellipse cx="{x}" cy="{y}" rx="{18*scale}" ry="{14*scale}" fill="{fill}"/>'
        f'<ellipse cx="{x-6}" cy="{y-2}" rx="{8*scale}" ry="{6*scale}" fill="{hi}" opacity="0.55"/>'
        f'<ellipse cx="{x+8}" cy="{y+3}" rx="{7*scale}" ry="{5*scale}" fill="{P["leaf2"]}" opacity="0.5"/>'
        f'<ellipse cx="{x}" cy="{y-8*scale}" rx="{10*scale}" ry="{5*scale}" fill="{fill}"/>'
    )


def _pod_cluster(x: int, y: int, fill: str, n: int = 3, scale: float = 1.0) -> str:
    bits = [_growing_leaves(x, y - 8)]
    for i, dx in enumerate((-12, 0, 12)[:n]):
        yy = y + 4 + (i % 2) * 4
        bits.append(
            f'<ellipse cx="{x+dx*scale}" cy="{yy}" rx="{8*scale}" ry="{3.5*scale}" '
            f'fill="{fill}" transform="rotate({-25+i*20} {x+dx*scale} {yy})"/>'
        )
    return "".join(bits)


def _vine_fruit(x: int, y: int, fill: str, hi: str, rx: float, ry: float, scale: float = 1.0) -> str:
    return (
        _growing_leaves(x, y - 10)
        + f'<ellipse cx="{x}" cy="{y+8}" rx="{rx*scale}" ry="{ry*scale}" fill="{fill}"/>'
        + f'<ellipse cx="{x-4*scale}" cy="{y+6}" rx="{rx*0.35*scale}" ry="{ry*0.3*scale}" fill="{hi}" opacity="0.5"/>'
    )


def _corn_ear(x: int, y: int, scale: float = 1.0) -> str:
    return (
        _growing_leaves(x, y - 16)
        + f'<rect x="{x-7*scale}" y="{y-6*scale}" width="{14*scale}" height="{28*scale}" rx="{6*scale}" fill="{P["corn_husk"]}"/>'
        + f'<rect x="{x-5*scale}" y="{y-2*scale}" width="{10*scale}" height="{20*scale}" rx="{4*scale}" fill="{P["corn"]}"/>'
    )


def _onion_bulb(x: int, y: int, scale: float = 1.0) -> str:
    return (
        f'<ellipse cx="{x}" cy="{y+6}" rx="{14*scale}" ry="{13*scale}" fill="{P["onion"]}"/>'
        f'<path d="M{x-10*scale},{y+2} Q{x},{y-4} {x+10*scale},{y+2}" stroke="{P["onion_skin"]}" fill="none" stroke-width="1.2"/>'
        f'<path d="M{x},{y-6*scale} C{x-4},{y-20*scale} {x-10},{y-18*scale} {x-8},{y-10*scale}" stroke="{P["leaf3"]}" stroke-width="2" fill="none"/>'
        f'<path d="M{x},{y-6*scale} C{x+6},{y-22*scale} {x+12},{y-16*scale} {x+8},{y-8*scale}" stroke="{P["leaf"]}" stroke-width="2" fill="none"/>'
    )


def _rhubarb_mature(x: int, y: int, scale: float = 1.0) -> str:
    return (
        f'<path d="M{x-8},{y+12} L{x-10},{y-8}" stroke="{P["rhubarb"]}" stroke-width="{4*scale}" fill="none" stroke-linecap="round"/>'
        f'<path d="M{x+2},{y+12} L{x+4},{y-14}" stroke="{P["rhubarb"]}" stroke-width="{4.5*scale}" fill="none" stroke-linecap="round"/>'
        f'<path d="M{x+10},{y+12} L{x+14},{y-6}" stroke="{P["rhubarb"]}" stroke-width="{3.5*scale}" fill="none" stroke-linecap="round"/>'
        f'<ellipse cx="{x-12}" cy="{y-12}" rx="{12*scale}" ry="{8*scale}" fill="{P["rhubarb_leaf"]}"/>'
        f'<ellipse cx="{x+6}" cy="{y-18}" rx="{14*scale}" ry="{9*scale}" fill="{P["leaf"]}"/>'
        f'<ellipse cx="{x+16}" cy="{y-10}" rx="{11*scale}" ry="{7*scale}" fill="{P["leaf3"]}"/>'
    )


def _asparagus_spears(x: int, y: int, scale: float = 1.0, n: int = 3) -> str:
    bits = []
    for i, dx in enumerate((-10, 0, 10)[:n]):
        bits.append(
            f'<path d="M{x+dx},{y+14} L{x+dx},{y-10}" stroke="{P["asparagus"]}" '
            f'stroke-width="{3.2*scale}" fill="none" stroke-linecap="round"/>'
            f'<ellipse cx="{x+dx}" cy="{y-12}" rx="{3.5*scale}" ry="{5*scale}" fill="{P["asparagus_tip"]}"/>'
        )
    return "".join(bits)


def _potato_hill(x: int, y: int, scale: float = 1.0) -> str:
    return (
        _growing_leaves(x, y - 8)
        + f'<ellipse cx="{x-10}" cy="{y+10}" rx="{9*scale}" ry="{6*scale}" fill="{P["potato"]}"/>'
        + f'<ellipse cx="{x+8}" cy="{y+12}" rx="{8*scale}" ry="{5.5*scale}" fill="{P["potato_d"]}"/>'
        + f'<ellipse cx="{x+2}" cy="{y+6}" rx="{7*scale}" ry="{5*scale}" fill="{P["potato"]}"/>'
    )


def _draw_crown(x: int, y: int) -> str:
    return (
        f'<ellipse cx="{x}" cy="{y+8}" rx="18" ry="8" fill="{P["mound"]}"/>'
        f'<ellipse cx="{x-6}" cy="{y+2}" rx="7" ry="5" fill="{P["seed"]}"/>'
        f'<ellipse cx="{x+6}" cy="{y+1}" rx="6" ry="4.5" fill="{P["seed_d"]}"/>'
        f'<path d="M{x},{y+2} L{x},{y-6}" stroke="{P["stem"]}" stroke-width="2" fill="none"/>'
    )


def _withered_plant(x: int, y: int) -> str:
    return (
        f'<path d="M{x},{y+12} C{x+6},{y} {x+14},{y-8} {x+18},{y-6}" '
        f'stroke="{P["wither_d"]}" stroke-width="2.5" fill="none" stroke-linecap="round"/>'
        f'<ellipse cx="{x+20}" cy="{y-8}" rx="7" ry="4" fill="{P["wither"]}" '
        f'transform="rotate(25 {x+20} {y-8})"/>'
        f'<ellipse cx="{x+10}" cy="{y-2}" rx="6" ry="3" fill="{P["wither_d"]}" '
        f'transform="rotate(10 {x+10} {y-2})"/>'
    )


def _strawberry_berry(x: float, y: float, scale: float = 1.0, ripe: bool = True) -> str:
    fill = P["berry"] if ripe else P["berry_unripe"]
    rx, ry = 7 * scale, 8 * scale
    bits = [
        f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="{fill}"/>',
        f'<path d="M{x},{y-ry} L{x-2.2*scale},{y-ry-3*scale} L{x+2.2*scale},{y-ry-3*scale} Z" '
        f'fill="{P["leaf3"]}"/>',
    ]
    if ripe:
        bits.append(
            f'<ellipse cx="{x-2*scale}" cy="{y-2*scale}" rx="{2.2*scale}" ry="{1.6*scale}" '
            f'fill="{P["berry_hi"]}" opacity="0.55"/>'
        )
        for sx, sy in ((-2.0, 1.5), (1.8, 0.5), (0.2, 3.4)):
            bits.append(
                f'<circle cx="{x+sx*scale}" cy="{y+sy*scale}" r="{0.7*scale}" '
                f'fill="{P["berry_seed"]}" opacity="0.85"/>'
            )
    return "".join(bits)


def _strawberry_cluster(x: int, y: int, ripe: bool = True, scale: float = 1.0) -> str:
    if ripe:
        return (
            _strawberry_berry(x - 10 * scale, y + 2 * scale, 0.85 * scale, True)
            + _strawberry_berry(x + 11 * scale, y + 1 * scale, 0.8 * scale, True)
            + _strawberry_berry(x, y + 8 * scale, 1.05 * scale, True)
        )
    return (
        _strawberry_berry(x - 8 * scale, y + 6 * scale, 0.55 * scale, False)
        + _strawberry_berry(x + 8 * scale, y + 7 * scale, 0.5 * scale, False)
    )


def _dormant_plant(x: int, y: int, kind: str) -> str:
    """A living plant tucked in for autumn and winter — no fruit, muted leaves."""
    leaf = P.get("wither") or "#8a7a54"
    leaf_d = P.get("wither_d") or "#5a4a30"
    stem = P.get("stem") or "#3a5a28"
    if kind in {"strawberry", "everbearing"}:
        return (
            f'<path d="M{x},{y+14} C{x-1},{y+2} {x-1},{y-8} {x},{y-14}" '
            f'stroke="{stem}" stroke-width="2.2" fill="none" stroke-linecap="round"/>'
            f'<ellipse cx="{x-9}" cy="{y-4}" rx="8" ry="4.5" fill="{leaf_d}" '
            f'transform="rotate(-28 {x-9} {y-4})"/>'
            f'<ellipse cx="{x+9}" cy="{y-6}" rx="8" ry="4.5" fill="{leaf}" '
            f'transform="rotate(24 {x+9} {y-6})"/>'
            f'<ellipse cx="{x}" cy="{y-12}" rx="6" ry="3.5" fill="{leaf_d}" '
            f'opacity="0.85"/>'
        )
    return _withered_plant(x, y)


def _frost_rime(x: int, y: int) -> str:
    """Pale ice crystals over a ripe plant that frost has bitten."""
    return (
        f'<ellipse cx="{x-10}" cy="{y-18}" rx="4" ry="2.4" fill="#eef7ff" opacity="0.9"/>'
        f'<ellipse cx="{x+8}" cy="{y-22}" rx="3.2" ry="2" fill="#f7fbff" opacity="0.85"/>'
        f'<circle cx="{x-2}" cy="{y-8}" r="1.6" fill="#ffffff" opacity="0.95"/>'
        f'<circle cx="{x+14}" cy="{y-4}" r="1.3" fill="#e8f2ff" opacity="0.9"/>'
        f'<circle cx="{x-16}" cy="{y+2}" r="1.2" fill="#ffffff" opacity="0.9"/>'
        f'<path d="M{x-6},{y-14} L{x-2},{y-20} L{x+2},{y-14}" '
        f'stroke="#d8e8f8" stroke-width="1.2" fill="none" opacity="0.85"/>'
    )


def _crop_layer(kind: str, stage: str) -> str:
    x, y = 80, 100
    if stage == "frost_bitten":
        return _crop_layer(kind, "mature") + _frost_rime(x, y)
    if stage == "withered":
        return _withered_plant(x, y)
    if stage == "dormant":
        return _dormant_plant(x, y, kind)
    if stage == "crown":
        return _draw_crown(x, y)
    if stage == "seed":
        return _draw_seed(x, y)
    if stage in {"sprouting", "regrowing", "seedling"}:
        leaf = {
            "kabocha": P["leaf"],
            "turnip": P["leaf3"],
            "carrot": P["leaf"],
            "strawberry": P["leaf3"],
            "everbearing": P["leaf3"],
            "radish": P["leaf3"],
            "lettuce": P["lettuce"],
            "spinach": P["spinach"],
            "pea": P["pea"],
            "beet": P["leaf"],
            "potato": P["leaf"],
            "bush_bean": P["bean"],
            "cucumber": P["cucumber"],
            "zucchini": P["zucchini"],
            "tomato": P["leaf"],
            "pumpkin": P["leaf"],
            "corn": P["corn_husk"],
            "onion": P["leaf3"],
            "rhubarb": P["rhubarb_leaf"],
            "asparagus": P["asparagus"],
        }.get(kind, P["leaf"])
        return _sprout(x, y, leaf)
    if stage == "growing":
        extra = ""
        if kind == "kabocha":
            extra = _kabocha_fruit(x, y + 6, 0.45)
        elif kind == "pumpkin":
            extra = f'<ellipse cx="{x}" cy="{y+8}" rx="10" ry="8" fill="{P["pumpkin"]}"/>'
        elif kind == "turnip":
            extra = f'<ellipse cx="{x}" cy="{y+8}" rx="8" ry="6" fill="{P["turnip_top"]}"/>'
        elif kind == "carrot":
            extra = (
                f'<path d="M{x},{y+4} L{x+4},{y+8} L{x},{y+16} L{x-4},{y+8} Z" '
                f'fill="{P["carrot"]}"/>'
            )
        elif kind == "radish":
            extra = f'<ellipse cx="{x}" cy="{y+8}" rx="7" ry="6" fill="{P["radish"]}"/>'
        elif kind == "beet":
            extra = f'<ellipse cx="{x}" cy="{y+8}" rx="8" ry="7" fill="{P["beet"]}"/>'
        elif kind == "onion":
            extra = f'<ellipse cx="{x}" cy="{y+8}" rx="7" ry="6" fill="{P["onion"]}"/>'
        elif kind == "tomato":
            extra = f'<ellipse cx="{x}" cy="{y-2}" rx="5" ry="5" fill="{P["berry_unripe"]}"/>'
        elif kind in {"strawberry", "everbearing"}:
            scale = 0.75 if kind == "everbearing" else 0.9
            extra = (
                f'<ellipse cx="{x}" cy="{y-6}" rx="4" ry="4" fill="{P["berry_flower"]}"/>'
                f'<ellipse cx="{x+12}" cy="{y-2}" rx="3.2" ry="3.2" fill="{P["berry_flower"]}"/>'
                + _strawberry_cluster(x, y, ripe=False, scale=scale)
            )
        return _growing_leaves(x, y, extra)
    # mature
    if kind == "kabocha":
        return _growing_leaves(x, y - 6) + _kabocha_fruit(x, y + 8, 1.0)
    if kind == "pumpkin":
        return _growing_leaves(x, y - 6) + (
            f'<ellipse cx="{x}" cy="{y+8}" rx="24" ry="18" fill="{P["pumpkin"]}"/>'
            f'<path d="M{x},{y-10} Q{x-6},{y+8} {x},{y+26}" stroke="{P["pumpkin_rib"]}" fill="none" stroke-width="1.6"/>'
            f'<ellipse cx="{x-6}" cy="{y+4}" rx="8" ry="6" fill="{P["pumpkin_hi"]}" opacity="0.45"/>'
            f'<rect x="{x-2}" y="{y-16}" width="4" height="8" rx="1.5" fill="{P["kabocha_stem"]}"/>'
        )
    if kind == "turnip":
        return _turnip_fruit(x, y + 4, 1.05)
    if kind == "carrot":
        return _carrot_fruit(x, y, 1.05)
    if kind == "radish":
        return _round_root(x, y + 2, P["radish"], P["radish_tip"])
    if kind == "beet":
        return _round_root(x, y + 2, P["beet"], P["beet_hi"])
    if kind == "lettuce":
        return _leafy_head(x, y, P["lettuce"], P["lettuce_hi"])
    if kind == "spinach":
        return _leafy_head(x, y, P["spinach"], P["leaf3"], 0.9)
    if kind == "pea":
        return _pod_cluster(x, y, P["pea_pod"])
    if kind == "bush_bean":
        return _pod_cluster(x, y, P["bean_pod"])
    if kind == "cucumber":
        return _vine_fruit(x, y, P["cucumber"], P["cucumber_stripe"], 18, 7)
    if kind == "zucchini":
        return _vine_fruit(x, y, P["zucchini"], P["zucchini_hi"], 16, 8)
    if kind == "tomato":
        return _growing_leaves(x, y - 4) + (
            f'<ellipse cx="{x-10}" cy="{y+6}" rx="8" ry="8" fill="{P["tomato"]}"/>'
            f'<ellipse cx="{x+8}" cy="{y+8}" rx="7" ry="7" fill="{P["tomato"]}"/>'
            f'<ellipse cx="{x}" cy="{y+2}" rx="6" ry="6" fill="{P["tomato_hi"]}"/>'
        )
    if kind == "potato":
        return _potato_hill(x, y)
    if kind == "corn":
        return _corn_ear(x, y)
    if kind == "onion":
        return _onion_bulb(x, y)
    if kind == "rhubarb":
        return _rhubarb_mature(x, y)
    if kind == "asparagus":
        return _asparagus_spears(x, y)
    if kind == "strawberry":
        return _growing_leaves(x, y - 4) + _strawberry_cluster(x, y + 4, ripe=True)
    if kind == "everbearing":
        # Same plant, slightly smaller berries and an extra blossom so the two are distinct.
        return (
            _growing_leaves(x, y - 4)
            + f'<ellipse cx="{x+16}" cy="{y-10}" rx="3.4" ry="3.4" fill="{P["berry_flower"]}"/>'
            + _strawberry_cluster(x, y + 6, ripe=True, scale=0.8)
        )
    return _growing_leaves(x, y)


def _cabin_sky(weather: str) -> tuple[str, str]:
    """Ground and sky fills. Sunny keeps the original warm dusk colours."""
    if weather == "rain":
        return "#3a4550", "#4a5868"
    if weather == "storm":
        return "#2a303c", "#3a4454"
    if weather == "snow":
        return "#5a626c", "#8a93a0"
    if weather == "cloud":
        return "#45423c", "#5c5a54"
    return "#4a3a2c", "#5c4a38"


def _cabin_weather_overlay(weather: str) -> str:
    """Rain streaks, snow on the roof and flakes, storm, or overcast clouds."""
    if weather == "cloud":
        return """
  <ellipse cx="48" cy="28" rx="22" ry="10" fill="#7a7870" opacity="0.7"/>
  <ellipse cx="66" cy="24" rx="18" ry="9" fill="#8a8880" opacity="0.65"/>
  <ellipse cx="30" cy="26" rx="12" ry="7" fill="#6e6c66" opacity="0.55"/>
"""
    if weather in {"rain", "storm"}:
        heavy = weather == "storm"
        opacity = "0.55" if heavy else "0.4"
        width = "1.6" if heavy else "1.2"
        color = "#c8d8e8" if heavy else "#b4c4d4"
        # Diagonal streaks, some in front of the cabin.
        streaks = []
        coords = [
            (12, 8, 28, 48), (32, 2, 50, 46), (54, 6, 72, 50),
            (76, 0, 94, 44), (98, 8, 116, 52), (122, 4, 140, 48),
            (148, 10, 158, 40), (20, 50, 38, 92), (60, 54, 78, 98),
            (100, 48, 118, 94), (130, 56, 148, 100), (8, 88, 24, 128),
            (44, 96, 60, 136), (88, 100, 106, 142), (126, 108, 144, 148),
        ]
        if heavy:
            coords += [
                (18, 14, 36, 58), (70, 10, 88, 54), (110, 16, 128, 62),
                (40, 70, 56, 112), (150, 70, 158, 110),
            ]
        for x1, y1, x2, y2 in coords:
            streaks.append(
                f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                f'stroke="{color}" stroke-width="{width}" opacity="{opacity}" '
                f'stroke-linecap="round"/>'
            )
        lightning = ""
        if heavy:
            lightning = (
                '<path d="M92,8 L84,28 L90,28 L80,50" fill="none" '
                'stroke="#efe4b8" stroke-width="1.8" opacity="0.55" '
                'stroke-linejoin="round" stroke-linecap="round"/>'
            )
        return "\n  " + lightning + "\n  " + "\n  ".join(streaks) + "\n"
    if weather == "snow":
        # A soft cap along the roof ridge, plus falling flakes.
        cap = (
            '<path d="M30,60 L80,24 L130,60 L124,58 L80,30 L36,58 Z" '
            'fill="#f2efe8" opacity="0.92"/>'
            '<ellipse cx="80" cy="30" rx="10" ry="5" fill="#f7f4ee"/>'
            '<rect x="107" y="32" width="14" height="6" fill="#f2efe8" opacity="0.9"/>'
        )
        flakes = []
        spots = [
            (18, 16, 2.2), (40, 10, 1.6), (58, 22, 2.0), (92, 8, 1.8),
            (114, 18, 2.1), (138, 12, 1.7), (150, 28, 1.5), (24, 48, 1.4),
            (48, 40, 1.8), (128, 44, 1.6), (18, 80, 1.5), (146, 72, 1.7),
            (36, 108, 1.6), (70, 100, 1.3), (118, 112, 1.8), (152, 100, 1.4),
            (10, 130, 1.5), (88, 128, 1.6), (140, 138, 1.4), (54, 148, 1.3),
        ]
        for x, y, r in spots:
            flakes.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#f4f1ea" opacity="0.9"/>')
        return "\n  " + cap + "\n  " + "\n  ".join(flakes) + "\n"
    return ""


def svg_cabin(weather: str | None = None, fire: bool = False) -> str:
    weather = (weather or "sun").strip().lower()
    if weather not in {"rain", "snow", "storm", "cloud", "sun"}:
        weather = "sun"
    ground, sky = _cabin_sky(weather)
    overlay = _cabin_weather_overlay(weather)
    fire_bit = ""
    if fire:
        # Extra chimney smoke only — the weather/ground colours stay the same.
        fire_bit = (
            f'<path d="M111,24 q8,-16 18,-8" stroke="{P["smoke"]}" stroke-width="4" '
            f'fill="none" opacity="0.7" stroke-linecap="round"/>'
            f'<path d="M122,16 q8,-12 14,-4" stroke="{P["smoke"]}" stroke-width="3" '
            f'fill="none" opacity="0.45" stroke-linecap="round"/>'
        )
    body = f"""
  <rect width="{SIZE}" height="{SIZE}" fill="{ground}"/>
  <rect width="{SIZE}" height="70" fill="{sky}"/>
  <ellipse cx="80" cy="130" rx="78" ry="28" fill="{P["soil_dark"]}"/>
  <rect x="0" y="118" width="160" height="42" fill="{P["soil"]}"/>
  <path d="M0,118 Q40,110 80,116 Q120,122 160,112 L160,130 L0,130 Z" fill="{P["tilled"]}"/>
  <!-- lantern glow behind the cabin -->
  <ellipse cx="108" cy="88" rx="28" ry="22" fill="{P["glow"]}" opacity="0.35"/>
  <ellipse cx="108" cy="88" rx="16" ry="14" fill="{P["glow_soft"]}" opacity="0.45"/>
  <!-- cabin body -->
  <rect x="36" y="58" width="88" height="62" fill="{P["cabin_wall"]}" stroke="{P["cabin_trim"]}" stroke-width="2"/>
  <rect x="36" y="88" width="88" height="8" fill="{P["cabin_wall_d"]}" opacity="0.4"/>
  <!-- roof -->
  <polygon points="28,62 80,22 132,62" fill="{P["roof"]}"/>
  <polygon points="28,62 80,22 80,30 40,62" fill="{P["roof_ridge"]}" opacity="0.45"/>
  <rect x="108" y="34" width="12" height="22" fill="{P["chimney"]}"/>
  <path d="M111,28 q5,-10 12,-6" stroke="{P["smoke"]}" stroke-width="3" fill="none" opacity="0.55" stroke-linecap="round"/>
  <path d="M118,22 q6,-8 11,-3" stroke="{P["smoke"]}" stroke-width="2.2" fill="none" opacity="0.35" stroke-linecap="round"/>
  <!-- door -->
  <rect x="50" y="82" width="20" height="38" rx="2" fill="{P["door"]}"/>
  <circle cx="66" cy="102" r="1.6" fill="{P["glow"]}"/>
  <rect x="48" y="118" width="24" height="5" fill="{P["step"]}"/>
  <!-- lantern window -->
  <rect x="92" y="76" width="22" height="22" fill="{P["window_in"]}" stroke="{P["cabin_trim"]}" stroke-width="2"/>
  <rect x="93" y="77" width="20" height="20" fill="{P["glow"]}"/>
  <rect x="93" y="77" width="20" height="20" fill="{P["glow2"]}" opacity="0.6"/>
  <line x1="103" y1="77" x2="103" y2="97" stroke="{P["cabin_trim"]}" stroke-width="1.4"/>
  <line x1="93" y1="87" x2="113" y2="87" stroke="{P["cabin_trim"]}" stroke-width="1.4"/>
  <!-- hanging lantern in the window -->
  <path d="M103,80 v3" stroke="{P["cabin_trim"]}" stroke-width="1"/>
  <path d="M99,83 l8,0 l1,6 l-10,0 z" fill="#e8a020" stroke="#6a3a10" stroke-width="0.7"/>
  <circle cx="103" cy="87" r="2" fill="{P["glow_soft"]}"/>
  {fire_bit}
  {overlay}
"""
    return _svg(body)


def svg_unknown(key: str) -> str:
    safe = (
        key.replace("&", "")
        .replace("<", "")
        .replace(">", "")
        .replace('"', "")
        .replace("'", "")
    )
    return _svg(
        f'<rect width="{SIZE}" height="{SIZE}" fill="#3a2a20"/>'
        f'<text x="80" y="84" text-anchor="middle" fill="#e8d8c0" '
        f'font-size="12" font-family="serif">{safe}</text>'
    )


def _weed_clump(x: int, y: int, fuller: bool = False, flip: bool = False) -> str:
    """One small corner dandelion. Coordinates are the base of the rosette."""
    leaf, dark, tip, flower, gold = "#3f6e32", "#2a4f24", "#5a8a30", "#e8c02a", "#d49a1c"
    sdir = -1 if flip else 1
    parts = [
        f'<path d="M{x},{y} Q{x-10*sdir},{y-6} {x-16*sdir},{y-4} L{x-11*sdir},{y-8} '
        f'Q{x-6*sdir},{y-6} {x},{y}" fill="{leaf}"/>',
        f'<path d="M{x},{y} Q{x-4*sdir},{y-12} {x-8*sdir},{y-18} L{x-3*sdir},{y-14} '
        f'Q{x-2*sdir},{y-8} {x},{y}" fill="{tip}"/>',
        f'<path d="M{x},{y} Q{x+6*sdir},{y-8} {x+14*sdir},{y-8} L{x+8*sdir},{y-12} '
        f'Q{x+4*sdir},{y-6} {x},{y}" fill="{leaf}"/>',
    ]
    if fuller:
        parts.append(
            f'<path d="M{x},{y} L{x+2*sdir},{y-22}" stroke="{dark}" stroke-width="1.6" fill="none"/>'
        )
        parts.append(f'<circle cx="{x+2*sdir}" cy="{y-24}" r="4.2" fill="{flower}"/>')
        parts.append(f'<circle cx="{x+2*sdir}" cy="{y-24}" r="1.6" fill="{gold}"/>')
        parts.append(
            f'<path d="M{x},{y} L{x+10*sdir},{y-14}" stroke="{dark}" stroke-width="1.3" fill="none"/>'
        )
        parts.append(f'<circle cx="{x+10*sdir}" cy="{y-16}" r="3.1" fill="{flower}"/>')
    else:
        parts.append(
            f'<path d="M{x},{y} L{x},{y-12}" stroke="{dark}" stroke-width="1.2" fill="none"/>'
        )
        parts.append(f'<ellipse cx="{x}" cy="{y-14}" rx="1.6" ry="2.4" fill="{dark}"/>')
    return "\n".join(parts)


def _fertilizer_overlay(kind: str | None) -> str:
    """Little teal/green granules on the dirt, under the crop."""
    if kind == "yield":
        fill, hi = "#2a6b2a", "#9ad48a"
    elif kind == "growth":
        fill, hi = "#2a5a6b", "#8ad4ce"
    else:
        fill, hi = "#1f6b5a", "#7dcec0"
    # Scattered near the soil surface, kept out of the crop's centre.
    spots = (
        (28, 118, 3.2), (48, 132, 2.6), (72, 124, 3.0), (96, 136, 2.4),
        (118, 120, 3.1), (138, 130, 2.5), (40, 108, 2.2), (86, 112, 2.8),
        (124, 108, 2.3), (62, 140, 2.7), (108, 142, 2.2), (22, 136, 2.0),
    )
    parts = []
    for x, y, r in spots:
        parts.append(f'<ellipse cx="{x}" cy="{y}" rx="{r}" ry="{r * 0.7}" fill="{fill}" opacity="0.9"/>')
        parts.append(
            f'<ellipse cx="{x - 0.6}" cy="{y - 0.5}" rx="{r * 0.35}" ry="{r * 0.25}" '
            f'fill="{hi}" opacity="0.7"/>'
        )
    return "\n".join(parts)


def _herbicide_overlay() -> str:
    """Faint pale-mint dust along the tile edges, plus a few white specks in the lower-left weed corner."""
    mint, speck = "#c8ead8", "#f7fff9"
    parts = [
        f'<rect x="2" y="2" width="156" height="8" fill="{mint}" opacity="0.28"/>',
        f'<rect x="2" y="150" width="156" height="8" fill="{mint}" opacity="0.28"/>',
        f'<rect x="2" y="10" width="8" height="140" fill="{mint}" opacity="0.28"/>',
        f'<rect x="150" y="10" width="8" height="140" fill="{mint}" opacity="0.28"/>',
    ]
    for x, y, r in ((18, 138, 1.4), (28, 146, 1.1), (36, 140, 1.2), (22, 148, 0.9)):
        parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{speck}" opacity="0.7"/>')
    return "\n".join(parts)


def _sprinkler_overlay(placed: dict | None) -> str:
    """A small post in the lower-middle of the tile, with a line cue for iron orientation."""
    placed = placed or {}
    tier = placed.get("tier") or "copper"
    if tier == "gold":
        body, hi = "#b8892a", "#f3d789"
    elif tier == "iron":
        body, hi = "#6a7a88", "#d5dde4"
    else:
        body, hi = "#8a5a32", "#e0b589"
    parts = [
        f'<rect x="76" y="108" width="8" height="22" rx="1.5" fill="{body}"/>',
        f'<rect x="72" y="104" width="16" height="6" rx="1.5" fill="{hi}"/>',
        f'<circle cx="80" cy="104" r="3.2" fill="{hi}"/>',
    ]
    if tier == "iron":
        if placed.get("orientation") == "vertical":
            parts.append('<line x1="80" y1="92" x2="80" y2="136" stroke="#9ec8e8" stroke-width="1.6" opacity="0.85"/>')
        else:
            parts.append('<line x1="58" y1="112" x2="102" y2="112" stroke="#9ec8e8" stroke-width="1.6" opacity="0.85"/>')
    return "\n".join(parts)


def _weed_overlay(weedy: bool = False) -> str:
    """Weeds sit in the lower corners so they stay visible beside a crop."""
    left = _weed_clump(22, 140, fuller=weedy)
    if not weedy:
        return left
    return left + "\n" + _weed_clump(138, 136, fuller=False, flip=True)


def vine_leaf_elements(pts: list[tuple[float, float]], direction: str) -> list[dict]:
    """Upright (never rotated) leaf marks along a stem, in 160-space.

    Each element is either
    ``{"type": "ellipse", "cx", "cy", "rx", "ry", "fill", "opacity"}``
    or ``{"type": "path", "d", "stroke", "width", "opacity"}``.
    Vertical runners get clusters beside the stem; all leaflets point up.
    """
    vertical = direction in {"north", "south"}
    interior = pts[1:-1] if len(pts) > 2 else list(pts)
    if not interior:
        return []
    picks = [interior[0], interior[-1]] if len(interior) >= 2 else interior
    leaf = P["leaf3"]
    mid = P["leaf"]
    elements: list[dict] = []
    for i, (x, y) in enumerate(picks[:2]):
        if vertical:
            side = -1 if i % 2 == 0 else 1
            cx, cy = x + side * 11, y
            flip = side
        else:
            cx, cy = x, y - 1
            flip = 1 if i % 2 == 0 else -1
        s = 1.0 if i == 0 else 0.86
        elements.extend([
            {"type": "ellipse", "cx": cx, "cy": cy - 7.2 * s, "rx": 4.1 * s, "ry": 7.4 * s, "fill": leaf, "opacity": 1.0},
            {"type": "ellipse", "cx": cx - 6.4 * flip * s, "cy": cy - 4.2 * s, "rx": 3.4 * s, "ry": 6.0 * s, "fill": mid, "opacity": 1.0},
            {"type": "ellipse", "cx": cx + 6.2 * flip * s, "cy": cy - 4.6 * s, "rx": 3.2 * s, "ry": 5.6 * s, "fill": leaf, "opacity": 0.95},
            {"type": "path", "d": f"M{cx:.1f},{cy - 1.5 * s:.1f} L{cx:.1f},{cy - 12.2 * s:.1f}", "stroke": "#3a5a28", "width": 0.7 * s, "opacity": 0.55},
            {"type": "path", "d": f"M{cx + 8.5 * flip * s:.1f},{cy - 5.5 * s:.1f} C{cx + 10.5 * flip * s:.1f},{cy - 10.0 * s:.1f} {cx + 10.0 * flip * s:.1f},{cy - 13.5 * s:.1f} {cx + 12.5 * flip * s:.1f},{cy - 15.5 * s:.1f}", "stroke": "#4a5a20", "width": 1.05 * s, "opacity": 1.0},
        ])
    return elements


def _vine_leaf_bits(pts: list[tuple[float, float]], direction: str) -> str:
    bits = []
    for el in vine_leaf_elements(pts, direction):
        if el["type"] == "ellipse":
            op = "" if el.get("opacity", 1) >= 0.999 else f' opacity="{el["opacity"]}"'
            bits.append(
                f'<ellipse cx="{el["cx"]:.1f}" cy="{el["cy"]:.1f}" '
                f'rx="{el["rx"]:.1f}" ry="{el["ry"]:.1f}" fill="{el["fill"]}"{op}/>'
            )
        else:
            bits.append(
                f'<path d="{el["d"]}" fill="none" stroke="{el["stroke"]}" '
                f'stroke-width="{el["width"]:.2f}" stroke-linecap="round" '
                f'opacity="{el["opacity"]}"/>'
            )
    return "".join(bits)


def _vine_overlay(direction: str, outgoing: bool = False) -> str:
    """A strawberry runner vine: stem follows mother-to-child; leaves always face up."""
    pts = vine_stem_points(direction, outgoing=outgoing)
    path = " ".join(
        ("M" if i == 0 else "L") + f"{x:.0f},{y:.0f}" for i, (x, y) in enumerate(pts)
    )
    leaves = _vine_leaf_bits(pts, direction)
    stem = (
        f'<path d="{path}" fill="none" stroke="#4a5a20" stroke-width="2.4" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        f'<path d="{path}" fill="none" stroke="#8a8a38" stroke-width="1.1" '
        f'stroke-linecap="round" opacity="0.7"/>'
    )
    ident = f"vine-out-{direction}" if outgoing else f"vine-{direction}"
    return f'<g id="{ident}">\n  {stem}\n  {leaves}\n</g>'



def _elevator_key_suffix(tile: dict) -> str:
    """Sprite key tail for the elevator tile: car, stop or platform, plus _car once repaired."""
    kind = tile.get("elevator")
    if kind == "car":
        return "_elevator"
    if kind in {"stop", "platform"}:
        return f"_elevator_{kind}" + ("_car" if tile.get("elevator_ok") else "")
    return ""


_ELEVATOR_KEY_SUFFIXES = (
    ("_elevator_platform_car", ("platform", True)),
    ("_elevator_platform", ("platform", False)),
    ("_elevator_stop_car", ("stop", True)),
    ("_elevator_stop", ("stop", False)),
    ("_elevator", ("car", True)),
)


def _parse_mine_sprite_key(key: str) -> dict | None:
    raw = key or ""
    rock = None
    ladder = shaft = lantern = False
    elevator = None
    elevator_car = False
    slime = drop = None
    at = raw.rfind("_drop_")
    if at != -1:
        drop = raw[at + len("_drop_"):] or None
        raw = raw[:at]
    at = raw.rfind("_slime_")
    if at != -1:
        slime = raw[at + len("_slime_"):] or "grey"
        raw = raw[:at]
    for ore, suffix in (
        ("copper", "_rock_copper"),
        ("iron", "_rock_iron"),
        ("gold", "_rock_gold"),
        ("runestone", "_rock_runestone"),
    ):
        if raw.endswith(suffix):
            rock = ore + "_ore"
            raw = raw[: -len(suffix)]
            break
    if raw.endswith("_rock"):
        rock = "stone"
        raw = raw[: -len("_rock")]
    for suffix, (ekind, ecar) in _ELEVATOR_KEY_SUFFIXES:
        if raw.endswith(suffix):
            elevator, elevator_car = ekind, ecar
            raw = raw[: -len(suffix)]
            break
    if raw.endswith("_lantern"):
        lantern = True
        raw = raw[: -len("_lantern")]
    if raw.endswith("_shaft"):
        shaft = True
        raw = raw[: -len("_shaft")]
    ladder_up = False
    if raw.endswith("_ladder_up"):
        ladder_up = True
        raw = raw[: -len("_ladder_up")]
    if raw.endswith("_ladder"):
        ladder = True
        raw = raw[: -len("_ladder")]
    if raw not in {"mine_floor", "mine_safe"}:
        return None
    return {
        "kind": raw,
        "type": raw,
        "rock": rock,
        "ladder": "open" if ladder else None,
        "ladder_up": ladder_up,
        "exit": shaft or ladder_up,
        "shaft": shaft,
        "lantern": lantern,
        "elevator": elevator,
        "elevator_car": elevator_car,
        "slime": slime,
        "drop": drop,
        "mine": True,
    }


def _mine_ground(safe: bool = False) -> str:
    fill, dark, fleck = ("#4a4034", "#2a241c", "#6a5a44") if not safe else ("#4a4638", "#3a3428", "#c9a227")
    bits = [
        f'<rect width="160" height="160" fill="{fill}"/>',
        f'<path d="M0 30 L 40 0 L 80 24 L 120 4 L 160 28 L 160 0 L 0 0 Z" fill="{dark}" opacity="0.35"/>',
        f'<circle cx="28" cy="48" r="3" fill="{fleck}" opacity="0.5"/>',
        f'<circle cx="120" cy="90" r="2.5" fill="{fleck}" opacity="0.45"/>',
        f'<circle cx="70" cy="130" r="3" fill="{fleck}" opacity="0.4"/>',
    ]
    return "\n".join(bits)


def _rock_overlay(kind: str | None) -> str:
    body = (
        '<ellipse cx="80" cy="108" rx="28" ry="18" fill="#5a5348"/>'
        '<ellipse cx="70" cy="100" rx="16" ry="12" fill="#6e675c"/>'
        '<ellipse cx="92" cy="102" rx="14" ry="11" fill="#4a443c"/>'
    )
    if kind == "runestone_ore":
        return (
            '<ellipse cx="80" cy="108" rx="26" ry="16" fill="#3a4654"/>'
            '<ellipse cx="80" cy="100" rx="22" ry="20" fill="#6a7a8c"/>'
            '<ellipse cx="80" cy="98" rx="16" ry="14" fill="#8aa0b4"/>'
            '<ellipse cx="72" cy="92" rx="6" ry="4" fill="#d0e0ec" opacity="0.7"/>'
        )
    if kind == "copper_ore":
        body += '<circle cx="72" cy="100" r="4" fill="#b87333"/><circle cx="90" cy="108" r="3" fill="#c9843a"/>'
    elif kind == "iron_ore":
        body += '<circle cx="72" cy="100" r="4" fill="#8a96a0"/><circle cx="90" cy="108" r="3" fill="#6a7380"/>'
    elif kind == "gold_ore":
        body += '<circle cx="72" cy="100" r="4" fill="#e8b86a"/><circle cx="90" cy="108" r="3" fill="#ffcc66"/>'
    return body


def _ladder_overlay() -> str:
    # Ladder into the ground, framed by a square of beams.
    return (
        '<rect x="44" y="44" width="72" height="72" fill="#1a1410"/>'
        '<rect x="40" y="40" width="80" height="10" fill="#6b4a2b"/>'
        '<rect x="40" y="110" width="80" height="10" fill="#6b4a2b"/>'
        '<rect x="40" y="40" width="10" height="80" fill="#6b4a2b"/>'
        '<rect x="110" y="40" width="10" height="80" fill="#6b4a2b"/>'
        '<rect x="64" y="52" width="6" height="68" fill="#8a6a44"/>'
        '<rect x="90" y="52" width="6" height="68" fill="#8a6a44"/>'
        '<rect x="64" y="64" width="32" height="5" fill="#c4a574"/>'
        '<rect x="64" y="80" width="32" height="5" fill="#c4a574"/>'
        '<rect x="64" y="96" width="32" height="5" fill="#c4a574"/>'
    )


def _shaft_overlay() -> str:
    # Mineshaft door seen from inside the tunnel.
    return (
        '<ellipse cx="80" cy="86" rx="44" ry="48" fill="#2a2018"/>'
        '<rect x="56" y="58" width="48" height="58" rx="2" fill="#6b4a2b"/>'
        '<rect x="60" y="62" width="40" height="10" fill="#8a6a44"/>'
        '<rect x="60" y="76" width="40" height="10" fill="#8a6a44"/>'
        '<rect x="60" y="90" width="40" height="10" fill="#8a6a44"/>'
        '<circle cx="90" cy="88" r="2" fill="#c4a574"/>'
    )


def _ladder_up_overlay() -> str:
    # A ladder ending in midair (the way up on floors 2+).
    return (
        '<rect x="62" y="8" width="8" height="100" fill="#6b4a2b"/>'
        '<rect x="90" y="8" width="8" height="100" fill="#6b4a2b"/>'
        '<rect x="62" y="24" width="36" height="6" fill="#8a6a44"/>'
        '<rect x="62" y="44" width="36" height="6" fill="#8a6a44"/>'
        '<rect x="62" y="64" width="36" height="6" fill="#8a6a44"/>'
        '<rect x="62" y="84" width="36" height="6" fill="#8a6a44"/>'
    )


def _lantern_overlay() -> str:
    return (
        '<rect x="74" y="70" width="12" height="8" fill="#4a3a28"/>'
        '<rect x="72" y="78" width="16" height="22" rx="2" fill="#e8b86a"/>'
        '<rect x="76" y="100" width="8" height="10" fill="#4a3a28"/>'
        '<circle cx="80" cy="88" r="5" fill="#fff4c8" opacity="0.9"/>'
    )


def _elevator_overlay(small: bool = False) -> str:
    """The elevator car. On a stop it is drawn smaller so the shaft shows around it."""
    car = (
        '<rect x="52" y="50" width="56" height="70" rx="4" fill="#3a4a52"/>'
        '<rect x="58" y="56" width="44" height="52" fill="#1f2a30"/>'
        '<rect x="70" y="74" width="20" height="6" fill="#c9a227"/>'
        '<rect x="64" y="120" width="32" height="8" fill="#2a241c"/>'
    )
    if small:
        return f'<g transform="translate(80 80) scale(0.5) translate(-80 -85)">{car}</g>'
    return car


@functools.lru_cache(maxsize=4)
def _classic_elevator_image(kind: str) -> str | None:
    """The classic elevator stop or final platform (PIL-drawn, see static/classic/sources) as an <image>."""
    if kind not in {"stop", "platform"}:
        return None
    uri = _classic_item_png(CLASSIC_MINE, f"mine_elevator_{kind}")
    if not uri:
        return None
    return f'<image href="{uri}" x="0" y="0" width="{SIZE}" height="{SIZE}"/>'


def _slime_overlay(kind: str | None = None) -> str:
    # Simple grey blob; later slime types can tint this.
    body = (
        '<ellipse cx="80" cy="118" rx="28" ry="8" fill="#2a2a2a" opacity="0.25"/>'
        '<ellipse cx="80" cy="100" rx="30" ry="22" fill="#6a6a6e"/>'
        '<ellipse cx="80" cy="94" rx="24" ry="16" fill="#8a8a90"/>'
        '<circle cx="70" cy="94" r="4" fill="#2a2a30"/>'
        '<circle cx="90" cy="94" r="4" fill="#2a2a30"/>'
        '<circle cx="69" cy="93" r="1.4" fill="#e8e8ec"/>'
        '<circle cx="89" cy="93" r="1.4" fill="#e8e8ec"/>'
    )
    return body


def _drop_overlay(item: str | None) -> str:
    if item == "goo":
        return (
            '<ellipse cx="118" cy="126" rx="14" ry="7" fill="#5a5a60"/>'
            '<ellipse cx="116" cy="124" rx="8" ry="4" fill="#8a8a90"/>'
        )
    return ""


def svg_mine_tile(info: dict) -> str:
    layers = [_mine_ground(safe=info.get("type") == "mine_safe" or info.get("kind") == "mine_safe")]
    if info.get("rock"):
        layers.append(_rock_overlay(info.get("rock")))
    if info.get("ladder") == "open":
        layers.append(_ladder_overlay())
    if info.get("ladder_up"):
        layers.append(_ladder_up_overlay())
    elif info.get("exit") or info.get("shaft"):
        layers.append(_shaft_overlay())
    if info.get("lantern"):
        layers.append(_lantern_overlay())
    ekind = info.get("elevator")
    if ekind in {"stop", "platform"}:
        art = _classic_elevator_image(ekind)
        if art:
            layers.append(art)
        if info.get("elevator_car"):
            layers.append(_elevator_overlay(small=True))
    elif ekind:
        layers.append(_elevator_overlay())
    if info.get("drop"):
        drop = _drop_overlay(info.get("drop"))
        if drop:
            layers.append(drop)
    if info.get("slime"):
        layers.append(_slime_overlay(info.get("slime")))
    return _svg("\n".join(layers))


def _hills_ground(kind: str, snow: bool = False) -> str:
    # Warm grassy hillside, slightly greener than farm soil.
    if kind == "hillside":
        fill, dark, tuft = ("#6b7a3a", "#4d5c28", "#8a9a4a")
    elif kind == "mine_entrance":
        fill, dark, tuft = ("#5a5340", "#3a3428", "#6e6754")
    else:
        fill, dark, tuft = ("#6a8a42", "#4a6a2a", "#8aaa58")
    if snow:
        fill, dark, tuft = ("#d8dce6", "#9aa6b8", "#c8c8b8")
    bits = [
        f'<rect width="160" height="160" fill="{fill}"/>',
        f'<path d="M0 118 C 40 108, 80 128, 160 116 L 160 160 L 0 160 Z" fill="{dark}" opacity="0.35"/>',
        f'<circle cx="22" cy="28" r="6" fill="{tuft}" opacity="0.8"/>',
        f'<circle cx="138" cy="24" r="7" fill="{tuft}" opacity="0.75"/>',
        f'<circle cx="28" cy="138" r="5" fill="{tuft}" opacity="0.7"/>',
        f'<circle cx="132" cy="142" r="6" fill="{tuft}" opacity="0.7"/>',
    ]
    if kind == "hillside" and not snow:
        bits.append(f'<path d="M0 70 Q 80 40 160 78" fill="none" stroke="{dark}" stroke-width="10" opacity="0.25"/>')
    if snow:
        bits.append('<circle cx="50" cy="40" r="2" fill="#f7f9fc" opacity="0.9"/>')
        bits.append('<circle cx="110" cy="60" r="2.2" fill="#f7f9fc" opacity="0.85"/>')
        bits.append('<circle cx="70" cy="100" r="1.8" fill="#f7f9fc" opacity="0.8"/>')
    return "\n".join(bits)


@functools.lru_cache(maxsize=64)
def _classic_tree_image(kind: str, stage: str, snow: bool, *, nuts: bool = False) -> str | None:
    """The classic per-kind tree art (PIL-drawn, see static/classic/sources) as an <image>."""
    if kind not in TREE_KINDS or stage not in TREE_KIND_STAGES:
        return None
    extra = "_nuts" if nuts else ""
    path = CLASSIC_TREES / f"tree_{kind}_{stage}{extra}{'_snow' if snow else ''}.png"
    try:
        data = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return None
    return f'<image href="data:image/png;base64,{data}" x="0" y="0" width="{SIZE}" height="{SIZE}"/>'


@functools.lru_cache(maxsize=32)
def _classic_item_png(folder: Path, name: str) -> str | None:
    """A classic item PNG as a base64 data URI."""
    path = folder / f"{name}.png"
    try:
        return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return None


def _classic_wood_png(name: str) -> str | None:
    """A classic wood PNG (log bundle or cabin floor) as a base64 data URI."""
    return _classic_item_png(CLASSIC_WOOD, name)


def _classic_seed_png(name: str) -> str | None:
    """A classic tree-seed PNG as a base64 data URI."""
    return _classic_item_png(CLASSIC_SEEDS, name)


def _classic_ring_png(name: str) -> str | None:
    """A classic pure-runestone or ring PNG as a base64 data URI."""
    return _classic_item_png(CLASSIC_RINGS, name)


def _harvestable_chestnut(info: dict | None) -> bool:
    """True when this tile is a grown chestnut with a dropped chestnut under it."""
    info = info or {}
    return (
        info.get("tree") == "grown"
        and info.get("tree_kind") == "chestnut"
        and info.get("forage") == "chestnut"
    )


def _tree_overlay(stage: str, kind: str | None = None, snow: bool = False, *, nuts: bool = False) -> str:
    if kind:
        art = _classic_tree_image(kind, stage, bool(snow), nuts=bool(nuts))
        if art:
            return art
        if nuts:
            art = _classic_tree_image(kind, stage, bool(snow), nuts=False)
        if art:
            return art
    if stage == "stump":
        return (
            '<ellipse cx="80" cy="108" rx="18" ry="8" fill="#5a3a22"/>'
            '<rect x="66" y="86" width="28" height="22" rx="4" fill="#6b4a2b"/>'
            '<ellipse cx="80" cy="86" rx="14" ry="5" fill="#8a6a44"/>'
        )
    if stage == "mushroom_log":
        return (
            '<ellipse cx="80" cy="116" rx="34" ry="9" fill="#5a3a22"/>'
            '<rect x="48" y="104" width="64" height="16" rx="8" fill="#6b4a2b"/>'
            '<ellipse cx="48" cy="112" rx="8" ry="10" fill="#c4a06a"/>'
            '<ellipse cx="48" cy="112" rx="5" ry="6" fill="#8a6a44"/>'
            '<ellipse cx="112" cy="112" rx="8" ry="10" fill="#5a3a22"/>'
        )
    if stage == "sapling":
        return (
            '<rect x="77" y="90" width="6" height="28" rx="2" fill="#6b4a2b"/>'
            '<circle cx="80" cy="84" r="14" fill="#3d6b38"/>'
            '<circle cx="70" cy="90" r="8" fill="#4a7a40"/>'
            '<circle cx="90" cy="90" r="8" fill="#4a7a40"/>'
        )
    if stage == "young":
        return (
            '<rect x="74" y="80" width="12" height="40" rx="3" fill="#5a3a22"/>'
            '<circle cx="80" cy="70" r="28" fill="#2f5c2c"/>'
            '<circle cx="60" cy="82" r="16" fill="#3d6b38"/>'
            '<circle cx="100" cy="82" r="16" fill="#3d6b38"/>'
        )
    # grown
    return (
        '<rect x="72" y="78" width="16" height="48" rx="4" fill="#4a2e18"/>'
        '<circle cx="80" cy="62" r="40" fill="#2a4e26"/>'
        '<circle cx="50" cy="78" r="22" fill="#3d6b38"/>'
        '<circle cx="110" cy="78" r="22" fill="#3d6b38"/>'
        '<circle cx="80" cy="44" r="18" fill="#355e30"/>'
    )


def _forage_overlay(kind: str) -> str:
    if kind == "chestnut":
        # A dropped chestnut under the tree: a split spiky husk and the glossy nut beside it.
        return (
            '<g transform="translate(-22,6)">'
            '<ellipse cx="62" cy="128" rx="20" ry="4" fill="#2f3a22" opacity="0.35"/>'
            '<path d="M44 124 Q 44 112 54 110 L 52 104 L 57 109 L 58 102 L 61 109 L 65 104 L 64 111 '
            'Q 70 114 68 124 Z" fill="#7a8c3a"/>'
            '<path d="M48 124 Q 49 116 56 115 Q 63 116 64 124 Z" fill="#e8dcb0"/>'
            '<path d="M70 129 Q 66 128 66 121 Q 67 113 74 108 Q 76 106 77 104 Q 78 106 80 108 '
            'Q 87 113 88 121 Q 88 128 84 129 Z" fill="#6b3a1c"/>'
            '<path d="M67 124 Q 77 121 87 124 Q 88 128 84 129 L 70 129 Q 66 128 67 124 Z" fill="#cdb48a"/>'
            '<path d="M72 112 Q 70 116 70 120" fill="none" stroke="#a8693a" stroke-width="2" stroke-linecap="round"/>'
            '<path d="M77 104 L 77 101" stroke="#4a2810" stroke-width="1.5" stroke-linecap="round"/>'
            '</g>'
        )
    if kind == "wild_berry":
        return (
            '<circle cx="58" cy="118" r="6" fill="#8b1e2d"/>'
            '<circle cx="70" cy="122" r="5.5" fill="#a02838"/>'
            '<circle cx="64" cy="110" r="5" fill="#7a1828"/>'
            '<path d="M64 104 C 60 98, 70 98, 66 104" fill="#3d6b38"/>'
        )
    if kind == "wild_mushroom":
        return (
            '<rect x="74" y="112" width="10" height="16" rx="3" fill="#e8d8b8"/>'
            '<ellipse cx="79" cy="110" rx="16" ry="10" fill="#8a5a28"/>'
            '<ellipse cx="74" cy="108" rx="3" ry="2" fill="#f0e0c0" opacity="0.7"/>'
        )
    if kind == "oyster_mushroom":
        return (
            '<ellipse cx="70" cy="102" rx="10" ry="6" fill="#efe4d0"/>'
            '<ellipse cx="80" cy="98" rx="12" ry="7" fill="#e8d8b8"/>'
            '<ellipse cx="90" cy="104" rx="9" ry="5" fill="#ddd0b8"/>'
            '<path d="M70 102 Q 70 112 80 114 Q 90 112 90 104" fill="#d9cbb0"/>'
        )
    if kind == "prairie_crocus":
        # LUM-116: a soft lavender crocus cup with a golden centre.
        return (
            '<g transform="translate(28,0)">'
            '<path d="M58 132 L 52 104 M62 132 L 66 104 M60 132 L 60 100" stroke="#4f6f36" stroke-width="2"/>'
            '<path d="M60 104 C 44 100 36 86 40 74 C 48 80 56 90 60 100 Z" fill="#c3a8e0" stroke="#5b417f" stroke-width="1.5"/>'
            '<path d="M60 104 C 76 100 84 86 80 74 C 72 80 64 90 60 100 Z" fill="#c3a8e0" stroke="#5b417f" stroke-width="1.5"/>'
            '<path d="M60 106 C 50 100 48 82 60 70 C 72 82 70 100 60 106 Z" fill="#d8c6ee" stroke="#5b417f" stroke-width="1.5"/>'
            '<circle cx="60" cy="88" r="3" fill="#f2c14e"/>'
            '</g>'
        )
    if kind == "dandelion":
        # LUM-116: a yellow dandelion head on a hollow stem over jagged leaves.
        return (
            '<g transform="translate(28,0)">'
            '<path d="M60 132 C 48 130 38 126 32 120 L 40 118 L 36 114 L 46 114 L 60 126 Z" fill="#6f9440"/>'
            '<path d="M60 132 C 72 130 82 126 88 120 L 80 118 L 84 114 L 74 114 L 60 126 Z" fill="#6f9440"/>'
            '<path d="M60 130 L 60 96" stroke="#6f9440" stroke-width="2.5"/>'
            '<circle cx="60" cy="88" r="13" fill="#f6c52a" stroke="#b8820e" stroke-width="1.5"/>'
            '<circle cx="60" cy="88" r="5" fill="#e0a41a"/>'
            '</g>'
        )
    # wild onion
    return (
        '<ellipse cx="96" cy="124" rx="8" ry="10" fill="#c8b070"/>'
        '<path d="M96 116 C 90 90, 86 80, 88 72" fill="none" stroke="#3d6b38" stroke-width="3" stroke-linecap="round"/>'
        '<path d="M96 116 C 98 92, 108 82, 112 74" fill="none" stroke="#4a7a40" stroke-width="3" stroke-linecap="round"/>'
        '<path d="M96 116 C 94 94, 100 84, 102 76" fill="none" stroke="#2f5c2c" stroke-width="2.5" stroke-linecap="round"/>'
    )


def _mine_entrance_overlay(closed: bool = True) -> str:
    bits = [
        '<path d="M40 130 L 48 70 Q 80 40 112 70 L 120 130 Z" fill="#2a241c"/>',
        '<path d="M48 126 L 54 76 Q 80 52 106 76 L 112 126 Z" fill="#1a1612"/>',
    ]
    if closed:
        # Boarded planks
        bits.append('<rect x="58" y="72" width="44" height="54" fill="#6b4a2b"/>')
        bits.append('<rect x="58" y="80" width="44" height="4" fill="#4a2e18"/>')
        bits.append('<rect x="58" y="96" width="44" height="4" fill="#4a2e18"/>')
        bits.append('<rect x="58" y="112" width="44" height="4" fill="#4a2e18"/>')
        bits.append('<circle cx="68" cy="88" r="2" fill="#2a1c12"/>')
        bits.append('<circle cx="92" cy="104" r="2" fill="#2a1c12"/>')
    return "\n".join(bits)


def _pond_overlay(frozen: bool) -> str:
    """The classic pond (PIL art in static/classic/fishing), with a plain SVG fallback."""
    uri = _classic_item_png(CLASSIC_FISHING, "hills_pond_frozen" if frozen else "hills_pond")
    if uri:
        return f'<image href="{uri}" x="0" y="0" width="{SIZE}" height="{SIZE}"/>'
    water = "#cfe2ee" if frozen else "#3e7696"
    return (
        '<ellipse cx="80" cy="86" rx="66" ry="50" fill="#7a623e"/>'
        f'<ellipse cx="80" cy="86" rx="58" ry="42" fill="{water}"/>'
    )


def svg_hills_tile(info: dict) -> str:
    typ = info.get("type") or info.get("kind") or "grass"
    if typ == "pond":
        frozen = bool(info.get("frozen"))
        return _svg("\n".join([_hills_ground("grass", frozen), _pond_overlay(frozen)]))
    layers = [_hills_ground(typ, bool(info.get("snow")))]
    if typ == "mine_entrance":
        layers.append(_mine_entrance_overlay(closed=bool(info.get("closed", True))))
    if info.get("tree"):
        nuts = _harvestable_chestnut(info)
        layers.append(_tree_overlay(info["tree"], info.get("tree_kind"), bool(info.get("snow")), nuts=nuts))
        if nuts:
            # Nuts are already in the tree sprite; do not also draw the old forage overlay.
            return _svg("\n".join(layers))
    if info.get("forage"):
        layers.append(_forage_overlay(info["forage"]))
    return _svg("\n".join(layers))



def _parse_cabin_interior_sprite_key(key: str) -> dict | None:
    if not key.startswith("cabin_interior_"):
        return None
    rest = key[len("cabin_interior_"):]
    floor_kind = None
    for name in TREE_KINDS:
        suffix = "_on_" + name
        if rest.endswith(suffix):
            floor_kind = name
            rest = rest[: -len(suffix)]
            break
    pantry = False
    if rest.endswith("_pantry"):
        pantry = True
        rest = rest[: -len("_pantry")]
    fire = False
    if rest.endswith("_lit"):
        fire = True
        rest = rest[: -len("_lit")]
    tier = None
    for name in ("copper", "iron", "gold"):
        suffix = "_" + name
        if rest.endswith(suffix):
            tier = name
            rest = rest[: -len(suffix)]
            break
    stage = None
    if rest.endswith("_crafting") or rest.endswith("_basic"):
        if rest.endswith("_crafting"):
            rest = rest[: -len("_crafting")]
        else:
            rest = rest[: -len("_basic")]
        stage = "crafting"
    if rest.endswith("_single"):
        rest = rest[: -len("_single")]
        stage = "single"
    if rest not in {"floor", "bed", "chest", "fireplace", "door", "kitchen", "table", "stairs", "kotatsu", "kotatsu_cat"}:
        return None
    info = {"kind": "cabin_interior", "tile": rest, "fire": fire}
    if pantry:
        info["pantry"] = True
    if tier:
        info["tier"] = tier
    if stage:
        info["stage"] = stage
    if floor_kind:
        info["floor_kind"] = floor_kind
    return info


def _parse_cellar_interior_sprite_key(key: str) -> dict | None:
    if not key.startswith("cellar_interior_"):
        return None
    rest = key[len("cellar_interior_"):]
    if rest not in {"floor", "stairs"}:
        return None
    return {"kind": "cellar_interior", "tile": rest}


def _cellar_floor_ground() -> str:
    # Classic placeholder: simple cobbles on a warm earth fill.
    stones = []
    layout = [
        (8, 6, 28, 22), (42, 8, 30, 24), (80, 5, 26, 20), (114, 10, 32, 22),
        (6, 36, 24, 20), (36, 38, 34, 24), (76, 34, 28, 22), (112, 40, 30, 20),
        (10, 66, 30, 24), (46, 68, 26, 20), (80, 64, 32, 24), (118, 70, 26, 20),
        (8, 98, 28, 22), (42, 96, 30, 24), (78, 100, 28, 20), (114, 98, 32, 22),
        (12, 128, 32, 22), (50, 126, 28, 24), (86, 130, 30, 20), (122, 128, 26, 22),
    ]
    fills = ("#8a7a62", "#7a6a54", "#94866c", "#6e5e48", "#86785e")
    for i, (x, y, w, h) in enumerate(layout):
        fill = fills[i % len(fills)]
        stones.append(
            f'  <ellipse cx="{x + w/2:.0f}" cy="{y + h/2:.0f}" rx="{w/2:.0f}" ry="{h/2:.0f}" '
            f'fill="{fill}" stroke="#4a3c2c" stroke-width="1.2"/>'
        )
    return (
        '  <rect width="160" height="160" fill="#5a4a38"/>\n'
        + "\n".join(stones)
        + "\n"
    )


def _cellar_stairs_overlay(going: str = "up") -> str:
    label = "UP" if going == "up" else "DOWN"
    return (
        '  <rect x="44" y="18" width="72" height="124" rx="4" fill="#3a3026" stroke="#2a2018" stroke-width="2"/>\n'
        '  <rect x="50" y="28" width="60" height="16" fill="#6a5a44"/>\n'
        '  <rect x="54" y="48" width="52" height="16" fill="#5e4e3a"/>\n'
        '  <rect x="58" y="68" width="44" height="16" fill="#524232"/>\n'
        '  <rect x="62" y="88" width="36" height="16" fill="#463628"/>\n'
        '  <rect x="66" y="108" width="28" height="16" fill="#3a2c20"/>\n'
        f'  <text x="80" y="150" text-anchor="middle" font-size="11" fill="#d8c8a8">{label}</text>\n'
    )


def _cabin_stairs_overlay() -> str:
    return _cellar_stairs_overlay("down")


def svg_cellar_interior(info: dict) -> str:
    tile = (info or {}).get("tile") or "floor"
    body = _cellar_floor_ground()
    if tile == "stairs":
        body += _cellar_stairs_overlay("up")
    return _svg(body)


def _cabin_floor_ground() -> str:
    return """
  <rect width="160" height="160" fill="#c4a06a"/>
  <rect x="0" y="0" width="160" height="160" fill="#d8b07a"/>
  <g stroke="#8a5a28" stroke-width="1.2" opacity="0.45">
    <line x1="0" y1="20" x2="160" y2="20"/>
    <line x1="0" y1="40" x2="160" y2="40"/>
    <line x1="0" y1="60" x2="160" y2="60"/>
    <line x1="0" y1="80" x2="160" y2="80"/>
    <line x1="0" y1="100" x2="160" y2="100"/>
    <line x1="0" y1="120" x2="160" y2="120"/>
    <line x1="0" y1="140" x2="160" y2="140"/>
  </g>
  <g stroke="#6b3e16" stroke-width="0.8" opacity="0.2">
    <line x1="40" y1="0" x2="40" y2="20"/>
    <line x1="110" y1="20" x2="110" y2="40"/>
    <line x1="28" y1="40" x2="28" y2="60"/>
    <line x1="96" y1="80" x2="96" y2="100"/>
    <line x1="52" y1="120" x2="52" y2="140"/>
  </g>
"""


def _cabin_interior_overlay(tile: str, fire: bool = False, tier: str | None = None, stage: str | None = None) -> str:
    if tile == "bed":
        if str(stage or "").strip().lower() in {"single", "singles"}:
            def _single(x: int) -> str:
                return f"""
  <rect x="{x}" y="16" width="62" height="126" rx="7" fill="#6b3a28" stroke="#3a1c12" stroke-width="2"/>
  <rect x="{x + 5}" y="40" width="52" height="94" rx="5" fill="#7a8eae"/>
  <rect x="{x + 5}" y="40" width="52" height="16" fill="#efe4d0"/>
  <rect x="{x + 9}" y="22" width="44" height="16" rx="5" fill="#f4ece0" stroke="#c8b89a" stroke-width="1"/>
  <path d="M{x + 5},112 q26,12 52,0" fill="none" stroke="#5a6a86" stroke-width="2"/>
"""
            return _single(14) + _single(84)
        return """
  <rect x="14" y="18" width="132" height="100" rx="8" fill="#6b3a28" stroke="#3a1c12" stroke-width="2"/>
  <rect x="20" y="36" width="120" height="76" rx="6" fill="#c45a5a"/>
  <rect x="20" y="36" width="120" height="18" fill="#efe4d0"/>
  <rect x="24" y="22" width="44" height="18" rx="5" fill="#f4ece0" stroke="#c8b89a" stroke-width="1"/>
  <rect x="92" y="22" width="44" height="18" rx="5" fill="#f4ece0" stroke="#c8b89a" stroke-width="1"/>
  <path d="M20,92 q60,18 120,0" fill="none" stroke="#8a2e32" stroke-width="3"/>
"""
    if tile == "chest":
        band = {
            "copper": "#b87333",
            "iron": "#6a6d72",
            "gold": "#d4a017",
        }.get(str(tier or "wood").strip().lower(), "#4a3a30")
        return f"""
  <rect x="36" y="70" width="88" height="54" rx="6" fill="#8a5520" stroke="#3a2414" stroke-width="2"/>
  <rect x="36" y="62" width="88" height="22" rx="6" fill="#a46828" stroke="#3a2414" stroke-width="2"/>
  <rect x="36" y="62" width="10" height="62" fill="{band}" stroke="#3a2414" stroke-width="1"/>
  <rect x="114" y="62" width="10" height="62" fill="{band}" stroke="#3a2414" stroke-width="1"/>
  <rect x="36" y="108" width="16" height="16" fill="{band}" stroke="#3a2414" stroke-width="1"/>
  <rect x="108" y="108" width="16" height="16" fill="{band}" stroke="#3a2414" stroke-width="1"/>
  <rect x="70" y="78" width="20" height="14" rx="3" fill="{band}" stroke="#3a2414" stroke-width="1.4"/>
  <line x1="44" y1="96" x2="116" y2="96" stroke="#3a2414" stroke-width="1.5" opacity="0.5"/>
"""
    if tile == "fireplace":
        glow = "#f0a030" if fire else "#2a2420"
        flame = ""
        if fire:
            flame = """
  <path d="M80,108 c-8,-16 -4,-28 0,-36 c6,10 12,16 8,36 z" fill="#f4d060"/>
  <path d="M80,108 c-5,-10 -2,-20 0,-26 c4,6 7,10 5,26 z" fill="#f07a20"/>
"""
        return f"""
  <rect x="28" y="18" width="104" height="118" fill="#6a5a52" stroke="#2a2018" stroke-width="2"/>
  <rect x="40" y="36" width="80" height="86" fill="#3a322c"/>
  <rect x="48" y="70" width="64" height="52" fill="{glow}"/>
  {flame}
  <rect x="24" y="128" width="112" height="14" fill="#4a3a30" stroke="#2a2018" stroke-width="2"/>
"""
    if tile == "door":
        return """
  <rect x="44" y="18" width="72" height="124" fill="#6b3e16" stroke="#3a2414" stroke-width="3"/>
  <rect x="52" y="28" width="56" height="48" fill="#8a5520" stroke="#3a2414" stroke-width="1.5"/>
  <rect x="52" y="84" width="56" height="48" fill="#8a5520" stroke="#3a2414" stroke-width="1.5"/>
  <circle cx="104" cy="86" r="5" fill="#c9a227"/>
"""
    if tile == "table":
        extras = ""
        if str(stage or "").strip().lower() not in {"crafting", "basic", "plain"}:
            extras = """
  <circle cx="56" cy="78" r="7" fill="#6a8aa8" stroke="#2a3a4a" stroke-width="1.2"/>
  <circle cx="80" cy="76" r="6" fill="#7a6a9a" stroke="#2a2a3a" stroke-width="1.2"/>
  <rect x="96" y="72" width="16" height="8" rx="2" fill="#c9a227" stroke="#5a3a10" stroke-width="1"/>
"""
        return f"""
  <rect x="28" y="78" width="104" height="52" rx="4" fill="#8a5a28" stroke="#3a2414" stroke-width="2"/>
  <rect x="32" y="70" width="96" height="14" rx="3" fill="#c4a06a" stroke="#3a2414" stroke-width="2"/>
  <rect x="36" y="128" width="10" height="18" fill="#5a3a18"/>
  <rect x="114" y="128" width="10" height="18" fill="#5a3a18"/>
{extras}"""
    if tile == "kitchen":
        return """
  <rect x="16" y="70" width="128" height="62" fill="#6b4a28" stroke="#3a2414" stroke-width="2"/>
  <rect x="16" y="62" width="128" height="14" fill="#8a5a30" stroke="#3a2414" stroke-width="2"/>
  <rect x="28" y="86" width="36" height="28" rx="3" fill="#4a5560"/>
  <circle cx="46" cy="100" r="10" fill="#2a3038" stroke="#c0c8d0" stroke-width="1.5"/>
  <rect x="80" y="36" width="28" height="28" fill="#8a3a22" stroke="#3a2414" stroke-width="2"/>
  <rect x="84" y="28" width="20" height="10" fill="#4a3a30"/>
  <ellipse cx="118" cy="96" rx="14" ry="10" fill="#c45a3a" stroke="#6b2a18" stroke-width="1.5"/>
"""
    if tile == "stairs":
        return _cabin_stairs_overlay()
    return ""


def _town_ground(snow: bool = False) -> str:
    if snow:
        # Even snow cover, no central path or cobble rectangle.
        flakes = (
            '  <circle cx="22" cy="24" r="3" fill="#f7fbff" opacity="0.9"/>\n'
            '  <circle cx="54" cy="18" r="2.4" fill="#f7fbff" opacity="0.8"/>\n'
            '  <circle cx="90" cy="28" r="3.2" fill="#f7fbff" opacity="0.85"/>\n'
            '  <circle cx="128" cy="22" r="2.8" fill="#f7fbff" opacity="0.85"/>\n'
            '  <circle cx="18" cy="70" r="2.6" fill="#f7fbff" opacity="0.8"/>\n'
            '  <circle cx="70" cy="62" r="3" fill="#f7fbff" opacity="0.75"/>\n'
            '  <circle cx="118" cy="78" r="2.5" fill="#f7fbff" opacity="0.8"/>\n'
            '  <circle cx="36" cy="118" r="3" fill="#f7fbff" opacity="0.8"/>\n'
            '  <circle cx="88" cy="132" r="2.8" fill="#f7fbff" opacity="0.85"/>\n'
            '  <circle cx="140" cy="124" r="2.4" fill="#f7fbff" opacity="0.8"/>\n'
            '  <circle cx="50" cy="148" r="2.2" fill="#f7fbff" opacity="0.75"/>\n'
        )
        return (
            f'  <rect width="{SIZE}" height="{SIZE}" fill="#d4dce4"/>\n'
            '  <circle cx="40" cy="44" r="10" fill="#c8d0d8" opacity="0.35"/>\n'
            '  <circle cx="112" cy="70" r="12" fill="#c8d0d8" opacity="0.3"/>\n'
            '  <circle cx="76" cy="120" r="11" fill="#c8d0d8" opacity="0.28"/>\n'
            + flakes
        )
    grass = "#7a9a4a"
    path = "#c4b496"
    edge = "#5a7038"
    cobble = "#b8a888"
    return (
        f'  <rect width="{SIZE}" height="{SIZE}" fill="{grass}"/>\n'
        f'  <rect x="18" y="18" width="124" height="124" rx="8" fill="{path}"/>\n'
        f'  <rect x="28" y="28" width="104" height="104" rx="6" fill="{cobble}"/>\n'
        f'  <path d="M40,60 h20 v14 h-20 z M70,86 h22 v12 h-22 z M100,48 h16 v14 h-16 z" fill="{edge}" opacity="0.25"/>\n'
        f'  <rect x="0" y="0" width="{SIZE}" height="{SIZE}" fill="none" stroke="{edge}" stroke-width="4"/>\n'
    )


def _town_stall_overlay() -> str:
    return (
        '  <rect x="28" y="88" width="104" height="44" rx="4" fill="#8a5520" stroke="#3a2414" stroke-width="2"/>\n'
        '  <rect x="32" y="94" width="44" height="22" fill="#c45a3a" stroke="#6b2a18" stroke-width="1"/>\n'
        '  <rect x="84" y="96" width="40" height="20" fill="#e8d48a" stroke="#6b4a10" stroke-width="1"/>\n'
        '  <rect x="36" y="98" width="10" height="10" rx="2" fill="#6aaa3a"/>\n'
        '  <rect x="50" y="97" width="10" height="12" rx="2" fill="#d45a6a"/>\n'
        '  <rect x="88" y="99" width="12" height="10" rx="2" fill="#c9a227"/>\n'
        '  <polygon points="20,88 80,52 140,88" fill="#2a5f9e" stroke="#1a3a68" stroke-width="2"/>\n'
        '  <polygon points="28,88 80,58 132,88" fill="#3a7ad0"/>\n'
        '  <line x1="44" y1="80" x2="44" y2="132" stroke="#3a2414" stroke-width="5"/>\n'
        '  <line x1="116" y1="80" x2="116" y2="132" stroke="#3a2414" stroke-width="5"/>\n'
        '  <path d="M28,88 q52,-8 104,0" fill="none" stroke="#1e4e8a" stroke-width="3"/>\n'
    )


def _town_store_overlay() -> str:
    return (
        '  <rect x="30" y="40" width="100" height="90" fill="#d8c4a0" stroke="#4a3420" stroke-width="2"/>\n'
        '  <rect x="30" y="30" width="100" height="18" fill="#6b3e16" stroke="#3a2414" stroke-width="2"/>\n'
        '  <rect x="44" y="56" width="28" height="36" fill="#7ec8e8" stroke="#2a4050" stroke-width="1.5"/>\n'
        '  <rect x="88" y="56" width="28" height="36" fill="#7ec8e8" stroke="#2a4050" stroke-width="1.5"/>\n'
        '  <rect x="68" y="84" width="24" height="46" fill="#8a5520" stroke="#3a2414" stroke-width="2"/>\n'
        '  <circle cx="86" cy="108" r="3" fill="#c9a227"/>\n'
        '  <rect x="58" y="108" width="22" height="10" rx="3" fill="#c9a227" stroke="#6b4a10" stroke-width="1.4"/>\n'
        '  <rect x="62" y="110" width="14" height="6" rx="2" fill="#8a7018"/>\n'
    )


def _town_forge_overlay() -> str:
    return (
        '  <rect x="36" y="70" width="88" height="54" fill="#5a4a44" stroke="#2a2018" stroke-width="2"/>\n'
        '  <rect x="48" y="40" width="64" height="50" fill="#6a5a52" stroke="#2a2018" stroke-width="2"/>\n'
        '  <rect x="58" y="54" width="44" height="32" fill="#f0a030"/>\n'
        '  <path d="M80,78 c-8,-16 -4,-28 0,-36 c6,10 12,16 8,36 z" fill="#f4d060"/>\n'
        '  <path d="M80,78 c-5,-10 -2,-20 0,-26 c4,6 7,10 5,26 z" fill="#f07a20"/>\n'
        '  <rect x="24" y="108" width="48" height="16" rx="3" fill="#4a4a52" stroke="#202028" stroke-width="2"/>\n'
        '  <rect x="40" y="96" width="16" height="16" fill="#3a3a42" stroke="#202028" stroke-width="2"/>\n'
        '  <rect x="100" y="100" width="28" height="22" fill="#3a322c" stroke="#2a2018" stroke-width="2"/>\n'
    )


def svg_town_tile(info: dict) -> str:
    tile = (info or {}).get("tile") or "grass"
    snow = bool((info or {}).get("snow"))
    body = _town_ground(snow)
    if tile == "stall":
        body += _town_stall_overlay()
    elif tile == "store":
        body += _town_store_overlay()
    elif tile == "forge":
        body += _town_forge_overlay()
    return _svg(body)


def svg_cabin_interior(info: dict) -> str:
    tile = (info or {}).get("tile") or "floor"
    fire = bool((info or {}).get("fire"))
    tier = (info or {}).get("tier")
    ground = _cabin_floor_ground()
    floor_kind = (info or {}).get("floor_kind")
    if floor_kind:
        uri = _classic_wood_png(f"cabin_floor_{floor_kind}")
        if uri:
            ground = f'\n  <image href="{uri}" x="0" y="0" width="160" height="160" preserveAspectRatio="none"/>\n'
    body = ground + _cabin_interior_overlay(tile, fire, tier, (info or {}).get("stage"))
    return _svg(body)


def svg_for_key(key: str) -> str:
    info = parse_sprite_key(key)
    kind = info.get("kind")
    if info.get("hills"):
        return svg_hills_tile(info)
    if info.get("town") or kind == "town":
        return svg_town_tile(info)
    if info.get("mine") or kind in {"mine_floor", "mine_safe"}:
        return svg_mine_tile(info)
    if kind == "cabin_interior":
        return svg_cabin_interior(info)
    if kind == "cellar_interior":
        return svg_cellar_interior(info)
    if kind == "cabin":
        return svg_cabin(info.get("weather") or "sun", fire=bool(info.get("fire")))
    if kind == "unknown":
        return svg_unknown(info.get("raw", key))
    tilled = bool(info.get("tilled"))
    watered = bool(info.get("watered"))
    layers = [_soil_layer(tilled, watered)]
    if info.get("snow"):
        layers.append(_snow_ground_overlay(tilled))
    if info.get("fertilizer"):
        layers.append(_fertilizer_overlay(info.get("fertilizer")))
    if info.get("herbicide"):
        layers.append(_herbicide_overlay())
    if info.get("vine"):
        layers.append(_vine_overlay(info["vine"], outgoing=False))
    for direction in info.get("vine_out") or []:
        layers.append(_vine_overlay(direction, outgoing=True))
    if kind and kind != "soil" and info.get("stage"):
        layers.append(_crop_layer(kind, info["stage"]))
    if info.get("weedy") or info.get("weed"):
        layers.append(_weed_overlay(bool(info.get("weedy"))))
    if info.get("sprinkler"):
        layers.append(_sprinkler_overlay(info.get("sprinkler")))
    return _svg("\n".join(layers))


def is_safe_key(key: str) -> bool:
    if not key or len(key) > 80:
        return False
    return all(ch.isalnum() or ch == "_" for ch in key)


# Placeholder item icons (simple shapes; painted art can replace them later).
_ITEM_LABELS = {
    "hoe": "HOE",
    "watering_can": "CAN",
    "shovel": "SHVL",
    "axe": "AXE",
    "pickaxe": "PICK",
    "sleeping_bag": "BAG",
    "wood": "WOOD",
    "stone": "STONE",
    "sugar": "SUGAR",
    "copper_ore": "COPPER",
    "iron_ore": "IRON",
    "gold_ore": "GOLD",
    "quartz": "QUARTZ",
    "runestone": "RUNE",
    "runestone_ore": "RUNE",
    "goo": "GOO",
    "wild_onion": "ONION",
    "wild_berry": "BERRY",
    "wild_mushroom": "SHROOM",
    "oyster_mushroom": "OYSTER",
    "chestnut": "NUT",
    "acorn": "ACORN",
    "maple_seed": "MAPLE",
    "roasted_chestnuts": "ROAST",
    "strawberry_jam": "JAM",
    "kabocha_soup": "SOUP",
    "root_stew": "STEW",
    "bread": "BREAD",
    "bread_half": "HALF",
    "butter": "BUTTER",
    "milk": "MILK",
    "bread_and_butter": "B&B",
    "jam_toast": "TOAST",
    "strawberry_milk": "MILK",
    "buttered_kabocha": "SQUASH",
    "kabocha_cream_soup": "CREAM",
    "rhubarb_strawberry_jam": "RHJAM",
    "garden_salad": "SALAD",
    "roasted_potatoes": "ROAST",
    "pumpkin_soup": "PSOUP",
    "onion_soup": "OSOUP",
    "wild_berry_jam": "BJAM",
    "mushroom_soup": "MSOUP",
    "herbal_tea": "TEA",
    "fertilizer_general": "FERT",
    "fertilizer_yield": "YLD",
    "fertilizer_growth": "GRW",
    "herbicide": "HERB",
    "sprinkler_copper": "SPR",
    "sprinkler_iron": "SPR",
    "sprinkler_gold": "SPR",
    "runestone": "RUNE",
    "runestone_ore": "RORE",
    "leather_boots": "BOOT",
    "hiking_boots": "HIKE",
    "blue_sweater": "BLUE",
    "green_hoodie": "HOOD",
}

_ITEM_COLORS = {
    "hoe": ("#6b4a2b", "#c4a574"),
    "watering_can": ("#3d5c6e", "#9ec3d4"),
    "shovel": ("#4a5560", "#c4a574"),
    "axe": ("#4a3a28", "#d4c09a"),
    "pickaxe": ("#4a5560", "#c4a574"),
    "sleeping_bag": ("#6b3a2b", "#e2c48a"),
    "wood": ("#6b4a2b", "#e2c48a"),
    "stone": ("#5a5348", "#c8c0b0"),
    "sugar": ("#e8dcc8", "#6b4a2b"),
    "copper_ore": ("#8a4a1a", "#e2b07a"),
    "iron_ore": ("#4a5560", "#c0c8d0"),
    "gold_ore": ("#c9a227", "#fff4c8"),
    "quartz": ("#8aa0b4", "#f2f7fb"),
    "runestone_ore": ("#3a4654", "#8aa0b4"),
    "goo": ("#4a4a50", "#8a8a90"),
    "wild_onion": ("#3d6b38", "#d7e8b0"),
    "chestnut": ("#6b3a1c", "#e8cfa0"),
    "acorn": ("#7a5a28", "#e8d8a8"),
    "maple_seed": ("#a0522d", "#f2d7a0"),
    "roasted_chestnuts": ("#4a2810", "#f0c890"),
    "wild_berry": ("#8b1e2d", "#f2d4a3"),
    "wild_mushroom": ("#5a3a22", "#e2c48a"),
    "oyster_mushroom": ("#cbb89a", "#efe4d0"),
    "strawberry_jam": ("#8b1e2d", "#f2d4a3"),
    "kabocha_soup": ("#8a5a12", "#f0d48a"),
    "root_stew": ("#5a3a22", "#e2c48a"),
    "bread": ("#8a5a28", "#f0d4a0"),
    "bread_half": ("#8a5a28", "#f7e4b0"),
    "butter": ("#c9a227", "#fff4c8"),
    "milk": ("#6a7a8a", "#eef4f8"),
    "bread_and_butter": ("#8a5a28", "#f7e4b0"),
    "jam_toast": ("#8b1e2d", "#f0d4a0"),
    "strawberry_milk": ("#a05060", "#f8e0e6"),
    "buttered_kabocha": ("#8a5a12", "#f7e0a8"),
    "kabocha_cream_soup": ("#8a5a12", "#f4e8c4"),
    "rhubarb_strawberry_jam": ("#8b1e2d", "#f2d4a3"),
    "garden_salad": ("#3d6b38", "#d7e8b0"),
    "roasted_potatoes": ("#8a5a28", "#f0d4a0"),
    "pumpkin_soup": ("#b85a18", "#f0d48a"),
    "onion_soup": ("#3d6b38", "#f0d4a0"),
    "wild_berry_jam": ("#6b1a4a", "#f2d4a3"),
    "mushroom_soup": ("#5a3a22", "#f0d4a0"),
    "herbal_tea": ("#3d6b38", "#f0e4c8"),
    "fertilizer_general": ("#1f6b5a", "#7dcec0"),
    "fertilizer_yield": ("#2a6b2a", "#9ad48a"),
    "fertilizer_growth": ("#2a5a6b", "#8ad4ce"),
    "herbicide": ("#3a6b4a", "#d8f0e0"),
    "sprinkler_copper": ("#8a5a32", "#e0b589"),
    "sprinkler_iron": ("#6a7a88", "#d5dde4"),
    "sprinkler_gold": ("#b8892a", "#f3d789"),
    "runestone": ("#5a4a8a", "#d8cff0"),
    "runestone_ore": ("#4a3a6a", "#c8bdd8"),
    "leather_boots": ("#5a3a22", "#e2c4a0"),
    "hiking_boots": ("#3a4a2a", "#c8d8a8"),
    "blue_sweater": ("#2a4a8a", "#c8d8f0"),
    "green_hoodie": ("#2a6b38", "#c8e8b0"),
}


_TIER_COLORS = {
    "copper": ("#8a4a1a", "#e2b07a"),
    "iron": ("#4a5560", "#c0c8d0"),
    "gold": ("#c9a227", "#fff4c8"),
}


def _item_tile(item: str, fill: str, body: str) -> str:
    """Rounded classic tile with a simple in-style drawing (no letter labels)."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80" role="img" data-item="{item}">'
        f'<rect width="80" height="80" rx="14" fill="{fill}"/>'
        f"{body}"
        f"</svg>"
    )


def _icon_bread(fill: str, *, half: bool = False) -> str:
    if half:
        body = (
            '<ellipse cx="36" cy="46" rx="22" ry="15" fill="#c48942"/>'
            '<ellipse cx="36" cy="44" rx="20" ry="13" fill="#e2b36a"/>'
            '<path d="M36 31C36 31 36 61 36 61C48 59 54 52 54 46C54 40 48 33 36 31Z" fill="#f3e0b8"/>'
            '<path d="M40 36Q46 46 40 56" fill="none" stroke="#e2c48a" stroke-width="1.2"/>'
        )
        return _item_tile("bread_half", fill, body)
    body = (
        '<ellipse cx="40" cy="46" rx="24" ry="16" fill="#6b3a16"/>'
        '<ellipse cx="40" cy="44" rx="22" ry="14" fill="#d49a4a"/>'
        '<ellipse cx="40" cy="42" rx="18" ry="10" fill="#e8b96a"/>'
        '<path d="M26 38Q30 34 34 38" fill="none" stroke="#8a5a28" stroke-width="1.6" stroke-linecap="round"/>'
        '<path d="M36 36Q40 32 44 36" fill="none" stroke="#8a5a28" stroke-width="1.6" stroke-linecap="round"/>'
        '<path d="M46 38Q50 34 54 38" fill="none" stroke="#8a5a28" stroke-width="1.6" stroke-linecap="round"/>'
    )
    return _item_tile("bread", fill, body)


def _icon_butter(fill: str) -> str:
    body = (
        '<rect x="22" y="32" width="36" height="22" rx="5" fill="#e8c84a"/>'
        '<rect x="22" y="32" width="36" height="8" rx="5" fill="#f7e08a"/>'
        '<rect x="24" y="38" width="32" height="14" rx="3" fill="#f3d56a"/>'
    )
    return _item_tile("butter", fill, body)


def _icon_milk(fill: str) -> str:
    body = (
        '<path d="M32 22h16l3 8v34a8 8 0 0 1-8 8h-6a8 8 0 0 1-8-8V30z" fill="#eef4f8" stroke="#4a5560" stroke-width="1.5"/>'
        '<rect x="33" y="16" width="14" height="8" rx="2" fill="#c4a574"/>'
        '<path d="M34 36h12v22a6 6 0 0 1-6 6 6 6 0 0 1-6-6z" fill="#f7fbfc" opacity="0.7"/>'
    )
    return _item_tile("milk", fill, body)


def _icon_sugar(fill: str) -> str:
    body = (
        '<path d="M28 30 40 22 52 30 50 62 30 62Z" fill="#f4eee0" stroke="#6b4a2b" stroke-width="1.5"/>'
        '<path d="M28 30 40 36 52 30" fill="none" stroke="#6b4a2b" stroke-width="1.5"/>'
        '<circle cx="40" cy="48" r="3" fill="#ffffff"/>'
    )
    return _item_tile("sugar", fill, body)


def _icon_herbal_tea(fill: str) -> str:
    body = (
        '<ellipse cx="38" cy="52" rx="18" ry="8" fill="#e8dcc8"/>'
        '<path d="M20 44h36v12a18 8 0 0 1-36 0z" fill="#efe4d0"/>'
        '<ellipse cx="38" cy="44" rx="18" ry="7" fill="#c4a574"/>'
        '<ellipse cx="38" cy="44" rx="14" ry="5" fill="#3d5c2e"/>'
        '<path d="M56 40q12 2 12 12 0 8-8 8" fill="none" stroke="#efe4d0" stroke-width="3" stroke-linecap="round"/>'
        '<path d="M32 28q2-8 0-12" fill="none" stroke="#d7e8b0" stroke-width="1.6" stroke-linecap="round"/>'
        '<path d="M40 26q2-8 0-12" fill="none" stroke="#d7e8b0" stroke-width="1.6" stroke-linecap="round"/>'
        '<path d="M48 28q2-8 0-12" fill="none" stroke="#d7e8b0" stroke-width="1.6" stroke-linecap="round"/>'
    )
    return _item_tile("herbal_tea", fill, body)


def _icon_runestone(fill: str) -> str:
    body = (
        '<ellipse cx="40" cy="58" rx="18" ry="6" fill="#1a1c20" opacity="0.35"/>'
        '<ellipse cx="40" cy="40" rx="20" ry="24" fill="#4a5560"/>'
        '<ellipse cx="38" cy="36" rx="15" ry="18" fill="#6a7a8a"/>'
        '<polygon points="40,20 50,34 40,44 30,34" fill="#2a3038"/>'
        '<polygon points="40,24 46,34 40,40 34,34" fill="#d4e4f0"/>'
        '<rect x="37" y="44" width="6" height="16" fill="#2a3038"/>'
        '<rect x="38.5" y="45" width="3" height="14" fill="#b8cce0"/>'
        '<rect x="32" y="59" width="16" height="4" rx="1" fill="#2a3038"/>'
        '<rect x="33.5" y="60" width="13" height="2" fill="#b8cce0"/>'
    )
    return _item_tile("runestone", fill, body)


def _icon_bread_and_butter(fill: str) -> str:
    # Classic SVG only. Storybook uses the existing items/bread_and_butter.png.
    body = (
        '<ellipse cx="40" cy="48" rx="24" ry="16" fill="#c48942"/>'
        '<ellipse cx="40" cy="46" rx="21" ry="13" fill="#f3e0b8"/>'
        '<rect x="28" y="40" width="24" height="10" rx="4" fill="#f3d56a"/>'
        '<rect x="28" y="40" width="24" height="4" rx="4" fill="#f7e08a"/>'
    )
    return _item_tile("bread_and_butter", fill, body)


_STAPLE_ICONS = {
    "bread": _icon_bread,
    "bread_half": lambda fill: _icon_bread(fill, half=True),
    "butter": _icon_butter,
    "milk": _icon_milk,
    "sugar": _icon_sugar,
    "herbal_tea": _icon_herbal_tea,
    "bread_and_butter": _icon_bread_and_butter,
    "runestone": _icon_runestone,
}


def svg_for_item(item: str) -> str:
    """A small icon for a tool, food, or bag. Staples and the finished runestone have simple drawings; others are lettered placeholders."""
    item = (item or "").strip().lower()
    tier = None
    base = item
    for name in ("copper", "iron", "gold"):
        suffix = "_" + name
        if item.endswith(suffix):
            tier = name
            base = item[: -len(suffix)]
            break
    label = _ITEM_LABELS.get(item) or _ITEM_LABELS.get(base)
    if tier:
        fill, ink = _TIER_COLORS[tier]
        if not label:
            label = (base[:4].upper() or "ITEM")
    else:
        fill, ink = _ITEM_COLORS.get(item, ("#5a4a38", "#f0e4c8"))
    if not label:
        if item.endswith("_seed") or item.endswith("_seedling") or item.endswith("_crown"):
            label, fill, ink = ("CRWN" if item.endswith("_crown") else "SEED"), "#3d6b38", "#d7e8b0"
        else:
            label, fill, ink = (item[:4].upper() or "ITEM"), fill, ink
    drawn = _STAPLE_ICONS.get(item)
    if drawn:
        return drawn(fill)
    if item.endswith("_wood") and item[: -len("_wood")] in WOOD_KINDS:
        uri = _classic_wood_png(item)
        if uri:
            return _item_tile(
                item, "#e6d6b0",
                f'<image href="{uri}" x="4" y="6" width="72" height="72"/>',
            )
    if item in RING_ITEMS:
        uri = _classic_ring_png(item)
        if uri:
            return _item_tile(
                item, "#e6d6b0",
                f'<image href="{uri}" x="4" y="6" width="72" height="72"/>',
            )
    if item in FISHING_ICON_ITEMS:
        uri = _classic_item_png(CLASSIC_FISHING, item)
        if uri:
            return _item_tile(
                item, "#d8e6ea",
                f'<image href="{uri}" x="4" y="6" width="72" height="72"/>',
            )
    if item in FOOD_ICON_ITEMS:
        uri = _classic_item_png(CLASSIC_FOOD, item)
        if uri:
            return _item_tile(
                item, "#efe2c4",
                f'<image href="{uri}" x="4" y="6" width="72" height="72"/>',
            )
    if item in TREE_SEED_ITEMS:
        uri = _classic_seed_png(item)
        if uri:
            return _item_tile(
                item, fill,
                f'<image href="{uri}" x="4" y="6" width="72" height="72"/>',
            )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80" role="img">'
        f'<rect width="80" height="80" rx="14" fill="{fill}"/>'
        f'<circle cx="40" cy="32" r="14" fill="{ink}" opacity="0.85"/>'
        f'<text x="40" y="64" text-anchor="middle" font-size="11" font-family="Georgia,serif" fill="{ink}">{label}</text>'
        f"</svg>"
    )
