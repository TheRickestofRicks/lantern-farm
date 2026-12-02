"""Cabin beds: new farms start with two single beds; a double bed is a wood upgrade.

See docs/RULES.md. The bed tile is cabin row 1 col 1. A missing bed_kind on
an older save is a double bed (the original furniture). New games set
bed_kind to "single". Sleeping close needs both players on a double bed
(and Promise Rings); single beds never give that bonus.
"""

from __future__ import annotations

BED_KIND_KEY = "bed_kind"
KIND_SINGLE = "single"
KIND_DOUBLE = "double"
KIND_NONE = "none"
DEFAULT_ROW = 1
DEFAULT_COL = 1
DEFAULT_BUILD_COST = {"wood": 5}
DEFAULT_UPGRADE_COST = {"wood": 15}


def _rules(rules: dict | None = None) -> dict:
    if rules is not None:
        return rules
    from engine import load_rules

    return load_rules()


def beds_rules(rules: dict | None = None) -> dict:
    raw = _rules(rules).get("beds")
    return raw if isinstance(raw, dict) else {}


def bed_tile(rules: dict | None = None) -> tuple[int, int]:
    from cabin import CABIN_BED

    cfg = beds_rules(rules)
    try:
        row = int(cfg.get("row") or DEFAULT_ROW)
        col = int(cfg.get("col") or DEFAULT_COL)
    except (TypeError, ValueError):
        row, col = CABIN_BED
    return row, col


def normalize_bed_kind(raw) -> str | None:
    name = str(raw or "").strip().lower().replace("-", "_")
    if name in {KIND_SINGLE, "singles", "single_beds", "single_bed"}:
        return KIND_SINGLE
    if name in {KIND_DOUBLE, "doubles", "double_bed", "double_beds"}:
        return KIND_DOUBLE
    if name in {KIND_NONE, "missing", "no", "absent"}:
        return KIND_NONE
    return None


def bed_kind(state: dict | None) -> str | None:
    """'single', 'double', or None when the cabin has no bed."""
    kind = normalize_bed_kind((state or {}).get(BED_KIND_KEY))
    if kind == KIND_NONE:
        return None
    if kind:
        return kind
    # Unmigrated older saves: the original furniture was a double bed.
    if state is None or BED_KIND_KEY not in (state or {}):
        return KIND_DOUBLE
    return None


def bed_is_double(state: dict | None) -> bool:
    return bed_kind(state) == KIND_DOUBLE


def bed_is_single(state: dict | None) -> bool:
    return bed_kind(state) == KIND_SINGLE


def bed_is_present(state: dict | None) -> bool:
    return bed_kind(state) in {KIND_SINGLE, KIND_DOUBLE}


def bed_display_name(state: dict | None) -> str:
    kind = bed_kind(state)
    if kind == KIND_SINGLE:
        return "single beds"
    if kind == KIND_DOUBLE:
        return "double bed"
    return "bed"


def bed_build_cost(rules: dict | None = None) -> dict[str, int]:
    cfg = beds_rules(rules)
    raw = cfg.get("build") if isinstance(cfg.get("build"), dict) else DEFAULT_BUILD_COST
    out: dict[str, int] = {}
    for key, val in raw.items():
        try:
            n = int(val)
        except (TypeError, ValueError):
            continue
        if n > 0:
            out[str(key)] = n
    return out or dict(DEFAULT_BUILD_COST)


def bed_upgrade_cost(rules: dict | None = None) -> dict[str, int]:
    cfg = beds_rules(rules)
    raw = cfg.get("upgrade") if isinstance(cfg.get("upgrade"), dict) else DEFAULT_UPGRADE_COST
    out: dict[str, int] = {}
    for key, val in raw.items():
        try:
            n = int(val)
        except (TypeError, ValueError):
            continue
        if n > 0:
            out[str(key)] = n
    return out or dict(DEFAULT_UPGRADE_COST)


def install_single_beds(state: dict) -> None:
    """Put two single beds on the bed tile (new farms and tests)."""
    state[BED_KIND_KEY] = KIND_SINGLE


def install_double_bed(state: dict) -> None:
    """Put the double bed on the bed tile (older saves and tests)."""
    state[BED_KIND_KEY] = KIND_DOUBLE


def migrate_bed(state: dict) -> bool:
    """Grandfather a missing bed_kind as a double bed. Do not change new singles."""
    if not isinstance(state, dict):
        return False
    if normalize_bed_kind(state.get(BED_KIND_KEY)):
        return False
    state[BED_KIND_KEY] = KIND_DOUBLE
    return True


def player_at_bed_tile(state: dict, player: str | None, rules: dict | None = None) -> bool:
    if not player:
        return False
    from cabin import player_at_cabin_tile

    return player_at_cabin_tile(state, player, "bed")


def _have_pack_cost(state: dict, player: str, cost: dict[str, int], rules: dict | None = None) -> tuple[bool, str]:
    from inventory import have_cost

    return have_cost(state, player, cost, rules, pack_only=True)


def _pay_pack_cost(state: dict, player: str, cost: dict[str, int], rules: dict | None = None) -> None:
    from inventory import pay_cost

    pay_cost(state, player, cost, rules, pack_only=True)


def build_bed(state: dict, player: str, rules: dict | None = None, crops=None) -> tuple[bool, str]:
    """Place two single beds at the cabin bed tile for 5 wood, if none are there."""
    from engine import log_append, display_name
    from inventory import item_name

    rules = _rules(rules)
    if bed_is_present(state):
        return False, f"The cabin already has {bed_display_name(state)}."
    if not player_at_bed_tile(state, player, rules):
        row, col = bed_tile(rules)
        return False, (
            f"Stand at row {row} col {col} in the cabin (the bed tile) "
            "to build single beds."
        )
    cost = bed_build_cost(rules)
    ok, err = _have_pack_cost(state, player, cost, rules)
    if not ok:
        parts = " and ".join(item_name(k, v, crops, state=state) for k, v in cost.items())
        return False, f"Building single beds needs {parts}. {err}"
    _pay_pack_cost(state, player, cost, rules)
    install_single_beds(state)
    msg = (
        f"{display_name(player)} builds two single beds in the cabin. "
        "Upgrade them with 15 wood to make a double bed."
    )
    log_append(state, msg, player)
    return True, msg


def upgrade_bed(state: dict, player: str, rules: dict | None = None, crops=None) -> tuple[bool, str]:
    """Replace the single beds with a double bed for 15 wood. No ring gate."""
    from engine import log_append, display_name
    from inventory import item_name

    rules = _rules(rules)
    if not bed_is_present(state):
        row, col = bed_tile(rules)
        return False, (
            f"There are no beds yet. Stand at row {row} col {col} in the cabin "
            "and build single beds (5 wood)."
        )
    if bed_is_double(state):
        return False, "The cabin already has a double bed."
    if not player_at_bed_tile(state, player, rules):
        return False, "Stand at the single beds to upgrade them to a double bed."
    cost = bed_upgrade_cost(rules)
    ok, err = _have_pack_cost(state, player, cost, rules)
    if not ok:
        parts = " and ".join(item_name(k, v, crops, state=state) for k, v in cost.items())
        return False, f"Upgrading to a double bed needs {parts}. {err}"
    _pay_pack_cost(state, player, cost, rules)
    install_double_bed(state)
    msg = (
        f"{display_name(player)} builds a double bed in place of the singles. "
        "Sleeping close needs Promise Rings and both of you in this bed."
    )
    log_append(state, msg, player)
    return True, msg


def legal_bed_actions(state: dict, player: str, rules: dict | None = None) -> list[str]:
    from engine import energy_cost, player_slot

    rules = _rules(rules)
    if not player_at_bed_tile(state, player, rules):
        return []
    energy = int(player_slot(state, player).get("energy") or 0)
    out: list[str] = []
    if not bed_is_present(state):
        if energy >= energy_cost("build_bed", rules):
            out.append("build bed")
        return out
    if bed_is_single(state) and energy >= energy_cost("upgrade_bed", rules):
        out.append("build double bed")
        out.append("upgrade bed")
    return out


def bed_view(state: dict, player: str | None, rules: dict | None = None) -> dict:
    rules = _rules(rules)
    row, col = bed_tile(rules)
    kind = bed_kind(state)
    return {
        "kind": kind,
        "present": bed_is_present(state),
        "single": bed_is_single(state),
        "double": bed_is_double(state),
        "name": bed_display_name(state),
        "build_cost": bed_build_cost(rules),
        "upgrade_cost": bed_upgrade_cost(rules),
        "row": row,
        "col": col,
        "at_site": bool(player and player_at_bed_tile(state, player, rules)),
        "legal": legal_bed_actions(state, player, rules) if player else [],
    }
