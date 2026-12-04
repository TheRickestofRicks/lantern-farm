"""Cabin cellar: a bare cobblestone room under the cabin (LUM-114).

Stand at cabin row 1 col 3 and `build cellar` (8 wood and 16 stone, 25 energy).
The room starts bare — no casks, drying racks, or other furniture yet. Walking
inside is free, like the cabin, and ending a turn here is a cabin night (you
wake at the bed). Climb the stairs to go back up.
"""

from __future__ import annotations

BUILT_KEY = "cellar_built"

DEFAULT_BUILD_COST = {"wood": 8, "stone": 16}
DEFAULT_BUILD_ROW = 1
DEFAULT_BUILD_COL = 3
CELLAR_ROWS = 3
CELLAR_COLS = 3
CELLAR_STAIRS = (1, 3)


def cellar_rules(rules: dict | None = None) -> dict:
    raw = rules.get("cellar") if isinstance(rules, dict) else None
    return raw if isinstance(raw, dict) else {}


def _load_rules(rules: dict | None = None) -> dict:
    if rules is not None:
        return rules
    from engine import load_rules

    return load_rules()


def build_tile(rules: dict | None = None) -> tuple[int, int]:
    cfg = cellar_rules(rules)
    try:
        row = int(cfg.get("build_row") or DEFAULT_BUILD_ROW)
        col = int(cfg.get("build_col") or DEFAULT_BUILD_COL)
    except (TypeError, ValueError):
        row, col = DEFAULT_BUILD_ROW, DEFAULT_BUILD_COL
    return row, col


def build_cost(rules: dict | None = None) -> dict[str, int]:
    cfg = cellar_rules(rules)
    raw = cfg.get("build") if isinstance(cfg.get("build"), dict) else DEFAULT_BUILD_COST
    out = {}
    for key, val in raw.items():
        try:
            n = int(val)
        except (TypeError, ValueError):
            continue
        if n > 0:
            out[str(key)] = n
    return out or dict(DEFAULT_BUILD_COST)


def cellar_is_built(state: dict | None) -> bool:
    return bool((state or {}).get(BUILT_KEY))


def migrate_cellar(state: dict) -> bool:
    """Older saves have no cellar key; they stay unbuilt."""
    if BUILT_KEY in (state or {}):
        return False
    state[BUILT_KEY] = False
    return True


def player_at_build_tile(state: dict, player: str | None, rules: dict | None = None) -> bool:
    if not player:
        return False
    from cabin import is_cabin_interior
    from hills import player_area
    from engine import player_where

    if not is_cabin_interior(player_area(state, player)):
        return False
    return player_where(state, player) == build_tile(rules)


def player_at_cabin_stairs(state: dict, player: str | None, rules: dict | None = None) -> bool:
    return cellar_is_built(state) and player_at_build_tile(state, player, rules)


def is_cellar_interior(area: str | None) -> bool:
    from hills import AREA_CELLAR, normalize_area

    return normalize_area(area) == AREA_CELLAR


def player_at_cellar_stairs(state: dict, player: str | None) -> bool:
    if not player:
        return False
    from hills import player_area
    from engine import player_where

    if not is_cellar_interior(player_area(state, player)):
        return False
    return player_where(state, player) == CELLAR_STAIRS


def cellar_tile_kind(row: int, col: int) -> str:
    try:
        row, col = int(row), int(col)
    except (TypeError, ValueError):
        return "floor"
    if (row, col) == CELLAR_STAIRS:
        return "stairs"
    return "floor"


def get_cellar_tile(state: dict, row: int, col: int) -> dict:
    kind = cellar_tile_kind(row, col)
    typ = "cellar_stairs" if kind == "stairs" else "cellar_floor"
    return {"type": typ}


def iter_cellar_tiles(state: dict):
    for row in range(1, CELLAR_ROWS + 1):
        for col in range(1, CELLAR_COLS + 1):
            yield row, col, get_cellar_tile(state, row, col)


def cellar_tiles(state: dict) -> list[list[dict]]:
    return [
        [get_cellar_tile(state, r, c) for c in range(1, CELLAR_COLS + 1)]
        for r in range(1, CELLAR_ROWS + 1)
    ]


def describe_cellar_place(row: int, col: int, state: dict | None = None) -> str:
    from engine import position_name

    here = position_name(row, col)
    if cellar_tile_kind(row, col) == "stairs":
        return f"the cellar stairs ({here} in the cellar)"
    return f"{here} in the cellar"


def describe_cellar_where(row: int, col: int, state: dict | None = None) -> str:
    from engine import position_name

    here = position_name(row, col)
    if cellar_tile_kind(row, col) == "stairs":
        return f"at the cellar stairs ({here} in the cellar)"
    return f"at {here} in the cellar"


def describe_cellar_tile(state: dict, row: int, col: int) -> str:
    from hills import AREA_CELLAR
    from inventory import ground_look_phrase

    place = describe_cellar_place(row, col, state)
    if cellar_tile_kind(row, col) == "stairs":
        body = (
            f"{place} — stone stairs back up to the cabin. "
            "The cellar is a bare cobblestone room; furniture comes later. "
            "Press E to go up (`leave cellar`)."
        )
    else:
        body = (
            f"{place} — bare cobblestone floor. The cellar starts empty; "
            "casks, drying racks and other furniture come in a later pass."
        )
    return body + ground_look_phrase(state, AREA_CELLAR, row, col)


def cellar_summary(state: dict) -> str:
    from engine import known_players, display_name, player_where
    from hills import player_area, AREA_CELLAR

    bits = [
        "Down in the cellar: a bare cobblestone room. "
        "The stairs back up are at row 1 col 3."
    ]
    who = []
    for name in known_players():
        if player_area(state, name) == AREA_CELLAR:
            row, col = player_where(state, name)
            who.append(f"{display_name(name)} is {describe_cellar_where(row, col, state)}")
    if who:
        bits.append("; ".join(who) + ".")
    return " ".join(bits)


def build_cellar(state: dict, player: str, rules: dict | None = None, crops=None) -> tuple[bool, str]:
    """Spend 8 wood and 16 stone at cabin r1c3 and open the cellar stairs."""
    from engine import log_append, display_name
    from inventory import have_cost, pay_cost, sync_inventory_view, item_name

    rules = _load_rules(rules)
    if cellar_is_built(state):
        return False, "The cellar stairs are already built."
    if not player_at_build_tile(state, player, rules):
        row, col = build_tile(rules)
        return False, (
            f"Stand at row {row} col {col} in the cabin (the north-east floor) "
            "to build the cellar stairs."
        )
    cost = build_cost(rules)
    ok, err = have_cost(state, player, cost, rules)
    if not ok:
        parts = " and ".join(item_name(k, v, crops, state=state) for k, v in cost.items())
        return False, f"Building the cellar needs {parts}. {err}"
    pay_cost(state, player, cost, rules)
    state[BUILT_KEY] = True
    sync_inventory_view(state, rules)
    msg = (
        f"{display_name(player)} builds stairs down to the cellar. "
        "It is a bare cobblestone room under the cabin."
    )
    log_append(state, msg, player)
    return True, msg


def enter_cellar(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, display_name, log_append
    from hills import player_area, set_player_place, AREA_CELLAR
    from cabin import is_cabin_interior

    rules = _load_rules(rules)
    area = player_area(state, player)
    if is_cellar_interior(area):
        return True, f"{display_name(player)} is already in the cellar."
    if not cellar_is_built(state):
        row, col = build_tile(rules)
        return False, (
            f"There is no cellar yet. Stand at row {row} col {col} in the cabin "
            "and build the stairs (8 wood and 16 stone)."
        )
    if not is_cabin_interior(area):
        return False, "Enter the cellar from the stairs in the cabin (row 1 col 3)."
    if player_where(state, player) != build_tile(rules):
        return False, "Stand on the cellar stairs (row 1 col 3 in the cabin) to go down."
    dest_r, dest_c = CELLAR_STAIRS
    set_player_place(state, player, AREA_CELLAR, dest_r, dest_c)
    msg = (
        f"{display_name(player)} goes down the stairs into the cellar and stands at "
        f"{describe_cellar_place(dest_r, dest_c)}."
    )
    log_append(state, msg, player)
    return True, msg


def leave_cellar(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, display_name, log_append
    from hills import player_area, set_player_place, AREA_CABIN
    from cabin import describe_cabin_place

    rules = _load_rules(rules)
    area = player_area(state, player)
    row, col = player_where(state, player)
    if not is_cellar_interior(area):
        return False, "Climb the cellar stairs to return to the cabin."
    walked = (row, col) != CELLAR_STAIRS
    dest_r, dest_c = build_tile(rules)
    set_player_place(state, player, AREA_CABIN, dest_r, dest_c)
    if walked:
        msg = (
            f"{display_name(player)} walks to the stairs and climbs back up to "
            f"{describe_cabin_place(dest_r, dest_c)}."
        )
    else:
        msg = (
            f"{display_name(player)} climbs the stairs back to "
            f"{describe_cabin_place(dest_r, dest_c)}."
        )
    log_append(state, msg, player)
    return True, msg


def map_cell_lines(tile: dict) -> tuple[str, str]:
    typ = (tile or {}).get("type") or "cellar_floor"
    if typ == "cellar_stairs":
        return "stairs", "up"
    return "cobble", ""
