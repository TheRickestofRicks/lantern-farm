"""Fishing at the hills pond: rods, bait, casts, worms, the fish book, and catch pressure.

The pond is the centre hills tile (row 2 col 2). Stand on it with a fishing
rod in your hands or backpack and bait in your backpack, then `fish`. The cast
uses the leftmost bait in the backpack, so the legal action names it, e.g.
"fish (worm, ...)". Reorder the backpack to choose a different bait.

Every number here has a matching entry in the ``fishing`` block of rules.json
(fish prices under fishing.fish); the tables below are the fallbacks and the
place fish names and notes live. The rod's price is in rules.json tools, dough
bait's in staples, the Magic Fishing Rod in creation.enchants.magic_rod, and
fishing XP in xp.fishing.
Rolls are deterministic (the farm's weather seed, the day, and a cast counter),
like the rest of the game. No RNG.
"""

from __future__ import annotations

POND = (2, 2)
ROD = "fishing_rod"
ENCHANT_MAGIC_ROD = "magic_rod"
DOUGH_BAIT = "dough_bait"
WORM = "worm"
MINNOW = "minnow"
# Leftmost-first bait items. A minnow is both a catch and a bait for big fish.
BAITS = (DOUGH_BAIT, WORM, MINNOW)
RARITIES = ("common", "uncommon", "rare")
SEASONS = ("spring", "summer", "autumn", "winter")

# Fish: seasons it bites in, rarity, which baits it takes, the weather it
# likes best, and its stall price. Winter fish are the ice-fishing set.
FISH = {
    "minnow": {
        "name": "minnow", "name_plural": "minnows",
        "seasons": ["spring", "summer"], "rarity": "common",
        "baits": [DOUGH_BAIT, WORM], "likes": ["cloud"], "sell_price": 4,
        "description": "A finger-long silver minnow. Barely a mouthful, but the best bait there is for pike and sturgeon.",
    },
    "sunfish": {
        "name": "sunfish", "name_plural": "sunfish",
        "seasons": ["spring"], "rarity": "common",
        "baits": [DOUGH_BAIT, WORM], "likes": ["sun"], "sell_price": 12,
        "description": "A round little sunfish with an orange belly. Basks in the shallows on clear spring days.",
    },
    "rainbow_trout": {
        "name": "rainbow trout", "name_plural": "rainbow trout",
        "seasons": ["spring"], "rarity": "uncommon",
        "baits": [WORM, MINNOW], "likes": ["rain"], "sell_price": 30,
        "description": "A speckled trout with a pink stripe. Rises for worms when spring rain dimples the pond.",
    },
    "golden_carp": {
        "name": "golden carp", "name_plural": "golden carp",
        "seasons": ["spring"], "rarity": "rare",
        "baits": [WORM], "likes": ["storm"], "sell_price": 90,
        "description": "A lucky carp like a lantern under the water. Only stirs from the deep mud in a spring storm.",
    },
    "bluegill": {
        "name": "bluegill", "name_plural": "bluegill",
        "seasons": ["summer"], "rarity": "common",
        "baits": [DOUGH_BAIT, WORM], "likes": ["sun"], "sell_price": 12,
        "description": "A flat, blue-cheeked panfish. Summer's easy catch.",
    },
    "catfish": {
        "name": "catfish", "name_plural": "catfish",
        "seasons": ["summer"], "rarity": "uncommon",
        "baits": [WORM], "likes": ["rain"], "sell_price": 32,
        "description": "A whiskered bottom-feeder. Comes up for a worm when warm rain muddies the water.",
    },
    "largemouth_bass": {
        "name": "largemouth bass", "name_plural": "largemouth bass",
        "seasons": ["summer"], "rarity": "uncommon",
        "baits": [MINNOW, WORM], "likes": ["cloud"], "sell_price": 35,
        "description": "A green bass with a bucket of a mouth. Hunts under the lily pads on grey days.",
    },
    "sturgeon": {
        "name": "sturgeon", "name_plural": "sturgeon",
        "seasons": ["summer"], "rarity": "rare",
        "baits": [MINNOW], "likes": ["storm"], "sell_price": 100,
        "description": "An ancient, armoured fish as long as your arm. Takes a minnow only when thunder rolls.",
    },
    "perch": {
        "name": "perch", "name_plural": "perch",
        "seasons": ["autumn"], "rarity": "common",
        "baits": [DOUGH_BAIT, WORM], "likes": ["cloud"], "sell_price": 14,
        "description": "A striped yellow perch. Schools up in the cooling autumn water.",
    },
    "carp": {
        "name": "carp", "name_plural": "carp",
        "seasons": ["autumn"], "rarity": "common",
        "baits": [DOUGH_BAIT, WORM], "likes": ["rain"], "sell_price": 15,
        "description": "A big bronze carp. Not fussy, and hungrier in the rain.",
    },
    "pike": {
        "name": "pike", "name_plural": "pike",
        "seasons": ["autumn"], "rarity": "uncommon",
        "baits": [MINNOW], "likes": ["storm", "cloud"], "sell_price": 40,
        "description": "A long, toothy pike. Ignores dough and worms; it wants a minnow.",
    },
    "salmon": {
        "name": "salmon", "name_plural": "salmon",
        "seasons": ["autumn"], "rarity": "rare",
        "baits": [WORM, MINNOW], "likes": ["rain"], "sell_price": 85,
        "description": "A silver autumn salmon, strayed up the hill streams after heavy rain.",
    },
    "smelt": {
        "name": "smelt", "name_plural": "smelt",
        "seasons": ["winter"], "rarity": "common",
        "baits": [DOUGH_BAIT, WORM], "likes": ["snow"], "sell_price": 10,
        "description": "A slim, glassy smelt from under the ice. Smells faintly of cucumber.",
    },
    "burbot": {
        "name": "burbot", "name_plural": "burbot",
        "seasons": ["winter"], "rarity": "uncommon",
        "baits": [WORM, MINNOW], "likes": ["snow"], "sell_price": 34,
        "description": "An eel-like winter cod that only feeds in the cold, deepest in a snowfall.",
    },
    "lake_trout": {
        "name": "lake trout", "name_plural": "lake trout",
        "seasons": ["winter"], "rarity": "uncommon",
        "baits": [MINNOW, WORM], "likes": ["sun"], "sell_price": 38,
        "description": "A grey-green lake trout that cruises under clear ice on bright days.",
    },
    "aurora_char": {
        "name": "aurora char", "name_plural": "aurora char",
        "seasons": ["winter"], "rarity": "rare",
        "baits": [WORM, MINNOW], "likes": ["aurora"], "sell_price": 120,
        "description": "A char whose belly glows green and rose. Said to rise only under the aurora.",
    },
}

# Cooking tiers. The kitchen does not cook fish one species at a time: every fish
# belongs to one of three tiers, and sashimi, grilled fish and chowder are made
# per tier (any fish of that tier goes in, the cheapest first).
#   small    little lean fish. A few bites each, so fast energy leads and the
#            slow part is modest.
#   protein  the firm white-fleshed "meat" fish (trout, bass, pike, catfish,
#            burbot, lake trout, carp). Balanced, mid totals.
#   fatty    oily, rich fish (salmon, golden carp, sturgeon, aurora char). Big,
#            slow meals.
# The tier is a fixed fact of the fish (like its name), so it lives here and is
# not tuned in rules.json; the dish numbers per tier are in rules.json recipes.
FISH_TIER_ORDER = ("small", "protein", "fatty")
FISH_TIER_NAMES = {"small": "small fish", "protein": "protein fish", "fatty": "fatty fish"}
FISH_TIER_OF = {
    "minnow": "small", "smelt": "small", "sunfish": "small", "bluegill": "small", "perch": "small",
    "rainbow_trout": "protein", "largemouth_bass": "protein", "pike": "protein", "catfish": "protein",
    "burbot": "protein", "lake_trout": "protein", "carp": "protein",
    "salmon": "fatty", "golden_carp": "fatty", "sturgeon": "fatty", "aurora_char": "fatty",
}
for _k, _t in FISH_TIER_OF.items():
    FISH[_k]["tier"] = _t
assert set(FISH_TIER_OF) == set(FISH), "every fish needs a cooking tier"


def fish_tier(item: str | None) -> str | None:
    """The cooking tier ("small", "protein" or "fatty") of a fish, or None."""
    return FISH_TIER_OF.get(str(item or ""))


BAIT_ITEMS = {
    DOUGH_BAIT: {
        "name": "dough bait", "name_plural": "dough bait",
        "description": "A pinch of floury dough on the hook. Weak bait: only the common fish bother with it.",
    },
    WORM: {
        "name": "worm", "name_plural": "worms",
        "description": "A fat garden worm. Good bait for most fish. Dig them from the farm plots with the shovel; rain brings them up.",
    },
}

DEFAULTS = {
    "cast_energy": 10,
    "storm_extra_energy": 5,
    "magic_rod_energy_discount": 3,
    "bite_chance": {"sun": 50, "cloud": 55, "rain": 70, "storm": 65, "snow": 55, "aurora": 60},
    "bait_bite": {DOUGH_BAIT: -10, WORM: 0, MINNOW: 5},
    "bite_per_level": 2,
    "bite_max": 95,
    "magic_rod": {"bite_bonus": 15, "uncommon_factor": 1.5, "rare_factor": 2.5},
    "rarity_weight": {"common": 60, "uncommon": 25, "rare": 8},
    "likes_factor": 2.5,
    "storm_rare_factor": 3.0,
    "clear_common_factor": 1.5,
    "clear_rare_factor": 0.5,
    "pressure_step": 20,
    "pressure_floor": 40,
    "pressure_days": 7,
    "dig_worms_energy": 10,
    "worm_chance": {"sun": 35, "cloud": 50, "rain": 80, "storm": 80, "snow": 0, "aurora": 0},
    "worms_wet": 2,
    "worms_dry": 1,
    "fish": {},
}


def _rules(rules: dict | None) -> dict:
    if rules is not None:
        return rules
    from engine import load_rules

    return load_rules()


def fishing_rules(rules: dict | None = None) -> dict:
    """The fishing block of rules.json over the defaults above (one level of dict merge)."""
    raw = _rules(rules).get("fishing")
    out = {}
    for key, val in DEFAULTS.items():
        out[key] = dict(val) if isinstance(val, dict) else val
    if isinstance(raw, dict):
        for key, val in raw.items():
            if isinstance(val, dict) and isinstance(out.get(key), dict):
                out[key].update(val)
            else:
                out[key] = val
    return out


def _num(value, default):
    try:
        return type(default)(value)
    except (TypeError, ValueError):
        return default


def fish_info(item: str | None, rules: dict | None = None) -> dict | None:
    """One fish, with any rules.json fishing.fish overrides (price, seasons, baits, likes)."""
    key = str(item or "")
    if key not in FISH:
        return None
    info = dict(FISH[key])
    custom = (fishing_rules(rules).get("fish") or {}).get(key)
    if isinstance(custom, dict):
        info.update(custom)
    info["id"] = key
    return info


def is_fish(item: str | None) -> bool:
    return str(item or "") in FISH


def is_bait(item: str | None) -> bool:
    return str(item or "") in BAITS


def fish_sell_price(item: str, rules: dict | None = None) -> int | None:
    info = fish_info(item, rules)
    if not info:
        return None
    return _num(info.get("sell_price"), 0) or None


def fish_xp(rarity: str | None, rules: dict | None = None) -> int:
    from xp import fishing_xp

    return fishing_xp(rarity, rules)


def is_pond_tile(row: int, col: int) -> bool:
    return (int(row), int(col)) == POND


def pond_frozen(state: dict | None) -> bool:
    return str((state or {}).get("season") or "") == "winter"


def weather_of(state: dict | None) -> str:
    w = str((state or {}).get("weather") or "sun").strip().lower()
    return w if w in {"sun", "cloud", "rain", "storm", "snow", "aurora"} else "sun"


def season_of(state: dict | None) -> str:
    s = str((state or {}).get("season") or "spring").strip().lower()
    return s if s in SEASONS else "spring"


# --- rods and bait -------------------------------------------------------

def rod_slot(state: dict, player: str | None):
    """The rod a player fishes with: hands first, else a Magic Fishing Rod, else any rod in the pack."""
    from gear import gear_of, SLOT_HANDS
    from inventory import pack_of

    if not player:
        return None, None
    hands = gear_of(state, player, SLOT_HANDS)
    if hands and hands.get("item") == ROD:
        return hands, "hands"
    found = None
    for slot in pack_of(state, player):
        if not slot or slot.get("item") != ROD:
            continue
        if slot.get("enchant") == ENCHANT_MAGIC_ROD:
            return slot, "pack"
        if found is None:
            found = slot
    return (found, "pack") if found else (None, None)


def has_rod(state: dict, player: str | None) -> bool:
    return rod_slot(state, player)[0] is not None


def has_magic_rod(state: dict, player: str | None) -> bool:
    slot, _where = rod_slot(state, player)
    return bool(slot and slot.get("enchant") == ENCHANT_MAGIC_ROD)


def leftmost_bait(state: dict, player: str | None) -> str | None:
    """The first bait in the backpack, reading slots left to right."""
    from inventory import pack_of

    if not player:
        return None
    for slot in pack_of(state, player):
        if slot and slot.get("item") in BAITS and int(slot.get("count") or 0) > 0:
            return str(slot["item"])
    return None


def bait_name(item: str | None, count: int = 1) -> str:
    key = str(item or "")
    if key in BAIT_ITEMS:
        info = BAIT_ITEMS[key]
    elif key in FISH:
        info = FISH[key]
    else:
        return key.replace("_", " ")
    return info["name"] if count == 1 else info.get("name_plural") or info["name"]


def bait_phrase(item: str | None) -> str:
    """'dough bait', 'a worm', 'a minnow' for cast messages."""
    if item == DOUGH_BAIT:
        return "dough bait"
    name = bait_name(item)
    return ("an " if name[:1] in "aeiou" else "a ") + name


def fish_name(item: str | None, count: int = 1) -> str:
    info = FISH.get(str(item or "")) or {}
    if not info:
        return str(item or "").replace("_", " ")
    return info["name"] if count == 1 else info.get("name_plural") or info["name"]


# --- energy and odds -----------------------------------------------------

def cast_energy(state: dict, player: str | None, rules: dict | None = None) -> int:
    cfg = fishing_rules(rules)
    cost = _num(cfg.get("cast_energy"), 10)
    if weather_of(state) == "storm":
        cost += _num(cfg.get("storm_extra_energy"), 5)
    if player and has_magic_rod(state, player):
        cost -= _num(cfg.get("magic_rod_energy_discount"), 3)
    return max(1, cost)


def season_fish(season: str, rules: dict | None = None) -> list[str]:
    """Fish that bite in this season (winter is the ice-fishing set), in table order."""
    out = []
    for key in FISH:
        info = fish_info(key, rules) or {}
        if season in (info.get("seasons") or []):
            out.append(key)
    return out


def bite_chance(state: dict, player: str | None, bait: str | None, rules: dict | None = None) -> int:
    """Percent chance a cast gets a bite, before which fish is picked."""
    from xp import skill_level

    cfg = fishing_rules(rules)
    if not catch_weights(state, player, bait, rules):
        return 0
    chance = _num((cfg.get("bite_chance") or {}).get(weather_of(state)), 50)
    chance += _num((cfg.get("bait_bite") or {}).get(bait or ""), 0)
    if player:
        level = skill_level(state, player, "fishing", rules)
        chance += _num(cfg.get("bite_per_level"), 2) * max(0, level)
        if has_magic_rod(state, player):
            chance += _num((cfg.get("magic_rod") or {}).get("bite_bonus"), 15)
    return max(0, min(_num(cfg.get("bite_max"), 95), chance))


def _week(state: dict, rules: dict | None = None) -> int:
    days = max(1, _num(fishing_rules(rules).get("pressure_days"), 7))
    try:
        day = int(state.get("day") or 1)
    except (TypeError, ValueError):
        day = 1
    return (day - 1) // days


def pressure_counts(state: dict, rules: dict | None = None) -> dict:
    """This week's catches per species (the count resets every pressure_days days)."""
    raw = state.get("fish_pressure")
    if not isinstance(raw, dict) or raw.get("week") != _week(state, rules):
        return {}
    counts = raw.get("counts")
    return dict(counts) if isinstance(counts, dict) else {}


def _note_pressure(state: dict, fish_key: str, rules: dict | None = None) -> None:
    counts = pressure_counts(state, rules)
    counts[fish_key] = int(counts.get(fish_key, 0) or 0) + 1
    state["fish_pressure"] = {"week": _week(state, rules), "counts": counts}


def pressure_factor(state: dict, fish_key: str, rules: dict | None = None) -> float:
    """1.0 when unfished this week; each catch takes pressure_step % off, down to pressure_floor %."""
    cfg = fishing_rules(rules)
    n = int(pressure_counts(state, rules).get(fish_key, 0) or 0)
    step = _num(cfg.get("pressure_step"), 20)
    floor = _num(cfg.get("pressure_floor"), 40)
    return max(floor, 100 - step * n) / 100.0


def catch_weights(state: dict, player: str | None, bait: str | None, rules: dict | None = None) -> dict[str, float]:
    """Relative odds of each fish that would take this bait now (empty when none would)."""
    cfg = fishing_rules(rules)
    season = season_of(state)
    weather = weather_of(state)
    magic = bool(player and has_magic_rod(state, player))
    mcfg = cfg.get("magic_rod") or {}
    out: dict[str, float] = {}
    for key in season_fish(season, rules):
        info = fish_info(key, rules) or {}
        if bait not in (info.get("baits") or []):
            continue
        rarity = info.get("rarity") if info.get("rarity") in RARITIES else "common"
        w = float(_num((cfg.get("rarity_weight") or {}).get(rarity), 10))
        if weather in (info.get("likes") or []):
            w *= float(_num(cfg.get("likes_factor"), 2.5))
        if weather in {"storm", "aurora"} and rarity == "rare":
            w *= float(_num(cfg.get("storm_rare_factor"), 3.0))
        if weather == "sun":
            if rarity == "common":
                w *= float(_num(cfg.get("clear_common_factor"), 1.5))
            elif rarity == "rare":
                w *= float(_num(cfg.get("clear_rare_factor"), 0.5))
        if magic:
            if rarity == "uncommon":
                w *= float(_num(mcfg.get("uncommon_factor"), 1.5))
            elif rarity == "rare":
                w *= float(_num(mcfg.get("rare_factor"), 2.5))
        w *= pressure_factor(state, key, rules)
        if w > 0:
            out[key] = w
    return out


def catch_odds(state: dict, player: str | None, bait: str | None, rules: dict | None = None) -> list[tuple[str, int]]:
    """(fish, percent of bites) rounded, most likely first."""
    weights = catch_weights(state, player, bait, rules)
    total = sum(weights.values())
    if total <= 0:
        return []
    order = list(FISH)
    rows = [(k, int(round(100 * v / total))) for k, v in weights.items()]
    rows.sort(key=lambda kv: (-kv[1], order.index(kv[0])))
    return rows


def _roll(state: dict, salt: int) -> int:
    from hills import farm_seed, _mix

    try:
        day = int(state.get("day") or 1)
    except (TypeError, ValueError):
        day = 1
    return _mix(farm_seed(state), day, salt)


# --- actions -------------------------------------------------------------

def at_pond(state: dict, player: str | None) -> bool:
    from hills import player_area, AREA_HILLS
    from engine import player_where

    if not player:
        return False
    return player_area(state, player) == AREA_HILLS and tuple(player_where(state, player)) == POND


def fish_blocker(state: dict, player: str | None, rules: dict | None = None) -> str | None:
    """Why this player can't cast right now, or None."""
    if not player:
        return "Say who is fishing."
    if not at_pond(state, player):
        return "Fish from the pond, the middle tile of the hills (row 2 col 2)."
    if not has_rod(state, player):
        return "You need a fishing rod in your hands or backpack. The honour store sells one."
    if not leftmost_bait(state, player):
        return (
            "You need bait in your backpack: dough bait from the honour store, worms dug "
            "from the farm plots with the shovel, or a minnow."
        )
    return None


def fish(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    """Cast once with the leftmost bait. The engine charges cast_energy."""
    from engine import log_append, who
    from inventory import remove_from_pack, give_or_drop_at_player, sync_inventory_view
    from xp import grant_xp

    rules = _rules(rules)
    blocked = fish_blocker(state, player, rules)
    if blocked:
        return False, blocked
    bait = leftmost_bait(state, player)
    chance = bite_chance(state, player, bait, rules)
    weights = catch_weights(state, player, bait, rules)
    remove_from_pack(state, player, bait, 1, rules)
    sync_inventory_view(state, rules)
    casts = int(state.get("fishing_casts") or 0) + 1
    state["fishing_casts"] = casts
    frozen = pond_frozen(state)
    where = "through a hole in the ice" if frozen else "into the pond"
    source = "through the ice" if frozen else "from the pond"
    used = bait_phrase(bait)
    if not weights:
        msg = (
            f"{who(player, 'cast', 'casts')} {where} with {used}, but nothing in the pond "
            f"wants {used} this season."
        )
        log_append(state, msg, player)
        grant_xp(state, player, "fishing", fish_xp("miss", rules))
        msg = _kotatsu_after_fishing(state, msg)
        return True, msg
    if _roll(state, 0xF15 + casts * 7) % 100 >= chance:
        msg = f"{who(player, 'cast', 'casts')} {where} with {used}. Nothing bites, and the bait is gone."
        log_append(state, msg, player)
        grant_xp(state, player, "fishing", fish_xp("miss", rules))
        msg = _kotatsu_after_fishing(state, msg)
        return True, msg
    total = sum(weights.values())
    pick = (_roll(state, 0xF16 + casts * 13) % 10000) / 10000.0 * total
    caught = list(weights)[-1]
    for key, w in weights.items():
        if pick < w:
            caught = key
            break
        pick -= w
    info = fish_info(caught, rules) or {}
    rarity = info.get("rarity") or "common"
    _note_pressure(state, caught, rules)
    first = record_catch(state, caught, player, bait, rules)
    packed, dropped, phrase = give_or_drop_at_player(state, player, caught, 1, rules)
    name = fish_name(caught)
    article = "an" if name[:1] in "aeiou" else "a"
    if dropped and not packed:
        msg = f"{who(player, 'catch', 'catches')} {article} {name} {source} on {used}. {phrase}"
    else:
        msg = f"{who(player, 'catch', 'catches')} {article} {name} {source} on {used} {phrase}."
    if rarity == "rare":
        msg += " A rare one!"
    if first:
        msg += f" New page in the fish book: {name}."
    log_append(state, msg, player)
    grant_xp(state, player, "fishing", fish_xp(rarity, rules))
    msg = _kotatsu_after_fishing(state, msg)
    return True, msg


def dig_worms_blocker(state: dict, player: str | None, rules: dict | None = None) -> str | None:
    from hills import player_area, AREA_FARM
    from engine import player_where, get_tile, is_cabin_at
    from gear import player_has_tool
    from inventory import TOOL_SHOVEL

    if not player:
        return "Say who is digging."
    if player_area(state, player) != AREA_FARM:
        return "Dig for worms in the garden: a farm plot outside the cabin."
    r, c = player_where(state, player)
    if is_cabin_at(r, c):
        return "Dig for worms in a farm plot, not at the cabin."
    if season_of(state) == "winter":
        return "The garden is frozen hard. The worms are deep asleep until spring."
    if not player_has_tool(state, player, TOOL_SHOVEL):
        return "You need a shovel in your hands or backpack to dig for worms."
    tile = get_tile(state, r, c)
    if int(tile.get("worms_dug_day") or 0) == int(state.get("day") or 1):
        return "You already dug this plot for worms today. Try another plot."
    return None


def worm_chance(state: dict, rules: dict | None = None) -> int:
    if season_of(state) == "winter":
        return 0
    return _num((fishing_rules(rules).get("worm_chance") or {}).get(weather_of(state)), 35)


def worm_haul(state: dict, rules: dict | None = None) -> int:
    cfg = fishing_rules(rules)
    if weather_of(state) in {"rain", "storm"}:
        return max(1, _num(cfg.get("worms_wet"), 2))
    return max(1, _num(cfg.get("worms_dry"), 1))


def dig_worms_energy(rules: dict | None = None) -> int:
    return max(0, _num(fishing_rules(rules).get("dig_worms_energy"), 10))


def dig_worms(state: dict, player: str, rules: dict | None = None) -> tuple[bool, str]:
    """Dig the plot you stand on for worms (once per plot per day). Crops are not harmed."""
    from engine import log_append, who, player_where, get_tile, describe_place
    from inventory import give_or_drop_at_player

    rules = _rules(rules)
    blocked = dig_worms_blocker(state, player, rules)
    if blocked:
        return False, blocked
    r, c = player_where(state, player)
    tile = get_tile(state, r, c)
    tile["worms_dug_day"] = int(state.get("day") or 1)
    here = describe_place(r, c)
    if _roll(state, 0xD16 + r * 31 + c * 7) % 100 >= worm_chance(state, rules):
        msg = f"{who(player, 'dig', 'digs')} at {here} for worms but turns up only bare soil."
        log_append(state, msg, player)
        return True, msg
    n = worm_haul(state, rules)
    packed, dropped, phrase = give_or_drop_at_player(state, player, WORM, n, rules)
    label = bait_name(WORM, n)
    if dropped and not packed:
        msg = f"{who(player, 'dig', 'digs')} up {n} {label} at {here}. {phrase}"
    else:
        msg = f"{who(player, 'dig', 'digs')} up {n} {label} at {here} {phrase}."
    log_append(state, msg, player)
    return True, msg


# --- fish book -----------------------------------------------------------

def record_catch(state: dict, fish_key: str, player: str | None, bait: str | None, rules: dict | None = None) -> bool:
    """Fill in (or add to) a fish book page. True on the first catch of that fish."""
    book = state.get("fish_book")
    if not isinstance(book, dict):
        book = {}
        state["fish_book"] = book
    page = book.get(fish_key)
    first = not isinstance(page, dict)
    if first:
        page = {
            "first_day": int(state.get("day") or 1),
            "first_season": season_of(state),
            "first_by": player,
            "caught": 0,
            "seasons": [],
            "weathers": [],
            "baits": [],
        }
        book[fish_key] = page
    page["caught"] = int(page.get("caught") or 0) + 1
    for field, value in (("seasons", season_of(state)), ("weathers", weather_of(state)), ("baits", bait)):
        seen = page.get(field)
        if not isinstance(seen, list):
            seen = []
        if value and value not in seen:
            seen.append(value)
        page[field] = seen
    return first


WEATHER_WORDS = {
    "sun": "clear days", "cloud": "grey days", "rain": "rain", "storm": "storms",
    "snow": "snowfall", "aurora": "aurora nights",
}


def book_pages(state: dict, rules: dict | None = None) -> list[dict]:
    """Every species in table order: a filled page once caught, a season hint before."""
    from engine import display_name

    book = state.get("fish_book") if isinstance(state.get("fish_book"), dict) else {}
    pressure = pressure_counts(state, rules)
    pages = []
    for key in FISH:
        info = fish_info(key, rules) or {}
        seasons = list(info.get("seasons") or [])
        season_txt = " and ".join(seasons)
        if seasons == ["winter"]:
            season_txt += " (ice fishing)"
        page = book.get(key) if isinstance(book.get(key), dict) else None
        entry = {
            "id": key,
            "caught": bool(page),
            "seasons": seasons,
            "season_text": season_txt,
            "rarity": info.get("rarity") or "common",
            "tier": FISH_TIER_OF.get(key, ""),
        }
        if page:
            first_by = page.get("first_by")
            entry.update({
                "name": info.get("name") or key,
                "description": info.get("description") or "",
                "sell_price": info.get("sell_price"),
                "count": int(page.get("caught") or 0),
                "first_day": page.get("first_day"),
                "first_by": display_name(first_by) if first_by else "",
                "likes": [WEATHER_WORDS.get(w, w) for w in (info.get("likes") or [])],
                "baits": [bait_name(b) for b in (info.get("baits") or [])],
                "weathers_seen": [WEATHER_WORDS.get(w, w) for w in (page.get("weathers") or [])],
                "this_week": int(pressure.get(key, 0) or 0),
            })
        pages.append(entry)
    return pages


def page_text(p: dict) -> str:
    """One fish book line (no leading name for unknown pages)."""
    if not p["caught"]:
        article = "an" if p["rarity"][:1] in "aeiou" else "a"
        return f"??? — {article} {p['rarity']} {p['season_text']} fish. Not caught yet."
    bits = [
        p["rarity"],
        f"bites in {p['season_text']}",
        f"likes {' and '.join(p['likes'])}" if p["likes"] else "",
        f"bait: {', '.join(p['baits'])}",
        f"sells for {p['sell_price']}G" if p.get("sell_price") else "",
        f"cooks as {FISH_TIER_NAMES.get(p.get('tier'), 'a fish')}" if p.get("tier") else "",
        f"caught {p['count']}",
        f"first on day {p['first_day']}" + (f" by {p['first_by']}" if p.get("first_by") else ""),
        f"seen in {', '.join(p['weathers_seen'])}" if p["weathers_seen"] else "",
        f"{p['this_week']} caught this week, so a little warier" if p.get("this_week") else "",
    ]
    return f"{p['name']}: " + "; ".join(b for b in bits if b) + "."


def format_fish_book(state: dict, rules: dict | None = None) -> str:
    pages = book_pages(state, rules)
    found = sum(1 for p in pages if p["caught"])
    lines = [f"Fish book ({found} of {len(pages)} pages)"]
    lines.extend("  " + page_text(p) for p in pages)
    return "\n".join(lines) + "\n"


def pond_summary(state: dict, player: str | None, rules: dict | None = None) -> str:
    """One sentence for the pond tile in look / describe."""
    frozen = pond_frozen(state)
    head = (
        "The pond is frozen over; cut a hole and ice fish for the winter set."
        if frozen else "A still hill pond with reeds at the edge."
    )
    if not player:
        return head
    bits = []
    if not has_rod(state, player):
        bits.append("You need a fishing rod (honour store) to fish here.")
    else:
        bait = leftmost_bait(state, player)
        if not bait:
            bits.append("You have a rod but no bait in your backpack.")
        else:
            odds = catch_odds(state, player, bait, rules)
            chance = bite_chance(state, player, bait, rules)
            if odds:
                top = ", ".join(f"{fish_name(k)} {pct}%" for k, pct in odds[:4])
                bits.append(
                    f"Fishing with {bait_name(bait)} (your leftmost bait): about {chance}% bite chance; "
                    f"bites would be {top}."
                )
            else:
                bits.append(f"Nothing here takes {bait_name(bait)} this season; move other bait left.")
    return head + " " + " ".join(bits)


def _kotatsu_after_fishing(state: dict, msg: str) -> str:
    """Kotatsu moves in after a player first fishes (any cast)."""
    import kotatsu

    k = kotatsu.kotatsu_state(state)
    if not k["present"] and not k["ever_arrived"]:
        note = kotatsu.arrive(state, "She came to see what the fishing was about.")
        from engine import log_append
        log_append(state, note, None)
        return f"{msg} {note}"
    return msg
