"""Kitchen pantry: a 4-wood upgrade above the stove and cutting board.

12 slots, food only, stacks up to 8. Pantry food never counts toward the mice
threshold and mice never eat it (kotatsu.stored_food only reads the chest).
Opened with the Pantry button in the kitchen window; drag-and-drop works like
the chest via `transfer pack <n> pantry <n>`.
"""

from __future__ import annotations

PANTRY_KEY = "pantry"
PANTRY_SLOTS = 12
PANTRY_STACK = 8
PANTRY_WOOD = 4


def pantry_state(state: dict) -> dict:
    p = state.get(PANTRY_KEY)
    if not isinstance(p, dict):
        p = {}
        state[PANTRY_KEY] = p
    p.setdefault("built", False)
    slots = p.get("slots")
    if not isinstance(slots, list):
        slots = []
    slots = list(slots[:PANTRY_SLOTS]) + [None] * (PANTRY_SLOTS - len(slots))
    p["slots"] = slots
    return p


def pantry_is_built(state: dict) -> bool:
    p = state.get(PANTRY_KEY)
    return isinstance(p, dict) and bool(p.get("built"))


def migrate_pantry(state: dict) -> bool:
    before = state.get(PANTRY_KEY)
    snap = (before.get("built"), list(before.get("slots") or [])) if isinstance(before, dict) else None
    p = pantry_state(state)
    return snap != (p.get("built"), list(p["slots"]))


def is_pantry_food(item: str | None, crops=None, rules=None) -> bool:
    import kotatsu
    return kotatsu._is_stored_food(item, crops, rules)


def _at_kitchen(state: dict, player: str | None) -> bool:
    from cabin import player_at_cabin_tile
    return bool(player) and player_at_cabin_tile(state, player, "kitchen")


def build_pantry(state: dict, player: str, rules=None, crops=None) -> tuple[bool, str]:
    from engine import display_name, log_append
    from inventory import have_cost, pay_cost, sync_inventory_view

    p = pantry_state(state)
    if p["built"]:
        return False, "The pantry is already built."
    if not _at_kitchen(state, player):
        return False, "Stand at the kitchen (row 3 col 2 in the cabin) to build the pantry."
    cost = {"wood": PANTRY_WOOD}
    ok, err = have_cost(state, player, cost, rules, pack_only=True)
    if not ok:
        return False, f"Building the pantry needs {PANTRY_WOOD} wood in your backpack. {err}"
    pay_cost(state, player, cost, rules, pack_only=True)
    p["built"] = True
    sync_inventory_view(state, rules)
    msg = (
        f"{display_name(player)} builds a pantry of floating cabinets above the stove and cutting board. "
        f"It has {PANTRY_SLOTS} slots for food, stacks of up to {PANTRY_STACK}. Mice never reach it."
    )
    log_append(state, msg, player)
    return True, msg


def move_pantry_slot(state, player, src, src_i, dest, dest_i, rules=None) -> tuple[bool, str]:
    """Move a stack between backpack and pantry slots (1-indexed), like the chest."""
    from inventory import pack_of, sync_inventory_view
    from chest import _slot_parts, _store_cap, _same_stack, _write_slot

    src = (src or "").strip().lower()
    dest = (dest or "").strip().lower()
    if {src, dest} - {"pack", "pantry"}:
        return False, "Move a stack between backpack and pantry slots."
    p = pantry_state(state)
    if not p["built"]:
        return False, "There isn't a pantry yet. Build it at the kitchen (4 wood)."
    if not _at_kitchen(state, player):
        return False, "Stand at the kitchen to use the pantry."
    pack = pack_of(state, player, rules)
    pantry = p["slots"]
    try:
        si, di = int(src_i), int(dest_i)
    except (TypeError, ValueError):
        return False, "Use slot numbers starting at 1."
    src_list = pack if src == "pack" else pantry
    dest_list = pack if dest == "pack" else pantry
    if si < 1 or si > len(src_list):
        return False, f"That {'backpack' if src == 'pack' else 'pantry'} slot is missing."
    if di < 1 or di > len(dest_list):
        return False, f"That {'backpack' if dest == 'pack' else 'pantry'} slot is missing."
    if src == dest and si == di:
        return True, "Moved."
    src_slot = src_list[si - 1]
    if not src_slot or not src_slot.get("item"):
        return False, f"That {'backpack' if src == 'pack' else 'pantry'} slot is empty."
    src_item, src_count, src_tier, src_enchant = _slot_parts(src_slot)
    if dest == "pantry" and not is_pantry_food(src_item, None, rules):
        return False, "The pantry only holds food."

    def cap(item, store):
        if store == "pantry":
            return PANTRY_STACK
        return _store_cap(item, "pack", rules)

    dest_slot = dest_list[di - 1]
    dest_cap = cap(src_item, dest)
    if not dest_slot or not dest_slot.get("item"):
        take = min(src_count, dest_cap)
        _write_slot(dest_list, di - 1, src_item, take, src_tier, rules, src_enchant)
        _write_slot(src_list, si - 1, src_item, src_count - take, src_tier, rules, src_enchant)
    elif _same_stack(src_slot, dest_slot):
        dest_count = int(dest_slot.get("count") or 0)
        room = dest_cap - dest_count
        if room <= 0:
            return False, "That stack is already full."
        take = min(src_count, room)
        dest_slot["count"] = dest_count + take
        _write_slot(src_list, si - 1, src_item, src_count - take, src_tier, rules, src_enchant)
    else:
        dest_item, dest_count, dest_tier, dest_enchant = _slot_parts(dest_slot)
        if src == "pantry" and not is_pantry_food(dest_item, None, rules):
            return False, "The pantry only holds food."
        if src_count > dest_cap or dest_count > cap(dest_item, src):
            return False, "Those stacks don't both fit if you swap them."
        src_list[si - 1], dest_list[di - 1] = dest_slot, src_slot
    p["slots"] = pantry
    sync_inventory_view(state, rules)
    return True, "Moved."


def public_pantry(state: dict, viewer: str | None = None, rules=None) -> dict:
    p = pantry_state(state)
    slots = []
    for s in p["slots"]:
        if s and s.get("item"):
            slots.append({"item": s.get("item"), "count": int(s.get("count") or 0)})
        else:
            slots.append(None)
    return {
        "built": bool(p["built"]),
        "slots": slots,
        "size": PANTRY_SLOTS,
        "stack": PANTRY_STACK,
        "wood": PANTRY_WOOD,
        "at_kitchen": _at_kitchen(state, viewer),
    }
