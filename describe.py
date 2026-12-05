"""Full text view of Lantern Farm — every tile, exactly as the JSON is."""

from __future__ import annotations

from engine import (
    CABIN_COL,
    CABIN_ROW,
    COLS,
    ROWS,
    crop_info,
    crop_name,
    crop_name_plural,
    day_in_season,
    days_per_season,
    describe_where,
    display_name,
    get_tile,
    is_player_in_cabin,
    crop_cycle_days,
    crop_is_dormant,
    crop_hint,
    fertilizer_phrase,
    herbicide_phrase,
    day_first_player,
    is_perennial,
    grow_days,
    regrow_days,
    stock_noun,
    stock_word,
    known_players,
    legal_actions,
    format_legal_action,
    load_crops,
    load_rules,
    load_state,
    max_energy,
    migrate_state,
    normalize_season,
    normalize_player,
    recent_notes,
    season_journal_entries,
    SEASONS,
    year_for_day,
    player_slot,
    player_where,
    players_at,
    position_name,
    sleep_outlook,
    ready_status_lines,
    compact_log_entries_for_look,
    stage_label,
    till_hold_phrase,
    weather_forecast,
    wither_after,
)
from sprites import sprite_key

WEATHER_WORDS = {
    "sun": "clear and sunny",
    "cloud": "overcast",
    "rain": "rain (every plot is watered this morning)",
    "storm": "a storm (every plot is watered this morning)",
    "snow": "snow",
    "aurora": "an aurora night (clear)",
}

FORECAST_WORDS = {
    "sun": "clear",
    "cloud": "overcast",
    "rain": "rain",
    "storm": "storm",
    "snow": "snow",
    "aurora": "aurora night",
}

INVENTORY_ORDER = [
    "strawberry_seed",
    "strawberry",
    "everbearing_seedling",
    "everbearing",
    "kabocha_seed",
    "turnip_seed",
    "carrot_seed",
    "kabocha",
    "turnip",
    "carrot",
]


def _inventory_line(state: dict, crops: dict | None = None) -> str:
    inv = state.get("inventory", {})
    parts = []
    seen = set()
    for key in INVENTORY_ORDER:
        seen.add(key)
        count = int(inv.get(key, 0))
        if count <= 0:
            continue
        parts.append(_item_phrase(key, count, crops))
    for key, count in inv.items():
        if key in seen or int(count) <= 0:
            continue
        parts.append(_item_phrase(key, int(count), crops))
    if not parts:
        return "  (empty)"
    return "  " + ", ".join(parts)


def _pack_line(state: dict, crops: dict | None, viewer: str | None) -> str:
    from inventory import pack_of, item_name, stack_enchant
    if not viewer:
        return "  (no player)"
    parts = []
    for slot in pack_of(state, viewer):
        if slot and slot.get("item"):
            parts.append(item_name(
                slot["item"], int(slot.get("count") or 0), crops, state=state,
                tier=slot.get("tier") or "basic", enchant=stack_enchant(slot),
            ))
    empty = 4 - len(parts)
    if not parts:
        return "  (empty, 4 slots)"
    return "  " + ", ".join(parts) + (f"  · {empty} open slot(s)" if empty else "  · backpack is full")


def _skills_lines(state: dict, viewer: str | None, rules: dict | None = None) -> list[str]:
    """One line for the viewer's skills: overall level and each skill's level and XP."""
    if not viewer:
        return []
    from xp import xp_view, SKILLS

    view = xp_view(state, viewer, rules)
    bits = []
    for skill in SKILLS:
        rec = view["skills"][skill]
        tail = f"{rec['xp']} XP" if rec["capped"] else f"{rec['xp']} XP, {rec['next']} to next"
        bits.append(f"{skill} {rec['level']} ({tail})")
    return [f"Skills (overall {view['overall_level']}/{view['overall_cap']}): " + "; ".join(bits)]


def _chest_heading(state: dict) -> str:
    from chest import chest_is_built, chest_display_name
    if not chest_is_built(state):
        return "Cabin chest"
    name = chest_display_name(state)
    return name[:1].upper() + name[1:] if name else "Cabin chest"


def _chest_line(state: dict, crops: dict | None) -> str:
    from inventory import chest_of, item_name, stack_enchant
    from chest import chest_is_built, chest_display_name, chest_slot_count, filled_count
    if not chest_is_built(state):
        return "  (no chest yet — stand at row 1 col 2 in the cabin and `build chest` for 8 wood)"
    parts = []
    for slot in chest_of(state):
        if slot and slot.get("item"):
            parts.append(item_name(
                slot["item"], int(slot.get("count") or 0), crops, state=state,
                tier=slot.get("tier") or "basic", enchant=stack_enchant(slot),
            ))
    filled = filled_count(chest_of(state))
    size = chest_slot_count(state)
    extra = f"  · {filled}/{size} slots"
    if filled > size:
        extra += f" (overflow {filled - size} kept, nothing discarded)"
    if not parts:
        return f"  (empty{extra})"
    return "  " + ", ".join(parts) + extra


def _wearing_lines(state: dict, crops: dict | None, viewer: str | None) -> list[str]:
    """Clothes, boots, hands, and ring — the CLI counterpart of the web gear slots."""
    if not viewer:
        return []
    from gear import GEAR_SLOTS, gear_of
    from inventory import item_name, stack_enchant
    parts = []
    for kind in GEAR_SLOTS:
        worn = gear_of(state, viewer, kind)
        if worn and worn.get("item"):
            noun = item_name(
                worn["item"], int(worn.get("count") or 1), crops, state=state,
                tier=worn.get("tier") or "basic", enchant=stack_enchant(worn),
            )
            if noun.startswith("1 "):
                noun = noun[2:]
            parts.append(f"{kind}: {noun}")
        else:
            parts.append(f"{kind}: (empty)")
    return ["Wearing:", "  " + "  ·  ".join(parts)]


def _item_phrase(key: str, count: int, crops: dict | None = None) -> str:
    stock = None
    kind = key
    if key.endswith("_seedling"):
        kind = key[: -len("_seedling")]
        stock = "seedling"
    elif key.endswith("_crown") or key.endswith("_crowns"):
        kind = key[: -len("_crowns")] if key.endswith("_crowns") else key[: -len("_crown")]
        stock = "crown"
    elif key.endswith("_seed"):
        kind = key[: -len("_seed")]
        stock = "seed"
    from inventory import item_name
    if stock:
        return item_name(key if not key.endswith("_crowns") else kind + "_crown", count, crops)
    info = crop_info(crops or {}, kind) if crops is not None else {}
    if not info and crops is None:
        try:
            info = crop_info(load_crops(), kind) or {}
        except Exception:
            info = {}
    return f"{count} {crop_name_plural(kind, info, count)}"


# Default mini-map column width. Crop labels must fit this without mid-word cuts.
MAP_LABEL_WIDTH = 10

# Short forms only when the crop display name is longer than MAP_LABEL_WIDTH.
MAP_CROP_LABELS = {
    "everbearing": "e.berry",
}


def map_crop_label(kind: str, info: dict | None = None) -> str:
    """Mini-map crop name: full display name if it fits, else an explicit short form."""
    raw = (kind or "").strip()
    if not raw or raw == "?":
        return raw or "?"
    if raw in MAP_CROP_LABELS:
        return MAP_CROP_LABELS[raw]
    if info is None:
        info = crop_info(load_crops(), raw)
    name = crop_name(raw, info) or raw.replace("_", " ")
    if len(name) <= MAP_LABEL_WIDTH:
        return name
    spaced = raw.replace("_", " ")
    if len(spaced) <= MAP_LABEL_WIDTH:
        return spaced
    raise ValueError(
        f"No mini-map short label for {raw!r} ({name!r} is {len(name)} chars; "
        f"max {MAP_LABEL_WIDTH}). Add one to MAP_CROP_LABELS."
    )


def _ascii_cell(tile: dict) -> tuple[str, str]:
    """Two short lines for the mini map cell."""
    if tile.get("type") == "cabin":
        return "CABIN", "lantern"
    crop = tile.get("crop")
    wet = "wet" if tile.get("watered") else "dry"
    if crop:
        kind = crop.get("kind", "?")
        stage = crop.get("stage", "?")
        label = map_crop_label(kind)
        if stage in {"withered", "frost_bitten"}:
            short = "frost" if stage == "frost_bitten" else "wilt"
            mark = " *" if (tile.get("weedy") or tile.get("weed")) else ""
            return label, f"{short}{mark}"
        short = {
            "seed": "seed",
            "sprouting": "sprout",
            "growing": "grow",
            "regrowing": "regrow",
            "mature": "READY",
            "dormant": "rest",
            "withered": "wilt",
        }.get(stage, stage[:5])
        mark = " *" if (tile.get("weedy") or tile.get("weed")) else ""
        return label, f"{short} {wet}{mark}"
    mark = " *" if (tile.get("weedy") or tile.get("weed")) else ""
    if tile.get("tilled"):
        return "tilled", wet + mark
    return "soil", wet + mark


def _avatar_mark(state: dict, row: int, col: int, area: str | None = None, floor: int | None = None) -> str:
    marks = []
    seen = set()
    for name in players_at(state, row, col, area=area, floor=floor):
        initial = (display_name(name) or name or "?").strip()[:1].upper() or "?"
        if initial in seen:
            initial = (name or "?").strip()[:1].upper() or "?"
        seen.add(initial)
        marks.append(initial)
    return "".join(marks)


def ascii_map(state: dict, area: str | None = None, viewer: str | None = None) -> str:
    from hills import (
        AREA_HILLS, AREA_FARM, AREA_MINE, AREA_TOWN, AREA_CABIN, AREA_CELLAR, normalize_area, player_area, hills_tiles,
        get_hills_tile, map_cell_lines, area_title,
    )
    from mine import get_mine_tile, player_floor, map_cell_lines as mine_map_cell_lines
    from town import get_town_tile, map_cell_lines as town_map_cell_lines, ensure_town
    if area is None and viewer:
        area = player_area(state, viewer)
    area = normalize_area(area)
    floor = player_floor(state, viewer) if viewer and area == AREA_MINE else None
    widths = [10, 10, 10]
    # compute from content
    cells = []
    for r in range(1, ROWS + 1):
        row_cells = []
        for c in range(1, COLS + 1):
            if area == AREA_HILLS:
                tile = get_hills_tile(state, r, c) if hills_tiles(state) else {"type": "grass"}
                a, b = map_cell_lines(tile)
            elif area == AREA_MINE and floor:
                tile = get_mine_tile(state, floor, r, c)
                a, b = mine_map_cell_lines(tile)
            elif area == AREA_TOWN:
                ensure_town(state)
                tile = get_town_tile(state, r, c)
                a, b = town_map_cell_lines(tile)
            elif area == AREA_CABIN:
                from cabin import get_cabin_tile, map_cell_lines as cabin_map_cell_lines
                tile = get_cabin_tile(state, r, c)
                a, b = cabin_map_cell_lines(tile)
            elif area == AREA_CELLAR:
                from cellar import get_cellar_tile, map_cell_lines as cellar_map_cell_lines
                tile = get_cellar_tile(state, r, c)
                a, b = cellar_map_cell_lines(tile)
            else:
                a, b = _ascii_cell(get_tile(state, r, c))
            mark = _avatar_mark(state, r, c, area=area, floor=floor)
            if mark:
                b = f"{b} {mark}".strip()
            row_cells.append((a, b))
            widths[c - 1] = max(widths[c - 1], len(a), len(b), 8)
        cells.append(row_cells)

    def rule() -> str:
        return "  +" + "+".join("-" * (w + 2) for w in widths) + "+"

    lines = []
    header = "     " + "  ".join(f"{'col ' + str(c):^{w}}" for c, w in enumerate(widths, 1))
    lines.append(header)
    lines.append(rule())
    for r, row_cells in enumerate(cells, 1):
        top = "  |" + "|".join(f" {a:<{widths[i]}} " for i, (a, _b) in enumerate(row_cells)) + "|"
        bot = f"r{r} |" + "|".join(f" {b:<{widths[i]}} " for i, (_a, b) in enumerate(row_cells)) + "|"
        lines.append(top)
        lines.append(bot)
        lines.append(rule())
    return "\n".join(lines)


def runner_vine_phrase(crop: dict | None) -> str:
    """Look-text for a runner that is still joined by its vine."""
    from sprites import parse_runner_from, runner_vine_visible
    parent = parse_runner_from(crop)
    if not parent or not runner_vine_visible(crop):
        return ""
    return f" A runner from {position_name(*parent)}, still joined by its vine."


def crop_progress_phrase(crop: dict | None, info: dict | None) -> str:
    """Honest growth progress: never treat an establishing perennial as 'day 0 of N'."""
    if not crop:
        return ""
    stage = crop.get("stage")
    if stage in {"withered", "dormant", "frost_bitten"}:
        return ""
    info = info or {}
    after_dormancy = info.get("fruiting_after_dormancy", True) is not False
    if (
        info.get("perennial")
        and after_dormancy
        and not crop.get("overwintered")
        and not crop.get("fruiting_started")
        and stage != "mature"
    ):
        n = int(crop.get("days_established") or 0)
        return f"establishing, day {n} of the first year; fruits next spring"
    if (
        info.get("perennial")
        and not after_dormancy
        and not int(crop.get("harvests") or 0)
        and stage != "mature"
        and not crop.get("overwintered")
    ):
        needed = grow_days(info) if info.get("grow_days") is not None else 0
        grown = int(crop.get("days_grown") or 0)
        return f"settling, day {grown} of {needed}"
    needed = crop_cycle_days(info, crop) if info else None
    grown = int(crop.get("days_grown") or 0)
    if needed:
        return f"day {grown} of {needed}"
    return f"day {grown}"



def describe_tile(state: dict, crops: dict, row: int, col: int) -> str:
    from hills import AREA_FARM
    from inventory import ground_look_phrase

    tile = get_tile(state, row, col)
    here = position_name(row, col)
    weather = str(state.get("weather") or "sun")
    key = sprite_key(tile, weather, row, col, state=state)
    who_here = players_at(state, row, col)
    who_bit = ""
    if who_here:
        names = ", ".join(display_name(n) for n in who_here)
        who_bit = f" {names} standing here."
    ground_bit = ground_look_phrase(state, AREA_FARM, row, col, crops=crops)
    if tile.get("type") == "cabin":
        from config import flavor
        cabin = flavor(f"cabin_{weather}") or flavor("cabin") or "the cabin. A warm lantern glows in the window."
        if state.get("fireplace_fueled") or tile.get("fire"):
            cabin = cabin.rstrip(".") + ". A fire is laid in the fireplace for tonight."
        import porch
        if porch.porch_light_is_lit(state):
            cabin = cabin.rstrip(".") + (
                ". The porch lantern by the door is lit: homesickness is softened for anyone "
                "sleeping away, and the Lantern's Beckon makes homeward steps cheaper."
            )
        else:
            cabin = cabin.rstrip(".") + ". The porch lantern by the door is dark; `light porch light` at dusk."
        return (
            f"  {here} — {cabin} "
            "Walk east for the market town, or north for the hills. "
            "Press E to step inside."
            f"{ground_bit}{who_bit} (sprite: {key})"
        )
    moist = "watered today" if tile.get("watered") else "dry today"
    tilled = "tilled" if tile.get("tilled") else "untilled"
    weed_bit = ""
    if tile.get("weedy"):
        weed_bit = (
            " A dandelion has grown in. "
            "The plot is weedy; the crop grows at half speed. `pluck` clears it and may give up to 2 dandelions (50% each; sometimes the root breaks off)."
        )
    elif tile.get("weed"):
        weed_bit = " A young dandelion has sprouted. `pluck` (key Q) clears it and may give 1 dandelion (50%; sometimes the root breaks off)."
    crop = tile.get("crop")
    if not crop:
        return f"  {here} — {tilled} soil, {moist}. Empty.{till_hold_phrase(tile)}{fertilizer_phrase(tile, state, crops)}{herbicide_phrase(tile, state, crops)}{__import__('sprinklers').sprinkler_phrase(tile)}{ground_bit}{who_bit}{weed_bit} (sprite: {key})"
    kind = crop["kind"]
    info = crop_info(crops, kind) or {}
    stage = crop.get("stage", "seed")
    if stage == "withered":
        return (
            f"  {here} — a withered {kind} (planted on day {crop.get('planted_day', '?')}, "
            f"grew {crop.get('days_grown', 0)} day(s) before it died"
            f").{fertilizer_phrase(tile, state, crops)}{herbicide_phrase(tile, state, crops)}{__import__('sprinklers').sprinkler_phrase(tile)}{ground_bit}{who_bit}{weed_bit} (sprite: {key})"
        )
    if stage == "frost_bitten":
        if regrow_days(info) > 0 or is_perennial(info):
            leftover = "The fruit can still be harvested once, then the plant must be cleared."
        else:
            leftover = "It can still be harvested once, and the plot will be left clear."
        return (
            f"  {here} — a frost-bitten {kind}. "
            f"{leftover}"
            f" Planted on day {crop.get('planted_day', '?')}."
            f"{fertilizer_phrase(tile, state, crops)}{herbicide_phrase(tile, state, crops)}{__import__('sprinklers').sprinkler_phrase(tile)}{ground_bit}{who_bit}{weed_bit} (sprite: {key})"
        )
    if info and (stage == "dormant" or (crop_is_dormant(crop, info, state.get("season")) and stage != "mature")):
        return (
            f"  {here} — {tilled} soil, {moist}. "
            f"A dormant {kind}, resting until spring. It needs no water."
            f" Planted on day {crop.get('planted_day', '?')}.{fertilizer_phrase(tile, state, crops)}{herbicide_phrase(tile, state, crops)}{__import__('sprinklers').sprinkler_phrase(tile)}{ground_bit}{who_bit}{weed_bit} (sprite: {key})"
        )
    label = stage_label(info, stage) if info else stage
    planted = crop.get("planted_day", "?")
    dry = crop.get("dry_days", 0)
    dry_bit = ""
    if dry:
        limit = wither_after(crops)
        dry_bit = f", {dry} dry day(s)"
    ready = ""
    if stage == "mature":
        ready = " Ready to harvest."
        if info and regrow_days(info) > 0:
            ready += (
                f" It will fruit again in {regrow_days(info)} watered day(s) after you pick it."
            )
    progress = crop_progress_phrase(crop, info)
    name = crop_name(kind, info) if info else kind
    return (
        f"  {here} — {tilled} soil, {moist}. "
        f"{name}, {progress}, {label}, {moist}"
        f"{dry_bit}. Planted on day {planted}.{ready}{runner_vine_phrase(crop)}{crop_hint(crop, tile, state, info)}{fertilizer_phrase(tile, state, crops)}{herbicide_phrase(tile, state, crops)}{__import__('sprinklers').sprinkler_phrase(tile)}{ground_bit}{who_bit}{weed_bit} (sprite: {key})"
    )



def format_player_note(note: dict | None) -> str:
    """Label a handoff note as untrusted player text. Strips control characters."""
    from engine import sanitize_note
    if not note or not note.get("text") or not note.get("from"):
        return ""
    text = sanitize_note(note.get("text"))
    if not text:
        return ""
    who = display_name(note.get("from"))
    return f"Note from {who} (player text): {text}"


def format_journal_line(entry: dict | None) -> str:
    """One journal line: day plus the untrusted-player-text label."""
    if not entry:
        return ""
    labeled = format_player_note(entry)
    if not labeled:
        return ""
    day = entry.get("day")
    if day:
        return f"[day {day}] {labeled}"
    return labeled


def recent_note_lines(state: dict, limit: int | None = None) -> list[str]:
    """Last notes, most recent first, already de-duplicated and labelled."""
    entries = recent_notes(state, limit) if limit is not None else recent_notes(state)
    lines = [format_journal_line(entry) for entry in entries]
    return [line for line in lines if line]


def format_season_journal(state: dict, season: str | None = None) -> str:
    """The current year's journal, or one season of it, as labelled player text."""
    from engine import normalize_season as _norm
    if season is not None and str(season).strip() and _norm(season) is None:
        return (
            "Seasons are spring, summer, autumn (or fall), and winter.\n"
        )
    year, grouped = season_journal_entries(state, season)
    wanted = _norm(season) if season else None
    lines = [f"Lantern Farm journal — Year {year}"]
    if wanted:
        lines[0] = f"Lantern Farm journal — Year {year}, {wanted.capitalize()}"
    names = [wanted] if wanted else list(SEASONS)
    any_notes = False
    for name in names:
        if not wanted:
            lines.append("")
            lines.append(f"{name.capitalize()}:")
        entries = grouped.get(name) or []
        if not entries:
            if wanted:
                lines.append("(No notes in this season yet.)")
            else:
                lines.append("  (No notes in this season yet.)")
            continue
        any_notes = True
        for entry in entries:
            line = format_journal_line(entry)
            if line:
                lines.append(("  " if not wanted else "") + line)
    if not any_notes and wanted:
        pass
    return "\n".join(lines) + "\n"


def _time_lines(state: dict, who: str | None, rules: dict) -> list[str]:
    """Clock, sunrise/sunset, sleep debt and tonight's sleep preview for `look`."""
    from daytime import look_lines

    return look_lines(state, who, rules)


def turn_header_lines(state: dict, crops: dict | None = None, viewer: str | None = None) -> list[str]:
    """The first lines of `look` — day, weather, gold, whose turn, energy."""
    crops = crops or load_crops()
    rules = load_rules()
    migrate_state(state, rules)
    day = int(state["day"])
    season = state["season"]
    weather = state["weather"]
    sky = WEATHER_WORDS.get(weather, weather)
    within = day_in_season(day, crops)
    total = days_per_season(crops)
    gold = int(state["gold"])
    cap = max_energy(rules)
    from config import flavor, starting_player
    current = normalize_player(state.get("current_player")) or starting_player()
    from hills import player_hp, player_area, describe_where as describe_area_where
    bits = []
    for name in known_players():
        slot = player_slot(state, name)
        energy = int(slot.get("energy", 0))
        hp, cap_hp = player_hp(state, name, rules)
        homesick = 0
        try:
            homesick = max(0, int(slot.get("homesickness") or 0))
        except (TypeError, ValueError):
            homesick = 0
        from engine import player_base_cap

        line = f"{display_name(name)} {energy}/{player_base_cap(state, name, rules)} energy, {hp}/{cap_hp} HP"
        from engine import player_slow_energy, satiety_cfg
        pool = player_slow_energy(state, name)
        if pool > 0:
            line += f", slow {pool}/{satiety_cfg(rules)['slow_cap']}"
        elif pool < 0:
            line += f", sugar crash {pool}"
        if homesick:
            line += f", homesick −{homesick}"
        bits.append(line)
    from moon import moon_info

    moon = moon_info(day)
    lines = [
        flavor("title_line") or "Lantern Farm  🏮",
        f"Day {day}  ·  {season.capitalize()} (day {within} of {total})  ·  "
        f"Year {year_for_day(day, crops)}  ·  {sky}  ·  {gold}G"
        + (f"  ·  {display_name(day_first_player(state, rules))} first today" if day_first_player(state, rules) else ""),
        f"Moon: {moon['name']} (night {moon['night']} of {moon['cycle_days']}).",
        *_time_lines(state, viewer or current, rules),
        f"It's {display_name(current)}'s turn.  " + "  ·  ".join(bits),
    ]
    places = []
    for name in known_players():
        prow, pcol = player_where(state, name)
        places.append(f"{display_name(name)} is {describe_area_where(player_area(state, name), prow, pcol, state=state)}")
    if places:
        lines.append(", ".join(places) + ".")
    from engine import aurora_visible
    if aurora_visible(state, viewer):
        lines.append("Green and teal ribbons of light drift across the open sky.")
    lines.extend(ready_status_lines(state))
    from autopass import away_note_of
    for name in known_players():
        if viewer and name == normalize_player(viewer):
            continue
        note = away_note_of(state, name)
        if note:
            lines.append(f"{display_name(name)}'s away note: {note}")
    outlook_for = normalize_player(viewer) or current
    if outlook_for:
        lines.append(sleep_outlook(state, outlook_for) + ".")
    if viewer:
        view = normalize_player(viewer)
        if view:
            lines.append(f"Playing as {display_name(view)}.")
            from rings import reminder_line, call_status

            reminder = reminder_line(state, view, rules)
            if reminder:
                lines.append(reminder)
            elif call_status(state, view, rules)["ready"]:
                lines.append("Ringbearer's Call is ready: call ringbearer.")
            snacks = int(player_slot(state, view).get("snacks_eaten") or 0)
            if snacks:
                from engine import snacks_per_turn
                lines.append(f"Meals eaten today: {snacks}/{snacks_per_turn()}.")
    return lines



def forecast_lines(state: dict, crops: dict | None = None) -> list[str]:
    days = weather_forecast(state, crops)
    if not days:
        return []
    lines = ["Forecast (next 7 days):"]
    from moon import moon_name

    for item in days:
        word = FORECAST_WORDS.get(item["weather"], item["weather"])
        season = str(item.get("season") or "")
        line = f"  Day {item['day']}, {season} — {word}"
        if item.get("moon"):
            line += f", {moon_name(item['moon'])}"
        if item.get("ring_anniversary"):
            line += " (Promise Ring anniversary)"
        lines.append(line)
    return lines


def describe_state(
    state: dict,
    crops: dict | None = None,
    viewer: str | None = None,
) -> str:
    crops = crops or load_crops()
    rules = load_rules()
    migrate_state(state, rules)
    viewer = normalize_player(viewer)

    lines = turn_header_lines(state, crops, viewer)
    forecast = forecast_lines(state, crops)
    if forecast:
        lines += [""] + forecast
    from hills import (
        player_area, AREA_HILLS, AREA_FARM, AREA_MINE, AREA_CABIN, AREA_CELLAR, AREA_TOWN, area_title, elsewhere_lines,
        describe_hills_tile, hills_tiles, normalize_area,
    )
    from cabin import describe_cabin_tile
    from cellar import describe_cellar_tile
    from town import describe_town_tile, ensure_town
    from mine import describe_mine_tile, player_floor
    view_area = player_area(state, viewer) if viewer else AREA_FARM
    view_floor = player_floor(state, viewer) if viewer and view_area == AREA_MINE else None
    lines += [
        "",
        "Backpack:",
        _pack_line(state, crops, viewer),
        *_wearing_lines(state, crops, viewer),
        *_skills_lines(state, viewer, rules),
        (_chest_heading(state) + ":"),
        _chest_line(state, crops),
        "",
        f"Mini map — {area_title(view_area, floor=player_floor(state, viewer) if viewer and view_area == AREA_MINE else None)}:",
        ascii_map(state, area=view_area, viewer=viewer),
        "",
    ]
    lines += elsewhere_lines(state, viewer, crops)
    lines += [
        "",
        "Tiles:",
    ]
    for r in range(1, ROWS + 1):
        for c in range(1, COLS + 1):
            if view_area == AREA_HILLS:
                lines.append(describe_hills_tile(state, r, c, state.get("weather")))
            elif view_area == AREA_MINE and view_floor:
                lines.append(describe_mine_tile(state, view_floor, r, c))
            elif view_area == AREA_TOWN:
                ensure_town(state)
                lines.append(describe_town_tile(state, r, c, state.get("weather")))
            elif view_area == AREA_CABIN:
                lines.append("  " + describe_cabin_tile(state, r, c))
            elif view_area == AREA_CELLAR:
                lines.append("  " + describe_cellar_tile(state, r, c))
            else:
                lines.append(describe_tile(state, crops, r, c))

    current = normalize_player(state.get("current_player"))
    actions = legal_actions(state, crops, player=viewer or current, rules=rules)
    lines.append("")
    if viewer and current and viewer != current:
        lines.append(
            f"Legal actions: none right now — it's {display_name(current)}'s turn."
        )
    else:
        lines.append("Legal actions (row col, 1-indexed, row 1 is the top):")
        if actions:
            for act in actions:
                lines.append(f"  {format_legal_action(act, state, crops, viewer or current, rules)}")
        else:
            lines.append("  (none)")

    notes = recent_note_lines(state)
    if notes:
        lines.append("")
        lines.append("Recent notes (last 15, most recent first):")
        seen = set()
        for line in notes:
            if line in seen:
                continue
            seen.add(line)
            lines.append(f"  {line}")

    log = state.get("log") or []
    if log:
        lines.append("")
        lines.append("Recent log:")
        for entry in compact_log_entries_for_look(log[-8:]):
            lines.append(f"  [day {entry.get('day', '?')}] {entry.get('text', '')}")

    lines.append("")
    lines.append(
        "Notes: a crop puts on growth only if it was watered (or rained on) "
        "that day. Snow keeps the soil wet — no drought, and empty tilled plots stay open — "
        "but crops do not grow that day, even if you hand-water them. Dormant plants are unaffected. Look at a plant for a gentle hint about how it's doing — it will "
        "not print numbers. You can pick a little early, but a healthier, fully grown "
        "plant is more likely to give a fuller harvest (strawberries 1–3, kabocha and "
        "roots 1–2, always at least one). Plants only wither after a long drought if "
        "they are already struggling, or after several days out of season. A frost-bitten whole-plant crop (lettuce, spinach, and other single-harvest kinds) can still be harvested once, and the plot is left clear, the same as a normal harvest of that crop. A frost-bitten regrowing or perennial plant can be harvested once, then the spent plant must be cleared. "
        f"The cabin is always top-right (row {CABIN_ROW} col {CABIN_COL}). "
        "The middle cabin tile describes how to build a Crafting Table (8 wood) while the space is empty, only the Creation Table upgrade (2 runestone ore) once the Crafting Table is built, and no build or upgrade text once it is the Creation Table. Stand at the north-east cabin floor (row 1 col 3) and `build cellar` (8 wood and 16 stone, 25 energy) to open stairs down to a bare cobblestone cellar under the cabin. `enter cellar` goes down; `leave cellar` climbs back up (both free). In the web view, E on the stairs goes down or back up. Walking in the cellar is free. Ending a turn there is a cabin night, and you wake at the bed. The room starts empty: casks, drying racks and other furniture come in a later pass. The south-east cabin floor (row 3 col 3) is Kotatsu's spot. Kotatsu the cat moves in after a player first fishes, or after mice first get into the chest. Mice: each dawn, if the chest holds 8 or more food items, there is a 1 in 5 chance mice eat 1 stored food (the cheapest). Below 8 food, no mice. Food in the pantry is not counted and is never eaten by mice. While Kotatsu is here she hunts the mice, so they never eat anything, and each mouse visit she stops counts as a hunt. After 3 hunts, she wanders off when the season ends unless she was given a treat that season: a cat treat from the honour store (10G) or any fish, with `treat kotatsu` or `give Kotatsu <treat or fish>` while standing at row 3 col 3. If she has left and mice strike again, she comes back. Stand at row 3 col 3 and `build kotatsu` (4 wood and 4 stone from your backpack) to build a kotatsu, a low table with a blanket. Eating while standing at the built kotatsu gives +5 comfort next morning. The tile shows Kotatsu curled up on the floor, or sleeping under the kotatsu once it is built.  The kitchen (row 3 col 2) can get a pantry: stand at the kitchen and `build pantry` (4 wood from your backpack), or press the Pantry button in the kitchen window and build it there. The pantry is floating cabinets above the stove and cutting board. It has 12 slots and holds food only, in stacks of up to 8. Drag stacks between the backpack and the pantry like the chest; you must stand at the kitchen. Pantry food never counts toward the 8-food mice threshold and mice never eat it."
        "A Travel enchant on boots (overall level 20, 15 runestones, 100 energy, at the Creation Table on an aurora night) replaces Nimble, keeps the 1-energy step discount, makes walking take 0 minutes, and is shown as Travel Boots. "
        "A Yield enchant on the axe (woodcutting level 5, 5 runestones, 50 energy, same table and night) guarantees +1 wood per chop. "
        "Fishing: the centre hills tile (row 2 col 2) is a pond. With a fishing rod (honour store, 60G) in your hands or backpack, `fish` there casts with your leftmost bait (one bait per cast, 10 energy; storms add 5). "
        "Dough bait (store, 3G) only tempts common fish; a worm takes most fish; a minnow (caught with dough or worms) is the bait pike and sturgeon want. "
        "`dig worms` on any farm plot with a shovel in your hands or backpack (10 energy, once per plot a day, crops unharmed) finds worms: about 35% in sun, 50% under cloud, 80% in rain or storm (2 worms when wet), and none in winter, when the ground is frozen. "
        "Each season has its own fish: rain brings more bites, with rain-loving kinds more common; storms bring rare fish but cost more energy; clear days favour common fish. "
        "In winter the pond is frozen and you ice fish through a hole for a separate winter set (smelt, burbot, lake trout, and the aurora char on aurora nights). "
        "Catching the same species over and over in a week makes it a little scarcer until the week turns. "
        "Fish sell at the stall. Raw fish is not eaten raw. Every fish belongs to one of three tiers, and the kitchen cooks by tier, not by species: small fish (minnow, smelt, sunfish, bluegill, perch: lean, more fast energy, lower totals), protein fish (rainbow trout, largemouth bass, pike, catfish, burbot, lake trout, carp: balanced) and fatty fish (salmon, golden carp, sturgeon, aurora char: big slow meals). At the kitchen, `craft <tier> fish sashimi` (for example `craft small fish sashimi`) slices any fish of that tier with no fire and no stove wood, `craft grilled <tier> fish` grills one on the stove, and `craft <tier> fish chowder` simmers one with a potato and milk (+8 fast). The cheapest matching fish goes in first. Each tier has its own numbers and its own picture for each dish, and the fish book says which tier a fish cooks as. Dishes appear in the recipe book once you hold a fish of that tier. Old per-fish dishes in saves become the matching tier dish. "
        "Fishing has its own skill and XP (common 5, uncommon 10, rare 20, a miss 1). The Magic Fishing Rod is earned, not bought: a Magic enchant on the rod (fishing level 7, 10 runestones, 100 energy, at the Creation Table on an aurora night) adds bite chance, better odds of uncommon and rare fish, and 3 less energy a cast. "
        "`fishbook` (or `fish book`) shows the farm's shared fish book with season and weather notes. On the web the fish book is a Fish book tab inside the Journal instead of a sidebar panel. "
        "Magic is one of eight skills (overall level is out of 80 and starts at 0). It earns 50 XP the first time each player puts on each Promise Ring (one ring per forging, once per player, never daily) about 1 XP per 2 energy spent on an enchant (100 energy is 50 XP, the axe Yield's 50 is 25), and 5 XP for each runestone crafted at the Creation Table. It uses the same XP curve as the other skills, shown in the Skills line here and in the web skill panel; for now it unlocks nothing by itself (spells are still a roadmap idea). "
        "A planted or tilled plot may sprout a young dandelion at day turn; "
        "`pluck <row> <col>` (5 energy, key Q) pulls it and clears the plot. Each dandelion on the plant has a 50% chance to be kept (sometimes the root breaks off), so a young plant gives 0 or 1 and a grown one gives 0 to 2. A dandelion sells for 1G and can be eaten raw (+1 fast, +1 slow). "
        "Leave it until the next day and the plot grows weedy: grown dandelions slow growth and wear the plant down. "
        "Weeds never kill crops on their own. "
        "The shop sells three bags of fertilizer in spring and summer "
        "(general 15G, yield-boost 25G, growth-boost 20G), and herbicide (20G) in the same section. "
        "Feed a plot with `fertilize` (key F) while the bag is in your backpack; one bag per plot per season. "
        "`herbicide` treats a plot so dandelions and weeds will not sprout there for the rest of the season. "
        "Craft copper, iron, and gold sprinklers at the Crafting Table (copper: 4 copper ore and 1 slime goo; "
        "iron: 8 iron ore and 4 goo; gold: 16 gold ore and 8 goo). `place` one on a plot — it shares the tile "
        "with a crop and waters at dawn except in winter. Copper waters its own plot, iron a 3-tile line "
        "(`rotate sprinkler` to switch east-west or north-south), and gold the 3x3 centred on itself. "
        "When turn order is Alternating, whoever went first one day goes second the next; look shows who is first today. "
        "The sprite key on each tile is the same one the image view uses. "
        "You can only till, plant, water, harvest, pluck, or unearth the tile you are standing on. `unearth` (key U) needs a shovel and returns a planted plot to plain soil. "
        "Move with `move up/down/left/right` (or `go north/south/east/west`), "
        "`move to <row> <col>`, or `go cabin`; "
        "each step costs 5 energy and 5 minutes, diagonals included "
        "(Travel Boots make walking take 0 minutes a tile, but the step still costs energy; labels then read 0 min). "
        "Walk north from the cabin to reach the hills at the bottom-right tile; "
        "walk south from that tile to come home. Walk east from the cabin to the "
        "market town (entrance row 1 col 1): the stall is row 1 col 2, the honour "
        "store row 2 col 1, and the forge row 2 col 3. In the hills, `chop` a grown tree "
        "(axe, 10 energy) for 2-3 wood of its kind (3-4 with Yield on the axe), or `forage` a wild plant (5 energy). "
        "Spring wildflowers (LUM-116): a prairie crocus may bloom on empty hills grass or hillside in spring only, "
        "apart from the ordinary forage cap of 2. Each spring dawn there is a 35% chance of one more (at most 1 in the hills). "
        "Pick it with `forage` (5 energy). The stall pays 15G, and it can be given to your partner as a gift. "
        "Dandelions grow on the farm as weeds, not in the hills. "
        "Tree seeds from the honour store (chestnut, acorn, maple seed; spring to autumn) "
        "`plant` on an empty hills grass tile (10 energy) and grow into a chestnut, oak, or maple. "
        "A grown chestnut tree drops one chestnut a year at the start of autumn: `forage` it, "
        "then roast it at the kitchen or plant it. "
        "Each of you has your own clock on a 240-minute day. "
        "Most actions take 2 minutes per energy; walking takes 1 minute per energy (5 minutes a tile) and is never doubled at night. "
        "Outdoor work between sunset and sunrise takes double time, not energy (walking is the exception). "
        "A better tool also takes less time: copper 15% less, iron 30% less, gold 50% less, and 60% less if a tier above gold (such as runestone) exists. That cut is on the minutes, not a second cut to energy. "
        "Legal action labels, and the matching web buttons, show the time an action takes next to its energy, along with materials, gold, and other costs, including the night-doubled time and any tool-tier cut when they apply, and the same style is used for enchants, ring carving, forging, building, and upgrades. "
        "You need 80 minutes of sleep and you wake at sunrise, or later if you went to bed late after a late wake. When a new season begins, both clocks are set to that morning's sunrise after the night's sleep and sleep debt have already been counted, so leftover debt stays, nobody gets a free night, and any minutes carried past midnight that morning are cleared. "
        "Sleep between sunrise and sunset is only 50% effective: those minutes count half toward the 80 you need and toward clearing sleep debt; sleep after sunset and before sunrise counts fully. Drinking herbal tea that day makes daytime sleep count fully, because it knocks you out for a good sleep — that works in the cabin or a sleeping bag, and you still get the +10 cabin bonus if you sleep in the cabin. "
        "Staying up past midnight rolls those minutes into the next morning; `look` labels that 'past midnight'. "
        "After 16 hours awake, further time awake eats into tonight's sleep. "
        "Each full 10 minutes short of 80 is −5 max energy as sleep debt. Less than 10 minutes short does nothing. "
        "Clearing debt takes extra sleep past the 80 you need: 5 effective minutes per 10 debt (daytime minutes still count half). A night of exactly 80 does not wipe leftover debt. "
        "Sleep debt of 100 is a 12-hour pass-out, then you wake at sunrise where you fell, at half energy (50). Staying awake 24 hours means you collapse where you stand for 12 hours: `look` then says 'up longer than 24 hours' instead of 'past midnight', and you wake at the next sunrise after those 12 hours, where you fell (a mine collapse stays on that mine floor tile; a sleeping bag does not change this), at half energy, with no comforts. Homesickness applies as a normal night away. Daytime hours during that window also count half, but the sleep through to sunrise usually covers the 80. "
        "Ending your turn in the cabin is sleep (you wake there at your energy cap plus last night's comforts, less any sleep debt, with full HP). "
        "Ending it anywhere else is passing out (half energy tomorrow, where you fell; HP stays as it is), "
        "unless you are carrying a sleeping bag: then you sleep in the bag and wake "
        "on the same spot at your energy cap with no comfort bonuses, including in the mine, "
        "less any sleep debt, and HP is restored up to 50 (already-higher HP is left alone). "
        "Nights away from the cabin build homesickness: the first night away is free (a sleeping bag wakes you at your energy cap, less any sleep debt), "
        "then −5 energy each morning from the second night in a row, −10 from the third, and so on, capped at −50. "
        "A night in the cabin clears it. If both of you sleep on the same mine floor (or the same tile elsewhere), "
        "home is where the heart is — neither of you takes the penalty that night, and homesickness clears. "
        "Porch light (LUM-132): at dusk (from sunset on your clock) stand on the cabin tile outside or at the door inside the cabin and `light porch light` (free). "
        "It goes out at dawn, or earlier with `put out porch light` at the door. While it is lit, a partner sleeping away loses 5 less energy to homesickness that morning (never below 0; the homesickness stacks stay), "
        "and the Lantern's Beckon helps on the way home: a step that ends closer to the cabin (walking, climbing up a mine floor, leaving the mine) costs 1 less energy, "
        "but only once you have already taken 2 homeward steps in a row. Any step that is not homeward, or any other action, starts the count again, "
        "so stepping away and back never earns anything. The cabin interior, the cellar and the cabin tile outside all count as home. "
        "A mid-day faint at 0 HP still wakes at the mine entrance with 25 energy, and HP is restored only up to 50. "
        "Till needs a hoe in your hands or backpack; water needs a watering can. There is no starting chest — "
        "the hoe, shovel, axe, one watering can, and the starting strawberry seeds begin as ground "
        "drops on the cabin floor at row 1 col 2 (the north-wall nook). Stand there and `build chest` "
        "for 8 wood to place a 12-slot wooden chest (stacks of 16). Upgrade it at the chest with copper "
        "ore (8, 24 slots), then iron ore (8, 36 slots), then gold ore (8, 48 slots); each upgrade "
        "changes the banding colour. Settings, the web chest window, and `take`/`drop` at the built "
        "chest move items between the backpack and the chest (`take everbearing 1` or `take everbearing all`, and the same for `drop`). When two of the same tool are different forge tiers, name the tier: `drop watering can (copper) 1` or `take copper watering can`; `take watering can all` and `drop watering can 1` are refused if more than one tier is there, and they name the forms to use. `give <item> <n> to <player>` hands items to the other player when you share a tile, free; it is not listed or allowed if their backpack cannot hold the gift, and you cannot give to yourself. "
        "`wear <item>` equips a ring, boots, clothes, or tool from any backpack slot; `remove <item or slot>` puts it back, and is refused if the backpack is full. Both follow the same equip rules as the web (one ring slot, so a Promise Ring and a ring of self-reliance cannot be worn together). "
        "Each player has a 4-slot backpack. Harvest goes into the backpack; "
        "carry it home to share or sell. "
        "Anywhere else except the market stall, `drop <item> 1` or `drop <item> all` leaves items on the tile you stand on (free), and `take` or `pick up` retrieves them for 1 energy and 1 minute (`take stone all` takes as many as will fit). "
        "Items left in the mine disappear when the mine resets (a new season, or any time the floors are regenerated). Drops on the farm, in the hills, and in town stay put. "
        "Buy at the honour store in town (`buy`, coins come straight from the purse), "
        "including a sleeping bag, basic replacement tools (hoe 20G, watering can 25G, shovel 20G, axe 25G), a fishing rod (60G), dough bait (3G), and wood at 25G each. A pickaxe (40G) is sold once the mine entrance is found, up to two on the farm. "
        "Sell at the market stall: drop goods there and they sell when the day ends, "
        "or `sell now` for 50 energy. The stall buys every foraged good: wild onion 8G, wild berry 10G, wild mushroom 8G, oyster mushroom 6G, chestnut 8G, prairie crocus 15G, and dandelion 1G. `craft` is still at the cabin kitchen, and "
        "`forge` is at the town forge: carry a hoe, watering can, axe, shovel, or pickaxe there "
        "and that one tool is upgraded (each tool keeps its own tier) for 8 ore of the next tier, paying the ore from your backpack only, never from the chest. "
        "Eat from the backpack with `eat <item>` (free, up to 3 meals a day; the look line shows Meals eaten today: n/3). "
        "Food gives fast energy, slow energy, or both, and a few sugary foods bring a crash. Fast energy refills your energy at once. Slow energy is banked in a second, softer bar (up to 50, shown as slow n/50) and trickles into your energy as you work: 1 point for every 2 energy you spend, walking included (Travel boots too, since walking still costs energy). "
        "Fast and slow energy both stop at your base cap, 100 energy (120 with a Ring of Self-Reliance, less any sleep debt); they never fill up into a morning comfort bonus, and eating cannot raise you past that cap. "
        "A sugar crash (strawberries, wild berries, the jams, jam toast, strawberry milk) is slow energy taken away: it first pays off against any slow energy you hold, and what is left shows as sugar crash -n (never below -20). While you are in a crash, each point it pays off takes 1 energy off your bar as you work, but never below 5 energy: if you are already at 5 or less, the crash does not lower you further. "
        "Food with a crash cannot be eaten at full energy (at or above your base cap), and food with no slow energy cannot either, so slow foods like stews and fish are the ones to eat early and bank. Eating at full energy is allowed for food with slow energy and no crash, until the slow bar is full. "
        "Leftover slow energy and any crash clear at dawn. Each item's split is shown as fast, slow, and crash on its eat button and in the recipe book. "
        "Kitchen window (LUM-119): using the kitchen (E, or the Kitchen button) opens a cooking popup like the crafting table, and the sidebar recipe book is gone. The popup lists only the recipes you know and can make right now from your backpack, with a search box that filters that list. You can also toss ingredients into the pot: an exact recipe match cooks that dish, even one you haven't learned yet (which discovers it early), and anything else simmers into a weak ingredient soup (2 fast, 4 slow). Soup needs the stove lit, like most dishes. If the tossed set fits two dishes (sashimi or grilled fish), you choose one. In chat, `cook <ingredients>` tosses (for example `cook 2 dandelion`), and `cook <recipe>` cooks a known recipe. Cooking is the eighth skill: a dish gives 5 cooking XP, ingredient soup 2, and discovering a new recipe 5 more. Recipes are learned when your cooking level reaches theirs (strawberry jam and kabocha soup at 0, up to fatty fish chowder at 10), and the older rule still applies: holding all of a recipe's ingredients at the cabin discovers it. Cooked dishes give +1 slow energy per 2 cooking levels of the eater, up to +5 at level 10. Dandelion tea is 2 dandelions (no water item exists), +1 fast and +5 slow, learned at cooking level 2. "
        "Cooking: you learn a recipe the first time you hold all its ingredients at the cabin. Cold or raw dishes (sashimi, garden salad, strawberry milk, bread and butter) are made at the kitchen with no stove wood; everything else needs the stove lit. Some ingredients are pools, and the cheapest member goes in first so the better one is kept: any berry (strawberry or everbearing) in strawberry milk and rhubarb strawberry jam, any onion (grown or wild) in onion soup, any 3 garden vegetables plus milk in garden soup, any squash (pumpkin or kabocha) in the three sisters, and any jam on jam toast. Every garden crop has a dish: garden soup takes any vegetable, rhubarb makes rhubarb jam, asparagus and peas are a spring plate, succotash is corn, beans and onion, creamed spinach is spinach, milk and butter, and the three sisters are corn, beans and a squash. "
        "Food still heals HP by its total (fast plus slow), and the fed bonus counts that total too. "
        "The shop sells a seed when the days left in this season plus the following "
        "consecutive growing seasons are enough for it to finish (planting today still "
        "gets tonight's growth). June-bearing strawberry seeds and everbearing strawberry "
        "starters follow that window; everbearing also uses a spring-and-summer shop list. "
        "June-bearing plants establish in their first year and fruit "
        "every 7 days through spring into early summer after their first winter, then rest "
        "through autumn and winter. Everbearing starters are already started: they settle "
        "in 4 days and fruit every 7 days from spring through summer into early autumn, "
        "resting only in winter. Both live two years and may send runners into a neighbouring "
        "tilled empty plot. Staples stay year-round, including herbal tea (drink one a day "
        "for +10 energy tomorrow if you sleep in the cabin, and to make daytime sleep count fully wherever you sleep). "
        "Till, plant, and water cost energy (see rules.json); crafting at the kitchen costs 5. Harvest, buy, sell, take from the chest or stall, drop, and eat are free. Picking items up off the ground costs 1 energy and 1 minute. "
        "The day advances when both players are ready to end the turn. "
        "A player who is ready can still take the turn back if the other player passes. "
        "Settings can set the turn order: Alternating (the usual first player starts each new day, the default), AI first (the command-line player), or Human first (the web player); a change takes effect at the next dawn. "
        "Every winter has at least one guaranteed aurora night, a day picked from the farm's weather seed, so the winter lights are never missed; the forecast shows it ahead of time, with its own aurora icon in the forecast strip and the top bar. "
        "Each season one mine floor from 6 to 9 is a full runestone floor: every rock on it is runestone ore except the plain stone over the ladder, and exactly one of those rocks is a Pure Runestone Ore. It is picked from the farm's seed, stays the same all season, and re-rolls with the season; other floors keep their usual odds. "
        "The mine has an elevator. An elevator car always stands in the middle of floor 1. Floors 5, 10, 15 and 20 each have an elevator stop in the middle: rails around a shaft going down, broken when you first reach it. `repair elevator` there costs 5 wood from your backpack and 10 energy. Floor 25 has a final platform in the middle (rails around solid boards, no shaft) that is repaired the same way and is the last stop. Once a stop is repaired, stand on the floor 1 car and `elevator <floor>` (or `ride elevator <floor>`) takes you to the middle of any repaired stop for 5 energy; from a repaired stop `elevator 1` rides back up to floor 1. Repairs are shared by both players and last through season resets (the rest of the mine re-rolls). No rock, ladder stone, ladder, lantern or shaft up is ever put in the middle of floor 1 or of a fifth floor. "
        "On an aurora night the web view paints green and teal ribbons over the open sky, with a soft drifting shimmer; the lights stay outdoors (the farm, the hills, and the market town) and never show in the mine or inside the cabin. In the web UI, Settings (top right) can take a break from farming for you: after a timeout the farm ends that idle turn and passes it on, up to a maximum, and any action of yours counts as being back. "
        "The game keeps a full event log in the save: every move and action, each item gained or lost, sleep (with your energy when you went to bed, the comforts that applied, and sleep debt), dawn, weather, collapses and end-of-turn notes. `python3 cli.py log export` prints it as plain text, and Settings > Game log in the web UI builds a copy-paste block with a Copy button. Both can strip notes and limit to a day range, and with streamer mode on, player names become aliases (or your nicknames) and notes are stripped by default. No tokens, config values or file paths are ever included."
    )
    return "\n".join(lines) + "\n"


def look(viewer: str | None = None) -> str:
    crops = load_crops()
    state = load_state(crops)
    return describe_state(state, crops, viewer=viewer)
