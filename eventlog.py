"""Structured game event log and its copy-paste export.

The log lives inside the save (state["event_log"]) so it follows the farm
through restarts, slot switches and backups, and a fresh farm starts with an
empty one. Entries are append-only and one compact JSON object per line on
disk (see engine.save_state).

Most entries come from one central hook around engine.do_action: it snapshots
the actor (energy, HP, clock, place, backpack and gear), both backpacks, the
chest, the ground and the gold, runs the action, and records what changed. A
few things the engine decides internally (turn ends, sleep, dawn, collapse,
mine rock drops) call add() explicitly.

Export (format_export) turns entries into plain text. It can strip every
piece of player-written free text, limit to a day range, and apply the same
redactions as the web page's streamer mode (player names and ids become
Player 1 / Player 2 or a nickname). It never prints web tokens, config
values, or file paths.
"""

from __future__ import annotations

import json
import re
from collections import Counter

EVENT_LOG_KEY = "event_log"
DROPPED_KEY = "event_log_dropped"
MAX_EVENTS = 100000

# Verbs that never get an action entry: they read, or log themselves.
UNLOGGED_VERBS = {
    "look", "recipes", "recipe", "cookbook", "sleep", "new", "reset", "end", "pass",
}
VERB_TYPES = {
    "pick": "take", "pickup": "take", "stow": "put", "break": "mine",
    "hit": "strike", "attack": "strike", "walk": "move", "go": "move",
}
MOVE_VERBS = {"move", "go", "walk"}
# Details keys that hold text a player wrote. Strip-notes removes them.
FREE_TEXT_KEYS = ("note", "text")

SECRET_CONFIG_KEYS = ("web_tokens", "notify")


# --- storage -----------------------------------------------------------------

def events(state: dict) -> list:
    """The live list inside the state (created on first use)."""
    log = state.get(EVENT_LOG_KEY)
    if not isinstance(log, list):
        log = []
        state[EVENT_LOG_KEY] = log
    return log


def count(state: dict) -> int:
    log = state.get(EVENT_LOG_KEY)
    return len(log) if isinstance(log, list) else 0


def _next_seq(log: list) -> int:
    if log and isinstance(log[-1], dict):
        try:
            return int(log[-1].get("n") or 0) + 1
        except (TypeError, ValueError):
            pass
    return len(log) + 1


def _append(state: dict, entry: dict) -> None:
    log = events(state)
    log.append({"n": _next_seq(log), **entry})
    over = len(log) - MAX_EVENTS
    if over > 0:
        del log[:over]
        state[DROPPED_KEY] = int(state.get(DROPPED_KEY) or 0) + over


# --- snapshots ---------------------------------------------------------------

def _int(value, default=0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def stack_label(stack) -> str | None:
    if not isinstance(stack, dict) or not stack.get("item"):
        return None
    name = str(stack["item"])
    tier = stack.get("tier")
    return f"{name} ({tier})" if tier else name


def _add_stack(counter: Counter, stack) -> None:
    label = stack_label(stack)
    if label:
        counter[label] += max(0, _int(stack.get("count"), 1))


def _slot_items(slot: dict) -> Counter:
    out: Counter = Counter()
    for stack in (slot.get("pack") or []):
        _add_stack(out, stack)
    for gear in ("clothes", "boots", "hands", "ring"):
        _add_stack(out, slot.get(gear))
    return out


def where_of(slot: dict) -> str:
    area = str(slot.get("area") or "farm")
    row, col = slot.get("row"), slot.get("col")
    if area == "mine" and slot.get("floor"):
        area = f"mine floor {_int(slot.get('floor'))}"
    if row is None or col is None:
        return area
    return f"{area} r{_int(row)}c{_int(col)}"


def _clock(minute, rules) -> str | None:
    if minute is None:
        return None
    try:
        import daytime
        return daytime.format_clock(int(minute), rules)
    except Exception:
        return None


def _player_snap(slot: dict) -> dict:
    return {
        "energy": _int(slot.get("energy")),
        "energy_max": _int(slot.get("energy_max")),
        "hp": _int(slot.get("hp")),
        "minute": slot.get("minute"),
        "loc": where_of(slot),
        "area": str(slot.get("area") or "farm"),
        "items": _slot_items(slot),
    }


def _ground_items(state: dict) -> Counter:
    out: Counter = Counter()
    ground = state.get("ground")
    if isinstance(ground, dict):
        for stacks in ground.values():
            for stack in (stacks or []):
                _add_stack(out, stack)
    return out


def snapshot(state: dict) -> dict:
    players = {}
    for pid, slot in (state.get("players") or {}).items():
        if isinstance(slot, dict):
            players[pid] = _player_snap(slot)
    chest: Counter = Counter()
    for stack in (state.get("chest") or []):
        _add_stack(chest, stack)
    return {
        "day": _int(state.get("day"), 1),
        "gold": _int(state.get("gold")),
        "players": players,
        "chest": chest,
        "ground": _ground_items(state),
    }


def _when(state: dict, day: int | None = None) -> dict:
    """day, season and year for an entry. A day other than today recomputes both."""
    from engine import season_for_day, year_for_day
    today = _int(state.get("day"), 1)
    d = today if day is None else int(day)
    if d == today and state.get("season"):
        season = state.get("season")
    else:
        season = season_for_day(d)
    return {"day": d, "season": season, "year": year_for_day(d)}


# --- recording ---------------------------------------------------------------

def add(
    state: dict,
    etype: str,
    player: str | None = None,
    details: dict | None = None,
    *,
    energy=None,
    hp=None,
    loc: str | None = None,
    minute=None,
    minute_from=None,
    day: int | None = None,
    rules: dict | None = None,
) -> None:
    """Append one entry. Never raises: logging must not break play."""
    try:
        entry = _when(state, day)
        entry["player"] = player
        slot = (state.get("players") or {}).get(player) if player else None
        if isinstance(slot, dict):
            if loc is None:
                loc = where_of(slot)
            if minute is None:
                minute = slot.get("minute")
            if energy is None:
                energy = [_int(slot.get("energy"))] * 2
            if hp is None:
                hp = [_int(slot.get("hp"))] * 2
        clock = _clock(minute, rules)
        if clock:
            entry["clock"] = clock
            before = _clock(minute_from, rules)
            if before and before != clock:
                entry["clock_from"] = before
        if loc:
            entry["loc"] = loc
        if energy is not None:
            entry["energy"] = [int(energy[0]), int(energy[1])]
        if hp is not None:
            entry["hp"] = [int(hp[0]), int(hp[1])]
        entry["type"] = etype
        entry["details"] = {k: v for k, v in (details or {}).items() if v is not None}
        _append(state, entry)
    except Exception:
        return


def _diff_rows(before: Counter, after: Counter, where: str) -> list[dict]:
    rows = []
    for label in sorted(set(before) | set(after)):
        delta = after.get(label, 0) - before.get(label, 0)
        if delta:
            rows.append({"item": label, "qty": delta, "where": where})
    return rows


def action_type(verb: str, area_changed: bool) -> str:
    if verb in MOVE_VERBS:
        return "travel" if area_changed else "move"
    return VERB_TYPES.get(verb, verb)


class ActionRecord:
    """Snapshot taken before an action; finish() records what it did."""

    def __init__(self, state: dict, command: str, actor: str | None, rules: dict | None):
        self.done = False
        self.actor = actor
        self.rules = rules
        self.command = command
        self.snap = None
        self.verb = ""
        try:
            from engine import strip_action_descriptor
            raw = strip_action_descriptor(str(command or "").strip())
            words = raw.split()
            self.verb = words[0].lower() if words else ""
            self.raw = " ".join(words)
            if actor and self.verb and self.verb not in UNLOGGED_VERBS:
                if isinstance((state.get("players") or {}).get(actor), dict):
                    self.snap = snapshot(state)
        except Exception:
            self.snap = None
        if self.snap is None:
            self.done = True

    def finish(self, state: dict, ok: bool, msg: str = "") -> None:
        if self.done:
            return
        self.done = True
        if not ok:
            return
        try:
            self._record(state, msg)
        except Exception:
            return

    def _record(self, state: dict, msg: str) -> None:
        before = self.snap
        actor = self.actor
        after = snapshot(state)
        pb = before["players"].get(actor)
        pa = after["players"].get(actor)
        if not pb or not pa:
            return
        details: dict = {"cmd": self.raw}
        area_changed = pb["area"] != pa["area"]
        if pb["loc"] != pa["loc"]:
            details["from"] = pb["loc"]
        rows: list[dict] = []
        if before["day"] == after["day"]:
            for pid in sorted(set(before["players"]) | set(after["players"])):
                b = before["players"].get(pid)
                a = after["players"].get(pid)
                if not b or not a:
                    continue
                where = "pack" if pid == actor else "partner pack"
                rows.extend(_diff_rows(b["items"], a["items"], where))
            rows.extend(_diff_rows(before["chest"], after["chest"], "chest"))
            rows.extend(_diff_rows(before["ground"], after["ground"], "ground"))
            if before["gold"] != after["gold"]:
                details["gold"] = [before["gold"], after["gold"]]
        if rows:
            details["items"] = rows
        text = " ".join(str(msg or "").split())
        if text:
            details["msg"] = text[:240]
        add(
            state,
            action_type(self.verb, area_changed),
            actor,
            details,
            energy=[pb["energy"], pa["energy"]],
            hp=[pb["hp"], pa["hp"]],
            loc=pa["loc"],
            minute=pa["minute"],
            minute_from=pb["minute"],
            rules=self.rules,
        )


def begin(state: dict, command: str, actor: str | None, rules: dict | None = None) -> ActionRecord:
    return ActionRecord(state, command, actor, rules)


# --- sleep -------------------------------------------------------------------

def pre_sleep(state: dict, rules: dict | None = None) -> dict:
    """Capture each player's state at the moment the day turns, before dawn is built."""
    out: dict = {}
    try:
        import daytime
        from engine import (
            known_players, is_player_in_cabin, player_has_sleeping_bag,
            player_ate_today, player_drank_herbal_tea,
        )
        for name in known_players():
            slot = (state.get("players") or {}).get(name)
            if not isinstance(slot, dict):
                continue
            snap = _player_snap(slot)
            snap["in_cabin"] = bool(is_player_in_cabin(state, name))
            snap["bag"] = bool(player_has_sleeping_bag(state, name, rules))
            snap["long_passout"] = bool(slot.get("long_passout"))
            snap["ate"] = bool(player_ate_today(state, name, rules))
            snap["tea"] = bool(player_drank_herbal_tea(state, name))
            snap["debt"] = daytime.sleep_debt(state, name)
            snap["blocked"] = bool(daytime.comforts_blocked(state, name))
            out[name] = snap
    except Exception:
        return out
    return out


def post_sleep(
    state: dict,
    pre: dict,
    comfort: dict | None,
    homesick: dict | None,
    rules: dict | None = None,
    slept_day: int | None = None,
) -> None:
    """One 'sleep' entry per player, tagged with the day they slept."""
    try:
        comfort = comfort or {}
        homesick = homesick or {}
        for name, p in (pre or {}).items():
            slot = (state.get("players") or {}).get(name)
            if not isinstance(slot, dict):
                continue
            report = slot.get("sleep_report") if isinstance(slot.get("sleep_report"), dict) else {}
            passout = bool(report.get("passout") or p.get("long_passout"))
            if passout:
                kind = "collapse"
            elif p["in_cabin"]:
                kind = "cabin"
            elif p["bag"]:
                kind = "sleeping bag"
            else:
                kind = "passed out outdoors"
            comforts_on = (p["in_cabin"] or passout) and not p["blocked"]
            applied = {
                "fire": bool(comfort.get("fire")) and p["in_cabin"] and comforts_on,
                "fed": bool((comfort.get("fed") or {}).get(name)),
                "tea": bool((comfort.get("tea") or {}).get(name)),
                "together": bool(comfort.get("together")) and p["in_cabin"] and comforts_on,
            }
            details = {
                "kind": kind,
                "slept_at": p["loc"],
                "energy_at_sleep": p["energy"],
                "energy_max_at_sleep": p["energy_max"],
                "hp_at_sleep": p["hp"],
                "clock_at_sleep": _clock(p["minute"], rules),
                "slept_minutes": report.get("minutes"),
                "sleep_penalty": report.get("penalty"),
                "debt_before": p["debt"],
                "debt_after": _int(slot.get("sleep_debt")),
                "comforts": [k for k, v in applied.items() if v],
                "homesick_penalty": _int((homesick.get("penalty") or {}).get(name)) or None,
                "wake_energy": _int(slot.get("energy")),
                "wake_energy_max": _int(slot.get("energy_max")),
                "wake_clock": _clock(slot.get("minute"), rules),
                "wake_at": where_of(slot),
                "season_sync": True if report.get("season_sync") else None,
            }
            add(
                state, "sleep", name, details,
                energy=[p["energy"], _int(slot.get("energy"))],
                hp=[p["hp"], _int(slot.get("hp"))],
                loc=p["loc"], minute=p["minute"],
                day=slept_day, rules=rules,
            )
    except Exception:
        return


# --- dawn --------------------------------------------------------------------

def dawn(state: dict, prior_season: str | None, prior_year: int | None, rules: dict | None = None) -> None:
    """New day: weather (aurora included), moon phase, and a season or year change."""
    try:
        import moon
        day = _int(state.get("day"), 1)
        season = state.get("season")
        weather = state.get("weather")
        phase = moon.moon_phase(day)
        year = _when(state)["year"]
        if prior_season and season != prior_season:
            add(
                state, "season_change", None,
                {
                    "from": prior_season, "to": season,
                    "new_year": True if prior_year and year != prior_year else None,
                    "mine": "re-rolled for the new season",
                    "clocks_synced_to_sunrise": True if any(
                        isinstance(p, dict) and isinstance(p.get("sleep_report"), dict)
                        and p["sleep_report"].get("season_sync")
                        for p in (state.get("players") or {}).values()
                    ) else None,
                },
                rules=rules,
            )
        add(
            state, "new_day", None,
            {
                "weather": weather,
                "aurora_night": True if weather == "aurora" else None,
                "moon": moon.moon_name(phase),
                "new_moon": True if phase == moon.NEW_MOON else None,
                "first_turn": _plain_name(state.get("current_player")),
            },
            rules=rules,
        )
    except Exception:
        return


# --- export ------------------------------------------------------------------

def parse_day_range(text: str | None) -> tuple[int | None, int | None]:
    """'5' -> (5, 5); '5-10'; '-10'; '5-'. Raises ValueError on junk."""
    raw = str(text or "").strip()
    if not raw:
        return None, None
    m = re.fullmatch(r"(\d*)\s*[-:–]\s*(\d*)", raw)
    if m:
        lo = int(m.group(1)) if m.group(1) else None
        hi = int(m.group(2)) if m.group(2) else None
        if lo is None and hi is None:
            return None, None
        if lo is not None and hi is not None and lo > hi:
            lo, hi = hi, lo
        return lo, hi
    if raw.isdigit():
        n = int(raw)
        return n, n
    raise ValueError(f"Day range should look like 5, 5-10, 5- or -10, not {raw!r}.")


def _players_cfg() -> list[dict]:
    from config import players
    return players()


def _alias_for(index: int, nicks: list[str] | None, terms: list[str]) -> str:
    fallback = f"Player {index + 1}"
    nick = ""
    if nicks and index < len(nicks):
        nick = str(nicks[index] or "").strip()[:24]
    if not nick:
        return fallback
    lowered = nick.lower()
    for term in terms:
        t = term.lower()
        if t and t in lowered and lowered != fallback.lower():
            return fallback
    return nick


class Scrubber:
    """Streamer mode, server side: same terms, same aliases, same word-boundary rule."""

    def __init__(self, enabled: bool, nicks: list[str] | None = None):
        self.enabled = bool(enabled)
        self.map: dict[str, str] = {}
        self.regex = None
        if not self.enabled:
            return
        cfg = _players_cfg()
        terms_all = []
        for p in cfg:
            for t in (p.get("name"), p.get("id")):
                t = str(t or "").strip()
                if t:
                    terms_all.append(t)
        found = []
        for i, p in enumerate(cfg):
            alias = _alias_for(i, nicks, terms_all)
            for t in (p.get("name"), p.get("id")):
                t = str(t or "").strip()
                if t:
                    self.map[t.lower()] = alias
                    found.append(t)
        found = sorted(set(found), key=lambda s: (-len(s), s))
        if found:
            self.regex = re.compile(
                r"(?<![\w])(?:" + "|".join(re.escape(t) for t in found) + r")(?![\w])",
                re.IGNORECASE,
            )

    def __call__(self, text: str) -> str:
        if not self.enabled or not self.regex or not text:
            return text
        return self.regex.sub(lambda m: self.map.get(m.group(0).lower(), m.group(0)), text)


_PATH_RE = re.compile(
    r"(?:(?<![\w/])~?(?:/[\w.@+-]+){2,}/?)|(?:\b[A-Za-z]:\\[^\s]*)"
)
_TOKEN_RE = re.compile(r"\b[A-Za-z0-9_-]{32,}\b")


def _secret_values() -> list[str]:
    out: list[str] = []
    try:
        from config import load_config
        cfg = load_config()
    except Exception:
        return out

    def walk(value):
        if isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                walk(v)
        elif isinstance(value, str) and len(value.strip()) >= 6:
            out.append(value.strip())

    for key in SECRET_CONFIG_KEYS:
        walk(cfg.get(key))
    return sorted(set(out), key=lambda s: -len(s))


def sanitize_text(text: str) -> str:
    """Last line of defence: no configured token or notify value, no file path."""
    for secret in _secret_values():
        text = text.replace(secret, "[removed]")
    text = _PATH_RE.sub("[path removed]", text)
    text = _TOKEN_RE.sub("[removed]", text)
    return text


def _plain_name(pid: str | None) -> str:
    if not pid:
        return "Farm"
    from config import display_name
    return display_name(pid)


def _arrow(pair) -> str:
    return f"{pair[0]}\u2192{pair[1]}"


def _items_text(rows) -> str:
    parts = []
    for r in rows or []:
        qty = _int(r.get("qty"))
        sign = "+" if qty > 0 else "\u2212"
        parts.append(f"{r.get('where', 'pack')} {sign}{abs(qty)} {str(r.get('item', '')).replace('_', ' ')}")
    return ", ".join(parts)


def _detail_text(etype: str, d: dict, strip_notes: bool, verbose: bool) -> list[str]:
    bits: list[str] = []
    d = dict(d or {})
    if strip_notes:
        for key in FREE_TEXT_KEYS:
            d.pop(key, None)
    if etype == "sleep":
        bits.append(f"slept: {d.get('kind', '?')}")
        bits.append(
            f"energy at sleep {d.get('energy_at_sleep')}/{d.get('energy_max_at_sleep')}"
            f" ({d.get('clock_at_sleep') or '?'})"
        )
        if d.get("slept_minutes") is not None:
            bits.append(f"slept {d['slept_minutes']} min, penalty {d.get('sleep_penalty') or 0}")
        bits.append(f"sleep debt {d.get('debt_before', 0)}\u2192{d.get('debt_after', 0)}")
        comforts = d.get("comforts") or []
        bits.append("comforts: " + (", ".join(comforts) if comforts else "none"))
        if d.get("homesick_penalty"):
            bits.append(f"homesick -{d['homesick_penalty']}")
        bits.append(
            f"woke with {d.get('wake_energy')}/{d.get('wake_energy_max')} at "
            f"{d.get('wake_clock') or '?'} ({d.get('wake_at', '?')})"
        )
        if d.get("season_sync"):
            bits.append("clock synced to the new season's sunrise")
        return bits
    skip = {"items", "gold", "msg", "cmd", "from"}
    if d.get("cmd") and etype not in {"end_turn", "pass_turn"}:
        bits.append(str(d["cmd"]))
    if d.get("from"):
        bits.append(f"from {d['from']}")
    for key, value in d.items():
        if key in skip or value in (None, "", [], {}):
            continue
        if key in FREE_TEXT_KEYS:
            bits.append(f'{key}: "{value}"')
        elif isinstance(value, bool):
            if value:
                bits.append(key.replace("_", " "))
        elif isinstance(value, (list, tuple)):
            bits.append(f"{key.replace('_', ' ')}: " + ", ".join(str(v) for v in value))
        elif isinstance(value, dict):
            bits.append(f"{key.replace('_', ' ')}: " + ", ".join(f"{k}={v}" for k, v in value.items()))
        else:
            bits.append(f"{key.replace('_', ' ')}: {value}")
    if d.get("items"):
        bits.append("items: " + _items_text(d["items"]))
    if d.get("gold"):
        bits.append(f"gold {_arrow(d['gold'])}")
    if verbose and d.get("msg"):
        bits.append(f"\u201c{d['msg']}\u201d")
    return bits


def format_entry(entry: dict, strip_notes: bool, verbose: bool = False) -> str:
    etype = str(entry.get("type") or "event")
    who = _plain_name(entry.get("player")) if entry.get("player") else ""
    clock = entry.get("clock")
    if clock and entry.get("clock_from"):
        clock = f"{entry['clock_from']}\u2192{clock}"
    head = f"[{clock or '--:--'}]"
    pieces = [head]
    if who:
        pieces.append(who)
    pieces.append(etype.replace("_", " "))
    line = " ".join(pieces)
    extras: list[str] = []
    if entry.get("loc"):
        extras.append(f"at {entry['loc']}")
    extras.extend(_detail_text(etype, entry.get("details") or {}, strip_notes, verbose))
    energy = entry.get("energy")
    if isinstance(energy, list) and len(energy) == 2 and etype != "sleep":
        if energy[0] != energy[1]:
            extras.append(f"energy {_arrow(energy)}")
        else:
            extras.append(f"energy {energy[0]}")
    hp = entry.get("hp")
    if isinstance(hp, list) and len(hp) == 2 and hp[0] != hp[1]:
        extras.append(f"hp {_arrow(hp)}")
    if etype == "sleep":
        # keep the sleep line's own energy wording; skip the generic energy field
        pass
    return line + (" | " + " | ".join(extras) if extras else "")


def select_entries(state: dict, days: str | tuple | None = None) -> list[dict]:
    if isinstance(days, tuple):
        lo, hi = days
    else:
        lo, hi = parse_day_range(days)
    out = []
    for e in (state.get(EVENT_LOG_KEY) or []):
        if not isinstance(e, dict):
            continue
        d = _int(e.get("day"), 0)
        if lo is not None and d < lo:
            continue
        if hi is not None and d > hi:
            continue
        out.append(e)
    return out


def format_export(
    state: dict,
    *,
    strip_notes: bool = False,
    days: str | tuple | None = None,
    streamer: bool = False,
    nicknames: list[str] | None = None,
    verbose: bool = False,
) -> str:
    """Plain-text block of the log. Streamer mode scrubs names; strip_notes drops notes."""
    entries = select_entries(state, days)
    scrub = Scrubber(streamer, nicknames)
    try:
        from config import title
        farm = title()
    except Exception:
        farm = "Lantern Farm"
    lo, hi = (days if isinstance(days, tuple) else parse_day_range(days))
    if lo is None and hi is None:
        span = "all days"
    elif lo is not None and hi is not None:
        span = f"day {lo}" if lo == hi else f"days {lo}-{hi}"
    elif lo is not None:
        span = f"day {lo} on"
    else:
        span = f"up to day {hi}"
    flags = [
        f"{len(entries)} events",
        span,
        "notes stripped" if strip_notes else "notes included",
        "streamer mode on" if streamer else "streamer mode off",
    ]
    lines = [f"{farm} game log", " \u00b7 ".join(flags), ""]
    last_key = None
    for e in entries:
        key = (_int(e.get("day")), e.get("season"), _int(e.get("year")))
        if key != last_key:
            if last_key is not None:
                lines.append("")
            season = str(key[1] or "").capitalize()
            lines.append(f"== Day {key[0]} \u00b7 {season}, year {key[2]} ==")
            last_key = key
        lines.append(format_entry(e, strip_notes, verbose))
    if not entries:
        lines.append("(no events recorded)")
    text = "\n".join(lines).rstrip() + "\n"
    text = scrub(text)
    return sanitize_text(text)
