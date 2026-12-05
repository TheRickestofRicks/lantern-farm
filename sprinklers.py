"""Farm sprinklers: copper, iron, and gold tiers, crafted at the Crafting Table.

Coverage is data-driven (pattern + radius, plus orientation for iron) so a
later pass can add tiers without rewriting dawn watering. Sprinklers sit on
a soil plot and share it with a crop: they do not block tilling, planting,
or harvesting. They do not water in winter.
"""
from __future__ import annotations

SLIME_ITEM = "goo"  # Existing grey-slime drop; aliased as "slime" / "slime goo".

# pattern/radius is the hook for later tiers. Only these three ship now.
# copper: the tile it sits on; iron: a 3-tile line through itself;
# gold: the 3x3 centred on itself.
SPRINKLERS = {
    "sprinkler_copper": {
        "tier": "copper",
        "name": "copper sprinkler",
        "name_plural": "copper sprinklers",
        "pattern": "self",
        "radius": 0,
        "craft": {"copper_ore": 4, SLIME_ITEM: 1},
        "description": "Waters the plot it sits on each morning, except in winter.",
    },
    "sprinkler_iron": {
        "tier": "iron",
        "name": "iron sprinkler",
        "name_plural": "iron sprinklers",
        "pattern": "row",
        "radius": 1,
        "craft": {"iron_ore": 8, SLIME_ITEM: 4},
        "description": (
            "Waters three plots in a line through itself each morning, except in winter. "
            "Rotate it to switch between a row and a column."
        ),
    },
    "sprinkler_gold": {
        "tier": "gold",
        "name": "gold sprinkler",
        "name_plural": "gold sprinklers",
        "pattern": "square",
        "radius": 1,
        "craft": {"gold_ore": 16, SLIME_ITEM: 8},
        "description": "Waters the 3x3 centred on itself each morning, except in winter.",
    },
}

TIER_TO_ITEM = {info["tier"]: item for item, info in SPRINKLERS.items()}
ORIENTATIONS = ("horizontal", "vertical")


def sprinkler_info(item: str | None) -> dict | None:
    item = item or ""
    if item in SPRINKLERS:
        return dict(SPRINKLERS[item])
    if item in TIER_TO_ITEM:
        return dict(SPRINKLERS[TIER_TO_ITEM[item]])
    return None


def is_sprinkler(item: str | None) -> bool:
    return (item or "") in SPRINKLERS


def sprinkler_item_for(kind: str | None) -> str | None:
    """Resolve a placed tier, a full item id, or a short name like 'iron sprinkler'."""
    from inventory import normalize_item

    text = str(kind or "").strip().lower()
    if not text:
        return None
    item = normalize_item(text) or text.replace(" ", "_")
    if item in SPRINKLERS:
        return item
    if text in TIER_TO_ITEM:
        return TIER_TO_ITEM[text]
    compact = text.replace("_", " ").replace("-", " ")
    for key, info in SPRINKLERS.items():
        if compact in {info["name"], info["tier"], key.replace("_", " ")}:
            return key
        if compact == f"{info['tier']} sprinkler" or compact == f"sprinkler {info['tier']}":
            return key
    if compact in {"sprinkler", "a sprinkler"}:
        return "sprinkler_copper"
    return None


def tile_sprinkler(tile: dict | None) -> dict | None:
    """Normalized placed-sprinkler record, or None."""
    if not isinstance(tile, dict):
        return None
    raw = tile.get("sprinkler")
    if not raw:
        return None
    if raw is True:
        return {"item": "sprinkler_copper", "tier": "copper", "orientation": "horizontal"}
    if isinstance(raw, str):
        item = sprinkler_item_for(raw) or "sprinkler_copper"
        info = sprinkler_info(item) or SPRINKLERS["sprinkler_copper"]
        return {"item": item, "tier": info["tier"], "orientation": "horizontal"}
    if not isinstance(raw, dict):
        return None
    item = sprinkler_item_for(raw.get("item") or raw.get("tier"))
    if not item:
        return None
    info = sprinkler_info(item) or {}
    orient = str(raw.get("orientation") or "horizontal").strip().lower()
    if orient not in ORIENTATIONS:
        orient = "horizontal"
    return {"item": item, "tier": info.get("tier") or "copper", "orientation": orient}


def tile_has_sprinkler(tile: dict | None) -> bool:
    return tile_sprinkler(tile) is not None


def coverage_cells(row: int, col: int, placed: dict | None):
    """Tiles this sprinkler waters, including its own, clipped to the farm."""
    from engine import in_bounds

    info = sprinkler_info((placed or {}).get("item") or (placed or {}).get("tier")) or {}
    pattern = str(info.get("pattern") or "self")
    try:
        radius = int(info.get("radius") or 0)
    except (TypeError, ValueError):
        radius = 0
    orient = str((placed or {}).get("orientation") or "horizontal")
    r, c = int(row), int(col)
    cells: list[tuple[int, int]] = []
    if pattern == "row":
        if orient == "vertical":
            cells = [(r + d, c) for d in range(-radius, radius + 1)]
        else:
            cells = [(r, c + d) for d in range(-radius, radius + 1)]
    elif pattern == "square":
        rad = max(0, radius)
        cells = [(r + dr, c + dc) for dr in range(-rad, rad + 1) for dc in range(-rad, rad + 1)]
    elif pattern == "plus":
        cells = [(r, c)]
        if radius > 0:
            cells.extend((r + d, c) for d in range(-radius, radius + 1) if d)
            cells.extend((r, c + d) for d in range(-radius, radius + 1) if d)
    else:
        # "self" and unknown patterns water only the tile they sit on.
        cells = [(r, c)]
    return [(rr, cc) for rr, cc in cells if in_bounds(rr, cc)]


def sprinkler_phrase(tile: dict | None) -> str:
    placed = tile_sprinkler(tile)
    if not placed:
        return ""
    info = sprinkler_info(placed["item"]) or {}
    name = info.get("name") or "sprinkler"
    if placed["tier"] == "iron":
        way = "east-west" if placed["orientation"] == "horizontal" else "north-south"
        return f" An {name} is here, watering a {way} line."
    article = "A" if not str(name)[:1].lower() in "aeiou" else "An"
    return f" {article} {name} is here."


def overlay_key(placed: dict | None) -> str | None:
    placed = placed or tile_sprinkler(placed)
    if not placed:
        return None
    item = placed.get("item") or TIER_TO_ITEM.get(placed.get("tier") or "")
    if not item:
        return None
    if placed.get("tier") == "iron":
        suffix = "h" if placed.get("orientation") == "horizontal" else "v"
        return f"{item}_{suffix}"
    return item


def sprite_suffix(tile: dict | None) -> str:
    placed = tile_sprinkler(tile)
    if not placed:
        return ""
    if placed["tier"] == "iron":
        short = "h" if placed["orientation"] == "horizontal" else "v"
        return f"_sprinkler_iron_{short}"
    return f"_sprinkler_{placed['tier']}"


def parse_sprite_suffix(key: str) -> tuple[str, dict | None]:
    """Strip a trailing sprinkler suffix. Returns (remaining_key, parsed placed or None)."""
    for orient, suffix in (("horizontal", "_sprinkler_iron_h"), ("vertical", "_sprinkler_iron_v")):
        if key.endswith(suffix):
            return key[: -len(suffix)], {"item": "sprinkler_iron", "tier": "iron", "orientation": orient}
    for tier, suffix in (("gold", "_sprinkler_gold"), ("copper", "_sprinkler_copper"), ("iron", "_sprinkler_iron")):
        if key.endswith(suffix):
            item = TIER_TO_ITEM[tier]
            return key[: -len(suffix)], {"item": item, "tier": tier, "orientation": "horizontal"}
    if key.endswith("_sprinkler"):
        return key[: -len("_sprinkler")], {"item": "sprinkler_copper", "tier": "copper", "orientation": "horizontal"}
    return key, None


def _pick_from_pack(state: dict, player: str | None, wanted: str | None, rules=None) -> tuple[str | None, str]:
    from inventory import pack_of, pack_has, item_name

    if wanted:
        if player and not pack_has(state, player, wanted, 1, rules):
            return None, f"You need {item_name(wanted, 1, state=state)} in your backpack."
        return wanted, ""
    found = []
    if player:
        for slot in pack_of(state, player, rules):
            if slot and is_sprinkler(slot.get("item")) and slot["item"] not in found:
                found.append(slot["item"])
    if not found:
        return None, "You need a sprinkler in your backpack."
    if len(found) > 1:
        names = ", ".join((sprinkler_info(i) or {}).get("name") or i for i in found)
        return None, f"Which sprinkler? You are carrying {names}. Try: place copper sprinkler."
    return found[0], ""


def place_sprinkler(
    state: dict,
    crops: dict,
    row,
    col,
    kind=None,
    player: str | None = None,
    rules: dict | None = None,
) -> tuple[bool, str]:
    from engine import (
        parse_row_col,
        farm_action_refused,
        get_tile,
        position_name,
        who,
        log_append,
        display_name,
    )
    from inventory import take_available, item_name

    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "place_sprinkler")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    if tile.get("type") != "soil":
        return False, f"You can only place a sprinkler on a farm plot. {here} is {tile.get('type')}."
    if tile_has_sprinkler(tile):
        return False, f"There is already a sprinkler at {here}."
    wanted = sprinkler_item_for(kind) if kind else None
    if kind and not wanted:
        return False, "Unknown sprinkler. Use copper, iron, or gold."
    item, err = _pick_from_pack(state, player, wanted, rules)
    if err:
        return False, err
    if player:
        taken = take_available(state, item, 1, player, pack_only=True, rules=rules)
        if taken < 1:
            return False, f"You need {item_name(item, 1, crops, rules, state=state)} in your backpack."
    info = sprinkler_info(item) or SPRINKLERS[item]
    tile["sprinkler"] = {
        "item": item,
        "tier": info["tier"],
        "orientation": "horizontal",
    }
    msg = f"{who(player, 'place', 'places')} {item_name(item, 1, crops, rules, state=state)} at {here}."
    log_append(state, msg, player)
    return True, msg


def rotate_sprinkler(
    state: dict,
    crops: dict,
    row,
    col,
    player: str | None = None,
    rules: dict | None = None,
) -> tuple[bool, str]:
    from engine import (
        parse_row_col,
        farm_action_refused,
        get_tile,
        position_name,
        who,
        log_append,
    )

    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "rotate_sprinkler")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    placed = tile_sprinkler(tile)
    if not placed:
        return False, f"There is no sprinkler at {here}."
    if placed["tier"] != "iron":
        name = (sprinkler_info(placed["item"]) or {}).get("name") or "sprinkler"
        return False, f"The {name} at {here} does not change orientation."
    nxt = "vertical" if placed["orientation"] == "horizontal" else "horizontal"
    tile["sprinkler"] = {**placed, "orientation": nxt}
    way = "east-west" if nxt == "horizontal" else "north-south"
    msg = f"{who(player, 'rotate', 'rotates')} the iron sprinkler at {here} to a {way} line."
    log_append(state, msg, player)
    return True, msg


def pick_up_sprinkler(
    state: dict,
    crops: dict,
    row,
    col,
    player: str | None = None,
    rules: dict | None = None,
) -> tuple[bool, str]:
    from engine import (
        parse_row_col,
        farm_action_refused,
        get_tile,
        position_name,
        who,
        log_append,
    )
    from inventory import add_to_pack, item_name, pack_space_for

    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "pick_up_sprinkler")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    placed = tile_sprinkler(tile)
    if not placed:
        return False, f"There is no sprinkler at {here}."
    item = placed["item"]
    if player and not pack_space_for(state, player, item, 1, rules):
        return False, "Your backpack is full."
    tile["sprinkler"] = None
    if player:
        add_to_pack(state, player, item, 1, rules)
    label = item_name(item, 1, crops, rules, state=state)
    msg = f"{who(player, 'pick up', 'picks up')} {label} at {here}."
    log_append(state, msg, player)
    return True, msg


def dawn_sprinklers(state: dict, rules: dict | None = None) -> list[str]:
    """Water coverage at dawn, except in winter. Already-wet tiles are left alone."""
    from engine import iter_tiles, get_tile, position_name, tile_is_living_plant, reset_till_hold, normalize_season

    if normalize_season(state.get("season")) == "winter":
        return []
    watered: list[str] = []
    for r, c, tile in iter_tiles(state):
        placed = tile_sprinkler(tile)
        if not placed:
            continue
        for rr, cc in coverage_cells(r, c, placed):
            other = get_tile(state, rr, cc)
            if other.get("type") != "soil":
                continue
            if other.get("watered"):
                continue
            other["watered"] = True
            if other.get("tilled") and not tile_is_living_plant(other):
                reset_till_hold(other, rules)
            watered.append(position_name(rr, cc))
    if not watered:
        return []
    if len(watered) == 1:
        return [f"A sprinkler watered {watered[0]}."]
    return [f"Sprinklers watered {', '.join(watered)}."]


def craft_cost(item: str) -> dict[str, int]:
    info = sprinkler_info(item) or {}
    return dict(info.get("craft") or {})


def can_craft(state: dict, player: str, item: str, rules: dict | None = None) -> bool:
    from inventory import have_cost

    cost = craft_cost(item)
    if not cost:
        return False
    ok, _ = have_cost(state, player, cost, rules, pack_only=True)
    return ok


def craft_sprinkler(
    state: dict,
    player: str,
    kind,
    rules: dict | None = None,
    crops=None,
) -> tuple[bool, str]:
    from creation import player_at_table_site, table_is_built, table_tile, table_display_name
    from engine import log_append, display_name, energy_cost
    from inventory import item_name, have_cost, pay_cost, add_to_pack, pack_space_for

    item = sprinkler_item_for(kind)
    if not item:
        return False, "Unknown sprinkler. Craft a copper, iron, or gold sprinkler at the Crafting Table."
    if not table_is_built(state):
        row, col = table_tile(rules)
        return False, (
            f"There isn't a Crafting Table yet. Stand at row {row} col {col} in the cabin "
            "and build one (8 wood)."
        )
    if not player_at_table_site(state, player, rules):
        row, col = table_tile(rules)
        return False, (
            f"Stand at row {row} col {col} in the cabin (the Crafting Table) "
            "to craft a sprinkler."
        )
    cost = craft_cost(item)
    ok, err = have_cost(state, player, cost, rules, pack_only=True)
    if not ok:
        parts = " and ".join(item_name(k, v, crops, rules, state=state) for k, v in cost.items())
        return False, f"Crafting {(sprinkler_info(item) or {}).get('name')} needs {parts} in your backpack. {err}"
    if not pack_space_for(state, player, item, 1, rules):
        return False, "Your backpack is full."
    pay_cost(state, player, cost, rules, pack_only=True)
    add_to_pack(state, player, item, 1, rules)
    name = (sprinkler_info(item) or {}).get("name") or item.replace("_", " ")
    msg = f"{display_name(player)} crafts {item_name(item, 1, crops, rules, state=state)} at the {table_display_name(state)}."
    log_append(state, msg, player)
    return True, msg
