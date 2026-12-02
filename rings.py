"""Pure runestone rings: the Promise Ring pair, the ring of self-reliance, and Ringbearer's Call.

- Pure Runestone Ore (a rare runestone-rock drop, see mine.py) is what rings are carved from.
- A Promise Ring pair is carved at the Creation Table on an aurora night with both
  players standing on the table tile. Each player gets one ring, stamped with the
  forge day. The game has no vow text; the vows are the players' own.
- When both players wear a Promise Ring, sleeping close in the cabin gets its comfort
  bonus (see engine.together_rest_applies). Without the rings it never does.
- Ringbearer's Call: once per anniversary of the forge day, a ringbearer can teleport
  to the other ringbearer, free. Charges do not stack.
- The ring of self-reliance is carved alone on a new moon night and adds a flat 20 to
  the energy cap. It shares the ring slot, so it can never be worn with a Promise Ring.
"""

from __future__ import annotations

from gear import PROMISE_RING, SELF_RELIANCE_RING, SLOT_RING

PURE_ORE = "pure_runestone_ore"

DEFAULT_PROMISE = {"ore": 1, "energy": 40}
DEFAULT_SELF = {"ore": 1, "energy": 40, "energy_cap": 20}
DEFAULT_CALL = {"energy": 0, "reminder_days": 7}


def _rules(rules: dict | None = None) -> dict:
    if rules is not None:
        return rules
    from engine import load_rules

    return load_rules()


def _block(rules: dict | None, key: str, default: dict) -> dict:
    raw = (_rules(rules).get("rings") or {}).get(key)
    out = dict(default)
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                out[k] = int(v)
            except (TypeError, ValueError):
                pass
    return out


def promise_cfg(rules: dict | None = None) -> dict:
    return _block(rules, "promise", DEFAULT_PROMISE)


def self_reliance_cfg(rules: dict | None = None) -> dict:
    return _block(rules, "self_reliance", DEFAULT_SELF)


def call_cfg(rules: dict | None = None) -> dict:
    return _block(rules, "call", DEFAULT_CALL)


def promise_energy(rules: dict | None = None) -> int:
    return max(0, int(promise_cfg(rules)["energy"]))


def self_reliance_energy(rules: dict | None = None) -> int:
    return max(0, int(self_reliance_cfg(rules)["energy"]))


def call_energy(rules: dict | None = None) -> int:
    return max(0, int(call_cfg(rules)["energy"]))


# ---------------------------------------------------------------- worn rings

def worn_ring(state: dict, player: str | None) -> dict | None:
    from gear import gear_of

    return gear_of(state, player, SLOT_RING)


def worn_promise_ring(state: dict, player: str | None) -> dict | None:
    stack = worn_ring(state, player)
    return stack if stack and stack.get("item") == PROMISE_RING else None


def wears_self_reliance(state: dict, player: str | None) -> bool:
    stack = worn_ring(state, player)
    return bool(stack and stack.get("item") == SELF_RELIANCE_RING)


def self_reliance_bonus(state: dict, player: str | None, rules: dict | None = None) -> int:
    """Flat energy-cap bonus from the ring of self-reliance (0 if it is not worn)."""
    if not player or not wears_self_reliance(state, player):
        return 0
    return max(0, int(self_reliance_cfg(rules)["energy_cap"]))


def promise_pair_worn(state: dict, rules: dict | None = None) -> bool:
    """True when every player wears a Promise Ring from the same forging."""
    from engine import known_players

    names = [n for n in known_players() if n]
    if len(names) < 2:
        return False
    days = set()
    for name in names:
        ring = worn_promise_ring(state, name)
        if not ring:
            return False
        days.add(ring_forged_day(ring))
    return len(days) == 1


def _partner(state: dict, player: str, rules: dict | None = None) -> str:
    from engine import other_player

    return other_player(player, _rules(rules))


def _has_promise_ring(state: dict, player: str, rules: dict | None = None) -> bool:
    from inventory import pack_of, stack_count

    return bool(
        worn_promise_ring(state, player)
        or stack_count(pack_of(state, player, rules), PROMISE_RING)
    )


# -------------------------------------------------------------------- carving

def _table_blocked(state: dict, player: str, rules: dict | None) -> str | None:
    from creation import table_is_built, player_at_table_site, table_tile

    if not table_is_built(state):
        row, col = table_tile(rules)
        return (
            f"There is no Creation Table yet. Stand at row {row} col {col} in the cabin "
            "and build one (free)."
        )
    if not player_at_table_site(state, player, rules):
        return "Stand at the Creation Table to carve a ring."
    return None


def _free_pack_slots(state: dict, player: str, rules: dict | None) -> int:
    from inventory import pack_of

    return sum(1 for s in pack_of(state, player, rules) if not s)


def _put_ring_in_pack(state: dict, player: str, stack: dict, rules: dict | None) -> bool:
    from inventory import pack_of

    pack = pack_of(state, player, rules)
    for i, slot in enumerate(pack):
        if not slot:
            pack[i] = dict(stack)
            return True
    return False


def _ore_frees_slot(state: dict, player: str, rules: dict | None) -> bool:
    """True when taking 1 pure ore empties that backpack slot."""
    from inventory import pack_of

    for slot in pack_of(state, player, rules):
        if slot and slot.get("item") == PURE_ORE:
            return int(slot.get("count") or 0) == 1
    return False


def promise_ring_blocker(state: dict, player: str, rules: dict | None = None) -> str | None:
    """Why a Promise Ring pair can't be carved right now, or None if it can."""
    from engine import known_players, display_name
    from creation import player_at_table_site, is_aurora
    from inventory import pack_has, item_name

    rules = _rules(rules)
    blocked = _table_blocked(state, player, rules)
    if blocked:
        return blocked
    if not is_aurora(state):
        return "A Promise Ring pair can only be carved at the Creation Table on an aurora night."
    names = [n for n in known_players() if n]
    if len(names) < 2:
        return "A Promise Ring pair needs two players."
    for name in names:
        if not player_at_table_site(state, name, rules):
            who = display_name(name)
            return f"Both players have to stand at the Creation Table. {who} is not there."
    for name in names:
        if wears_self_reliance(state, name):
            return (
                f"{display_name(name)} is wearing the ring of self-reliance. "
                "Take it off first; it cannot be worn with a Promise Ring."
            )
    for name in names:
        if _has_promise_ring(state, name, rules):
            return f"{display_name(name)} already has a Promise Ring."
    cfg = promise_cfg(rules)
    need = max(1, int(cfg["ore"]))
    if not pack_has(state, player, PURE_ORE, need, rules):
        return f"Carving the pair takes {item_name(PURE_ORE, need, state=state)} in the backpack."
    for name in names:
        room = _free_pack_slots(state, name, rules)
        if name == player and _ore_frees_slot(state, name, rules):
            room += 1
        if room < 1:
            return f"{display_name(name)} needs a free backpack slot for a ring."
    return None


def carve_promise_ring(state: dict, player: str, rules: dict | None = None, crops=None) -> tuple[bool, str]:
    """Carve the Promise Ring pair. The carver pays the ore and the energy cost
    (the caller takes the energy). Every player gets one ring, stamped with today."""
    del crops
    from engine import known_players, display_name, log_append
    from inventory import take_available, sync_inventory_view

    rules = _rules(rules)
    err = promise_ring_blocker(state, player, rules)
    if err:
        return False, err
    need = max(1, int(promise_cfg(rules)["ore"]))
    taken = take_available(state, PURE_ORE, need, player, pack_only=True, rules=rules)
    if taken < need:
        return False, "The pure runestone ore went missing before it could be carved."
    day = int(state.get("day") or 1)
    names = [n for n in known_players() if n]
    for name in names:
        stack = {"item": PROMISE_RING, "count": 1, "enchant": forged_mark(day)}
        _put_ring_in_pack(state, name, stack, rules)
    state["promise_ring"] = {"forged": day, "pair": list(names)}
    sync_inventory_view(state, rules)
    msg = (
        f"{display_name(player)} carves a Promise Ring pair at the Creation Table under the aurora, "
        f"one for each of them. Forged on day {day}. Each ring waits in a backpack until it is put on."
    )
    log_append(state, msg, player)
    return True, msg


def self_reliance_ring_blocker(state: dict, player: str, rules: dict | None = None) -> str | None:
    from engine import display_name
    from inventory import pack_has, item_name
    from moon import is_new_moon

    rules = _rules(rules)
    blocked = _table_blocked(state, player, rules)
    if blocked:
        return blocked
    if not is_new_moon(state):
        return "The ring of self-reliance can only be carved at the Creation Table on a new moon night."
    if worn_promise_ring(state, player):
        return (
            f"{display_name(player)} is wearing a Promise Ring. "
            "The ring of self-reliance cannot be worn with it; take it off first."
        )
    need = max(1, int(self_reliance_cfg(rules)["ore"]))
    if not pack_has(state, player, PURE_ORE, need, rules):
        return f"Carving this ring takes {item_name(PURE_ORE, need, state=state)} in the backpack."
    room = _free_pack_slots(state, player, rules) + (1 if _ore_frees_slot(state, player, rules) else 0)
    if room < 1:
        return f"{display_name(player)} needs a free backpack slot for the ring."
    return None


def carve_self_reliance_ring(state: dict, player: str, rules: dict | None = None, crops=None) -> tuple[bool, str]:
    del crops
    from engine import display_name, log_append
    from inventory import take_available, sync_inventory_view

    rules = _rules(rules)
    err = self_reliance_ring_blocker(state, player, rules)
    if err:
        return False, err
    need = max(1, int(self_reliance_cfg(rules)["ore"]))
    taken = take_available(state, PURE_ORE, need, player, pack_only=True, rules=rules)
    if taken < need:
        return False, "The pure runestone ore went missing before it could be carved."
    _put_ring_in_pack(state, player, {"item": SELF_RELIANCE_RING, "count": 1}, rules)
    sync_inventory_view(state, rules)
    bonus = int(self_reliance_cfg(rules)["energy_cap"])
    msg = (
        f"{display_name(player)} carves a ring of self-reliance alone at the Creation Table "
        f"on the new moon. Worn, it adds {bonus} to the energy cap."
    )
    log_append(state, msg, player)
    return True, msg


def normalize_ring_request(args: list[str]) -> str | None:
    """'promise ring' -> PROMISE_RING, 'self reliance ring' -> SELF_RELIANCE_RING."""
    text = " ".join(str(a) for a in (args or [])).strip().lower().replace("-", " ").replace("_", " ")
    text = " ".join(text.split())
    if text in {"promise ring", "promise rings", "the promise ring", "promise ring pair", "pair", "promise"}:
        return PROMISE_RING
    if text in {
        "ring of self reliance", "the ring of self reliance", "self reliance ring",
        "self reliance", "solo ring",
    }:
        return SELF_RELIANCE_RING
    return None


# ------------------------------------------------------------ Ringbearer's Call

def _days_per_year() -> int:
    from engine import days_per_year

    return days_per_year()


FORGED_PREFIX = "forged_"


def forged_mark(day: int) -> str:
    """How a Promise Ring remembers its forge day. It rides in the stack's
    enchant field, which every pack, chest and gear path already keeps."""
    return f"{FORGED_PREFIX}{int(day)}"


def ring_forged_day(ring: dict | None) -> int | None:
    from inventory import stack_enchant

    mark = stack_enchant(ring) or ""
    if not mark.startswith(FORGED_PREFIX):
        return None
    try:
        return int(mark[len(FORGED_PREFIX):])
    except ValueError:
        return None


def call_period(forged: int, day: int) -> int:
    """0 from the forge day until the first anniversary, then 1, 2, ..."""
    return max(0, (int(day) - int(forged)) // _days_per_year())


def next_anniversary_day(forged: int, day: int) -> int:
    return int(forged) + (call_period(forged, day) + 1) * _days_per_year()


def call_charge_available(state: dict, player: str, rules: dict | None = None) -> bool:
    """A charge is ready when this period's call is unused. Charges never stack."""
    ring = worn_promise_ring(state, player)
    forged = ring_forged_day(ring)
    if forged is None:
        return False
    from engine import player_slot

    used = player_slot(state, player).get("ring_call_used")
    period = call_period(forged, int(state.get("day") or 1))
    if isinstance(used, (list, tuple)) and len(used) == 2:
        try:
            if int(used[0]) == forged and int(used[1]) == period:
                return False
        except (TypeError, ValueError):
            pass
    return True


def call_blocker(state: dict, player: str, rules: dict | None = None) -> str | None:
    from engine import display_name, player_where
    from hills import player_area

    rules = _rules(rules)
    ring = worn_promise_ring(state, player)
    if not ring:
        return "Ringbearer's Call needs a Promise Ring on your finger."
    partner = _partner(state, player, rules)
    other = worn_promise_ring(state, partner)
    if not other or ring_forged_day(other) != ring_forged_day(ring):
        return f"{display_name(partner)} is not wearing their Promise Ring."
    if not call_charge_available(state, player, rules):
        forged = ring_forged_day(ring)
        nxt = next_anniversary_day(forged, int(state.get("day") or 1))
        return f"Ringbearer's Call is spent for this year. It is ready again on day {nxt}."
    from mine import player_floor

    here = (player_area(state, player), player_where(state, player), player_floor(state, player))
    there = (player_area(state, partner), player_where(state, partner), player_floor(state, partner))
    if here == there:
        return f"You are already by {display_name(partner)}'s side."
    return None


def call_ringbearer(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    """Teleport to the other ringbearer, anywhere (mine and hills too). Free."""
    from engine import display_name, log_append, player_slot, player_where
    from hills import player_area, set_player_place
    from mine import player_floor

    rules = _rules(rules)
    err = call_blocker(state, player, rules)
    if err:
        return False, err
    partner = _partner(state, player, rules)
    ring = worn_promise_ring(state, player)
    forged = ring_forged_day(ring)
    area = player_area(state, partner)
    row, col = player_where(state, partner)
    floor = player_floor(state, partner)
    set_player_place(state, player, area, row, col, floor=floor)
    day = int(state.get("day") or 1)
    player_slot(state, player)["ring_call_used"] = [forged, call_period(forged, day)]
    nxt = next_anniversary_day(forged, day)
    msg = (
        f"{display_name(player)} turns the Promise Ring and is suddenly at "
        f"{display_name(partner)}'s side. The call is ready again on day {nxt}."
    )
    log_append(state, msg, player)
    return True, msg


# --------------------------------------------------------- reminders and views

def ring_anniversary_days(state: dict, rules: dict | None = None) -> list[int]:
    """Upcoming anniversary day(s) of the forged pair (empty if none forged)."""
    rec = state.get("promise_ring")
    if not isinstance(rec, dict):
        return []
    try:
        forged = int(rec.get("forged"))
    except (TypeError, ValueError):
        return []
    return [next_anniversary_day(forged, int(state.get("day") or 1))]


def is_anniversary_day(state: dict, day: int) -> bool:
    rec = state.get("promise_ring")
    if not isinstance(rec, dict):
        return False
    try:
        forged = int(rec.get("forged"))
    except (TypeError, ValueError):
        return False
    return int(day) > forged and (int(day) - forged) % _days_per_year() == 0


def reminder_line(state: dict, player: str | None, rules: dict | None = None) -> str | None:
    """A gentle note in the week before the anniversary (and on the day)."""
    if not player:
        return None
    ring = worn_promise_ring(state, player)
    forged = ring_forged_day(ring)
    if forged is None:
        return None
    day = int(state.get("day") or 1)
    if day > forged and (day - forged) % _days_per_year() == 0:
        return "Today is your Promise Ring anniversary. Ringbearer's Call is ready."
    nxt = next_anniversary_day(forged, day)
    left = nxt - day
    window = max(0, int(call_cfg(rules)["reminder_days"]))
    if 0 < left <= window:
        plural = "" if left == 1 else "s"
        return (
            f"Your Promise Ring anniversary is in {left} day{plural} (day {nxt}), "
            "when Ringbearer's Call is ready again."
        )
    return None


def call_status(state: dict, player: str | None, rules: dict | None = None) -> dict:
    out = {"wearing": False, "ready": False, "next_day": None, "forged": None}
    if not player:
        return out
    ring = worn_promise_ring(state, player)
    forged = ring_forged_day(ring)
    if forged is None:
        return out
    out.update(
        wearing=True,
        forged=forged,
        ready=call_charge_available(state, player, rules),
        next_day=next_anniversary_day(forged, int(state.get("day") or 1)),
    )
    return out


def ring_tooltip(stack: dict | None, state: dict | None = None, rules: dict | None = None) -> str | None:
    """Hover text for a ring stack, including the forge date on a Promise Ring."""
    if not stack:
        return None
    from gear import ring_info

    info = ring_info(stack.get("item"))
    if not info:
        return None
    text = info["description"]
    if stack.get("item") == PROMISE_RING:
        forged = ring_forged_day(stack)
        if forged is not None:
            from engine import load_crops, season_for_day, day_in_season, year_for_day

            crops = load_crops()
            season = season_for_day(forged, crops)
            when = (
                f"Forged on day {forged} (year {year_for_day(forged, crops)}, "
                f"{season} {day_in_season(forged, crops)})"
            )
            text = f"{when}. {text}"
    return text
