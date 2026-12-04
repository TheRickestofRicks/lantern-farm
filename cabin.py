"""Enterable 3x3 cabin interior for Lantern Farm.

See docs/plan-hills-and-mine.md. Layout (rows top to bottom, columns left
to right):

    (1,1) single beds or a double bed    (1,2) chest         (1,3) cellar stairs (once built)
    (2,1) free floor    (2,2) Crafting / Creation Table      (2,3) fireplace
    (3,1) door          (3,2) kitchen                        (3,3) Kotatsu's spot; the kotatsu table (build kotatsu)

The north-east floor tile holds the cellar stairs after `build cellar`.
The south-east floor (row 3 col 3) is where Kotatsu the cat curls up; the kotatsu table can be built there.
Movement inside costs no energy. Being anywhere in the interior counts as
"in the cabin" for sleep. Sleeping close also needs a double bed and both
players on that tile (and Promise Rings).
"""

from __future__ import annotations

CABIN_ROWS = 3
CABIN_COLS = 3

CABIN_BED = (1, 1)
CABIN_CHEST = (1, 2)
CABIN_STAIRS = (1, 3)  # cellar stairs, once built
CABIN_DISPLAY = (3, 3)  # reserved; stays plain floor in this pass
CABIN_TABLE = (2, 2)
CABIN_FIREPLACE = (2, 3)
CABIN_DOOR = (3, 1)
CABIN_KITCHEN = (3, 2)

# kind -> tile type used in view payloads and sprites
TILE_KIND = {
    CABIN_BED: "bed",
    CABIN_CHEST: "chest",
    CABIN_TABLE: "table",
    CABIN_FIREPLACE: "fireplace",
    CABIN_DOOR: "door",
    CABIN_KITCHEN: "kitchen",
}

# Laid floors (one piece of that wood each). Absent state["cabin_floor"] = the original floor.
FLOOR_KINDS = ("chestnut", "oak", "maple")


def cabin_floor_kind(state: dict | None) -> str | None:
    """The laid floor kind (chestnut/oak/maple), or None for the default floor."""
    kind = str((state or {}).get("cabin_floor") or "").strip().lower()
    return kind if kind in FLOOR_KINDS else None


def parse_floor_kind(args: list[str]) -> str | None:
    """'oak floor', 'floor oak', 'oak wood floor' -> 'oak' (None if unclear)."""
    words = [w.lower() for w in args if w.lower() not in {"the", "a", "wood", "wooden", "with", "of"}]
    if "floor" in words:
        words.remove("floor")
    if len(words) == 1 and words[0] in FLOOR_KINDS:
        return words[0]
    return None


def lay_floor(state: dict, player: str, kind: str | None, rules: dict | None = None) -> tuple[bool, str]:
    """Lay a chestnut/oak/maple floor in the cabin for 1 wood of that kind from the backpack."""
    from engine import display_name, log_append, load_rules
    from inventory import take_available, sync_inventory_view, item_name, pack_of, stack_count

    rules = rules or load_rules()
    if not is_cabin_interior(__import__("hills").player_area(state, player)):
        return False, "Lay a floor from inside the cabin."
    if kind not in FLOOR_KINDS:
        return False, "Usage: lay chestnut floor   or: lay oak floor   or: lay maple floor"
    if cabin_floor_kind(state) == kind:
        return False, f"The cabin already has a {kind} floor."
    wood = f"{kind}_wood"
    if stack_count(pack_of(state, player, rules), wood) < 1:
        return False, f"Need {item_name(wood, 1)} in the backpack to lay a {kind} floor. Take it from the chest first."
    if take_available(state, wood, 1, player, pack_only=True, rules=rules) < 1:
        return False, f"Need {item_name(wood, 1)} in the backpack to lay a {kind} floor."
    sync_inventory_view(state, rules)
    state["cabin_floor"] = kind
    msg = f"{display_name(player)} lays a {kind} floor in the cabin with {item_name(wood, 1)}."
    log_append(state, msg, player)
    return True, msg


KIND_LABEL = {
    "bed": "bed",
    "chest": "chest",
    "table": "Creation Table",
    "fireplace": "fireplace",
    "door": "door",
    "kitchen": "kitchen",
    "stairs": "cellar stairs",
    "kotatsu": "kotatsu",
    "kotatsu_cat": "floor",
    "floor": "floor",
}


def cabin_tile_kind(row: int, col: int, state: dict | None = None) -> str:
    """Furniture kind at this interior tile.

    The north-wall nook (1, 2) is the chest site. Until a chest is built it
    reads as floor; pass state so the sprite and walk descriptions match.
    Without state, the designated kind is returned (the reserved chest spot).
    """
    try:
        row, col = int(row), int(col)
    except (TypeError, ValueError):
        return "floor"
    kind = TILE_KIND.get((row, col), "floor")
    if kind == "chest" and state is not None:
        from chest import chest_is_built
        if not chest_is_built(state):
            return "floor"
    if kind == "table" and state is not None:
        from creation import table_is_built
        if not table_is_built(state):
            return "floor"
    if (row, col) == CABIN_STAIRS and state is not None:
        from cellar import cellar_is_built
        if cellar_is_built(state):
            return "stairs"
    if (row, col) == CABIN_DISPLAY and state is not None:
        import kotatsu
        k = kotatsu.kotatsu_state(state)
        if k.get("table_built"):
            return "kotatsu"
        if k.get("present"):
            return "kotatsu_cat"
    return kind


def is_cabin_interior(area: str | None) -> bool:
    from hills import AREA_CABIN, normalize_area

    return normalize_area(area) == AREA_CABIN


def is_farm_cabin_tile(area: str | None, row: int, col: int) -> bool:
    """True only for the cabin tile on the farm, not the interior."""
    from hills import AREA_FARM, normalize_area
    from engine import CABIN_ROW, CABIN_COL

    return normalize_area(area) == AREA_FARM and int(row) == CABIN_ROW and int(col) == CABIN_COL


def get_cabin_tile(state: dict, row: int, col: int) -> dict:
    from engine import fireplace_is_fueled, stove_is_fueled

    kind = cabin_tile_kind(row, col, state)
    tile = {"type": f"cabin_{kind}" if kind != "floor" else "cabin_floor"}
    floor_kind = cabin_floor_kind(state)
    if floor_kind:
        tile["floor_kind"] = floor_kind
    if kind == "fireplace":
        tile["fire"] = bool(fireplace_is_fueled(state))
    elif kind == "kitchen":
        tile["fire"] = bool(stove_is_fueled(state))
        import pantry
        if pantry.pantry_is_built(state):
            tile["pantry"] = True
    elif kind == "chest":
        from chest import chest_tier, chest_band_color
        tile["chest_tier"] = chest_tier(state)
        tile["chest_band"] = chest_band_color(state)
    elif kind == "table":
        from creation import table_stage
        tile["table_stage"] = table_stage(state)
    elif kind == "bed":
        from beds import bed_kind
        tile["bed_kind"] = bed_kind(state)
    return tile


def iter_cabin_tiles(state: dict):
    for row in range(1, CABIN_ROWS + 1):
        for col in range(1, CABIN_COLS + 1):
            yield row, col, get_cabin_tile(state, row, col)


def cabin_tiles(state: dict) -> list[list[dict]]:
    return [
        [get_cabin_tile(state, r, c) for c in range(1, CABIN_COLS + 1)]
        for r in range(1, CABIN_ROWS + 1)
    ]


def player_cabin_kind(state: dict, player: str | None) -> str | None:
    if not player:
        return None
    from hills import player_area
    from engine import player_where

    if not is_cabin_interior(player_area(state, player)):
        return None
    row, col = player_where(state, player)
    return cabin_tile_kind(row, col, state)


def player_at_cabin_tile(state: dict, player: str | None, kind: str) -> bool:
    return player_cabin_kind(state, player) == kind


def _cabin_kind_label(kind: str, state: dict | None = None) -> str:
    if kind == "table" and state is not None:
        from creation import table_display_name, table_is_built
        if table_is_built(state):
            return table_display_name(state)
    if kind == "bed":
        from beds import bed_display_name
        return bed_display_name(state)
    return KIND_LABEL.get(kind, "floor")


def describe_cabin_place(row: int, col: int, state: dict | None = None) -> str:
    from engine import position_name

    kind = cabin_tile_kind(row, col, state)
    label = _cabin_kind_label(kind, state)
    here = position_name(row, col)
    if kind == "floor":
        return f"{here} in the cabin"
    return f"the {label} ({here} in the cabin)"


def describe_cabin_where(row: int, col: int, state: dict | None = None) -> str:
    from engine import position_name

    kind = cabin_tile_kind(row, col, state)
    label = _cabin_kind_label(kind, state)
    here = position_name(row, col)
    if kind == "floor":
        return f"at {here} in the cabin"
    if kind == "door":
        return f"at the door ({here} in the cabin)"
    return f"at the {label} ({here} in the cabin)"


def describe_cabin_tile(state: dict, row: int, col: int) -> str:
    from hills import AREA_CABIN
    from inventory import ground_look_phrase

    kind = cabin_tile_kind(row, col, state)
    place = describe_cabin_place(row, col, state)
    if kind == "bed":
        from beds import bed_is_double, bed_is_single
        if bed_is_single(state):
            body = (
                f"{place} — two single beds side by side. Ending your turn anywhere "
                "inside is still cabin sleep. Upgrade to a double bed (8 wood) to sleep close."
            )
        elif bed_is_double(state):
            body = (
                f"{place} — a double bed. Ending your turn anywhere inside is still cabin sleep. "
                "Sleeping close needs Promise Rings and both of you in this bed."
            )
        else:
            body = (
                f"{place} — a clear space for beds (build single beds here for 5 wood)."
            )
    elif kind == "chest":
        body = f"{place} — the cabin chest. Open it from this tile."
    elif kind == "table":
        from creation import table_is_upgraded, table_display_name
        if table_is_upgraded(state):
            body = (
                f"{place} — the Creation Table. Craft runestones here any day; "
                "on an aurora night you can enchant a pickaxe or boots, or carve a Promise Ring pair "
                "with your partner; on a new moon night you can carve a ring of self-reliance."
            )
        else:
            body = (
                f"{place} — the Crafting Table. Upgrade it with 2 runestone ore "
                "to make the Creation Table."
            )
    elif kind == "fireplace":
        from engine import fireplace_is_fueled

        if fireplace_is_fueled(state):
            body = f"{place} — the fireplace, already fueled for tonight."
        else:
            body = f"{place} — the fireplace. Fuel it from this tile."
    elif kind == "door":
        body = f"{place} — the door back out to the farm."
    elif kind == "kitchen":
        body = f"{place} — the kitchen. Cook from this tile."
    elif kind == "stairs":
        body = (
            f"{place} — stairs down to the cellar, a bare cobblestone room under the cabin. "
            "Press E to go down (`enter cellar`)."
        )
    elif kind in {"kotatsu", "kotatsu_cat"}:
        import kotatsu
        body = f"{place} — {kotatsu.status_line(state)}"
    else:
        from creation import table_tile, table_is_built
        from cellar import cellar_is_built, build_tile as cellar_build_tile
        tr, tc = table_tile()
        sr, sc = cellar_build_tile()
        floor_kind = cabin_floor_kind(state)
        floor_word = f"{floor_kind} wooden floor" if floor_kind else "wooden floor"
        if (int(row), int(col)) == (tr, tc) and not table_is_built(state):
            body = (
                f"{place} — {floor_word}, a clear space for a Crafting Table "
                "(build it here for 8 wood)."
            )
        elif (int(row), int(col)) == (sr, sc) and not cellar_is_built(state):
            body = (
                f"{place} — {floor_word}, a clear space for cellar stairs "
                "(build the cellar here for 8 wood and 16 stone)."
            )
        else:
            body = f"{place} — {floor_word}."
    return body + ground_look_phrase(state, AREA_CABIN, row, col)


def map_cell_lines(tile: dict) -> tuple[str, str]:
    typ = (tile or {}).get("type") or "cabin_floor"
    if typ == "cabin_bed":
        return "bed", ""
    if typ == "cabin_chest":
        return "chest", ""
    if typ == "cabin_fireplace":
        return "fire", "lit" if tile.get("fire") else ""
    if typ == "cabin_door":
        return "door", ""
    if typ == "cabin_table":
        return "table", ""
    if typ == "cabin_kitchen":
        return "kitchen", ""
    if typ == "cabin_stairs":
        return "stairs", "down"
    if typ == "cabin_kotatsu":
        return "kotatsu", ""
    if typ == "cabin_kotatsu_cat":
        return "cat", ""
    return "floor", ""


def cabin_summary(state: dict) -> str:
    from engine import fireplace_is_fueled, known_players, display_name, player_where
    from hills import player_area, AREA_CABIN

    bits = ["Inside the cabin: a 3x3 room. The door is bottom-left."]
    if cabin_floor_kind(state):
        bits.append(f"The floor is {cabin_floor_kind(state)} wood.")
    if fireplace_is_fueled(state):
        bits.append("The fireplace is fueled for tonight.")
    who = []
    for name in known_players():
        if player_area(state, name) == AREA_CABIN:
            row, col = player_where(state, name)
            who.append(f"{display_name(name)} is {describe_cabin_where(row, col, state)}")
    if who:
        bits.append("; ".join(who) + ".")
    return " ".join(bits)


def enter_cabin(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, display_name, log_append
    from hills import player_area, set_player_place, AREA_CABIN, AREA_FARM

    area = player_area(state, player)
    row, col = player_where(state, player)
    if is_cabin_interior(area):
        return True, f"{display_name(player)} is already in the cabin."
    if not is_farm_cabin_tile(area, row, col):
        return False, "Enter the cabin from the cabin tile on the farm (top-right)."
    dest_r, dest_c = CABIN_DOOR
    set_player_place(state, player, AREA_CABIN, dest_r, dest_c)
    msg = (
        f"{display_name(player)} steps into the cabin and stands at "
        f"{describe_cabin_place(dest_r, dest_c)}."
    )
    log_append(state, msg, player)
    return True, msg


def leave_cabin(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, display_name, log_append, CABIN_ROW, CABIN_COL
    from hills import player_area, set_player_place, AREA_FARM, AREA_CABIN

    area = player_area(state, player)
    row, col = player_where(state, player)
    if not is_cabin_interior(area):
        return False, "Leave the cabin through the door inside (bottom-left)."
    walked = cabin_tile_kind(row, col) != "door"
    if walked:
        # Moves inside the cabin are free, so walking to the door costs nothing.
        set_player_place(state, player, AREA_CABIN, CABIN_DOOR[0], CABIN_DOOR[1])
    set_player_place(state, player, AREA_FARM, CABIN_ROW, CABIN_COL)
    if walked:
        msg = f"{display_name(player)} walks to the door and leaves the cabin, standing at the doorstep."
    else:
        msg = f"{display_name(player)} leaves the cabin and stands at the doorstep."
    log_append(state, msg, player)
    return True, msg
