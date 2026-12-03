"""Mine floors, ores, the pickaxe, the forge, slimes, elevators, and mine finds.

Phase 3 of docs/plan-hills-and-mine.md: grey slimes, quartz, and runestone.
The player-built mine elevator (an always-present car on floor 1 and a
repairable stop on every fifth floor) lives here too.
"""

from __future__ import annotations

from hills import (
    AREA_FARM,
    AREA_HILLS,
    AREA_MINE,
    MINE_ENTRANCE,
    normalize_area,
    player_area,
    set_player_place,
    describe_place,
)

MINE_ROWS = 3
MINE_COLS = 3
CENTER = (2, 2)
MAX_FLOOR = 25
SAFE_FLOORS = (5, 10, 15, 20, 25)
DEFAULT_PICKAXE_PRICE = 40
DEFAULT_REST_ENERGY = 25
DEFAULT_UPGRADE_ORE = 5

# Ordinary-floor rock composition by depth. Remaining weight is plain stone.
# Safe floors have no rocks.
ORE_BANDS = (
    # (lo, hi, copper, iron, gold) — inclusive floor ranges
    (1, 4, 40, 0, 0),
    (6, 9, 50, 15, 0),
    (11, 14, 20, 45, 5),
    (16, 19, 10, 35, 25),
    (21, 24, 0, 20, 45),
)

TOOL_TIERS = ("basic", "copper", "iron", "gold")
TIER_ORE = {
    "copper": "copper_ore",
    "iron": "iron_ore",
    "gold": "gold_ore",
}
FORGE_TOOLS = ("hoe", "watering_can", "axe", "shovel", "pickaxe")

ORE_LABELS = {
    "copper_ore": "copper ore",
    "iron_ore": "iron ore",
    "gold_ore": "gold ore",
    "runestone_ore": "runestone ore",
    "pure_runestone_ore": "pure runestone ore",
    "stone": "stone",
    "quartz": "quartz",
}

# Runestone takes a slice of the plain-stone remainder, out of 100.
RUNESTONE_BANDS = (
    (1, 4, 3),
    (6, 9, 6),
    (11, 14, 9),
    (16, 19, 12),
    (21, 24, 16),
)
DEFAULT_QUARTZ_CHANCE = 15
# The mine elevator: a car in the centre of floor 1 and a stop in the centre
# of every safe floor (the last safe floor is a final platform with no shaft).
ELEVATOR_CAR_FLOOR = 1
ELEVATOR_KIND_CAR = "car"
ELEVATOR_KIND_STOP = "stop"
ELEVATOR_KIND_PLATFORM = "platform"
DEFAULT_ELEVATOR_REPAIR = {"wood": 5}
ELEVATOR_STATE_KEY = "mine_elevator"
# One floor in this inclusive range is a full runestone floor each season.
RUNESTONE_FLOOR_RANGE = (6, 9)
SLIME_KIND = "grey"
DEFAULT_SLIME_HP = 20
DEFAULT_SLIME_DAMAGE = 8
DEFAULT_STRIKE_DAMAGE = 10
SLIME_COUNTS = (
    (6, 9, 0, 1),
    (11, 14, 0, 2),
    (16, 19, 1, 2),
    (21, 24, 1, 3),
)


def mine_rules(rules: dict | None = None) -> dict:
    from engine import load_rules

    rules = rules or load_rules()
    cfg = rules.get("mine") if isinstance(rules, dict) else None
    return cfg if isinstance(cfg, dict) else {}


def max_floor(rules: dict | None = None) -> int:
    try:
        return max(1, int(mine_rules(rules).get("max_floor") or MAX_FLOOR))
    except (TypeError, ValueError):
        return MAX_FLOOR


def safe_floors(rules: dict | None = None) -> tuple[int, ...]:
    raw = mine_rules(rules).get("safe_floors")
    if isinstance(raw, (list, tuple)) and raw:
        out = []
        for item in raw:
            try:
                n = int(item)
            except (TypeError, ValueError):
                continue
            if n not in out:
                out.append(n)
        return tuple(out) if out else SAFE_FLOORS
    return SAFE_FLOORS


def is_safe_floor(floor: int, rules: dict | None = None) -> bool:
    return int(floor) in safe_floors(rules)


def pickaxe_price(rules: dict | None = None) -> int:
    try:
        return max(1, int(mine_rules(rules).get("pickaxe_price") or DEFAULT_PICKAXE_PRICE))
    except (TypeError, ValueError):
        return DEFAULT_PICKAXE_PRICE


def rest_energy_amount(rules: dict | None = None) -> int:
    try:
        return max(0, int(mine_rules(rules).get("rest_energy") or DEFAULT_REST_ENERGY))
    except (TypeError, ValueError):
        return DEFAULT_REST_ENERGY


def upgrade_ore_cost(rules: dict | None = None) -> int:
    try:
        return max(1, int(mine_rules(rules).get("upgrade_ore") or DEFAULT_UPGRADE_ORE))
    except (TypeError, ValueError):
        return DEFAULT_UPGRADE_ORE


DEFAULT_TIER_ENERGY = {
    "basic": 10,
    "copper": 8,
    "iron": 6,
    "gold": 4,
}


def tool_tier_energy(tier: str | None, rules: dict | None = None) -> int:
    """Energy to use a tool at this forge tier: 10 / 8 / 6 / 4."""
    key = tier if tier in TOOL_TIERS else "basic"
    cfg = {}
    try:
        raw = (mine_rules(rules).get("tool_energy") or {})
        if isinstance(raw, dict):
            cfg = raw
    except (TypeError, AttributeError):
        cfg = {}
    try:
        return max(1, int(cfg.get(key) or DEFAULT_TIER_ENERGY[key]))
    except (TypeError, ValueError):
        return DEFAULT_TIER_ENERGY[key]


def mine_hash(*parts) -> int:
    """Deterministic mix of seed, season, floor, and salts. No RNG."""
    from engine import weather_mix

    acc = 0
    for i, part in enumerate(parts):
        if isinstance(part, str):
            n = 0
            for ch in part:
                n = (n * 131 + ord(ch)) & 0xFFFFFFFF
        else:
            try:
                n = int(part)
            except (TypeError, ValueError):
                n = 0
        acc = weather_mix(acc ^ n, i + 1, salt=acc)
    return acc & 0xFFFFFFFF


def _season_key(state: dict, crops: dict | None = None) -> tuple[str, int]:
    from engine import normalize_season, year_for_day, load_crops

    crops = crops or load_crops()
    season = normalize_season(state.get("season")) or "spring"
    year = year_for_day(int(state.get("day") or 1), crops)
    return season, year


def mine_of(state: dict) -> dict:
    mine = state.get("mine")
    if not isinstance(mine, dict):
        mine = {}
        state["mine"] = mine
    return mine


def empty_mine_tile(safe: bool = False) -> dict:
    return {
        "type": "mine_safe" if safe else "mine_floor",
        "rock": None,
        "ladder": None,
        "exit": False,
        "lantern": False,
        "elevator": False,
    }


# ----------------------------------------------------------------- elevator
def elevator_kind_for_floor(floor: int, rules: dict | None = None) -> str | None:
    """"car" on floor 1, "stop" on safe floors, "platform" on the last floor."""
    floor = int(floor)
    if floor == ELEVATOR_CAR_FLOOR:
        return ELEVATOR_KIND_CAR
    if is_safe_floor(floor, rules):
        return ELEVATOR_KIND_PLATFORM if floor >= max_floor(rules) else ELEVATOR_KIND_STOP
    return None


def elevator_stop_floors(rules: dict | None = None) -> tuple[int, ...]:
    """Every floor with an elevator stop or the final platform (5, 10, 15, 20, 25)."""
    top = max_floor(rules)
    return tuple(sorted(f for f in safe_floors(rules) if 1 < f <= top))


def elevator_rules(rules: dict | None = None) -> dict:
    cfg = mine_rules(rules).get("elevator")
    return cfg if isinstance(cfg, dict) else {}


def elevator_repair_cost(rules: dict | None = None) -> dict[str, int]:
    raw = elevator_rules(rules).get("repair")
    out: dict[str, int] = {}
    if isinstance(raw, dict):
        for key, val in raw.items():
            try:
                n = int(val)
            except (TypeError, ValueError):
                continue
            if n > 0:
                out[str(key)] = n
    return out or dict(DEFAULT_ELEVATOR_REPAIR)


def elevator_state(state: dict) -> dict:
    """The save-level elevator record: repairs outlive the season's mine reset."""
    rec = state.get(ELEVATOR_STATE_KEY)
    if not isinstance(rec, dict):
        rec = {}
        state[ELEVATOR_STATE_KEY] = rec
    clean = []
    raw = rec.get("repaired")
    for item in raw if isinstance(raw, list) else []:
        try:
            n = int(item)
        except (TypeError, ValueError):
            continue
        if n not in clean:
            clean.append(n)
    clean.sort()
    rec["repaired"] = clean
    return rec


def repaired_elevator_floors(state: dict, rules: dict | None = None) -> list[int]:
    stops = set(elevator_stop_floors(rules))
    return [f for f in elevator_state(state)["repaired"] if f in stops]


def elevator_is_repaired(state: dict, floor: int, rules: dict | None = None) -> bool:
    return int(floor) in repaired_elevator_floors(state, rules)


def elevator_floor_has_centre(floor: int, rules: dict | None = None) -> bool:
    return elevator_kind_for_floor(floor, rules) is not None


def _clear_elevator_centre(data: dict, floor: int, seed: int, season: str, year: int) -> bool:
    """Make the centre tile free for the elevator on a floor made before elevators.

    Anything standing in the centre (a rock, the shaft up, a ladder down or a
    lantern) moves to another tile. A rock there is simply cleared.
    """
    tiles = data.get("tiles")
    try:
        centre = tiles[CENTER[0] - 1][CENTER[1] - 1]
    except (TypeError, IndexError, KeyError):
        return False
    if not isinstance(centre, dict):
        return False
    moving = [k for k in ("exit", "lantern") if centre.get(k)]
    ladder = centre.get("ladder")
    if not (moving or ladder or centre.get("rock")):
        return False
    if moving or ladder:
        cands = []
        for r, row in enumerate(tiles, 1):
            for c, tile in enumerate(row, 1):
                if (r, c) == CENTER or not isinstance(tile, dict):
                    continue
                if tile.get("exit") or tile.get("lantern") or tile.get("ladder"):
                    continue
                cands.append((r, c))
        if cands:
            free = [rc for rc in cands if not tiles[rc[0] - 1][rc[1] - 1].get("rock")]
            r, c = _pick_cell(free or cands, seed, season, year, floor, 9901)
            dest = tiles[r - 1][c - 1]
            for key in moving:
                dest[key] = True
                centre[key] = False
            if ladder:
                dest["ladder"] = ladder
                centre["ladder"] = None
                if centre.get("rock"):
                    dest["rock"] = centre.get("rock")
            elif moving:
                dest["rock"] = None
    centre["rock"] = None
    return True


def ore_chances(floor: int) -> tuple[int, int, int]:
    """Return (copper, iron, gold) weights out of 100 for an ordinary floor."""
    f = int(floor)
    for lo, hi, copper, iron, gold in ORE_BANDS:
        if lo <= f <= hi:
            return copper, iron, gold
    return 0, 0, 0


def runestone_chance(floor: int, rules: dict | None = None) -> int:
    """Percent chance a rock is runestone ore (taken from the stone remainder)."""
    cfg = mine_rules(rules).get("runestone") if mine_rules(rules) else None
    bands = None
    if isinstance(cfg, dict) and isinstance(cfg.get("bands"), (list, tuple)):
        bands = cfg.get("bands")
    rows = bands or RUNESTONE_BANDS
    f = int(floor)
    for row in rows:
        try:
            lo, hi, chance = int(row[0]), int(row[1]), int(row[2])
        except (TypeError, ValueError, IndexError):
            continue
        if lo <= f <= hi:
            return max(0, chance)
    return 0


def runestone_drop_rules(rules: dict | None = None) -> dict:
    """{min, max, pure_chance}: ordinary ore per runestone rock, and the percent
    chance a rock gives 1 Pure Runestone Ore instead."""
    cfg = mine_rules(rules).get("runestone_drop") if mine_rules(rules) else None
    out = {"min": 1, "max": 3, "pure_chance": 10}
    if isinstance(cfg, dict):
        for key in out:
            try:
                out[key] = int(cfg.get(key, out[key]))
            except (TypeError, ValueError):
                pass
    out["min"] = max(1, out["min"])
    out["max"] = max(out["min"], out["max"])
    out["pure_chance"] = max(0, min(100, out["pure_chance"]))
    return out


def runestone_floor_range(rules: dict | None = None) -> tuple[int, int]:
    """Inclusive (low, high) floors that can be the season's guaranteed runestone floor."""
    cfg = mine_rules(rules).get("runestone_floor")
    lo, hi = RUNESTONE_FLOOR_RANGE
    if isinstance(cfg, dict):
        try:
            lo, hi = int(cfg.get("min", lo)), int(cfg.get("max", hi))
        except (TypeError, ValueError):
            lo, hi = RUNESTONE_FLOOR_RANGE
    return lo, max(lo, hi)


def guaranteed_runestone_floor(state: dict, rules: dict | None = None) -> int:
    """The one floor this season that is all runestone, from the farm seed, season and year."""
    season, year = _season_key(state)
    seed = int(state.get("weather_seed") or 0)
    lo, hi = runestone_floor_range(rules)
    choices = [f for f in range(lo, hi + 1) if not is_safe_floor(f, rules)] or [lo]
    return choices[mine_hash(seed, season, year, 7701) % len(choices)]


def runestone_pure_roll(state: dict, floor: int, row: int, col: int) -> int:
    """The 0-99 roll for this rock; below pure_chance means pure runestone ore."""
    season, year = _season_key(state)
    seed = int(state.get("weather_seed") or 0)
    return mine_hash(seed, season, year, floor, row, col, 6603) % 100


def runestone_drop(state: dict, floor: int, row: int, col: int, rules: dict | None = None) -> tuple[str, int]:
    """What breaking a runestone rock gives, before any pickaxe yield enchant.

    On a pure_chance in 100 roll it is 1 pure_runestone_ore; otherwise it is
    min..max runestone_ore. Rolled from the farm seed and the rock's tile, like
    the quartz roll, so it is deterministic.
    """
    cfg = runestone_drop_rules(rules)
    pure = runestone_pure_roll(state, floor, row, col)
    season, year = _season_key(state)
    seed = int(state.get("weather_seed") or 0)
    marked = _floors_cache(state).get(str(int(floor)), {}).get("pure_rock")
    if marked:
        # The season's runestone floor: exactly one rock is pure, the rest never are.
        if [int(row), int(col)] == [int(marked[0]), int(marked[1])]:
            return "pure_runestone_ore", 1
    elif pure < cfg["pure_chance"]:
        return "pure_runestone_ore", 1
    span = cfg["max"] - cfg["min"] + 1
    n = cfg["min"] + mine_hash(seed, season, year, floor, row, col, 6604) % span
    return "runestone_ore", n


def _floors_cache(state: dict) -> dict:
    floors = (state.get("mine") or {}).get("floors")
    return floors if isinstance(floors, dict) else {}


def quartz_chance(rules: dict | None = None) -> int:
    try:
        return max(0, min(100, int(mine_rules(rules).get("quartz_chance", DEFAULT_QUARTZ_CHANCE))))
    except (TypeError, ValueError):
        return DEFAULT_QUARTZ_CHANCE


def slime_cfg(rules: dict | None = None) -> dict:
    raw = mine_rules(rules).get("slime")
    return raw if isinstance(raw, dict) else {}


def slime_hp_amount(rules: dict | None = None) -> int:
    try:
        return max(1, int(slime_cfg(rules).get("hp") or DEFAULT_SLIME_HP))
    except (TypeError, ValueError):
        return DEFAULT_SLIME_HP


def slime_damage_amount(rules: dict | None = None) -> int:
    try:
        return max(0, int(slime_cfg(rules).get("damage") or DEFAULT_SLIME_DAMAGE))
    except (TypeError, ValueError):
        return DEFAULT_SLIME_DAMAGE


def strike_damage_amount(rules: dict | None = None) -> int:
    try:
        return max(1, int(slime_cfg(rules).get("strike_damage") or DEFAULT_STRIKE_DAMAGE))
    except (TypeError, ValueError):
        return DEFAULT_STRIKE_DAMAGE


def slime_count_range(floor: int, rules: dict | None = None) -> tuple[int, int]:
    """Inclusive (min, max) slime count for this floor. (0, 0) if none spawn."""
    if is_safe_floor(floor, rules) or int(floor) < 6:
        return (0, 0)
    rows = slime_cfg(rules).get("counts") or SLIME_COUNTS
    f = int(floor)
    for row in rows:
        try:
            lo, hi, mn, mx = int(row[0]), int(row[1]), int(row[2]), int(row[3])
        except (TypeError, ValueError, IndexError):
            continue
        if lo <= f <= hi:
            mn = max(0, mn)
            mx = max(mn, mx)
            return (mn, mx)
    return (0, 0)


def ore_kind_for(floor: int, row: int, col: int, seed: int, season: str, year: int, rules: dict | None = None) -> str | None:
    """Kind of ore in a rock, or None for plain stone."""
    copper, iron, gold = ore_chances(floor)
    rune = runestone_chance(floor, rules)
    roll = mine_hash(seed, season, year, floor, row, col, 4401) % 100
    if roll < copper:
        return "copper_ore"
    if roll < copper + iron:
        return "iron_ore"
    if roll < copper + iron + gold:
        return "gold_ore"
    if roll < copper + iron + gold + rune:
        return "runestone_ore"
    return None


def _pick_cell(choices: list[tuple[int, int]], seed: int, *salts) -> tuple[int, int]:
    if not choices:
        return (1, 1)
    return choices[mine_hash(seed, *salts) % len(choices)]


def generate_floor(state: dict, floor: int, rules: dict | None = None) -> dict:
    """Build one 3x3 floor from the farm seed and the current season."""
    from engine import load_crops

    season, year = _season_key(state)
    seed = int(state.get("weather_seed") or 0)
    floor = int(floor)
    safe = is_safe_floor(floor, rules)
    cells = [(r, c) for r in range(1, MINE_ROWS + 1) for c in range(1, MINE_COLS + 1)]
    ekind = elevator_kind_for_floor(floor, rules)
    # The elevator owns the centre tile of floor 1 and of every safe floor: no
    # rock, ladder stone, shaft, ladder or lantern is ever placed there.
    open_cells = [cell for cell in cells if cell != CENTER] if ekind else cells
    arrival = _pick_cell(open_cells, seed, season, year, floor, 11)
    tiles = []
    for r in range(1, MINE_ROWS + 1):
        row = []
        for c in range(1, MINE_COLS + 1):
            tile = empty_mine_tile(safe=safe)
            if (r, c) == arrival:
                tile["exit"] = True
            if ekind and (r, c) == CENTER:
                tile["elevator"] = ekind
            row.append(tile)
        tiles.append(row)

    if safe:
        remaining = [cell for cell in open_cells if cell != arrival]
        lantern = _pick_cell(remaining, seed, season, year, floor, 22)
        remaining = [cell for cell in remaining if cell != lantern]
        tiles[lantern[0] - 1][lantern[1] - 1]["lantern"] = True
        if floor < max_floor(rules) and remaining:
            down = _pick_cell(remaining, seed, season, year, floor, 44)
            tiles[down[0] - 1][down[1] - 1]["ladder"] = "open"
    else:
        ladder_choices = [cell for cell in cells if cell != arrival and cell != CENTER]
        if not ladder_choices:
            ladder_choices = [cell for cell in cells if cell != arrival]
        hidden = _pick_cell(ladder_choices, seed, season, year, floor, 55)
        for r, c in cells:
            if (r, c) == arrival:
                continue
            if ekind and (r, c) == CENTER:
                continue
            tile = tiles[r - 1][c - 1]
            ore = ore_kind_for(floor, r, c, seed, season, year, rules)
            tile["rock"] = ore or "stone"
            if (r, c) == hidden:
                tile["rock"] = "stone"
                tile["ladder"] = "hidden"
    data = {"tiles": tiles, "floor": floor, "slimes": []}
    if not safe and floor == guaranteed_runestone_floor(state, rules):
        # The season's full runestone floor: every rock but the ladder rock is
        # runestone, and exactly one of them is the pure ore.
        rocks = [(r, c) for r, c in cells if tiles[r - 1][c - 1]["rock"]]
        for r, c in rocks:
            if tiles[r - 1][c - 1]["ladder"] != "hidden":
                tiles[r - 1][c - 1]["rock"] = "runestone_ore"
        runes = [(r, c) for r, c in rocks if tiles[r - 1][c - 1]["rock"] == "runestone_ore"]
        if runes:
            data["pure_rock"] = list(_pick_cell(runes, seed, season, year, floor, 7702))
    data["slimes"] = _roll_slimes(state, floor, arrival, rules, seed, season, year)
    _sync_slime_tiles(data)
    return data


def ensure_mine(state: dict, rules: dict | None = None, crops: dict | None = None) -> bool:
    """Install or re-roll the season's mine. Does not touch farm tiles or gold."""
    changed = False
    mine = mine_of(state)
    season, year = _season_key(state, crops)
    if mine.get("season") != season or int(mine.get("year") or 0) != year:
        mine["season"] = season
        mine["year"] = year
        mine["floors"] = {}
        mine["checkpoints"] = []
        mine["deepest"] = 0
        mine["rests"] = {}
        from inventory import clear_mine_ground
        clear_mine_ground(state)
        changed = True
    mine.setdefault("floors", {})
    if not isinstance(mine["floors"], dict):
        mine["floors"] = {}
        from inventory import clear_mine_ground
        clear_mine_ground(state)
        changed = True
    if not isinstance(mine.get("checkpoints"), list):
        mine["checkpoints"] = []
        changed = True
    try:
        mine["deepest"] = max(0, int(mine.get("deepest") or 0))
    except (TypeError, ValueError):
        mine["deepest"] = 0
        changed = True
    if not isinstance(mine.get("rests"), dict):
        mine["rests"] = {}
        changed = True
    # Elevator repairs are save-level, so a season reset never undoes them.
    before = state.get(ELEVATOR_STATE_KEY)
    elevator_state(state)
    if before != state.get(ELEVATOR_STATE_KEY):
        changed = True
    if "mine_entrance_open" not in state:
        # Derive from the hills tile when already pried open on an older pass.
        opened = False
        try:
            from hills import get_hills_tile, hills_tiles

            if hills_tiles(state):
                tile = get_hills_tile(state, *MINE_ENTRANCE)
                opened = bool(tile and tile.get("type") == "mine_entrance" and tile.get("closed") is False)
        except (IndexError, TypeError, KeyError):
            opened = False
        state["mine_entrance_open"] = opened
        changed = True
    return changed


def get_floor(state: dict, floor: int, rules: dict | None = None) -> dict:
    """Return (and lazily generate) one floor of the current season's mine."""
    ensure_mine(state, rules)
    mine = mine_of(state)
    key = str(int(floor))
    floors = mine.setdefault("floors", {})
    data = floors.get(key)
    if not isinstance(data, dict) or not isinstance(data.get("tiles"), list):
        data = generate_floor(state, floor, rules)
        floors[key] = data
    if _refresh_floor_phase3(state, int(floor), data, rules):
        floors[key] = data
    return data


def get_mine_tile(state: dict, floor: int, row: int, col: int, rules: dict | None = None) -> dict:
    data = get_floor(state, floor, rules)
    return data["tiles"][int(row) - 1][int(col) - 1]


def iter_mine_tiles(state: dict, floor: int, rules: dict | None = None):
    data = get_floor(state, floor, rules)
    for r, row in enumerate(data["tiles"], 1):
        for c, tile in enumerate(row, 1):
            yield r, c, tile


def arrival_tile(state: dict, floor: int, rules: dict | None = None) -> tuple[int, int]:
    for r, c, tile in iter_mine_tiles(state, floor, rules):
        if tile.get("exit"):
            return r, c
    return (1, 1)


def player_floor(state: dict, player: str) -> int | None:
    from engine import player_slot

    if player_area(state, player) != AREA_MINE:
        return None
    slot = player_slot(state, player)
    try:
        floor = int(slot.get("floor") or 1)
    except (TypeError, ValueError):
        floor = 1
    return max(1, min(floor, max_floor()))


def is_entrance_open(state: dict) -> bool:
    if state.get("mine_entrance_open"):
        return True
    from hills import get_hills_tile, hills_tiles

    if not hills_tiles(state):
        return False
    tile = get_hills_tile(state, *MINE_ENTRANCE)
    return bool(tile and tile.get("type") == "mine_entrance" and tile.get("closed") is False)


def open_entrance(state: dict) -> None:
    from hills import get_hills_tile, hills_tiles, ensure_hills

    ensure_hills(state)
    if hills_tiles(state):
        tile = get_hills_tile(state, *MINE_ENTRANCE)
        if tile.get("type") == "mine_entrance":
            tile["closed"] = False
    state["mine_entrance_open"] = True
    state["mine_entrance_found"] = True


def pickaxe_in_world(state: dict, rules: dict | None = None) -> bool:
    from inventory import item_count, ground_item_count, TOOL_PICKAXE
    from town import stall_of
    from inventory import stack_count

    if item_count(state, TOOL_PICKAXE, rules) >= 1:
        return True
    if ground_item_count(state, TOOL_PICKAXE, rules) >= 1:
        return True
    return stack_count(stall_of(state), TOOL_PICKAXE) >= 1


def pickaxe_count(state: dict, rules: dict | None = None) -> int:
    """Pickaxes in backpacks, the chest, on the ground, and in the stall."""
    from inventory import item_count, ground_item_count, TOOL_PICKAXE, stack_count
    from town import stall_of

    return (
        item_count(state, TOOL_PICKAXE, rules)
        + ground_item_count(state, TOOL_PICKAXE, rules)
        + stack_count(stall_of(state), TOOL_PICKAXE)
    )


def pickaxe_unlocked(state: dict) -> bool:
    return bool(state.get("mine_entrance_found"))


def _clean_tier(raw) -> str:
    text = str(raw or "basic").strip().lower()
    return text if text in TOOL_TIERS else "basic"


def tool_tier(state: dict, tool: str, player: str | None = None) -> str:
    """Forge tier of the tool this player would use.

    Every forgeable tool carries its own tier on the item (slot["tier"]).
    With a player, this reads the copy gear.held_tool_slot picks: the one in
    hands, else the best-tier copy in the backpack. A player who is not
    carrying the tool, or no player at all, reads as "basic". There is no
    farm-wide tier any more; old saves are moved onto the items by
    migrate_tool_tiers.
    """
    from inventory import stack_tool_tier
    from gear import held_tool_slot

    if not player:
        return "basic"
    slot, _where, _idx = held_tool_slot(state, player, tool)
    if not slot:
        return "basic"
    return _clean_tier(stack_tool_tier(slot, default="basic"))


def _set_slot_tier(slot: dict, tier: str) -> None:
    tier = _clean_tier(tier)
    if tier == "basic":
        slot.pop("tier", None)
    else:
        slot["tier"] = tier


def _every_tool_stack(state: dict, rules: dict | None = None):
    """Live stacks in the chest, every pack, worn/held gear, the ground, and the stall."""
    from inventory import chest_of, pack_of, ground_map
    from gear import gear_stacks
    from town import stall_of

    for slot in chest_of(state, rules) or []:
        if slot:
            yield slot
    for name in list((state.get("players") or {}).keys()):
        for slot in pack_of(state, name, rules) or []:
            if slot:
                yield slot
        for slot in gear_stacks(state, name):
            if slot:
                yield slot
    for stacks in ground_map(state).values():
        for slot in stacks or []:
            if isinstance(slot, dict):
                yield slot
    for slot in stall_of(state) or []:
        if isinstance(slot, dict):
            yield slot


def set_tool_tier(state: dict, tool: str, tier: str, player: str | None = None) -> None:
    """Dev/test helper. With a player, sets the copy that player uses.

    Without a player, sets every copy of that tool that exists right now
    (chest, packs, hands, ground, stall). Tools added later start basic.
    """
    from gear import held_tool_slot
    from inventory import normalize_item

    if player:
        slot, _where, _idx = held_tool_slot(state, player, tool)
        if slot:
            _set_slot_tier(slot, tier)
        return
    for slot in _every_tool_stack(state):
        if normalize_item(slot.get("item")) == tool:
            _set_slot_tier(slot, tier)


def migrate_tool_tiers(state: dict, rules: dict | None = None) -> bool:
    """Move the old farm-wide tool_tiers table onto the tool items. Idempotent.

    Any forgeable tool stack without its own tier takes the old farm-wide
    value, so current saves keep their upgrades. The table is then removed;
    nothing reads it any more.
    """
    from inventory import normalize_item

    if "tool_tiers" not in state:
        return False
    tiers = state.get("tool_tiers")
    if isinstance(tiers, dict):
        for slot in _every_tool_stack(state, rules):
            item = normalize_item(slot.get("item"))
            if item not in FORGE_TOOLS or slot.get("tier"):
                continue
            old = _clean_tier(tiers.get(item))
            if old != "basic":
                slot["tier"] = old
    state.pop("tool_tiers", None)
    return True


def forge_ore_available(state: dict, player: str | None, ore: str, rules: dict | None = None) -> int:
    """Ore the forge can use: this player's backpack plus the cabin chest."""
    from inventory import stack_count, pack_of, chest_of

    have = stack_count(chest_of(state, rules) or [], ore)
    if player:
        have += stack_count(pack_of(state, player, rules), ore)
    return have


def next_tool_tier(current: str) -> str | None:
    if current not in TOOL_TIERS:
        current = "basic"
    idx = TOOL_TIERS.index(current)
    if idx + 1 >= len(TOOL_TIERS):
        return None
    return TOOL_TIERS[idx + 1]


def tool_action_cost(state: dict, player: str | None, verb: str, rules: dict | None = None) -> int:
    """Energy for a tool action at the tier of the copy this player uses (10 / 8 / 6 / 4)."""
    from engine import energy_cost
    from inventory import TOOL_HOE, TOOL_CAN, TOOL_AXE, TOOL_PICKAXE

    base = energy_cost(verb, rules)
    mapping = {
        "till": TOOL_HOE,
        "water": TOOL_CAN,
        "chop": TOOL_AXE,
        "mine": TOOL_PICKAXE,
    }
    tool = mapping.get(verb)
    if not tool:
        return base
    return tool_scaled_cost(state, player, tool, base, rules)


def tool_scaled_cost(state: dict, player: str | None, tool: str, base: int, rules: dict | None = None) -> int:
    """Energy for using a tool, from the tier of the copy this player uses.

    A 10-energy action follows the tier table exactly (10 / 8 / 6 / 4).
    Other base costs scale the same way, so the shovel's 5-energy unearth
    is 5 / 4 / 3 / 2 and a 20-energy stump is 20 / 16 / 12 / 8.
    """
    tier = tool_tier(state, tool, player=player)
    if tier == "basic":
        return base
    basic = tool_tier_energy("basic", rules)
    if int(base) == basic:
        return tool_tier_energy(tier, rules)
    return max(1, int(round(int(base) * tool_tier_energy(tier, rules) / max(1, basic))))


def yield_with_upgrade(state: dict, tool: str, base: int, rules: dict | None = None, player: str | None = None) -> int:
    """Apply pickaxe yield enchants and axe Yield. Tool forge tiers do not add yield."""
    try:
        got = int(base)
    except (TypeError, ValueError):
        return 0
    from inventory import TOOL_PICKAXE, TOOL_AXE, stack_enchant
    from gear import held_tool_slot
    from creation import enchant_info

    if not player:
        return got
    if tool == TOOL_AXE:
        slot, _where, _idx = held_tool_slot(state, player, TOOL_AXE)
        info = enchant_info(stack_enchant(slot), rules) or {}
        try:
            bonus = int(info.get("wood_bonus") or 0)
        except (TypeError, ValueError):
            bonus = 0
        return got + max(0, bonus)
    if tool != TOOL_PICKAXE:
        return got
    slot, _where, _idx = held_tool_slot(state, player, TOOL_PICKAXE)
    info = enchant_info(stack_enchant(slot), rules) or {}
    try:
        chance = int(info.get("yield_chance") or 0)
    except (TypeError, ValueError):
        chance = 0
    if chance <= 0:
        return got
    from engine import weather_mix, player_where

    seed = int(state.get("weather_seed") or 0)
    day = int(state.get("day") or 1)
    floor = player_floor(state, player) or 0
    row, col = player_where(state, player)
    roll = weather_mix(seed, day, salt=floor * 10000 + row * 100 + col + 7701) % 100
    if roll < chance:
        got += 1
    return got


def mark_checkpoint(state: dict, floor: int) -> None:
    if not is_safe_floor(floor):
        return
    mine = mine_of(state)
    checkpoints = mine.setdefault("checkpoints", [])
    if floor not in checkpoints:
        checkpoints.append(int(floor))
        checkpoints.sort()
    mine["deepest"] = max(int(mine.get("deepest") or 0), int(floor))


def _enter_floor(state: dict, player: str, floor: int, rules: dict | None = None) -> tuple[int, int]:
    row, col = arrival_tile(state, floor, rules)
    set_player_place(state, player, AREA_MINE, row, col, floor=floor)
    mine = mine_of(state)
    mine["deepest"] = max(int(mine.get("deepest") or 0), int(floor))
    if is_safe_floor(floor, rules):
        mark_checkpoint(state, floor)
    return row, col


def enter_mine(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, display_name, log_append, who
    from inventory import pack_has, TOOL_PICKAXE
    from gear import player_has_tool
    from hills import is_mine_entrance_tile, ensure_hills

    ensure_hills(state, rules)
    ensure_mine(state, rules)
    area = player_area(state, player)
    row, col = player_where(state, player)
    if area != AREA_HILLS or not is_mine_entrance_tile(row, col):
        return False, "Enter the mine from the entrance on the north side of the hills (row 1 col 2)."
    if not is_entrance_open(state):
        if not player_has_tool(state, player, TOOL_PICKAXE, rules):
            if pickaxe_unlocked(state):
                return False, (
                    "The entrance is boarded. Buy a pickaxe from the shop, "
                    "then come back to pry it open."
                )
            return False, (
                "The entrance is boarded. A pickaxe would be needed to open it, "
                "once the way in has been found."
            )
        open_entrance(state)
        row, col = _enter_floor(state, player, 1, rules)
        msg = (
            f"{who(player, 'pry', 'pries')} the boards off the mine entrance "
            f"and {('step' if not player else 'steps')} onto floor 1 "
            f"({describe_place(AREA_MINE, row, col, floor=1)})."
        )
        log_append(state, msg, player)
        return True, msg
    row, col = _enter_floor(state, player, 1, rules)
    msg = (
        f"{display_name(player)} enters the mine and arrives on floor 1 "
        f"({describe_place(AREA_MINE, row, col, floor=1)})."
    )
    log_append(state, msg, player)
    return True, msg


def climb_up(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, display_name, log_append
    from hills import set_player_place as place_on

    if player_area(state, player) != AREA_MINE:
        return False, "There is no ladder to climb here."
    floor = player_floor(state, player) or 1
    row, col = player_where(state, player)
    tile = get_mine_tile(state, floor, row, col, rules)
    if not tile.get("exit"):
        return False, "Climb up from the shaft you arrived through."
    hit = slime_parting_hit(state, player, rules, floor=floor, row=row, col=col, as_you="leave")
    if floor <= 1:
        place_on(state, player, AREA_HILLS, MINE_ENTRANCE[0], MINE_ENTRANCE[1])
        msg = f"{display_name(player)} climbs up and leaves the mine at the entrance in the hills."
        if hit:
            msg = f"{msg} {hit}"
        log_append(state, msg, player)
        return True, msg
    dest = floor - 1
    # Arrive on the down-ladder tile of the floor above if it is already revealed,
    # otherwise on that floor's arrival shaft.
    dest_row, dest_col = arrival_tile(state, dest, rules)
    for r, c, above in iter_mine_tiles(state, dest, rules):
        if above.get("ladder") in {"open", "hidden"}:
            # Hidden still "is" the way you came, but you can't stand in a hidden shaft;
            # after climbing up you appear on the arrival tile of that floor.
            if above.get("ladder") == "open":
                dest_row, dest_col = r, c
            break
    set_player_place(state, player, AREA_MINE, dest_row, dest_col, floor=dest)
    if is_safe_floor(dest, rules):
        mark_checkpoint(state, dest)
    msg = (
        f"{display_name(player)} climbs up to floor {dest} "
        f"({describe_place(AREA_MINE, dest_row, dest_col, floor=dest)})."
    )
    if hit:
        msg = f"{msg} {hit}"
    log_append(state, msg, player)
    return True, msg


def climb_down(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, display_name, log_append

    if player_area(state, player) != AREA_MINE:
        return False, "There is no ladder down here."
    floor = player_floor(state, player) or 1
    if floor >= max_floor(rules):
        return False, "This is as deep as the mine goes."
    row, col = player_where(state, player)
    tile = get_mine_tile(state, floor, row, col, rules)
    if tile.get("ladder") == "hidden":
        return False, "A rock is in the way. Break it with a pickaxe first."
    if tile.get("ladder") != "open":
        return False, "There is no open ladder down on this tile."
    dest = floor + 1
    hit = slime_parting_hit(state, player, rules, floor=floor, row=row, col=col, as_you="leave")
    dest_row, dest_col = _enter_floor(state, player, dest, rules)
    msg = (
        f"{display_name(player)} climbs down to floor {dest} "
        f"({describe_place(AREA_MINE, dest_row, dest_col, floor=dest)})."
    )
    if hit:
        msg = f"{msg} {hit}"
    log_append(state, msg, player)
    return True, msg


def leave_mine(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    """Leave from floor 1's shaft, or refuse with a hint."""
    if player_area(state, player) != AREA_MINE:
        return False, "You are not in the mine."
    floor = player_floor(state, player) or 1
    if floor != 1:
        return False, "Climb up to floor 1, then leave."
    return climb_up(state, player, rules)


def mine_rock(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, display_name, log_append, who
    from inventory import pack_has, TOOL_PICKAXE, pack_space_for, add_to_pack, sync_inventory_view, item_name, item_label, indefinite
    from gear import player_has_tool

    if player_area(state, player) != AREA_MINE:
        return False, "There are no rocks to break on the farm. Enter the mine first."
    floor = player_floor(state, player) or 1
    row, col = player_where(state, player)
    tile = get_mine_tile(state, floor, row, col, rules)
    rock = tile.get("rock")
    if not rock:
        if tile.get("ladder") == "open":
            return False, "The ladder is already clear."
        return False, "There is no rock here to break."
    if not player_has_tool(state, player, TOOL_PICKAXE, rules):
        return False, (
            f"{display_name(player)} needs {indefinite(item_label(TOOL_PICKAXE, state=state))} "
            "in their hands or backpack to break rock. "
            "Buy one from the shop after finding the mine entrance."
        )
    item = rock
    base_got = 1
    if rock == "runestone_ore":
        item, base_got = runestone_drop(state, floor, row, col, rules)
    # Pure ore is always exactly 1; the yield enchant only helps ordinary drops.
    got = base_got if item == "pure_runestone_ore" else yield_with_upgrade(
        state, TOOL_PICKAXE, base_got, rules, player=player
    )
    if rock == "stone" and 1 <= int(floor) <= 4:
        season, year = _season_key(state)
        seed = int(state.get("weather_seed") or 0)
        roll = mine_hash(seed, season, year, floor, row, col, 5502) % 100
        gem_chance = quartz_chance(rules)
        from inventory import stack_enchant
        from gear import held_tool_slot
        from creation import enchant_info
        slot, _where, _idx = held_tool_slot(state, player, TOOL_PICKAXE)
        info = enchant_info(stack_enchant(slot), rules) or {}
        try:
            gem_chance += int(info.get("gem_bonus") or 0)
        except (TypeError, ValueError):
            pass
        if roll < gem_chance:
            item = "quartz"
    from inventory import give_or_drop_at_player
    packed, dropped, phrase = give_or_drop_at_player(state, player, item, got, rules)
    import eventlog
    drop_details = {
        "rock": rock, "floor": floor, "got": item, "qty": got,
        "packed": packed, "left_on_floor": dropped or None,
    }
    if rock == "runestone_ore":
        drop_details["pure_roll"] = runestone_pure_roll(state, floor, row, col)
        drop_details["guaranteed_floor"] = bool(_floors_cache(state).get(str(int(floor)), {}).get("pure_rock"))
        drop_details["pure_chance"] = runestone_drop_rules(rules)["pure_chance"]
        drop_details["pure"] = True if item == "pure_runestone_ore" else False
    eventlog.add(state, "mine_drop", player, drop_details, rules=rules)
    tile["rock"] = None
    revealed = tile.get("ladder") == "hidden"
    if revealed:
        tile["ladder"] = "open"
    here = describe_place(AREA_MINE, row, col, floor=floor)
    if dropped and not packed:
        msg = f"{who(player, 'break', 'breaks')} the rock at {here}. {phrase}"
    else:
        msg = f"{who(player, 'break', 'breaks')} the rock at {here} {phrase}."
        if revealed:
            msg = msg[:-1] + ", uncovering a ladder down."
    from xp import grant_xp, mining_xp

    grant_xp(state, player, "mining", mining_xp(rock, gem=(item == "quartz"), rules=rules))
    hit = slime_parting_hit(state, player, rules, floor=floor, row=row, col=col, as_you="break the rock")
    if hit:
        msg = f"{msg} {hit}"
    log_append(state, msg, player)
    return True, msg


def _splash_mine(state: dict, player: str, floor: int, row: int, col: int, rules: dict | None) -> str:
    """Break one adjacent rock. Reserved for the later Shatter enchantment."""
    from inventory import pack_space_for, add_to_pack, sync_inventory_view, item_name, TOOL_PICKAXE

    for dr, dc in ((-1, 0), (0, 1), (1, 0), (0, -1)):
        rr, cc = row + dr, col + dc
        if not (1 <= rr <= MINE_ROWS and 1 <= cc <= MINE_COLS):
            continue
        tile = get_mine_tile(state, floor, rr, cc, rules)
        rock = tile.get("rock")
        if not rock:
            continue
        got = yield_with_upgrade(state, TOOL_PICKAXE, 1, rules, player=player)
        if not pack_space_for(state, player, rock, got, rules):
            return "."
        leftover = add_to_pack(state, player, rock, got, rules)
        if leftover:
            return "."
        sync_inventory_view(state, rules)
        tile["rock"] = None
        extra = ""
        if tile.get("ladder") == "hidden":
            tile["ladder"] = "open"
            extra = ", uncovering a ladder down"
        return f", and a neighbouring rock ({item_name(rock, got)}{extra})."
    return "."


def rest_at_lantern(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, player_slot, display_name, log_append, max_energy, player_base_cap, load_rules

    rules = rules or load_rules()
    if player_area(state, player) != AREA_MINE:
        return False, "Rest at a lantern on a safe floor of the mine."
    floor = player_floor(state, player) or 1
    row, col = player_where(state, player)
    tile = get_mine_tile(state, floor, row, col, rules)
    if not tile.get("lantern"):
        return False, "Stand at the lantern to rest."
    if not is_safe_floor(floor, rules):
        return False, "There is no lantern rest on this floor."
    slot = player_slot(state, player)
    day = int(state.get("day") or 1)
    key = f"{player}:{floor}:{day}"
    mine = mine_of(state)
    rests = mine.setdefault("rests", {})
    if rests.get(key):
        return False, f"{display_name(player)} has already rested at this lantern today."
    cap = player_base_cap(state, player, rules)
    energy = int(slot.get("energy") or 0)
    if energy >= cap:
        return False, f"{display_name(player)} is already at full energy."
    gained = min(rest_energy_amount(rules), cap - energy)
    slot["energy"] = energy + gained
    rests[key] = True
    mark_checkpoint(state, floor)
    msg = (
        f"{display_name(player)} rests by the lantern on floor {floor} "
        f"and recovers {gained} energy ({slot['energy']}/{cap})."
    )
    log_append(state, msg, player)
    return True, msg


def _elevator_here(state: dict, player: str, rules: dict | None = None):
    """(floor, tile) when the player stands on the elevator tile in the mine, else (None, error)."""
    from engine import player_where

    if player_area(state, player) != AREA_MINE:
        return None, "There is no elevator here. The mine elevator is in the mine."
    floor = player_floor(state, player) or 1
    row, col = player_where(state, player)
    tile = get_mine_tile(state, floor, row, col, rules)
    if not tile.get("elevator"):
        if elevator_floor_has_centre(floor, rules):
            return None, "Stand on the elevator in the middle of the floor first."
        return None, "There is no elevator on this floor. Elevators are on floor 1 and every fifth floor."
    return floor, tile


def repair_elevator(state: dict, player: str, rules: dict | None = None, crops=None) -> tuple[bool, str]:
    """Repair this floor's broken elevator stop (or the final platform) with wood."""
    from engine import display_name, log_append
    from inventory import item_name

    floor, tile = _elevator_here(state, player, rules)
    if floor is None:
        return False, tile
    kind = tile.get("elevator")
    if kind == ELEVATOR_KIND_CAR:
        return False, "The elevator car on floor 1 never needs repairs."
    if elevator_is_repaired(state, floor, rules):
        what = "platform" if kind == ELEVATOR_KIND_PLATFORM else "elevator stop"
        return False, f"This {what} on floor {floor} is already repaired."
    cost = elevator_repair_cost(rules)
    from inventory import have_cost, pay_cost
    ok, err = have_cost(state, player, cost, rules, pack_only=True)
    if not ok:
        parts = " and ".join(item_name(k, v, crops, state=state) for k, v in cost.items())
        what = "the final platform" if kind == ELEVATOR_KIND_PLATFORM else "the elevator stop"
        return False, f"Repairing {what} needs {parts}. {err}"
    pay_cost(state, player, cost, rules, pack_only=True)
    rec = elevator_state(state)
    rec["repaired"] = sorted(set(rec["repaired"]) | {int(floor)})
    tile["elevator_ok"] = True
    if kind == ELEVATOR_KIND_PLATFORM:
        tail = "The floor 1 car can now take you here, the last stop."
    else:
        tail = f"The floor 1 car can now take you to floor {floor} (and back up)."
    what = "the final platform's rails and boards" if kind == ELEVATOR_KIND_PLATFORM else "the elevator stop's rails and guides"
    msg = f"{display_name(player)} repairs {what} on floor {floor}. {tail} Repairs stay through the seasons."
    log_append(state, msg, player)
    return True, msg


def elevator_legal_actions(state: dict, player: str | None, floor: int, tile: dict, energy: int,
                           rules: dict | None = None) -> list[str]:
    """Legal elevator commands from the elevator tile: repair, or ride."""
    from engine import energy_cost

    kind = tile.get("elevator")
    ride = energy >= energy_cost("ride_elevator", rules)
    out: list[str] = []
    if kind == ELEVATOR_KIND_CAR:
        if ride:
            out.extend(f"elevator {f}" for f in repaired_elevator_floors(state, rules))
    elif elevator_is_repaired(state, floor, rules):
        if ride:
            out.append("elevator 1")
    elif energy >= energy_cost("repair_elevator", rules):
        out.append("repair elevator")
    return out


def _parse_elevator_dest(dest) -> int | str | None:
    text = str(dest or "").strip().lower()
    for word in ("floor", "to", "the", "level"):
        text = " ".join(w for w in text.split() if w != word)
    if not text:
        return None
    if text in {"up", "top", "car", "surface", "first", "one", "back"}:
        return ELEVATOR_CAR_FLOOR
    try:
        return int(text)
    except ValueError:
        return text


def take_elevator(state: dict, player: str, dest, rules: dict | None = None) -> tuple[bool, str]:
    """Ride the elevator: from the floor 1 car to a repaired stop, or from a stop back to floor 1."""
    from engine import display_name, log_append

    floor, tile = _elevator_here(state, player, rules)
    if floor is None:
        return False, tile
    kind = tile.get("elevator")
    repaired = repaired_elevator_floors(state, rules)
    want = _parse_elevator_dest(dest)
    if kind == ELEVATOR_KIND_CAR:
        if not repaired:
            return False, (
                "No elevator stop has been repaired yet. Reach a stop on floor "
                f"{', '.join(str(f) for f in elevator_stop_floors(rules))} and repair it first."
            )
        if want is None:
            if len(repaired) == 1:
                want = repaired[0]
            else:
                return False, "Where to? Repaired stops: " + ", ".join(f"floor {f}" for f in repaired) + ". Use: elevator <floor>"
        if not isinstance(want, int):
            return False, "Usage: elevator <floor>   (repaired stops: " + ", ".join(str(f) for f in repaired) + ")"
        if want == ELEVATOR_CAR_FLOOR:
            return False, "The car is already on floor 1."
        if want not in repaired:
            if want in elevator_stop_floors(rules):
                return False, f"The stop on floor {want} is not repaired yet. Repaired stops: " + ", ".join(str(f) for f in repaired) + "."
            return False, "There is no elevator stop on that floor. Repaired stops: " + ", ".join(str(f) for f in repaired) + "."
        dest_floor = want
    else:
        if not elevator_is_repaired(state, floor, rules):
            return False, f"The elevator on floor {floor} is broken. Repair it with 5 wood first."
        if want not in (None, ELEVATOR_CAR_FLOOR):
            return False, "From a stop the elevator only goes up to floor 1. Use: elevator 1"
        dest_floor = ELEVATOR_CAR_FLOOR
    get_floor(state, dest_floor, rules)
    set_player_place(state, player, AREA_MINE, CENTER[0], CENTER[1], floor=dest_floor)
    mine = mine_of(state)
    mine["deepest"] = max(int(mine.get("deepest") or 0), int(dest_floor))
    if is_safe_floor(dest_floor, rules):
        mark_checkpoint(state, dest_floor)
    where = "the car on floor 1" if dest_floor == ELEVATOR_CAR_FLOOR else (
        "the final platform on floor " + str(dest_floor) if dest_floor >= max_floor(rules) else f"the stop on floor {dest_floor}"
    )
    msg = f"{display_name(player)} rides the elevator {'up' if dest_floor < floor else 'down'} to {where}."
    log_append(state, msg, player)
    return True, msg


def forge_tool(state: dict, player: str, tool: str, want_tier: str | None, rules: dict | None = None) -> tuple[bool, str]:
    from engine import display_name, log_append
    from town import is_player_at_forge, forge_too_far_message
    from inventory import (
        normalize_item,
        take_available,
        item_count,
        item_label,
        TOOL_HOE,
        TOOL_CAN,
        TOOL_AXE,
        TOOL_SHOVEL,
        TOOL_PICKAXE,
        indefinite,
    )

    from inventory import pack_has, tool_display_noun
    from gear import held_tool_slot

    if not is_player_at_forge(state, player):
        return False, forge_too_far_message()
    raw = normalize_item(tool) or str(tool or "").strip().lower().replace(" ", "_")
    if raw not in FORGE_TOOLS:
        return False, "You can forge the hoe, watering can, axe, shovel, or pickaxe."
    if not pack_has(state, player, raw, 1, rules):
        return False, (
            f"Carry the {item_label(raw)} in your hands or backpack to upgrade it at the forge. "
            "Tools left in the chest stay as they are."
        )
    current = tool_tier(state, raw, player=player)
    old_noun = tool_display_noun(raw, 1, tier=current)
    nxt = next_tool_tier(current)
    if not nxt:
        return False, f"The {old_noun} is already gold-tier."
    if want_tier:
        want = str(want_tier).strip().lower()
        if want not in TIER_ORE:
            return False, "Upgrade in order: copper, then iron, then gold."
        if want != nxt:
            return False, f"The next upgrade for the {item_label(raw)} is {nxt}."
    ore = TIER_ORE[nxt]
    need = upgrade_ore_cost(rules)
    have = forge_ore_available(state, player, ore, rules)
    if have < need:
        return False, (
            f"Forging {indefinite(tool_display_noun(raw, 1, tier=nxt))} takes {need} {ORE_LABELS[ore]}. "
            f"You have {have} in your backpack and the chest."
        )
    take_available(state, ore, need, player, pack_only=False, rules=rules)
    # Paying rewrites the pack list, so look the tool up again. held_tool_slot
    # is deterministic, so this is the same copy tool_tier read above.
    slot, _where, _idx = held_tool_slot(state, player, raw)
    if not slot:
        return False, f"The {old_noun} went missing before it could be forged."
    _set_slot_tier(slot, nxt)
    from inventory import sync_inventory_view
    sync_inventory_view(state, rules)
    cost = tool_tier_energy(nxt, rules)
    if raw == TOOL_SHOVEL:
        use = "Unearthing now costs less energy."
    else:
        use = f"It now costs {cost} energy to use."
    msg = f"{display_name(player)} forges the {old_noun} to {nxt} at the forge. {use}"
    log_append(state, msg, player)
    return True, msg


def last_checkpoint(state: dict, rules: dict | None = None) -> int | None:
    mine = mine_of(state)
    points = [int(n) for n in (mine.get("checkpoints") or []) if is_safe_floor(int(n), rules)]
    return max(points) if points else None


def wake_place_after_mine_passout(
    state: dict,
    rules: dict | None = None,
    *,
    season_changed: bool = False,
) -> tuple[str, int, int, int | None]:
    """Where a player who passed out in the mine wakes (pack kept, 50 energy)."""
    return AREA_HILLS, MINE_ENTRANCE[0], MINE_ENTRANCE[1], None


def mine_summary(state: dict, rules: dict | None = None) -> str:
    ensure_mine(state, rules)
    if not is_entrance_open(state):
        if state.get("mine_entrance_found"):
            return "The mine: the entrance has been found, but it is still boarded."
        return "The mine: a boarded entrance waits in the north hills."
    mine = mine_of(state)
    deepest = int(mine.get("deepest") or 0)
    points = mine.get("checkpoints") or []
    repaired = repaired_elevator_floors(state, rules)
    lift = (
        " Elevator stops repaired: " + ", ".join(f"floor {f}" for f in repaired) + "."
        if repaired
        else " The floor 1 elevator has no repaired stops yet."
    )
    if deepest:
        return f"The mine is open. Deepest this season: floor {deepest}.{lift}"
    return f"The mine is open. No one has gone deeper than the entrance this season.{lift}"


def describe_mine_tile(state: dict, floor: int, row: int, col: int, rules: dict | None = None) -> str:
    from engine import position_name, display_name, players_at
    from sprites import sprite_key

    tile = get_mine_tile(state, floor, row, col, rules)
    here = position_name(row, col)
    bits = []
    if tile.get("rock"):
        rock = tile["rock"]
        if rock == "stone":
            bits.append("a rock")
        elif rock == "runestone_ore":
            bits.append("a smooth, rounded runestone rock")
        else:
            bits.append(f"a rock with {ORE_LABELS.get(rock, rock)}")
        if tile.get("ladder") == "hidden":
            bits.append("nothing else obvious")
    if tile.get("ladder") == "open":
        bits.append("a ladder down")
    if tile.get("exit"):
        bits.append("the shaft back up" if floor > 1 else "the way out of the mine")
    if tile.get("lantern"):
        bits.append("a lantern you can rest by")
    if tile.get("elevator"):
        bits.append(elevator_tile_phrase(tile, floor, rules))
    slime = slime_at(state, floor, row, col, rules)
    if slime:
        kind = slime.get("kind") or SLIME_KIND
        bits.append(f"a {kind} slime")
    if tile.get("drop"):
        bits.append(f"{ORE_LABELS.get(tile['drop'], tile['drop'])} on the ground")
    body = ", ".join(bits) + "." if bits else "clear stone floor."
    from inventory import ground_look_phrase
    typ = "a safe chamber" if tile.get("type") == "mine_safe" else "a mine tunnel"
    who_here = players_at(state, row, col, area=AREA_MINE, floor=floor)
    who_bit = ""
    if who_here:
        names = ", ".join(display_name(n) for n in who_here)
        who_bit = f" {names} standing here."
    key = sprite_key(tile, None, row, col, floor=floor)
    ground = ground_look_phrase(state, AREA_MINE, row, col, floor=floor)
    return f"  {here} on mine floor {floor} — {typ}. {body.capitalize() if body[:1].islower() else body}{ground}{who_bit} (sprite: {key})"


def elevator_tile_phrase(tile: dict, floor: int, rules: dict | None = None) -> str:
    """Words for the elevator tile in Text View, the web side panel and mini-map."""
    kind = tile.get("elevator")
    ok = bool(tile.get("elevator_ok"))
    if kind == ELEVATOR_KIND_CAR:
        return "the elevator car (ride it down with `elevator <floor>` to any repaired stop)"
    cost = " and ".join(f"{v} {k}" for k, v in elevator_repair_cost(rules).items())
    if kind == ELEVATOR_KIND_PLATFORM:
        if ok:
            return "the final platform, its rails and boards mended (`elevator 1` rides back up)"
        return f"the final platform, rails around solid boards with no shaft down, in need of repair (`repair elevator`, {cost})"
    if ok:
        return "an elevator stop, rails around a shaft, repaired (`elevator 1` rides back up)"
    return f"an elevator stop, rails around a shaft going down, broken (`repair elevator`, {cost})"


def map_cell_lines(tile: dict) -> tuple[str, str]:
    """Two short mini-map lines. Labels fit 10 chars."""
    if tile.get("slime"):
        return "slime", str(tile.get("slime") or "grey")[:10]
    if tile.get("rock"):
        rock = tile.get("rock")
        top = {
            "copper_ore": "copper",
            "iron_ore": "iron",
            "gold_ore": "gold",
            "runestone_ore": "rune",
        }.get(rock, "rock")
        bot = "rock"
        return top, bot
    if tile.get("drop"):
        return str(tile.get("drop") or "loot")[:10], "drop"
    if tile.get("ladder") == "open":
        return "ladder", "down"
    if tile.get("lantern"):
        return "lantern", "rest"
    if tile.get("elevator"):
        kind = tile.get("elevator")
        if kind == ELEVATOR_KIND_CAR:
            return "elevator", "car"
        label = "platform" if kind == ELEVATOR_KIND_PLATFORM else "lift stop"
        return label, ("ready" if tile.get("elevator_ok") else "broken")
    if tile.get("exit"):
        return "shaft", "up"
    if tile.get("type") == "mine_safe":
        return "chamber", "safe"
    return "tunnel", "floor"


def migrate_mine(state: dict, rules: dict | None = None) -> bool:
    """Idempotent mine fields. Does not touch farm tiles, gold, packs, or the turn."""
    changed = False
    if ensure_mine(state, rules):
        changed = True
    from inventory import migrate_ground
    if migrate_ground(state, rules):
        changed = True
    if migrate_tool_tiers(state, rules):
        changed = True
    mine = mine_of(state)
    floors = mine.get("floors")
    if isinstance(floors, dict):
        for key, data in list(floors.items()):
            try:
                floor = int(key)
            except (TypeError, ValueError):
                continue
            if isinstance(data, dict) and _refresh_floor_phase3(state, floor, data, rules):
                floors[key] = data
                changed = True
    return changed


def _roll_slimes(state: dict, floor: int, arrival: tuple[int, int], rules: dict | None,
                 seed: int, season: str, year: int) -> list:
    """Place zero or more grey slimes on a non-safe floor, never on the arrival tile."""
    lo, hi = slime_count_range(floor, rules)
    if hi <= 0:
        return []
    n = lo + mine_hash(seed, season, year, floor, 6601) % (hi - lo + 1)
    cells = [
        (r, c)
        for r in range(1, MINE_ROWS + 1)
        for c in range(1, MINE_COLS + 1)
        if (r, c) != arrival
    ]
    slimes = []
    available = list(cells)
    kind = slime_cfg(rules).get("kind") or SLIME_KIND
    hp = slime_hp_amount(rules)
    for i in range(n):
        if not available:
            break
        row, col = _pick_cell(available, seed, season, year, floor, 6602 + i)
        available = [cell for cell in available if cell != (row, col)]
        slimes.append({
            "kind": kind,
            "hp": hp,
            "row": row,
            "col": col,
        })
    return slimes


def _migrate_slime_key(data: dict) -> bool:
    """Convert a leftover single-slime save (`slime`) into `slimes`. Idempotent."""
    if not isinstance(data, dict):
        return False
    if isinstance(data.get("slimes"), list):
        if "slime" in data:
            del data["slime"]
            return True
        return False
    if "slime" not in data:
        return False
    old = data.get("slime")
    if isinstance(old, dict) and int(old.get("hp") or 0) > 0:
        data["slimes"] = [old]
    elif isinstance(old, list):
        data["slimes"] = [s for s in old if isinstance(s, dict) and int(s.get("hp") or 0) > 0]
    else:
        data["slimes"] = []
    del data["slime"]
    return True


def _living_slimes(data: dict) -> list:
    """Living slime dicts on this floor, after migrating any old single-slime key."""
    _migrate_slime_key(data)
    slimes = data.get("slimes") if isinstance(data, dict) else None
    if not isinstance(slimes, list):
        return []
    living = []
    for slime in slimes:
        if not isinstance(slime, dict):
            continue
        try:
            if int(slime.get("hp") or 0) > 0:
                living.append(slime)
        except (TypeError, ValueError):
            continue
    if living != slimes:
        data["slimes"] = living
    return living


def _clear_slime_tiles(data: dict) -> None:
    tiles = data.get("tiles") if isinstance(data, dict) else None
    if not isinstance(tiles, list):
        return
    for row in tiles:
        if not isinstance(row, list):
            continue
        for tile in row:
            if isinstance(tile, dict) and "slime" in tile:
                tile["slime"] = None


def _sync_slime_tiles(data: dict) -> None:
    _clear_slime_tiles(data)
    tiles = data.get("tiles") or []
    for slime in _living_slimes(data):
        try:
            row, col = int(slime["row"]), int(slime["col"])
        except (TypeError, ValueError, KeyError):
            continue
        if 1 <= row <= len(tiles) and 1 <= col <= len(tiles[row - 1]):
            tile = tiles[row - 1][col - 1]
            if isinstance(tile, dict):
                tile["slime"] = slime.get("kind") or SLIME_KIND


def _sync_slime_tile(data: dict) -> None:
    """Alias kept for older call sites and tests."""
    _sync_slime_tiles(data)


def _sync_elevator(state: dict, floor: int, data: dict, rules: dict | None = None) -> bool:
    """Put the elevator (and its repaired flag) on the centre tile. Idempotent.

    Older floors made before elevators had their centre free-for-all; anything
    there is moved out of the way first. Every other tile never holds one.
    """
    tiles = data.get("tiles") if isinstance(data, dict) else None
    if not isinstance(tiles, list):
        return False
    changed = False
    kind = elevator_kind_for_floor(floor, rules)
    ok = bool(kind and kind != ELEVATOR_KIND_CAR and elevator_is_repaired(state, floor, rules))
    for r, row in enumerate(tiles, 1):
        if not isinstance(row, list):
            continue
        for c, tile in enumerate(row, 1):
            if not isinstance(tile, dict):
                continue
            want = kind if (kind and (r, c) == CENTER) else False
            if tile.get("elevator") != want:
                tile["elevator"] = want
                changed = True
            want_ok = ok if want else False
            if bool(tile.get("elevator_ok")) != want_ok or (not want and "elevator_ok" in tile):
                if want:
                    tile["elevator_ok"] = want_ok
                else:
                    tile.pop("elevator_ok", None)
                changed = True
    if kind and not data.get("elevator_centre"):
        season, year = _season_key(state)
        seed = int(state.get("weather_seed") or 0)
        if _clear_elevator_centre(data, floor, seed, season, year):
            changed = True
        data["elevator_centre"] = True
        changed = True
    return changed


def _refresh_floor_phase3(state: dict, floor: int, data: dict, rules: dict | None = None) -> bool:
    """Place the elevator and fill in slimes on already-generated floors. Idempotent."""
    changed = _sync_elevator(state, floor, data, rules)
    if _migrate_slime_key(data):
        changed = True
    if "slimes" not in data:
        season, year = _season_key(state)
        seed = int(state.get("weather_seed") or 0)
        arrival = (1, 1)
        for r, row in enumerate(data.get("tiles") or [], 1):
            if not isinstance(row, list):
                continue
            for c, tile in enumerate(row, 1):
                if isinstance(tile, dict) and tile.get("exit"):
                    arrival = (r, c)
        data["slimes"] = _roll_slimes(state, floor, arrival, rules, seed, season, year)
        changed = True
    _sync_slime_tiles(data)
    return changed


def slime_at(state: dict, floor: int, row: int, col: int, rules: dict | None = None) -> dict | None:
    data = get_floor(state, floor, rules)
    try:
        row, col = int(row), int(col)
    except (TypeError, ValueError):
        return None
    for slime in _living_slimes(data):
        try:
            if int(slime["row"]) == row and int(slime["col"]) == col:
                return slime
        except (TypeError, ValueError, KeyError):
            continue
    return None


def slime_in_reach(state: dict, player: str, rules: dict | None = None) -> dict | None:
    """A living slime on the same tile as the player."""
    from engine import player_where

    if player_area(state, player) != AREA_MINE:
        return None
    floor = player_floor(state, player) or 1
    row, col = player_where(state, player)
    return slime_at(state, floor, row, col, rules)


def _give_or_drop(state: dict, player: str, floor: int, row: int, col: int,
                  item: str, n: int, rules: dict | None) -> str:
    from inventory import (
        pack_space_count, add_to_pack, add_to_ground, sync_inventory_view, item_name,
    )

    packed = 0
    left = max(0, int(n or 0))
    if player and left:
        room = pack_space_count(state, player, item, rules)
        take = min(room, left)
        if take:
            leftover = add_to_pack(state, player, item, take, rules)
            packed = take - leftover
            left = left - packed
    sync_inventory_view(state, rules)
    if left:
        add_to_ground(state, AREA_MINE, row, col, item, left, floor=floor, rules=rules)
        if packed:
            return (
                f" and packs {item_name(item, packed)}. "
                f"Your pack is full, so {item_name(item, left)} "
                f"land{'s' if left == 1 else ''} at your feet"
            )
        if left == 1:
            bare = item_name(item, 1).split(" ", 1)[-1]
            return f". Your pack is full, so the {bare} lands at your feet"
        return (
            f". Your pack is full, so {item_name(item, left)} land at your feet"
        )
    return f" and packs {item_name(item, packed or n)}"


def slime_parting_hit(
    state: dict,
    player: str,
    rules: dict | None = None,
    *,
    floor: int | None = None,
    row: int | None = None,
    col: int | None = None,
    as_you: str = "leave",
) -> str:
    """A live slime on the given (or current) tile lashes out. Returns a log clause or ''."""
    from hills import hurt_hp, player_hp, faint_from_hp
    from engine import player_where

    if floor is None or row is None or col is None:
        if player_area(state, player) != AREA_MINE:
            return ""
        floor = player_floor(state, player) or 1
        row, col = player_where(state, player)
    slime = slime_at(state, int(floor), int(row), int(col), rules)
    if not slime:
        return ""
    lost = hurt_hp(state, player, slime_damage_amount(rules), rules)
    kind = slime.get("kind") or SLIME_KIND
    phrase = f"The {kind} slime lashes out as you {as_you}: -{lost} HP"
    hp, _cap = player_hp(state, player, rules)
    if hp <= 0:
        faint = faint_from_hp(state, player, rules)
        return f"{phrase}. {faint}"
    return phrase


def strike_slime(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import player_where, display_name, log_append, who
    from hills import hurt_hp, player_hp, faint_from_hp

    slime = slime_in_reach(state, player, rules)
    if not slime:
        return False, "There is no slime here to strike. Stand on the slime."
    floor = player_floor(state, player) or 1
    row, col = player_where(state, player)
    data = get_floor(state, floor, rules)
    dealt = strike_damage_amount(rules)
    slime["hp"] = max(0, int(slime.get("hp") or 0) - dealt)
    kind = slime.get("kind") or SLIME_KIND
    if slime["hp"] <= 0:
        sr, sc = int(slime["row"]), int(slime["col"])
        slimes = data.get("slimes") if isinstance(data.get("slimes"), list) else []
        data["slimes"] = [s for s in slimes if s is not slime and int(s.get("hp") or 0) > 0]
        _sync_slime_tiles(data)
        loot = _give_or_drop(state, player, floor, sr, sc, "goo", 1, rules)
        msg = (
            f"{who(player, 'strike', 'strikes')} the {kind} slime and defeats it{loot}."
        )
        from xp import grant_xp, combat_xp

        grant_xp(state, player, "combat", combat_xp(kind, rules=rules))
        log_append(state, msg, player)
        return True, msg
    lost = hurt_hp(state, player, slime_damage_amount(rules), rules)
    hp, cap = player_hp(state, player, rules)
    msg = (
        f"{who(player, 'strike', 'strikes')} the {kind} slime ({dealt} damage, "
        f"{slime['hp']} HP left) and takes {lost} HP ({hp}/{cap})."
    )
    if hp <= 0:
        faint = faint_from_hp(state, player, rules)
        msg = f"{msg} {faint}"
        log_append(state, msg, player)
        return True, msg
    log_append(state, msg, player)
    return True, msg


def flee_slime(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    """Flee is no longer a separate action; walking off the tile is the way out."""
    return False, (
        "There's no separate flee action. Walk off the tile — "
        "the slime will lash out as you leave."
    )


def try_take_mine_drop(state: dict, player: str, args: list, rules: dict | None = None):
    """Flush a legacy mine tile drop into the ground map, then let take() handle it."""
    from inventory import migrate_ground, normalize_item, add_to_ground
    from engine import player_where

    migrate_ground(state, rules)
    if player_area(state, player) != AREA_MINE:
        return False, False, ""
    floor = player_floor(state, player) or 1
    row, col = player_where(state, player)
    tile = get_mine_tile(state, floor, row, col, rules)
    drop = tile.get("drop")
    if drop:
        item = normalize_item(drop) or str(drop).strip().lower()
        if item:
            add_to_ground(state, AREA_MINE, row, col, item, 1, floor=floor, rules=rules)
        tile["drop"] = None
    return False, False, ""
