"""Time mechanics, first version: a per-player clock, daylight, night, and sleep debt.

Each player has their own clock for the day. A day is 240 game minutes (the page
shows it as 24 hours: one game minute is 6 real minutes, so minute 60 is 06:00).
You can stay up past minute 240: the extra minutes are already on the next
morning's clock (260 is 02:00). Both players' days still turn together, when
both have ended their turn or passed out.


- Actions cost minutes_per_energy (2) minutes per energy spent. Walking is
  derived the same way (1 tile is 5 energy, so 10 minutes). Free actions cost
  0. Night doubling still applies (4 minutes per energy outdoors at night).
  Hooks: tool_minute_factor
  (later, better tools shave minutes without changing energy) and
  lantern_removes_night_penalty (later, a carried lantern).
- Outdoor actions between sunset and sunrise take double minutes (not energy).
  Outdoors is the farm, the hills and the town. The cabin and the mine are
  indoors, so they never double.
- Daylight comes from the season (rules.json time.daylight). All four seasons
  are centred on midday, minute 120.
- Sleep: you need 80 minutes. Sleep is the time from when you go to bed until
  the next sunrise, or 80 minutes minus any time you've been up past 16 hours
  (160 minutes), whichever is longer (so an early night still sleeps through
  to sunrise, and a late wake can sleep in). Each full hour (10 minutes)
  short of 80 is -10 to max energy, stacking as sleep debt until a full night
  clears it. Debt lowers the energy cap, so rings and cabin comforts sit on
  top of it. You wake at bedtime plus the sleep you got, rolled onto the new
  day's clock.
- After 16 hours awake, each further minute awake is subtracted from the 80
  minutes of rest you can still get (the same number already comes off the
  sunrise window if you woke at sunrise, so it is not counted twice).
- At 24 hours awake (240 minutes) you pass out where you stand for 12 hours,
  wake at the cabin bed, and the debt is reset to 50 with no comforts.
- Debt of 100 or more after a night's sleep is the same 12-hour pass-out,
  waking at sunrise plus 120 minutes.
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
INDOOR_AREAS = {"cabin", "mine"}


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
    """Game minutes charged per energy spent (walking: per tile times step energy)."""
    return max(1, _int(time_cfg(rules), "minutes_per_energy", 2))


def _sleep_cfg(rules: dict | None = None) -> dict:
    raw = time_cfg(rules).get("sleep")
    return raw if isinstance(raw, dict) else {}


def sleep_needed(rules: dict | None = None) -> int:
    return max(0, _int(_sleep_cfg(rules), "needed", 80))


def hour_minutes(rules: dict | None = None) -> int:
    return max(1, _int(_sleep_cfg(rules), "hour_minutes", 10))


def penalty_per_hour(rules: dict | None = None) -> int:
    return max(0, _int(_sleep_cfg(rules), "penalty_per_hour", 10))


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


def comforts_blocked(state: dict, player: str | None) -> bool:
    """A 12-hour pass-out (sleep debt or 24 hours awake) gets no cabin comforts."""
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    return bool(slot.get("long_passout") or slot.get("forced_sleep"))


# --- hooks for later ---------------------------------------------------------

def tool_minute_factor(state: dict, player: str | None, verb: str, rules: dict | None = None) -> float:
    """Later: better tools shave minutes (energy stays flat). 1.0 means no change."""
    return 1.0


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
    """Minutes an action takes: energy times minutes_per_energy, doubled outdoors at night.

    Walking is derived the same way: tiles times step energy, then times the
    minutes-per-energy rate (one tile is 5 energy, so 10 minutes).
    """
    spent = max(0, int(energy_spent))
    if spent <= 0:
        return 0
    rate = minutes_per_energy(rules)
    if verb in MOVE_VERBS:
        from engine import step_energy

        step = max(1, int(step_energy(rules)))
        tiles = max(1, -(-spent // step))
        base = tiles * step * rate
    else:
        base = spent * rate
    factor = tool_minute_factor(state, player, verb, rules)
    minutes = max(1, int(round(base * factor)))
    if (
        is_outdoor_area(area)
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
    through to sunrise. Staying up past 16 hours cuts the 80; if you woke at
    sunrise that cut matches the shrinking sunrise window, so it is not applied
    twice. A late wake can sleep in past sunrise. You wake at bedtime plus the
    sleep you got, minus 240 once the day turns.
    """
    rules = _rules(rules)
    minute = player_minute(state, player, rules)
    day_len = day_minutes(rules)
    day = int(wake_day) if wake_day is not None else int(state.get("day") or 1) + 1
    sunrise = sunrise_for_day(day, rules, crops)
    until_sunrise = max(0, (day_len + sunrise) - minute)
    awake = minutes_awake(state, player, rules)
    excess = max(0, awake - awake_ok(rules))
    needed = sleep_needed(rules)
    rest_capacity = max(0, needed - excess)
    slept = max(until_sunrise, rest_capacity)
    missed = max(0, needed - slept)
    hours = missed // hour_minutes(rules)
    penalty = hours * penalty_per_hour(rules)
    debt = sleep_debt(state, player)
    full = slept >= needed
    new_debt = 0 if full else debt + penalty
    passout = new_debt >= pass_out_debt(rules)
    wake_abs = minute + slept
    wake = wake_abs - day_len
    while wake >= day_len:
        wake -= day_len
    wake = max(0, wake)
    return {
        "minutes": slept,
        "needed": needed,
        "missed_hours": hours,
        "penalty": penalty,
        "full": full,
        "debt_before": debt,
        "debt_after": debt_after_pass_out(rules) if passout else new_debt,
        "passout": passout,
        "sunrise": sunrise,
        "awake": awake,
        "excess": excess,
        "until_sunrise": until_sunrise,
        "wake": wake,
        "wake_clock": format_clock(wake, rules),
        "past_midnight": minute >= day_len,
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
    if proj.get("passout"):
        hours = pass_out_minutes(rules) // hour_minutes(rules)
        return (
            f"{proj['minutes']} of {proj['needed']} minutes of sleep: sleep debt reaches "
            f"{pass_out_debt(rules)}, so you would pass out for {hours} hours"
        )
    if proj.get("full"):
        if proj.get("debt_before"):
            return (
                f"{proj['minutes']} minutes of sleep: a full night clears your sleep debt"
                + _wake_note(proj)
            )
        return f"{proj['minutes']} minutes of sleep: a full night" + _wake_note(proj)
    if proj.get("penalty"):
        text = (
            f"{proj['minutes']} of {proj['needed']} minutes of sleep: "
            f"-{proj['penalty']} max energy (sleep debt {proj['debt_after']})"
        )
    else:
        text = f"{proj['minutes']} of {proj['needed']} minutes of sleep: no penalty (under an hour short)"
    return text + _wake_note(proj)


def short_outlook_suffix(proj: dict, rules: dict | None = None) -> str:
    """Extra words for the sleep outlook, only when the night costs something."""
    if proj.get("passout"):
        return f", but your sleep debt hits {pass_out_debt(rules)}: you'd pass out for 12 hours"
    if proj.get("penalty"):
        return f", short sleep ({proj['minutes']} of {proj['needed']} minutes): -{proj['penalty']} max energy"
    return ""


def apply_night_sleep(state: dict, rules: dict | None = None) -> dict:
    """At the day turn: score each player's night and update their sleep debt.

    Runs before the dawn rebuild, while the slots still hold last night's
    minute (which may be past 240). state["day"] is already the new day.
    A 24-hour pass-out already set on the slot is left alone (debt stays at
    the reset value, no extra short-sleep penalty).
    """
    from engine import known_players, display_name, log_append

    rules = _rules(rules)
    players = state.get("players") or {}
    out = {}
    for name in known_players():
        slot = players.get(name)
        if not isinstance(slot, dict):
            continue
        if slot.get("long_passout") and slot.get("passout_at") is not None:
            slot["sleep_debt"] = debt_after_pass_out(rules)
            slot["sleep_report"] = {
                "minutes": 0,
                "penalty": 0,
                "debt": slot["sleep_debt"],
                "passout": True,
                "exhaustion": True,
            }
            out[name] = {"passout": True, "exhaustion": True, "debt_after": slot["sleep_debt"]}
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
                f"{pass_out_minutes(rules) // hour_minutes(rules)} hours, waking at the cabin bed.",
                name,
            )
        elif proj["penalty"]:
            log_append(
                state,
                f"{display_name(name)} slept only {proj['minutes']} of {proj['needed']} minutes: "
                f"-{proj['penalty']} max energy (sleep debt {proj['debt_after']}).",
                name,
            )
        elif proj["debt_before"] and proj["full"]:
            log_append(state, f"{display_name(name)} slept a full night and shook off the sleep debt.", name)
        out[name] = proj
    return out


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
    rise = today_daylight(state, rules)[0]
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    if slot.get("long_passout"):
        if slot.get("passout_at") is not None:
            try:
                dropped = int(slot["passout_at"])
            except (TypeError, ValueError):
                dropped = rise
            return wrap_wake_minute(dropped + pass_out_minutes(rules) - day_minutes(rules), rules)
        return wrap_wake_minute(rise + pass_out_minutes(rules), rules)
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
            "past_midnight": m >= day_minutes(rules),
            "awake": minutes_awake(state, name, rules),
        }
    awake = minutes_awake(state, who, rules) if who else 0
    until_drop = max(0, awake_passout(rules) - awake) if who else None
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
        "past_midnight": minute >= day_minutes(rules),
        "awake": awake,
        "awake_ok": awake_ok(rules),
        "awake_passout": awake_passout(rules),
        "until_passout": until_drop,
        "woke_at": player_woke_at(state, who, rules) if who else rise,
        "sleep": (
            dict(proj, text=sleep_preview_text(proj, rules)) if proj else None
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
            if info.get("past_midnight"):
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
        if view.get("awake") and view["awake"] >= view.get("awake_ok", 160):
            left = view.get("until_passout")
            lines.append(
                f"You've been awake {view['awake']} minutes"
                + (f": you'll pass out in {left} minutes if you keep going." if left else ".")
            )
    return lines
