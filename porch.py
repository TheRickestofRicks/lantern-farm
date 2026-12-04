"""LUM-132: the porch light (Lumen's idea, 2026-12-03).

Light the cabin door lantern at dusk. While it is lit:
- a partner sleeping away has homesickness softened (one homesickness step less
  energy lost that morning, never below 0; the homesickness stacks are kept);
- the Lantern's Beckon: a step heading home (closer to the cabin) costs 1 less
  energy, but only once the player has already taken 2 consecutive steps
  homeward. Rick's rule (2026-12-04): stepping one tile away and back must not
  earn anything, and neither must two away and two back.

The lantern goes out at dawn. State lives in state["porch_light"] =
{"lit": bool, "lit_day": day}; each player slot keeps "homeward_streak".
"""
from __future__ import annotations

from collections import deque

PORCH_KEY = "porch_light"
STREAK_KEY = "homeward_streak"

DEFAULT_PORCH_RULES = {
    "homesickness_relief": 5,   # one homesickness step
    "beckon_discount": 1,      # energy off a beckoned step
    "beckon_after_steps": 2,   # consecutive homeward steps needed before the Beckon applies
}


def porch_rules(rules: dict | None = None) -> dict:
    from engine import load_rules

    rules = rules or load_rules()
    cfg = rules.get("porch_light") if isinstance(rules, dict) else None
    out = dict(DEFAULT_PORCH_RULES)
    if isinstance(cfg, dict):
        for key in out:
            try:
                if cfg.get(key) is not None:
                    out[key] = max(0, int(cfg[key]))
            except (TypeError, ValueError):
                pass
    return out


# --- lit state ---------------------------------------------------------------

def porch_light_state(state: dict) -> dict:
    rec = state.get(PORCH_KEY)
    if not isinstance(rec, dict):
        rec = {"lit": False}
        state[PORCH_KEY] = rec
    rec.setdefault("lit", False)
    return rec


def porch_light_is_lit(state: dict) -> bool:
    rec = (state or {}).get(PORCH_KEY)
    return bool(isinstance(rec, dict) and rec.get("lit"))


def dusk_has_come(state: dict, player: str, rules: dict | None = None) -> bool:
    """True from sunset on this player's clock (their clock may run past midnight)."""
    import daytime

    minute = daytime.player_minute(state, player, rules)
    _rise, sunset = daytime.today_daylight(state, rules)
    tod = daytime.clock_of_day(minute, rules)
    # Past midnight on the same day (minute >= day length) is still night.
    if int(minute) >= daytime.day_minutes(rules):
        return True
    return tod >= sunset


def player_at_porch(state: dict, player: str) -> bool:
    """The farm cabin tile (the doorstep) or the door tile inside the cabin."""
    from engine import CABIN_ROW, CABIN_COL, player_where
    from hills import player_area, AREA_FARM, AREA_CABIN
    from cabin import CABIN_DOOR

    area = player_area(state, player)
    here = tuple(player_where(state, player))
    if area == AREA_FARM and here == (CABIN_ROW, CABIN_COL):
        return True
    if area == AREA_CABIN and here == tuple(CABIN_DOOR):
        return True
    return False


def light_porch_light(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import display_name, log_append, who

    if porch_light_is_lit(state):
        return False, "The porch lantern is already lit."
    if not player_at_porch(state, player):
        return False, (
            "Light the porch lantern at the cabin door: stand on the cabin tile outside, "
            "or at the door inside the cabin."
        )
    if not dusk_has_come(state, player, rules):
        import daytime
        _rise, sunset = daytime.today_daylight(state, rules)
        return False, (
            f"The porch lantern is lit at dusk, from {daytime.format_clock(sunset, rules)}. "
            "Come back when the sun is going down."
        )
    rec = porch_light_state(state)
    rec["lit"] = True
    rec["lit_day"] = int(state.get("day") or 1)
    rec["lit_by"] = player
    msg = (
        f"{who(player, 'light', 'lights')} the porch lantern by the cabin door. "
        "Its warm glow will be there for anyone coming home tonight."
    )
    log_append(state, msg, player)
    return True, msg


def put_out_porch_light(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    from engine import log_append, who

    if not porch_light_is_lit(state):
        return False, "The porch lantern is not lit."
    if not player_at_porch(state, player):
        return False, "Put out the porch lantern at the cabin door."
    rec = porch_light_state(state)
    rec["lit"] = False
    msg = f"{who(player, 'put', 'puts')} out the porch lantern."
    log_append(state, msg, player)
    return True, msg


def dawn_porch_light(state: dict) -> list[str]:
    """At dawn the porch lantern goes out and every homeward streak resets."""
    from engine import known_players, player_slot

    notes = []
    rec = state.get(PORCH_KEY)
    if isinstance(rec, dict) and rec.get("lit"):
        rec["lit"] = False
        notes.append("The porch lantern has gone out with the dawn.")
    for name in known_players():
        slot = player_slot(state, name)
        if isinstance(slot, dict):
            slot.pop(STREAK_KEY, None)
    return notes


def migrate_porch_light(state: dict) -> bool:
    # A missing porch_light means the lantern is unlit, and the record is
    # written the first time it is lit, so loading an old save rewrites nothing.
    return False


# --- homesickness ------------------------------------------------------------

def porch_homesickness_relief(state: dict, penalty: int, rules: dict | None = None) -> int:
    """How much of tonight's homesickness penalty the lit porch lantern softens."""
    if penalty <= 0 or not porch_light_is_lit(state):
        return 0
    relief = int(porch_rules(rules)["homesickness_relief"])
    return max(0, min(int(penalty), relief))


# --- distance to home --------------------------------------------------------

def _node(area: str, floor, row: int, col: int) -> tuple:
    return (area, int(floor) if floor else None, int(row), int(col))


def player_node(state: dict, player: str) -> tuple:
    from engine import player_where, player_slot
    from hills import player_area, AREA_MINE

    area = player_area(state, player)
    row, col = player_where(state, player)
    floor = None
    if area == AREA_MINE:
        try:
            floor = int(player_slot(state, player).get("floor") or 1)
        except (TypeError, ValueError):
            floor = 1
    return _node(area, floor, row, col)


def _neighbours_8(row: int, col: int, rows: int = 3, cols: int = 3):
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            r, c = row + dr, col + dc
            if 1 <= r <= rows and 1 <= c <= cols:
                yield r, c


def home_distances(state: dict, rules: dict | None = None) -> dict:
    """Fewest steps from every place to home (the cabin), ignoring rocks.

    Steps are 8-direction tiles inside an area, the cabin-tile crossings to the
    hills and town, entering or leaving the mine, and climbing one mine floor.
    Inside the cabin and the cellar counts as home (distance 0), as does the
    farm cabin tile.
    """
    from engine import CABIN_ROW, CABIN_COL
    from hills import AREA_FARM, AREA_HILLS, AREA_MINE, AREA_CABIN, AREA_CELLAR, AREA_TOWN
    from hills import HILLS_GATE, MINE_ENTRANCE
    from town import TOWN_ENTRANCE
    from mine import arrival_tile, iter_mine_tiles, max_floor

    cabin = (CABIN_ROW, CABIN_COL)
    nodes = []
    for r in range(1, 4):
        for c in range(1, 4):
            nodes.append(_node(AREA_FARM, None, r, c))
            nodes.append(_node(AREA_HILLS, None, r, c))
            nodes.append(_node(AREA_TOWN, None, r, c))
            nodes.append(_node(AREA_CABIN, None, r, c))
            nodes.append(_node(AREA_CELLAR, None, r, c))
    floors = max_floor(rules)
    for f in range(1, floors + 1):
        for r in range(1, 4):
            for c in range(1, 4):
                nodes.append(_node(AREA_MINE, f, r, c))

    edges: dict[tuple, list[tuple]] = {n: [] for n in nodes}

    def link(a, b):
        if a in edges and b in edges:
            edges[a].append(b)
            edges[b].append(a)

    for area in (AREA_FARM, AREA_HILLS, AREA_TOWN, AREA_CABIN, AREA_CELLAR):
        for r in range(1, 4):
            for c in range(1, 4):
                for nr, nc in _neighbours_8(r, c):
                    if (nr, nc) > (r, c):
                        link(_node(area, None, r, c), _node(area, None, nr, nc))
    for f in range(1, floors + 1):
        for r in range(1, 4):
            for c in range(1, 4):
                for nr, nc in _neighbours_8(r, c):
                    if (nr, nc) > (r, c):
                        link(_node(AREA_MINE, f, r, c), _node(AREA_MINE, f, nr, nc))
    link(_node(AREA_FARM, None, *cabin), _node(AREA_HILLS, None, *HILLS_GATE))
    link(_node(AREA_FARM, None, *cabin), _node(AREA_TOWN, None, *TOWN_ENTRANCE))
    link(_node(AREA_FARM, None, *cabin), _node(AREA_CABIN, None, 3, 1))
    # Mine: the hills entrance leads to floor 1's way out; each floor's shaft up
    # climbs to the floor above (its way out).
    try:
        f1_exit = arrival_tile(state, 1, rules)
    except Exception:
        f1_exit = (1, 1)
    link(_node(AREA_HILLS, None, *MINE_ENTRANCE), _node(AREA_MINE, 1, *f1_exit))
    for f in range(2, floors + 1):
        try:
            below_exit = arrival_tile(state, f, rules)
        except Exception:
            below_exit = (1, 1)
        # Climbing up from floor f's shaft lands on floor f-1's open down-ladder,
        # or on floor f-1's arrival shaft if that ladder is still hidden.
        try:
            above = arrival_tile(state, f - 1, rules)
            for r, c, tile in iter_mine_tiles(state, f - 1, rules):
                if tile.get("ladder") in {"open", "hidden"}:
                    if tile.get("ladder") == "open":
                        above = (r, c)
                    break
        except Exception:
            above = (1, 1)
        link(_node(AREA_MINE, f, *below_exit), _node(AREA_MINE, f - 1, *above))

    home = [_node(AREA_CABIN, None, r, c) for r in range(1, 4) for c in range(1, 4)]
    home += [_node(AREA_CELLAR, None, r, c) for r in range(1, 4) for c in range(1, 4)]
    home.append(_node(AREA_FARM, None, *cabin))
    dist = {h: 0 for h in home}
    queue = deque(home)
    while queue:
        n = queue.popleft()
        for m in edges.get(n, []):
            if m not in dist:
                dist[m] = dist[n] + 1
                queue.append(m)
    return dist


# --- the Lantern's Beckon ----------------------------------------------------

# Verbs that can be one step between places outside the move functions (which
# handle their own steps). Everything else resets the homeward streak.
TRANSITION_VERBS = {"climb", "leave", "enter", "elevator", "ride"}


def player_streak(state: dict, player: str) -> int:
    from engine import player_slot

    try:
        return max(0, int(player_slot(state, player).get(STREAK_KEY) or 0))
    except (TypeError, ValueError):
        return 0


def set_player_streak(state: dict, player: str, value: int) -> None:
    from engine import player_slot

    slot = player_slot(state, player)
    if value > 0:
        slot[STREAK_KEY] = int(value)
    else:
        slot.pop(STREAK_KEY, None)


def beckon_path_discount(
    state: dict,
    player: str,
    path: list[tuple],
    rules: dict | None = None,
    start: tuple | None = None,
    commit: bool = True,
) -> tuple[int, int]:
    """Discount and resulting streak for a sequence of steps.

    `path` is the list of places after each step, as nodes. A step is homeward
    when it ends closer to the cabin than it started. The Beckon takes
    `beckon_discount` energy off a homeward step only if the consecutive
    homeward count before that step is at least `beckon_after_steps`.
    """
    streak = player_streak(state, player)
    if not path:
        return 0, streak
    lit = porch_light_is_lit(state)
    cfg = porch_rules(rules)
    need = int(cfg["beckon_after_steps"])
    per = int(cfg["beckon_discount"])
    dist = home_distances(state, rules)
    here = start if start is not None else player_node(state, player)
    discount = 0
    for nxt in path:
        d_here = dist.get(here)
        d_next = dist.get(nxt)
        if d_here is not None and d_next is not None and d_next < d_here:
            if lit and streak >= need:
                discount += per
            streak += 1
        else:
            streak = 0
        here = nxt
    if commit:
        set_player_streak(state, player, streak)
    return discount, streak


def beckon_note(discount: int) -> str:
    if discount <= 0:
        return ""
    return f" The Lantern's Beckon lights the way home: {discount} less energy."
