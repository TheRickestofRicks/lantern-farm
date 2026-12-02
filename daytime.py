"""Time mechanics, first version: a per-player clock, daylight, night, and sleep debt.

Each player has their own clock for the day, 0 to 240 game minutes (the page
shows it as 24 hours: one game minute is 6 real minutes, so minute 60 is 06:00).
Both players' days still turn together, as before: the day advances when both
have ended their turn, and each player wakes at that day's sunrise.

- Actions cost minutes equal to the energy they spend (1 energy = 1 minute).
  Walking is 1 minute per tile. Free actions cost 0. Hooks: tool_minute_factor
  (later, better tools shave minutes without changing energy) and
  lantern_removes_night_penalty (later, a carried lantern).
- Outdoor actions between sunset and sunrise take double minutes (not energy).
  Outdoors is the farm, the hills and the town. The cabin and the mine are
  indoors, so they never double.
- Daylight comes from the season (rules.json time.daylight). All four seasons
  are centred on midday, minute 120.
- Sleep: you need 80 minutes and you always wake at sunrise. Sleep length is
  the minutes left in your day plus the next day's minutes up to sunrise. Each
  full hour (10 minutes) short is -10 to max energy, stacking as sleep debt
  until a full night clears it. Debt lowers the energy cap, so rings and
  cabin comforts sit on top of it.
- Reaching minute 240 awake forces sleep on the spot, with no cabin comforts.
- Debt of 100 or more is a 12-hour pass-out: you wake at the cabin bed at
  sunrise plus 120 minutes, with the debt reset to 50 and no comforts.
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


def _sleep_cfg(rules: dict | None = None) -> dict:
    raw = time_cfg(rules).get("sleep")
    return raw if isinstance(raw, dict) else {}


def sleep_needed(rules: dict | None = None) -> int:
    return max(0, _int(_sleep_cfg(rules), "needed", 80))


def hour_minutes(rules: dict | None = None) -> int:
    return max(1, _int(_sleep_cfg(rules), "hour_minutes", 10))


def penalty_per_hour(rules: dict | None = None) -> int:
    return max(0, _int(_sleep_cfg(rules), "penalty_per_hour", 10))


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
    """24-hour HH:MM for a game minute (240 minutes is a whole day)."""
    real = int(minute) * real_minutes_per_minute(rules)
    real = max(0, min(real, 24 * 60))
    return f"{real // 60:02d}:{real % 60:02d}"


def player_minute(state: dict, player: str | None, rules: dict | None = None) -> int:
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    try:
        return max(0, min(day_minutes(rules), int(slot["minute"])))
    except (KeyError, TypeError, ValueError):
        return today_daylight(state, rules)[0]


def sleep_debt(state: dict, player: str | None) -> int:
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    try:
        return max(0, int(slot.get("sleep_debt") or 0))
    except (TypeError, ValueError):
        return 0


def is_night_minute(state: dict, minute: int, rules: dict | None = None) -> bool:
    rise, sset = today_daylight(state, rules)
    return int(minute) < rise or int(minute) >= sset


def is_night(state: dict, player: str | None, rules: dict | None = None) -> bool:
    return is_night_minute(state, player_minute(state, player, rules), rules)


def sky_state(state: dict, player: str | None, rules: dict | None = None) -> str:
    return "moon" if is_night(state, player, rules) else "sun"


def comforts_blocked(state: dict, player: str | None) -> bool:
    """Forced sleepers and long pass-outs get no cabin comforts."""
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    return bool(slot.get("forced_sleep") or slot.get("long_passout"))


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
    """Minutes an action takes: its energy (walking: tiles), doubled outdoors at night."""
    spent = max(0, int(energy_spent))
    if spent <= 0:
        return 0
    if verb in MOVE_VERBS:
        from engine import step_energy

        step = max(1, int(step_energy(rules)))
        base = max(1, -(-spent // step))
    else:
        base = spent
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
    """Advance the player's clock. Returns (minutes charged, hit the end of the day)."""
    from engine import player_slot

    minutes = action_minutes(state, player, verb, energy_spent, start_minute, area, rules)
    slot = player_slot(state, player)
    limit = day_minutes(rules)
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
    """What tonight's sleep would be if the player went to bed at their current minute."""
    rules = _rules(rules)
    minute = player_minute(state, player, rules)
    left = max(0, day_minutes(rules) - minute)
    day = int(wake_day) if wake_day is not None else int(state.get("day") or 1) + 1
    sunrise = sunrise_for_day(day, rules, crops)
    slept = left + sunrise
    needed = sleep_needed(rules)
    missed = max(0, needed - slept)
    hours = missed // hour_minutes(rules)
    penalty = hours * penalty_per_hour(rules)
    debt = sleep_debt(state, player)
    full = slept >= needed
    new_debt = 0 if full else debt + penalty
    passout = new_debt >= pass_out_debt(rules)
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
    }


def sleep_preview_text(proj: dict, rules: dict | None = None) -> str:
    if proj.get("passout"):
        hours = pass_out_minutes(rules) // hour_minutes(rules)
        return (
            f"{proj['minutes']} of {proj['needed']} minutes of sleep: sleep debt reaches "
            f"{pass_out_debt(rules)}, so you would pass out for {hours} hours"
        )
    if proj.get("full"):
        if proj.get("debt_before"):
            return f"{proj['minutes']} minutes of sleep: a full night clears your sleep debt"
        return f"{proj['minutes']} minutes of sleep: a full night"
    if proj.get("penalty"):
        return (
            f"{proj['minutes']} of {proj['needed']} minutes of sleep: "
            f"-{proj['penalty']} max energy (sleep debt {proj['debt_after']})"
        )
    return f"{proj['minutes']} of {proj['needed']} minutes of sleep: no penalty (under an hour short)"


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
    minute. state["day"] is already the new day, so its sunrise is the wake time.
    """
    from engine import known_players, display_name, log_append

    rules = _rules(rules)
    players = state.get("players") or {}
    out = {}
    for name in known_players():
        slot = players.get(name)
        if not isinstance(slot, dict):
            continue
        proj = project_sleep(state, name, rules, wake_day=int(state.get("day") or 1))
        slot["sleep_debt"] = int(proj["debt_after"])
        slot["sleep_report"] = {
            "minutes": proj["minutes"],
            "penalty": proj["penalty"],
            "debt": proj["debt_after"],
            "passout": proj["passout"],
            "forced": bool(slot.get("forced_sleep")),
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


def wake_minute(state: dict, player: str, rules: dict | None = None) -> int:
    rise = today_daylight(state, rules)[0]
    slot = ((state or {}).get("players") or {}).get(player or "") or {}
    if slot.get("long_passout"):
        return min(day_minutes(rules), rise + pass_out_minutes(rules))
    return rise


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
        }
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
        "forced_sleep": bool(((state.get("players") or {}).get(who or "") or {}).get("forced_sleep")),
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
            bits.append(f"{display_name(name)} {info['clock']}{' (night)' if info['night'] else ''}")
    lines = [
        "Time: " + ", ".join(bits)
        + f"  ·  sunrise {view['sunrise_clock']}, sunset {view['sunset_clock']}"
    ]
    if view["sleep"]:
        debt = f"  ·  sleep debt {view['debt']}" if view["debt"] else ""
        lines.append(f"Tonight: {view['sleep']['text']}.{debt}")
    return lines
