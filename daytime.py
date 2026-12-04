"""Time mechanics, first version: a per-player clock, daylight, night, and sleep debt.

Each player has their own clock for the day. A day is 240 game minutes (the page
shows it as 24 hours: one game minute is 6 real minutes, so minute 60 is 06:00).
You can stay up past minute 240: the extra minutes are already on the next
morning's clock (260 is 02:00). Both players' days still turn together, when
both have ended their turn or passed out.


- Most actions cost minutes_per_energy (2) minutes per energy spent, doubled
  outdoors at night (4 minutes per energy). Walking uses walk_minutes_per_energy
  (1), so one tile is 5 energy and 5 minutes, and is not doubled at night
  unless walk_night_double is true. A boots enchant may set
  move_minutes_factor (Travel is 0): walking then takes no time, but still
  costs energy. Free actions cost 0. Better tools also
  take less time (tool_minute_factor from time.tool_minute_factors: copper
  0.85, iron 0.70, gold 0.50, runestone 0.40 if that tier exists) without
  changing the energy the tier already costs. Hook still open:
  lantern_removes_night_penalty (later, a carried lantern).
- Outdoor actions between sunset and sunrise take double minutes (not energy).
  Outdoors is the farm, the hills and the town. The cabin and the mine are
  indoors, so they never double.
- Daylight comes from the season (rules.json time.daylight). All four seasons
  are centred on midday, minute 120.
- Sleep: you need 80 minutes. Sleep is the time from when you go to bed until
  the next sunrise, or 80 minutes minus any time you've been up past 16 hours
  (160 minutes), whichever is longer (so an early night still sleeps through
  to sunrise, and a late wake can sleep in). Minutes that fall between
  sunrise and sunset count at day_sleep_factor (0.5) toward that 80 and
  toward clearing debt; night minutes count fully. Herbal tea drunk that
  day makes daytime minutes count fully if tea_negates_day_sleep_penalty
  is set, wherever you sleep, and still grants the cabin +10 bonus. The clock still advances
  by the wall-clock minutes you slept. Each full 10 minutes short of 80
  effective minutes is -10 to max energy, stacking as sleep debt. Effective
  minutes past 80 repay debt at debt_repay_minutes_per_10 (5 minutes per
  10 debt). A night of exactly 80 no longer wipes leftover debt. Less than
  10 minutes short costs nothing. Debt lowers the energy cap, so rings and
  cabin comforts sit on top of it. You wake at bedtime plus the wall-clock
  sleep you got, rolled onto the new day's clock (pass-outs: see below).
- After 16 hours awake, each further minute awake is subtracted from the 80
  minutes of rest you can still get (the same number already comes off the
  sunrise window if you woke at sunrise, so it is not counted twice).
- At 24 hours awake (240 minutes) you pass out where you stand for 12 hours
  and then wake at the next sunrise after those 12 hours, where you fell,
  at half energy (50). No comforts. Homesickness applies as a normal night
  away. A sleeping bag does not change this, and a mine collapse stays on
  that mine floor tile. The whole window is scored like any other sleep, so
  daylight counts half and extra effective minutes past 80 can repay debt.
  `look` labels the clock 'up longer than 24 hours' instead of 'past midnight'.
- Debt of 100 or more after a night's sleep is the same 12-hour pass-out,
  then wake at the next sunrise after those 12 hours, where you fell, at
  half energy, with no comforts; homesickness applies.
- When the season changes, after that night's sleep and sleep debt have
  been scored, both clocks are set to the new morning's sunrise if
  time.season_change_syncs_clocks is set (the default). Debt and
  homesickness carry over; the sync does not grant free sleep. Minutes
  carried past midnight that morning are cleared so both of you start
  exactly at sunrise. A 24-hour collapse still wakes where you fell;
  the clock is the new season's sunrise, the same as everyone else.
"""

from __future__ import annotations

DEFAULT_DAY_MINUTES = 240
DEFAULT_DAYLIGHT = {
    "spring": (60, 180),
    "summer": (40, 200),
    "autumn": (60, 180),
    "winter": (77, 163),
}
MOVE_VERBS = {"move", "go", "walk"}
FREE_VERBS = {"look", "end", "pass", "dev", "recipes", "recipe", "cookbook", "new", "reset", "sleep"}
INDOOR_AREAS = {"cabin", "mine", "cellar"}


def _rules(rules: dict | None = None) -> dict:
    if rules is not None:
        return rules
    from engine import load_rules

    return load_rules()


def time_cfg(rules: dict | None = None) -> dict:
    raw = _rules(rules).get("time")
    return raw if isinstance(raw, dict) else {}


def _int(cfg: dict, key: str, default: int) -> int:
    try:
        return int(cfg.get(key, default))
    except (TypeError, ValueError):
        return default


def day_minutes(rules: dict | None = None) -> int:
    return max(1, _int(time_cfg(rules), "day_minutes", DEFAULT_DAY_MINUTES))


def real_minutes_per_minute(rules: dict | None = None) -> int:
    return max(1, _int(time_cfg(rules), "real_minutes_per_minute", 6))


def minutes_per_energy(rules: dict | None = None) -> int:
    """Game minutes charged per energy spent on non-walking actions."""
    return max(1, _int(time_cfg(rules), "minutes_per_energy", 2))


def day_sleep_factor(rules: dict | None = None) -> float:
    """How much daytime sleep counts toward the 80-minute need and clearing debt (night counts 1.0)."""
    raw = time_cfg(rules).get("day_sleep_factor", 0.5)
    try:
        return min(1.0, max(0.0, float(raw)))
    except (TypeError, ValueError):
        return 0.5


def tea_negates_day_sleep_penalty(rules: dict | None = None) -> bool:
    """If true, herbal tea drunk today makes daytime sleep count fully."""
    raw = time_cfg(rules).get("tea_negates_day_sleep_penalty", True)
    if isinstance(raw, str):
        return raw.strip().lower() not in {"0", "false", "no", "off"}
    return bool(raw)


def _flag(raw, default: bool = True) -> bool:
    if raw is None:
        return default
    if isinstance(raw, str):
        return raw.strip().lower() not in {"0", "false", "no", "off"}
    return bool(raw)


def season_change_syncs_clocks(rules: dict | None = None) -> bool:
    """If true, both clocks snap to sunrise after sleep is scored on a season change."""
    return _flag(time_cfg(rules).get("season_change_syncs_clocks", True), True)


def is_season_change_morning(state: dict, crops: dict | None = None) -> bool:
    """True when state['day'] is already the first day of a new season."""
    try:
        day = int((state or {}).get("day") or 1)
    except (TypeError, ValueError):
        return False
    if day <= 1:
        return False
    from engine import season_for_day, load_crops

    crops = crops or load_crops()
    return season_for_day(day, crops) != season_for_day(day - 1, crops)


def debt_repay_minutes_per_10(rules: dict | None = None) -> int:
    """Effective minutes past 80 needed to clear 10 sleep debt."""
    cfg = time_cfg(rules)
    raw = cfg.get("debt_repay_minutes_per_10")
    if raw is None:
        raw = _sleep_cfg(rules).get("debt_repay_minutes_per_10", 5)
    return max(1, _int({"v": raw}, "v", 5))


def walk_minutes_per_energy(rules: dict | None = None) -> int:
    """Game minutes charged per energy spent while walking (one tile is 5 energy, so 5 minutes)."""
    return max(1, _int(time_cfg(rules), "walk_minutes_per_energy", 1))


def walk_night_double(rules: dict | None = None) -> bool:
    """Whether outdoor walking at night takes double minutes. Default: no."""
    raw = time_cfg(rules).get("walk_night_double", False)
    return bool(raw)


def pickup_minutes_per_energy(rules: dict | None = None) -> int:
    """Minutes per energy when picking items up off the ground. Default 1."""
    return max(1, _int(time_cfg(rules), "pickup_minutes_per_energy", 1))


def pickup_night_double(rules: dict | None = None) -> bool:
    return bool(time_cfg(rules).get("pickup_night_double", False))



def _sleep_cfg(rules: dict | None = None) -> dict:
    raw = time_cfg(rules).get("sleep")
    return raw if isinstance(raw, dict) else {}


def sleep_needed(rules: dict | None = None) -> int:
    return max(0, _int(_sleep_cfg(rules), "needed", 80))


def hour_minutes(rules: dict | None = None) -> int:
    return max(1, _int(_sleep_cfg(rules), "hour_minutes", 10))


def sleep_debt_per_10(rules: dict | None = None) -> int:
    """Max-energy penalty for each full 10 effective minutes short of 80."""
    cfg = time_cfg(rules)
    raw = cfg.get("sleep_debt_per_10")
    if raw is None:
        raw = _sleep_cfg(rules).get("penalty_per_hour", 5)
    return max(0, _int({"v": raw}, "v", 5))


def penalty_per_hour(rules: dict | None = None) -> int:
    """Same as sleep_debt_per_10 (the setting used to be named penalty_per_hour)."""
    return sleep_debt_per_10(rules)


def awake_ok(rules: dict | None = None) -> int:
    """Minutes you can be awake before further minutes eat into tonight's sleep."""
    return max(0, _int(_sleep_cfg(rules), "awake_ok", 160))


def awake_passout(rules: dict | None = None) -> int:
    """Minutes awake that trigger the 24-hour pass-out."""
    return max(1, _int(_sleep_cfg(rules), "awake_passout", 240))


def pass_out_debt(rules: dict | None = None) -> int:
    return max(1, _int(_sleep_cfg(rules), "pass_out_debt", 100))


def pass_out_minutes(rules: dict | None = None) -> int:
    return max(0, _int(_sleep_cfg(rules), "pass_out_minutes", 120))


def debt_after_pass_out(rules: dict | None = None) -> int:
    return max(0, _int(_sleep_cfg(rules), "debt_after_pass_out", 50))


def night_multiplier(rules: dict | None = None) -> int:
    return max(1, _int(time_cfg(rules), "night_multiplier", 2))


def daylight(season: str | None, rules: dict | None = None) -> tuple[int, int]:
    """(sunrise, sunset) in game minutes for a season. Unknown seasons use summer."""
    name = str(season or "").strip().lower()
    if name == "fall":
        name = "autumn"
    raw = time_cfg(rules).get("daylight")
    if isinstance(raw, dict) and isinstance(raw.get(name), (list, tuple)) and len(raw[name]) == 2:
        try:
            return int(raw[name][0]), int(raw[name][1])
        except (TypeError, ValueError):
            pass
    return DEFAULT_DAYLIGHT.get(name, DEFAULT_DAYLIGHT["summer"])


def sunrise_for_day(day: int, rules: dict | None = None, crops: dict | None = None) -> int:
    from engine import season_for_day, load_crops

    return daylight(season_for_day(int(day), crops or load_crops()), rules)[0]


def today_daylight(state: dict, rules: dict | None = None) -> tuple[int, int]:
    return daylight((state or {}).get("season"), rules)


def format_clock(minute: int, rules: dict | None = None) -> str:
    """24-hour HH:MM for a game minute. Values past 240 wrap (260 is 02:00).

    Exact multiples of 240 (the end of a day) display as 24:00, not 00:00.
    """
    day = day_minutes(rules)
    m = int(minute)
    tod = day if (m > 0 and m % day == 0) else (m % day)
    real = max(0, tod) * real_minutes_per_minute(rules)
    real = max(0, min(real, 24 * 60))
    return f"{real // 60:02d}:{real % 60:02d}"


def clock_of_day(minute: int, rules: dict | None = None) -> int:
    """Time of day on a 0–239 clock. 240 and 480 are midnight (0)."""
    day = day_minutes(rules)
    return int(minute) % day


def player_minute(state: dict, player: str | None, rules: dict | None = None) -> int:
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    try:
        return max(0, int(slot["minute"]))
    except (KeyError, TypeError, ValueError):
        return today_daylight(state, rules)[0]


def player_woke_at(state: dict, player: str | None, rules: dict | None = None) -> int:
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    try:
        return max(0, int(slot["woke_at"]))
    except (KeyError, TypeError, ValueError):
        return today_daylight(state, rules)[0]


def minutes_awake(state: dict, player: str | None, rules: dict | None = None) -> int:
    return max(0, player_minute(state, player, rules) - player_woke_at(state, player, rules))


def sleep_debt(state: dict, player: str | None) -> int:
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    try:
        return max(0, int(slot.get("sleep_debt") or 0))
    except (TypeError, ValueError):
        return 0


def is_night_minute(state: dict, minute: int, rules: dict | None = None) -> bool:
    rise, sset = today_daylight(state, rules)
    tod = clock_of_day(minute, rules)
    return tod < rise or tod >= sset


def is_night(state: dict, player: str | None, rules: dict | None = None) -> bool:
    return is_night_minute(state, player_minute(state, player, rules), rules)


def sky_state(state: dict, player: str | None, rules: dict | None = None) -> str:
    return "moon" if is_night(state, player, rules) else "sun"


def is_exhaustion_passout(state: dict, player: str | None, rules: dict | None = None) -> bool:
    """True when this player is collapsing from 24 hours awake (or already has)."""
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    if slot.get("long_passout"):
        return True
    return minutes_awake(state, player, rules) >= awake_passout(rules)


def comforts_blocked(state: dict, player: str | None, rules: dict | None = None) -> bool:
    """A 12-hour pass-out (sleep debt or 24 hours awake) gets no cabin comforts."""
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    return bool(slot.get("long_passout") or slot.get("forced_sleep") or is_exhaustion_passout(state, player, rules))


# --- hooks for later ---------------------------------------------------------

DEFAULT_TOOL_MINUTE_FACTORS = {
    "basic": 1.0,
    "copper": 0.85,
    "iron": 0.70,
    "gold": 0.50,
    "runestone": 0.40,
}


def tool_minute_factors(rules: dict | None = None) -> dict[str, float]:
    """Minutes multiplier by forge tier. Missing or invalid values keep the defaults."""
    out = dict(DEFAULT_TOOL_MINUTE_FACTORS)
    raw = time_cfg(rules).get("tool_minute_factors")
    if isinstance(raw, dict):
        for key, value in raw.items():
            name = str(key or "").strip().lower()
            if not name:
                continue
            try:
                out[name] = max(0.0, float(value))
            except (TypeError, ValueError):
                continue
    return out


def tool_for_minute_factor(verb: str) -> str | None:
    """Which held tool shaves minutes for this action, or None (walking, forage, craft)."""
    from inventory import TOOL_HOE, TOOL_CAN, TOOL_AXE, TOOL_PICKAXE, TOOL_SHOVEL

    mapping = {
        "till": TOOL_HOE,
        "water": TOOL_CAN,
        "chop": TOOL_AXE,
        "mine": TOOL_PICKAXE,
        "break": TOOL_PICKAXE,
        "unearth": TOOL_SHOVEL,
    }
    return mapping.get(str(verb or "").strip().lower())


def tool_minute_factor(state: dict, player: str | None, verb: str, rules: dict | None = None) -> float:
    """Minutes multiplier for the tool this player would use on this action.

    Copper 0.85, iron 0.70, gold 0.50, runestone 0.40. Basic, no tool, or
    an action that does not use a hoe / can / axe / pickaxe / shovel is 1.0.
    Energy is unchanged by this factor (tiers still have their own energy table).
    """
    tool = tool_for_minute_factor(verb)
    if not tool or not player:
        return 1.0
    from gear import held_tool_slot
    from inventory import stack_tool_tier

    slot, _where, _idx = held_tool_slot(state, player, tool)
    if not slot:
        return 1.0
    tier = str(stack_tool_tier(slot, default="basic") or "basic").strip().lower() or "basic"
    factors = tool_minute_factors(rules)
    if tier in factors:
        return factors[tier]
    return factors.get("basic", 1.0)


def lantern_removes_night_penalty(state: dict, player: str | None) -> bool:
    """Later: a carried lantern removes the night doubling. Not implemented."""
    return False


def is_outdoor_area(area: str | None) -> bool:
    return str(area or "farm").strip().lower() not in INDOOR_AREAS


# --- charging actions --------------------------------------------------------

def action_minutes(
    state: dict,
    player: str,
    verb: str,
    energy_spent: int,
    start_minute: int,
    area: str | None,
    rules: dict | None = None,
) -> int:
    """Minutes an action takes.

    Most actions: energy times minutes_per_energy (2), doubled outdoors at night.
    Walking: tiles times step energy times walk_minutes_per_energy (1), so one
    tile is 5 minutes, and not doubled at night unless walk_night_double.
    Picking up off the ground (`take` / `pick up`): 1 energy and
    pickup_minutes_per_energy (1) minute, not doubled at night unless
    pickup_night_double.
    A worn boots enchant may multiply walking minutes by move_minutes_factor
    (Travel is 0, so a move takes 0 minutes and the clock does not advance).
    Walking still costs energy. 0-minute walks are not raised to 1, and a
    night double of 0 stays 0.
    """
    spent = max(0, int(energy_spent))
    if spent <= 0:
        return 0
    verb_key = str(verb or "").strip().lower()
    walking = verb_key in MOVE_VERBS or verb_key == "carry"
    picking_up = verb_key in {"take", "pick", "pickup"}
    if walking:
        rate = walk_minutes_per_energy(rules)
    elif picking_up:
        rate = pickup_minutes_per_energy(rules)
    else:
        rate = minutes_per_energy(rules)
    if walking:
        from engine import step_energy

        step = max(1, int(step_energy(rules)))
        tiles = max(1, -(-spent // step))
        base = tiles * step * rate
    else:
        base = spent * rate
    factor = tool_minute_factor(state, player, verb, rules)
    if walking:
        from gear import boots_move_minutes_factor

        walk_factor = boots_move_minutes_factor(state, player, rules)
        minutes = int(round(base * walk_factor))
    elif picking_up:
        minutes = base
    else:
        minutes = max(1, int(round(base * factor)))
    if walking:
        doubles = walk_night_double(rules)
    elif picking_up:
        doubles = pickup_night_double(rules)
    else:
        doubles = True
    if (
        minutes
        and doubles
        and is_outdoor_area(area)
        and is_night_minute(state, start_minute, rules)
        and not lantern_removes_night_penalty(state, player)
    ):
        minutes *= night_multiplier(rules)
    return minutes


def charge_action(
    state: dict,
    player: str,
    verb: str,
    energy_spent: int,
    start_minute: int,
    area: str | None,
    rules: dict | None = None,
) -> tuple[int, bool]:
    """Advance the player's clock. Returns (minutes charged, hit the 24-hour pass-out)."""
    from engine import player_slot

    minutes = action_minutes(state, player, verb, energy_spent, start_minute, area, rules)
    slot = player_slot(state, player)
    woke = player_woke_at(state, player, rules)
    limit = woke + awake_passout(rules)
    new = min(limit, int(start_minute) + minutes)
    slot["minute"] = new
    return minutes, new >= limit


# --- sleep -------------------------------------------------------------------


def season_for_day_safe(day: int, rules: dict | None = None, crops: dict | None = None) -> str:
    from engine import season_for_day, load_crops

    return season_for_day(int(day), crops or load_crops())


def daylight_for_abs_minute(
    abs_minute: int,
    today: tuple[int, int],
    tomorrow: tuple[int, int],
    rules: dict | None = None,
) -> tuple[int, int]:
    """(sunrise, sunset) in force at an absolute clock minute (past 240 is tomorrow)."""
    return today if int(abs_minute) < day_minutes(rules) else tomorrow



def player_day_sleep_factor(state: dict, player: str | None, rules: dict | None = None) -> float:
    """Daytime sleep weight for this player tonight (1.0 if tea cancels the penalty)."""
    factor = day_sleep_factor(rules)
    if not tea_negates_day_sleep_penalty(rules) or not player:
        return factor
    from engine import player_drank_herbal_tea
    if player_drank_herbal_tea(state, player):
        return 1.0
    return factor


def effective_sleep_minutes(
    start: int,
    duration: int,
    today: tuple[int, int],
    tomorrow: tuple[int, int],
    rules: dict | None = None,
    factor: float | None = None,
) -> int:
    """Sleep in [start, start+duration) with daytime minutes counting at factor.

    Night minutes (sunset until sunrise) count fully. The result is rounded
    to the nearest minute and used for the 80-minute need and sleep debt.
    factor defaults to day_sleep_factor (0.5). Pass 1.0 when herbal tea
    negates the daytime penalty.
    """
    duration = max(0, int(duration))
    if duration <= 0:
        return 0
    day_len = day_minutes(rules)
    if factor is None:
        factor = day_sleep_factor(rules)
    try:
        factor = min(1.0, max(0.0, float(factor)))
    except (TypeError, ValueError):
        factor = day_sleep_factor(rules)
    total = 0.0
    t = int(start)
    end = t + duration
    while t < end:
        rise, sset = daylight_for_abs_minute(t, today, tomorrow, rules)
        tod = t % day_len
        if tod < rise:
            nxt = t + (rise - tod)
            daytime = False
        elif tod < sset:
            nxt = t + (sset - tod)
            daytime = True
        else:
            nxt = t + (day_len - tod)
            daytime = False
        nxt = min(nxt, end)
        chunk = nxt - t
        total += chunk * (factor if daytime else 1.0)
        t = nxt
    return int(round(total))



def next_sunrise_abs(
    abs_minute: int,
    bed_day: int,
    rules: dict | None = None,
    crops: dict | None = None,
) -> int:
    """Absolute minute of the first sunrise at or after abs_minute.

    Minute 0 is midnight of bed_day, 240 is midnight of the next day, and
    so on. Used to set a pass-out's wake to the next sunrise after the 12
    hours are up, so you are not stuck on a daytime schedule.
    """
    day_len = day_minutes(rules)
    t = max(0, int(abs_minute))
    bed_day = max(1, int(bed_day))
    for offset in range(0, 12):
        rise = sunrise_for_day(bed_day + offset, rules, crops)
        cand = offset * day_len + rise
        if cand >= t:
            return cand
    return t


def score_sleep_debt(debt: int, effective: int, rules: dict | None = None) -> dict:
    """Add debt when effective sleep is under 80; repay proportionally past 80."""
    needed = sleep_needed(rules)
    debt = max(0, int(debt))
    effective = max(0, int(effective))
    if effective < needed:
        missed = needed - effective
        penalty = (missed // hour_minutes(rules)) * penalty_per_hour(rules)
        return {
            "needed": needed,
            "met": False,
            "penalty": penalty,
            "cleared": 0,
            "extra": 0,
            "debt_after": debt + penalty,
        }
    extra = effective - needed
    rate = debt_repay_minutes_per_10(rules)
    cleared = min(debt, (extra * 10) // rate) if rate else min(debt, extra)
    return {
        "needed": needed,
        "met": True,
        "penalty": 0,
        "cleared": cleared,
        "extra": extra,
        "debt_after": debt - cleared,
    }


def project_sleep(
    state: dict,
    player: str,
    rules: dict | None = None,
    wake_day: int | None = None,
    crops: dict | None = None,
) -> dict:
    """What tonight's sleep would be if the player went to bed at their current minute.

    Sleep is the longer of: the minutes until the next sunrise (on a clock that
    continues past 240), and the rest you can still get (80 minutes minus any
    minutes you have been awake past 16 hours). Going to bed early still sleeps
    through to sunrise. A late wake can sleep in past sunrise. Minutes that fall
    in daylight count at day_sleep_factor (0.5) toward the 80-minute need and
    toward clearing debt; night minutes count fully. You wake at bedtime plus
    the wall-clock sleep you got, minus 240 once the day turns. Effective
    minutes past 80 repay sleep debt at debt_repay_minutes_per_10 (5) per 10
    debt; a night of exactly 80 does not wipe leftover debt. A 24-hour or
    debt-100 pass-out lasts 12 hours, then wake is the next sunrise after that,
    scored as one continuous sleep.
    """
    rules = _rules(rules)
    minute = player_minute(state, player, rules)
    day_len = day_minutes(rules)
    day = int(wake_day) if wake_day is not None else int(state.get("day") or 1) + 1
    today_dl = daylight(season_for_day_safe(max(1, day - 1), rules, crops), rules)
    tomorrow_dl = daylight(season_for_day_safe(day, rules, crops), rules)
    sunrise = tomorrow_dl[0]
    bed_day = max(1, day - 1)
    until_sunrise = max(0, (day_len + sunrise) - minute)
    awake = minutes_awake(state, player, rules)
    excess = max(0, awake - awake_ok(rules))
    needed = sleep_needed(rules)
    rest_capacity = max(0, needed - excess)
    wall = max(until_sunrise, rest_capacity)
    start = minute
    factor = player_day_sleep_factor(state, player, rules)
    exhaustion = is_exhaustion_passout(state, player, rules)
    if exhaustion:
        slot = ((state or {}).get("players") or {}).get(player or "") or {}
        try:
            start = int(slot.get("passout_at") if slot.get("passout_at") is not None else minute)
        except (TypeError, ValueError):
            start = minute
        wall = pass_out_minutes(rules)
        wall = next_sunrise_abs(start + wall, bed_day, rules, crops) - start
    effective = effective_sleep_minutes(start, wall, today_dl, tomorrow_dl, rules, factor=factor)
    debt = sleep_debt(state, player)
    scored = score_sleep_debt(debt, effective, rules)
    passout = (not exhaustion) and scored["debt_after"] >= pass_out_debt(rules)
    if passout:
        wall = next_sunrise_abs(start + wall + pass_out_minutes(rules), bed_day, rules, crops) - start
        effective = effective_sleep_minutes(start, wall, today_dl, tomorrow_dl, rules, factor=factor)
        scored = score_sleep_debt(debt, effective, rules)
    wake_abs = start + wall
    wake = wrap_wake_minute(wake_abs - day_len, rules)
    missed = max(0, needed - effective)
    hours = missed // hour_minutes(rules)
    return {
        "minutes": effective,
        "wall": wall,
        "needed": needed,
        "missed_hours": hours,
        "penalty": scored["penalty"],
        "cleared": scored["cleared"],
        "extra": scored["extra"],
        "full": scored["met"],
        "debt_before": debt,
        "debt_after": scored["debt_after"],
        "passout": passout or exhaustion,
        "sunrise": sunrise,
        "awake": awake,
        "excess": excess,
        "until_sunrise": until_sunrise,
        "wake": wake,
        "wake_clock": format_clock(wake, rules),
        "past_midnight": start >= day_len,
        "exhaustion": exhaustion,
        "daytime_factor": factor,
        "repay_rate": debt_repay_minutes_per_10(rules),
    }


def _wake_note(proj: dict) -> str:
    """Mention a non-sunrise wake, or a bedtime past midnight."""
    bits = []
    if proj.get("past_midnight"):
        bits.append("past midnight")
    wake = proj.get("wake")
    sunrise = proj.get("sunrise")
    clock = proj.get("wake_clock")
    if clock and wake is not None and sunrise is not None and wake != sunrise:
        bits.append(f"you'd wake at {clock}")
    return (" (" + ", ".join(bits) + ")" if bits else "")


def sleep_preview_text(proj: dict, rules: dict | None = None) -> str:
    if proj.get("exhaustion"):
        hours = pass_out_minutes(rules) // hour_minutes(rules)
        return (
            f"you'd pass out for {hours} hours and wake at sunrise where you fell"
            + (
                f" ({proj['minutes']} of {proj['needed']} minutes of rest"
                + (
                    f", -{proj['penalty']} max energy, sleep debt {proj['debt_after']}"
                    if proj.get("penalty")
                    else (
                        f", repaid {proj.get('cleared') or 0} sleep debt"
                        if proj.get("cleared")
                        else (", a full rest" if proj.get("full") else "")
                    )
                )
                + ")"
            )
        )
    if proj.get("passout"):
        hours = pass_out_minutes(rules) // hour_minutes(rules)
        return (
            f"{proj['minutes']} of {proj['needed']} minutes of rest: sleep debt reaches "
            f"{pass_out_debt(rules)}, so you would pass out for {hours} hours "
            f"and wake at sunrise where you fell (sleep debt {proj['debt_after']})"
        )
    if proj.get("full"):
        if proj.get("debt_before") and not proj.get("debt_after"):
            return (
                f"{proj['minutes']} minutes of sleep: enough past 80 to clear your sleep debt"
                + _wake_note(proj)
            )
        if proj.get("debt_after"):
            rate = proj.get("repay_rate") or debt_repay_minutes_per_10(rules)
            need = (int(proj["debt_after"]) * rate + 9) // 10
            return (
                f"{proj['minutes']} of {proj['needed']} minutes of sleep: "
                f"sleep debt {proj['debt_after']} remains "
                f"(need {need} more effective minutes past 80 to clear)"
                + _wake_note(proj)
            )
        return f"{proj['minutes']} minutes of sleep: a full night" + _wake_note(proj)
    if proj.get("penalty"):
        text = (
            f"{proj['minutes']} of {proj['needed']} minutes of sleep: "
            f"-{proj['penalty']} max energy (sleep debt {proj['debt_after']})"
        )
    else:
        text = f"{proj['minutes']} of {proj['needed']} minutes of sleep: no penalty (under 10 minutes short)"
    return text + _wake_note(proj)


def exhaustion_outlook_text(rules: dict | None = None, proj: dict | None = None) -> str:
    """End-turn / look line when 24 hours awake overrides ordinary sleep."""
    hours = pass_out_minutes(rules) // hour_minutes(rules)
    extra = ""
    if proj:
        extra = (
            f", {proj['minutes']} of {proj['needed']} minutes of rest"
            + (
                f" (-{proj['penalty']} max energy, sleep debt {proj['debt_after']})"
                if proj.get("penalty")
                else (" (a full rest)" if proj.get("full") else "")
            )
        )
    return (
        f"You'll pass out for {hours} hours and wake at sunrise where you fell"
        f"{extra}, no comforts"
    )


def remaining_debt_need(proj: dict, rules: dict | None = None) -> int:
    """Effective minutes past 80 still needed to clear leftover debt."""
    debt = int(proj.get("debt_after") or 0)
    if debt <= 0:
        return 0
    rate = int(proj.get("repay_rate") or debt_repay_minutes_per_10(rules))
    return (debt * rate + 9) // 10


def short_outlook_suffix(proj: dict, rules: dict | None = None) -> str:
    """Extra words for the sleep outlook, only when the night costs something."""
    if proj.get("passout"):
        return (
            f", but your sleep debt hits {pass_out_debt(rules)}: you'd pass out "
            "for 12 hours and wake where you fell at half energy, no comforts"
        )
    if proj.get("penalty"):
        return f", short sleep ({proj['minutes']} of {proj['needed']} minutes): -{proj['penalty']} max energy"
    if proj.get("full") and proj.get("debt_after"):
        need = remaining_debt_need(proj, rules)
        return (
            f", sleep debt {proj['debt_after']} remains "
            f"(need {need} more effective minutes past 80 to clear)"
        )
    return ""


def apply_night_sleep(state: dict, rules: dict | None = None) -> dict:
    """At the day turn: score each player's night and update their sleep debt.

    Runs before the dawn rebuild, while the slots still hold last night's
    minute (which may be past 240). state["day"] is already the new day.
    A 24-hour pass-out is scored as 12 hours of sleep (daytime minutes half
    effective) where you fell, with no comforts and no extra short-sleep
    penalty on top of that window.
    """
    from engine import known_players, display_name, log_append

    rules = _rules(rules)
    players = state.get("players") or {}
    out = {}
    for name in known_players():
        slot = players.get(name)
        if not isinstance(slot, dict):
            continue
        if is_exhaustion_passout(state, name, rules):
            slot["long_passout"] = True
            if slot.get("passout_at") is None:
                slot["passout_at"] = player_minute(state, name, rules)
            proj = project_sleep(state, name, rules, wake_day=int(state.get("day") or 1))
            slot["sleep_debt"] = int(proj["debt_after"])
            slot["sleep_report"] = {
                "minutes": proj["minutes"],
                "penalty": proj["penalty"],
                "debt": proj["debt_after"],
                "passout": True,
                "exhaustion": True,
                "wake": proj["wake"],
            }
            log_append(
                state,
                f"{display_name(name)} passed out for "
                f"{pass_out_minutes(rules) // hour_minutes(rules)} hours after being awake 24 hours, "
                f"waking where they fell with {proj['minutes']} of {proj['needed']} minutes of rest"
                + (
                    f": -{proj['penalty']} max energy (sleep debt {proj['debt_after']})."
                    if proj["penalty"]
                    else (
                        " and shook off the sleep debt."
                        if proj["full"] and proj["debt_before"] and not proj["debt_after"]
                        else (
                            f", but {proj['debt_after']} sleep debt remains."
                            if proj.get("debt_after")
                            else "."
                        )
                    )
                ),
                name,
            )
            out[name] = proj
            continue
        proj = project_sleep(state, name, rules, wake_day=int(state.get("day") or 1))
        slot["sleep_debt"] = int(proj["debt_after"])
        slot["sleep_report"] = {
            "minutes": proj["minutes"],
            "penalty": proj["penalty"],
            "debt": proj["debt_after"],
            "passout": proj["passout"],
            "wake": proj["wake"],
        }
        if proj["passout"]:
            slot["long_passout"] = True
            log_append(
                state,
                f"{display_name(name)} had gone too long without sleep and passed out for "
                f"{pass_out_minutes(rules) // hour_minutes(rules)} hours, waking where they fell.",
                name,
            )
        elif proj["penalty"]:
            log_append(
                state,
                f"{display_name(name)} slept only {proj['minutes']} of {proj['needed']} minutes: "
                f"-{proj['penalty']} max energy (sleep debt {proj['debt_after']}).",
                name,
            )
        elif proj["full"] and proj["debt_before"] and not proj["debt_after"]:
            log_append(state, f"{display_name(name)} slept a full night and shook off the sleep debt.", name)
        elif proj["full"] and proj["debt_after"]:
            need = remaining_debt_need(proj, rules)
            log_append(
                state,
                f"{display_name(name)} slept {proj['minutes']} of {proj['needed']} minutes, "
                f"but {proj['debt_after']} sleep debt remains "
                f"(need {need} more effective minutes past 80 to clear).",
                name,
            )
        out[name] = proj
    apply_season_change_clock_sync(state, rules)
    return out


def apply_season_change_clock_sync(state: dict, rules: dict | None = None) -> bool:
    """After sleep and debt are scored, snap both clocks to this morning's sunrise.

    Only runs on the dawn of a new season, and only if
    time.season_change_syncs_clocks is set. Does not re-score sleep, and
    does not touch sleep_debt or homesickness. Clears any past-midnight
    overflow so both players start exactly at sunrise. Cabin-bed placement
    for a 24-hour collapse is handled by the dawn rebuild, not here.
    """
    if not season_change_syncs_clocks(rules):
        return False
    if not is_season_change_morning(state):
        return False
    from engine import known_players

    rise = today_daylight(state, rules)[0]
    players = state.get("players") or {}
    changed = False
    for name in known_players():
        slot = players.get(name)
        if not isinstance(slot, dict):
            continue
        slot["minute"] = rise
        slot["woke_at"] = rise
        report = slot.get("sleep_report")
        if isinstance(report, dict):
            report["wake"] = rise
            report["season_sync"] = True
        changed = True
    return changed


def wrap_wake_minute(raw: int, rules: dict | None = None) -> int:
    """Roll a post-sleep time onto the new day's clock. A rare second midnight
    (24-hour pass-out after a very late wake) wraps once more so the clock
    stays on the new game day; that extra morning is lost."""
    day = day_minutes(rules)
    wake = int(raw)
    while wake >= day:
        wake -= day
    return max(0, wake)


def wake_minute(state: dict, player: str, rules: dict | None = None) -> int:
    # Season-change sync is applied after sleep debt is scored, so this
    # returns the new morning's sunrise without re-scoring the night.
    if season_change_syncs_clocks(rules) and is_season_change_morning(state):
        return today_daylight(state, rules)[0]
    # long_passout and ordinary nights both go through project_sleep so a
    # 12-hour pass-out wakes at the next sunrise after those 12 hours.
    proj = project_sleep(state, player, rules, wake_day=int(state.get("day") or 1))
    return int(proj["wake"])


def migrate_clock(state: dict, rules: dict | None = None) -> bool:
    """Old saves: start at sunrise with no sleep debt."""
    if not isinstance(state, dict):
        return False
    changed = False
    rise = today_daylight(state, rules)[0]
    for slot in (state.get("players") or {}).values():
        if not isinstance(slot, dict):
            continue
        if "minute" not in slot:
            slot["minute"] = rise
            changed = True
        if "sleep_debt" not in slot:
            slot["sleep_debt"] = 0
            changed = True
        if "woke_at" not in slot:
            slot["woke_at"] = rise
            changed = True
    return changed


# --- views -------------------------------------------------------------------

def time_view(state: dict, player: str | None, rules: dict | None = None) -> dict:
    """Clock, daylight, debt, and the sleep preview, for the page and `look`."""
    from engine import known_players

    rules = _rules(rules)
    rise, sset = today_daylight(state, rules)
    who = player if player in (state.get("players") or {}) else None
    minute = player_minute(state, who, rules)
    proj = project_sleep(state, who, rules) if who else None
    clocks = {}
    for name in known_players():
        m = player_minute(state, name, rules)
        clocks[name] = {
            "minute": m,
            "clock": format_clock(m, rules),
            "night": is_night_minute(state, m, rules),
            "debt": sleep_debt(state, name),
            "past_midnight": m >= day_minutes(rules) and not is_exhaustion_passout(state, name, rules),
            "awake": minutes_awake(state, name, rules),
            "exhausted": is_exhaustion_passout(state, name, rules),
        }
    awake = minutes_awake(state, who, rules) if who else 0
    exhausted = bool(who and is_exhaustion_passout(state, who, rules))
    until_drop = 0 if exhausted else (max(0, awake_passout(rules) - awake) if who else None)
    return {
        "minute": minute,
        "clock": format_clock(minute, rules),
        "day_minutes": day_minutes(rules),
        "sunrise": rise,
        "sunset": sset,
        "sunrise_clock": format_clock(rise, rules),
        "sunset_clock": format_clock(sset, rules),
        "night": is_night_minute(state, minute, rules),
        "sky": "moon" if is_night_minute(state, minute, rules) else "sun",
        "debt": sleep_debt(state, who),
        "forced_sleep": False,
        "past_midnight": (minute >= day_minutes(rules)) and not exhausted,
        "exhausted": exhausted,
        "awake": awake,
        "awake_ok": awake_ok(rules),
        "awake_passout": awake_passout(rules),
        "until_passout": until_drop,
        "woke_at": player_woke_at(state, who, rules) if who else rise,
        "sleep": (
            {
                **proj,
                "text": (
                    exhaustion_outlook_text(rules, proj)
                    if exhausted
                    else sleep_preview_text(proj, rules)
                ),
            }
            if proj else None
        ),
        "needed": sleep_needed(rules),
        "players": clocks,
    }


def look_lines(state: dict, player: str | None, rules: dict | None = None) -> list[str]:
    """Lines for the top of `look`."""
    from engine import known_players, display_name

    rules = _rules(rules)
    view = time_view(state, player, rules)
    bits = []
    for name in known_players():
        info = view["players"].get(name)
        if info:
            extra = []
            if info.get("exhausted"):
                extra.append("up longer than 24 hours")
            elif info.get("past_midnight"):
                extra.append("past midnight")
            elif info.get("night"):
                extra.append("night")
            bits.append(
                f"{display_name(name)} {info['clock']}"
                + (f" ({', '.join(extra)})" if extra else "")
            )
    lines = [
        "Time: " + ", ".join(bits)
        + f"  ·  sunrise {view['sunrise_clock']}, sunset {view['sunset_clock']}"
    ]
    if view["sleep"]:
        debt = f"  ·  sleep debt {view['debt']}" if view["debt"] else ""
        lines.append(f"Tonight: {view['sleep']['text']}.{debt}")
        if view.get("exhausted"):
            lines.append("You've been awake 24 hours or more: you'll pass out for 12 hours and wake at sunrise where you fell.")
        elif view.get("awake") and view["awake"] >= view.get("awake_ok", 160):
            left = view.get("until_passout")
            lines.append(
                f"You've been awake {view['awake']} minutes"
                + (f": you'll pass out in {left} minutes if you keep going." if left else ".")
            )
    return lines
