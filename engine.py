"""Lantern Farm — deterministic rules and JSON state.

The JSON state is the single source of truth. Both the text view and the
image view derive what they show from it; they never invent tile state.
"""

from __future__ import annotations

import fcntl
import json
import re
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CROPS_PATH = ROOT / "crops.json"
RULES_PATH = ROOT / "rules.json"
STATE_PATH = ROOT / "state.json"
LOCK_PATH = ROOT / ".state.lock"

SEASONS = ["spring", "summer", "autumn", "winter"]
ROWS = 3
COLS = 3
CABIN_ROW = 1  # 1-indexed, top-right
CABIN_COL = 3
MAX_LOG = 50
NOTE_MAX = 400  # default length for end-turn notes (a farm setting: state["settings"]["note_max"])
TURN_ORDER_ALTERNATING = "alternating"
TURN_ORDER_AI_FIRST = "ai_first"
TURN_ORDER_HUMAN_FIRST = "human_first"
TURN_ORDER_DEFAULT = TURN_ORDER_ALTERNATING
TURN_ORDERS = (TURN_ORDER_ALTERNATING, TURN_ORDER_AI_FIRST, TURN_ORDER_HUMAN_FIRST)

NOTE_MIN = 100
NOTE_HARD_MAX = 1000
RECENT_NOTE_COUNT = 15
JOURNAL_ARCHIVE_PATH = ROOT / "local" / "journal-archive.json"
_LEAVES_A_NOTE = re.compile(r"^(.*) leaves a note:\s*(.*)$", re.DOTALL)
SEASON_ALIASES = {
    "spring": "spring",
    "summer": "summer",
    "autumn": "autumn",
    "fall": "autumn",
    "winter": "winter",
}

POSITION_NAMES = {
    (1, 1): "top-left",
    (1, 2): "top-center",
    (1, 3): "top-right",
    (2, 1): "mid-left",
    (2, 2): "center",
    (2, 3): "mid-right",
    (3, 1): "bottom-left",
    (3, 2): "bottom-center",
    (3, 3): "bottom-right",
}



# Parsed crops.json / rules.json, keyed by path. Re-read when mtime or size changes.
# The dict is shared and must be treated as read-only. Public load_crops() and
# load_rules() still return a fresh parse so tests can mutate their copy.
_JSON_CACHE: dict[str, tuple[int, int, dict]] = {}


def _cached_json(path: Path) -> dict:
    st = path.stat()
    key = str(path.resolve())
    hit = _JSON_CACHE.get(key)
    if hit is not None and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    data = json.loads(path.read_text(encoding="utf-8"))
    _JSON_CACHE[key] = (st.st_mtime_ns, st.st_size, data)
    return data


def cached_crops() -> dict:
    """Read-only crops.json, reused until the file changes. Do not mutate."""
    return _cached_json(CROPS_PATH)


def cached_rules() -> dict:
    """Read-only rules.json, reused until the file changes. Do not mutate."""
    return _cached_json(RULES_PATH)


def load_crops() -> dict:
    return json.loads(CROPS_PATH.read_text(encoding="utf-8"))


def load_rules() -> dict:
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


def known_players() -> tuple[str, ...]:
    from config import player_ids
    return player_ids()


# Back-compat alias; prefer known_players() so a local config overlay is honoured.
KNOWN_PLAYERS = None  # replaced below with a live view


class _LivePlayers:
    def __iter__(self):
        return iter(known_players())

    def __contains__(self, item):
        return item in known_players()

    def __len__(self):
        return len(known_players())

    def __getitem__(self, index):
        return known_players()[index]


KNOWN_PLAYERS = _LivePlayers()


def display_name(player: str | None) -> str:
    from config import display_name as _display_name
    return _display_name(player)


def normalize_player(player: str | None) -> str | None:
    if player is None:
        return None
    key = str(player).strip().lower()
    if not key:
        return None
    if key not in known_players():
        return None
    return key


def parse_player(player: str | None) -> tuple[str | None, str | None]:
    key = normalize_player(player)
    if key:
        return key, None
    ids = " and ".join(known_players()) or "configured in config.local.json"
    return None, f"Players are {ids}. Try --player {known_players()[-1] if known_players() else 'player1'}"


def resolve_player_name(text: str | None) -> str | None:
    """Match a player id or a display name (case-insensitive)."""
    key = normalize_player(text)
    if key:
        return key
    raw = str(text or "").strip().lower()
    if not raw:
        return None
    for pid in known_players():
        if display_name(pid).strip().lower() == raw:
            return pid
    return None


def player_requested_carry(state: dict, player: str) -> bool:
    """True if this player is waiting for a carry home.

    Passing while away from the cabin sets a silent carry_home flag.
    Ending the turn away from the cabin is the same implicit request,
    including older saves that only have ended_turn set.
    """
    if is_player_in_cabin(state, player):
        return False
    if sleeps_in_sleeping_bag(state, player):
        return False
    slot = player_slot(state, player)
    return bool(slot.get("carry_home")) or bool(slot.get("ended_turn"))


def player_was_carried_home(state: dict, player: str) -> bool:
    return bool(player_slot(state, player).get("carried_home"))


def max_energy(rules: dict | None = None) -> int:
    rules = rules or load_rules()
    return int(rules.get("max_energy", 100))


def ring_energy_bonus(state: dict | None, player: str | None, rules: dict | None = None) -> int:
    """Flat energy-cap bonus from a worn ring of self-reliance (0 otherwise)."""
    if not state or not player:
        return 0
    from rings import self_reliance_bonus

    return self_reliance_bonus(state, player, rules)


def player_base_cap(state: dict | None, player: str | None, rules: dict | None = None) -> int:
    """The energy cap food and rest fill up to: the base max plus any ring bonus."""
    from daytime import sleep_debt

    return max(0, max_energy(rules) + ring_energy_bonus(state, player, rules) - sleep_debt(state, player))


def energy_action_label(cost_verb: str, verb: str | None = None) -> str:
    """Player-facing name for an energy-costing action in refusal messages."""
    labels = {
        "mine": "breaking rock",
        "break": "breaking rock",
        "till": "tilling",
        "water": "watering",
        "pluck": "plucking",
        "chop": "chopping",
        "forage": "foraging",
        "fish": "fishing",
        "dig_worms": "digging for worms",
        "craft": "crafting",
        "fuel_fireplace": "fueling the fireplace",
        "fuel_stove": "fueling the stove",
        "lay_floor": "laying a floor",
        "strike": "striking",
        "hit": "striking",
        "attack": "striking",
        "plant": "planting",
        "unearth": "unearthing",
        "fertilize": "fertilizing",
        "herbicide": "applying herbicide",
        "place_sprinkler": "placing a sprinkler",
        "pick_up_sprinkler": "picking up a sprinkler",
        "rotate_sprinkler": "rotating a sprinkler",
        "craft_sprinkler": "crafting a sprinkler",
        "harvest": "harvesting",
        "enter_mine": "entering the mine",
        "climb_up": "climbing up",
        "climb_down": "climbing down",
        "forge": "forging",
        "take": "taking",
        "take_ground": "picking that up",
        "drop": "dropping",
        "rest": "resting",
        "fuel": "fueling the fireplace",
        "move": "walking",
        "walking": "walking",
        "go": "walking",
        "walk": "walking",
    }
    key = cost_verb or verb or ""
    if key in labels:
        return labels[key]
    return (key or "that").replace("_", " ")


def energy_short_message(cost_verb: str, cost: int, energy: int, verb: str | None = None) -> str:
    label = energy_action_label(cost_verb, verb)
    return f"You're out of energy — {label} needs {cost} and you have {energy}."


def energy_cost(action_verb: str, rules: dict | None = None) -> int:
    rules = rules or load_rules()
    costs = rules.get("action_energy") or {}
    verb = (action_verb or "").strip().lower()
    if verb in {"end", "end_turn", "end-turn", "endturn"}:
        verb = "end_turn"
    if verb in costs:
        return int(costs[verb])
    return 0


def take_from_ground(state: dict, player: str | None) -> bool:
    """True when `take` / `pick up` would collect from the tile, not the chest or stall."""
    from inventory import can_use_ground

    return bool(player and can_use_ground(state, player))


def take_ground_energy(rules: dict | None = None) -> int:
    """Energy to pick items up off the ground. Chest and stall takes stay free."""
    cost = energy_cost("take_ground", rules)
    return cost if cost > 0 else 1


def step_energy(rules: dict | None = None) -> int:
    """Default energy for one step (leather boots, or no boots). Cabin is free."""
    rules = rules or load_rules()
    costs = rules.get("action_energy") or {}
    if "move" in costs:
        return int(costs["move"])
    return int(rules.get("move_energy", 5))


def step_energy_for(
    state: dict | None = None,
    player: str | None = None,
    area: str | None = None,
    rules: dict | None = None,
) -> int:
    """Energy for one step in this area, including hiking boots and Nimble.

    Walking inside the cabin is always free. Nimble and Travel do not change that.
    """
    from hills import AREA_CABIN, AREA_CELLAR, normalize_area
    from gear import move_step_cost

    rules = rules or load_rules()
    area = normalize_area(area) if area else ""
    if area == AREA_CABIN or area == AREA_CELLAR:
        return 0
    base = step_energy(rules)
    if not state or not player:
        return base
    return move_step_cost(state, player, area, rules, default=base)


def travel_cost(
    state: dict,
    player: str,
    places: list,
    rules: dict | None = None,
    start_area: str | None = None,
) -> int:
    """Paid energy to walk a list of (area, row, col) destination steps."""
    from hills import player_area

    rules = rules or load_rules()
    area = start_area if start_area is not None else player_area(state, player)
    total = 0
    for step in places or []:
        total += step_energy_for(state, player, area, rules)
        if isinstance(step, (tuple, list)) and step:
            area = step[0]
    return total


def snacks_per_turn(rules: dict | None = None) -> int:
    """Meals a player may eat in a day (rules.json snacks_per_turn, default 3)."""
    rules = rules or load_rules()
    return int(rules.get("snacks_per_turn", 3))


# --- fast and slow energy (food satiety) -------------------------------------
# Fast energy refills the bar the moment you eat. Slow energy goes into a
# per-player pool (slot["slow_energy"], at most slow_cap) and trickles into the
# bar as you spend energy: 1 point for every energy_per_slow_point energy
# spent. A sugar crash is slow energy taken away: the pool can go negative (down
# to crash_floor) and then each point it pays off takes 1 energy off the bar,
# but never below crash_energy_floor (5). Fast refills and slow trickle both
# stop at the base cap (100, 120 with a Ring of Self-Reliance, less sleep debt).
# The pool and the tick leftover clear at dawn.

SATIETY_DEFAULTS = {
    "slow_cap": 50,
    "crash_floor": -20,
    "crash_energy_floor": 5,
    "energy_per_slow_point": 2,
}


def satiety_cfg(rules: dict | None = None) -> dict:
    rules = rules or load_rules()
    out = dict(SATIETY_DEFAULTS)
    raw = rules.get("satiety")
    if isinstance(raw, dict):
        for key in out:
            if raw.get(key) is not None:
                try:
                    out[key] = int(raw[key])
                except (TypeError, ValueError):
                    pass
    out["energy_per_slow_point"] = max(1, out["energy_per_slow_point"])
    return out


def player_slow_energy(state: dict, player: str | None) -> int:
    """The player's slow-energy pool: positive is banked, negative is a sugar crash."""
    if not player:
        return 0
    slot = (state.get("players") or {}).get(player)
    if not isinstance(slot, dict):
        return 0
    try:
        return int(slot.get("slow_energy") or 0)
    except (TypeError, ValueError):
        return 0


def slow_pool_after(pool: int, slow: int, crash: int, rules: dict | None = None) -> int:
    """The pool after eating food with this slow energy and crash, clamped."""
    cfg = satiety_cfg(rules)
    return max(cfg["crash_floor"], min(cfg["slow_cap"], int(pool) + int(slow) - int(crash)))


def eat_blocker(
    state: dict,
    player: str,
    item: str,
    crops: dict | None = None,
    rules: dict | None = None,
) -> str | None:
    """Why this player cannot usefully eat this item right now, or None.

    Applies at full energy only (energy at or above the base cap):
    - food with a crash is never eaten at full (it would only bring the crash);
    - food with no slow energy has nothing to bank, so it waits;
    - slow-only food needs room in the slow pool.
    """
    from inventory import item_satiety

    rules = rules or load_rules()
    sat = item_satiety(item, crops, rules)
    if sat is None:
        return None
    fast, slow, crash = sat
    slot = player_slot(state, player)
    cap = player_base_cap(state, player, rules)
    energy = int(slot["energy"])
    if energy < cap:
        return None
    who = display_name(player)
    if crash > 0:
        return (
            f"{who} is already at full energy ({energy}/{cap}). Food with a sugar crash can't be eaten "
            "at full energy. Save it for when you are running low."
        )
    if slow <= 0:
        return f"{who} is already at full energy. Sell it or save it."
    pool = player_slow_energy(state, player)
    if slow_pool_after(pool, slow, crash, rules) <= pool:
        return f"{who} is already at full energy and the slow energy bar is full ({pool}/{satiety_cfg(rules)['slow_cap']})."
    return None


def apply_slow_energy_tick(state: dict, player: str, spent: int, rules: dict | None = None) -> str:
    """Trickle slow energy after an action that spent `spent` energy.

    Rule: every energy_per_slow_point (2) energy spent moves 1 point of the pool.
    A positive pool adds 1 energy per point, up to the base cap (extra points wait
    in the pool). A negative pool (sugar crash) takes 1 energy per point off the
    bar, but never below crash_energy_floor (5); if you are already at or below 5
    the crash does not lower you further, and the point is still used up. Walking
    counts like any other action, so Travel boots (0 minutes) still trickle.
    Returns a short note for the action message, or "".
    """
    rules = rules or load_rules()
    slot = player_slot(state, player)
    pool = player_slow_energy(state, player)
    if pool == 0 or int(spent) <= 0:
        if pool == 0:
            slot["slow_tick"] = 0
        return ""
    cfg = satiety_cfg(rules)
    per = cfg["energy_per_slow_point"]
    tick = max(0, int(slot.get("slow_tick") or 0)) + int(spent)
    points = tick // per
    slot["slow_tick"] = tick % per
    if points <= 0:
        return ""
    energy = int(slot["energy"])
    note = ""
    if pool > 0:
        room = max(0, player_base_cap(state, player, rules) - energy)
        give = min(points, pool, room)
        if give:
            slot["energy"] = energy + give
            pool -= give
            note = f" Slow energy settles in (+{give} energy, {pool} slow left)."
    else:
        take = min(points, -pool)
        lose = max(0, min(take, energy - cfg["crash_energy_floor"]))
        pool += take
        if lose:
            slot["energy"] = energy - lose
            note = f" The sugar crash hits (-{lose} energy)."
    slot["slow_energy"] = pool
    if pool == 0:
        slot["slow_tick"] = 0
    return note



def pass_out_energy(rules: dict | None = None) -> int:
    rules = rules or load_rules()
    return int(rules.get("pass_out_energy", 50))


def _comfort_cfg(rules: dict | None = None) -> dict:
    rules = rules or load_rules()
    cfg = rules.get("cabin_comfort") if isinstance(rules, dict) else None
    return cfg if isinstance(cfg, dict) else {}


def comfort_fire_bonus(rules: dict | None = None) -> int:
    try:
        return max(0, int(_comfort_cfg(rules).get("fire_bonus", 10)))
    except (TypeError, ValueError):
        return 10


def comfort_fed_bonus(rules: dict | None = None) -> int:
    try:
        return max(0, int(_comfort_cfg(rules).get("fed_bonus", 10)))
    except (TypeError, ValueError):
        return 10


def comfort_tea_bonus(rules: dict | None = None) -> int:
    try:
        return max(0, int(_comfort_cfg(rules).get("tea_bonus", 10)))
    except (TypeError, ValueError):
        return 10


def comfort_together_bonus(rules: dict | None = None) -> int:
    try:
        return max(0, int(_comfort_cfg(rules).get("together_bonus", 10)))
    except (TypeError, ValueError):
        return 10


def together_rest_energy_needed(rules: dict | None = None) -> int:
    """Players must have more than this many energy left to qualify, unless carried home."""
    try:
        return max(0, int(_comfort_cfg(rules).get("together_energy", 10)))
    except (TypeError, ValueError):
        return 10


def comfort_fed_energy(rules: dict | None = None) -> int:
    """Total eat_energy a player must eat in a day to earn the fed bonus."""
    try:
        return max(0, int(_comfort_cfg(rules).get("fed_energy", 10)))
    except (TypeError, ValueError):
        return 10


def comfort_fire_wood(rules: dict | None = None) -> int:
    try:
        return max(1, int(_comfort_cfg(rules).get("fire_wood", 1)))
    except (TypeError, ValueError):
        return 1


def comfort_stove_wood(rules: dict | None = None) -> int:
    try:
        return max(1, int(_comfort_cfg(rules).get("stove_wood", 1)))
    except (TypeError, ValueError):
        return 1


def chest_wood_count(state: dict, rules: dict | None = None) -> int:
    from inventory import wood_stack_count, normalize_chest

    # Read only. chest_of() would create an empty chest and skip the one-time
    # move of starting goods (seeds, etc.) into the chest on a fresh farm.
    if "chest" not in state:
        return 0
    return int(wood_stack_count(normalize_chest(state.get("chest"), rules)) or 0)


def fireplace_is_fueled(state: dict) -> bool:
    return bool(state.get("fireplace_fueled"))


def stove_is_fueled(state: dict) -> bool:
    return bool(state.get("stove_fueled"))


def set_stove_fueled(state: dict, fueled: bool) -> None:
    state["stove_fueled"] = bool(fueled)


def available_wood(
    state: dict,
    player: str | None = None,
    rules: dict | None = None,
    *,
    pack_only: bool = False,
) -> int:
    """Wood on hand. pack_only=True counts the backpack alone."""
    from inventory import pack_of, wood_stack_count, normalize_chest

    n = 0
    if player:
        n += int(wood_stack_count(pack_of(state, player, rules)) or 0)
    if not pack_only and "chest" in state:
        n += int(wood_stack_count(normalize_chest(state.get("chest"), rules)) or 0)
    return n


def set_cabin_fire(state: dict, fueled: bool) -> None:
    """Record whether the fireplace is fueled and mark the cabin tile for sprites."""
    state["fireplace_fueled"] = bool(fueled)
    tiles = state.get("tiles")
    if not isinstance(tiles, list):
        return
    try:
        tile = tiles[CABIN_ROW - 1][CABIN_COL - 1]
    except (IndexError, TypeError):
        return
    if not isinstance(tile, dict) or tile.get("type") != "cabin":
        return
    if fueled:
        tile["fire"] = True
    else:
        tile.pop("fire", None)


def cabin_fire_will_burn(state: dict, rules: dict | None = None) -> bool:
    """True if the fireplace was already fueled today. Wood is spent when it is fueled."""
    return fireplace_is_fueled(state)


def player_ate_energy_today(state: dict, player: str) -> int:
    try:
        return max(0, int(player_slot(state, player).get("ate_energy_today") or 0))
    except (TypeError, ValueError):
        return 0


def player_ate_today(state: dict, player: str, rules: dict | None = None) -> bool:
    """True if the player ate enough food today to earn the next-morning fed bonus."""
    return player_ate_energy_today(state, player) >= comfort_fed_energy(rules)


def player_drank_herbal_tea(state: dict, player: str) -> bool:
    """True when this player already drank today's cup of herbal tea."""
    return bool(player_slot(state, player).get("herbal_tea"))


def together_rest_applies(state: dict, rules: dict | None = None) -> bool:
    """True if both players would get +10 sleeping close were the day to turn now.

    Sleeping close needs Promise Rings from the same forging, a double bed,
    and both players on that bed tile. Single beds never give the bonus.
    Being elsewhere in the cabin is still cabin sleep (fire, fed, tea) but
    not sleeping close. A player carried home always qualifies for the energy
    check (even at 0) if the carrier has more than 10 energy — carry already
    tucks both onto the bed.
    """
    rules = rules or load_rules()
    names = [n for n in known_players() if n]
    if len(names) < 2:
        return False
    from rings import promise_pair_worn
    from beds import bed_is_double
    from cabin import player_at_cabin_tile

    from daytime import comforts_blocked

    if any(comforts_blocked(state, n) for n in names):
        return False
    if not promise_pair_worn(state, rules):
        return False
    if not bed_is_double(state):
        return False
    if not all(player_at_cabin_tile(state, n, "bed") for n in names):
        return False
    needed = together_rest_energy_needed(rules)
    carried = {n: player_was_carried_home(state, n) for n in names}
    def energy_left(n: str) -> int:
        try:
            return int(player_slot(state, n).get("energy") or 0)
        except (TypeError, ValueError):
            return 0
    if any(carried.values()):
        # Carriers are the cabin sleepers who were not carried; they must have >10.
        carriers = [n for n in names if not carried[n]]
        return bool(carriers) and all(energy_left(n) > needed for n in carriers)
    return all(energy_left(n) > needed for n in names)


def player_has_sleeping_bag(state: dict, player: str, rules: dict | None = None) -> bool:
    """True when a sleeping bag is in that player's backpack (not only the chest)."""
    from inventory import pack_has, SLEEPING_BAG

    return bool(pack_has(state, player, SLEEPING_BAG, 1, rules))


def sleeps_in_sleeping_bag(state: dict, player: str, rules: dict | None = None) -> bool:
    """End-turn uses the bag automatically if it is carried and the player is not in a bed."""
    return (not is_player_in_cabin(state, player)) and player_has_sleeping_bag(state, player, rules)


def homesickness_settings(rules: dict | None = None) -> tuple[int, int]:
    """Return (energy penalty per away night, max cumulative penalty)."""
    rules = rules or load_rules()
    cfg = rules.get("homesickness") if isinstance(rules.get("homesickness"), dict) else {}
    try:
        step = max(0, int(cfg.get("energy_penalty") or 5))
    except (TypeError, ValueError):
        step = 5
    try:
        cap = max(0, int(cfg.get("max_penalty") or 50))
    except (TypeError, ValueError):
        cap = 50
    return step, cap


def player_homesickness(state: dict, player: str) -> int:
    """Current cumulative energy penalty from nights away (0..max_penalty)."""
    try:
        return max(0, int(player_slot(state, player).get("homesickness") or 0))
    except (TypeError, ValueError):
        return 0


def player_nights_away(state: dict, player: str, rules: dict | None = None) -> int:
    """Consecutive nights spent away from the cabin (heart-is-home nights do not count).

    Older saves only stored the penalty, so derive it: a penalty of N steps was
    earned on night N + 1 (night one is free).
    """
    slot = player_slot(state, player)
    raw = slot.get("nights_away")
    if raw is not None:
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            pass
    step, _cap = homesickness_settings(rules)
    current = player_homesickness(state, player)
    if current <= 0 or step <= 0:
        return 0
    return current // step + 1


def heart_is_home_tonight(state: dict, rules: dict | None = None) -> bool:
    """True when both players sleep away, together on the same mine floor (or the same tile)."""
    from hills import player_area, AREA_MINE, AREA_CABIN
    from mine import player_floor

    names = [n for n in known_players() if n]
    if len(names) < 2:
        return False
    spots = []
    for name in names:
        if is_player_in_cabin(state, name):
            return False
        area = player_area(state, name)
        row, col = player_where(state, name)
        floor = player_floor(state, name) if area == AREA_MINE else None
        spots.append((area, floor, row, col))
    if len(spots) < 2:
        return False
    (a1, f1, r1, c1), (a2, f2, r2, c2) = spots[0], spots[1]
    # Home is where the heart is: same mine floor is enough, even on different tiles.
    if a1 == AREA_MINE and a2 == AREA_MINE and f1 and f2 and f1 == f2:
        return True
    return a1 == a2 and r1 == r2 and c1 == c2 and f1 == f2


def upcoming_homesickness_penalty(state: dict, player: str, rules: dict | None = None) -> tuple[int, int, bool]:
    """Penalty that would apply if the day turned now.

    Returns (penalty applied tonight, stacks after tonight, heart-is-home).
    A cabin night clears the stacks. Sleeping together away (home is where
    the heart is) applies no penalty and clears the stacks, the same as a
    night at home. The first night away is free (a sleeping bag wakes you at
    your energy cap, less any sleep debt); from the second consecutive night
    away the penalty is one step, then two, and so on up to the cap.
    """
    rules = rules or load_rules()
    step, cap = homesickness_settings(rules)
    current = player_homesickness(state, player)
    if is_player_in_cabin(state, player):
        return 0, 0, False
    if heart_is_home_tonight(state, rules):
        return 0, 0, True
    nights = player_nights_away(state, player, rules) + 1
    nxt = min(cap, step * max(0, nights - 1))
    # LUM-132: a lit porch lantern softens tonight's homesickness (stacks are kept).
    import porch
    relief = porch.porch_homesickness_relief(state, nxt, rules)
    return nxt - relief, nxt, False


def apply_homesickness_for_wake(state: dict, rules: dict | None = None) -> dict:
    """Adjust wake energies and update per-player homesickness stacks. Call at dawn."""
    rules = rules or load_rules()
    heart = heart_is_home_tonight(state, rules)
    out = {"heart": heart, "penalty": {}, "cleared": {}, "stacks": {}}
    for name in known_players():
        current = player_homesickness(state, name)
        penalty, stacks, heart_tonight = upcoming_homesickness_penalty(state, name, rules)
        slot = player_slot(state, name)
        if is_player_in_cabin(state, name) or heart_tonight:
            slot["nights_away"] = 0
        else:
            slot["nights_away"] = player_nights_away(state, name, rules) + 1
        slot["homesickness"] = stacks
        out["penalty"][name] = penalty
        out["cleared"][name] = bool((is_player_in_cabin(state, name) or heart_tonight) and current)
        out["stacks"][name] = stacks
    return out


def preview_wake_energy(state: dict, player: str, rules: dict | None = None) -> int:
    """Energy a player would wake with if the day turned right now."""
    rules = rules or load_rules()
    import daytime

    proj = daytime.project_sleep(state, player, rules)
    # Tonight's sleep debt (this night's penalty included) lowers the cap.
    base_cap = max(
        0,
        max_energy(rules) + ring_energy_bonus(state, player, rules) - int(proj["debt_after"]),
    )
    # LUM-122: a 12-hour collapse (24h awake or sleep debt 100) is a normal
    # pass-out at the drop spot: half energy, no comforts, homesickness applies.
    if (
        daytime.is_exhaustion_passout(state, player, rules)
        or proj["passout"]
        or daytime.comforts_blocked(state, player)
    ):
        energy = min(pass_out_energy(rules), base_cap)
        if is_player_in_cabin(state, player):
            return energy
        penalty, _stacks, _heart = upcoming_homesickness_penalty(state, player, rules)
        return max(0, energy - penalty)
    if is_player_in_cabin(state, player):
        cap = base_cap
        if cabin_fire_will_burn(state, rules):
            cap += comfort_fire_bonus(rules)
        if player_ate_today(state, player, rules):
            cap += comfort_fed_bonus(rules)
        if player_drank_herbal_tea(state, player):
            cap += comfort_tea_bonus(rules)
        if together_rest_applies(state, rules):
            cap += comfort_together_bonus(rules)
        import kotatsu
        cap += kotatsu.comfort_bonus(state, player, rules)
        return cap
    if sleeps_in_sleeping_bag(state, player, rules):
        energy = base_cap
    else:
        energy = min(pass_out_energy(rules), base_cap)
    penalty, _stacks, _heart = upcoming_homesickness_penalty(state, player, rules)
    return max(0, energy - penalty)


def player_energy_cap(state: dict, player: str, rules: dict | None = None) -> int:
    """Today's energy cap for this player (may be 110–140 after a comfortable night)."""
    rules = rules or load_rules()
    slot = player_slot(state, player)
    try:
        cap = int(slot.get("energy_max") or 0)
    except (TypeError, ValueError):
        cap = 0
    base = player_base_cap(state, player, rules)
    if cap > 0:
        return max(cap, base)
    return base


def existing_slot(state: dict, player: str) -> dict:
    slot = (state.get("players") or {}).get(player)
    return slot if isinstance(slot, dict) else {}


def apply_cabin_comfort(state: dict, rules: dict | None = None) -> dict:
    """Apply last night's fire, fed, and herbal-tea bonuses, then clear the fireplace.

    Wood is spent when someone fuels the fireplace, not at dawn.
    Returns {fire, fed, tea, together, wake}.
    """
    rules = rules or load_rules()
    import kotatsu
    sleepers = [name for name in known_players() if is_player_in_cabin(state, name)]
    fire = fireplace_is_fueled(state)
    together = together_rest_applies(state, rules)
    base = max_energy(rules)
    faint = pass_out_energy(rules)
    fed = {}
    tea = {}
    wake = {}
    import daytime

    for name in known_players():
        ate = player_ate_today(state, name, rules)
        drank = player_drank_herbal_tea(state, name)
        passed_out = daytime.comforts_blocked(state, name)
        slept = name in sleepers and not passed_out
        debt = daytime.sleep_debt(state, name)
        fed[name] = bool(ate and slept)
        tea[name] = bool(drank and slept)
        if passed_out:
            # LUM-122: half energy, no comforts, no sleeping-bag cap.
            wake[name] = min(faint, max(0, base + ring_energy_bonus(state, name, rules) - debt))
        elif slept:
            wake[name] = (
                max(0, base + ring_energy_bonus(state, name, rules) - debt)
                + (comfort_fire_bonus(rules) if fire else 0)
                + (comfort_fed_bonus(rules) if ate else 0)
                + (comfort_tea_bonus(rules) if drank else 0)
                + (comfort_together_bonus(rules) if together else 0)
                + kotatsu.comfort_bonus(state, name, rules)
            )
        elif player_has_sleeping_bag(state, name, rules):
            wake[name] = max(0, base + ring_energy_bonus(state, name, rules) - debt)
        else:
            wake[name] = min(faint, max(0, base + ring_energy_bonus(state, name, rules) - debt))
    # The fuel was for this night, whether or not anyone slept in the cabin.
    set_cabin_fire(state, False)
    set_stove_fueled(state, False)
    return {"fire": fire, "fed": fed, "tea": tea, "together": together, "wake": wake}


def fuel_fireplace(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    """Spend 1 wood and 5 energy to lay a fire that lasts until the next dawn."""
    from inventory import take_wood, sync_inventory_view, item_name

    rules = rules or load_rules()
    player, err = parse_player(player)
    if err:
        return False, err
    from cabin import player_at_cabin_tile
    if not player_at_cabin_tile(state, player, "fireplace"):
        return False, "Fuel the fireplace from the fireplace inside the cabin."
    if fireplace_is_fueled(state):
        return False, "The fireplace is already fueled for tonight."
    need = comfort_fire_wood(rules)
    if available_wood(state, player, rules, pack_only=True) < need:
        return False, (
            f"Need {item_name('wood', need)} in the backpack to fuel the fireplace. "
            "Take wood from the chest first."
        )
    taken = take_wood(state, need, player, pack_only=True, rules=rules)
    if taken < need:
        return False, (
            f"Need {item_name('wood', need)} in the backpack to fuel the fireplace. "
            "Take wood from the chest first."
        )
    sync_inventory_view(state, rules)
    set_cabin_fire(state, True)
    msg = (
        f"{who(player, 'fuel', 'fuels')} the fireplace with "
        f"{item_name('wood', need)}. It will keep the cabin warm tonight."
    )
    log_append(state, msg, player)
    return True, msg



def fuel_stove(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    """Spend 1 wood from the pack and 5 energy so the stove can cook for the day."""
    from inventory import take_wood, sync_inventory_view, item_name

    rules = rules or load_rules()
    player, err = parse_player(player)
    if err:
        return False, err
    from cabin import player_at_cabin_tile
    if not player_at_cabin_tile(state, player, "kitchen"):
        return False, "Load wood into the stove at the kitchen inside the cabin."
    if stove_is_fueled(state):
        return False, "The stove is already fueled for today."
    need = comfort_stove_wood(rules)
    if available_wood(state, player, rules, pack_only=True) < need:
        return False, (
            f"Need {item_name('wood', need)} in the backpack to load the stove. "
            "Take wood from the chest first."
        )
    taken = take_wood(state, need, player, pack_only=True, rules=rules)
    if taken < need:
        return False, (
            f"Need {item_name('wood', need)} in the backpack to load the stove. "
            "Take wood from the chest first."
        )
    sync_inventory_view(state, rules)
    set_stove_fueled(state, True)
    msg = (
        f"{who(player, 'load', 'loads')} the stove with "
        f"{item_name('wood', need)}. It will cook for the rest of the day."
    )
    log_append(state, msg, player)
    return True, msg


def reorder_chest(state: dict, order, player: str, rules: dict | None = None) -> tuple[bool, str]:
    """Set the cabin chest's display order. Unknown or missing items stay at the end."""
    from inventory import chest_of, compact_chest, sync_inventory_view, normalize_item

    rules = rules or load_rules()
    player, err = parse_player(player)
    if err:
        return False, err
    from cabin import player_at_cabin_tile
    if not player_at_cabin_tile(state, player, "chest"):
        return False, "Rearrange the chest from the chest inside the cabin."
    wanted = []
    for raw in order or []:
        item = normalize_item(str(raw)) or str(raw).strip().lower().replace(" ", "_")
        if item:
            wanted.append(item)
    if not wanted:
        return False, "Usage: reorder chest <item> <item> ..."
    chest = list(chest_of(state, rules))
    used = [False] * len(chest)
    new = []
    for item in wanted:
        for i, slot in enumerate(chest):
            if not used[i] and slot and slot.get("item") == item:
                new.append(slot)
                used[i] = True
                break
    for i, slot in enumerate(chest):
        if not used[i] and slot:
            new.append(slot)
    state["chest"] = compact_chest(new)
    sync_inventory_view(state, rules)
    return True, "The cabin chest is rearranged."


def cabin_sleep_note(name: str, energy: int, fire: bool, fed: bool, together: bool = False) -> str:
    who = display_name(name)
    line = f"{who} slept in the cabin and wakes with {energy} energy."
    if fire and fed:
        line += " The fire crackled all night, and a full belly helped."
    elif fire:
        line += " The fire crackled all night."
    elif fed:
        line = f"{who} slept in the cabin and wakes with {energy} energy, a full belly."
    if together:
        line += " Sleeping close tonight."
    return line


def eat_energy_for(crops: dict | None, kind: str) -> int | None:
    """Energy restored by eating a harvested crop raw, or None if it is not edible."""
    key = (kind or "").strip().lower().replace("-", " ").replace(" ", "_")
    if key.endswith(("_seed", "_seedling", "_crown", "_crowns")):
        return None
    info = crop_info(crops or load_crops(), kind)
    if not info:
        return None
    raw = info.get("eat_energy", info.get("raw_energy"))
    if raw is None:
        return None
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return None


def in_bounds(row: int, col: int) -> bool:
    return 1 <= int(row) <= ROWS and 1 <= int(col) <= COLS


def is_cabin_at(row: int, col: int) -> bool:
    return int(row) == CABIN_ROW and int(col) == CABIN_COL


def plot_number(row: int, col: int) -> int:
    return (int(row) - 1) * COLS + int(col)


def describe_place(row: int, col: int) -> str:
    """Bare place name, for phrases like 'walks to X'."""
    if is_cabin_at(row, col):
        return f"the cabin, row {int(row)} col {int(col)}"
    return position_name(row, col)


def describe_where(row: int, col: int) -> str:
    """Prepositional location, for phrases like 'is X' or 'already X'."""
    if is_cabin_at(row, col):
        return f"in the cabin, row {int(row)} col {int(col)}"
    return f"at {position_name(row, col)}"


def steps_phrase(count: int) -> str:
    n = int(count)
    return "1 step" if n == 1 else f"{n} steps"


def player_where(state: dict, player: str) -> tuple[int, int]:
    slot = player_slot(state, player)
    try:
        row = int(slot.get("row") or 0)
        col = int(slot.get("col") or 0)
    except (TypeError, ValueError):
        row, col = 0, 0
    if not in_bounds(row, col):
        return CABIN_ROW, CABIN_COL
    return row, col


def set_player_where(state: dict, player: str, row: int, col: int) -> None:
    slot = player_slot(state, player)
    slot["row"] = int(row)
    slot["col"] = int(col)


def is_player_in_cabin(state: dict, player: str) -> bool:
    from hills import player_area, is_cabin_place
    row, col = player_where(state, player)
    return is_cabin_place(player_area(state, player), row, col)


def players_at(
    state: dict,
    row: int,
    col: int,
    area: str | None = None,
    floor: int | None = None,
) -> list[str]:
    from hills import player_area, AREA_FARM, AREA_MINE, normalize_area
    want = normalize_area(area) if area else AREA_FARM
    found = []
    for name in known_players():
        here = player_where(state, name)
        if here != (int(row), int(col)) or player_area(state, name) != want:
            continue
        if want == AREA_MINE and floor is not None:
            from mine import player_floor
            if player_floor(state, name) != int(floor):
                continue
        found.append(name)
    return found


def path_steps(src: tuple[int, int], dst: tuple[int, int]) -> list[tuple[int, int]]:
    """Shortest path on the grid, 8-direction steps (Chebyshev)."""
    row, col = src
    goal_r, goal_c = dst
    steps: list[tuple[int, int]] = []
    while (row, col) != (goal_r, goal_c):
        dr = 0 if row == goal_r else (1 if goal_r > row else -1)
        dc = 0 if col == goal_c else (1 if goal_c > col else -1)
        row, col = row + dr, col + dc
        steps.append((row, col))
    return steps


def path_cost(src: tuple[int, int], dst: tuple[int, int], rules: dict | None = None) -> int:
    return step_energy(rules) * len(path_steps(src, dst))


def sleep_outlook(state: dict, player: str, rules: dict | None = None) -> str:
    """Warning shown before ending a turn, and in the look/UI."""
    rules = rules or load_rules()
    import daytime

    proj = daytime.project_sleep(state, player, rules)
    if daytime.is_exhaustion_passout(state, player, rules) or proj.get("passout"):
        energy = preview_wake_energy(state, player, rules)
        hours = daytime.pass_out_minutes(rules) // daytime.hour_minutes(rules)
        homesick = ""
        if not is_player_in_cabin(state, player):
            penalty, _stacks, _heart = upcoming_homesickness_penalty(state, player, rules)
            if penalty > 0:
                homesick = f" (homesick -{penalty})"
        return (
            f"You'll pass out for {hours} hours and wake at sunrise where you fell — "
            f"{energy} energy tomorrow"
            f" ({proj['minutes']} of {proj['needed']} minutes of rest"
            + (
                f", -{proj['penalty']} max energy, sleep debt {proj['debt_after']}"
                if proj["penalty"]
                else (", a full rest" if proj["full"] else ", no extra debt")
            )
            + f"), no comforts{homesick}"
        )
    if is_player_in_cabin(state, player):
        cap = preview_wake_energy(state, player, rules)
        line = f"You'll sleep in the cabin — {cap} energy tomorrow"
        if together_rest_applies(state, rules):
            line += ", sleeping close tonight"
        import daytime

        return line + daytime.short_outlook_suffix(daytime.project_sleep(state, player, rules), rules)
    from hills import AREA_HILLS, AREA_TOWN, AREA_MINE
    area = str(player_slot(state, player).get("area") or "").strip().lower()
    if area == AREA_HILLS or area == "hills":
        where = "in the hills"
    elif area == AREA_MINE or area == "mine":
        where = "in the mine"
    elif area == AREA_TOWN or area == "town":
        where = "in town"
    else:
        where = "in the field"
    cap = preview_wake_energy(state, player, rules)
    penalty, _stacks, _heart = upcoming_homesickness_penalty(state, player, rules)
    note = f" (homesick -{penalty})" if penalty > 0 else ""
    import daytime

    suffix = daytime.short_outlook_suffix(daytime.project_sleep(state, player, rules), rules)
    if sleeps_in_sleeping_bag(state, player, rules):
        return f"You'll sleep in the sleeping bag {where} — {cap} energy tomorrow{note}{suffix}"
    return f"You'll pass out {where} — {cap} energy tomorrow{note}{suffix}"


def player_slot(state: dict, player: str) -> dict:
    from inventory import empty_pack

    players = state.setdefault("players", {})
    slot = players.setdefault(player, {})
    slot.setdefault("energy", 0)
    slot.setdefault("ended_turn", False)
    slot.setdefault("row", CABIN_ROW)
    slot.setdefault("col", CABIN_COL)
    slot.setdefault("snacks_eaten", 0)
    slot.setdefault("slow_energy", 0)
    slot.setdefault("slow_tick", 0)
    # Do not rebuild the pack here. normalize_pack copies every stack, and
    # equip/transfer held the previous list, so a copy could stay in the pack
    # after the original was moved to a worn slot.
    if "pack" not in slot or not isinstance(slot.get("pack"), list):
        slot["pack"] = empty_pack()
    return slot


def who(player: str | None, you_verb: str, they_verb: str) -> str:
    """'You till', or the configured display name plus the verb."""
    if not player:
        return f"You {you_verb}"
    return f"{display_name(player)} {they_verb}"


def note_limit(state: dict | None = None) -> int:
    """The farm's note length limit: state["settings"]["note_max"], clamped, else the default."""
    raw = None
    if isinstance(state, dict):
        settings = state.get("settings")
        if isinstance(settings, dict):
            raw = settings.get("note_max")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return NOTE_MAX
    return max(NOTE_MIN, min(NOTE_HARD_MAX, value))


def set_note_limit(state: dict, raw) -> int:
    """Store the farm's note limit (clamped to NOTE_MIN..NOTE_HARD_MAX). Returns the stored value."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return note_limit(state)
    value = max(NOTE_MIN, min(NOTE_HARD_MAX, value))
    settings = state.get("settings")
    if not isinstance(settings, dict):
        settings = {}
        state["settings"] = settings
    settings["note_max"] = value
    return value



def _parse_turn_order(raw) -> str | None:
    """Return a known turn-order value, or None if the input is empty or invalid."""
    key = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "alternate": TURN_ORDER_ALTERNATING,
        "default": TURN_ORDER_ALTERNATING,
        "ai": TURN_ORDER_AI_FIRST,
        "cli": TURN_ORDER_AI_FIRST,
        "cli_first": TURN_ORDER_AI_FIRST,
        "human": TURN_ORDER_HUMAN_FIRST,
        "web": TURN_ORDER_HUMAN_FIRST,
        "web_first": TURN_ORDER_HUMAN_FIRST,
    }
    key = aliases.get(key, key)
    return key if key in TURN_ORDERS else None


def turn_order(state: dict | None = None) -> str:
    """Who starts each new day: state["settings"]["turn_order"], else alternating."""
    raw = None
    if isinstance(state, dict):
        settings = state.get("settings")
        if isinstance(settings, dict):
            raw = settings.get("turn_order")
    return _parse_turn_order(raw) or TURN_ORDER_DEFAULT


def set_turn_order(state: dict, raw) -> str:
    """Store the farm's turn order. Invalid values leave the current setting in place."""
    check = _parse_turn_order(raw)
    if check is None:
        return turn_order(state)
    settings = state.get("settings")
    if not isinstance(settings, dict):
        settings = {}
        state["settings"] = settings
    settings["turn_order"] = check
    return check


def day_first_player(state: dict, rules: dict | None = None) -> str | None:
    """Who started (or should have started) the current day. Used in look output."""
    from config import starting_player as config_starting_player, default_web_player, default_cli_player
    stored = normalize_player(state.get("day_first_player"))
    if stored:
        return stored
    mode = turn_order(state)
    if mode == TURN_ORDER_AI_FIRST:
        wanted = default_cli_player()
    elif mode == TURN_ORDER_HUMAN_FIRST:
        wanted = default_web_player()
    else:
        wanted = config_starting_player()
    return normalize_player(wanted) or normalize_player((rules or {}).get("starting_player"))


def first_player_for_day(state: dict, rules: dict | None = None) -> str | None:
    """The player who should take the first turn at the next dawn (does not change mid-day)."""
    from config import starting_player as config_starting_player, default_web_player, default_cli_player
    mode = turn_order(state)
    if mode == TURN_ORDER_AI_FIRST:
        wanted = default_cli_player()
    elif mode == TURN_ORDER_HUMAN_FIRST:
        wanted = default_web_player()
    else:
        prev = normalize_player(state.get("day_first_player"))
        if prev:
            wanted = other_player(prev, rules) or config_starting_player()
        else:
            # Older saves: keep today's starter, then start alternating after the next dawn.
            wanted = config_starting_player()
    return normalize_player(wanted) or normalize_player((rules or {}).get("starting_player"))

def sanitize_note(note: str | None, limit: int | None = None) -> str:
    """Collapse whitespace, strip controls, and cap the length. Empty means no note.

    With no `limit` only the hard ceiling (NOTE_HARD_MAX) applies, so a note that was already
    stored is never cut again when it is shown. A cut never ends mid-word: it backs up to the
    last space and adds an ellipsis, and the result is never longer than `limit`.
    """
    if not note:
        return ""
    limit = NOTE_HARD_MAX if limit is None else max(2, int(limit))
    text = str(note).replace("\r\n", "\n").replace("\r", "\n")
    text = " ".join(text.split())
    text = "".join(ch for ch in text if ch >= " ")
    text = text.strip()
    if len(text) > limit:
        room = limit - 1  # leave a character for the ellipsis
        cut = text[:room]
        if text[room] != " ":
            space = cut.rfind(" ")
            # Back up to a word boundary unless that would throw away most of the note.
            if space >= room // 2:
                cut = cut[:space]
        text = cut.rstrip(" ,;:-") + "…"
    return text


def parse_end_turn_command(command: str) -> tuple[bool, str]:
    """True if this is an end-turn command, plus the optional note (possibly empty)."""
    raw = (command or "").strip()
    lower = raw.lower()
    for prefix in ("end turn:", "end-turn:", "end_turn:", "endturn:"):
        if lower.startswith(prefix):
            return True, raw[len(prefix):].strip()
    if lower in {"end turn", "end-turn", "end_turn", "endturn"}:
        return True, ""
    for prefix in ("end turn ", "end-turn ", "end_turn ", "endturn "):
        if lower.startswith(prefix):
            return True, raw[len(prefix):].strip()
    return False, ""


def parse_pass_turn_command(command: str) -> tuple[bool, str]:
    """True if this is a pass-turn command, plus the optional note.

    Older "pass turn home" wording is accepted as the same command. Whether
    the passer waits to be carried depends on being away from the cabin,
    not on a separate verb.
    """
    text = strip_action_descriptor(command or "").strip()
    if not text:
        return False, ""
    collapsed = " ".join(text.replace(",", " ").split())
    low = collapsed.lower()
    if low in {
        "pass",
        "pass turn",
        "pass-turn",
        "pass_turn",
        "pass turn home",
        "pass-turn home",
        "pass_turn home",
        "pass home",
        "pass turn and wait",
        "pass turn carry me home",
        "pass turn and be carried home",
    }:
        return True, ""

    def _cut(src: str, prefix: str) -> str | None:
        if src.lower().startswith(prefix):
            return src[len(prefix):].strip()
        return None

    # Home aliases first so "pass turn home: note" is not parsed as note "home: note".
    prefixes = (
        "pass turn and be carried home:",
        "pass turn, carry me home:",
        "pass turn carry me home:",
        "pass turn and wait:",
        "pass turn home:",
        "pass-turn home:",
        "pass_turn home:",
        "pass home:",
        "pass turn and be carried home ",
        "pass turn, carry me home ",
        "pass turn carry me home ",
        "pass turn and wait ",
        "pass turn home ",
        "pass-turn home ",
        "pass_turn home ",
        "pass home ",
        "pass turn:",
        "pass-turn:",
        "pass_turn:",
        "pass:",
        "pass turn ",
        "pass-turn ",
        "pass_turn ",
        "pass ",
    )
    for prefix in prefixes:
        rest = _cut(text, prefix)
        if rest is not None:
            return True, rest
        rest = _cut(collapsed, prefix)
        if rest is not None:
            return True, rest
    return False, ""


def parse_walk_home_command(command: str) -> tuple[bool, str | None]:
    """True if this is carry <name> to bed (or the older walk <name> home)."""
    raw = strip_action_descriptor(command or "").strip()
    parts = raw.split()
    if len(parts) < 3 or parts[0].lower() not in {"walk", "carry"}:
        return False, None
    low = [p.lower() for p in parts]
    if low[-2:] == ["to", "bed"]:
        mid = " ".join(parts[1:-2]).strip()
    elif len(low) >= 4 and low[-3:] == ["to", "the", "bed"]:
        mid = " ".join(parts[1:-3]).strip()
    elif low[-1] == "home":
        mid = " ".join(parts[1:-1]).strip()
        if mid.lower().startswith("to "):
            mid = mid[3:].strip()
    else:
        return False, None
    if not mid or mid.lower() in {"to", "the"}:
        return False, None
    return True, mid


def days_per_season(crops: dict | None) -> int:
    if not crops:
        return 15
    return int(crops.get("days_per_season", 15))


def days_per_year(crops: dict | None = None) -> int:
    return days_per_season(crops) * len(SEASONS)


def year_for_day(day: int, crops: dict | None = None) -> int:
    """1-indexed year. Day 1 is year 1, spring."""
    span = days_per_year(crops)
    return ((int(day) - 1) // span) + 1


def normalize_season(name: str | None) -> str | None:
    """Canonical season id, or None if the name is not a season. 'fall' means autumn."""
    if name is None:
        return None
    key = str(name).strip().lower()
    if not key:
        return None
    return SEASON_ALIASES.get(key)


def empty_journal(year: int = 1) -> dict:
    return {
        "year": int(year),
        "seasons": {season: [] for season in SEASONS},
    }


def _note_key(entry: dict | None) -> tuple:
    if not isinstance(entry, dict):
        return (0, "", 0, "", "")
    return (
        int(entry.get("year") or 0),
        str(entry.get("season") or ""),
        int(entry.get("day") or 0),
        str(entry.get("from") or ""),
        str(entry.get("text") or ""),
    )


def _journal_entry(day: int, player: str, text: str, crops: dict | None = None) -> dict | None:
    text = sanitize_note(text)
    player = normalize_player(player) or (str(player).strip().lower() if player else "")
    if not text or not player:
        return None
    day = int(day)
    return {
        "day": day,
        "year": year_for_day(day, crops),
        "season": season_for_day(day, crops),
        "from": player,
        "text": text,
    }


def _player_name_map() -> dict[str, str]:
    """Map display names and ids (lowercased) to player ids. Built at call time."""
    mapping: dict[str, str] = {}
    for pid in known_players():
        mapping[pid.lower()] = pid
        mapping[display_name(pid).strip().lower()] = pid
    return mapping


def journal_archive_path() -> Path:
    explicit = Path(JOURNAL_ARCHIVE_PATH)
    default = ROOT / "local" / "journal-archive.json"
    if explicit.resolve() != default.resolve():
        return explicit
    try:
        import saves
        slot = saves.current_slot_id()
        if slot:
            return saves.slot_journal_path(slot)
    except Exception:
        pass
    return explicit


def _load_archive(path: Path | None = None) -> dict:
    dest = path or journal_archive_path()
    if not dest.is_file():
        return {"years": {}}
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"years": {}}
    if not isinstance(data, dict):
        return {"years": {}}
    years = data.get("years")
    if not isinstance(years, dict):
        data["years"] = {}
    return data


def _save_archive(data: dict, path: Path | None = None) -> bool:
    dest = path or journal_archive_path()
    try:
        dest.parent.mkdir(mode=0o700, exist_ok=True)
    except OSError:
        pass
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(dest)
        try:
            dest.chmod(0o600)
        except OSError:
            pass
        return True
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        return False


def _merge_season_lists(existing: list, incoming: list) -> list:
    out = []
    seen = set()
    for entry in list(existing or []) + list(incoming or []):
        if not isinstance(entry, dict):
            continue
        key = _note_key(entry)
        if key in seen:
            continue
        seen.add(key)
        out.append(entry)
    out.sort(key=lambda e: (int(e.get("day") or 0),))
    return out


def _append_entries_to_archive(entries: list[dict], path: Path | None = None) -> bool:
    """Merge entries into the archive file, grouped by year and season. Deduped."""
    by_year: dict[int, dict[str, list]] = {}
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("text") or not entry.get("from"):
            continue
        year = int(entry.get("year") or 0)
        season = normalize_season(entry.get("season")) or season_for_day(int(entry.get("day") or 1))
        if year < 1:
            continue
        by_year.setdefault(year, {s: [] for s in SEASONS})
        if season in by_year[year]:
            by_year[year][season].append(entry)
    if not by_year:
        return True
    data = _load_archive(path)
    years = data.setdefault("years", {})
    for year, seasons in by_year.items():
        slot = years.get(str(year))
        if not isinstance(slot, dict):
            slot = {s: [] for s in SEASONS}
        for season in SEASONS:
            slot[season] = _merge_season_lists(slot.get(season) or [], seasons.get(season) or [])
        years[str(year)] = slot
    return _save_archive(data, path)


def archive_journal_if_needed(state: dict, crops: dict | None = None, path: Path | None = None) -> bool:
    """If the farm has moved into a new year, file last year's journal and start a fresh one."""
    crops = crops or load_crops()
    journal = state.get("journal")
    current = year_for_day(int(state.get("day") or 1), crops)
    state["year"] = current
    if not isinstance(journal, dict):
        state["journal"] = empty_journal(current)
        return True
    old_year = int(journal.get("year") or 0)
    if old_year >= current:
        if old_year != current and not any(
            (journal.get("seasons") or {}).get(s) for s in SEASONS
        ):
            state["journal"] = empty_journal(current)
            return True
        return False
    seasons = journal.get("seasons") or {}
    outgoing = []
    for season in SEASONS:
        for entry in seasons.get(season) or []:
            if isinstance(entry, dict):
                outgoing.append(entry)
    if outgoing:
        if not _append_entries_to_archive(outgoing, path):
            return False
    state["journal"] = empty_journal(current)
    return True


def ensure_journal(state: dict, crops: dict | None = None) -> dict:
    """Return the current-year journal, creating an empty one if needed."""
    crops = crops or load_crops()
    current = year_for_day(int(state.get("day") or 1), crops)
    journal = state.get("journal")
    if not isinstance(journal, dict):
        journal = empty_journal(current)
        state["journal"] = journal
    journal.setdefault("year", current)
    seasons = journal.setdefault("seasons", {})
    if not isinstance(seasons, dict):
        journal["seasons"] = {s: [] for s in SEASONS}
        seasons = journal["seasons"]
    for season in SEASONS:
        if not isinstance(seasons.get(season), list):
            seasons[season] = []
    # Drop unknown season keys from the live journal (fall is stored as autumn).
    return journal


def record_journal_note(
    state: dict,
    player: str,
    text: str,
    day: int | None = None,
    crops: dict | None = None,
) -> bool:
    """Append a sanitized end-turn note to the current year's journal. Deduped. Returns True if added."""
    crops = crops or load_crops()
    entry = _journal_entry(int(day or state.get("day") or 1), player, text, crops)
    if not entry:
        return False
    current = year_for_day(int(state.get("day") or 1), crops)
    if entry["year"] < current:
        return _append_entries_to_archive([entry])
    if entry["year"] > current:
        # A note from a future year should not land in this year's book.
        return False
    ensure_journal(state, crops)
    if int(state["journal"].get("year") or 0) != current:
        if not archive_journal_if_needed(state, crops):
            return False
    bucket = state["journal"]["seasons"].setdefault(entry["season"], [])
    if any(_note_key(existing) == _note_key(entry) for existing in bucket):
        return False
    bucket.append(entry)
    return True


def _notes_from_legacy(state: dict, crops: dict | None = None) -> list[dict]:
    """Recover end-turn notes already stored in last_note or the game log."""
    crops = crops or load_crops()
    found: list[dict] = []
    seen: set[tuple] = set()
    names = _player_name_map()

    def _add(player, text, day) -> None:
        entry = _journal_entry(day, player, text, crops)
        if not entry:
            return
        key = _note_key(entry)
        if key in seen:
            return
        seen.add(key)
        found.append(entry)

    for item in state.get("log") or []:
        if not isinstance(item, dict):
            continue
        raw = str(item.get("text") or "")
        match = _LEAVES_A_NOTE.match(raw)
        if not match:
            continue
        body = match.group(2)
        player = item.get("player") or names.get(match.group(1).strip().lower())
        if not player:
            continue
        day = item.get("day") or state.get("day") or 1
        _add(player, body, day)

    note = state.get("last_note")
    if isinstance(note, dict):
        _add(note.get("from"), note.get("text"), note.get("day") or state.get("day") or 1)
    return found


def rebucket_journal(state: dict, crops: dict | None = None) -> None:
    """Recompute each entry's year/season from its day and group it under the right tab."""
    crops = crops or load_crops()
    journal = state.get("journal")
    if not isinstance(journal, dict):
        return
    current = int(journal.get("year") or year_for_day(int(state.get("day") or 1), crops))
    pooled: list[dict] = []
    leftover: list[dict] = []
    for _season, entries in list((journal.get("seasons") or {}).items()):
        for entry in entries or []:
            if not isinstance(entry, dict):
                continue
            try:
                day = int(entry.get("day") or 0)
            except (TypeError, ValueError):
                continue
            if day < 1:
                continue
            entry["day"] = day
            entry["year"] = year_for_day(day, crops)
            entry["season"] = season_for_day(day, crops)
            if entry["year"] == current:
                pooled.append(entry)
            else:
                leftover.append(entry)
    seasons = {s: [] for s in SEASONS}
    seen = set()
    for entry in pooled:
        key = _note_key(entry)
        if key in seen:
            continue
        seen.add(key)
        seasons[entry["season"]].append(entry)
    for season in SEASONS:
        seasons[season].sort(key=lambda e: (int(e.get("day") or 0),))
    journal["seasons"] = seasons
    journal["year"] = current
    if leftover:
        _append_entries_to_archive(leftover)


def migrate_journal(state: dict, crops: dict | None = None) -> bool:
    """Ensure a current-year journal exists and import any notes already in the save."""
    crops = crops or load_crops()
    before = json.dumps(
        {"year": state.get("year"), "journal": state.get("journal")},
        sort_keys=True,
        ensure_ascii=False,
    )
    current = year_for_day(int(state.get("day") or 1), crops)
    if state.get("year") != current:
        state["year"] = current
    ensure_journal(state, crops)
    archive_journal_if_needed(state, crops)
    imported = _notes_from_legacy(state, crops)
    for entry in imported:
        record_journal_note(
            state,
            entry["from"],
            entry["text"],
            day=entry["day"],
            crops=crops,
        )
    rebucket_journal(state, crops)
    after = json.dumps(
        {"year": state.get("year"), "journal": state.get("journal")},
        sort_keys=True,
        ensure_ascii=False,
    )
    return before != after


def all_journal_entries(state: dict, year: int | None = None) -> list[dict]:
    """Current-year notes, chronological (spring through winter, then by day). Deduped."""
    crops = load_crops()
    ensure_journal(state, crops)
    journal = state["journal"]
    want = int(year or journal.get("year") or year_for_day(int(state.get("day") or 1), crops))
    entries: list[dict] = []
    seen: set[tuple] = set()
    for season in SEASONS:
        for entry in journal.get("seasons", {}).get(season) or []:
            if not isinstance(entry, dict):
                continue
            if int(entry.get("year") or want) != want:
                continue
            key = _note_key(entry)
            if key in seen:
                continue
            seen.add(key)
            entries.append(entry)
    entries.sort(key=lambda e: (int(e.get("day") or 0),))
    return entries


def recent_notes(state: dict, limit: int = RECENT_NOTE_COUNT) -> list[dict]:
    """The last `limit` notes in the current year, most recent first. Deduped."""
    entries = all_journal_entries(state)
    out: list[dict] = []
    seen: set[tuple] = set()
    for entry in reversed(entries):
        key = _note_key(entry)
        if key in seen:
            continue
        seen.add(key)
        out.append(entry)
        if len(out) >= int(limit):
            break
    return out


def season_journal_entries(state: dict, season: str | None = None) -> tuple[int, dict[str, list[dict]]]:
    """Current-year notes grouped by season. Optional season filters to one canonical season."""
    crops = load_crops()
    ensure_journal(state, crops)
    journal = state["journal"]
    year = int(journal.get("year") or year_for_day(int(state.get("day") or 1), crops))
    wanted = normalize_season(season) if season else None
    grouped = {s: [] for s in SEASONS}
    seen: set[tuple] = set()
    for name in SEASONS:
        if wanted and name != wanted:
            continue
        for entry in journal.get("seasons", {}).get(name) or []:
            if not isinstance(entry, dict):
                continue
            key = _note_key(entry)
            if key in seen:
                continue
            seen.add(key)
            grouped[name].append(entry)
        grouped[name].sort(key=lambda e: (int(e.get("day") or 0),))
    if wanted:
        return year, {wanted: grouped[wanted]}
    return year, grouped


def wither_after(crops: dict) -> int:
    return int(crops.get("wither_after_dry_days", 2))


def season_for_day(day: int, crops: dict | None = None) -> str:
    n = days_per_season(crops)
    return SEASONS[((int(day) - 1) // n) % len(SEASONS)]


def day_in_season(day: int, crops: dict | None = None) -> int:
    n = days_per_season(crops)
    return ((int(day) - 1) % n) + 1


WEATHER_KINDS = ("aurora", "sun", "cloud", "rain", "storm", "snow")
WET_WEATHER = frozenset({"rain", "storm", "snow"})
DRY_WEATHER = frozenset({"sun", "cloud"})


AURORA_OUTDOOR_AREAS = frozenset({"farm", "hills", "town"})


def aurora_visible(state: dict, player: str | None = None) -> bool:
    """True when today's weather is an aurora and the viewer is outdoors.

    The lights show over the farm, the hills, and the market town. They do
    not show in the mine, or inside the cabin.
    """
    if str(state.get("weather") or "") != "aurora":
        return False
    from hills import player_area

    if not player:
        return True
    return player_area(state, player) in AURORA_OUTDOOR_AREAS


def weather_rules(rules: dict | None = None) -> dict:
    rules = rules or load_rules()
    raw = rules.get("weather") or {}
    seasons = dict(raw.get("seasons") or {})
    wet = raw.get("wet") or list(WET_WEATHER)
    forecast = dict(raw.get("forecast") or {})
    return {"seasons": seasons, "wet": list(wet), "forecast": forecast}


def weather_mix(seed: int, day: int, salt: int = 0) -> int:
    """Stable mix of the farm's weather seed, a day, and a salt. No RNG."""
    n = (
        (int(seed) * 747796405)
        ^ (int(day) * 73856093)
        ^ (int(salt) * 1664525)
        ^ 0x9E3779B9
    ) & 0xFFFFFFFF
    n = ((n ^ (n >> 16)) * 0x7FEB352D) & 0xFFFFFFFF
    n = ((n ^ (n >> 15)) * 0x846CA68B) & 0xFFFFFFFF
    return n ^ (n >> 16)


def season_weather_weights(season: str, rules: dict | None = None) -> dict[str, int]:
    cfg = weather_rules(rules)
    raw = cfg["seasons"].get(season) or cfg["seasons"].get("spring") or {}
    out: dict[str, int] = {}
    for kind in WEATHER_KINDS:
        try:
            weight = int(raw.get(kind, 0))
        except (TypeError, ValueError):
            weight = 0
        if weight > 0:
            out[kind] = weight
    return out or {"sun": 1}


def _pick_weighted(weights: dict[str, int], roll: int) -> str:
    items = list(weights.items())
    total = sum(w for _k, w in items)
    if total <= 0:
        return "sun"
    r = int(roll) % total
    acc = 0
    for kind, weight in items:
        acc += weight
        if r < acc:
            return kind
    return items[-1][0]


def guaranteed_aurora_day(
    day: int,
    crops: dict | None = None,
    rules: dict | None = None,
    seed: int | None = None,
    from_day: int = 0,
) -> int | None:
    """The one day of day's season that is always an aurora night, or None.

    Each winter has exactly one, picked from the weather seed and the winter's
    first day, so it is the same on every reload and for every forecast. A save
    that was already part-way through a winter when this was added carries an
    `aurora_from` day: the night is then picked from that day on, so no day that
    already happened changes.
    """
    rules = rules or load_rules()
    seasons = (rules.get("weather") or {}).get("guaranteed_aurora")
    if not isinstance(seasons, list):
        seasons = ["winter"]
    if season_for_day(day, crops) not in seasons:
        return None
    n = days_per_season(crops)
    start = ((int(day) - 1) // n) * n + 1
    end = start + n - 1
    first = max(start, int(from_day or 0))
    if first > end:
        return None
    return first + weather_mix(int(seed or 0), start, salt=0xA0A0) % (end - first + 1)


def weather_for_day(
    day: int,
    crops: dict | None = None,
    rules: dict | None = None,
    seed: int | None = None,
    state: dict | None = None,
    aurora_from: int | None = None,
) -> str:
    """Deterministic weather from the farm seed and the day number. No RNG is used."""
    if aurora_from is None and state is not None:
        aurora_from = state.get("aurora_from")
    if seed is None and state is not None:
        raw = state.get("weather_seed")
        if raw is not None and raw != "":
            seed = int(raw)
    if seed is None:
        seed = 0
    rules = rules or load_rules()
    if guaranteed_aurora_day(day, crops, rules, seed, aurora_from or 0) == int(day):
        return "aurora"
    season = season_for_day(day, crops)
    weights = season_weather_weights(season, rules)
    return _pick_weighted(weights, weather_mix(int(seed), int(day), salt=1))


def find_weather_seed(
    required: dict[int, str],
    rules: dict | None = None,
    crops: dict | None = None,
    start: int = 0,
    limit: int = 2_000_000,
) -> int:
    """First seed in [start, start+limit) that produces the required day→weather map."""
    rules = rules or load_rules()
    want = {int(d): str(w) for d, w in required.items()}
    for seed in range(int(start), int(start) + int(limit)):
        if all(weather_for_day(day, crops, rules, seed=seed) == kind for day, kind in want.items()):
            return seed
    # Extremely unlikely with the default tables; keep a defined fallback.
    return int(start)


def ensure_weather_seed(state: dict, rules: dict | None = None, crops: dict | None = None) -> bool:
    """Add weather_seed if missing, without changing today's already-set weather.

    Also stamps `aurora_from` on a save that lacks it (tomorrow), so the winter
    aurora guarantee never rewrites a day that has already happened.
    """
    rules = rules or load_rules()
    crops = crops or load_crops()
    stamped = False
    if "aurora_from" not in state:
        state["aurora_from"] = int(state.get("day") or 1) + 1
        stamped = True
    if state.get("weather_seed") is not None and str(state.get("weather_seed")) != "":
        try:
            state["weather_seed"] = int(state["weather_seed"])
        except (TypeError, ValueError):
            state["weather_seed"] = 0
            return True
        return stamped
    day = int(state.get("day") or 1)
    current = str(state.get("weather") or "sun")
    if current not in WEATHER_KINDS:
        current = "sun"
    state["weather_seed"] = find_weather_seed({day: current}, rules, crops)
    return True


def forecast_length(rules: dict | None = None) -> int:
    cfg = weather_rules(rules).get("forecast") or {}
    try:
        n = int(cfg.get("days", 7))
    except (TypeError, ValueError):
        n = 7
    return max(1, n)


def forecast_accuracy(lead: int, rules: dict | None = None) -> float:
    """Chance the forecast made today is right for a day `lead` days ahead."""
    cfg = weather_rules(rules).get("forecast") or {}
    try:
        near = float(cfg.get("near", 0.90))
        far = float(cfg.get("far", 0.50))
    except (TypeError, ValueError):
        near, far = 0.90, 0.50
    n = forecast_length(rules)
    lead = int(lead)
    if lead <= 1:
        return near
    if lead >= n:
        return far
    return near + (far - near) * (lead - 1) / (n - 1)


def forecast_weather(
    target_day: int,
    made_on: int,
    seed: int,
    crops: dict | None = None,
    rules: dict | None = None,
    aurora_from: int = 0,
) -> str:
    """Predicted weather for target_day, as forecast on made_on (deterministic)."""
    rules = rules or load_rules()
    actual = weather_for_day(target_day, crops, rules, seed=seed, aurora_from=aurora_from)
    lead = int(target_day) - int(made_on)
    if lead <= 0:
        return actual
    # Aurora nights are rare and always forecast accurately. They also never
    # appear as a mistaken forecast for some other day.
    if actual == "aurora":
        return actual
    acc = forecast_accuracy(lead, rules)
    # Compare in 1/10000ths so this stays integer and stable.
    threshold = int(round(acc * 10000))
    roll = weather_mix(int(seed), int(made_on), salt=int(target_day) * 0x27d4eb2d) % 10000
    if roll < threshold:
        return actual
    season = season_for_day(target_day, crops)
    weights = dict(season_weather_weights(season, rules))
    weights.pop(actual, None)
    weights.pop("aurora", None)
    if not weights:
        return actual
    return _pick_weighted(weights, weather_mix(int(seed), int(made_on), salt=int(target_day) * 0x165667B1))


def weather_forecast(state: dict, crops: dict | None = None, rules: dict | None = None, days: int | None = None) -> list[dict]:
    """Next-N-day forecast, re-derived from the seed and the day it is made."""
    rules = rules or load_rules()
    crops = crops or load_crops()
    ensure_weather_seed(state, rules, crops)
    seed = int(state["weather_seed"])
    made_on = int(state.get("day") or 1)
    n = int(days) if days is not None else forecast_length(rules)
    out = []
    for lead in range(1, n + 1):
        target = made_on + lead
        predicted = forecast_weather(target, made_on, seed, crops, rules, int(state.get("aurora_from") or 0))
        from moon import moon_phase, crescent_side
        from rings import is_anniversary_day

        item = {
            "day": target,
            "lead": lead,
            "season": season_for_day(target, crops),
            "weather": predicted,
            "moon": moon_phase(target),
        }
        side = crescent_side(target)
        if side:
            item["crescent_side"] = side
        if is_anniversary_day(state, target):
            item["ring_anniversary"] = True
        out.append(item)
    return out


def is_wet_weather(weather: str) -> bool:
    return weather in WET_WEATHER


def weather_pauses_growth(weather: str, rules: dict | None = None) -> bool:
    """True when this weather wets the soil but crops put on no growth."""
    rules = rules or load_rules()
    kinds = (rules.get("weather") or {}).get("no_growth")
    if not isinstance(kinds, list):
        kinds = ["snow"]
    return str(weather or "") in {str(k) for k in kinds}


def crop_info(crops: dict, kind: str) -> dict | None:
    table = crops.get("crops", {}) if crops else {}
    if kind in table:
        return table[kind]
    k = normalize_kind(str(kind or ""))
    return table.get(k)


def normalize_kind(kind: str) -> str:
    k = (kind or "").strip().lower().replace("-", " ").replace(" ", "_")
    for suffix in ("_seedling", "_seed", "_crown", "_crowns"):
        if k.endswith(suffix):
            k = k[: -len(suffix)]
            break
    aliases = {
        "everbearing_strawberry": "everbearing",
        "everbearingstrawberry": "everbearing",
        "june_bearing_strawberry": "strawberry",
        "junebearingstrawberry": "strawberry",
        "june_bearing": "strawberry",
        "junebearing": "strawberry",
        "strawberries": "strawberry",
        "everbearing_strawberries": "everbearing",
        "turnips": "turnip",
        "carrots": "carrot",
        "kabochas": "kabocha",
        "spinachs": "spinach",
        "corns": "corn",
        "rhubarbs": "rhubarb",
        "peas": "pea",
        "beans": "bush_bean",
        "bean": "bush_bean",
        "bushbean": "bush_bean",
        "bush_beans": "bush_bean",
        "radishes": "radish",
        "potatoes": "potato",
        "tomatoes": "tomato",
        "beets": "beet",
        "onions": "onion",
        "zucchinis": "zucchini",
        "courgette": "zucchini",
        "courgettes": "zucchini",
        "cucumbers": "cucumber",
        "lettuces": "lettuce",
        "pumpkins": "pumpkin",
        "asparagus_spear": "asparagus",
        "asparagus_spears": "asparagus",
    }
    return aliases.get(k, k)


def crop_name(kind: str, info: dict | None = None) -> str:
    if info and info.get("name"):
        return str(info["name"])
    return kind


def crop_name_plural(kind: str, info: dict | None = None, count: int = 1) -> str:
    if count == 1:
        return crop_name(kind, info)
    if info and info.get("name_plural"):
        return str(info["name_plural"])
    name = crop_name(kind, info)
    if name.endswith("s"):
        return name
    return name + "s"


def stock_word(info: dict | None = None) -> str:
    word = str((info or {}).get("stock") or "seed").strip().lower()
    return word or "seed"


def stock_key(kind: str, info: dict | None = None) -> str:
    return f"{kind}_{stock_word(info)}"


def stock_noun(info: dict | None = None, count: int = 1) -> str:
    """Stock word for display: 'seed'/'starter'/'crown' when count is 1, plural otherwise.

    Everbearing planting stock is a starter, not a seed packet.
    """
    word = stock_word(info)
    if word == "seedling":
        word = "starter"
    if count == 1:
        return word
    if word.endswith("s"):
        return word
    return word + "s"


_STOCK_TRAILING = (
    " starters",
    " starter",
    " seedlings",
    " seedling",
    " seeds",
    " seed",
    " crowns",
    " crown",
)


def stock_prefix(kind: str, info: dict | None = None) -> str:
    """Crop qualifier for a seed or crown, e.g. 'June-bearing strawberry'."""
    shop = str((info or {}).get("shop_name") or "").strip()
    if shop:
        low = shop.lower()
        if low.startswith("seed ") and not low.startswith("seedling"):
            shop = shop[5:].strip()
            low = shop.lower()
        for suffix in _STOCK_TRAILING:
            if low.endswith(suffix):
                shop = shop[: -len(suffix)].strip()
                break
        if shop:
            return shop
    return crop_name(kind, info)


def stock_label(kind: str, info: dict | None = None, count: int = 1) -> str:
    """Crop-specific stock name, e.g. '1 turnip seed' uses 'turnip seed'."""
    return f"{stock_prefix(kind, info)} {stock_noun(info, count)}"


def shop_name(kind: str, info: dict | None = None) -> str:
    return stock_label(kind, info)


def initial_stage(info: dict | None = None) -> str:
    if not info:
        return "seed"
    stages = info.get("stages") or []
    if stages:
        first = sorted(stages, key=lambda s: int(s.get("at") or 0))[0]
        return str(first.get("id") or "seed")
    return "seed"


def a_or_an(word: str) -> str:
    text = (word or "").strip()
    if not text:
        return "a"
    return "an" if text[0].lower() in "aeiou" else "a"


def stage_for(days_grown: int, info: dict, crop: dict | None = None) -> str:
    if crop and regrow_days(info) > 0 and int(crop.get("harvests") or 0) > 0:
        needed = regrow_days(info)
        if days_grown >= needed:
            return "mature"
        if days_grown <= 0:
            return "regrowing"
        return "growing"
    stages = sorted(info["stages"], key=lambda s: int(s["at"]))
    current = stages[0]["id"]
    for stage in stages:
        if days_grown >= int(stage["at"]):
            current = stage["id"]
    return current


def stage_label(info: dict, stage_id: str) -> str:
    if stage_id == "regrowing":
        return "regrowing"
    if stage_id == "dormant":
        return "dormant"
    if stage_id == "frost_bitten":
        return "frost-bitten"
    for stage in info.get("stages", []):
        if stage["id"] == stage_id:
            return stage.get("label", stage_id)
    return stage_id


def grow_days(info: dict) -> int:
    return int(info["grow_days"])


def regrow_days(info: dict) -> int:
    return int(info.get("regrow_days") or 0)


def crop_in_shop(info: dict) -> bool:
    if not info:
        return False
    return info.get("available", True) is not False


def crop_shop_seasons(info: dict | None) -> list:
    """Seasons the shop lists for a crop.

    ``shop_seasons`` is only an override for perennials and crowns. Annuals
    use their growing ``seasons``.
    """
    if not info:
        return []
    if crop_shop_uses_override(info):
        return list(info.get("shop_seasons") or info.get("seasons") or [])
    return list(info.get("seasons") or [])


def crop_shop_uses_override(info: dict | None) -> bool:
    """True when shop_seasons should gate sales (perennials and crowns)."""
    if not info or not info.get("shop_seasons"):
        return False
    stock = str(info.get("stock") or "").lower()
    return is_perennial(info) or stock in {"crown", "crowns"}


def shop_day_in_season(season: str | None, day: int | None, crops: dict | None = None) -> int:
    """Day-of-season (1-indexed) for the shop clock.

    If ``day`` falls in ``season``, use it. Otherwise (or if day is omitted)
    treat this as the first day of the named season, so season-only callers
    get the full window.
    """
    n = days_per_season(crops)
    if day is not None and season and season_for_day(int(day), crops) == season:
        return day_in_season(int(day), crops)
    return 1


def crop_viable_days_left(
    info: dict | None,
    season: str | None,
    day: int | None = None,
    crops: dict | None = None,
) -> int:
    """Days left in the current season plus following consecutive viable seasons."""
    if not info or not season:
        return 0
    seasons = list(info.get("seasons") or [])
    if season not in seasons:
        return 0
    n = days_per_season(crops)
    left = n - shop_day_in_season(season, day, crops) + 1
    idx = SEASONS.index(season)
    for step in range(1, len(SEASONS)):
        nxt = SEASONS[(idx + step) % len(SEASONS)]
        if nxt not in seasons:
            break
        left += n
    return left


def crop_in_season(
    info: dict,
    season: str | None,
    day: int | None = None,
    crops: dict | None = None,
) -> bool:
    """Whether the shop sells this crop on this day of the season."""
    if not info:
        return False
    if not season:
        return True
    if crop_shop_uses_override(info):
        return season in list(info.get("shop_seasons") or [])
    if season not in (info.get("seasons") or []):
        return False
    last = str(info.get("shop_last_season") or "").strip().lower()
    if last in SEASONS and SEASONS.index(season) > SEASONS.index(last):
        # A frost-tender crop can stay in the ground after this, but the shop stops selling it.
        return False
    try:
        needed = grow_days(info)
    except (TypeError, ValueError, KeyError):
        needed = 0
    return crop_viable_days_left(info, season, day, crops) >= needed


def crop_for_sale(
    info: dict,
    season: str | None = None,
    day: int | None = None,
    crops: dict | None = None,
) -> bool:
    return crop_in_shop(info) and crop_in_season(info, season, day=day, crops=crops)


def shop_kinds(crops: dict, season: str | None = None, day: int | None = None) -> list[str]:
    return [
        kind
        for kind, info in (crops.get("crops") or {}).items()
        if crop_for_sale(info, season, day=day, crops=crops)
    ]


def fertilizer_shop_items(season: str | None = None, rules: dict | None = None) -> list[str]:
    from inventory import FERTILIZERS, FERTILIZER_SHOP_SEASONS, HERBICIDES
    if season and season not in FERTILIZER_SHOP_SEASONS:
        return []
    return list(FERTILIZERS.keys()) + list(HERBICIDES.keys())


def shop_listing(
    crops: dict,
    season: str | None = None,
    rules: dict | None = None,
    state: dict | None = None,
) -> list[str]:
    from inventory import staple_shop_items
    day = None
    if state is not None:
        try:
            day = int(state.get("day") or 0) or None
        except (TypeError, ValueError):
            day = None
        if not season:
            season = state.get("season")
    from inventory import equipment_shop_items, SLEEPING_BAG, tool_shop_items, material_shop_items
    items = shop_kinds(crops, season, day=day) + staple_shop_items(rules, season) + fertilizer_shop_items(season, rules)
    for item in equipment_shop_items(rules):
        if item not in items:
            items.append(item)
    for item in tool_shop_items(rules):
        if item not in items:
            items.append(item)
    for item in material_shop_items(rules):
        if item not in items:
            items.append(item)
    if state is not None:
        from mine import pickaxe_unlocked, pickaxe_in_world
        from inventory import TOOL_PICKAXE
        from mine import pickaxe_count
        if pickaxe_unlocked(state) and pickaxe_count(state, rules) < 2 and TOOL_PICKAXE not in items:
            items.append(TOOL_PICKAXE)
    return items


def is_perennial(info: dict | None) -> bool:
    if not info:
        return False
    return bool(info.get("perennial")) or int(info.get("lifespan_seasons") or 0) > 0


def is_frost_hardy(info: dict | None) -> bool:
    """True only when crops.json sets frost_hardy (not inferred from seasons)."""
    return bool(info and info.get("frost_hardy"))


def lifespan_seasons(info: dict | None) -> int:
    return int((info or {}).get("lifespan_seasons") or 0)


def season_index(day: int, crops: dict | None = None) -> int:
    n = days_per_season(crops)
    return (max(1, int(day)) - 1) // n


def crop_season_age(crop: dict, day: int, crops: dict | None = None) -> int:
    planted = int(crop.get("planted_day") or day)
    return season_index(day, crops) - season_index(planted, crops) + 1


def crop_is_dormant(crop: dict | None, info: dict | None, season: str | None) -> bool:
    if not crop or not info or crop.get("stage") == "withered":
        return False
    if crop.get("stage") == "dormant":
        return True
    if is_perennial(info) and season not in (info.get("seasons") or []):
        return True
    return False


def in_fruiting_window(state: dict, info: dict, crops: dict | None = None) -> bool:
    season = state.get("season")
    fruiting = info.get("fruiting_seasons") or info.get("seasons") or []
    if season not in fruiting:
        return False
    day_no = day_in_season(int(state["day"]), crops)
    # Only apply an early-season cutoff when the crop defines one.
    if season == "summer" and info.get("fruiting_early_summer_days"):
        return day_no <= int(info.get("fruiting_early_summer_days"))
    if season == "autumn" and info.get("fruiting_early_autumn_days"):
        return day_no <= int(info.get("fruiting_early_autumn_days"))
    return True


def crop_can_fruit(crop: dict, info: dict, state: dict, crops: dict | None = None) -> bool:
    if not is_perennial(info):
        return True
    if info.get("fruiting_after_dormancy", True) and not crop.get("overwintered"):
        return False
    return in_fruiting_window(state, info, crops)


def runner_chance_pct(info: dict) -> int:
    ch = (info or {}).get("runner_chance")
    if not ch:
        return 0
    return int(round(float(ch) * 100))


def runner_roll(day: int, row: int, col: int, seed: int, chance_pct: int) -> bool:
    """Deterministic 0–99 roll; True if the runner takes root this day."""
    if chance_pct <= 0:
        return False
    n = weed_hash(int(day), int(row), int(col), salt=int(seed) ^ 4242)
    return (n % 100) < int(chance_pct)


def crop_cycle_days(info: dict, crop: dict | None = None) -> int:
    if crop and regrow_days(info) > 0 and int(crop.get("harvests") or 0) > 0:
        return regrow_days(info)
    return grow_days(info)


def ensure_inventory_keys(state: dict, crops: dict | None = None) -> bool:
    """Install packs and the cabin chest, then refresh the totals view."""
    from inventory import migrate_inventory, sync_inventory_view

    changed = migrate_inventory(state, crops or load_crops(), load_rules())
    sync_inventory_view(state)
    return changed


def position_name(row: int, col: int) -> str:
    common = POSITION_NAMES.get((row, col), "plot")
    return f"{common}, row {row} col {col}"


def parse_row_col(row, col) -> tuple[int | None, int | None, str | None]:
    try:
        r = int(row)
        c = int(col)
    except (TypeError, ValueError):
        return None, None, "Use row and column numbers from 1 to 3, like: water 2 1"
    if not (1 <= r <= ROWS and 1 <= c <= COLS):
        return None, None, "Row and column must each be 1, 2, or 3."
    return r, c, None



FARM_PLOT_VERBS = ("till", "plant", "water", "harvest", "pluck", "unearth", "fertilize", "herbicide")


def farm_action_refused(state: dict, player: str | None, verb: str) -> str | None:
    """Farm plot work is only for farm tiles. Refuse politely in the hills or mine."""
    if not player:
        return None
    from hills import player_area, AREA_FARM, AREA_HILLS, AREA_MINE, AREA_CABIN, AREA_CELLAR
    area = player_area(state, player)
    if area == AREA_FARM:
        return None
    if area == AREA_HILLS:
        if verb == "unearth":
            from hills import get_hills_tile, can_unearth_hills_tile
            row, col = player_where(state, player)
            tile = get_hills_tile(state, row, col)
            if can_unearth_hills_tile(tile):
                return None
            return "There's nothing to unearth here in the hills."
        where = "in the hills"
    elif area == AREA_MINE:
        where = "in the mine"
    elif area == AREA_CABIN:
        where = "in the cabin"
    elif area == AREA_CELLAR:
        where = "in the cellar"
    else:
        where = "here"
    word = verb if verb != "pluck" else "pluck"
    return f"There's nothing to {word} here {where}."


def get_tile(state: dict, row: int, col: int, area: str | None = None) -> dict:
    from hills import AREA_HILLS, AREA_TOWN, normalize_area, get_hills_tile
    if area and normalize_area(area) == AREA_HILLS:
        return get_hills_tile(state, row, col)
    if area and normalize_area(area) == AREA_TOWN:
        from town import ensure_town, get_town_tile
        ensure_town(state)
        return get_town_tile(state, row, col)
    return state["tiles"][row - 1][col - 1]


def iter_tiles(state: dict):
    for r in range(1, ROWS + 1):
        for c in range(1, COLS + 1):
            yield r, c, get_tile(state, r, c)


def log_append(state: dict, text: str, player: str | None = None) -> None:
    entry = {"day": int(state["day"]), "text": text}
    if player:
        entry["player"] = player
    state.setdefault("log", []).append(entry)
    if len(state["log"]) > MAX_LOG:
        state["log"] = state["log"][-MAX_LOG:]


def fresh_state(crops: dict | None = None, weather_seed: int | None = None, rules: dict | None = None) -> dict:
    crops = crops or load_crops()
    rules = rules or load_rules()
    inventory = {key: int(val) for key, val in crops.get("starting_inventory", {}).items()}
    for kind, info in (crops.get("crops") or {}).items():
        inventory.setdefault(stock_key(kind, info), 0)
        inventory.setdefault(kind, 0)
    tiles = []
    for r in range(1, ROWS + 1):
        row = []
        for c in range(1, COLS + 1):
            if r == CABIN_ROW and c == CABIN_COL:
                row.append(
                    {
                        "type": "cabin",
                        "tilled": False,
                        "watered": False,
                        "crop": None,
                        "weed": None,
                        "weedy": False,
                        "weedy_ticks": 0,
                    }
                )
            else:
                row.append(
                    {
                        "type": "soil",
                        "tilled": False,
                        "watered": False,
                        "crop": None,
                        "weed": None,
                        "weedy": False,
                        "weedy_ticks": 0,
                    }
                )
        tiles.append(row)
    day = 1
    if weather_seed is None:
        weather_seed = find_weather_seed({1: "sun"}, rules, crops)
    weather_seed = int(weather_seed)
    weather = weather_for_day(day, crops, rules, seed=weather_seed)
    state = {
        "day": day,
        "season": season_for_day(day, crops),
        "days_per_season": days_per_season(crops),
        "weather": weather,
        "weather_seed": weather_seed,
        "aurora_from": 0,
        "gold": int(crops.get("starting_gold", 80)),
        "inventory": inventory,
        "tiles": tiles,
        "log": [
            {
                "day": 1,
                "text": __flavor_intro(),
            }
        ],
        "last_note": None,
        "year": 1,
        "journal": empty_journal(1),
        "migrated_runner_from": True,
        "discovered_recipes": ["strawberry_jam", "kabocha_soup"],
        "pluck_seq": 0,
        "kotatsu": {
            "present": False,
            "ever_arrived": False,
            "left": False,
            "hunts": 0,
            "table_built": False,
            "treated_season": None,
            "mice_struck": False,
        },
        "pantry": {"built": False, "slots": [None] * 12},
        "chest_built": False,
        "cellar_built": False,
        "starting_goods_placed": False,
        "bed_kind": "single",
    }
    apply_new_day_turns(state, rules)
    from inventory import migrate_inventory
    migrate_inventory(state, crops, rules)
    from hills import migrate_hills
    migrate_hills(state, rules)
    from town import migrate_town
    migrate_town(state, rules)
    from cellar import migrate_cellar
    migrate_cellar(state)
    # A new farm has nothing from before the Magic skill to catch up, so it starts marked as
    # migrated. Otherwise the first read (web payload) would add the flag to the save.
    from xp import migrate_magic
    migrate_magic(state, rules)
    if is_wet_weather(weather):
        dawn_water(state, rules)
        log_append(state, weather_arrive_message(weather))
    # A new farm always starts with an empty event log (see eventlog.py).
    state["event_log"] = []
    return state



def till_hold_days(rules: dict | None = None) -> int:
    """Days an empty tilled bed stays open without water before it reverts."""
    rules = rules or load_rules()
    try:
        n = int(rules.get("till_hold_days") or 5)
    except (TypeError, ValueError):
        n = 5
    return max(1, n)


def tile_is_living_plant(tile: dict) -> bool:
    crop = tile.get("crop")
    return bool(crop and crop.get("stage") not in (None, "withered"))


def reset_till_hold(tile: dict, rules: dict | None = None) -> None:
    if tile.get("type") == "cabin":
        tile.pop("untilled_in", None)
        return
    tile["untilled_in"] = till_hold_days(rules)


def clear_till_hold(tile: dict) -> None:
    tile.pop("untilled_in", None)


def till_hold_left(tile: dict, rules: dict | None = None) -> int | None:
    """Days left before an empty tilled bed reverts, or None if it does not apply."""
    if tile.get("type") == "cabin" or not tile.get("tilled"):
        return None
    if tile_is_living_plant(tile):
        return None
    raw = tile.get("untilled_in")
    if raw is None:
        return till_hold_days(rules)
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return till_hold_days(rules)


def till_hold_phrase(tile: dict, rules: dict | None = None) -> str:
    left = till_hold_left(tile, rules)
    if left is None:
        return ""
    if left <= 0:
        return " It will go untilled at nightfall if it stays empty."
    day_word = "day" if left == 1 else "days"
    return f" {left} {day_word} left until it reverts if left unwatered."


def tick_till_hold(state: dict, tile: dict, row: int, col: int, notes: list, rules: dict | None = None) -> None:
    """Evening tick for an empty (or withered) tilled bed. Watering resets; five dry days revert."""
    if tile.get("type") != "soil" or not tile.get("tilled"):
        tile.pop("untilled_in", None)
        return
    if tile_is_living_plant(tile):
        tile.pop("untilled_in", None)
        return
    hold = till_hold_days(rules)
    if tile.get("watered"):
        tile["untilled_in"] = hold
        return
    left = till_hold_left(tile, rules)
    if left is None:
        left = hold
    left -= 1
    if left <= 0:
        tile["tilled"] = False
        tile.pop("untilled_in", None)
        notes.append(f"The soil at {position_name(row, col)} has gone untilled after sitting empty.")
    else:
        tile["untilled_in"] = left


def dawn_water(state: dict, rules: dict | None = None) -> None:
    for _r, _c, tile in iter_tiles(state):
        if tile["type"] == "soil":
            tile["watered"] = True
            if tile.get("tilled") and not tile_is_living_plant(tile):
                reset_till_hold(tile, rules)


def __flavor_intro() -> str:
    from config import flavor
    return flavor("intro_log") or "A small farm. The cabin lantern in the top-right is already lit."


def weather_arrive_message(weather: str) -> str:
    from config import flavor
    if weather == "rain":
        return flavor("rain") or "Rain falls over the farm. Every plot is watered."
    if weather == "storm":
        return flavor("storm") or "A storm rolls over the farm. Every plot is watered."
    if weather == "snow":
        return flavor("snow") or "Snow settles on the farm. The soil stays wet, but crops don't grow today."
    if weather == "cloud":
        return flavor("cloud") or "The sky is overcast. The soil stays as you left it."
    if weather == "aurora":
        return flavor("aurora") or (
            "An aurora night settles over the farm. The sky is clear, and the "
            "northern lights shimmer — a rare night for work at the Creation Table."
        )
    return flavor("clear") or "A clear day dawns over the farm."


def default_state_path() -> Path:
    """Active slot's state.json when slots are in use; otherwise STATE_PATH."""
    try:
        import saves
        return saves.active_state_path()
    except Exception:
        return STATE_PATH


def serialize_state(state: dict) -> str:
    """Pretty JSON, except the event log: one compact entry per line so a year of play stays small."""
    log = state.get("event_log")
    if not isinstance(log, list) or not log:
        clean = {k: v for k, v in state.items() if k != "_discovered_before_action"}
        return json.dumps(clean, indent=2, ensure_ascii=False) + "\n"
    rest = {k: v for k, v in state.items() if k not in ("event_log", "_discovered_before_action")}
    head = json.dumps(rest, indent=2, ensure_ascii=False)
    lines = ",\n".join(
        "    " + json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in log
    )
    body = head[:-2] if rest else "{"
    sep = ",\n" if rest else "\n"
    return f"{body}{sep}  \"event_log\": [\n{lines}\n  ]\n}}\n"


def save_state(state: dict, path: Path | None = None) -> None:
    dest = path or default_state_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".json.tmp")
    text = serialize_state(state)
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(dest)
    try:
        import saves
        saves.touch_meta_for_state_path(dest, state)
    except Exception:
        pass


def load_state(crops: dict | None = None, path: Path | None = None) -> dict:
    src = path or default_state_path()
    if not src.exists():
        # A missing named slot must not be quietly replaced with a fresh farm.
        try:
            import saves
            slot = saves.current_slot_id() if path is None else None
        except Exception:
            slot = None
        if slot:
            raise FileNotFoundError(f"Active farm slot {slot!r} has no state file.")
        state = fresh_state(crops)
        save_state(state, src)
        return state
    state = json.loads(src.read_text(encoding="utf-8"))
    if migrate_state(state, load_rules()):
        save_state(state, src)
    return state


@contextmanager
def session(write: bool = True, crops: dict | None = None, path: "Path | None" = None):
    """Lock, load, optionally save state.json. Safe for CLI and web together."""
    crops = crops or load_crops()
    dest = path or default_state_path()
    lock_path = LOCK_PATH if dest.resolve() == Path(STATE_PATH).resolve() else Path(str(dest) + ".lock")
    lock_path.touch(exist_ok=True)
    with open(lock_path, "a", encoding="utf-8") as lockf:
        fcntl.flock(lockf, fcntl.LOCK_EX)
        try:
            state = load_state(crops, dest)
            yield state, crops
            if write:
                save_state(state, dest)
        finally:
            fcntl.flock(lockf, fcntl.LOCK_UN)


def reset_state(crops: dict | None = None, path: Path | None = None) -> dict:
    """Write a fresh farm to an explicit path (tests). Prefer saves.new_slot for play."""
    crops = crops or load_crops()
    state = fresh_state(crops)
    save_state(state, path or STATE_PATH)
    return state


def apply_new_day_turns(state: dict, rules: dict | None = None) -> None:
    """Start a day from last night's positions: cabin sleep is full energy, passing out is half."""
    rules = rules or load_rules()
    cap = max_energy(rules)
    faint = pass_out_energy(rules)
    starter = first_player_for_day(state, rules)
    names = list(known_players()) or [p for p in (rules.get("players") or [])]
    existing = state.get("players") or {}
    # Score last night's sleep (sleep debt, long pass-outs) before dawn comforts.
    import daytime
    import eventlog

    sleep_pre = eventlog.pre_sleep(state, rules)
    slept_day = max(1, int(state.get("day") or 1) - 1)
    daytime.apply_night_sleep(state, rules)
    comfort = apply_cabin_comfort(state, rules)
    # Homesickness is computed from last night's positions, before anyone is moved.
    homesick = apply_homesickness_for_wake(state, rules)
    slots = {}
    for name in names:
        key = normalize_player(name) or (str(name).strip().lower() if name else None)
        if not key:
            continue
        prev = existing.get(key) or {}
        try:
            row = int(prev.get("row") or 0)
            col = int(prev.get("col") or 0)
        except (TypeError, ValueError):
            row, col = 0, 0
        from hills import (
            normalize_area, AREA_FARM, AREA_MINE, is_cabin_place, max_hp as hills_max_hp,
        )
        area = normalize_area(prev.get("area"))
        spawned = False
        if not in_bounds(row, col):
            row, col = CABIN_ROW, CABIN_COL
            area = AREA_FARM
            spawned = True
        slept = is_cabin_place(area, row, col)
        passed_out_long = bool(prev.get("long_passout")) or daytime.is_exhaustion_passout(state, key, rules)
        if passed_out_long:
            # LUM-122: a 12-hour collapse is a normal pass-out at the drop
            # spot — not a cabin night, and not a sleeping-bag rest.
            slept = False
            spawned = False
        used_bag = (not slept) and (not passed_out_long) and player_has_sleeping_bag(state, key, rules)
        # A brand-new or unplaced player spawns on the farm cabin tile.
        # After a real night in the cabin, they wake at the interior bed.
        if slept and not spawned:
            from cabin import CABIN_BED
            from hills import AREA_CABIN
            row, col = CABIN_BED
            area = AREA_CABIN
        floor = None
        if area == AREA_MINE:
            try:
                floor = int(prev.get("floor") or 0) or None
            except (TypeError, ValueError):
                floor = None
        season_shifted = False
        if area == AREA_MINE:
            from mine import wake_place_after_mine_passout, mine_of, ensure_mine
            mine = mine_of(state)
            crops_now = load_crops()
            new_season = normalize_season(state.get("season")) or "spring"
            new_year = year_for_day(int(state.get("day") or 1), crops_now)
            season_changed = (
                mine.get("season") != new_season
                or int(mine.get("year") or 0) != new_year
            )
            if season_changed and not passed_out_long:
                # Evict everyone, including sleeping-bag users, before the mine re-rolls.
                # A 12-hour collapse stays on that mine floor tile (LUM-122).
                area, row, col, floor = wake_place_after_mine_passout(
                    state, rules, season_changed=True
                )
                season_shifted = True
            elif (not slept) and (not used_bag) and not passed_out_long:
                area, row, col, floor = wake_place_after_mine_passout(
                    state, rules, season_changed=False
                )
            else:
                # Sleeping bag, or a 12-hour collapse on this floor.
                ensure_mine(state, rules)
        from inventory import empty_pack, normalize_pack
        cap_hp = hills_max_hp(rules)
        try:
            hp = int(prev.get("hp"))
            hp_max = int(prev.get("hp_max") or cap_hp)
        except (TypeError, ValueError):
            hp, hp_max = cap_hp, cap_hp
        from hills import away_hp_restore_cap
        hp = max(0, min(hp_max, hp))
        if slept:
            hp = hp_max
        elif used_bag:
            limit = min(hp_max, away_hp_restore_cap(rules))
            if hp < limit:
                hp = limit
        if key in comfort["wake"]:
            wake = int(comfort["wake"][key])
        else:
            wake = cap if slept else faint
        wake = max(
            0,
            int(wake) - int(homesick["penalty"].get(key) or 0),
        )
        # Start from last night's slot so XP, worn gear, and any later
        # fields survive the dawn rebuild. Only the daily fields are reset.
        slot = dict(prev)
        slot.update({
            "energy": wake,
            "energy_max": wake if slept else max(
                0, cap + ring_energy_bonus(state, key, rules) - daytime.sleep_debt(state, key)
            ),
            "minute": daytime.wake_minute(state, key, rules),
            "woke_at": daytime.wake_minute(state, key, rules),
            "sleep_debt": daytime.sleep_debt(state, key),
            "ended_turn": False,
            "row": row,
            "col": col,
            "area": area,
            "hp": hp,
            "hp_max": hp_max,
            "snacks_eaten": 0,
            "slow_energy": 0,
            "slow_tick": 0,
            "homesickness": int(homesick["stacks"].get(key) or 0),
            "pack": normalize_pack(prev.get("pack")) if prev.get("pack") is not None else empty_pack(),
        })
        for daily in (
            "ate_today", "ate_energy_today", "herbal_tea", "carry_home", "carry_reopened",
            "kotatsu_meal_today",
            "forced_sleep", "long_passout", "passout_at",
        ):
            slot.pop(daily, None)
        from autopass import normalize_autopass, AUTOPASS_KEY
        if prev.get(AUTOPASS_KEY) is not None:
            slot[AUTOPASS_KEY] = normalize_autopass(prev.get(AUTOPASS_KEY))
        elif AUTOPASS_KEY in slot:
            slot.pop(AUTOPASS_KEY, None)
        if (not slept) and area == AREA_MINE and floor:
            slot["floor"] = int(floor)
        elif "floor" in slot and area != AREA_MINE:
            slot.pop("floor", None)
        slots[key] = slot
    for key in known_players():
        if key not in slots:
            from inventory import empty_pack

            from hills import AREA_FARM, max_hp as hills_max_hp
            slots[key] = {
                "energy": cap,
                "energy_max": cap,
                "ended_turn": False,
                "row": CABIN_ROW,
                "col": CABIN_COL,
                "area": AREA_FARM,
                "hp": hills_max_hp(rules),
                "hp_max": hills_max_hp(rules),
                "snacks_eaten": 0,
                "slow_energy": 0,
                "slow_tick": 0,
                "pack": empty_pack(),
                "minute": daytime.today_daylight(state, rules)[0],
                "woke_at": daytime.today_daylight(state, rules)[0],
                "sleep_debt": 0,
            }
    state["players"] = slots
    fallback = next(iter(slots), "player1")
    chosen = starter if starter in slots else fallback
    state["current_player"] = chosen
    state["day_first_player"] = chosen
    # Re-roll after evictions so a season change never leaves anyone on a wiped floor.
    # This also clears ground piles left in the mine.
    from mine import ensure_mine
    ensure_mine(state, rules)
    from autopass import mark_turn_started
    mark_turn_started(state)
    eventlog.post_sleep(state, sleep_pre, comfort, homesick, rules, slept_day=slept_day)


def migrate_tile_fields(state: dict) -> bool:
    """Add weed fields to older tiles without touching the rest of the save."""
    changed = False
    for _r, _c, tile in iter_tiles(state):
        if "weed" not in tile:
            tile["weed"] = None
            changed = True
        if "weedy" not in tile:
            tile["weedy"] = False
            changed = True
        if "weedy_ticks" not in tile:
            tile["weedy_ticks"] = 0
            changed = True
        if tile.get("type") == "soil" and tile.get("tilled"):
            if tile_is_living_plant(tile):
                if "untilled_in" in tile:
                    tile.pop("untilled_in", None)
                    changed = True
            elif "untilled_in" not in tile:
                reset_till_hold(tile)
                changed = True
        elif "untilled_in" in tile and not tile.get("tilled"):
            tile.pop("untilled_in", None)
            changed = True
    return changed



LEGACY_DAYS_PER_SEASON = 14
LEGACY_GROW_DAYS = {"kabocha": 7, "turnip": 4, "carrot": 5, "strawberry": 5}


def remap_calendar_day(day, old_n: int, new_n: int):
    """Map a day from one season length to another, keeping season and day-in-season."""
    try:
        day = int(day)
    except (TypeError, ValueError):
        return day
    if day < 1 or old_n == new_n or old_n <= 0 or new_n <= 0:
        return day
    idx = (day - 1) // old_n
    into = (day - 1) % old_n + 1
    into = min(into, new_n)
    return idx * new_n + into


def migrate_calendar(state: dict, crops: dict | None = None) -> bool:
    """Remap day numbers when days_per_season changes. Idempotent. Never kills living plants."""
    crops = crops or load_crops()
    new_n = days_per_season(crops)
    raw = state.get("days_per_season")
    if raw is None:
        old_n = LEGACY_DAYS_PER_SEASON
    else:
        old_n = int(raw)
    if old_n == new_n:
        if state.get("days_per_season") != new_n:
            state["days_per_season"] = new_n
            return True
        return False
    state["day"] = remap_calendar_day(state.get("day") or 1, old_n, new_n)
    state["season"] = season_for_day(int(state["day"]), crops)
    note = state.get("last_note")
    if isinstance(note, dict) and "day" in note:
        note["day"] = remap_calendar_day(note["day"], old_n, new_n)
    for entry in state.get("log") or []:
        if isinstance(entry, dict) and "day" in entry:
            entry["day"] = remap_calendar_day(entry["day"], old_n, new_n)
    journal = state.get("journal")
    if isinstance(journal, dict):
        for _season, entries in list((journal.get("seasons") or {}).items()):
            for entry in entries or []:
                if isinstance(entry, dict) and "day" in entry:
                    entry["day"] = remap_calendar_day(entry["day"], old_n, new_n)
        rebucket_journal(state, crops)
    for r, c, tile in iter_tiles(state):
        weed = tile.get("weed")
        if isinstance(weed, dict) and "appeared_day" in weed:
            weed["appeared_day"] = remap_calendar_day(weed["appeared_day"], old_n, new_n)
        crop = tile.get("crop")
        if not crop:
            continue
        if "planted_day" in crop:
            crop["planted_day"] = remap_calendar_day(crop["planted_day"], old_n, new_n)
        if crop.get("stage") == "withered":
            continue
        kind = crop.get("kind")
        info = crop_info(crops, kind) or {}
        old_g = int(LEGACY_GROW_DAYS.get(kind, grow_days(info) if info else 0) or 0)
        new_g = grow_days(info) if info else old_g
        if old_g and new_g:
            remaining = max(0, old_g - int(crop.get("days_grown") or 0))
            crop["days_grown"] = max(0, new_g - remaining)
            if crop["days_grown"] >= new_g:
                crop["days_grown"] = new_g
                crop["stage"] = "mature"
            elif info:
                crop["stage"] = stage_for(crop["days_grown"], info, crop)
    state["days_per_season"] = new_n
    # Keep today's weather; only the day number and season label were remapped.
    return True



def migrate_runner_from(state: dict) -> bool:
    """One-time: record that the runner at row 1 col 2 came from row 1 col 1.

    Later runners write runner_from when they take root. This only backfills
    the plant that was already on the farm before that field existed.
    """
    if state.get("migrated_runner_from"):
        return False
    changed = False
    try:
        child_tile = get_tile(state, 1, 2)
        parent_tile = get_tile(state, 1, 1)
    except (IndexError, TypeError, KeyError):
        state["migrated_runner_from"] = True
        return True
    child = (child_tile or {}).get("crop") if isinstance(child_tile, dict) else None
    parent = (parent_tile or {}).get("crop") if isinstance(parent_tile, dict) else None
    from sprites import parse_runner_from
    if (
        isinstance(child, dict)
        and isinstance(parent, dict)
        and not parse_runner_from(child)
        and child.get("kind")
        and child.get("kind") == parent.get("kind")
        and parent.get("runner_season") is not None
    ):
        child["runner_from"] = [1, 1]
        changed = True
    state["migrated_runner_from"] = True
    return True


# Object-identity memo so a single request that calls migrate_state several
# times (payload, legal actions, describe) does not walk a large save again.
_RENAMED_ITEM_SCANS: list[tuple[int, dict]] = []


def _renamed_items_already_scanned(state: dict) -> bool:
    return any(sid == id(state) and obj is state for sid, obj in _RENAMED_ITEM_SCANS)


def _mark_renamed_items_scanned(state: dict) -> None:
    _RENAMED_ITEM_SCANS.append((id(state), state))
    if len(_RENAMED_ITEM_SCANS) > 16:
        del _RENAMED_ITEM_SCANS[:8]


def migrate_renamed_items(state: dict, rules: dict | None = None) -> bool:
    """Rename retired item ids to their current ones. Idempotent; returns True if anything moved.

    Saves from before the fish tiers hold one dish per fish (sunfish sashimi, grilled
    sunfish, sunfish chowder) and, from before that, the generic grilled fish and fish
    chowder; those become the matching tier dish. Wild onion soup became onion soup. Every
    such item in a backpack, the chest, the ground, the stall, a legacy count map or an old
    hand-off is renamed (inventory.LEGACY_ITEM_IDS), and the same goes for the learned
    recipes. Counts and enchant fields are kept as they are.
    """
    from inventory import LEGACY_ITEM_IDS

    if _renamed_items_already_scanned(state):
        return False

    changed = False

    def walk(node) -> None:
        nonlocal changed
        if isinstance(node, dict):
            item = node.get("item")
            if isinstance(item, str) and item in LEGACY_ITEM_IDS:
                node["item"] = LEGACY_ITEM_IDS[item]
                changed = True
            for key in [k for k in node if k in LEGACY_ITEM_IDS]:
                value = node[key]
                if isinstance(value, bool) or not isinstance(value, (int, str)):
                    continue
                try:
                    count = int(value)
                except (TypeError, ValueError):
                    continue
                new_key = LEGACY_ITEM_IDS[key]
                node.pop(key)
                node[new_key] = int(node.get(new_key) or 0) + count
                changed = True
            for key, value in list(node.items()):
                if key == "discovered_recipes" and isinstance(value, list):
                    mapped: list = []
                    for rec_id in value:
                        rec_id = LEGACY_ITEM_IDS.get(rec_id, rec_id) if isinstance(rec_id, str) else rec_id
                        if rec_id not in mapped:
                            mapped.append(rec_id)
                    if mapped != value:
                        node[key] = mapped
                        changed = True
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(state)
    _mark_renamed_items_scanned(state)
    return changed


def migrate_cooking_skill(state: dict) -> bool:
    """LUM-119: every player gets a cooking XP entry (0), and the pluck roll counter exists."""
    changed = False
    players = state.get("players")
    if isinstance(players, dict):
        for slot in players.values():
            if not isinstance(slot, dict):
                continue
            xp_map = slot.get("xp")
            if not isinstance(xp_map, dict):
                xp_map = {}
                slot["xp"] = xp_map
                changed = True
            if "cooking" not in xp_map:
                xp_map["cooking"] = 0
                changed = True
    if "pluck_seq" not in state:
        state["pluck_seq"] = 0
        changed = True
    return changed


def migrate_state(state: dict, rules: dict | None = None) -> bool:
    """Add turn/energy/weed fields to older saves. Returns True if the state changed."""
    rules = rules or load_rules()
    # Fish dishes first: the inventory passes below drop ids they do not know.
    changed = migrate_renamed_items(state, rules)
    if migrate_tile_fields(state):
        changed = True
    if migrate_runner_from(state):
        changed = True
    # Inventory first: recipe discovery must not invent an empty chest
    # on a pre-pack save, or the old shared inventory would be skipped.
    if ensure_inventory_keys(state):
        changed = True
    from inventory import migrate_ground
    if migrate_ground(state, rules):
        changed = True
    from creation import migrate_table
    if migrate_table(state):
        changed = True
    from beds import migrate_bed
    if migrate_bed(state):
        changed = True
    from cellar import migrate_cellar
    if migrate_cellar(state):
        changed = True
    if ensure_discovered_recipes(state, rules):
        changed = True
    if migrate_crop_vitals(state):
        changed = True
    if migrate_calendar(state, load_crops()):
        changed = True
    if "last_note" not in state:
        state["last_note"] = None
        changed = True
    if not normalize_player(state.get("day_first_player")):
        # Record who started today (by the current setting), so the next dawn can swap.
        today = day_first_player(state, rules)
        if today:
            state["day_first_player"] = today
            changed = True
    if migrate_journal(state, load_crops()):
        changed = True
    if ensure_weather_seed(state, rules, None):
        changed = True
    if state.get("players") and state.get("current_player"):
        # Fill any missing slots without resetting mid-turn energy.
        for key in KNOWN_PLAYERS:
            if key not in state["players"]:
                state["players"][key] = {
                    "energy": max_energy(rules),
                    "ended_turn": False,
                    "row": CABIN_ROW,
                    "col": CABIN_COL,
                    "snacks_eaten": 0,
                    "slow_energy": 0,
                    "slow_tick": 0,
                }
                changed = True
            else:
                slot = state["players"][key]
                slot.setdefault("energy", max_energy(rules))
                slot.setdefault("ended_turn", False)
                # ended_turn is a ready-to-end vote. A leftover True from an older
                # save means that player was done for the day; the partner may now
                # pass the turn back, which clears it. Do not rewrite live saves.
                # Missing positions go to the cabin. Never change mid-turn energy.
                if "row" not in slot or "col" not in slot:
                    slot["row"] = CABIN_ROW
                    slot["col"] = CABIN_COL
                    changed = True
                slot.setdefault("row", CABIN_ROW)
                slot.setdefault("col", CABIN_COL)
                if "snacks_eaten" not in slot:
                    slot["snacks_eaten"] = 0
                    changed = True
                for _slow_key in ("slow_energy", "slow_tick"):
                    if _slow_key not in slot:
                        slot[_slow_key] = 0
                        changed = True
        from daytime import migrate_clock

        if migrate_clock(state, rules):
            changed = True
        from hills import migrate_hills
        if migrate_hills(state, rules):
            changed = True
        from town import migrate_town
        if migrate_town(state, rules):
            changed = True
        from xp import migrate_magic
        if migrate_magic(state, rules):
            changed = True
        import porch
        if porch.migrate_porch_light(state):
            changed = True
        if migrate_weeds_to_dandelions(state):
            changed = True
        if migrate_cooking_skill(state):
            changed = True
        import kotatsu
        if kotatsu.migrate_kotatsu(state):
            changed = True
        import pantry
        if pantry.migrate_pantry(state):
            changed = True
        return changed
    apply_new_day_turns(state, rules)
    from hills import migrate_hills
    migrate_hills(state, rules)
    from town import migrate_town
    migrate_town(state, rules)
    return True


def other_player(player: str, rules: dict | None = None) -> str:
    from config import other_player_id
    rules = rules or load_rules()
    players = [normalize_player(p) for p in (list(known_players()) or rules.get("players") or [])]
    players = [p for p in players if p]
    if player in players:
        return players[(players.index(player) + 1) % len(players)]
    return other_player_id(player)


def _apply_end_note(state: dict, player: str, note: str | None) -> str:
    """Store or clear the last note. Returns the sanitized note, if any."""
    text = sanitize_note(note, note_limit(state))
    incoming = state.get("last_note") or None
    # A note from the other player lasts until this player ends their turn.
    if incoming and incoming.get("from") and incoming.get("from") != player and not text:
        state["last_note"] = None
    if text:
        state["last_note"] = {
            "from": player,
            "text": text,
            "day": int(state["day"]),
        }
        record_journal_note(state, player, text, day=int(state["day"]))
        log_append(
            state,
            f"{display_name(player)} leaves a note: {text}",
            player,
        )
    return text



def _mine_exit_to_hills_energy(state: dict, floor: int, rules: dict | None = None) -> int:
    """Single-rate energy to reach the hills entrance from this mine floor.

    Climbing up once per floor, including leaving from floor 1.
    """
    rules = rules or load_rules()
    floor = max(1, int(floor))
    climb = energy_cost("climb_up", rules)
    return climb * floor


def carry_home_path(
    state: dict,
    player: str,
    rules: dict | None = None,
) -> tuple[list[tuple[str, int, int]] | None, int]:
    """Places (hills/farm steps) and double-travel energy to carry someone home, including a mine rescue."""
    from hills import player_area, path_places, AREA_FARM, AREA_HILLS, AREA_MINE, is_cabin_place

    rules = rules or load_rules()
    area = player_area(state, player)
    here = player_where(state, player)
    if is_cabin_place(area, *here):
        return [], 0
    if area == AREA_MINE:
        from hills import MINE_ENTRANCE
        hills_places = path_places(AREA_HILLS, MINE_ENTRANCE, AREA_FARM, (CABIN_ROW, CABIN_COL))
        if not hills_places:
            return None, 0
        from mine import player_floor
        floor = player_floor(state, player) or 1
        mine_cost = _mine_exit_to_hills_energy(state, int(floor), rules)
        hills_cost = step_energy(rules) * 2 * len(hills_places)
        return hills_places, mine_cost * 2 + hills_cost
    places = path_places(area, here, AREA_FARM, (CABIN_ROW, CABIN_COL))
    if not places:
        return None, 0
    return places, step_energy(rules) * 2 * len(places)


def walk_player_home(
    state: dict,
    carrier: str,
    passenger: str,
    rules: dict | None = None,
) -> tuple[bool, str]:
    """Carry a waiting player to the cabin bed at double travel cost, including out of the mine."""
    from hills import (
        player_area,
        set_player_place,
        is_cabin_place,
        AREA_FARM,
        AREA_MINE,
        describe_where as describe_area_where,
    )
    from mine import player_floor

    rules = rules or load_rules()
    carrier, err = parse_player(carrier)
    if err or not carrier:
        return False, err or "Say who is walking them home."
    passenger = resolve_player_name(passenger)
    if not passenger:
        names = " or ".join(display_name(p) for p in known_players())
        sample = names.split(" or ")[0] if names else "them"
        return False, f"Carry who to bed? Try: carry {sample} to bed."
    if passenger == carrier:
        return False, "You can't carry yourself to bed that way. Use: go cabin"
    if not player_requested_carry(state, passenger):
        return False, (
            f"{display_name(passenger)} isn't waiting to be carried. "
            "They can pass their turn while away from the cabin."
        )
    if is_player_in_cabin(state, passenger):
        return False, f"{display_name(passenger)} is already at the cabin."
    carea = player_area(state, carrier)
    parea = player_area(state, passenger)
    chere = player_where(state, carrier)
    phere = player_where(state, passenger)
    if carea != parea or chere != phere:
        where = describe_area_where(parea, *phere, state=state)
        return False, (
            f"Stand on the same tile as {display_name(passenger)} ({where}), "
            "then carry them to bed."
        )
    places, cost = carry_home_path(state, carrier, rules)
    if places is None:
        return False, "There's no path to the cabin from here."
    slot = player_slot(state, carrier)
    energy = int(slot["energy"])
    if cost > energy:
        if carea == AREA_MINE:
            from mine import player_floor
            floor = player_floor(state, carrier) or 1
            return (
                False,
                f"Not enough energy. Carrying {display_name(passenger)} to bed "
                f"from mine floor {int(floor)} costs {cost} energy "
                f"(double the way out and the walk home); "
                f"{display_name(carrier)} has {energy} left.",
            )
        steps = len(places)
        return (
            False,
            f"Not enough energy. Carrying {display_name(passenger)} to bed is "
            f"{steps_phrase(steps)} at double cost ({cost} energy); "
            f"{display_name(carrier)} has {energy} left.",
        )
    from cabin import CABIN_BED
    from hills import AREA_CABIN
    # Same energy as the walk to the cabin door; stepping inside to the bed is free.
    set_player_place(state, carrier, AREA_CABIN, *CABIN_BED)
    set_player_place(state, passenger, AREA_CABIN, *CABIN_BED)
    slot["energy"] = energy - cost
    pslot = player_slot(state, passenger)
    pslot["carry_home"] = False
    pslot["carried_home"] = True
    steps = len(places)
    from config import object_pronoun
    msg = (
        f"{display_name(carrier)} carries {display_name(passenger)} home "
        f"and tucks {object_pronoun(passenger)} into bed."
    )
    log_append(state, msg, carrier)
    return True, msg


def end_turn(
    state: dict,
    crops: dict,
    player: str,
    rules: dict | None = None,
    note: str | None = None,
    *,
    as_pass: bool = False,
    request_carry: bool = False,
    via: str | None = None,
) -> tuple[bool, str]:
    rules = rules or load_rules()
    player, err = parse_player(player)
    if err:
        return False, err
    current = normalize_player(state.get("current_player"))
    if current != player:
        return False, f"It's {display_name(current)}'s turn right now."
    note_text = _apply_end_note(state, player, note)
    slot = player_slot(state, player)
    # Ending away from the cabin is a silent request to be carried home,
    # the same flag as passing while away. Ending in the cabin clears it.
    if not is_player_in_cabin(state, player) and not sleeps_in_sleeping_bag(state, player, rules):
        slot["carry_home"] = True
    else:
        slot["carry_home"] = False
    # ended_turn is a ready-to-end vote. The day turns only when both are ready.
    # If the partner later passes the turn back, this flag is cleared.
    slot["ended_turn"] = True
    everyone_done = all(
        bool(player_slot(state, name).get("ended_turn"))
        for name in (normalize_player(p) for p in (rules.get("players") or KNOWN_PLAYERS))
        if name
    )
    partner = other_player(player, rules)
    outlook = sleep_outlook(state, player, rules)
    from hills import player_area, describe_where as describe_place_where, AREA_MINE
    from mine import player_floor
    here_area = player_area(state, player)
    here_floor = player_floor(state, player) if here_area == AREA_MINE else None
    here = describe_place_where(here_area, *player_where(state, player), floor=here_floor, state=state)
    import eventlog
    try:
        projected_wake = preview_wake_energy(state, player, rules)
    except Exception:
        projected_wake = None
    eventlog.add(
        state, "end_turn", player,
        {
            "sleeping": (
                "cabin" if is_player_in_cabin(state, player)
                else "sleeping bag" if sleeps_in_sleeping_bag(state, player, rules)
                else "outdoors (passes out)"
            ),
            "projected_wake_energy": projected_wake,
            "via": via,
            "ends_the_day": True if everyone_done else None,
            "note": note_text or None,
        },
        rules=rules,
    )
    if via == "autopass":
        from autopass import autopass_log_line
        ready_line = autopass_log_line(state, player)
    else:
        ready_line = player_ready_line(state, player) or f"{display_name(player)} is ready to end the day"
    if everyone_done:
        rest = _collect_rest_outcomes(state, rules, crops)
        night = " ".join(item["note"] for item in rest)
        prior_season = state.get("season")
        prior_year = year_for_day(int(state.get("day") or 1), crops)
        _ok, _day_msg = advance_day(state, crops, rules)
        apply_new_day_turns(state, rules)
        # LUM-132: homesickness above already counted the lit porch lantern.
        import porch
        for porch_note in porch.dawn_porch_light(state):
            log_append(state, porch_note, None)
        eventlog.dawn(state, prior_season, prior_year, rules=rules)
        # Re-read notes already logged by advance_day: use the compact status instead
        # of repeating the verbose dawn paragraph in the action message.
        notes = []
        for entry in (state.get("log") or []):
            if int(entry.get("day") or 0) == int(state.get("day") or 0):
                text = str(entry.get("text") or "")
                if text.startswith("Day ") and " dawns" in text:
                    continue
                if text:
                    notes.append(text)
        # Only the notes just written for this dawn (advance_day logs header + notes).
        # The loop above may pick up other same-day log lines if any were added after
        # increment; that's usually just this dawn's events.
        brief = format_dawn_status(state, crops, rules, notes, rest, viewer=player)
        nxt = state["current_player"]
        log_append(
            state,
            f"{ready_line} {here}. A new day begins. {night} "
            f"It is {display_name(nxt)}'s turn.",
            player,
        )
        from autopass import mark_turn_started
        mark_turn_started(state)
        return True, brief
    nxt = other_player(player, rules)
    state["current_player"] = nxt
    from autopass import mark_turn_started
    mark_turn_started(state)
    cap = player_base_cap(state, nxt, rules)
    msg = (
        f"{ready_line}. {outlook}. "
        f"It is {display_name(nxt)}'s turn, {player_slot(state, nxt)['energy']}/{cap} energy."
    )
    log_append(state, f"{ready_line} {here}. {outlook}. It is {display_name(nxt)}'s turn.", player)
    return True, msg



def pass_turn(
    state: dict,
    crops: dict,
    player: str,
    rules: dict | None = None,
    note: str | None = None,
) -> tuple[bool, str]:
    """Hand the turn to the other player without ending this player's day."""
    rules = rules or load_rules()
    player, err = parse_player(player)
    if err:
        return False, err
    current = normalize_player(state.get("current_player"))
    if current != player:
        return False, f"It's {display_name(current)}'s turn right now."
    partner = other_player(player, rules)
    if not partner:
        return False, "There is no one to pass the turn to."
    waiting = not is_player_in_cabin(state, player)
    partner_slot = player_slot(state, partner)
    was_ready = bool(partner_slot.get("ended_turn"))
    note_text = _apply_end_note(state, player, note)
    slot = player_slot(state, player)
    if waiting:
        slot["carry_home"] = True
    else:
        slot["carry_home"] = False
    # Receiving the turn back clears a ready-to-end vote so they can act again.
    partner_slot["ended_turn"] = False
    if was_ready:
        partner_slot["carry_reopened"] = True
    # Waiting to be carried is a silent flag. The partner sees "carry X to bed"
    # when they stand on the same tile; it is not announced in the log or toast.
    state["current_player"] = partner
    from autopass import mark_turn_started
    mark_turn_started(state)
    msg = f"{display_name(player)} passes the turn to {display_name(partner)}."
    log_append(state, msg, player)
    import eventlog
    eventlog.add(
        state, "pass_turn", player,
        {"waiting_to_be_carried": True if waiting else None, "note": (note_text or None)},
        rules=rules,
    )
    return True, msg



# --- actions -----------------------------------------------------------------

def _neighbor_plots(row: int, col: int):
    for dr, dc in ((-1, 0), (0, 1), (1, 0), (0, -1)):
        rr, cc = int(row) + dr, int(col) + dc
        if in_bounds(rr, cc):
            yield rr, cc


def _gold_tool_splash_till(state: dict, crops: dict, row: int, col: int, player: str | None) -> str:
    from inventory import TOOL_HOE
    from mine import tool_tier
    if not player or tool_tier(state, TOOL_HOE, player=player) != "gold":
        return ""
    for rr, cc in _neighbor_plots(row, col):
        tile = get_tile(state, rr, cc)
        if tile.get("type") == "cabin":
            continue
        crop = tile.get("crop")
        if crop and crop.get("stage") != "withered":
            continue
        if tile.get("tilled") and not (crop and crop.get("stage") == "withered"):
            continue
        if crop and crop.get("stage") == "withered":
            tile["crop"] = None
        tile["tilled"] = True
        reset_till_hold(tile)
        return f", and the gold hoe also tills {position_name(rr, cc)}."
    return ""


def _gold_tool_splash_water(state: dict, crops: dict, row: int, col: int, player: str | None) -> str:
    from inventory import TOOL_CAN
    from mine import tool_tier
    if not player or tool_tier(state, TOOL_CAN, player=player) != "gold":
        return ""
    for rr, cc in _neighbor_plots(row, col):
        tile = get_tile(state, rr, cc)
        if tile.get("type") == "cabin":
            continue
        if tile.get("watered"):
            continue
        crop = tile.get("crop")
        info = crop_info(crops, crop["kind"]) if crop and crop.get("kind") else {}
        if crop and crop_is_dormant(crop, info, state.get("season")):
            continue
        tile["watered"] = True
        if not tile_is_living_plant(tile):
            reset_till_hold(tile)
        return f", and the gold can also waters {position_name(rr, cc)}."
    return ""


def till(state: dict, crops: dict, row, col, player: str | None = None) -> tuple[bool, str]:
    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "till")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    if tile["type"] == "cabin":
        return False, f"That's the cabin ({here}). You can't till the porch."
    crop = tile.get("crop")
    if crop and crop.get("stage") != "withered":
        info = crop_info(crops, crop.get("kind")) or {}
        if crop_is_dormant(crop, info, state.get("season")):
            return False, (
                f"A dormant {crop['kind']} is still living at {here}. "
                "You can't till the bed while it rests."
            )
        return False, f"A {crop['kind']} is growing at {here}. Harvest or wait before tilling."
    cleared = ""
    if crop and crop.get("stage") == "withered":
        tile["crop"] = None
        cleared = f" {who(player, 'clear', 'clears')} the withered plant."
    if tile.get("tilled") and not cleared:
        return False, f"{here[0].upper() + here[1:]} is already tilled."
    if player:
        from inventory import pack_has, TOOL_HOE, sync_inventory_view, item_name, item_label, indefinite
        from gear import player_has_tool
        if not player_has_tool(state, player, TOOL_HOE):
            return False, (
                f"{display_name(player)} needs {indefinite(item_label(TOOL_HOE, state=state))} in their hands or backpack to till. "
                "Take one from the cabin chest."
            )
    tile["tilled"] = True
    reset_till_hold(tile)
    msg = f"{who(player, 'till', 'tills')} the soil at {here}.{cleared}"
    extra = _gold_tool_splash_till(state, crops, r, c, player)
    if extra:
        msg = msg.rstrip(".") + extra
    log_append(state, msg, player)
    return True, msg


def clear_runner_links_to(state: dict, row: int, col: int) -> None:
    """Drop runner_from pointers that name this tile, once the plant here is gone."""
    from sprites import parse_runner_from

    target = (int(row), int(col))
    for _r, _c, tile in iter_tiles(state):
        crop = tile.get("crop")
        if not crop:
            continue
        if parse_runner_from(crop) == target:
            crop.pop("runner_from", None)


def unearth_energy_cost(
    state: dict,
    player: str | None,
    rules: dict | None = None,
    row: int | None = None,
    col: int | None = None,
) -> int:
    """Farm unearth is 5 energy; hills stumps and mushroom logs cost 20.

    A forged shovel scales both down with its tier (see mine.tool_scaled_cost).
    """
    from hills import player_area, AREA_HILLS, get_hills_tile, can_unearth_hills_tile
    from inventory import TOOL_SHOVEL
    from mine import tool_scaled_cost

    rules = rules or load_rules()
    base = energy_cost("unearth", rules)
    if player and player_area(state, player) == AREA_HILLS:
        if row is None or col is None:
            row, col = player_where(state, player)
        tile = get_hills_tile(state, int(row), int(col))
        if can_unearth_hills_tile(tile):
            cost = energy_cost("unearth_stump", rules)
            base = cost if cost > 0 else 20
    return tool_scaled_cost(state, player, TOOL_SHOVEL, base, rules)


def unearth(
    state: dict,
    crops: dict,
    row,
    col,
    player: str | None = None,
    rules: dict | None = None,
) -> tuple[bool, str]:
    """Dig up a farm plant, or a hills stump or mushroom log."""
    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    if player:
        from hills import player_area, AREA_HILLS, AREA_MINE

        area = player_area(state, player)
        if area == AREA_HILLS:
            from hills import unearth_hills

            return unearth_hills(state, player, rules, r, c)
        if area == AREA_MINE:
            return False, "There's nothing to unearth here in the mine."
    refused = farm_action_refused(state, player, "unearth")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    if tile["type"] == "cabin":
        return False, f"That's the cabin ({here}). You can't unearth the porch."
    crop = tile.get("crop")
    if not crop or not crop.get("kind"):
        return False, f"Nothing to unearth at {here}. The soil is already empty."
    kind = crop.get("kind")
    name = crop_name(kind, crop_info(crops, kind))
    if player:
        from inventory import pack_has, TOOL_SHOVEL
        from gear import player_has_tool

        if not player_has_tool(state, player, TOOL_SHOVEL):
            return False, (
                f"{display_name(player)} needs a shovel in their hands or backpack to unearth a plant. "
                "Take one from the cabin chest."
            )
    clear_runner_links_to(state, r, c)
    tile["crop"] = None
    tile["weed"] = None
    tile["weedy"] = False
    tile["weedy_ticks"] = 0
    tile["fertilizer"] = None
    tile["tilled"] = False
    clear_till_hold(tile)
    msg = (
        f"{who(player, 'unearth', 'unearths')} the {name} at {here}, "
        "returning the ground to plain soil."
    )
    log_append(state, msg, player)
    return True, msg


def plant(state: dict, crops: dict, row, col, kind, player: str | None = None) -> tuple[bool, str]:
    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    from inventory import normalize_item
    raw = str(kind)
    kind = normalize_kind(normalize_item(raw) or raw)
    info = crop_info(crops, kind)
    if not info:
        known = ", ".join(crops.get("crops", {}))
        return False, f"Unknown crop {kind!r}. The shop sells: {known}."
    refused = farm_action_refused(state, player, "plant")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    if tile["type"] == "cabin":
        return False, f"That's the cabin ({here}). You can't plant there."
    if not tile.get("tilled"):
        return False, f"{here[0].upper() + here[1:]} isn't tilled yet. Till it first."
    crop = tile.get("crop")
    if crop and crop.get("stage") == "withered":
        return False, f"A withered plant is still at {here}. Till or harvest to clear it first."
    if crop:
        return False, f"Something is already growing at {here}."
    if state["season"] not in info["seasons"]:
        when = ", ".join(info["seasons"])
        name = crop_name(kind, info)
        return False, f"{name[0].upper() + name[1:]} only grows in {when}. It is {state['season']}."
    seed_key = stock_key(kind, info)
    name = crop_name(kind, info)
    seeds = stock_label(kind, info, 2)
    from inventory import pack_has, take_available, sync_inventory_view
    have = int(state["inventory"].get(seed_key, 0) or 0)
    if player and not pack_has(state, player, seed_key):
        return False, (
            f"No {seeds} in the backpack. Take some from the cabin chest, "
            "or buy them at the shop."
        )
    if not player and have < 1:
        return False, f"You have no {seeds}. Buy some at the shop."
    taken = take_available(state, seed_key, 1, player, pack_only=bool(player))
    if taken < 1:
        return False, f"You have no {seeds}. Buy some at the shop."
    tile["crop"] = {
        "kind": kind,
        "planted_day": int(state["day"]),
        "days_grown": 0,
        "stage": initial_stage(info),
        "dry_days": 0,
        "growth": 0,
        "health": 100,
    }
    clear_till_hold(tile)
    planted = stock_label(kind, info, 1)
    msg = f"{who(player, 'plant', 'plants')} {a_or_an(planted)} {planted} at {here}."
    from xp import grant_xp, farming_xp

    grant_xp(state, player, "farming", farming_xp("plant", load_rules()))
    log_append(state, msg, player)
    return True, msg


def water(state: dict, crops: dict, row, col, player: str | None = None) -> tuple[bool, str]:
    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "water")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    if tile["type"] == "cabin":
        return False, f"That's the cabin ({here}). The porch doesn't need watering."
    crop = tile.get("crop")
    info = crop_info(crops, crop["kind"]) if crop and crop.get("kind") else {}
    if crop and crop_is_dormant(crop, info, state.get("season")):
        return False, f"The {crop['kind']} at {here} is dormant and doesn't need water."
    if tile.get("watered"):
        return False, f"{here[0].upper() + here[1:]} is already watered today."
    if player:
        from inventory import pack_has, TOOL_CAN, item_label, indefinite
        from gear import player_has_tool
        if not player_has_tool(state, player, TOOL_CAN):
            return False, (
                f"{display_name(player)} needs {indefinite(item_label(TOOL_CAN, state=state))} in their hands or backpack. "
                "Take one from the cabin chest."
            )
    tile["watered"] = True
    if not tile_is_living_plant(tile):
        reset_till_hold(tile)
    if crop and crop.get("stage") != "withered":
        msg = f"{who(player, 'water', 'waters')} the {crop['kind']} at {here}."
    else:
        msg = f"{who(player, 'water', 'waters')} the soil at {here}."
    extra = _gold_tool_splash_water(state, crops, r, c, player)
    if extra:
        msg = msg.rstrip(".") + extra
    log_append(state, msg, player)
    return True, msg



# Hidden growth / health and whole-item yields (see docs/granular-growth.md).
MIN_HARVEST_GROWTH = {
    "strawberry": 70,
    "everbearing": 70,
    "kabocha": 60,
    "turnip": 70,
    "carrot": 75,
}
YIELD_RANGE = {
    "strawberry": (1, 3),
    "everbearing": (1, 3),
    "kabocha": (1, 2),
    "turnip": (1, 2),
    "carrot": (1, 2),
}


def min_harvest_growth(kind: str, crops: dict | None = None) -> int:
    info = crop_info(crops or {}, kind) if crops else None
    if info is None:
        try:
            info = crop_info(load_crops(), kind)
        except Exception:
            info = None
    if info and info.get("min_harvest_growth") is not None:
        try:
            return int(info["min_harvest_growth"])
        except (TypeError, ValueError):
            pass
    return int(MIN_HARVEST_GROWTH.get(kind, 70))


def yield_range_for(kind: str, crops: dict | None = None) -> tuple[int, int]:
    info = crop_info(crops or {}, kind) if crops else None
    if info is None:
        try:
            info = crop_info(load_crops(), kind)
        except Exception:
            info = None
    raw = (info or {}).get("yield_range") if info else None
    if raw and not isinstance(raw, (str, bytes)):
        try:
            seq = list(raw)
            lo, hi = int(seq[0]), int(seq[1] if len(seq) > 1 else seq[0])
            return max(1, lo), max(1, hi)
        except (TypeError, ValueError, IndexError):
            pass
    lo, hi = YIELD_RANGE.get(kind, (1, 2))
    return max(1, int(lo)), max(1, int(hi))


def crop_can_be_harvested(crop: dict, info: dict | None, state: dict, crops: dict | None = None) -> bool:
    if not crop or crop.get("stage") in {None, "withered"}:
        return False
    if crop.get("stage") == "frost_bitten":
        return True
    if crop_is_dormant(crop, info, state.get("season")) and crop.get("stage") != "mature":
        return False
    if info and is_perennial(info) and not crop_can_fruit(crop, info, state, crops):
        return False
    ensure_crop_vitals(crop, info)
    growth = int(crop.get("growth") or 0)
    return growth >= min_harvest_growth(crop.get("kind") or "")


def _quality(growth: int, health: int, bonus: float = 0.0) -> float:
    """Yield quality: growth x health (0..1), plus any fertilizer bonus.

    The bonus is allowed to lift quality above 1.0, so a bag still helps a
    healthy, fully ripe plant (a perfect crop is no longer the ceiling).
    """
    q = (max(0, min(100, growth)) / 100.0) * (max(0, min(100, health)) / 100.0)
    return max(0.0, min(1.5, q + bonus))


def yield_roll(
    kind: str,
    growth: int,
    health: int,
    day: int,
    row: int,
    col: int,
    harvest_index: int = 0,
    bonus: float = 0.0,
) -> int:
    """Deterministic weighted roll. Always at least 1 if called for a legal harvest."""
    lo, hi = yield_range_for(kind)
    if hi <= lo:
        return lo
    q = _quality(growth, health, bonus)
    r = weed_hash(int(day), int(row), int(col), salt=7000 + int(harvest_index)) % 100
    if lo == 2 and hi == 3:
        p3 = 10 + 70 * (q ** 1.5)
        return 3 if r < p3 else 2
    if hi == 3:
        p3 = 5 + 75 * (q ** 1.5)
        p2 = p3 + (20 + 40 * q)
        if r < p3:
            return 3
        if r < min(100, p2):
            return 2
        return 1
    # 1–2 range
    p2 = 15 + 70 * q
    return 2 if r < p2 else 1


def fertilizer_on_tile(tile: dict | None, state: dict, crops: dict | None = None) -> dict | None:
    """Return the bag on this plot if it still counts for the current season."""
    fert = tile.get("fertilizer") if isinstance(tile, dict) else None
    if not isinstance(fert, dict) or not fert.get("kind"):
        return None
    season = state.get("season")
    year = year_for_day(int(state.get("day") or 1), crops)
    if fert.get("season") == season and int(fert.get("year") or 0) == int(year):
        return fert
    return None


def fertilizer_phrase(tile: dict | None, state: dict, crops: dict | None = None) -> str:
    fert = fertilizer_on_tile(tile, state, crops)
    if not fert:
        return ""
    kind = fert.get("kind")
    if kind == "general":
        return " The soil is fertilized (general)."
    if kind == "yield":
        return " The soil is fed with yield-boost fertilizer."
    if kind == "growth":
        return " The soil is fed with growth-boost fertilizer."
    return " The soil is fertilized."


def clear_expired_fertilizer(state: dict, crops: dict | None = None) -> None:
    for _r, _c, tile in iter_tiles(state):
        fert = tile.get("fertilizer")
        if not fert:
            continue
        if not fertilizer_on_tile(tile, state, crops):
            tile["fertilizer"] = None



def herbicide_on_tile(tile: dict | None, state: dict, crops: dict | None = None) -> dict | None:
    """Return the herbicide on this plot if it still counts for the current season."""
    raw = tile.get("herbicide") if isinstance(tile, dict) else None
    if not isinstance(raw, dict):
        if raw:
            raw = {"season": state.get("season"), "year": year_for_day(int(state.get("day") or 1), crops)}
        else:
            return None
    season = state.get("season")
    year = year_for_day(int(state.get("day") or 1), crops)
    if raw.get("season") == season and int(raw.get("year") or 0) == int(year):
        return raw
    return None


def herbicide_phrase(tile: dict | None, state: dict, crops: dict | None = None) -> str:
    if not herbicide_on_tile(tile, state, crops):
        return ""
    return " The soil is treated with herbicide (no weeds this season)."


def clear_expired_herbicide(state: dict, crops: dict | None = None) -> None:
    for _r, _c, tile in iter_tiles(state):
        if tile.get("herbicide") and not herbicide_on_tile(tile, state, crops):
            tile["herbicide"] = None


def apply_herbicide(
    state: dict,
    crops: dict,
    row,
    col,
    player: str | None = None,
    rules: dict | None = None,
) -> tuple[bool, str]:
    """Treat a soil plot. One bag per plot per season; the bag must be in the pack."""
    from inventory import HERBICIDE, pack_has, take_available, item_name

    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "herbicide")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    if tile["type"] != "soil":
        return False, f"You can only apply herbicide to soil. {here} is {tile['type']}."
    if herbicide_on_tile(tile, state, crops):
        return False, (
            f"The plot at {here} is already treated with herbicide this "
            f"{state.get('season') or 'season'}."
        )
    if player and not pack_has(state, player, HERBICIDE, 1, rules):
        return False, f"You need {item_name(HERBICIDE, 1, crops, rules, state=state)} in your backpack."
    taken = take_available(state, HERBICIDE, 1, player, pack_only=bool(player), rules=rules)
    if taken < 1:
        return False, f"You need {item_name(HERBICIDE, 1, crops, rules, state=state)} in your backpack."
    tile["herbicide"] = {
        "season": state.get("season"),
        "year": year_for_day(int(state.get("day") or 1), crops),
    }
    msg = f"{who(player, 'treat', 'treats')} the plot at {here} with herbicide."
    log_append(state, msg, player)
    return True, msg


def fertilizer_bonus(tile: dict) -> float:
    fert = tile.get("fertilizer") if isinstance(tile, dict) else None
    if not isinstance(fert, dict):
        return 0.0
    kind = fert.get("kind")
    if kind == "yield":
        return 0.25
    if kind == "general":
        return 0.10
    return 0.0


def growth_step_for(info: dict, crop: dict, weedy: bool = False, tile: dict | None = None) -> float:
    cycle = crop_cycle_days(info, crop) or 1
    step = 100.0 / cycle
    if weedy:
        step *= 0.5
    fert = (tile or {}).get("fertilizer") if tile else None
    if isinstance(fert, dict) and fert.get("kind") == "growth":
        step *= 1.5
    return step


def ensure_crop_vitals(crop: dict, info: dict | None = None, *, establishing: bool = False) -> None:
    if crop.get("health") is None:
        crop["health"] = 100
    growth = crop.get("growth")
    grown = int(crop.get("days_grown") or 0)
    # Mature plants (including test fixtures and pre-vitals saves) are fully grown.
    # A days_grown fixture with growth still 0 (or missing) is inferred from the cycle.
    missing = growth is None or (
        float(growth or 0) == 0
        and grown > 0
        and crop.get("stage") not in {None, "seed", "withered"}
        and not establishing
    )
    if missing or (crop.get("stage") == "mature" and float(growth or 0) < 100):
        if establishing and growth is None:
            crop["growth"] = 0
        elif crop.get("stage") == "mature":
            crop["growth"] = 100
        else:
            cycle = crop_cycle_days(info, crop) if info else 0
            crop["growth"] = min(100.0, (100.0 * grown / cycle) if cycle else 0)
    g = float(crop.get("growth") or 0)
    crop["growth"] = 100 if g >= 99.99 else max(0.0, min(100.0, g))
    crop["health"] = int(crop.get("health") or 100)


def migrate_crop_vitals(state: dict, crops: dict | None = None) -> bool:
    """Fill hidden growth/health on living plants. Idempotent."""
    crops = crops or load_crops()
    changed = False
    for r, c, tile in iter_tiles(state):
        crop = tile.get("crop")
        if not crop or crop.get("stage") == "withered":
            continue
        info = crop_info(crops, crop.get("kind"))
        before = (crop.get("growth"), crop.get("health"))
        establishing = bool(
            info
            and is_perennial(info)
            and not crop_can_fruit(crop, info, state, crops)
        )
        ensure_crop_vitals(crop, info, establishing=establishing)
        if (crop.get("growth"), crop.get("health")) != before:
            changed = True
    return changed


def crop_hint(crop: dict, tile: dict, state: dict, info: dict | None = None) -> str:
    """Gentle look-text hints. Never print growth or health numbers."""
    if not crop:
        return ""
    stage = crop.get("stage")
    if stage == "withered":
        return ""
    if stage == "dormant" or (info and crop_is_dormant(crop, info, state.get("season")) and stage != "mature"):
        return ""
    growth = int(crop.get("growth") if crop.get("growth") is not None else (100 if stage == "mature" else 0))
    health = int(crop.get("health") if crop.get("health") is not None else 100)
    watered = bool(tile.get("watered"))
    weedy = bool(tile.get("weedy"))
    dry = int(crop.get("dry_days") or 0)
    bits = []
    kind = crop.get("kind") or ""
    if growth < 25 and stage not in {"mature"}:
        bits.append("just getting started")
    if not watered and dry >= 2:
        bits.append("is drying out")
    elif not watered:
        bits.append("looks a little thirsty")
    if weedy:
        bits.append("is a little crowded by weeds")
    can_pick = growth >= min_harvest_growth(kind)
    if can_pick and growth >= 100:
        bits.append("looks ready to pick")
    elif can_pick:
        bits.append("could be picked, though it might still put on more")
    if health <= 35:
        bits.append("is struggling")
    elif health >= 85 and watered and not weedy and not can_pick:
        bits.append("is thriving")
    elif 40 <= health < 75 and not any("struggling" in b or "thirsty" in b or "drying" in b for b in bits):
        bits.append("is getting along")
    # Keep to one or two hints.
    # Prefer the most useful: pick window, thirst/weeds, then health.
    unique = []
    for b in bits:
        if b not in unique:
            unique.append(b)
    unique = unique[:2]
    if not unique:
        return ""
    if len(unique) == 1:
        phrase = unique[0]
        if phrase.startswith("is ") or phrase.startswith("looks ") or phrase.startswith("could "):
            return f" It {phrase}."
        return f" It is {phrase}."
    a, b = unique[0], unique[1]
    def form(p):
        if p.startswith("is "):
            return p
        if p.startswith("looks ") or p.startswith("could "):
            return p
        return "is " + p
    return f" It {form(a)} and {form(b)}."


def maybe_wither(crop: dict, tile: dict, info: dict | None, state: dict, here: str, notes: list) -> bool:
    """Rare wither: health 0, long drought at low health, or three off-season evenings."""
    health = int(crop.get("health") or 0)
    dry = int(crop.get("dry_days") or 0)
    off = int(crop.get("off_season_days") or 0)
    kind = crop.get("kind")
    if health <= 0 or (dry >= 6 and health <= 20) or (off >= 3 and not is_perennial(info)):
        crop["stage"] = "withered"
        if off >= 3 and not is_perennial(info):
            notes.append(f"The {kind} at {here} withered in the {state.get('season')} air.")
        elif dry >= 6:
            notes.append(f"The {kind} at {here} withered after a long drought.")
        else:
            notes.append(f"The {kind} at {here} withered.")
        return True
    return False


def harvest(state: dict, crops: dict, row, col, player: str | None = None) -> tuple[bool, str]:
    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "harvest")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    if tile["type"] == "cabin":
        return False, f"That's the cabin ({here}). Nothing to harvest there."
    crop = tile.get("crop")
    if not crop:
        return False, f"Nothing is planted at {here}."
    if crop.get("stage") == "withered":
        tile["crop"] = None
        if tile.get("tilled"):
            reset_till_hold(tile)
        msg = f"{who(player, 'clear', 'clears')} the withered plant at {here}."
        log_append(state, msg, player)
        return True, msg
    kind_peek = crop.get("kind")
    peek_info = crop_info(crops, kind_peek) if kind_peek else {}
    if (
        crop.get("stage") != "mature"
        and crop_is_dormant(crop, peek_info, state.get("season"))
    ):
        return False, f"The {kind_peek} at {here} is dormant and resting until spring."
    kind = crop["kind"]
    info = crop_info(crops, kind) or {}
    ensure_crop_vitals(crop, info)
    if not crop_can_be_harvested(crop, info, state, crops):
        return (
            False,
            f"The {kind} at {here} is still filling out; it isn't ready to pick yet.",
        )
    from inventory import give_or_drop_at_player, store_item, sync_inventory_view, item_name
    growth = int(crop.get("growth") or 0)
    health = int(crop.get("health") or 100)
    harvests = int(crop.get("harvests") or 0)
    yield_n = yield_roll(
        kind, growth, health, int(state.get("day") or 1), r, c, harvests,
        bonus=fertilizer_bonus(tile),
    )
    packed, dropped, phrase = (0, 0, "")
    if player:
        packed, dropped, phrase = give_or_drop_at_player(state, player, kind, yield_n)
    else:
        leftover = store_item(state, kind, yield_n, player, prefer="chest")
        if leftover:
            return False, "There is no room for the harvest."

    def _with_overflow(base: str) -> str:
        if not dropped or not phrase:
            return base
        extra = phrase if str(phrase).endswith(".") else f"{phrase}."
        return f"{base} {extra}"

    # Every successful harvest earns farming XP: annual, regrowing, perennial, frost-bitten.
    from xp import grant_xp, farming_xp

    grant_xp(state, player, "farming", farming_xp("harvest", load_rules()))

    if crop.get("stage") == "frost_bitten":
        noun = crop_name_plural(kind, info, yield_n)
        # Whole-plant (single-harvest) crops are pulled up, so the plot
        # clears the same way a normal harvest of that crop does.
        if regrow_days(info) > 0 or is_perennial(info):
            crop["stage"] = "withered"
            msg = _with_overflow(
                f"{who(player, 'harvest', 'harvests')} {yield_n} frost-bitten {noun} at {here}. "
                "The plant is spent and will need to be cleared."
            )
        else:
            tile["crop"] = None
            reset_till_hold(tile)
            msg = _with_overflow(
                f"{who(player, 'harvest', 'harvests')} {yield_n} frost-bitten {noun} at {here}."
            )
        log_append(state, msg, player)
        return True, msg
    if regrow_days(info) > 0 or is_perennial(info):
        crop["harvests"] = int(crop.get("harvests") or 0) + 1
        crop["days_grown"] = 0
        crop["growth"] = 0
        crop["days_grown"] = 0
        crop["health"] = max(1, int(crop.get("health") or 100) - 5)
        noun = crop_name_plural(kind, info, yield_n)
        if is_perennial(info) and state.get("season") not in (info.get("seasons") or []):
            crop["stage"] = "dormant"
            msg = _with_overflow(
                f"{who(player, 'harvest', 'harvests')} {yield_n} {noun} at {here}. "
                "It will rest until spring."
            )
        else:
            crop["stage"] = "regrowing"
            again = regrow_days(info) or grow_days(info)
            msg = _with_overflow(
                f"{who(player, 'harvest', 'harvests')} {yield_n} {noun} at {here}. "
                f"It will fruit again in {again} watered day(s) if it is still in season."
            )
        log_append(state, msg, player)
        return True, msg
    tile["crop"] = None
    # The bed stays tilled; today's water remains. Till-hold starts (or resets if watered).
    reset_till_hold(tile)
    noun = crop_name_plural(kind, info, yield_n)
    msg = _with_overflow(f"{who(player, 'harvest', 'harvests')} {yield_n} {noun} at {here}.")
    log_append(state, msg, player)
    return True, msg


def _parse_count(n) -> tuple[int | None, str | None]:
    try:
        count = int(n)
    except (TypeError, ValueError):
        return None, "How many? Use a whole number, like: buy kabocha 2"
    if count < 1:
        return None, "Choose a count of at least 1."
    return count, None


def fertilize(
    state: dict,
    crops: dict,
    row,
    col,
    kind=None,
    player: str | None = None,
    rules: dict | None = None,
) -> tuple[bool, str]:
    """Feed a soil plot. One bag per plot per season; the bag must be in the pack."""
    from inventory import (
        FERTILIZERS,
        fertilizer_item_for_kind,
        fertilizer_info,
        pack_has,
        pack_of,
        take_available,
        item_name,
        is_fertilizer,
    )
    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "fertilize")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    if tile["type"] != "soil":
        return False, f"You can only fertilize soil. {position_name(r, c)} is {tile['type']}."
    existing = fertilizer_on_tile(tile, state, crops)
    if existing:
        return False, (
            f"The plot at {position_name(r, c)} is already fertilized this "
            f"{state.get('season') or 'season'}."
        )
    item = fertilizer_item_for_kind(kind) if kind else None
    if kind and not item:
        return False, (
            "Unknown fertilizer. Use general, yield, or growth "
            "(or the bag's full name)."
        )
    if not item:
        # Pick the bag in the pack (or chest when no player, for tests).
        found = []
        if player:
            for slot in pack_of(state, player, rules):
                if slot and is_fertilizer(slot.get("item")) and slot["item"] not in found:
                    found.append(slot["item"])
        else:
            from inventory import chest_of
            for slot in chest_of(state, rules):
                if slot and is_fertilizer(slot.get("item")) and slot["item"] not in found:
                    found.append(slot["item"])
        if not found:
            return False, "You need a bag of fertilizer in your backpack."
        if len(found) > 1:
            names = ", ".join(FERTILIZERS[i]["name"] for i in found)
            return False, f"Which bag? You are carrying {names}. Try: fertilize general."
        item = found[0]
    if player and not pack_has(state, player, item, 1, rules):
        return False, f"You need {item_name(item, 1, crops, rules, state=state)} in your backpack."
    taken = take_available(state, item, 1, player, pack_only=bool(player), rules=rules)
    if taken < 1:
        return False, f"You need {item_name(item, 1, crops, rules, state=state)} in your backpack."
    info = fertilizer_info(item, rules) or FERTILIZERS[item]
    bag_kind = info["kind"]
    tile["fertilizer"] = {
        "kind": bag_kind,
        "season": state.get("season"),
        "year": year_for_day(int(state.get("day") or 1), crops),
    }
    crop = tile.get("crop")
    if bag_kind == "general" and crop and crop.get("stage") not in {None, "withered", "frost_bitten"}:
        ensure_crop_vitals(crop, crop_info(crops, crop.get("kind")))
        crop["health"] = min(100, int(crop.get("health") or 100) + 10)
    here = position_name(r, c)
    if bag_kind == "general":
        fed = "general fertilizer"
    elif bag_kind == "yield":
        fed = "yield-boost fertilizer"
    else:
        fed = "growth-boost fertilizer"
    msg = f"{who(player, 'fertilize', 'fertilizes')} the plot at {here} with {fed}."
    log_append(state, msg, player)
    return True, msg



def _player_at_honour_store(state: dict, player: str | None) -> bool:
    from town import is_player_at_store
    return is_player_at_store(state, player)


def _honour_store_too_far() -> str:
    from town import store_too_far_message
    return store_too_far_message()


def _honour_buy_msg(player: str | None, label: str, price: int, where: str, gold_left: int) -> str:
    from town import honour_purchase_message
    return honour_purchase_message(player, label, price, where, gold_left)


def buy(state: dict, crops: dict, kind, n, player: str | None = None) -> tuple[bool, str]:
    from inventory import (
        store_item,
        pack_space_for,
        item_name as inv_item_name,
        fertilizer_item_for_kind,
        fertilizer_info,
        FERTILIZERS,
        FERTILIZER_SHOP_SEASONS,
        is_fertilizer,
        normalize_item,
        TOOL_PICKAXE,
    )
    raw_kind = kind
    picked = normalize_item(str(kind)) or ""
    if picked == TOOL_PICKAXE:
        from mine import pickaxe_unlocked, pickaxe_in_world, pickaxe_price
        if not pickaxe_unlocked(state):
            return False, (
                "The shop will sell a pickaxe once someone finds the mine entrance in the hills."
            )
        from mine import pickaxe_count
        have_axes = pickaxe_count(state, load_rules())
        if have_axes >= 2:
            return False, "There are already two pickaxes on the farm."
        count, err = _parse_count(n)
        if err:
            return False, err
        if count != 1:
            return False, "The shop sells one pickaxe at a time."
        if have_axes + count > 2:
            return False, "There are already two pickaxes on the farm."
        price = pickaxe_price()
        gold = int(state["gold"])
        if gold < price:
            return False, f"Not enough gold. A pickaxe costs {price}G; you have {gold}G."
        if player and not _player_at_honour_store(state, player):
            return False, _honour_store_too_far()
        state["gold"] = gold - price
        prefer = "pack" if player and pack_space_for(state, player, TOOL_PICKAXE, 1) else "chest"
        store_item(state, TOOL_PICKAXE, 1, player, prefer=prefer if player else "chest")
        where = "the backpack" if prefer == "pack" and player else "the cabin chest"
        msg = _honour_buy_msg(player, "a pickaxe", price, where, state["gold"])
        log_append(state, msg, player)
        return True, msg
    from inventory import tool_shop_items, tool_shop_price, is_tool
    if picked and picked in tool_shop_items(load_rules()):
        count, err = _parse_count(n)
        if err:
            return False, err
        unit = tool_shop_price(picked, load_rules())
        if unit is None:
            return False, "The shop isn't selling that."
        price = int(unit) * count
        gold = int(state["gold"])
        label = inv_item_name(picked, count, crops)
        if gold < price:
            return False, f"Not enough gold. {label} cost {price}G; you have {gold}G."
        if player and not _player_at_honour_store(state, player):
            return False, _honour_store_too_far()
        state["gold"] = gold - price
        prefer = "pack" if player and pack_space_for(state, player, picked, count) else "chest"
        store_item(state, picked, count, player, prefer=prefer if player else "chest")
        where = "the backpack" if prefer == "pack" and player else "the cabin chest"
        msg = _honour_buy_msg(player, label, price, where, state["gold"])
        log_append(state, msg, player)
        return True, msg
    from inventory import (
        is_equipment,
        equipment_info,
        equipment_shop_items,
        sleeping_bag_price,
        SLEEPING_BAG,
        EQUIPMENT,
    )
    equip = normalize_item(str(kind)) or ""
    import kotatsu as _kot
    if equip == _kot.CAT_TREAT:
        count, err = _parse_count(n)
        if err:
            return False, err
        unit = _kot.cfg(load_rules(), "cat_treat_price")
        price = int(unit) * count
        gold = int(state["gold"])
        label = inv_item_name(equip, count, crops)
        if gold < price:
            return False, f"Not enough gold. {label} cost {price}G; you have {gold}G."
        if player and not _player_at_honour_store(state, player):
            return False, _honour_store_too_far()
        state["gold"] = gold - price
        prefer = "pack" if player and pack_space_for(state, player, equip, count) else "chest"
        store_item(state, equip, count, player, prefer=prefer if player else "chest")
        where = "the backpack" if prefer == "pack" and player else "the cabin chest"
        msg = _honour_buy_msg(player, label, price, where, state["gold"])
        log_append(state, msg, player)
        return True, msg
    if equip and is_equipment(equip):
        count, err = _parse_count(n)
        if err:
            return False, err
        info = equipment_info(equip, load_rules()) or EQUIPMENT.get(equip) or {}
        unit = sleeping_bag_price(load_rules()) if equip == SLEEPING_BAG else int(info.get("price") or 0)
        price = int(unit) * count
        gold = int(state["gold"])
        label = inv_item_name(equip, count, crops)
        if gold < price:
            return False, f"Not enough gold. {label} cost {price}G; you have {gold}G."
        if player and not _player_at_honour_store(state, player):
            return False, _honour_store_too_far()
        state["gold"] = gold - price
        prefer = "pack" if player and pack_space_for(state, player, equip, count) else "chest"
        store_item(state, equip, count, player, prefer=prefer if player else "chest")
        where = "the backpack" if prefer == "pack" and player else "the cabin chest"
        msg = _honour_buy_msg(player, label, price, where, state["gold"])
        log_append(state, msg, player)
        return True, msg
    fert_item = fertilizer_item_for_kind(str(kind))
    if fert_item:
        season = state.get("season") or "this season"
        if season not in FERTILIZER_SHOP_SEASONS:
            known = ", ".join(shop_listing(crops, season, state=state)) or "nothing right now"
            return False, (
                f"The shop isn't selling fertilizer this {season}. It sells: {known}."
            )
        count, err = _parse_count(n)
        if err:
            return False, err
        info = fertilizer_info(fert_item) or FERTILIZERS[fert_item]
        price = int(info["price"]) * count
        gold = int(state["gold"])
        label = inv_item_name(fert_item, count, crops)
        if gold < price:
            return (
                False,
                f"Not enough gold. {label} cost {price}G; you have {gold}G.",
            )
        if player and not _player_at_honour_store(state, player):
            return False, _honour_store_too_far()
        state["gold"] = gold - price
        prefer = "pack" if player and pack_space_for(state, player, fert_item, count) else "chest"
        store_item(state, fert_item, count, player, prefer=prefer if player else "chest")
        where = "the backpack" if prefer == "pack" and player else "the cabin chest"
        msg = _honour_buy_msg(player, label, price, where, state["gold"])
        log_append(state, msg, player)
        return True, msg
    from inventory import (
        is_staple, staple_info, STAPLES, normalize_item as _norm_item,
        HERBICIDE, herbicide_info, HERBICIDES, is_herbicide, FERTILIZER_SHOP_SEASONS,
        pack_space_for, store_item, item_name as inv_item_name,
    )
    herb_guess = _norm_item(str(kind)) or ""
    if is_herbicide(herb_guess) or str(kind).strip().lower() in {"herbicide", "herbicide bag", "bag of herbicide"}:
        season = state.get("season") or "this season"
        if season not in FERTILIZER_SHOP_SEASONS:
            known = ", ".join(shop_listing(crops, season, state=state)) or "nothing right now"
            return False, (
                f"The shop isn't selling herbicide this {season}. It sells: {known}."
            )
        count, err = _parse_count(n)
        if err:
            return False, err
        info = herbicide_info(HERBICIDE) or HERBICIDES[HERBICIDE]
        price = int(info["price"]) * count
        gold = int(state["gold"])
        label = inv_item_name(HERBICIDE, count, crops)
        if gold < price:
            return False, f"Not enough gold. {label} cost {price}G; you have {gold}G."
        if player and not _player_at_honour_store(state, player):
            return False, _honour_store_too_far()
        state["gold"] = gold - price
        prefer = "pack" if player and pack_space_for(state, player, HERBICIDE, count) else "chest"
        store_item(state, HERBICIDE, count, player, prefer=prefer if player else "chest")
        where = "the backpack" if prefer == "pack" and player else "the cabin chest"
        msg = _honour_buy_msg(player, label, price, where, state["gold"])
        log_append(state, msg, player)
        return True, msg
    staple = _norm_item(str(kind)) if not fert_item else None
    if staple and is_staple(staple):
        from inventory import staple_is_sold, item_label as _staple_label
        if not staple_is_sold(staple, load_rules(), state.get("season")):
            known = ", ".join(shop_listing(crops, state.get("season"), state=state)) or "nothing right now"
            label = _staple_label(staple, crops) if staple else str(kind)
            return False, f"The shop isn't selling {label}. It sells: {known}."
        count, err = _parse_count(n)
        if err:
            return False, err
        info = staple_info(staple, load_rules()) or STAPLES[staple]
        price = int(info["price"]) * count
        gold = int(state["gold"])
        label = inv_item_name(staple, count, crops)
        if gold < price:
            return (
                False,
                f"Not enough gold. {label} cost {price}G; you have {gold}G.",
            )
        if player and not _player_at_honour_store(state, player):
            return False, _honour_store_too_far()
        state["gold"] = gold - price
        prefer = "pack" if player and pack_space_for(state, player, staple, count) else "chest"
        store_item(state, staple, count, player, prefer=prefer if player else "chest")
        where = "the backpack" if prefer == "pack" and player else "the cabin chest"
        msg = _honour_buy_msg(player, label, price, where, state["gold"])
        log_append(state, msg, player)
        return True, msg
    from inventory import material_shop_items, shop_wood_price
    material = normalize_item(str(kind)) or ""
    if material and material in material_shop_items(load_rules()):
        count, err = _parse_count(n)
        if err:
            return False, err
        unit = shop_wood_price(load_rules())
        price = int(unit) * count
        gold = int(state["gold"])
        label = inv_item_name(material, count, crops)
        if gold < price:
            return False, f"Not enough gold. {label} cost {price}G; you have {gold}G."
        if player and not _player_at_honour_store(state, player):
            return False, _honour_store_too_far()
        state["gold"] = gold - price
        prefer = "pack" if player and pack_space_for(state, player, material, count) else "chest"
        store_item(state, material, count, player, prefer=prefer if player else "chest")
        where = "the backpack" if prefer == "pack" and player else "the cabin chest"
        msg = _honour_buy_msg(player, label, price, where, state["gold"])
        log_append(state, msg, player)
        return True, msg
    kind = normalize_kind(str(kind))
    info = crop_info(crops, kind)
    if not info:
        known = ", ".join(shop_listing(crops, state.get("season"), state=state)) or "nothing right now"
        return False, f"Unknown item {kind!r}. The shop sells: {known}."
    if not crop_in_shop(info):
        known = ", ".join(shop_listing(crops, state.get("season"), state=state)) or "nothing right now"
        return False, f"The shop isn't selling {shop_name(kind, info)} yet. It sells: {known}."
    if not crop_in_season(info, state.get("season"), day=state.get("day"), crops=crops):
        season = state.get("season") or "this season"
        known = ", ".join(shop_listing(crops, season, state=state)) or "nothing right now"
        return False, f"The shop isn't selling {shop_name(kind, info)} this {season}. It sells: {known}."
    count, err = _parse_count(n)
    if err:
        return False, err
    price = int(info["seed_price"]) * count
    gold = int(state["gold"])
    label = stock_label(kind, info, count)
    if gold < price:
        return (
            False,
            f"Not enough gold. {count} {label} cost {price}G; you have {gold}G.",
        )
    if player and not _player_at_honour_store(state, player):
        return False, _honour_store_too_far()
    state["gold"] = gold - price
    seed_key = stock_key(kind, info)
    from inventory import store_item, pack_space_for, item_name as inv_item_name
    prefer = "pack" if player and pack_space_for(state, player, seed_key, count) else "chest"
    if player and prefer == "pack" and not pack_space_for(state, player, seed_key, count):
        prefer = "chest"
    store_item(state, seed_key, count, player, prefer=prefer if player else "chest")
    where = "the backpack" if prefer == "pack" and player else "the cabin chest"
    msg = _honour_buy_msg(player, f"{count} {label}", price, where, state["gold"])
    log_append(state, msg, player)
    return True, msg


def sell(state: dict, crops: dict, kind, n, player: str | None = None, rules: dict | None = None) -> tuple[bool, str]:
    """Put sellable goods in the market stall. They sell when the day ends.

    Calls with no player cash out immediately from the chest (test / unattended path).
    """
    from town import deposit_in_stall, cash_out_item
    if not player:
        return cash_out_item(state, crops, kind, n, rules)
    return deposit_in_stall(state, crops, kind, n, player, rules)



def weed_rules(rules: dict | None = None) -> dict:
    rules = rules or load_rules()
    data = dict(rules.get("weeds") or {})
    data.setdefault("min_new_per_day", 1)
    data.setdefault("max_new_per_day", 2)
    data.setdefault("eligible", "tilled_or_planted")
    return data


def weed_hash(day: int, row: int, col: int, salt: int = 0) -> int:
    """Stable, seedless mix of day and plot. No RNG state is used."""
    n = (
        (int(day) * 73856093)
        ^ (int(row) * 19349663)
        ^ (int(col) * 83492791)
        ^ (int(salt) * 1664525)
        ^ 0x9E3779B9
    ) & 0xFFFFFFFF
    n = ((n ^ (n >> 16)) * 0x7FEB352D) & 0xFFFFFFFF
    n = ((n ^ (n >> 15)) * 0x846CA68B) & 0xFFFFFFFF
    return n ^ (n >> 16)


def tile_has_weed(tile: dict) -> bool:
    return bool(tile.get("weed")) or bool(tile.get("weedy"))


def plot_eligible_for_weed(tile: dict, state: dict | None = None, crops: dict | None = None) -> bool:
    if not tile or tile.get("type") != "soil":
        return False
    if tile_has_weed(tile):
        return False
    if state is not None and herbicide_on_tile(tile, state, crops):
        return False
    crop = tile.get("crop")
    planted = bool(crop and crop.get("kind") and crop.get("stage") != "withered")
    return bool(tile.get("tilled")) or planted


def new_weed_count_for_day(day: int, rules: dict | None = None) -> int:
    cfg = weed_rules(rules)
    lo = int(cfg.get("min_new_per_day", 1))
    hi = int(cfg.get("max_new_per_day", 2))
    if hi < lo:
        lo, hi = hi, lo
    if hi <= 0:
        return 0
    lo = max(0, lo)
    span = hi - lo + 1
    return lo + (weed_hash(day, 0, 0, salt=17) % span)


def migrate_weeds_to_dandelions(state: dict) -> bool:
    """LUM-116: existing farm weeds become dandelions. Same stages and plots."""
    changed = False
    for _r, _c, tile in iter_tiles(state):
        if tile.get("type") != "soil":
            continue
        if not tile_has_weed(tile):
            continue
        weed = tile.get("weed")
        if not isinstance(weed, dict):
            tile["weed"] = {"kind": "dandelion", "appeared_day": int(state.get("day") or 1)}
            changed = True
            continue
        if weed.get("kind") != "dandelion":
            weed["kind"] = "dandelion"
            changed = True
    return changed


def sprout_and_age_weeds(state: dict, rules: dict | None = None) -> list[str]:
    """At day turn: age unplucked weeds, then sprout 1–2 new ones deterministically."""
    rules = rules or load_rules()
    notes: list[str] = []
    day = int(state["day"])

    for r, c, tile in iter_tiles(state):
        if tile.get("type") != "soil":
            continue
        weed = tile.get("weed")
        if weed and not tile.get("weedy"):
            appeared = int(weed.get("appeared_day", day))
            if appeared < day:
                tile["weedy"] = True
                tile["weedy_ticks"] = int(tile.get("weedy_ticks") or 0)
                here = position_name(r, c)
                notes.append(
                    f"The dandelion at {here} has grown in; the crop will grow more slowly."
                )

    count = new_weed_count_for_day(day, rules)
    if count <= 0:
        return notes
    eligible = [
        (r, c, tile)
        for r, c, tile in iter_tiles(state)
        if plot_eligible_for_weed(tile, state)
    ]
    eligible.sort(key=lambda item: (weed_hash(day, item[0], item[1]), item[0], item[1]))
    for r, c, tile in eligible[:count]:
        tile["weed"] = {"kind": "dandelion", "appeared_day": day}
        tile.setdefault("weedy", False)
        tile.setdefault("weedy_ticks", 0)
        notes.append(f"A dandelion has sprouted at {position_name(r, c)}.")
    return notes


def _pluck_keep_chance(rules: dict | None = None) -> int:
    cfg = (rules or {}).get("weeds") if isinstance(rules, dict) else None
    try:
        return max(0, min(100, int((cfg or {}).get("pluck_keep_chance", 50))))
    except (TypeError, ValueError):
        return 50


def _dandelion_pluck_yield(state: dict, rolls: int, rules: dict | None = None) -> int:
    """Each dandelion on the plant has a 50% chance to be kept; sometimes the root breaks off."""
    seed = int(state.get("weather_seed") or 0)
    day = int(state.get("day") or 0)
    seq = int(state.get("pluck_seq") or 0)
    chance = _pluck_keep_chance(rules)
    got = 0
    for _ in range(max(0, int(rolls))):
        seq += 1
        if weather_mix(seed, day, salt=0xDADA0000 ^ seq) % 100 < chance:
            got += 1
    state["pluck_seq"] = seq
    return got


def pluck(state: dict, crops: dict, row, col, player: str | None = None, rules: dict | None = None) -> tuple[bool, str]:
    """Pull the dandelion on this plot. Each dandelion has a 50% chance to be kept.

    A young plant rolls once (0 or 1). A grown (weedy) plant rolls twice (0 to 2).
    The weed is cleared either way.
    """
    rules = rules or load_rules()
    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "pluck")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    if tile["type"] == "cabin":
        return False, f"That's the cabin ({here}). There are no dandelions on the porch."
    if not tile_has_weed(tile):
        return False, f"There's no dandelion to pluck at {here}."
    rolls = 2 if tile.get("weedy") else 1
    tile["weed"] = None
    tile["weedy"] = False
    tile["weedy_ticks"] = 0
    n = _dandelion_pluck_yield(state, rolls, rules)
    if n <= 0:
        msg = (
            f"{who(player, 'pluck', 'plucks')} the dandelion at {here}, "
            "but the root breaks off and you get nothing."
        )
        log_append(state, msg, player)
        return True, msg
    from inventory import give_or_drop_at_player, item_name
    packed, dropped, phrase = give_or_drop_at_player(state, player, "dandelion", n, rules)
    noun = item_name("dandelion", n, crops, rules, state=state)
    if phrase.startswith("and "):
        msg = f"{who(player, 'pluck', 'plucks')} {noun} at {here} {phrase}."
    else:
        msg = f"{who(player, 'pluck', 'plucks')} {noun} at {here}. {phrase}"
    log_append(state, msg, player)
    return True, msg



def _apply_season_to_crop(state: dict, crops: dict, crop: dict, row: int, col: int) -> list[str]:
    """Die, go dormant, wake, or wither when the season changes at dawn."""
    notes: list[str] = []
    info = crop_info(crops, crop.get("kind"))
    if not info:
        return notes
    here = position_name(row, col)
    season = state.get("season")
    day = int(state["day"])
    kind = crop["kind"]
    if crop.get("stage") in {"withered", "frost_bitten"}:
        return notes
    if is_perennial(info):
        life = lifespan_seasons(info)
        if life and crop_season_age(crop, day, crops) > life:
            crop["stage"] = "withered"
            years = max(1, (life + 3) // 4)
            words = {1: "year", 2: "two years", 3: "three years", 4: "four years"}
            span = words.get(years, f"{years} years")
            notes.append(f"The {kind} at {here} lived out its {span}.")

            return notes
        growing_seasons = info.get("seasons") or []
        if season not in growing_seasons:
            crop["overwintered"] = True
            if crop.get("stage") != "dormant":
                if crop.get("stage") == "mature":
                    notes.append(
                        f"The {kind} at {here} is going dormant, but a berry is still ready to harvest."
                    )
                else:
                    crop["stage"] = "dormant"
                    notes.append(f"The {kind} at {here} has gone dormant for {season}.")
            return notes
        if crop.get("stage") == "dormant":
            crop["overwintered"] = True
            if crop_can_fruit(crop, info, state, crops) and not crop.get("fruiting_started"):
                crop["days_grown"] = 0
                crop["growth"] = 0
                crop["fruiting_started"] = True
                crop["stage"] = "regrowing"
            else:
                crop["stage"] = stage_for(int(crop.get("days_grown") or 0), info, crop)
                if crop["stage"] == "mature" and not crop_can_fruit(crop, info, state, crops):
                    crop["stage"] = "growing"
            notes.append(f"The {kind} at {here} has woken for {season}.")
        return notes
    if season not in (info.get("seasons") or []):
        if season == "winter" and is_frost_hardy(info):
            crop["off_season_days"] = 0
            return notes
        crop["off_season_days"] = int(crop.get("off_season_days") or 0) + 1
        crop["health"] = max(0, int(crop.get("health") if crop.get("health") is not None else 100) - 20)
        ensure_crop_vitals(crop, info)
        if maybe_wither(crop, get_tile(state, row, col), info, state, here, notes):
            return notes
        notes.append(f"The {kind} at {here} is unhappy in the {season} air.")
    else:
        crop["off_season_days"] = 0
    return notes


def crop_can_send_runner(crop: dict, info: dict, state: dict, crops: dict | None = None) -> bool:
    """Establishing and first-year runner children do not spread yet."""
    if not crop or not info:
        return False
    stage = crop.get("stage")
    if stage in {"withered", "dormant", "frost_bitten", "seed", "seedling"}:
        return False
    if is_perennial(info) and not crop_can_fruit(crop, info, state, crops):
        return False
    if crop.get("runner_from") and not crop.get("overwintered") and not int(crop.get("harvests") or 0):
        return False
    return True


def _apply_runners(state: dict, crops: dict) -> list[str]:
    """Active perennials may send one runner a season into an adjacent tilled empty plot."""
    notes: list[str] = []
    day = int(state["day"])
    season = state.get("season")
    season_i = season_index(day, crops)
    seed = int(state.get("weather_seed") or 0)
    parents = []
    for r, c, tile in iter_tiles(state):
        crop = tile.get("crop")
        if not crop or crop.get("stage") == "withered":
            continue
        info = crop_info(crops, crop.get("kind"))
        if not info or runner_chance_pct(info) <= 0:
            continue
        if crop_is_dormant(crop, info, season):
            continue
        if season not in (info.get("seasons") or []):
            continue
        if int(crop.get("runner_season") if crop.get("runner_season") is not None else -1) == season_i:
            continue
        if not crop_can_send_runner(crop, info, state, crops):
            continue
        parents.append((r, c, crop, info))
    for r, c, crop, info in parents:
        if not runner_roll(day, r, c, seed, runner_chance_pct(info)):
            continue
        dest = _pick_runner_plot(state, r, c, day, seed)
        if not dest:
            continue
        rr, cc = dest
        tile = get_tile(state, rr, cc)
        tile["crop"] = {
            "kind": crop["kind"],
            "planted_day": day,
            "days_grown": 0,
            "stage": initial_stage(info),
            "dry_days": 0,
            "growth": 0,
            "health": 100,
            "runner_from": [r, c],
        }
        crop["runner_season"] = season_i
        notes.append(
            f"A {crop['kind']} runner took root at {position_name(rr, cc)} "
            f"from the plant at {position_name(r, c)}."
        )
    return notes


def _pick_runner_plot(state: dict, row: int, col: int, day: int, seed: int):
    candidates = []
    for dr, dc in ((-1, 0), (0, 1), (1, 0), (0, -1)):
        rr, cc = row + dr, col + dc
        if not in_bounds(rr, cc):
            continue
        tile = get_tile(state, rr, cc)
        if tile.get("type") != "soil" or not tile.get("tilled") or tile.get("crop"):
            continue
        candidates.append((rr, cc))
    if not candidates:
        return None
    n = weed_hash(int(day), int(row), int(col), salt=int(seed) ^ 9091)
    return candidates[n % len(candidates)]


def _apply_evening_growth(state: dict, crops: dict, rules: dict | None = None) -> list[str]:
    notes = []
    for r, c, tile in iter_tiles(state):
        if tile["type"] != "soil":
            continue
        crop = tile.get("crop")
        living = bool(crop and crop.get("stage") != "withered")
        if not living:
            tick_till_hold(state, tile, r, c, notes, rules)
            tile["watered"] = False
            continue
        clear_till_hold(tile)
        here = position_name(r, c)
        kind = crop["kind"]
        info = crop_info(crops, kind)
        establishing = bool(info and is_perennial(info) and not crop_can_fruit(crop, info, state, crops))
        ensure_crop_vitals(crop, info, establishing=establishing)
        if crop.get("stage") == "frost_bitten":
            tile["watered"] = False
            continue
        if crop_is_dormant(crop, info, state.get("season")):
            crop["dry_days"] = 0
            if tile.get("weedy"):
                crop["health"] = max(0, int(crop.get("health") or 100) - 3)
            tile["watered"] = False
            continue
        if tile.get("watered"):
            crop["dry_days"] = 0
            if tile.get("weedy"):
                crop["health"] = max(0, int(crop.get("health") or 100) - 6)
            else:
                crop["health"] = min(100, int(crop.get("health") or 100) + 4)
            # General fertilizer's one-time health bump is applied when the bag is used.
            # Snow (and any rules.weather.no_growth kind) keeps the soil wet but
            # pauses growth, including an establishing perennial's day count.
            if weather_pauses_growth(state.get("weather"), rules):
                tile["watered"] = False
                continue
            can_grow = bool(info) and crop.get("stage") not in {"mature", "frost_bitten"} and not establishing
            if establishing:
                can_grow = False
                if crop.get("stage") not in {"mature", "withered"}:
                    established = int(crop.get("days_established") or 0)
                    if tile.get("weedy"):
                        ticks = int(tile.get("weedy_ticks") or 0)
                        if ticks % 2 == 1:
                            tile["weedy_ticks"] = ticks + 1
                        else:
                            crop["days_established"] = established + 1
                            tile["weedy_ticks"] = ticks + 1
                    else:
                        crop["days_established"] = established + 1
                    leaf_days = min(int(crop.get("days_established") or 0), max(0, grow_days(info) - 1))
                    leaf = stage_for(leaf_days, info, crop)
                    if leaf != "mature":
                        crop["stage"] = leaf
            if can_grow and info:
                step = growth_step_for(info, crop, weedy=bool(tile.get("weedy")), tile=tile)
                if tile.get("weedy"):
                    tile["weedy_ticks"] = int(tile.get("weedy_ticks") or 0) + 1
                grown = min(100.0, float(crop.get("growth") or 0) + float(step))
                crop["growth"] = 100 if grown >= 99.99 else round(grown, 4)
                cycle = crop_cycle_days(info, crop) or 1
                if crop["growth"] >= 100:
                    crop["growth"] = 100
                    crop["days_grown"] = cycle
                    new_stage = "mature"
                else:
                    crop["days_grown"] = min(cycle - 1, max(0, int(round(float(crop["growth"]) / 100.0 * cycle))))
                    new_stage = stage_for(crop["days_grown"], info, crop)
                    if new_stage == "mature":
                        new_stage = "growing"
                if new_stage != crop.get("stage"):
                    crop["stage"] = new_stage
                    if new_stage == "mature":
                        notes.append(f"The {kind} at {here} looks ready to pick.")
                    else:
                        notes.append(
                            f"The {kind} at {here} is now {stage_label(info, new_stage)}."
                        )
                else:
                    crop["stage"] = new_stage
            # Mature crops stay mature when watered. Weeds never kill a crop by themselves.
        else:
            crop["dry_days"] = int(crop.get("dry_days", 0)) + 1
            drain = 12 if tile.get("weedy") else 8
            crop["health"] = max(0, int(crop.get("health") or 100) - drain)
            maybe_wither(crop, tile, info, state, here, notes)
        tile["watered"] = False
    return notes



_WEED_CREPT_RE = re.compile(r"^A dandelion has sprouted at .+\.$")
_READY_PICK_RE = re.compile(r"^The (.+) at (.+) looks ready to pick\.$")
_HILLS_FORAGE_MANY_RE = re.compile(r"^(\d+) (.+) sprouted in the hills\.$")
_HILLS_FORAGE_ONE_RE = re.compile(r"^A (.+) sprouted in the hills\.$")
_ROW_COL_RE = re.compile(r"row (\d+) col (\d+)")

DAWN_SKY_SHORT = {
    "sun": "sunny",
    "cloud": "overcast",
    "rain": "rainy",
    "storm": "stormy",
    "snow": "snowy",
}


def _place_tag(text: str) -> str:
    """Turn 'bottom-left, row 3 col 1' or 'hills row 3 col 2' into r3c1 / hills r3c2."""
    m = _ROW_COL_RE.search(text or "")
    if not m:
        return (text or "").strip()
    tag = f"r{m.group(1)}c{m.group(2)}"
    if "hills" in (text or "").lower():
        return f"hills {tag}"
    if "mine" in (text or "").lower():
        return f"mine {tag}"
    return tag


def compact_dawn_event_notes(notes: list[str]) -> list[str]:
    """Merge repeated weed lines and shorten dawn event notes for the status toast."""
    weeds = 0
    frost_killed = 0
    frost_bitten = 0
    ready: list[tuple[str, str]] = []
    hills_forage: dict[str, int] = {}
    other: list[str] = []
    for raw in notes:
        note = (raw or "").strip()
        if not note:
            continue
        if _WEED_CREPT_RE.match(note):
            weeds += 1
            continue
        if re.search(r"was killed by frost\.", note):
            frost_killed += 1
            continue
        if re.search(r"was bitten by frost", note):
            frost_bitten += 1
            continue
        m = _READY_PICK_RE.match(note)
        if m:
            ready.append((m.group(1), _place_tag(m.group(2))))
            continue
        m = _HILLS_FORAGE_MANY_RE.match(note)
        if m:
            noun = m.group(2)
            hills_forage[noun] = hills_forage.get(noun, 0) + int(m.group(1))
            continue
        m = _HILLS_FORAGE_ONE_RE.match(note)
        if m:
            noun = m.group(1)
            hills_forage[noun] = hills_forage.get(noun, 0) + 1
            continue
        # Shorten common long notes; keep the rest, but collapse row/col wording.
        brief = note
        brief = re.sub(
            r"A tree at hills row (\d+) col (\d+) has grown tall\.",
            r"Tree grown tall at hills r\1c\2.",
            brief,
        )
        brief = re.sub(
            r"The (.+) at .+row (\d+) col (\d+).+ is now ([^.]+)\.",
            lambda m: f"{m.group(1).capitalize()} {m.group(4)} at r{m.group(2)}c{m.group(3)}.",
            brief,
        )
        other.append(brief)
    bits: list[str] = []
    if ready:
        parts = []
        for i, (kind, tag) in enumerate(ready):
            label = kind.capitalize() if i == 0 else kind
            if i == 0:
                parts.append(f"{label} ready at {tag}")
            else:
                parts.append(f"{kind} at {tag}")
        bits.append(", ".join(parts) + ".")
    if weeds == 1:
        bits.append("1 weed.")
    elif weeds:
        bits.append(f"{weeds} weeds.")
    frost_bits = []
    if frost_killed == 1:
        frost_bits.append("Frost killed 1 plant")
    elif frost_killed:
        frost_bits.append(f"Frost killed {frost_killed} plants")
    if frost_bitten == 1:
        frost_bits.append("1 frost-bitten harvest remains")
    elif frost_bitten:
        frost_bits.append(f"{frost_bitten} frost-bitten harvests remain")
    if frost_bits:
        bits.append("; ".join(frost_bits) + ".")
    if hills_forage:
        parts = []
        for noun, n in hills_forage.items():
            short = noun
            if short.lower().startswith("wild "):
                short = short[5:]
            if n == 1 and short.endswith("s") and not short.endswith("ss"):
                # "mushrooms" stays if the source already used singular "mushroom"
                pass
            label = f"hill {short}"
            parts.append(f"{n} {label}" if n != 1 else f"1 {label}")
        bits.append(", ".join(parts) + ".")
    bits.extend(other)
    return bits


def compact_log_entries_for_look(entries: list[dict]) -> list[dict]:
    """Merge consecutive same-day weed-crept-in log lines for the CLI look view."""
    out: list[dict] = []
    i = 0
    while i < len(entries):
        entry = entries[i] if isinstance(entries[i], dict) else {}
        text = str(entry.get("text") or "").strip()
        day = entry.get("day")
        if _WEED_CREPT_RE.match(text):
            n = 0
            sample = entry
            while i < len(entries):
                nxt = entries[i] if isinstance(entries[i], dict) else {}
                nt = str(nxt.get("text") or "").strip()
                if nxt.get("day") != day or not _WEED_CREPT_RE.match(nt):
                    break
                n += 1
                i += 1
            merged = dict(sample)
            merged["text"] = "A dandelion has sprouted." if n == 1 else f"{n} dandelions have sprouted."
            out.append(merged)
            continue
        out.append(entry)
        i += 1
    return out


def player_ready_line(state: dict, player: str | None) -> str | None:
    """Status line when a player has voted to end the day, or None."""
    name = normalize_player(player)
    if not name or not player_slot(state, name).get("ended_turn"):
        return None
    who = display_name(name)
    if is_player_in_cabin(state, name):
        return f"{who} is ready for bed"
    return f"{who} is ready to end the day"


def ready_status_lines(state: dict, rules: dict | None = None) -> list[str]:
    """Ready-to-end lines for players who have voted and are waiting."""
    current = normalize_player(state.get("current_player"))
    lines = []
    for name in known_players():
        if name == current:
            continue
        line = player_ready_line(state, name)
        if line:
            lines.append(line + ".")
    return lines


def viewer_status_banner(
    state: dict,
    viewer: str | None,
    crops: dict | None = None,
    rules: dict | None = None,
) -> str:
    """Short green-banner text for the web UI.

    Built from the current turn, the partner's ready-to-end vote, their latest
    note, and log events since the viewer's last action — not from a stale
    client-side toast.
    """
    rules = rules or load_rules()
    viewer = normalize_player(viewer)
    current = normalize_player(state.get("current_player"))
    partner = other_player(viewer, rules) if viewer else None
    parts: list[str] = []

    note = state.get("last_note") or {}
    if isinstance(note, dict):
        src = normalize_player(note.get("from"))
        text = str(note.get("text") or "").strip()
        if text and src and src != viewer:
            parts.append(f"{display_name(src)}: {text}")

    if partner:
        ready = player_ready_line(state, partner)
        if ready:
            parts.append(ready + ".")

    if viewer and current == viewer and not any("is ready" in p for p in parts):
        # If the partner handed the turn back without ending, mention the pass.
        log = state.get("log") or []
        last_me = -1
        for i, entry in enumerate(log):
            if isinstance(entry, dict) and normalize_player(entry.get("player")) == viewer:
                last_me = i
        for entry in log[last_me + 1 :]:
            text = str((entry or {}).get("text") or "").strip()
            low = text.lower()
            if "passes the turn" in low or "carries " in low and "into bed" in low:
                if not text.endswith("."):
                    text += "."
                parts.append(text)
                break

    if viewer and current == viewer:
        parts.append("Your turn.")
    elif current:
        parts.append(f"It is {display_name(current)}'s turn.")
    return " ".join(parts)


def format_dawn_status(
    state: dict,
    crops: dict,
    rules: dict | None,
    notes: list[str],
    rest: list[dict],
    viewer: str | None,
) -> str:
    """Concise green-status / CLI summary after the day turns. Full detail stays in the log."""
    rules = rules or load_rules()
    d = int(state.get("day") or 1)
    season = state.get("season") or season_for_day(d, crops)
    within = day_in_season(d, crops)
    total = days_per_season(crops)
    sky = DAWN_SKY_SHORT.get(state.get("weather"), state.get("weather") or "")
    first = day_first_player(state, rules)
    first_bit = f" · {display_name(first)} first today" if first else ""
    parts = [f"Day {d} · {season} {within}/{total} · {sky}{first_bit}."]
    parts.extend(compact_dawn_event_notes(notes))
    viewer_key = normalize_player(viewer)
    rest_bits = []
    for item in rest:
        name = normalize_player(item.get("player"))
        energy = int(item.get("energy") or 0)
        you = bool(viewer_key and name == viewer_key)
        who = "You" if you else display_name(name)
        if item.get("in_cabin"):
            if you:
                rest_bits.append(f"You: {energy}.")
            else:
                rest_bits.append(f"{display_name(name)}: {energy}.")
        elif item.get("in_bag"):
            rest_bits.append(f"{who} slept in the sleeping bag ({energy} energy).")
        elif item.get("in_mine"):
            rest_bits.append(f"{who} passed out in the mine ({energy} energy).")
        else:
            rest_bits.append(f"{who} passed out ({energy} energy).")
    parts.extend(rest_bits)
    current = normalize_player(state.get("current_player"))
    if viewer_key and current == viewer_key:
        parts.append("Your turn.")
    elif current:
        parts.append(f"It is {display_name(current)}'s turn.")
    return " ".join(part for part in parts if part)


def _collect_rest_outcomes(state: dict, rules: dict, crops: dict) -> list[dict]:
    """Sleep / pass-out notes for the log, captured before wake positions change."""
    from hills import player_area, describe_where as describe_place_where, AREA_MINE
    from mine import player_floor, wake_place_after_mine_passout

    next_season_changed = False
    nxt_day = int(state.get("day") or 1) + 1
    next_season_changed = season_for_day(nxt_day, crops) != (state.get("season") or "spring")
    out: list[dict] = []
    for name in known_players():
        area = player_area(state, name)
        prow, pcol = player_where(state, name)
        floor = player_floor(state, name) if area == AREA_MINE else None
        where = describe_place_where(area, prow, pcol, floor=floor, state=state)
        in_cabin = is_player_in_cabin(state, name)
        in_mine = area == AREA_MINE
        in_bag = sleeps_in_sleeping_bag(state, name, rules)
        import daytime
        proj = daytime.project_sleep(state, name, rules)
        long_passout = daytime.is_exhaustion_passout(state, name, rules) or proj.get("passout")
        if long_passout:
            energy = preview_wake_energy(state, name, rules)
            hours = daytime.pass_out_minutes(rules) // daytime.hour_minutes(rules)
            reason = (
                "from 24 hours awake"
                if daytime.is_exhaustion_passout(state, name, rules)
                else "from sleep debt"
            )
            note = (
                f"{display_name(name)} passed out {reason} and wakes "
                f"{where} after {hours} hours, with {energy} energy."
            )
            penalty, stacks, heart = upcoming_homesickness_penalty(state, name, rules)
            if heart and not in_cabin:
                note += " Home is where the heart is — sleeping together clears homesickness tonight."
            elif penalty:
                note += f" Homesick −{penalty} energy."
            elif not in_cabin and player_nights_away(state, name, rules) == 0:
                note += " First night away is free: no homesickness yet."
            elif in_cabin and player_homesickness(state, name):
                note += " A night at home clears the homesickness."
            out.append({
                "player": name,
                "in_cabin": False,
                "in_mine": in_mine,
                "in_bag": False,
                "energy": energy,
                "note": note,
            })
            continue
        if in_cabin:
            energy = preview_wake_energy(state, name, rules)
            note = cabin_sleep_note(
                name,
                energy,
                cabin_fire_will_burn(state, rules),
                player_ate_today(state, name, rules),
                together_rest_applies(state, rules),
            )
        elif in_bag:
            energy = preview_wake_energy(state, name, rules)
            note = (
                f"{display_name(name)} slept in the sleeping bag {where} "
                f"and wakes with {energy} energy."
            )
        elif in_mine:
            energy = preview_wake_energy(state, name, rules)
            wake_area, wr, wc, wfloor = wake_place_after_mine_passout(
                state, rules, season_changed=next_season_changed
            )
            wake_at = describe_place_where(wake_area, wr, wc, floor=wfloor, state=state)
            note = (
                f"{display_name(name)} passed out in the mine and wakes {wake_at} "
                f"with {energy} energy."
            )
        else:
            energy = preview_wake_energy(state, name, rules)
            note = (
                f"{display_name(name)} passed out {where} and wakes with {energy} energy."
            )
        penalty, stacks, heart = upcoming_homesickness_penalty(state, name, rules)
        if heart and not in_cabin:
            note += " Home is where the heart is — sleeping together clears homesickness tonight."
        elif penalty:
            note += f" Homesick −{penalty} energy."
        elif not in_cabin and player_nights_away(state, name, rules) == 0:
            note += " First night away is free: no homesickness yet."
        elif in_cabin and player_homesickness(state, name):
            note += " A night at home clears the homesickness."
        if in_mine and next_season_changed:
            note += (
                f" The mine shifts with the season; {display_name(name)} "
                "wakes at the mine entrance."
            )
        out.append({
            "player": name,
            "in_cabin": in_cabin,
            "in_mine": in_mine,
            "in_bag": in_bag,
            "energy": energy,
            "note": note,
        })
    return out



def _apply_frost(state: dict, crops: dict, *, winter_arrived: bool = False) -> list[str]:
    """Kill or frost-bite non-hardy annuals on a snow day, and on the first winter dawn."""
    weather = (state.get("weather") or "").strip().lower()
    if not winter_arrived and weather != "snow":
        return []
    notes: list[str] = []
    for r, c, tile in iter_tiles(state):
        crop = tile.get("crop") if isinstance(tile, dict) else None
        if not crop:
            continue
        stage = crop.get("stage")
        if stage in {"withered", "frost_bitten", "dormant"}:
            continue
        info = crop_info(crops, crop.get("kind"))
        if is_perennial(info) or is_frost_hardy(info):
            continue
        here = position_name(r, c)
        kind = crop.get("kind")
        ripe = stage == "mature" or crop_can_be_harvested(crop, info, state, crops)
        if ripe:
            crop["stage"] = "frost_bitten"
            notes.append(
                f"The {kind} at {here} was bitten by frost; the fruit can still be harvested once."
            )
        else:
            crop["stage"] = "withered"
            notes.append(f"The {kind} at {here} was killed by frost.")
    return notes


def advance_day(state: dict, crops: dict, rules: dict | None = None) -> tuple[bool, str]:
    """Apply evening growth and dawn the next day. Used when both players end their turn."""
    rules = rules or load_rules()
    from town import ensure_town, settle_stall
    ensure_town(state, rules)
    gold_before_stall = int(state.get("gold") or 0)
    _gold, stall_msg = settle_stall(state, crops, rules, log=False)
    if int(state.get("gold") or 0) != gold_before_stall:
        import eventlog
        eventlog.add(
            state, "stall_settle", None,
            {"gold": [gold_before_stall, int(state.get("gold") or 0)]},
            rules=rules,
        )
    notes = []
    if stall_msg:
        notes.append(stall_msg)
    notes.extend(_apply_evening_growth(state, crops, rules))
    prior_season = state.get("season")
    state["day"] = int(state["day"]) + 1
    state["season"] = season_for_day(state["day"], crops)
    clear_expired_fertilizer(state, crops)
    clear_expired_herbicide(state, crops)
    archive_journal_if_needed(state, crops)
    ensure_weather_seed(state, rules, crops)
    state["weather"] = weather_for_day(
        state["day"], crops, rules, seed=int(state["weather_seed"]), state=state
    )

    for r, c, tile in iter_tiles(state):
        crop = tile.get("crop")
        if not crop or crop.get("stage") in {"withered", "frost_bitten"}:
            continue
        info = crop_info(crops, crop["kind"])
        notes.extend(_apply_season_to_crop(state, crops, crop, r, c))

    notes.extend(_apply_frost(
        state,
        crops,
        winter_arrived=(state.get("season") == "winter" and prior_season != "winter"),
    ))

    if is_wet_weather(state["weather"]):
        dawn_water(state)
        notes.append(weather_arrive_message(state["weather"]))
    import sprinklers as _sprinklers
    notes.extend(_sprinklers.dawn_sprinklers(state, rules))

    notes.extend(sprout_and_age_weeds(state, rules))
    notes.extend(_apply_runners(state, crops))
    from hills import tick_hills, ensure_hills
    ensure_hills(state, rules)
    notes.extend(tick_hills(state, rules))

    import kotatsu
    notes.extend(kotatsu.dawn(state, crops, rules, season_changed=(state.get("season") != prior_season)))

    header, notes = _dawn_header_and_log(state, crops, notes, log=True)
    return True, " ".join([header] + notes)


def _dawn_header_and_log(
    state: dict,
    crops: dict,
    notes: list[str],
    *,
    log: bool = True,
) -> tuple[str, list[str]]:
    """Build the verbose dawn header, and optionally write full detail to the log."""
    season = state["season"]
    d = state["day"]
    within = day_in_season(d, crops)
    total = days_per_season(crops)
    sky = {
        "sun": "a clear, sunny morning",
        "cloud": "an overcast morning",
        "rain": "a rainy morning",
        "storm": "a stormy morning",
        "snow": "a snowy morning",
        "aurora": "an aurora night",
    }.get(state["weather"], state["weather"])
    header = f"Day {d} dawns, {season} (day {within} of {total}), {sky}."
    if log:
        log_append(state, header)
        for note in notes:
            log_append(state, note)
    return header, notes


def sleep(state: dict, crops: dict, rules: dict | None = None) -> tuple[bool, str]:
    """Back-compat alias used by growth tests. Prefer end_turn in play."""
    return advance_day(state, crops, rules)



# --- movement and snacks -----------------------------------------------------

MOVE_DELTA = {
    "up": (-1, 0),
    "down": (1, 0),
    "left": (0, -1),
    "right": (0, 1),
}


def _must_stand_here(state: dict, player: str, row: int, col: int) -> str | None:
    here = player_where(state, player)
    if here != (int(row), int(col)):
        return (
            f"{display_name(player)} is {describe_where(*here)}. "
            f"Walk there before you can work that tile."
        )
    return None


def _porch_node(area: str, floor, row: int, col: int) -> tuple:
    from hills import AREA_MINE

    return (area, int(floor) if (floor and area == AREA_MINE) else None, int(row), int(col))


def _mine_floor_of(state: dict, player: str, area: str):
    from hills import AREA_MINE

    if area != AREA_MINE:
        return None
    from mine import player_floor
    return player_floor(state, player) or 1


def _beckon_for_path(
    state: dict, player: str, path: list, total_cost: int, rules: dict | None = None
) -> tuple[int, int | None]:
    """Lantern's Beckon discount for these steps, and the streak to commit once the move happens.

    A refused move (off the map, not enough energy) must not change the streak.
    """
    import porch

    discount, streak = porch.beckon_path_discount(state, player, path, rules, commit=False)
    return max(0, min(int(discount), int(total_cost))), streak


def _commit_beckon_streak(state: dict, player: str, streak: int | None) -> None:
    import porch

    if streak is not None:
        porch.set_player_streak(state, player, streak)


def _beckon_phrase(discount: int) -> str:
    if discount <= 0:
        return ""
    return f" The Lantern's Beckon lights the way home: {discount} less energy."


def move_one(state: dict, player: str, direction: str, rules: dict | None = None) -> tuple[bool, str]:
    rules = rules or load_rules()
    from hills import (
        normalize_direction,
        player_area,
        area_crossing,
        set_player_place,
        describe_place as describe_area_place,
        AREA_FARM,
        AREA_HILLS,
    )
    canonical = normalize_direction(direction)
    delta = MOVE_DELTA.get(canonical or "")
    if not delta:
        return False, "Usage: move up, move down, move left, or move right (or north, south, east, west)"
    row, col = player_where(state, player)
    area = player_area(state, player)
    raw_dir = (direction or "").strip().lower()
    word = raw_dir if raw_dir in MOVE_DELTA else {
        "up": "north", "down": "south", "left": "west", "right": "east"
    }.get(canonical, canonical)
    from hills import AREA_CABIN
    cost = step_energy_for(state, player, area, rules)
    slot = player_slot(state, player)
    energy = int(slot["energy"])
    from hills import AREA_MINE as _MINE
    from mine import player_floor, slime_parting_hit
    crossing = area_crossing(area, row, col, canonical)
    if crossing:
        dest_node = _porch_node(crossing[0], _mine_floor_of(state, player, crossing[0]), crossing[1], crossing[2])
    else:
        dest_node = _porch_node(area, _mine_floor_of(state, player, area), row + delta[0], col + delta[1])
    beckon, beckon_streak = _beckon_for_path(state, player, [dest_node], cost, rules)
    cost -= beckon
    if cost > energy:
        return False, energy_short_message("move", cost, energy, verb="walking")
    hit = ""
    if area == _MINE:
        hit = slime_parting_hit(
            state, player, rules,
            floor=player_floor(state, player) or 1, row=row, col=col, as_you="leave",
        )
    if crossing:
        dest_area, dest_r, dest_c = crossing
        set_player_place(state, player, dest_area, dest_r, dest_c)
        _commit_beckon_streak(state, player, beckon_streak)
        slot["energy"] = energy - cost
        paid = f" ({cost} energy)" if cost else ""
        msg = (
            f"{display_name(player)} walks {word} to {describe_area_place(dest_area, dest_r, dest_c, state=state)}{paid}."
        )
        msg += _beckon_phrase(beckon)
        if hit:
            msg = f"{msg} {hit}"
        return True, msg
    dest = (row + delta[0], col + delta[1])
    if not in_bounds(*dest):
        from hills import AREA_MINE, AREA_CELLAR
        from hills import AREA_TOWN as _TOWN
        if area == AREA_CABIN:
            return False, "There's no path that way. Leave through the door at bottom-left."
        if area == AREA_CELLAR:
            return False, "There's no path that way. Climb the stairs at row 1 col 3 to return to the cabin."
        if area == AREA_FARM and canonical == "up":
            return False, "There's no farm that way. Walk north from the cabin to reach the hills."
        if area == AREA_FARM and canonical == "right":
            return False, "There's no farm that way. Walk east from the cabin to reach the market town."
        if area == _TOWN:
            return False, "There's no path that way. Walk west from the town entrance to return to the cabin."
        if area == AREA_HILLS or area == AREA_MINE:
            return False, "There's no path that way."
        return False, "There's no farm that way."
    set_player_place(state, player, area, dest[0], dest[1])
    _commit_beckon_streak(state, player, beckon_streak)
    slot["energy"] = energy - cost
    paid = f" ({cost} energy)" if cost else ""
    msg = (
        f"{display_name(player)} walks {word} to {describe_area_place(area, dest[0], dest[1], state=state)}{paid}."
    )
    msg += _beckon_phrase(beckon)
    if hit:
        msg = f"{msg} {hit}"
    return True, msg


def move_to(state: dict, player: str, row, col, rules: dict | None = None) -> tuple[bool, str]:
    rules = rules or load_rules()
    dest_r, dest_c, err = parse_row_col(row, col)
    if err:
        return False, err
    from hills import player_area, set_player_place, describe_place as describe_area_place, describe_where as describe_area_where
    src = player_where(state, player)
    area = player_area(state, player)
    dest = (dest_r, dest_c)
    if src == dest:
        return True, f"{display_name(player)} is already {describe_area_where(area, *dest, state=state)}."
    steps = path_steps(src, dest)
    from hills import AREA_CABIN
    cost = travel_cost(state, player, [(area, r, c) for r, c in steps], rules, start_area=area)
    fl = _mine_floor_of(state, player, area)
    beckon, beckon_streak = _beckon_for_path(
        state, player, [_porch_node(area, fl, r, c) for r, c in steps], cost, rules
    )
    cost -= beckon
    slot = player_slot(state, player)
    energy = int(slot["energy"])
    if cost > energy:
        return False, energy_short_message("move", cost, energy, verb="walking")
    from hills import AREA_MINE as _MINE
    from mine import player_floor, slime_parting_hit
    hit = ""
    if area == _MINE:
        hit = slime_parting_hit(
            state, player, rules,
            floor=player_floor(state, player) or 1, row=src[0], col=src[1], as_you="leave",
        )
    set_player_place(state, player, area, dest_r, dest_c)
    _commit_beckon_streak(state, player, beckon_streak)
    slot["energy"] = energy - cost
    if cost == 0:
        msg = f"{display_name(player)} walks to {describe_area_place(area, *dest, state=state)}."
    else:
        msg = (
            f"{display_name(player)} walks to {describe_area_place(area, *dest, state=state)} "
            f"({steps_phrase(len(steps))}, {cost} energy)."
        )
    msg += _beckon_phrase(beckon)
    if hit:
        msg = f"{msg} {hit}"
    return True, msg


def go_cabin(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    rules = rules or load_rules()
    from hills import (
        player_area, path_places, set_player_place, is_cabin_place,
        describe_where as describe_area_where, AREA_FARM,
    )
    src = player_where(state, player)
    area = player_area(state, player)
    from hills import AREA_MINE, AREA_CELLAR
    if area == AREA_MINE:
        return False, (
            "Leave the mine first. Climb up to the entrance, then walk home."
        )
    if area == AREA_CELLAR:
        return False, (
            "Climb the cellar stairs first to return to the cabin."
        )
    if is_cabin_place(area, *src):
        return True, f"{display_name(player)} is already {describe_area_where(area, *src, state=state)}."
    places = path_places(area, src, AREA_FARM, (CABIN_ROW, CABIN_COL))
    if not places:
        return False, "There's no path to the cabin from here."
    cost = travel_cost(state, player, places, rules, start_area=area)
    beckon, beckon_streak = _beckon_for_path(
        state, player, [_porch_node(a, None, r, c) for a, r, c in places], cost, rules
    )
    cost -= beckon
    slot = player_slot(state, player)
    energy = int(slot["energy"])
    if cost > energy:
        return (
            False,
            f"Not enough energy. Walking to the cabin is "
            f"{steps_phrase(len(places))} ({cost} energy); "
            f"{display_name(player)} has {energy} left.",
        )
    set_player_place(state, player, AREA_FARM, CABIN_ROW, CABIN_COL)
    _commit_beckon_streak(state, player, beckon_streak)
    slot["energy"] = energy - cost
    return (
        True,
        f"{display_name(player)} walks to {describe_place(CABIN_ROW, CABIN_COL)} "
        f"({steps_phrase(len(places))}, {cost} energy)." + _beckon_phrase(beckon),
    )


def go_town(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    """Walk to the market town entrance (east of the cabin)."""
    rules = rules or load_rules()
    from hills import (
        player_area, path_places, set_player_place, is_cabin_place,
        describe_where as describe_area_where, AREA_FARM, AREA_CABIN, AREA_CELLAR, AREA_MINE, AREA_TOWN,
    )
    from town import TOWN_ENTRANCE
    src = player_where(state, player)
    area = player_area(state, player)
    if area == AREA_MINE:
        return False, (
            "Leave the mine first. Climb up to the entrance, then walk to town."
        )
    if area == AREA_CABIN:
        return False, (
            "Leave the cabin first. Step out through the door, then walk east into town."
        )
    if area == AREA_CELLAR:
        return False, (
            "Climb the cellar stairs and leave the cabin first, then walk east into town."
        )
    if area == AREA_TOWN:
        return True, f"{display_name(player)} is already {describe_area_where(area, *src, state=state)}."
    if is_cabin_place(area, *src):
        return move_one(state, player, "east", rules)
    places = path_places(area, src, AREA_TOWN, TOWN_ENTRANCE)
    if not places:
        return False, "There's no path to town from here."
    cost = travel_cost(state, player, places, rules, start_area=area)
    beckon, beckon_streak = _beckon_for_path(
        state, player, [_porch_node(a, None, r, c) for a, r, c in places], cost, rules
    )
    cost -= beckon
    slot = player_slot(state, player)
    energy = int(slot["energy"])
    if cost > energy:
        return (
            False,
            f"Not enough energy. Walking to town is "
            f"{steps_phrase(len(places))} ({cost} energy); "
            f"{display_name(player)} has {energy} left.",
        )
    set_player_place(state, player, AREA_TOWN, TOWN_ENTRANCE[0], TOWN_ENTRANCE[1])
    _commit_beckon_streak(state, player, beckon_streak)
    slot["energy"] = energy - cost
    return (
        True,
        f"{display_name(player)} walks to the market town "
        f"({steps_phrase(len(places))}, {cost} energy)." + _beckon_phrase(beckon),
    )


def go_town_feature(state: dict, player: str, feature: str, rules: dict | None = None) -> tuple[bool, str]:
    """Walk to the stall, store, or forge. From outside town, go via the entrance."""
    rules = rules or load_rules()
    from hills import player_area, path_places, set_player_place, AREA_TOWN, AREA_CABIN, AREA_CELLAR, AREA_MINE
    from town import TOWN_STALL, TOWN_STORE, TOWN_FORGE, TOWN_ENTRANCE
    from hills import describe_place as describe_area_place
    dest = {"stall": TOWN_STALL, "store": TOWN_STORE, "forge": TOWN_FORGE}[feature]
    area = player_area(state, player)
    here = player_where(state, player)
    if area == AREA_MINE:
        return False, "Leave the mine first, then walk to town."
    if area == AREA_CABIN:
        return False, "Leave the cabin first, then walk east into town."
    if area == AREA_CELLAR:
        return False, "Climb the cellar stairs and leave the cabin first, then walk east into town."
    if area == AREA_TOWN and here == dest:
        return True, f"{display_name(player)} is already at the {feature}."
    if area != AREA_TOWN:
        ok, msg = go_town(state, player, rules)
        if not ok:
            return ok, msg
        area = AREA_TOWN
        here = TOWN_ENTRANCE
    places = path_places(area, here, AREA_TOWN, dest)
    # path_places same-area includes dest and starts after src, so cost is correct,
    # but if we just arrived at the entrance this turn we already paid to get there.
    steps = path_steps(here, dest)
    cost = travel_cost(state, player, [(area, r, c) for r, c in steps], rules, start_area=area)
    beckon, beckon_streak = _beckon_for_path(
        state, player, [_porch_node(area, None, r, c) for r, c in steps], cost, rules
    )
    cost -= beckon
    slot = player_slot(state, player)
    energy = int(slot["energy"])
    if cost > energy:
        return (
            False,
            f"Not enough energy. Walking to the {feature} is "
            f"{steps_phrase(len(steps))} ({cost} energy); "
            f"{display_name(player)} has {energy} left.",
        )
    set_player_place(state, player, AREA_TOWN, dest[0], dest[1])
    _commit_beckon_streak(state, player, beckon_streak)
    slot["energy"] = energy - cost
    paid = f" ({steps_phrase(len(steps))}, {cost} energy)" if cost else ""
    return True, f"{display_name(player)} walks to {describe_area_place(AREA_TOWN, *dest, state=state)}{paid}." + _beckon_phrase(beckon)


def do_move_command(
    state: dict,
    player: str,
    verb: str,
    args: list[str],
    rules: dict | None = None,
) -> tuple[bool, str]:
    rules = rules or load_rules()
    tokens = [verb] + list(args)
    # Drop a leading go/move/walk; treat "to" as optional.
    words = [w.lower() for w in tokens]
    if words and words[0] in {"move", "go", "walk"}:
        words = words[1:]
    if words and words[0] == "to":
        words = words[1:]
    if not words:
        return False, "Usage: move up/down/left/right, move to <row> <col>, go cabin, or go town"
    from hills import normalize_direction
    if len(words) == 1 and (words[0] in MOVE_DELTA or normalize_direction(words[0]) in MOVE_DELTA):
        return move_one(state, player, words[0], rules)
    if words and words[0] in {"cabin", "home", "house"}:
        return go_cabin(state, player, rules)
    if words and words[0] in {"hills", "hill"}:
        from hills import player_area, is_cabin_place, AREA_HILLS, AREA_CABIN, AREA_CELLAR
        area = player_area(state, player)
        here = player_where(state, player)
        if area == AREA_HILLS:
            return True, f"{display_name(player)} is already in the hills."
        if area == AREA_CABIN:
            return False, (
                "Leave the cabin first. Step out through the door, then walk north into the hills."
            )
        if area == AREA_CELLAR:
            return False, (
                "Climb the cellar stairs and leave the cabin first, then walk north into the hills."
            )
        if not is_cabin_place(area, *here):
            return False, "Walk to the cabin first, then go north into the hills."
        return move_one(state, player, "north", rules)
    if words and words[0] in {"town", "market"}:
        return go_town(state, player, rules)
    if words and words[0] in {"stall", "store", "forge"}:
        return go_town_feature(state, player, words[0], rules)
    if words and words[0] in {"mine", "mines", "cave"}:
        from mine import enter_mine
        from hills import player_area, AREA_MINE
        if player_area(state, player) == AREA_MINE:
            return True, f"{display_name(player)} is already in the mine."
        cost = energy_cost("enter_mine", rules)
        slot = player_slot(state, player)
        energy = int(slot["energy"])
        if cost > energy:
            return (
                False,
                f"Not enough energy. Entering the mine costs {cost}; "
                f"{display_name(player)} has {energy} left.",
            )
        ok, msg = enter_mine(state, player, rules)
        if ok:
            slot["energy"] = energy - cost
        return ok, msg
    if len(words) == 2:
        return move_to(state, player, words[0], words[1], rules)
    return False, "Usage: move up/down/left/right, move to <row> <col>, go cabin, or go town"


def eat(
    state: dict,
    crops: dict,
    kind,
    player: str,
    rules: dict | None = None,
    *,
    from_chest: bool = False,
) -> tuple[bool, str]:
    """Eat a snack from the pack, or from the chest when at the cabin."""
    from inventory import (
        item_eat_energy,
        normalize_item,
        pack_has,
        take_available,
        item_label,
        chest_of,
        stack_count,
        is_forage_item,
        store_item,
    )

    rules = rules or load_rules()
    raw_kind = (kind or "").strip().lower()
    if raw_kind.endswith("_seed") or raw_kind.endswith(" seed") or raw_kind.endswith("_seedling") or raw_kind.endswith(" seedling"):
        return False, "Seeds aren't a snack. Eat a harvested crop, like: eat carrot"
    item = normalize_item(kind) or normalize_kind(kind)
    if item == "herbal_tea":
        return False, "Herbal tea is for drinking. Try: drink herbal tea"
    restore = item_eat_energy(item, crops, rules)
    if restore is None:
        label = item_label(item, crops, rules) if item else str(kind)
        from fishing import is_fish
        if is_fish(item):
            from fishing import fish_tier, FISH_TIER_NAMES
            from inventory import TIER_DISH, recipes
            tier = fish_tier(item)
            sashimi = (recipes(rules).get(TIER_DISH[tier]["sashimi"]) or {}).get("name") if tier else None
            hint = f" It is a {FISH_TIER_NAMES[tier]}: make {sashimi} (no fire needed), grill it, or cook a chowder." if sashimi else ""
            return False, f"{label} isn't eaten raw.{hint}"
        if crop_info(crops, item) or is_forage_item(item):
            return False, f"{label} isn't edible raw."
        return False, f"Unknown snack '{kind}'. Eat a harvested crop or a crafted food."
    kind = item
    label = item_label(kind, crops, rules)
    if from_chest:
        from cabin import player_at_cabin_tile
        if not player_at_cabin_tile(state, player, "chest"):
            return False, "Eat from the chest at the chest inside the cabin."
        if stack_count(chest_of(state, rules), kind) < 1:
            return False, f"No {label} in the chest."
    elif not pack_has(state, player, kind, 1, rules):
        return False, f"No {label} in the backpack."
    slot = player_slot(state, player)
    eaten = int(slot.get("snacks_eaten") or 0)
    cap_snacks = snacks_per_turn(rules)
    if eaten >= cap_snacks:
        return False, f"{display_name(player)} already had {cap_snacks} meals today."
    from hills import player_hp, heal_hp
    from inventory import item_satiety
    fast, slow, crash = item_satiety(kind, crops, rules) or (restore, 0, 0)
    cooking_bonus = 0
    from kitchen import is_cooked_dish, cooking_slow_bonus
    if is_cooked_dish(kind, rules):
        cooking_bonus = cooking_slow_bonus(state, player, rules)
        slow += cooking_bonus
    # Fast and slow energy both stop at the base cap (100, or 120 with a Ring of
    # Self-Reliance, less sleep debt). Wake bonuses may put energy above that at
    # dawn; food cannot add to them.
    cap_e = player_base_cap(state, player, rules)
    energy = int(slot["energy"])
    blocked = eat_blocker(state, player, kind, crops, rules)
    if blocked:
        return False, blocked
    gained = min(fast, max(0, cap_e - energy))
    pool = player_slow_energy(state, player)
    new_pool = slow_pool_after(pool, slow, crash, rules)
    taken = take_available(
        state,
        kind,
        1,
        player,
        pack_only=not from_chest,
        chest_only=from_chest,
        rules=rules,
    )
    if taken < 1:
        where = "chest" if from_chest else "backpack"
        return False, f"No {label} in the {where}."
    slot["energy"] = energy + gained
    slot["slow_energy"] = new_pool
    if new_pool == 0:
        slot["slow_tick"] = 0
    hp_gained = heal_hp(state, player, restore, rules)
    slot["snacks_eaten"] = eaten + 1
    slot["ate_today"] = True
    slot["ate_energy_today"] = player_ate_energy_today(state, player) + int(restore)
    left = cap_snacks - (eaten + 1)
    snack_bit = "No meals left today." if left <= 0 else f"{left} meal(s) left today."
    bits = []
    if gained:
        bits.append(f"recovers {gained} energy ({slot['energy']}/{cap_e})")
    if crash > 0:
        bits.append(f"a sugar crash is coming (slow energy {new_pool})")
    elif slow > 0 and new_pool > pool:
        extra = f", including +{cooking_bonus} from cooking" if cooking_bonus else ""
        bits.append(f"banks {new_pool - pool} slow energy ({new_pool}/{satiety_cfg(rules)['slow_cap']}{extra})")
    if hp_gained:
        new_hp, cap_hp = player_hp(state, player, rules)
        bits.append(f"heals {hp_gained} HP ({new_hp}/{cap_hp})")
    if not bits:
        bits.append(f"eats {label} (already full)")
    leftover_bit = ""
    if kind == "bread":
        prefer = "chest" if from_chest else "pack"
        store_item(state, "bread_half", 1, player, prefer=prefer, rules=rules)
        if pack_has(state, player, "bread_half", 1, rules) and prefer == "pack":
            leftover_bit = " A half loaf remains in the backpack."
        else:
            leftover_bit = " A half loaf remains in the chest."
    if bits and not bits[0].startswith("eats "):
        msg = f"{display_name(player)} eats {label} and {' and '.join(bits)}.{leftover_bit} {snack_bit}"
    else:
        msg = f"{display_name(player)} eats {label}.{leftover_bit} {snack_bit}"
    import kotatsu
    if kotatsu.note_kotatsu_meal(state, player, rules):
        msg += f" Eating at the kotatsu: +{kotatsu.cfg(rules, 'table_comfort')} comfort next morning."
    return True, msg


def drink(
    state: dict,
    crops: dict,
    kind,
    player: str,
    rules: dict | None = None,
    *,
    from_chest: bool = False,
) -> tuple[bool, str]:
    """Drink herbal tea from the pack, or from the chest when at the cabin.

    One cup per player per day. The +10 energy arrives at the next wake if
    they sleep in the cabin, stacking with the fire and fed bonuses (cap 130).
    """
    from inventory import (
        normalize_item,
        pack_has,
        take_available,
        item_label,
        chest_of,
        stack_count,
    )

    rules = rules or load_rules()
    item = normalize_item(kind) or normalize_kind(kind)
    if item != "herbal_tea":
        label = item_label(item, crops, rules) if item else str(kind)
        return False, f"{label} isn't something you drink. Try: drink herbal tea"
    label = item_label(item, crops, rules, state=state)
    if player_drank_herbal_tea(state, player):
        return False, "You've already had herbal tea today."
    if from_chest:
        from cabin import player_at_cabin_tile
        if not player_at_cabin_tile(state, player, "chest"):
            return False, "Drink from the chest at the chest inside the cabin."
        if stack_count(chest_of(state, rules), item) < 1:
            return False, f"No {label} in the chest."
    elif not pack_has(state, player, item, 1, rules):
        return False, f"No {label} in the backpack."
    taken = take_available(
        state,
        item,
        1,
        player,
        pack_only=not from_chest,
        chest_only=from_chest,
        rules=rules,
    )
    if taken < 1:
        where = "chest" if from_chest else "backpack"
        return False, f"No {label} in the {where}."
    slot = player_slot(state, player)
    slot["herbal_tea"] = True
    msg = (
        f"{display_name(player)} drinks {label}. "
        "You'll have +10 energy tomorrow if you sleep in the cabin."
    )
    log_append(state, msg, player)
    return True, msg


# --- dispatcher --------------------------------------------------------------


def _is_all_count(n) -> bool:
    return isinstance(n, str) and n.strip().lower() == "all"


def _counts_by_item(slots) -> dict[str, int]:
    from inventory import stack_count
    held: dict[str, int] = {}
    for slot in slots or []:
        if not slot or not slot.get("item"):
            continue
        item = slot["item"]
        if item not in held:
            held[item] = stack_count(slots, item)
    return held



def players_share_tile(state: dict, a: str | None, b: str | None) -> bool:
    """True when two different players stand on the same tile (same mine floor too)."""
    if not a or not b or a == b:
        return False
    from hills import player_area, AREA_MINE
    if player_where(state, a) != player_where(state, b):
        return False
    if player_area(state, a) != player_area(state, b):
        return False
    if player_area(state, a) == AREA_MINE:
        from mine import player_floor
        return player_floor(state, a) == player_floor(state, b)
    return True


def parse_give_command(args: list[str]) -> tuple[str | None, object, str | None, str | None]:
    """Parse `give <item> [n|all] to <player>`. Returns item, count, recipient, error."""
    from inventory import parse_item_and_count, requested_tier
    words = [str(a) for a in (args or [])]
    lower = [w.lower() for w in words]
    if "to" not in lower:
        return None, None, None, "Usage: give <item> <n> to <player>   example: give hoe 1 to " + (
            display_name(known_players()[-1]) if known_players() else "a friend"
        )
    idx = len(lower) - 1 - lower[::-1].index("to")
    target_words = words[idx + 1:]
    item_words = words[:idx]
    if not item_words or not target_words:
        return None, None, None, "Usage: give <item> <n> to <player>"
    who = resolve_player_name(" ".join(target_words))
    if not who:
        names = " or ".join(display_name(p) for p in known_players())
        return None, None, None, f"Give to whom? Players are {names}."
    item, n, err = parse_item_and_count(item_words)
    if err:
        return None, None, who, err
    return item, n, who, None


FLOWER_GIFT_NOTES = {
    "prairie_crocus": "{name} smiles at the soft lavender prairie crocus, a little piece of spring.",
    "dandelion": "{name} smiles at the sunny yellow dandelion.",
}


def flower_gift_note(item: str | None, receiver: str | None) -> str:
    """LUM-116: a warm line when a wildflower is given. Flavour only; no comfort bonus yet."""
    template = FLOWER_GIFT_NOTES.get(item or "")
    if not template:
        return ""
    return template.format(name=display_name(receiver))


def give_item_to_player(
    state: dict,
    args,
    giver: str,
    rules: dict | None = None,
    crops: dict | None = None,
) -> tuple[bool, str]:
    """Hand items to another player standing on the same tile. Free."""
    from inventory import (
        pack_of, stack_count, pack_space_for, pack_space_count, prefer_available_stock,
        item_name, requested_tier, resolve_move_tier, remove_stacks_from_pack,
        add_stacks_to_pack, sync_inventory_view,
    )
    rules = rules or load_rules()
    crops = crops or load_crops()
    raw = args if isinstance(args, list) else str(args or "").split()
    item, n, other, err = parse_give_command(raw)
    if err:
        return False, err
    if other == giver:
        return False, "You can't give something to yourself."
    if not players_share_tile(state, giver, other):
        return False, (
            f"{display_name(other)} isn't standing on this tile. "
            "Walk to them first, then give."
        )
    tier = requested_tier(raw)
    item = prefer_available_stock(item, [pack_of(state, giver, rules)], crops, rules)
    tier, terr = resolve_move_tier(
        item, pack_of(state, giver, rules), tier, "give", crops, rules, state, "in the backpack",
    )
    if terr:
        return False, terr
    have = stack_count(pack_of(state, giver, rules), item, tier)
    giving_all = _is_all_count(n)
    if giving_all:
        n = have
    if n < 1 or have < 1:
        return False, f"No {item_name(item, 1, crops, rules, state=state, tier=tier)} in the backpack."
    if have < n:
        return False, f"No {item_name(item, n, crops, rules, state=state, tier=tier)} in the backpack."
    if not pack_space_for(state, other, item, n, rules):
        room = pack_space_count(state, other, item, rules)
        if room < 1:
            return False, f"{display_name(other)}'s backpack is full."
        return False, (
            f"{display_name(other)}'s backpack has no room for "
            f"{item_name(item, n, crops, rules, state=state, tier=tier)}."
        )
    moved = remove_stacks_from_pack(state, giver, item, n, rules, tier=tier)
    leftover = add_stacks_to_pack(state, other, moved, rules)
    if leftover:
        add_stacks_to_pack(state, giver, leftover, rules)
        return False, f"{display_name(other)}'s backpack has no room for that."
    sync_inventory_view(state, rules)
    given = sum(int(s.get("count") or 0) for s in moved)
    label = item_name(item, given, crops, rules, state=state, tier=_moved_tier(moved))
    msg = f"{display_name(giver)} gives {label} to {display_name(other)}."
    flower_note = flower_gift_note(item, other)
    if flower_note:
        msg = f"{msg} {flower_note}"
    log_append(state, msg, giver)
    import eventlog
    eventlog.add(
        state, "give", giver,
        {"item": item, "qty": given, "to": other, "tier": _moved_tier(moved)},
        rules=rules,
    )
    return True, msg


def legal_give_actions(state: dict, actor: str, rules: dict | None = None, crops: dict | None = None) -> list[str]:
    """`give <item> 1 to <name>` when a partner shares this tile and can take the item."""
    from inventory import pack_of, pack_space_for, stack_count, TOOLS, tool_tiers_in, item_label
    rules = rules or load_rules()
    crops = crops or load_crops()
    others = [p for p in known_players() if p != actor and players_share_tile(state, actor, p)]
    if not others:
        return []
    pack = pack_of(state, actor, rules)
    out: list[str] = []
    seen = set()
    for slot in pack or []:
        if not slot or not slot.get("item"):
            continue
        item = str(slot["item"])
        if item in seen:
            continue
        seen.add(item)
        tiers = tool_tiers_in(pack, item) if item in TOOLS else [None]
        mixed = item in TOOLS and len(tiers) > 1
        if not mixed:
            tiers = [None]
        for other in others:
            who = display_name(other)
            for tier in tiers:
                have = stack_count(pack, item, tier)
                if have < 1:
                    continue
                if not pack_space_for(state, other, item, 1, rules):
                    continue
                if mixed:
                    noun = f"{tier} {item.replace('_', ' ')}"
                else:
                    noun = item.replace("_", " ")
                cmd = f"give {noun} 1 to {who}"
                out.append(cmd)
                if have > 1 and pack_space_for(state, other, item, have, rules):
                    out.append(f"give {noun} all to {who}")
    return out


def take_drop_actions(verb: str, item: str, have: int, *, room_for=None) -> list[str]:
    """Legal take/drop commands. Counts are always explicit so a label cannot lie.

    `take X all` is listed when at least one item fits, even if the whole
    stack does not: taking all now moves as many as the backpack can hold.
    """
    if have < 1:
        return []
    actions = []
    if room_for is None or room_for(1):
        actions.append(f"{verb} {item} 1")
    if have > 1 and (room_for is None or room_for(1)):
        actions.append(f"{verb} {item} all")
    return actions


def _tier_take_actions(stacks, actor, state: dict, rules: dict) -> list[str]:
    """`take <tier> <tool> 1` for tools sitting in the chest or on the ground in 2+ tiers."""
    from inventory import TOOLS, pack_space_for, tool_tiers_in
    items = {str(slot["item"]) for slot in stacks or [] if slot and slot.get("item") in TOOLS}
    out: list[str] = []
    for item in items:
        found = tool_tiers_in(stacks, item)
        if len(found) < 2 or not pack_space_for(state, actor, item, 1, rules):
            continue
        for tier in found:
            out.append(f"take {tier} {item.replace('_', ' ')} 1")
    return out


def _tier_drop_actions(stacks, actor, state: dict, rules: dict) -> list[str]:
    """`drop <tier> <tool> 1` when the pack holds the same tool in 2+ tiers."""
    from inventory import TOOLS, tool_tiers_in
    items = {str(slot["item"]) for slot in stacks or [] if slot and slot.get("item") in TOOLS}
    out: list[str] = []
    for item in items:
        found = tool_tiers_in(stacks, item)
        if len(found) < 2:
            continue
        for tier in found:
            out.append(f"drop {tier} {item.replace('_', ' ')} 1")
    return out


def _mixed_tool_items(stacks) -> set[str]:
    from inventory import TOOLS, tool_tiers_in
    items = {str(slot["item"]) for slot in stacks or [] if slot and slot.get("item") in TOOLS}
    return {item for item in items if len(tool_tiers_in(stacks, item)) > 1}


def take_item(state: dict, item, n, player: str, rules: dict | None = None, crops: dict | None = None) -> tuple[bool, str]:
    """Move items from the cabin chest, stall, or current tile into the pack."""
    from inventory import (
        normalize_item,
        parse_item_and_count,
        pack_space_for,
        remove_from_chest,
        add_to_pack,
        item_name,
        chest_of,
        stack_count,
        sync_inventory_view,
        can_use_ground,
    )
    rules = rules or load_rules()
    crops = crops or load_crops()
    from cabin import player_at_cabin_tile
    from town import is_player_at_stall, remove_from_stall, stall_of, stall_item_count
    if is_player_at_stall(state, player):
        return _take_from_stall(state, item, n, player, rules, crops)
    if can_use_ground(state, player):
        return _take_from_ground(state, item, n, player, rules, crops)
    if not player_at_cabin_tile(state, player, "chest"):
        return False, (
            "The chest is inside the cabin. Walk to the chest to take something, "
            "or to the market stall in town to take unsold goods back."
        )
    from inventory import requested_tier
    tier = requested_tier(item)
    if isinstance(item, list):
        item, n, err = parse_item_and_count(item)
        if err:
            return False, err
    else:
        item = normalize_item(str(item)) or str(item).strip().lower()
        count, err = _parse_count(n)
        if err:
            return False, err
        n = count
    from inventory import prefer_available_stock, ground_of, player_ground_place, pack_space_count, resolve_move_tier
    place = player_ground_place(state, player)
    ground_stacks = []
    if place:
        area_g, row_g, col_g, floor_g = place
        ground_stacks = ground_of(state, area_g, row_g, col_g, floor_g, rules)
    item = prefer_available_stock(item, [chest_of(state, rules), ground_stacks], crops, rules)
    tier, err = resolve_move_tier(
        item, list(chest_of(state, rules)) + list(ground_stacks),
        tier, "take", crops, rules, state, "here",
    )
    if err:
        return False, err
    have_chest = stack_count(chest_of(state, rules), item, tier)
    have_ground = stack_count(ground_stacks, item, tier) if ground_stacks else 0
    have = have_chest + have_ground
    taking_all = _is_all_count(n)
    if tier and have < 1:
        return False, f"There's no {tier} {item_name(item, 1, crops, rules, state=state).split(' ', 1)[-1]} here to take."
    if taking_all:
        n = min(have, pack_space_count(state, player, item, rules))
        if have >= 1 and n < 1:
            return False, f"{display_name(player)}'s backpack has no room for {item_name(item, have, crops, rules, state=state)}."
    if n < 1 or have < 1:
        return False, "The chest doesn't have that item."
    if not taking_all and not pack_space_for(state, player, item, n, rules):
        return False, f"{display_name(player)}'s backpack has no room for {item_name(item, n, crops, rules, state=state)}."
    if have < n:
        if have_chest and not have_ground:
            return False, f"The chest only has {item_name(item, have, crops, rules, state=state)}."
        return False, f"Only {item_name(item, have, crops, rules, state=state)} here."
    from_chest = min(n, have_chest)
    from_ground = n - from_chest
    # Move whole stacks so each tool keeps its own forge tier.
    from inventory import (
        remove_stacks_from_chest, remove_stacks_from_ground, add_stacks_to_pack,
        add_stacks_to_chest, add_stacks_to_ground,
    )
    removed_chest = 0
    removed_ground = 0
    taken_stacks: list = []
    if from_chest:
        got = remove_stacks_from_chest(state, item, from_chest, rules, tier=tier)
        removed_chest = sum(int(s.get("count") or 0) for s in got)
        taken_stacks.extend(got)
    if from_ground:
        area_g, row_g, col_g, floor_g = place
        got = remove_stacks_from_ground(
            state, area_g, row_g, col_g, item, from_ground, floor=floor_g, rules=rules, tier=tier
        )
        removed_ground = sum(int(s.get("count") or 0) for s in got)
        taken_stacks.extend(got)
    removed = removed_chest + removed_ground
    left_stacks = add_stacks_to_pack(state, player, taken_stacks, rules)
    leftover = sum(int(s.get("count") or 0) for s in left_stacks)
    if leftover:
        # Should not happen after the space check; put leftover back, chest first.
        back_chest = leftover
        if removed_chest:
            add_stacks_to_chest(state, left_stacks, rules)
            back_chest = 0
        elif place:
            area_g, row_g, col_g, floor_g = place
            add_stacks_to_ground(state, area_g, row_g, col_g, left_stacks, floor=floor_g, rules=rules)
            back_chest = 0
        removed -= leftover
        if leftover and removed_ground and back_chest == 0:
            pass
        if removed_chest:
            removed_chest = max(0, removed_chest - leftover)
        elif removed_ground:
            removed_ground = max(0, removed_ground - leftover)
    sync_inventory_view(state, rules)
    if removed <= 0:
        return False, "Nothing was taken."
    label = item_name(item, removed, crops, rules, state=state, tier=_moved_tier(taken_stacks))
    if removed_chest and removed_ground:
        msg = (
            f"{display_name(player)} takes {label} "
            f"({item_name(item, removed_chest, crops, rules, state=state)} from the chest, "
            f"{item_name(item, removed_ground, crops, rules, state=state)} from the ground)."
        )
    elif removed_ground:
        msg = f"{display_name(player)} picks up {label}."
    else:
        msg = f"{display_name(player)} takes {label} from the chest."
    if taking_all and have > removed:
        if have_chest - removed_chest > 0 and have_ground - removed_ground > 0:
            msg += " The rest stays here."
        elif have_chest - removed_chest > 0:
            msg += " The rest stays in the chest."
        else:
            msg += " The rest stays on the ground."
    log_append(state, msg, player)
    return True, msg


def _take_from_stall(state, item, n, player, rules, crops) -> tuple[bool, str]:
    from inventory import (
        normalize_item, parse_item_and_count, pack_space_for, add_to_pack,
        item_name, prefer_available_stock, sync_inventory_view,
    )
    from town import stall_of, remove_from_stall
    from inventory import stack_count
    if isinstance(item, list):
        item, n, err = parse_item_and_count(item)
        if err:
            return False, err
    else:
        item = normalize_item(str(item)) or str(item).strip().lower()
        count, err = _parse_count(n)
        if err:
            return False, err
        n = count
    item = prefer_available_stock(item, [stall_of(state)], crops, rules)
    have = stack_count(stall_of(state), item)
    from inventory import pack_space_count
    taking_all = _is_all_count(n)
    if taking_all:
        n = min(have, pack_space_count(state, player, item, rules))
        if have >= 1 and n < 1:
            return False, f"{display_name(player)}'s backpack has no room for {item_name(item, have, crops, rules, state=state)}."
    if n < 1 or have < 1:
        return False, "The stall doesn't have that item."
    if not taking_all and not pack_space_for(state, player, item, n, rules):
        return False, f"{display_name(player)}'s backpack has no room for {item_name(item, n, crops, rules, state=state)}."
    if have < n:
        return False, f"The stall only has {item_name(item, have, crops, rules, state=state)}."
    removed = remove_from_stall(state, item, n, rules)
    leftover = add_to_pack(state, player, item, removed, rules)
    if leftover:
        from town import add_to_stall
        add_to_stall(state, item, leftover, rules)
        removed -= leftover
    sync_inventory_view(state, rules)
    if removed <= 0:
        return False, "Nothing was taken."
    msg = f"{display_name(player)} takes {item_name(item, removed, crops, rules, state=state)} back from the stall."
    if taking_all and have > removed:
        msg += " The rest stays in the stall."
    log_append(state, msg, player)
    return True, msg


def drop_item(state: dict, item, n, player: str, rules: dict | None = None, crops: dict | None = None) -> tuple[bool, str]:
    """Move items from the pack into the cabin chest, the market stall, or the current tile."""
    from inventory import (
        normalize_item,
        parse_item_and_count,
        remove_from_pack,
        add_to_chest,
        item_name,
        pack_has,
        sync_inventory_view,
        can_use_ground,
    )
    rules = rules or load_rules()
    crops = crops or load_crops()
    from cabin import player_at_cabin_tile
    from town import is_player_at_stall, deposit_in_stall
    if is_player_at_stall(state, player):
        return deposit_in_stall(state, crops, item, n, player, rules)
    if can_use_ground(state, player):
        return _drop_on_ground(state, item, n, player, rules, crops)
    if not player_at_cabin_tile(state, player, "chest"):
        return False, (
            "The chest is inside the cabin. Walk to the chest to drop something, "
            "or to the market stall in town to leave goods for sale."
        )
    from inventory import requested_tier
    tier = requested_tier(item)
    if isinstance(item, list):
        item, n, err = parse_item_and_count(item)
        if err:
            return False, err
    else:
        item = normalize_item(str(item)) or str(item).strip().lower()
        count, err = _parse_count(n)
        if err:
            return False, err
        n = count
    from inventory import pack_of, stack_count, prefer_available_stock, resolve_move_tier
    item = prefer_available_stock(item, [pack_of(state, player, rules)], crops, rules)
    tier, err = resolve_move_tier(
        item, pack_of(state, player, rules), tier, "drop", crops, rules, state, "in the backpack",
    )
    if err:
        return False, err
    have = stack_count(pack_of(state, player, rules), item, tier)
    if _is_all_count(n):
        n = have
    if n < 1 or have < 1:
        return False, f"No {item_name(item, 1, crops, rules, state=state, tier=tier)} in the backpack."
    if have < n:
        return False, f"No {item_name(item, n, crops, rules, state=state, tier=tier)} in the backpack."
    from chest import chest_space_count, chest_is_built
    if not chest_is_built(state):
        return False, "There isn't a chest yet. Build one at the north-wall nook (row 1 col 2) for 8 wood."
    room = chest_space_count(state, item, rules)
    if room < 1:
        return False, "The chest is full. Take something out first."
    if n > room:
        if _is_all_count(n) or True:
            n = room
    from inventory import remove_stacks_from_pack, add_stacks_to_chest
    moved = remove_stacks_from_pack(state, player, item, n, rules, tier=tier)
    removed = sum(int(s.get("count") or 0) for s in moved)
    add_stacks_to_chest(state, moved, rules)
    sync_inventory_view(state, rules)
    msg = f"{display_name(player)} puts {item_name(item, removed, crops, rules, state=state, tier=_moved_tier(moved))} in the chest."
    log_append(state, msg, player)
    return True, msg


def _parse_item_request(item, n, crops, rules):
    from inventory import normalize_item, parse_item_and_count
    if isinstance(item, list):
        item, n, err = parse_item_and_count(item)
        if err:
            return None, None, err
        return item, n, None
    item = normalize_item(str(item)) or str(item).strip().lower()
    count, err = _parse_count(n)
    if err:
        return None, None, err
    return item, count, None


def _take_from_ground(state, item, n, player, rules, crops) -> tuple[bool, str]:
    from inventory import (
        pack_space_for, pack_space_count, add_to_pack, remove_from_ground,
        item_name, prefer_available_stock, stack_count, ground_of,
        player_ground_place, sync_inventory_view,
    )
    from inventory import requested_tier
    tier = requested_tier(item)
    item, n, err = _parse_item_request(item, n, crops, rules)
    if err:
        return False, err
    place = player_ground_place(state, player)
    if not place:
        return False, "There's nothing on the ground here to take."
    area, row, col, floor = place
    stacks = ground_of(state, area, row, col, floor, rules)
    item = prefer_available_stock(item, [stacks], crops, rules)
    from inventory import resolve_move_tier
    tier, err = resolve_move_tier(item, stacks, tier, "take", crops, rules, state, "on the ground here")
    if err:
        return False, err
    have = stack_count(stacks, item, tier)
    taking_all = _is_all_count(n)
    if tier and have < 1:
        return False, f"There's no {tier} {item_name(item, 1, crops, rules, state=state).split(' ', 1)[-1]} on the ground here."
    if taking_all:
        n = min(have, pack_space_count(state, player, item, rules))
        if have >= 1 and n < 1:
            return False, f"{display_name(player)}'s backpack has no room for {item_name(item, have, crops, rules, state=state)}."
    if n < 1 or have < 1:
        return False, (
            "There's nothing like that on the ground here. "
            "Walk to the chest inside the cabin, or to the market stall, "
            "to take stored goods."
        )
    if not taking_all and not pack_space_for(state, player, item, n, rules):
        return False, f"{display_name(player)}'s backpack has no room for {item_name(item, n, crops, rules, state=state)}."
    if have < n:
        return False, f"The ground only has {item_name(item, have, crops, rules, state=state)}."
    from inventory import remove_stacks_from_ground, add_stacks_to_pack, add_stacks_to_ground
    got = remove_stacks_from_ground(state, area, row, col, item, n, floor=floor, rules=rules, tier=tier)
    removed = sum(int(s.get("count") or 0) for s in got)
    left_stacks = add_stacks_to_pack(state, player, got, rules)
    leftover = sum(int(s.get("count") or 0) for s in left_stacks)
    if leftover:
        add_stacks_to_ground(state, area, row, col, left_stacks, floor=floor, rules=rules)
        removed -= leftover
    sync_inventory_view(state, rules)
    if removed <= 0:
        return False, "Nothing was taken."
    msg = f"{display_name(player)} picks up {item_name(item, removed, crops, rules, state=state, tier=_moved_tier(got))}."
    if taking_all and have > removed:
        msg += " The rest stays on the ground."
    log_append(state, msg, player)
    return True, msg


def _moved_tier(stacks) -> str | None:
    """The forge tier shared by moved tool stacks (for messages), else None."""
    tiers = {str((s or {}).get("tier") or "basic") for s in stacks or [] if s}
    return tiers.pop() if len(tiers) == 1 else None


def _drop_on_ground(state, item, n, player, rules, crops) -> tuple[bool, str]:
    from inventory import (
        pack_of, stack_count, prefer_available_stock, pack_has, remove_from_pack,
        add_to_ground, item_name, player_ground_place, sync_inventory_view,
    )
    from inventory import requested_tier
    tier = requested_tier(item)
    item, n, err = _parse_item_request(item, n, crops, rules)
    if err:
        return False, err
    place = player_ground_place(state, player)
    if not place:
        return False, "You can't leave things on the ground here."
    area, row, col, floor = place
    item = prefer_available_stock(item, [pack_of(state, player, rules)], crops, rules)
    from inventory import resolve_move_tier
    tier, err = resolve_move_tier(
        item, pack_of(state, player, rules), tier, "drop", crops, rules, state, "in the backpack",
    )
    if err:
        return False, err
    have = stack_count(pack_of(state, player, rules), item, tier)
    if _is_all_count(n):
        n = have
    if n < 1 or have < 1:
        return False, f"No {item_name(item, 1, crops, rules, state=state, tier=tier)} in the backpack."
    if have < n:
        return False, f"No {item_name(item, n, crops, rules, state=state, tier=tier)} in the backpack."
    from inventory import remove_stacks_from_pack, add_stacks_to_ground
    moved = remove_stacks_from_pack(state, player, item, n, rules, tier=tier)
    removed = sum(int(s.get("count") or 0) for s in moved)
    add_stacks_to_ground(state, area, row, col, moved, floor=floor, rules=rules)
    sync_inventory_view(state, rules)
    msg = f"{display_name(player)} drops {item_name(item, removed, crops, rules, state=state, tier=_moved_tier(moved))} on the ground."
    log_append(state, msg, player)
    return True, msg


def _cabin_item_counts(state: dict, rules: dict | None = None) -> dict[str, int]:
    """Items in the chest plus the backpacks of anyone currently at the cabin."""
    from inventory import pack_of, chest_of
    counts: dict[str, int] = {}
    if "chest" in state:
        for item, n in _counts_by_item(chest_of(state, rules)).items():
            counts[item] = counts.get(item, 0) + n
    else:
        # Pre-pack saves keep a shared inventory at the cabin.
        inv = state.get("inventory") or {}
        if isinstance(inv, dict):
            for item, n in inv.items():
                qty = int(n or 0)
                if item and qty > 0:
                    key = str(item)
                    counts[key] = counts.get(key, 0) + qty
    for name in known_players():
        if not is_player_in_cabin(state, name):
            continue
        slot = (state.get("players") or {}).get(name) or {}
        if "pack" not in slot:
            continue
        for item, n in _counts_by_item(pack_of(state, name, rules)).items():
            counts[item] = counts.get(item, 0) + n
    return counts


def recipe_ingredients_met(rec: dict, counts: dict[str, int]) -> bool:
    from inventory import recipe_ingredients
    for item, n in recipe_ingredients(rec):
        if item == "strawberry" and int(rec.get("berries") or 0):
            from inventory import JAM_BERRY_ITEMS
            if sum(counts.get(b, 0) for b in JAM_BERRY_ITEMS) < n:
                return False
            continue
        from inventory import SOUP_MUSHROOM_ITEMS, ingredient_group_items
        if item in SOUP_MUSHROOM_ITEMS:
            if sum(counts.get(m, 0) for m in SOUP_MUSHROOM_ITEMS) < n:
                return False
            continue
        group = ingredient_group_items(item)
        if group:
            if sum(counts.get(f, 0) for f in group) < n:
                return False
            continue
        if counts.get(item, 0) < n:
            return False
    return True


def pack_item_counts(state: dict, player: str | None, rules: dict | None = None) -> dict[str, int]:
    """Item counts in one player's backpack only."""
    from inventory import pack_of
    if not player:
        return {}
    rules = rules or load_rules()
    return dict(_counts_by_item(pack_of(state, player, rules)))


def recipe_ingredient_rows(
    rec: dict,
    counts: dict[str, int],
    crops: dict | None = None,
    rules: dict | None = None,
) -> list[dict]:
    """Have/need rows for a recipe, counted from the given inventory (usually the pack)."""
    from inventory import recipe_ingredients, item_name, JAM_BERRY_ITEMS, SOUP_MUSHROOM_ITEMS
    rows: list[dict] = []
    berry_need = int(rec.get("berries") or 0)
    for item, n in recipe_ingredients(rec):
        need = int(n)
        if item == "strawberry" and berry_need:
            have = sum(int(counts.get(b, 0) or 0) for b in JAM_BERRY_ITEMS)
            label = "a berry (strawberries or everbearing strawberries)" if need == 1 else f"{need} berries (strawberries or everbearing strawberries)"
            rows.append({"item": "berry", "need": need, "have": have, "label": label})
            continue
        if item in SOUP_MUSHROOM_ITEMS:
            have = sum(int(counts.get(m, 0) or 0) for m in SOUP_MUSHROOM_ITEMS)
            label = "a mushroom (wild or oyster)" if need == 1 else f"{need} mushrooms (wild or oyster)"
            rows.append({"item": "mushroom", "need": need, "have": have, "label": label})
            continue
        from inventory import ingredient_group_items, ingredient_group_label
        group = ingredient_group_items(item)
        if group:
            have = sum(int(counts.get(f, 0) or 0) for f in group)
            rows.append({"item": item, "need": need, "have": have, "label": ingredient_group_label(item, need)})
            continue
        have = int(counts.get(item, 0) or 0)
        label = item_name(item, need, crops, rules)
        rows.append({"item": item, "need": need, "have": have, "label": label})
    return rows


def format_ingredient_have_need(rows: list[dict]) -> str:
    bits = []
    for row in rows:
        bits.append(f"{row['label']} {int(row['have'])}/{int(row['need'])}")
    return ", ".join(bits)


def recipe_missing_from_pack(
    state: dict,
    rec: dict,
    player: str | None,
    rules: dict | None = None,
    crops: dict | None = None,
) -> list[str]:
    """Labels for ingredients still needed in the backpack."""
    rows = recipe_ingredient_rows(rec, pack_item_counts(state, player, rules), crops, rules)
    missing = []
    for row in rows:
        short = max(0, int(row["need"]) - int(row["have"]))
        if short:
            # Re-label with the shortfall count when possible.
            missing.append(row["label"] if int(row["have"]) == 0 else f"{short} more for {row['label']}")
    return missing


def recipe_is_craftable(
    state: dict,
    rec_id: str,
    player: str | None,
    rules: dict | None = None,
    crops: dict | None = None,
) -> bool:
    from inventory import recipes
    rules = rules or load_rules()
    rec = recipes(rules).get(rec_id)
    if not rec or not player:
        return False
    return recipe_ingredients_met(rec, pack_item_counts(state, player, rules))


def fish_dish_hint(text: str, rules: dict | None = None) -> str | None:
    """Help for 'craft grilled fish' or 'craft grilled sunfish': dishes are made per fish tier."""
    from fishing import FISH, FISH_TIER_OF, FISH_TIER_NAMES
    from inventory import TIER_DISH, recipes
    recs = recipes(rules)

    def dish_names(kind: str) -> str:
        return ", ".join(recs[TIER_DISH[t][kind]].get("name") or TIER_DISH[t][kind] for t in TIER_DISH if TIER_DISH[t][kind] in recs)

    words = " ".join(text.lower().replace("_", " ").split())
    kind = None
    fish_key = None
    if words in {"grilled fish", "fish chowder", "chowder", "sashimi", "fish sashimi", "grilled"}:
        kind = "grilled" if "grilled" in words else ("chowder" if "chowder" in words else "sashimi")
    else:
        for key in FISH:
            name = FISH[key]["name"]
            for k, form in (("grilled", f"grilled {name}"), ("sashimi", f"{name} sashimi"), ("chowder", f"{name} chowder")):
                if words == form:
                    kind, fish_key = k, key
    if kind is None:
        return None
    if fish_key:
        tier = FISH_TIER_OF[fish_key]
        return (
            f"Fish dishes are made by fish tier, not by species. A {FISH[fish_key]['name']} is a {FISH_TIER_NAMES[tier]}: "
            f"craft {recs[TIER_DISH[tier][kind]].get('name') or TIER_DISH[tier][kind]}."
        )
    return f"Fish dishes are made by fish tier. Try one of: {dish_names(kind)}."


def recipe_needs_stove(rec: dict | None) -> bool:
    """Most recipes need a fuelled stove. Sashimi is raw prep and does not."""
    return not bool(rec and rec.get("no_stove"))


def discovered_recipe_ids(state: dict, rules: dict | None = None) -> list[str]:
    from inventory import recipes, STARTING_DISCOVERED_RECIPES
    recs = recipes(rules)
    raw = state.get("discovered_recipes")
    found = []
    if isinstance(raw, list):
        for item in raw:
            key = str(item)
            if key in recs and key not in found and not recs[key].get("toss_only"):
                found.append(key)
    for item in STARTING_DISCOVERED_RECIPES:
        if item in recs and item not in found:
            found.append(item)
    return found


def mark_recipe_discovered(state: dict, rec_id: str, rules: dict | None = None) -> bool:
    from inventory import recipes
    recs = recipes(rules)
    if rec_id not in recs:
        return False
    found = discovered_recipe_ids(state, rules)
    if rec_id in found:
        state["discovered_recipes"] = found
        return False
    found.append(rec_id)
    state["discovered_recipes"] = found
    return True


def ensure_discovered_recipes(state: dict, rules: dict | None = None) -> bool:
    """Seed the starting book and discover any recipe whose ingredients are at the cabin."""
    from inventory import recipes, STARTING_DISCOVERED_RECIPES
    rules = rules or load_rules()
    recs = recipes(rules)
    before = list(state.get("discovered_recipes") or []) if isinstance(state.get("discovered_recipes"), list) else None
    found = discovered_recipe_ids(state, rules)
    changed = before != found
    counts = _cabin_item_counts(state, rules)
    for rec_id, rec in recs.items():
        if rec_id in found:
            continue
        if rec.get("toss_only"):
            continue
        if recipe_ingredients_met(rec, counts):
            found.append(rec_id)
            changed = True
    if state.get("discovered_recipes") != found:
        state["discovered_recipes"] = found
        changed = True
    return changed


def eat_split_phrase(item: str, crops: dict | None = None, rules: dict | None = None) -> str:
    """Short text for what eating an item gives: 'eat +20 fast, +37 slow, crash -8'."""
    from inventory import item_satiety
    sat = item_satiety(item, crops, rules)
    if sat is None:
        return ""
    fast, slow, crash = sat
    bits = []
    if fast:
        bits.append(f"+{fast} fast")
    if slow:
        bits.append(f"+{slow} slow")
    if crash:
        bits.append(f"crash -{crash}")
    return "eat " + (", ".join(bits) if bits else "+0 energy")


def format_recipe_book(
    state: dict,
    crops: dict | None = None,
    rules: dict | None = None,
    player: str | None = None,
) -> str:
    """Human text for the recipe book: discovered recipes and their ingredients."""
    from inventory import recipes, recipe_ingredients, item_name, item_label
    from cabin import player_at_cabin_tile
    rules = rules or load_rules()
    crops = crops or load_crops()
    ensure_discovered_recipes(state, rules)
    recs = recipes(rules)
    found = discovered_recipe_ids(state, rules)
    lines = ["Recipe book"]
    if not found:
        lines.append("  No recipes discovered yet.")
        return "\n".join(lines) + "\n"
    for rec_id in found:
        rec = recs.get(rec_id) or {}
        name = rec.get("name") or rec_id.replace("_", " ")
        rows = recipe_ingredient_rows(rec, pack_item_counts(state, player, rules), crops, rules)
        ings = format_ingredient_have_need(rows) if rows else "no extra ingredients"
        from inventory import recipe_is_sellable
        sell = rec.get("sell_price") if recipe_is_sellable(rec_id, rec) else None
        eat = rec.get("eat_energy")
        extra = []
        if sell is not None:
            extra.append(f"sells for {int(sell)}G")
        if eat is not None:
            extra.append(eat_split_phrase(rec_id, crops, rules))
        tail = f" ({'; '.join(extra)})" if extra else ""
        ready = ""
        missing = [row for row in rows if int(row["have"]) < int(row["need"])]
        if missing:
            ready = " Missing from the backpack — take them from the chest first."
        elif player and player_at_cabin_tile(state, player, "kitchen"):
            if recipe_needs_stove(rec) and not stove_is_fueled(state):
                ready = " The stove needs wood first."
            else:
                ready = " Ready to cook."
        lines.append(f"  {name}: {ings}.{tail}{ready}")
    return "\n".join(lines) + "\n"


def craft(state: dict, recipe, player: str, rules: dict | None = None, crops: dict | None = None) -> tuple[bool, str]:
    """Cook a recipe at the kitchen, using ingredients from the backpack only."""
    from inventory import (
        recipes,
        normalize_item,
        take_available,
        store_item,
        pack_space_for,
        item_name,
        item_count,
        pack_of,
        chest_of,
        stack_count,
        sync_inventory_view,
    )
    rules = rules or load_rules()
    crops = crops or load_crops()
    from cabin import player_at_cabin_tile
    if not player_at_cabin_tile(state, player, "kitchen"):
        return False, "Craft at the kitchen inside the cabin."
    key = normalize_item(str(recipe)) or str(recipe or "").strip().lower().replace(" ", "_")
    recs = recipes(rules)
    rec = recs.get(key)
    if rec is None:
        hint = fish_dish_hint(str(recipe or ""), rules)
        if hint:
            return False, hint
    if recipe_needs_stove(rec) and not stove_is_fueled(state):
        return False, "Load wood into the stove first. Take wood from the chest into your backpack, then stand at the kitchen and use: fuel stove"
    discovered_before = list(state.get("_discovered_before_action") or discovered_recipe_ids(state, rules))
    ensure_discovered_recipes(state, rules)
    if not rec:
        names = ", ".join(
            (recs[k].get("name") or k.replace("_", " "))
            for k in discovered_recipe_ids(state, rules)
        ) or "nothing yet"
        return False, f"Unknown recipe {recipe!r}. You can craft: {names}."
    from kitchen import known_recipe_ids
    if rec.get("toss_only"):
        return False, "Ingredient soup isn't a recipe. Toss ingredients that don't match a recipe and it makes ingredient soup."
    if key not in known_recipe_ids(state, player, rules):
        return False, f"You haven't found that recipe yet."
    # Ingredients must be in the backpack. The chest is not drawn from
    # (a later pantry upgrade will sit beside the stove for that).
    name = rec.get("name") or key.replace("_", " ")
    missing = recipe_missing_from_pack(state, rec, player, rules, crops)
    if missing:
        listed = ", ".join(missing)
        pronoun = "it" if len(missing) == 1 else "them"
        return False, (
            f"Can't cook {name}. Missing from the backpack: {listed}. "
            f"Take {pronoun} from the chest first."
        )
    needed = dict(rec.get("ingredients") or {})
    berry_need = int(rec.get("berries") or 0)
    from inventory import SOUP_MUSHROOM_ITEMS, JAM_BERRY_ITEMS, add_to_pack
    from inventory import ingredient_group_items, ingredient_group_label
    mushroom_need = 0
    group_needs: list[tuple[str, int]] = []
    for raw in list(needed):
        item = normalize_item(raw) or raw
        if item in SOUP_MUSHROOM_ITEMS:
            mushroom_need += int(needed.pop(raw))
        elif ingredient_group_items(raw):
            group_needs.append((str(raw).strip().lower(), int(needed.pop(raw))))
    taken: list[tuple[str, int]] = []

    def take(item: str, n: int) -> int:
        got = take_available(state, item, int(n), player, pack_only=True, rules=rules)
        if got:
            taken.append((item, got))
        return got

    def restore_taken() -> None:
        for item, n in reversed(taken):
            add_to_pack(state, player, item, n, rules)
        taken.clear()
        sync_inventory_view(state, rules)

    for item, n in needed.items():
        item = normalize_item(item) or item
        if take(item, int(n)) < int(n):
            restore_taken()
            return False, (
                f"Can't cook {name}. Missing from the backpack: {item_name(item, int(n), crops, rules)}. "
                "Take them from the chest first."
            )
    if berry_need:
        left = berry_need
        for berry in JAM_BERRY_ITEMS:
            if left <= 0:
                break
            left -= take(berry, left)
        if left > 0:
            restore_taken()
            return False, (
                f"Can't cook {name}. Missing from the backpack: "
                f"{berry_need} berries (strawberries or everbearing strawberries). "
                "Take them from the chest first."
            )
    if mushroom_need:
        left = mushroom_need
        for mushroom in SOUP_MUSHROOM_ITEMS:
            if left <= 0:
                break
            left -= take(mushroom, left)
        if left > 0:
            restore_taken()
            return False, (
                f"Can't cook {name}. Missing from the backpack: "
                f"{mushroom_need} mushrooms (wild or oyster). "
                "Take them from the chest first."
            )
    for group_key, group_need in group_needs:
        # The cheapest matching item goes in the pot first, so a rare catch or crop is kept.
        left = group_need
        for member in ingredient_group_items(group_key):
            if left <= 0:
                break
            left -= take(member, left)
        if left > 0:
            restore_taken()
            return False, (
                f"Can't cook {name}. Missing from the backpack: "
                f"{ingredient_group_label(group_key, group_need)}. Take them from the chest first."
            )
    # Result.
    leftover = store_item(state, key, 1, player, prefer="pack", rules=rules)
    where = "the chest" if leftover or not pack_space_for(state, player, key, 1, rules) else "the pack"
    # store_item with prefer pack already overflowed to chest, leftover is 0 then.
    # Determine where it landed: if pack has it now...
    from inventory import pack_has
    where = "the backpack" if pack_has(state, player, key, 1, rules) else "the chest"
    mark_recipe_discovered(state, key, rules)
    # Holding the ingredients at the cabin can discover it in ensure above; that still counts as new.
    discovered_new = key not in discovered_before
    from kitchen import grant_cooking_xp
    gained = grant_cooking_xp(state, player, "dish", rules)
    if discovered_new:
        gained += grant_cooking_xp(state, player, "discover", rules)
    msg = f"{display_name(player)} cooks {item_name(key, 1, crops, rules)} at the cabin ({where})."
    if discovered_new:
        msg += f" New recipe: {name}."
    if gained:
        msg += f" +{gained} cooking XP."
    log_append(state, msg, player)
    return True, msg


def is_end_turn_command(command: str) -> bool:
    is_end, _note = parse_end_turn_command(command)
    return is_end


def legal_actions(
    state: dict,
    crops: dict,
    player: str | None = None,
    rules: dict | None = None,
) -> list[str]:
    rules = rules or load_rules()
    migrate_state(state, rules)
    actor = normalize_player(player) or normalize_player(state.get("current_player"))
    current = normalize_player(state.get("current_player"))
    if actor and current and actor != current:
        return []
    energy = int(player_slot(state, actor)["energy"]) if actor else max_energy(rules)
    actions: list[str] = []
    from hills import (
        player_area, area_crossing, path_places, is_cabin_place,
        AREA_FARM, AREA_HILLS, AREA_MINE, AREA_CABIN, AREA_CELLAR, AREA_TOWN, iter_hills_tiles, get_hills_tile,
        has_grown_tree, has_forage, hills_tiles, is_mine_entrance_tile,
        finish_pending_tree_growth,
    )
    from town import (
        ensure_town, iter_town_tiles, is_player_at_stall, is_player_at_store,
        is_player_at_forge, stall_counts, stall_is_empty, stall_sell_price,
        instant_sell_energy,
    )
    ensure_town(state, rules)
    from cabin import (
        iter_cabin_tiles, is_farm_cabin_tile, player_at_cabin_tile, is_cabin_interior,
        cabin_tile_kind,
    )
    from cellar import iter_cellar_tiles
    from mine import (
        player_floor, iter_mine_tiles, get_mine_tile, tool_action_cost,
        pickaxe_unlocked, pickaxe_in_world, pickaxe_price, tool_tier,
        next_tool_tier, TIER_ORE, upgrade_ore_cost, FORGE_TOOLS, is_entrance_open,
    )
    here = player_where(state, actor) if actor else (CABIN_ROW, CABIN_COL)
    area = player_area(state, actor) if actor else AREA_FARM
    floor = player_floor(state, actor) if actor and area == AREA_MINE else None
    step = step_energy_for(state, actor, area, rules)
    step_here = 0 if area in {AREA_CABIN, AREA_CELLAR} else step
    for direction, delta in MOVE_DELTA.items():
        crossing = area_crossing(area, here[0], here[1], direction)
        if crossing:
            if energy >= step_here:
                if direction == "up":
                    actions.append("go north")
                elif direction == "down":
                    actions.append("go south")
                elif direction == "left":
                    actions.append("go west")
                elif direction == "right":
                    actions.append("go east")
            continue
        dest = (here[0] + delta[0], here[1] + delta[1])
        if in_bounds(*dest) and energy >= step_here:
            actions.append(f"move {direction}")
    if not is_cabin_place(area, *here):
        places = path_places(area, here, AREA_FARM, (CABIN_ROW, CABIN_COL))
        walk = step * len(places) if places else path_cost(here, (CABIN_ROW, CABIN_COL), rules)
        if places and energy >= walk:
            actions.append("go cabin")
    if is_farm_cabin_tile(area, *here) and energy >= step:
        actions.append("go town")
        actions.append("go hills")
    if area == AREA_HILLS:
        tile_iter = iter_hills_tiles(state) if hills_tiles(state) else []
    elif area == AREA_MINE and floor:
        tile_iter = iter_mine_tiles(state, floor, rules)
    elif area == AREA_CABIN:
        tile_iter = iter_cabin_tiles(state)
    elif area == AREA_CELLAR:
        tile_iter = iter_cellar_tiles(state)
    elif area == AREA_TOWN:
        tile_iter = iter_town_tiles(state)
    else:
        tile_iter = iter_tiles(state)
    for r, c, tile in tile_iter:
        if (r, c) == here:
            continue
        walk = 0 if area in {AREA_CABIN, AREA_CELLAR} else path_cost(here, (r, c), rules)
        if energy >= walk:
            actions.append(f"move to {r} {c}")
    r, c = here
    if area == AREA_HILLS:
        tile = get_hills_tile(state, r, c) if hills_tiles(state) else {"type": "grass"}
        finish_pending_tree_growth(tile, rules)
        if has_grown_tree(tile) and energy >= tool_action_cost(state, actor, "chop", rules):
            # List chop even without an axe or pack space so the command is
            # visible and chop() can print a specific refusal.
            actions.append("chop")
        if has_forage(tile) and energy >= energy_cost("forage", rules):
            from inventory import pack_space_for
            kind = (tile.get("forage") or {}).get("kind") or "wild_onion"
            if not actor or pack_space_for(state, actor, kind, 1, rules):
                actions.append("forage")
        if actor and energy >= energy_cost("plant", rules):
            from hills import tree_seed_species, tree_seed_seasons, autumn_sprout_candidates
            if (state.get("season") or "") in tree_seed_seasons(rules) and (r, c) in autumn_sprout_candidates(state):
                from inventory import pack_has
                for seed_item in tree_seed_species(rules):
                    if pack_has(state, actor, seed_item, 1, rules):
                        actions.append(f"plant {seed_item}")
        if is_mine_entrance_tile(r, c) and energy >= energy_cost("enter_mine", rules):
            from inventory import pack_has, TOOL_PICKAXE
            from gear import player_has_tool
            if is_entrance_open(state) or (actor and player_has_tool(state, actor, TOOL_PICKAXE, rules)):
                actions.append("enter mine")
        from hills import can_unearth_hills_tile
        if can_unearth_hills_tile(tile) and energy >= unearth_energy_cost(state, actor, rules, r, c):
            from inventory import pack_has, TOOL_SHOVEL
            from gear import player_has_tool
            if not actor or player_has_tool(state, actor, TOOL_SHOVEL, rules):
                actions.append(f"unearth {r} {c}")
        if actor and tile.get("type") == "pond":
            from fishing import fish_blocker, cast_energy
            if fish_blocker(state, actor, rules) is None and energy >= cast_energy(state, actor, rules):
                actions.append("fish")
        tile_type = tile.get("type")
        # Fall through: no other farm work in the hills.
    elif area == AREA_CABIN:
        from cabin import get_cabin_tile
        tile = get_cabin_tile(state, r, c)
        tile_type = tile.get("type")
    elif area == AREA_CELLAR:
        from cellar import get_cellar_tile
        tile = get_cellar_tile(state, r, c)
        tile_type = tile.get("type")
    elif area == AREA_TOWN:
        from town import get_town_tile
        tile = get_town_tile(state, r, c)
        tile_type = tile.get("type")
    elif area == AREA_MINE and floor:
        tile = get_mine_tile(state, floor, r, c, rules)
        tile_type = tile.get("type")
        from inventory import pack_has, TOOL_PICKAXE, pack_space_for
        from gear import player_has_tool
        if tile.get("rock") and energy >= tool_action_cost(state, actor, "mine", rules):
            if not actor or player_has_tool(state, actor, TOOL_PICKAXE, rules):
                actions.append("mine")
        if tile.get("ladder") == "open" and energy >= energy_cost("climb_down", rules):
            actions.append("climb down")
        if tile.get("exit") and energy >= energy_cost("climb_up", rules):
            actions.append("climb up")
            if floor == 1:
                actions.append("leave mine")
        if tile.get("lantern"):
            actions.append("rest")
        if tile.get("elevator"):
            from mine import elevator_legal_actions
            actions.extend(elevator_legal_actions(state, actor, floor, tile, energy, rules))
        from mine import slime_in_reach
        if actor and slime_in_reach(state, actor, rules):
            if energy >= energy_cost("strike", rules):
                actions.append("strike")
        if tile.get("drop"):
            # Legacy mine loot; migrate_ground folds this into the ground map.
            from inventory import migrate_ground
            migrate_ground(state, rules)
    else:
        tile = get_tile(state, r, c)
        tile_type = tile.get("type")
    if area == AREA_FARM and tile_type != "cabin" and actor:
        from fishing import dig_worms_blocker, dig_worms_energy
        if dig_worms_blocker(state, actor, rules) is None and energy >= dig_worms_energy(rules):
            actions.append("dig worms")
    if area == AREA_FARM and tile_type != "cabin":
        crop = tile.get("crop")
        withered = bool(crop and crop.get("stage") == "withered")
        if (not crop or withered) and (not tile.get("tilled") or withered):
            if energy >= tool_action_cost(state, actor, "till", rules):
                from inventory import pack_has, TOOL_HOE
                from gear import player_has_tool
                if not actor or player_has_tool(state, actor, TOOL_HOE, rules):
                    actions.append(f"till {r} {c}")
        if tile.get("tilled") and not crop:
            if energy >= energy_cost("plant", rules):
                from inventory import pack_has
                for kind, info in crops.get("crops", {}).items():
                    seed_key = stock_key(kind, info)
                    in_pack = pack_has(state, actor, seed_key, 1, rules) if actor else int(state["inventory"].get(seed_key, 0)) > 0
                    if state["season"] in info["seasons"] and in_pack:
                        actions.append(f"plant {r} {c} {kind}")
        if not tile.get("watered"):
            info = crop_info(crops, crop["kind"]) if crop and crop.get("kind") else {}
            dormant = crop_is_dormant(crop, info, state.get("season")) if crop else False
            spent = bool(crop and crop.get("stage") in {"withered", "frost_bitten"})
            if (not dormant) and (not spent) and energy >= tool_action_cost(state, actor, "water", rules):
                from inventory import pack_has, TOOL_CAN
                from gear import player_has_tool
                if not actor or player_has_tool(state, actor, TOOL_CAN, rules):
                    actions.append(f"water {r} {c}")
        if crop and crop_can_be_harvested(crop, crop_info(crops, crop.get("kind")), state, crops):
            from inventory import pack_space_for
            if not actor or pack_space_for(state, actor, crop.get("kind") or "item", 1, rules):
                actions.append(f"harvest {r} {c}")
        if withered:
            actions.append(f"harvest {r} {c}")
        if tile_has_weed(tile) and energy >= energy_cost("pluck", rules):
            actions.append(f"pluck {r} {c}")
        if crop and crop.get("kind") and energy >= unearth_energy_cost(state, actor, rules, r, c):
            from inventory import pack_has, TOOL_SHOVEL
            from gear import player_has_tool
            if not actor or player_has_tool(state, actor, TOOL_SHOVEL, rules):
                actions.append(f"unearth {r} {c}")
        if energy >= energy_cost("fertilize", rules) and not fertilizer_on_tile(tile, state, crops):
            from inventory import pack_of, chest_of, is_fertilizer
            bags = []
            if actor:
                for slot in pack_of(state, actor, rules):
                    if slot and is_fertilizer(slot.get("item")) and slot["item"] not in bags:
                        bags.append(slot["item"])
            else:
                for slot in chest_of(state, rules):
                    if slot and is_fertilizer(slot.get("item")) and slot["item"] not in bags:
                        bags.append(slot["item"])
            if len(bags) == 1:
                actions.append(f"fertilize {r} {c}")
            else:
                from inventory import FERTILIZERS
                for item in bags:
                    kind = FERTILIZERS[item]["kind"]
                    actions.append(f"fertilize {r} {c} {kind}")
        if energy >= energy_cost("herbicide", rules) and not herbicide_on_tile(tile, state, crops):
            from inventory import pack_of, pack_has, HERBICIDE, is_herbicide
            has_herb = False
            if actor and pack_has(state, actor, HERBICIDE, 1, rules):
                has_herb = True
            if has_herb:
                actions.append(f"herbicide {r} {c}")
        import sprinklers as _spr
        if _spr.tile_has_sprinkler(tile):
            placed = _spr.tile_sprinkler(tile)
            if placed and placed.get("tier") == "iron":
                actions.append(f"rotate sprinkler {r} {c}")
            if energy >= energy_cost("pick_up_sprinkler", rules):
                actions.append(f"pick up sprinkler {r} {c}")
        elif energy >= energy_cost("place_sprinkler", rules):
            from inventory import pack_of
            kinds = []
            if actor:
                for slot in pack_of(state, actor, rules):
                    if slot and _spr.is_sprinkler(slot.get("item")) and slot["item"] not in kinds:
                        kinds.append(slot["item"])
            for item in kinds:
                info = _spr.sprinkler_info(item) or {}
                actions.append(f"place {info.get('tier') or 'copper'} sprinkler {r} {c}")
    from inventory import (
        pack_of,
        pack_has,
        chest_of,
        recipes,
        item_eat_energy,
        item_sell_price,
        stack_count,
    )
    at_store = is_player_at_store(state, actor)
    at_stall = is_player_at_stall(state, actor)
    at_forge = is_player_at_forge(state, actor)
    if at_store:
        for kind, info in crops.get("crops", {}).items():
            if crop_for_sale(info, state.get("season"), day=state.get("day"), crops=crops):
                price = int(info["seed_price"])
                if int(state["gold"]) >= price:
                    actions.append(f"buy {kind} 1")
        from inventory import fertilizer_info
        for item in fertilizer_shop_items(state.get("season"), rules):
            info = fertilizer_info(item, rules)
            if info and int(state["gold"]) >= int(info["price"]):
                actions.append(f"buy {item} 1")
        from inventory import staple_shop_items, staple_info
        for item in staple_shop_items(rules, state.get("season")):
            info = staple_info(item, rules)
            if info and int(state["gold"]) >= int(info["price"]):
                actions.append(f"buy {item} 1")
        from inventory import equipment_shop_items, EQUIPMENT
        for item in equipment_shop_items(rules):
            # Always list equipment, even if gold is short, so the store can show the price.
            actions.append(f"buy {item} 1")
        from inventory import tool_shop_items
        for item in tool_shop_items(rules):
            actions.append(f"buy {item} 1")
        from inventory import material_shop_items
        for item in material_shop_items(rules):
            actions.append(f"buy {item} 1")
        from inventory import TOOL_PICKAXE, item_count, item_label
        from mine import pickaxe_count
        if pickaxe_unlocked(state) and pickaxe_count(state, rules) < 2:
            # Always list it once the entrance is found, even if gold is short,
            # so the store, look, and CLI can show the price. Up to two pickaxes.
            actions.append("buy pickaxe 1")
    if at_forge and actor and energy >= energy_cost("forge", rules):
        # Only tools the player carries (hands or backpack) can be forged.
        # Ore must be in the backpack too; the forge never pulls from the chest.
        from inventory import pack_has
        from mine import forge_ore_available
        for tool in FORGE_TOOLS:
            if not pack_has(state, actor, tool, 1, rules):
                continue
            nxt = next_tool_tier(tool_tier(state, tool, player=actor))
            if not nxt:
                continue
            ore = TIER_ORE[nxt]
            if forge_ore_available(state, actor, ore, rules) >= upgrade_ore_cost(rules):
                actions.append(f"forge {tool}")
    if at_stall and actor:
        from inventory import pack_space_for
        sellable = {}
        for slot in pack_of(state, actor, rules):
            if not slot:
                continue
            item = slot.get("item")
            if item and stall_sell_price(item, crops, rules) is not None:
                sellable[item] = sellable.get(item, 0) + int(slot.get("count") or 0)
        for item, have in sellable.items():
            if have > 0:
                actions.append(f"sell {item} 1")
                actions.extend(take_drop_actions("drop", item, have))
        for item, have in stall_counts(state, rules).items():
            if have > 0:
                actions.extend(take_drop_actions(
                    "take",
                    item,
                    have,
                    room_for=lambda n, item=item: pack_space_for(state, actor, item, n, rules),
                ))
        if not stall_is_empty(state):
            actions.append("sell now")
    if is_farm_cabin_tile(area, *here):
        actions.append("enter cabin")
    if is_cabin_interior(area):
        actions.append("leave cabin")
    if (
        player_at_cabin_tile(state, actor, "fireplace")
        and actor
        and not fireplace_is_fueled(state)
        and energy >= energy_cost("fuel_fireplace", rules)
        and available_wood(state, actor, rules, pack_only=True) >= comfort_fire_wood(rules)
    ):
        actions.append("fuel fireplace")
    if actor:
        import porch
        if porch.player_at_porch(state, actor):
            if porch.porch_light_is_lit(state):
                actions.append("put out porch light")
            elif porch.dusk_has_come(state, actor, rules):
                actions.append("light porch light")
    if (
        player_at_cabin_tile(state, actor, "kitchen")
        and actor
        and not stove_is_fueled(state)
        and energy >= energy_cost("fuel_stove", rules)
        and available_wood(state, actor, rules, pack_only=True) >= comfort_stove_wood(rules)
    ):
        actions.append("fuel stove")
    from chest import chest_is_built, player_at_build_tile, next_tier
    if actor and (not chest_is_built(state)) and player_at_build_tile(state, actor, rules):
        if energy >= energy_cost("build_chest", rules):
            actions.append("build chest")
    if actor and is_cabin_interior(area) and energy >= energy_cost("lay_floor", rules):
        from cabin import FLOOR_KINDS, cabin_floor_kind
        from inventory import pack_of, stack_count
        _pack = pack_of(state, actor, rules)
        for _fk in FLOOR_KINDS:
            if _fk != cabin_floor_kind(state) and stack_count(_pack, f"{_fk}_wood") >= 1:
                actions.append(f"lay {_fk} floor")
    from cellar import (
        cellar_is_built, player_at_build_tile as player_at_cellar_site,
        is_cellar_interior, player_at_cabin_stairs,
    )
    if actor and (not cellar_is_built(state)) and player_at_cellar_site(state, actor, rules):
        if energy >= energy_cost("build_cellar", rules):
            actions.append("build cellar")
    if actor and player_at_cabin_stairs(state, actor, rules):
        actions.append("enter cellar")
    import kotatsu as _kot
    _k = _kot.kotatsu_state(state)
    if actor and _kot._player_at_kotatsu(state, actor):
        if not _k.get("table_built"):
            actions.append("build kotatsu")
        if _k.get("present"):
            actions.append("treat kotatsu")
    if is_cellar_interior(area):
        actions.append("leave cellar")
    if actor and chest_is_built(state) and player_at_cabin_tile(state, actor, "chest"):
        if next_tier(state, rules) and energy >= energy_cost("upgrade_chest", rules):
            actions.append("upgrade chest")
    from creation import legal_table_actions
    from beds import legal_bed_actions

    if actor:
        actions.extend(legal_table_actions(state, actor, rules))
        actions.extend(legal_bed_actions(state, actor, rules))
        from gear import legal_wear_remove_actions
        actions.extend(legal_wear_remove_actions(state, actor, rules))
        actions.extend(legal_give_actions(state, actor, rules, crops))
        from rings import call_blocker, call_energy
        if energy >= call_energy(rules) and call_blocker(state, actor, rules) is None:
            actions.append("call ringbearer")
    if player_at_cabin_tile(state, actor, "chest"):
        from inventory import pack_space_for, ground_counts, player_ground_place, ground_of
        take_counts = dict(_counts_by_item(chest_of(state, rules)))
        place = player_ground_place(state, actor) if actor else None
        if place:
            area_g, row_g, col_g, floor_g = place
            for item, have in ground_counts(state, area_g, row_g, col_g, floor_g, rules).items():
                take_counts[item] = take_counts.get(item, 0) + have
        if actor:
            tier_stacks = list(chest_of(state, rules))
            if place:
                tier_stacks += list(ground_of(state, place[0], place[1], place[2], place[3], rules))
            mixed_take = _mixed_tool_items(tier_stacks)
            for item, have in take_counts.items():
                if item in mixed_take:
                    continue
                actions.extend(take_drop_actions(
                    "take",
                    item,
                    have,
                    room_for=lambda n, item=item: pack_space_for(state, actor, item, n, rules),
                ))
            # A tool stored in more than one forge tier can be taken by tier ("take copper hoe 1").
            actions.extend(_tier_take_actions(tier_stacks, actor, state, rules))
            pack_stacks = pack_of(state, actor, rules)
            mixed_drop = _mixed_tool_items(pack_stacks)
            for item, have in _counts_by_item(pack_stacks).items():
                if item in mixed_drop:
                    continue
                actions.extend(take_drop_actions("drop", item, have))
            actions.extend(_tier_drop_actions(pack_stacks, actor, state, rules))
        else:
            for item, have in take_counts.items():
                actions.extend(take_drop_actions("take", item, have))
    from inventory import can_use_ground, ground_counts, pack_space_for, player_ground_place, ground_of
    if actor and can_use_ground(state, actor):
        place = player_ground_place(state, actor)
        if place:
            area_g, row_g, col_g, floor_g = place
            ground_stacks = ground_of(state, area_g, row_g, col_g, floor_g, rules)
            mixed_take = _mixed_tool_items(ground_stacks)
            if energy >= take_ground_energy(rules):
                for item, have in ground_counts(state, area_g, row_g, col_g, floor_g, rules).items():
                    if item in mixed_take:
                        continue
                    actions.extend(take_drop_actions(
                        "take",
                        item,
                        have,
                        room_for=lambda n, item=item: pack_space_for(state, actor, item, n, rules),
                    ))
                actions.extend(_tier_take_actions(ground_stacks, actor, state, rules))
            pack_stacks = pack_of(state, actor, rules)
            mixed_drop = _mixed_tool_items(pack_stacks)
            for item, have in _counts_by_item(pack_stacks).items():
                if item in mixed_drop:
                    continue
                actions.extend(take_drop_actions("drop", item, have))
            actions.extend(_tier_drop_actions(pack_stacks, actor, state, rules))
    if player_at_cabin_tile(state, actor, "kitchen"):
        ensure_discovered_recipes(state, rules)
        if energy >= energy_cost("craft", rules):
            from inventory import recipes as _all_recipes
            _recs = _all_recipes(rules)
            _fueled = stove_is_fueled(state)
            from kitchen import known_recipe_ids
            for rec_id in known_recipe_ids(state, actor, rules):
                if (_recs.get(rec_id) or {}).get("toss_only"):
                    continue
                if not (_fueled or not recipe_needs_stove(_recs.get(rec_id))):
                    continue
                if recipe_is_craftable(state, rec_id, actor, rules, crops):
                    actions.append(f"craft {rec_id}")
    if actor:
        can_snack = int(player_slot(state, actor).get("snacks_eaten") or 0) < snacks_per_turn(rules)
        if can_snack:
            for slot in pack_of(state, actor, rules):
                if not slot:
                    continue
                item = slot.get("item")
                if item and item_eat_energy(item, crops, rules) is not None:
                    if eat_blocker(state, actor, item, crops, rules) is None:
                        actions.append(f"eat {item}")
            if player_at_cabin_tile(state, actor, "chest"):
                from inventory import is_recipe_item
                for slot in chest_of(state, rules):
                    if not slot:
                        continue
                    item = slot.get("item")
                    if item and item_eat_energy(item, crops, rules) is not None:
                        if eat_blocker(state, actor, item, crops, rules) is None:
                            actions.append(f"eat {item} chest")
        if not player_drank_herbal_tea(state, actor):
            if pack_has(state, actor, "herbal_tea", 1, rules):
                actions.append("drink herbal_tea")
            if player_at_cabin_tile(state, actor, "chest"):
                if stack_count(chest_of(state, rules), "herbal_tea") >= 1:
                    actions.append("drink herbal_tea chest")
    actions.append("end turn")
    partner = other_player(actor, rules)
    if partner:
        # Pass is always allowed, including when the partner is ready to end
        # the day: that hands the turn back and clears their ready vote.
        actions.append("pass turn")
    if partner and player_requested_carry(state, partner) and not is_player_in_cabin(state, partner):
        from hills import player_area
        if player_area(state, actor) == player_area(state, partner) and player_where(state, actor) == player_where(state, partner):
            places, _cost = carry_home_path(state, actor, rules)
            if places is not None:
                actions.append(f"carry {display_name(partner)} to bed")
    return actions


_ACTION_DESCRIPTOR = re.compile(r" \(([^()]*)\)\s*$")


def normalize_fish_bait_arg(raw: str | None) -> str | None:
    """'worm' / 'worms' / 'dough' / 'minnow' -> a bait item, else None."""
    from inventory import normalize_item
    from fishing import BAITS

    item = normalize_item(raw) if raw else None
    return item if item in BAITS else None


def strip_action_descriptor(command: str) -> str:
    """Remove a trailing '(descriptor)' so pasted look lines still parse.

    A trailing forge-tier tag such as `(copper)` is part of the command,
    not a look-line descriptor, and is left in place.
    """
    text = (command or "").strip()
    m = _ACTION_DESCRIPTOR.search(text)
    if not m:
        return text
    if m.group(1).strip().lower() in {"basic", "copper", "iron", "gold"}:
        return text
    return _ACTION_DESCRIPTOR.sub("", text).strip()


def action_item_phrase(
    item: str,
    crops: dict | None,
    rules: dict | None,
    count: int = 1,
    *,
    stock: bool = False,
    state: dict | None = None,
) -> str:
    """Command wording for an item. Buy/plant use stock=True so 'radish' is 'radish seed'."""
    from inventory import normalize_item, item_label, item_name, is_staple

    token = (item or "").strip()
    key = normalize_item(token) or token
    n = 2 if int(count) != 1 else 1
    if key.endswith("_seed"):
        kind = key[: -len("_seed")]
        return stock_label(kind, crop_info(crops, kind), n)
    if key.endswith("_seedling"):
        kind = key[: -len("_seedling")]
        return stock_label(kind, crop_info(crops, kind), n)
    if key.endswith("_crown") or key.endswith("_crowns"):
        kind = key[: -len("_crowns")] if key.endswith("_crowns") else key[: -len("_crown")]
        return stock_label(kind, crop_info(crops, kind), n)
    if (crops or {}).get("crops", {}).get(key) and not is_staple(key):
        if stock:
            return stock_label(key, crop_info(crops, key), n)
        labeled = item_name(key, n, crops, rules, state=state)
        return labeled.split(" ", 1)[-1] if labeled else key.replace("_", " ")
    return item_label(key, crops, rules, state=state)


def humanize_action_command(command: str, crops: dict | None = None, rules: dict | None = None, state: dict | None = None) -> str:
    """Spaced, crop-specific wording for the command part of a look line."""
    raw = strip_action_descriptor(command)
    parts = raw.split()
    if not parts:
        return raw
    verb = parts[0].lower()
    args = parts[1:]

    def is_rc(a, b) -> bool:
        return a.isdigit() and b.isdigit()

    if verb in {"till", "water", "harvest", "pluck", "unearth"}:
        return verb
    if verb == "fertilize":
        kind = None
        if len(args) == 1 and not args[0].isdigit():
            kind = args[0]
        elif len(args) >= 3:
            kind = args[2]
        return f"fertilize {kind}" if kind else "fertilize"
    if verb == "herbicide" or (verb == "apply" and args and args[0].lower() == "herbicide"):
        return "herbicide"
    if verb == "place" and "sprinkler" in " ".join(args).lower():
        return "place " + " ".join(a for a in args if not str(a).isdigit())
    if verb in {"rotate", "turn", "spin"} and "sprinkler" in " ".join(args).lower():
        return "rotate sprinkler"
    if (verb == "pick" and args and str(args[0]).lower() == "up" and "sprinkler" in " ".join(args).lower()) or (
        verb in {"pickup", "take"} and "sprinkler" in " ".join(args).lower()
    ):
        return "pick up sprinkler"
    def _phrase_count(count) -> int:
        if count is None:
            return 1
        if isinstance(count, str) and count.lower() == "all":
            return 2
        try:
            return 1 if int(count) == 1 else 2
        except (TypeError, ValueError):
            return 1

    if verb == "plant":
        if len(args) >= 3 and args[0].isdigit() and args[1].isdigit():
            kind = " ".join(args[2:])
            prefix = f"plant {args[0]} {args[1]} "
        else:
            kind = " ".join(args) if args else ""
            prefix = "plant "
        info = crop_info(crops, kind) if kind else None
        if kind and info:
            return f"{prefix}{stock_label(kind, info, 1)}".strip()
        from hills import tree_seed_species
        from inventory import normalize_item, item_label
        seed = normalize_item(kind) or kind
        if seed and seed in tree_seed_species(rules):
            return f"{prefix}{item_label(seed)}".strip()
        return f"{prefix}{kind}".strip()
    display_verb = verb
    if verb == "pick" and args and args[0].lower() == "up":
        display_verb = "pick up"
        verb = "take"
        args = args[1:]
    elif verb == "pickup":
        display_verb = "pick up"
        verb = "take"
    if verb == "give":
        item, count, who, err = parse_give_command(args)
        if err or not item:
            return raw
        phrase = action_item_phrase(
            " ".join(args[:args.index("to") if "to" in [a.lower() for a in args] else len(args)]),
            crops, rules, _phrase_count(count), state=state,
        )
        # Rebuild from the parsed item so a parenthetical tier still reads clearly.
        from inventory import requested_tier, item_name
        tier = requested_tier(args)
        phrase = action_item_phrase(item, crops, rules, _phrase_count(count), state=state)
        if tier and tier not in phrase:
            phrase = f"{tier} {phrase}"
        who_txt = display_name(who) if who else "them"
        return f"give {phrase} {count} to {who_txt}" if count is not None else f"give {phrase} to {who_txt}"
    if verb in {"take", "drop", "sell"}:
        if not args:
            return display_verb
        count = args[-1] if args[-1].isdigit() or args[-1].lower() == "all" else None
        item = " ".join(args[:-1] if count is not None else args)
        phrase = action_item_phrase(item, crops, rules, _phrase_count(count), state=state)
        return f"{display_verb} {phrase} {count}" if count is not None else f"{display_verb} {phrase}"
    if verb == "eat":
        from_chest = bool(args and args[-1].lower() == "chest")
        item = " ".join(args[:-1] if from_chest else args)
        phrase = action_item_phrase(item, crops, rules, 1, state=state)
        return f"eat {phrase} chest" if from_chest else f"eat {phrase}"
    if verb == "drink":
        from_chest = bool(args and args[-1].lower() == "chest")
        item = " ".join(args[:-1] if from_chest else args)
        phrase = action_item_phrase(item, crops, rules, 1, state=state)
        return f"drink {phrase} chest" if from_chest else f"drink {phrase}"
    if verb == "buy":
        count = args[-1] if args and (args[-1].isdigit() or args[-1].lower() == "all") else None
        item = " ".join(args[:-1] if count is not None else args)
        phrase = action_item_phrase(item, crops, rules, _phrase_count(count), stock=True, state=state)
        return f"buy {phrase} {count}" if count is not None else f"{verb} {phrase}"
    if verb == "craft":
        item = " ".join(args)
        phrase = action_item_phrase(item, crops, rules, 1, state=state)
        return f"craft {phrase}"
    return raw


def _energy_word(n: int) -> str:
    return f"{int(n)} energy"


def minutes_for_action(
    state: dict,
    player: str | None,
    verb: str,
    energy: int,
    rules: dict | None = None,
    area: str | None = None,
) -> int:
    """Minutes this action would charge, via daytime.action_minutes."""
    import daytime
    from hills import player_area as hills_player_area

    try:
        n = int(energy)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return 0
    actor = normalize_player(player) or ""
    if area is None and actor:
        area = hills_player_area(state, actor)
    start = daytime.player_minute(state, actor, rules) if actor else 0
    return int(daytime.action_minutes(state, actor, verb, n, start, area, rules))


def action_cost_phrase(
    state: dict,
    player: str | None,
    verb: str,
    energy: int,
    rules: dict | None = None,
    area: str | None = None,
) -> str:
    """Legal-action cost label using the same minute charge as play.

    Returns 'free' when no energy is spent, otherwise e.g. '5 energy, 5 min'.
    Includes the night-doubled minutes when action_minutes would double them.
    """
    try:
        n = int(energy)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return "free"
    minutes = minutes_for_action(state, player, verb, n, rules, area)
    # Always show minutes, including 0 min (Travel boots make walking take no time).
    return f"{_energy_word(n)}, {minutes} min"


def action_descriptor(
    command: str,
    state: dict,
    crops: dict,
    player: str | None = None,
    rules: dict | None = None,
) -> str:
    """Short deterministic result of a legal action. No advice."""
    from inventory import (
        pack_of,
        chest_of,
        stack_count,
        item_eat_energy,
        item_sell_price,
        recipe_ingredients,
        recipes,
        fertilizer_info,
        staple_info,
        is_fertilizer,
        is_staple,
        normalize_item,
        pack_space_for,
        FERTILIZERS,
    )

    rules = rules or load_rules()
    raw = strip_action_descriptor(command)
    parts = raw.split()
    if not parts:
        return ""
    verb = parts[0].lower()
    args = parts[1:]
    actor = normalize_player(player) or normalize_player(state.get("current_player"))
    here = player_where(state, actor) if actor else (CABIN_ROW, CABIN_COL)
    step = step_energy(rules)

    def bags_left(item: str) -> int:
        have = 0
        if actor:
            have += stack_count(pack_of(state, actor, rules), item)
        return max(0, have - 1)

    from hills import (
        normalize_direction, player_area as hills_player_area, area_crossing,
        path_places, AREA_FARM, AREA_HILLS, HILLS_GATE, chop_wood_range,
        forage_label, get_hills_tile,
    )
    from hills import AREA_CABIN as _DESC_CABIN
    actor_area = hills_player_area(state, actor) if actor else AREA_FARM
    step = step_energy_for(state, actor, actor_area, rules)
    step_here = 0 if actor_area == _DESC_CABIN else step

    def cost_word(energy: int, action: str | None = None) -> str:
        return action_cost_phrase(state, actor, action or verb, energy, rules, actor_area)

    if verb == "move" and args:
        if args[0] == "to" and len(args) >= 3:
            r, c, err = parse_row_col(args[1], args[2])
            if err:
                return ""
            steps = len(path_steps(here, (r, c)))
            cost = 0 if actor_area == _DESC_CABIN else steps * step
            if cost == 0:
                return "free"
            step_word = "step" if steps == 1 else "steps"
            return f"{steps} {step_word}, {cost_word(cost)}"
        direction = normalize_direction(args[0]) or args[0]
        crossing = area_crossing(actor_area, here[0], here[1], direction)
        if crossing:
            dest_area, dr, dc = crossing
            return f"to {dest_area} r{dr} c{dc}, {cost_word(step_here)}"
        delta = MOVE_DELTA.get(direction)
        if delta:
            dest = (here[0] + delta[0], here[1] + delta[1])
            paid = cost_word(step_here)
            return f"to r{dest[0]} c{dest[1]}, {paid}"
        return ""
    if verb == "enter" and args and args[0].lower() in {"cabin", "house", "home"}:
        return "steps inside, free"
    if verb == "leave" and (not args or args[0].lower() in {"cabin", "house", "home"}):
        return f"back to the farm cabin tile r{CABIN_ROW} c{CABIN_COL}, free"
    if verb == "go" and args and args[0] in {"cabin", "home", "house"}:
        places = path_places(actor_area, here, AREA_FARM, (CABIN_ROW, CABIN_COL))
        steps = len(places) if places else len(path_steps(here, (CABIN_ROW, CABIN_COL)))
        cost = steps * step
        step_word = "step" if steps == 1 else "steps"
        return f"to the cabin r{CABIN_ROW} c{CABIN_COL}, {steps} {step_word}, {cost_word(cost)}"
    if verb == "go" and args and args[0] in {"town", "market"}:
        from town import TOWN_ENTRANCE
        from hills import AREA_TOWN as _TOWN
        places = path_places(actor_area, here, _TOWN, TOWN_ENTRANCE)
        steps = len(places) if places else 1
        cost = steps * step
        step_word = "step" if steps == 1 else "steps"
        return f"to the market town, {steps} {step_word}, {cost_word(cost)}"
    if verb == "go" and args and args[0] in {"stall", "store", "forge"}:
        return f"to the {args[0]} in town"
    if verb == "sell" and args and " ".join(args).strip().lower() in {"now", "stall", "stall now", "now stall", "all", "everything"}:
        from town import instant_sell_energy
        return f"{cost_word(instant_sell_energy(rules))}, sell everything in the stall now"
    if verb == "go" and args and args[0] in {"north", "south", "east", "west", "hills", "hill"}:
        if args[0] in {"hills", "hill"}:
            direction = "up"
        else:
            direction = normalize_direction(args[0]) or args[0]
        crossing = area_crossing(actor_area, here[0], here[1], direction)
        if crossing:
            dest_area, dr, dc = crossing
            from hills import AREA_TOWN as _TOWN
            if dest_area == AREA_HILLS:
                label = "the hills"
            elif dest_area == _TOWN:
                label = "the market town"
            else:
                label = "the cabin"
            return f"to {label} r{dr} c{dc}, {cost_word(step)}"
        delta = MOVE_DELTA.get(direction)
        if delta:
            dest = (here[0] + delta[0], here[1] + delta[1])
            return f"to r{dest[0]} c{dest[1]}, {cost_word(step)}"
        return ""
    if verb == "chop":
        from mine import tool_action_cost
        from inventory import TOOL_AXE, stack_enchant
        from creation import enchant_info
        from gear import held_tool_slot
        lo, hi = chop_wood_range(rules)
        bonus = 0
        if actor:
            slot, _where, _idx = held_tool_slot(state, actor, TOOL_AXE)
            info = enchant_info(stack_enchant(slot), rules) or {}
            try:
                bonus = int(info.get("wood_bonus") or 0)
            except (TypeError, ValueError):
                bonus = 0
        lo, hi = lo + bonus, hi + bonus
        wood_label = "wood"
        if actor and actor_area == AREA_HILLS:
            from hills import tree_species
            from inventory import wood_item_for, MATERIALS
            sp = tree_species((get_hills_tile(state, here[0], here[1]) or {}).get("tree"))
            wood_label = MATERIALS[wood_item_for(sp)]["name"]
        wood_txt = f"+{lo} {wood_label}" if lo == hi else f"+{lo}-{hi} {wood_label}"
        return f"{cost_word(tool_action_cost(state, actor, 'chop', rules))}, {wood_txt}"
    if verb in {"mine", "break"}:
        from mine import tool_action_cost
        return cost_word(tool_action_cost(state, actor, "mine", rules))
    if verb == "fish" and not (args and args[0].lower() == "book"):
        from fishing import leftmost_bait, bait_name, cast_energy, bite_chance, pond_frozen
        bait = leftmost_bait(state, actor) if actor else None
        bits = [bait_name(bait) if bait else "no bait"]
        bits.append(cost_word(cast_energy(state, actor, rules)))
        if bait:
            bits.append(f"about {bite_chance(state, actor, bait, rules)}% bite")
        if pond_frozen(state):
            bits.append("ice fishing")
        return ", ".join(bits)
    if verb == "dig":
        from fishing import dig_worms_energy, worm_chance, worm_haul
        n = worm_haul(state, rules)
        return (
            f"{cost_word(dig_worms_energy(rules))}, about {worm_chance(state, rules)}% for "
            f"{n} worm{'s' if n != 1 else ''}"
        )
    if verb == "forage":
        kind = None
        if actor_area == AREA_HILLS:
            tile = get_hills_tile(state, here[0], here[1])
            kind = (tile.get("forage") or {}).get("kind")
        label = forage_label(kind) if kind else "forage"
        return f"{cost_word(energy_cost('forage', rules))}, +1 {label}"
    if verb in {"till", "water", "harvest", "pluck", "plant", "unearth", "fertilize"}:
        if verb in {"till", "water"}:
            from mine import tool_action_cost
            cost = tool_action_cost(state, actor, verb, rules)
        elif verb == "unearth":
            cost = unearth_energy_cost(state, actor, rules)
        else:
            cost = energy_cost(verb, rules)
        if verb == "unearth":
            r, c = here
            if len(args) >= 2 and args[0].isdigit():
                parsed = parse_row_col(args[0], args[1])
                if not parsed[2]:
                    r, c = parsed[0], parsed[1]
            from hills import player_area, AREA_HILLS, get_hills_tile, can_unearth_hills_tile
            if actor and player_area(state, actor) == AREA_HILLS:
                cost = unearth_energy_cost(state, actor, rules, r, c)
                tile = get_hills_tile(state, r, c)
                stage = ((tile or {}).get("tree") or {}).get("stage")
                name = "stump" if stage == "stump" else "mushroom log"
                if stage == "stump":
                    from hills import tree_species
                    from inventory import wood_item_for, MATERIALS
                    stump_wood = MATERIALS[wood_item_for(tree_species((tile or {}).get("tree")))]["name"]
                    return f"removes the stump, {cost_word(cost)}, +1 {stump_wood}"
                return f"removes the {name}, {cost_word(cost)}"
            tile = get_tile(state, r, c)
            crop = (tile or {}).get("crop") or {}
            kind = crop.get("kind")
            name = crop_name(kind, crop_info(crops, kind)) if kind else "plant"
            return f"removes {name}, untills, {cost_word(cost)}"
        if verb == "plant":
            kind = args[-1] if args else ""
            from hills import tree_seed_species
            species = tree_seed_species(rules).get(kind)
            if species:
                from inventory import item_label as _seed_label
                return f"{cost_word(cost)}, uses 1 {_seed_label(kind)}, grows a {species} tree"
            info = crop_info(crops, kind) or {}
            used = stock_label(kind, info, 1) if kind else "seed"
            return f"{cost_word(cost)}, uses 1 {used}"
        if verb == "fertilize":
            kind = None
            if len(args) == 1 and not args[0].isdigit():
                kind = args[0]
            elif len(args) >= 3:
                kind = args[2]
            item = None
            if kind:
                for key, info in FERTILIZERS.items():
                    if info.get("kind") == kind or key == kind or key == f"fertilizer_{kind}":
                        item = key
                        break
            elif actor:
                for slot in pack_of(state, actor, rules):
                    if slot and is_fertilizer(slot.get("item")):
                        item = slot["item"]
                        break
            info = fertilizer_info(item, rules) if item else None
            label = (info or {}).get("kind") or kind or "fertilizer"
            if item and FERTILIZERS.get(item, {}).get("name"):
                # "yield-boost fertilizer" -> "yield-boost"
                name = FERTILIZERS[item]["name"]
                label = name.replace(" fertilizer", "")
            left = bags_left(item) if item else 0
            bag_word = "bag" if left == 1 else "bags"
            return f"{label}, {left} {bag_word} left"
        if verb == "harvest":
            return "into the backpack" if cost == 0 else cost_word(cost)
        return cost_word(cost)
    if verb == "herbicide" or (verb == "apply" and args and args and str(args[0]).lower() == "herbicide"):
        return cost_word(energy_cost("herbicide", rules))
    if verb == "place" and "sprinkler" in " ".join(args).lower():
        return cost_word(energy_cost("place_sprinkler", rules))
    if verb in {"rotate", "turn", "spin"} and "sprinkler" in " ".join(args).lower():
        return "free" if energy_cost("rotate_sprinkler", rules) == 0 else cost_word(energy_cost("rotate_sprinkler", rules))
    if (verb == "pick" and args and str(args[0]).lower() == "up" and "sprinkler" in " ".join(args).lower()) or verb == "pickup":
        if "sprinkler" in " ".join(args).lower() or (verb == "pick"):
            return cost_word(energy_cost("pick_up_sprinkler", rules))
    if verb == "buy":
        count = 1
        if args and args[-1].isdigit():
            count = int(args[-1])
            item_tok = " ".join(args[:-1])
        else:
            item_tok = " ".join(args)
        item = normalize_item(item_tok) or normalize_kind(item_tok) or item_tok
        price = None
        from inventory import TOOL_PICKAXE
        if item == TOOL_PICKAXE:
            from mine import pickaxe_price
            price = pickaxe_price(rules) * count
            gold = int(state.get("gold") or 0)
            if gold < price:
                return f"{price}G (you have {gold}G)"
            return f"−{price}G, leaves {gold - price}G"
        from inventory import tool_shop_price, tool_shop_items
        if item in tool_shop_items(rules):
            unit = tool_shop_price(item, rules) or 0
            price = int(unit) * count
            gold = int(state.get("gold") or 0)
            if gold < price:
                return f"{price}G (you have {gold}G)"
            return f"−{price}G, leaves {gold - price}G"
        from inventory import material_shop_items, shop_wood_price
        if item in material_shop_items(rules):
            price = int(shop_wood_price(rules)) * count
            gold = int(state.get("gold") or 0)
            if gold < price:
                return f"{price}G (you have {gold}G)"
            return f"−{price}G, leaves {gold - price}G"
        from inventory import is_equipment, sleeping_bag_price, equipment_info, SLEEPING_BAG
        if is_equipment(item):
            unit = sleeping_bag_price(rules) if item == SLEEPING_BAG else int((equipment_info(item, rules) or {}).get("price") or 0)
            price = int(unit) * count
            gold = int(state.get("gold") or 0)
            if gold < price:
                return f"{price}G (you have {gold}G)"
            return f"−{price}G, leaves {gold - price}G"
        if is_staple(item):
            info = staple_info(item, rules) or {}
            price = int(info.get("price") or 0) * count
        elif is_fertilizer(item) or item in FERTILIZERS:
            info = fertilizer_info(item, rules) or FERTILIZERS.get(item) or {}
            price = int(info.get("price") or 0) * count
        else:
            kind = normalize_kind(item_tok) or item
            info = crop_info(crops, kind) or {}
            if info.get("seed_price") is not None:
                price = int(info["seed_price"]) * count
        if price is None:
            return ""
        left = int(state.get("gold") or 0) - price
        return f"−{price}G, leaves {left}G"
    if verb == "sell":
        from inventory import parse_item_and_count

        item, count, err = parse_item_and_count(args)
        if err or not item:
            item = normalize_item(" ".join(args[:-1] if args and args[-1].isdigit() else args)) or ""
            count = int(args[-1]) if args and args[-1].isdigit() else 1
        price = item_sell_price(item, crops, rules)
        if price is None:
            return ""
        gained = int(price) * int(count or 1)
        return f"+{gained}G"
    if verb == "give":
        item, count, who, err = parse_give_command(args)
        if err or not item or not who:
            return "free"
        from inventory import pack_space_for, pack_space_count, requested_tier, stack_count, pack_of
        if not pack_space_for(state, who, item, 1, rules):
            return f"{display_name(who)}'s backpack is full"
        return "free"
    if verb in {"take", "drop", "pick", "pickup"}:
        if verb == "pick" and args and args[0].lower() == "up":
            verb = "take"
            args = args[1:]
        elif verb == "pickup":
            verb = "take"
        count_tok = args[-1] if args else "1"
        item = normalize_item(" ".join(args[:-1] if args else [])) or (args[0] if args else "")
        from inventory import (
            pack_space_count, can_use_ground, ground_of, stack_count as inv_stack,
            player_ground_place,
        )
        from town import is_player_at_stall, stall_of
        from cabin import player_at_cabin_tile
        from inventory import requested_tier
        tier = requested_tier(args[:-1] if args else [])
        chest_have = stack_count(chest_of(state, rules), item, tier)
        pack_have = stack_count(pack_of(state, actor, rules), item, tier) if actor else 0
        stall_have = 0
        ground_have = 0
        at_stall = bool(actor and is_player_at_stall(state, actor))
        at_chest = bool(actor and player_at_cabin_tile(state, actor, "chest"))
        on_ground = bool(actor and can_use_ground(state, actor))
        if at_stall:
            stall_have = inv_stack(stall_of(state), item)
        if on_ground or at_chest:
            place = player_ground_place(state, actor)
            if place:
                area_g, row_g, col_g, floor_g = place
                ground_have = inv_stack(ground_of(state, area_g, row_g, col_g, floor_g, rules), item, tier)
        def _take_cost_phrase(desc: str) -> str:
            if verb != "take" or not on_ground or at_chest or at_stall:
                return desc
            cost = take_ground_energy(rules)
            billed = cost_word(cost, "take")
            return f"{desc}, {billed}" if desc else billed

        if verb == "take":
            if at_stall:
                have = stall_have
                where = "stall"
            elif at_chest:
                have = chest_have + ground_have
                where = "chest" if not ground_have else ("ground" if not chest_have else "chest")
            else:
                have = ground_have
                where = "ground"
            if str(count_tok).lower() == "all":
                n = have
                if actor:
                    n = min(have, pack_space_count(state, actor, item, rules))
                return _take_cost_phrase(f"takes {n}")
            n = int(count_tok) if str(count_tok).isdigit() else 1
            left = max(0, have - n)
            if left == 0:
                return _take_cost_phrase("leaves 0")
            if where != "ground":
                return _take_cost_phrase(f"leaves {left} in {where}")
            return _take_cost_phrase(f"leaves {left} on the ground")
        # drop
        if str(count_tok).lower() == "all":
            n = pack_have
        else:
            n = int(count_tok) if str(count_tok).isdigit() else 1
        if at_stall:
            return f"drops {n} at the stall"
        if on_ground:
            return f"drops {n} on the ground"
        if str(count_tok).lower() == "all":
            return f"drops {n}, chest will have {chest_have + n}"
        return f"chest will have {chest_have + n}"
    if verb == "eat":
        from_chest = bool(args and args[-1].lower() == "chest")
        item = normalize_item(" ".join(args[:-1] if from_chest else args)) or ""
        restore = item_eat_energy(item, crops, rules)
        if restore is None:
            return ""
        from inventory import item_satiety
        fast, slow, crash = item_satiety(item, crops, rules) or (int(restore), 0, 0)
        if actor:
            cap = player_base_cap(state, actor, rules)
            energy = int(player_slot(state, actor)["energy"])
            gained = min(int(fast), max(0, cap - energy))
        else:
            gained = int(fast)
        bits = [f"+{gained} energy"]
        if slow:
            bits.append(f"+{slow} slow")
        if crash:
            bits.append(f"crash -{crash}")
        return ", ".join(bits)
    if verb == "drink":
        return "+10 energy tomorrow if you sleep in the cabin"
    if verb == "repair" and args and " ".join(args).lower() in {"elevator", "lift", "stop", "platform"}:
        from mine import elevator_repair_cost
        from inventory import item_name as inv_item_name
        parts = " and ".join(inv_item_name(k, v, crops, rules, state=state) for k, v in elevator_repair_cost(rules).items()) or "materials"
        return f"{parts}, {cost_word(energy_cost('repair_elevator', rules))}"
    if verb in {"elevator", "ride"}:
        return cost_word(energy_cost("ride_elevator", rules))
    if verb == "build" and args and args[0].lower() == "table":
        from creation import table_build_cost
        from inventory import item_name as inv_item_name
        parts = " and ".join(inv_item_name(k, v, crops, rules, state=state) for k, v in table_build_cost(rules).items()) or "materials"
        return f"{parts}, {cost_word(energy_cost('build_table', rules))}"
    if verb == "build" and args and args[0].lower() == "chest":
        from chest import build_cost
        from inventory import item_name as inv_item_name
        parts = " and ".join(inv_item_name(k, v, crops, rules, state=state) for k, v in build_cost(rules).items()) or "materials"
        return f"{parts}, {cost_word(energy_cost('build_chest', rules))}"
    if verb == "build" and args and args[0].lower() == "cellar":
        from cellar import build_cost as cellar_build_cost
        from inventory import item_name as inv_item_name
        parts = " and ".join(inv_item_name(k, v, crops, rules, state=state) for k, v in cellar_build_cost(rules).items()) or "materials"
        return f"{parts}, {cost_word(energy_cost('build_cellar', rules))}"
    if verb == "enter" and args and args[0].lower() == "cellar":
        return "free"
    if verb == "leave" and args and args[0].lower() == "cellar":
        return "free"
    if verb == "build" and args and " ".join(args).lower() in {"bed", "single bed", "single beds"}:
        from beds import bed_build_cost
        from inventory import item_name as inv_item_name
        parts = " and ".join(inv_item_name(k, v, crops, rules, state=state) for k, v in bed_build_cost(rules).items()) or "materials"
        return f"{parts}, {cost_word(energy_cost('build_bed', rules))}"
    if verb == "build" and args and " ".join(args).lower() in {"double bed", "bed double"}:
        from beds import bed_upgrade_cost
        from inventory import item_name as inv_item_name
        parts = " and ".join(inv_item_name(k, v, crops, rules, state=state) for k, v in bed_upgrade_cost(rules).items()) or "materials"
        return f"{parts}, {cost_word(energy_cost('upgrade_bed', rules))}"
    if verb == "upgrade" and args and " ".join(args).lower() in {"bed", "double bed"}:
        from beds import bed_upgrade_cost
        from inventory import item_name as inv_item_name
        parts = " and ".join(inv_item_name(k, v, crops, rules, state=state) for k, v in bed_upgrade_cost(rules).items()) or "materials"
        return f"{parts}, {cost_word(energy_cost('upgrade_bed', rules))}"
    if verb == "upgrade" and args and args[0].lower() == "table":
        from creation import table_upgrade_cost
        from inventory import item_name as inv_item_name
        parts = " and ".join(inv_item_name(k, v, crops, rules, state=state) for k, v in table_upgrade_cost(rules).items()) or "materials"
        return f"{parts}, {cost_word(energy_cost('upgrade_table', rules))}"
    if verb == "craft" and args and "sprinkler" in " ".join(args).lower():
        import sprinklers as _spr
        from inventory import item_name as inv_item_name
        item = _spr.sprinkler_item_for(" ".join(args))
        cost = _spr.craft_cost(item) if item else {}
        parts = " and ".join(inv_item_name(k, v, crops, rules, state=state) for k, v in cost.items()) or "materials"
        return f"{parts}, {cost_word(energy_cost('craft_sprinkler', rules))}"
    if verb == "craft" and args and "runestone" in " ".join(args).lower() and "jam" not in " ".join(args).lower():
        from creation import runestone_recipe
        from inventory import item_name as inv_item_name
        rec = runestone_recipe(rules)
        return (
            f"{inv_item_name('runestone_ore', rec['ore'], crops, rules, state=state)}, "
            f"{cost_word(rec['energy'])}"
        )
    if verb == "carve":
        from rings import normalize_ring_request, promise_energy, self_reliance_energy
        from gear import PROMISE_RING
        from inventory import item_name as inv_item_name
        which = normalize_ring_request(args)
        if which == PROMISE_RING:
            return (
                f"{inv_item_name('pure_runestone_ore', 1, crops, rules, state=state)}, "
                f"{cost_word(promise_energy(rules))}, aurora night, both players at the table"
            )
        return (
            f"{inv_item_name('pure_runestone_ore', 1, crops, rules, state=state)}, "
            f"{cost_word(self_reliance_energy(rules))}, new moon night, adds +20 energy cap"
        )
    if verb == "call":
        from rings import call_energy
        cost = call_energy(rules)
        return "free, once a year, to your partner's side" if not cost else f"{cost_word(cost)}, once a year"
    if verb == "enchant":
        from creation import normalize_enchant, enchant_info, enchant_energy, ENCHANT_NIMBLE, ENCHANT_TRAVEL, PICKAXE_ENCHANTS
        text = " ".join(args).lower()
        kind = normalize_enchant(text)
        if kind is None:
            for prefix in ("pickaxe ", "the pickaxe ", "boots ", "the boots "):
                if text.startswith(prefix):
                    kind = normalize_enchant(text[len(prefix):])
                    break
        if kind is None and ("travel" in text):
            kind = ENCHANT_TRAVEL
        if kind is None and ("nimble" in text or text.strip() in {"boots"}):
            kind = ENCHANT_NIMBLE
        info = enchant_info(kind, rules) or {}
        need = int(info.get("runestones") or 0)
        from inventory import item_name as inv_item_name
        bits = [inv_item_name("runestone", need, crops, rules, state=state)] if need else []
        if info.get("skill_level"):
            skill = str(info.get("skill") or "mining")
            bits.append(f"{skill} {info['skill_level']}")
        if info.get("overall_level"):
            from xp import overall_cap
            bits.append(f"overall level {info['overall_level']} out of {overall_cap(rules)}")
        bits.append(cost_word(enchant_energy(kind, rules)))
        bits.append("aurora night")
        return ", ".join(bits)
    if verb == "craft":
        rec_id = normalize_item(" ".join(args)) or " ".join(args)
        rec = recipes(rules).get(rec_id) or {}
        cost = energy_cost("craft", rules)
        bits = []
        for item, n in recipe_ingredients(rec):
            from inventory import item_name as inv_item_name
            bits.append(inv_item_name(item, n, crops, rules))
        used = ", ".join(bits) if bits else "ingredients"
        return f"{cost_word(cost)}, uses {used}"
    if verb == "lay":
        from cabin import parse_floor_kind
        kind = parse_floor_kind(list(args)) or "matching"
        return f"{cost_word(energy_cost('lay_floor', rules))}, uses 1 {kind} wood"
    if verb == "fuel" or verb == "load":
        target = " ".join(args).lower()
        if verb == "load" or "stove" in target or target in {"wood", "kitchen"}:
            cost = energy_cost("fuel_stove", rules)
            need = comfort_stove_wood(rules)
        else:
            cost = energy_cost("fuel_fireplace", rules)
            need = comfort_fire_wood(rules)
        wood = "1 wood" if need == 1 else f"{need} wood"
        return f"{cost_word(cost)}, uses {wood}"
    if verb == "forge":
        from mine import next_tool_tier, tool_tier, tool_tier_energy
        from inventory import normalize_item, TOOL_CAN, TOOL_SHOVEL
        from mine import FORGE_TOOLS
        words = [w for w in args if w.lower() not in {"copper", "iron", "gold"}]
        raw = normalize_item(" ".join(words)) or " ".join(words).strip().lower().replace(" ", "_")
        aliases = {"can": TOOL_CAN, "wateringcan": TOOL_CAN, "watering_can": TOOL_CAN}
        tool = aliases.get(raw, raw)
        if tool not in FORGE_TOOLS:
            return cost_word(energy_cost("forge", rules))
        nxt = next_tool_tier(tool_tier(state, tool, player=actor))
        if not nxt:
            return "already gold-tier"
        if tool == TOOL_SHOVEL:
            from mine import tool_tier_energy as _tte
            base = energy_cost("unearth", rules)
            after = max(1, int(round(base * _tte(nxt, rules) / max(1, _tte("basic", rules)))))
            return (
                f"{cost_word(energy_cost('forge', rules))}, becomes {nxt}, "
                f"{after} energy to unearth"
            )
        return (
            f"{cost_word(energy_cost('forge', rules))}, becomes {nxt}, "
            f"{tool_tier_energy(nxt, rules)} energy to use"
        )
    if verb == "enter" and args and args[0].lower() == "mine":
        return cost_word(energy_cost("enter_mine", rules))
    if verb == "leave" and args and args[0].lower() == "mine":
        return cost_word(energy_cost("climb_up", rules))
    if verb == "climb":
        which = (args[0].lower() if args else "down")
        key = "climb_up" if which == "up" else "climb_down"
        return cost_word(energy_cost(key, rules))
    if verb == "strike":
        return cost_word(energy_cost("strike", rules))
    if verb == "rest":
        from mine import rest_energy_amount
        return f"+{rest_energy_amount(rules)} energy"
    if verb == "upgrade" and args and args[0].lower() == "chest":
        from chest import upgrade_cost
        from inventory import item_name as inv_item_name
        parts = " and ".join(
            inv_item_name(k, v, crops, rules, state=state) for k, v in upgrade_cost(state, rules).items()
        ) or "materials"
        return f"{parts}, {cost_word(energy_cost('upgrade_chest', rules))}"
    if verb == "end" and args and args[0].lower() == "turn":
        faint = pass_out_energy(rules)
        if actor and is_player_in_cabin(state, actor):
            cap = preview_wake_energy(state, actor, rules)
            desc = f"ready for bed, {cap} energy tomorrow; day turns when both are ready"
            if together_rest_applies(state, rules):
                desc += ", sleeping close tonight"
            return desc
        cap = preview_wake_energy(state, actor, rules) if actor else faint
        how = "sleeping bag" if actor and sleeps_in_sleeping_bag(state, actor, rules) else "pass out"
        return f"ready to end the day ({how}, {cap} energy); day turns when both are ready"
    if verb == "pass":
        partner = other_player(actor, rules) if actor else None
        who = display_name(partner) if partner else "the other player"
        return f"hand the turn to {who}"
    is_wh, who_raw = parse_walk_home_command(command)
    if is_wh:
        passenger = resolve_player_name(who_raw) if who_raw else None
        name = display_name(passenger) if passenger else (who_raw or "them")
        if actor:
            places, cost = carry_home_path(state, actor, rules)
            if places is None:
                return f"carry {name} to bed, double movement"
            return f"carry {name} to bed, double movement, {cost_word(cost)}"
        return f"carry {name} to bed, double movement"
    return ""


def format_legal_action(
    command: str,
    state: dict,
    crops: dict,
    player: str | None = None,
    rules: dict | None = None,
) -> str:
    display = humanize_action_command(command, crops, rules, state=state)
    desc = action_descriptor(command, state, crops, player, rules)
    if desc:
        return f"{display} ({desc})"
    return display


def described_legal_actions(
    state: dict,
    crops: dict,
    player: str | None = None,
    rules: dict | None = None,
) -> list[str]:
    rules = rules or load_rules()
    return [
        format_legal_action(cmd, state, crops, player, rules)
        for cmd in legal_actions(state, crops, player=player, rules=rules)
    ]


def _porch_after_action(
    state: dict,
    actor: str,
    verb: str,
    before: tuple | None,
    rules: dict | None = None,
    msg: str = "",
) -> str:
    """LUM-132: Lantern's Beckon for climbs, the elevator, and mine/cabin doors.

    Walking is handled inside the move functions. Any other successful action
    breaks the run of consecutive homeward steps.
    """
    import porch

    verb = (verb or "").strip().lower()
    if verb in {"move", "go", "walk"}:
        return msg
    if verb in porch.TRANSITION_VERBS and before is not None:
        after = porch.player_node(state, actor)
        if after != before:
            discount, streak = porch.beckon_path_discount(
                state, actor, [after], rules, start=before, commit=False
            )
            if discount > 0:
                slot = player_slot(state, actor)
                slot["energy"] = int(slot.get("energy") or 0) + discount
                msg = (msg or "") + porch.beckon_note(discount)
            porch.set_player_streak(state, actor, streak)
            return msg
    porch.set_player_streak(state, actor, 0)
    return msg


def do_action(
    state: dict,
    crops: dict,
    command: str,
    player: str | None = None,
    rules: dict | None = None,
) -> tuple[bool, str]:
    """Apply one command, then charge the actor's clock for it (see daytime.py).

    An action takes minutes_per_energy (2) game minutes per energy spent,
    doubled outdoors at night. Walking uses walk_minutes_per_energy (1): one
    tile is 5 energy and 5 minutes, and is not doubled at night. Staying
    awake for 24 hours passes you out where you stand for 12 hours.
    """
    rules = rules or load_rules()
    import daytime
    import eventlog

    words = str(command or "").strip().split()
    verb = words[0].lower() if words else ""
    actor = normalize_player(player) or normalize_player(state.get("current_player"))
    slot_before = (state.get("players") or {}).get(actor) if actor else None
    # One central hook: snapshot before, record what changed after (see eventlog.py).
    record = eventlog.begin(state, command, actor, rules)
    if (
        not actor
        or verb in daytime.FREE_VERBS
        or not isinstance(slot_before, dict)
        or slot_before.get("ended_turn")
    ):
        ok, msg = _do_action_core(state, crops, command, player, rules)
        if ok and actor:
            _porch_after_action(state, actor, verb, None, rules)
        record.finish(state, ok, msg)
        return ok, msg
    day_before = state.get("day")
    start_minute = daytime.player_minute(state, actor, rules)
    area_before = slot_before.get("area")
    try:
        energy_before = int(slot_before.get("energy") or 0)
    except (TypeError, ValueError):
        energy_before = 0
    import porch
    porch_before = porch.player_node(state, actor)
    ok, msg = _do_action_core(state, crops, command, player, rules)
    if ok and state.get("day") == day_before:
        msg = _porch_after_action(state, actor, verb, porch_before, rules, msg)
    slot = (state.get("players") or {}).get(actor)
    if not ok or state.get("day") != day_before or not isinstance(slot, dict) or slot.get("ended_turn"):
        record.finish(state, ok, msg)
        return ok, msg
    try:
        energy_after = int(slot.get("energy") or 0)
    except (TypeError, ValueError):
        energy_after = energy_before
    spent = max(0, energy_before - energy_after)
    if spent <= 0:
        record.finish(state, ok, msg)
        return ok, msg
    # Slow energy trickles (or a sugar crash bites) from the energy just spent.
    msg += apply_slow_energy_tick(state, actor, spent, rules)
    _minutes, passed_out = daytime.charge_action(
        state, actor, verb, spent, start_minute, area_before, rules
    )
    record.finish(state, ok, msg)
    if passed_out:
        slot["long_passout"] = True
        slot["passout_at"] = slot["minute"]
        hours = daytime.awake_passout(rules) // daytime.hour_minutes(rules)
        rest = daytime.pass_out_minutes(rules) // daytime.hour_minutes(rules)
        note = (
            f"{display_name(actor)} has been awake for {hours} hours and passes out "
            f"where they stand, and will sleep for {rest} hours where they fell."
        )
        log_append(state, note, actor)
        eventlog.add(
            state, "collapse", actor,
            {"reason": f"awake {hours} hours", "sleeps_hours": rest}, rules=rules,
        )
        end_ok, end_msg = end_turn(state, crops, actor, rules)
        return ok, f"{msg} {note} {end_msg}".strip()
    return ok, msg


def _do_action_core(
    state: dict,
    crops: dict,
    command: str,
    player: str | None = None,
    rules: dict | None = None,
) -> tuple[bool, str]:
    """Apply one command to the in-memory state. Does not load or save files."""
    rules = rules or load_rules()
    # Recipes already known before this command (migrate can discover from cabin ingredients).
    state["_discovered_before_action"] = list(discovered_recipe_ids(state, rules))
    migrate_state(state, rules)
    raw = strip_action_descriptor((command or "").strip())
    if not raw:
        return False, "Say what to do, like: water 1 2"
    parts = raw.split()
    verb = parts[0].lower()
    args = parts[1:]
    if verb == "look":
        return True, "look"
    if verb in {"recipes", "recipe", "cookbook"}:
        ensure_discovered_recipes(state, rules)
        return True, format_recipe_book(state, crops, rules, player=player)
    if verb in {"fishbook", "fish_book"} or (verb == "fish" and [a.lower() for a in args] == ["book"]):
        from fishing import format_fish_book
        return True, format_fish_book(state, rules)
    if verb == "sleep":
        return (
            False,
            "The day advances when both players are ready to end the turn. Use: end turn",
        )
    if verb in {"new", "reset"}:
        return False, 'To start a new farm, run: python3 cli.py new "Farm name"'

    ensure_discovered_recipes(state, rules)
    actor, err = parse_player(player)
    if err or not actor:
        return False, "Say who is acting with --player " + " or --player ".join(known_players()) + "."

    from autopass import maybe_apply_autopass, player_is_back

    current = normalize_player(state.get("current_player"))
    if current != actor:
        maybe_apply_autopass(state, crops, rules)
        current = normalize_player(state.get("current_player"))
        if current != actor:
            return False, f"It's {display_name(current)}'s turn right now."

    # Any action by this player ends a break and counts as being back.
    player_is_back(state, actor)

    is_end, note = parse_end_turn_command(raw)
    if is_end:
        return end_turn(state, crops, actor, rules, note=note)

    is_pass, pass_note = parse_pass_turn_command(raw)
    if is_pass:
        return pass_turn(state, crops, actor, rules, note=pass_note)

    if verb == "dev":
        from devcmds import handle_dev_command

        return handle_dev_command(state, crops, actor, args, raw=raw, rules=rules)

    is_walk_home, who_home = parse_walk_home_command(raw)
    if is_walk_home:
        return walk_player_home(state, actor, who_home, rules)

    if verb in {"move", "go", "walk"}:
        return do_move_command(state, actor, verb, args, rules)

    if verb == "eat":
        parts = list(args)
        from_chest = False
        if len(parts) >= 2 and parts[-2].lower() == "from" and parts[-1].lower() == "chest":
            from_chest = True
            parts = parts[:-2]
        elif parts and parts[-1].lower() == "chest":
            from_chest = True
            parts = parts[:-1]
        elif (
            (len(parts) >= 2 and parts[-2].lower() == "from" and parts[-1].lower() == "shop")
            or (parts and parts[-1].lower() == "shop")
        ):
            return False, (
                "You can't eat from the shop. Buy it first, then eat it "
                "from your backpack or the chest."
            )
        if not parts:
            return False, "Usage: eat <food>   example: eat strawberry jam"
        return eat(state, crops, " ".join(parts), actor, rules, from_chest=from_chest)

    if verb == "drink":
        parts = list(args)
        from_chest = False
        if len(parts) >= 2 and parts[-2].lower() == "from" and parts[-1].lower() == "chest":
            from_chest = True
            parts = parts[:-2]
        elif parts and parts[-1].lower() == "chest":
            from_chest = True
            parts = parts[:-1]
        elif (
            (len(parts) >= 2 and parts[-2].lower() == "from" and parts[-1].lower() == "shop")
            or (parts and parts[-1].lower() == "shop")
        ):
            return False, (
                "You can't drink from the shop. Buy it first, then drink it "
                "from your backpack or the chest."
            )
        if not parts:
            return False, "Usage: drink herbal tea"
        return drink(state, crops, " ".join(parts), actor, rules, from_chest=from_chest)

    # Sprinkler pickup must run before "pick up" is aliased to chest/ground take.
    import sprinklers as _sprinklers
    joined_cmd = " ".join([verb] + [str(a) for a in args]).lower()
    here_r, here_c = player_where(state, actor)
    here_tile = get_tile(state, here_r, here_c) if in_bounds(here_r, here_c) else None

    def _plot_rc(extra):
        """Optional row col at the start or end of extra; otherwise the tile we stand on."""
        extra = list(extra)
        if len(extra) >= 2:
            rr, cc, err = parse_row_col(extra[0], extra[1])
            if not err:
                return rr, cc, extra[2:], None
            rr, cc, err = parse_row_col(extra[-2], extra[-1])
            if not err:
                return rr, cc, extra[:-2], None
        return here_r, here_c, extra, None

    if joined_cmd.replace("pickup", "pick up").startswith("pick up sprinkler") or (
        verb in {"take", "pickup"} and args and "sprinkler" in " ".join(str(a) for a in args).lower()
        and here_tile is not None and _sprinklers.tile_has_sprinkler(here_tile)
    ):
        rest = args[1:] if verb == "pick" and args and str(args[0]).lower() == "up" else args
        # Drop a leading "sprinkler" / "the sprinkler".
        while rest and str(rest[0]).lower() in {"sprinkler", "the"}:
            rest = rest[1:]
        r, c, rest, err = _plot_rc(rest)
        stood = _must_stand_here(state, actor, r, c)
        if stood:
            return False, stood
        cost = energy_cost("pick_up_sprinkler", rules)
        energy = int(player_slot(state, actor)["energy"])
        if cost > energy:
            return False, energy_short_message("pick_up_sprinkler", cost, energy)
        ok, msg = _sprinklers.pick_up_sprinkler(state, crops, r, c, actor, rules)
        if ok and cost:
            player_slot(state, actor)["energy"] = energy - cost
        return ok, msg

    if verb in {"rotate", "turn", "spin"} and args and "sprinkler" in " ".join(str(a) for a in args).lower():
        rest = list(args)
        if rest and str(rest[0]).lower() in {"sprinkler", "the"}:
            rest = rest[1:]
        if rest and str(rest[0]).lower() == "sprinkler":
            rest = rest[1:]
        r, c, rest, err = _plot_rc(rest)
        stood = _must_stand_here(state, actor, r, c)
        if stood:
            return False, stood
        cost = energy_cost("rotate_sprinkler", rules)
        energy = int(player_slot(state, actor)["energy"])
        if cost > energy:
            return False, energy_short_message("rotate_sprinkler", cost, energy)
        ok, msg = _sprinklers.rotate_sprinkler(state, crops, r, c, actor, rules)
        if ok and cost:
            player_slot(state, actor)["energy"] = energy - cost
        return ok, msg

    if verb == "place" and "sprinkler" in " ".join(str(a) for a in args).lower():
        rest = [str(a) for a in args]
        r, c, rest, err = _plot_rc(rest)
        # If the first words were a tier, _plot_rc may have stolen them only if numeric.
        stood = _must_stand_here(state, actor, r, c)
        if stood:
            return False, stood
        kind = " ".join(w for w in rest if w.lower() != "sprinkler") or None
        cost = energy_cost("place_sprinkler", rules)
        energy = int(player_slot(state, actor)["energy"])
        if cost > energy:
            return False, energy_short_message("place_sprinkler", cost, energy)
        ok, msg = _sprinklers.place_sprinkler(state, crops, r, c, kind, actor, rules)
        if ok and cost:
            player_slot(state, actor)["energy"] = energy - cost
        return ok, msg

    if verb == "apply" and args and str(args[0]).lower() == "herbicide":
        verb = "herbicide"
        args = args[1:]
    if verb == "herbicide":
        if len(args) >= 2:
            r, c, err = parse_row_col(args[0], args[1])
            if err:
                return False, err
        else:
            r, c = here_r, here_c
        stood = _must_stand_here(state, actor, r, c)
        if stood:
            return False, stood
        cost = energy_cost("herbicide", rules)
        energy = int(player_slot(state, actor)["energy"])
        if cost > energy:
            return False, energy_short_message("herbicide", cost, energy)
        ok, msg = apply_herbicide(state, crops, r, c, actor, rules)
        if ok and cost:
            player_slot(state, actor)["energy"] = energy - cost
        return ok, msg

    if verb == "pick" and args and args[0].lower() == "up":
        verb = "take"
        args = args[1:]
    elif verb == "pickup":
        verb = "take"

    # Slot commands from the chest window, before put is aliased to drop.
    if verb == "take" and args and str(args[0]).lower() == "chest" and len(args) >= 2 and str(args[1]).isdigit():
        from chest import take_from_chest_slot
        amount = args[2] if len(args) > 2 else "1"
        ok, msg = take_from_chest_slot(state, actor, args[1], amount, rules)
        return ok, msg
    if verb in {"put", "stow"} and args and str(args[0]).lower() == "pack" and len(args) >= 2 and str(args[1]).isdigit():
        from chest import put_from_pack_slot
        amount = args[2] if len(args) > 2 else "1"
        ok, msg = put_from_pack_slot(state, actor, args[1], amount, rules)
        return ok, msg

    if verb == "craft":
        joined = " ".join(args).lower()
        if args and "sprinkler" in joined:
            cost = energy_cost("craft_sprinkler", rules)
            energy = int(player_slot(state, actor)["energy"])
            if cost > energy:
                return False, energy_short_message("craft_sprinkler", cost, energy, verb="craft")
            ok, msg = _sprinklers.craft_sprinkler(state, actor, " ".join(args), rules, crops)
            if ok and cost:
                player_slot(state, actor)["energy"] = energy - cost
            return ok, msg
        if args and "runestone" in joined and "jam" not in joined:
            from creation import craft_runestone, runestone_recipe
            rec = runestone_recipe(rules)
            times = 1
            if args and str(args[-1]).isdigit():
                times = max(1, int(args[-1]))
            cost = rec["energy"] * times
            energy = int(player_slot(state, actor)["energy"])
            if cost > energy:
                return False, energy_short_message("craft_runestone", cost, energy, verb="craft")
            ok, msg = craft_runestone(state, actor, rules, crops, count=times)
            if ok and cost:
                player_slot(state, actor)["energy"] = energy - cost
            return ok, msg
    if verb == "enchant":
        from creation import enchant as do_enchant, normalize_enchant, enchant_energy, ENCHANT_NIMBLE, ENCHANT_TRAVEL
        text = " ".join(args).lower()
        kind = normalize_enchant(text)
        if kind is None:
            for prefix in ("pickaxe ", "the pickaxe ", "boots ", "the boots "):
                if text.startswith(prefix):
                    kind = normalize_enchant(text[len(prefix):])
                    break
        if kind is None and ("travel" in text):
            kind = ENCHANT_TRAVEL
        if kind is None and ("nimble" in text or text.strip() in {"boots"}):
            kind = ENCHANT_NIMBLE
        cost = enchant_energy(kind, rules) if kind else 0
        energy = int(player_slot(state, actor)["energy"])
        if cost > energy:
            return False, energy_short_message("enchant", cost, energy, verb="enchant")
        ok, msg = do_enchant(state, actor, args, rules, crops)
        if ok and cost:
            player_slot(state, actor)["energy"] = energy - cost
        if ok and cost:
            from xp import grant_xp, magic_enchant_xp
            grant_xp(state, actor, "magic", magic_enchant_xp(cost, rules), rules)
        return ok, msg
    if verb == "carve":
        from rings import (
            normalize_ring_request, carve_promise_ring, carve_self_reliance_ring,
            promise_energy, self_reliance_energy,
        )
        from gear import PROMISE_RING
        which = normalize_ring_request(args)
        if which is None:
            return False, "Usage: carve promise ring   or: carve ring of self-reliance"
        cost = promise_energy(rules) if which == PROMISE_RING else self_reliance_energy(rules)
        energy = int(player_slot(state, actor)["energy"])
        if cost > energy:
            return False, energy_short_message("carve", cost, energy, verb="carve")
        if which == PROMISE_RING:
            ok, msg = carve_promise_ring(state, actor, rules, crops)
        else:
            ok, msg = carve_self_reliance_ring(state, actor, rules, crops)
        if ok and cost:
            player_slot(state, actor)["energy"] = energy - cost
        return ok, msg
    if verb == "call":
        from rings import call_ringbearer, call_energy
        text = " ".join(args).lower().replace("'s", "").replace("-", " ")
        if "ringbearer" not in text and text.strip() not in {"ring", "partner"}:
            return False, "Usage: call ringbearer"
        cost = call_energy(rules)
        energy = int(player_slot(state, actor)["energy"])
        if cost > energy:
            return False, energy_short_message("call", cost, energy, verb="call")
        ok, msg = call_ringbearer(state, actor, rules)
        if ok and cost:
            player_slot(state, actor)["energy"] = energy - cost
        return ok, msg
    if verb == "equip":
        from gear import equip_from_pack, GEAR_SLOTS
        # equip pack 2 hands  /  equip pack 2 boots
        words = [w.lower() for w in args]
        if len(words) >= 3 and words[0] == "pack" and words[2] in GEAR_SLOTS:
            ok, msg = equip_from_pack(state, actor, words[1], words[2], rules)
            return ok, msg
        return False, "Usage: equip pack <slot> clothes|boots|hands|ring"
    if verb == "unequip":
        from gear import unequip_to_pack, GEAR_SLOTS
        kind = (args[0].lower() if args else "")
        if kind not in GEAR_SLOTS:
            return False, "Usage: unequip clothes|boots|hands|ring"
        ok, msg = unequip_to_pack(state, actor, kind, rules)
        return ok, msg
    if verb == "wear":
        from gear import wear_item
        ok, msg = wear_item(state, actor, args, rules)
        return ok, msg
    if verb == "remove":
        from gear import remove_item
        ok, msg = remove_item(state, actor, args, rules)
        return ok, msg

    if verb == "treat" and (not args or args[0].lower() in {"kotatsu", "cat", "the"}):
        import kotatsu
        ok, msg = kotatsu.give_treat(state, actor, args, rules, crops)
        return ok, msg
    if verb == "give":
        import kotatsu
        lowered = [a.lower() for a in args]
        if ("kotatsu" in lowered and kotatsu.kotatsu_present(state)):
            ok, msg = kotatsu.give_treat(state, actor, args, rules, crops)
            return ok, msg
        if not args:
            ok, msg = give_item_to_player(state, [], actor, rules, crops)
            return ok, msg
        ok, msg = give_item_to_player(state, args, actor, rules, crops)
        return ok, msg

    if verb == "put" and len(args) >= 2 and args[0].lower() == "out":
        import porch
        target = " ".join(a.lower() for a in args[1:] if a.lower() not in {"the", "cabin", "door"})
        if target in {"porch light", "porch lantern", "lantern", "porch"}:
            return porch.put_out_porch_light(state, actor, rules)
    if verb == "cook":
        from cabin import player_at_cabin_tile
        if not player_at_cabin_tile(state, actor, "kitchen"):
            return False, "Cook at the kitchen inside the cabin."
        cost = energy_cost("craft", rules)
        energy = int(player_slot(state, actor)["energy"])
        if cost > energy:
            return False, energy_short_message("craft", cost, energy, verb="cook")
        from kitchen import cook_toss
        choose = None
        rest = list(args)
        # Optional leading choice for sashimi vs grilled: "cook sashimi 1 minnow"
        if rest and rest[0].lower() in {"sashimi", "grilled"}:
            choose_word = rest[0].lower()
            rest = rest[1:]
        else:
            choose_word = None
        ok, msg = cook_toss(state, rest, actor, rules, crops, choose=choose_word)
        if ok and cost:
            player_slot(state, actor)["energy"] = energy - cost
        return ok, msg

    if verb in {"take", "drop", "put", "stow", "craft"}:
        if verb in {"put", "stow"}:
            verb = "drop"
        if verb == "take" and take_from_ground(state, actor):
            cost = take_ground_energy(rules)
            cost_label = "take_ground"
        else:
            cost = energy_cost(verb, rules)
            cost_label = verb
        energy = int(player_slot(state, actor)["energy"])
        if cost > energy:
            return False, energy_short_message(cost_label, cost, energy, verb=verb)
        if verb == "craft":
            if not args:
                return False, "Usage: craft <recipe>   example: craft strawberry jam"
            ok, msg = craft(state, " ".join(args), actor, rules, crops)
        elif not args:
            return False, f"Usage: {verb} <item> [count|all]   example: {verb} hoe 1"
        elif verb == "take":
            from mine import try_take_mine_drop
            handled, ok, msg = try_take_mine_drop(state, actor, args, rules)
            if not handled:
                ok, msg = take_item(state, args, None, actor, rules, crops)
        else:
            ok, msg = drop_item(state, args, None, actor, rules, crops)
        if ok and cost:
            player_slot(state, actor)["energy"] = energy - cost
        return ok, msg

    # Plot work is on the tile you're standing on. Coords are optional,
    # but if given they must be the current tile.
    here = player_where(state, actor)
    fert_kind = None
    if verb == "fertilize":
        # fertilize | fertilize <kind> | fertilize <row> <col> | fertilize <row> <col> <kind>
        if len(args) == 0:
            r, c = here
        elif len(args) == 1:
            r, c = here
            fert_kind = args[0]
        elif len(args) == 2:
            r, c, err = parse_row_col(args[0], args[1])
            if err:
                return False, err
        elif len(args) == 3:
            r, c, err = parse_row_col(args[0], args[1])
            if err:
                return False, err
            fert_kind = args[2]
        else:
            return False, "Usage: fertilize [kind]   or: fertilize <row> <col> [kind]"
        stood = _must_stand_here(state, actor, r, c)
        if stood:
            return False, stood
    plot_verbs = {"till", "plant", "water", "harvest", "pluck", "unearth"}
    if verb in plot_verbs:
        if verb == "plant":
            if len(args) >= 3 and args[0].isdigit() and args[1].isdigit():
                r, c, err = parse_row_col(args[0], args[1])
                if err:
                    return False, err
                kind = " ".join(args[2:])
            elif args:
                r, c = here
                kind = " ".join(args)
            else:
                return False, "Usage: plant <kind>   or: plant <row> <col> <kind>"
            stood = _must_stand_here(state, actor, r, c)
            if stood:
                return False, stood
        else:
            if len(args) == 0:
                r, c = here
            elif len(args) == 2:
                r, c, err = parse_row_col(args[0], args[1])
                if err:
                    return False, err
            else:
                return False, f"Usage: {verb}   or: {verb} <row> <col>"
            stood = _must_stand_here(state, actor, r, c)
            if stood:
                return False, stood

    cost_verb = verb
    if verb == "fuel" or verb == "load":
        target = " ".join(args).strip().lower()
        if verb == "load" or "stove" in target or target in {"wood", "kitchen"}:
            cost_verb = "fuel_stove"
        else:
            cost_verb = "fuel_fireplace"
    if verb == "enter":
        what = (args[0].lower() if args else "")
        if what in {"cabin", "house", "home"}:
            cost_verb = "enter_cabin"
        elif what == "cellar":
            cost_verb = "enter_cellar"
        else:
            cost_verb = "enter_mine"
    elif verb == "leave":
        what = (args[0].lower() if args else "")
        from hills import player_area as _leave_area, AREA_CABIN as _LEAVE_CABIN, AREA_CELLAR as _LEAVE_CELLAR
        if what in {"cabin", "house", "home"} or (not what and _leave_area(state, actor) == _LEAVE_CABIN):
            cost_verb = "leave_cabin"
        elif what == "cellar" or (not what and _leave_area(state, actor) == _LEAVE_CELLAR):
            cost_verb = "leave_cellar"
        else:
            cost_verb = "climb_up"
    elif verb == "climb" and args and args[0].lower() in {"down", "south"}:
        cost_verb = "climb_down"
    elif verb == "climb":
        cost_verb = "climb_up"
    elif verb in {"mine", "break"}:
        cost_verb = "mine"
    elif verb in {"strike", "hit", "attack"}:
        cost_verb = "strike"
    elif verb == "flee":
        cost_verb = "flee"
    elif verb == "build":
        what = " ".join(args).lower()
        if what == "table":
            cost_verb = "build_table"
        elif what in {"double bed", "bed double"}:
            cost_verb = "upgrade_bed"
        elif what in {"bed", "single bed", "single beds"}:
            cost_verb = "build_bed"
        elif what == "cellar":
            cost_verb = "build_cellar"
        else:
            cost_verb = "build_chest"
    elif verb == "upgrade":
        what = " ".join(args).lower()
        if what == "table":
            cost_verb = "upgrade_table"
        elif what in {"bed", "double bed"}:
            cost_verb = "upgrade_bed"
        else:
            cost_verb = "upgrade_chest"
    elif verb == "lay":
        cost_verb = "lay_floor"
    elif verb == "repair":
        cost_verb = "repair_elevator"
    elif verb in {"elevator", "ride"}:
        cost_verb = "ride_elevator"
    elif verb == "fish":
        cost_verb = "fish"
    elif verb == "dig":
        cost_verb = "dig_worms"
    if cost_verb in {"enter_cabin", "leave_cabin", "enter_cellar", "leave_cellar"}:
        cost = 0
    elif cost_verb == "fish":
        from fishing import cast_energy
        cost = cast_energy(state, actor, rules)
    elif cost_verb == "dig_worms":
        from fishing import dig_worms_energy
        cost = dig_worms_energy(rules)
    elif cost_verb in {"till", "water", "chop", "mine"}:
        from mine import tool_action_cost
        cost = tool_action_cost(state, actor, cost_verb, rules)
    elif verb == "unearth":
        cost = unearth_energy_cost(state, actor, rules, r, c)
    else:
        cost = energy_cost(cost_verb, rules)
    energy = int(player_slot(state, actor)["energy"])
    if cost > energy:
        return False, energy_short_message(cost_verb, cost, energy, verb=verb)

    from hills import player_area as _plant_area, AREA_HILLS as _PLANT_HILLS
    hills_plant = False
    if verb == "plant" and actor and _plant_area(state, actor) == _PLANT_HILLS:
        # Tree seeds plant in the hills; crop seeds get the usual "farm only" refusal.
        from hills import tree_seed_species as _tree_seeds
        from inventory import normalize_item as _norm_seed
        hills_plant = (_norm_seed(kind) or str(kind or "").strip().lower().replace(" ", "_")) in _tree_seeds(rules)
    if verb in FARM_PLOT_VERBS and not hills_plant:
        refused = farm_action_refused(state, actor, verb)
        if refused:
            return False, refused

    if verb == "till":
        ok, msg = till(state, crops, r, c, actor)
    elif hills_plant:
        from hills import plant_tree
        ok, msg = plant_tree(state, actor, kind, rules)
    elif verb == "plant":
        ok, msg = plant(state, crops, r, c, kind, actor)
    elif verb == "water":
        ok, msg = water(state, crops, r, c, actor)
    elif verb == "harvest":
        ok, msg = harvest(state, crops, r, c, actor)
    elif verb == "buy":
        from inventory import parse_item_and_count
        item, count, err = parse_item_and_count(args)
        if err or not item:
            return False, err or "Usage: buy <kind> <count>   example: buy kabocha 2"
        ok, msg = buy(state, crops, item, count, actor)
    elif verb == "sell":
        joined = " ".join(args).strip().lower()
        if joined in {"now", "stall", "stall now", "now stall", "all", "everything"}:
            from town import sell_stall_now
            ok, msg = sell_stall_now(state, actor, crops, rules)
            return ok, msg
        from inventory import parse_item_and_count
        item, count, err = parse_item_and_count(args)
        if err or not item:
            return False, err or "Usage: sell <item> <count>   example: sell strawberry jam 1"
        ok, msg = sell(state, crops, item, count, actor)
    elif verb == "pluck":
        ok, msg = pluck(state, crops, r, c, actor, rules)
    elif verb == "unearth":
        ok, msg = unearth(state, crops, r, c, actor, rules)
    elif verb == "fertilize":
        ok, msg = fertilize(state, crops, r, c, fert_kind, actor, rules)
    elif verb == "chop":
        from hills import chop as chop_tree, player_area, AREA_HILLS
        if len(args) == 2:
            r, c, err = parse_row_col(args[0], args[1])
            if err:
                return False, err
            stood = _must_stand_here(state, actor, r, c)
            if stood:
                return False, stood
        ok, msg = chop_tree(state, actor, rules)
        if not (msg or "").strip():
            msg = "Couldn't chop that tree." if not ok else "Chopped the tree."
    elif verb == "forage":
        from hills import forage as forage_tile
        if len(args) == 2:
            r, c, err = parse_row_col(args[0], args[1])
            if err:
                return False, err
            stood = _must_stand_here(state, actor, r, c)
            if stood:
                return False, stood
        ok, msg = forage_tile(state, actor, rules)
    elif verb == "fish":
        from fishing import fish as fish_cast
        if args and not (len(args) == 1 and normalize_fish_bait_arg(args[0])):
            return False, (
                "Usage: fish   (on the pond, the middle tile of the hills). The cast uses the "
                "leftmost bait in your backpack; move another bait left to use it instead."
            )
        if args:
            from fishing import leftmost_bait, bait_name
            want = normalize_fish_bait_arg(args[0])
            have = leftmost_bait(state, actor)
            if have and want != have:
                return False, (
                    f"Your leftmost bait is {bait_name(have)}, so that is what the cast would use. "
                    f"Move the {bait_name(want)} left in your backpack first."
                )
        ok, msg = fish_cast(state, actor, rules)
    elif verb == "dig":
        what = " ".join(a.lower() for a in args)
        if what not in {"", "worms", "worm", "for worms"}:
            return False, "Usage: dig worms   (on a farm plot, with a shovel)"
        from fishing import dig_worms
        ok, msg = dig_worms(state, actor, rules)
    elif verb == "enter":
        what = (args[0].lower() if args else "")
        if what in {"cabin", "house", "home"}:
            from cabin import enter_cabin
            ok, msg = enter_cabin(state, actor, rules)
        elif what == "cellar":
            from cellar import enter_cellar
            ok, msg = enter_cellar(state, actor, rules)
        elif what == "mine":
            from mine import enter_mine
            ok, msg = enter_mine(state, actor, rules)
        else:
            return False, "Usage: enter cabin, enter cellar, or enter mine"
    elif verb == "leave":
        what = (args[0].lower() if args else "")
        from hills import player_area, AREA_CABIN, AREA_CELLAR, AREA_MINE
        if what in {"cabin", "house", "home"} or (not what and player_area(state, actor) == AREA_CABIN):
            from cabin import leave_cabin
            ok, msg = leave_cabin(state, actor, rules)
        elif what == "cellar" or (not what and player_area(state, actor) == AREA_CELLAR):
            from cellar import leave_cellar
            ok, msg = leave_cellar(state, actor, rules)
        elif what in {"mine", "mines"} or (not what and player_area(state, actor) == AREA_MINE):
            from mine import leave_mine
            ok, msg = leave_mine(state, actor, rules)
        else:
            return False, "Usage: leave cabin, leave cellar, or leave mine"
    elif verb == "climb":
        from mine import climb_up, climb_down
        direction = (args[0].lower() if args else "")
        if direction in {"down", "south"}:
            ok, msg = climb_down(state, actor, rules)
        elif direction in {"up", "out", "north", ""}:
            ok, msg = climb_up(state, actor, rules)
        else:
            return False, "Usage: climb up   or: climb down"
    elif verb in {"mine", "break"}:
        from mine import mine_rock
        ok, msg = mine_rock(state, actor, rules)
    elif verb == "rest":
        from mine import rest_at_lantern
        ok, msg = rest_at_lantern(state, actor, rules)
    elif verb == "repair":
        what = " ".join(args).lower()
        if what in {"elevator", "the elevator", "lift", "elevator stop", "stop", "platform", "the platform", "final platform"}:
            from mine import repair_elevator
            ok, msg = repair_elevator(state, actor, rules, crops)
        else:
            return False, "Usage: repair elevator   (on a broken elevator stop or the final platform in the mine)"
    elif verb in {"elevator", "ride"}:
        words = [w for w in args]
        if verb == "ride":
            if not words or words[0].lower() not in {"elevator", "lift"}:
                return False, "Usage: elevator <floor>   or: ride elevator <floor>"
            words = words[1:]
        from mine import take_elevator
        ok, msg = take_elevator(state, actor, " ".join(words), rules)
    elif verb in {"strike", "hit", "attack"}:
        from mine import strike_slime
        ok, msg = strike_slime(state, actor, rules)
    elif verb == "flee":
        from mine import flee_slime
        ok, msg = flee_slime(state, actor, rules)
    elif verb == "forge":
        from mine import forge_tool
        if not args:
            return False, "Usage: forge <tool>   example: forge hoe"
        words = list(args)
        want = None
        if words[-1].lower() in {"copper", "iron", "gold"}:
            want = words.pop().lower()
        if not words:
            return False, "Usage: forge <tool>   example: forge hoe"
        ok, msg = forge_tool(state, actor, " ".join(words), want, rules)
    elif verb == "fuel" or verb == "load":
        target = " ".join(args).strip().lower()
        stove_targets = {"stove", "the stove", "kitchen", "wood", "wood stove", "the kitchen"}
        fire_targets = {"", "fireplace", "the fireplace", "fire"}
        if verb == "load" or target in stove_targets:
            ok, msg = fuel_stove(state, actor, rules)
        elif target in fire_targets:
            ok, msg = fuel_fireplace(state, actor, rules)
        else:
            return False, "Usage: fuel fireplace  or  fuel stove"
    elif verb == "build":
        what = " ".join(args).lower()
        if what == "table":
            from creation import build_table
            ok, msg = build_table(state, actor, rules, crops)
        elif what == "chest":
            from chest import build_chest
            ok, msg = build_chest(state, actor, rules, crops)
        elif what == "cellar":
            from cellar import build_cellar
            ok, msg = build_cellar(state, actor, rules, crops)
        elif what in {"pantry", "the pantry"}:
            import pantry
            ok, msg = pantry.build_pantry(state, actor, rules, crops)
        elif what in {"kotatsu", "kotatsu table", "the kotatsu"}:
            import kotatsu
            ok, msg = kotatsu.build_kotatsu_table(state, actor, rules, crops)
        elif what in {"double bed", "bed double"}:
            from beds import upgrade_bed
            ok, msg = upgrade_bed(state, actor, rules, crops)
        elif what in {"bed", "single bed", "single beds"}:
            from beds import build_bed
            ok, msg = build_bed(state, actor, rules, crops)
        else:
            return False, "Usage: build chest, build table, build cellar, build pantry, build kotatsu, build bed, or build double bed"
    elif verb == "lay":
        from cabin import lay_floor, parse_floor_kind
        ok, msg = lay_floor(state, actor, parse_floor_kind(args), rules)
    elif verb == "upgrade":
        what = " ".join(args).lower()
        if what == "table":
            from creation import upgrade_table
            ok, msg = upgrade_table(state, actor, rules, crops)
        elif what == "chest":
            from chest import upgrade_chest
            ok, msg = upgrade_chest(state, actor, rules, crops)
        elif what in {"bed", "double bed"}:
            from beds import upgrade_bed
            ok, msg = upgrade_bed(state, actor, rules, crops)
        else:
            return False, "Usage: upgrade chest, upgrade table, or upgrade bed"
    elif verb == "transfer":
        # transfer pack 2 chest 5  /  transfer pack 1 boots  /  transfer boots 1 pack 2
        from chest import move_pack_chest_slot
        from inventory import transfer_inventory_slot
        words = [w.lower() for w in args]
        stores = {"pack", "chest", "pantry", "clothes", "boots", "hands", "ring"}
        if len(words) != 4 or words[0] not in stores or words[2] not in stores:
            return False, (
                "Usage: transfer pack <slot> chest <slot>, "
                "transfer pack <slot> pack <slot>, "
                "or transfer pack <slot> boots|clothes|hands|ring"
            )
        if "pantry" in (words[0], words[2]):
            import pantry
            ok, msg = pantry.move_pantry_slot(state, actor, words[0], words[1], words[2], words[3], rules)
        elif "chest" in (words[0], words[2]):
            ok, msg = move_pack_chest_slot(state, actor, words[0], words[1], words[2], words[3], rules)
        else:
            ok, msg = transfer_inventory_slot(
                state, actor, words[0], words[1], words[2], words[3], rules
            )
    elif verb == "reorder":
        if not args or args[0].lower() != "chest":
            return False, "Usage: reorder chest <item> <item> ..."
        # "reorder chest swap 3 7" uses slots; otherwise the old item-order command.
        rest = list(args[1:])
        if rest and rest[0].lower() == "swap" and len(rest) == 3:
            from chest import swap_chest_slots
            ok, msg = swap_chest_slots(state, rest[1], rest[2], rules)
        else:
            ok, msg = reorder_chest(state, rest, actor, rules)
    elif verb in {"light", "extinguish"} or (verb == "put" and args and args[0].lower() == "out"):
        import porch
        words = [a.lower() for a in args]
        if verb == "put":
            words = words[1:]
        target = " ".join(w for w in words if w not in {"the", "cabin", "door"})
        if target not in {"porch light", "porch lantern", "lantern", "porch"}:
            return False, "Usage: light porch light   or: put out porch light"
        if verb == "light":
            return porch.light_porch_light(state, actor, rules)
        return porch.put_out_porch_light(state, actor, rules)
    else:
        return (
            False,
            "Unknown action. Try look, move, go cabin, go town, go north, enter cabin, leave cabin, enter cellar, leave cellar, enter mine, climb, mine, rest, "
            "strike, forge, till, plant, water, harvest, pluck, unearth, fertilize, chop, forage, "
            "fish, fish book, dig worms, eat, buy, sell, sell now, take, drop, give, craft, recipes, build chest, build table, build bed, build double bed, upgrade chest, upgrade table, upgrade bed, repair elevator, elevator <floor>, lay oak floor (or chestnut / maple), enchant, carve, call ringbearer, equip, wear, remove, fuel fireplace, fuel stove, or end turn.",
        )

    if ok and cost:
        slot = player_slot(state, actor)
        # Leave energy alone if the action already changed it (for example a 0 HP faint).
        if int(slot.get("energy") or 0) == energy:
            slot["energy"] = energy - cost
    return ok, msg


def perform(command: str, player: str | None = None) -> tuple[bool, str]:
    """Load state, apply a command, save (except look)."""
    from config import default_cli_player
    if player is None:
        player = default_cli_player()
    verb = (command or "").strip().split()[:1]
    write = not (verb and verb[0].lower() == "look")
    with session(write=write) as (state, crops):
        return do_action(state, crops, command, player=player)
