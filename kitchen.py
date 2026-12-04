"""Kitchen cooking window: toss ingredients, cooking skill, and recipe learning.

LUM-119. Cooking at the kitchen is a popup like the crafting table. You toss
ingredients into the pot. An exact recipe match makes that dish; anything else
makes a weak Ingredient Soup. Recipes are learned when your cooking level
reaches the recipe's level, and the right ingredients (tossed, or held at the
cabin, the older rule) discover a recipe early.
"""

from __future__ import annotations

INGREDIENT_SOUP = "ingredient_soup"
DANDELION_TEA = "dandelion_tea"

# Cooking level that learns each recipe, if rules.json does not say.
# Starting book (strawberry jam, kabocha soup) is level 0.
DEFAULT_RECIPE_LEVELS = {
    "strawberry_jam": 0,
    "kabocha_soup": 0,
    "roasted_chestnuts": 1,
    "pumpkin_soup": 1,
    "bread_and_butter": 1,
    "root_stew": 1,
    "onion_soup": 2,
    "mushroom_soup": 2,
    "strawberry_milk": 2,
    "dandelion_tea": 2,
    "jam_toast": 3,
    "buttered_kabocha": 3,
    "roasted_potatoes": 3,
    "garden_salad": 3,
    "garden_soup": 4,
    "rhubarb_jam": 4,
    "asparagus_and_peas": 5,
    "succotash": 5,
    "creamed_spinach": 5,
    "three_sisters": 6,
    "kabocha_cream_soup": 6,
    "rhubarb_strawberry_jam": 6,
    "small_fish_sashimi": 7,
    "grilled_small_fish": 7,
    "protein_fish_sashimi": 8,
    "grilled_protein_fish": 8,
    "small_fish_chowder": 8,
    "fatty_fish_sashimi": 9,
    "grilled_fatty_fish": 9,
    "protein_fish_chowder": 9,
    "fatty_fish_chowder": 10,
}


def _cooking_cfg(rules: dict | None) -> dict:
    raw = (rules or {}).get("cooking")
    return raw if isinstance(raw, dict) else {}


def recipe_unlock_level(rec_id: str, rules: dict | None = None) -> int:
    cfg = _cooking_cfg(rules)
    levels = cfg.get("recipe_levels")
    if isinstance(levels, dict) and rec_id in levels:
        try:
            return max(0, int(levels[rec_id]))
        except (TypeError, ValueError):
            pass
    # A recipe with no listed level is only learned by discovering it.
    return int(DEFAULT_RECIPE_LEVELS.get(rec_id, 99))


def cooking_level(state: dict, player: str | None, rules: dict | None = None) -> int:
    from xp import skill_level

    return skill_level(state, player, "cooking", rules)


def cooking_slow_bonus(state: dict, player: str | None, rules: dict | None = None) -> int:
    """+1 slow energy per 2 cooking levels, up to +5 (level 10)."""
    level = min(10, max(0, cooking_level(state, player, rules)))
    return min(5, level // 2)


def is_cooked_dish(item: str | None, rules: dict | None = None) -> bool:
    """Kitchen dishes, including sashimi, dandelion tea, and ingredient soup."""
    if not item:
        return False
    from inventory import recipes

    return item in recipes(rules)


def known_recipe_ids(state: dict, player: str | None, rules: dict | None = None) -> list[str]:
    """Discovered recipes plus recipes this player's cooking level has learned."""
    from inventory import recipes
    from engine import discovered_recipe_ids, ensure_discovered_recipes

    ensure_discovered_recipes(state, rules)
    recs = recipes(rules)
    found = list(discovered_recipe_ids(state, rules))
    level = cooking_level(state, player, rules)
    for rec_id, rec in recs.items():
        if rec.get("toss_only"):
            continue
        if rec_id in found:
            continue
        if recipe_unlock_level(rec_id, rules) <= level:
            found.append(rec_id)
    return found


def _slot_accepts(rec_id: str, rec: dict) -> list[tuple[frozenset[str], int]]:
    from inventory import (
        recipe_ingredients,
        JAM_BERRY_ITEMS,
        SOUP_MUSHROOM_ITEMS,
        ingredient_group_items,
    )

    slots: list[tuple[frozenset[str], int]] = []
    berry_need = int(rec.get("berries") or 0)
    for item, n in recipe_ingredients(rec):
        if item == "strawberry" and berry_need:
            slots.append((frozenset(JAM_BERRY_ITEMS), int(n)))
            continue
        if item in SOUP_MUSHROOM_ITEMS:
            slots.append((frozenset(SOUP_MUSHROOM_ITEMS), int(n)))
            continue
        group = ingredient_group_items(item)
        if group:
            slots.append((frozenset(group), int(n)))
            continue
        slots.append((frozenset({item}), int(n)))
    return slots


def _exact_cover(tossed: dict[str, int], slots: list[tuple[frozenset[str], int]]) -> bool:
    """True when the tossed multiset fills every slot and leaves nothing over."""
    need_total = sum(n for _acc, n in slots)
    if sum(tossed.values()) != need_total:
        return False
    if need_total == 0:
        return False

    items = [(item, int(n)) for item, n in tossed.items() if int(n) > 0]

    def rec(i: int, remaining: list[int]) -> bool:
        if i >= len(items):
            return all(v == 0 for v in remaining)
        item, count = items[i]
        # Distribute `count` units of this item across slots that accept it.
        options = [j for j, (acc, _n) in enumerate(slots) if item in acc]

        def place(k: int, left: int, rem: list[int]) -> bool:
            if left == 0:
                return rec(i + 1, rem)
            if k >= len(options):
                return False
            j = options[k]
            max_take = min(left, rem[j])
            for take in range(max_take, -1, -1):
                rem[j] -= take
                if place(k + 1, left - take, rem):
                    rem[j] += take
                    return True
                rem[j] += take
            return False

        return place(0, count, remaining)

    return rec(0, [n for _acc, n in slots])


def matching_recipes(tossed: dict[str, int], rules: dict | None = None) -> list[str]:
    from inventory import recipes

    hits = []
    for rec_id, rec in recipes(rules).items():
        if rec.get("toss_only"):
            continue
        slots = _slot_accepts(rec_id, rec)
        if _exact_cover(tossed, slots):
            hits.append(rec_id)
    return hits


def tossable_items(rules: dict | None = None) -> set[str]:
    """Items that can go in the pot: anything a recipe uses, including pools."""
    from inventory import (
        recipes,
        recipe_ingredients,
        JAM_BERRY_ITEMS,
        SOUP_MUSHROOM_ITEMS,
        ingredient_group_items,
    )

    out: set[str] = set()
    for rec_id, rec in recipes(rules).items():
        if rec.get("toss_only"):
            continue
        berry_need = int(rec.get("berries") or 0)
        for item, _n in recipe_ingredients(rec):
            if item == "strawberry" and berry_need:
                out.update(JAM_BERRY_ITEMS)
                continue
            if item in SOUP_MUSHROOM_ITEMS:
                out.update(SOUP_MUSHROOM_ITEMS)
                continue
            group = ingredient_group_items(item)
            if group:
                out.update(group)
                continue
            out.add(item)
    return out


def parse_toss(args: list[str], rules: dict | None = None) -> tuple[dict[str, int] | None, str | None]:
    """Parse `2 dandelion` / `dandelion 2` / comma lists into item counts."""
    from inventory import normalize_item

    if not args:
        return None, "Toss ingredients into the pot. Example: cook 2 dandelion"
    text = " ".join(args).replace(",", " ")
    tokens = [t for t in text.split() if t.lower() not in {"and", "with", "plus"}]
    counts: dict[str, int] = {}
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isdigit():
            n = int(tok)
            if i + 1 >= len(tokens):
                return None, "A count needs an ingredient after it."
            # gather item words until next number
            j = i + 1
            words = []
            while j < len(tokens) and not tokens[j].isdigit():
                words.append(tokens[j])
                j += 1
            item = normalize_item(" ".join(words))
            if not item:
                return None, f"Unknown ingredient {' '.join(words)!r}."
            counts[item] = counts.get(item, 0) + max(1, n)
            i = j
            continue
        # item words, optional trailing count
        j = i
        words = []
        while j < len(tokens) and not tokens[j].isdigit():
            words.append(tokens[j])
            j += 1
        n = 1
        if j < len(tokens) and tokens[j].isdigit():
            n = int(tokens[j])
            j += 1
        item = normalize_item(" ".join(words))
        if not item:
            return None, f"Unknown ingredient {' '.join(words)!r}."
        counts[item] = counts.get(item, 0) + max(1, n)
        i = j
    if not counts:
        return None, "Toss ingredients into the pot. Example: cook 2 dandelion"
    return counts, None


def _named_recipe(phrase: str, rules: dict | None = None) -> str | None:
    from inventory import recipes, normalize_item

    recs = recipes(rules)
    key = normalize_item(phrase) or phrase.strip().lower().replace(" ", "_")
    if key in recs and not recs[key].get("toss_only"):
        return key
    lowered = phrase.strip().lower()
    for rec_id, rec in recs.items():
        if rec.get("toss_only"):
            continue
        name = str(rec.get("name") or "").strip().lower()
        if name and name == lowered:
            return rec_id
    return None


def _cooking_xp_amount(key: str, rules: dict | None = None) -> int:
    from xp import xp_table

    section = xp_table(rules).get("cooking") or {}
    try:
        return max(0, int(section.get(key, 0)))
    except (TypeError, ValueError):
        return 0


def grant_cooking_xp(state: dict, player: str, kind: str, rules: dict | None = None) -> int:
    from xp import grant_xp

    return grant_xp(state, player, "cooking", _cooking_xp_amount(kind, rules), rules)


def _stove_ok(state: dict, rec: dict | None) -> bool:
    from engine import recipe_needs_stove, stove_is_fueled

    if rec is None:
        return stove_is_fueled(state)
    return (not recipe_needs_stove(rec)) or stove_is_fueled(state)


def cook_toss(
    state: dict,
    args: list[str],
    player: str,
    rules: dict | None = None,
    crops: dict | None = None,
    *,
    choose: str | None = None,
) -> tuple[bool, str]:
    """Toss ingredients. Exact recipe -> that dish; otherwise Ingredient Soup.

    `choose` is a recipe id when the tossed set matches more than one dish
    (sashimi vs grilled fish).
    """
    from cabin import player_at_cabin_tile
    from inventory import recipes, item_name, pack_has, take_available, store_item, pack_space_for
    from engine import (
        discovered_recipe_ids,
        mark_recipe_discovered,
        recipe_needs_stove,
        stove_is_fueled,
        display_name,
        log_append,
    )

    rules = rules or load_rules_safe()
    crops = crops or load_crops_safe()
    if not player_at_cabin_tile(state, player, "kitchen"):
        return False, "Cook at the kitchen inside the cabin."

    phrase = " ".join(args).strip()
    named = _named_recipe(phrase, rules) if phrase else None
    if named:
        from engine import craft

        # craft() grants the cooking XP itself.
        return craft(state, named, player, rules, crops)

    tossed, err = parse_toss(args, rules)
    if err:
        return False, err
    allowed = tossable_items(rules)
    bad = [item for item in tossed if item not in allowed]
    if bad:
        names = ", ".join(item_name(b, tossed[b], crops, rules) for b in bad)
        return False, f"That doesn't go in the pot: {names}."

    for item, n in tossed.items():
        if not pack_has(state, player, item, n, rules):
            return False, f"You don't have {item_name(item, n, crops, rules)} in your backpack."

    recs = recipes(rules)
    matches = matching_recipes(tossed, rules)
    fueled = stove_is_fueled(state)
    usable = []
    blocked_stove = []
    for rec_id in matches:
        rec = recs.get(rec_id) or {}
        if recipe_needs_stove(rec) and not fueled:
            blocked_stove.append(rec_id)
        else:
            usable.append(rec_id)

    if choose:
        want = str(choose).lower()
        picked = [r for r in matches if want in r]
        if len(picked) != 1:
            return False, "That dish doesn't match what you tossed in."
        choose = picked[0]
        if choose in blocked_stove:
            return False, "Load wood into the stove first. Take wood from the chest into your backpack, then stand at the kitchen and use: fuel stove"
        usable = [choose]

    if not matches and not fueled:
        return False, (
            "The stove needs wood before you can cook. "
            "Load wood from your backpack, then stand at the kitchen and use: fuel stove"
        )

    if not usable and blocked_stove:
        names = ", ".join((recs[r].get("name") or r.replace("_", " ")) for r in blocked_stove)
        return False, (
            f"That would be {names}, but the stove needs wood first. "
            "Load wood from your backpack, then stand at the kitchen and use: fuel stove"
        )

    if len(usable) > 1 and not choose:
        names = ", ".join((recs[r].get("name") or r.replace("_", " ")) for r in usable)
        return False, (
            f"That could be {names}. Choose one in the kitchen window, "
            "or say which dish, for example: cook sashimi"
        )

    # Consume tossed ingredients. Put back anything already taken if a later take fails.
    from inventory import add_to_pack
    taken: list[tuple[str, int]] = []
    for item, n in tossed.items():
        got = take_available(state, item, int(n), player, pack_only=True, rules=rules)
        if got:
            taken.append((item, got))
        if got < int(n):
            for back_item, back_n in taken:
                add_to_pack(state, player, back_item, back_n, rules)
            return False, f"You don't have {item_name(item, n, crops, rules)} in your backpack."

    discovered_new = False
    if len(usable) == 1:
        result = usable[0]
        from engine import ensure_discovered_recipes
        before = list(state.get("_discovered_before_action") or discovered_recipe_ids(state, rules))
        ensure_discovered_recipes(state, rules)
        mark_recipe_discovered(state, result, rules)
        discovered_new = result not in before
        xp_kind = "dish"
    else:
        result = INGREDIENT_SOUP
        xp_kind = "soup"

    store_item(state, result, 1, player, prefer="pack", rules=rules)
    from inventory import pack_has as _pack_has
    where = "the backpack" if _pack_has(state, player, result, 1, rules) else "the chest"
    gained = grant_cooking_xp(state, player, xp_kind, rules)
    if discovered_new and result != INGREDIENT_SOUP:
        gained += grant_cooking_xp(state, player, "discover", rules)
    name = item_name(result, 1, crops, rules)
    if result == INGREDIENT_SOUP:
        msg = f"{display_name(player)} tosses the ingredients together and makes {name} ({where})."
    else:
        msg = f"{display_name(player)} cooks {name} at the kitchen ({where})."
    if discovered_new and result != INGREDIENT_SOUP:
        msg += f" New recipe: {(recs.get(result) or {}).get('name') or result.replace('_', ' ')}."
    if gained:
        msg += f" +{gained} cooking XP."
    log_append(state, msg, player)
    return True, msg


def load_rules_safe():
    from engine import load_rules
    return load_rules()


def load_crops_safe():
    from engine import load_crops
    return load_crops()


def kitchen_payload(state: dict, crops: dict, rules: dict | None, player: str | None) -> dict:
    """Popup data: recipes you can make right now, and backpack ingredients you can toss."""
    from inventory import recipes, item_name, pack_of
    from engine import recipe_needs_stove, stove_is_fueled, recipe_is_craftable
    from cabin import player_at_cabin_tile

    rules = rules or load_rules_safe()
    at_kitchen = bool(player and player_at_cabin_tile(state, player, "kitchen"))
    fueled = stove_is_fueled(state)
    known = known_recipe_ids(state, player, rules)
    recs = recipes(rules)
    ready = []
    for rec_id in known:
        rec = recs.get(rec_id) or {}
        if rec.get("toss_only"):
            continue
        if not at_kitchen:
            continue
        if recipe_needs_stove(rec) and not fueled:
            continue
        if not recipe_is_craftable(state, rec_id, player, rules, crops):
            continue
        ready.append({
            "id": rec_id,
            "name": rec.get("name") or rec_id.replace("_", " "),
            "action": f"craft {rec_id}",
            "cooking_level": recipe_unlock_level(rec_id, rules),
        })
    pot_rules = []
    for rec_id, rec in recs.items():
        if rec.get("toss_only"):
            continue
        pot_rules.append({
            "id": rec_id,
            "name": rec.get("name") or rec_id.replace("_", " "),
            "needs_stove": recipe_needs_stove(rec),
            "known": rec_id in known,
            "slots": [{"items": sorted(acc), "count": n} for acc, n in _slot_accepts(rec_id, rec)],
        })
    soup = recs.get(INGREDIENT_SOUP) or {}
    toss = []
    allowed = tossable_items(rules)
    if player:
        counts: dict[str, int] = {}
        for slot in pack_of(state, player, rules):
            if not slot:
                continue
            item = slot.get("item")
            if item in allowed:
                counts[item] = counts.get(item, 0) + int(slot.get("count") or 1)
        for item, n in counts.items():
            toss.append({"id": item, "name": item_name(item, n, crops, rules), "count": n})
    return {
        "at_kitchen": at_kitchen,
        "stove_fueled": fueled,
        "cooking_level": cooking_level(state, player, rules),
        "slow_bonus": cooking_slow_bonus(state, player, rules),
        "ready": ready,
        "toss": toss,
        "pot_rules": pot_rules,
        "soup": {"id": INGREDIENT_SOUP, "name": soup.get("name") or "ingredient soup"},
    }
