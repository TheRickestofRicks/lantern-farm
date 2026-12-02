"""The moon cycle: five days, one phase per day, derived from the absolute day.

New moon, waxing, full moon, waning, dark crescent. With 15-day seasons that is
three full cycles a season. Nothing is stored; the phase is a pure function of
the day number, so every save and every player agrees on it.
"""

from __future__ import annotations

NEW_MOON = "new_moon"
WAXING = "waxing"
FULL_MOON = "full_moon"
WANING = "waning"
DARK_CRESCENT = "dark_crescent"

MOON_PHASES = (NEW_MOON, WAXING, FULL_MOON, WANING, DARK_CRESCENT)
MOON_NAMES = {
    NEW_MOON: "new moon",
    WAXING: "waxing moon",
    FULL_MOON: "full moon",
    WANING: "waning moon",
    DARK_CRESCENT: "dark crescent",
}
CYCLE_DAYS = len(MOON_PHASES)


def moon_phase(day: int | None) -> str:
    """Phase id for an absolute day number. Day 1 is a new moon."""
    try:
        n = int(day)
    except (TypeError, ValueError):
        n = 1
    return MOON_PHASES[(max(1, n) - 1) % CYCLE_DAYS]


def moon_name(phase: str | None) -> str:
    return MOON_NAMES.get(str(phase or ""), str(phase or "").replace("_", " "))


def moon_info(day: int | None) -> dict:
    """{phase, name, night, cycle_days} for the web UI and look output."""
    try:
        n = max(1, int(day))
    except (TypeError, ValueError):
        n = 1
    phase = moon_phase(n)
    return {
        "phase": phase,
        "name": moon_name(phase),
        "night": ((n - 1) % CYCLE_DAYS) + 1,
        "cycle_days": CYCLE_DAYS,
    }


def is_new_moon(state: dict | None) -> bool:
    return moon_phase((state or {}).get("day") or 1) == NEW_MOON
