"""Kotatsu the cat, mice in the chest, and the kotatsu table (cabin r3c3).

- Mice: at dawn, when the chest holds 8 or more food items (anything edible, plus
  raw fish), there is a 1 in 5 chance mice visit and eat 1 stored food item (the
  cheapest). Below 8, no mice ever.
- Kotatsu appears, curled up at cabin r3c3, after a player first fishes (any cast)
  or after mice first strike.
- While she is around, a mouse visit is stopped: she hunts them. Each prevented
  visit counts as one hunt.
- After 3 hunts, at the end of a season she wanders off, unless that season she got
  a treat: a cat treat (honour store) or any fish, given at r3c3. Once she has
  left, the next mouse visit brings her back.
- Kotatsu table: built at r3c3 for 4 wood + 4 stone. Eating while standing at the
  built kotatsu gives +5 comfort (wake energy) next morning if you sleep in the
  cabin. The table stays if she leaves.
"""

from __future__ import annotations

KOTATSU_KEY = "kotatsu"
KOTATSU_TILE = (3, 3)
CAT_TREAT = "cat_treat"

DEFAULTS = {
    "mice_food_threshold": 8,
    "mice_chance_in": 5,
    "mice_eat": 1,
    "hunts_before_leaving": 3,
    "table_wood": 4,
    "table_stone": 4,
    "table_comfort": 5,
    "cat_treat_price": 10,
}


def cfg(rules: dict | None, key: str) -> int:
    raw = (rules or {}).get("kotatsu")
    if isinstance(raw, dict) and key in raw:
        try:
            return max(0, int(raw[key]))
        except (TypeError, ValueError):
            pass
    return int(DEFAULTS[key])


def kotatsu_state(state: dict) -> dict:
    k = state.get(KOTATSU_KEY)
    if not isinstance(k, dict):
        k = {}
        state[KOTATSU_KEY] = k
    k.setdefault("present", False)
    k.setdefault("ever_arrived", False)
    k.setdefault("left", False)
    k.setdefault("hunts", 0)
    k.setdefault("table_built", False)
    k.setdefault("treated_season", None)
    k.setdefault("mice_struck", False)
    return k


def season_key(state: dict, day: int | None = None, crops=None) -> str:
    from engine import season_for_day, year_for_day

    d = int(state.get("day") or 1) if day is None else int(day)
    return f"{year_for_day(d, crops)}:{season_for_day(d, crops)}"


def kotatsu_present(state: dict) -> bool:
    return bool(kotatsu_state(state).get("present"))


def table_built(state: dict) -> bool:
    return bool(kotatsu_state(state).get("table_built"))


def _is_stored_food(item: str | None, crops, rules) -> bool:
    if not item:
        return False
    from inventory import item_satiety
    from fishing import is_fish

    if is_fish(item):
        return True
    return item_satiety(item, crops, rules) is not None


def stored_food(state: dict, crops=None, rules=None) -> list[tuple[int, str, int]]:
    """(slot index, item, count) for food in the built chest."""
    from chest import chest_slots

    out = []
    for i, slot in enumerate(chest_slots(state, rules)):
        if not slot:
            continue
        item = slot.get("item")
        n = int(slot.get("count") or 0)
        if n > 0 and _is_stored_food(item, crops, rules):
            out.append((i, item, n))
    return out


def stored_food_total(state: dict, crops=None, rules=None) -> int:
    return sum(n for _i, _item, n in stored_food(state, crops, rules))


def _food_value(item: str, crops, rules) -> int:
    from inventory import item_sell_price

    try:
        price = item_sell_price(item, crops, rules)
    except Exception:
        price = None
    return int(price or 0)


def _remove_one_from_chest(state: dict, index: int, rules=None) -> None:
    from chest import chest_slots
    from inventory import sync_inventory_view

    slots = chest_slots(state, rules)
    slot = slots[index]
    n = int(slot.get("count") or 0) - 1
    if n <= 0:
        slots[index] = None
    else:
        slot["count"] = n
    sync_inventory_view(state, rules)


def player_has_fished(state: dict) -> bool:
    if int(state.get("fishing_casts") or 0) > 0:
        return True
    book = state.get("fish_book")
    return isinstance(book, dict) and bool(book)


def arrive(state: dict, reason: str) -> str:
    k = kotatsu_state(state)
    k["present"] = True
    k["ever_arrived"] = True
    k["left"] = False
    k["hunts"] = 0
    if k.get("table_built"):
        where = "and curls up under the kotatsu"
    else:
        where = "and curls up on the south-east cabin floor"
    return f"Kotatsu the cat pads in {where} (row 3 col 3). {reason}"


def migrate_kotatsu(state: dict) -> bool:
    """Fill in the kotatsu record; she arrives if someone has already fished."""
    before = dict(state.get(KOTATSU_KEY) or {}) if isinstance(state.get(KOTATSU_KEY), dict) else None
    k = kotatsu_state(state)
    if not k["present"] and not k["ever_arrived"] and player_has_fished(state):
        k["present"] = True
        k["ever_arrived"] = True
    return before != k


def dawn(state: dict, crops=None, rules=None, *, season_changed: bool = False) -> list[str]:
    """Season-end leaving, then the daily mouse roll. Returns log notes."""
    notes: list[str] = []
    k = kotatsu_state(state)
    if season_changed and k["present"] and int(k.get("hunts") or 0) >= cfg(rules, "hunts_before_leaving"):
        # The season that just ended: compare against the season before this dawn.
        ended = k.get("treated_season")
        prev = _previous_season_key(state, crops)
        if ended == prev:
            notes.append("Kotatsu stretches under the kotatsu, happy with her treat, and stays for another season."
                         if k.get("table_built") else
                         "Kotatsu stretches, happy with her treat, and stays for another season.")
        else:
            k["present"] = False
            k["left"] = True
            notes.append(
                "Kotatsu has hunted her fill of mice and wanders off as the season turns. "
                "If mice come back to the chest, she may come back too."
            )
    # Daily mice.
    total = stored_food_total(state, crops, rules)
    if total < cfg(rules, "mice_food_threshold"):
        return notes
    seed = int(state.get("weather_seed") or 0)
    day = int(state.get("day") or 0)
    from engine import weather_mix
    roll = weather_mix(seed, day, salt=0xCA7) % max(1, cfg(rules, "mice_chance_in"))
    if roll != 0:
        return notes
    if k["present"]:
        k["hunts"] = int(k.get("hunts") or 0) + 1
        notes.append("Mice creep toward the chest, but Kotatsu pounces and chases them off.")
        return notes
    foods = stored_food(state, crops, rules)
    if not foods:
        return notes
    foods.sort(key=lambda t: (_food_value(t[1], crops, rules), t[1]))
    index, item, _n = foods[0]
    eaten = min(cfg(rules, "mice_eat"), _n)
    for _ in range(eaten):
        _remove_one_from_chest(state, index, rules)
    from inventory import item_name
    k["mice_struck"] = True
    notes.append(f"Mice got into the chest overnight and ate {item_name(item, eaten, crops, rules)}.")
    if not k["ever_arrived"]:
        notes.append(arrive(state, "She must have smelled the mice."))
    elif k.get("left"):
        notes.append(arrive(state, "The mice brought her back."))
    return notes


def _previous_season_key(state: dict, crops=None) -> str:
    """Season key of the day before today (dawn has already moved the day on)."""
    from engine import days_per_season

    d = int(state.get("day") or 1)
    n = days_per_season(crops)
    within = ((d - 1) % n) + 1
    return season_key(state, d - within, crops)


def _player_at_kotatsu(state: dict, player: str | None) -> bool:
    from cabin import player_at_cabin_tile
    from hills import player_area, AREA_CABIN

    if not player or player_area(state, player) != AREA_CABIN:
        return False
    from engine import player_where
    return tuple(player_where(state, player)) == KOTATSU_TILE


def build_kotatsu_table(state: dict, player: str, rules=None, crops=None) -> tuple[bool, str]:
    from engine import display_name, log_append
    from inventory import have_cost, pay_cost, sync_inventory_view

    k = kotatsu_state(state)
    if k.get("table_built"):
        return False, "The kotatsu is already built."
    if not _player_at_kotatsu(state, player):
        return False, "Stand at row 3 col 3 in the cabin (the south-east floor) to build the kotatsu."
    cost = {"wood": cfg(rules, "table_wood"), "stone": cfg(rules, "table_stone")}
    ok, err = have_cost(state, player, cost, rules, pack_only=True)
    if not ok:
        return False, f"Building the kotatsu needs {cost['wood']} wood and {cost['stone']} stone in your backpack. {err}"
    pay_cost(state, player, cost, rules, pack_only=True)
    k["table_built"] = True
    sync_inventory_view(state, rules)
    msg = (
        f"{display_name(player)} builds a kotatsu, a low table with a thick blanket, at row 3 col 3. "
        f"Eating here gives +{cfg(rules, 'table_comfort')} comfort next morning."
    )
    if k.get("present"):
        msg += " Kotatsu slips underneath and falls asleep."
    log_append(state, msg, player)
    return True, msg


def give_treat(state: dict, player: str, args: list[str], rules=None, crops=None) -> tuple[bool, str]:
    """Give Kotatsu a cat treat or any fish from the backpack, standing at r3c3."""
    from engine import display_name, log_append
    from inventory import normalize_item, pack_has, take_available, item_name
    from fishing import is_fish

    k = kotatsu_state(state)
    if not k.get("present"):
        return False, "Kotatsu isn't here right now."
    if not _player_at_kotatsu(state, player):
        return False, "Stand at row 3 col 3 in the cabin, where Kotatsu curls up, to give her a treat."
    words = [a for a in args if a.lower() not in {"kotatsu", "the", "cat", "to", "for"}]
    item = normalize_item(" ".join(words)) if words else None
    if not item:
        # Default: a cat treat if carried, else any fish.
        if pack_has(state, player, CAT_TREAT, 1, rules):
            item = CAT_TREAT
        else:
            from inventory import pack_of
            for slot in pack_of(state, player, rules):
                if slot and is_fish(slot.get("item")):
                    item = slot.get("item")
                    break
    if not item or (item != CAT_TREAT and not is_fish(item)):
        return False, "Kotatsu likes a cat treat or any fish. Carry one in your backpack."
    if not pack_has(state, player, item, 1, rules):
        return False, f"You don't have {item_name(item, 1, crops, rules)} in your backpack."
    take_available(state, item, 1, player, pack_only=True, rules=rules)
    already = k.get("treated_season") == season_key(state)
    k["treated_season"] = season_key(state)
    msg = f"{display_name(player)} gives Kotatsu {item_name(item, 1, crops, rules)}. She purrs."
    if already:
        msg += " She already had a treat this season."
    else:
        msg += " She'll stay through the end of this season."
    log_append(state, msg, player)
    return True, msg


def note_kotatsu_meal(state: dict, player: str, rules=None) -> bool:
    """Called after eating: mark +comfort if standing at the built kotatsu."""
    if not table_built(state) or not _player_at_kotatsu(state, player):
        return False
    from engine import player_slot
    player_slot(state, player)["kotatsu_meal_today"] = True
    return True


def comfort_bonus(state: dict, player: str, rules=None) -> int:
    from engine import player_slot
    if player_slot(state, player).get("kotatsu_meal_today"):
        return cfg(rules, "table_comfort")
    return 0


def status_line(state: dict, rules=None) -> str:
    k = kotatsu_state(state)
    bits = []
    if k.get("present"):
        bits.append("Kotatsu the cat is curled up " + ("under the kotatsu" if k.get("table_built") else "on the floor") + " at row 3 col 3.")
        hunts = int(k.get("hunts") or 0)
        bits.append(f"She has hunted {hunts} mouse visit(s); mice can't reach the chest while she is here.")
        if hunts >= cfg(rules, "hunts_before_leaving"):
            if k.get("treated_season") == season_key(state):
                bits.append("She had a treat this season, so she stays when the season ends.")
            else:
                bits.append("She will wander off at the end of this season unless she gets a treat (a cat treat or any fish).")
    elif k.get("left"):
        bits.append("Kotatsu has wandered off. If mice get into the chest, she may come back.")
    if k.get("table_built"):
        bits.append(f"The kotatsu table is here; eating at it gives +{cfg(rules, 'table_comfort')} comfort next morning.")
    elif k.get("present"):
        bits.append(f"`build kotatsu` here costs {cfg(rules, 'table_wood')} wood and {cfg(rules, 'table_stone')} stone from your backpack.")
    return " ".join(bits)
