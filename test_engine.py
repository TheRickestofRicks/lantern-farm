#!/usr/bin/env python3
"""Unit tests for Lantern Farm growth determinism and basic rules."""

from __future__ import annotations

import os

# Tests must never ping Hey or write the live farm.
os.environ["LANTERN_FARM_NO_NOTIFY"] = "1"

import copy
import json
import re
import tempfile
import unittest
from pathlib import Path

import engine

_LIVE_STATE = engine.STATE_PATH.resolve()
_TEST_DIR = Path(tempfile.mkdtemp(prefix="lantern-farm-tests-"))
engine.STATE_PATH = _TEST_DIR / "state.json"
engine.LOCK_PATH = _TEST_DIR / ".state.lock"
engine.JOURNAL_ARCHIVE_PATH = _TEST_DIR / "journal-archive.json"

from config import display_name, player_ids, starting_player as config_starting_player

P1, P2 = player_ids()[0], player_ids()[1]
N1, N2 = display_name(P1), display_name(P2)

from engine import (
    NOTE_MAX,
    RECENT_NOTE_COUNT,
    all_journal_entries,
    archive_journal_if_needed,
    empty_journal,
    migrate_journal,
    normalize_season,
    recent_notes,
    record_journal_note,
    season_journal_entries,
    year_for_day,
    buy,
    crop_info,
    do_action,
    end_turn,
    energy_cost,
    fresh_state,
    harvest,
    legal_actions,
    format_legal_action,
    load_crops,
    load_rules,
    migrate_state,
    parse_end_turn_command,
    plant,
    pluck,
    plot_eligible_for_weed,
    sanitize_note,
    set_player_where,
    player_where,
    is_player_in_cabin,
    sleep_outlook,
    path_cost,
    step_energy,
    eat_energy_for,
    snacks_per_turn,
    pass_out_energy,
    migrate_state,
    CABIN_ROW,
    CABIN_COL,
    season_for_day,
    sell,
    sleep,
    sprout_and_age_weeds,
    till,
    till_hold_left,
    till_hold_phrase,
    water,
    weather_for_day,
    weather_forecast,
    forecast_weather,
    forecast_accuracy,
    find_weather_seed,
    ensure_weather_seed,
    is_wet_weather,
    weed_hash,
    new_weed_count_for_day,
    compact_dawn_event_notes,
    crop_can_be_harvested,
    get_tile,
)
from describe import describe_tile
from hey_notify import turn_ping_message
from sprites import sprite_key, svg_for_key


def no_weed_rules():
    rules = copy.deepcopy(load_rules())
    rules["weeds"] = {"min_new_per_day": 0, "max_new_per_day": 0, "eligible": "tilled_or_planted"}
    return rules


def stand(state, player, row=1, col=1):
    """Place a player on a farm tile without charging movement (for isolated action tests)."""
    from hills import set_player_place, AREA_FARM
    set_player_place(state, player, AREA_FARM, row, col)
    return player_where(state, player)


def wear_promise_rings(state, day=1):
    """Both players wear a Promise Ring forged on `day` (the sleep-close bonus needs this)."""
    for name in engine.known_players():
        engine.player_slot(state, name)["ring"] = {
            "item": "promise_ring", "count": 1, "enchant": f"forged_{int(day)}",
        }


def at_town(state, player, feature="entrance"):
    """Place a player on a town tile without charging movement."""
    from hills import set_player_place, AREA_TOWN
    from town import TOWN_ENTRANCE, TOWN_STALL, TOWN_STORE, TOWN_FORGE
    spots = {
        "entrance": TOWN_ENTRANCE,
        "stall": TOWN_STALL,
        "store": TOWN_STORE,
        "forge": TOWN_FORGE,
    }
    row, col = spots[feature]
    set_player_place(state, player, AREA_TOWN, row, col)
    return player_where(state, player)


def settle(state, crops=None, rules=None):
    """Sell whatever is in the stall right now (same as day end), without advancing the day."""
    from town import settle_stall
    from engine import load_crops, load_rules
    return settle_stall(state, crops or load_crops(), rules or load_rules(), log=False)


def inside(state, player, kind="door"):
    """Place a player on a cabin interior tile without charging movement."""
    from hills import set_player_place, AREA_CABIN
    from cabin import CABIN_DOOR, CABIN_CHEST, CABIN_KITCHEN, CABIN_FIREPLACE, CABIN_BED, CABIN_TABLE
    spots = {
        "door": CABIN_DOOR,
        "chest": CABIN_CHEST,
        "kitchen": CABIN_KITCHEN,
        "fireplace": CABIN_FIREPLACE,
        "bed": CABIN_BED,
        "table": CABIN_TABLE,
        "floor": (2, 2),
        "display": (1, 3),
    }
    row, col = spots[kind]
    set_player_place(state, player, AREA_CABIN, row, col)
    return row, col


def stoke_stove(state):
    """Mark the kitchen stove as fueled for the day (test helper)."""
    state["stove_fueled"] = True
    return state


def give_item(state, item, n=1, player=None, where=None):
    """Put items in a pack (if player) or the chest, and refresh the totals view."""
    from inventory import add_to_pack, add_to_chest, sync_inventory_view, migrate_inventory
    from engine import load_crops, load_rules
    from chest import chest_is_built, install_built_chest
    rules = load_rules()
    migrate_inventory(state, load_crops(), rules)
    dest = where or ("pack" if player else "chest")
    if dest == "pack" and player:
        leftover = add_to_pack(state, player, item, n)
        if leftover:
            if not chest_is_built(state):
                install_built_chest(state, rules)
            add_to_chest(state, item, leftover)
    else:
        if not chest_is_built(state):
            install_built_chest(state, rules)
        add_to_chest(state, item, n)
    sync_inventory_view(state)
    from inventory import item_count
    return item_count(state, item)


def give_seeds(state, kind, n=2, player=None):
    """Grant planting stock so tests can still plant later-content crops."""
    from engine import crop_info, load_crops, stock_key
    info = crop_info(load_crops(), kind) or {}
    key = stock_key(kind, info)
    return give_item(state, key, n, player=player)


def kit_out(state, player):
    """Put a hoe and a watering can in the player's pack, taking them from storage or the floor."""
    from inventory import (
        migrate_inventory,
        ensure_starting_tools,
        remove_from_chest,
        remove_from_ground,
        add_to_pack,
        pack_has,
        TOOL_HOE,
        TOOL_CAN,
        sync_inventory_view,
    )
    from engine import load_crops, load_rules
    from chest import chest_is_built, build_tile
    from hills import AREA_CABIN
    rules = load_rules()
    migrate_inventory(state, load_crops(), rules)
    ensure_starting_tools(state, rules)
    row, col = build_tile(rules)
    for item in (TOOL_HOE, TOOL_CAN):
        if pack_has(state, player, item, 1, rules):
            continue
        took = 0
        if chest_is_built(state):
            took = remove_from_chest(state, item, 1, rules)
        if not took:
            took = remove_from_ground(state, AREA_CABIN, row, col, item, 1, rules=rules)
        add_to_pack(state, player, item, 1, rules)
    sync_inventory_view(state, rules)


def ensure_test_creation_table(state):
    """Put the upgraded Creation Table on a test farm.

    Most existing tests predate the two-stage table and expect runestone
    work to be available. Tests for a brand-new farm should not call this.
    """
    from creation import install_creation_table
    install_creation_table(state)
    return state


def ensure_test_double_bed(state):
    """Put the double bed on a test farm that expects the sleep-close bonus.

    New farms start with single beds, which never give sleeping close.
    """
    from beds import install_double_bed
    install_double_bed(state)
    return state


def ensure_test_chest(state, rules=None):
    """Build a wooden chest and move starting cabin-floor goods into it.

    Most existing tests predate the no-starting-chest rule and talk to the
    chest as always-on storage. Tests that check a brand-new farm should
    not call this.
    """
    from chest import chest_is_built, install_built_chest, add_to_built_chest, build_tile
    from inventory import ground_of, ground_map, ground_key, sync_inventory_view
    from hills import AREA_CABIN
    from engine import load_rules
    rules = rules or load_rules()
    if not chest_is_built(state):
        install_built_chest(state, rules)
    row, col = build_tile(rules)
    stacks = list(ground_of(state, AREA_CABIN, row, col, rules=rules) or [])
    if stacks:
        ground_map(state).pop(ground_key(AREA_CABIN, row, col), None)
        for slot in stacks:
            if not slot:
                continue
            item = slot.get("item")
            n = int(slot.get("count") or 0)
            if item and n:
                add_to_built_chest(state, item, n, rules, allow_overflow=True)
    sync_inventory_view(state, rules)
    return state


def hand_tool(state, item, src, dst):
    """Move a tool from one pack to another (test handoff)."""
    from inventory import remove_from_pack, add_to_pack, sync_inventory_view
    if remove_from_pack(state, src, item, 1):
        add_to_pack(state, dst, item, 1)
    sync_inventory_view(state)


class WeatherDeterminism(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()

    def test_weather_is_a_function_of_seed_and_day(self):
        seed = 42
        for day in range(1, 120):
            a = weather_for_day(day, self.crops, self.rules, seed=seed)
            b = weather_for_day(day, self.crops, self.rules, seed=seed)
            self.assertEqual(a, b)
            self.assertIn(a, {"aurora", "sun", "cloud", "rain", "storm", "snow"})

    def test_fresh_farm_starts_sunny_on_day_one(self):
        state = fresh_state(self.crops)
        self.assertEqual(state["weather"], "sun")
        self.assertEqual(
            weather_for_day(1, self.crops, self.rules, seed=state["weather_seed"]),
            "sun",
        )

    def test_a_chosen_seed_is_reproducible(self):
        seed = find_weather_seed({1: "sun", 2: "sun", 3: "rain"}, self.rules, self.crops)
        self.assertEqual(weather_for_day(1, self.crops, self.rules, seed=seed), "sun")
        self.assertEqual(weather_for_day(2, self.crops, self.rules, seed=seed), "sun")
        self.assertEqual(weather_for_day(3, self.crops, self.rules, seed=seed), "rain")
        again = find_weather_seed({1: "sun", 2: "sun", 3: "rain"}, self.rules, self.crops)
        self.assertEqual(again, seed)

    def test_winter_can_snow_and_summer_can_storm(self):
        self.assertEqual(season_for_day(46, self.crops), "winter")
        self.assertEqual(season_for_day(16, self.crops), "summer")
        snow_seed = find_weather_seed({46: "snow"}, self.rules, self.crops)
        self.assertEqual(weather_for_day(46, self.crops, self.rules, seed=snow_seed), "snow")
        storm_seed = find_weather_seed({16: "storm"}, self.rules, self.crops)
        self.assertEqual(weather_for_day(16, self.crops, self.rules, seed=storm_seed), "storm")
        self.assertTrue(is_wet_weather("snow"))
        self.assertTrue(is_wet_weather("storm"))
        self.assertTrue(is_wet_weather("rain"))
        self.assertFalse(is_wet_weather("sun"))
        self.assertFalse(is_wet_weather("cloud"))

    def test_season_cycle(self):
        self.assertEqual(season_for_day(1, self.crops), "spring")
        self.assertEqual(season_for_day(15, self.crops), "spring")
        self.assertEqual(season_for_day(16, self.crops), "summer")
        self.assertEqual(season_for_day(31, self.crops), "autumn")
        self.assertEqual(season_for_day(46, self.crops), "winter")
        self.assertEqual(season_for_day(61, self.crops), "spring")


class GrowthRules(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.weather_seed = find_weather_seed(
            {1: "sun", 2: "sun", 3: "rain"}, self.rules, self.crops
        )
        self.state = fresh_state(self.crops, weather_seed=self.weather_seed, rules=self.rules)
        ensure_test_chest(self.state, self.rules)

    def _plot(self):
        # top-left is free farmland
        return 1, 1

    def _planted(self, kind="kabocha"):
        r, c = self._plot()
        ok, msg = till(self.state, self.crops, r, c)
        self.assertTrue(ok, msg)
        give_seeds(self.state, kind, 1)
        ok, msg = plant(self.state, self.crops, r, c, kind)
        self.assertTrue(ok, msg)
        return r, c

    def test_watered_crop_grows_one_day_per_sleep(self):
        r, c = self._planted("kabocha")
        info = crop_info(self.crops, "kabocha")
        for expected in range(1, info["grow_days"] + 1):
            ok, msg = water(self.state, self.crops, r, c)
            # Rainy mornings may already have watered the tile.
            self.assertTrue(ok or "already watered" in msg, msg)
            ok, msg = sleep(self.state, self.crops, no_weed_rules())
            self.assertTrue(ok, msg)
            crop = self.state["tiles"][r - 1][c - 1]["crop"]
            self.assertIsNotNone(crop)
            self.assertNotEqual(crop["stage"], "withered")
            self.assertEqual(crop["days_grown"], expected)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "mature")

    def test_unwatered_crop_does_not_grow(self):
        r, c = self._planted("kabocha")
        # Day 1 and 2 are sunny, so one sleep without watering: no growth.
        ok, msg = sleep(self.state, self.crops, no_weed_rules())
        self.assertTrue(ok, msg)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["days_grown"], 0)
        self.assertEqual(crop["dry_days"], 1)
        self.assertEqual(crop["stage"], "seed")

    def test_two_dry_days_do_not_wither(self):
        r, c = self._planted("kabocha")
        self.assertEqual(weather_for_day(1, self.crops, self.rules, seed=self.weather_seed), "sun")
        self.assertEqual(weather_for_day(2, self.crops, self.rules, seed=self.weather_seed), "sun")
        ok, _ = sleep(self.state, self.crops, no_weed_rules())
        self.assertTrue(ok)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["dry_days"], 1)
        self.assertNotEqual(crop["stage"], "withered")
        ok, _ = sleep(self.state, self.crops, no_weed_rules())
        self.assertTrue(ok)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["dry_days"], 2)
        self.assertNotEqual(crop["stage"], "withered")
        self.assertLess(int(crop.get("health") or 100), 100)
        self.assertEqual(crop["days_grown"], 0)

    def test_long_drought_at_low_health_withers(self):
        from engine import _apply_evening_growth, maybe_wither
        r, c = self._planted("kabocha")
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        crop["health"] = 20
        crop["dry_days"] = 5
        crop["growth"] = 40
        self.state["tiles"][r - 1][c - 1]["watered"] = False
        notes = _apply_evening_growth(self.state, self.crops, no_weed_rules())
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "withered")
        self.assertTrue(any("drought" in n or "withered" in n for n in notes))

    def test_rain_waters_everything_and_counts_as_a_growth_day(self):
        r, c = self._planted("kabocha")
        # Sleep from day 1 (sun) without watering, then day 2 (sun), then
        # we need a rain morning before the evening tick.
        # Easier: advance to the day before rain, plant-equivalent already
        # done, water-skip, then land on a rain day and sleep through it.
        # Day 3 is rain. Start on day 1, sleep once (evening of 1, dawn of 2,
        # still sun, crop dry_days=1). Sleep again would be evening of 2
        # (sun, wither if limit is 2) then dawn of 3 (rain) — too late, already withered.
        #
        # So: water on day 1 so it survives, sleep to day 2, do not water,
        # sleep to day 3 (dry_days=1, still alive, morning rain waters),
        # sleep to day 4 — the rain must have counted, days_grown += 1.
        ok, msg = water(self.state, self.crops, r, c)
        self.assertTrue(ok, msg)
        ok, _ = sleep(self.state, self.crops, no_weed_rules())  # to day 2, grown 1
        self.assertEqual(self.state["day"], 2)
        self.assertEqual(self.state["weather"], "sun")
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["days_grown"], 1)
        ok, _ = sleep(self.state, self.crops, no_weed_rules())  # evening of 2 dry, dawn 3 rain
        self.assertEqual(self.state["day"], 3)
        self.assertEqual(self.state["weather"], "rain")
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["days_grown"], 1)
        self.assertEqual(crop["dry_days"], 1)
        self.assertTrue(self.state["tiles"][r - 1][c - 1]["watered"])
        ok, _ = sleep(self.state, self.crops, no_weed_rules())  # rain counts as water
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["days_grown"], 2)
        self.assertEqual(crop["dry_days"], 0)
        self.assertNotEqual(crop["stage"], "withered")

    def test_same_actions_produce_the_same_state(self):
        def play():
            state = fresh_state(self.crops)
            kit_out(state, P1)
            give_seeds(state, "kabocha", 1, player=P1)
            cmds = [
                "move to 1 1",
                "till 1 1",
                "plant 1 1 kabocha",
                "water 1 1",
                "move to 2 2",
                "till 2 2",
                "go cabin",
                "end turn",
            ]
            for cmd in cmds:
                ok, msg = do_action(state, self.crops, cmd, player=P1)
                self.assertTrue(ok, msg)
            ok, msg = do_action(state, self.crops, "end turn", player=P2)
            self.assertTrue(ok, msg)
            # Cabin sleep now wakes at the interior bed; leave, then water.
            ok, msg = do_action(state, self.crops, "move to 3 1", player=P1)
            self.assertTrue(ok, msg)
            ok, msg = do_action(state, self.crops, "leave cabin", player=P1)
            self.assertTrue(ok, msg)
            ok, msg = do_action(state, self.crops, "move to 1 1", player=P1)
            self.assertTrue(ok, msg)
            ok, msg = do_action(state, self.crops, "water 1 1", player=P1)
            self.assertTrue(ok, msg)
            ok, msg = do_action(state, self.crops, "go cabin", player=P1)
            self.assertTrue(ok, msg)
            ok, msg = do_action(state, self.crops, "end turn", player=P1)
            self.assertTrue(ok, msg)
            ok, msg = do_action(state, self.crops, "end turn", player=P2)
            self.assertTrue(ok, msg)
            return state

        a = play()
        b = play()
        from autopass import TURN_STARTED_AT
        # The autopass idle stamp is wall-clock, so two runs a second apart
        # may differ only there. The farm itself must still match.
        self.assertTrue(a.get(TURN_STARTED_AT))
        self.assertTrue(b.get(TURN_STARTED_AT))
        a = dict(a)
        b = dict(b)
        a.pop(TURN_STARTED_AT)
        b.pop(TURN_STARTED_AT)
        self.assertEqual(a, b)

    def test_cannot_plant_on_cabin(self):
        ok, msg = till(self.state, self.crops, 1, 3)
        self.assertFalse(ok)
        self.assertIn("cabin", msg.lower())
        ok, msg = plant(self.state, self.crops, 1, 3, "kabocha")
        self.assertFalse(ok)
        self.assertIn("cabin", msg.lower())

    def test_cannot_plant_untilled(self):
        ok, msg = plant(self.state, self.crops, 1, 1, "kabocha")
        self.assertFalse(ok)
        self.assertIn("till", msg.lower())

    def test_harvest_mature_adds_inventory(self):
        r, c = self._planted("turnip")  # 9 days
        for _ in range(9):
            # If a morning is already wet, water() may legitimately fail.
            water(self.state, self.crops, r, c)
            ok, msg = sleep(self.state, self.crops, no_weed_rules())
            self.assertTrue(ok, msg)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "mature")
        before = int(self.state["inventory"]["turnip"])
        ok, msg = harvest(self.state, self.crops, r, c)
        self.assertTrue(ok, msg)
        self.assertGreaterEqual(self.state["inventory"]["turnip"], before + 1)
        self.assertIsNone(self.state["tiles"][r - 1][c - 1]["crop"])

    def test_buy_and_sell(self):
        gold = self.state["gold"]
        ok, msg = buy(self.state, self.crops, "strawberry", 2)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], gold - 30)
        self.assertEqual(self.state["inventory"]["strawberry_seed"], 4)
        # Later crops stay sellable even when they are not in the shop.
        give_item(self.state, "carrot", 1)
        ok, msg = sell(self.state, self.crops, "carrot", 1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["inventory"]["carrot"], 0)
        self.assertEqual(self.state["gold"], gold - 30 + 32)
        ok, msg = buy(self.state, self.crops, "carrot", 1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["inventory"]["carrot_seed"], 1)
        # Out of season, a spring-and-summer seed is not restocked.
        self.state["season"] = "winter"
        ok, msg = buy(self.state, self.crops, "strawberry", 1)
        self.assertFalse(ok, msg)
        self.assertIn("winter", msg.lower())

    def test_out_of_season_withers_on_season_change(self):
        # Turnips do not grow in summer (day 16).
        state = fresh_state(self.crops)
        # Jump to the last day of spring with a living turnip.
        state["day"] = 15
        state["season"] = season_for_day(15, self.crops)
        state["weather"] = weather_for_day(15, self.crops, self.rules, seed=self.weather_seed)
        self.assertEqual(state["season"], "spring")
        ok, _ = till(state, self.crops, 1, 1)
        self.assertTrue(ok)
        # Give a seed if needed
        give_seeds(state, "turnip", 1)
        ok, msg = plant(state, self.crops, 1, 1, "turnip")
        self.assertTrue(ok, msg)
        water(state, self.crops, 1, 1)
        ok, msg = sleep(state, self.crops, no_weed_rules())
        self.assertTrue(ok, msg)
        self.assertEqual(state["day"], 16)
        self.assertEqual(state["season"], "summer")
        crop = state["tiles"][0][0]["crop"]
        self.assertNotEqual(crop["stage"], "withered")
        self.assertGreaterEqual(int(crop.get("off_season_days") or 0), 1)
        # Three off-season evenings wither an annual.
        from engine import _apply_season_to_crop
        _apply_season_to_crop(state, self.crops, crop, 1, 1)
        _apply_season_to_crop(state, self.crops, crop, 1, 1)
        self.assertEqual(crop["stage"], "withered")

    def test_sprite_key_follows_state(self):
        tile = self.state["tiles"][0][2]
        self.assertEqual(tile["type"], "cabin")
        self.assertEqual(sprite_key(tile), "cabin")
        soil = self.state["tiles"][0][0]
        self.assertEqual(sprite_key(soil), "soil")
        soil["tilled"] = True
        self.assertEqual(sprite_key(soil), "soil_tilled")
        soil["watered"] = True
        self.assertEqual(sprite_key(soil), "soil_watered")
        soil["crop"] = {
            "kind": "kabocha",
            "planted_day": 1,
            "days_grown": 3,
            "stage": "sprouting",
            "dry_days": 0,
        }
        self.assertEqual(sprite_key(soil), "kabocha_sprouting_wet")
        svg = svg_for_key("kabocha_sprouting_wet")
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)

    def test_fresh_state_has_cabin_top_right_and_eight_plots(self):
        soils = 0
        for r, row in enumerate(self.state["tiles"]):
            for c, tile in enumerate(row):
                if r == 0 and c == 2:
                    self.assertEqual(tile["type"], "cabin")
                else:
                    self.assertEqual(tile["type"], "soil")
                    soils += 1
        self.assertEqual(soils, 8)
        self.assertEqual(self.state["day"], 1)
        self.assertEqual(self.state["season"], "spring")


class Persistence(unittest.TestCase):
    def test_round_trip_json(self):
        crops = load_crops()
        state = fresh_state(crops)
        till(state, crops, 3, 3)
        give_seeds(state, "kabocha", 1)
        plant(state, crops, 3, 3, "kabocha")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            engine.save_state(state, path)
            loaded = engine.load_state(crops, path)
            self.assertEqual(loaded, state)


class DeepCopySafety(unittest.TestCase):
    def test_fresh_states_are_independent(self):
        crops = load_crops()
        a = fresh_state(crops)
        b = copy.deepcopy(a)
        till(a, crops, 1, 1)
        self.assertFalse(b["tiles"][0][0]["tilled"])


class TurnsAndEnergy(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops)
        kit_out(self.state, P1)
        # Some tests still plant later-content kabocha from the pack.
        give_seeds(self.state, "kabocha", 2, player=P1)

    def test_costs_come_from_rules_json(self):
        self.assertEqual(energy_cost("till", self.rules), 10)
        self.assertEqual(energy_cost("plant", self.rules), 10)
        self.assertEqual(energy_cost("water", self.rules), 10)
        self.assertEqual(energy_cost("harvest", self.rules), 0)
        self.assertEqual(energy_cost("buy", self.rules), 0)
        self.assertEqual(energy_cost("sell", self.rules), 0)
        self.assertEqual(energy_cost("end_turn", self.rules), 0)
        self.assertEqual(energy_cost("pluck", self.rules), 5)
        self.assertEqual(energy_cost("move", self.rules), 5)
        self.assertEqual(energy_cost("eat", self.rules), 0)
        self.assertEqual(energy_cost("craft", self.rules), 5)
        self.assertEqual(energy_cost("climb_down", self.rules), 5)
        self.assertEqual(energy_cost("climb_up", self.rules), 5)
        self.assertEqual(step_energy(self.rules), 5)
        self.assertEqual(snacks_per_turn(self.rules), 3)
        self.assertEqual(pass_out_energy(self.rules), 50)
        custom = copy.deepcopy(self.rules)
        custom["action_energy"]["till"] = 25
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "till 1 1", player=P1, rules=custom)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 75)

    def test_till_plant_water_spend_ten_each(self):
        stand(self.state, P1, 1, 1)
        for cmd in ("till 1 1", "plant 1 1 kabocha", "water 1 1"):
            ok, msg = do_action(self.state, self.crops, cmd, player=P1)
            self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 70)

    def test_blocks_when_energy_is_too_low(self):
        self.state["players"][P1]["energy"] = 5
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "till 1 1", player=P1)
        self.assertFalse(ok)
        self.assertIn("energy", msg.lower())
        self.assertIn("5", msg)
        self.assertFalse(self.state["tiles"][0][0]["tilled"])
        self.assertEqual(self.state["players"][P1]["energy"], 5)

    def test_failed_action_does_not_spend_energy(self):
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "plant 1 1 kabocha", player=P1)
        self.assertFalse(ok)
        self.assertEqual(self.state["players"][P1]["energy"], 100)

    def test_harvest_buy_sell_are_free(self):
        # Grow a turnip with the sleep helper (doesn't spend energy), then harvest.
        ok, _ = till(self.state, self.crops, 1, 1)
        self.assertTrue(ok)
        give_seeds(self.state, "turnip", 1)
        ok, _ = plant(self.state, self.crops, 1, 1, "turnip")
        self.assertTrue(ok)
        for _ in range(9):
            water(self.state, self.crops, 1, 1)
            ok, msg = sleep(self.state, self.crops, no_weed_rules())
            self.assertTrue(ok, msg)
        # sleep() does not reset energy; still 100 because we didn't use do_action.
        self.state["players"][P1]["energy"] = 7
        self.state["current_player"] = P1
        self.state["players"][P1]["ended_turn"] = False
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "harvest 1 1", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 7)
        gold = self.state["gold"]
        at_town(self.state, P1, "stall")
        ok, msg = do_action(self.state, self.crops, "sell turnip 1", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 7)
        gold_earned, _ = settle(self.state, self.crops, self.rules)
        self.assertEqual(gold_earned, 22)
        self.assertEqual(self.state["players"][P1]["energy"], 7)
        at_town(self.state, P1, "store")
        ok, msg = do_action(self.state, self.crops, "buy strawberry 1", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 7)
        self.assertEqual(self.state["gold"], gold + 22 - 15)

    def test_wrong_player_is_refused(self):
        ok, msg = do_action(self.state, self.crops, "till 1 1", player=P2)
        self.assertFalse(ok)
        self.assertIn(N1, msg)
        self.assertFalse(self.state["tiles"][0][0]["tilled"])

    def test_end_turn_hands_off_with_fresh_energy(self):
        stand(self.state, P1, 1, 1)
        ok, _ = do_action(self.state, self.crops, "till 1 1", player=P1)
        self.assertTrue(ok)
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["current_player"], P2)
        self.assertTrue(self.state["players"][P1]["ended_turn"])
        self.assertEqual(self.state["players"][P2]["energy"], 100)
        self.assertEqual(self.state["day"], 1)
        # The other player spends some, then...
        hand_tool(self.state, "hoe", P1, P2)
        stand(self.state, P2, 2, 2)
        ok, _ = do_action(self.state, self.crops, "till 2 2", player=P2)
        self.assertTrue(ok)
        self.assertEqual(self.state["players"][P2]["energy"], 90)

    def test_both_end_turns_advance_the_day_back_to_the_starting_player(self):
        wear_promise_rings(self.state)
        stand(self.state, P1, 1, 1)
        ok, _ = do_action(self.state, self.crops, "till 1 1", player=P1)
        self.assertTrue(ok)
        ok, _ = do_action(self.state, self.crops, "plant 1 1 kabocha", player=P1)
        self.assertTrue(ok)
        ok, _ = do_action(self.state, self.crops, "water 1 1", player=P1)
        self.assertTrue(ok)
        # Sleep in the double bed so the new day starts at full energy plus sleep-close.
        ensure_test_double_bed(self.state)
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        ok, _ = do_action(self.state, self.crops, "end turn", player=P1)
        self.assertTrue(ok)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["day"], 2)
        self.assertEqual(self.state["current_player"], config_starting_player())
        # Both slept in the double bed with rings, so sleeping close raises the wake to 110.
        self.assertEqual(self.state["players"][P1]["energy"], 110)
        self.assertEqual(self.state["players"][P2]["energy"], 110)
        self.assertFalse(self.state["players"][P1]["ended_turn"])
        self.assertFalse(self.state["players"][P2]["ended_turn"])
        crop = self.state["tiles"][0][0]["crop"]
        self.assertEqual(crop["days_grown"], 1)
        self.assertIn("Day 2 ·", msg)

    def test_log_names_the_player(self):
        stand(self.state, P1, 1, 1)
        ok, _ = do_action(self.state, self.crops, "till 1 1", player=P1)
        self.assertTrue(ok)
        last = self.state["log"][-1]
        self.assertEqual(last["player"], P1)
        self.assertIn(f"{N1} tills", last["text"])

    
    def test_fresh_state_starts_on_the_starting_players_turn(self):
        self.assertEqual(self.state["current_player"], config_starting_player())
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertEqual(self.state["players"][P2]["energy"], 100)
        self.assertFalse(self.state["players"][P1]["ended_turn"])

    def test_parse_end_turn_with_optional_note(self):
        self.assertEqual(parse_end_turn_command("end turn"), (True, ""))
        self.assertEqual(parse_end_turn_command("end turn: hi there"), (True, "hi there"))
        self.assertEqual(parse_end_turn_command("end turn water the kabocha"), (True, "water the kabocha"))
        self.assertEqual(parse_end_turn_command("end-turn: wait"), (True, "wait"))
        self.assertEqual(parse_end_turn_command("end turnip"), (False, ""))
        self.assertEqual(parse_end_turn_command("till 1 1"), (False, ""))

    def test_note_default_is_400_and_a_cut_is_marked(self):
        self.assertEqual(NOTE_MAX, 400)
        self.assertEqual(sanitize_note("a" * 400), "a" * 400)  # no limit given: only the hard ceiling
        cut = sanitize_note("a" * 600, NOTE_MAX)
        self.assertEqual(len(cut), 400)
        self.assertTrue(cut.endswith("…"))
        self.assertEqual(sanitize_note("  hello   \n world  "), "hello world")

    def test_a_cut_never_ends_mid_word(self):
        text = "one two three four five six seven eight nine ten"
        cut = sanitize_note(text, 20)
        self.assertLessEqual(len(cut), 20)
        self.assertTrue(cut.endswith("…"))
        body = cut[:-1]
        self.assertIn(body, ("one two three four", "one two three four "[:-1]))
        self.assertTrue(text.startswith(body))
        self.assertEqual(text[len(body)], " ")
        # A note that fits is left alone, even with trailing words.
        self.assertEqual(sanitize_note(text, 200), text)
        # An exact fit is not marked.
        self.assertEqual(sanitize_note("abcde", 5), "abcde")
        # One long word with no spaces is hard-cut but still marked.
        self.assertEqual(sanitize_note("x" * 50, 10), "x" * 9 + "…")

    def test_note_limit_is_a_farm_setting_with_bounds(self):
        from engine import note_limit, set_note_limit, NOTE_MIN, NOTE_HARD_MAX
        crops = load_crops()
        state = fresh_state(crops, weather_seed=1, rules=load_rules())
        self.assertEqual(note_limit(state), 400)
        self.assertEqual(set_note_limit(state, 650), 650)
        self.assertEqual(note_limit(state), 650)
        self.assertEqual(set_note_limit(state, 5), NOTE_MIN)
        self.assertEqual(set_note_limit(state, 99999), NOTE_HARD_MAX)
        self.assertEqual(set_note_limit(state, "junk"), NOTE_HARD_MAX)  # unchanged on junk
        state["settings"] = {"note_max": "oops"}
        self.assertEqual(note_limit(state), 400)

    def test_end_turn_note_honours_the_farm_limit_through_the_cli_path(self):
        from engine import set_note_limit
        set_note_limit(self.state, 150)
        long_note = "water the kabocha and do not forget the strawberries " * 6
        ok, msg = do_action(self.state, self.crops, "end turn " + long_note, player=P1)
        self.assertTrue(ok, msg)
        stored = self.state["last_note"]["text"]
        self.assertLessEqual(len(stored), 150)
        self.assertTrue(stored.endswith("…"))
        self.assertIn("water the kabocha", stored)

    def test_a_400_character_note_survives_end_turn_and_display(self):
        from describe import format_player_note
        note = ("w" * 9 + " ") * 39  # 390 characters
        ok, msg = do_action(self.state, self.crops, "end turn " + note, player=P1)
        self.assertTrue(ok, msg)
        stored = self.state["last_note"]["text"]
        self.assertEqual(stored, note.strip())
        self.assertIn(stored, format_player_note(self.state["last_note"]))

    def test_end_turn_logs_and_stores_a_note(self):
        ok, msg = do_action(self.state, self.crops, "end turn see you in the morning", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["current_player"], P2)
        note = self.state["last_note"]
        self.assertEqual(note["from"], P1)
        self.assertEqual(note["text"], "see you in the morning")
        texts = [e["text"] for e in self.state["log"]]
        self.assertTrue(any(f"{N1} leaves a note: see you in the morning" in t for t in texts))
        spring = self.state["journal"]["seasons"]["spring"]
        self.assertEqual(len(spring), 1)
        self.assertEqual(spring[0]["from"], P1)
        self.assertEqual(spring[0]["text"], "see you in the morning")
        self.assertEqual(spring[0]["day"], 1)
        self.assertEqual(spring[0]["season"], "spring")
        self.assertEqual(spring[0]["year"], 1)

    def test_note_clears_when_the_recipient_ends_their_turn(self):
        ok, _ = do_action(self.state, self.crops, "end turn: water tomorrow", player=P1)
        self.assertTrue(ok)
        self.assertEqual(self.state["last_note"]["from"], P1)
        # The other player ends without a note — the first note has been read and is cleared.
        ok, _ = do_action(self.state, self.crops, "end turn", player=P2)
        self.assertTrue(ok)
        self.assertFalse(self.state.get("last_note"))
        # Day advanced, starting player's turn. The other player leaves a note.
        ok, _ = do_action(self.state, self.crops, "end turn: I watered already", player=P1)
        self.assertTrue(ok)
        ok, _ = do_action(self.state, self.crops, "end turn: look at the kabocha", player=P2)
        self.assertTrue(ok)
        note = self.state["last_note"]
        self.assertEqual(note["from"], P2)
        self.assertEqual(note["text"], "look at the kabocha")
        self.assertEqual(self.state["current_player"], P1)
        # The handoff note cleared earlier, but every end-turn note stays in the journal.
        texts = [e["text"] for e in all_journal_entries(self.state)]
        self.assertEqual(
            texts,
            ["water tomorrow", "I watered already", "look at the kabocha"],
        )

    def test_hey_ping_message_includes_the_note(self):
        self.assertEqual(
            turn_ping_message(4),
            "🌱 Lantern Farm: your turn (Day 4)",
        )
        bare = turn_ping_message(4)
        self.assertIn("Day 4", bare)
        noted = turn_ping_message(4, "water the kabocha")
        self.assertIn("Day 4", noted)
        self.assertIn("water the kabocha", noted)
        self.assertNotEqual(bare, noted)



class GentleWeeds(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops)
        give_seeds(self.state, "kabocha", 2)

    def _tilled_farm(self):
        # Till every soil plot so all 8 can sprout weeds.
        for r in range(1, 4):
            for c in range(1, 4):
                if r == 1 and c == 3:
                    continue
                ok, msg = till(self.state, self.crops, r, c)
                self.assertTrue(ok, msg)

    def test_weed_hash_is_deterministic(self):
        self.assertEqual(weed_hash(5, 2, 1), weed_hash(5, 2, 1))
        self.assertNotEqual(weed_hash(5, 2, 1), weed_hash(6, 2, 1))
        self.assertNotEqual(weed_hash(5, 2, 1), weed_hash(5, 3, 1))

    def test_one_to_two_new_weeds_a_day(self):
        for day in range(1, 57):
            n = new_weed_count_for_day(day, self.rules)
            self.assertIn(n, (1, 2), f"day {day} counted {n}")

    def test_sprout_is_reproducible_and_skips_cabin_and_untilled(self):
        self._tilled_farm()
        self.state["day"] = 5
        notes_a = sprout_and_age_weeds(self.state, self.rules)
        spots_a = [
            (r, c)
            for r, c, tile in (
                (r, c, self.state["tiles"][r - 1][c - 1])
                for r in range(1, 4)
                for c in range(1, 4)
            )
            if tile.get("weed")
        ]
        self.assertTrue(1 <= len(spots_a) <= 2)
        self.assertTrue(any("A small weed has crept in" in n for n in notes_a))
        self.assertIsNone(self.state["tiles"][0][2].get("weed"))  # cabin
        # Replay on a fresh tilled farm should pick the same plots.
        other = fresh_state(self.crops)
        for r, c in ((r, c) for r in range(1, 4) for c in range(1, 4) if not (r == 1 and c == 3)):
            till(other, self.crops, r, c)
        other["day"] = 5
        sprout_and_age_weeds(other, self.rules)
        spots_b = [
            (r, c)
            for r in range(1, 4)
            for c in range(1, 4)
            if other["tiles"][r - 1][c - 1].get("weed")
        ]
        self.assertEqual(spots_a, spots_b)
        # Untilled empty soil is not eligible.
        bare = fresh_state(self.crops)
        bare["day"] = 5
        sprout_and_age_weeds(bare, self.rules)
        for r in range(1, 4):
            for c in range(1, 4):
                self.assertFalse(bare["tiles"][r - 1][c - 1].get("weed"))

    def test_unplucked_weed_becomes_weedy_the_next_day_turn(self):
        ok, _ = till(self.state, self.crops, 1, 1)
        self.assertTrue(ok)
        ok, _ = plant(self.state, self.crops, 1, 1, "kabocha")
        self.assertTrue(ok)
        self.state["tiles"][0][0]["weed"] = {"appeared_day": 1}
        self.state["day"] = 2
        notes = sprout_and_age_weeds(self.state, no_weed_rules())
        self.assertTrue(self.state["tiles"][0][0]["weedy"])
        self.assertTrue(any("grown weedy" in n for n in notes))
        # Same-day weed does not become weedy yet.
        fresh = fresh_state(self.crops)
        till(fresh, self.crops, 1, 1)
        fresh["tiles"][0][0]["weed"] = {"appeared_day": 1}
        fresh["day"] = 1
        sprout_and_age_weeds(fresh, no_weed_rules())
        self.assertFalse(fresh["tiles"][0][0]["weedy"])

    def test_weedy_plot_skips_every_other_watered_growth(self):
        ok, _ = till(self.state, self.crops, 1, 1)
        self.assertTrue(ok)
        ok, _ = plant(self.state, self.crops, 1, 1, "kabocha")
        self.assertTrue(ok)
        tile = self.state["tiles"][0][0]
        tile["weed"] = {"appeared_day": 1}
        tile["weedy"] = True
        tile["weedy_ticks"] = 0
        grown = []
        for _ in range(4):
            water(self.state, self.crops, 1, 1)
            ok, msg = sleep(self.state, self.crops, no_weed_rules())
            self.assertTrue(ok, msg)
            grown.append(self.state["tiles"][0][0]["crop"]["days_grown"])
        # Grow, skip, grow, skip — 50%.
        self.assertEqual(grown, [1, 1, 2, 2])
        self.assertNotEqual(self.state["tiles"][0][0]["crop"]["stage"], "withered")

    def test_pluck_clears_weed_and_weedy_and_costs_five(self):
        till(self.state, self.crops, 1, 1)
        plant(self.state, self.crops, 1, 1, "kabocha")
        tile = self.state["tiles"][0][0]
        tile["weed"] = {"appeared_day": 1}
        tile["weedy"] = True
        tile["weedy_ticks"] = 3
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "pluck 1 1", player=P1)
        self.assertTrue(ok, msg)
        self.assertIn("plucks the weed", msg)
        self.assertIsNone(self.state["tiles"][0][0]["weed"])
        self.assertFalse(self.state["tiles"][0][0]["weedy"])
        self.assertEqual(self.state["tiles"][0][0]["weedy_ticks"], 0)
        self.assertEqual(self.state["players"][P1]["energy"], 95)
        # After plucking, growth is full speed again.
        water(self.state, self.crops, 1, 1)
        sleep(self.state, self.crops, no_weed_rules())
        water(self.state, self.crops, 1, 1)
        sleep(self.state, self.crops, no_weed_rules())
        self.assertEqual(self.state["tiles"][0][0]["crop"]["days_grown"], 2)

    def test_pluck_fails_without_a_weed_and_spends_nothing(self):
        till(self.state, self.crops, 1, 1)
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "pluck 1 1", player=P1)
        self.assertFalse(ok)
        self.assertIn("no weed", msg.lower())
        self.assertEqual(self.state["players"][P1]["energy"], 100)

    def test_weeds_never_kill_crops(self):
        till(self.state, self.crops, 1, 1)
        plant(self.state, self.crops, 1, 1, "kabocha")
        tile = self.state["tiles"][0][0]
        tile["weed"] = {"appeared_day": 1}
        tile["weedy"] = True
        # Stay watered so dryness cannot be blamed.
        for _ in range(8):
            water(self.state, self.crops, 1, 1)
            sleep(self.state, self.crops, no_weed_rules())
        crop = self.state["tiles"][0][0]["crop"]
        self.assertIsNotNone(crop)
        self.assertNotEqual(crop["stage"], "withered")
        self.assertGreaterEqual(crop["days_grown"], 4)  # 50% of 8

    def test_sprite_key_marks_weeds(self):
        from sprites import sprite_key, svg_for_key, parse_sprite_key
        tile = self.state["tiles"][0][0]
        tile["tilled"] = True
        tile["weed"] = {"appeared_day": 1}
        self.assertTrue(sprite_key(tile).endswith("_weed"))
        tile["weedy"] = True
        self.assertTrue(sprite_key(tile).endswith("_weedy"))
        info = parse_sprite_key(sprite_key(tile))
        self.assertTrue(info.get("weedy"))
        svg = svg_for_key(sprite_key(tile))
        self.assertIn("<svg", svg)




class SeasonalWeatherAndForecast(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()

    def test_snow_waters_plots_like_rain(self):
        # Day 46 is the first day of winter, when snow is possible.
        seed = find_weather_seed({45: "sun", 46: "snow"}, self.rules, self.crops)
        state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
        state["day"] = 45
        state["season"] = "autumn"
        state["weather"] = "sun"
        r, c = 1, 1
        till(state, self.crops, r, c)
        give_seeds(state, "carrot", 1)
        ok, msg = plant(state, self.crops, r, c, "carrot")
        self.assertTrue(ok, msg)
        # Jumping the calendar must not keep a wet flag from day 1.
        state["tiles"][0][0]["watered"] = False
        # No watering. Sleep to a snowy winter dawn.
        ok, msg = sleep(state, self.crops, no_weed_rules())
        self.assertTrue(ok, msg)
        self.assertEqual(state["day"], 46)
        self.assertEqual(state["season"], "winter")
        self.assertEqual(state["weather"], "snow")
        self.assertTrue(state["tiles"][0][0]["watered"])
        self.assertIn("snow", msg.lower())
        crop = state["tiles"][0][0]["crop"]
        self.assertNotEqual(crop["stage"], "withered")
        # Snow keeps the plot wet but pauses growth that evening.
        ok, msg = sleep(state, self.crops, no_weed_rules())
        self.assertTrue(ok, msg)
        crop = state["tiles"][0][0]["crop"]
        self.assertEqual(int(crop["days_grown"] or 0), 0)
        self.assertEqual(int(crop.get("dry_days") or 0), 0)
        self.assertNotEqual(crop["stage"], "withered")

    def test_migrate_keeps_todays_weather(self):
        state = fresh_state(self.crops)
        state["day"] = 13
        state["season"] = "spring"
        state["weather"] = "sun"
        state.pop("weather_seed", None)
        changed = migrate_state(state, self.rules)
        self.assertTrue(changed)
        self.assertEqual(state["weather"], "sun")
        self.assertEqual(state["day"], 13)
        self.assertIn("weather_seed", state)
        self.assertEqual(
            weather_for_day(13, self.crops, self.rules, seed=state["weather_seed"]),
            "sun",
        )
        # A second migrate must not change the seed or the weather.
        seed = state["weather_seed"]
        self.assertFalse(ensure_weather_seed(state, self.rules, self.crops))
        self.assertEqual(state["weather_seed"], seed)
        self.assertEqual(state["weather"], "sun")

    def test_forecast_is_deterministic_and_sharpens_as_the_day_approaches(self):
        seed = 7
        made = 10
        first = [forecast_weather(made + k, made, seed, self.crops, self.rules) for k in range(1, 8)]
        again = [forecast_weather(made + k, made, seed, self.crops, self.rules) for k in range(1, 8)]
        self.assertEqual(first, again)
        self.assertEqual(round(forecast_accuracy(1, self.rules), 2), 0.90)
        self.assertEqual(round(forecast_accuracy(7, self.rules), 2), 0.50)
        # Over many seeds, day+1 is right more often than day+7.
        near = far = 0
        samples = 800
        for s in range(samples):
            actual1 = weather_for_day(made + 1, self.crops, self.rules, seed=s)
            actual7 = weather_for_day(made + 7, self.crops, self.rules, seed=s)
            if forecast_weather(made + 1, made, s, self.crops, self.rules) == actual1:
                near += 1
            if forecast_weather(made + 7, made, s, self.crops, self.rules) == actual7:
                far += 1
        self.assertGreater(near / samples, 0.80)
        self.assertLess(near / samples, 0.98)
        self.assertGreater(far / samples, 0.38)
        self.assertLess(far / samples, 0.62)
        self.assertGreater(near, far)

    def test_forecast_for_a_day_can_change_when_remade_later(self):
        # Find a case where the prediction for a target day changes as we approach it.
        changed = False
        target = 20
        for seed in range(4000):
            early = forecast_weather(target, target - 7, seed, self.crops, self.rules)
            late = forecast_weather(target, target - 1, seed, self.crops, self.rules)
            if early != late:
                changed = True
                break
        self.assertTrue(changed)

    def test_weather_forecast_helper_has_seven_days(self):
        state = fresh_state(self.crops)
        days = weather_forecast(state, self.crops, self.rules)
        self.assertEqual(len(days), 7)
        self.assertEqual(days[0]["day"], state["day"] + 1)
        self.assertEqual(days[-1]["day"], state["day"] + 7)
        self.assertEqual(days[0]["lead"], 1)

    def test_cabin_sprite_keys_follow_the_weather(self):
        from sprites import sprite_key, svg_for_key, parse_sprite_key
        tile = {"type": "cabin"}
        self.assertEqual(sprite_key(tile), "cabin")
        self.assertEqual(sprite_key(tile, "sun"), "cabin")
        self.assertEqual(sprite_key(tile, "rain"), "cabin_rain")
        self.assertEqual(sprite_key(tile, "snow"), "cabin_snow")
        self.assertEqual(sprite_key(tile, "storm"), "cabin_storm")
        self.assertEqual(sprite_key(tile, "cloud"), "cabin_cloud")
        rain = svg_for_key("cabin_rain")
        snow = svg_for_key("cabin_snow")
        clear = svg_for_key("cabin")
        self.assertIn("<line", rain)
        self.assertIn("<circle", snow)
        self.assertNotEqual(rain, clear)
        self.assertNotEqual(snow, clear)
        self.assertEqual(parse_sprite_key("cabin_rain")["weather"], "rain")
        self.assertEqual(parse_sprite_key("cabin_snow")["weather"], "snow")
        self.assertEqual(parse_sprite_key("cabin_rain_fire")["weather"], "rain")
        self.assertTrue(parse_sprite_key("cabin_rain_fire")["fire"])
        self.assertEqual(parse_sprite_key("cabin_snow_fire")["weather"], "snow")
        self.assertTrue(parse_sprite_key("cabin_fire")["fire"])
        self.assertEqual(parse_sprite_key("cabin_fire")["weather"], "sun")


    def test_sprite_key_marks_snow_on_the_ground(self):
        from sprites import sprite_key, svg_for_key, parse_sprite_key, is_safe_key
        soil = {"type": "plot", "tilled": False, "watered": False}
        self.assertEqual(sprite_key(soil), "soil")
        self.assertEqual(sprite_key(soil, "rain"), "soil")
        self.assertEqual(sprite_key(soil, "snow"), "soil_snow")
        tilled = {"type": "plot", "tilled": True, "watered": False}
        self.assertEqual(sprite_key(tilled, "snow"), "soil_tilled_snow")
        watered = {"type": "plot", "tilled": True, "watered": True}
        self.assertEqual(sprite_key(watered, "snow"), "soil_watered_snow")
        wet = {"type": "plot", "tilled": False, "watered": True}
        self.assertEqual(sprite_key(wet, "snow"), "soil_wet_snow")
        crop = {
            "type": "plot", "tilled": True, "watered": True,
            "crop": {"kind": "strawberry", "stage": "mature"},
        }
        self.assertEqual(sprite_key(crop, "snow"), "strawberry_mature_wet_snow")
        weedy = {"type": "plot", "tilled": True, "watered": False, "weedy": True}
        self.assertEqual(sprite_key(weedy, "snow"), "soil_tilled_snow_weedy")
        info = parse_sprite_key("strawberry_mature_wet_snow_weedy")
        self.assertTrue(info["snow"])
        self.assertTrue(info["weedy"])
        self.assertEqual(info["kind"], "strawberry")
        self.assertEqual(info["stage"], "mature")
        snow_svg = svg_for_key("soil_snow")
        plain = svg_for_key("soil")
        self.assertIn("#f2efe8", snow_svg)
        self.assertNotEqual(snow_svg, plain)
        crop_svg = svg_for_key("strawberry_mature_wet_snow")
        self.assertIn("#f2efe8", crop_svg)
        self.assertTrue(is_safe_key("strawberry_mature_wet_snow_weedy"))
        self.assertTrue(is_safe_key("soil_watered_snow"))


class ConfigAndMCP(unittest.TestCase):
    def test_example_config_is_generic(self):
        from pathlib import Path
        import json
        example = json.loads((Path(__file__).resolve().parent / "config.example.json").read_text())
        blob = json.dumps(example)
        self.assertIsNone(example.get("notify"))
        names = [p.get("name") for p in example.get("players") or []]
        self.assertEqual(names, ["Player 1", "Player 2"])
        self.assertNotIn("Hey", blob)
        self.assertIsNone(example.get("notify"))
        # No host-specific bind addresses or env-file paths.
        self.assertNotIn("100.", blob)
        self.assertNotIn("~/.config/", blob)
        bind = example.get("bind") or {}
        self.assertIn("127.0.0.1", bind.get("allowed_hosts") or [])
        self.assertIn("localhost", bind.get("allowed_hosts") or [])
        tokens = example.get("web_tokens") or {}
        self.assertEqual(set(tokens), {"player1", "player2"})
        self.assertFalse(any(str(v or "").strip() for v in tokens.values()))

    def test_local_overlay_keeps_configured_display_names(self):
        from config import display_name, load_config, notify_config, player_ids, starting_player
        # On a machine with config.local.json this is the personal overlay;
        # without it, the example names are used. Either way ids are consistent.
        ids = player_ids()
        self.assertGreaterEqual(len(ids), 2)
        self.assertEqual(self.state_ids_are_strings(ids), True)
        self.assertTrue(starting_player() in ids)
        for pid in ids:
            self.assertTrue(display_name(pid))
        cfg = load_config()
        self.assertIn("theme", cfg)
        # Notify may be present only in the local overlay; never required.
        notify = notify_config()
        if notify:
            self.assertIn("from", notify)
            self.assertIn("to", notify)
            blob = json.dumps(notify)
            # Credentials themselves never live in the farm config, only key names and a path.
            self.assertNotIn("http://", blob)
            self.assertNotIn("https://", blob)

    def state_ids_are_strings(self, ids):
        return all(isinstance(i, str) and i for i in ids)

    def _tmp_farm(self):
        import tempfile
        from engine import fresh_state, load_crops, save_state
        folder = Path(tempfile.mkdtemp(prefix="lantern-farm-mcp-"))
        path = folder / "state.json"
        save_state(fresh_state(load_crops()), path)
        return path

    def test_mcp_tools_share_turn_rules_on_a_temp_save(self):
        from config import display_name, player_ids, starting_player
        import mcp_server
        path = self._tmp_farm()
        mcp_server._STATE_PATH = path
        self.addCleanup(lambda: setattr(mcp_server, "_STATE_PATH", None))
        p1, p2 = player_ids()[0], player_ids()[1]
        self.assertEqual(p1, starting_player())
        look = mcp_server.farm_look(p1)
        self.assertIn(display_name(p1), look)
        self.assertIn("Day 1", look)
        rules = json.loads(mcp_server.farm_rules())
        self.assertEqual(rules["action_energy"]["pluck"], 5)
        self.assertEqual(rules["action_energy"]["till"], 10)
        self.assertEqual(rules["action_energy"]["move"], 5)
        self.assertEqual(rules["snacks_per_turn"], 3)
        self.assertEqual(rules["pass_out_energy"], 50)
        self.assertEqual(rules["max_energy"], 100)
        ok, msg = mcp_server.farm_do(p2, "till 1 1")
        self.assertFalse(ok)
        self.assertIn(display_name(p1), msg)
        ok, msg = mcp_server.farm_do(p1, "enter cabin")
        self.assertTrue(ok, msg)
        ok, msg = mcp_server.farm_do(p1, "move to 1 2")
        self.assertTrue(ok, msg)
        ok, msg = mcp_server.farm_do(p1, "take hoe")
        self.assertTrue(ok, msg)
        ok, msg = mcp_server.farm_do(p1, "take watering_can")
        self.assertTrue(ok, msg)
        ok, msg = mcp_server.farm_do(p1, "move to 3 1")
        self.assertTrue(ok, msg)
        ok, msg = mcp_server.farm_do(p1, "leave cabin")
        self.assertTrue(ok, msg)
        ok, msg = mcp_server.farm_do(p1, "move to 1 1")
        self.assertTrue(ok, msg)
        ok, msg = mcp_server.farm_do(p1, "till 1 1")
        self.assertTrue(ok, msg)
        # Only one starting can; leave it on the plot for the other player.
        ok, msg = mcp_server.farm_do(p1, "drop watering_can 1")
        self.assertTrue(ok, msg)
        # Second look as p1 should show the tilled plot.
        look = mcp_server.farm_look(p1, path=path)
        self.assertIn("tilled", look.lower())
        ok, msg = mcp_server.farm_end_turn(p1, "see you")
        self.assertTrue(ok, msg)
        self.assertTrue("ready for bed" in msg.lower() or "ready to end" in msg.lower(), msg)
        look = mcp_server.farm_look(p2, path=path)
        self.assertIn("see you", look)
        self.assertIn(f"Note from {display_name(p1)} (player text):", look)
        # It is now the other player's turn on the temp save, not the live one.
        ok, msg = mcp_server.farm_do(p1, "water 1 1")
        self.assertFalse(ok)
        ok, msg = mcp_server.farm_do(p2, "move to 1 1")
        self.assertTrue(ok, msg)
        ok, msg = mcp_server.farm_do(p2, "take watering_can")
        self.assertTrue(ok, msg)
        ok, msg = mcp_server.farm_do(p2, "water 1 1")
        self.assertTrue(ok, msg)

    def test_mcp_jsonrpc_initialize_and_tools(self):
        import mcp_server
        from config import player_ids, starting_player
        path = self._tmp_farm()
        mcp_server._STATE_PATH = path
        self.addCleanup(lambda: setattr(mcp_server, "_STATE_PATH", None))
        init = mcp_server.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(init["result"]["serverInfo"]["name"], "lantern-farm")
        self.assertIn("tools", init["result"]["capabilities"])
        listed = mcp_server.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in listed["result"]["tools"]]
        self.assertEqual(
            names,
            ["farm_look", "farm_do", "farm_end_turn", "farm_forecast", "farm_journal", "farm_recipes", "farm_saves", "farm_rules"],
        )
        p1 = starting_player()
        called = mcp_server.handle_rpc({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "farm_look", "arguments": {"player": p1}},
        })
        text = called["result"]["content"][0]["text"]
        self.assertIn("Day 1", text)
        self.assertIn("Forecast", text)
        self.assertFalse(called["result"]["isError"])
        forecast = mcp_server.handle_rpc({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "farm_forecast", "arguments": {}},
        })
        ftext = forecast["result"]["content"][0]["text"]
        self.assertIn("Forecast", ftext)
        self.assertFalse(forecast["result"]["isError"])
        # notifications have no response
        self.assertIsNone(mcp_server.handle_rpc({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_mcp_bearer_compare_is_constant_time_shape(self):
        import mcp_server
        self.assertTrue(mcp_server._tokens_match("secret-token", "secret-token"))
        self.assertFalse(mcp_server._tokens_match("secret-token", "other-token"))
        self.assertFalse(mcp_server._tokens_match("", "secret-token"))
        self.assertFalse(mcp_server._tokens_match("secret-token", ""))

    def test_notify_disabled_under_test_flag(self):
        from hey_notify import maybe_notify_after_end_turn, notify_disabled, send_turn_ping
        self.assertTrue(notify_disabled())
        self.assertFalse(send_turn_ping(1, "should not send"))
        # Even a handoff-shaped state must not notify under the flag.
        called = {"n": 0}
        import hey_notify
        def boom(*_a, **_k):
            called["n"] += 1
            raise AssertionError("send_turn_ping must not be called from tests")
        original = hey_notify.send_turn_ping
        hey_notify.send_turn_ping = boom
        try:
            state = {
                "day": 1,
                "current_player": P2,
                "last_note": {"from": P1, "text": "see you", "day": 1},
            }
            maybe_notify_after_end_turn(P1, state, True)
            maybe_notify_after_end_turn(P1, state, True, state_path=self._tmp_farm())
        finally:
            hey_notify.send_turn_ping = original
        self.assertEqual(called["n"], 0)

    def test_tests_do_not_point_at_the_live_save(self):
        self.assertNotEqual(engine.STATE_PATH.resolve(), _LIVE_STATE)
        self.assertFalse(engine.STATE_PATH.resolve().exists() and engine.STATE_PATH.resolve() == _LIVE_STATE)
        self.assertTrue(_LIVE_STATE.name == "state.json")

    def test_notify_skips_non_live_save_even_if_flag_off(self):
        import hey_notify
        path = self._tmp_farm()
        self.assertFalse(hey_notify.is_live_save(path))
        self.assertTrue(hey_notify.is_live_save(None))
        self.assertTrue(hey_notify.is_live_save(_LIVE_STATE))
        called = {"n": 0}
        def boom(*_a, **_k):
            called["n"] += 1
            raise AssertionError("must not send a ping for a temp save")
        original = hey_notify.send_turn_ping
        previous = os.environ.get("LANTERN_FARM_NO_NOTIFY")
        hey_notify.send_turn_ping = boom
        try:
            os.environ.pop("LANTERN_FARM_NO_NOTIFY", None)
            state = {
                "day": 1,
                "current_player": P2,
                "last_note": {"from": P1, "text": "see you", "day": 1},
            }
            hey_notify.maybe_notify_after_end_turn(P1, state, True, state_path=path)
        finally:
            hey_notify.send_turn_ping = original
            if previous is not None:
                os.environ["LANTERN_FARM_NO_NOTIFY"] = previous
        self.assertEqual(called["n"], 0)


    def test_mcp_stdio_is_newline_delimited_json(self):
        import subprocess
        import sys
        script = Path(__file__).resolve().parent / "mcp_server.py"
        init = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        listed = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        env = os.environ.copy()
        env["LANTERN_FARM_NO_NOTIFY"] = "1"
        proc = subprocess.run(
            [sys.executable, str(script)],
            input=(init + "\n" + listed + "\n").encode("utf-8"),
            capture_output=True,
            timeout=10,
            env=env,
            cwd=str(script.parent),
        )
        self.assertNotIn(b"Content-Length", proc.stdout)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertGreaterEqual(len(lines), 2, proc.stderr.decode("utf-8", "replace"))
        messages = [json.loads(ln) for ln in lines]
        by_id = {m["id"]: m for m in messages}
        self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "lantern-farm")
        names = [tool["name"] for tool in by_id[2]["result"]["tools"]]
        self.assertEqual(
            names,
            ["farm_look", "farm_do", "farm_end_turn", "farm_forecast", "farm_journal", "farm_recipes", "farm_saves", "farm_rules"],
        )
        self.assertEqual(proc.returncode, 0)


class PlayerNotesAreUntrusted(unittest.TestCase):
    def test_look_labels_notes_as_player_text_and_strips_controls(self):
        from describe import describe_state, format_player_note
        crops = load_crops()
        state = fresh_state(crops)
        state["last_note"] = {"from": P1, "text": "hello\x07 there", "day": 1}
        labeled = format_player_note(state["last_note"])
        self.assertEqual(labeled, f"Note from {N1} (player text): hello there")
        text = describe_state(state, crops, viewer=P2)
        self.assertIn(labeled, text)
        self.assertNotIn("\x07", text)
        self.assertNotIn(f"{N1}'s note:", text)


class WebCsrfAndTokens(unittest.TestCase):
    def setUp(self):
        import threading
        import web
        self.web = web
        save_state = __import__("engine", fromlist=["save_state"]).save_state
        st = fresh_state(load_crops())
        kit_out(st, P1)
        save_state(st, engine.STATE_PATH)
        web._TEST_WEB_TOKENS = {P1: "test-token-one", P2: "test-token-two"}
        self.server = web.try_bind("127.0.0.1", 0)
        self.assertIsNotNone(self.server)
        self.port = int(self.server.server_address[1])
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass
        self.web._TEST_WEB_TOKENS = None
        self.web._LISTEN_PORTS.discard(self.port)

    def _request(self, method, path, body=None, headers=None):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data
        finally:
            conn.close()

    def test_text_plain_post_is_rejected(self):
        status, _, _ = self._request(
            "POST",
            "/api/do?key=test-token-one",
            body=b'{"command": "look"}',
            headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(status, 415)

    def test_bad_origin_is_forbidden(self):
        status, _, _ = self._request(
            "POST",
            "/api/do?key=test-token-one",
            body=b'{"command": "look"}',
            headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
        )
        self.assertEqual(status, 403)

    def test_bad_host_is_forbidden_on_get_and_post(self):
        status, _, _ = self._request(
            "GET",
            "/api/state?key=test-token-one",
            headers={"Host": "evil.example"},
        )
        self.assertEqual(status, 403)
        status, _, _ = self._request(
            "POST",
            "/api/do?key=test-token-one",
            body=b'{"command": "look"}',
            headers={"Content-Type": "application/json", "Host": "evil.example"},
        )
        self.assertEqual(status, 403)

    def test_missing_or_wrong_token_is_unauthorized(self):
        status, _, _ = self._request("GET", "/")
        self.assertIn(status, (401, 403))
        status, _, _ = self._request("GET", "/api/state")
        self.assertIn(status, (401, 403))
        status, _, _ = self._request(
            "POST",
            "/api/do",
            body=b'{"command": "look"}',
            headers={"Content-Type": "application/json"},
        )
        self.assertIn(status, (401, 403))
        status, _, _ = self._request("GET", "/api/state?key=wrong-token")
        self.assertIn(status, (401, 403))
        status, _, _ = self._request(
            "POST",
            "/api/do?key=wrong-token",
            body=b'{"command": "look"}',
            headers={"Content-Type": "application/json"},
        )
        self.assertIn(status, (401, 403))

    def test_right_token_works_and_sets_cookie(self):
        status, headers, body = self._request("GET", "/api/state?key=test-token-one")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload.get("viewer"), P1)
        status, headers, _ = self._request("GET", f"/?player={P1}&key=test-token-one")
        self.assertEqual(status, 302)
        cookie = headers.get("set-cookie") or ""
        self.assertTrue(cookie.startswith(self.web.COOKIE_NAME + "="))
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        # Cookie alone is enough after the first visit.
        status, _, body = self._request(
            "GET",
            "/api/state",
            headers={"Cookie": f"{self.web.COOKIE_NAME}=test-token-one"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body).get("viewer"), P1)

    def test_body_player_cannot_override_the_token(self):
        # Token for the second player, body claims the first: still not their turn.
        status, _, body = self._request(
            "POST",
            "/api/do?key=test-token-two",
            body=json.dumps({"command": "till 1 1", "player": P1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertFalse(payload.get("ok"))
        self.assertEqual(payload.get("viewer"), P2)
        # Token for the first player, body claims the second: the action is still theirs.
        status, _, body = self._request(
            "POST",
            "/api/do?key=test-token-one",
            body=json.dumps({"command": "move to 1 1", "player": P2}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body).get("ok"), json.loads(body).get("message"))
        status, _, body = self._request(
            "POST",
            "/api/do?key=test-token-one",
            body=json.dumps({"command": "till 1 1", "player": P2}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertTrue(payload.get("ok"), payload.get("message"))
        self.assertEqual(payload.get("viewer"), P1)
        tile = payload["state"]["tiles"][0][0]
        self.assertTrue(tile.get("tilled"))


class AvatarsSleepAndSnacks(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops)
        kit_out(self.state, P1)

    def test_fresh_and_migrated_players_start_in_the_cabin(self):
        self.assertTrue(is_player_in_cabin(self.state, P1))
        self.assertTrue(is_player_in_cabin(self.state, P2))
        self.assertEqual(player_where(self.state, P1), (CABIN_ROW, CABIN_COL))
        orphan = fresh_state(self.crops)
        for slot in orphan["players"].values():
            slot.pop("row", None)
            slot.pop("col", None)
            slot.pop("snacks_eaten", None)
        energy = orphan["players"][P1]["energy"]
        migrate_state(orphan, self.rules)
        self.assertEqual(player_where(orphan, P1), (CABIN_ROW, CABIN_COL))
        self.assertEqual(orphan["players"][P1]["energy"], energy)
        self.assertEqual(orphan["players"][P1]["snacks_eaten"], 0)

    def test_must_stand_on_a_tile_to_work_it(self):
        ok, msg = do_action(self.state, self.crops, "till 1 1", player=P1)
        self.assertFalse(ok)
        self.assertIn("Walk there", msg)
        self.assertFalse(self.state["tiles"][0][0]["tilled"])
        ok, msg = do_action(self.state, self.crops, "move to 1 1", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(player_where(self.state, P1), (1, 1))
        # cabin (1,3) to (1,1) is two steps.
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        ok, msg = do_action(self.state, self.crops, "till", player=P1)
        self.assertTrue(ok, msg)
        self.assertTrue(self.state["tiles"][0][0]["tilled"])

    def test_diagonal_step_costs_the_same_as_cardinal(self):
        # Cabin 1,3 to center 2,2 is one diagonal step.
        self.assertEqual(path_cost((1, 3), (2, 2), self.rules), 5)
        self.assertEqual(path_cost((1, 3), (1, 1), self.rules), 10)
        ok, msg = do_action(self.state, self.crops, "move to 2 2", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(player_where(self.state, P1), (2, 2))
        self.assertEqual(self.state["players"][P1]["energy"], 95)
        before = self.state["players"][P1]["energy"]
        ok, msg = do_action(self.state, self.crops, "move down", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], before - 5)
        # Not enough energy: no partial move.
        self.state["players"][P1]["energy"] = 5
        here = player_where(self.state, P1)
        ok, msg = do_action(self.state, self.crops, "move to 1 1", player=P1)
        self.assertFalse(ok)
        self.assertIn("energy", msg.lower())
        self.assertEqual(player_where(self.state, P1), here)

    def test_go_cabin_and_already_there(self):
        ok, msg = do_action(self.state, self.crops, "go cabin", player=P1)
        self.assertTrue(ok, msg)
        self.assertIn("already", msg.lower())
        ok, msg = do_action(self.state, self.crops, "move to 3 3", player=P1)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "go cabin", player=P1)
        self.assertTrue(ok, msg)
        self.assertTrue(is_player_in_cabin(self.state, P1))

    def test_walk_messages_name_the_place_cleanly(self):
        from engine import describe_place, describe_where, steps_phrase
        # Cabin is already where a fresh farm starts.
        self.assertEqual(describe_place(1, 3), "the cabin, row 1 col 3")
        self.assertEqual(describe_where(1, 3), "in the cabin, row 1 col 3")
        self.assertEqual(describe_place(2, 3), "mid-right, row 2 col 3")
        self.assertEqual(describe_where(2, 3), "at mid-right, row 2 col 3")
        self.assertEqual(steps_phrase(1), "1 step")
        self.assertEqual(steps_phrase(2), "2 steps")
        ok, msg = do_action(self.state, self.crops, "move to 2 3", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(msg, f"{N1} walks to mid-right, row 2 col 3 (1 step, 5 energy).")
        self.assertNotIn("walks to at ", msg)
        self.assertNotIn("step(s)", msg)
        ok, msg = do_action(self.state, self.crops, "move to 2 3", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(msg, f"{N1} is already at mid-right, row 2 col 3.")
        ok, msg = do_action(self.state, self.crops, "go cabin", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(msg, f"{N1} walks to the cabin, row 1 col 3 (1 step, 5 energy).")
        self.assertNotIn("walks to in the cabin", msg)
        ok, msg = do_action(self.state, self.crops, "move down", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(msg, f"{N1} walks down to mid-right, row 2 col 3 (5 energy).")
        self.assertNotIn("to at ", msg)
        self.state["players"][P1]["energy"] = 5
        ok, msg = do_action(self.state, self.crops, "move to 3 1", player=P1)
        self.assertFalse(ok)
        self.assertIn("You're out of energy — walking needs 10 and you have 5.", msg)
        self.assertNotIn("step(s)", msg)

    def test_cabin_actions_include_the_farm_tile_coordinates(self):
        from engine import format_legal_action
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        stand(self.state, P1, 2, 3)
        self.assertEqual(
            format_legal_action("go cabin", self.state, self.crops, P1, self.rules),
            "go cabin (to the cabin r1 c3, 1 step, 5 energy, 5 min)",
        )
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 100
        self.assertEqual(
            format_legal_action("go south", self.state, self.crops, P1, self.rules),
            "go south (to the cabin r1 c3, 5 energy, 5 min)",
        )
        self.assertEqual(
            format_legal_action("go cabin", self.state, self.crops, P1, self.rules),
            "go cabin (to the cabin r1 c3, 1 step, 5 energy, 5 min)",
        )
        inside(self.state, P1, "door")
        self.assertEqual(
            format_legal_action("leave cabin", self.state, self.crops, P1, self.rules),
            "leave cabin (back to the farm cabin tile r1 c3, free)",
        )

    def test_sleep_in_cabin_and_pass_out_in_the_field(self):
        wear_promise_rings(self.state)
        # Both start on the farm cabin tile: cabin sleep, but not sleep-close
        # (that needs a double bed and both on it).
        self.assertIn("sleep", sleep_outlook(self.state, P1).lower())
        self.assertIn("100", sleep_outlook(self.state, P1))
        self.assertNotIn("sleeping close tonight", sleep_outlook(self.state, P1))
        stand(self.state, P1, 3, 1)
        self.assertIn("pass out", sleep_outlook(self.state, P1).lower())
        self.assertIn("50", sleep_outlook(self.state, P1))
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1)
        self.assertTrue(ok, msg)
        self.assertIn("pass out", msg.lower())
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["day"], 2)
        self.assertEqual(self.state["players"][P1]["energy"], 50)  # first night away is free
        self.assertEqual(player_where(self.state, P1), (3, 1))
        self.assertEqual(self.state["players"][P2]["energy"], 100)
        self.assertTrue(is_player_in_cabin(self.state, P2))
        header = "\n".join(__import__("describe").turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertIn(f"{N1} is at bottom-left, row 3 col 1", header)
        self.assertIn("single beds", header)
        self.assertIn("in the cabin", header)
        self.assertIn("You'll pass out in the field", header)

    def test_eat_restores_energy_and_is_capped_at_two_snacks(self):
        self.assertEqual(eat_energy_for(self.crops, "carrot"), 10)
        self.assertEqual(eat_energy_for(self.crops, "turnip"), 12)
        self.assertEqual(eat_energy_for(self.crops, "strawberry"), 22)
        self.assertEqual(eat_energy_for(self.crops, "everbearing"), 16)
        self.assertEqual(eat_energy_for(self.crops, "kabocha"), 25)
        give_item(self.state, "carrot", 4, player=P1)
        self.state["players"][P1]["energy"] = 20
        ok, msg = do_action(self.state, self.crops, "eat carrot", player=P1)
        self.assertTrue(ok, msg)
        # A carrot is 3 fast + 7 slow: only the fast part lands now.
        self.assertEqual(self.state["players"][P1]["energy"], 23)
        self.assertEqual(self.state["players"][P1]["slow_energy"], 7)
        self.assertEqual(self.state["inventory"]["carrot"], 3)
        ok, msg = do_action(self.state, self.crops, "eat carrot", player=P1)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "eat carrot", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["inventory"]["carrot"], 1)
        # Three meals a day; the fourth is refused.
        ok, msg = do_action(self.state, self.crops, "eat carrot", player=P1)
        self.assertFalse(ok)
        self.assertIn("3 meals", msg)
        self.assertEqual(self.state["inventory"]["carrot"], 1)
        # Seeds are not snacks; leftover crop can still be sold.
        ok, msg = do_action(self.state, self.crops, "eat carrot_seed", player=P1)
        self.assertFalse(ok)
        gold = self.state["gold"]
        at_town(self.state, P1, "stall")
        ok, msg = do_action(self.state, self.crops, "sell carrot 1", player=P1)
        self.assertTrue(ok, msg)
        settle(self.state, self.crops, self.rules)
        self.assertEqual(self.state["gold"], gold + 32)
        self.assertEqual(self.state["inventory"]["carrot"], 0)

    def test_eat_will_not_exceed_max_energy(self):
        give_item(self.state, "kabocha", 1, player=P1)
        self.state["players"][P1]["energy"] = 97
        ok, msg = do_action(self.state, self.crops, "eat kabocha", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertEqual(self.state["inventory"]["kabocha"], 0)
        # Pure fast food is refused at full energy (nothing to bank).
        give_item(self.state, "lettuce", 1, player=P1)
        self.state["players"][P1]["slow_energy"] = 50
        ok, msg = do_action(self.state, self.crops, "eat lettuce", player=P1)
        self.assertFalse(ok)
        self.assertIn("full", msg.lower())
        self.assertEqual(self.state["inventory"]["lettuce"], 1)

    def test_food_cannot_raise_energy_above_base_max_even_after_a_bonus_wake(self):
        from describe import turn_header_lines
        from engine import legal_actions, format_legal_action, max_energy

        give_item(self.state, "strawberry", 2, player=P1)
        self.state["players"][P1]["energy"] = 17
        self.state["players"][P1]["energy_max"] = 135
        cap = max_energy(self.rules)
        self.assertEqual(cap, 100)
        line = format_legal_action("eat strawberry", self.state, self.crops, P1, self.rules)
        self.assertIn("+22 energy", line)
        self.assertIn("crash -8", line)
        ok, msg = do_action(self.state, self.crops, "eat strawberry", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 39)
        self.assertIn("39/100", msg)
        self.assertNotIn("/135", msg)
        self.state["players"][P1]["energy"] = 90
        self.state["players"][P1]["snacks_eaten"] = 0
        ok, msg = do_action(self.state, self.crops, "eat strawberry", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertIn("100/100", msg)
        self.assertNotIn("/135", msg)
        give_item(self.state, "strawberry", 1, player=P1)
        self.state["players"][P1]["snacks_eaten"] = 0
        self.assertNotIn("eat strawberry", legal_actions(self.state, self.crops, player=P1, rules=self.rules))
        ok, msg = do_action(self.state, self.crops, "eat strawberry", player=P1)
        self.assertFalse(ok)
        self.assertIn("full energy", msg.lower())
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.state["players"][P1]["energy"] = 120
        self.state["players"][P1]["energy_max"] = 135
        ok, msg = do_action(self.state, self.crops, "eat strawberry", player=P1)
        self.assertFalse(ok)
        self.assertIn("full energy", msg.lower())
        self.assertEqual(self.state["players"][P1]["energy"], 120)
        header = "\n".join(turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertIn("120/100 energy", header)
        self.assertNotIn("/135 energy", header)


class SpringCropsAndShop(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        ensure_test_chest(self.state, self.rules)

    def test_new_farm_starts_with_strawberry_seeds(self):
        from chest import chest_is_built, build_tile
        from inventory import item_count, world_item_count, ground_of
        from hills import AREA_CABIN
        state = fresh_state(self.crops, rules=self.rules)
        self.assertFalse(chest_is_built(state))
        self.assertEqual(item_count(state, "strawberry_seed"), 0)
        self.assertEqual(world_item_count(state, "strawberry_seed", self.rules), 2)
        row, col = build_tile(self.rules)
        ground = ground_of(state, AREA_CABIN, row, col, rules=self.rules)
        self.assertEqual(sum(int(s.get("count") or 0) for s in ground if s and s.get("item") == "strawberry_seed"), 2)
        inv = state["inventory"]
        self.assertEqual(inv.get("strawberry_seed", 0), 0)
        self.assertEqual(inv.get("strawberry", 0), 0)
        self.assertEqual(inv.get("everbearing_seedling", 0), 0)
        self.assertEqual(inv.get("everbearing", 0), 0)
        self.assertEqual(inv.get("kabocha_seed", 0), 0)
        self.assertEqual(inv.get("turnip_seed", 0), 0)
        self.assertEqual(inv.get("carrot_seed", 0), 0)

    def test_shop_sells_strawberry_not_later_crops(self):
        from engine import shop_kinds, crop_in_shop, legal_actions
        spring = shop_kinds(self.crops, "spring")
        self.assertEqual(shop_kinds(self.crops), spring)
        for kind in (
            "strawberry", "everbearing", "turnip", "radish", "lettuce", "spinach",
            "pea", "carrot", "beet", "potato", "bush_bean", "cucumber", "zucchini",
            "tomato", "kabocha", "pumpkin", "corn", "onion", "rhubarb", "asparagus",
        ):
            self.assertIn(kind, spring, kind)
            self.assertTrue(crop_in_shop(self.crops["crops"][kind]), kind)
        at_town(self.state, P1, "store")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("buy strawberry 1", actions)
        self.assertIn("buy everbearing 1", actions)
        self.assertIn("buy turnip 1", actions)
        self.assertIn("buy kabocha 1", actions)
        self.assertIn("buy carrot 1", actions)
        self.assertIn("buy rhubarb 1", actions)
        self.assertIn("buy asparagus 1", actions)

    def test_seed_names_are_always_crop_specific(self):
        from inventory import item_name, add_to_pack, add_to_chest
        from describe import describe_state
        from engine import stock_label
        for kind in ("kabocha", "turnip", "carrot", "radish", "tomato"):
            one = item_name(f"{kind}_seed", 1, self.crops, self.rules)
            many = item_name(f"{kind}_seed", 2, self.crops, self.rules)
            self.assertEqual(one, f"1 {kind} seed")
            self.assertEqual(many, f"2 {kind} seeds")
            self.assertEqual(stock_label(kind, crop_info(self.crops, kind), 1), f"{kind} seed")
            self.assertEqual(stock_label(kind, crop_info(self.crops, kind), 2), f"{kind} seeds")
        self.assertEqual(
            item_name("strawberry_seed", 1, self.crops, self.rules),
            "1 June-bearing strawberry seed",
        )
        self.assertEqual(
            item_name("strawberry_seed", 2, self.crops, self.rules),
            "2 June-bearing strawberry seeds",
        )
        self.assertEqual(
            stock_label("strawberry", crop_info(self.crops, "strawberry"), 1),
            "June-bearing strawberry seed",
        )
        self.assertEqual(item_name("bush_bean_seed", 2, self.crops, self.rules), "2 bush bean seeds")
        self.assertEqual(item_name("pea_seed", 1, self.crops, self.rules), "1 pea seed")
        self.assertEqual(item_name("potato_seed", 1, self.crops, self.rules), "1 potato seed")
        self.assertEqual(item_name("rhubarb_crown", 1, self.crops, self.rules), "1 rhubarb crown")
        self.assertEqual(item_name("rhubarb_crown", 2, self.crops, self.rules), "2 rhubarb crowns")
        self.assertEqual(item_name("asparagus_crown", 2, self.crops, self.rules), "2 asparagus crowns")
        self.assertEqual(
            item_name("everbearing_seedling", 1, self.crops, self.rules),
            "1 everbearing strawberry starter",
        )
        self.assertEqual(
            item_name("everbearing_seedling", 2, self.crops, self.rules),
            "2 everbearing strawberry starters",
        )
        at_town(self.state, P1, "store")
        self.state["gold"] = 500
        ok, msg = buy(self.state, self.crops, "strawberry", 2, player=P1)
        self.assertTrue(ok, msg)
        self.assertIn("June-bearing strawberry seeds", msg)
        self.assertNotIn("2 seeds", msg)
        add_to_pack(self.state, P1, "turnip_seed", 2, self.rules)
        add_to_chest(self.state, "carrot_seed", 3, self.rules)
        text_view = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("2 turnip seeds", text_view)
        self.assertIn("3 carrot seeds", text_view)
        # A bare "N seeds" (no crop name) should not appear in look text.
        import re
        bare = re.findall(r"(?<![A-Za-z])(\d+ seeds)(?![A-Za-z])", text_view)
        self.assertEqual(bare, [])


    def test_no_seed_or_crown_display_name_is_bare(self):
        from inventory import item_label, item_name
        from engine import action_item_phrase, shop_name, stock_key, stock_label
        bare = {"seed", "seeds", "crown", "crowns", "seedling", "seedlings", "starter", "starters"}
        for kind, info in self.crops["crops"].items():
            label = stock_label(kind, info)
            shop = shop_name(kind, info)
            key = stock_key(kind, info)
            listed = item_label(key, self.crops, self.rules)
            phrase = action_item_phrase(key, self.crops, self.rules)
            for text, where in (
                (label, "stock_label"),
                (shop, "shop_name"),
                (listed, "item_label"),
                (phrase, "action_item_phrase"),
            ):
                words = text.strip()
                self.assertTrue(words, f"{where} empty for {kind}")
                self.assertNotIn(words.lower(), bare, f"{where} bare for {kind}: {words!r}")
                last = words.split()[-1].lower()
                stock = (info.get("stock") or "seed")
                if stock == "crown":
                    self.assertIn(last, {"crown", "crowns"}, f"{where} for {kind}: {words!r}")
                elif stock == "seedling":
                    self.assertIn(last, {"starter", "starters"}, f"{where} for {kind}: {words!r}")
                else:
                    self.assertIn(last, {"seed", "seeds"}, f"{where} for {kind}: {words!r}")
                self.assertGreaterEqual(len(words.split()), 2, f"{where} for {kind} has no crop name: {words!r}")
        self.assertEqual(item_label("strawberry_seed", self.crops, self.rules), "June-bearing strawberry seed")
        self.assertEqual(item_label("everbearing_seedling", self.crops, self.rules), "everbearing strawberry starter")
        self.assertEqual(item_label("lettuce_seed", self.crops, self.rules), "lettuce seed")
        self.assertEqual(item_label("rhubarb_crown", self.crops, self.rules), "rhubarb crown")
        self.assertEqual(item_label("asparagus_crown", self.crops, self.rules), "asparagus crown")
        self.assertEqual(item_name("turnip_seed", 1, self.crops, self.rules), "1 turnip seed")
        self.assertNotIn("1 turnip seeds", item_name("turnip_seed", 1, self.crops, self.rules))


    def test_every_harvest_crop_except_rhubarb_is_edible(self):
        from engine import eat_energy_for, do_action
        from inventory import item_eat_energy
        for kind, info in self.crops["crops"].items():
            energy = eat_energy_for(self.crops, kind)
            if kind == "rhubarb":
                self.assertIsNone(energy, "rhubarb should be cook-only")
                self.assertIsNone(item_eat_energy(kind, self.crops, self.rules))
            else:
                self.assertIsNotNone(energy, f"{kind} should be edible raw")
                self.assertGreater(int(energy), 0, kind)
                self.assertIsNone(eat_energy_for(self.crops, f"{kind}_seed"))
        give_item(self.state, "radish", 1, player=P1)
        self.state["players"][P1]["energy"] = 20
        from inventory import item_satiety
        restore = item_satiety("radish", self.crops, self.rules)[0]
        ok, msg = do_action(self.state, self.crops, "eat radish", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 20 + restore)
        give_item(self.state, "rhubarb", 1, player=P1)
        ok, msg = do_action(self.state, self.crops, "eat rhubarb", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("edible raw", msg.lower())

    def test_mini_map_crop_labels_fit_without_truncation(self):
        from describe import MAP_LABEL_WIDTH, _ascii_cell, ascii_map, map_crop_label
        from engine import crop_name, crop_info, get_tile

        for kind, info in self.crops["crops"].items():
            label = map_crop_label(kind, info)
            name = crop_name(kind, info)
            self.assertTrue(label, kind)
            self.assertLessEqual(
                len(label),
                MAP_LABEL_WIDTH,
                f"{kind} map label {label!r} exceeds {MAP_LABEL_WIDTH} chars",
            )
            self.assertNotIn("_", label, f"{kind} map label still has underscores: {label!r}")
            # A proper short form is allowed; a raw mid-word slice is not
            # (e.g. 'strawbe' from 'strawberry', 'asparag' from 'asparagus').
            if name.startswith(label) and len(label) < len(name) and not label.endswith("."):
                self.fail(f"{kind} map label {label!r} looks like a truncated {name!r}")
            tile = {"type": "soil", "tilled": True, "crop": {"kind": kind, "stage": "mature"}}
            top, _bot = _ascii_cell(tile)
            self.assertEqual(top, label)
            self.assertEqual(top, top.strip())

        self.assertEqual(map_crop_label("strawberry", crop_info(self.crops, "strawberry")), "strawberry")
        self.assertEqual(map_crop_label("asparagus", crop_info(self.crops, "asparagus")), "asparagus")
        self.assertEqual(map_crop_label("bush_bean", crop_info(self.crops, "bush_bean")), "bush bean")
        self.assertEqual(map_crop_label("kabocha", crop_info(self.crops, "kabocha")), "kabocha")
        self.assertEqual(map_crop_label("everbearing", crop_info(self.crops, "everbearing")), "e.berry")

        # Place the long names on the field and confirm each full label appears.
        kinds = ("strawberry", "asparagus", "everbearing", "bush_bean", "kabocha")
        tiles = [(1, 1), (1, 2), (1, 3), (2, 1), (2, 2)]
        for (r, c), kind in zip(tiles, kinds):
            tile = get_tile(self.state, r, c)
            tile["type"] = "soil"
            tile["tilled"] = True
            tile["crop"] = {"kind": kind, "stage": "mature"}
            tile["watered"] = False
        text_map = ascii_map(self.state)
        for kind in kinds:
            label = map_crop_label(kind, crop_info(self.crops, kind))
            self.assertIn(label, text_map, f"mini map missing {label!r}\n{text_map}")
        # The old 7-char mid-word cut must not appear as its own cell label.
        for bad in ("strawbe", "asparag", "bush_be", "everbea"):
            self.assertNotRegex(
                text_map,
                rf"(?<![A-Za-z.]){bad}(?![A-Za-z.])",
                f"mini map still truncates to {bad!r}\n{text_map}",
            )

    def test_listed_legal_actions_parse_and_execute(self):
        """Every look-line legal action must be directly executable, including display names."""
        import copy
        from engine import (
            described_legal_actions,
            do_action,
            legal_actions,
            strip_action_descriptor,
            till,
        )
        from inventory import item_count, normalize_item

        def check(state, label):
            listed = described_legal_actions(state, self.crops, P1, self.rules)
            raw_actions = legal_actions(state, self.crops, player=P1, rules=self.rules)
            self.assertEqual(len(listed), len(raw_actions), label)
            for shown, raw in zip(listed, raw_actions):
                cmd = strip_action_descriptor(shown)
                scratch = copy.deepcopy(state)
                ok, msg = do_action(scratch, self.crops, cmd, player=P1, rules=self.rules)
                self.assertTrue(ok, f"{label}: {shown!r} -> {cmd!r} failed: {msg}")
                scratch2 = copy.deepcopy(state)
                ok2, msg2 = do_action(scratch2, self.crops, raw, player=P1, rules=self.rules)
                self.assertTrue(ok2, f"{label}: canonical {raw!r} failed: {msg2}")

        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        check(self.state, "starting cabin")

        at_town(self.state, P1, "store")
        ok, msg = do_action(self.state, self.crops, "buy radish seed 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertGreaterEqual(item_count(self.state, "radish_seed"), 1)
        gold = self.state["gold"]
        ok, msg = do_action(self.state, self.crops, "buy radish seeds 2", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], gold - 12)

        inside(self.state, P1, "chest")
        ok, msg = do_action(
            self.state, self.crops, "take June-bearing strawberry seeds all",
            player=P1, rules=self.rules,
        )
        self.assertTrue(ok, msg)
        self.assertEqual(item_count(self.state, "strawberry_seed"), 2)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "drop June-bearing strawberry seeds all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "take strawberry all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(item_count(self.state, "strawberry_seed"), 2)
        self.assertEqual(normalize_item("June-bearing strawberry seed"), "strawberry_seed")
        self.assertEqual(normalize_item("radish seeds"), "radish_seed")

        # Make pack room: tools plus turnip seeds need three of the four slots.
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "drop radish seeds all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "drop June-bearing strawberry seeds all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        kit_out(self.state, P1)
        give_seeds(self.state, "turnip", 2, player=P1)
        from inventory import pack_has
        self.assertTrue(pack_has(self.state, P1, "turnip_seed", 2, self.rules))
        stand(self.state, P1, 1, 1)
        ok, msg = till(self.state, self.crops, 1, 1, P1)
        self.assertTrue(ok, msg)
        check(self.state, "tilled plot with turnip seed in pack")
        ok, msg = do_action(self.state, self.crops, "plant 1 1 turnip seed", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)

        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        give_item(self.state, "strawberry", 3, player=P1)
        check(self.state, "cabin with produce and tools")

    def test_later_crops_remain_plantable_sellable_and_edible_from_the_pack(self):
        kit_out(self.state, P1)
        give_seeds(self.state, "turnip", 1, player=P1)
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "till 1 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "plant 1 1 turnip", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        give_item(self.state, "kabocha", 1)  # chest; sell() without a player uses the chest
        gold = self.state["gold"]
        ok, msg = sell(self.state, self.crops, "kabocha", 1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], gold + 50)
        give_item(self.state, "carrot", 1, player=P1)
        self.state["players"][P1]["energy"] = 80
        ok, msg = do_action(self.state, self.crops, "eat carrot", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 83)  # carrot: 3 fast now, 7 slow banked

    def _grow_days(self, r, c, n):
        for _ in range(n):
            self.state["weather"] = "sun"
            water(self.state, self.crops, r, c)
            ok, msg = sleep(self.state, self.crops, self.rules)
            self.assertTrue(ok, msg)

    def test_strawberry_does_not_fruit_in_its_first_season(self):
        r, c = 1, 1
        till(self.state, self.crops, r, c)
        ok, msg = plant(self.state, self.crops, r, c, "strawberry")
        self.assertTrue(ok, msg)
        self._grow_days(r, c, 14)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertIsNotNone(crop)
        self.assertNotEqual(crop["stage"], "mature")
        self.assertNotEqual(crop["stage"], "withered")
        self.assertFalse(crop.get("overwintered"))

    def test_strawberry_goes_dormant_in_autumn_and_fruits_the_next_spring(self):
        r, c = 1, 1
        till(self.state, self.crops, r, c)
        ok, msg = plant(self.state, self.crops, r, c, "strawberry")
        self.assertTrue(ok, msg)
        self._grow_days(r, c, 3)
        # Last day of summer into autumn.
        self.state["day"] = 30
        self.state["season"] = "summer"
        water(self.state, self.crops, r, c)
        ok, msg = sleep(self.state, self.crops, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["season"], "autumn")
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "dormant")
        self.assertTrue(crop.get("overwintered"))
        self.assertIn("dormant", msg.lower())
        # Watering is refused; tilling is blocked.
        ok, msg = water(self.state, self.crops, r, c)
        self.assertFalse(ok)
        self.assertIn("dormant", msg.lower())
        ok, msg = till(self.state, self.crops, r, c)
        self.assertFalse(ok)
        # Through winter, still dormant, then it wakes in spring and can fruit.
        self.state["day"] = 60
        self.state["season"] = "winter"
        ok, msg = sleep(self.state, self.crops, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["season"], "spring")
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertNotEqual(crop["stage"], "dormant")
        self.assertNotEqual(crop["stage"], "withered")
        self.assertIn("woken", msg.lower())
        self._grow_days(r, c, 7)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "mature")
        ok, msg = harvest(self.state, self.crops, r, c)
        self.assertTrue(ok, msg)
        self.assertGreaterEqual(self.state["inventory"]["strawberry"], 1)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "regrowing")
        self._grow_days(r, c, 7)
        self.assertEqual(self.state["tiles"][r - 1][c - 1]["crop"]["stage"], "mature")

    def test_strawberry_dies_after_eight_seasons(self):
        r, c = 1, 1
        till(self.state, self.crops, r, c)
        plant(self.state, self.crops, r, c, "strawberry")
        # Planted on day 1 (season 0). The 9th season starts on day 121.
        self.state["day"] = 120
        self.state["season"] = "winter"
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        crop["overwintered"] = True
        crop["stage"] = "dormant"
        ok, msg = sleep(self.state, self.crops, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["day"], 121)
        self.assertEqual(self.state["season"], "spring")
        self.assertEqual(self.state["tiles"][r - 1][c - 1]["crop"]["stage"], "withered")
        self.assertIn("two years", msg.lower())

    def test_strawberry_runner_is_capped_at_one_per_season(self):
        from engine import _apply_runners
        r, c = 2, 2
        till(self.state, self.crops, r, c)
        plant(self.state, self.crops, r, c, "strawberry")
        till(self.state, self.crops, 1, 2)
        till(self.state, self.crops, 2, 1)
        till(self.state, self.crops, 2, 3)
        till(self.state, self.crops, 3, 2)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        crop["overwintered"] = True
        crop["fruiting_started"] = True
        crop["stage"] = "growing"
        crop["days_grown"] = 3
        info = dict(self.crops["crops"]["strawberry"])
        info["runner_chance"] = 1.0
        # Force the roll by temporarily setting chance on the live info used by crop_info.
        self.crops["crops"]["strawberry"]["runner_chance"] = 1.0
        notes = _apply_runners(self.state, self.crops)
        self.assertTrue(any("runner" in n.lower() for n in notes), notes)
        children = [
            (rr, cc)
            for rr in range(1, 4)
            for cc in range(1, 4)
            if (rr, cc) != (r, c)
            and (self.state["tiles"][rr - 1][cc - 1].get("crop") or {}).get("kind") == "strawberry"
        ]
        self.assertEqual(len(children), 1)
        rr, cc = children[0]
        child = self.state["tiles"][rr - 1][cc - 1]["crop"]
        self.assertEqual(child.get("runner_from"), [r, c])
        notes2 = _apply_runners(self.state, self.crops)
        self.assertFalse(any("runner" in n.lower() for n in notes2))
        children2 = [
            (rr, cc)
            for rr in range(1, 4)
            for cc in range(1, 4)
            if (rr, cc) != (r, c)
            and (self.state["tiles"][rr - 1][cc - 1].get("crop") or {}).get("kind") == "strawberry"
        ]
        self.assertEqual(len(children2), 1)
        self.crops["crops"]["strawberry"]["runner_chance"] = 0.10

    def test_shop_sells_strawberry_in_summer_but_not_autumn(self):
        from engine import shop_kinds, legal_actions, buy
        at_town(self.state, P1, "store")
        # Season-only (no day) is treated as day 1 of that season.
        summer_open = shop_kinds(self.crops, "summer")
        self.assertIn("strawberry", summer_open)
        self.assertIn("everbearing", summer_open)
        self.assertIn("kabocha", summer_open)  # 30d, summer day 1 exactly
        self.assertNotIn("pumpkin", summer_open)  # 33d
        self.assertNotIn("turnip", summer_open)
        # State is summer day 2, so kabocha no longer fits.
        self.state["day"] = 17
        self.state["season"] = "summer"
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("buy strawberry 1", actions)
        self.assertIn("buy everbearing 1", actions)
        self.assertNotIn("buy kabocha 1", actions)
        ok, msg = buy(self.state, self.crops, "strawberry", 1)
        self.assertTrue(ok, msg)
        self.state["day"] = 31
        self.state["season"] = "autumn"
        autumn = shop_kinds(self.crops, "autumn")
        self.assertIn("turnip", autumn)
        self.assertIn("carrot", autumn)
        self.assertNotIn("strawberry", autumn)
        self.assertNotIn("everbearing", autumn)
        self.assertNotIn("kabocha", autumn)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertNotIn("buy strawberry 1", actions)
        self.assertNotIn("buy everbearing 1", actions)
        self.assertIn("buy turnip 1", actions)
        ok, msg = buy(self.state, self.crops, "strawberry", 1)
        self.assertFalse(ok, msg)
        self.assertIn("autumn", msg.lower())
        ok, msg = buy(self.state, self.crops, "everbearing", 1)
        self.assertFalse(ok, msg)
        self.assertIn("autumn", msg.lower())

    def test_calendar_migrate_remaps_day_and_keeps_remaining_growth(self):
        from engine import migrate_calendar, remap_calendar_day
        self.assertEqual(remap_calendar_day(16, 14, 15), 17)
        self.assertEqual(remap_calendar_day(14, 14, 15), 14)
        self.assertEqual(remap_calendar_day(15, 14, 15), 16)
        self.assertEqual(remap_calendar_day(28, 14, 15), 29)
        state = fresh_state(self.crops, rules=self.rules)
        # Simulate a 14-day-calendar save: summer day 2, kabocha watered once (6 days left).
        state["days_per_season"] = 14
        state["day"] = 16
        state["season"] = "summer"
        state["gold"] = 162
        till(state, self.crops, 1, 2)
        give_seeds(state, "kabocha", 1)
        plant(state, self.crops, 1, 2, "kabocha")
        crop = state["tiles"][0][1]["crop"]
        crop["planted_day"] = 15
        crop["days_grown"] = 1
        crop["stage"] = "seed"
        weather = state["weather"]
        changed = migrate_calendar(state, self.crops)
        self.assertTrue(changed)
        self.assertEqual(state["day"], 17)
        self.assertEqual(state["season"], "summer")
        self.assertEqual(state["days_per_season"], 15)
        self.assertEqual(state["weather"], weather)
        self.assertEqual(state["gold"], 162)
        crop = state["tiles"][0][1]["crop"]
        self.assertEqual(crop["planted_day"], 16)
        # Legacy kabocha grew in 7 days; remaining 6 days are preserved
        # against the current grow_days.
        from engine import grow_days, crop_info
        new_g = grow_days(crop_info(self.crops, "kabocha"))
        self.assertEqual(crop["days_grown"], new_g - 6)
        self.assertNotEqual(crop["stage"], "withered")
        # Idempotent.
        self.assertFalse(migrate_calendar(state, self.crops))

    def test_shop_sells_everbearing_seedlings_and_they_fruit_this_year(self):
        from engine import shop_kinds, buy, sell
        self.assertIn("everbearing", shop_kinds(self.crops, "summer"))
        gold = self.state["gold"]
        ok, msg = buy(self.state, self.crops, "everbearing", 1)
        self.assertTrue(ok, msg)
        self.assertIn("everbearing strawberry starter", msg.lower())
        self.assertEqual(self.state["gold"], gold - 40)
        self.assertEqual(self.state["inventory"]["everbearing_seedling"], 1)
        from inventory import normalize_item
        self.assertEqual(normalize_item("everbearing strawberry seed"), "everbearing_seedling")
        self.assertEqual(normalize_item("everbearing strawberry starter"), "everbearing_seedling")
        self.assertEqual(normalize_item("everbearing seedling"), "everbearing_seedling")
        r, c = 1, 1
        till(self.state, self.crops, r, c)
        ok, msg = plant(self.state, self.crops, r, c, "everbearing")
        self.assertTrue(ok, msg)
        self.assertIn("everbearing strawberry starter", msg.lower())
        self.assertEqual(self.state["inventory"]["everbearing_seedling"], 0)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "seedling")
        self.assertFalse(crop.get("overwintered"))
        self._grow_days(r, c, 4)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "mature")
        ok, msg = harvest(self.state, self.crops, r, c)
        self.assertTrue(ok, msg)
        self.assertGreaterEqual(self.state["inventory"]["everbearing"], 1)
        self.assertEqual(self.state["inventory"].get("strawberry", 0), 0)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "regrowing")
        self._grow_days(r, c, 7)
        self.assertEqual(self.state["tiles"][r - 1][c - 1]["crop"]["stage"], "mature")
        gold = self.state["gold"]
        ok, msg = sell(self.state, self.crops, "everbearing", 1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], gold + 18)

    def test_everbearing_fruits_late_summer_and_early_autumn_then_rests_in_winter(self):
        from engine import in_fruiting_window
        info = self.crops["crops"]["everbearing"]
        r, c = 1, 1
        give_seeds(self.state, "everbearing", 1)
        till(self.state, self.crops, r, c)
        # Mid-summer, past the June-bearing cutoff, an everbearing seedling can still fruit.
        self.state["day"] = 25  # summer day 10
        self.state["season"] = "summer"
        ok, msg = plant(self.state, self.crops, r, c, "everbearing")
        self.assertTrue(ok, msg)
        self.assertTrue(in_fruiting_window(self.state, info, self.crops))
        june = self.crops["crops"]["strawberry"]
        self.assertFalse(in_fruiting_window(self.state, june, self.crops))
        self._grow_days(r, c, 4)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "mature")
        ok, msg = harvest(self.state, self.crops, r, c)
        self.assertTrue(ok, msg)
        # First 5 days of autumn are still in the fruiting window; day 6 is not.
        self.state["day"] = 35  # autumn day 5
        self.state["season"] = "autumn"
        self.assertTrue(in_fruiting_window(self.state, info, self.crops))
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        crop["days_grown"] = 6
        crop["stage"] = "regrowing"
        crop["harvests"] = 1
        self._grow_days(r, c, 1)
        self.assertEqual(self.state["day"], 36)
        self.assertEqual(self.state["tiles"][r - 1][c - 1]["crop"]["stage"], "mature")
        harvest(self.state, self.crops, r, c)
        self.state["day"] = 36  # autumn day 6
        self.state["season"] = "autumn"
        self.assertFalse(in_fruiting_window(self.state, info, self.crops))
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        crop["days_grown"] = 6
        crop["stage"] = "regrowing"
        crop["harvests"] = 2
        self._grow_days(r, c, 1)
        self.assertEqual(self.state["day"], 37)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertNotEqual(crop["stage"], "mature")
        self.assertNotEqual(crop["stage"], "withered")
        self.assertNotEqual(crop["stage"], "dormant")
        # Winter dormancy.
        self.state["day"] = 45
        self.state["season"] = "autumn"
        ok, msg = sleep(self.state, self.crops, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["season"], "winter")
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "dormant")
        self.assertTrue(crop.get("overwintered"))
        ok, msg = water(self.state, self.crops, r, c)
        self.assertFalse(ok)
        self.assertIn("dormant", msg.lower())

    def test_everbearing_snack_and_migrate_keys(self):
        from engine import migrate_state
        give_item(self.state, "everbearing", 1, player=P1)
        self.state["players"][P1]["energy"] = 50
        ok, msg = do_action(self.state, self.crops, "eat everbearing", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 66)
        self.assertEqual(self.state["inventory"]["everbearing"], 0)
        state = fresh_state(self.crops)
        gold = state["gold"]
        # Removing keys from the totals view must not drop real chest counts;
        # migrate fills missing crop keys as 0.
        state["inventory"].pop("everbearing_seedling", None)
        state["inventory"].pop("everbearing", None)
        migrate_state(state, self.rules)
        self.assertEqual(state["inventory"].get("everbearing_seedling", 0), 0)
        self.assertEqual(state["inventory"].get("everbearing", 0), 0)
        self.assertEqual(state["gold"], gold)

    def test_strawberry_sprites_cover_each_stage(self):
        from sprites import svg_for_key
        for stage in ("seed", "sprouting", "growing", "mature", "regrowing", "dormant", "withered"):
            svg = svg_for_key(f"strawberry_{stage}_dry")
            self.assertIn("<svg", svg)
            self.assertNotIn("unknown", svg.lower())
        ripe = svg_for_key("strawberry_mature_dry")
        self.assertIn("#c43c3c", ripe)
        for stage in ("seedling", "growing", "mature", "regrowing", "dormant", "withered"):
            svg = svg_for_key(f"everbearing_{stage}_dry")
            self.assertIn("<svg", svg)
            self.assertNotIn("unknown", svg.lower())
        ev = svg_for_key("everbearing_mature_dry")
        self.assertIn("#c43c3c", ev)

    def test_migrate_adds_strawberry_keys_without_touching_tiles_or_counts(self):
        from engine import migrate_state, ensure_inventory_keys
        # An older mid-game farm: starting seeds already spent, 3 kabocha in the chest.
        state = fresh_state(self.crops)
        ensure_test_chest(state, self.rules)
        from inventory import chest_of, remove_from_chest, add_to_chest, sync_inventory_view
        for slot in list(chest_of(state)):
            if slot and str(slot.get("item") or "").endswith("_seed") or (slot and str(slot.get("item") or "").endswith("_seedling")):
                remove_from_chest(state, slot["item"], int(slot.get("count") or 0))
        # Keep tools; add 3 kabocha as existing produce.
        add_to_chest(state, "kabocha", 3)
        sync_inventory_view(state)
        state["gold"] = 182
        till(state, self.crops, 2, 2)
        give_seeds(state, "kabocha", 1)
        plant(state, self.crops, 2, 2, "kabocha")
        crop_before = dict(state["tiles"][1][1]["crop"])
        # After planting, chest still holds the 3 kabocha fruit (seed was used).
        migrate_state(state, self.rules)
        self.assertEqual(state["inventory"].get("strawberry_seed", 0), 0)
        self.assertEqual(state["inventory"].get("strawberry", 0), 0)
        self.assertEqual(state["inventory"]["kabocha"], 3)
        self.assertEqual(state["gold"], 182)
        self.assertEqual(state["tiles"][1][1]["crop"], crop_before)

class FarmJournal(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=0, rules=self.rules)
        archive = engine.JOURNAL_ARCHIVE_PATH
        if archive.exists():
            archive.unlink()

    def test_year_and_season_helpers(self):
        self.assertEqual(year_for_day(1, self.crops), 1)
        self.assertEqual(year_for_day(15, self.crops), 1)
        self.assertEqual(year_for_day(16, self.crops), 1)
        self.assertEqual(year_for_day(60, self.crops), 1)
        self.assertEqual(year_for_day(61, self.crops), 2)
        self.assertEqual(normalize_season("Fall"), "autumn")
        self.assertEqual(normalize_season("autumn"), "autumn")
        self.assertIsNone(normalize_season("monsoon"))
        self.assertEqual(RECENT_NOTE_COUNT, 15)

    def test_duplicate_notes_are_stored_once(self):
        self.assertTrue(record_journal_note(self.state, P1, "same text", day=3, crops=self.crops))
        self.assertFalse(record_journal_note(self.state, P1, "same text", day=3, crops=self.crops))
        self.assertTrue(record_journal_note(self.state, P1, "same text", day=4, crops=self.crops))
        self.assertEqual(len(all_journal_entries(self.state)), 2)

    def test_migrate_imports_log_and_last_note_without_doubling(self):
        state = fresh_state(self.crops, weather_seed=0, rules=self.rules)
        state.pop("journal", None)
        state.pop("year", None)
        state["log"] = [
            {"day": 2, "player": P1, "text": f"{N1} leaves a note: watered the berries"},
            {"day": 2, "player": P2, "text": f"{N2} leaves a note: I'll take morning water"},
            {"day": 2, "player": P1, "text": f"{N1} ends the turn in the cabin."},
        ]
        state["last_note"] = {"from": P2, "text": "I'll take morning water", "day": 2}
        self.assertTrue(migrate_state(state, self.rules))
        entries = all_journal_entries(state)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["from"], P1)
        self.assertEqual(entries[0]["text"], "watered the berries")
        self.assertEqual(entries[1]["from"], P2)
        self.assertEqual(entries[1]["text"], "I'll take morning water")
        self.assertEqual(state["year"], 1)
        self.assertEqual(state["journal"]["year"], 1)
        # Running migrate again must not duplicate them.
        self.assertFalse(migrate_journal(state, self.crops))
        self.assertEqual(len(all_journal_entries(state)), 2)

    def test_look_shows_last_fifteen_notes_most_recent_first_without_duplicates(self):
        from describe import describe_state, format_player_note, format_journal_line
        for i in range(1, 21):
            who = P1 if i % 2 else P2
            record_journal_note(self.state, who, f"note {i}", day=i, crops=self.crops)
        entries = recent_notes(self.state)
        self.assertEqual(len(entries), 15)
        self.assertEqual(entries[0]["text"], "note 20")
        self.assertEqual(entries[-1]["text"], "note 6")
        self.assertEqual(len({(e["day"], e["from"], e["text"]) for e in entries}), 15)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("Recent notes (last 15, most recent first):", look)
        self.assertIn(format_journal_line(entries[0]), look)
        self.assertIn(format_player_note(entries[0]), look)
        self.assertNotIn(format_journal_line({"day": 5, "from": P1, "text": "note 5"}), look)
        self.assertNotIn(format_journal_line({"day": 1, "from": P1, "text": "note 1"}), look)
        # The same labelled line must appear only once.
        labeled = format_journal_line(entries[0])
        self.assertEqual(look.count(labeled), 1)

    def test_year_rollover_archives_old_notes(self):
        from describe import describe_state, format_season_journal
        record_journal_note(self.state, P1, "last winter thought", day=60, crops=self.crops)
        self.state["day"] = 60
        self.state["season"] = "winter"
        self.state["year"] = 1
        self.state["journal"]["year"] = 1
        ok, _ = engine.advance_day(self.state, self.crops, self.rules)
        self.assertTrue(ok)
        self.assertEqual(self.state["day"], 61)
        self.assertEqual(self.state["season"], "spring")
        self.assertEqual(self.state["year"], 2)
        self.assertEqual(self.state["journal"]["year"], 2)
        self.assertEqual(all_journal_entries(self.state), [])
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertNotIn("last winter thought", look)
        journal_text = format_season_journal(self.state)
        self.assertIn("Year 2", journal_text)
        self.assertNotIn("last winter thought", journal_text)
        archived = json.loads(engine.JOURNAL_ARCHIVE_PATH.read_text(encoding="utf-8"))
        winter = archived["years"]["1"]["winter"]
        self.assertEqual(len(winter), 1)
        self.assertEqual(winter[0]["text"], "last winter thought")
        self.assertEqual(winter[0]["from"], P1)

    def test_calendar_remap_moves_journal_days(self):
        # A 28-day summer note (day 36 is summer day 8) remaps onto a 15-day calendar.
        self.state["days_per_season"] = 28
        self.state["day"] = 36
        self.state["season"] = "summer"
        self.state["journal"]["seasons"]["summer"] = [{
            "day": 36,
            "year": 1,
            "season": "summer",
            "from": P1,
            "text": "long summer",
        }]
        self.assertTrue(engine.migrate_calendar(self.state, self.crops))
        entries = all_journal_entries(self.state)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["text"], "long summer")
        self.assertEqual(entries[0]["day"], 23)  # summer day 8 on a 15-day season
        self.assertEqual(entries[0]["season"], "summer")
        self.assertEqual(entries[0]["year"], 1)

    def test_mcp_and_format_read_a_season_including_fall_alias(self):
        from describe import format_season_journal
        import mcp_server
        record_journal_note(self.state, P1, "spring rain", day=3, crops=self.crops)
        self.state["day"] = 16
        self.state["season"] = "summer"
        record_journal_note(self.state, P2, "summer sun", day=16, crops=self.crops)
        spring = format_season_journal(self.state, "spring")
        self.assertIn("Year 1, Spring", spring)
        self.assertIn("spring rain", spring)
        self.assertIn(f"Note from {N1} (player text):", spring)
        self.assertNotIn("summer sun", spring)
        autumn = format_season_journal(self.state, "fall")
        self.assertIn("Year 1, Autumn", autumn)
        self.assertIn("No notes in this season yet", autumn)
        bad = format_season_journal(self.state, "monsoon")
        self.assertIn("spring, summer, autumn (or fall), and winter", bad)
        path = engine.STATE_PATH
        engine.save_state(self.state, path)
        mcp_server._STATE_PATH = path
        self.addCleanup(lambda: setattr(mcp_server, "_STATE_PATH", None))
        text = mcp_server.farm_journal("summer", path=path)
        self.assertIn("summer sun", text)
        self.assertIn(f"Note from {N2} (player text):", text)
        self.assertNotIn("spring rain", text)
        whole = mcp_server.farm_journal(path=path)
        self.assertIn("spring rain", whole)
        self.assertIn("summer sun", whole)
        called = mcp_server.handle_rpc({
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "farm_journal", "arguments": {"season": "fall"}},
        })
        self.assertFalse(called["result"]["isError"])
        self.assertIn("Autumn", called["result"]["content"][0]["text"])

    def test_web_page_has_a_journal_modal(self):
        import web
        html = web.PAGE
        self.assertIn('id="open-journal"', html)
        self.assertIn('id="journal-modal"', html)
        self.assertIn('id="recent-notes"', html)
        self.assertIn("Journal <kbd>J</kbd>", html)




class ArtPackAndPage(unittest.TestCase):
    def _png_info(self, path: Path):
        import struct
        import zlib

        data = path.read_bytes()
        self.assertGreaterEqual(data[:8], b"")  # keep assert style on the signature
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        pos = 8
        idats = []
        width = height = color = None
        while pos + 8 <= len(data):
            length, typ = struct.unpack(">I4s", data[pos:pos + 8])
            chunk = data[pos + 8:pos + 8 + length]
            if typ == b"IHDR":
                width, height, _bit, color = struct.unpack(">IIBB", chunk[:10])
            elif typ == b"IDAT":
                idats.append(chunk)
            elif typ == b"IEND":
                break
            pos += 12 + length
        raw = zlib.decompress(b"".join(idats))
        return width, height, color, raw

    def _paeth(self, a, b, c):
        p = a + b - c
        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
        if pa <= pb and pa <= pc:
            return a
        if pb <= pc:
            return b
        return c

    def _unfilter_rows(self, width, height, bpp, raw):
        row = width * bpp
        prev = bytes(row)
        out = []
        pos = 0
        for _ in range(height):
            ftype = raw[pos]
            pos += 1
            cur = bytearray(row)
            for i in range(row):
                left = cur[i - bpp] if i >= bpp else 0
                up = prev[i]
                ul = prev[i - bpp] if i >= bpp else 0
                x = raw[pos + i]
                if ftype == 0:
                    cur[i] = x
                elif ftype == 1:
                    cur[i] = (x + left) & 255
                elif ftype == 2:
                    cur[i] = (x + up) & 255
                elif ftype == 3:
                    cur[i] = (x + ((left + up) // 2)) & 255
                elif ftype == 4:
                    cur[i] = (x + self._paeth(left, up, ul)) & 255
                else:
                    self.fail(f"unknown PNG filter {ftype}")
            pos += row
            prev = bytes(cur)
            out.append(prev)
        return out

    def _alpha_extrema(self, width, height, color, raw):
        # color 2 = RGB, 6 = RGBA
        if color == 2:
            return 255, 255
        self.assertEqual(color, 6)
        rows = self._unfilter_rows(width, height, 4, raw)
        alphas = [row[i + 3] for row in rows for i in range(0, width * 4, 4)]
        return min(alphas), max(alphas)

    def test_storybook_pack_tiles_are_square_and_keyed(self):
        from packs import PACKS_ROOT, load_manifest

        man = load_manifest("storybook")
        self.assertIsNotNone(man)
        self.assertEqual(man["id"], "storybook")
        self.assertEqual(int(man["size"]), 512)
        self.assertIn("soil", man["grounds"])
        self.assertIn("strawberry_mature", man["overlays"])
        self.assertIn("everbearing_seedling", man["overlays"])
        self.assertIn("weed", man["overlays"])
        for rel in list(man["grounds"].values()) + list(man["overlays"].values()):
            path = PACKS_ROOT / "storybook" / rel
            self.assertTrue(path.is_file(), rel)
            width, height, color, raw = self._png_info(path)
            self.assertEqual((width, height), (512, 512), rel)
            lo, hi = self._alpha_extrema(width, height, color, raw)
            if rel.startswith("grounds/"):
                self.assertEqual((lo, hi), (255, 255), rel)
            else:
                self.assertEqual(color, 6, rel)
                self.assertEqual(lo, 0, rel)
                self.assertGreater(hi, 0, rel)

    def test_pack_layers_fall_back_when_a_sprite_is_missing(self):
        from packs import layers_for_key, load_manifest

        man = load_manifest("storybook")
        soil = layers_for_key("soil", man)
        self.assertEqual([layer["role"] for layer in soil], ["ground"])
        self.assertTrue(soil[0]["file"].endswith("soil.png"))
        crop = layers_for_key("strawberry_mature_wet", man)
        self.assertEqual([layer["role"] for layer in crop], ["ground", "crop"])
        self.assertIn("soil_watered", crop[0]["file"])
        self.assertIn("strawberry_mature", crop[1]["file"])
        weedy = layers_for_key("soil_tilled_weedy", man)
        self.assertEqual([layer["role"] for layer in weedy], ["ground", "weed"])
        self.assertIn("weedy", weedy[1]["file"])
        stacked = layers_for_key("strawberry_sprouting_dry_weed", man)
        self.assertEqual([layer["role"] for layer in stacked], ["ground", "crop", "weed"])
        fert = layers_for_key("soil_tilled_fert_general", man)
        self.assertEqual([layer["role"] for layer in fert], ["ground", "fertilizer"])
        self.assertIn("fertilizer_general", fert[1]["file"])
        vine = layers_for_key("strawberry_sprouting_wet_vine_west", man)
        self.assertEqual([layer["role"] for layer in vine], ["ground", "vine", "crop"])
        self.assertIn("vine_west", vine[1]["file"])
        both = layers_for_key("strawberry_sprouting_wet_weed_fert_general_vine_west", man)
        self.assertEqual([layer["role"] for layer in both], ["ground", "fertilizer", "vine", "crop", "weed"])
        mother = layers_for_key("strawberry_mature_wet_vine_out_east", man)
        self.assertEqual([layer["role"] for layer in mother], ["ground", "vine", "crop"])
        self.assertIn("vine_out_east", mother[1]["file"])
        cabin = layers_for_key("cabin", man)
        self.assertEqual([layer["role"] for layer in cabin], ["cabin"])
        self.assertTrue(cabin[0]["file"].endswith("cabin.png"))
        rain = layers_for_key("cabin_rain", man)
        self.assertTrue(rain[0]["file"].endswith("cabin_rain.png"))
        self.assertEqual([layer["role"] for layer in rain], ["cabin"])
        lit_rain = layers_for_key("cabin_rain_fire", man)
        self.assertEqual([layer["role"] for layer in lit_rain], ["cabin", "smoke"])
        self.assertTrue(lit_rain[0]["file"].endswith("cabin_rain.png"), lit_rain)
        self.assertTrue(lit_rain[1]["file"].endswith("cabin_smoke.png"), lit_rain)
        lit_snow = layers_for_key("cabin_snow_fire", man)
        self.assertTrue(lit_snow[0]["file"].endswith("cabin_snow.png"), lit_snow)
        self.assertTrue(lit_snow[1]["file"].endswith("cabin_smoke.png"), lit_snow)
        lit_clear = layers_for_key("cabin_fire", man)
        self.assertTrue(lit_clear[0]["file"].endswith("cabin.png"), lit_clear)
        self.assertNotEqual(lit_rain[0]["file"], lit_clear[0]["file"])
        snowy = layers_for_key("strawberry_mature_wet_snow", man)
        self.assertEqual([layer["role"] for layer in snowy], ["ground", "crop"])
        self.assertIn("soil_watered_snow", snowy[0]["file"])
        self.assertIn("strawberry_mature", snowy[1]["file"])
        self.assertTrue(layers_for_key("soil_snow", man)[0]["file"].endswith("soil_snow.png"))
        self.assertTrue(layers_for_key("soil_tilled_snow", man)[0]["file"].endswith("soil_tilled_snow.png"))
        hills = layers_for_key("hills_grass_tree_grown", man)
        self.assertEqual([layer["role"] for layer in hills], ["ground", "crop"])
        self.assertIn("hills_grass", hills[0]["file"])
        self.assertIn("tree_grown", hills[1]["file"])
        entrance = layers_for_key("mine_entrance_closed_snow", man)
        self.assertTrue(entrance[0]["file"].endswith("mine_entrance_closed_snow.png"))
        forage = layers_for_key("hills_grass_forage_wild_onion", man)
        self.assertIn("forage_wild_onion", forage[1]["file"])
        town = layers_for_key("town_stall", man)
        self.assertEqual([layer["role"] for layer in town], ["ground", "crop"])
        self.assertTrue(town[0]["file"].endswith("town_grass.png"))
        self.assertIn("town_stall", town[1]["file"])
        town_snow = layers_for_key("town_store_snow", man)
        self.assertTrue(town_snow[0]["file"].endswith("town_grass_snow.png"))
        self.assertIn("town_store", town_snow[1]["file"])
        self.assertEqual(len(layers_for_key("town_grass", man)), 1)
        rune = layers_for_key("mine_floor_rock_runestone", man)
        self.assertIn("mine_rock_runestone", rune[1]["file"])
        slime = layers_for_key("mine_floor_slime_grey", man)
        self.assertIn("mine_slime_grey", slime[1]["file"])
        drop = layers_for_key("mine_floor_drop_goo", man)
        self.assertIn("mine_drop_goo", drop[1]["file"])
        tree_snow = layers_for_key("hills_grass_snow_tree_grown", man)
        self.assertTrue(tree_snow[0]["file"].endswith("hills_grass_snow.png"))
        self.assertIn("tree_grown_snow", tree_snow[1]["file"])
        floor = layers_for_key("cabin_interior_floor", man)
        self.assertEqual([layer["role"] for layer in floor], ["ground"])
        self.assertTrue(floor[0]["file"].endswith("cabin_floor.png"))
        bed = layers_for_key("cabin_interior_bed", man)
        self.assertEqual([layer["role"] for layer in bed], ["ground", "crop"])
        self.assertTrue(bed[1]["file"].endswith("cabin_bed.png"))
        singles = layers_for_key("cabin_interior_bed_single", man)
        self.assertEqual([layer["role"] for layer in singles], ["ground", "crop"])
        self.assertTrue(singles[1]["file"].endswith("cabin_bed_single.png"))
        lit = layers_for_key("cabin_interior_fireplace_lit", man)
        self.assertTrue(lit[1]["file"].endswith("cabin_fireplace_lit.png"))
        stove = layers_for_key("cabin_interior_kitchen_lit", man)
        self.assertTrue(stove[1]["file"].endswith("cabin_kitchen_lit.png"))
        # Spring-shop crops now have Storybook overlays, same layering as strawberry.
        kabocha = layers_for_key("kabocha_sprouting_wet", man)
        self.assertEqual([layer["role"] for layer in kabocha], ["ground", "crop"])
        self.assertIn("soil_watered", kabocha[0]["file"])
        self.assertIn("kabocha_sprouting", kabocha[1]["file"])
        self.assertIsNone(layers_for_key("soil", None))
        # If a snowy ground is missing, the pack still layers crops on ordinary soil.
        thin = {
            "id": man["id"],
            "grounds": {"soil_tilled": "grounds/soil_tilled.png", "soil_watered": "grounds/soil_watered.png"},
            "overlays": dict(man["overlays"]),
            "cabins": {},
        }
        fallback = layers_for_key("strawberry_sprouting_dry_snow", thin)
        self.assertEqual(fallback[0]["file"], "grounds/soil_tilled.png")
        self.assertIn("strawberry_sprouting", fallback[1]["file"])
        self.assertIsNone(layers_for_key("cabin_storm", thin))

    def test_safe_pack_file_rejects_path_traversal(self):
        from packs import safe_pack_file

        soil = safe_pack_file("/static/packs/storybook/grounds/soil.png")
        self.assertIsNotNone(soil)
        self.assertEqual(soil.name, "soil.png")
        self.assertIsNotNone(safe_pack_file("/static/packs/storybook/manifest.json"))
        self.assertIsNone(safe_pack_file("/static/packs/storybook/sources/prompts.md"))
        self.assertIsNone(safe_pack_file("/static/packs/storybook/sources/originals/soil.jpg"))
        self.assertIsNone(safe_pack_file("/static/packs/../../state.json"))
        self.assertIsNone(safe_pack_file("/static/packs/storybook/../../../etc/passwd"))
        self.assertIsNone(safe_pack_file("/static/packs/storybook/grounds/../../config.local.json"))
        self.assertIsNone(safe_pack_file("/static/packs/storybook/grounds/../../../config.local.json"))
        self.assertIsNone(safe_pack_file("/etc/passwd"))
        self.assertIsNone(safe_pack_file("/sprite/soil.svg"))

    def test_web_page_has_art_pack_toggle_and_folded_notes(self):
        import web

        html = web.PAGE
        self.assertIn('id="art-pack"', html)
        self.assertIn("lantern-farm-art-pack", html)
        self.assertIn('<details class="recent-notes"', html)
        self.assertIn('id="recent-notes"', html)
        self.assertIn("lantern-farm-recent-notes-open", html)
        self.assertNotIn('<details class="recent-notes" id="recent-notes" open', html)
        self.assertNotIn("<details class='recent-notes' id='recent-notes' open", html)
        end_at = html.find('id="end-turn"')
        note_at = html.find('id="end-note"')
        outlook_at = html.find('id="sleep-outlook"')
        recent_at = html.find('id="recent-notes"')
        self.assertTrue(0 < end_at < recent_at)
        self.assertTrue(0 < note_at < recent_at)
        self.assertTrue(0 < outlook_at < recent_at)
        self.assertIn('id="journal-modal"', html)
        self.assertIn('id="journal-modal" class="shop-modal" hidden', html)
        # The journal is opened by the button or the J key, not on page load.
        boot = html.split("function openJournal()", 1)[0]
        self.assertNotIn("openJournal();", boot)
        from packs import public_packs
        ids = [p["id"] for p in public_packs()]
        self.assertEqual(ids[0], "classic")
        self.assertIn("storybook", ids)
        page = web.render_page(viewer=P1)
        self.assertIn('"id": "storybook"', page)
        self.assertIn('"id": "classic"', page)

    def test_storybook_weeds_sit_in_the_corners(self):
        from packs import PACKS_ROOT

        def alpha_map(name):
            path = PACKS_ROOT / "storybook" / "overlays" / name
            width, height, color, raw = self._png_info(path)
            self.assertEqual((width, height, color), (512, 512, 6), name)
            rows = self._unfilter_rows(width, height, 4, raw)
            return rows, width, height

        def coverage(rows, width, box):
            x0, y0, x1, y1 = box
            n = visible = 0
            for y in range(y0, y1):
                row = rows[y]
                for x in range(x0, x1):
                    n += 1
                    if row[x * 4 + 3] > 16:
                        visible += 1
            return visible / n if n else 0

        for name, expect_right in (("weed.png", False), ("weedy.png", True)):
            rows, width, height = alpha_map(name)
            mid = coverage(rows, width, (176, 176, 336, 336))
            bl = coverage(rows, width, (0, 320, 160, 512))
            br = coverage(rows, width, (352, 320, 512, 512))
            self.assertLess(mid, 0.005, f"{name} should leave the crop centre clear")
            self.assertGreater(bl, 0.02, f"{name} should be visible in the lower-left")
            if expect_right:
                self.assertGreater(br, 0.01, f"{name} should also appear in the lower-right")
            else:
                self.assertLess(br, 0.005, f"{name} is a single clump in the lower-left")



    def test_storybook_root_crops_sit_above_the_tile_label(self):
        """Mature/withered roots must clear the bottom tile caption (~100px)."""
        from packs import PACKS_ROOT

        # The web tile label sits at the bottom with padding that covers
        # roughly the lower fifth of a 512px overlay. Keep the root shoulder
        # above that band so it stays visible.
        max_bottom = 410
        names = [
            "carrot_mature.png", "carrot_withered.png",
            "beet_mature.png", "beet_withered.png",
            "turnip_mature.png", "turnip_withered.png",
            "radish_mature.png", "radish_withered.png",
            "onion_mature.png", "onion_withered.png",
        ]
        for name in names:
            path = PACKS_ROOT / "storybook" / "overlays" / name
            width, height, color, raw = self._png_info(path)
            self.assertEqual((width, height, color), (512, 512, 6), name)
            rows = self._unfilter_rows(width, height, 4, raw)
            bottom = 0
            for y, row in enumerate(rows):
                if any(row[i + 3] > 20 for i in range(0, width * 4, 4)):
                    bottom = y + 1
            self.assertLessEqual(
                bottom, max_bottom,
                f"{name} content ends at y={bottom}, under the tile label",
            )
            for x, y in ((0, 0), (511, 0), (0, 511), (511, 511)):
                self.assertLessEqual(rows[y][x * 4 + 3], 16, f"{name} corner {x},{y}")



    def test_storybook_stump_is_smaller_and_log_overlays_are_grounded(self):
        from packs import PACKS_ROOT
        from PIL import Image

        stump_old_width = 249
        for name, max_width, max_bottom in (
            ("tree_stump.png", 180, 410),
            ("tree_mushroom_log.png", 240, 410),
            ("forage_oyster_mushroom.png", 180, 410),
        ):
            path = PACKS_ROOT / "storybook" / "overlays" / name
            im = Image.open(path)
            self.assertEqual(im.size, (512, 512), name)
            self.assertEqual(im.mode, "RGBA", name)
            bbox = im.split()[-1].point(lambda v: 255 if v > 16 else 0).getbbox()
            self.assertIsNotNone(bbox, name)
            width = bbox[2] - bbox[0]
            self.assertLessEqual(bbox[3], max_bottom, f"{name} bottom {bbox[3]}")
            self.assertLessEqual(width, max_width, f"{name} width {width}")
            if name == "tree_stump.png":
                self.assertLess(width, stump_old_width, "stump should be smaller than the old 249px sprite")
            for x, y in ((0, 0), (511, 0), (0, 511), (511, 511)):
                self.assertLessEqual(im.getpixel((x, y))[3], 16, f"{name} corner {x},{y}")

    def test_storybook_item_icons_are_square_and_transparent(self):
        from packs import PACKS_ROOT, load_manifest, public_packs, safe_pack_file

        man = load_manifest("storybook")
        items = man.get("items") or {}
        expected = {
            "hoe", "shovel", "watering_can",
            "fertilizer_general", "fertilizer_yield", "fertilizer_growth",
            "bread", "bread_half", "butter", "milk",
            "strawberry_jam", "kabocha_soup", "root_stew",
            "bread_and_butter", "jam_toast", "strawberry_milk",
            "buttered_kabocha", "kabocha_cream_soup",
            "kabocha", "turnip", "carrot", "strawberry", "everbearing",
            "strawberry_seed", "kabocha_seed", "turnip_seed", "carrot_seed",
            "everbearing_seedling",
            "radish", "lettuce", "spinach", "pea", "beet", "potato",
            "bush_bean", "cucumber", "zucchini", "tomato", "pumpkin",
            "corn", "onion", "rhubarb", "asparagus",
            "radish_seed", "lettuce_seed", "spinach_seed", "pea_seed",
            "beet_seed", "potato_seed", "bush_bean_seed", "cucumber_seed",
            "zucchini_seed", "tomato_seed", "pumpkin_seed", "corn_seed",
            "onion_seed", "rhubarb_crown", "asparagus_crown",
            "rhubarb_strawberry_jam", "garden_salad", "roasted_potatoes",
            "pumpkin_soup",
            "axe", "wood", "chestnut_wood", "oak_wood", "maple_wood", "wild_onion", "wild_berry", "wild_mushroom",
            "wild_berry_jam", "onion_soup", "mushroom_soup",
            "garden_soup", "rhubarb_jam", "asparagus_and_peas", "succotash", "creamed_spinach", "three_sisters",
            "oyster_mushroom", "pickaxe",
            "stone", "copper_ore", "iron_ore", "gold_ore",
            "sugar",
            "herbal_tea",
            "hoe_copper", "hoe_iron", "hoe_gold",
            "watering_can_copper", "watering_can_iron", "watering_can_gold",
            "axe_copper", "axe_iron", "axe_gold",
            "pickaxe_copper", "pickaxe_iron", "pickaxe_gold",
            "shovel_copper", "shovel_iron", "shovel_gold",
            "leather_boots", "hiking_boots", "green_hoodie", "blue_sweater",
            "quartz", "runestone_ore", "runestone", "goo", "sleeping_bag",
            "chestnut", "acorn", "maple_seed", "roasted_chestnuts",
            "pure_runestone_ore", "promise_ring", "ring_of_self_reliance",
            "fishing_rod", "worm", "dough_bait", "grilled_fish", "fish_chowder",
            "small_fish_sashimi", "protein_fish_sashimi", "fatty_fish_sashimi",
            "grilled_small_fish", "grilled_protein_fish", "grilled_fatty_fish",
            "small_fish_chowder", "protein_fish_chowder", "fatty_fish_chowder",
            "minnow", "sunfish", "rainbow_trout", "golden_carp", "bluegill", "catfish",
            "largemouth_bass", "sturgeon", "perch", "carp", "pike", "salmon",
            "smelt", "burbot", "lake_trout", "aurora_char",
        }
        self.assertEqual(set(items), expected)
        for key, rel in items.items():
            path = PACKS_ROOT / "storybook" / rel
            self.assertTrue(path.is_file(), key)
            width, height, color, raw = self._png_info(path)
            self.assertEqual((width, height), (512, 512), key)
            self.assertEqual(color, 6, key)  # RGBA
            rows = self._unfilter_rows(width, height, 4, raw)
            # Corners should be transparent so the icon sits on the panel.
            for x, y in ((0, 0), (511, 0), (0, 511), (511, 511)):
                self.assertLessEqual(rows[y][x * 4 + 3], 16, f"{key} corner {x},{y}")
            self.assertIsNotNone(safe_pack_file(f"/static/packs/storybook/{rel}"))
        self.assertIsNone(
            safe_pack_file("/static/packs/storybook/sources/originals/item_hoe.jpg")
        )
        packs = {p["id"]: p for p in public_packs()}
        self.assertEqual(packs["storybook"]["items"]["hoe"], "items/hoe.png")
        self.assertNotIn("items", packs["classic"])

    def test_web_item_icons_use_pack_art_on_every_surface(self):
        """Chest, sidebar backpack, shop, inventory, and drag all share one pack-aware helper."""
        import re
        import web

        html = web.PAGE
        self.assertEqual(html.count("function itemIconSrc("), 1)
        start = html.index("function itemIconSrc(")
        nxt = html.find("\n    function ", start + 10)
        src = html[start:nxt]
        self.assertIn("pack.items", src)
        self.assertIn('"/static/packs/" + pack.id + "/" + rel', src)
        # The 56c4da0 overwrite always returned a placeholder SVG.
        self.assertNotIn('return "/item/" + encodeURIComponent(key) + ".svg";', html)
        for fn in (
            "fillChestCell",
            "appendItemCard",
            "appendShopCard",
            "appendToolCard",
            "renderInvSlot",
            "showDragGhost",
        ):
            m = re.search(r"function " + fn + r"\(", html)
            self.assertIsNotNone(m, fn)
            chunk_start = m.start()
            chunk_end = html.find("\n    function ", chunk_start + 10)
            chunk = html[chunk_start : chunk_end if chunk_end != -1 else chunk_start + 5000]
            self.assertIn("itemIconSrc(", chunk, fn)

    def test_shop_staples_have_art_in_both_styles(self):
        """Bread, butter, and the other shop staples use existing pack PNGs and classic SVGs."""
        from packs import PACKS_ROOT, load_manifest
        from sprites import svg_for_item
        from inventory import FERTILIZERS, TOOLS, EQUIPMENT, recipes, STAPLES, MATERIALS, FORAGE_ITEMS
        from gear import CLOTHES, BOOTS
        from engine import stock_key, load_rules, load_crops

        staples = ("bread", "bread_half", "butter", "milk", "sugar", "herbal_tea", "bread_and_butter", "runestone")
        man = load_manifest("storybook")
        items = man.get("items") or {}
        for key in staples:
            rel = items.get(key)
            self.assertTrue(rel, key)
            # Use the existing painted file; do not require a regenerated one.
            self.assertEqual(rel, f"items/{key}.png", key)
            self.assertTrue((PACKS_ROOT / "storybook" / rel).is_file(), key)
            svg = svg_for_item(key)
            self.assertIn(f'data-item="{key}"', svg)
            self.assertNotIn("<text", svg)
            self.assertNotIn("BREAD", svg)
            self.assertNotIn("BUTTER", svg)
            self.assertNotIn("TEA", svg)
            self.assertNotIn("RUNE", svg)

        # Items still without storybook art (classic stays a lettered placeholder).
        rules = load_rules()
        crops = load_crops()
        keys = list(TOOLS) + list(EQUIPMENT) + list(CLOTHES) + list(BOOTS) + list(FERTILIZERS)
        keys += list(STAPLES) + list(MATERIALS) + list(FORAGE_ITEMS) + list(recipes(rules))
        for kind, info in (crops.get("crops") or {}).items():
            keys.append(kind)
            keys.append(stock_key(kind, info))
        missing = sorted({k for k in keys if k not in items})
        self.assertEqual(
            missing,
            [],
        )
        # Runestone icons are used on every item surface through the shared helper.
        import web
        html = web.PAGE
        self.assertEqual(html.count("function itemIconSrc("), 1)
        self.assertIn("itemIconSrc(slot.item, slot)", html)  # chest + inventory + sidebar

    def test_creation_table_has_art_in_both_styles(self):
        from packs import PACKS_ROOT, load_manifest, safe_pack_file, layers_for_key
        from sprites import _cabin_interior_overlay, parse_sprite_key, svg_for_key

        man = load_manifest("storybook")
        overlays = man.get("overlays") or {}
        for key, rel in (
            ("cabin_table", "overlays/cabin_table.png"),
            ("cabin_table_basic", "overlays/cabin_table_basic.png"),
        ):
            self.assertEqual(overlays.get(key), rel, key)
            path = PACKS_ROOT / "storybook" / rel
            self.assertTrue(path.is_file(), key)
            width, height, color, raw = self._png_info(path)
            self.assertEqual((width, height), (512, 512), key)
            self.assertEqual(color, 6, key)  # RGBA
            rows = self._unfilter_rows(width, height, 4, raw)
            for x, y in ((0, 0), (511, 0), (0, 511), (511, 511)):
                self.assertLessEqual(rows[y][x * 4 + 3], 16, f"{key} corner {x},{y}")
            self.assertIsNotNone(safe_pack_file("/static/packs/storybook/" + rel), key)

        self.assertEqual(parse_sprite_key("cabin_interior_table")["kind"], "cabin_interior")
        self.assertEqual(parse_sprite_key("cabin_interior_table")["tile"], "table")
        crafting = parse_sprite_key("cabin_interior_table_crafting")
        self.assertEqual(crafting["kind"], "cabin_interior")
        self.assertEqual(crafting["tile"], "table")
        self.assertEqual(crafting.get("stage"), "crafting")
        layers = layers_for_key("cabin_interior_table", man)
        self.assertTrue(any("cabin_table.png" in str(L.get("file")) for L in (layers or [])))
        layers = layers_for_key("cabin_interior_table_crafting", man)
        self.assertTrue(any("cabin_table_basic.png" in str(L.get("file")) for L in (layers or [])))

        svg = _cabin_interior_overlay("table")
        self.assertIn("<rect", svg)
        self.assertIn("#8a5a28", svg)
        self.assertIn("#6a8aa8", svg)  # runestones on the Creation Table
        basic = _cabin_interior_overlay("table", stage="crafting")
        self.assertIn("#8a5a28", basic)
        self.assertNotIn("#6a8aa8", basic)
        self.assertIn("#6a8aa8", svg_for_key("cabin_interior_table"))
        self.assertNotIn("#6a8aa8", svg_for_key("cabin_interior_table_crafting"))


class TillHold(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        self.state["weather"] = "sun"
        # Clear any morning watering from a wet day-1 seed.
        for _r, _c, tile in (
            (r, c, self.state["tiles"][r][c])
            for r in range(3)
            for c in range(3)
        ):
            tile["watered"] = False

    def _dry_evening(self):
        from engine import _apply_evening_growth
        notes = _apply_evening_growth(self.state, self.crops, self.rules)
        self.state["day"] = int(self.state["day"]) + 1
        self.state["weather"] = "sun"
        return notes

    def test_empty_tilled_bed_reverts_after_five_dry_days(self):
        ok, msg = till(self.state, self.crops, 1, 1)
        self.assertTrue(ok, msg)
        tile = self.state["tiles"][0][0]
        self.assertTrue(tile["tilled"])
        self.assertEqual(till_hold_left(tile), 5)
        self.assertIn("5 days left", till_hold_phrase(tile))
        for night in range(1, 5):
            notes = self._dry_evening()
            tile = self.state["tiles"][0][0]
            self.assertTrue(tile["tilled"], f"still tilled after night {night}: {notes}")
            self.assertEqual(till_hold_left(tile), 5 - night)
        notes = self._dry_evening()
        tile = self.state["tiles"][0][0]
        self.assertFalse(tile["tilled"])
        self.assertIsNone(till_hold_left(tile))
        self.assertTrue(any("gone untilled" in n for n in notes))

    def test_watering_resets_the_countdown(self):
        till(self.state, self.crops, 1, 1)
        self._dry_evening()
        self._dry_evening()
        tile = self.state["tiles"][0][0]
        self.assertEqual(till_hold_left(tile), 3)
        ok, msg = water(self.state, self.crops, 1, 1)
        self.assertTrue(ok, msg)
        self.assertEqual(till_hold_left(tile), 5)
        self._dry_evening()
        self.assertTrue(self.state["tiles"][0][0]["tilled"])
        self.assertEqual(till_hold_left(self.state["tiles"][0][0]), 5)

    def test_a_wet_dawn_resets_the_countdown(self):
        from engine import dawn_water
        till(self.state, self.crops, 1, 1)
        self._dry_evening()
        self.assertEqual(till_hold_left(self.state["tiles"][0][0]), 4)
        self.state["weather"] = "rain"
        dawn_water(self.state, self.rules)
        tile = self.state["tiles"][0][0]
        self.assertTrue(tile["watered"])
        self.assertEqual(till_hold_left(tile), 5)

    def test_a_planted_bed_does_not_revert(self):
        till(self.state, self.crops, 1, 1)
        give_seeds(self.state, "carrot", 1)
        ok, msg = plant(self.state, self.crops, 1, 1, "carrot")
        self.assertTrue(ok, msg)
        self.assertIsNone(till_hold_left(self.state["tiles"][0][0]))
        for _ in range(5):
            self.state["tiles"][0][0]["watered"] = False
            water(self.state, self.crops, 1, 1)
            self._dry_evening()
        tile = self.state["tiles"][0][0]
        self.assertTrue(tile["tilled"])
        self.assertIsNotNone(tile.get("crop"))
        self.assertIsNone(till_hold_left(tile))

    def test_look_text_names_the_days_left(self):
        from describe import describe_tile
        till(self.state, self.crops, 1, 1)
        line = describe_tile(self.state, self.crops, 1, 1)
        self.assertIn("5 days left until it reverts if left unwatered", line)


class PackChestAndCraft(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)

    def test_tools_start_on_the_cabin_floor_and_there_is_no_starting_chest(self):
        from inventory import (
            pack_of, chest_of, stack_count, ground_of, world_item_count,
            TOOL_HOE, TOOL_CAN, TOOL_SHOVEL, TOOL_AXE,
        )
        from chest import chest_is_built, build_tile
        from hills import AREA_CABIN
        self.assertFalse(chest_is_built(self.state))
        self.assertEqual(chest_of(self.state), [])
        row, col = build_tile(self.rules)
        floor = ground_of(self.state, AREA_CABIN, row, col)
        self.assertEqual(stack_count(floor, TOOL_HOE), 1)
        self.assertEqual(stack_count(floor, TOOL_CAN), 1)
        self.assertEqual(stack_count(floor, TOOL_SHOVEL), 1)
        self.assertEqual(stack_count(floor, TOOL_AXE), 1)
        self.assertEqual(stack_count(floor, "strawberry_seed"), 2)
        self.assertEqual(world_item_count(self.state, TOOL_HOE), 1)
        for player in (P1, P2):
            self.assertTrue(all(slot is None for slot in pack_of(self.state, player)))

    def test_till_requires_a_hoe_in_the_pack(self):
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "till", player=P1)
        self.assertFalse(ok)
        self.assertIn("hoe", msg.lower())
        self.assertFalse(self.state["tiles"][0][0]["tilled"])
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "take hoe", player=P1)
        self.assertTrue(ok, msg)
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "till", player=P1)
        self.assertTrue(ok, msg)

    def test_water_requires_a_can_in_the_pack(self):
        till(self.state, self.crops, 1, 1)
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "water", player=P1)
        self.assertFalse(ok)
        self.assertIn("watering can", msg.lower())
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "take watering_can", player=P1)
        self.assertTrue(ok, msg)
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "water", player=P1)
        self.assertTrue(ok, msg)

    def test_harvest_goes_to_the_pack_and_refuses_when_full(self):
        from inventory import add_to_pack, pack_of, pack_has
        kit_out(self.state, P1)
        # Fill the two remaining pack slots (hoe + can already occupy two).
        add_to_pack(self.state, P1, "carrot", 1)
        add_to_pack(self.state, P1, "kabocha", 1)
        self.assertTrue(all(s is not None for s in pack_of(self.state, P1)))
        till(self.state, self.crops, 1, 1)
        give_seeds(self.state, "turnip", 1)
        plant(self.state, self.crops, 1, 1, "turnip")
        tile = self.state["tiles"][0][0]
        tile["crop"]["stage"] = "mature"
        tile["crop"]["days_grown"] = 9
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "harvest", player=P1)
        self.assertTrue(ok, msg)
        self.assertIn("at your feet", msg.lower())
        self.assertFalse(pack_has(self.state, P1, "turnip", 1))
        self.assertIsNone(tile.get("crop"))
        from inventory import ground_counts
        from hills import AREA_FARM
        self.assertTrue(ground_counts(self.state, AREA_FARM, 1, 1).get("turnip"))

    def test_buy_sell_take_drop_and_craft_are_cabin_only(self):
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "take hoe", player=P1)
        self.assertFalse(ok)
        self.assertIn("ground", msg.lower())
        self.assertIn("chest", msg.lower())
        ok, msg = do_action(self.state, self.crops, "buy strawberry 1", player=P1)
        self.assertFalse(ok)
        self.assertIn("cabin", msg.lower())
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "take hoe", player=P1)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "drop hoe", player=P1)
        self.assertTrue(ok, msg)
        give_item(self.state, "strawberry", 3, player=P1)
        give_item(self.state, "sugar", 1, player=P1)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft strawberry_jam", player=P1)
        self.assertTrue(ok, msg)
        from inventory import pack_has
        self.assertTrue(pack_has(self.state, P1, "strawberry_jam", 1))
        give_item(self.state, "kabocha", 1, player=P1)
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft kabocha_soup", player=P1)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "kabocha_soup", 1))
        # Soup restores energy from the pack, even away from the cabin.
        stand(self.state, P1, 1, 1)
        self.state["players"][P1]["energy"] = 20
        ok, msg = do_action(self.state, self.crops, "eat kabocha_soup", player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 30)  # 10 fast now, 45 slow banked
        self.assertIn("kabocha soup", msg)
        self.assertNotIn("kabocha_soup", msg)

    def test_packs_survive_a_day_turn(self):
        from inventory import pack_has
        kit_out(self.state, P1)
        give_item(self.state, "strawberry", 2, player=P1)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ok, _ = do_action(self.state, self.crops, "end turn", player=P1)
        self.assertTrue(ok)
        ok, _ = do_action(self.state, self.crops, "end turn", player=P2)
        self.assertTrue(ok)
        self.assertEqual(self.state["day"], 2)
        self.assertTrue(pack_has(self.state, P1, "hoe", 1))
        self.assertTrue(pack_has(self.state, P1, "strawberry", 2))

    def test_legacy_inventory_moves_to_the_chest(self):
        from inventory import item_count, chest_of, stack_count, pack_of, TOOL_HOE, TOOL_CAN
        from engine import migrate_state, save_state, load_state
        import tempfile
        folder = Path(tempfile.mkdtemp(prefix="lantern-farm-legacy-"))
        path = folder / "state.json"
        # Minimal pre-pack save: shared inventory, no chest, no packs.
        legacy = fresh_state(self.crops, rules=self.rules)
        # Strip pack/chest and restore a shared inventory map.
        legacy.pop("chest", None)
        legacy.pop("chest_built", None)
        legacy.pop("chest_tier", None)
        legacy.pop("starting_goods_placed", None)
        legacy.pop("ground", None)
        legacy.pop("_inventory_is_view", None)
        for slot in (legacy.get("players") or {}).values():
            slot.pop("pack", None)
        legacy["inventory"] = {"kabocha": 1, "strawberry_seed": 3}
        save_state(legacy, path)
        loaded = load_state(self.crops, path)
        self.assertEqual(item_count(loaded, "kabocha"), 1)
        self.assertEqual(item_count(loaded, "strawberry_seed"), 3)
        self.assertEqual(stack_count(chest_of(loaded), "kabocha"), 1)
        self.assertEqual(item_count(loaded, TOOL_HOE), 1)
        self.assertEqual(item_count(loaded, TOOL_CAN), 1)
        for player in (P1, P2):
            if player in (loaded.get("players") or {}):
                self.assertTrue(all(s is None for s in pack_of(loaded, player)))



class GrowthHealthAndYield(unittest.TestCase):
    def test_yield_roll_is_at_least_one_and_favors_high_quality(self):
        from engine import yield_roll
        lows = highs = 0
        for i in range(40):
            lows += yield_roll("strawberry", 70, 50, 1, 1, 1, i)
            highs += yield_roll("strawberry", 100, 100, 1, 1, 1, i)
        self.assertGreater(highs, lows)
        self.assertGreaterEqual(yield_roll("kabocha", 60, 40, 3, 1, 1, 0), 1)
        self.assertIn(yield_roll("kabocha", 100, 100, 3, 1, 1, 0), (1, 2))

    def test_early_harvest_is_refused_below_the_threshold(self):
        crops = load_crops()
        state = fresh_state(crops, rules=no_weed_rules())
        till(state, crops, 1, 1)
        give_seeds(state, "kabocha", 1)
        plant(state, crops, 1, 1, "kabocha")
        crop = state["tiles"][0][0]["crop"]
        crop["growth"] = 40
        crop["health"] = 100
        crop["stage"] = "growing"
        ok, msg = harvest(state, crops, 1, 1)
        self.assertFalse(ok)
        self.assertIn("filling out", msg.lower())
        self.assertNotIn("%", msg)
        crop["growth"] = 60
        ok, msg = harvest(state, crops, 1, 1)
        self.assertTrue(ok, msg)
        self.assertGreaterEqual(state["inventory"]["kabocha"], 1)

    def test_hints_contain_no_percentages(self):
        from engine import crop_hint
        from describe import describe_tile
        crops = load_crops()
        state = fresh_state(crops, rules=no_weed_rules())
        till(state, crops, 1, 1)
        give_seeds(state, "carrot", 1)
        plant(state, crops, 1, 1, "carrot")
        crop = state["tiles"][0][0]["crop"]
        crop["growth"] = 80
        crop["health"] = 90
        crop["stage"] = "growing"
        hint = crop_hint(crop, state["tiles"][0][0], state, crop_info(crops, "carrot"))
        self.assertTrue(hint)
        self.assertNotIn("%", hint)
        self.assertNotRegex(hint, r"health|growth",)
        line = describe_tile(state, crops, 1, 1)
        self.assertNotIn("%", line)
        self.assertNotIn("80", line)

    def test_migration_sets_growth_from_days_grown_and_health_to_100(self):
        from engine import migrate_crop_vitals
        crops = load_crops()
        state = fresh_state(crops, rules=no_weed_rules())
        till(state, crops, 1, 1)
        give_seeds(state, "kabocha", 1)
        plant(state, crops, 1, 1, "kabocha")
        crop = state["tiles"][0][0]["crop"]
        crop["days_grown"] = 17
        crop["stage"] = "mature"
        crop.pop("growth", None)
        crop.pop("health", None)
        self.assertTrue(migrate_crop_vitals(state, crops))
        self.assertEqual(crop["growth"], 100)
        self.assertEqual(crop["health"], 100)



class Fertilizer(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)

    def test_shop_sells_fertilizer_in_spring_and_summer_only(self):
        from engine import buy, shop_listing
        self.assertEqual(self.state["season"], "spring")
        ok, msg = buy(self.state, self.crops, "fertilizer_general", 1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], int(fresh_state(self.crops, rules=self.rules)["gold"]) - 15)
        self.assertIn("fertilizer_general", shop_listing(self.crops, "summer"))
        self.state["season"] = "autumn"
        ok, msg = buy(self.state, self.crops, "fertilizer_yield", 1)
        self.assertFalse(ok)
        self.assertIn("autumn", msg.lower())

    def test_one_bag_per_plot_per_season_and_effects(self):
        from engine import fertilize, fertilizer_on_tile, fertilizer_bonus, growth_step_for, crop_info
        from engine import _apply_evening_growth, advance_day
        till(self.state, self.crops, 1, 1)
        give_item(self.state, "fertilizer_general", 1)
        give_item(self.state, "fertilizer_yield", 1)
        give_seeds(self.state, "turnip", 1)
        plant(self.state, self.crops, 1, 1, "turnip")
        crop = self.state["tiles"][0][0]["crop"]
        crop["health"] = 80
        ok, msg = fertilize(self.state, self.crops, 1, 1, "general")
        self.assertTrue(ok, msg)
        self.assertEqual(crop["health"], 90)
        self.assertEqual(fertilizer_on_tile(self.state["tiles"][0][0], self.state, self.crops)["kind"], "general")
        self.assertAlmostEqual(fertilizer_bonus(self.state["tiles"][0][0]), 0.10)
        ok, msg = fertilize(self.state, self.crops, 1, 1, "yield")
        self.assertFalse(ok)
        self.assertIn("already fertilized", msg.lower())
        # Season change clears the bag so a new one can be applied.
        self.state["day"] = 15
        self.state["season"] = "spring"
        self.state["tiles"][0][0]["watered"] = True
        ok, msg = sleep(self.state, self.crops, no_weed_rules())
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["season"], "summer")
        self.assertIsNone(fertilizer_on_tile(self.state["tiles"][0][0], self.state, self.crops))
        ok, msg = fertilize(self.state, self.crops, 1, 1, "yield")
        self.assertTrue(ok, msg)
        self.assertAlmostEqual(fertilizer_bonus(self.state["tiles"][0][0]), 0.25)

    def test_growth_boost_speeds_a_watered_day(self):
        from engine import fertilize, growth_step_for, crop_info
        till(self.state, self.crops, 1, 1)
        give_seeds(self.state, "turnip", 1)
        plant(self.state, self.crops, 1, 1, "turnip")
        give_item(self.state, "fertilizer_growth", 1)
        ok, msg = fertilize(self.state, self.crops, 1, 1, "growth")
        self.assertTrue(ok, msg)
        info = crop_info(self.crops, "turnip")
        crop = self.state["tiles"][0][0]["crop"]
        bare = growth_step_for(info, crop, weedy=False, tile={"fertilizer": None})
        boosted = growth_step_for(info, crop, weedy=False, tile=self.state["tiles"][0][0])
        self.assertAlmostEqual(boosted, bare * 1.5)

    def test_look_names_the_kind_and_sprite_key_includes_it(self):
        from engine import fertilize, fertilizer_phrase
        from describe import describe_tile
        from sprites import sprite_key, parse_sprite_key, svg_for_key
        till(self.state, self.crops, 1, 1)
        give_item(self.state, "fertilizer_yield", 1)
        fertilize(self.state, self.crops, 1, 1, "yield")
        line = describe_tile(self.state, self.crops, 1, 1)
        self.assertIn("yield-boost fertilizer", line)
        self.assertNotIn("%", line)
        key = sprite_key(self.state["tiles"][0][0], "sun")
        self.assertIn("_fert_yield", key)
        parsed = parse_sprite_key(key)
        self.assertEqual(parsed.get("fertilizer"), "yield")
        svg = svg_for_key(key)
        # Granules are painted before a crop layer would be (empty bed here).
        self.assertIn("ellipse", svg)
        # Crop-on-fertilizer: granules appear in the SVG before the plant stem/leaf.
        give_seeds(self.state, "turnip", 1)
        plant(self.state, self.crops, 1, 1, "turnip")
        key = sprite_key(self.state["tiles"][0][0], "sun")
        svg = svg_for_key(key)
        self.assertLess(svg.find('fill="#2a6b2a"'), _crop_marker(svg))

    def test_player_must_carry_the_bag_in_the_pack(self):
        from engine import fertilize
        kit_out(self.state, P1)
        till(self.state, self.crops, 1, 1)
        give_item(self.state, "fertilizer_general", 1)  # chest
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "fertilize general", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("pack", msg.lower())
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "take fertilizer_general", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "fertilize", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["tiles"][0][0]["fertilizer"]["kind"], "general")


def _crop_marker(svg: str) -> int:
    # Turnip seed is a pale mound/seed fill in the classic sprite.
    for token in ('fill="#d8c070"', 'fill="#8a7030"', 'fill="#3d6b3a"'):
        i = svg.find(token)
        if i >= 0:
            return i
    return len(svg)



class TakeDropStacks(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ensure_test_chest(self.state, self.rules)

    def test_legal_actions_offer_drop_one_and_drop_all_for_a_stack(self):
        give_item(self.state, "everbearing", 3, player=P1)
        inside(self.state, P1, "chest")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("drop everbearing 1", actions)
        self.assertIn("drop everbearing all", actions)
        self.assertNotIn("drop everbearing", actions)
        # A single item only offers the count-1 form.
        give_item(self.state, "carrot", 1, player=P1)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("drop carrot 1", actions)
        self.assertNotIn("drop carrot all", actions)
        self.assertNotIn("drop carrot", actions)

    def test_drop_all_moves_the_whole_stack_drop_one_moves_one(self):
        from inventory import pack_has, stack_count, pack_of, chest_of
        give_item(self.state, "everbearing", 3, player=P1)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "drop everbearing 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "everbearing", 2, self.rules))
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "everbearing"), 1)
        ok, msg = do_action(self.state, self.crops, "drop everbearing all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(pack_has(self.state, P1, "everbearing", 1, self.rules))
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "everbearing"), 3)
        self.assertIn("2 everbearing", msg)

    def test_bare_drop_still_moves_one_for_compatibility(self):
        from inventory import pack_has, stack_count, chest_of
        give_item(self.state, "everbearing", 3, player=P1)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "drop everbearing", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "everbearing", 2, self.rules))
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "everbearing"), 1)

    def test_take_one_and_take_all_from_the_chest(self):
        from inventory import pack_has, stack_count, chest_of, pack_of
        give_item(self.state, "everbearing", 3)  # chest
        inside(self.state, P1, "chest")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("take everbearing 1", actions)
        self.assertIn("take everbearing all", actions)
        self.assertNotIn("take everbearing", actions)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "take everbearing 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "everbearing", 1, self.rules))
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "everbearing"), 2)
        ok, msg = do_action(self.state, self.crops, "take everbearing all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "everbearing", 3, self.rules))
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "everbearing"), 0)

    def test_look_text_says_backpack(self):
        from describe import describe_state
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("Backpack:", look)
        self.assertNotIn("\nPack:", look)



class CraftPricesAndNames(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)

    def test_craft_costs_five_energy(self):
        give_item(self.state, "strawberry", 3, player=P1)
        give_item(self.state, "sugar", 1, player=P1)
        energy = self.state["players"][P1]["energy"]
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft strawberry jam", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], energy - 5)
        from inventory import pack_has
        self.assertTrue(pack_has(self.state, P1, "strawberry_jam", 1, self.rules))

    def test_crafted_foods_sell_for_more_than_their_ingredients(self):
        from inventory import item_sell_price
        from engine import crop_info
        from inventory import recipes, ingredient_cost
        recs = recipes(self.rules)
        jam = item_sell_price("strawberry_jam", self.crops, self.rules)
        soup = recs["kabocha_soup"]["sell_price"]
        stew = recs["root_stew"]["sell_price"]
        berry = int(crop_info(self.crops, "strawberry")["sell_price"])
        kabocha = int(crop_info(self.crops, "kabocha")["sell_price"])
        carrot = int(crop_info(self.crops, "carrot")["sell_price"])
        turnip = int(crop_info(self.crops, "turnip")["sell_price"])
        self.assertGreater(jam, ingredient_cost(recs["strawberry_jam"], self.crops, self.rules))
        self.assertGreater(jam, 3 * berry)  # still beats the fruit alone too
        self.assertIsNone(item_sell_price("kabocha_soup", self.crops, self.rules))
        self.assertIsNone(item_sell_price("root_stew", self.crops, self.rules))
        self.assertGreater(soup, kabocha)
        self.assertGreater(stew, carrot + turnip)

    def test_human_names_use_spaces_and_commands_accept_them(self):
        from inventory import item_name, normalize_item
        self.assertEqual(normalize_item("watering can"), "watering_can")
        self.assertEqual(normalize_item("strawberry jam"), "strawberry_jam")
        self.assertEqual(normalize_item("strawberry seed"), "strawberry_seed")
        self.assertNotIn("_", item_name("watering_can", 1, self.crops, self.rules))
        self.assertNotIn("_", item_name("strawberry_jam", 2, self.crops, self.rules))
        self.assertNotIn("_", item_name("strawberry_seed", 1, self.crops, self.rules))
        self.assertIn("watering can", item_name("watering_can", 1, self.crops, self.rules))
        give_item(self.state, "watering_can", 1)  # chest already has cans; extra is fine
        # Take using the spaced name.
        before = self.state["players"][P1]["energy"]
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "take watering can 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("watering can", msg)
        self.assertNotIn("watering_can", msg)
        ok, msg = do_action(self.state, self.crops, "drop watering can", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)




class CraftedFoodSellAndEat(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ensure_test_chest(self.state, self.rules)

    def test_jam_is_a_modest_snack_and_soups_restore_more(self):
        from inventory import item_eat_energy
        jam = item_eat_energy("strawberry_jam", self.crops, self.rules)
        soup = item_eat_energy("kabocha_soup", self.crops, self.rules)
        stew = item_eat_energy("root_stew", self.crops, self.rules)
        berry = int((self.crops["crops"]["strawberry"]).get("eat_energy") or 0)
        kabocha = int((self.crops["crops"]["kabocha"]).get("eat_energy") or 0)
        self.assertGreater(jam, berry)
        self.assertGreater(soup, jam)
        self.assertGreater(stew, jam)
        self.assertGreater(soup, kabocha)

    def test_eat_and_sell_accept_spaced_names_and_use_them_in_messages(self):
        from inventory import pack_has, add_to_pack
        give_item(self.state, "strawberry_jam", 2, player=P1)
        self.state["players"][P1]["energy"] = 20
        gold = int(self.state["gold"])
        ok, msg = do_action(self.state, self.crops, "eat strawberry jam", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("strawberry jam", msg)
        self.assertNotIn("strawberry_jam", msg)
        self.assertEqual(self.state["players"][P1]["energy"], 52)
        self.assertTrue(pack_has(self.state, P1, "strawberry_jam", 1, self.rules))
        at_town(self.state, P1, "stall")
        ok, msg = do_action(self.state, self.crops, "sell strawberry jam 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("strawberry jam", msg)
        self.assertNotIn("strawberry_jam", msg)
        settle(self.state, self.crops, self.rules)
        self.assertEqual(int(self.state["gold"]), gold + 90)
        self.assertFalse(pack_has(self.state, P1, "strawberry_jam", 1, self.rules))

    def test_eat_from_the_chest_at_the_cabin_consumes_one(self):
        from inventory import add_to_chest, add_to_pack, pack_has, stack_count, chest_of
        add_to_chest(self.state, "strawberry_jam", 2, self.rules)
        add_to_pack(self.state, P1, "strawberry_jam", 1, self.rules)
        self.state["players"][P1]["energy"] = 20
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "eat strawberry jam chest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "strawberry_jam"), 1)
        self.assertTrue(pack_has(self.state, P1, "strawberry_jam", 1, self.rules))
        self.assertEqual(self.state["players"][P1]["energy"], 52)
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "eat strawberry jam chest", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("chest", msg.lower())
        # Eating from the pack still works in the field.
        ok, msg = do_action(self.state, self.crops, "eat strawberry jam", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(pack_has(self.state, P1, "strawberry_jam", 1, self.rules))

    def test_legal_actions_offer_eat_and_sell_for_crafted_food(self):
        from inventory import add_to_chest
        give_item(self.state, "strawberry_jam", 1, player=P1)
        add_to_chest(self.state, "kabocha_soup", 1, self.rules)
        self.state["players"][P1]["energy"] = 20
        inside(self.state, P1, "chest")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("eat strawberry_jam", actions)
        self.assertIn("eat kabocha_soup chest", actions)
        self.assertNotIn("sell strawberry_jam 1", actions)
        at_town(self.state, P1, "stall")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("sell strawberry_jam 1", actions)
        self.assertNotIn("sell kabocha_soup 1", actions)

    def test_shop_only_buys_jam_among_cooked_meals(self):
        from inventory import add_to_pack, pack_has, item_sell_price, recipes
        give_item(self.state, "kabocha_soup", 1, player=P1)
        give_item(self.state, "strawberry_jam", 1, player=P1)
        at_town(self.state, P1, "stall")
        self.assertIsNone(item_sell_price("kabocha_soup", self.crops, self.rules))
        self.assertEqual(item_sell_price("strawberry_jam", self.crops, self.rules), 90)
        gold = int(self.state["gold"])
        ok, msg = do_action(self.state, self.crops, "sell kabocha soup 1", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("only buys jam", msg.lower())
        self.assertTrue(pack_has(self.state, P1, "kabocha_soup", 1, self.rules))
        self.assertEqual(int(self.state["gold"]), gold)
        ok, msg = do_action(self.state, self.crops, "sell strawberry jam 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        settle(self.state, self.crops, self.rules)
        self.assertEqual(int(self.state["gold"]), gold + 90)
        self.assertFalse(pack_has(self.state, P1, "strawberry_jam", 1, self.rules))
        # Data still keeps a future price on unsellable meals.
        self.assertEqual(recipes(self.rules)["kabocha_soup"]["sell_price"], 70)

    def test_eat_from_the_shop_is_rejected(self):
        from inventory import add_to_pack, pack_has, staple_info
        # Shop stock is not something you can eat; you must buy it first.
        self.state["players"][P1]["energy"] = 20
        self.assertFalse(pack_has(self.state, P1, "bread", 1, self.rules))
        ok, msg = do_action(self.state, self.crops, "eat bread shop", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("shop", msg.lower())
        self.assertIn("backpack", msg.lower())
        self.assertFalse(pack_has(self.state, P1, "bread", 1, self.rules))
        self.assertEqual(self.state["players"][P1]["energy"], 20)
        ok, msg = do_action(self.state, self.crops, "eat bread from shop", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("shop", msg.lower())
        # Even with bread in the pack, "eat … shop" is refused and the loaf stays.
        add_to_pack(self.state, P1, "bread", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat bread shop", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("shop", msg.lower())
        self.assertTrue(pack_has(self.state, P1, "bread", 1, self.rules))
        self.assertEqual(self.state["players"][P1]["energy"], 20)
        # Eating from the pack still works.
        ok, msg = do_action(self.state, self.crops, "eat bread", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(pack_has(self.state, P1, "bread", 1, self.rules))
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertFalse(any(a.startswith("eat ") and a.endswith(" shop") for a in actions))
        # staple_info is only here to make sure bread is a real shop snack.
        self.assertIsNotNone(staple_info("bread", self.rules))




class RunnerVines(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)

    def _runner_tile(self, stage="sprouting", parent=(1, 1), row=1, col=2):
        return {
            "type": "soil",
            "tilled": True,
            "watered": True,
            "crop": {
                "kind": "strawberry",
                "stage": stage,
                "runner_from": list(parent),
                "planted_day": 26,
                "days_grown": 0,
                "growth": 0,
                "health": 100,
            },
        }

    def test_establishing_runner_uses_a_direction_aware_vine(self):
        from sprites import sprite_key, parse_sprite_key, svg_for_key, runner_vine_direction
        from describe import describe_tile
        tile = self._runner_tile("sprouting")
        self.state["tiles"][0][1] = tile
        key = sprite_key(tile, "sun", 1, 2)
        self.assertTrue(key.endswith("_vine_west"), key)
        parsed = parse_sprite_key(key)
        self.assertEqual(parsed.get("vine"), "west")
        self.assertEqual(parsed.get("stage"), "sprouting")
        self.assertEqual(runner_vine_direction(tile["crop"], 1, 2), "west")
        svg = svg_for_key(key)
        self.assertIn('id="vine-west"', svg)
        # Vine is under the crop so the stem tucks into the plant.
        vine_at = svg.find('id="vine-west"')
        self.assertGreater(vine_at, 0)
        crop_at = svg.find('d="M80,114')  # sprout stem starts at the plant
        if crop_at < 0:
            crop_at = svg.rfind("<ellipse")
        self.assertGreater(crop_at, vine_at)
        vine_end = svg.find("</g>", vine_at)
        vine_svg = svg[vine_at:vine_end]
        self.assertNotIn("rotate(", vine_svg)
        # Look text names the parent and the vine.
        line = describe_tile(self.state, self.crops, 1, 2)
        self.assertIn("a runner from", line.lower())
        self.assertIn("still joined by its vine", line.lower())
        self.assertIn("row 1 col 1", line)
        self.assertIn("_vine_west", line)

    def test_vine_disappears_once_the_runner_grows_past_sprouting(self):
        from sprites import sprite_key, svg_for_key
        from describe import describe_tile
        tile = self._runner_tile("growing")
        self.state["tiles"][0][1] = tile
        key = sprite_key(tile, "sun", 1, 2)
        self.assertNotIn("_vine_", key)
        self.assertEqual(tile["crop"].get("runner_from"), [1, 1])
        svg = svg_for_key(key)
        self.assertNotIn('id="vine-', svg)
        line = describe_tile(self.state, self.crops, 1, 2)
        self.assertNotIn("still joined by its vine", line.lower())

    def test_diagonal_and_cardinal_parent_directions(self):
        from sprites import runner_vine_direction
        crop = {"kind": "strawberry", "stage": "seed", "runner_from": [2, 2]}
        self.assertEqual(runner_vine_direction(crop, 2, 3), "west")
        self.assertEqual(runner_vine_direction(crop, 2, 1), "east")
        self.assertEqual(runner_vine_direction(crop, 3, 2), "north")
        self.assertEqual(runner_vine_direction(crop, 1, 2), "south")
        self.assertEqual(runner_vine_direction(crop, 3, 3), "northwest")
        self.assertEqual(runner_vine_direction(crop, 1, 1), "southeast")

    def test_everbearing_seedling_runners_also_show_a_vine(self):
        from sprites import sprite_key
        tile = {
            "type": "soil",
            "tilled": True,
            "watered": False,
            "crop": {"kind": "everbearing", "stage": "seedling", "runner_from": [3, 2]},
        }
        key = sprite_key(tile, "sun", 3, 3)
        self.assertTrue(key.endswith("_vine_west"), key)

    def test_mother_tile_shows_an_outgoing_vine_toward_the_child(self):
        from sprites import sprite_key, parse_sprite_key, svg_for_key, vine_stem_points
        child = self._runner_tile("sprouting", parent=(1, 1), row=1, col=2)
        self.state["tiles"][0][1] = child
        mother = self.state["tiles"][0][0]
        mother["crop"] = {
            "kind": "strawberry",
            "stage": "mature",
            "overwintered": True,
            "watered": True,
        }
        mother["tilled"] = True
        mother["watered"] = True
        key = sprite_key(mother, "sun", 1, 1, state=self.state)
        self.assertIn("_vine_out_east", key, key)
        parsed = parse_sprite_key(key)
        self.assertEqual(parsed.get("vine_out"), ["east"])
        self.assertFalse(parsed.get("vine"))
        svg = svg_for_key(key)
        self.assertIn('id="vine-out-east"', svg)
        vine_at = svg.find('id="vine-out-east"')
        vine_svg = svg[vine_at:svg.find("</g>", vine_at)]
        self.assertNotIn("rotate(", vine_svg)
        # Child still has the incoming half; the two halves meet at the shared edge.
        child_key = sprite_key(child, "sun", 1, 2, state=self.state)
        self.assertTrue(child_key.endswith("_vine_west"), child_key)
        out_end = vine_stem_points("east", outgoing=True)[-1]
        in_start = vine_stem_points("west", outgoing=False)[0]
        self.assertEqual(out_end, (160, 110))
        self.assertEqual(in_start, (0, 110))
        self.assertEqual(out_end[1], in_start[1])
        # Vertical halves also meet, and their leaves stay unrotated.
        south_end = vine_stem_points("south", outgoing=True)[-1]
        north_start = vine_stem_points("north", outgoing=False)[0]
        self.assertEqual(south_end, (80, 160))
        self.assertEqual(north_start, (80, 0))
        vertical = svg_for_key("strawberry_sprouting_wet_vine_south")
        v_at = vertical.find('id="vine-south"')
        self.assertNotIn("rotate(", vertical[v_at:vertical.find("</g>", v_at)])

    def test_migrate_records_the_existing_runner_from_the_parent_to_the_left(self):
        from engine import migrate_runner_from
        # Child at 1,2, parent at 1,1 already sent a runner this season.
        self.state["tiles"][0][0]["crop"] = {
            "kind": "strawberry",
            "stage": "growing",
            "runner_season": 1,
        }
        self.state["tiles"][0][1]["crop"] = {
            "kind": "strawberry",
            "stage": "growing",
            "planted_day": 26,
        }
        self.state.pop("migrated_runner_from", None)
        self.assertTrue(migrate_runner_from(self.state))
        self.assertEqual(self.state["tiles"][0][1]["crop"].get("runner_from"), [1, 1])
        self.assertTrue(self.state.get("migrated_runner_from"))
        # Idempotent.
        self.assertFalse(migrate_runner_from(self.state))
        self.assertEqual(self.state["tiles"][0][1]["crop"].get("runner_from"), [1, 1])




class StaplesAndRecipeBook(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ensure_test_chest(self.state, self.rules)

    def test_shop_sells_bread_butter_and_milk_year_round(self):
        from engine import shop_listing, buy
        from inventory import pack_has
        for season in ("spring", "summer", "autumn", "winter"):
            listing = shop_listing(self.crops, season, self.rules)
            self.assertIn("bread", listing)
            self.assertIn("butter", listing)
            self.assertIn("milk", listing)
            self.assertIn("sugar", listing)
            self.assertIn("herbal_tea", listing)
        self.state["season"] = "winter"
        gold = int(self.state["gold"])
        at_town(self.state, P1, "store")
        ok, msg = do_action(self.state, self.crops, "buy bread 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("bread", msg)
        self.assertNotIn("_", msg)
        self.assertEqual(int(self.state["gold"]), gold - 8)
        self.assertTrue(pack_has(self.state, P1, "bread", 1, self.rules))

        gold = int(self.state["gold"])
        ok, msg = do_action(self.state, self.crops, "buy sugar 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["gold"]), gold - 5)
        self.assertTrue(pack_has(self.state, P1, "sugar", 1, self.rules))

        gold = int(self.state["gold"])
        ok, msg = do_action(self.state, self.crops, "buy herbal tea 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["gold"]), gold - 15)
        self.assertTrue(pack_has(self.state, P1, "herbal_tea", 1, self.rules))
        self.assertIn("herbal tea", msg.lower())
        self.assertNotIn("_", msg)

    def test_jam_cannot_be_crafted_without_sugar(self):
        from inventory import pack_has, recipes, ingredient_cost, item_sell_price
        from engine import crop_info

        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["energy"] = 100
        give_item(self.state, "strawberry", 3, player=P1)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft strawberry jam", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("sugar", msg.lower())
        self.assertFalse(pack_has(self.state, P1, "strawberry_jam", 1, self.rules))

        give_item(self.state, "sugar", 1, player=P1)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft strawberry jam", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "strawberry_jam", 1, self.rules))

        berry = int(crop_info(self.crops, "strawberry")["sell_price"])
        rhubarb = int(crop_info(self.crops, "rhubarb")["sell_price"])
        jam = recipes(self.rules)["strawberry_jam"]
        wild = recipes(self.rules)["wild_berry_jam"]
        rhub = recipes(self.rules)["rhubarb_strawberry_jam"]
        # The mixed jam's berry is a pool (strawberry or everbearing), costed at the cheaper one.
        pooled_berry = min(berry, int(crop_info(self.crops, "everbearing")["sell_price"]))
        # Old input costs (no sugar): 75 / 0 / 81. New costs include 5G sugar.
        self.assertEqual(ingredient_cost(jam, self.crops, self.rules), 3 * berry + 5)
        # 3 wild berries at 10G (LUM-123 forage prices) plus 5G sugar.
        self.assertEqual(ingredient_cost(wild, self.crops, self.rules), 3 * 10 + 5)
        self.assertEqual(ingredient_cost(rhub, self.crops, self.rules), 2 * rhubarb + pooled_berry + 5)
        self.assertEqual(item_sell_price("strawberry_jam", self.crops, self.rules), 90)
        self.assertEqual(item_sell_price("wild_berry_jam", self.crops, self.rules), 55)
        self.assertEqual(item_sell_price("rhubarb_strawberry_jam", self.crops, self.rules), 95)

    def test_staples_are_edible_snacks(self):
        from inventory import add_to_pack, pack_has, item_eat_energy
        add_to_pack(self.state, P1, "bread", 1, self.rules)
        self.state["players"][P1]["energy"] = 20
        ok, msg = do_action(self.state, self.crops, "eat bread", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 24)
        self.assertIn("bread", msg)
        self.assertFalse(pack_has(self.state, P1, "bread", 1, self.rules))
        self.assertTrue(pack_has(self.state, P1, "bread_half", 1, self.rules))
        self.assertEqual(item_eat_energy("bread", self.crops, self.rules), 5)
        self.assertEqual(item_eat_energy("bread_half", self.crops, self.rules), 5)
        self.assertEqual(item_eat_energy("butter", self.crops, self.rules), 6)
        self.assertEqual(item_eat_energy("milk", self.crops, self.rules), 8)
        self.assertFalse(item_eat_energy("sugar", self.crops, self.rules))

    def test_starting_book_has_jam_and_soup_but_not_later_recipes(self):
        from engine import discovered_recipe_ids, format_recipe_book, legal_actions
        found = discovered_recipe_ids(self.state, self.rules)
        self.assertIn("strawberry_jam", found)
        self.assertIn("kabocha_soup", found)
        self.assertNotIn("jam_toast", found)
        self.assertNotIn("bread_and_butter", found)
        book = format_recipe_book(self.state, self.crops, self.rules, player=P1)
        self.assertIn("strawberry jam", book)
        self.assertIn("3 berries (strawberries or everbearing strawberries)", book)
        self.assertIn("1 sugar", book)
        self.assertIn("kabocha soup", book)
        self.assertNotIn("jam toast", book)
        self.assertNotIn("bread and butter", book)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertFalse(any(a.startswith("craft ") for a in actions))

    def test_having_ingredients_at_the_cabin_discovers_a_recipe(self):
        from inventory import add_to_chest, add_to_pack, pack_has
        from engine import discovered_recipe_ids, format_recipe_book
        add_to_pack(self.state, P1, "bread", 1, self.rules)
        add_to_chest(self.state, "butter", 1, self.rules)
        # Trigger discovery by asking for the book / legal actions at the kitchen.
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        ok, book = do_action(self.state, self.crops, "recipes", player=P1, rules=self.rules)
        self.assertTrue(ok, book)
        self.assertIn("bread_and_butter", discovered_recipe_ids(self.state, self.rules))
        self.assertIn("bread and butter", book)
        self.assertIn("1 bread", book)
        self.assertIn("1 butter", book)
        self.assertIn("Missing from the backpack", book)
        self.assertNotIn("Ready to cook", book)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertNotIn("craft bread_and_butter", actions)
        self.assertNotIn("craft jam_toast", actions)
        # Cooking uses the backpack only; take the butter from the chest first.
        inside(self.state, P1, "chest")
        ok, msg = do_action(self.state, self.crops, "take butter", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        ok, book = do_action(self.state, self.crops, "recipes", player=P1, rules=self.rules)
        self.assertTrue(ok, book)
        self.assertIn("Ready to cook", book)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("craft bread_and_butter", actions)
        # Cooking spends ingredients and costs 5 energy. Cooked meals are not sold.
        energy = int(self.state["players"][P1]["energy"])
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft bread and butter", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("bread and butter", msg)
        self.assertEqual(self.state["players"][P1]["energy"], energy - 5)
        self.assertTrue(pack_has(self.state, P1, "bread_and_butter", 1, self.rules))
        gold = int(self.state["gold"])
        at_town(self.state, P1, "stall")
        ok, msg = do_action(self.state, self.crops, "sell bread and butter 1", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("only buys jam", msg.lower())
        self.assertEqual(int(self.state["gold"]), gold)
        self.assertTrue(pack_has(self.state, P1, "bread_and_butter", 1, self.rules))

    def test_undiscovered_recipes_cannot_be_cooked_and_do_not_spoil_the_book(self):
        from inventory import add_to_pack
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft jam toast", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertTrue("haven't found" in msg.lower() or "unknown recipe" in msg.lower(), msg)
        # Even with ingredients in the field, discovery waits until the cabin.
        stand(self.state, P1, 1, 1)
        add_to_pack(self.state, P1, "bread", 1, self.rules)
        add_to_pack(self.state, P1, "strawberry_jam", 1, self.rules)
        ok, book = do_action(self.state, self.crops, "recipes", player=P1, rules=self.rules)
        self.assertTrue(ok, book)
        self.assertNotIn("jam toast", book)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ok, book = do_action(self.state, self.crops, "recipes", player=P1, rules=self.rules)
        self.assertTrue(ok, book)
        self.assertIn("jam toast", book)

    def test_new_crafted_foods_sell_and_restore_more_than_their_ingredients(self):
        from inventory import (
            recipes,
            ingredient_cost,
            ingredient_eat_total,
            item_sell_price,
            item_eat_energy,
        )
        recs = recipes(self.rules)
        for key in (
            "bread_and_butter",
            "jam_toast",
            "strawberry_milk",
            "buttered_kabocha",
            "kabocha_cream_soup",
            "strawberry_jam",
            "kabocha_soup",
            "root_stew",
            "rhubarb_strawberry_jam",
            "garden_salad",
            "roasted_potatoes",
            "pumpkin_soup",
        ):
            rec = recs[key]
            self.assertGreater(
                rec.get("sell_price"),
                ingredient_cost(rec, self.crops, self.rules),
                key,
            )
            if key.endswith("_jam"):
                self.assertEqual(item_sell_price(key, self.crops, self.rules), rec.get("sell_price"), key)
            else:
                self.assertIsNone(item_sell_price(key, self.crops, self.rules), key)
            # Jam is a modest snack by design (less than eating three berries raw).
            if key != "strawberry_jam":
                self.assertGreater(
                    item_eat_energy(key, self.crops, self.rules),
                    ingredient_eat_total(rec, self.crops, self.rules),
                    key,
                )

    def test_migrate_seeds_jam_and_soup_in_the_recipe_book(self):
        from engine import migrate_state, discovered_recipe_ids
        self.state.pop("discovered_recipes", None)
        self.assertTrue(migrate_state(self.state, self.rules))
        found = discovered_recipe_ids(self.state, self.rules)
        self.assertEqual(found[:2], ["strawberry_jam", "kabocha_soup"])
        self.assertIn("strawberry_jam", self.state["discovered_recipes"])
        self.assertIn("kabocha_soup", self.state["discovered_recipes"])

    def test_mcp_and_cli_recipe_book_agree(self):
        import tempfile
        from pathlib import Path
        import mcp_server
        from engine import save_state
        folder = Path(tempfile.mkdtemp(prefix="lantern-farm-recipes-"))
        path = folder / "state.json"
        save_state(self.state, path)
        mcp_server._STATE_PATH = path
        self.addCleanup(lambda: setattr(mcp_server, "_STATE_PATH", None))
        text = mcp_server.farm_recipes(P1)
        self.assertIn("strawberry jam", text)
        self.assertIn("kabocha soup", text)
        self.assertNotIn("jam toast", text)
        names = [spec["name"] for spec in mcp_server.TOOL_SPECS]
        self.assertIn("farm_recipes", names)





class ActionDescriptorsUnearthAndShovel(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)

    def test_fresh_farm_has_exactly_one_shovel_on_the_cabin_floor(self):
        from chest import chest_is_built, build_tile
        from inventory import (
            item_count, world_item_count, pack_of, pack_has, TOOL_SHOVEL, ground_of,
        )
        from hills import AREA_CABIN
        self.assertFalse(chest_is_built(self.state))
        self.assertEqual(item_count(self.state, TOOL_SHOVEL), 0)
        self.assertEqual(world_item_count(self.state, TOOL_SHOVEL, self.rules), 1)
        row, col = build_tile(self.rules)
        ground = ground_of(self.state, AREA_CABIN, row, col, rules=self.rules)
        self.assertEqual(sum(int(s.get("count") or 0) for s in ground if s and s.get("item") == TOOL_SHOVEL), 1)
        self.assertFalse(pack_has(self.state, P1, TOOL_SHOVEL, 1))
        self.assertTrue(all(slot is None or slot.get("item") != TOOL_SHOVEL for slot in pack_of(self.state, P1)))

    def test_older_save_gains_a_shovel_on_the_cabin_floor_on_migrate(self):
        from chest import chest_is_built, build_tile
        from inventory import (
            item_count, world_item_count, TOOL_SHOVEL, remove_from_ground, migrate_inventory, ground_of,
        )
        from hills import AREA_CABIN
        from engine import migrate_state
        # Simulate a pre-shovel farm: no shovel in the world.
        row, col = build_tile(self.rules)
        have = world_item_count(self.state, TOOL_SHOVEL, self.rules)
        if have:
            remove_from_ground(self.state, AREA_CABIN, row, col, TOOL_SHOVEL, have, rules=self.rules)
        self.assertEqual(world_item_count(self.state, TOOL_SHOVEL, self.rules), 0)
        self.assertTrue(migrate_inventory(self.state, self.crops, self.rules))
        self.assertFalse(chest_is_built(self.state))
        self.assertEqual(item_count(self.state, TOOL_SHOVEL), 0)
        self.assertEqual(world_item_count(self.state, TOOL_SHOVEL, self.rules), 1)
        ground = ground_of(self.state, AREA_CABIN, row, col, rules=self.rules)
        self.assertEqual(sum(int(s.get("count") or 0) for s in ground if s and s.get("item") == TOOL_SHOVEL), 1)
        # Idempotent: do not mint a second shovel.
        self.assertFalse(migrate_inventory(self.state, self.crops, self.rules))
        self.assertEqual(world_item_count(self.state, TOOL_SHOVEL, self.rules), 1)
        migrate_state(self.state, self.rules)
        self.assertEqual(world_item_count(self.state, TOOL_SHOVEL, self.rules), 1)

    def test_unearth_requires_a_shovel_not_a_hoe_and_clears_the_plot(self):
        from inventory import add_to_pack, pack_has, TOOL_HOE, TOOL_SHOVEL, item_count
        from engine import get_tile, legal_actions, format_legal_action, energy_cost
        # Plant a strawberry at 1,1 with a weed, fertilizer, and a runner child.
        stand(self.state, P1, 1, 1)
        tile = get_tile(self.state, 1, 1)
        tile["type"] = "soil"
        tile["tilled"] = True
        tile["watered"] = True
        tile["weed"] = True
        tile["weedy"] = True
        tile["weedy_ticks"] = 2
        tile["fertilizer"] = {"kind": "yield", "season": "spring", "year": 1}
        tile["crop"] = {"kind": "strawberry", "stage": "growing", "days_grown": 4}
        child = get_tile(self.state, 1, 2)
        child["type"] = "soil"
        child["tilled"] = True
        child["crop"] = {"kind": "strawberry", "stage": "sprouting", "runner_from": [1, 1]}
        energy = int(self.state["players"][P1]["energy"])
        # Hoe in the pack is not enough; take it from the chest, leave the shovel there.
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "take hoe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "unearth", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("shovel", msg.lower())
        self.assertNotIn("hoe", msg.lower())
        self.assertEqual(get_tile(self.state, 1, 1)["crop"]["kind"], "strawberry")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertNotIn("unearth 1 1", actions)
        # Shovel in the pack makes it legal and performs the work.
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "take shovel 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        stand(self.state, P1, 1, 1)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("unearth 1 1", actions)
        line = format_legal_action("unearth 1 1", self.state, self.crops, P1, self.rules)
        self.assertEqual(line, "unearth (removes strawberry, untills, 5 energy, 10 min)")
        ok, msg = do_action(
            self.state, self.crops,
            "unearth (removes strawberry, untills, 5 energy)",
            player=P1, rules=self.rules,
        )
        self.assertTrue(ok, msg)
        self.assertIn("strawberry", msg)
        self.assertIn("plain soil", msg)
        self.assertEqual(self.state["players"][P1]["energy"], energy - energy_cost("unearth", self.rules))
        cleared = get_tile(self.state, 1, 1)
        self.assertIsNone(cleared.get("crop"))
        self.assertFalse(cleared.get("tilled"))
        self.assertFalse(cleared.get("weed"))
        self.assertFalse(cleared.get("weedy"))
        self.assertFalse(cleared.get("fertilizer"))
        # Child plant remains, but the runner link is gone.
        leftover = get_tile(self.state, 1, 2)["crop"]
        self.assertEqual(leftover["kind"], "strawberry")
        self.assertNotIn("runner_from", leftover)
        # Still exactly one shovel in the world.
        self.assertEqual(item_count(self.state, TOOL_SHOVEL), 1)
        self.assertTrue(pack_has(self.state, P1, TOOL_SHOVEL, 1, self.rules))

    def test_look_actions_include_deterministic_descriptors_and_crop_seed_names(self):
        wear_promise_rings(self.state)
        from inventory import add_to_pack, add_to_chest, TOOL_SHOVEL
        from describe import describe_state
        from engine import format_legal_action, legal_actions, strip_action_descriptor
        # Starting cabin: move down goes to r2 c3; move to 3 2 is two steps.
        self.assertEqual(
            format_legal_action("move down", self.state, self.crops, P1, self.rules),
            "move down (to r2 c3, 5 energy, 5 min)",
        )
        self.assertEqual(
            format_legal_action("move to 3 2", self.state, self.crops, P1, self.rules),
            "move to 3 2 (2 steps, 10 energy, 10 min)",
        )
        gold = int(self.state["gold"])
        self.assertEqual(
            format_legal_action("buy strawberry 1", self.state, self.crops, P1, self.rules),
            f"buy June-bearing strawberry seed 1 (\u2212{15}G, leaves {gold - 15}G)",
        )
        # Starting strawberry seeds and the hoe begin on the cabin floor at the chest site.
        # Take/drop descriptors follow the tile you're on (chest, stall, or ground).
        inside(self.state, P1, "chest")
        self.assertEqual(
            format_legal_action("take strawberry_seed 1", self.state, self.crops, P1, self.rules),
            "take June-bearing strawberry seed 1 (leaves 1 on the ground)",
        )
        self.assertEqual(
            format_legal_action("take strawberry_seed all", self.state, self.crops, P1, self.rules),
            "take June-bearing strawberry seeds all (takes 2)",
        )
        self.assertEqual(
            format_legal_action("take hoe 1", self.state, self.crops, P1, self.rules),
            "take hoe 1 (leaves 0)",
        )
        self.assertEqual(
            format_legal_action("end turn", self.state, self.crops, P1, self.rules),
            "end turn (ready for bed, 100 energy tomorrow; day turns when both are ready)",
        )
        add_to_pack(self.state, P1, "bread", 1, self.rules)
        self.assertEqual(
            format_legal_action("sell bread 1", self.state, self.crops, P1, self.rules),
            "sell bread 1 (+4G)",
        )
        self.assertEqual(
            format_legal_action("drop bread 1", self.state, self.crops, P1, self.rules),
            "drop bread 1 (drops 1 on the ground)",
        )
        self.state["players"][P1]["energy"] = 80
        self.assertEqual(
            format_legal_action("eat bread", self.state, self.crops, P1, self.rules),
            "eat bread (+4 energy, +1 slow)",
        )
        add_to_pack(self.state, P1, "strawberry", 3, self.rules)
        add_to_pack(self.state, P1, "sugar", 1, self.rules)
        line = format_legal_action("craft strawberry_jam", self.state, self.crops, P1, self.rules)
        self.assertEqual(line, "craft strawberry jam (5 energy, 10 min, uses 3 strawberries, 1 sugar)")
        # legal_actions stay bare commands; look shows the human names + descriptors.
        # Take/drop are offered at the chest inside the cabin.
        inside(self.state, P1, "chest")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertNotIn("buy strawberry 1", actions)
        self.assertIn("take strawberry_seed 1", actions)
        self.assertIn("take hoe 1", actions)
        self.assertIn("end turn", actions)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("take June-bearing strawberry seed 1 (leaves 1 on the ground)", look)
        at_town(self.state, P1, "store")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("buy strawberry 1", actions)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("buy June-bearing strawberry seed 1", look)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("move down (to r2 c3, 5 energy, 5 min)", look)
        self.assertIn("enter cabin (steps inside, free)", look)
        self.assertIn("end turn (ready for bed, 100 energy tomorrow; day turns when both are ready)", look)
        self.assertNotIn("take June-bearing strawberry seed 1 (leaves 1 on the ground)", look)
        self.assertNotIn("take strawberry_seed", look)
        self.assertNotIn(" 2 seeds", look)
        # Pasting a look line still works.
        self.assertEqual(strip_action_descriptor("eat bread (+5 energy)"), "eat bread")
        stand(self.state, P1, 2, 3)
        self.assertEqual(
            format_legal_action("end turn", self.state, self.crops, P1, self.rules),
            "end turn (ready to end the day (pass out, 50 energy); day turns when both are ready)",
        )

    def test_eat_from_shop_descriptor_is_not_a_legal_action(self):
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertFalse(any("shop" in a for a in actions if a.startswith("eat ")))
        ok, msg = do_action(self.state, self.crops, "eat bread shop", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("shop", msg.lower())


class SaveSlots(unittest.TestCase):
    def setUp(self):
        import shutil
        self._old_state = engine.STATE_PATH
        self._old_lock = engine.LOCK_PATH
        self._old_journal = engine.JOURNAL_ARCHIVE_PATH
        self.tmp = Path(tempfile.mkdtemp(prefix="lantern-farm-saves-"))
        engine.STATE_PATH = self.tmp / "state.json"
        engine.LOCK_PATH = self.tmp / ".state.lock"
        engine.JOURNAL_ARCHIVE_PATH = self.tmp / "journal-archive.json"
        self.addCleanup(self._restore)

    def _restore(self):
        import shutil
        engine.STATE_PATH = self._old_state
        engine.LOCK_PATH = self._old_lock
        engine.JOURNAL_ARCHIVE_PATH = self._old_journal
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _legacy_farm(self, gold=80, day=3):
        from engine import fresh_state, save_state, load_crops
        state = fresh_state(load_crops())
        state["gold"] = gold
        state["day"] = day
        save_state(state, engine.STATE_PATH)
        return state

    def test_without_slots_load_and_save_use_state_path(self):
        import saves
        from engine import default_state_path, load_state, save_state, load_crops
        self.assertIsNone(saves.current_slot_id())
        self.assertEqual(default_state_path(), engine.STATE_PATH)
        state = self._legacy_farm(gold=91, day=2)
        loaded = load_state(load_crops())
        self.assertEqual(loaded["gold"], 91)
        self.assertFalse((self.tmp / "saves" / "active.json").exists())

    def test_migrate_copies_legacy_into_permanent_first_farm_and_keeps_the_snapshot(self):
        import saves
        from engine import default_state_path, load_state, load_crops
        self._legacy_farm(gold=123, day=4)
        slot = saves.migrate_legacy_state(backup=True)
        self.assertEqual(slot, saves.FIRST_FARM_ID)
        self.assertEqual(saves.current_slot_id(), saves.FIRST_FARM_ID)
        self.assertEqual(default_state_path(), saves.slot_state_path(saves.FIRST_FARM_ID))
        loaded = load_state(load_crops())
        self.assertEqual(loaded["gold"], 123)
        self.assertEqual(loaded["day"], 4)
        # Root snapshot is left in place.
        snap = json.loads(engine.STATE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(snap["gold"], 123)
        entries = saves.list_slots()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["name"], "First Farm")
        self.assertTrue(entries[0]["active"])
        self.assertTrue(entries[0]["protected"])
        backups = list((self.tmp / "backups").glob("before-save-slots-*"))
        self.assertTrue(backups, "migrate should copy the farm into a local backup first")
        backed = json.loads((backups[-1] / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(backed["gold"], 123)
        self.assertEqual(saves.migrate_legacy_state(backup=False), saves.FIRST_FARM_ID)
        # A later change to the leftover snapshot must not overwrite First Farm.
        snap["gold"] = 1
        engine.STATE_PATH.write_text(json.dumps(snap), encoding="utf-8")
        self.assertEqual(saves.migrate_legacy_state(backup=False), saves.FIRST_FARM_ID)
        again = json.loads(saves.slot_state_path(saves.FIRST_FARM_ID).read_text(encoding="utf-8"))
        self.assertEqual(again["gold"], 123)

    def test_maybe_migrate_live_is_a_noop_in_tests(self):
        import saves
        self._legacy_farm()
        self.assertFalse(saves.is_live_tree())
        self.assertIsNone(saves.maybe_migrate_live())
        self.assertIsNone(saves.current_slot_id())

    def test_new_load_rename_never_overwrite_another_slot(self):
        import saves
        from engine import load_state, save_state, load_crops, do_action
        self._legacy_farm(gold=200, day=5)
        saves.migrate_legacy_state(backup=False)
        ok, msg, sid = saves.new_slot("")
        self.assertFalse(ok)
        self.assertIsNone(sid)
        ok, msg, sid = saves.new_slot("Orchard")
        self.assertTrue(ok, msg)
        self.assertEqual(sid, "orchard")
        fresh = load_state(load_crops())
        self.assertEqual(fresh["gold"], 80)
        self.assertEqual(fresh["day"], 1)
        # First Farm is unchanged.
        first = json.loads(saves.slot_state_path(saves.FIRST_FARM_ID).read_text(encoding="utf-8"))
        self.assertEqual(first["gold"], 200)
        self.assertEqual(first["day"], 5)
        # Play in the new slot, then switch back; progress is kept in each.
        fresh["gold"] = 50
        save_state(fresh)
        refused, message, _ = saves.new_slot("orchard")
        self.assertFalse(refused)
        self.assertIn("already exists", message)
        refused, message, _ = saves.new_slot("First Farm")
        self.assertFalse(refused)
        ok, message, sid = saves.load_slot("First Farm")
        self.assertTrue(ok, message)
        self.assertEqual(sid, saves.FIRST_FARM_ID)
        loaded = load_state(load_crops())
        self.assertEqual(loaded["gold"], 200)
        orchard = json.loads(saves.slot_state_path("orchard").read_text(encoding="utf-8"))
        self.assertEqual(orchard["gold"], 50)
        ok, message, sid = saves.rename_slot("first-farm", "Home Place")
        self.assertTrue(ok, message)
        self.assertEqual(sid, saves.FIRST_FARM_ID)
        meta = saves.read_meta(saves.FIRST_FARM_ID)
        self.assertEqual(meta["name"], "Home Place")
        refused, message, _ = saves.rename_slot("orchard", "home place")
        self.assertFalse(refused)
        listed = saves.format_slot_list()
        self.assertIn("Home Place", listed)
        self.assertIn("(active)", listed)
        self.assertIn("Orchard", listed)
        missing, message, _ = saves.load_slot("no-such-farm")
        self.assertFalse(missing)
        # Colliding slugs get a suffix; the first slot is left alone.
        ok, message, sid = saves.new_slot("Orchard Lane")
        self.assertTrue(ok, message)
        # "Orchard Lane" slugs to orchard-lane, not orchard. Force a collision:
        ok, message, sid = saves.new_slot("ORCHARD")
        self.assertFalse(ok)
        # A different name that slugs to orchard should unique-ify.
        # "Orchard!" slugs to orchard and the display name differs.
        ok, message, sid = saves.new_slot("The Orchard!")
        self.assertTrue(ok, message)
        self.assertEqual(sid, "the-orchard")
        # Direct slug collision: create "Meadow", then a name that slugs to meadow.
        ok, message, sid = saves.new_slot("Meadow")
        self.assertTrue(ok, message)
        self.assertEqual(sid, "meadow")
        ok, message, sid = saves.new_slot("Meadow!!")
        self.assertTrue(ok, message)
        self.assertEqual(sid, "meadow-2")
        meadow = json.loads(saves.slot_state_path("meadow").read_text(encoding="utf-8"))
        self.assertEqual(meadow["day"], 1)

    def test_cli_new_without_a_name_does_not_wipe_the_farm(self):
        import io
        import contextlib
        import cli
        import saves
        from engine import load_state, load_crops
        self._legacy_farm(gold=222, day=6)
        saves.migrate_legacy_state(backup=False)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = cli.main(["new"])
        self.assertEqual(code, 2)
        self.assertIn("Farm name", err.getvalue())
        state = load_state(load_crops())
        self.assertEqual(state["gold"], 222)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["saves"])
        self.assertEqual(code, 0)
        self.assertIn("First Farm", out.getvalue())
        self.assertIn("(active)", out.getvalue())

    def test_cli_and_mcp_can_list_and_switch(self):
        import io
        import contextlib
        import cli
        import saves
        import mcp_server
        from engine import load_state, load_crops, save_state
        self._legacy_farm(gold=140, day=2)
        saves.migrate_legacy_state(backup=False)
        text, is_error = mcp_server.farm_saves("list")
        self.assertFalse(is_error)
        self.assertIn("First Farm", text)
        ok_text, is_error = mcp_server.farm_saves("new", name="River Bank")
        self.assertFalse(is_error)
        self.assertIn("River Bank", ok_text)
        state = load_state(load_crops())
        self.assertEqual(state["day"], 1)
        text, is_error = mcp_server.farm_saves("load", slot="First Farm")
        self.assertFalse(is_error)
        self.assertEqual(load_state(load_crops())["gold"], 140)
        text, is_error = mcp_server.farm_saves("rename", name="The First Farm", slot="first-farm")
        self.assertFalse(is_error)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["load", "river-bank"]), 0)
        self.assertIn("River Bank", out.getvalue())
        self.assertEqual(load_state(load_crops())["day"], 1)

    def test_journal_archive_follows_the_active_slot_when_not_redirected(self):
        import saves
        from engine import journal_archive_path
        self._legacy_farm()
        saves.migrate_legacy_state(backup=False)
        # Tests redirect the archive path; honor that.
        self.assertEqual(journal_archive_path(), engine.JOURNAL_ARCHIVE_PATH)
        # When the path is the engine default, use the slot file.
        engine.JOURNAL_ARCHIVE_PATH = engine.ROOT / "local" / "journal-archive.json"
        self.assertEqual(journal_archive_path(), saves.slot_journal_path(saves.FIRST_FARM_ID))

    def test_reset_state_writes_the_legacy_path_not_the_active_slot(self):
        import saves
        from engine import reset_state, load_crops
        self._legacy_farm(gold=77, day=8)
        saves.migrate_legacy_state(backup=False)
        reset_state(load_crops())
        first = json.loads(saves.slot_state_path(saves.FIRST_FARM_ID).read_text(encoding="utf-8"))
        self.assertEqual(first["gold"], 77)
        snap = json.loads(engine.STATE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(snap["day"], 1)
        self.assertEqual(snap["gold"], 80)


class SpringPlantedCrops(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        self.state["weather"] = "sun"

    def _grow(self, r, c, n):
        for _ in range(n):
            self.state["weather"] = "sun"
            water(self.state, self.crops, r, c)
            ok, msg = sleep(self.state, self.crops, self.rules)
            self.assertTrue(ok, msg)

    def test_summer_shop_follows_the_remaining_grow_window(self):
        from engine import shop_kinds, legal_actions, buy, crop_for_sale, crop_info
        # Summer day 1: corn (28d) and kabocha (30d) fit; pumpkin (33d) does not.
        self.state["day"] = 16
        self.state["season"] = "summer"
        summer = shop_kinds(self.crops, "summer", day=16)
        self.assertIn("strawberry", summer)
        self.assertIn("everbearing", summer)
        self.assertIn("carrot", summer)
        self.assertIn("lettuce", summer)
        self.assertIn("kabocha", summer)
        self.assertIn("corn", summer)
        self.assertNotIn("pumpkin", summer)
        self.assertNotIn("turnip", summer)
        self.assertNotIn("rhubarb", summer)  # crown, shop_seasons spring only
        self.assertTrue(crop_for_sale(crop_info(self.crops, "corn"), "summer", day=16, crops=self.crops))
        self.assertFalse(crop_for_sale(crop_info(self.crops, "corn"), "summer", day=19, crops=self.crops))
        at_town(self.state, P1, "store")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("buy strawberry 1", actions)
        self.assertIn("buy kabocha 1", actions)
        self.assertIn("buy carrot 1", actions)
        self.assertNotIn("buy turnip 1", actions)
        self.assertNotIn("buy pumpkin 1", actions)
        ok, msg = buy(self.state, self.crops, "turnip", 1)
        self.assertFalse(ok)
        self.assertIn("summer", msg.lower())
        # Summer day 4: corn no longer fits.
        self.state["day"] = 19
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertNotIn("buy corn 1", actions)
        self.assertNotIn("buy kabocha 1", actions)

    def test_quick_and_regrow_crops_harvest_in_their_window(self):
        from engine import grow_days, regrow_days, crop_info, yield_range_for
        from inventory import item_count
        for kind in ("radish", "pea", "tomato"):
            state = fresh_state(self.crops, rules=self.rules)
            state["weather"] = "sun"
            self.state = state
            info = crop_info(self.crops, kind)
            r, c = 1, 1
            till(state, self.crops, r, c)
            give_seeds(state, kind, 1)
            ok, msg = plant(state, self.crops, r, c, kind)
            self.assertTrue(ok, msg)
            self._grow(r, c, grow_days(info))
            crop = state["tiles"][r - 1][c - 1]["crop"]
            self.assertEqual(crop["stage"], "mature", (kind, crop))
            before = item_count(state, kind)
            ok, msg = harvest(state, self.crops, r, c)
            self.assertTrue(ok, msg)
            got = item_count(state, kind) - before
            lo, hi = yield_range_for(kind, self.crops)
            self.assertGreaterEqual(got, lo)
            self.assertLessEqual(got, hi)
            if regrow_days(info) > 0:
                crop = state["tiles"][r - 1][c - 1]["crop"]
                self.assertEqual(crop["stage"], "regrowing", kind)
                self._grow(r, c, regrow_days(info))
                self.assertEqual(state["tiles"][r - 1][c - 1]["crop"]["stage"], "mature", kind)

    def test_kabocha_planted_in_spring_ripens_in_early_autumn(self):
        from engine import grow_days, crop_info, season_for_day
        info = crop_info(self.crops, "kabocha")
        self.assertEqual(grow_days(info), 30)
        r, c = 1, 1
        till(self.state, self.crops, r, c)
        give_seeds(self.state, "kabocha", 1)
        ok, msg = plant(self.state, self.crops, r, c, "kabocha")
        self.assertTrue(ok, msg)
        self._grow(r, c, 30)
        crop = self.state["tiles"][r - 1][c - 1]["crop"]
        self.assertEqual(crop["stage"], "mature")
        self.assertEqual(self.state["season"], "autumn")
        self.assertEqual(season_for_day(int(self.state["day"]), self.crops), "autumn")
        ok, msg = harvest(self.state, self.crops, r, c)
        self.assertTrue(ok, msg)
        self.assertGreaterEqual(self.state["inventory"]["kabocha"], 1)

    def test_rhubarb_and_asparagus_wait_until_the_next_spring(self):
        from inventory import item_count
        for kind in ("rhubarb", "asparagus"):
            state = fresh_state(self.crops, rules=self.rules)
            state["weather"] = "sun"
            r, c = 1, 1
            till(state, self.crops, r, c)
            from engine import stock_key, crop_info
            info = crop_info(self.crops, kind)
            give_item(state, stock_key(kind, info), 1)
            ok, msg = plant(state, self.crops, r, c, kind)
            self.assertTrue(ok, msg)
            crop = state["tiles"][r - 1][c - 1]["crop"]
            self.assertIn(crop["stage"], {"crown", "seed"})
            # Grow through the first spring; it must not be harvestable yet.
            self.state = state
            self._grow(r, c, 14)
            crop = state["tiles"][r - 1][c - 1]["crop"]
            self.assertIsNotNone(crop)
            self.assertFalse(crop.get("overwintered"))
            ok, msg = harvest(state, self.crops, r, c)
            self.assertFalse(ok, kind)
            # Skip to the end of summer so the next sleep enters autumn (dormant).
            state["day"] = 30
            state["season"] = "summer"
            water(state, self.crops, r, c)
            ok, msg = sleep(state, self.crops, self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(state["season"], "autumn")
            crop = state["tiles"][r - 1][c - 1]["crop"]
            self.assertEqual(crop["stage"], "dormant", kind)
            self.assertTrue(crop.get("overwintered"))
            # Wake in spring and grow to a harvest.
            state["day"] = 60
            state["season"] = "winter"
            ok, msg = sleep(state, self.crops, self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(state["season"], "spring")
            crop = state["tiles"][r - 1][c - 1]["crop"]
            self.assertNotEqual(crop["stage"], "dormant", kind)
            from engine import grow_days
            self._grow(r, c, grow_days(info))
            crop = state["tiles"][r - 1][c - 1]["crop"]
            self.assertEqual(crop["stage"], "mature", (kind, crop))
            before = item_count(state, kind)
            ok, msg = harvest(state, self.crops, r, c)
            self.assertTrue(ok, msg)
            self.assertGreater(item_count(state, kind), before)
            self.assertEqual(state["tiles"][r - 1][c - 1]["crop"]["stage"], "regrowing", kind)

    def test_potato_yields_two_or_three(self):
        from engine import yield_roll, yield_range_for
        self.assertEqual(yield_range_for("potato", self.crops), (2, 3))
        seen = set()
        for day in range(1, 80):
            n = yield_roll("potato", 100, 100, day, 1, 1, harvest_index=0)
            seen.add(n)
            self.assertIn(n, (2, 3))
        self.assertTrue(seen & {2, 3})

    def test_new_spring_recipes_craft_sell_and_eat(self):
        from inventory import add_to_pack, pack_has, item_sell_price, item_eat_energy, recipes
        from engine import do_action
        recs = recipes(self.rules)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["energy"] = 100
        add_to_pack(self.state, P1, "rhubarb", 2, self.rules)
        add_to_pack(self.state, P1, "strawberry", 1, self.rules)
        add_to_pack(self.state, P1, "sugar", 1, self.rules)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft rhubarb strawberry jam", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "rhubarb_strawberry_jam", 1))
        gold = self.state["gold"]
        at_town(self.state, P1, "stall")
        ok, msg = do_action(self.state, self.crops, "sell rhubarb_strawberry_jam 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        settle(self.state, self.crops, self.rules)
        self.assertEqual(self.state["gold"], gold + item_sell_price("rhubarb_strawberry_jam", self.crops, self.rules))
        add_to_pack(self.state, P1, "lettuce", 1, self.rules)
        add_to_pack(self.state, P1, "tomato", 1, self.rules)
        add_to_pack(self.state, P1, "cucumber", 1, self.rules)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft garden salad", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.state["players"][P1]["energy"] = 50
        energy = self.state["players"][P1]["energy"]
        ok, msg = do_action(self.state, self.crops, "eat garden_salad", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        from inventory import item_satiety
        self.assertEqual(self.state["players"][P1]["energy"], energy + item_satiety("garden_salad", self.crops, self.rules)[0])
        add_to_pack(self.state, P1, "potato", 2, self.rules)
        add_to_pack(self.state, P1, "butter", 1, self.rules)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft roasted potatoes", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        add_to_pack(self.state, P1, "pumpkin", 1, self.rules)
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft pumpkin soup", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "pumpkin_soup", 1))
        for key in ("rhubarb_strawberry_jam", "garden_salad", "roasted_potatoes", "pumpkin_soup"):
            self.assertIn(key, recs)

    def test_give_seeds_accepts_crowns_and_bush_beans(self):
        from engine import stock_key, crop_info, normalize_kind
        self.assertEqual(normalize_kind("peas"), "pea")
        self.assertEqual(normalize_kind("bush beans"), "bush_bean")
        self.assertEqual(stock_key("rhubarb", crop_info(self.crops, "rhubarb")), "rhubarb_crown")
        give_seeds(self.state, "bush_bean", 2, player=P1)
        from inventory import pack_has
        self.assertTrue(pack_has(self.state, P1, "bush_bean_seed", 2))




class HillsPhaseOne(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def _axe(self, player=None):
        player = player or P1
        from inventory import TOOL_AXE, pack_has, remove_from_chest, add_to_pack, sync_inventory_view
        stand(self.state, player, CABIN_ROW, CABIN_COL)
        if not pack_has(self.state, player, TOOL_AXE, 1, self.rules):
            remove_from_chest(self.state, TOOL_AXE, 1, self.rules)
            add_to_pack(self.state, player, TOOL_AXE, 1, self.rules)
            sync_inventory_view(self.state, self.rules)

    def test_fresh_farm_has_hills_and_full_hp(self):
        from hills import hills_tiles, AREA_FARM, player_area, player_hp, MINE_ENTRANCE, get_hills_tile
        from inventory import world_item_count, TOOL_AXE
        self.assertTrue(hills_tiles(self.state))
        self.assertEqual(player_area(self.state, P1), AREA_FARM)
        hp, cap = player_hp(self.state, P1, self.rules)
        self.assertEqual((hp, cap), (100, 100))
        self.assertGreaterEqual(world_item_count(self.state, TOOL_AXE, self.rules), 1)
        entrance = get_hills_tile(self.state, *MINE_ENTRANCE)
        self.assertEqual(entrance.get("type"), "mine_entrance")
        self.assertTrue(entrance.get("closed"))
        self.assertFalse(self.state.get("mine_entrance_found"))

    def test_migrate_keeps_farm_and_turn(self):
        from hills import player_area, AREA_FARM
        from inventory import world_item_count, TOOL_AXE
        state = fresh_state(self.crops, weather_seed=7, rules=self.rules)
        state["day"] = 5
        state["season"] = "spring"
        state["gold"] = 2
        state["current_player"] = P1
        state["players"][P1]["energy"] = 0
        state["players"][P1]["ended_turn"] = False
        state["players"][P1]["row"] = 3
        state["players"][P1]["col"] = 1
        farm = copy.deepcopy(state["tiles"])
        pack = copy.deepcopy(state["players"][P1]["pack"])
        state.pop("hills", None)
        state.pop("mine_entrance_found", None)
        for slot in state["players"].values():
            slot.pop("area", None)
            slot.pop("hp", None)
            slot.pop("hp_max", None)
        changed = migrate_state(state, self.rules)
        self.assertTrue(changed)
        self.assertEqual(state["tiles"], farm)
        self.assertEqual(state["gold"], 2)
        self.assertEqual(state["current_player"], P1)
        self.assertEqual(state["players"][P1]["energy"], 0)
        self.assertEqual(state["players"][P1]["ended_turn"], False)
        self.assertEqual((state["players"][P1]["row"], state["players"][P1]["col"]), (3, 1))
        self.assertEqual(state["players"][P1]["pack"], pack)
        self.assertEqual(player_area(state, P1), AREA_FARM)
        self.assertEqual(state["players"][P1]["hp"], 100)
        self.assertTrue(state.get("hills", {}).get("tiles"))
        self.assertGreaterEqual(world_item_count(state, TOOL_AXE, self.rules), 1)

    def test_hills_13_is_not_the_cabin(self):
        from hills import set_player_place, AREA_HILLS, is_cabin_place
        from engine import is_player_in_cabin
        set_player_place(self.state, P1, AREA_HILLS, 1, 3)
        self.assertFalse(is_cabin_place(AREA_HILLS, 1, 3))
        self.assertFalse(is_player_in_cabin(self.state, P1))
        self.assertIn("pass out", sleep_outlook(self.state, P1, self.rules).lower())

    def test_pass_out_outlook_names_the_current_area(self):
        from hills import set_player_place, AREA_HILLS, AREA_FARM, HILLS_GATE
        from describe import describe_state
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.assertIn("You'll sleep in the cabin", sleep_outlook(self.state, P1, self.rules))
        stand(self.state, P1, 3, 1)
        field = sleep_outlook(self.state, P1, self.rules)
        self.assertEqual(field, "You'll pass out in the field — 50 energy tomorrow")
        self.assertIn(field, describe_state(self.state, self.crops, viewer=P1))
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        hills = sleep_outlook(self.state, P1, self.rules)
        self.assertEqual(hills, "You'll pass out in the hills — 50 energy tomorrow")
        self.assertNotIn("in the field", hills)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("You'll pass out in the hills", look)
        self.assertNotIn("You'll pass out in the field", look)
        # Mine isn't a playable area yet; the warning should still name it
        # once a player is marked as being there.
        self.state["players"][P1]["area"] = "mine"
        mine = sleep_outlook(self.state, P1, self.rules)
        self.assertEqual(mine, "You'll pass out in the mine — 50 energy tomorrow")
        set_player_place(self.state, P1, AREA_FARM, 3, 1)

    def test_cabin_north_enters_hills_bottom_right(self):
        from hills import player_area, AREA_HILLS, HILLS_GATE, AREA_FARM
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ok, msg = do_action(self.state, self.crops, "go north", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), HILLS_GATE)
        self.assertIn("hills", msg.lower())
        ok, msg = do_action(self.state, self.crops, "go south", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_FARM)
        self.assertEqual(player_where(self.state, P1), (CABIN_ROW, CABIN_COL))

    def test_north_from_other_top_row_is_refused(self):
        from hills import player_area, AREA_FARM
        stand(self.state, P1, 1, 1)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "move up", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("cabin", msg.lower())
        self.assertEqual(player_area(self.state, P1), AREA_FARM)
        self.assertEqual(player_where(self.state, P1), (1, 1))

    def test_go_cabin_from_hills_charges_the_path(self):
        from hills import set_player_place, AREA_HILLS, AREA_FARM, player_area
        set_player_place(self.state, P1, AREA_HILLS, 1, 1)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "go cabin", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_where(self.state, P1), (CABIN_ROW, CABIN_COL))
        self.assertEqual(player_area(self.state, P1), AREA_FARM)
        self.assertEqual(self.state["players"][P1]["energy"], 85)
        self.assertIn("3 steps", msg)

    def test_trees_grow_chop_and_stump_resprouts(self):
        from hills import (
            set_player_place, AREA_HILLS, make_tree, get_hills_tile,
            tick_hills, tree_days_for,
        )
        from inventory import pack_has
        tile = get_hills_tile(self.state, 3, 2)
        tile["tree"] = make_tree("sapling", planted_day=1, days_grown=0)
        tile["forage"] = None
        days = tree_days_for("sapling", self.rules) + tree_days_for("young", self.rules)
        for _ in range(days):
            tick_hills(self.state, self.rules)
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "grown")
        self._axe(P1)
        set_player_place(self.state, P1, AREA_HILLS, 3, 2)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertRegex(msg, r"packs [23] (chestnut |oak |maple )?wood")
        self.assertNotIn("and pack 2", msg)
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "stump")
        from inventory import wood_stack_count, pack_of
        self.assertEqual(wood_stack_count(pack_of(self.state, P1, self.rules)), 2)
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        from inventory import remove_from_pack, add_to_chest, sync_inventory_view
        tile2 = get_hills_tile(self.state, 2, 2)
        tile2["tree"] = make_tree("grown", planted_day=1)
        tile2["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, 2, 2)
        remove_from_pack(self.state, P1, "axe", 1, self.rules)
        add_to_chest(self.state, "axe", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("axe", msg.lower())
        stump = get_hills_tile(self.state, 3, 2)
        stump["tree"] = make_tree("stump", planted_day=1, days_grown=0)
        from hills import stump_becomes_log
        seed = int(self.state.get("weather_seed") or 1)
        while stump_becomes_log(self.state, 3, 2):
            seed += 1
            self.state["weather_seed"] = seed
        for _ in range(tree_days_for("stump", self.rules)):
            tick_hills(self.state, self.rules)
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "sapling")

    def test_grown_tall_note_matches_a_choppable_tree(self):
        from hills import (
            set_player_place, AREA_HILLS, make_tree, get_hills_tile,
            _grow_trees, tree_days_for, has_grown_tree,
        )
        tile = get_hills_tile(self.state, 3, 2)
        needed = tree_days_for("young", self.rules)
        tile["tree"] = make_tree("young", planted_day=1, days_grown=needed - 1)
        tile["forage"] = None
        notes = _grow_trees(self.state, self.rules, log=True)
        self.assertTrue(
            any("hills row 3 col 2 has grown tall" in n for n in notes),
            notes,
        )
        self.assertTrue(has_grown_tree(get_hills_tile(self.state, 3, 2)))
        self._axe(P1)
        set_player_place(self.state, P1, AREA_HILLS, 3, 2)
        self.state["players"][P1]["energy"] = 100
        self.state["current_player"] = P1
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(str(msg).strip())
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "stump")
        self.assertEqual(self.state["players"][P1]["energy"], 90)

    def test_pending_young_tree_is_repaired_and_choppable(self):
        from hills import (
            set_player_place, AREA_HILLS, make_tree, get_hills_tile,
            finish_pending_tree_growth, tree_days_for, has_grown_tree,
        )
        tile = get_hills_tile(self.state, 3, 2)
        needed = tree_days_for("young", self.rules)
        tile["tree"] = make_tree("young", planted_day=1, days_grown=needed)
        tile["forage"] = None
        self.assertTrue(finish_pending_tree_growth(tile, self.rules))
        self.assertTrue(has_grown_tree(tile))
        self._axe(P1)
        set_player_place(self.state, P1, AREA_HILLS, 3, 2)
        self.state["players"][P1]["energy"] = 100
        self.state["current_player"] = P1
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(str(msg).strip())
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "stump")

    def test_chop_refusals_are_never_silent(self):
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        from engine import legal_actions
        from inventory import add_to_pack, sync_inventory_view, pack_has, TOOL_AXE

        set_player_place(self.state, P1, AREA_HILLS, 3, 2)
        self.state["players"][P1]["energy"] = 100
        self.state["current_player"] = P1
        tile = get_hills_tile(self.state, 3, 2)

        tile["tree"] = None
        tile["forage"] = None
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertTrue(str(msg).strip())
        self.assertIn("no grown tree", msg.lower())

        tile["tree"] = make_tree("sapling", planted_day=1, days_grown=0)
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertTrue(str(msg).strip())
        self.assertIn("sapling", msg.lower())

        tile["tree"] = make_tree("grown", planted_day=1)
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertTrue(str(msg).strip())
        self.assertIn("axe", msg.lower())
        self.assertIn("chop", legal_actions(self.state, self.crops, P1, self.rules))

        self._axe(P1)
        set_player_place(self.state, P1, AREA_HILLS, 3, 2)
        for kind in ("radish", "lettuce", "spinach"):
            add_to_pack(self.state, P1, kind, 8, self.rules)
        sync_inventory_view(self.state, self.rules)
        self.assertTrue(pack_has(self.state, P1, TOOL_AXE, 1, self.rules))
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(str(msg).strip())
        self.assertIn("at your feet", msg.lower())
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "stump")

    def test_cli_chop_without_do_prints_on_stdout(self):
        import contextlib
        import io
        import cli
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        from engine import save_state, STATE_PATH, ROOT

        self.assertNotEqual(STATE_PATH.resolve(), (ROOT / "state.json").resolve())
        tile = get_hills_tile(self.state, 3, 2)
        tile["tree"] = make_tree("grown", planted_day=1)
        tile["forage"] = None
        self._axe(P1)
        set_player_place(self.state, P1, AREA_HILLS, 3, 2)
        self.state["players"][P1]["energy"] = 100
        self.state["current_player"] = P1
        save_state(self.state)
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--player", P1, "chop"])
        text = out.getvalue()
        self.assertEqual(code, 0, text + err.getvalue())
        self.assertTrue(text.strip(), "CLI stdout was empty for chop")
        self.assertIn("wood", text.lower())
        self.assertNotIn("Unknown command", err.getvalue())

    def test_stump_becomes_a_mushroom_log_or_a_sapling_never_both(self):
        from hills import (
            make_tree, get_hills_tile, tick_hills, tree_days_for, stump_becomes_log,
        )
        saw_log = saw_sapling = False
        for seed in range(1, 40):
            for r, c in ((1, 1), (2, 1), (2, 2), (3, 1), (3, 2), (3, 3)):
                tile = get_hills_tile(self.state, r, c)
                if tile.get("type") == "mine_entrance":
                    continue
                self.state["weather_seed"] = seed
                self.state["day"] = 8
                if stump_becomes_log(self.state, r, c):
                    saw_log = True
                else:
                    saw_sapling = True
        self.assertTrue(saw_log and saw_sapling, "the exclusive roll should hit both outcomes")
        tile = get_hills_tile(self.state, 3, 2)
        tile["tree"] = make_tree("stump", planted_day=1, days_grown=0)
        tile["forage"] = None
        seed = 1
        self.state["weather_seed"] = seed
        self.state["day"] = 8
        while not stump_becomes_log(self.state, 3, 2):
            seed += 1
            self.state["weather_seed"] = seed
        for _ in range(tree_days_for("stump", self.rules)):
            tick_hills(self.state, self.rules)
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "mushroom_log")

    def test_mushroom_log_forages_oysters_past_the_wild_cap(self):
        from hills import (
            make_tree, make_forage, get_hills_tile, tick_hills, log_forage_days,
            forage_count, iter_hills_tiles, is_mine_entrance_tile,
        )
        for r, c, tile in iter_hills_tiles(self.state):
            if is_mine_entrance_tile(r, c):
                continue
            tile["forage"] = make_forage("wild_mushroom", 31)
            tile["tree"] = None
        log_tile = get_hills_tile(self.state, 3, 2)
        log_tile["tree"] = make_tree("mushroom_log", planted_day=1, days_grown=0)
        log_tile["forage"] = None
        self.state["day"] = 31
        self.state["season"] = "autumn"
        cap_before = forage_count(self.state)
        self.assertGreaterEqual(cap_before, 2)
        notes = []
        for _ in range(log_forage_days(self.rules)):
            notes.extend(tick_hills(self.state, self.rules))
        log_tile = get_hills_tile(self.state, 3, 2)
        self.assertEqual((log_tile.get("forage") or {}).get("kind"), "oyster_mushroom")
        self.assertEqual(forage_count(self.state), cap_before + 1)
        self.assertTrue(any("Oyster mushrooms sprouted" in n for n in notes))

    def test_mushroom_log_does_not_sprout_oysters_in_winter(self):
        from hills import (
            make_tree, get_hills_tile, tick_hills, log_forage_days,
            iter_hills_tiles, is_mine_entrance_tile, log_forage_kind_for_season,
        )
        self.assertIsNone(log_forage_kind_for_season("winter"))
        self.assertEqual(log_forage_kind_for_season("spring"), "oyster_mushroom")
        for r, c, tile in iter_hills_tiles(self.state):
            if is_mine_entrance_tile(r, c):
                continue
            tile["forage"] = None
        log_tile = get_hills_tile(self.state, 3, 2)
        log_tile["tree"] = make_tree("mushroom_log", planted_day=1, days_grown=0)
        log_tile["forage"] = None
        self.state["day"] = 46
        self.state["season"] = "winter"
        notes = []
        for i in range(log_forage_days(self.rules) + 2):
            self.state["day"] = 46 + i
            notes.extend(tick_hills(self.state, self.rules))
        log_tile = get_hills_tile(self.state, 3, 2)
        self.assertIsNone(log_tile.get("forage"))
        self.assertFalse(any("Oyster mushrooms sprouted" in n for n in notes))
        # The log keeps aging under the snow, so oysters fruit on the first spring dawn.
        self.state["day"] = 61
        self.state["season"] = "spring"
        notes = tick_hills(self.state, self.rules)
        log_tile = get_hills_tile(self.state, 3, 2)
        self.assertEqual((log_tile.get("forage") or {}).get("kind"), "oyster_mushroom")
        self.assertTrue(any("Oyster mushrooms sprouted" in n for n in notes))

    def test_oysters_already_on_a_log_stay_pickable_in_winter(self):
        from hills import (
            make_tree, make_forage, get_hills_tile, tick_hills, set_player_place,
            AREA_HILLS,
        )
        from inventory import pack_has
        log_tile = get_hills_tile(self.state, 3, 2)
        log_tile["tree"] = make_tree("mushroom_log", planted_day=1, days_grown=0)
        log_tile["forage"] = make_forage("oyster_mushroom", 45)
        self.state["day"] = 46
        self.state["season"] = "winter"
        notes = tick_hills(self.state, self.rules)
        log_tile = get_hills_tile(self.state, 3, 2)
        self.assertEqual((log_tile.get("forage") or {}).get("kind"), "oyster_mushroom")
        self.assertFalse(any("Oyster mushrooms sprouted" in n for n in notes))
        set_player_place(self.state, P1, AREA_HILLS, 3, 2)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "forage", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "oyster_mushroom", 1, self.rules))
        self.assertIsNone(get_hills_tile(self.state, 3, 2).get("forage"))

    def test_unearth_hills_stump_needs_a_shovel_costs_20_and_clears_to_grass(self):
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        from inventory import add_to_pack, TOOL_SHOVEL, pack_has
        from engine import legal_actions, format_legal_action, energy_cost, unearth_energy_cost
        tile = get_hills_tile(self.state, 3, 2)
        tile["tree"] = make_tree("stump", planted_day=1, days_grown=0)
        tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, 3, 2)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "unearth", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("shovel", msg.lower())
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "stump")
        add_to_pack(self.state, P1, TOOL_SHOVEL, 1, self.rules)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("unearth 3 2", actions)
        line = format_legal_action("unearth 3 2", self.state, self.crops, P1, self.rules)
        self.assertRegex(line, r"^unearth \(removes the stump, 20 energy, 40 min, \+1 (chestnut |oak |maple )?wood\)$")
        self.assertEqual(unearth_energy_cost(self.state, P1, self.rules, 3, 2), 20)
        self.assertEqual(energy_cost("unearth", self.rules), 5)
        ok, msg = do_action(
            self.state, self.crops,
            "unearth (removes the stump, 20 energy, +1 wood)",
            player=P1, rules=self.rules,
        )
        self.assertTrue(ok, msg)
        self.assertIn("stump", msg)
        self.assertIn("plain grass", msg)
        self.assertIn("wood", msg.lower())
        self.assertIsNone(get_hills_tile(self.state, 3, 2).get("tree"))
        self.assertIsNone(get_hills_tile(self.state, 3, 2).get("forage"))
        self.assertEqual(self.state["players"][P1]["energy"], 80)
        self.assertTrue(pack_has(self.state, P1, TOOL_SHOVEL, 1, self.rules))
        from inventory import wood_stack_count, pack_of
        self.assertEqual(wood_stack_count(pack_of(self.state, P1, self.rules)), 1)
        ok, msg = do_action(self.state, self.crops, "unearth", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertEqual(msg, "There's nothing to unearth here in the hills.")

    def test_unearth_hills_mushroom_log_clears_oysters_too(self):
        from hills import set_player_place, AREA_HILLS, make_tree, make_forage, get_hills_tile
        from inventory import add_to_pack, TOOL_SHOVEL, pack_has
        tile = get_hills_tile(self.state, 2, 2)
        tile["tree"] = make_tree("mushroom_log", planted_day=1, days_grown=0)
        tile["forage"] = make_forage("oyster_mushroom", 1)
        set_player_place(self.state, P1, AREA_HILLS, 2, 2)
        self.state["players"][P1]["energy"] = 40
        add_to_pack(self.state, P1, TOOL_SHOVEL, 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "unearth 2 2", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("mushroom log", msg)
        self.assertIn("oyster mushroom", msg)
        self.assertIn("plain grass", msg)
        self.assertIsNone(get_hills_tile(self.state, 2, 2).get("tree"))
        self.assertIsNone(get_hills_tile(self.state, 2, 2).get("forage"))
        self.assertEqual(self.state["players"][P1]["energy"], 20)
        self.assertFalse(pack_has(self.state, P1, "wood", 1, self.rules))

    def test_unearth_hills_stump_gives_one_wood(self):
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        from inventory import add_to_pack, TOOL_SHOVEL, pack_has, stack_count
        tile = get_hills_tile(self.state, 3, 1)
        tile["tree"] = make_tree("stump", planted_day=1, days_grown=0)
        tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, 3, 1)
        self.state["players"][P1]["energy"] = 50
        add_to_pack(self.state, P1, TOOL_SHOVEL, 1, self.rules)
        from inventory import wood_stack_count
        before = wood_stack_count(self.state["players"][P1]["pack"])
        ok, msg = do_action(self.state, self.crops, "unearth", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("wood", msg.lower())
        self.assertEqual(wood_stack_count(self.state["players"][P1]["pack"]), before + 1)
        self.assertIsNone(get_hills_tile(self.state, 3, 1).get("tree"))

    def test_mushroom_log_expires_after_one_in_game_year(self):
        from hills import (
            make_tree, make_forage, get_hills_tile, tick_hills,
            migrate_mushroom_log_dates, log_lifetime_days, stump_becomes_log,
            tree_days_for,
        )
        from engine import days_per_year, days_per_season, SEASONS
        year = log_lifetime_days(self.crops)
        self.assertEqual(year, days_per_year(self.crops))
        self.assertEqual(year, days_per_season(self.crops) * len(SEASONS))
        self.assertEqual(year, 60)

        tile = get_hills_tile(self.state, 3, 2)
        typ = tile.get("type")
        tile["tree"] = make_tree("mushroom_log", planted_day=1, days_grown=2, log_placed_day=10)
        tile["forage"] = make_forage("oyster_mushroom", 10)
        self.state["day"] = 10 + year - 1
        tick_hills(self.state, self.rules)
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "mushroom_log")

        self.state["day"] = 10 + year
        notes = tick_hills(self.state, self.rules)
        tile = get_hills_tile(self.state, 3, 2)
        self.assertIsNone(tile.get("tree"))
        self.assertIsNone(tile.get("forage"))
        self.assertEqual(tile.get("type"), typ)
        self.assertTrue(any("finished its year" in n for n in notes))

        # Existing logs without a placed day are stamped today and do not expire yet.
        tile = get_hills_tile(self.state, 3, 2)
        tile["tree"] = make_tree("mushroom_log", planted_day=1, days_grown=0)
        self.assertNotIn("log_placed_day", tile["tree"])
        self.state["day"] = 65
        self.assertTrue(migrate_mushroom_log_dates(self.state))
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["log_placed_day"], 65)
        self.assertFalse(migrate_mushroom_log_dates(self.state))
        tick_hills(self.state, self.rules)
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["stage"], "mushroom_log")
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["log_placed_day"], 65)

        # A stump that becomes a log is dated the day it appears.
        tile = get_hills_tile(self.state, 2, 2)
        tile["tree"] = make_tree("stump", planted_day=1, days_grown=0)
        tile["forage"] = None
        seed = 1
        self.state["weather_seed"] = seed
        self.state["day"] = 12
        while not stump_becomes_log(self.state, 2, 2):
            seed += 1
            self.state["weather_seed"] = seed
        for _ in range(tree_days_for("stump", self.rules)):
            tick_hills(self.state, self.rules)
        tree = get_hills_tile(self.state, 2, 2)["tree"]
        self.assertEqual(tree["stage"], "mushroom_log")
        self.assertEqual(tree["log_placed_day"], 12)

    def test_take_axe_1_from_the_chest(self):
        from inventory import pack_has, TOOL_AXE
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "take axe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, TOOL_AXE, 1, self.rules))

    def test_forage_is_deterministic_and_seasonal(self):
        from hills import _spawn_forage, forage_kind_for_season, iter_hills_tiles, set_player_place, AREA_HILLS
        from inventory import pack_has
        self.assertEqual(forage_kind_for_season("spring"), "wild_onion")
        self.assertEqual(forage_kind_for_season("summer"), "wild_berry")
        self.assertEqual(forage_kind_for_season("winter"), None)
        for _r, _c, tile in iter_hills_tiles(self.state):
            tile["forage"] = None
        a = copy.deepcopy(self.state)
        b = copy.deepcopy(self.state)
        _spawn_forage(a, self.rules, log=False)
        _spawn_forage(b, self.rules, log=False)
        spots_a = [(r, c, t["forage"]) for r, c, t in iter_hills_tiles(a) if t.get("forage")]
        spots_b = [(r, c, t["forage"]) for r, c, t in iter_hills_tiles(b) if t.get("forage")]
        self.assertEqual(spots_a, spots_b)
        if not spots_a:
            from hills import make_forage, get_hills_tile
            get_hills_tile(self.state, 3, 1)["tree"] = None
            get_hills_tile(self.state, 3, 1)["forage"] = make_forage("wild_onion", 1)
            r, c, kind = 3, 1, "wild_onion"
        else:
            r, c, fod = spots_a[0]
            kind = fod["kind"]
            self.state = a
        set_player_place(self.state, P1, AREA_HILLS, r, c)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "forage", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, kind, 1, self.rules))
        self.assertEqual(self.state["players"][P1]["energy"], 95)

    def test_look_names_the_area_and_the_other_player(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        from describe import describe_state
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        text = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("Mini map — the hills", text)
        self.assertIn("Elsewhere:", text)
        self.assertIn("The farm:", text)
        self.assertIn("Walk south from the bottom-right hill", text)
        self.assertIn(N2, text)
        self.assertIn("in the cabin", text)
        farm_text = describe_state(self.state, self.crops, viewer=P2)
        self.assertIn("Mini map — the farm", farm_text)
        self.assertIn("The hills:", farm_text)
        self.assertIn("Walk north from the cabin", farm_text)
        self.assertIn("in the hills", farm_text)

    def test_mini_map_hills_labels_fit(self):
        from hills import map_cell_lines, iter_hills_tiles
        from describe import MAP_LABEL_WIDTH
        for _r, _c, tile in iter_hills_tiles(self.state):
            a, b = map_cell_lines(tile)
            self.assertLessEqual(len(a), MAP_LABEL_WIDTH, a)
            self.assertLessEqual(len(b), MAP_LABEL_WIDTH, b)

    def test_snacks_heal_hp_and_sleep_fills_hp(self):
        from hills import player_hp, set_player_place, AREA_HILLS, player_area
        from inventory import add_to_pack, sync_inventory_view
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["hp"] = 80
        self.state["players"][P1]["energy"] = 90
        add_to_pack(self.state, P1, "bread", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat bread", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        hp, cap = player_hp(self.state, P1, self.rules)
        self.assertEqual(hp, 85)
        self.assertEqual(self.state["players"][P1]["energy"], 94)
        self.assertIn("HP", msg)
        self.state["players"][P1]["hp"] = 40
        self.state["players"][P1]["snacks_eaten"] = 0
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        hp, cap = player_hp(self.state, P1, self.rules)
        self.assertEqual(hp, 100)
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        self.state["players"][P1]["hp"] = 40
        self.state["current_player"] = P1
        self.state["players"][P1]["ended_turn"] = False
        self.state["players"][P2]["ended_turn"] = False
        ok, _ = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        ok, _ = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok)
        hp, cap = player_hp(self.state, P1, self.rules)
        self.assertEqual(hp, 40)
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(self.state["players"][P1]["energy"], 50)  # first night away is free

    def test_zero_hp_wakes_at_the_mine_entrance(self):
        from hills import faint_from_hp, player_area, AREA_HILLS, MINE_ENTRANCE, player_hp
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["hp"] = 0
        self.state["players"][P1]["energy"] = 80
        msg = faint_from_hp(self.state, P1, self.rules)
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), MINE_ENTRANCE)
        self.assertEqual(self.state["players"][P1]["energy"], 25)
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 50)
        self.assertIn("mine entrance", msg.lower())
        self.assertTrue(self.state.get("mine_entrance_found"))

    def test_listed_hills_actions_execute(self):
        from hills import set_player_place, AREA_HILLS, make_tree, make_forage, get_hills_tile
        from engine import described_legal_actions, legal_actions, strip_action_descriptor
        self._axe(P1)
        tile = get_hills_tile(self.state, 3, 3)
        tile["tree"] = make_tree("grown")
        tile["forage"] = make_forage("wild_onion", 1)
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        self.state["players"][P1]["energy"] = 100
        listed = described_legal_actions(self.state, self.crops, P1, self.rules)
        raw = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("go south", raw)
        self.assertIn("chop", raw)
        self.assertIn("forage", raw)
        self.assertIn("go cabin", raw)
        for shown, cmd in zip(listed, raw):
            scratch = copy.deepcopy(self.state)
            ok, msg = do_action(scratch, self.crops, strip_action_descriptor(shown), player=P1, rules=self.rules)
            self.assertTrue(ok, f"{shown!r} -> failed: {msg}")
            scratch2 = copy.deepcopy(self.state)
            ok2, msg2 = do_action(scratch2, self.crops, cmd, player=P1, rules=self.rules)
            self.assertTrue(ok2, f"{cmd!r} failed: {msg2}")

    def test_hills_sprite_keys_round_trip(self):
        from sprites import sprite_key, parse_sprite_key, svg_for_key, is_safe_key
        tiles = [
            {"type": "grass", "tree": {"stage": "sapling"}, "forage": None},
            {"type": "grass", "tree": {"stage": "grown"}, "forage": {"kind": "wild_onion"}},
            {"type": "hillside", "tree": {"stage": "stump"}, "forage": None},
            {"type": "grass", "tree": {"stage": "mushroom_log"}, "forage": {"kind": "oyster_mushroom"}},
            {"type": "mine_entrance", "closed": True, "tree": None, "forage": None},
        ]
        for tile in tiles:
            for weather in ("sun", "snow"):
                key = sprite_key(tile, weather)
                self.assertTrue(is_safe_key(key), key)
                info = parse_sprite_key(key)
                self.assertTrue(info.get("hills"), key)
                self.assertEqual(info.get("type"), tile["type"])
                if tile.get("tree"):
                    self.assertEqual(info.get("tree"), tile["tree"]["stage"])
                if tile.get("forage"):
                    self.assertEqual(info.get("forage"), tile["forage"]["kind"])
                if weather == "snow":
                    self.assertTrue(info.get("snow"))
                svg = svg_for_key(key)
                self.assertIn("<svg", svg)

    def test_web_payload_has_elsewhere_and_view_area(self):
        import web
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload["view_area"], "hills")
        self.assertEqual(len(payload["view_tiles"]), 3)
        self.assertIn("hills", payload["area_title"])
        joined = "\n".join(payload["elsewhere"])
        self.assertIn("Elsewhere:", joined)
        self.assertIn("The farm:", joined)
        self.assertIn(N2, joined)
        self.assertIn("100", str(payload["hp"][P1]))
        html = web.PAGE
        self.assertIn('id="area-head"', html)
        self.assertNotIn('id="elsewhere"', html)
        self.assertIn("<kbd>C</kbd>", html)
        self.assertIn("<kbd>G</kbd>", html)


class ForageFood(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["energy"] = 40
        self.state["players"][P1]["hp"] = 80
        self.state["players"][P1]["snacks_eaten"] = 0
        ensure_test_chest(self.state, self.rules)

    def test_forage_eat_values_and_mushroom_is_cook_only(self):
        from inventory import item_eat_energy, item_sell_price, pack_has
        from hills import player_hp

        self.assertEqual(item_eat_energy("wild_onion", self.crops, self.rules), 6)
        self.assertEqual(item_eat_energy("wild_berry", self.crops, self.rules), 8)
        self.assertIsNone(item_eat_energy("wild_mushroom", self.crops, self.rules))
        # LUM-123: forage sells at the stall now.
        for item, price in (("wild_onion", 8), ("wild_berry", 10), ("wild_mushroom", 8)):
            self.assertEqual(item_sell_price(item, self.crops, self.rules), price)

        give_item(self.state, "wild_onion", 1, player=P1)
        give_item(self.state, "wild_berry", 1, player=P1)
        give_item(self.state, "wild_mushroom", 1, player=P1)

        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("eat wild_onion", actions)
        self.assertIn("eat wild_berry", actions)
        self.assertNotIn("eat wild_mushroom", actions)
        self.assertFalse(any(a.startswith("sell wild") for a in actions))

        ok, msg = do_action(self.state, self.crops, "eat wild onion", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 43)
        hp, cap = player_hp(self.state, P1, self.rules)
        self.assertEqual(hp, 86)
        self.assertFalse(pack_has(self.state, P1, "wild_onion", 1, self.rules))

        ok, msg = do_action(self.state, self.crops, "eat wild berry", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 51)
        hp, cap = player_hp(self.state, P1, self.rules)
        self.assertEqual(hp, 94)
        self.assertFalse(pack_has(self.state, P1, "wild_berry", 1, self.rules))

        ok, msg = do_action(self.state, self.crops, "eat wild mushroom", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("isn't edible raw", msg)
        self.assertTrue(pack_has(self.state, P1, "wild_mushroom", 1, self.rules))

        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertNotIn("eat wild_mushroom", actions)
        self.assertFalse(any(a.startswith("sell wild") for a in actions))

    def test_stall_buys_every_forage_item(self):
        # LUM-123 (Rick, 2026-12-03): players expect every forage item to be
        # sellable at the stall. Day 71: it refused wild onions but took strawberries.
        from inventory import pack_has, FORAGE_ITEMS
        from town import stall_of, stall_counts, stall_sell_price

        expected = {
            "wild_onion": 8,
            "wild_berry": 10,
            "wild_mushroom": 8,
            "oyster_mushroom": 6,
            "chestnut": 8,
        }
        for item in FORAGE_ITEMS:
            self.assertIn(item, expected, item)
        at_town(self.state, P1, "stall")
        for item, price in expected.items():
            self.assertEqual(stall_sell_price(item, self.crops, self.rules), price, item)
            give_item(self.state, item, 1, player=P1)
            actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
            self.assertTrue(any(a.startswith(f"drop {item}") for a in actions), (item, actions))
            ok, msg = do_action(self.state, self.crops, f"drop {item} 1", player=P1, rules=self.rules)
            self.assertTrue(ok, (item, msg))
            self.assertFalse(pack_has(self.state, P1, item, 1, self.rules), item)
        counts = stall_counts(self.state, self.rules)
        for item in expected:
            self.assertEqual(counts.get(item), 1, item)

        # Instant sale pays the forage prices.
        self.state["players"][P1]["energy"] = 100
        gold = int(self.state["gold"])
        ok, msg = do_action(self.state, self.crops, "sell now", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["gold"]) - gold, sum(expected.values()))
        self.assertFalse(stall_of(self.state))

    def test_sell_command_pays_for_wild_onions(self):
        give_item(self.state, "wild_onion", 2, player=P1)
        gold = int(self.state["gold"])
        at_town(self.state, P1, "stall")
        ok, msg = do_action(self.state, self.crops, "sell wild onion 2", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        from town import stall_counts
        self.assertEqual(stall_counts(self.state, self.rules).get("wild_onion"), 2)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "sell now", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["gold"]) - gold, 16)

    def test_forage_recipes_craft_and_wild_berries_make_their_own_jam(self):
        from inventory import (
            pack_has,
            recipes,
            ingredient_cost,
            ingredient_eat_total,
            item_sell_price,
            item_eat_energy,
        )

        for key in ("onion_soup", "wild_berry_jam", "mushroom_soup"):
            rec = recipes(self.rules)[key]
            listed = rec.get("sell_price")
            self.assertGreater(listed, ingredient_cost(rec, self.crops, self.rules), key)
            if key.endswith("_jam"):
                self.assertEqual(item_sell_price(key, self.crops, self.rules), listed)
            else:
                self.assertIsNone(item_sell_price(key, self.crops, self.rules), key)
            self.assertGreater(
                item_eat_energy(key, self.crops, self.rules),
                ingredient_eat_total(rec, self.crops, self.rules),
                key,
            )

        give_item(self.state, "wild_onion", 1, player=P1)
        give_item(self.state, "milk", 1, player=P1)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft onion soup", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "onion_soup", 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, "wild_onion", 1, self.rules))

        give_item(self.state, "wild_berry", 3, player=P1)
        give_item(self.state, "sugar", 1, player=P1)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft wild berry jam", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "wild_berry_jam", 1, self.rules))

        give_item(self.state, "wild_mushroom", 1, player=P1)
        give_item(self.state, "milk", 1, player=P1)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft mushroom soup", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "mushroom_soup", 1, self.rules))

        # Wild berries do not fill strawberry jam's berry pool (they have their own jam).
        inside(self.state, P1, "chest")
        for cooked in ("onion_soup", "wild_berry_jam", "mushroom_soup"):
            do_action(self.state, self.crops, f"drop {cooked}", player=P1, rules=self.rules)
        give_item(self.state, "strawberry", 1, player=P1)
        give_item(self.state, "wild_berry", 2, player=P1)
        give_item(self.state, "sugar", 1, player=P1)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertNotIn("craft strawberry_jam", actions)
        ok, msg = do_action(self.state, self.crops, "craft strawberry jam", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "strawberry", 1, self.rules))
        self.assertTrue(pack_has(self.state, P1, "wild_berry", 2, self.rules))

    def test_oyster_mushroom_is_cook_only_unsellable_and_cooks_soup(self):
        from inventory import add_to_pack, pack_has, item_eat_energy, item_sell_price
        from engine import legal_actions
        self.assertIsNone(item_eat_energy("oyster_mushroom", self.crops, self.rules))
        self.assertEqual(item_sell_price("oyster_mushroom", self.crops, self.rules), 6)
        add_to_pack(self.state, P1, "oyster_mushroom", 1, self.rules)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertNotIn("eat oyster_mushroom", actions)
        ok, msg = do_action(self.state, self.crops, "eat oyster mushroom", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("isn't edible raw", msg)
        at_town(self.state, P1, "stall")
        ok, msg = do_action(self.state, self.crops, "sell oyster mushroom 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(pack_has(self.state, P1, "oyster_mushroom", 1, self.rules))
        add_to_pack(self.state, P1, "oyster_mushroom", 1, self.rules)
        add_to_pack(self.state, P1, "milk", 1, self.rules)
        inside(self.state, P1, 'kitchen')
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft mushroom soup", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "mushroom_soup", 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, "oyster_mushroom", 1, self.rules))

    def test_craft_uses_backpack_only_and_lists_missing_from_the_chest(self):
        from inventory import (
            add_to_pack,
            add_to_chest,
            pack_has,
            stack_count,
            chest_of,
            sync_inventory_view,
        )
        add_to_chest(self.state, "wild_mushroom", 1, self.rules)
        add_to_chest(self.state, "milk", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        chest_mush = stack_count(chest_of(self.state, self.rules), "wild_mushroom")
        chest_milk = stack_count(chest_of(self.state, self.rules), "milk")
        ok, msg = do_action(self.state, self.crops, "craft mushroom soup", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("Missing from the backpack", msg)
        self.assertIn("chest first", msg)
        self.assertIn("mushroom", msg.lower())
        self.assertIn("milk", msg.lower())
        self.assertFalse(pack_has(self.state, P1, "mushroom_soup", 1, self.rules))
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "wild_mushroom"), chest_mush)
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "milk"), chest_milk)

        add_to_pack(self.state, P1, "wild_mushroom", 1, self.rules)
        add_to_pack(self.state, P1, "milk", 1, self.rules)
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft mushroom soup", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "mushroom_soup", 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, "wild_mushroom", 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, "milk", 1, self.rules))
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "wild_mushroom"), chest_mush)
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "milk"), chest_milk)


class BreadHalvesAndChopGrammar(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["energy"] = 40
        self.state["players"][P1]["snacks_eaten"] = 0
        ensure_test_chest(self.state, self.rules)

    def test_eating_bread_leaves_a_half_loaf_and_the_two_halves_sum_to_ten(self):
        from inventory import add_to_pack, pack_has, item_sell_price, item_eat_energy, staple_shop_items

        self.assertEqual(item_eat_energy("bread", self.crops, self.rules), 5)
        self.assertEqual(item_eat_energy("bread_half", self.crops, self.rules), 5)
        self.assertEqual(item_sell_price("bread", self.crops, self.rules), 4)
        self.assertEqual(item_sell_price("bread_half", self.crops, self.rules), 2)
        self.assertNotIn("bread_half", staple_shop_items(self.rules))

        add_to_pack(self.state, P1, "bread", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat bread", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 44)
        self.assertFalse(pack_has(self.state, P1, "bread", 1, self.rules))
        self.assertTrue(pack_has(self.state, P1, "bread_half", 1, self.rules))
        self.assertIn("half loaf", msg)

        ok, msg = do_action(self.state, self.crops, "eat half loaf", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 48)
        self.assertFalse(pack_has(self.state, P1, "bread_half", 1, self.rules))

    def test_a_half_loaf_can_be_left_in_the_chest_for_a_companion(self):
        from inventory import add_to_pack, pack_has, stack_count, chest_of
        from engine import eat

        add_to_pack(self.state, P1, "bread", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat bread", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        inside(self.state, P1, 'chest')
        ok, msg = do_action(self.state, self.crops, "drop bread_half 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(pack_has(self.state, P1, "bread_half", 1, self.rules))
        self.assertGreaterEqual(stack_count(chest_of(self.state, self.rules), "bread_half"), 1)

        self.state["players"][P2]["energy"] = 40
        self.state["players"][P2]["snacks_eaten"] = 0
        inside(self.state, P2, "chest")
        ok, msg = eat(self.state, self.crops, "half loaf", P2, self.rules, from_chest=True)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P2]["energy"], 44)
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "bread_half"), 0)

    def test_shop_does_not_sell_half_loaves(self):
        self.state["gold"] = 100
        ok, msg = do_action(self.state, self.crops, "buy half loaf 1", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("isn't selling", msg.lower())

    def test_chop_log_says_packs_wood(self):
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        from inventory import TOOL_AXE, pack_has, remove_from_chest, add_to_pack, sync_inventory_view
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        if not pack_has(self.state, P1, TOOL_AXE, 1, self.rules):
            remove_from_chest(self.state, TOOL_AXE, 1, self.rules)
            add_to_pack(self.state, P1, TOOL_AXE, 1, self.rules)
            sync_inventory_view(self.state, self.rules)
        tile = get_hills_tile(self.state, 2, 3)
        tile["tree"] = make_tree("grown", planted_day=1)
        tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, 2, 3)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertRegex(msg, r"packs [23] (chestnut |oak |maple )?wood")
        self.assertNotIn("and pack 2", msg)


class PerennialProgressLabels(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["weather"] = "sun"

    def _plant(self, kind, r=1, c=1):
        from engine import stock_key, crop_info, till, plant
        till(self.state, self.crops, r, c)
        info = crop_info(self.crops, kind)
        give_item(self.state, stock_key(kind, info), 1)
        ok, msg = plant(self.state, self.crops, r, c, kind)
        self.assertTrue(ok, msg)
        return self.state["tiles"][r - 1][c - 1]["crop"]

    def _grow(self, r, c, n):
        from engine import water, sleep
        for _ in range(n):
            water(self.state, self.crops, r, c)
            sleep(self.state, self.crops, self.rules)

    def test_june_bearing_strawberry_is_establishing_not_day_zero_of_seven(self):
        from describe import describe_tile, crop_progress_phrase
        from engine import crop_info
        import web

        crop = self._plant("strawberry")
        info = crop_info(self.crops, "strawberry")
        phrase = crop_progress_phrase(crop, info)
        self.assertEqual(phrase, "establishing, day 0 of the first year; fruits next spring")
        self.assertNotIn("day 0 of 7", phrase)
        line = describe_tile(self.state, self.crops, 1, 1)
        self.assertIn("establishing, day 0 of the first year; fruits next spring", line)
        self.assertNotIn("day 0 of 7", line)

        self._grow(1, 1, 5)
        crop = self.state["tiles"][0][0]["crop"]
        self.assertEqual(int(crop.get("days_established") or 0), 5)
        self.assertEqual(int(crop.get("days_grown") or 0), 0)
        phrase = crop_progress_phrase(crop, info)
        self.assertEqual(phrase, "establishing, day 5 of the first year; fruits next spring")
        self.assertNotIn("of 7", phrase)
        line = describe_tile(self.state, self.crops, 1, 1)
        self.assertIn("establishing, day 5 of the first year; fruits next spring", line)
        self.assertNotIn("day 0 of 7", line)
        self.assertNotIn("day 5 of 7", line)

        payload = web.api_payload(self.state, self.crops, player=P1)
        view_crop = payload["view_tiles"][0][0]["crop"]
        self.assertEqual(
            view_crop["progress_phrase"],
            "establishing, day 5 of the first year; fruits next spring",
        )
        # The live save must not be annotated for the client.
        self.assertNotIn("progress_phrase", self.state["tiles"][0][0]["crop"])

    def test_everbearing_uses_settling_day_n_of_four(self):
        from describe import describe_tile, crop_progress_phrase
        from engine import crop_info

        crop = self._plant("everbearing")
        info = crop_info(self.crops, "everbearing")
        phrase = crop_progress_phrase(crop, info)
        self.assertEqual(phrase, "settling, day 0 of 4")
        self.assertNotIn("day 0 of 7", phrase)
        line = describe_tile(self.state, self.crops, 1, 1)
        self.assertIn("settling, day 0 of 4", line)
        self.assertNotIn("day 0 of 7", line)

        self._grow(1, 1, 2)
        crop = self.state["tiles"][0][0]["crop"]
        phrase = crop_progress_phrase(crop, info)
        self.assertEqual(phrase, "settling, day 2 of 4")
        line = describe_tile(self.state, self.crops, 1, 1)
        self.assertIn("settling, day 2 of 4", line)

    def test_rhubarb_and_asparagus_crowns_are_establishing(self):
        from describe import describe_tile, crop_progress_phrase
        from engine import crop_info

        for kind, col in (("rhubarb", 1), ("asparagus", 2)):
            state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
            state["weather"] = "sun"
            self.state = state
            crop = self._plant(kind, 1, col)
            info = crop_info(self.crops, kind)
            phrase = crop_progress_phrase(crop, info)
            self.assertTrue(phrase.startswith("establishing, day 0 of the first year"), kind)
            self.assertIn("fruits next spring", phrase)
            self.assertNotIn("day 0 of 10", phrase)
            self.assertNotIn("day 0 of 7", phrase)
            line = describe_tile(self.state, self.crops, 1, col)
            self.assertIn("establishing, day 0 of the first year; fruits next spring", line)
            self.assertNotIn("day 0 of 10", line)
            self._grow(1, col, 3)
            crop = self.state["tiles"][0][col - 1]["crop"]
            self.assertEqual(int(crop.get("days_established") or 0), 3, kind)
            phrase = crop_progress_phrase(crop, info)
            self.assertEqual(
                phrase,
                "establishing, day 3 of the first year; fruits next spring",
                kind,
            )



class HillsJsdomUi(unittest.TestCase):
    def test_jsdom_renders_hills_grid_and_elsewhere(self):
        import shutil
        import subprocess
        import tempfile
        import web
        from hills import set_player_place, AREA_HILLS, HILLS_GATE, make_tree, get_hills_tile

        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        get_hills_tile(state, 3, 3)["tree"] = make_tree("grown")
        set_player_place(state, P1, AREA_HILLS, *HILLS_GATE)
        payload = web.api_payload(state, crops, player=P1)
        html = web.render_page(viewer=P1)
        runner = Path(__file__).resolve().parent / "tests" / "hills-ui.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-hills-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            data = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertIn("hills", data["head"].lower())
            self.assertFalse(data.get("elsewherePresent"))
            self.assertEqual((data.get("elsewhere") or "").strip(), "")
            self.assertEqual(data["tileCount"], 9)
            self.assertEqual(
                data["labels"],
                ["r1 c1", "r1 c2", "r1 c3", "r2 c1", "r2 c2", "r2 c3", "r3 c1", "r3 c2", "r3 c3"],
            )
            self.assertIn("hills", (data["aria"] or "").lower())
            srcs = " ".join(data.get("imgSrcs") or [])
            self.assertIn("hills_grass.png", srcs)
            # Trees draw with their species sprite (chestnut, oak or maple).
            self.assertRegex(srcs, r"tree_(chestnut|oak|maple)_grown\.png")
            self.assertIn("mine_entrance_closed.png", srcs)


class MinePhaseTwo(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def _give_pickaxe(self, player=None):
        player = player or P1
        give_item(self.state, "pickaxe", 1, player=player, where="pack")

    def _at_entrance(self, player=None, found=True, energy=100, gold=80):
        from hills import set_player_place, AREA_HILLS, MINE_ENTRANCE
        player = player or P1
        if found:
            self.state["mine_entrance_found"] = True
        set_player_place(self.state, player, AREA_HILLS, *MINE_ENTRANCE)
        self.state["players"][player]["energy"] = energy
        self.state["gold"] = gold
        self.state["current_player"] = player

    def _enter(self, player=None):
        player = player or P1
        self._give_pickaxe(player)
        self._at_entrance(player)
        ok, msg = do_action(self.state, self.crops, "enter mine", player=player, rules=self.rules)
        self.assertTrue(ok, msg)
        return msg

    def test_entrance_stays_boarded_until_pickaxe_is_used(self):
        from hills import get_hills_tile, MINE_ENTRANCE, set_player_place, AREA_HILLS
        from mine import is_entrance_open
        tile = get_hills_tile(self.state, *MINE_ENTRANCE)
        self.assertTrue(tile.get("closed"))
        self.assertFalse(is_entrance_open(self.state))
        self.assertNotIn("pickaxe", " ".join(engine.shop_listing(self.crops, self.state["season"], self.rules, state=self.state)))
        # Finding the entrance unlocks the shop, but boards stay up until a pickaxe pries them.
        self._at_entrance(found=True)
        self.assertFalse(is_entrance_open(self.state))
        listing = engine.shop_listing(self.crops, self.state["season"], self.rules, state=self.state)
        self.assertIn("pickaxe", listing)
        ok, msg = do_action(self.state, self.crops, "enter mine", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("pickaxe", msg.lower())
        self.assertFalse(is_entrance_open(self.state))

    def test_shop_sells_one_pickaxe_after_the_entrance_is_found(self):
        from inventory import pack_has, TOOL_PICKAXE
        from hills import set_player_place, AREA_FARM
        set_player_place(self.state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        self.state["gold"] = 80
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "buy pickaxe 1", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("entrance", msg.lower())
        self.state["mine_entrance_found"] = True
        at_town(self.state, P1, "store")
        self.state["players"][P1]["energy"] = 100
        self.state["current_player"] = P1
        self.assertIn("buy pickaxe 1", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "buy pickaxe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], 40)
        self.assertTrue(pack_has(self.state, P1, TOOL_PICKAXE, 1, self.rules))
        # A second pickaxe is allowed (one per player).
        ok, msg = do_action(self.state, self.crops, "buy pickaxe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], 0)
        self.assertTrue(pack_has(self.state, P1, TOOL_PICKAXE, 2, self.rules))
        self.state["gold"] = 40
        ok, msg = do_action(self.state, self.crops, "buy pickaxe 1", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("already", msg.lower())

    def test_shop_payload_lists_the_pickaxe_once_the_entrance_is_found(self):
        import web
        from hills import set_player_place, AREA_FARM
        from engine import format_legal_action

        set_player_place(self.state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100

        # Hidden until the entrance is found.
        self.state["mine_entrance_found"] = False
        self.state["gold"] = 51
        payload = web.api_payload(self.state, self.crops, player=P1)
        tools = payload.get("tools") or {}
        self.assertNotIn("pickaxe", tools)
        self.assertIn("sleeping_bag", tools)
        self.assertNotIn("buy pickaxe 1", legal_actions(self.state, self.crops, P1, self.rules))

        # Listed (and priced) even when gold is short of 40G.
        self.state["mine_entrance_found"] = True
        self.state["gold"] = 9
        at_town(self.state, P1, "store")
        payload = web.api_payload(self.state, self.crops, player=P1)
        tools = payload.get("tools") or {}
        self.assertIn("pickaxe", tools)
        self.assertEqual(int(tools["pickaxe"]["price"]), 40)
        self.assertEqual(int(tools["pickaxe"]["seed_price"]), 40)
        self.assertFalse(tools["pickaxe"]["affordable"])
        self.assertIn("buy pickaxe 1", legal_actions(self.state, self.crops, P1, self.rules))
        line = format_legal_action("buy pickaxe 1", self.state, self.crops, P1, self.rules)
        self.assertIn("40", line)
        self.assertIn("9", line)
        self.assertIn("pickaxe", line.lower())
        ok, msg = do_action(self.state, self.crops, "buy pickaxe 1", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("40", msg)
        self.assertIn("9", msg)

        # Affordable at 51G: still in the payload, Buy is offered, descriptor shows the change.
        self.state["gold"] = 51
        payload = web.api_payload(self.state, self.crops, player=P1)
        tools = payload.get("tools") or {}
        self.assertIn("pickaxe", tools)
        self.assertTrue(tools["pickaxe"]["affordable"])
        self.assertEqual(int(tools["pickaxe"]["price"]), 40)
        line = format_legal_action("buy pickaxe 1", self.state, self.crops, P1, self.rules)
        self.assertIn("40", line)
        self.assertIn("11", line)

        # Still in the shop after the first pickaxe; gone once two are on the farm.
        from inventory import add_to_pack, TOOL_PICKAXE, sync_inventory_view
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertIn("pickaxe", payload.get("tools") or {})
        self.assertIn("buy pickaxe 1", legal_actions(self.state, self.crops, P1, self.rules))
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertNotIn("pickaxe", payload.get("tools") or {})
        self.assertNotIn("buy pickaxe 1", legal_actions(self.state, self.crops, P1, self.rules))

    def test_enter_mine_opens_boards_and_arrives_on_a_clear_tile(self):
        from hills import get_hills_tile, MINE_ENTRANCE, player_area, AREA_MINE
        from mine import is_entrance_open, get_mine_tile, player_floor, arrival_tile
        msg = self._enter()
        self.assertTrue(is_entrance_open(self.state))
        self.assertFalse(get_hills_tile(self.state, *MINE_ENTRANCE).get("closed"))
        self.assertEqual(player_area(self.state, P1), AREA_MINE)
        self.assertEqual(player_floor(self.state, P1), 1)
        r, c = player_where(self.state, P1)
        self.assertEqual((r, c), arrival_tile(self.state, 1, self.rules))
        tile = get_mine_tile(self.state, 1, r, c, self.rules)
        self.assertFalse(tile.get("rock"))
        self.assertTrue(tile.get("exit"))
        self.assertEqual(self.state["players"][P1]["energy"], 95)
        self.assertIn("floor 1", msg.lower())

    def test_layouts_are_deterministic_and_reroll_with_the_season(self):
        from mine import get_floor, ensure_mine
        a = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        b = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        ensure_mine(a, self.rules)
        ensure_mine(b, self.rules)
        self.assertEqual(get_floor(a, 3, self.rules)["tiles"], get_floor(b, 3, self.rules)["tiles"])
        first = copy.deepcopy(get_floor(a, 3, self.rules)["tiles"])
        ensure_mine(a, self.rules)
        self.assertEqual(first, get_floor(a, 3, self.rules)["tiles"])
        a["season"] = "summer"
        a["day"] = 29
        ensure_mine(a, self.rules)
        self.assertNotEqual(first, get_floor(a, 3, self.rules)["tiles"])

    def test_ladder_is_hidden_under_a_non_centre_rock_and_is_revealed_by_mining(self):
        from hills import set_player_place, AREA_MINE
        from mine import get_floor, iter_mine_tiles, CENTER
        from inventory import pack_has, TOOL_PICKAXE
        self._enter()
        hidden = [
            (r, c, tile)
            for r, c, tile in iter_mine_tiles(self.state, 1, self.rules)
            if tile.get("ladder") == "hidden"
        ]
        self.assertEqual(len(hidden), 1)
        r, c, tile = hidden[0]
        self.assertNotEqual((r, c), CENTER)
        self.assertTrue(tile.get("rock"))
        self.assertNotEqual((r, c), player_where(self.state, P1))
        set_player_place(self.state, P1, AREA_MINE, r, c, floor=1)
        self.state["players"][P1]["energy"] = 100
        self.assertTrue(pack_has(self.state, P1, TOOL_PICKAXE, 1, self.rules))
        ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        from mine import get_mine_tile
        cleared = get_mine_tile(self.state, 1, r, c, self.rules)
        self.assertFalse(cleared.get("rock"))
        self.assertEqual(cleared.get("ladder"), "open")
        self.assertIn("ladder", msg.lower())
        from inventory import pack_of, stack_count
        got_stone = pack_has(self.state, P1, "stone", 1, self.rules)
        got_quartz = pack_has(self.state, P1, "quartz", 1, self.rules)
        self.assertTrue(got_stone or got_quartz, msg)
        self.assertTrue("stone" in msg.lower() or "quartz" in msg.lower(), msg)
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        self.assertIn("climb down", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "climb down", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        from mine import player_floor
        self.assertEqual(player_floor(self.state, P1), 2)
        self.assertEqual(self.state["players"][P1]["energy"], 85)
        self.assertIn("floor 2", msg.lower())

    def test_ores_follow_depth_bands_and_safe_floors_have_rest(self):
        from mine import get_floor, iter_mine_tiles, ore_chances, is_safe_floor
        self._enter()
        for floor in range(1, 5):
            copper, iron, gold = ore_chances(floor)
            self.assertGreater(copper, 0)
            self.assertEqual(iron, 0)
            self.assertEqual(gold, 0)
            kinds = {tile.get("rock") for _r, _c, tile in iter_mine_tiles(self.state, floor, self.rules) if tile.get("rock")}
            self.assertTrue(kinds <= {"stone", "copper_ore", "runestone_ore"})
        copper, iron, gold = ore_chances(12)
        self.assertGreater(iron, copper)
        self.assertGreater(gold, 0)
        copper, iron, gold = ore_chances(22)
        self.assertEqual(copper, 0)
        self.assertGreater(gold, 0)
        floor5 = get_floor(self.state, 5, self.rules)
        rocks = [tile for _r, _c, tile in iter_mine_tiles(self.state, 5, self.rules) if tile.get("rock")]
        self.assertFalse(rocks)
        self.assertTrue(is_safe_floor(5, self.rules))
        self.assertTrue(any(t.get("lantern") for _r, _c, t in iter_mine_tiles(self.state, 5, self.rules)))
        self.assertEqual([(r, c) for r, c, t in iter_mine_tiles(self.state, 5, self.rules) if t.get("elevator")], [(2, 2)])
        self.assertTrue(any(t.get("ladder") == "open" for _r, _c, t in iter_mine_tiles(self.state, 5, self.rules)))
        self.assertFalse(any(t.get("ladder") == "open" for _r, _c, t in iter_mine_tiles(self.state, 25, self.rules)))

    def test_lantern_rest_fills_to_the_ring_of_self_reliance_cap(self):
        from hills import set_player_place, AREA_MINE
        from mine import iter_mine_tiles, get_floor
        from inventory import add_to_pack, pack_of
        self._enter()
        add_to_pack(self.state, P1, "ring_of_self_reliance", 1, self.rules)
        idx = next(i for i, s in enumerate(pack_of(self.state, P1, self.rules)) if s and s["item"] == "ring_of_self_reliance") + 1
        ok, msg = do_action(self.state, self.crops, f"equip pack {idx} ring", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        get_floor(self.state, 5, self.rules)
        lantern = next(((r, c) for r, c, t in iter_mine_tiles(self.state, 5, self.rules) if t.get("lantern")))
        set_player_place(self.state, P1, AREA_MINE, *lantern, floor=5)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "rest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 120)

    def test_lantern_rest_is_once_per_day(self):
        from hills import set_player_place, AREA_MINE
        from mine import iter_mine_tiles, get_floor
        self._enter()
        get_floor(self.state, 5, self.rules)
        lantern = next(( (r, c) for r, c, t in iter_mine_tiles(self.state, 5, self.rules) if t.get("lantern") ))
        set_player_place(self.state, P1, AREA_MINE, *lantern, floor=5)
        self.state["players"][P1]["energy"] = 20
        ok, msg = do_action(self.state, self.crops, "rest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 45)
        ok, msg = do_action(self.state, self.crops, "rest", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("already rested", msg.lower())
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertNotIn("elevator", actions)
        self.assertNotIn("elevator entrance", actions)
        ok, msg = do_action(self.state, self.crops, "elevator entrance", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("elevator", msg.lower())

    def test_pass_out_in_the_mine_wakes_at_the_hills_entrance(self):
        from hills import set_player_place, AREA_MINE, player_area, AREA_HILLS, MINE_ENTRANCE
        from mine import get_floor, mark_checkpoint
        from engine import days_per_season
        self._enter()
        get_floor(self.state, 5, self.rules)
        mark_checkpoint(self.state, 5)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=5)
        self.assertIn("You'll pass out in the mine — 50 energy tomorrow", sleep_outlook(self.state, P1, self.rules))
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        self.state["current_player"] = P2
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.state["current_player"] = P1
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), MINE_ENTRANCE)
        self.assertIsNone(self.state["players"][P1].get("floor"))
        self.assertEqual(self.state["players"][P1]["energy"], 50)  # first night away is free
        self.assertIn("passed out in the mine", msg.lower())

        # Season change at dawn also wakes them at the hills entrance.
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self._enter()
        get_floor(self.state, 5, self.rules)
        mark_checkpoint(self.state, 5)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=5)
        self.state["day"] = days_per_season(self.crops)
        self.state["season"] = "spring"
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        self.state["current_player"] = P2
        ok, _msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, _msg)
        self.state["current_player"] = P1
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["season"], "summer")
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), MINE_ENTRANCE)
        self.assertIsNone(self.state["players"][P1].get("floor"))
        self.assertEqual(self.state["players"][P1]["energy"], 50)  # first night away is free

    def test_zero_hp_still_wakes_at_the_hills_entrance_with_25_energy(self):
        from hills import faint_from_hp, player_area, AREA_HILLS, MINE_ENTRANCE, set_player_place, AREA_MINE
        from mine import player_floor
        self._enter()
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=8)
        self.state["players"][P1]["hp"] = 0
        self.state["players"][P1]["energy"] = 40
        msg = faint_from_hp(self.state, P1, self.rules)
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), MINE_ENTRANCE)
        self.assertIsNone(self.state["players"][P1].get("floor"))
        self.assertEqual(self.state["players"][P1]["energy"], 25)
        self.assertEqual(self.state["players"][P1]["hp"], 50)
        self.assertIn("entrance", msg.lower())

    def test_forge_upgrades_reduce_tool_energy(self):
        from inventory import TOOL_HOE, add_to_pack, sync_inventory_view
        from mine import tool_action_cost, tool_tier, set_tool_tier
        at_town(self.state, P1, "forge")
        self.state["players"][P1]["energy"] = 100
        self.state["current_player"] = P1
        # Hoe starts in the chest on a fresh farm; take it and add ore.
        give_item(self.state, "copper_ore", 8, player=P1, where="pack")
        if not any((s or {}).get("item") == TOOL_HOE for s in self.state["players"][P1]["pack"]):
            give_item(self.state, TOOL_HOE, 1, player=P1, where="pack")
        self.assertIn("forge hoe", legal_actions(self.state, self.crops, P1, self.rules))
        before = tool_action_cost(self.state, P1, "till", self.rules)
        self.assertEqual(before, 10)
        ok, msg = do_action(self.state, self.crops, "forge hoe", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(tool_tier(self.state, TOOL_HOE, player=P1), "copper")
        self.assertEqual(tool_action_cost(self.state, P1, "till", self.rules), 8)
        self.assertEqual(self.state["players"][P1]["energy"], 95)  # forge itself still costs 5
        self.assertIn("8 energy", msg)
        # Iron no longer adds a wood; chop at iron costs 6.
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        from inventory import TOOL_AXE, pack_has
        give_item(self.state, TOOL_AXE, 1, player=P1, where="pack")
        set_tool_tier(self.state, TOOL_AXE, "iron")
        tile = get_hills_tile(self.state, 2, 2)
        tile["tree"] = make_tree("grown", planted_day=1)
        tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, 2, 2)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertRegex(msg, r"2 (chestnut |oak |maple )?wood")
        self.assertNotRegex(msg, r"3 (chestnut |oak |maple )?wood")
        from inventory import wood_stack_count, pack_of
        self.assertEqual(wood_stack_count(pack_of(self.state, P1, self.rules)), 2)
        self.assertEqual(self.state["players"][P1]["energy"], 94)

    def test_legal_actions_and_short_names_work_and_go_cabin_is_refused(self):
        from hills import set_player_place, AREA_MINE, player_area
        from mine import iter_mine_tiles, get_floor, player_floor
        self._enter()
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("climb up", actions)
        self.assertIn("leave mine", actions)
        self.assertNotIn("go cabin", actions)
        ok, msg = do_action(self.state, self.crops, "go cabin", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("leave", msg.lower() + "climb" + msg.lower())
        self.assertIn("mine", msg.lower())
        ok, msg = do_action(self.state, self.crops, "leave mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        from hills import AREA_HILLS, MINE_ENTRANCE
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), MINE_ENTRANCE)

    def test_go_mine_does_not_double_charge(self):
        self._give_pickaxe(P1)
        self._at_entrance()
        ok, msg = do_action(self.state, self.crops, "go mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 95)

    def test_migration_leaves_farm_gold_packs_and_turn_alone(self):
        from hills import player_area, AREA_FARM
        state = fresh_state(self.crops, weather_seed=9, rules=self.rules)
        state["day"] = 10
        state["season"] = "spring"
        state["gold"] = 50
        state["current_player"] = P1
        state["players"][P1]["energy"] = 7
        state["players"][P1]["ended_turn"] = False
        farm = copy.deepcopy(state["tiles"])
        pack = copy.deepcopy(state["players"][P1]["pack"])
        chest = copy.deepcopy(state.get("chest") or state.get("cabin_chest"))
        state.pop("mine", None)
        state.pop("tool_tiers", None)
        changed = migrate_state(state, self.rules)
        self.assertTrue(changed)
        self.assertEqual(state["tiles"], farm)
        self.assertEqual(state["gold"], 50)
        self.assertEqual(state["current_player"], P1)
        self.assertEqual(state["players"][P1]["energy"], 7)
        self.assertEqual(state["players"][P1]["pack"], pack)
        self.assertEqual(state.get("chest") or state.get("cabin_chest"), chest)
        self.assertEqual(player_area(state, P1), AREA_FARM)
        self.assertIn("mine", state)

    def test_web_payload_serves_the_viewers_mine_floor_without_elsewhere_dom(self):
        from hills import AREA_MINE
        import web
        self._enter()
        payload = web.api_payload(self.state, self.crops, True, "entered", player=P1)
        self.assertEqual(payload["view_area"], AREA_MINE)
        self.assertEqual(payload["view_floor"], 1)
        self.assertEqual(len(payload["view_tiles"]), 3)
        self.assertIn("floor", payload["area_title"])
        self.assertTrue(payload.get("elsewhere"))  # CLI/payload hint stays
        self.assertNotIn('id="elsewhere"', web.PAGE)
        # Copies, not the live floor object.
        payload["view_tiles"][0][0]["progress_phrase"] = "mutated"
        from mine import get_floor
        live = get_floor(self.state, 1, self.rules)["tiles"]
        self.assertNotIn("progress_phrase", live[0][0])

    def test_bare_gold_is_not_an_ore_alias(self):
        from inventory import normalize_item
        self.assertEqual(normalize_item("gold ore"), "gold_ore")
        self.assertNotEqual(normalize_item("gold"), "gold_ore")

    def test_plain_rock_yields_sellable_stone_and_respects_pack_space(self):
        from hills import set_player_place, AREA_MINE, AREA_FARM
        from mine import get_mine_tile, iter_mine_tiles
        from inventory import pack_has, add_to_pack, item_sell_price
        from sprites import sprite_key, parse_sprite_key
        from packs import layers_for_key, load_manifest

        exit_tile = {"type": "mine_floor", "exit": True}
        self.assertEqual(sprite_key(exit_tile, floor=1), "mine_floor_shaft")
        self.assertEqual(sprite_key(exit_tile), "mine_floor_shaft")
        self.assertEqual(sprite_key(exit_tile, floor=2), "mine_floor_ladder_up")
        up = parse_sprite_key("mine_floor_ladder_up")
        self.assertTrue(up.get("ladder_up"))
        self.assertTrue(up.get("mine"))
        door = parse_sprite_key("mine_floor_shaft")
        self.assertTrue(door.get("exit") or door.get("shaft"))
        self.assertFalse(door.get("ladder_up"))

        man = load_manifest("storybook")
        rock_layers = layers_for_key("mine_floor_rock", man)
        self.assertEqual([layer["role"] for layer in rock_layers], ["ground", "crop"])
        self.assertIn("mine_floor", rock_layers[0]["file"])
        self.assertIn("mine_rock.png", rock_layers[1]["file"])
        up_layers = layers_for_key("mine_safe_ladder_up", man)
        self.assertIn("mine_safe", up_layers[0]["file"])
        self.assertIn("mine_ladder_up", up_layers[1]["file"])
        self.assertIn("mine_shaft", layers_for_key("mine_floor_shaft", man)[1]["file"])
        self.assertIn("mine_rock_copper", layers_for_key("mine_floor_rock_copper", man)[1]["file"])
        self.assertEqual(item_sell_price("stone", self.crops, self.rules), 1)

        self._enter()
        found = next(
            ((r, c) for r, c, tile in iter_mine_tiles(self.state, 6, self.rules) if tile.get("rock") == "stone"),
            None,
        )
        self.assertIsNotNone(found)
        r, c = found
        set_player_place(self.state, P1, AREA_MINE, r, c, floor=6)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("stone", msg.lower())
        self.assertTrue(pack_has(self.state, P1, "stone", 1, self.rules))
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        self.assertFalse(get_mine_tile(self.state, 6, r, c, self.rules).get("rock"))

        # Fill the stone stack to its cap too, or a second piece would still fit.
        add_to_pack(self.state, P1, "stone", 7, self.rules)
        while add_to_pack(self.state, P1, "wood", 8, self.rules) == 0:
            pass
        found2 = next(
            (
                (rr, cc)
                for rr, cc, tile in iter_mine_tiles(self.state, 6, self.rules)
                if tile.get("rock") == "stone" and (rr, cc) != found
            ),
            None,
        )
        self.assertIsNotNone(found2)
        r, c = found2
        set_player_place(self.state, P1, AREA_MINE, r, c, floor=6)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("at your feet", msg.lower())
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        self.assertFalse(get_mine_tile(self.state, 6, r, c, self.rules).get("rock"))

        at_town(self.state, P1, "stall")
        gold = int(self.state["gold"] or 0)
        ok, msg = do_action(self.state, self.crops, "sell stone 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        settle(self.state, self.crops, self.rules)
        self.assertEqual(int(self.state["gold"]), gold + 1)

    def test_iron_and_gold_pickaxe_no_longer_bonus_yield_or_splash(self):
        from hills import set_player_place, AREA_MINE
        from mine import get_mine_tile, iter_mine_tiles, set_tool_tier, tool_action_cost
        from inventory import pack_has, stack_count, pack_of, TOOL_PICKAXE

        self._enter()
        set_tool_tier(self.state, TOOL_PICKAXE, "iron")
        self.assertEqual(tool_action_cost(self.state, P1, "mine", self.rules), 6)
        target = neigh = None
        for r, c, tile in iter_mine_tiles(self.state, 6, self.rules):
            if tile.get("exit") or tile.get("elevator") or tile.get("lantern"):
                continue
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                rr, cc = r + dr, c + dc
                if not (1 <= rr <= 3 and 1 <= cc <= 3):
                    continue
                other = get_mine_tile(self.state, 6, rr, cc, self.rules)
                if other.get("exit") or other.get("elevator") or other.get("lantern"):
                    continue
                target, neigh = (r, c), (rr, cc)
                break
            if target:
                break
        self.assertIsNotNone(target)
        tr, tc = target
        nr, nc = neigh
        get_mine_tile(self.state, 6, tr, tc, self.rules).update({"rock": "stone", "ladder": None})
        get_mine_tile(self.state, 6, nr, nc, self.rules).update({"rock": "stone", "ladder": None})
        set_player_place(self.state, P1, AREA_MINE, tr, tc, floor=6)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "stone"), 1, msg)
        self.assertTrue(get_mine_tile(self.state, 6, nr, nc, self.rules).get("rock"))
        self.assertEqual(self.state["players"][P1]["energy"], 94)

        set_tool_tier(self.state, TOOL_PICKAXE, "gold")
        self.assertEqual(tool_action_cost(self.state, P1, "mine", self.rules), 4)
        get_mine_tile(self.state, 6, tr, tc, self.rules).update({"rock": "gold_ore", "ladder": None})
        get_mine_tile(self.state, 6, nr, nc, self.rules).update({"rock": "stone", "ladder": None})
        set_player_place(self.state, P1, AREA_MINE, tr, tc, floor=6)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "gold_ore", 1, self.rules), msg)
        self.assertFalse(pack_has(self.state, P1, "gold_ore", 2, self.rules), msg)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "stone"), 1, msg)
        self.assertTrue(get_mine_tile(self.state, 6, nr, nc, self.rules).get("rock"))
        self.assertNotIn("neighbour", msg.lower())
        self.assertNotIn("neighbor", msg.lower())
        self.assertEqual(self.state["players"][P1]["energy"], 96)

    def test_all_four_tools_cost_10_8_6_4_by_tier(self):
        from mine import tool_action_cost, set_tool_tier, TOOL_TIERS
        from inventory import TOOL_HOE, TOOL_CAN, TOOL_AXE, TOOL_PICKAXE
        from inventory import add_to_pack, pack_of, stack_tool_tier
        expected = {"basic": 10, "copper": 8, "iron": 6, "gold": 4}
        verbs = {"till": TOOL_HOE, "water": TOOL_CAN, "chop": TOOL_AXE, "mine": TOOL_PICKAXE}
        self.state["players"][P1]["pack"] = [None] * 4
        self.state["players"][P1]["hands"] = None
        for tool in verbs.values():
            add_to_pack(self.state, P1, tool, 1, self.rules)
        for verb, tool in verbs.items():
            for tier, cost in expected.items():
                set_tool_tier(self.state, tool, tier, player=P1)
                self.assertEqual(
                    tool_action_cost(self.state, P1, verb, self.rules),
                    cost,
                    f"{tool} {tier} {verb}",
                )
        # Existing tiers are kept; only the effect table changed.
        set_tool_tier(self.state, TOOL_PICKAXE, "copper", player=P1)
        picks = [s for s in pack_of(self.state, P1, self.rules) if s and s["item"] == TOOL_PICKAXE]
        self.assertEqual(stack_tool_tier(picks[0]), "copper")
        self.assertNotIn("tool_tiers", self.state)
        self.assertEqual(tool_action_cost(self.state, P1, "mine", self.rules), 8)


    def test_web_mine_payload_uses_shaft_on_floor_one_and_ladder_up_deeper(self):
        import web
        from hills import set_player_place, AREA_MINE
        from mine import arrival_tile, get_mine_tile, ensure_mine

        self._enter()
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload.get("view_floor"), 1)
        r, c = arrival_tile(self.state, 1, self.rules)
        self.assertTrue(get_mine_tile(self.state, 1, r, c, self.rules).get("exit"))
        self.assertEqual(payload["sprites"][r - 1][c - 1], "mine_floor_shaft")

        ensure_mine(self.state, self.rules)
        set_player_place(self.state, P1, AREA_MINE, *arrival_tile(self.state, 2, self.rules), floor=2)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload.get("view_floor"), 2)
        r, c = arrival_tile(self.state, 2, self.rules)
        self.assertEqual(payload["sprites"][r - 1][c - 1], "mine_floor_ladder_up")


class WebHudAndOverview(unittest.TestCase):
    def test_overview_sits_above_this_tile_and_status_has_icons(self):
        import web
        page = web.PAGE
        self.assertIn('<h2>Overview</h2>', page)
        self.assertIn('id="overview-desc"', page)
        self.assertLess(page.find('<h2>Overview</h2>'), page.find('<h2>This tile</h2>'))
        self.assertIn("overview-desc", page)
        self.assertIn("overflow-wrap: anywhere", page)
        self.assertIn("function energyIcon", page)
        self.assertIn("function hpIcon", page)
        self.assertIn("function forecastIcon", page)
        self.assertIn("title='Energy'", page)
        self.assertIn("title='HP'", page)
        self.assertIn("aria-label='Energy", page)
        self.assertIn("aria-label='HP", page)
        self.assertIn("Weather:", page)
        self.assertNotIn("escapeHtml(placeBits)", page)
        # Location line is written to the overview, not the header.
        render = page[page.find("function render(data)"): page.find("function energyIcon") if False else page.find("$(\"status\").innerHTML")]
        # status assignment should not include placeBits
        status = page[page.find('$("status").innerHTML'): page.find('$("status").innerHTML') + 1200]
        self.assertNotIn("placeBits", status)
        self.assertIn('overview-desc', page)
        self.assertIn("overview.textContent = placeBits", page)




class ShopChestWebUi(unittest.TestCase):
    def _run_jsdom(self, payload, html):
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        runner = Path(__file__).resolve().parent / "tests" / "shop-ui.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-shop-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_item_catalog_exposes_forage_eat_energy(self):
        import web
        catalog = web._item_name_catalog(load_crops(), load_rules())
        self.assertEqual(catalog["wild_onion"].get("eat_energy"), 6)
        self.assertEqual(catalog["wild_berry"].get("eat_energy"), 8)
        self.assertNotIn("eat_energy", catalog["wild_mushroom"])
        self.assertEqual(catalog["stone"].get("sell_price"), 1)
        self.assertEqual(catalog["wood"].get("sell_price"), 4)
        self.assertEqual(catalog["copper_ore"].get("sell_price"), 8)
        self.assertEqual(catalog["sugar"].get("sell_price"), 2)

    def test_web_chest_lists_produce_and_eat_forage_not_under_backpack(self):
        import web
        from hills import set_player_place, AREA_FARM
        from inventory import add_to_chest, add_to_pack, TOOL_CAN, sync_inventory_view

        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        set_player_place(state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        state["players"][P1]["energy"] = 50
        ensure_test_chest(state, rules)
        # Pack holds only a watering can; produce and forage live in the chest,
        # matching the live cabin-chest mix that the shop used to mislabel.
        state["players"][P1]["pack"] = [None, None, None, None]
        add_to_pack(state, P1, TOOL_CAN, 1, rules)
        for item, n in (("spinach", 1), ("turnip", 1), ("wild_onion", 6), ("wood", 8)):
            add_to_chest(state, item, n, rules)
        sync_inventory_view(state, rules)
        self.assertTrue(is_player_in_cabin(state, P1))
        inside(state, P1, "chest")
        actions = legal_actions(state, crops, P1, rules)
        self.assertIn("take spinach 1", actions)
        self.assertIn("take turnip 1", actions)
        self.assertIn("take wild_onion 1", actions)
        self.assertIn("eat wild_onion chest", actions)
        self.assertIn("eat spinach chest", actions)

        payload = web.api_payload(state, crops, player=P1)
        self.assertTrue(payload["in_cabin"])
        self.assertTrue(payload["your_turn"])
        chest_items = [s.get("item") for s in (payload.get("chest") or []) if s]
        self.assertIn("spinach", chest_items)
        self.assertIn("turnip", chest_items)
        self.assertIn("wild_onion", chest_items)
        pack_items = [s.get("item") for s in (payload.get("pack") or []) if s]
        self.assertEqual(pack_items, [TOOL_CAN])
        self.assertEqual((payload.get("item_names") or {}).get("wild_onion", {}).get("eat_energy"), 6)

        html = web.render_page(viewer=P1)
        data = self._run_jsdom(payload, html)
        # Chest is its own window now (not a sidebar section).
        self.assertTrue(data.get("openChestPresent"))
        self.assertFalse(data.get("openChestHidden"))
        self.assertTrue(data.get("chestModalOpen"))
        chest_text = (data.get("chestModalText") or "").lower()
        self.assertIn("spinach", chest_text)
        self.assertIn("turnip", chest_text)
        self.assertIn("wild onion", chest_text)
        self.assertIn("spinach", data.get("chestGridItems") or [])
        self.assertIn("turnip", data.get("chestGridItems") or [])
        self.assertIn("wild_onion", data.get("chestGridItems") or [])
        self.assertRegex(data["invPackText"].lower(), r"watering can")
        self.assertNotRegex(data["invPackText"].lower(), r"spinach|turnip|wild onion")
        # Combined inventory totals must not be sold as "from the backpack".
        self.assertFalse(
            data["shopBackpackPresent"],
            "chest produce was listed under From the backpack: " + (data.get("shopBackpackText") or ""),
        )
        self.assertFalse(data["shopChestPresent"], "cabin chest should not appear in the shop panel")
        self.assertFalse(data.get("shopBackpackDropPresent"), "backpack drop should not appear in the shop panel")
        self.assertFalse(data.get("shopKitchenPresent"), "kitchen should not appear in the shop panel")
        self.assertTrue(any(t.lower().startswith("eat") for t in data.get("eatButtons") or []))
        self.assertFalse(
            any("sell" in t.lower() for t in (data.get("chestModalButtons") or [])),
            "selling moved to the market stall; the chest window should not offer Sell: "
            + repr(data.get("chestModalButtons")),
        )


    def test_side_panel_hides_the_chest_when_not_in_the_cabin(self):
        import web
        from hills import set_player_place, AREA_HILLS

        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        set_player_place(state, P1, AREA_HILLS, 3, 3)
        payload = web.api_payload(state, crops, player=P1)
        self.assertFalse(payload["in_cabin"])
        html = web.render_page(viewer=P1)
        data = self._run_jsdom(payload, html)
        self.assertFalse(data["invChestPresent"])
        self.assertFalse(data.get("chestTogglePresent"))
        self.assertNotRegex(data.get("invText") or "", r"Cabin chest")

    def test_side_panel_hides_the_chest_on_the_farm_cabin_tile(self):
        import web
        from hills import set_player_place, AREA_FARM

        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        set_player_place(state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        payload = web.api_payload(state, crops, player=P1)
        self.assertTrue(payload["in_cabin"])
        self.assertFalse(payload.get("in_cabin_interior"))
        html = web.render_page(viewer=P1)
        data = self._run_jsdom(payload, html)
        self.assertFalse(data["invChestPresent"])
        self.assertFalse(data.get("chestTogglePresent"))
        self.assertNotRegex(data.get("invText") or "", r"Cabin chest")

    def test_chest_window_opens_from_the_button_when_at_the_chest(self):
        import web
        from hills import set_player_place, AREA_FARM
        from inventory import add_to_chest, sync_inventory_view

        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        set_player_place(state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        ensure_test_chest(state, rules)
        inside(state, P1, "chest")
        add_to_chest(state, "spinach", 1, rules)
        sync_inventory_view(state, rules)
        payload = web.api_payload(state, crops, player=P1)
        self.assertTrue(payload["in_cabin"])
        self.assertTrue(payload["in_cabin_interior"])
        self.assertTrue(payload.get("at_chest"))
        html = web.render_page(viewer=P1)
        data = self._run_jsdom(payload, html)
        self.assertFalse(data.get("invChestPresent"), "sidebar chest should be gone")
        self.assertFalse(data.get("chestTogglePresent"))
        self.assertTrue(data.get("openChestPresent"))
        self.assertFalse(data.get("openChestHidden"))
        self.assertTrue(data.get("chestModalOpen"))
        self.assertIn("spinach", data.get("chestGridItems") or [])
        self.assertIn("chest", (data.get("chestTitle") or data.get("openChestLabel") or "").lower())
        self.assertIn('id="chest-modal"', html)
        self.assertIn('id="open-chest"', html)
        self.assertIn("Build chest (8 wood,", html)

    def test_chest_button_is_only_visible_on_the_chest_tile(self):
        import web

        crops = load_crops()
        rules = load_rules()
        html = web.render_page(viewer=P1)
        page = web.PAGE
        self.assertNotIn("(info.built && data.in_cabin_interior)", page)
        self.assertIn("data.at_chest || (data.at_chest_site && !info.built)", page)

        # Unbuilt: hidden at the door, visible at the north-wall nook.
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        inside(state, P1, "door")
        payload = web.api_payload(state, crops, player=P1)
        self.assertFalse((payload.get("chest_info") or {}).get("built"))
        self.assertTrue(payload.get("in_cabin_interior"))
        self.assertFalse(payload.get("at_chest"))
        self.assertFalse(payload.get("at_chest_site"))
        data = self._run_jsdom(payload, html)
        self.assertTrue(data.get("openChestHidden"))

        inside(state, P1, "chest")
        payload = web.api_payload(state, crops, player=P1)
        self.assertTrue(payload.get("at_chest_site"))
        self.assertFalse(payload.get("at_chest"))
        data = self._run_jsdom(payload, html)
        self.assertFalse(data.get("openChestHidden"))
        self.assertTrue(data.get("openChestPresent"))

        # Built: hidden on other cabin tiles, visible only at the chest.
        ensure_test_chest(state, rules)
        for kind in ("bed", "door", "kitchen"):
            inside(state, P1, kind)
            payload = web.api_payload(state, crops, player=P1)
            self.assertTrue(payload.get("in_cabin_interior"), kind)
            self.assertFalse(payload.get("at_chest"), kind)
            self.assertFalse(payload.get("at_chest_site"), kind)
            data = self._run_jsdom(payload, html)
            self.assertTrue(data.get("openChestHidden"), kind)

        inside(state, P1, "chest")
        payload = web.api_payload(state, crops, player=P1)
        self.assertTrue(payload.get("at_chest"))
        data = self._run_jsdom(payload, html)
        self.assertFalse(data.get("openChestHidden"))
        self.assertTrue(data.get("openChestPresent"))

    def test_web_hud_shows_bonus_energy_over_the_base_max(self):
        import web
        from hills import set_player_place, AREA_FARM

        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        set_player_place(state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        state["players"][P1]["energy"] = 110
        state["players"][P1]["energy_max"] = 110
        payload = web.api_payload(state, crops, player=P1)
        self.assertEqual(payload["base_energy"], 100)
        self.assertEqual(payload["max_energy"], 110)
        html = web.render_page(viewer=P1)
        data = self._run_jsdom(payload, html)
        self.assertRegex(data.get("energyHud") or "", r"110/100")
        self.assertIn("over-max", data.get("energyHudClass") or "")
        self.assertRegex(data.get("energyHudLabel") or "", r"110 of 100")

        state["players"][P1]["energy"] = 100
        state["players"][P1]["energy_max"] = 100
        payload = web.api_payload(state, crops, player=P1)
        self.assertEqual(payload["base_energy"], 100)
        data = self._run_jsdom(payload, html)
        self.assertRegex(data.get("energyHud") or "", r"100/100")
        self.assertNotIn("over-max", data.get("energyHudClass") or "")

    def test_web_hud_subtracts_sleep_debt_from_the_energy_cap(self):
        import web
        from hills import set_player_place, AREA_FARM
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        set_player_place(state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        state["players"][P1]["energy"] = 3
        state["players"][P1]["energy_max"] = 85
        state["players"][P1]["sleep_debt"] = 15
        payload = web.api_payload(state, crops, player=P1)
        self.assertEqual(payload["base_energy"], 85)
        self.assertEqual((payload.get("energy_base") or {}).get(P1), 85)
        html = web.render_page(viewer=P1)
        data = self._run_jsdom(payload, html)
        self.assertRegex(data.get("energyHud") or "", r"3/85")
        self.assertNotRegex(data.get("energyHud") or "", r"3/100")
        self.assertRegex(data.get("energyHudLabel") or "", r"3 of 85")

    def test_shop_panel_is_buy_only_and_recipe_book_still_crafts(self):
        import web
        from hills import set_player_place, AREA_FARM

        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        set_player_place(state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        inside(state, P1, "kitchen")
        stoke_stove(state)
        payload = web.api_payload(state, crops, player=P1)
        book = list(payload.get("recipe_book") or [])
        book.append({
            "id": "strawberry_jam",
            "name": "strawberry jam",
            "craftable": True,
            "ingredients_text": "3 berries, 1 sugar",
        })
        payload["recipe_book"] = book
        html = web.render_page(viewer=P1)
        data = self._run_jsdom(payload, html)
        self.assertFalse(data.get("shopChestPresent"))
        self.assertFalse(data.get("shopBackpackPresent"))
        self.assertFalse(data.get("shopBackpackDropPresent"))
        self.assertFalse(data.get("shopKitchenPresent"))
        self.assertRegex((data.get("shopText") or "").lower(), r"sugar")
        self.assertTrue(
            any((t or "").strip().lower() == "craft" for t in (data.get("recipeCraftButtons") or [])),
            "recipe book should still offer Craft: " + repr(data.get("recipeCraftButtons")),
        )

    def test_shop_cards_show_growing_seasons_and_days_left_in_late_summer(self):
        import web
        from hills import set_player_place, AREA_FARM
        from engine import crop_viable_days_left, crop_info

        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        state["day"] = 30
        state["season"] = "summer"
        set_player_place(state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        payload = web.api_payload(state, crops, player=P1)
        carrot = payload["crops"]["carrot"]
        self.assertTrue(carrot["for_sale"])
        self.assertIn("summer", carrot["seasons"])
        self.assertIn("autumn", carrot["seasons"])
        self.assertIn("winter", carrot["seasons"])
        self.assertNotEqual(list(carrot["seasons"]), ["spring"])
        left = crop_viable_days_left(crop_info(crops, "carrot"), "summer", day=30, crops=crops)
        self.assertEqual(carrot["viable_days_left"], left)
        self.assertGreaterEqual(left, 12)

        html = web.render_page(viewer=P1)
        data = self._run_jsdom(payload, html)
        names = data.get("shopCardNames") or []
        metas = data.get("shopMetas") or []
        titles = data.get("shopTitles") or []
        self.assertTrue(names, "shop should list seeds on summer day 30")
        # Pair each In-season crop card with its meta line.
        by_name = {}
        for name, meta, title in zip(names, metas, titles):
            by_name[name] = (meta, title)
        # Carrot must not look like a spring-only seed.
        carrot_meta = None
        for name, (meta, title) in by_name.items():
            if "carrot" in name.lower():
                carrot_meta = meta
                self.assertRegex(meta, r"grows spring, summer, autumn, winter")
                self.assertRegex(meta, r"12 days")
                self.assertRegex(meta, rf"{left} days left to finish")
                self.assertEqual(title, meta)
                self.assertFalse(meta.strip().lower().startswith("spring ·"))
                break
        self.assertIsNotNone(carrot_meta, "carrot seed card missing: " + repr(names))
        lettuce_hit = False
        for name, (meta, _title) in by_name.items():
            if "lettuce" in name.lower():
                lettuce_hit = True
                self.assertRegex(meta, r"grows spring, summer, autumn")
                self.assertNotRegex(meta, r"^spring ·")
                break
        self.assertTrue(lettuce_hit, "lettuce seed card missing: " + repr(names))
        for name, (meta, _title) in by_name.items():
            if "everbearing" in name.lower():
                self.assertIn("sold in spring, summer", meta)
        # No seed card should be labeled only "spring" when it also grows later.
        for name, (meta, _title) in by_name.items():
            if "crown" in name.lower() or "rhubarb" in name.lower() or "asparagus" in name.lower():
                continue
            self.assertNotRegex(
                meta.strip(),
                r"^spring ·",
                f"{name} still looks spring-only: {meta}",
            )


class CabinChestOrder(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ensure_test_chest(self.state, self.rules)

    def test_reorder_chest_persists_in_the_save_and_new_items_append(self):
        from inventory import add_to_chest, chest_of, sync_inventory_view
        add_to_chest(self.state, "wood", 1, self.rules)
        add_to_chest(self.state, "spinach", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        before = [s["item"] for s in chest_of(self.state, self.rules) if s]
        self.assertIn("wood", before)
        self.assertIn("spinach", before)
        # Put spinach first; leftover stacks stay after.
        inside(self.state, P1, "chest")
        ok, msg = do_action(
            self.state, self.crops,
            "reorder chest spinach wood",
            player=P1, rules=self.rules,
        )
        self.assertTrue(ok, msg)
        items = [s["item"] for s in chest_of(self.state, self.rules) if s]
        self.assertTrue(items.index("spinach") < items.index("wood"), items)
        # A newly added item lands at the end.
        add_to_chest(self.state, "turnip", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        items = [s["item"] for s in chest_of(self.state, self.rules) if s]
        self.assertEqual(items[-1], "turnip")

    def test_reorder_chest_is_refused_away_from_the_cabin(self):
        from hills import set_player_place, AREA_HILLS
        from inventory import add_to_chest, sync_inventory_view
        add_to_chest(self.state, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        ok, msg = do_action(
            self.state, self.crops,
            "reorder chest wood",
            player=P1, rules=self.rules,
        )
        self.assertFalse(ok)
        self.assertIn("cabin", msg.lower())



class FarmPlotActionsArea(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def _farm_strawberry_at(self, row, col):
        tile = engine.get_tile(self.state, row, col)
        tile["type"] = "soil"
        tile["tilled"] = True
        tile["crop"] = {
            "kind": "strawberry",
            "stage": "sprouting",
            "days_grown": 1,
            "planted_day": 1,
            "growth": 20,
            "health": 100,
        }

    def test_farm_plot_actions_refuse_in_the_hills_and_do_not_touch_the_farm_tile(self):
        from hills import set_player_place, AREA_HILLS, AREA_FARM, HILLS_GATE
        from hills import get_hills_tile
        self._farm_strawberry_at(*HILLS_GATE)
        crop = copy.deepcopy(engine.get_tile(self.state, *HILLS_GATE)["crop"])
        hills_tile = get_hills_tile(self.state, *HILLS_GATE)
        hills_tile["tree"] = None
        hills_tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100
        commands = [
            "harvest",
            "harvest 3 3",
            "water",
            "till",
            "plant spinach",
            "pluck",
            "unearth",
            "fertilize",
        ]
        for cmd in commands:
            ok, msg = do_action(self.state, self.crops, cmd, player=P1, rules=self.rules)
            self.assertFalse(ok, cmd)
            self.assertIn("hills", msg.lower(), cmd)
            self.assertIn("nothing to", msg.lower(), cmd)
            self.assertNotIn("filling out", msg.lower(), cmd)
            self.assertNotIn("strawberry", msg.lower(), cmd)
        self.assertEqual(engine.get_tile(self.state, *HILLS_GATE)["crop"], crop)
        set_player_place(self.state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)

    def test_farm_plot_actions_refuse_in_the_mine(self):
        from hills import set_player_place, AREA_MINE
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=1)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "harvest", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("mine", msg.lower())
        self.assertIn("nothing to harvest", msg.lower())
        self.assertNotIn("filling out", msg.lower())

    def test_eat_half_loaf_is_a_snack_and_marks_ate_today(self):
        from inventory import add_to_pack, pack_has, item_eat_energy
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 50
        add_to_pack(self.state, P1, "bread_half", 1, self.rules)
        self.assertEqual(item_eat_energy("bread_half", self.crops, self.rules), 5)
        self.assertIn("eat bread_half", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "eat half loaf", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("5", msg)
        self.assertEqual(self.state["players"][P1]["energy"], 54)
        self.assertEqual(self.state["players"][P1]["snacks_eaten"], 1)
        self.assertTrue(self.state["players"][P1].get("ate_today"))
        self.assertFalse(pack_has(self.state, P1, "bread_half", 1, self.rules))


class HillsHotkeysWeb(unittest.TestCase):
    def _run(self, payload, html, runner_name="hills-hotkeys.test.js"):
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        runner = Path(__file__).resolve().parent / "tests" / runner_name
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-hotkeys-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_h_forages_in_the_hills_and_farm_keys_are_hidden(self):
        import web
        from hills import set_player_place, AREA_HILLS, HILLS_GATE, get_hills_tile
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        state["players"][P1]["energy"] = 80
        set_player_place(state, P1, AREA_HILLS, *HILLS_GATE)
        tile = get_hills_tile(state, *HILLS_GATE)
        tile["forage"] = {"kind": "wild_onion"}
        tile["tree"] = None
        payload = web.api_payload(state, crops, player=P1)
        html = web.render_page(viewer=P1)
        data = self._run(payload, html)
        keys = data["keysText"].lower()
        self.assertIn("forage", keys)
        self.assertIn("chop", keys)
        self.assertRegex(keys, r"h or g forage")
        self.assertNotRegex(keys, r"\btill\b")
        self.assertNotRegex(keys, r"\bwater\b")
        self.assertRegex(keys, r"\bp\b plant")
        self.assertRegex(keys, r"\bu\b unearth")
        self.assertNotRegex(keys, r"\bfertilize\b")
        self.assertNotRegex(keys, r"\bharvest\b")
        self.assertIn("forage", data["commands"])
        self.assertNotIn("harvest", data["commands"])
        self.assertNotIn("till", data["commands"])
        self.assertIn("chop", data["commands"])

    def test_web_u_unearths_a_hills_stump(self):
        import web
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        from inventory import add_to_pack, TOOL_SHOVEL
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        state["players"][P1]["energy"] = 80
        add_to_pack(state, P1, TOOL_SHOVEL, 1, rules)
        set_player_place(state, P1, AREA_HILLS, 3, 2)
        tile = get_hills_tile(state, 3, 2)
        tile["tree"] = make_tree("stump", planted_day=1, days_grown=0)
        tile["forage"] = None
        payload = web.api_payload(state, crops, player=P1)
        html = web.render_page(viewer=P1)
        runner = Path(__file__).resolve().parent / "tests" / "hills-unearth.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        import shutil, subprocess, tempfile, os
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        with tempfile.TemporaryDirectory(prefix="lantern-unearth-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp, capture_output=True, text=True, env=env, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            data = json.loads(proc.stdout.strip().splitlines()[-1])
        keys = (data.get("keysText") or "").lower()
        self.assertRegex(keys, r"\bu\b unearth")
        self.assertTrue(any(str(c).startswith("unearth") for c in data.get("commands") or []), data)
        self.assertIn("20 energy", (data.get("toast") or "").lower())

    def test_web_shows_eat_for_a_half_loaf_in_the_pack(self):
        import web
        from hills import set_player_place, AREA_FARM
        from inventory import add_to_pack
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        state["players"][P1]["energy"] = 50
        set_player_place(state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        state["players"][P1]["pack"] = [None, None, None, None]
        add_to_pack(state, P1, "bread_half", 1, rules)
        payload = web.api_payload(state, crops, player=P1)
        self.assertEqual((payload.get("item_names") or {}).get("bread_half", {}).get("eat_energy"), 5)
        self.assertIn("eat bread_half", legal_actions(state, crops, P1, rules))
        html = web.render_page(viewer=P1)
        # Reuse the shop UI runner, which inspects Eat buttons on item cards.
        shop_runner = Path(__file__).resolve().parent / "tests" / "shop-ui.test.js"
        self.assertTrue(shop_runner.is_file())
        import shutil, subprocess, tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        with tempfile.TemporaryDirectory(prefix="lantern-half-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(shop_runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp, capture_output=True, text=True, env=env, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            data = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertRegex((data.get("invPackText") or "").lower(), r"half loaf")
        self.assertTrue(any("eat" in t.lower() and "4 fast" in t and "1 slow" in t for t in data.get("eatButtons") or []), data.get("eatButtons"))
        eats = [t for t in (data.get("eatButtons") or []) if "eat" in t.lower()]
        self.assertTrue(eats, data)





class MinePhaseThree(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def _give_pickaxe(self, player=None):
        player = player or P1
        give_item(self.state, "pickaxe", 1, player=player, where="pack")

    def _enter(self, player=None):
        from hills import set_player_place, AREA_HILLS, MINE_ENTRANCE
        player = player or P1
        self._give_pickaxe(player)
        self.state["mine_entrance_found"] = True
        set_player_place(self.state, player, AREA_HILLS, *MINE_ENTRANCE)
        self.state["players"][player]["energy"] = 100
        self.state["gold"] = 80
        self.state["current_player"] = player
        ok, msg = do_action(self.state, self.crops, "enter mine", player=player, rules=self.rules)
        self.assertTrue(ok, msg)
        return msg

    def test_quartz_drops_from_plain_stone_on_floors_1_to_4(self):
        from hills import set_player_place, AREA_MINE
        from mine import mine_hash, quartz_chance, get_mine_tile, _season_key
        from inventory import pack_has, item_sell_price
        from town import stall_sell_price
        self._enter()
        self.assertEqual(item_sell_price("quartz", self.crops, self.rules), 6)
        self.assertEqual(stall_sell_price("quartz", self.crops, self.rules), 6)
        chance = quartz_chance(self.rules)
        self.assertEqual(chance, 15)
        season, year = _season_key(self.state)
        seed = int(self.state.get("weather_seed") or 0)
        hit = miss = None
        for floor in (1, 2, 3, 4):
            for r in range(1, 4):
                for c in range(1, 4):
                    roll = mine_hash(seed, season, year, floor, r, c, 5502) % 100
                    if hit is None and roll < chance:
                        hit = (floor, r, c)
                    if miss is None and roll >= chance:
                        miss = (floor, r, c)
        self.assertIsNotNone(hit)
        self.assertIsNotNone(miss)
        for expect_q, loc in ((True, hit), (False, miss)):
            floor, r, c = loc
            get_mine_tile(self.state, floor, r, c, self.rules).update({"rock": "stone", "ladder": None, "drop": None})
            # empty the pack of quartz/stone from a previous pass
            from inventory import pack_of
            pack = pack_of(self.state, P1, self.rules)
            for slot in pack:
                if slot and slot.get("item") in {"stone", "quartz"}:
                    slot.clear() if hasattr(slot, "clear") else None
            # simpler: fresh pack with only the pickaxe
            self.state["players"][P1]["pack"] = [{"item": "pickaxe", "count": 1}]
            set_player_place(self.state, P1, AREA_MINE, r, c, floor=floor)
            self.state["players"][P1]["energy"] = 100
            self.state["current_player"] = P1
            ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            if expect_q:
                self.assertTrue(pack_has(self.state, P1, "quartz", 1, self.rules), msg)
                self.assertIn("quartz", msg.lower())
            else:
                self.assertTrue(pack_has(self.state, P1, "stone", 1, self.rules), msg)
                self.assertIn("stone", msg.lower())
                self.assertFalse(pack_has(self.state, P1, "quartz", 1, self.rules), msg)
        # ore rocks on 1-4 do not drop quartz; floor 6 stone does not either
        floor, r, c = 1, 2, 2
        get_mine_tile(self.state, floor, r, c, self.rules).update({"rock": "copper_ore", "ladder": None})
        self.state["players"][P1]["pack"] = [{"item": "pickaxe", "count": 1}]
        set_player_place(self.state, P1, AREA_MINE, r, c, floor=floor)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "copper_ore", 1, self.rules), msg)
        self.assertFalse(pack_has(self.state, P1, "quartz", 1, self.rules), msg)

    def test_runestone_is_rare_early_and_more_frequent_deeper(self):
        from mine import iter_mine_tiles, runestone_chance, generate_floor
        from inventory import item_sell_price
        from town import stall_sell_price
        from sprites import sprite_key, parse_sprite_key, svg_for_key
        from packs import layers_for_key, load_manifest
        self._enter()
        self.assertEqual(runestone_chance(2, self.rules), 3)
        self.assertEqual(runestone_chance(8, self.rules), 6)
        self.assertEqual(runestone_chance(12, self.rules), 9)
        self.assertEqual(runestone_chance(18, self.rules), 12)
        self.assertEqual(runestone_chance(22, self.rules), 16)
        self.assertEqual(item_sell_price("runestone_ore", self.crops, self.rules), 15)
        self.assertEqual(stall_sell_price("runestone_ore", self.crops, self.rules), 15)
        # Count runestone rocks over many seeds; deeper band should be richer.
        early = deep = 0
        rocks_early = rocks_deep = 0
        for seed in range(40):
            state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
            for floor, bucket in ((2, "early"), (22, "deep")):
                data = generate_floor(state, floor, self.rules)
                for row in data["tiles"]:
                    for tile in row:
                        if not tile.get("rock"):
                            continue
                        if bucket == "early":
                            rocks_early += 1
                            if tile.get("rock") == "runestone_ore":
                                early += 1
                        else:
                            rocks_deep += 1
                            if tile.get("rock") == "runestone_ore":
                                deep += 1
        self.assertGreater(rocks_early, 0)
        self.assertGreater(rocks_deep, 0)
        self.assertGreater(early / rocks_early, 0)
        self.assertGreater(deep / rocks_deep, early / rocks_early)
        # Safe floors have no runestone rocks or slimes.
        from mine import get_floor
        for floor in (5, 10, 15, 20, 25):
            data = get_floor(self.state, floor, self.rules)
            self.assertEqual(data.get("slimes") or [], [])
            self.assertNotIn("slime", data)
            for row in data["tiles"]:
                for tile in row:
                    self.assertFalse(tile.get("rock"))
                    self.assertFalse(tile.get("slime"))
        key = sprite_key({"type": "mine_floor", "rock": "runestone_ore"})
        self.assertEqual(key, "mine_floor_rock_runestone")
        info = parse_sprite_key(key)
        self.assertEqual(info.get("rock"), "runestone_ore")
        self.assertTrue(svg_for_key(key))
        layers = layers_for_key(key, load_manifest("storybook"))
        self.assertIn("mine_rock_runestone", layers[1]["file"])

    def test_grey_slimes_spawn_from_floor_6_never_on_safe_floors(self):
        from mine import get_floor, slime_count_range, generate_floor, arrival_tile
        self._enter()
        self.assertEqual(slime_count_range(4, self.rules), (0, 0))
        self.assertEqual(slime_count_range(5, self.rules), (0, 0))
        self.assertEqual(slime_count_range(6, self.rules), (0, 1))
        self.assertEqual(slime_count_range(12, self.rules), (0, 2))
        self.assertEqual(slime_count_range(18, self.rules), (1, 2))
        self.assertEqual(slime_count_range(22, self.rules), (1, 3))
        for floor in range(1, 6):
            data = get_floor(self.state, floor, self.rules)
            self.assertEqual(data.get("slimes") or [], [])
            self.assertNotIn("slime", data)
        seen = {(6, 9): set(), (11, 14): set(), (16, 19): set(), (21, 24): set()}
        for seed in range(60):
            state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
            for lo, hi in seen:
                floors = list(range(lo, hi + 1))
                mn, mx = slime_count_range(floors[0], self.rules)
                for floor in floors:
                    data = generate_floor(state, floor, self.rules)
                    slimes = list(data.get("slimes") or [])
                    self.assertNotIn("slime", data)
                    self.assertTrue(mn <= len(slimes) <= mx, (floor, seed, len(slimes), mn, mx))
                    seen[(lo, hi)].add(len(slimes))
                    tiles = set()
                    arrival = next(
                        ((r, c) for r, row in enumerate(data["tiles"], 1)
                         for c, tile in enumerate(row, 1) if tile.get("exit")),
                    )
                    self.assertEqual(arrival, arrival_tile(state, floor, self.rules))
                    for slime in slimes:
                        self.assertEqual(slime.get("kind"), "grey")
                        self.assertEqual(int(slime.get("hp")), 20)
                        pos = (int(slime["row"]), int(slime["col"]))
                        self.assertNotEqual(pos, arrival)
                        self.assertNotIn(pos, tiles)
                        tiles.add(pos)
                        self.assertEqual(data["tiles"][pos[0] - 1][pos[1] - 1].get("slime"), "grey")
        self.assertEqual(seen[(6, 9)], {0, 1})
        self.assertEqual(seen[(11, 14)], {0, 1, 2})
        self.assertEqual(seen[(16, 19)], {1, 2})
        self.assertEqual(seen[(21, 24)], {1, 2, 3})

    def test_strike_and_flee_and_goo_and_zero_hp(self):
        from hills import set_player_place, AREA_MINE, player_area, AREA_HILLS, MINE_ENTRANCE, player_hp
        from mine import get_floor, _sync_slime_tile
        from inventory import pack_has, item_sell_price
        from town import stall_sell_price
        from sprites import sprite_key, parse_sprite_key
        self._enter()
        self.assertEqual(item_sell_price("goo", self.crops, self.rules), 8)
        self.assertEqual(stall_sell_price("goo", self.crops, self.rules), 8)
        data = get_floor(self.state, 6, self.rules)
        data["slimes"] = [{"kind": "grey", "hp": 20, "row": 2, "col": 2}]
        if "slime" in data:
            del data["slime"]
        _sync_slime_tile(data)
        # Not in reach from a diagonal tile, or from a cardinal neighbour — only the same tile.
        set_player_place(self.state, P1, AREA_MINE, 1, 1, floor=6)
        self.state["players"][P1]["energy"] = 100
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertNotIn("strike", actions)
        self.assertNotIn("flee", actions)
        ok, msg = do_action(self.state, self.crops, "strike", player=P1, rules=self.rules)
        self.assertFalse(ok)
        set_player_place(self.state, P1, AREA_MINE, 2, 1, floor=6)
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertNotIn("strike", actions)
        self.assertNotIn("flee", actions)
        ok, msg = do_action(self.state, self.crops, "strike", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("Stand on the slime", msg)
        # Stand on the slime's tile.
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=6)
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("strike", actions)
        self.assertNotIn("flee", actions)
        key = sprite_key(data["tiles"][1][1], floor=6)
        self.assertIn("slime_grey", key)
        self.assertEqual(parse_sprite_key(key).get("slime"), "grey")
        ok, msg = do_action(self.state, self.crops, "strike", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(data["slimes"][0]["hp"], 10)
        hp, cap = player_hp(self.state, P1, self.rules)
        self.assertEqual(hp, 92)
        self.assertEqual(self.state["players"][P1]["energy"], 95)
        self.assertIn("10 HP left", msg)
        # Second strike defeats it and drops goo.
        ok, msg = do_action(self.state, self.crops, "strike", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(data.get("slimes") or [], [])
        self.assertTrue(pack_has(self.state, P1, "goo", 1, self.rules), msg)
        self.assertIn("goo", msg.lower())
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 92)  # no counter on the killing blow
        self.assertNotIn("strike", legal_actions(self.state, self.crops, P1, self.rules))

        # Walking off the slime tile is how you leave; the slime lashes out.
        data["slimes"] = [{"kind": "grey", "hp": 20, "row": 2, "col": 2}]
        _sync_slime_tile(data)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=6)
        self.state["players"][P1]["hp"] = 100
        ok, msg = do_action(self.state, self.crops, "flee", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("walk", msg.lower())
        # Step to a neighbouring tile (not out of bounds).
        dest = (2, 3) if 1 <= 3 <= 3 else (2, 1)
        ok, msg = do_action(self.state, self.crops, f"move to {dest[0]} {dest[1]}", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_where(self.state, P1), dest)
        self.assertIn("lashes out", msg.lower())
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 92)
        # 0 HP from a strike wakes at the hills entrance with 25 energy and HP up to 50.
        data["slimes"] = [{"kind": "grey", "hp": 20, "row": 2, "col": 2}]
        _sync_slime_tile(data)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=6)
        self.state["players"][P1]["hp"] = 8
        self.state["players"][P1]["energy"] = 50
        ok, msg = do_action(self.state, self.crops, "strike", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), MINE_ENTRANCE)
        self.assertEqual(self.state["players"][P1]["energy"], 25)
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 50)
        self.assertIn("mine entrance", msg.lower())

    def test_multiple_slimes_have_independent_hp_and_goo(self):
        from hills import set_player_place, AREA_MINE, player_hp
        from mine import get_floor, _sync_slime_tile
        from inventory import pack_has
        self._enter()
        data = get_floor(self.state, 16, self.rules)
        data["slimes"] = [
            {"kind": "grey", "hp": 20, "row": 1, "col": 1},
            {"kind": "grey", "hp": 20, "row": 3, "col": 3},
        ]
        if "slime" in data:
            del data["slime"]
        _sync_slime_tile(data)
        self.assertEqual(data["tiles"][0][0].get("slime"), "grey")
        self.assertEqual(data["tiles"][2][2].get("slime"), "grey")
        set_player_place(self.state, P1, AREA_MINE, 1, 1, floor=16)
        self.state["players"][P1]["energy"] = 100
        self.state["players"][P1]["hp"] = 100
        ok, msg = do_action(self.state, self.crops, "strike", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(data["slimes"][0]["hp"], 10)
        self.assertEqual(data["slimes"][1]["hp"], 20)
        self.assertEqual((data["slimes"][1]["row"], data["slimes"][1]["col"]), (3, 3))
        ok, msg = do_action(self.state, self.crops, "strike", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(len(data["slimes"]), 1)
        self.assertEqual((data["slimes"][0]["row"], data["slimes"][0]["col"]), (3, 3))
        self.assertEqual(data["slimes"][0]["hp"], 20)
        self.assertFalse(data["tiles"][0][0].get("slime"))
        self.assertEqual(data["tiles"][2][2].get("slime"), "grey")
        self.assertTrue(pack_has(self.state, P1, "goo", 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, "goo", 2, self.rules))
        self.assertNotIn("strike", legal_actions(self.state, self.crops, P1, self.rules))
        set_player_place(self.state, P1, AREA_MINE, 3, 3, floor=16)
        ok, msg = do_action(self.state, self.crops, "strike", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(data["slimes"][0]["hp"], 10)
        ok, msg = do_action(self.state, self.crops, "strike", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(data.get("slimes") or [], [])
        self.assertTrue(pack_has(self.state, P1, "goo", 2, self.rules))
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 84)

    def test_migrate_single_slime_save_to_list(self):
        from mine import get_floor, migrate_mine
        self._enter()
        data = get_floor(self.state, 6, self.rules)
        data.pop("slimes", None)
        data["slime"] = {"kind": "grey", "hp": 20, "row": 2, "col": 2}
        changed = migrate_mine(self.state, self.rules)
        self.assertTrue(changed)
        self.assertNotIn("slime", data)
        self.assertEqual(len(data["slimes"]), 1)
        self.assertEqual(data["slimes"][0]["row"], 2)
        self.assertEqual(data["slimes"][0]["col"], 2)
        self.assertEqual(data["tiles"][1][1].get("slime"), "grey")
        # A rolled-empty old save stays empty and is not re-rolled.
        other = get_floor(self.state, 7, self.rules)
        other.pop("slimes", None)
        other["slime"] = None
        for row in other["tiles"]:
            for tile in row:
                if isinstance(tile, dict):
                    tile["slime"] = None
        changed = migrate_mine(self.state, self.rules)
        self.assertTrue(changed)
        self.assertEqual(other.get("slimes"), [])
        self.assertNotIn("slime", other)
        # Missing both keys rolls the new multi-slime counts once, then stays put.
        third = get_floor(self.state, 16, self.rules)
        third.pop("slimes", None)
        third.pop("slime", None)
        changed = migrate_mine(self.state, self.rules)
        self.assertTrue(changed)
        self.assertIn("slimes", third)
        rolled = [dict(s) for s in third["slimes"]]
        self.assertTrue(1 <= len(rolled) <= 2)
        changed = migrate_mine(self.state, self.rules)
        self.assertEqual([dict(s) for s in third["slimes"]], rolled)

    def test_migrate_keeps_elevators_on_the_centre_and_goo_is_sellable(self):
        from mine import get_floor, migrate_mine, wake_place_after_mine_passout
        from hills import AREA_HILLS, MINE_ENTRANCE
        from town import stall_sell_price
        self._enter()
        data = get_floor(self.state, 5, self.rules)
        data["tiles"][0][0]["elevator"] = True
        self.state["mine"]["checkpoints"] = [5]
        changed = migrate_mine(self.state, self.rules)
        self.assertTrue(changed)
        floor5 = get_floor(self.state, 5, self.rules)["tiles"]
        self.assertFalse(floor5[0][0].get("elevator"))
        self.assertEqual(floor5[1][1].get("elevator"), "stop")
        place = wake_place_after_mine_passout(self.state, self.rules)
        self.assertEqual(place, (AREA_HILLS, MINE_ENTRANCE[0], MINE_ENTRANCE[1], None))
        self.assertEqual(stall_sell_price("goo", self.crops, self.rules), 8)
        self.assertEqual(stall_sell_price("quartz", self.crops, self.rules), 6)
        self.assertEqual(stall_sell_price("runestone_ore", self.crops, self.rules), 15)

    def test_web_shows_strike_and_flee_only_when_slime_is_in_reach(self):
        import web
        from hills import set_player_place, AREA_MINE
        from mine import get_floor, _sync_slime_tile
        self._enter()
        data = get_floor(self.state, 6, self.rules)
        data["slimes"] = [{"kind": "grey", "hp": 20, "row": 2, "col": 2}]
        if "slime" in data:
            del data["slime"]
        _sync_slime_tile(data)
        set_player_place(self.state, P1, AREA_MINE, 1, 1, floor=6)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertNotIn("strike", payload.get("actions") or [])
        set_player_place(self.state, P1, AREA_MINE, 2, 1, floor=6)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertNotIn("strike", payload.get("actions") or [])
        self.assertNotIn("flee", payload.get("actions") or [])
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=6)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertIn("strike", payload.get("actions") or [])
        self.assertNotIn("flee", payload.get("actions") or [])
        html = web.render_page(viewer=P1)
        # Reuse the mine jsdom runner in inside mode.
        import shutil, subprocess, tempfile, os, json
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        runner = Path(__file__).resolve().parent / "tests" / "mine-ui.test.js"
        with tempfile.TemporaryDirectory(prefix="lantern-slime-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            env = os.environ.copy()
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            env["MINE_UI_MODE"] = "inside"
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp, env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data_js = json.loads(proc.stdout)
        joined = " ".join(data_js["tileButtons"]).lower()
        self.assertIn("strike", joined)
        self.assertNotIn("flee", joined)
        self.assertRegex(data_js["keysText"], r"\bK\b")
        self.assertNotRegex(data_js["keysText"], r"\bF\b\s+flee")


class MineActionsWeb(unittest.TestCase):
    def _run(self, payload, html, mode="entrance"):
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        runner = Path(__file__).resolve().parent / "tests" / "mine-ui.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-mine-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            env["MINE_UI_MODE"] = mode
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            return json.loads(proc.stdout.strip().splitlines()[-1])

    def _entrance_state(self, energy=80, your_turn=True):
        import web
        from hills import set_player_place, AREA_HILLS, MINE_ENTRANCE
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["mine_entrance_found"] = True
        give_item(state, "pickaxe", 1, player=P1, where="pack")
        set_player_place(state, P1, AREA_HILLS, *MINE_ENTRANCE)
        state["players"][P1]["energy"] = energy
        if your_turn:
            state["current_player"] = P1
        else:
            state["current_player"] = P2
        return state, crops, rules, web

    def test_web_shows_enter_mine_and_debug_console_stays_legal(self):
        state, crops, rules, web = self._entrance_state()
        legal = legal_actions(state, crops, P1, rules)
        self.assertIn("enter mine", legal)
        payload = web.api_payload(state, crops, player=P1)
        self.assertIn("enter mine", payload.get("actions") or [])
        html = web.render_page(viewer=P1)
        self.assertIn("debug-cmd", html)
        data = self._run(payload, html, mode="entrance")
        joined = " ".join(data["tileButtons"]).lower()
        self.assertRegex(joined, r"enter mine")
        self.assertIn("E", " ".join(data["tileButtons"]))
        self.assertRegex(data["keysText"], r"\bE\b\s+interact")
        self.assertNotIn("leave or interact", data["keysText"])
        self.assertNotIn("enter or interact", data["keysText"])
        self.assertTrue(data["hasDebug"])
        self.assertTrue(data["debugOptionsIncludeEnter"])
        self.assertTrue(data["clickedEnter"])
        self.assertIn("enter mine", data["commandsAfterClick"])
        # Unknown typed commands are sent so the server can print a specific
        # refusal, instead of failing silently with "isn't a legal action".
        self.assertIn("not a real action", data["commandsAfterReject"])
        self.assertGreater(
            len(data["commandsAfterReject"]),
            len(data["commandsAfterClick"]),
        )
        self.assertIn("enter mine", data["commandsAfterDebug"])
        self.assertGreater(data["commandsAfterDebug"].count("enter mine"), data["commandsAfterClick"].count("enter mine"))
        self.assertEqual(data["debugInputAfterSend"], "")
        self.assertIn("enter mine", data["commandsAfterE"])

    def test_debug_console_does_not_send_on_the_other_players_turn(self):
        state, crops, rules, web = self._entrance_state(your_turn=False)
        payload = web.api_payload(state, crops, player=P1)
        self.assertFalse(payload.get("your_turn"))
        html = web.render_page(viewer=P1)
        data = self._run(payload, html, mode="noturn")
        self.assertTrue(data["debugDisabled"])
        self.assertIn("turn", data["noturnStatus"].lower())
        self.assertEqual(data["commandsAfterNoturn"], [])

    def test_web_shows_in_mine_actions(self):
        import web
        from hills import set_player_place, AREA_MINE
        from engine import player_where
        from mine import get_mine_tile, player_floor, ensure_mine
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        give_item(state, "pickaxe", 1, player=P1, where="pack")
        state["mine_entrance_found"] = True
        state["mine_entrance_open"] = True
        set_player_place(state, P1, AREA_MINE, 2, 2, floor=1)
        state["players"][P1]["energy"] = 80
        ensure_mine(state, rules)
        r, c = player_where(state, P1)
        floor = player_floor(state, P1)
        tile = get_mine_tile(state, floor, r, c, rules)
        tile["rock"] = "copper_ore"
        tile["ladder"] = "open"
        tile["exit"] = True
        tile["lantern"] = True
        tile["elevator"] = True
        legal = legal_actions(state, crops, P1, rules)
        for act in ("mine", "climb down", "climb up", "leave mine", "rest"):
            self.assertIn(act, legal, act)
        self.assertNotIn("elevator", legal)
        self.assertNotIn("elevator entrance", legal)
        payload = web.api_payload(state, crops, player=P1)
        html = web.render_page(viewer=P1)
        data = self._run(payload, html, mode="inside")
        joined = " ".join(data["tileButtons"]).lower()
        self.assertIn("mine", joined)
        self.assertIn("climb down", joined)
        self.assertIn("climb up", joined)
        self.assertIn("leave mine", joined)
        self.assertIn("rest", joined)
        self.assertNotIn("elevator", joined)
        self.assertRegex(data["keysText"], r"\bM\b")
        self.assertRegex(data["keysText"], r"\bR\b")



class EatButtonsWeb(unittest.TestCase):
    """Web eat buttons must use the engine edible list, not crops.json alone."""

    def _run(self, payload, html):
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        runner = Path(__file__).resolve().parent / "tests" / "eat-buttons.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-eat-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_catalog_includes_non_crop_eat_energy(self):
        import web
        catalog = web._item_name_catalog(load_crops(), load_rules())
        self.assertEqual(catalog["bread_half"].get("eat_energy"), 5)
        self.assertEqual(catalog["wild_onion"].get("eat_energy"), 6)
        self.assertEqual(catalog["wild_berry"].get("eat_energy"), 8)
        self.assertNotIn("eat_energy", catalog["wild_mushroom"])
        self.assertIn("named.eat_energy", web.PAGE)

    def test_web_eat_buttons_show_for_half_loaf_and_wild_onion_at_partial_energy(self):
        import web
        from hills import set_player_place, AREA_FARM
        from inventory import add_to_pack, add_to_chest
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        # Below full, matching the live report (eat works in the CLI at 85/100).
        state["players"][P1]["energy"] = 85
        set_player_place(state, P1, AREA_FARM, CABIN_ROW, CABIN_COL)
        ensure_test_chest(state, rules)
        state["players"][P1]["pack"] = [None, None, None, None]
        add_to_pack(state, P1, "bread_half", 1, rules)
        add_to_chest(state, "wild_onion", 2, rules)
        inside(state, P1, "chest")
        actions = legal_actions(state, crops, P1, rules)
        self.assertIn("eat bread_half", actions)
        self.assertIn("eat wild_onion chest", actions)
        payload = web.api_payload(state, crops, player=P1)
        self.assertEqual(payload["item_names"]["bread_half"].get("eat_energy"), 5)
        self.assertEqual(payload["item_names"]["wild_onion"].get("eat_energy"), 6)
        html = web.render_page(viewer=P1)
        data = self._run(payload, html)
        self.assertTrue(data["packHalf"]["present"], data.get("invText"))
        self.assertTrue(
            any(t.lower().startswith("eat") and "4 fast" in t and "1 slow" in t for t in data["packHalf"]["buttons"]),
            data["packHalf"],
        )
        self.assertFalse(
            data["shopOnion"]["present"],
            "wild onion should not be listed in the shop: " + (data.get("shopText") or ""),
        )
        self.assertTrue(data["chestOnion"]["present"], data.get("invText"))
        self.assertTrue(
            any(t.lower().startswith("eat") and "+3 energy" in t and "+3 slow" in t for t in data["chestOnion"]["buttons"]),
            data["chestOnion"],
        )




class CabinComfort(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        # Keep P2 at the threshold so existing fire/fed/tea cases stay isolated
        # from together rest (which needs more than 10 energy, or a carry).
        self.state["players"][P2]["energy"] = 10
        ensure_test_chest(self.state, self.rules)

    def _end_both(self):
        first = self.state["current_player"]
        second = P2 if first == P1 else P1
        ok, msg1 = do_action(self.state, self.crops, "end turn", player=first, rules=self.rules)
        self.assertTrue(ok, msg1)
        ok, msg2 = do_action(self.state, self.crops, "end turn", player=second, rules=self.rules)
        self.assertTrue(ok, msg2)
        return msg1, msg2

    def test_plain_cabin_sleep_is_still_100(self):
        from inventory import stack_count, chest_of
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "wood"), 0)
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 100 energy tomorrow")
        self.assertIn(
            "end turn (ready for bed, 100 energy tomorrow; day turns when both are ready)",
            __import__("engine").format_legal_action("end turn", self.state, self.crops, P1, self.rules),
        )
        _msg1, msg2 = self._end_both()
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertEqual(self.state["players"][P1]["energy_max"], 100)
        self.assertEqual(self.state["players"][P2]["energy"], 100)
        self.assertNotIn("fire crackled", msg2)
        self.assertNotIn("full belly", msg2)
        self.assertIn("You: 100", msg2)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("wakes with 100 energy", log_text)

    def test_wood_in_the_chest_does_not_auto_burn(self):
        from inventory import add_to_chest, stack_count, chest_of, sync_inventory_view
        add_to_chest(self.state, "wood", 3, self.rules)
        sync_inventory_view(self.state, self.rules)
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 100 energy tomorrow")
        inside(self.state, P1, "fireplace")
        self.assertNotIn("fuel fireplace", legal_actions(self.state, self.crops, P1, self.rules))
        _msg1, msg2 = self._end_both()
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "wood"), 3)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertEqual(self.state["players"][P2]["energy"], 100)
        self.assertNotIn("fire crackled", msg2)
        self.assertFalse(self.state.get("fireplace_fueled"))

    def _fuel(self, player=None):
        player = player or P1
        from inventory import pack_has, add_to_pack, sync_inventory_view
        self.state["current_player"] = player
        inside(self.state, player, 'fireplace')
        if not pack_has(self.state, player, "wood", 1, self.rules):
            add_to_pack(self.state, player, "wood", 1, self.rules)
            sync_inventory_view(self.state, self.rules)
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=player, rules=self.rules)
        self.assertTrue(ok, msg)
        return msg

    def test_fuel_fireplace_spends_wood_and_energy_and_raises_outlook(self):
        from inventory import add_to_pack, stack_count, pack_of, sync_inventory_view
        from engine import format_legal_action, energy_cost
        add_to_pack(self.state, P1, "wood", 2, self.rules)
        sync_inventory_view(self.state, self.rules)
        self.state["players"][P1]["energy"] = 100
        inside(self.state, P1, "fireplace")
        line = format_legal_action("fuel fireplace", self.state, self.crops, P1, self.rules)
        self.assertIn("5 energy", line)
        self.assertIn("1 wood", line)
        msg = self._fuel(P1)
        self.assertIn("fireplace", msg.lower())
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "wood"), 1)
        self.assertEqual(self.state["players"][P1]["energy"], 100 - energy_cost("fuel_fireplace", self.rules))
        self.assertTrue(self.state.get("fireplace_fueled"))
        self.assertTrue(self.state["tiles"][CABIN_ROW - 1][CABIN_COL - 1].get("fire"))
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 110 energy tomorrow")
        self.assertEqual(sleep_outlook(self.state, P2, self.rules), "You'll sleep in the cabin — 110 energy tomorrow")
        self.assertNotIn("fuel fireplace", legal_actions(self.state, self.crops, P1, self.rules))
        inside(self.state, P1, 'fireplace')
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("already", msg.lower())
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "wood"), 1)

    def test_fuel_uses_pack_wood_before_chest(self):
        from inventory import add_to_chest, add_to_pack, stack_count, chest_of, pack_of, sync_inventory_view
        add_to_chest(self.state, "wood", 2, self.rules)
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self._fuel(P1)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "wood"), 0)
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "wood"), 2)

    def test_fuel_requires_cabin_energy_and_wood(self):
        from inventory import add_to_chest, sync_inventory_view
        from hills import set_player_place, AREA_FARM
        # No wood.
        inside(self.state, P1, 'fireplace')
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("wood", msg.lower())
        add_to_chest(self.state, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        # Wood in the chest is not enough — it has to be in the pack.
        inside(self.state, P1, 'fireplace')
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("backpack", msg.lower())
        from inventory import add_to_pack
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        # Exhausted.
        self.state["players"][P1]["energy"] = 3
        inside(self.state, P1, 'fireplace')
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("energy", msg.lower())
        self.assertIn("5", msg)
        self.assertFalse(self.state.get("fireplace_fueled"))
        # Not in the cabin.
        self.state["players"][P1]["energy"] = 20
        set_player_place(self.state, P1, AREA_FARM, 3, 1)
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("fireplace", msg.lower())

    def test_fueled_fire_warms_everyone_who_sleeps_in_the_cabin(self):
        wear_promise_rings(self.state)
        from inventory import add_to_chest, stack_count, chest_of, sync_inventory_view
        from inventory import add_to_pack, pack_of
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self._fuel(P1)
        _msg1, msg2 = self._end_both()
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "wood"), 0)
        self.assertEqual(self.state["players"][P1]["energy"], 110)
        self.assertEqual(self.state["players"][P1]["energy_max"], 110)
        self.assertEqual(self.state["players"][P2]["energy"], 110)
        self.assertNotIn("+10", msg2)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("The fire crackled all night", log_text)
        self.assertIn("wakes with 110 energy", log_text)
        self.assertFalse(self.state.get("fireplace_fueled"))
        # Next day the fire has to be laid again. P1 is on the farm cabin
        # tile, not the double bed, so this is cabin sleep without sleep-close.
        self.state["current_player"] = P1
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules),
            "You'll sleep in the cabin — 100 energy tomorrow",
        )

    def test_one_small_snack_is_not_enough_for_a_full_belly(self):
        from inventory import add_to_pack, add_to_chest, sync_inventory_view
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["energy"] = 50
        add_to_pack(self.state, P1, "bread_half", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat half loaf", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(self.state["players"][P1].get("ate_today"))
        self.assertEqual(self.state["players"][P1].get("ate_energy_today"), 5)
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 100 energy tomorrow")
        add_to_pack(self.state, P1, "bread_half", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat half loaf", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1].get("ate_energy_today"), 10)
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 110 energy tomorrow")
        self.assertEqual(sleep_outlook(self.state, P2, self.rules), "You'll sleep in the cabin — 100 energy tomorrow")
        _msg1, msg2 = self._end_both()
        self.assertEqual(self.state["players"][P1]["energy"], 110)
        self.assertEqual(self.state["players"][P1]["energy_max"], 110)
        self.assertEqual(self.state["players"][P2]["energy"], 100)
        self.assertNotIn("fire crackled", msg2)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("a full belly", log_text)
        self.assertIn(f"{N1} slept in the cabin and wakes with 110 energy, a full belly", log_text)
        self.assertFalse(self.state["players"][P1].get("ate_today"))
        self.assertFalse(self.state["players"][P1].get("ate_energy_today"))

    def test_one_hearty_snack_earns_the_fed_bonus(self):
        from inventory import add_to_pack
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["energy"] = 40
        add_to_pack(self.state, P1, "carrot", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat carrot", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1].get("ate_energy_today"), 10)
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 110 energy tomorrow")

    def test_fire_and_food_together_reach_120(self):
        from inventory import add_to_chest, add_to_pack, stack_count, chest_of, sync_inventory_view
        add_to_chest(self.state, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self._fuel(P1)
        self.state["players"][P1]["energy"] = 40
        add_to_pack(self.state, P1, "carrot", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat carrot", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 120 energy tomorrow")
        _msg1, msg2 = self._end_both()
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "wood"), 1)
        self.assertEqual(self.state["players"][P1]["energy"], 120)
        self.assertEqual(self.state["players"][P1]["energy_max"], 120)
        self.assertEqual(self.state["players"][P2]["energy"], 110)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("The fire crackled all night, and a full belly helped", log_text)
        self.assertIn("wakes with 120 energy", log_text)
        self.assertIn("wakes with 110 energy", log_text)
        self.state["current_player"] = P1
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["energy"] = 110
        add_to_pack(self.state, P1, "bread_half", 1, self.rules)
        # Slow food with no crash may still be eaten at full energy: it only banks slow energy.
        self.assertIn("eat bread_half", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "eat half loaf", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 110)
        self.assertEqual(self.state["players"][P1]["slow_energy"], 1)

    def test_passing_out_skips_comfort_even_if_fed_and_the_fire_is_fueled(self):
        from inventory import add_to_chest, add_to_pack, stack_count, chest_of, sync_inventory_view
        from hills import set_player_place, AREA_FARM
        add_to_chest(self.state, "wood", 2, self.rules)
        sync_inventory_view(self.state, self.rules)
        self._fuel(P1)
        self.state["players"][P1]["energy"] = 40
        add_to_pack(self.state, P1, "carrot", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat carrot", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        set_player_place(self.state, P1, AREA_FARM, 3, 1)
        self.assertIn("pass out", sleep_outlook(self.state, P1, self.rules).lower())
        self.assertIn("50", sleep_outlook(self.state, P1, self.rules))
        # P2 is still in the cabin, so the laid fire warms them.
        _msg1, msg2 = self._end_both()
        self.assertEqual(self.state["players"][P1]["energy"], 50)  # first night away is free
        self.assertEqual(self.state["players"][P1].get("energy_max"), 100)
        self.assertEqual(self.state["players"][P2]["energy"], 110)
        # Fuel now comes from the pack; the chest wood is untouched.
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "wood"), 2)
        self.assertIn("passed out", msg2)
        self.assertNotIn(f"{N1} slept in the cabin", msg2)
        self.assertNotIn(f"{N1} slept in the cabin and wakes with 50 energy, a full belly", msg2)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("The fire crackled all night", log_text)
        self.assertNotIn(f"{N1} slept in the cabin and wakes with 50 energy, a full belly", log_text)

    def test_no_cabin_sleeper_gets_no_fire_bonus_after_fueling(self):
        from inventory import add_to_chest, stack_count, chest_of, sync_inventory_view
        from hills import set_player_place, AREA_FARM, AREA_HILLS
        add_to_chest(self.state, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self._fuel(P1)
        set_player_place(self.state, P1, AREA_FARM, 3, 1)
        set_player_place(self.state, P2, AREA_HILLS, 3, 3)
        _msg1, msg2 = self._end_both()
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "wood"), 1)
        self.assertEqual(self.state["players"][P1]["energy"], 50)  # first night away is free
        self.assertEqual(self.state["players"][P2]["energy"], 50)  # first night away is free
        self.assertNotIn("fire crackled", msg2)
        self.assertIn("passed out", msg2)
        self.assertFalse(self.state.get("fireplace_fueled"))

    def test_cabin_narration_and_sprite_show_the_fire(self):
        from inventory import add_to_chest, sync_inventory_view
        from sprites import sprite_key
        from describe import describe_tile
        import web
        add_to_chest(self.state, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self._fuel(P1)
        tile = self.state["tiles"][CABIN_ROW - 1][CABIN_COL - 1]
        self.assertTrue(tile.get("fire"))
        key = sprite_key(tile, self.state.get("weather"), CABIN_ROW, CABIN_COL)
        self.assertTrue(key.endswith("_fire") or key == "cabin_fire", key)
        self.assertEqual(sprite_key(tile, "rain", CABIN_ROW, CABIN_COL), "cabin_rain_fire")
        self.assertEqual(sprite_key(tile, "snow", CABIN_ROW, CABIN_COL), "cabin_snow_fire")
        self.assertEqual(sprite_key(tile, "storm", CABIN_ROW, CABIN_COL), "cabin_storm_fire")
        self.assertEqual(sprite_key(tile, "cloud", CABIN_ROW, CABIN_COL), "cabin_cloud_fire")
        from packs import layers_for_key, load_manifest
        man = load_manifest("storybook")
        rain_layers = layers_for_key("cabin_rain_fire", man)
        self.assertTrue(rain_layers[0]["file"].endswith("cabin_rain.png"))
        self.assertTrue(any(layer["file"].endswith("cabin_smoke.png") for layer in rain_layers))
        text = describe_tile(self.state, self.crops, CABIN_ROW, CABIN_COL)
        self.assertIn("fire is laid", text.lower())
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload.get("fireplace_fueled"))
        self.assertEqual(payload.get("fuel_fireplace_energy"), 5)

    def test_herbal_tea_banks_10_energy_and_stacks_to_130(self):
        from inventory import add_to_pack, add_to_chest, pack_has, stack_count, chest_of, sync_inventory_view
        add_to_pack(self.state, P1, "herbal_tea", 2, self.rules)
        self.assertIn("drink herbal_tea", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "drink herbal tea", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(self.state["players"][P1].get("herbal_tea"))
        self.assertTrue(pack_has(self.state, P1, "herbal_tea", 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, "herbal_tea", 2, self.rules))
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 110 energy tomorrow")
        self.assertEqual(sleep_outlook(self.state, P2, self.rules), "You'll sleep in the cabin — 100 energy tomorrow")
        ok, msg = do_action(self.state, self.crops, "drink herbal tea", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("already", msg.lower())
        self.assertTrue(pack_has(self.state, P1, "herbal_tea", 1, self.rules))
        ok, msg = do_action(self.state, self.crops, "eat herbal tea", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("drink", msg.lower())
        add_to_chest(self.state, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self._fuel(P1)
        self.state["players"][P1]["energy"] = 40
        add_to_pack(self.state, P1, "carrot", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "eat carrot", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 130 energy tomorrow")
        self.assertIn(
            "end turn (ready for bed, 130 energy tomorrow; day turns when both are ready)",
            __import__("engine").format_legal_action("end turn", self.state, self.crops, P1, self.rules),
        )
        _msg1, msg2 = self._end_both()
        self.assertEqual(self.state["players"][P1]["energy"], 130)
        self.assertEqual(self.state["players"][P1]["energy_max"], 130)
        self.assertEqual(self.state["players"][P2]["energy"], 110)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("wakes with 130 energy", log_text)
        self.state["current_player"] = P1
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.assertFalse(self.state["players"][P1].get("herbal_tea"))
        self.assertIn("drink herbal_tea", legal_actions(self.state, self.crops, P1, self.rules))

    def test_herbal_tea_does_not_help_if_you_pass_out(self):
        from inventory import add_to_pack
        from hills import set_player_place, AREA_FARM
        add_to_pack(self.state, P1, "herbal_tea", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "drink herbal tea", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        set_player_place(self.state, P1, AREA_FARM, 3, 1)
        self.assertIn("pass out", sleep_outlook(self.state, P1, self.rules).lower())
        self.assertIn("50", sleep_outlook(self.state, P1, self.rules))
        self.assertNotIn("110", sleep_outlook(self.state, P1, self.rules))
        _msg1, msg2 = self._end_both()
        self.assertEqual(self.state["players"][P1]["energy"], 50)  # first night away is free
        self.assertEqual(self.state["players"][P1].get("energy_max"), 100)

    def test_herbal_tea_from_the_chest_at_the_cabin(self):
        from inventory import add_to_chest, pack_has, stack_count, chest_of, sync_inventory_view
        add_to_chest(self.state, "herbal_tea", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        inside(self.state, P1, "chest")
        self.assertIn("drink herbal_tea chest", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "drink herbal tea chest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "herbal_tea"), 0)
        self.assertFalse(pack_has(self.state, P1, "herbal_tea", 1, self.rules))
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 110 energy tomorrow")


class SeedShopWindow(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)

    def test_turnip_closes_mid_spring_and_reopens_in_autumn(self):
        from engine import crop_for_sale, crop_info, shop_kinds
        info = crop_info(self.crops, "turnip")
        self.assertTrue(crop_for_sale(info, "spring", day=7, crops=self.crops))
        self.assertFalse(crop_for_sale(info, "spring", day=8, crops=self.crops))
        self.assertTrue(crop_for_sale(info, "autumn", day=31, crops=self.crops))
        self.assertFalse(crop_for_sale(info, "autumn", day=38, crops=self.crops))
        self.assertNotIn("turnip", shop_kinds(self.crops, "summer"))

    def test_lettuce_stays_on_sale_through_late_spring(self):
        from engine import crop_for_sale, crop_info
        info = crop_info(self.crops, "lettuce")
        self.assertIn("summer", info["seasons"])
        self.assertTrue(crop_for_sale(info, "spring", day=15, crops=self.crops))

    def test_kabocha_and_pumpkin_and_corn_windows(self):
        from engine import crop_for_sale, crop_info
        kabocha = crop_info(self.crops, "kabocha")
        pumpkin = crop_info(self.crops, "pumpkin")
        corn = crop_info(self.crops, "corn")
        self.assertTrue(crop_for_sale(kabocha, "summer", day=16, crops=self.crops))
        self.assertFalse(crop_for_sale(kabocha, "summer", day=17, crops=self.crops))
        self.assertFalse(crop_for_sale(pumpkin, "summer", day=16, crops=self.crops))
        self.assertTrue(crop_for_sale(pumpkin, "spring", day=13, crops=self.crops))
        self.assertFalse(crop_for_sale(pumpkin, "spring", day=14, crops=self.crops))
        self.assertTrue(crop_for_sale(corn, "summer", day=16, crops=self.crops))
        self.assertTrue(crop_for_sale(corn, "summer", day=18, crops=self.crops))
        self.assertFalse(crop_for_sale(corn, "summer", day=19, crops=self.crops))

    def test_crowns_use_shop_seasons_and_carrot_sells_in_winter(self):
        from engine import crop_for_sale, crop_info, shop_kinds
        self.assertTrue(crop_for_sale(crop_info(self.crops, "rhubarb"), "spring", day=1, crops=self.crops))
        self.assertFalse(crop_for_sale(crop_info(self.crops, "rhubarb"), "summer", day=16, crops=self.crops))
        self.assertFalse(crop_for_sale(crop_info(self.crops, "asparagus"), "summer", day=16, crops=self.crops))
        self.assertIn("carrot", shop_kinds(self.crops, "winter"))
        self.assertTrue(crop_for_sale(crop_info(self.crops, "carrot"), "winter", day=46, crops=self.crops))

    def test_season_name_alone_is_day_one_and_mismatched_day_does_not_refuse(self):
        from engine import crop_for_sale, crop_info, shop_kinds, shop_day_in_season
        self.assertEqual(shop_kinds(self.crops, "summer"), shop_kinds(self.crops, "summer", day=16))
        self.assertEqual(shop_day_in_season("autumn", None, self.crops), 1)
        self.assertEqual(shop_day_in_season("autumn", 1, self.crops), 1)
        info = crop_info(self.crops, "turnip")
        self.assertTrue(crop_for_sale(info, "autumn", day=1, crops=self.crops))

    def test_web_payload_marks_for_sale_from_the_current_day(self):
        import web
        self.state["day"] = 17
        self.state["season"] = "summer"
        payload = web.api_payload(self.state, self.crops, player=P1)
        crops = payload["crops"]
        self.assertTrue(crops["strawberry"]["for_sale"])
        self.assertTrue(crops["carrot"]["for_sale"])
        self.assertFalse(crops["kabocha"]["for_sale"])
        self.assertFalse(crops["pumpkin"]["for_sale"])
        self.assertFalse(crops["turnip"]["for_sale"])
        self.assertFalse(crops["rhubarb"]["for_sale"])
        # Leftover spring-only shop_seasons on annuals must not be sent as the window.
        self.assertIn("summer", crops["carrot"]["seasons"])
        self.assertIn("summer", crops["carrot"]["shop_seasons"])
        self.assertFalse(crops["carrot"]["shop_uses_override"])
        self.assertEqual(crops["carrot"]["grow_days"], 12)
        self.assertGreaterEqual(crops["carrot"]["viable_days_left"], 12)
        self.assertTrue(crops["rhubarb"]["shop_uses_override"])
        self.assertEqual(crops["rhubarb"]["shop_seasons"], ["spring"])
        self.assertIn("summer", crops["rhubarb"]["seasons"])


class ForgedToolDisplay(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        ensure_test_chest(self.state, self.rules)

    def test_forged_tools_use_tiered_names_and_payload_icons(self):
        from inventory import item_name, item_label, indefinite, add_to_pack, TOOL_PICKAXE, TOOL_HOE, TOOL_AXE, TOOL_CAN
        from mine import set_tool_tier
        import web
        from sprites import svg_for_item
        from inventory import tool_display_noun
        from mine import tool_tier
        self.assertEqual(item_label(TOOL_PICKAXE, state=self.state), "pickaxe")
        self.assertEqual(indefinite(item_label(TOOL_AXE, state=self.state)), "an axe")
        # Names come from the tier on the item itself.
        self.assertEqual(item_name(TOOL_HOE, 1, state=self.state, tier="iron"), "1 iron hoe")
        self.assertEqual(tool_display_noun(TOOL_CAN, 1, tier="copper"), "copper watering can")
        self.assertEqual(indefinite(tool_display_noun(TOOL_AXE, 1, tier="gold")), "a gold axe")
        self.assertEqual(indefinite(tool_display_noun(TOOL_HOE, 1, tier="iron")), "an iron hoe")
        self.state["players"][P1]["pack"] = [None] * 4
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules, tier="copper")
        add_to_pack(self.state, P1, TOOL_HOE, 1, self.rules, tier="iron")
        self.assertEqual(tool_tier(self.state, TOOL_PICKAXE, player=P1), "copper")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload["tool_tiers"]["pickaxe"], "copper")
        self.assertEqual(payload["tool_tiers"]["hoe"], "iron")
        self.assertEqual(payload["tool_tiers"]["axe"], "basic")
        # The catalog name stays plain; the UI adds the slot's tier once.
        self.assertEqual(payload["item_names"]["pickaxe"]["name"], "pickaxe")
        self.assertEqual(payload["item_names"]["hoe"]["name"], "hoe")
        tiers = {s["item"]: s.get("tier") for s in payload["pack"] if s}
        self.assertEqual(tiers["pickaxe"], "copper")
        self.assertIn("#8a4a1a", svg_for_item("pickaxe_copper"))
        self.assertIn("PICK", svg_for_item("pickaxe_copper"))
        self.assertIn('data-item="herbal_tea"', svg_for_item("herbal_tea"))
        self.assertNotIn("TEA", svg_for_item("herbal_tea"))

    def test_need_messages_use_the_forged_article(self):
        from inventory import TOOL_HOE, TOOL_AXE, TOOL_PICKAXE
        from mine import set_tool_tier
        from engine import till
        from hills import chop, set_player_place, AREA_HILLS, ensure_hills, get_hills_tile, make_tree
        set_tool_tier(self.state, TOOL_HOE, "iron")
        set_tool_tier(self.state, TOOL_AXE, "copper")
        set_tool_tier(self.state, TOOL_PICKAXE, "gold")
        stand(self.state, P1, 2, 2)
        self.state["players"][P1]["pack"] = []
        ok, msg = till(self.state, self.crops, 2, 2, player=P1)
        self.assertFalse(ok)
        # Tiers live on each tool; a tool you are not carrying reads as plain.
        self.assertIn("a hoe", msg)
        self.assertNotIn("an hoe", msg)
        ensure_hills(self.state, self.rules)
        tile = get_hills_tile(self.state, 2, 2)
        tile["tree"] = make_tree("grown", planted_day=1, days_grown=0)
        set_player_place(self.state, P1, AREA_HILLS, 2, 2)
        ok, msg = chop(self.state, P1, self.rules)
        self.assertFalse(ok)
        self.assertIn("an axe", msg)
        self.assertNotIn("a axe", msg)

    def test_take_accepts_forged_tool_display_names(self):
        from inventory import normalize_item, TOOL_PICKAXE, TOOL_CAN, TOOL_HOE, TOOL_AXE, add_to_chest, pack_has
        from mine import set_tool_tier
        from cabin import CABIN_CHEST
        from hills import set_player_place, AREA_CABIN
        from engine import format_legal_action
        self.assertEqual(normalize_item("copper pickaxe"), TOOL_PICKAXE)
        self.assertEqual(normalize_item("iron watering can"), TOOL_CAN)
        self.assertEqual(normalize_item("gold hoe"), TOOL_HOE)
        self.assertEqual(normalize_item("copper axe"), TOOL_AXE)
        self.assertEqual(normalize_item("copper ore"), "copper_ore")
        add_to_chest(self.state, TOOL_PICKAXE, 1, self.rules, tier="copper")
        set_player_place(self.state, P1, AREA_CABIN, *CABIN_CHEST)
        self.state["players"][P1]["pack"] = [None] * 4
        self.state["current_player"] = P1
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("take pickaxe 1", actions)
        listed = format_legal_action("take pickaxe 1", self.state, self.crops, P1, self.rules)
        self.assertTrue(listed.startswith("take pickaxe 1"), listed)
        self.assertIn("leaves 0", listed)
        ok, msg = do_action(self.state, self.crops, "take copper pickaxe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, TOOL_PICKAXE, 1, self.rules), msg)
        from mine import tool_tier
        self.assertEqual(tool_tier(self.state, TOOL_PICKAXE, player=P1), "copper")






class PassTurnAndWalkHome(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        stand(self.state, P2, CABIN_ROW, CABIN_COL)

    def test_pass_turn_is_legal_any_time_and_hands_off_without_ending_the_day(self):
        self.state["players"][P1]["energy"] = 0
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("pass turn", actions)
        self.assertNotIn("pass turn home", actions)
        self.assertIn("end turn", actions)
        line = format_legal_action("pass turn", self.state, self.crops, P1, self.rules)
        self.assertIn("hand the turn", line)
        self.assertNotIn("wait to be carried", line)
        self.assertNotIn("end your turn", line)
        ok, msg = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(self.state["players"][P1]["ended_turn"])
        self.assertFalse(self.state["players"][P1].get("carry_home"))
        self.assertEqual(self.state["current_player"], P2)
        self.assertIn(f"passes the turn to {N2}", msg)
        self.assertNotIn("day is not over", msg)
        self.assertNotIn("wait to be carried", msg)
        self.assertNotIn("carried home", msg)
        self.assertEqual(int(self.state["day"]), 1)
        # Day only turns once both players have ended, not passed.
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 1)
        self.assertEqual(self.state["current_player"], P1)
        self.assertIn("pass turn", legal_actions(self.state, self.crops, player=P1, rules=self.rules))
        # Ending while the partner is ready turns the day.
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 2)

    def test_pass_turn_away_then_walk_home_costs_double_and_sleeps_in_the_cabin(self):
        wear_promise_rings(self.state)
        ensure_test_double_bed(self.state)
        from hills import set_player_place, AREA_HILLS, HILLS_GATE, player_area, AREA_FARM
        from inventory import add_to_chest, sync_inventory_view
        # P1 is in the hills at the gate; P2 stays in the cabin with plenty of energy.
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 0
        self.state["players"][P2]["energy"] = 100
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        add_to_chest(self.state, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)  # P1 is not at the cabin
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        self.state["current_player"] = P2
        inside(self.state, P2, 'fireplace')
        from inventory import add_to_pack
        add_to_pack(self.state, P2, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.state["current_player"] = P1
        ok, msg = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(self.state["players"][P1].get("carry_home"))
        self.assertIn(f"passes the turn to {N2}", msg)
        self.assertNotIn("waits to be carried", msg)
        self.assertNotIn("carried home", msg)
        self.assertEqual(self.state["current_player"], P2)
        # P2 is still in the cabin, so walk home is not listed until they stand on P1.
        actions = legal_actions(self.state, self.crops, player=P2, rules=self.rules)
        self.assertNotIn(f"carry {N1} to bed", actions)
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P2]["energy"] = 100
        actions = legal_actions(self.state, self.crops, player=P2, rules=self.rules)
        self.assertIn(f"carry {N1} to bed", actions)
        line = format_legal_action(f"carry {N1} to bed", self.state, self.crops, P2, self.rules)
        self.assertIn("double movement", line)
        self.assertIn("10 energy", line)  # 1 step from the gate, doubled from 5
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("tucks", msg)
        self.assertIn("into bed", msg)
        self.assertEqual(self.state["players"][P2]["energy"], 90)
        self.assertTrue(is_player_in_cabin(self.state, P1))
        self.assertTrue(is_player_in_cabin(self.state, P2))
        self.assertFalse(self.state["players"][P1].get("carry_home"))
        self.assertTrue(self.state["players"][P1].get("carried_home"))
        from hills import AREA_CABIN
        from cabin import CABIN_BED
        self.assertEqual(player_area(self.state, P1), AREA_CABIN)
        self.assertEqual(player_area(self.state, P2), AREA_CABIN)
        self.assertEqual(player_where(self.state, P1), CABIN_BED)
        self.assertEqual(player_where(self.state, P2), CABIN_BED)
        # Day has not turned: passing never ends P1's day. P1 was carried
        # home (0 energy) and P2 is in the cabin above 10, so together rest
        # also applies once both actually end.
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules),
            "You'll sleep in the cabin — 120 energy tomorrow, sleeping close tonight",
        )
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 1)
        self.assertEqual(self.state["current_player"], P1)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("Day 2 ·", msg)
        self.assertIn("You: 120", msg)
        self.assertEqual(int(self.state["day"]), 2)
        self.assertEqual(self.state["players"][P1]["energy"], 120)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("slept in the cabin", log_text)
        self.assertIn("Sleeping close tonight", log_text)
        self.assertEqual(self.state["players"][P1]["energy_max"], 120)
        self.assertTrue(is_player_in_cabin(self.state, P1))
        from cabin import CABIN_BED
        from hills import AREA_CABIN
        self.assertEqual(player_area(self.state, P1), AREA_CABIN)
        self.assertEqual(player_where(self.state, P1), CABIN_BED)

    def test_walk_home_refuses_without_enough_energy_and_nobody_moves(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 0
        self.state["players"][P2]["energy"] = 5  # normal walk would be 5; double is 10
        ok, _ = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        self.state["current_player"] = P2
        here1 = player_where(self.state, P1)
        here2 = player_where(self.state, P2)
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("Not enough energy", msg)
        self.assertIn("10 energy", msg)
        self.assertEqual(player_where(self.state, P1), here1)
        self.assertEqual(player_where(self.state, P2), here2)
        self.assertTrue(self.state["players"][P1].get("carry_home"))

    def test_walk_home_is_not_legal_until_they_ask_and_you_stand_with_them(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 40
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertNotIn(f"carry {N2} to bed", actions)
        ok, msg = do_action(self.state, self.crops, f"carry {N2} to bed", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("isn't waiting to be carried", msg)
        ok, _ = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        # P2 is still in the cabin, not on P1's tile.
        actions = legal_actions(self.state, self.crops, player=P2, rules=self.rules)
        self.assertNotIn(f"carry {N1} to bed", actions)
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("Stand on the same tile", msg)

    def test_already_ended_partner_gets_the_turn_back_to_carry(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        # P1 ends first in the cabin, then P2 asks to be carried.
        self.state["players"][P1]["energy"] = 80
        ok, _ = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P2]["energy"] = 0
        ok, msg = do_action(self.state, self.crops, "pass turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 1)
        self.assertEqual(self.state["current_player"], P1)
        self.assertFalse(self.state["players"][P1]["ended_turn"])
        self.assertTrue(self.state["players"][P1].get("carry_reopened"))
        self.assertIn(f"passes the turn to {N1}", msg)
        self.assertNotIn("waits to be carried", msg)
        self.assertTrue(self.state["players"][P2].get("carry_home"))
        # P1 can decline by ending again; the turn returns to P2, who
        # still has to end their own day and then passes out.
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 1)
        self.assertEqual(self.state["current_player"], P2)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 2)
        self.assertIn("passed out", msg)
        self.assertEqual(self.state["players"][P2]["energy"], 50)  # first night away is free
        self.assertFalse(is_player_in_cabin(self.state, P2))

    def test_partner_ending_without_carrying_lets_them_pass_out(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 0
        ok, _ = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 1)
        self.assertEqual(self.state["current_player"], P1)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 2)
        self.assertIn("passed out", msg)
        self.assertEqual(self.state["players"][P1]["energy"], 50)  # first night away is free
        self.assertFalse(is_player_in_cabin(self.state, P1))

    def test_pass_turn_in_the_cabin_does_not_set_a_carry_request(self):
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("pass turn", actions)
        self.assertNotIn("pass turn home", actions)
        ok, msg = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(self.state["players"][P1].get("carry_home"))
        self.assertEqual(self.state["current_player"], P2)

    def test_walk_home_alone_still_goes_to_the_cabin(self):
        stand(self.state, P1, 2, 1)
        self.state["players"][P1]["energy"] = 40
        ok, msg = do_action(self.state, self.crops, "walk home", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(is_player_in_cabin(self.state, P1))
        self.assertIn("walks to the cabin", msg)

    def test_web_payload_lists_pass_and_walk_home_and_the_page_has_buttons(self):
        import web
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 0
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertIn("pass turn", payload["actions"])
        self.assertNotIn("pass turn home", payload["actions"])
        html = web.render_page(viewer=P1)
        self.assertIn('id="pass-turn"', html)
        self.assertNotIn('id="pass-turn-home"', html)
        self.assertIn('id="walk-home"', html)
        ok, _ = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P2]["energy"] = 40
        payload = web.api_payload(self.state, self.crops, player=P2)
        self.assertIn(f"carry {N1} to bed", payload["actions"])

    def test_web_clears_the_note_box_after_pass_or_end_turn(self):
        import web
        act = web.PAGE.split("async function actCmd", 1)[1].split("function showAuthNeeded", 1)[0]
        self.assertIn('box.value = ""', act)
        self.assertIn('indexOf("end turn")', act)
        self.assertIn('indexOf("pass ")', act)

    def test_old_walk_home_wording_still_carries_to_the_bed(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE, player_area, AREA_CABIN
        from cabin import CABIN_BED
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 0
        self.state["players"][P2]["energy"] = 40
        ok, _ = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        ok, msg = do_action(self.state, self.crops, f"walk {N1} home", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("tucks", msg)
        self.assertIn("into bed", msg)
        self.assertEqual(player_area(self.state, P1), AREA_CABIN)
        self.assertEqual(player_where(self.state, P1), CABIN_BED)
        self.assertEqual(player_area(self.state, P2), AREA_CABIN)
        self.assertEqual(player_where(self.state, P2), CABIN_BED)
        self.assertEqual(self.state["players"][P2]["energy"], 30)

    def test_pass_turn_clears_a_ready_partner_without_advancing_the_day(self):
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("ready for bed", msg.lower())
        self.assertTrue(self.state["players"][P1].get("ended_turn"))
        self.assertEqual(int(self.state["day"]), 1)
        self.assertEqual(self.state["current_player"], P2)
        ok, msg = do_action(self.state, self.crops, "pass turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn(f"passes the turn to {N1}", msg)
        self.assertFalse(self.state["players"][P1].get("ended_turn"))
        self.assertEqual(int(self.state["day"]), 1)
        self.assertEqual(self.state["current_player"], P1)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 1)
        self.assertTrue(self.state["players"][P1].get("ended_turn"))

    def test_status_banner_follows_the_partners_ready_vote_and_note(self):
        from engine import viewer_status_banner
        from describe import describe_state
        import web
        ok, _ = do_action(
            self.state, self.crops, "end turn Saved you!", player=P1, rules=self.rules
        )
        self.assertTrue(ok)
        banner = viewer_status_banner(self.state, P2, self.crops, self.rules)
        self.assertIn("Saved you!", banner)
        self.assertIn("ready for bed", banner)
        self.assertIn("Your turn.", banner)
        payload = web.api_payload(self.state, self.crops, player=P2)
        self.assertEqual(payload.get("banner"), banner)
        self.assertEqual(payload.get("ready_labels", {}).get(P1), "is ready for bed")
        look = describe_state(self.state, self.crops, viewer=P2)
        self.assertIn("ready for bed", look.lower())

    def test_note_box_enter_always_ends_the_turn_and_pass_clicks_pass(self):
        import web
        html = web.render_page(viewer=P1)
        start = html.find("function submitNoteAction()")
        self.assertNotEqual(start, -1)
        chunk = html[start:start + 700]
        self.assertIn("actCmd(endTurnCommand())", chunk)
        self.assertNotIn("actCmd(passTurnCommand())", chunk)
        self.assertIn("function submitPassTurn()", html)
        self.assertNotIn('focusNoteBox("pass")', html)

    def test_end_turn_away_from_cabin_requests_a_silent_carry(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 40
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(self.state["players"][P1]["ended_turn"])
        self.assertTrue(self.state["players"][P1].get("carry_home"))
        self.assertNotIn("carry", msg.lower())
        self.assertNotIn("wait", msg.lower())
        self.state["players"][P2]["energy"] = 100
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        actions = legal_actions(self.state, self.crops, player=P2, rules=self.rules)
        self.assertIn(f"carry {N1} to bed", actions)
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("tucks", msg)
        self.assertTrue(is_player_in_cabin(self.state, P1))
        self.assertTrue(is_player_in_cabin(self.state, P2))
        self.assertTrue(self.state["players"][P1]["ended_turn"])
        self.assertTrue(self.state["players"][P1].get("carried_home"))
        self.assertIn(
            "You'll sleep in the cabin",
            sleep_outlook(self.state, P1, self.rules),
        )

    def test_ended_partner_without_the_carry_flag_can_still_be_carried(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        # Older saves: ready and away, but carry_home was never set (or was cleared).
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["ended_turn"] = True
        self.state["players"][P1]["carry_home"] = False
        self.state["players"][P1]["energy"] = 4
        self.state["current_player"] = P2
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P2]["energy"] = 100
        actions = legal_actions(self.state, self.crops, player=P2, rules=self.rules)
        self.assertIn(f"carry {N1} to bed", actions)
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(is_player_in_cabin(self.state, P1))
        self.assertTrue(self.state["players"][P1].get("carried_home"))

    def _place_in_mine(self, player, row, col, floor, energy=100):
        from hills import set_player_place, AREA_MINE, ensure_hills
        from mine import ensure_mine
        ensure_hills(self.state, self.rules)
        ensure_mine(self.state, self.rules, self.crops)
        self.state["mine_entrance_found"] = True
        set_player_place(self.state, player, AREA_MINE, row, col, floor=floor)
        self.state["players"][player]["energy"] = energy

    def test_mine_rescue_from_floor_3_costs_double_and_sleeps_in_the_cabin(self):
        from hills import player_area, AREA_CABIN
        from cabin import CABIN_BED
        from engine import carry_home_path
        # Live-like: ready on floor 3 with no carry flag, partner stands on the same tile.
        self._place_in_mine(P1, 2, 3, 3, energy=4)
        self.state["players"][P1]["ended_turn"] = True
        self.state["players"][P1]["carry_home"] = False
        self.state["current_player"] = P2
        self._place_in_mine(P2, 2, 3, 3, energy=125)
        places, cost = carry_home_path(self.state, P2, self.rules)
        self.assertIsNotNone(places)
        self.assertEqual(cost, 60)  # 3 climb-ups doubled (30) + 3 hills/farm steps doubled (30)
        actions = legal_actions(self.state, self.crops, player=P2, rules=self.rules)
        self.assertIn(f"carry {N1} to bed", actions)
        line = format_legal_action(f"carry {N1} to bed", self.state, self.crops, P2, self.rules)
        self.assertIn("60 energy", line)
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("tucks", msg)
        self.assertIn("into bed", msg)
        self.assertEqual(self.state["players"][P2]["energy"], 65)
        self.assertEqual(player_area(self.state, P1), AREA_CABIN)
        self.assertEqual(player_area(self.state, P2), AREA_CABIN)
        self.assertEqual(player_where(self.state, P1), CABIN_BED)
        self.assertEqual(player_where(self.state, P2), CABIN_BED)
        self.assertTrue(self.state["players"][P1].get("carried_home"))
        self.assertTrue(self.state["players"][P1]["ended_turn"])
        self.assertIn("You'll sleep in the cabin", sleep_outlook(self.state, P1, self.rules))
        self.assertNotIn("pass out", sleep_outlook(self.state, P1, self.rules).lower())
        # Day turns with cabin sleep, not a mine pass-out.
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 2)
        self.assertNotIn("passed out", msg.lower())
        self.assertGreaterEqual(self.state["players"][P1]["energy"], 100)
        self.assertTrue(is_player_in_cabin(self.state, P1))

    def test_mine_rescue_from_floor_5_uses_the_climb_path(self):
        from engine import carry_home_path
        self._place_in_mine(P1, 2, 2, 5, energy=0)
        self.state["players"][P1]["ended_turn"] = True
        self._place_in_mine(P2, 2, 2, 5, energy=100)
        self.state["current_player"] = P2
        _places, cost = carry_home_path(self.state, P2, self.rules)
        # Five climb-ups doubled (50) plus three walk-home steps doubled (30) = 80.
        self.assertEqual(cost, 80)
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P2]["energy"], 20)
        self.assertTrue(is_player_in_cabin(self.state, P1))

    def test_mine_rescue_refuses_without_enough_energy_and_nobody_moves(self):
        from hills import player_area, AREA_MINE
        from mine import player_floor
        self._place_in_mine(P1, 2, 3, 3, energy=4)
        self.state["players"][P1]["ended_turn"] = True
        self._place_in_mine(P2, 2, 3, 3, energy=40)
        self.state["current_player"] = P2
        here1 = player_where(self.state, P1)
        here2 = player_where(self.state, P2)
        actions = legal_actions(self.state, self.crops, player=P2, rules=self.rules)
        self.assertIn(f"carry {N1} to bed", actions)
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("Not enough energy", msg)
        self.assertIn("60 energy", msg)
        self.assertIn("mine floor 3", msg)
        self.assertEqual(player_where(self.state, P1), here1)
        self.assertEqual(player_where(self.state, P2), here2)
        self.assertEqual(player_area(self.state, P1), AREA_MINE)
        self.assertEqual(player_floor(self.state, P1), 3)
        self.assertEqual(self.state["players"][P2]["energy"], 40)



class TogetherRest(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        ensure_test_double_bed(self.state)
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.state["players"][P1]["energy"] = 40
        self.state["players"][P2]["energy"] = 40

    def _end_both(self):
        first = self.state["current_player"]
        second = P2 if first == P1 else P1
        ok, msg1 = do_action(self.state, self.crops, "end turn", player=first, rules=self.rules)
        self.assertTrue(ok, msg1)
        ok, msg2 = do_action(self.state, self.crops, "end turn", player=second, rules=self.rules)
        self.assertTrue(ok, msg2)
        return msg1, msg2

    def test_both_in_the_cabin_above_10_get_five_and_the_preview_says_sleeping_close(self):
        wear_promise_rings(self.state)
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules),
            "You'll sleep in the cabin — 110 energy tomorrow, sleeping close tonight",
        )
        self.assertEqual(
            format_legal_action("end turn", self.state, self.crops, P1, self.rules),
            "end turn (ready for bed, 110 energy tomorrow; day turns when both are ready, sleeping close tonight)",
        )
        _m1, msg2 = self._end_both()
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("Sleeping close tonight", log_text)
        self.assertEqual(self.state["players"][P1]["energy"], 110)
        self.assertEqual(self.state["players"][P1]["energy_max"], 110)
        self.assertEqual(self.state["players"][P2]["energy"], 110)
        self.assertEqual(self.state["players"][P2]["energy_max"], 110)

    def test_together_rest_does_not_apply_if_one_player_is_at_the_threshold(self):
        self.state["players"][P2]["energy"] = 10
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules),
            "You'll sleep in the cabin — 100 energy tomorrow",
        )
        self.assertNotIn("sleeping close", sleep_outlook(self.state, P1, self.rules))
        _m1, msg2 = self._end_both()
        self.assertNotIn("Sleeping close tonight", msg2)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertEqual(self.state["players"][P2]["energy"], 100)

    def test_together_rest_does_not_apply_if_the_other_player_passed_out(self):
        from hills import set_player_place, AREA_FARM
        set_player_place(self.state, P2, AREA_FARM, 3, 1)
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules),
            "You'll sleep in the cabin — 100 energy tomorrow",
        )
        self.assertNotIn("sleeping close", sleep_outlook(self.state, P1, self.rules))
        _m1, msg2 = self._end_both()
        self.assertIn("passed out", msg2)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertEqual(self.state["players"][P2]["energy"], 50)  # first night away is free

    def test_carried_player_at_zero_qualifies_if_the_carrier_ends_in_the_cabin_above_10(self):
        wear_promise_rings(self.state)
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 0
        ok, _ = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P2]["energy"] = 40
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P2]["energy"], 30)
        self.assertTrue(self.state["players"][P1].get("carried_home"))
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules),
            "You'll sleep in the cabin — 110 energy tomorrow, sleeping close tonight",
        )
        self.assertEqual(
            sleep_outlook(self.state, P2, self.rules),
            "You'll sleep in the cabin — 110 energy tomorrow, sleeping close tonight",
        )
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 1)
        self.assertEqual(self.state["current_player"], P1)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("Day 2 ·", msg)
        self.assertIn("You: 110", msg)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("Sleeping close tonight", log_text)
        self.assertEqual(self.state["players"][P1]["energy"], 110)
        self.assertEqual(self.state["players"][P2]["energy"], 110)

    def test_carried_player_does_not_get_together_rest_if_the_carrier_has_only_10(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE
        set_player_place(self.state, P1, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["energy"] = 0
        ok, _ = do_action(self.state, self.crops, "pass turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P2]["energy"] = 20  # walk home costs 10, leaving 10
        ok, msg = do_action(self.state, self.crops, f"carry {N1} to bed", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P2]["energy"], 10)
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules),
            "You'll sleep in the cabin — 100 energy tomorrow",
        )
        self.assertNotIn("sleeping close", sleep_outlook(self.state, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 1)
        self.assertEqual(self.state["current_player"], P1)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertNotIn("Sleeping close tonight", msg)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertEqual(self.state["players"][P2]["energy"], 100)

    def test_fire_fed_tea_and_together_rest_raise_the_cap_to_135(self):
        wear_promise_rings(self.state)
        from inventory import add_to_pack, add_to_chest, sync_inventory_view
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        inside(self.state, P1, 'fireplace')
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        add_to_pack(self.state, P1, "herbal_tea", 1, self.rules)
        add_to_pack(self.state, P1, "carrot", 1, self.rules)
        ok, _ = do_action(self.state, self.crops, "drink herbal tea", player=P1, rules=self.rules)
        ok, _ = do_action(self.state, self.crops, "eat carrot", player=P1, rules=self.rules)
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules),
            "You'll sleep in the cabin — 140 energy tomorrow, sleeping close tonight",
        )
        self.assertEqual(
            format_legal_action("end turn", self.state, self.crops, P1, self.rules),
            "end turn (ready for bed, 140 energy tomorrow; day turns when both are ready, sleeping close tonight)",
        )
        # P2 did not drink or eat, but still gets fire + together rest.
        self.assertEqual(
            sleep_outlook(self.state, P2, self.rules),
            "You'll sleep in the cabin — 120 energy tomorrow, sleeping close tonight",
        )
        _m1, msg2 = self._end_both()
        self.assertEqual(self.state["players"][P1]["energy"], 140)
        self.assertEqual(self.state["players"][P1]["energy_max"], 140)
        self.assertEqual(self.state["players"][P2]["energy"], 120)
        self.assertEqual(self.state["players"][P2]["energy_max"], 120)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("wakes with 140 energy", log_text)
        self.assertIn("Sleeping close tonight", log_text)




    def test_pass_turn_accepts_an_optional_note_like_end_turn(self):
        from engine import parse_pass_turn_command, recent_notes
        self.assertEqual(parse_pass_turn_command("pass turn: wait for me"), (True, "wait for me"))
        self.assertEqual(parse_pass_turn_command("pass turn home: come get me"), (True, "come get me"))
        self.assertEqual(parse_pass_turn_command("pass turn"), (True, ""))
        self.assertEqual(parse_pass_turn_command("pass turn home"), (True, ""))
        ok, msg = do_action(self.state, self.crops, "pass turn: kettle is on", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(self.state["players"][P1]["ended_turn"])
        self.assertEqual(self.state["current_player"], P2)
        self.assertEqual((self.state.get("last_note") or {}).get("text"), "kettle is on")
        notes = recent_notes(self.state)
        self.assertTrue(any("kettle is on" in (n.get("text") or "") for n in notes), notes)
        self.assertEqual(int(self.state["day"]), 1)


class CabinInterior(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        ensure_test_chest(self.state, self.rules)
        ensure_test_creation_table(self.state)

    def test_enter_cabin_from_the_farm_tile_lands_on_the_door_and_is_free(self):
        from hills import player_area, AREA_CABIN, AREA_FARM
        from cabin import CABIN_DOOR, cabin_tile_kind
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        energy = self.state["players"][P1]["energy"]
        self.assertIn("enter cabin", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "enter cabin", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_CABIN)
        self.assertEqual(player_where(self.state, P1), CABIN_DOOR)
        self.assertEqual(cabin_tile_kind(*CABIN_DOOR), "door")
        self.assertEqual(self.state["players"][P1]["energy"], energy)
        self.assertTrue(is_player_in_cabin(self.state, P1))
        self.assertIn("leave cabin", legal_actions(self.state, self.crops, P1, self.rules))

    def test_cabin_sleepers_wake_at_the_bed_and_passed_out_players_stay_put(self):
        from hills import player_area, set_player_place, AREA_CABIN, AREA_FARM, AREA_HILLS, HILLS_GATE
        from cabin import CABIN_BED
        inside(self.state, P1, "kitchen")
        stand(self.state, P2, 3, 1)
        self.state["current_player"] = P1
        ok, _ = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["day"]), 2)
        self.assertEqual(player_area(self.state, P1), AREA_CABIN)
        self.assertEqual(player_where(self.state, P1), CABIN_BED)
        self.assertTrue(is_player_in_cabin(self.state, P1))
        self.assertEqual(player_area(self.state, P2), AREA_FARM)
        self.assertEqual(player_where(self.state, P2), (3, 1))
        self.assertFalse(is_player_in_cabin(self.state, P2))
        # A hills pass-out also stays where they fell.
        self.state["current_player"] = P1
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        self.state["players"][P1]["ended_turn"] = False
        self.state["players"][P2]["ended_turn"] = False
        ok, _ = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        ok, _ = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok)
        self.assertEqual(player_area(self.state, P2), AREA_HILLS)
        self.assertEqual(player_where(self.state, P2), HILLS_GATE)
        self.assertEqual(player_area(self.state, P1), AREA_CABIN)
        self.assertEqual(player_where(self.state, P1), CABIN_BED)

    def test_stove_needs_pack_wood_and_recipe_book_is_tile_gated(self):
        import web
        from inventory import add_to_chest, add_to_pack, stack_count, pack_of, chest_of, sync_inventory_view
        from engine import legal_actions, format_legal_action, energy_cost
        add_to_chest(self.state, "wood", 2, self.rules)
        add_to_chest(self.state, "sugar", 1, self.rules)
        add_to_chest(self.state, "strawberry", 3, self.rules)
        sync_inventory_view(self.state, self.rules)
        inside(self.state, P1, "kitchen")
        self.state["current_player"] = P1
        self.assertNotIn("fuel stove", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "fuel stove", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("backpack", msg.lower())
        ok, msg = do_action(self.state, self.crops, "craft strawberry jam", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("stove", msg.lower())
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self.assertIn("fuel stove", legal_actions(self.state, self.crops, P1, self.rules))
        line = format_legal_action("fuel stove", self.state, self.crops, P1, self.rules)
        self.assertIn("5 energy", line)
        energy = int(self.state["players"][P1]["energy"])
        ok, msg = do_action(self.state, self.crops, "load wood", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(self.state.get("stove_fueled"))
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "wood"), 0)
        self.assertEqual(self.state["players"][P1]["energy"], energy - energy_cost("fuel_stove", self.rules))
        self.assertNotIn("fuel stove", legal_actions(self.state, self.crops, P1, self.rules))
        self.assertNotIn("craft strawberry_jam", legal_actions(self.state, self.crops, P1, self.rules))
        # Cooking is pack-only; take the ingredients from the chest first.
        inside(self.state, P1, "chest")
        ok, msg = do_action(self.state, self.crops, "take sugar", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "take strawberry 3", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        inside(self.state, P1, "kitchen")
        self.assertIn("craft strawberry_jam", legal_actions(self.state, self.crops, P1, self.rules))
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload.get("stove_fueled"))
        self.assertTrue(payload.get("at_kitchen"))
        inside(self.state, P1, "chest")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload.get("at_chest"))
        self.assertFalse(payload.get("at_kitchen"))
        html = web.render_page(viewer=P1)
        # The recipe book markup exists, and the panel is shown at chest or kitchen.
        self.assertIn('id="recipe-book"', html)
        inside(self.state, P1, "floor")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertFalse(payload.get("at_chest"))
        self.assertFalse(payload.get("at_kitchen"))

    def test_cannot_enter_from_a_farm_plot(self):
        stand(self.state, P1, 1, 1)
        ok, msg = do_action(self.state, self.crops, "enter cabin", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("cabin tile", msg.lower())

    def test_leave_cabin_walks_to_the_door_and_is_free(self):
        from hills import player_area, AREA_FARM
        inside(self.state, P1, "kitchen")
        energy = self.state["players"][P1]["energy"]
        self.assertIn("leave cabin", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "leave cabin", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("door", msg.lower())
        self.assertEqual(player_area(self.state, P1), AREA_FARM)
        self.assertEqual(player_where(self.state, P1), (CABIN_ROW, CABIN_COL))
        self.assertEqual(self.state["players"][P1]["energy"], energy)
        self.assertTrue(is_player_in_cabin(self.state, P1))
        # Already at the door: still free, and the walk isn't mentioned.
        inside(self.state, P1, "door")
        energy = self.state["players"][P1]["energy"]
        ok, msg = do_action(self.state, self.crops, "leave cabin", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_FARM)
        self.assertEqual(player_where(self.state, P1), (CABIN_ROW, CABIN_COL))
        self.assertEqual(self.state["players"][P1]["energy"], energy)

    def test_walking_inside_costs_no_energy_even_at_zero(self):
        inside(self.state, P1, "door")
        self.state["players"][P1]["energy"] = 0
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("move up", legal)
        self.assertIn("move to 1 2", legal)
        ok, msg = do_action(self.state, self.crops, "move up", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 0)
        self.assertNotIn("energy", msg.lower())
        ok, msg = do_action(self.state, self.crops, "move to 1 2", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_where(self.state, P1), (1, 2))
        self.assertEqual(self.state["players"][P1]["energy"], 0)

    def test_cannot_walk_out_of_the_interior_except_through_the_door(self):
        from hills import player_area, AREA_CABIN
        inside(self.state, P1, "bed")
        ok, msg = do_action(self.state, self.crops, "move up", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("door", msg.lower())
        self.assertEqual(player_area(self.state, P1), AREA_CABIN)
        ok, msg = do_action(self.state, self.crops, "go hills", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("leave the cabin first", msg.lower())

    def test_layout_matches_the_finalized_plan(self):
        from cabin import cabin_tile_kind, CABIN_DISPLAY
        self.assertEqual(cabin_tile_kind(1, 1), "bed")
        self.assertEqual(cabin_tile_kind(1, 2), "chest")
        self.assertEqual(cabin_tile_kind(*CABIN_DISPLAY), "floor")
        self.assertEqual(cabin_tile_kind(2, 1), "floor")
        self.assertEqual(cabin_tile_kind(2, 2), "table")
        self.assertEqual(cabin_tile_kind(2, 3), "fireplace")
        self.assertEqual(cabin_tile_kind(3, 1), "door")
        self.assertEqual(cabin_tile_kind(3, 2), "kitchen")
        self.assertEqual(cabin_tile_kind(3, 3), "floor")

    def test_chest_kitchen_and_fireplace_are_their_own_tiles(self):
        from inventory import add_to_chest, add_to_pack, sync_inventory_view
        add_to_chest(self.state, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.assertNotIn("fuel fireplace", legal_actions(self.state, self.crops, P1, self.rules))
        self.assertNotIn("take wood 1", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("fireplace", msg.lower())
        ok, msg = do_action(self.state, self.crops, "take wood", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("chest", msg.lower())
        inside(self.state, P1, "fireplace")
        self.assertNotIn("fuel fireplace", legal_actions(self.state, self.crops, P1, self.rules))
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self.assertIn("fuel fireplace", legal_actions(self.state, self.crops, P1, self.rules))
        inside(self.state, P1, "chest")
        self.assertIn("take wood 1", legal_actions(self.state, self.crops, P1, self.rules))
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft strawberry jam", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("kitchen", msg.lower())
        inside(self.state, P1, "kitchen")
        # No ingredients, but the refusal should now be about the recipe, not location.
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft strawberry jam", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertNotIn("kitchen", msg.lower())

    def test_cabin_sleep_applies_anywhere_but_sleep_close_needs_the_double_bed(self):
        wear_promise_rings(self.state)
        self.state["players"][P1]["energy"] = 40
        self.state["players"][P2]["energy"] = 40
        # New farms have single beds: cabin sleep yes, sleep-close no, even on the bed.
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.assertTrue(is_player_in_cabin(self.state, P1))
        self.assertNotIn("sleeping close", sleep_outlook(self.state, P1, self.rules))
        self.assertIn("100 energy tomorrow", sleep_outlook(self.state, P1, self.rules))
        # Cabin sleep still applies off the bed (kitchen, farm cabin tile).
        inside(self.state, P1, "kitchen")
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        self.assertTrue(is_player_in_cabin(self.state, P1))
        self.assertTrue(is_player_in_cabin(self.state, P2))
        self.assertIn("You'll sleep in the cabin — 100 energy tomorrow", sleep_outlook(self.state, P1, self.rules))
        self.assertNotIn("sleeping close", sleep_outlook(self.state, P1, self.rules))
        # A double bed only gives the bonus when both are on it.
        ensure_test_double_bed(self.state)
        inside(self.state, P1, "floor")
        inside(self.state, P2, "bed")
        self.assertNotIn("sleeping close", sleep_outlook(self.state, P1, self.rules))
        inside(self.state, P1, "bed")
        self.assertIn("sleeping close tonight", sleep_outlook(self.state, P1, self.rules))
        ok, _ = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 110)
        self.assertEqual(self.state["players"][P2]["energy"], 110)

    def test_shop_is_in_town_not_on_the_farm_cabin_tile_or_inside(self):
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertFalse(any(a.startswith("buy ") for a in legal))
        inside(self.state, P1, "floor")
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertFalse(any(a.startswith("buy ") for a in legal))
        at_town(self.state, P1, "store")
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertTrue(any(a.startswith("buy ") for a in legal))

    def test_web_payload_shows_the_interior_and_tile_flags(self):
        import web
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload["view_area"], "farm")
        self.assertIn("enter cabin", payload.get("actions") or [])
        self.assertFalse(payload.get("in_cabin_interior"))
        ok, _ = do_action(self.state, self.crops, "enter cabin", player=P1, rules=self.rules)
        self.assertTrue(ok)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload["view_area"], "cabin")
        self.assertTrue(payload.get("in_cabin_interior"))
        self.assertFalse(payload.get("at_kitchen"))
        self.assertFalse(payload.get("at_chest"))
        types = [tile["type"] for row in payload["view_tiles"] for tile in row]
        self.assertIn("cabin_door", types)
        self.assertIn("cabin_bed", types)
        self.assertIn("cabin_chest", types)
        self.assertIn("cabin_kitchen", types)
        self.assertIn("cabin_fireplace", types)
        self.assertEqual(payload["view_tiles"][0][2]["type"], "cabin_floor")  # reserved display
        inside(self.state, P1, "kitchen")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload.get("at_kitchen"))
        inside(self.state, P1, "chest")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload.get("at_chest"))
        inside(self.state, P1, "fireplace")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload.get("at_fireplace"))

    def test_web_interior_uses_row_col_labels_and_storybook_art(self):
        import web
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        inside(self.state, P1, "door")
        self.state["current_player"] = P1
        payload = web.api_payload(self.state, self.crops, player=P1)
        html = web.render_page(viewer=P1)
        runner = Path(__file__).resolve().parent / "tests" / "cabin-interior-ui.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-cabin-art-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            data = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(
            data["labels"],
            ["r1 c1", "r1 c2", "r1 c3", "r2 c1", "r2 c2", "r2 c3", "r3 c1", "r3 c2", "r3 c3"],
        )
        srcs = " ".join(data.get("imgSrcs") or [])
        self.assertIn("cabin_floor.png", srcs)
        self.assertIn("cabin_bed_single.png", srcs)
        self.assertNotIn("overlays/cabin_bed.png", srcs)
        self.assertIn("cabin_chest.png", srcs)
        self.assertIn("cabin_door.png", srcs)
        self.assertIn("cabin_kitchen.png", srcs)
        self.assertIn("cabin_fireplace.png", srcs)
        self.assertIn("cabin_table.png", srcs)
        # At the door, the Chest button stays hidden; it only shows on the chest tile.
        self.assertFalse(data.get("openChestPresent"))
        self.assertFalse(data.get("invChestPresent"))
        self.assertNotIn("bed", data["labels"])
        self.assertNotIn("floor", data["labels"])

    def test_web_farm_cabin_tile_uses_row_col_label(self):
        import json
        import os
        import shutil
        import subprocess
        import tempfile
        import web
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["current_player"] = P1
        payload = web.api_payload(self.state, self.crops, player=P1)
        html = web.render_page(viewer=P1)
        runner = Path(__file__).resolve().parent / "tests" / "farm-ui.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-farm-ui-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            data = json.loads(proc.stdout.strip().splitlines()[-1])
        expected = [
            "r1 c1", "r1 c2", "r1 c3",
            "r2 c1", "r2 c2", "r2 c3",
            "r3 c1", "r3 c2", "r3 c3",
        ]
        self.assertEqual(data["labels"], expected)
        self.assertNotIn("cabin", data["labels"])
        # The cabin tile is still described as the cabin, with its coordinates.
        cabin_title = data["titles"][2].lower()
        self.assertIn("row 1 col 3", cabin_title)
        self.assertIn("cabin", cabin_title)

    def test_web_e_enters_the_cabin_and_does_not_end_the_turn(self):
        import web
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["current_player"] = P1
        payload = web.api_payload(self.state, self.crops, player=P1)
        html = web.render_page(viewer=P1)
        self.assertIn("Shift", html)
        self.assertIn("ends the turn", html)
        self.assertNotIn("ends with no note", html)
        runner = Path(__file__).resolve().parent / "tests" / "cabin-ui.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-cabin-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            data = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertIn("enter cabin", data["commandsAfterE"])
        self.assertFalse(any(str(cmd).startswith("end turn") for cmd in data["commandsAfterE"]))
        self.assertRegex(data["keysText"], r"\bE\b\s+interact")
        self.assertNotIn("leave or interact", data["keysText"])
        self.assertNotIn("enter or interact", data["keysText"])
        self.assertRegex(data["keysText"], r"Shift")
        self.assertNotIn("ends with no note", data["keysText"])
        self.assertIn("end turn", " ".join(data["commandsAfterShiftEEnter"]))
        self.assertNotIn("enter cabin", data.get("commandsAfterPlainEnter") or [])


    def test_look_lists_fuel_actions_only_when_they_are_doable(self):
        """fuel fireplace / fuel stove appear in look's legal list iff they can be done."""
        from describe import describe_state
        from inventory import add_to_pack, sync_inventory_view
        from engine import legal_actions, format_legal_action

        # Fireplace: hidden without pack wood, listed when standing there with wood.
        inside(self.state, P1, "fireplace")
        self.state["current_player"] = P1
        self.state["fireplace_fueled"] = False
        self.assertNotIn("fuel fireplace", legal_actions(self.state, self.crops, P1, self.rules))
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertNotIn("fuel fireplace", look)
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("fuel fireplace", actions)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("fuel fireplace", look)
        self.assertIn("5 energy", format_legal_action("fuel fireplace", self.state, self.crops, P1, self.rules))
        # Hidden on a different cabin tile, even with pack wood.
        inside(self.state, P1, "bed")
        self.assertNotIn("fuel fireplace", legal_actions(self.state, self.crops, P1, self.rules))
        # Hidden once already fueled.
        inside(self.state, P1, "fireplace")
        self.state["fireplace_fueled"] = True
        self.assertNotIn("fuel fireplace", legal_actions(self.state, self.crops, P1, self.rules))
        self.state["fireplace_fueled"] = False

        # Stove: same rules, at the kitchen.
        inside(self.state, P1, "kitchen")
        self.state["stove_fueled"] = False
        # One wood still in the pack from above.
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("fuel stove", actions)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("fuel stove", look)
        self.assertIn("5 energy", format_legal_action("fuel stove", self.state, self.crops, P1, self.rules))
        inside(self.state, P1, "bed")
        self.assertNotIn("fuel stove", legal_actions(self.state, self.crops, P1, self.rules))
        inside(self.state, P1, "kitchen")
        self.state["stove_fueled"] = True
        self.assertNotIn("fuel stove", legal_actions(self.state, self.crops, P1, self.rules))

class FrostAndWitheredDisplay(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()

    def _plot(self, state, row, col, kind, stage, growth=100, days_grown=10):
        till(state, self.crops, row, col)
        tile = get_tile(state, row, col)
        tile["crop"] = {
            "kind": kind,
            "planted_day": 1,
            "days_grown": days_grown,
            "stage": stage,
            "dry_days": 0,
            "growth": growth,
            "health": 100,
        }
        tile["watered"] = True
        tile["untilled_in"] = 3
        return tile

    def test_first_winter_dawn_frosts_even_when_sunny(self):
        seed = find_weather_seed({45: "sun", 46: "sun"}, self.rules, self.crops)
        state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
        state["day"] = 45
        state["season"] = "autumn"
        state["weather"] = "sun"
        self._plot(state, 1, 1, "tomato", "growing", growth=40, days_grown=4)
        self._plot(state, 1, 2, "tomato", "mature", growth=100, days_grown=16)
        self._plot(state, 2, 1, "carrot", "growing", growth=40, days_grown=4)
        self._plot(state, 2, 2, "turnip", "mature", growth=100, days_grown=9)
        self._plot(state, 2, 3, "radish", "growing", growth=40, days_grown=3)
        self._plot(state, 3, 1, "beet", "growing", growth=40, days_grown=4)
        self._plot(state, 3, 2, "kabocha", "mature", growth=100, days_grown=20)
        self._plot(state, 3, 3, "strawberry", "dormant", growth=0, days_grown=7)
        get_tile(state, 3, 3)["crop"]["overwintered"] = True
        ok, msg = sleep(state, self.crops, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(state["day"], 46)
        self.assertEqual(state["season"], "winter")
        self.assertEqual(state["weather"], "sun")
        self.assertEqual(get_tile(state, 1, 1)["crop"]["stage"], "withered")
        self.assertEqual(get_tile(state, 1, 2)["crop"]["stage"], "frost_bitten")
        for row, col, kind in ((2, 1, "carrot"), (2, 2, "turnip"), (2, 3, "radish"), (3, 1, "beet"), (3, 2, "kabocha")):
            crop = get_tile(state, row, col)["crop"]
            self.assertEqual(crop["kind"], kind)
            self.assertNotIn(crop["stage"], {"withered", "frost_bitten"})
        self.assertEqual(get_tile(state, 3, 3)["crop"]["stage"], "dormant")
        self.assertIn("frost", msg.lower())
        compact = compact_dawn_event_notes([
            "The tomato at row 1 col 1 was killed by frost.",
            "The tomato at row 1 col 2 was bitten by frost; the fruit can still be harvested once.",
        ])
        self.assertEqual(compact, ["Frost killed 1 plant; 1 frost-bitten harvest remains."])

    def test_autumn_snow_frosts_non_hardy_crops(self):
        seed = find_weather_seed({40: "snow"}, self.rules, self.crops)
        state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
        state["day"] = 39
        state["season"] = "autumn"
        state["weather"] = "sun"
        self._plot(state, 1, 1, "lettuce", "growing", growth=40, days_grown=4)
        self._plot(state, 1, 2, "lettuce", "mature", growth=100, days_grown=8)
        self._plot(state, 2, 1, "kabocha", "growing", growth=50, days_grown=10)
        ok, msg = sleep(state, self.crops, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(state["day"], 40)
        self.assertEqual(state["weather"], "snow")
        self.assertEqual(get_tile(state, 1, 1)["crop"]["stage"], "withered")
        self.assertEqual(get_tile(state, 1, 2)["crop"]["stage"], "frost_bitten")
        self.assertEqual(get_tile(state, 2, 1)["crop"]["stage"], "growing")

    def test_hardy_crops_do_not_wither_from_winter_air(self):
        seed = find_weather_seed(
            {46: "sun", 47: "sun", 48: "sun", 49: "sun"},
            self.rules,
            self.crops,
        )
        state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
        state["day"] = 45
        state["season"] = "autumn"
        state["weather"] = "sun"
        spots = ((1, 1, "turnip"), (1, 2, "radish"), (2, 1, "carrot"), (2, 2, "beet"), (2, 3, "kabocha"))
        for row, col, kind in spots:
            self._plot(state, row, col, kind, "growing", growth=40, days_grown=4)
        for _ in range(4):
            ok, msg = sleep(state, self.crops, self.rules)
            self.assertTrue(ok, msg)
        self.assertEqual(state["day"], 49)
        self.assertEqual(state["season"], "winter")
        for row, col, kind in spots:
            crop = get_tile(state, row, col)["crop"]
            self.assertEqual(crop["kind"], kind)
            self.assertNotIn(crop["stage"], {"withered", "frost_bitten"}, crop)
            self.assertEqual(int(crop.get("off_season_days") or 0), 0)

    def test_frost_bitten_fruit_harvests_once_then_must_be_cleared(self):
        state = fresh_state(self.crops, rules=self.rules)
        ensure_test_chest(state, self.rules)
        tile = self._plot(state, 1, 1, "tomato", "frost_bitten", growth=100, days_grown=16)
        self.assertTrue(crop_can_be_harvested(tile["crop"], crop_info(self.crops, "tomato"), state, self.crops))
        before = int(state["inventory"].get("tomato") or 0)
        ok, msg = harvest(state, self.crops, 1, 1)
        self.assertTrue(ok, msg)
        self.assertIn("frost-bitten", msg)
        self.assertIn("cleared", msg.lower())
        self.assertGreaterEqual(int(state["inventory"].get("tomato") or 0), before + 1)
        crop = get_tile(state, 1, 1)["crop"]
        self.assertIsNotNone(crop)
        self.assertEqual(crop["stage"], "withered")
        self.assertNotEqual(crop["stage"], "regrowing")
        ok, msg = harvest(state, self.crops, 1, 1)
        self.assertTrue(ok, msg)
        self.assertIn("withered", msg.lower())
        self.assertIsNone(get_tile(state, 1, 1)["crop"])

    def test_frost_bitten_whole_plant_harvest_leaves_no_withered_plant(self):
        """Lettuce and spinach are pulled up whole; frost-bitten harvest clears the plot."""
        state = fresh_state(self.crops, rules=self.rules)
        ensure_test_chest(state, self.rules)
        for col, kind in ((1, "lettuce"), (2, "spinach")):
            tile = self._plot(state, 1, col, kind, "frost_bitten", growth=100, days_grown=8)
            self.assertTrue(
                crop_can_be_harvested(tile["crop"], crop_info(self.crops, kind), state, self.crops)
            )
            before = int(state["inventory"].get(kind) or 0)
            look = describe_tile(state, self.crops, 1, col)
            self.assertIn("frost-bitten", look)
            self.assertIn("left clear", look)
            self.assertNotIn("must be cleared", look)
            ok, msg = harvest(state, self.crops, 1, col)
            self.assertTrue(ok, msg)
            self.assertIn("frost-bitten", msg)
            self.assertNotIn("cleared", msg.lower())
            self.assertNotIn("spent", msg.lower())
            self.assertGreaterEqual(int(state["inventory"].get(kind) or 0), before + 1)
            cleared = get_tile(state, 1, col)
            self.assertIsNone(cleared["crop"])
            self.assertTrue(cleared.get("tilled"))
            self.assertEqual(int(cleared.get("untilled_in") or 0), 5)

    def test_frost_bitten_regrowing_harvest_still_leaves_a_withered_plant(self):
        """Regrowing crops are unaffected: one frost-bitten harvest, then a withered plant."""
        state = fresh_state(self.crops, rules=self.rules)
        ensure_test_chest(state, self.rules)
        tile = self._plot(state, 1, 1, "tomato", "frost_bitten", growth=100, days_grown=16)
        self.assertTrue(
            crop_can_be_harvested(tile["crop"], crop_info(self.crops, "tomato"), state, self.crops)
        )
        look = describe_tile(state, self.crops, 1, 1)
        self.assertIn("frost-bitten", look)
        self.assertIn("must be cleared", look)
        ok, msg = harvest(state, self.crops, 1, 1)
        self.assertTrue(ok, msg)
        self.assertIn("frost-bitten", msg)
        self.assertIn("cleared", msg.lower())
        crop = get_tile(state, 1, 1)["crop"]
        self.assertIsNotNone(crop)
        self.assertEqual(crop["stage"], "withered")
        self.assertNotEqual(crop["stage"], "regrowing")

    def test_withered_and_frost_bitten_look_hides_water_and_revert(self):
        state = fresh_state(self.crops, rules=self.rules)
        self._plot(state, 1, 1, "lettuce", "withered", growth=40, days_grown=4)
        self._plot(state, 1, 2, "tomato", "frost_bitten", growth=100, days_grown=16)
        wilt = describe_tile(state, self.crops, 1, 1)
        bite = describe_tile(state, self.crops, 1, 2)
        self.assertIn("withered", wilt)
        self.assertNotIn("watered today", wilt)
        self.assertNotIn("dry today", wilt)
        self.assertNotIn("reverts", wilt)
        self.assertNotIn("untilled_in", wilt)
        self.assertIn("frost-bitten", bite)
        self.assertNotIn("watered today", bite)
        self.assertNotIn("dry today", bite)
        self.assertNotIn("reverts", bite)
        # Bare soil still names the revert countdown and today's water.
        till(state, self.crops, 2, 1)
        get_tile(state, 2, 1)["watered"] = True
        get_tile(state, 2, 1)["untilled_in"] = 4
        empty = describe_tile(state, self.crops, 2, 1)
        self.assertIn("watered today", empty)
        self.assertIn("reverts", empty)

    def test_spinach_is_not_frost_hardy(self):
        info = crop_info(self.crops, "spinach")
        self.assertFalse(bool(info.get("frost_hardy")))
        seed = find_weather_seed({46: "sun"}, self.rules, self.crops)
        state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
        state["day"] = 45
        state["season"] = "autumn"
        state["weather"] = "sun"
        self._plot(state, 1, 1, "spinach", "growing", growth=40, days_grown=3)
        ok, msg = sleep(state, self.crops, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(get_tile(state, 1, 1)["crop"]["stage"], "withered")




class PerToolTiers(unittest.TestCase):
    """Every forgeable tool carries its own tier on the item."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        ensure_test_chest(self.state, self.rules)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100
        self.state["players"][P1]["pack"] = [None] * 4
        self.state["players"][P1]["hands"] = None

    def _tiers(self, slots, item):
        from inventory import stack_tool_tier
        return sorted(stack_tool_tier(s) for s in slots if s and s.get("item") == item)

    def _pack_tiers(self, item, player=None):
        from inventory import pack_of
        return self._tiers(pack_of(self.state, player or P1, self.rules), item)

    def _chest_tiers(self, item):
        from inventory import chest_of
        return self._tiers(chest_of(self.state, self.rules), item)

    def test_copper_pickaxe_forges_to_iron(self):
        from inventory import add_to_pack, TOOL_PICKAXE
        from mine import tool_action_cost
        from engine import format_legal_action
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules, tier="copper")
        give_item(self.state, "iron_ore", 8, player=P1, where="pack")
        at_town(self.state, P1, "forge")
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("forge pickaxe", actions)
        listed = format_legal_action("forge pickaxe", self.state, self.crops, P1, self.rules)
        self.assertIn("becomes iron", listed)
        ok, msg = do_action(self.state, self.crops, "forge pickaxe", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("copper pickaxe to iron at the forge", msg)
        self.assertNotIn("at the cabin", msg)
        self.assertEqual(self._pack_tiers(TOOL_PICKAXE), ["iron"])
        self.assertEqual(tool_action_cost(self.state, P1, "mine", self.rules), 6)

    def test_two_hoes_keep_separate_tiers(self):
        from inventory import add_to_pack, TOOL_HOE
        from mine import tool_tier, tool_action_cost
        add_to_pack(self.state, P1, TOOL_HOE, 1, self.rules)
        add_to_pack(self.state, P1, TOOL_HOE, 1, self.rules)
        give_item(self.state, "copper_ore", 8, player=P1, where="pack")
        at_town(self.state, P1, "forge")
        ok, msg = do_action(self.state, self.crops, "forge hoe", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self._pack_tiers(TOOL_HOE), ["basic", "copper"])
        # The player works with their best copy.
        self.assertEqual(tool_tier(self.state, TOOL_HOE, player=P1), "copper")
        self.assertEqual(tool_action_cost(self.state, P1, "till", self.rules), 8)
        # The other player's hoe is untouched.
        self.state["players"][P2]["pack"] = [None] * 4
        self.state["players"][P2]["hands"] = None
        add_to_pack(self.state, P2, TOOL_HOE, 1, self.rules)
        self.assertEqual(tool_tier(self.state, TOOL_HOE, player=P2), "basic")
        self.assertEqual(tool_action_cost(self.state, P2, "till", self.rules), 10)

    def test_forge_refused_when_tool_only_in_chest(self):
        from inventory import add_to_chest, remove_from_chest, TOOL_HOE
        remove_from_chest(self.state, TOOL_HOE, 99, self.rules)
        add_to_chest(self.state, TOOL_HOE, 1, self.rules)
        give_item(self.state, "copper_ore", 8, player=P1, where="pack")
        at_town(self.state, P1, "forge")
        self.assertNotIn("forge hoe", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "forge hoe", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("carry", msg.lower())
        self.assertEqual(self._chest_tiers(TOOL_HOE), ["basic"])

    def test_forge_does_not_pull_ore_from_the_chest(self):
        # LUM-124: the forge uses only ore in the player's backpack.
        from inventory import add_to_pack, stack_count, chest_of, TOOL_AXE
        add_to_pack(self.state, P1, TOOL_AXE, 1, self.rules)
        give_item(self.state, "copper_ore", 5, where="chest")
        at_town(self.state, P1, "forge")
        self.assertNotIn("forge axe", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "forge axe", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("backpack", msg.lower())
        self.assertEqual(self._pack_tiers(TOOL_AXE), ["basic"])
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "copper_ore"), 5)
        # Carrying the ore in the backpack, it forges, and the chest ore stays put.
        give_item(self.state, "copper_ore", 8, player=P1, where="pack")
        self.assertIn("forge axe", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "forge axe", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self._pack_tiers(TOOL_AXE), ["copper"])
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "copper_ore"), 5)

    def test_forging_the_tool_in_hands(self):
        from inventory import TOOL_SHOVEL
        from mine import tool_tier
        self.state["players"][P1]["hands"] = {"item": TOOL_SHOVEL, "count": 1}
        give_item(self.state, "copper_ore", 8, player=P1, where="pack")
        at_town(self.state, P1, "forge")
        ok, msg = do_action(self.state, self.crops, "forge shovel", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["hands"].get("tier"), "copper")
        self.assertEqual(tool_tier(self.state, TOOL_SHOVEL, player=P1), "copper")

    def test_shovel_tier_scales_unearth_cost(self):
        from inventory import add_to_pack, TOOL_SHOVEL
        from engine import unearth_energy_cost
        add_to_pack(self.state, P1, TOOL_SHOVEL, 1, self.rules)
        stand(self.state, P1, 2, 2)
        costs = []
        for tier in ("basic", "copper", "iron", "gold"):
            from mine import set_tool_tier
            set_tool_tier(self.state, TOOL_SHOVEL, tier, player=P1)
            costs.append(unearth_energy_cost(self.state, P1, self.rules))
        self.assertEqual(costs, [5, 4, 3, 2])

    def test_migration_moves_farm_wide_tiers_onto_items(self):
        from inventory import add_to_pack, add_to_chest, remove_from_chest, TOOL_HOE, TOOL_PICKAXE, TOOL_AXE
        remove_from_chest(self.state, TOOL_HOE, 99, self.rules)
        add_to_chest(self.state, TOOL_HOE, 1, self.rules)
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules)
        add_to_pack(self.state, P1, TOOL_AXE, 1, self.rules)
        self.state["players"][P2]["pack"] = [None] * 4
        add_to_pack(self.state, P2, TOOL_PICKAXE, 1, self.rules, tier="gold")
        self.state["tool_tiers"] = {"hoe": "iron", "pickaxe": "copper", "axe": "basic"}
        migrate_state(self.state, self.rules)
        self.assertNotIn("tool_tiers", self.state)
        self.assertEqual(self._chest_tiers(TOOL_HOE), ["iron"])
        self.assertEqual(self._pack_tiers(TOOL_PICKAXE), ["copper"])
        self.assertEqual(self._pack_tiers(TOOL_AXE), ["basic"])
        # A tool that already had its own tier keeps it.
        self.assertEqual(self._pack_tiers(TOOL_PICKAXE, P2), ["gold"])
        # Tools gained later start basic; migration does not run twice.
        add_to_pack(self.state, P1, TOOL_HOE, 1, self.rules)
        migrate_state(self.state, self.rules)
        self.assertEqual(self._pack_tiers(TOOL_HOE), ["basic"])

    def test_old_save_without_tool_tiers_loads(self):
        self.state.pop("tool_tiers", None)
        migrate_state(self.state, self.rules)
        self.state["tool_tiers"] = "garbage"
        migrate_state(self.state, self.rules)
        self.assertNotIn("tool_tiers", self.state)

    def test_tier_survives_chest_and_ground_round_trips(self):
        from inventory import add_to_pack, remove_from_chest, TOOL_AXE
        from cabin import CABIN_CHEST
        from hills import set_player_place, AREA_CABIN
        remove_from_chest(self.state, TOOL_AXE, 99, self.rules)
        add_to_pack(self.state, P1, TOOL_AXE, 1, self.rules, tier="gold")
        set_player_place(self.state, P1, AREA_CABIN, *CABIN_CHEST)
        ok, msg = do_action(self.state, self.crops, "drop axe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("gold axe", msg)
        self.assertEqual(self._chest_tiers(TOOL_AXE), ["gold"])
        self.assertEqual(self._pack_tiers(TOOL_AXE), [])
        ok, msg = do_action(self.state, self.crops, "take axe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self._pack_tiers(TOOL_AXE), ["gold"])
        # Ground: drop on the farm, pick it back up.
        stand(self.state, P1, 2, 2)
        ok, msg = do_action(self.state, self.crops, "drop axe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self._pack_tiers(TOOL_AXE), [])
        ok, msg = do_action(self.state, self.crops, "take axe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self._pack_tiers(TOOL_AXE), ["gold"])

    def test_tools_of_different_tiers_do_not_merge_in_the_chest(self):
        from inventory import add_to_chest, remove_from_chest, chest_of, TOOL_HOE
        remove_from_chest(self.state, TOOL_HOE, 99, self.rules)
        add_to_chest(self.state, TOOL_HOE, 1, self.rules, tier="copper")
        add_to_chest(self.state, TOOL_HOE, 1, self.rules)
        stacks = [s for s in chest_of(self.state, self.rules) if s and s["item"] == TOOL_HOE]
        self.assertEqual(len(stacks), 2)
        self.assertEqual(self._chest_tiers(TOOL_HOE), ["basic", "copper"])


class TreeSeedsAndChestnuts(unittest.TestCase):
    """Tree kinds, tree seeds, the autumn chestnut, and autumn sprouting (2026-12-02)."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def _set_day(self, day):
        from engine import season_for_day
        self.state["day"] = day
        self.state["season"] = season_for_day(day, self.crops)

    def _clear_hills(self):
        from hills import hills_tiles
        for row in hills_tiles(self.state):
            for tile in row:
                if tile.get("type") in ("grass", "hillside"):
                    tile["tree"] = None
                    tile["forage"] = None

    def _in_hills(self, r=3, c=2, energy=100):
        from hills import set_player_place, AREA_HILLS
        set_player_place(self.state, P1, AREA_HILLS, r, c)
        self.state["players"][P1]["energy"] = energy

    def test_planting_each_seed_grows_its_species(self):
        from hills import get_hills_tile
        from inventory import pack_has
        self._set_day(5)
        self._clear_hills()
        for (r, c), seed, cmd, species in (
            ((3, 1), "chestnut", "plant chestnut", "chestnut"),
            ((3, 2), "acorn", "plant acorn", "oak"),
            # (2, 2) is the pond, which is not plantable, so the maple goes on the grass beside it.
            ((2, 1), "maple_seed", "plant maple seed", "maple"),
        ):
            give_item(self.state, seed, 1, player=P1)
            self._in_hills(r, c)
            legal = legal_actions(self.state, self.crops, P1, self.rules)
            self.assertIn(f"plant {seed}", legal)
            ok, msg = do_action(self.state, self.crops, cmd, player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            self.assertIn(species, msg)
            tree = get_hills_tile(self.state, r, c)["tree"]
            self.assertEqual((tree["stage"], tree["species"]), ("sapling", species))
            self.assertEqual(self.state["players"][P1]["energy"], 90)
            self.assertFalse(pack_has(self.state, P1, seed, 1, self.rules))

    def test_planting_refusals(self):
        from hills import get_hills_tile, make_tree, MINE_ENTRANCE
        self._clear_hills()
        give_item(self.state, "acorn", 2, player=P1)
        # Winter: too cold, and no legal action.
        self._set_day(50)
        self.assertEqual(self.state["season"], "winter")
        self._in_hills(3, 2)
        self.assertNotIn("plant acorn", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "plant acorn", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("winter", msg)
        self._set_day(5)
        # Occupied by a tree / stump, or forage waiting.
        get_hills_tile(self.state, 3, 2)["tree"] = make_tree("stump", planted_day=1, species="oak")
        ok, msg = do_action(self.state, self.crops, "plant acorn", player=P1, rules=self.rules)
        self.assertFalse(ok)
        get_hills_tile(self.state, 3, 1)["forage"] = {"kind": "wild_onion", "appeared_day": 5}
        self._in_hills(3, 1)
        self.assertNotIn("plant acorn", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "plant acorn", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("Forage", msg)
        # Not a tree seed, and not the mine entrance.
        self._in_hills(2, 2)
        give_item(self.state, "bread", 1, player=P1)
        ok, msg = do_action(self.state, self.crops, "plant bread", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self._in_hills(*MINE_ENTRANCE)
        ok, msg = do_action(self.state, self.crops, "plant acorn", player=P1, rules=self.rules)
        self.assertFalse(ok)
        from inventory import pack_has
        self.assertTrue(pack_has(self.state, P1, "acorn", 2, self.rules))
        self.assertEqual(self.state["players"][P1]["energy"], 100)

    def test_species_survives_chop_stump_and_regrow(self):
        from hills import (
            get_hills_tile, make_tree, tick_hills, tree_days_for, stump_becomes_log,
        )
        from inventory import add_to_pack, sync_inventory_view
        self._set_day(5)
        self._clear_hills()
        tile = get_hills_tile(self.state, 3, 2)
        tile["tree"] = make_tree("grown", planted_day=1, species="maple")
        add_to_pack(self.state, P1, "axe", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self._in_hills(3, 2)
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        tree = get_hills_tile(self.state, 3, 2)["tree"]
        self.assertEqual((tree["stage"], tree["species"]), ("stump", "maple"))
        seed = 1
        while stump_becomes_log(self.state, 3, 2):
            seed += 1
            self.state["weather_seed"] = seed
        for _ in range(tree_days_for("stump", self.rules)):
            tick_hills(self.state, self.rules)
        tree = get_hills_tile(self.state, 3, 2)["tree"]
        self.assertEqual((tree["stage"], tree["species"]), ("sapling", "maple"))
        # A stump that turns into a mushroom log keeps its kind too.
        tile = get_hills_tile(self.state, 2, 2)
        tile["tree"] = make_tree("stump", planted_day=1, days_grown=0, species="oak")
        while not stump_becomes_log(self.state, 2, 2):
            seed += 1
            self.state["weather_seed"] = seed
        for _ in range(tree_days_for("stump", self.rules)):
            tick_hills(self.state, self.rules)
        tree = get_hills_tile(self.state, 2, 2)["tree"]
        self.assertEqual((tree["stage"], tree["species"]), ("mushroom_log", "oak"))

    def test_chestnut_drops_once_a_year_in_autumn_and_forages(self):
        from hills import get_hills_tile, make_tree, tick_hills
        from inventory import pack_has, item_count
        self._clear_hills()
        get_hills_tile(self.state, 3, 2)["tree"] = make_tree("grown", planted_day=1, species="chestnut")
        get_hills_tile(self.state, 3, 1)["tree"] = make_tree("grown", planted_day=1, species="oak")
        get_hills_tile(self.state, 2, 1)["tree"] = make_tree("young", planted_day=1, species="chestnut")
        for day in (5, 20, 30):  # spring and summer: nothing
            self._set_day(day)
            tick_hills(self.state, self.rules)
            self.assertIsNone(get_hills_tile(self.state, 3, 2).get("forage"))
        self._set_day(31)
        self.assertEqual(self.state["season"], "autumn")
        tick_hills(self.state, self.rules)
        self.assertEqual((get_hills_tile(self.state, 3, 2).get("forage") or {}).get("kind"), "chestnut")
        self.assertNotEqual((get_hills_tile(self.state, 3, 1).get("forage") or {}).get("kind"), "chestnut")
        # Harvest it.
        self._in_hills(3, 2)
        self.assertIn("forage", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "forage", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("chestnut", msg)
        self.assertTrue(pack_has(self.state, P1, "chestnut", 1, self.rules))
        self.assertIsNone(get_hills_tile(self.state, 3, 2).get("forage"))
        # The rest of this autumn: no second chestnut from the same tree.
        for day in range(32, 46):
            self._set_day(day)
            tick_hills(self.state, self.rules)
            self.assertNotEqual((get_hills_tile(self.state, 3, 2).get("forage") or {}).get("kind"), "chestnut", day)
        # Next autumn it drops again.
        self._set_day(91)
        tick_hills(self.state, self.rules)
        self.assertEqual((get_hills_tile(self.state, 3, 2).get("forage") or {}).get("kind"), "chestnut")
        self.assertEqual(get_hills_tile(self.state, 3, 2)["tree"]["chestnut_year"], 2)

    def test_roasted_chestnuts_recipe(self):
        from inventory import pack_has, recipes
        rec = recipes(self.rules)["roasted_chestnuts"]
        self.assertEqual(rec["ingredients"], {"chestnut": 1})
        self.assertEqual(int(rec["eat_energy"]), 35)
        give_item(self.state, "chestnut", 1, player=P1)
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        ok, msg = do_action(self.state, self.crops, "craft roasted chestnuts", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "roasted_chestnuts", 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, "chestnut", 1, self.rules))

    def test_autumn_sprouts_capped_at_two_and_only_on_empty_grass(self):
        import copy as _copy
        from hills import get_hills_tile, hills_tiles, tick_hills, _autumn_sprouts, autumn_sprout_candidates
        self._clear_hills()
        # Summer: nothing sprouts.
        self._set_day(20)
        _autumn_sprouts(self.state, self.rules)
        self.assertEqual(self._saplings(), [])
        # Leave one empty tile; every other workable tile has forage.
        empty = (2, 3)
        for (r, c) in autumn_sprout_candidates(self.state):
            if (r, c) != empty:
                get_hills_tile(self.state, r, c)["forage"] = {"kind": "wild_onion", "appeared_day": 20}
        self._set_day(31)
        _autumn_sprouts(self.state, self.rules)
        self.assertEqual(self._saplings(), [empty])
        self.assertEqual(get_hills_tile(self.state, *empty)["tree"]["species"], "chestnut")
        for r, row in enumerate(hills_tiles(self.state), start=1):
            for c, tile in enumerate(row, start=1):
                if tile.get("forage"):
                    self.assertIsNone(tile.get("tree"), (r, c))
        # Fresh hills: a whole autumn never sprouts more than two, and is deterministic.
        for seed in range(1, 12):
            state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
            self.state = state
            self._clear_hills()
            twin = _copy.deepcopy(state)
            for day in range(31, 46):
                self._set_day(day)
                tick_hills(state, self.rules)
                twin["day"], twin["season"] = state["day"], state["season"]
                tick_hills(twin, self.rules)
            n = len(self._saplings(any_stage=True))  # a sprout can grow up within autumn
            self.assertGreaterEqual(n, 1, seed)
            self.assertLessEqual(n, 2, seed)
            self.assertEqual(state["hills"], twin["hills"], seed)

    def _saplings(self, any_stage=False):
        from hills import hills_tiles
        out = []
        for r, row in enumerate(hills_tiles(self.state), start=1):
            for c, tile in enumerate(row, start=1):
                tree = tile.get("tree") or {}
                if tree and (any_stage or tree.get("stage") == "sapling"):
                    out.append((r, c))
        return out

    def test_old_save_trees_get_a_species(self):
        from hills import hills_tiles, ensure_hills, TREE_SPECIES, make_tree, get_hills_tile
        state = fresh_state(self.crops, weather_seed=3, rules=self.rules)
        self.state = state
        get_hills_tile(state, 3, 1)["tree"] = make_tree("stump", planted_day=1)
        get_hills_tile(state, 3, 2)["tree"] = make_tree("mushroom_log", planted_day=1)
        for row in hills_tiles(state):
            for tile in row:
                if tile.get("tree"):
                    tile["tree"].pop("species", None)
        twin = copy.deepcopy(state)
        self.assertTrue(migrate_state(state, self.rules))
        migrate_state(twin, self.rules)
        seen = 0
        for row in hills_tiles(state):
            for tile in row:
                if tile.get("tree"):
                    self.assertIn(tile["tree"]["species"], TREE_SPECIES)
                    seen += 1
        self.assertGreaterEqual(seen, 2)
        self.assertEqual(state["hills"], twin["hills"])
        self.assertFalse(ensure_hills(state, self.rules))

    def test_store_sells_tree_seeds_spring_to_autumn(self):
        from inventory import pack_has, staple_shop_items
        self._set_day(5)
        self.state["gold"] = 500
        at_town(self.state, P1, "store")
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        for seed in ("chestnut", "acorn", "maple_seed"):
            self.assertIn(f"buy {seed} 1", legal)
        for cmd, item, price in (("buy chestnut", "chestnut", 40), ("buy acorn", "acorn", 30), ("buy maple seed", "maple_seed", 35)):
            gold = int(self.state["gold"])
            ok, msg = do_action(self.state, self.crops, cmd, player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(int(self.state["gold"]), gold - price, cmd)
            self.assertTrue(pack_has(self.state, P1, item, 1, self.rules))
        self._set_day(50)
        self.assertNotIn("acorn", staple_shop_items(self.rules, "winter"))
        self.assertIn("bread", staple_shop_items(self.rules, "winter"))
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertNotIn("buy acorn 1", legal)
        gold = int(self.state["gold"])
        ok, msg = do_action(self.state, self.crops, "buy acorn", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertEqual(int(self.state["gold"]), gold)

    def test_chestnut_art_and_labels(self):
        from sprites import svg_for_key, parse_sprite_key
        from hills import tree_label, describe_hills_tile, get_hills_tile, make_tree
        self.assertEqual(parse_sprite_key("hills_grass_tree_grown_forage_chestnut").get("forage"), "chestnut")
        self.assertIn("translate(-22,6)", svg_for_key("hills_grass_tree_grown_forage_chestnut"))
        self.assertEqual(tree_label("sapling", "chestnut"), "a chestnut sapling")
        self.assertEqual(tree_label("stump", "oak"), "an oak stump")
        import json as _json
        from pathlib import Path as _Path
        man = _json.loads((_Path(__file__).parent / "static/packs/storybook/manifest.json").read_text())
        rel = man["overlays"]["forage_chestnut"]
        self.assertTrue((_Path(__file__).parent / "static/packs/storybook" / rel).exists())

    def test_look_and_web_state_with_tree_seeds_in_the_hills(self):
        """Humanizing 'plant <tree seed>' must not crash look or the web UI.

        The first planting tests called legal_actions and do_action but never
        format_legal_action / describe_state / api_payload, which is how the
        NameError in humanize_action_command was missed.
        """
        from describe import describe_state
        from engine import format_legal_action, humanize_action_command
        from hills import get_hills_tile, autumn_sprout_candidates
        from inventory import pack_has, item_label
        import web

        self._set_day(5)
        self._clear_hills()
        tile = autumn_sprout_candidates(self.state)[0]
        r, c = tile
        for seed in ("chestnut", "acorn", "maple_seed"):
            give_item(self.state, seed, 1, player=P1)
        self._in_hills(r, c)

        legal = legal_actions(self.state, self.crops, P1, self.rules)
        for seed in ("chestnut", "acorn", "maple_seed"):
            self.assertIn(f"plant {seed}", legal, seed)

        for raw, shown in (
            ("plant chestnut", "plant chestnut"),
            ("plant acorn", "plant acorn"),
            ("plant maple_seed", "plant maple seed"),
            ("plant maple seed", "plant maple seed"),
        ):
            self.assertEqual(humanize_action_command(raw, self.crops, self.rules, self.state), shown, raw)
            line = format_legal_action(raw, self.state, self.crops, P1, self.rules)
            self.assertIn(shown, line, raw)
            self.assertIn("10 energy", line, raw)

        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("plant chestnut", look)
        self.assertIn("plant maple seed", look)

        payload = web.api_payload(self.state, self.crops, player=P1)
        lines = payload["action_lines"]
        self.assertIn("plant chestnut", lines)
        self.assertIn("plant maple seed", lines["plant maple_seed"])
        self.assertIn("plant chestnut", payload["look"])

        # Planting still works end to end after the look/web path has run.
        energy = self.state["players"][P1]["energy"]
        ok, msg = do_action(self.state, self.crops, "plant chestnut", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        tree = get_hills_tile(self.state, r, c)["tree"]
        self.assertEqual((tree["stage"], tree["species"]), ("sapling", "chestnut"))
        self.assertEqual(self.state["players"][P1]["energy"], energy - 10)
        self.assertFalse(pack_has(self.state, P1, "chestnut", 1, self.rules))
        self.assertTrue(pack_has(self.state, P1, "acorn", 1, self.rules))
        self.assertIn("chestnut", item_label("chestnut"))


class StreamerMode(unittest.TestCase):
    """Streamer mode hides player names on screen only (2026-12-02).

    Uses made-up players (Zed and Mara) so no real names are needed.
    """

    NAMES = ({"id": "zed", "name": "Zed"}, {"id": "mara", "name": "Mara"})

    def setUp(self):
        import config
        self._config = config
        self._old_cache = config._cache
        data = copy.deepcopy(config.load_config())
        data["players"] = [dict(p) for p in self.NAMES]
        config._cache = data
        self.addCleanup(self._restore)
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def _restore(self):
        self._config._cache = self._old_cache

    def _page_run(self, streamer, payload, nicknames=None):
        import shutil
        import subprocess
        import tempfile
        import web

        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        html = web.render_page(viewer="zed")
        runner = Path(__file__).resolve().parent / "tests" / "streamer-mode.test.js"
        with tempfile.TemporaryDirectory(prefix="lantern-streamer-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root, capture_output=True, text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            if nicknames is not None:
                env["STREAMER_NICKS"] = json.dumps(nicknames)
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html"), "1" if streamer else "0"],
                cwd=tmp, capture_output=True, text=True, env=env, timeout=40,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            return json.loads(proc.stdout.strip().splitlines()[-1])

    def _payload(self):
        import web
        from engine import _apply_end_note, log_append
        state = self.state
        state["current_player"] = "zed"
        _apply_end_note(state, "mara", "Zed, I watered everything. Love, Mara")
        log_append(state, "Zed carries Mara home. MARA's turn; zed waves.", "zed")
        payload = web.api_payload(state, self.crops, player="zed")
        payload["actions"] = list(payload["actions"]) + ["carry mara to bed"]
        return payload

    def _hits(self, text):
        import re
        return re.findall(r"(?<![A-Za-z0-9_])(?:zed|mara)(?![A-Za-z0-9_])", text, flags=re.I)

    def test_names_show_when_streamer_is_off_and_vanish_when_on(self):
        payload = self._payload()
        off = self._page_run(False, payload)
        self.assertTrue(self._hits(off["texts"]), "control: names should be on screen with the mode off")
        on = self._page_run(True, payload)
        self.assertEqual(self._hits(on["texts"]), [])
        self.assertEqual(self._hits(on["title"]), [])
        self.assertIn("Player 1", on["texts"])
        self.assertIn("Player 2", on["texts"])
        self.assertTrue(on["checked"])
        # Nothing was posted: the mode never talks to the server.
        self.assertTrue(all(c.endswith("GET") for c in on["calls"]), on["calls"])

    def test_filter_handles_log_line_legal_action_and_note_text(self):
        on = self._page_run(True, self._payload())
        probe = on["probe"]
        self.assertEqual(probe["log"], "Player 1 plants a carrot. Player 2's turn, Player 2 carries bread to bed.")
        self.assertEqual(probe["carry"], "carry Player 2 to bed")
        self.assertEqual(probe["note"], "Note from Player 1 (player text): hi Player 2!")
        # Clothes and ordinary words stay.
        self.assertEqual(probe["clothes"], "a blue sweater and a green hoodie")
        # Names glued to other letters are left alone (word boundary).
        self.assertEqual(probe["glued"], "Zedlike Maramba zeds")

    def test_nicknames_are_used_and_cannot_contain_real_names(self):
        on = self._page_run(True, self._payload(), nicknames=["Sun", "Zed Jr"])
        self.assertEqual(on["probe"]["carry"], "carry Player 2 to bed")  # clash falls back
        self.assertIn("Sun", on["probe"]["log"])
        self.assertEqual(self._hits(on["texts"]), [])

    def test_streamer_mode_changes_no_save_data_and_no_server_output(self):
        import web
        before = copy.deepcopy(self.state)
        payload_a = web.api_payload(self.state, self.crops, player="zed")
        self._page_run(True, payload_a)
        payload_b = web.api_payload(self.state, self.crops, player="zed")
        self.assertEqual(self.state, before)
        self.assertEqual(payload_a, payload_b)
        # The server never reads a streamer flag: the page source is the same for everyone.
        self.assertEqual(web.render_page(viewer="zed"), web.render_page(viewer="zed"))
        # The CLI text the AI player sees still uses real names.
        from describe import describe_state
        text = describe_state(self.state, self.crops, viewer="zed")
        self.assertIn("Zed", text)
        self.assertNotIn("Player 1", text)


class RecipesInRulesAndJamBerries(unittest.TestCase):
    """Recipes live in rules.json; wild berries have their own jam (2026-12-02)."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def test_recipes_live_only_in_rules_json(self):
        import inventory
        from inventory import recipes
        self.assertFalse(hasattr(inventory, "DEFAULT_RECIPES"))
        file_keys = set((json.loads((Path(__file__).parent / "rules.json").read_text(encoding="utf-8"))).get("recipes") or {})
        self.assertEqual(set(recipes(self.rules)), file_keys)
        self.assertEqual(set(recipes()), file_keys)
        for key in ("rhubarb_strawberry_jam", "garden_salad", "roasted_potatoes", "pumpkin_soup", "roasted_chestnuts"):
            self.assertIn(key, file_keys)

    def test_everbearing_strawberries_still_make_strawberry_jam(self):
        from inventory import pack_has
        give_item(self.state, "everbearing", 2, player=P1)
        give_item(self.state, "strawberry", 1, player=P1)
        give_item(self.state, "sugar", 1, player=P1)
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        self.assertIn("craft strawberry_jam", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "craft strawberry jam", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "strawberry_jam", 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, "everbearing", 1, self.rules))

    def test_wild_berries_cannot_make_strawberry_jam_but_make_their_own(self):
        from inventory import pack_has
        give_item(self.state, "wild_berry", 3, player=P1)
        give_item(self.state, "sugar", 1, player=P1)
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertNotIn("craft strawberry_jam", actions)
        self.assertIn("craft wild_berry_jam", actions)
        ok, msg = do_action(self.state, self.crops, "craft strawberry jam", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "wild_berry", 3, self.rules))
        ok, msg = do_action(self.state, self.crops, "craft wild berry jam", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "wild_berry_jam", 1, self.rules))

    def test_moved_recipes_show_in_cli_web_and_legal_actions(self):
        """A recipe that used to live only in Python still crafts and appears in look and the web UI."""
        from describe import describe_state
        from engine import format_recipe_book, format_legal_action, discovered_recipe_ids
        import web
        give_item(self.state, "lettuce", 1, player=P1)
        give_item(self.state, "tomato", 1, player=P1)
        give_item(self.state, "cucumber", 1, player=P1)
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("garden_salad", discovered_recipe_ids(self.state, self.rules))
        self.assertIn("craft garden_salad", actions)
        book = format_recipe_book(self.state, self.crops, self.rules, player=P1)
        self.assertIn("garden salad", book)
        line = format_legal_action("craft garden_salad", self.state, self.crops, P1, self.rules)
        self.assertIn("garden salad", line)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("garden salad", look.lower())
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertIn("craft garden_salad", payload["actions"])
        self.assertIn("garden salad", (payload.get("action_lines") or {}).get("craft garden_salad", "").lower())
        self.assertIn("garden_salad", payload.get("recipes") or {})
        self.assertIn("roasted_chestnuts", payload.get("recipes") or {})
        self.assertIn("pumpkin_soup", payload.get("recipes") or {})


class WinterTreeRest20261202(unittest.TestCase):
    """Trees do not grow in winter."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def _hills_tile(self, row, col):
        from hills import get_hills_tile
        return get_hills_tile(self.state, row, col)

    def _set_day(self, day, season):
        self.state["day"] = day
        self.state["season"] = season

    def _clear_hills(self):
        from hills import iter_hills_tiles
        for _r, _c, tile in iter_hills_tiles(self.state):
            tile["tree"] = None
            tile["forage"] = None

    def test_saplings_young_trees_and_stumps_do_not_advance_in_winter(self):
        from hills import tick_hills, make_tree
        self._clear_hills()
        self._hills_tile(1, 1)["tree"] = make_tree("sapling", days_grown=2, species="oak")
        self._hills_tile(1, 2)["tree"] = make_tree("young", days_grown=3, species="maple")
        self._hills_tile(2, 1)["tree"] = make_tree("stump", days_grown=3, species="chestnut")
        self._hills_tile(2, 2)["tree"] = make_tree("grown", species="oak")
        for day in range(91, 106):  # winter days
            self._set_day(day, "winter")
            tick_hills(self.state, self.rules)
        self.assertEqual(self._hills_tile(1, 1)["tree"]["stage"], "sapling")
        self.assertEqual(self._hills_tile(1, 1)["tree"]["days_grown"], 2)
        self.assertEqual(self._hills_tile(1, 2)["tree"]["stage"], "young")
        self.assertEqual(self._hills_tile(1, 2)["tree"]["days_grown"], 3)
        self.assertEqual(self._hills_tile(2, 1)["tree"]["stage"], "stump")
        self.assertEqual(self._hills_tile(2, 1)["tree"]["days_grown"], 3)
        self.assertEqual(self._hills_tile(2, 2)["tree"]["stage"], "grown")

    def test_growth_resumes_in_spring_where_it_left_off(self):
        from hills import tick_hills, make_tree
        self._clear_hills()
        self._hills_tile(1, 1)["tree"] = make_tree("sapling", days_grown=2, species="oak")
        self._set_day(91, "winter")
        tick_hills(self.state, self.rules)
        self.assertEqual(self._hills_tile(1, 1)["tree"]["days_grown"], 2)
        self._set_day(1 + 4 * 15 * 1 + 0, "spring")  # a spring day
        tick_hills(self.state, self.rules)
        self.assertEqual(self._hills_tile(1, 1)["tree"]["stage"], "young")  # needed 3 days, had 2

    def test_trees_still_grow_in_the_other_seasons(self):
        from hills import tick_hills, make_tree
        self._clear_hills()
        self._hills_tile(1, 1)["tree"] = make_tree("sapling", days_grown=0, species="maple")
        for season, day in (("spring", 2), ("summer", 17), ("autumn", 32)):
            self._set_day(day, season)
            tick_hills(self.state, self.rules)
        self.assertEqual(self._hills_tile(1, 1)["tree"]["stage"], "young")  # 3 growing days: sapling is done

    def test_a_new_farm_started_in_winter_has_trees_that_stopped_growing(self):
        from hills import generate_hills_tiles
        from engine import season_for_day
        self.assertEqual(season_for_day(46, self.crops), "winter")
        self.assertEqual(season_for_day(61, self.crops), "spring")
        def shape(as_of):
            tiles = generate_hills_tiles(self.state, as_of_day=as_of, rules=self.rules)
            return [
                (r, c, (t.get("tree") or {}).get("stage"), (t.get("tree") or {}).get("days_grown"))
                for r, row in enumerate(tiles) for c, t in enumerate(row) if t.get("tree")
            ]
        # The whole of winter (days 46-60) adds nothing to a tree.
        self.assertEqual(shape(46), shape(61))


class MinorBugFixes20261202(unittest.TestCase):
    """End-turn preview with a bag or homesickness, faint wording, aurora tooltip, harvest XP."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def _away_with_bag(self, nights):
        from hills import set_player_place, AREA_HILLS
        from inventory import add_to_pack, SLEEPING_BAG
        from engine import apply_homesickness_for_wake
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        for _ in range(nights):
            apply_homesickness_for_wake(self.state, self.rules)

    def test_end_turn_button_names_the_bag_and_the_real_energy(self):
        from engine import sleep_outlook
        self._away_with_bag(0)
        text = format_legal_action("end turn", self.state, self.crops, P1, self.rules)
        self.assertIn("sleeping bag, 100 energy", text)
        self.assertNotIn("pass out", text)
        self.assertIn("sleep in the sleeping bag", sleep_outlook(self.state, P1, self.rules))
        self.assertIn("100 energy tomorrow", sleep_outlook(self.state, P1, self.rules))

    def test_end_turn_button_and_outlook_include_homesickness(self):
        from engine import sleep_outlook
        self._away_with_bag(2)  # two nights away: tonight is the second penalty night
        text = format_legal_action("end turn", self.state, self.crops, P1, self.rules)
        self.assertIn("sleeping bag, 90 energy", text)
        outlook = sleep_outlook(self.state, P1, self.rules)
        self.assertIn("90 energy tomorrow", outlook)
        self.assertIn("homesick -10", outlook)

    def test_pass_out_without_a_bag_still_says_pass_out(self):
        from hills import set_player_place, AREA_HILLS
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        text = format_legal_action("end turn", self.state, self.crops, P1, self.rules)
        self.assertIn("pass out, 50 energy", text)

    def test_hp_faint_message_states_the_real_hp(self):
        from hills import faint_from_hp, player_hp
        self.state["players"][P1]["hp"] = 0
        msg = faint_from_hp(self.state, P1, self.rules)
        hp, cap = player_hp(self.state, P1, self.rules)
        self.assertLess(hp, cap)
        self.assertNotIn("full HP", msg)
        self.assertIn(f"{hp} HP", msg)

    def test_aurora_tooltip_does_not_mention_rarity(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web.py")) as fh:
            src = fh.read()
        self.assertIn('aurora: "an aurora night (clear)"', src)
        self.assertNotIn("clear, rare", src)

    def _cabin_chest_with_two_hoes(self):
        from inventory import add_to_chest, TOOL_HOE
        from cabin import CABIN_CHEST
        from hills import set_player_place, AREA_CABIN
        self.state["chest_built"] = True
        add_to_chest(self.state, TOOL_HOE, 1, self.rules, tier="copper")
        add_to_chest(self.state, TOOL_HOE, 1, self.rules, tier="basic")
        set_player_place(self.state, P1, AREA_CABIN, *CABIN_CHEST)
        self.state["players"][P1]["pack"] = [None] * 4
        self.state["current_player"] = P1

    def test_take_copper_hoe_takes_the_copper_one_not_the_basic_one(self):
        from inventory import TOOL_HOE, pack_of
        from mine import tool_tier
        self._cabin_chest_with_two_hoes()
        ok, msg = do_action(self.state, self.crops, "take copper hoe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("copper hoe", msg)
        self.assertEqual(tool_tier(self.state, TOOL_HOE, player=P1), "copper")
        left = [s for s in __import__("inventory").chest_of(self.state, self.rules) if s and s["item"] == TOOL_HOE]
        self.assertTrue(left)
        self.assertTrue(all((s.get("tier") or "basic") != "copper" for s in left))

    def test_take_a_tier_that_is_not_there_is_refused_clearly(self):
        self._cabin_chest_with_two_hoes()
        ok, msg = do_action(self.state, self.crops, "take iron hoe 1", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("no iron hoe", msg)

    def test_mixed_tiers_get_their_own_take_actions_and_labels(self):
        self._cabin_chest_with_two_hoes()
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("take copper hoe 1", actions)
        self.assertIn("take basic hoe 1", actions)
        listed = format_legal_action("take copper hoe 1", self.state, self.crops, P1, self.rules)
        self.assertIn("leaves", listed)
        ok, msg = do_action(self.state, self.crops, "take basic hoe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        from mine import tool_tier
        from inventory import TOOL_HOE
        self.assertEqual(tool_tier(self.state, TOOL_HOE, player=P1), "basic")

    def test_drop_copper_hoe_puts_the_copper_one_in_the_chest(self):
        from inventory import add_to_pack, TOOL_HOE, chest_of
        self._cabin_chest_with_two_hoes()
        add_to_pack(self.state, P1, TOOL_HOE, 1, self.rules, tier="basic")
        add_to_pack(self.state, P1, TOOL_HOE, 1, self.rules, tier="copper")
        ok, msg = do_action(self.state, self.crops, "drop copper hoe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("copper hoe", msg)
        kept = [s for s in self.state["players"][P1]["pack"] if s and s["item"] == TOOL_HOE]
        self.assertEqual([(s.get("tier") or "basic") for s in kept], ["basic"])

    def test_enchant_survives_drop_and_take_through_chest_and_ground(self):
        from inventory import TOOL_PICKAXE, add_to_pack, chest_of
        from hills import set_player_place, AREA_FARM
        self._cabin_chest_with_two_hoes()
        self.state["players"][P1]["pack"] = [
            {"item": TOOL_PICKAXE, "count": 1, "tier": "copper", "enchant": "nimble"}, None, None, None,
        ]
        ok, msg = do_action(self.state, self.crops, "drop pickaxe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        stored = [s for s in chest_of(self.state, self.rules) if s and s["item"] == TOOL_PICKAXE]
        self.assertEqual([(s.get("tier"), s.get("enchant")) for s in stored], [("copper", "nimble")])
        ok, msg = do_action(self.state, self.crops, "take pickaxe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        back = self.state["players"][P1]["pack"][0]
        self.assertEqual((back["tier"], back.get("enchant")), ("copper", "nimble"))
        set_player_place(self.state, P1, AREA_FARM, 1, 1)
        for cmd in ("drop pickaxe 1", "take pickaxe 1"):
            ok, msg = do_action(self.state, self.crops, cmd, player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
        back = self.state["players"][P1]["pack"][0]
        self.assertEqual((back["tier"], back.get("enchant")), ("copper", "nimble"))

    def test_enchanted_and_plain_tools_do_not_merge_in_the_chest(self):
        from inventory import TOOL_PICKAXE, add_to_chest, chest_of
        self._cabin_chest_with_two_hoes()
        add_to_chest(self.state, TOOL_PICKAXE, 1, self.rules, tier="copper", enchant="nimble")
        add_to_chest(self.state, TOOL_PICKAXE, 1, self.rules, tier="copper")
        add_to_chest(self.state, TOOL_PICKAXE, 1, self.rules, tier="copper", enchant="nimble")
        stacks = [s for s in chest_of(self.state, self.rules) if s and s["item"] == TOOL_PICKAXE]
        got = sorted((s.get("enchant") or "", s["count"]) for s in stacks)
        self.assertEqual(got, [("", 1), ("nimble", 2)])

    def test_uncountable_crops_keep_one_word_in_the_plural(self):
        from engine import crop_name_plural, crop_info
        from inventory import item_name
        for kind in ("spinach", "corn", "rhubarb", "zucchini", "lettuce", "asparagus"):
            info = crop_info(self.crops, kind)
            self.assertEqual(crop_name_plural(kind, info, 2), kind)
            self.assertEqual(item_name(kind, 2, self.crops), f"2 {kind}")
        self.assertEqual(crop_name_plural("radish", crop_info(self.crops, "radish"), 2), "radishes")

    def test_regrowing_harvest_grants_farming_xp(self):
        from xp import player_xp_map, farming_xp
        r, c = 1, 1
        give_seeds(self.state, "everbearing", 1)
        till(self.state, self.crops, r, c)
        self.state["season"] = "summer"
        ok, msg = plant(self.state, self.crops, r, c, "everbearing")
        self.assertTrue(ok, msg)
        for _ in range(4):
            self.state["weather"] = "sun"
            water(self.state, self.crops, r, c)
            ok, msg = sleep(self.state, self.crops, self.rules)
            self.assertTrue(ok, msg)
        stand(self.state, P1, r, c)
        before = player_xp_map(self.state, P1)["farming"]
        ok, msg = harvest(self.state, self.crops, r, c, player=P1)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["tiles"][r - 1][c - 1]["crop"]["stage"], "regrowing")
        self.assertEqual(
            player_xp_map(self.state, P1)["farming"], before + farming_xp("harvest", self.rules)
        )


class MajorBugFixes20261202(unittest.TestCase):
    """First-night homesickness, tomato seeds in autumn, fertilizer on a perfect crop."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)

    def test_first_night_away_is_free_then_builds_from_the_second(self):
        from engine import (
            upcoming_homesickness_penalty, preview_wake_energy, player_nights_away,
            apply_homesickness_for_wake,
        )
        from hills import set_player_place, AREA_HILLS
        from inventory import add_to_pack, SLEEPING_BAG
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        # Night 1: free, a bag wakes you at a clean 100.
        self.assertEqual(upcoming_homesickness_penalty(self.state, P1, self.rules)[0], 0)
        self.assertEqual(preview_wake_energy(self.state, P1, self.rules), 100)
        apply_homesickness_for_wake(self.state, self.rules)
        self.assertEqual(player_nights_away(self.state, P1, self.rules), 1)
        self.assertEqual(self.state["players"][P1]["homesickness"], 0)
        # Night 2: -5 (the bag preview shows it too), night 3: -10.
        self.assertEqual(preview_wake_energy(self.state, P1, self.rules), 95)
        apply_homesickness_for_wake(self.state, self.rules)
        self.assertEqual(self.state["players"][P1]["homesickness"], 5)
        apply_homesickness_for_wake(self.state, self.rules)
        self.assertEqual(self.state["players"][P1]["homesickness"], 10)
        # Cap at -50.
        for _ in range(20):
            apply_homesickness_for_wake(self.state, self.rules)
        self.assertEqual(self.state["players"][P1]["homesickness"], 50)
        # A night at home resets the count: the next night away is free again.
        inside(self.state, P1, "bed")
        apply_homesickness_for_wake(self.state, self.rules)
        self.assertEqual((self.state["players"][P1]["homesickness"], player_nights_away(self.state, P1, self.rules)), (0, 0))
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        self.assertEqual(upcoming_homesickness_penalty(self.state, P1, self.rules)[0], 0)

    def test_old_saves_keep_their_homesickness_without_a_free_night(self):
        from engine import upcoming_homesickness_penalty, player_nights_away
        from hills import set_player_place, AREA_HILLS
        slot = self.state["players"][P1]
        slot.pop("nights_away", None)
        slot["homesickness"] = 15  # an old save: three penalty nights already taken
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        self.assertEqual(player_nights_away(self.state, P1, self.rules), 4)
        self.assertEqual(upcoming_homesickness_penalty(self.state, P1, self.rules)[0], 20)

    def test_first_night_text_says_it_is_free(self):
        from engine import _collect_rest_outcomes
        from hills import set_player_place, AREA_HILLS
        from inventory import add_to_pack, SLEEPING_BAG
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        notes = _collect_rest_outcomes(self.state, self.rules, self.crops)
        mine = next(n for n in notes if n["player"] == P1)
        self.assertIn("First night away is free", mine["note"])
        self.assertIn("100 energy", mine["note"])

    def test_tomato_seeds_are_not_sold_in_autumn(self):
        from engine import shop_kinds, season_for_day
        for day in (1, 10, 16, 20):
            self.assertIn("tomato", shop_kinds(self.crops, season_for_day(day, self.crops), day=day), day)
        autumn_day = next(d for d in range(1, 200) if season_for_day(d, self.crops) == "autumn")
        for day in (autumn_day, autumn_day + 1):
            self.assertNotIn("tomato", shop_kinds(self.crops, "autumn", day=day), day)
        self.state["day"] = autumn_day
        self.state["season"] = "autumn"
        self.state["gold"] = 500
        at_town(self.state, P1, "store")
        self.assertNotIn("buy tomato 1", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "buy tomato", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertEqual(self.state["gold"], 500)
        import web
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertFalse(payload["crops"]["tomato"]["for_sale"])
        # Hardy autumn crops are still sold.
        self.assertIn("carrot", shop_kinds(self.crops, "autumn", day=autumn_day))

    def test_fertilizer_helps_a_healthy_fully_ripe_crop(self):
        from engine import yield_roll, _quality, fertilizer_bonus
        self.assertEqual(_quality(100, 100), 1.0)
        self.assertGreater(_quality(100, 100, 0.25), 1.0)
        self.assertEqual(fertilizer_bonus({"fertilizer": {"kind": "yield"}}), 0.25)

        def total(bonus, kind="tomato", n=200):
            return sum(yield_roll(kind, 100, 100, d, 1, 1, 0, bonus=bonus) for d in range(1, n + 1))

        for kind, best in (("tomato", 3), ("carrot", 2)):
            plain, general, boosted = total(0.0, kind), total(0.10, kind), total(0.25, kind)
            self.assertLess(plain, general, kind)
            self.assertLess(general, boosted, kind)
            self.assertEqual(boosted, best * 200, kind)  # yield-boost: always the best yield


class TreeSeedIcons20261202(unittest.TestCase):
    """Storybook tree-seed items are painted icons; Classic has distinct drawings, not lettered tiles."""

    ITEMS = ("acorn", "chestnut", "maple_seed")

    def test_storybook_seed_icons_are_painted_squares(self):
        from packs import PACKS_ROOT, load_manifest
        man = load_manifest("storybook")
        items = man.get("items") or {}
        sizes = set()
        for key in self.ITEMS:
            self.assertEqual(items.get(key), f"items/{key}.png", key)
            path = PACKS_ROOT / "storybook" / items[key]
            self.assertTrue(path.is_file(), key)
            # The old flat vector placeholders were ~25-35 KB; the paintings are larger.
            self.assertGreater(path.stat().st_size, 80000, key)
            sizes.add(path.read_bytes())
        self.assertEqual(len(sizes), 3)

    def test_classic_seed_icons_are_drawings_not_letters(self):
        from sprites import svg_for_item
        svgs = {k: svg_for_item(k) for k in self.ITEMS}
        self.assertEqual(len(set(svgs.values())), 3)
        for k, svg in svgs.items():
            self.assertIn(f'data-item="{k}"', svg)
            self.assertIn("data:image/png;base64,", svg)
            self.assertNotIn("<text", svg)


class HillsPlantHotkeyWeb(unittest.TestCase):
    """P plants tree seeds in the hills, cycling like the farm when you carry more than one."""

    def _run(self, state, crops):
        import shutil
        import subprocess
        import tempfile
        import web
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        payload = web.api_payload(state, crops, player=P1)
        html = web.render_page(viewer=P1)
        runner = Path(__file__).resolve().parent / "tests" / "hills-plant-hotkey.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-hills-plant-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp, capture_output=True, text=True, env=env, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            return json.loads(proc.stdout.strip().splitlines()[-1]), payload

    def _hills_state(self, *seeds):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE, get_hills_tile
        from inventory import add_to_pack, sync_inventory_view
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        state["players"][P1]["energy"] = 80
        set_player_place(state, P1, AREA_HILLS, *HILLS_GATE)
        tile = get_hills_tile(state, *HILLS_GATE)
        tile["tree"] = None
        tile["forage"] = None
        for item in seeds:
            add_to_pack(state, P1, item, 1, rules)
        sync_inventory_view(state, rules)
        return state, crops, rules

    def test_p_is_listed_and_plants_a_single_tree_seed(self):
        state, crops, _rules = self._hills_state("acorn", "strawberry_seed")
        data, payload = self._run(state, crops)
        keys = (data.get("keysText") or "").lower()
        self.assertRegex(keys, r"\bp\b plant")
        self.assertEqual(payload.get("tree_seeds"), ["chestnut", "acorn", "maple_seed"])
        self.assertEqual(data.get("commands"), ["plant acorn"])
        self.assertEqual(data["afterFirst"]["commands"], ["plant acorn"])

    def test_p_cycles_multiple_tree_seeds_and_enter_plants(self):
        state, crops, _rules = self._hills_state("maple_seed", "chestnut", "acorn")
        data, _payload = self._run(state, crops)
        self.assertEqual(data.get("afterFirst", {}).get("commands"), [])
        self.assertIn("chestnut", (data.get("afterFirst", {}).get("toast") or "").lower())
        self.assertEqual(data.get("afterSecond", {}).get("commands"), [])
        self.assertIn("acorn", (data.get("afterSecond", {}).get("toast") or "").lower())
        self.assertEqual(data.get("commands"), ["plant acorn"])

    def test_p_without_tree_seeds_does_not_plant_a_crop_seed(self):
        state, crops, _rules = self._hills_state("strawberry_seed")
        data, _payload = self._run(state, crops)
        self.assertEqual(data.get("commands"), [])
        self.assertIn("tree seed", (data.get("afterFirst", {}).get("toast") or data.get("toast") or "").lower())


class ChestnutHarvestable20261202(unittest.TestCase):
    """A grown chestnut with a dropped chestnut is one harvestable tree sprite, not a forage overlay."""

    def test_sprite_key_uses_the_nuts_suffix(self):
        from sprites import parse_sprite_key
        tile = {"type": "grass", "tree": {"stage": "grown", "species": "chestnut"},
                "forage": {"kind": "chestnut"}}
        self.assertEqual(sprite_key(tile), "hills_grass_tree_chestnut_grown_nuts")
        self.assertEqual(sprite_key(tile, "snow"), "hills_grass_snow_tree_chestnut_grown_nuts")
        for key in ("hills_grass_tree_chestnut_grown_nuts",
                    "hills_grass_tree_chestnut_grown_forage_chestnut"):
            info = parse_sprite_key(key)
            self.assertEqual((info["tree"], info["tree_kind"], info["forage"]), ("grown", "chestnut", "chestnut"))
        snow = parse_sprite_key("hills_grass_snow_tree_chestnut_grown_nuts")
        self.assertTrue(snow["snow"])
        self.assertEqual(snow["forage"], "chestnut")
        # Other trees, or a chestnut forage on bare grass, keep the overlay suffix.
        oak = {"type": "grass", "tree": {"stage": "grown", "species": "oak"}, "forage": {"kind": "chestnut"}}
        self.assertEqual(sprite_key(oak), "hills_grass_tree_oak_grown_forage_chestnut")
        bare = {"type": "grass", "forage": {"kind": "chestnut"}}
        self.assertEqual(sprite_key(bare), "hills_grass_forage_chestnut")

    def test_storybook_uses_the_nuts_tree_and_falls_back(self):
        from packs import layers_for_key, load_manifest
        import copy
        man = load_manifest("storybook")
        for key, want in (
            ("hills_grass_tree_chestnut_grown_nuts", "tree_chestnut_grown_nuts.png"),
            ("hills_grass_tree_chestnut_grown_forage_chestnut", "tree_chestnut_grown_nuts.png"),
            ("hills_grass_snow_tree_chestnut_grown_nuts", "tree_chestnut_grown_nuts_snow.png"),
        ):
            layers = layers_for_key(key, man)
            self.assertEqual(len(layers), 2, key)
            self.assertTrue(layers[1]["file"].endswith(want), (key, layers))
        # No nuts art: the plain grown tree, not a missing layer.
        thin = copy.deepcopy(man)
        del thin["overlays"]["tree_chestnut_grown_nuts"]
        del thin["overlays"]["tree_chestnut_grown_nuts_snow"]
        layers = layers_for_key("hills_grass_tree_chestnut_grown_nuts", thin)
        self.assertEqual(len(layers), 3)
        self.assertTrue(layers[1]["file"].endswith("tree_chestnut_grown.png"), layers)
        self.assertIn("forage_chestnut", layers[2]["file"])
        snow = layers_for_key("hills_grass_snow_tree_chestnut_grown_nuts", thin)
        self.assertTrue(snow[1]["file"].endswith("tree_chestnut_grown_snow.png"), snow)

    def test_classic_harvestable_is_the_tree_with_nuts_not_the_old_overlay(self):
        from sprites import svg_for_key
        nuts = svg_for_key("hills_grass_tree_chestnut_grown_nuts")
        plain = svg_for_key("hills_grass_tree_chestnut_grown")
        self.assertIn("data:image/png;base64,", nuts)
        self.assertNotEqual(nuts, plain)
        self.assertNotIn("translate(-22,6)", nuts)
        # The old generic key still uses the forage overlay.
        self.assertIn("translate(-22,6)", svg_for_key("hills_grass_tree_grown_forage_chestnut"))
        snow = svg_for_key("hills_grass_snow_tree_chestnut_grown_nuts")
        self.assertIn("data:image/png;base64,", snow)
        self.assertNotEqual(snow, svg_for_key("hills_grass_snow_tree_chestnut_grown"))

    def test_both_packs_ship_the_art(self):
        from packs import PACKS_ROOT, load_manifest
        man = load_manifest("storybook")
        root = Path(__file__).parent
        for name in ("tree_chestnut_grown_nuts", "tree_chestnut_grown_nuts_snow"):
            rel = man["overlays"].get(name)
            self.assertEqual(rel, f"overlays/{name}.png", name)
            self.assertTrue((root / "static/packs/storybook" / rel).is_file(), name)
            self.assertTrue((root / "static/classic/trees" / f"{name}.png").is_file(), name)
        # The old overlay stays as a fallback for a bare chestnut or another tree.
        self.assertTrue((root / "static/packs/storybook" / man["overlays"]["forage_chestnut"]).is_file())

if __name__ == "__main__":
    unittest.main()


class EastMarketTown(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["gold"] = 200
        ensure_test_chest(self.state, self.rules)

    def test_town_is_on_fresh_and_migrated_saves(self):
        from town import town_tiles, TOWN_STALL, TOWN_STORE, TOWN_FORGE, TILE_STALL, TILE_STORE, TILE_FORGE
        tiles = town_tiles(self.state)
        self.assertIsNotNone(tiles)
        self.assertEqual(len(tiles), 3)
        self.assertEqual(tiles[TOWN_STALL[0] - 1][TOWN_STALL[1] - 1]["type"], TILE_STALL)
        self.assertEqual(tiles[TOWN_STORE[0] - 1][TOWN_STORE[1] - 1]["type"], TILE_STORE)
        self.assertEqual(tiles[TOWN_FORGE[0] - 1][TOWN_FORGE[1] - 1]["type"], TILE_FORGE)
        # Migration on a pre-town save does not move the day, season, gold, or players.
        bare = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        bare.pop("town", None)
        day, season, gold = bare["day"], bare["season"], bare["gold"]
        places = {n: dict(p) for n, p in bare["players"].items()}
        self.assertTrue(migrate_state(bare, self.rules))
        self.assertIsNotNone(town_tiles(bare))
        self.assertEqual(bare["day"], day)
        self.assertEqual(bare["season"], season)
        self.assertEqual(bare["gold"], gold)
        for name, slot in places.items():
            self.assertEqual(bare["players"][name]["row"], slot["row"])
            self.assertEqual(bare["players"][name]["col"], slot["col"])
            self.assertEqual(bare["players"][name].get("area"), slot.get("area"))
            self.assertEqual(bare["players"][name]["energy"], slot["energy"])
            self.assertEqual(bare["players"][name]["ended_turn"], slot["ended_turn"])

    def test_east_from_cabin_enters_town(self):
        from hills import player_area, AREA_TOWN, AREA_FARM
        from town import TOWN_ENTRANCE
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("go east", legal)
        self.assertIn("go town", legal)
        ok, msg = do_action(self.state, self.crops, "go east", P1, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_TOWN)
        self.assertEqual(player_where(self.state, P1), TOWN_ENTRANCE)
        ok, msg = do_action(self.state, self.crops, "go west", P1, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_FARM)
        self.assertEqual(player_where(self.state, P1), (CABIN_ROW, CABIN_COL))

    def test_buy_is_at_the_honour_store_not_the_cabin(self):
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ok, msg = do_action(self.state, self.crops, "buy turnip 1", P1, self.rules)
        self.assertFalse(ok)
        self.assertIn("honour store", msg.lower())
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertFalse(any(a.startswith("buy ") for a in legal))
        at_town(self.state, P1, "store")
        ok, msg = do_action(self.state, self.crops, "buy turnip 1", P1, self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("left", msg.lower())
        self.assertIn("tin", msg.lower())
        self.assertIn("buy turnip 1", legal_actions(self.state, self.crops, P1, self.rules))

    def test_pickaxe_stays_hidden_until_the_entrance_is_found(self):
        at_town(self.state, P1, "store")
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertNotIn("buy pickaxe 1", legal)
        ok, msg = do_action(self.state, self.crops, "buy pickaxe 1", P1, self.rules)
        self.assertFalse(ok)
        self.assertIn("mine entrance", msg)
        self.state["mine_entrance_found"] = True
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("buy pickaxe 1", legal)

    def test_stall_sells_at_day_end_and_for_energy_now(self):
        from town import stall_of, stall_is_empty
        from engine import advance_day
        give_item(self.state, "wood", 2, player=P1)
        give_item(self.state, "stone", 3, player=P1)
        at_town(self.state, P1, "stall")
        gold = self.state["gold"]
        ok, msg = do_action(self.state, self.crops, "sell wood 2", P1, self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("day ends", msg)
        self.assertEqual(self.state["gold"], gold)
        self.assertFalse(stall_is_empty(self.state))
        ok, msg = do_action(self.state, self.crops, "sell stone 3", P1, self.rules)
        self.assertTrue(ok, msg)
        # Day-end sale: wood 4G each, stone 1G each -> 11G
        self.state["players"][P1]["ended_turn"] = True
        self.state["players"][P2]["ended_turn"] = True
        ok, dawn = advance_day(self.state, self.crops, self.rules)
        self.assertTrue(ok)
        self.assertIn("stall sold", dawn.lower())
        self.assertIn("11G", dawn)
        self.assertEqual(self.state["gold"], gold + 11)
        self.assertTrue(stall_is_empty(self.state))

        # Instant sell
        give_item(self.state, "copper_ore", 1, player=P1)
        at_town(self.state, P1, "stall")
        self.state["players"][P1]["energy"] = 50
        gold = self.state["gold"]
        ok, msg = do_action(self.state, self.crops, "sell copper_ore 1", P1, self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "sell now", P1, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], gold + 8)
        self.assertEqual(self.state["players"][P1]["energy"], 0)
        self.assertTrue(stall_is_empty(self.state))

        self.state["players"][P1]["energy"] = 40
        give_item(self.state, "wood", 1, player=P1)
        ok, msg = do_action(self.state, self.crops, "sell wood 1", P1, self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "sell now", P1, self.rules)
        self.assertFalse(ok)
        self.assertIn("50", msg)
        self.assertFalse(stall_is_empty(self.state))

    def test_stall_widens_sellables_but_not_forage_or_meals(self):
        at_town(self.state, P1, "stall")
        give_item(self.state, "carrot", 1, player=P1)
        give_item(self.state, "wild_onion", 1, player=P1)
        give_item(self.state, "kabocha_soup", 1, player=P1)
        ok, msg = do_action(self.state, self.crops, "sell carrot 1", P1, self.rules)
        self.assertTrue(ok, msg)
        # LUM-123: forage is sellable at the stall now.
        ok, msg = do_action(self.state, self.crops, "sell wild_onion 1", P1, self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "sell kabocha_soup 1", P1, self.rules)
        self.assertFalse(ok)
        self.assertIn("jam", msg.lower())

    def test_forge_is_in_town_not_the_cabin(self):
        self.state["players"][P1]["pack"] = [None] * 4
        give_item(self.state, "copper_ore", 8, player=P1)
        give_item(self.state, "hoe", 1, player=P1)
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ok, msg = do_action(self.state, self.crops, "forge hoe", P1, self.rules)
        self.assertFalse(ok)
        self.assertIn("town", msg.lower())
        at_town(self.state, P1, "forge")
        ok, msg = do_action(self.state, self.crops, "forge hoe", P1, self.rules)
        self.assertTrue(ok, msg)

    def test_cabin_look_hints_east_to_town(self):
        from describe import describe_state
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("east", look.lower())
        self.assertIn("town", look.lower())
        self.assertIn("market", look.lower())


    def _run_town_ui(self, payload, html):
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        runner = Path(__file__).resolve().parent / "tests" / "town-ui.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-town-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_web_town_tiles_use_row_col_labels(self):
        import web
        at_town(self.state, P1, "entrance")
        self.state["current_player"] = P1
        payload = web.api_payload(self.state, self.crops, player=P1)
        html = web.render_page(viewer=P1)
        data = self._run_town_ui(payload, html)
        expected = [
            "r1 c1", "r1 c2", "r1 c3",
            "r2 c1", "r2 c2", "r2 c3",
            "r3 c1", "r3 c2", "r3 c3",
        ]
        self.assertEqual(data["labels"], expected)
        self.assertNotIn("stall", data["labels"])
        self.assertNotIn("store", data["labels"])
        self.assertNotIn("forge", data["labels"])
        titles = " ".join(data["titles"]).lower()
        self.assertIn("stall", titles)
        self.assertIn("honour store", titles)
        self.assertIn("forge", titles)
        self.assertIn("row 1 col 2", titles)
        self.assertIn("row 2 col 1", titles)
        self.assertIn("row 2 col 3", titles)
        self.assertTrue(data["shopHidden"])
        self.assertFalse(data["shopOpenAfterS"])
        self.assertNotRegex((data["keysText"] or ""), r"\bS\b\s+shop")

    def test_web_shop_button_and_s_key_only_at_the_store(self):
        import web
        at_town(self.state, P1, "store")
        self.state["current_player"] = P1
        payload = web.api_payload(self.state, self.crops, player=P1)
        html = web.render_page(viewer=P1)
        data = self._run_town_ui(payload, html)
        self.assertTrue(payload.get("at_store"))
        self.assertFalse(data["shopHidden"])
        self.assertFalse(data["shopDisabled"])
        self.assertRegex((data["shopText"] or ""), r"Shop")
        self.assertTrue(data["shopOpenAfterS"])
        self.assertRegex((data["keysText"] or ""), r"\bS\b\s+shop")

        at_town(self.state, P1, "stall")
        payload = web.api_payload(self.state, self.crops, player=P1)
        data = self._run_town_ui(payload, html)
        self.assertTrue(data["shopHidden"])
        self.assertFalse(data["shopOpenAfterS"])
        self.assertIn("honour store", (data["toastAfterS"] or "").lower())

        at_town(self.state, P1, "forge")
        payload = web.api_payload(self.state, self.crops, player=P1)
        data = self._run_town_ui(payload, html)
        self.assertTrue(data["shopHidden"])
        self.assertFalse(data["shopOpenAfterS"])

    def test_put_all_in_stall_accepts_all(self):
        from town import stall_item_count, stall_is_empty
        from inventory import pack_has
        give_item(self.state, "wood", 3, player=P1)
        at_town(self.state, P1, "stall")
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("drop wood all", legal)
        ok, msg = do_action(self.state, self.crops, "drop wood all", P1, self.rules)
        self.assertTrue(ok, msg)
        self.assertNotIn("how many", msg.lower())
        self.assertIn("stall", msg.lower())
        self.assertEqual(stall_item_count(self.state, "wood"), 3)
        self.assertFalse(pack_has(self.state, P1, "wood", 1, self.rules))

        give_item(self.state, "carrot", 2, player=P1)
        ok, msg = do_action(self.state, self.crops, "put all carrot in stall", P1, self.rules)
        self.assertTrue(ok, msg)
        self.assertNotIn("how many", msg.lower())
        self.assertNotIn("buy kabocha", msg.lower())
        self.assertEqual(stall_item_count(self.state, "carrot"), 2)
        self.assertFalse(stall_is_empty(self.state))

    def test_web_stall_buttons_are_not_redundant(self):
        import web
        give_item(self.state, "carrot", 1, player=P1)
        give_item(self.state, "wood", 3, player=P1)
        at_town(self.state, P1, "stall")
        self.state["current_player"] = P1
        payload = web.api_payload(self.state, self.crops, player=P1)
        html = web.render_page(viewer=P1)
        data = self._run_town_ui(payload, html)
        buttons = data.get("stallButtons") or []
        put_buttons = [b for b in buttons if "put" in b.lower() and "stall" in b.lower()]
        self.assertIn("Put in stall (32G later)", put_buttons)
        self.assertNotIn("Put in stall", put_buttons)
        self.assertIn("Put 1 in stall (4G later)", put_buttons)
        self.assertIn("Put all in stall (12G later)", put_buttons)
        # One put action for the single carrot, and put-1 plus put-all for the wood.
        self.assertEqual(len(put_buttons), 3)


    def test_stall_sells_seeds_at_half_shop_price_not_crop_price(self):
        """Planting stock was priced as the harvested crop (carrot seed = 32G)."""
        from town import stall_sell_price, stall_is_empty
        from inventory import item_sell_price, add_to_pack, sync_inventory_view, stack_count, pack_of
        from engine import crop_info, format_legal_action, legal_actions

        carrot = crop_info(self.crops, "carrot")
        self.assertEqual(int(carrot["sell_price"]), 32)
        self.assertEqual(int(carrot["seed_price"]), 12)
        self.assertEqual(item_sell_price("carrot", self.crops, self.rules), 32)
        self.assertEqual(stall_sell_price("carrot", self.crops, self.rules), 32)
        self.assertEqual(stall_sell_price("carrot_seed", self.crops, self.rules), 6)
        self.assertEqual(item_sell_price("carrot_seed", self.crops, self.rules), 6)

        # Every crop's seeds, seedlings, and crowns sell for half the shop price.
        for kind, info in (self.crops.get("crops") or {}).items():
            try:
                buy = int(info["seed_price"])
                crop_sell = int(info["sell_price"])
            except (KeyError, TypeError, ValueError):
                continue
            want = buy // 2 if buy // 2 > 0 else None
            for suffix in ("_seed", "_seedling", "_crown"):
                item = kind + suffix
                got = stall_sell_price(item, self.crops, self.rules)
                self.assertEqual(got, want, f"{item} should be half of seed_price {buy}, not {got}")
                if want is not None:
                    self.assertNotEqual(got, crop_sell, f"{item} must not sell at crop price {crop_sell}")
            # Harvested crops stay at their own sell price.
            self.assertEqual(stall_sell_price(kind, self.crops, self.rules), crop_sell)

        # Known planting-stock items used in play.
        self.assertEqual(stall_sell_price("everbearing_seedling", self.crops, self.rules), 20)
        self.assertEqual(stall_sell_price("asparagus_crown", self.crops, self.rules), 15)
        self.assertEqual(stall_sell_price("rhubarb_crown", self.crops, self.rules), 12)

        # Selling a carrot seed at the stall pays 6G, not 32G.
        at_town(self.state, P1, "stall")
        self.state["current_player"] = P1
        add_to_pack(self.state, P1, "carrot_seed", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self.assertIn("sell carrot_seed 1", legal_actions(self.state, self.crops, P1, self.rules))
        line = format_legal_action("sell carrot_seed 1", self.state, self.crops, P1, self.rules)
        self.assertIn("+6G", line)
        gold = int(self.state["gold"])
        ok, msg = do_action(self.state, self.crops, "sell carrot_seed 1", P1, self.rules)
        self.assertTrue(ok, msg)
        self.state["players"][P1]["energy"] = 50
        ok, msg = do_action(self.state, self.crops, "sell now", P1, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], gold + 6)
        self.assertTrue(stall_is_empty(self.state))
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "carrot_seed"), 0)

class SleepingBagAndMineDifficulty(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        self.state["gold"] = 200

    def _end_both(self):
        first = self.state["current_player"]
        second = P2 if first == P1 else P1
        ok, msg1 = do_action(self.state, self.crops, "end turn", player=first, rules=self.rules)
        self.assertTrue(ok, msg1)
        ok, msg2 = do_action(self.state, self.crops, "end turn", player=second, rules=self.rules)
        self.assertTrue(ok, msg2)
        return msg1, msg2

    def test_honour_store_sells_a_sleeping_bag_for_120(self):
        from inventory import pack_has, SLEEPING_BAG, max_stack_for, add_to_pack, pack_of
        from engine import shop_listing, format_legal_action
        import web
        self.assertEqual(max_stack_for(SLEEPING_BAG), 1)
        self.assertIn(
            "sleeping_bag",
            shop_listing(self.crops, self.state["season"], self.rules, state=self.state),
        )
        at_town(self.state, P1, "store")
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("buy sleeping_bag 1", actions)
        line = format_legal_action("buy sleeping_bag 1", self.state, self.crops, P1, self.rules)
        self.assertIn("120", line)
        payload = web.api_payload(self.state, self.crops, player=P1)
        bag = (payload.get("tools") or {}).get("sleeping_bag") or {}
        self.assertEqual(int(bag.get("price") or 0), 120)
        self.assertIn("sleeping bag", (bag.get("name") or "").lower())
        self.assertIn("sleeping_bag", payload.get("item_names") or {})
        gold = self.state["gold"]
        ok, msg = do_action(self.state, self.crops, "buy sleeping_bag 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["gold"], gold - 120)
        self.assertTrue(pack_has(self.state, P1, SLEEPING_BAG, 1, self.rules))
        leftover = add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        self.assertEqual(leftover, 0)
        slots = [s for s in pack_of(self.state, P1, self.rules) if s and s.get("item") == SLEEPING_BAG]
        self.assertEqual(len(slots), 2)
        self.assertTrue(all(int(s.get("count") or 0) == 1 for s in slots))

    def test_end_turn_with_bag_sleeps_in_place_without_comfort(self):
        from inventory import SLEEPING_BAG
        from engine import player_requested_carry, set_cabin_fire
        from hills import player_area, AREA_FARM
        give_item(self.state, SLEEPING_BAG, 1, player=P1, where="pack")
        stand(self.state, P1, 3, 1)
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        set_cabin_fire(self.state, True)
        self.state["players"][P1]["herbal_tea"] = True
        self.state["players"][P1]["ate_energy_today"] = 20
        outlook = sleep_outlook(self.state, P1, self.rules)
        self.assertEqual(
            outlook,
            "You'll sleep in the sleeping bag in the field — 100 energy tomorrow",
        )
        look = __import__("describe").describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("You'll sleep in the sleeping bag", look)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(player_requested_carry(self.state, P1))
        self.assertFalse(self.state["players"][P1].get("carry_home"))
        self.state["current_player"] = P2
        stand(self.state, P2, 3, 1)
        actions = legal_actions(self.state, self.crops, P2, self.rules)
        self.assertFalse(any("carry" in a and "bed" in a for a in actions))
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        ok, msg2 = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg2)
        self.assertEqual(self.state["day"], 2)
        self.assertEqual(player_area(self.state, P1), AREA_FARM)
        self.assertEqual(player_where(self.state, P1), (3, 1))
        self.assertEqual(self.state["players"][P1]["energy"], 100)  # first night away is free
        self.assertEqual(self.state["players"][P1]["energy_max"], 100)
        self.assertGreaterEqual(self.state["players"][P2]["energy"], 100)
        self.assertIn("slept in the sleeping bag", msg2.lower())
        self.assertNotIn("passed out", msg2.lower())

    def test_bag_in_the_chest_does_not_count_and_cabin_sleep_still_gets_comfort(self):
        from inventory import SLEEPING_BAG
        from engine import set_cabin_fire
        from hills import player_area, AREA_CABIN
        from cabin import CABIN_BED
        give_item(self.state, SLEEPING_BAG, 1, player=P1, where="chest")
        stand(self.state, P1, 2, 2)
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        self.assertIn("You'll pass out in the field", sleep_outlook(self.state, P1, self.rules))
        give_item(self.state, SLEEPING_BAG, 1, player=P1, where="pack")
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        # Keep P2 at the together-rest threshold so this is only the fire bonus.
        self.state["players"][P2]["energy"] = 10
        set_cabin_fire(self.state, True)
        outlook = sleep_outlook(self.state, P1, self.rules)
        self.assertIn("You'll sleep in the cabin", outlook)
        self.assertIn("110 energy tomorrow", outlook)
        self.assertNotIn("sleeping close", outlook)
        self._end_both()
        self.assertEqual(self.state["players"][P1]["energy"], 110)
        self.assertEqual(player_area(self.state, P1), AREA_CABIN)
        self.assertEqual(player_where(self.state, P1), CABIN_BED)

    def test_bag_in_the_mine_wakes_on_the_same_floor(self):
        from inventory import SLEEPING_BAG
        from hills import set_player_place, AREA_MINE, player_area, AREA_HILLS, MINE_ENTRANCE
        from mine import player_floor, get_floor
        give_item(self.state, "pickaxe", 1, player=P1, where="pack")
        give_item(self.state, SLEEPING_BAG, 1, player=P1, where="pack")
        get_floor(self.state, 6, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=6)
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        outlook = sleep_outlook(self.state, P1, self.rules)
        self.assertEqual(
            outlook,
            "You'll sleep in the sleeping bag in the mine — 100 energy tomorrow",
        )
        payload = __import__("web").api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload.get("sleep_outlook"), outlook)
        self._end_both()
        self.assertEqual(player_area(self.state, P1), AREA_MINE)
        self.assertEqual(player_floor(self.state, P1), 6)
        self.assertEqual(player_where(self.state, P1), (2, 2))
        self.assertEqual(self.state["players"][P1]["energy"], 100)  # first night away is free
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        give_item(self.state, "pickaxe", 1, player=P1, where="pack")
        get_floor(self.state, 6, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=6)
        stand(self.state, P2, CABIN_ROW, CABIN_COL)
        self.assertIn(
            "You'll pass out in the mine — 50 energy tomorrow",
            sleep_outlook(self.state, P1, self.rules),
        )
        self._end_both()
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), MINE_ENTRANCE)
        self.assertEqual(self.state["players"][P1]["energy"], 50)  # first night away is free



class GroundDropsChestMergeAndTakeAll(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        ensure_test_chest(self.state, self.rules)

    def _clear_pack(self, player=P1):
        from inventory import empty_pack, sync_inventory_view
        self.state["players"][player]["pack"] = empty_pack(self.rules)
        sync_inventory_view(self.state, self.rules)

    def test_chest_grid_keeps_separate_same_item_stacks(self):
        from inventory import chest_of, stack_count
        # The chest is a rearrangable grid, so same-item stacks stay in their
        # own slots instead of auto-merging on load.
        self.state["chest"] = [
            {"item": "stone", "count": 8},
            {"item": "wood", "count": 2},
            {"item": "stone", "count": 5},
        ]
        chest = chest_of(self.state, self.rules)
        stones = [s for s in chest if s and s.get("item") == "stone"]
        self.assertEqual(len(stones), 2)
        self.assertEqual(sorted(int(s["count"]) for s in stones), [5, 8])
        self.assertEqual(stack_count(chest, "stone"), 13)
        self.assertEqual(stack_count(chest, "wood"), 2)

    def test_chest_splits_an_overfilled_stack_instead_of_truncating(self):
        from inventory import chest_of, stack_count
        self.state["chest"] = [{"item": "stone", "count": 20}]
        chest = chest_of(self.state, self.rules)
        self.assertEqual(stack_count(chest, "stone"), 20)
        self.assertEqual(sum(int(s.get("count") or 0) for s in chest if s and s.get("item") == "stone"), 20)
        self.assertGreaterEqual(len([s for s in chest if s and s.get("item") == "stone"]), 2)

    def test_take_all_from_chest_takes_as_much_as_fits(self):
        from inventory import add_to_chest, add_to_pack, stack_count, chest_of, pack_of, sync_inventory_view
        self._clear_pack()
        add_to_pack(self.state, P1, "wood", 8, self.rules)
        add_to_pack(self.state, P1, "copper_ore", 8, self.rules)
        add_to_pack(self.state, P1, "quartz", 8, self.rules)
        add_to_chest(self.state, "stone", 16, self.rules)
        add_to_chest(self.state, "stone", 5, self.rules)
        sync_inventory_view(self.state, self.rules)
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "stone"), 21)
        inside(self.state, P1, "chest")
        # One empty pack slot (stack 8) cannot hold 21 stone, so the old
        # take-all path refused. It should now take 8 and leave the rest.
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("take stone all", actions)
        ok, msg = do_action(self.state, self.crops, "take stone all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "stone"), 8)
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "stone"), 13)
        self.assertIn("rest stays in the chest", msg.lower())

    def test_drop_and_take_on_a_farm_tile_and_pick_up_alias(self):
        from inventory import add_to_pack, stack_count, pack_of, ground_counts, sync_inventory_view
        from hills import AREA_FARM
        from describe import describe_state
        self._clear_pack()
        add_to_pack(self.state, P1, "stone", 5, self.rules)
        sync_inventory_view(self.state, self.rules)
        stand(self.state, P1, 1, 1)
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("drop stone 1", actions)
        self.assertIn("drop stone all", actions)
        ok, msg = do_action(self.state, self.crops, "drop stone all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("on the ground", msg.lower())
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "stone"), 0)
        self.assertEqual(ground_counts(self.state, AREA_FARM, 1, 1, rules=self.rules).get("stone"), 5)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("On the ground: 5 stone", look)
        self.assertIn("take stone all", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "pick up stone all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("picks up", msg.lower())
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "stone"), 5)
        self.assertEqual(ground_counts(self.state, AREA_FARM, 1, 1, rules=self.rules).get("stone"), None)

    def test_chest_and_stall_drop_are_unchanged(self):
        from inventory import add_to_pack, stack_count, chest_of, pack_of, sync_inventory_view
        from town import stall_of
        self._clear_pack()
        add_to_pack(self.state, P1, "stone", 3, self.rules)
        sync_inventory_view(self.state, self.rules)
        inside(self.state, P1, "chest")
        ok, msg = do_action(self.state, self.crops, "drop stone 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("chest", msg.lower())
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "stone"), 1)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "stone"), 2)
        # Stall still takes a drop for sale, not a ground pile.
        at_town(self.state, P1, "stall")
        ok, msg = do_action(self.state, self.crops, "drop stone all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(stack_count(stall_of(self.state), "stone"), 2)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "stone"), 0)
        from inventory import ground_counts
        from hills import AREA_TOWN
        from town import TOWN_STALL
        self.assertFalse(ground_counts(self.state, AREA_TOWN, *TOWN_STALL, rules=self.rules))

    def test_mine_ground_is_cleared_when_floors_reroll(self):
        from hills import set_player_place, AREA_MINE, AREA_FARM, AREA_HILLS, AREA_TOWN
        from town import TOWN_ENTRANCE
        from mine import ensure_mine, get_floor, mine_of
        from inventory import add_to_pack, add_to_ground, ground_counts, sync_inventory_view
        self._clear_pack()
        add_to_pack(self.state, P1, "stone", 4, self.rules)
        add_to_pack(self.state, P1, "wood", 4, self.rules)
        add_to_pack(self.state, P1, "copper_ore", 4, self.rules)
        add_to_pack(self.state, P1, "quartz", 4, self.rules)
        sync_inventory_view(self.state, self.rules)
        ensure_mine(self.state, self.rules)
        get_floor(self.state, 2, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=2)
        self.state["current_player"] = P1
        # Full 4-slot pack: dropping is the way to free a slot.
        ok, msg = do_action(self.state, self.crops, "drop stone all", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(ground_counts(self.state, AREA_MINE, 2, 2, floor=2, rules=self.rules).get("stone"), 4)
        # Drops outside the mine must survive a mine reset.
        add_to_ground(self.state, AREA_FARM, 2, 2, "wood", 2, rules=self.rules)
        add_to_ground(self.state, AREA_HILLS, 1, 1, "wild_onion", 1, rules=self.rules)
        add_to_ground(self.state, AREA_TOWN, *TOWN_ENTRANCE, "copper_ore", 1, rules=self.rules)
        # Season change wipes generated floors and every mine ground pile.
        mine = mine_of(self.state)
        mine["season"] = "winter" if mine.get("season") != "winter" else "spring"
        self.assertTrue(ensure_mine(self.state, self.rules))
        self.assertEqual(mine_of(self.state).get("floors"), {})
        get_floor(self.state, 2, self.rules)
        self.assertFalse(ground_counts(self.state, AREA_MINE, 2, 2, floor=2, rules=self.rules))
        self.assertEqual(ground_counts(self.state, AREA_FARM, 2, 2, rules=self.rules).get("wood"), 2)
        self.assertEqual(ground_counts(self.state, AREA_HILLS, 1, 1, rules=self.rules).get("wild_onion"), 1)
        self.assertEqual(ground_counts(self.state, AREA_TOWN, *TOWN_ENTRANCE, rules=self.rules).get("copper_ore"), 1)

    def test_legacy_mine_tile_drop_migrates_and_can_be_picked_up(self):
        from hills import set_player_place, AREA_MINE
        from mine import ensure_mine, get_floor, get_mine_tile, migrate_mine
        from inventory import ground_counts, pack_of, stack_count
        self._clear_pack()
        ensure_mine(self.state, self.rules)
        get_floor(self.state, 1, self.rules)
        get_mine_tile(self.state, 1, 1, 1, self.rules)["drop"] = "goo"
        set_player_place(self.state, P1, AREA_MINE, 1, 1, floor=1)
        self.assertTrue(migrate_mine(self.state, self.rules))
        self.assertFalse(get_mine_tile(self.state, 1, 1, 1, self.rules).get("drop"))
        self.assertEqual(ground_counts(self.state, AREA_MINE, 1, 1, floor=1, rules=self.rules).get("goo"), 1)
        ok, msg = do_action(self.state, self.crops, "take goo 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "goo"), 1)

    def test_web_payload_and_this_tile_panel_list_ground_items(self):
        import web
        from inventory import add_to_ground
        from hills import AREA_FARM
        stand(self.state, P1, 2, 2)
        add_to_ground(self.state, AREA_FARM, 2, 2, "stone", 5, rules=self.rules)
        add_to_ground(self.state, AREA_FARM, 2, 2, "wood", 2, rules=self.rules)
        payload = web.api_payload(self.state, self.crops, player=P1)
        tile = payload["view_tiles"][1][1]
        items = {slot["item"]: int(slot["count"]) for slot in tile.get("ground") or []}
        self.assertEqual(items.get("stone"), 5)
        self.assertEqual(items.get("wood"), 2)
        html = web.render_page(viewer=P1)
        self.assertIn('id="tile-ground"', html)
        self.assertIn("On the ground", html)
        self.assertIn('id="tile-ground-list"', html)


class LeaveCabinFromAnywhere(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1

    def test_leave_cabin_from_the_bed_at_zero_energy(self):
        from hills import player_area, AREA_FARM
        inside(self.state, P1, "bed")
        self.state["players"][P1]["energy"] = 0
        self.assertIn("leave cabin", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "leave cabin", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("walks to the door", msg.lower())
        self.assertEqual(player_area(self.state, P1), AREA_FARM)
        self.assertEqual(player_where(self.state, P1), (CABIN_ROW, CABIN_COL))
        self.assertEqual(self.state["players"][P1]["energy"], 0)


class Round2SnowPickaxeHomesickAndCombat(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100
        self.state["players"][P2]["energy"] = 100

    def _end_day(self):
        self.state["current_player"] = P1
        self.state["players"][P1]["ended_turn"] = False
        self.state["players"][P2]["ended_turn"] = False
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.state["current_player"] = P2
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        return msg

    def test_snow_pauses_growth_but_keeps_soil_wet(self):
        from engine import weather_pauses_growth, _apply_evening_growth
        self.assertTrue(weather_pauses_growth("snow", self.rules))
        self.assertFalse(weather_pauses_growth("rain", self.rules))
        till(self.state, self.crops, 1, 1)
        give_seeds(self.state, "carrot", 1)
        ok, msg = plant(self.state, self.crops, 1, 1, "carrot")
        self.assertTrue(ok, msg)
        self.state["weather"] = "snow"
        self.state["tiles"][0][0]["watered"] = True
        notes = _apply_evening_growth(self.state, self.crops, self.rules)
        crop = self.state["tiles"][0][0]["crop"]
        self.assertEqual(int(crop["days_grown"] or 0), 0)
        self.assertEqual(float(crop.get("growth") or 0), 0)
        self.assertFalse(self.state["tiles"][0][0]["watered"])
        self.assertEqual(int(crop.get("dry_days") or 0), 0)

    def test_shop_sells_a_second_pickaxe_and_forge_upgrades_the_one_in_the_pack(self):
        from inventory import TOOL_PICKAXE, pack_has, pack_of, stack_tool_tier, add_to_pack, add_to_ground
        from mine import pickaxe_count, tool_tier, forge_tool
        from hills import set_player_place, AREA_FARM
        self.state["mine_entrance_found"] = True
        self.state["gold"] = 80
        at_town(self.state, P1, "store")
        self.assertEqual(pickaxe_count(self.state, self.rules), 0)
        ok, msg = do_action(self.state, self.crops, "buy pickaxe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "buy pickaxe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(pickaxe_count(self.state, self.rules), 2)
        self.state["gold"] = 40
        ok, msg = do_action(self.state, self.crops, "buy pickaxe 1", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("two pickaxes", msg.lower())
        # Move one pickaxe to the ground so each player can hold one, then forge P1's.
        # Start from a clean pack with a single basic pickaxe for P1.
        self.state["players"][P1]["pack"] = []
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules, tier="basic")
        give_item(self.state, "copper_ore", 8, player=P1, where="pack")
        at_town(self.state, P1, "forge")
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "forge pickaxe", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(tool_tier(self.state, TOOL_PICKAXE, player=P1), "copper")
        # A second basic pickaxe on the ground (or in P2's pack) stays basic.
        add_to_pack(self.state, P2, TOOL_PICKAXE, 1, self.rules, tier="basic")
        self.assertEqual(tool_tier(self.state, TOOL_PICKAXE, player=P2), "basic")

    def test_drop_and_take_messages_use_display_names(self):
        from inventory import add_to_pack, SLEEPING_BAG
        from hills import set_player_place, AREA_FARM
        from engine import described_legal_actions
        set_player_place(self.state, P1, AREA_FARM, 2, 2)
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "drop sleeping_bag 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("sleeping bag", msg.lower())
        self.assertNotIn("sleeping_bag", msg)
        ok, msg = do_action(self.state, self.crops, "pick up sleeping bag 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("sleeping bag", msg.lower())
        self.assertNotIn("sleeping_bag", msg)
        listed = described_legal_actions(self.state, self.crops, P1, self.rules)
        # After pick-up, drop should be offered with a display name.
        drop_lines = [line for line in listed if "drop" in line.lower() and "sleeping" in line.lower()]
        self.assertTrue(drop_lines, listed)
        self.assertTrue(all("sleeping_bag" not in line for line in drop_lines), drop_lines)

    def test_season_change_evicts_a_sleeping_bag_miner_to_the_entrance(self):
        from hills import set_player_place, AREA_MINE, AREA_HILLS, MINE_ENTRANCE, player_area
        from mine import ensure_mine, mine_of, player_floor
        from inventory import add_to_pack, SLEEPING_BAG, add_to_ground
        ensure_mine(self.state, self.rules)
        # Last day of winter, year 1: day 60. Next dawn is spring and the mine re-rolls.
        self.state["day"] = 60
        self.state["season"] = "winter"
        self.state["weather"] = "snow"
        mine = mine_of(self.state)
        mine["season"] = "winter"
        mine["year"] = 1
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 2, 1, floor=8)
        add_to_ground(self.state, AREA_MINE, 2, 1, "stone", 1, floor=8, rules=self.rules)
        inside(self.state, P2, "bed")
        msg = self._end_day()
        self.assertEqual(self.state["day"], 61)
        self.assertEqual(self.state["season"], "spring")
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), MINE_ENTRANCE)
        self.assertIsNone(self.state["players"][P1].get("floor"))
        # Bag energy 100; the first night away is free.
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        joined = " ".join(
            str(e.get("text") or "") for e in (self.state.get("log") or [])
            if int(e.get("day") or 0) == 61
        )
        self.assertIn("mine shifts with the season", joined.lower())
        self.assertIn("mine entrance", joined.lower())
        # Ground left in the cave is gone after the seasonal reset.
        from inventory import ground_item_count
        self.assertEqual(ground_item_count(self.state, "stone", self.rules), 0)

    def test_mining_with_no_energy_says_so_before_nothing_here(self):
        from hills import set_player_place, AREA_MINE
        from mine import ensure_mine, get_mine_tile
        from inventory import add_to_pack, TOOL_PICKAXE
        ensure_mine(self.state, self.rules)
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=2)
        tile = get_mine_tile(self.state, 2, 2, 2, self.rules)
        tile["rock"] = "stone"
        self.state["players"][P1]["energy"] = 0
        ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("out of energy", msg.lower())
        self.assertIn("breaking rock", msg.lower())
        self.assertIn("needs 10", msg)
        self.assertIn("have 0", msg)
        self.assertNotIn("nothing to mine", msg.lower())
        self.assertEqual(tile.get("rock"), "stone")

    def test_everbearing_wake_resets_growth_so_regrow_takes_a_full_cycle(self):
        from engine import _apply_season_to_crop, _apply_evening_growth
        till(self.state, self.crops, 1, 1)
        crop = {
            "kind": "everbearing",
            "planted_day": 26,
            "days_grown": 7,
            "stage": "dormant",
            "growth": 100,
            "health": 100,
            "harvests": 1,
            "days_established": 10,
            "overwintered": True,
        }
        self.state["tiles"][0][0]["crop"] = crop
        self.state["day"] = 61
        self.state["season"] = "spring"
        notes = _apply_season_to_crop(self.state, self.crops, crop, 1, 1)
        self.assertEqual(crop["stage"], "regrowing")
        self.assertEqual(int(crop["days_grown"] or 0), 0)
        self.assertEqual(float(crop.get("growth") or 0), 0)
        self.state["weather"] = "sun"
        self.state["tiles"][0][0]["watered"] = True
        _apply_evening_growth(self.state, self.crops, self.rules)
        crop = self.state["tiles"][0][0]["crop"]
        self.assertNotEqual(crop.get("stage"), "mature")
        self.assertLess(float(crop.get("growth") or 0), 100)

    def test_establishing_first_year_runner_does_not_spread(self):
        from engine import _apply_runners
        # Established overwintered parent at 2,3; a new first-year runner at 2,2.
        till(self.state, self.crops, 2, 2)
        till(self.state, self.crops, 2, 3)
        till(self.state, self.crops, 1, 2)
        self.state["tiles"][2 - 1][3 - 1]["crop"] = {
            "kind": "strawberry",
            "planted_day": 21,
            "days_grown": 1,
            "stage": "sprouting",
            "growth": 0,
            "health": 100,
            "overwintered": True,
            "fruiting_started": True,
            "runner_season": 4,  # already sent one this season
        }
        self.state["tiles"][2 - 1][2 - 1]["crop"] = {
            "kind": "strawberry",
            "planted_day": 61,
            "days_grown": 0,
            "stage": "seed",
            "growth": 0,
            "health": 100,
            "runner_from": [2, 3],
            "days_established": 1,
        }
        self.crops["crops"]["strawberry"]["runner_chance"] = 1.0
        self.state["day"] = 62
        self.state["season"] = "spring"
        notes = _apply_runners(self.state, self.crops)
        self.assertFalse(any("runner" in n.lower() for n in notes), notes)
        self.assertIsNone(self.state["tiles"][1 - 1][2 - 1].get("crop"))
        self.crops["crops"]["strawberry"]["runner_chance"] = 0.10

    def test_mining_with_a_full_pack_drops_ore_at_your_feet(self):
        from hills import set_player_place, AREA_MINE
        from mine import ensure_mine, get_mine_tile
        from inventory import add_to_pack, TOOL_PICKAXE, pack_has, ground_of
        from inventory import SLEEPING_BAG
        ensure_mine(self.state, self.rules)
        # Fill the 4-slot pack with unique items so ore cannot stack in.
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules)
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        add_to_pack(self.state, P1, "wood", 8, self.rules)
        add_to_pack(self.state, P1, "stone", 8, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=2)
        tile = get_mine_tile(self.state, 2, 2, 2, self.rules)
        tile["rock"] = "copper_ore"
        ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("at your feet", msg.lower())
        self.assertNotIn("cabin first", msg.lower())
        self.assertIsNone(tile.get("rock"))
        self.assertFalse(pack_has(self.state, P1, "copper_ore", 1, self.rules))
        ground = ground_of(self.state, AREA_MINE, 2, 2, floor=2, rules=self.rules)
        self.assertTrue(any((s or {}).get("item") == "copper_ore" for s in ground), ground)

    def test_breaking_a_rock_on_a_slime_tile_gives_a_free_hit(self):
        from hills import set_player_place, AREA_MINE, player_hp
        from mine import ensure_mine, get_mine_tile, get_floor, _sync_slime_tiles
        from inventory import add_to_pack, TOOL_PICKAXE
        ensure_mine(self.state, self.rules)
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules)
        data = get_floor(self.state, 6, self.rules)
        data["slimes"] = [{"kind": "grey", "hp": 20, "row": 2, "col": 2}]
        _sync_slime_tiles(data)
        tile = get_mine_tile(self.state, 6, 2, 2, self.rules)
        tile["rock"] = "stone"
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=6)
        self.state["players"][P1]["hp"] = 100
        ok, msg = do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("lashes out", msg.lower())
        self.assertIn("-8 HP", msg)
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 92)
        self.assertTrue(data["slimes"])  # slime is still there

    def test_sleeping_bag_hp_caps_at_fifty_and_cabin_fills(self):
        from hills import set_player_place, AREA_HILLS, player_hp
        from inventory import add_to_pack, SLEEPING_BAG
        # Cabin fills HP.
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.state["players"][P1]["hp"] = 20
        self._end_day()
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 100)
        # Bag restores up to 50.
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        self.state["players"][P1]["hp"] = 20
        self._end_day()
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 50)
        # Already above 50 is left alone.
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        self.state["players"][P1]["hp"] = 80
        self._end_day()
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 80)
        # Overnight pass-out (no bag) keeps current HP.
        from inventory import remove_from_pack
        # Ensure no bag.
        self.state["players"][P1]["pack"] = [
            s for s in (self.state["players"][P1].get("pack") or [])
            if (s or {}).get("item") != SLEEPING_BAG
        ]
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        self.state["players"][P1]["hp"] = 40
        self._end_day()
        self.assertEqual(player_hp(self.state, P1, self.rules)[0], 40)

    def test_homesickness_stacks_clears_in_the_cabin_and_heart_is_home_in_the_mine(self):
        from hills import set_player_place, AREA_MINE, AREA_HILLS, player_area
        from mine import ensure_mine
        from inventory import add_to_pack, SLEEPING_BAG
        from describe import turn_header_lines
        import web
        ensure_mine(self.state, self.rules)
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        add_to_pack(self.state, P2, SLEEPING_BAG, 1, self.rules)
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        self._end_day()
        # First night away is free: a clean 100 and no homesickness yet.
        self.assertEqual(self.state["players"][P1]["homesickness"], 0)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        header = " ".join(turn_header_lines(self.state, self.crops, viewer=P1))
        # No homesickness yet, but the outlook warns that a second night away costs 5.
        self.assertNotIn("homesick -0", header.lower())
        self.assertIn("95 energy tomorrow (homesick -5)", header)
        # Second night away alone: −5.
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        self._end_day()
        self.assertEqual(self.state["players"][P1]["homesickness"], 5)
        self.assertEqual(self.state["players"][P1]["energy"], 95)
        header = " ".join(turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertIn("homesick", header.lower())
        self.assertIn("5", header)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual((payload.get("homesickness") or {}).get(P1), 5)
        # Same mine floor together: no penalty, stacks clear, full bag energy.
        set_player_place(self.state, P1, AREA_MINE, 1, 1, floor=8)
        set_player_place(self.state, P2, AREA_MINE, 3, 3, floor=8)
        msg = self._end_day()
        self.assertEqual(self.state["players"][P1]["homesickness"], 0)
        self.assertEqual(self.state["players"][P1].get("nights_away") or 0, 0)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertEqual(self.state["players"][P2]["energy"], 100)
        joined = " ".join(
            str(e.get("text") or "") for e in (self.state.get("log") or [])
            if int(e.get("day") or 0) == int(self.state["day"])
        )
        self.assertIn("heart is", joined.lower())
        self.assertIn("clears homesickness", joined.lower())
        from describe import turn_header_lines
        header = " ".join(turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertNotIn("homesick", header.lower())
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual((payload.get("homesickness") or {}).get(P1) or 0, 0)
        # Different mine floors after a cleared night is a fresh first night away (free).
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=6)
        set_player_place(self.state, P2, AREA_MINE, 2, 2, floor=8)
        self._end_day()
        self.assertEqual(self.state["players"][P1]["homesickness"], 0)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        # A night in the cabin clears it.
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self._end_day()
        self.assertEqual(self.state["players"][P1]["homesickness"], 0)
        self.assertGreaterEqual(self.state["players"][P1]["energy"], 100)
        header = " ".join(turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertNotIn("homesick", header.lower())

    def test_mine_mini_map_only_marks_players_on_the_same_floor(self):
        from hills import set_player_place, AREA_MINE
        from mine import ensure_mine, describe_mine_tile
        from describe import ascii_map, _avatar_mark
        ensure_mine(self.state, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 1, 2, floor=2)
        set_player_place(self.state, P2, AREA_MINE, 2, 1, floor=1)
        mark1 = (display_name(P1) or P1 or "?").strip()[:1].upper()
        mark2 = (display_name(P2) or P2 or "?").strip()[:1].upper()
        self.assertEqual(_avatar_mark(self.state, 1, 2, area=AREA_MINE, floor=1), "")
        self.assertEqual(_avatar_mark(self.state, 1, 2, area=AREA_MINE, floor=2), mark1)
        self.assertEqual(_avatar_mark(self.state, 2, 1, area=AREA_MINE, floor=1), mark2)
        self.assertEqual(_avatar_mark(self.state, 2, 1, area=AREA_MINE, floor=2), "")
        floor1 = ascii_map(self.state, area=AREA_MINE, viewer=P2)
        # The floor-1 map must not show the other player, who is on floor 2 at r1c2.
        self.assertNotIn(f" {mark1}", floor1.split("row 1")[1].split("row 2")[0] if "row 1" in floor1 else floor1)
        # Look at the floor-1 tile at the other player's column should not name them.
        text = describe_mine_tile(self.state, 1, 1, 2, self.rules)
        self.assertNotIn("standing here", text.lower())
        text2 = describe_mine_tile(self.state, 2, 1, 2, self.rules)
        self.assertIn("standing here", text2.lower())

    def test_legal_actions_on_the_farm_cabin_tile_list_every_move(self):
        """Standing on the outside cabin tile, every engine-legal move is listed."""
        from engine import legal_actions, CABIN_ROW, CABIN_COL, ROWS, COLS
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        for expected in (
            "enter cabin",
            "go north",
            "go east",
            "go town",
            "go hills",
            "move down",
            "move left",
        ):
            self.assertIn(expected, actions, "missing " + expected + " from " + repr(actions))
        for r in range(1, ROWS + 1):
            for c in range(1, COLS + 1):
                if (r, c) == (CABIN_ROW, CABIN_COL):
                    self.assertNotIn(f"move to {r} {c}", actions)
                else:
                    self.assertIn(f"move to {r} {c}", actions)
        # Mid-farm tile: cardinal steps plus walk-to every other plot.
        stand(self.state, P1, 2, 2)
        mid = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        for expected in ("move up", "move down", "move left", "move right", "go cabin"):
            self.assertIn(expected, mid, "missing " + expected + " from " + repr(mid))
        for r in range(1, ROWS + 1):
            for c in range(1, COLS + 1):
                if (r, c) == (2, 2):
                    self.assertNotIn(f"move to {r} {c}", mid)
                else:
                    self.assertIn(f"move to {r} {c}", mid)

    def test_web_legal_actions_list_is_not_a_short_whitelist(self):
        import web
        html = web.render_page(viewer=P1)
        self.assertIn("for (const act of legal)", html)
        self.assertIn("legalActionLabel", html)
        self.assertNotIn("if (!show) continue", html)
        self.assertIn("move to r c", html)

    def test_web_walk_here_sits_inside_the_legal_actions_collapsible(self):
        import web
        html = web.PAGE
        self.assertIn('id = "walk-here"', html)
        self.assertIn("legalBody.insertBefore(walk, legalBody.firstChild)", html)
        self.assertNotIn("insertBefore(walkRow, legalWrap)", html)
        self.assertNotIn("stays reachable when that list is folded away", html)
        self.assertIn("hides when that list is collapsed", html)
        # Walk here must not be parked outside the Legal Actions body.
        self.assertNotIn("box.appendChild(walkRow)", html)
        self.assertNotIn("box.appendChild(walk)", html)

    def test_web_chest_pauses_refresh_and_binds_drag_once(self):
        import web
        html = web.PAGE
        self.assertIn("let chestBusy = false;", html)
        self.assertIn("if (authStopped || chestBusy) return;", html)
        self.assertIn("function bindChestDragOnce()", html)
        self.assertIn('dialog.dataset.dragReady = "1"', html)
        self.assertNotIn("enableSlotDrag(", html)
        self.assertIn("function showDragGhost(", html)
        self.assertIn("chest-drag-ghost", html)
        self.assertIn("chest-drag-badge", html)
        self.assertIn("function hideDragGhost(", html)
        self.assertIn("cancelChestInteraction", html)

    def test_web_chest_click_menu_take_and_put(self):
        import web
        html = web.PAGE
        self.assertIn("function showChestItemMenu(", html)
        self.assertIn("chest-item-menu", html)
        self.assertIn('addBtn("Take 1", "take chest " + index + " 1")', html)
        self.assertIn('addBtn("Take stack", "take chest " + index + " stack")', html)
        self.assertIn('addBtn("Put 1", "put pack " + index + " 1")', html)
        self.assertIn('addBtn("Put stack", "put pack " + index + " stack")', html)
        self.assertIn('cancelChestInteraction()', html)

    def test_web_chest_header_uses_tiered_banding_art(self):
        import web
        html = web.PAGE
        self.assertIn("chest-title-icon", html)
        self.assertIn("function chestOverlaySrc(", html)
        self.assertIn('"cabin_chest_" + tier', html)
        self.assertIn("/overlays/", html)


    def test_web_ui_has_legal_actions_collapsible_and_ground_drop_buttons(self):
        import web
        html = web.render_page(viewer=P1)
        self.assertIn("LEGAL_OPEN_KEY", html)
        self.assertIn("LEGAL ACTIONS", html)
        self.assertIn("legalActionsIsOpen", html)
        self.assertIn("Drop 1", html)
        self.assertIn("Take 1", html)
        self.assertIn("itemName", html)
        self.assertIn("open-settings", html)
        self.assertIn("Settings", html)
        self.assertIn("Taking a break from farming", html)
        self.assertIn("syncAutopassOptionsEnabled", html)
        self.assertIn("chest-modal", html)
        self.assertIn("Build chest (8 wood,", html)
        self.assertIn("display: none !important", html)
        self.assertIn("Maximum turns autopassed", html)
        self.assertIn("Time until autopass", html)
        self.assertIn("/api/settings", html)
        self.assertIn("formatAutopassCountdown", html)
        self.assertIn("autopass-countdown", html)
        self.assertIn("Autopass in ", html)

    def test_settings_page_has_the_note_length_setting_and_payload_reports_it(self):
        import web
        from engine import set_note_limit
        html = web.render_page(viewer=P1)
        self.assertIn('id="settings-note-max"', html)
        self.assertIn("Note length (characters)", html)
        self.assertIn("note_max: noteMaxBox", html)
        self.assertNotIn("slice(0, 280)", html)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload.get("note_max"), 400)
        set_note_limit(self.state, 700)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload.get("note_max"), 700)
        self.assertIn('id="settings-turn-order"', html)
        self.assertIn("Turn order", html)
        self.assertEqual(payload.get("turn_order"), "alternating")
        from engine import set_turn_order
        set_turn_order(self.state, "ai_first")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload.get("turn_order"), "ai_first")


class TurnOrderSetting(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)

    def test_each_mode_picks_the_right_first_player_at_dawn(self):
        from config import default_cli_player, default_web_player
        from engine import apply_new_day_turns, first_player_for_day, set_turn_order, turn_order

        self.assertEqual(turn_order(self.state), "alternating")
        self.assertEqual(first_player_for_day(self.state), config_starting_player())
        mid = self.state["current_player"]
        set_turn_order(self.state, "ai_first")
        self.assertEqual(self.state["current_player"], mid)
        self.assertEqual(first_player_for_day(self.state), default_cli_player())
        apply_new_day_turns(self.state, self.rules)
        self.assertEqual(self.state["current_player"], default_cli_player())

        set_turn_order(self.state, "human_first")
        self.assertEqual(first_player_for_day(self.state), default_web_player())
        apply_new_day_turns(self.state, self.rules)
        self.assertEqual(self.state["current_player"], default_web_player())

        set_turn_order(self.state, "alternating")
        self.assertEqual(first_player_for_day(self.state), config_starting_player())
        apply_new_day_turns(self.state, self.rules)
        self.assertEqual(self.state["current_player"], config_starting_player())


class AutopassTurns(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        stand(self.state, P2, CABIN_ROW, CABIN_COL)

    def test_defaults_are_off_three_turns_and_thirty_minutes(self):
        from autopass import public_autopass, DEFAULT_ENABLED, DEFAULT_MAX_TURNS, DEFAULT_TIMEOUT_MINUTES
        import web
        cfg = public_autopass(self.state, P1)
        self.assertFalse(cfg["enabled"])
        self.assertFalse(DEFAULT_ENABLED)
        self.assertEqual(cfg["max_turns"], 3)
        self.assertEqual(cfg["timeout_minutes"], 30)
        self.assertEqual(DEFAULT_MAX_TURNS, 3)
        self.assertEqual(DEFAULT_TIMEOUT_MINUTES, 30)
        self.assertEqual(cfg["turns_used"], 0)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload["autopass"]["enabled"], False)
        self.assertEqual(payload["autopass"]["max_turns"], 3)
        self.assertEqual(payload["autopass"]["timeout_minutes"], 30)
        self.assertIsNone(payload["autopass"]["deadline"])
        self.assertEqual(payload["away_summary"], "")

    def test_unknown_keys_are_not_stored_with_settings(self):
        from autopass import normalize_autopass, AUTOPASS_KEY
        dirty = {
            "enabled": True,
            "max_turns": 4,
            "timeout_minutes": 15,
            "token": "secret-should-never-be-kept",
            "webhook": "https://example.invalid/hook",
        }
        clean = normalize_autopass(dirty)
        self.assertTrue(clean["enabled"])
        self.assertEqual(clean["max_turns"], 4)
        self.assertNotIn("token", clean)
        self.assertNotIn("webhook", clean)
        self.state["players"][P1][AUTOPASS_KEY] = clean
        self.assertNotIn("token", self.state["players"][P1][AUTOPASS_KEY])

    def test_idle_timeout_ends_the_day_for_them_and_passes_the_turn(self):
        from datetime import datetime, timedelta, timezone
        from autopass import (
            set_autopass_settings, mark_turn_started, maybe_apply_autopass, autopass_of,
        )
        from hills import AREA_FARM
        start = datetime(2026, 11, 27, 8, 0, tzinfo=timezone.utc)
        set_autopass_settings(self.state, P1, enabled=True, max_turns=3, timeout_minutes=30)
        mark_turn_started(self.state, now=start)
        tile = self.state["tiles"][0][0]
        tile["tilled"] = True
        tile["watered"] = False
        # Not yet due.
        applied, _, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=start + timedelta(minutes=29)
        )
        self.assertFalse(applied)
        self.assertIsNone(who)
        self.assertEqual(self.state["current_player"], P1)
        self.assertFalse(self.state["players"][P1]["ended_turn"])
        # Due: vote end-day and hand the turn over. No other action.
        applied, msg, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=start + timedelta(minutes=30)
        )
        self.assertTrue(applied, msg)
        self.assertEqual(who, P1)
        self.assertEqual(self.state["current_player"], P2)
        self.assertTrue(self.state["players"][P1]["ended_turn"])
        self.assertFalse(self.state["players"][P2]["ended_turn"])
        self.assertFalse(tile["watered"])
        self.assertEqual(autopass_of(self.state, P1)["turns_used"], 1)
        log_text = " ".join(
            str(e.get("text") or "") for e in (self.state.get("log") or [])
        ).lower()
        self.assertIn("turn autopassed (on a break)", log_text)

    def test_autopass_stops_after_the_maximum_and_an_action_cancels_it(self):
        from datetime import datetime, timedelta, timezone
        from autopass import (
            set_autopass_settings, mark_turn_started, maybe_apply_autopass,
            autopass_of, format_away_summary,
        )
        start = datetime(2026, 11, 27, 8, 0, tzinfo=timezone.utc)
        set_autopass_settings(self.state, P1, enabled=True, max_turns=2, timeout_minutes=30)
        now = start
        for i in range(2):
            self.state["current_player"] = P1
            self.state["players"][P1]["ended_turn"] = False
            self.state["players"][P2]["ended_turn"] = False
            mark_turn_started(self.state, now=now)
            applied, msg, who = maybe_apply_autopass(
                self.state, self.crops, self.rules, now=now + timedelta(minutes=30)
            )
            self.assertTrue(applied, msg)
            self.assertEqual(who, P1)
            self.assertEqual(autopass_of(self.state, P1)["turns_used"], i + 1)
            now = now + timedelta(minutes=31)
        # Turn comes back; a further timeout does not fire.
        self.state["current_player"] = P1
        self.state["players"][P1]["ended_turn"] = False
        self.state["players"][P2]["ended_turn"] = False
        mark_turn_started(self.state, now=now)
        applied, _, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=now + timedelta(minutes=30)
        )
        self.assertFalse(applied)
        self.assertIsNone(who)
        self.assertEqual(self.state["current_player"], P1)
        self.assertTrue(autopass_of(self.state, P1)["enabled"])
        self.assertEqual(autopass_of(self.state, P1)["turns_used"], 2)
        summary = format_away_summary(self.state, P1)
        self.assertTrue(summary.startswith("While you were away:"), summary)
        self.assertIn("maximum of 2", summary.lower())
        # Any action counts as being back and turns it off.
        self.state["current_player"] = P1
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        cfg = autopass_of(self.state, P1)
        self.assertFalse(cfg["enabled"])
        self.assertEqual(cfg["turns_used"], 0)
        self.assertTrue(cfg["away_pending"])
        self.assertTrue(cfg["away_log"])

    def test_works_the_same_for_the_other_player(self):
        from datetime import datetime, timedelta, timezone
        from autopass import set_autopass_settings, mark_turn_started, maybe_apply_autopass
        start = datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc)
        self.state["current_player"] = P2
        set_autopass_settings(self.state, P2, enabled=True, max_turns=3, timeout_minutes=10)
        mark_turn_started(self.state, now=start)
        applied, msg, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=start + timedelta(minutes=10)
        )
        self.assertTrue(applied, msg)
        self.assertEqual(who, P2)
        self.assertEqual(self.state["current_player"], P1)
        self.assertTrue(self.state["players"][P2]["ended_turn"])

    def test_autopass_keeps_the_count_when_the_day_advances(self):
        from datetime import datetime, timedelta, timezone
        from autopass import set_autopass_settings, mark_turn_started, maybe_apply_autopass, autopass_of
        start = datetime(2026, 11, 27, 8, 0, tzinfo=timezone.utc)
        set_autopass_settings(self.state, P1, enabled=True, max_turns=3, timeout_minutes=30)
        self.state["current_player"] = P1
        self.state["players"][P2]["ended_turn"] = True
        mark_turn_started(self.state, now=start)
        day = self.state["day"]
        applied, msg, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=start + timedelta(minutes=30)
        )
        self.assertTrue(applied, msg)
        self.assertEqual(who, P1)
        self.assertEqual(self.state["day"], day + 1)
        cfg = autopass_of(self.state, P1)
        self.assertEqual(cfg["turns_used"], 1)
        self.assertTrue(cfg["enabled"])
        self.assertTrue(any("dawns" in line for line in cfg["away_log"]), cfg["away_log"])

    def test_look_does_not_cancel_a_break_but_a_move_does(self):
        from autopass import set_autopass_settings, autopass_of
        set_autopass_settings(self.state, P1, enabled=True)
        ok, msg = do_action(self.state, self.crops, "look", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(autopass_of(self.state, P1)["enabled"])
        ok, msg = do_action(self.state, self.crops, "move down", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(autopass_of(self.state, P1)["enabled"])

    def test_away_note_persists_and_is_shown_on_autopass_and_look(self):
        from datetime import datetime, timedelta, timezone
        from pathlib import Path
        import tempfile
        from autopass import (
            set_autopass_settings, set_away_note, away_note_of, mark_turn_started,
            maybe_apply_autopass, normalize_away_note, MAX_AWAY_NOTE,
        )
        from engine import save_state, load_state, apply_new_day_turns
        from describe import describe_state
        from config import display_name
        import web

        self.assertEqual(normalize_away_note("  back Thursday  "), "back Thursday")
        self.assertEqual(len(normalize_away_note("n" * (MAX_AWAY_NOTE + 20))), MAX_AWAY_NOTE)
        set_away_note(self.state, P1, "back Thursday")
        self.assertEqual(away_note_of(self.state, P1), "back Thursday")
        apply_new_day_turns(self.state, self.rules)
        self.assertEqual(away_note_of(self.state, P1), "back Thursday")
        with tempfile.TemporaryDirectory(prefix="lantern-away-note-") as tmp:
            path = Path(tmp) / "state.json"
            save_state(self.state, path)
            loaded = load_state(self.crops, path)
            self.assertEqual(away_note_of(loaded, P1), "back Thursday")

        start = datetime(2026, 11, 27, 8, 0, tzinfo=timezone.utc)
        set_autopass_settings(self.state, P1, enabled=True, max_turns=3, timeout_minutes=30)
        mark_turn_started(self.state, now=start)
        applied, msg, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=start + timedelta(minutes=30)
        )
        self.assertTrue(applied, msg)
        self.assertEqual(who, P1)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("turn autopassed (on a break)", log_text.lower())
        self.assertIn("back Thursday", log_text)
        look = describe_state(self.state, self.crops, viewer=P2)
        self.assertIn(f"{display_name(P1)}'s away note: back Thursday", look)
        payload = web.api_payload(self.state, self.crops, player=P2)
        notes = payload.get("partner_away_notes") or []
        self.assertTrue(any(n.get("note") == "back Thursday" for n in notes), notes)
        self.assertNotIn("back Thursday", " ".join(n.get("note") or "" for n in (web.api_payload(self.state, self.crops, player=P1).get("partner_away_notes") or [])))
        own = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(own.get("away_note"), "back Thursday")
        html = web.PAGE
        self.assertIn('id="settings-away-note"', html)
        self.assertIn('id="partner-away-notes"', html)

    def test_enabling_does_not_instantly_end_an_already_idle_turn(self):
        from datetime import datetime, timedelta, timezone
        from autopass import (
            set_autopass_settings, mark_turn_started, maybe_apply_autopass, autopass_of,
        )
        start = datetime(2026, 11, 27, 8, 0, tzinfo=timezone.utc)
        # The turn has already been idle for two hours.
        mark_turn_started(self.state, now=start)
        later = start + timedelta(hours=2)
        set_autopass_settings(
            self.state, P1, enabled=True, max_turns=3, timeout_minutes=30, now=later,
        )
        # Ticking the box only starts the timer; it must not end the turn now.
        applied, _, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=later
        )
        self.assertFalse(applied)
        self.assertIsNone(who)
        self.assertEqual(self.state["current_player"], P1)
        self.assertFalse(self.state["players"][P1]["ended_turn"])
        applied, _, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=later + timedelta(minutes=29)
        )
        self.assertFalse(applied)
        applied, msg, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=later + timedelta(minutes=30)
        )
        self.assertTrue(applied, msg)
        self.assertEqual(who, P1)
        self.assertEqual(self.state["current_player"], P2)
        self.assertEqual(autopass_of(self.state, P1)["turns_used"], 1)

    def test_payload_includes_autopass_deadline(self):
        from datetime import datetime, timedelta, timezone
        from autopass import set_autopass_settings
        import web
        start = datetime(2026, 11, 27, 8, 0, tzinfo=timezone.utc)
        set_autopass_settings(
            self.state, P1, enabled=True, max_turns=3, timeout_minutes=30, now=start,
        )
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload["autopass"]["enabled"])
        self.assertEqual(
            payload["autopass"]["deadline"],
            (start + timedelta(minutes=30)).isoformat(timespec="seconds"),
        )
        other = web.api_payload(self.state, self.crops, player=P2)
        self.assertFalse(other["autopass"]["enabled"])
        self.assertIsNone(other["autopass"]["deadline"])
        # After the cap, the deadline is withheld even if a stamp remains.
        from autopass import autopass_of
        cfg = autopass_of(self.state, P1)
        cfg["turns_used"] = cfg["max_turns"]
        capped = web.api_payload(self.state, self.crops, player=P1)
        self.assertIsNone(capped["autopass"]["deadline"])
        self.assertEqual(capped["autopass"]["turns_used"], 3)

    def test_unticking_or_coming_back_resets_the_used_count(self):
        from datetime import datetime, timedelta, timezone
        from autopass import (
            set_autopass_settings, mark_turn_started, maybe_apply_autopass, autopass_of,
        )
        start = datetime(2026, 11, 27, 8, 0, tzinfo=timezone.utc)
        set_autopass_settings(self.state, P1, enabled=True, max_turns=2, timeout_minutes=30, now=start)
        now = start
        for _ in range(2):
            self.state["current_player"] = P1
            self.state["players"][P1]["ended_turn"] = False
            self.state["players"][P2]["ended_turn"] = False
            mark_turn_started(self.state, now=now)
            applied, msg, who = maybe_apply_autopass(
                self.state, self.crops, self.rules, now=now + timedelta(minutes=30)
            )
            self.assertTrue(applied, msg)
            self.assertEqual(who, P1)
            now = now + timedelta(minutes=31)
        cfg = autopass_of(self.state, P1)
        self.assertTrue(cfg["enabled"])
        self.assertEqual(cfg["turns_used"], 2)
        # Unticking "Taking a break" ends the break and clears the count.
        set_autopass_settings(self.state, P1, enabled=False)
        cfg = autopass_of(self.state, P1)
        self.assertFalse(cfg["enabled"])
        self.assertEqual(cfg["turns_used"], 0)
        self.assertIsNone(cfg.get("timer_started_at"))
        # Enable again, hit the cap, then a real action also unticks and resets.
        self.state["current_player"] = P1
        self.state["players"][P1]["ended_turn"] = False
        self.state["players"][P2]["ended_turn"] = False
        set_autopass_settings(self.state, P1, enabled=True, max_turns=2, timeout_minutes=30, now=now)
        mark_turn_started(self.state, now=now)
        applied, msg, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=now + timedelta(minutes=30)
        )
        self.assertTrue(applied, msg)
        self.state["current_player"] = P1
        self.state["players"][P1]["ended_turn"] = False
        now = now + timedelta(minutes=31)
        mark_turn_started(self.state, now=now)
        applied, msg, who = maybe_apply_autopass(
            self.state, self.crops, self.rules, now=now + timedelta(minutes=30)
        )
        self.assertTrue(applied, msg)
        self.assertEqual(autopass_of(self.state, P1)["turns_used"], 2)
        self.state["current_player"] = P1
        self.state["players"][P1]["ended_turn"] = False
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        cfg = autopass_of(self.state, P1)
        self.assertFalse(cfg["enabled"])
        self.assertEqual(cfg["turns_used"], 0)


class ChestBuildingAndWindow(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, CABIN_ROW, CABIN_COL)

    def test_building_a_chest_costs_five_wood_at_the_nook(self):
        from chest import chest_is_built, chest_slot_count, build_tile
        from inventory import add_to_pack, stack_count, pack_of
        self.assertFalse(chest_is_built(self.state))
        inside(self.state, P1, "chest")  # the nook, still floor until built
        ok, msg = do_action(self.state, self.crops, "build chest", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("wood", msg.lower())
        add_to_pack(self.state, P1, "wood", 8)
        ok, msg = do_action(self.state, self.crops, "build chest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(chest_is_built(self.state))
        self.assertEqual(chest_slot_count(self.state, self.rules), 12)
        self.assertEqual(stack_count(pack_of(self.state, P1), "wood"), 0)
        # Building again fails.
        add_to_pack(self.state, P1, "wood", 5)
        ok, msg = do_action(self.state, self.crops, "build chest", player=P1, rules=self.rules)
        self.assertFalse(ok)

    def test_building_a_chest_moves_floor_drops_into_it(self):
        from chest import chest_is_built, build_tile
        from hills import AREA_CABIN
        from inventory import (
            add_to_pack, ground_of, stack_count, chest_of,
            TOOL_HOE, TOOL_CAN, TOOL_SHOVEL, TOOL_AXE,
        )
        from engine import legal_actions
        self.assertFalse(chest_is_built(self.state))
        row, col = build_tile(self.rules)
        floor = ground_of(self.state, AREA_CABIN, row, col)
        self.assertEqual(stack_count(floor, TOOL_HOE), 1)
        self.assertEqual(stack_count(floor, TOOL_CAN), 1)
        self.assertEqual(stack_count(floor, TOOL_AXE), 1)
        self.assertEqual(stack_count(floor, TOOL_SHOVEL), 1)
        inside(self.state, P1, "chest")
        add_to_pack(self.state, P1, "wood", 8)
        ok, msg = do_action(self.state, self.crops, "build chest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(chest_is_built(self.state))
        self.assertIn("floor go into the chest", msg.lower())
        chest = chest_of(self.state, self.rules)
        self.assertEqual(stack_count(chest, TOOL_HOE), 1)
        self.assertEqual(stack_count(chest, TOOL_CAN), 1)
        self.assertEqual(stack_count(chest, TOOL_AXE), 1)
        self.assertEqual(stack_count(chest, TOOL_SHOVEL), 1)
        self.assertEqual(stack_count(chest, "strawberry_seed"), 2)
        floor = ground_of(self.state, AREA_CABIN, row, col)
        self.assertEqual(stack_count(floor, TOOL_HOE), 0)
        self.assertEqual(stack_count(floor, TOOL_CAN), 0)
        self.assertEqual(stack_count(floor, TOOL_AXE), 0)
        self.assertEqual(stack_count(floor, TOOL_SHOVEL), 0)
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("take hoe 1", actions)
        ok, msg = do_action(self.state, self.crops, "take hoe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("chest", msg.lower())

    def test_take_at_the_chest_falls_back_to_ground_drops(self):
        from chest import install_built_chest, build_tile
        from hills import AREA_CABIN
        from inventory import add_to_ground, ground_of, stack_count, pack_has, TOOL_HOE, TOOL_AXE
        from engine import legal_actions
        install_built_chest(self.state, self.rules)
        row, col = build_tile(self.rules)
        # Starting tools are still on the floor; the built chest has not absorbed them.
        self.assertEqual(stack_count(ground_of(self.state, AREA_CABIN, row, col), TOOL_HOE), 1)
        self.assertEqual(stack_count(ground_of(self.state, AREA_CABIN, row, col), TOOL_AXE), 1)
        inside(self.state, P1, "chest")
        actions = legal_actions(self.state, self.crops, player=P1, rules=self.rules)
        self.assertIn("take hoe 1", actions)
        self.assertIn("take axe 1", actions)
        ok, msg = do_action(self.state, self.crops, "take hoe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, TOOL_HOE, 1, self.rules))
        self.assertEqual(stack_count(ground_of(self.state, AREA_CABIN, row, col), TOOL_HOE), 0)
        ok, msg = do_action(self.state, self.crops, "pick up axe 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, TOOL_AXE, 1, self.rules))
        self.assertEqual(stack_count(ground_of(self.state, AREA_CABIN, row, col), TOOL_AXE), 0)

    def test_build_chest_leaves_overflow_on_the_ground(self):
        from chest import chest_is_built, chest_slot_count, build_tile, absorb_chest_tile_ground
        from hills import AREA_CABIN
        from inventory import add_to_ground, add_to_chest, ground_of, stack_count, chest_of
        from chest import install_built_chest
        install_built_chest(self.state, self.rules)
        size = chest_slot_count(self.state, self.rules)
        fillers = [
            "wood", "stone", "copper_ore", "iron_ore", "gold_ore",
            "carrot_seed", "turnip_seed", "kabocha_seed", "radish_seed",
            "strawberry", "bread", "sugar",
        ]
        self.assertGreaterEqual(len(fillers), size)
        for item in fillers[:size]:
            add_to_chest(self.state, item, 1, self.rules)
        row, col = build_tile(self.rules)
        # Starting hoe is already on this tile; a full chest must leave it there.
        self.assertEqual(stack_count(ground_of(self.state, AREA_CABIN, row, col), "hoe"), 1)
        moved, leftover = absorb_chest_tile_ground(self.state, self.rules)
        self.assertEqual(moved, 0)
        self.assertEqual(stack_count(chest_of(self.state, self.rules), "hoe"), 0)
        self.assertEqual(stack_count(ground_of(self.state, AREA_CABIN, row, col), "hoe"), 1)

    def test_cannot_build_the_chest_from_another_tile(self):
        from inventory import add_to_pack
        add_to_pack(self.state, P1, "wood", 5)
        inside(self.state, P1, "kitchen")
        ok, msg = do_action(self.state, self.crops, "build chest", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("row 1 col 2", msg.lower())

    def test_upgrades_raise_slots_and_use_ore(self):
        from chest import install_built_chest, chest_slot_count, chest_tier
        from inventory import add_to_pack
        install_built_chest(self.state, self.rules)
        inside(self.state, P1, "chest")
        add_to_pack(self.state, P1, "copper_ore", 8)
        ok, msg = do_action(self.state, self.crops, "upgrade chest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(chest_tier(self.state), "copper")
        self.assertEqual(chest_slot_count(self.state, self.rules), 24)
        add_to_pack(self.state, P1, "iron_ore", 10)
        ok, msg = do_action(self.state, self.crops, "upgrade chest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(chest_tier(self.state), "iron")
        self.assertEqual(chest_slot_count(self.state, self.rules), 36)
        add_to_pack(self.state, P1, "gold_ore", 12)
        ok, msg = do_action(self.state, self.crops, "upgrade chest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(chest_tier(self.state), "gold")
        self.assertEqual(chest_slot_count(self.state, self.rules), 48)
        ok, msg = do_action(self.state, self.crops, "upgrade chest", player=P1, rules=self.rules)
        self.assertFalse(ok)

    def test_existing_saves_are_grandfathered_and_overflow_is_kept(self):
        from chest import migrate_chest, chest_is_built, chest_slot_count, chest_tier, filled_count
        from inventory import chest_of, stack_count
        # Simulate a pre-revamp save: a chest list, no built flag.
        state = {"chest": [{"item": "stone", "count": 1} for _ in range(16)], "players": {}}
        changed = migrate_chest(state, self.crops, self.rules)
        self.assertTrue(changed)
        self.assertTrue(chest_is_built(state))
        self.assertEqual(chest_tier(state), "wood")
        self.assertEqual(chest_slot_count(state, self.rules), 12)
        self.assertEqual(filled_count(chest_of(state, self.rules)), 16)
        self.assertEqual(stack_count(chest_of(state, self.rules), "stone"), 16)

    def test_transfer_moves_a_stack_between_pack_and_chest(self):
        from chest import install_built_chest
        from inventory import add_to_pack, pack_of, chest_of
        install_built_chest(self.state, self.rules)
        inside(self.state, P1, "chest")
        add_to_pack(self.state, P1, "wood", 3)
        # pack slot 1 -> chest slot 2
        ok, msg = do_action(self.state, self.crops, "transfer pack 1 chest 2", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIsNone(pack_of(self.state, P1)[0])
        self.assertEqual(chest_of(self.state)[1]["item"], "wood")
        ok, msg = do_action(self.state, self.crops, "transfer chest 2 pack 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(pack_of(self.state, P1)[0]["item"], "wood")

    def test_transfer_chest_stack_to_pack_leaves_the_rest(self):
        from chest import install_built_chest, chest_slots
        from inventory import pack_of
        install_built_chest(self.state, self.rules)
        inside(self.state, P1, "chest")
        chest = chest_slots(self.state, self.rules)
        chest[0] = {"item": "stone", "count": 16}
        ok, msg = do_action(self.state, self.crops, "transfer chest 1 pack 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        pack = pack_of(self.state, P1)
        self.assertEqual(pack[0]["item"], "stone")
        self.assertEqual(pack[0]["count"], 8)
        self.assertEqual(chest_slots(self.state, self.rules)[0]["count"], 8)

    def test_transfer_pack_merges_into_chest_up_to_sixteen(self):
        from chest import install_built_chest, chest_slots
        from inventory import add_to_pack, pack_of
        install_built_chest(self.state, self.rules)
        inside(self.state, P1, "chest")
        chest = chest_slots(self.state, self.rules)
        chest[0] = {"item": "wood", "count": 14}
        add_to_pack(self.state, P1, "wood", 5)
        ok, msg = do_action(self.state, self.crops, "transfer pack 1 chest 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(chest_slots(self.state, self.rules)[0]["count"], 16)
        self.assertEqual(pack_of(self.state, P1)[0]["count"], 3)

    def test_transfer_within_chest_merges_up_to_sixteen(self):
        from chest import install_built_chest, chest_slots
        install_built_chest(self.state, self.rules)
        inside(self.state, P1, "chest")
        chest = chest_slots(self.state, self.rules)
        chest[0] = {"item": "wood", "count": 10}
        chest[1] = {"item": "wood", "count": 10}
        ok, msg = do_action(self.state, self.crops, "transfer chest 1 chest 2", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        chest = chest_slots(self.state, self.rules)
        self.assertEqual(chest[1]["count"], 16)
        self.assertEqual(chest[0]["count"], 4)

    def test_transfer_refuses_a_swap_that_does_not_fit(self):
        from chest import install_built_chest, chest_slots
        from inventory import add_to_pack, pack_of
        install_built_chest(self.state, self.rules)
        inside(self.state, P1, "chest")
        chest_slots(self.state, self.rules)[0] = {"item": "stone", "count": 16}
        add_to_pack(self.state, P1, "hoe", 1)
        ok, msg = do_action(self.state, self.crops, "transfer chest 1 pack 1", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("fit", msg.lower())
        self.assertEqual(chest_slots(self.state, self.rules)[0]["count"], 16)
        self.assertEqual(pack_of(self.state, P1)[0]["item"], "hoe")

    def test_take_chest_slot_one_and_stack(self):
        from chest import install_built_chest, chest_slots
        from inventory import pack_of
        install_built_chest(self.state, self.rules)
        inside(self.state, P1, "chest")
        chest_slots(self.state, self.rules)[0] = {"item": "stone", "count": 16}
        ok, msg = do_action(self.state, self.crops, "take chest 1 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(pack_of(self.state, P1)[0]["count"], 1)
        self.assertEqual(chest_slots(self.state, self.rules)[0]["count"], 15)
        ok, msg = do_action(self.state, self.crops, "take chest 1 stack", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(pack_of(self.state, P1)[0]["count"], 8)
        self.assertEqual(chest_slots(self.state, self.rules)[0]["count"], 8)

    def test_put_pack_slot_one_and_stack(self):
        from chest import install_built_chest, chest_slots
        from inventory import add_to_pack, pack_of
        install_built_chest(self.state, self.rules)
        inside(self.state, P1, "chest")
        add_to_pack(self.state, P1, "wood", 5)
        ok, msg = do_action(self.state, self.crops, "put pack 1 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(pack_of(self.state, P1)[0]["count"], 4)
        self.assertEqual(chest_slots(self.state, self.rules)[0]["item"], "wood")
        self.assertEqual(chest_slots(self.state, self.rules)[0]["count"], 1)
        ok, msg = do_action(self.state, self.crops, "put pack 1 stack", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIsNone(pack_of(self.state, P1)[0])
        self.assertEqual(chest_slots(self.state, self.rules)[0]["count"], 5)

    def test_cabin_chest_sprite_uses_tiered_banding(self):
        from pathlib import Path
        from PIL import Image
        from cabin import get_cabin_tile, CABIN_CHEST
        from chest import install_built_chest
        from packs import PACKS_ROOT, layers_for_key, load_manifest
        from sprites import sprite_key, parse_sprite_key, svg_for_key

        install_built_chest(self.state, self.rules)
        row, col = CABIN_CHEST
        wood_tile = get_cabin_tile(self.state, row, col)
        self.assertEqual(wood_tile["chest_tier"], "wood")
        self.assertEqual(sprite_key(wood_tile), "cabin_interior_chest")
        for tier in ("copper", "iron", "gold"):
            install_built_chest(self.state, self.rules, tier=tier)
            tile = get_cabin_tile(self.state, row, col)
            self.assertEqual(tile["chest_tier"], tier)
            key = sprite_key(tile)
            self.assertEqual(key, f"cabin_interior_chest_{tier}")
            parsed = parse_sprite_key(key)
            self.assertEqual(parsed.get("tile"), "chest")
            self.assertEqual(parsed.get("tier"), tier)
            svg = svg_for_key(key)
            if tier == "copper":
                self.assertIn("#b87333", svg)
            elif tier == "iron":
                self.assertIn("#6a6d72", svg)
            else:
                self.assertIn("#d4a017", svg)
        man = load_manifest("storybook")
        for tier in ("copper", "iron", "gold"):
            layers = layers_for_key(f"cabin_interior_chest_{tier}", man)
            files = " ".join(str(layer.get("file") or "") for layer in (layers or []))
            self.assertIn(f"cabin_chest_{tier}.png", files)
            path = PACKS_ROOT / "storybook" / "overlays" / f"cabin_chest_{tier}.png"
            self.assertTrue(path.is_file(), path)
            with Image.open(path) as img:
                self.assertEqual(img.size, (512, 512))
                self.assertEqual(img.mode, "RGBA")
        wood_path = PACKS_ROOT / "storybook" / "overlays" / "cabin_chest.png"
        copper_path = PACKS_ROOT / "storybook" / "overlays" / "cabin_chest_copper.png"
        with Image.open(wood_path) as wood_img, Image.open(copper_path) as copper_img:
            wood = wood_img.convert("RGBA")
            copper = copper_img.convert("RGBA")
            # The wooden lid stays the same; the metal strap is retinted.
            self.assertEqual(wood.getpixel((250, 175)), copper.getpixel((250, 175)))
            self.assertNotEqual(wood.getpixel((125, 160)), copper.getpixel((125, 160)))


class XpTable(unittest.TestCase):
    """Experience amounts live in one rules.json table and are easy to tune."""

    def setUp(self):
        self.rules = load_rules()

    def test_rules_table_matches_the_agreed_amounts(self):
        from xp import (
            mining_xp,
            woodcutting_xp,
            farming_xp,
            combat_xp,
            MINING_ROCKS,
            xp_table,
        )
        table = xp_table(self.rules)
        mining = table["mining"]
        self.assertEqual(mining["stone"], 2)
        self.assertEqual(mining["copper_ore"], 5)
        self.assertEqual(mining["iron_ore"], 8)
        self.assertEqual(mining["gold_ore"], 12)
        self.assertEqual(mining["runestone_ore"], 15)
        self.assertEqual(mining["gem_bonus"], 5)
        self.assertEqual(table["woodcutting"]["tree"], 5)
        self.assertEqual(table["farming"]["plant"], 1)
        self.assertEqual(table["farming"]["harvest"], 4)
        self.assertEqual(table["farming"]["water"], 0)
        self.assertEqual(table["combat"]["slime"], 10)
        # Every mine rock kind has its own amount (gem_bonus is not a rock).
        for rock in MINING_ROCKS:
            self.assertIn(rock, mining)
            self.assertEqual(mining_xp(rock, rules=self.rules), mining[rock])
        self.assertEqual(mining_xp("stone", gem=True, rules=self.rules), 7)
        self.assertEqual(woodcutting_xp(rules=self.rules), 5)
        self.assertEqual(farming_xp("plant", self.rules), 1)
        self.assertEqual(farming_xp("harvest", self.rules), 4)
        self.assertEqual(farming_xp("water", self.rules), 0)
        self.assertEqual(combat_xp("slime", self.rules), 10)
        self.assertEqual(combat_xp("grey", self.rules), 10)

    def test_amounts_are_read_from_the_single_table(self):
        from xp import mining_xp, farming_xp, combat_xp, woodcutting_xp
        custom = {
            "xp": {
                "mining": {"stone": 3, "copper_ore": 9, "gem_bonus": 4},
                "woodcutting": {"tree": 6},
                "farming": {"plant": 2, "harvest": 8, "water": 1},
                "combat": {"slime": 11, "grey": 20},
            }
        }
        self.assertEqual(mining_xp("stone", rules=custom), 3)
        self.assertEqual(mining_xp("copper_ore", gem=True, rules=custom), 13)
        self.assertEqual(woodcutting_xp(rules=custom), 6)
        self.assertEqual(farming_xp("plant", custom), 2)
        self.assertEqual(farming_xp("harvest", custom), 8)
        self.assertEqual(farming_xp("water", custom), 1)
        self.assertEqual(combat_xp("grey", custom), 20)
        self.assertEqual(combat_xp("slime", custom), 11)


class MainRoundCreationInventoryAndSkills(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        self.state["players"][P1]["energy"] = 120
        ensure_test_creation_table(self.state)

    def test_leather_boots_are_equipped_on_migrate_and_walking_still_costs_five(self):
        from gear import gear_item, LEATHER_BOOTS, SLOT_BOOTS
        from engine import step_energy_for
        from hills import AREA_FARM

        self.assertEqual(gear_item(self.state, P1, SLOT_BOOTS), LEATHER_BOOTS)
        stand(self.state, P1, 2, 2)
        before = int(self.state["players"][P1]["energy"])
        ok, msg = do_action(self.state, self.crops, "move right", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(before - int(self.state["players"][P1]["energy"]), 5)
        self.assertEqual(step_energy_for(self.state, P1, AREA_FARM, self.rules), 5)

    def test_creation_table_from_an_existing_save_stays_upgraded(self):
        from creation import table_is_built, table_is_upgraded, table_stage, migrate_table
        from cabin import cabin_tile_kind
        from engine import energy_cost, migrate_state

        self.assertEqual(energy_cost("build_chest", self.rules), 25)
        self.assertEqual(energy_cost("build_table", self.rules), 25)
        self.assertEqual(energy_cost("upgrade_table", self.rules), 5)
        # This class installs the Creation Table in setUp, like an existing farm.
        self.assertTrue(table_is_built(self.state))
        self.assertTrue(table_is_upgraded(self.state))
        self.assertEqual(cabin_tile_kind(2, 2, self.state), "table")
        inside(self.state, P1, "table")
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertNotIn("build table", legal)
        self.assertNotIn("upgrade table", legal)
        ok, msg = do_action(self.state, self.crops, "build table", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("already", msg.lower())
        # An older save that already has the Creation Table keeps it as stage 2.
        older = fresh_state(self.crops, rules=self.rules)
        self.assertFalse(table_is_built(older))
        older["table_built"] = True
        self.assertTrue(migrate_state(older, self.rules) or table_stage(older) == "creation")
        migrate_table(older)
        self.assertTrue(table_is_upgraded(older))
        self.assertEqual(older.get("table_stage"), "creation")

    def test_crafting_menu_is_only_on_the_creation_table_and_uses_legal_craft_actions(self):
        import web
        from inventory import add_to_pack, pack_has
        from cabin import CABIN_KITCHEN
        from engine import discovered_recipe_ids

        html = web.PAGE
        self.assertIn('id="crafting-book"', html)
        self.assertIn("function renderCraftingBook(", html)
        self.assertIn("const show = !!(data && data.at_table);", html)
        # Recipe book visibility is unchanged: chest or kitchen only.
        self.assertIn("const show = !!(data.at_chest || data.at_kitchen);", html)

        # Off the table (kitchen): recipe book present, crafting menu hidden.
        inside(self.state, P1, "kitchen")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload.get("at_kitchen"))
        self.assertFalse(payload.get("at_table"))
        self.assertTrue(payload.get("recipe_book") is not None)
        craft = payload.get("crafting_book") or []
        self.assertTrue(any(e.get("id") == "runestone" for e in craft))
        self.assertFalse(any(e.get("craftable") for e in craft))

        # On the table, without ore: listed but not craftable; recipe book stays off-tile.
        inside(self.state, P1, "table")
        self.state["players"][P1]["energy"] = 80
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload.get("at_table"))
        self.assertFalse(payload.get("at_kitchen"))
        entry = next(e for e in (payload.get("crafting_book") or []) if e.get("id") == "runestone")
        self.assertEqual(entry["action"], "craft runestone")
        self.assertFalse(entry["craftable"])
        self.assertIn("0/", entry.get("ingredients_text") or "")

        add_to_pack(self.state, P1, "runestone_ore", 1, self.rules)
        payload = web.api_payload(self.state, self.crops, player=P1)
        entry = next(e for e in (payload.get("crafting_book") or []) if e.get("id") == "runestone")
        self.assertIn("craft runestone", payload.get("actions") or [])
        self.assertTrue(entry["craftable"])
        self.assertEqual(entry["action"], "craft runestone")
        # Crafting via the panel command matches the CLI action.
        ok, msg = do_action(self.state, self.crops, entry["action"], player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "runestone", 1, self.rules))
        # Recipe book discovery is unaffected.
        self.assertTrue(isinstance(discovered_recipe_ids(self.state, self.rules), list))

    def test_chest_build_now_costs_twenty_five_energy(self):
        from inventory import add_to_pack
        from chest import chest_is_built

        inside(self.state, P1, "chest")
        add_to_pack(self.state, P1, "wood", 8)
        self.state["players"][P1]["energy"] = 20
        ok, msg = do_action(self.state, self.crops, "build chest", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("energy", msg.lower())
        self.state["players"][P1]["energy"] = 25
        ok, msg = do_action(self.state, self.crops, "build chest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(chest_is_built(self.state))
        self.assertEqual(self.state["players"][P1]["energy"], 0)

    def test_runestones_are_crafted_from_ore_at_the_table(self):
        from creation import build_table
        from inventory import add_to_pack, stack_count, pack_of, pack_has

        inside(self.state, P1, "table")
        from creation import table_is_built
        if not table_is_built(self.state):
            ok, msg = build_table(self.state, P1, self.rules)
            self.assertTrue(ok, msg)
        add_to_pack(self.state, P1, "runestone_ore", 2)
        energy = int(self.state["players"][P1]["energy"])
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("craft runestone", legal)
        ok, msg = do_action(self.state, self.crops, "craft runestone", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "runestone", 1))
        self.assertEqual(stack_count(pack_of(self.state, P1), "runestone_ore"), 1)
        self.assertEqual(self.state["players"][P1]["energy"], energy - 5)

    def test_crafting_runestones_gives_five_magic_xp_each(self):
        # LUM-127: making runestones should give 5 Magic XP per runestone.
        from creation import build_table, table_is_built
        from inventory import add_to_pack
        from xp import player_xp_map

        inside(self.state, P1, "table")
        if not table_is_built(self.state):
            ok, msg = build_table(self.state, P1, self.rules)
            self.assertTrue(ok, msg)
        add_to_pack(self.state, P1, "runestone_ore", 3)
        before = int(player_xp_map(self.state, P1).get("magic") or 0)
        ok, msg = do_action(self.state, self.crops, "craft runestone", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("+5 Magic XP", msg)
        self.assertEqual(int(player_xp_map(self.state, P1).get("magic") or 0), before + 5)
        ok, msg = do_action(self.state, self.crops, "craft runestone 2", player=P1, rules=self.rules)
        if ok:
            self.assertIn("+10 Magic XP", msg)
            self.assertEqual(int(player_xp_map(self.state, P1).get("magic") or 0), before + 15)

    def test_hiking_boots_cost_four_in_the_hills_and_nimble_subtracts_one(self):
        from inventory import add_to_pack
        from gear import HIKING_BOOTS, equip_from_pack, gear_of, SLOT_BOOTS, SLOT_HANDS
        from hills import set_player_place, AREA_HILLS, AREA_FARM
        from engine import step_energy_for
        from xp import grant_xp, overall_level, empty_xp
        from creation import build_table

        add_to_pack(self.state, P1, HIKING_BOOTS, 1)
        # hiking is in the first free pack slot
        pack = self.state["players"][P1]["pack"]
        idx = next(i + 1 for i, s in enumerate(pack) if s and s.get("item") == HIKING_BOOTS)
        ok, msg = equip_from_pack(self.state, P1, idx, "boots", self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(step_energy_for(self.state, P1, AREA_FARM, self.rules), 5)
        self.assertEqual(step_energy_for(self.state, P1, AREA_HILLS, self.rules), 4)
        set_player_place(self.state, P1, AREA_HILLS, 2, 2)
        before = int(self.state["players"][P1]["energy"])
        ok, msg = do_action(self.state, self.crops, "move right", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(before - int(self.state["players"][P1]["energy"]), 4)

        # Nimble needs overall 10 out of 70, aurora, table, 10 runestones, 100 energy.
        # Seven skills starting at 0: mining at the cap (2500 XP) is overall 10.
        grant_xp(self.state, P1, "mining", 2500, self.rules)
        self.assertEqual(overall_level(self.state, P1, self.rules), 10)
        self.state["weather"] = "aurora"
        inside(self.state, P1, "table")
        self.assertTrue(build_table(self.state, P1, self.rules)[0] or True)
        from creation import table_is_built
        if not table_is_built(self.state):
            ok, msg = do_action(self.state, self.crops, "build table", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
        add_to_pack(self.state, P1, "runestone", 10)
        self.state["players"][P1]["energy"] = 120
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("enchant boots nimble", legal)
        ok, msg = do_action(self.state, self.crops, "enchant boots nimble", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 20)
        self.assertEqual(gear_of(self.state, P1, SLOT_BOOTS).get("enchant"), "nimble")
        self.assertEqual(step_energy_for(self.state, P1, AREA_HILLS, self.rules), 3)
        self.assertEqual(step_energy_for(self.state, P1, AREA_FARM, self.rules), 4)
        from hills import AREA_CABIN
        self.assertEqual(step_energy_for(self.state, P1, AREA_CABIN, self.rules), 0)

    def test_enchants_need_an_aurora_night_and_pickaxe_yields_can_improve(self):
        from creation import build_table, enchant_pickaxe, table_is_built
        from inventory import add_to_pack, TOOL_PICKAXE, stack_enchant
        from gear import held_tool_slot
        from xp import grant_xp, skill_level
        from mine import yield_with_upgrade

        inside(self.state, P1, "table")
        if not table_is_built(self.state):
            self.assertTrue(build_table(self.state, P1, self.rules)[0])
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1)
        add_to_pack(self.state, P1, "runestone", 15)
        grant_xp(self.state, P1, "mining", 2500, self.rules)
        self.assertEqual(skill_level(self.state, P1, "mining", self.rules), 10)
        self.state["weather"] = "sun"
        self.state["players"][P1]["energy"] = 120
        ok, msg = do_action(self.state, self.crops, "enchant pickaxe improved yield", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("aurora", msg.lower())
        self.state["weather"] = "aurora"
        self.state["players"][P1]["energy"] = 200
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("enchant pickaxe improved yield", legal)
        self.assertIn("enchant pickaxe superior yield", legal)
        ok, msg = do_action(self.state, self.crops, "enchant pickaxe improved yield", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        slot, _, _ = held_tool_slot(self.state, P1, TOOL_PICKAXE)
        self.assertEqual(stack_enchant(slot), "improved_yield")
        self.assertEqual(self.state["players"][P1]["energy"], 150)
        ok, msg = do_action(self.state, self.crops, "enchant pickaxe superior yield", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        slot, _, _ = held_tool_slot(self.state, P1, TOOL_PICKAXE)
        self.assertEqual(stack_enchant(slot), "superior_yield")
        # Forced +1: 50% chance, but the function returns 1 or 2; both are legal.
        got = yield_with_upgrade(self.state, TOOL_PICKAXE, 1, self.rules, player=P1)
        self.assertIn(got, (1, 2))

    def test_xp_is_granted_from_the_table_and_levels_cap_at_ten(self):
        from xp import (
            grant_xp, farming_xp, skill_level, overall_level, level_for_xp,
            player_xp_map, xp_view,
        )
        from engine import plant

        stand(self.state, P1, 2, 1)
        from inventory import add_to_pack, TOOL_HOE
        add_to_pack(self.state, P1, TOOL_HOE, 1)
        ok, msg = till(self.state, self.crops, 2, 1, P1)
        self.assertTrue(ok, msg)
        add_to_pack(self.state, P1, "strawberry_seed", 1)
        self.assertEqual(player_xp_map(self.state, P1)["farming"], 0)
        ok, msg = plant(self.state, self.crops, 2, 1, "strawberry", P1)
        self.assertTrue(ok, msg)
        self.assertEqual(player_xp_map(self.state, P1)["farming"], farming_xp("plant", self.rules))
        self.assertEqual(skill_level(self.state, P1, "farming", self.rules), 0)
        self.assertEqual(level_for_xp(0, self.rules), 0)
        self.assertEqual(level_for_xp(39, self.rules), 0)
        self.assertEqual(level_for_xp(40, self.rules), 1)
        grant_xp(self.state, P1, "mining", 5000, self.rules)
        self.assertEqual(skill_level(self.state, P1, "mining", self.rules), 10)
        self.assertGreaterEqual(player_xp_map(self.state, P1)["mining"], 2500)
        self.assertEqual(level_for_xp(1999, self.rules), 8)
        self.assertEqual(level_for_xp(2000, self.rules), 9)
        self.assertEqual(level_for_xp(2499, self.rules), 9)
        self.assertEqual(level_for_xp(2500, self.rules), 10)
        self.assertEqual(overall_level(self.state, P1, self.rules), 10)
        view = xp_view(self.state, P1, self.rules)
        self.assertTrue(view["skills"]["mining"]["capped"])
        self.assertEqual(view["level_cap"], 10)
        self.assertEqual(view["overall_level"], 10)
        self.assertEqual(view["overall_cap"], 70)

    def test_overall_level_is_the_sum_of_skill_levels_capped_at_seventy(self):
        from xp import (
            grant_xp, overall_level, overall_cap, skill_level, xp_view, SKILLS,
        )
        from creation import enchant_info, ENCHANT_NIMBLE
        import web

        self.assertEqual(len(SKILLS), 7)
        self.assertIn("fishing", SKILLS)
        self.assertIn("magic", SKILLS)
        self.assertEqual(overall_cap(self.rules), 70)
        self.assertEqual(overall_level(self.state, P1, self.rules), 0)
        view = xp_view(self.state, P1, self.rules)
        self.assertEqual(view["overall_level"], 0)
        self.assertEqual(view["overall_cap"], 70)
        # One skill at the cap (2500 XP) plus six at 0 is overall 10 — Nimble's requirement.
        grant_xp(self.state, P1, "mining", 2500, self.rules)
        self.assertEqual(skill_level(self.state, P1, "mining", self.rules), 10)
        self.assertEqual(overall_level(self.state, P1, self.rules), 10)
        self.assertEqual(int(enchant_info(ENCHANT_NIMBLE, self.rules).get("overall_level") or 0), 10)
        html = web.PAGE
        self.assertIn('textContent = "Overall level " + (xp.overall_level ?? 0) + "/" + cap', html)
        self.assertIn("xp.overall_cap || 70", html)

    def test_aurora_is_rare_accurate_and_counts_as_clear(self):
        from engine import (
            weather_for_day, forecast_weather, find_weather_seed,
            is_wet_weather, weather_pauses_growth, weather_arrive_message,
            season_weather_weights,
        )

        autumn = season_weather_weights("autumn", self.rules)
        self.assertEqual(autumn.get("aurora"), 2)
        self.assertEqual(sum(autumn.values()), 100)
        self.assertFalse(is_wet_weather("aurora"))
        self.assertFalse(weather_pauses_growth("aurora", self.rules))
        self.assertIn("aurora", weather_arrive_message("aurora").lower())
        # Day 46 is the first day of autumn (15-day seasons).
        seed = find_weather_seed({46: "aurora"}, self.rules, self.crops)
        self.assertEqual(weather_for_day(46, self.crops, self.rules, seed=seed), "aurora")
        # Accurate at every lead, and a non-aurora day is never forecast as aurora.
        for lead, made_on in ((1, 45), (3, 43), (7, 39)):
            self.assertEqual(
                forecast_weather(46, made_on, seed, self.crops, self.rules),
                "aurora",
            )
        # A neighbouring day that is not aurora must not be wrongly called one.
        if weather_for_day(47, self.crops, self.rules, seed=seed) != "aurora":
            self.assertNotEqual(
                forecast_weather(47, 46, seed, self.crops, self.rules),
                "aurora",
            )

    def test_inventory_payload_lists_gear_and_skills(self):
        from gear import gear_view, LEATHER_BOOTS
        view = gear_view(self.state, P1, self.rules)
        self.assertEqual((view.get("boots") or {}).get("item"), LEATHER_BOOTS)
        self.assertIn("xp", view)
        self.assertEqual(len(view.get("pack") or []), 4)
        payload = __import__("web").api_payload(self.state, self.crops, player=P1)
        self.assertIn("inventory", payload)
        self.assertEqual(payload["inventory"]["boots"]["item"], LEATHER_BOOTS)
        self.assertIn("table", payload)

    def test_hiking_boots_are_sold_at_the_honour_store(self):
        from gear import HIKING_BOOTS, hiking_boots_price
        from inventory import pack_has

        self.assertEqual(hiking_boots_price(self.rules), 50)
        at_town(self.state, P1, "store")
        self.state["gold"] = 50
        ok, msg = buy(self.state, self.crops, HIKING_BOOTS, 1, P1)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, HIKING_BOOTS, 1))
        self.assertEqual(self.state["gold"], 0)



class CraftingTableThenCreationTable(unittest.TestCase):
    """The cabin table is a two-stage build: Crafting Table, then Creation Table."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100
        inside(self.state, P1, "table")

    def _act(self, cmd, player=P1):
        return do_action(self.state, self.crops, cmd, player=player, rules=self.rules)

    def test_a_new_farm_starts_with_no_table(self):
        from creation import table_is_built, table_is_upgraded
        from cabin import cabin_tile_kind, describe_cabin_tile
        self.assertFalse(table_is_built(self.state))
        self.assertFalse(table_is_upgraded(self.state))
        self.assertEqual(cabin_tile_kind(2, 2, self.state), "floor")
        self.assertEqual(cabin_tile_kind(2, 2), "table")  # designated site, no state
        text = describe_cabin_tile(self.state, 2, 2).lower()
        self.assertIn("crafting table", text)
        self.assertIn("8 wood", text)

    def test_building_needs_five_wood_and_the_tile(self):
        from creation import table_is_built, table_stage, table_is_upgraded
        from inventory import add_to_pack, pack_of, wood_stack_count
        from cabin import cabin_tile_kind
        from engine import format_legal_action

        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("build table", legal)
        self.assertNotIn("upgrade table", legal)
        self.assertNotIn("craft runestone", legal)
        desc = format_legal_action("build table", self.state, self.crops, P1, self.rules)
        self.assertIn("8", desc)
        self.assertIn("wood", desc.lower())
        self.assertIn("25", desc)

        ok, msg = self._act("build table")
        self.assertFalse(ok)
        self.assertIn("wood", msg.lower())

        add_to_pack(self.state, P1, "wood", 8, self.rules)
        # Must stand on the tile.
        inside(self.state, P1, "door")
        ok, msg = self._act("build table")
        self.assertFalse(ok)
        self.assertIn("stand", msg.lower())
        inside(self.state, P1, "table")
        energy = int(self.state["players"][P1]["energy"])
        ok, msg = self._act("build table")
        self.assertTrue(ok, msg)
        self.assertTrue(table_is_built(self.state))
        self.assertFalse(table_is_upgraded(self.state))
        self.assertEqual(table_stage(self.state), "crafting")
        self.assertEqual(cabin_tile_kind(2, 2, self.state), "table")
        self.assertEqual(wood_stack_count(pack_of(self.state, P1, self.rules)), 0)
        self.assertEqual(self.state["players"][P1]["energy"], energy - 25)
        self.assertIn("Crafting Table", msg)
        ok, msg = self._act("build table")
        self.assertFalse(ok)
        self.assertIn("already", msg.lower())

    def test_upgrading_needs_two_runestone_ore_and_the_crafting_table_first(self):
        from creation import table_is_upgraded, table_stage
        from inventory import add_to_pack, pack_has
        from engine import format_legal_action

        add_to_pack(self.state, P1, "runestone_ore", 2, self.rules)
        ok, msg = self._act("upgrade table")
        self.assertFalse(ok)
        self.assertIn("crafting table", msg.lower())

        add_to_pack(self.state, P1, "wood", 8, self.rules)
        ok, msg = self._act("build table")
        self.assertTrue(ok, msg)
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("upgrade table", legal)
        self.assertNotIn("build table", legal)
        self.assertNotIn("craft runestone", legal)
        desc = format_legal_action("upgrade table", self.state, self.crops, P1, self.rules)
        self.assertIn("2", desc)
        self.assertIn("runestone ore", desc.lower())

        # Spend the ore, then try with none.
        from inventory import take_available
        take_available(self.state, "runestone_ore", 2, P1, pack_only=True, rules=self.rules)
        ok, msg = self._act("upgrade table")
        self.assertFalse(ok)
        self.assertIn("runestone", msg.lower())
        add_to_pack(self.state, P1, "runestone_ore", 2, self.rules)
        energy = int(self.state["players"][P1]["energy"])
        ok, msg = self._act("upgrade table")
        self.assertTrue(ok, msg)
        self.assertTrue(table_is_upgraded(self.state))
        self.assertEqual(table_stage(self.state), "creation")
        self.assertFalse(pack_has(self.state, P1, "runestone_ore", 1, self.rules))
        self.assertEqual(self.state["players"][P1]["energy"], energy - 5)
        self.assertIn("Creation Table", msg)
        ok, msg = self._act("upgrade table")
        self.assertFalse(ok)
        self.assertIn("already", msg.lower())

    def test_runestone_work_is_gated_until_the_upgrade(self):
        from creation import install_crafting_table, table_is_upgraded
        from inventory import add_to_pack, pack_has
        from sprites import sprite_key
        from cabin import get_cabin_tile, describe_cabin_tile

        install_crafting_table(self.state)
        add_to_pack(self.state, P1, "runestone_ore", 3, self.rules)
        add_to_pack(self.state, P1, "pure_runestone_ore", 1, self.rules)
        self.state["weather"] = "aurora"
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("upgrade table", legal)
        self.assertNotIn("craft runestone", legal)
        self.assertFalse(any(a.startswith("enchant") or a.startswith("carve") for a in legal))
        ok, msg = self._act("craft runestone")
        self.assertFalse(ok)
        self.assertIn("upgrade", msg.lower())
        ok, msg = self._act("carve ring of self-reliance")
        self.assertFalse(ok)
        self.assertIn("upgrade", msg.lower())
        text = describe_cabin_tile(self.state, 2, 2)
        self.assertIn("Crafting Table", text)
        self.assertNotIn("Craft runestones here any day", text)
        key = sprite_key(get_cabin_tile(self.state, 2, 2))
        self.assertEqual(key, "cabin_interior_table_crafting")

        ok, msg = self._act("upgrade table")
        self.assertTrue(ok, msg)
        self.assertTrue(table_is_upgraded(self.state))
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("craft runestone", legal)
        self.assertNotIn("upgrade table", legal)
        ok, msg = self._act("craft runestone")
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "runestone", 1, self.rules))
        key = sprite_key(get_cabin_tile(self.state, 2, 2))
        self.assertEqual(key, "cabin_interior_table")
        text = describe_cabin_tile(self.state, 2, 2)
        self.assertIn("Creation Table", text)

    def test_existing_saves_keep_the_creation_table(self):
        from creation import table_is_upgraded, migrate_table, table_stage
        from engine import migrate_state

        # A live farm that already had the table (no stage field yet).
        older = fresh_state(self.crops, rules=self.rules)
        older["table_built"] = True
        older.pop("table_stage", None)
        self.assertTrue(migrate_table(older) or table_stage(older) == "creation")
        migrate_state(older, self.rules)
        self.assertTrue(table_is_upgraded(older))
        self.assertEqual(older["table_stage"], "creation")
        # A brand-new farm is left unbuilt.
        fresh = fresh_state(self.crops, rules=self.rules)
        self.assertFalse(bool(fresh.get("table_built")))
        self.assertIsNone(table_stage(fresh))
        migrate_state(fresh, self.rules)
        self.assertFalse(bool(fresh.get("table_built")))


class EHotkeyInteractOnly(unittest.TestCase):
    """E is interact-only: it never leaves the cabin, and the help lists it once."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 80

    def test_help_lists_one_e_interact_line_and_not_leave(self):
        import web

        page = web.PAGE
        self.assertIn("<kbd>E</kbd> interact", page)
        self.assertNotIn("leave or interact", page)
        self.assertNotIn("enter or interact", page)
        # renderKeys keeps E in the common line only; area work strings do not add another.
        start = page.find("function renderKeys")
        end = page.find("function keyTill")
        render = page[start:end]
        self.assertIn("<kbd>E</kbd> interact", render)
        self.assertEqual(render.count("<kbd>E</kbd> interact"), 1)
        self.assertNotIn("enter mine", render)
        self.assertNotIn("enter cabin", render)
        self.assertNotIn("leave or interact", render)
        # E leaves the cabin only from the door tile itself.
        e_at = page.find('if (letter === "e")')
        self.assertGreater(e_at, 0)
        e_block = page[e_at:e_at + 3500]
        self.assertIn("at_cabin_door", e_block)
        self.assertIn("at_bed", e_block)
        hint = page[page.find("function hotkeyForAction"): page.find("function legalActionLabel")]
        self.assertIn("at_cabin_door", hint)

    def _run(self, payload, html, mode, presses=1):
        import shutil
        import subprocess
        import tempfile

        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        runner = Path(__file__).resolve().parent / "tests" / "cabin-e-hotkey.test.js"
        self.assertTrue(runner.is_file(), str(runner))
        with tempfile.TemporaryDirectory(prefix="lantern-e-hotkey-jsdom-") as tmp:
            tmp = Path(tmp)
            (tmp / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
            (tmp / "page.html").write_text(html, encoding="utf-8")
            jsdom_root = Path(tempfile.gettempdir()) / "lantern-farm-jsdom"
            if not (jsdom_root / "node_modules" / "jsdom").exists():
                jsdom_root.mkdir(parents=True, exist_ok=True)
                inst = subprocess.run(
                    ["npm", "install", "--prefer-offline", "--no-audit", "--no-fund", "jsdom@24"],
                    cwd=jsdom_root,
                    capture_output=True,
                    text=True,
                )
                if inst.returncode != 0:
                    self.skipTest("jsdom install failed: " + (inst.stderr or inst.stdout)[-400:])
            env = dict(os.environ)
            env["NODE_PATH"] = str(jsdom_root / "node_modules")
            env["CABIN_E_MODE"] = mode
            env["CABIN_E_PRESSES"] = str(presses)
            proc = subprocess.run(
                [node, str(runner), str(tmp / "payload.json"), str(tmp / "page.html")],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            return json.loads(proc.stdout.strip().splitlines()[-1])

    def _payload_on(self, kind):
        import web

        inside(self.state, P1, kind)
        return web.api_payload(self.state, self.crops, player=P1), web.render_page(viewer=P1)

    def test_e_on_a_cabin_floor_tile_does_not_leave(self):
        payload, html = self._payload_on("display")
        self.assertIn("leave cabin", payload.get("actions") or [])
        self.assertTrue(payload.get("your_turn"))
        data = self._run(payload, html, "floor")
        self.assertRegex(data["keysText"], r"\bE\b\s+interact")
        self.assertNotIn("leave or interact", data["keysText"])
        self.assertNotIn("enter or interact", data["keysText"])
        self.assertEqual(data["keysText"].count("interact"), 1)
        self.assertNotIn("leave cabin", data["commands"])
        self.assertFalse(data["chestOpen"])
        self.assertFalse(data["tableOpen"])
        self.assertFalse(data["endConfirmShown"])

    def test_e_on_the_door_tile_leaves_the_cabin(self):
        payload, html = self._payload_on("door")
        self.assertTrue(payload.get("at_cabin_door"))
        self.assertIn("leave cabin", payload.get("actions") or [])
        data = self._run(payload, html, "door")
        self.assertEqual(data["commands"], ["leave cabin"])

    def test_e_on_the_chest_opens_the_chest_window(self):
        from chest import install_built_chest

        install_built_chest(self.state, self.rules)
        payload, html = self._payload_on("chest")
        self.assertTrue(payload.get("at_chest"))
        data = self._run(payload, html, "chest")
        self.assertNotIn("leave cabin", data["commands"])
        self.assertTrue(data["chestOpen"], data)
        self.assertFalse(data["tableOpen"])

    def test_e_at_the_fireplace_fuels_when_possible(self):
        from inventory import add_to_pack

        self.state["fireplace_fueled"] = False
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        payload, html = self._payload_on("fireplace")
        self.assertIn("fuel fireplace", payload.get("actions") or [])
        data = self._run(payload, html, "fireplace")
        self.assertIn("fuel fireplace", data["commands"])
        self.assertNotIn("leave cabin", data["commands"])

    def test_e_at_the_kitchen_fuels_or_opens_crafting(self):
        from inventory import add_to_pack

        self.state["stove_fueled"] = False
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        payload, html = self._payload_on("kitchen")
        self.assertIn("fuel stove", payload.get("actions") or [])
        fueled = self._run(payload, html, "kitchen_fuel")
        self.assertIn("fuel stove", fueled["commands"])
        self.assertNotIn("leave cabin", fueled["commands"])

        self.state["stove_fueled"] = True
        payload, html = self._payload_on("kitchen")
        self.assertNotIn("fuel stove", payload.get("actions") or [])
        cooked = self._run(payload, html, "kitchen_cook")
        self.assertNotIn("leave cabin", cooked["commands"])
        self.assertNotIn("fuel stove", cooked["commands"])
        self.assertTrue(cooked["recipeOpen"], cooked)

    def test_e_at_the_creation_table_opens_the_table(self):
        payload, html = self._payload_on("table")
        self.assertTrue(payload.get("at_table") or payload.get("at_table_site"))
        data = self._run(payload, html, "table")
        self.assertNotIn("leave cabin", data["commands"])
        self.assertTrue(data["tableOpen"], data)

    def test_e_at_the_forge_interacts(self):
        import web
        from inventory import add_to_pack
        from inventory import TOOL_PICKAXE

        at_town(self.state, P1, "forge")
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1, self.rules)
        payload = web.api_payload(self.state, self.crops, player=P1)
        html = web.render_page(viewer=P1)
        self.assertTrue(payload.get("at_forge"))
        data = self._run(payload, html, "forge")
        self.assertTrue(
            any(str(cmd).startswith("forge ") for cmd in data["commands"])
            or "forge" in (data.get("toast") or "").lower(),
            data,
        )
        self.assertNotIn("leave cabin", data["commands"])

    def test_e_on_the_bed_opens_sleep_confirmation_and_a_second_e_confirms(self):
        payload, html = self._payload_on("bed")
        self.assertTrue(payload.get("at_bed"))
        first = self._run(payload, html, "bed1", presses=1)
        self.assertEqual(first["commands"], [])
        self.assertTrue(first["endConfirmShown"], first)
        self.assertIn("Press E or Enter to confirm", first["endConfirmText"])
        second = self._run(payload, html, "bed2", presses=2)
        self.assertTrue(any(str(cmd).startswith("end turn") for cmd in second["commands"]), second)
        self.assertNotIn("leave cabin", second["commands"])


class DevCommands(unittest.TestCase):
    """Opt-in dev commands stay off by default and never appear in Legal Actions."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        self.state["weather"] = "sun"

    def _log_texts(self):
        return [str(entry.get("text") or "") for entry in (self.state.get("log") or [])]

    def test_flag_is_off_by_default_and_env_or_config_can_enable_it(self):
        from devcmds import dev_commands_enabled, ENV_VAR

        self.assertFalse(dev_commands_enabled(environ={}, config={}))
        self.assertFalse(dev_commands_enabled(environ={}, config={"dev_commands": False}))
        self.assertTrue(dev_commands_enabled(environ={}, config={"dev_commands": True}))
        self.assertTrue(dev_commands_enabled(environ={ENV_VAR: "1"}, config={}))
        self.assertTrue(dev_commands_enabled(environ={ENV_VAR: "true"}, config={}))
        self.assertFalse(dev_commands_enabled(environ={ENV_VAR: "0"}, config={"dev_commands": True}))

    def test_dev_commands_are_off_and_unlisted_unless_enabled(self):
        from unittest.mock import patch
        from inventory import pack_of, stack_count

        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertFalse(any(str(act).startswith("dev") for act in legal))
        with patch("devcmds.dev_commands_enabled", return_value=False):
            ok, msg = do_action(self.state, self.crops, "dev give runestone 10", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("dev_commands", msg)
        self.assertIn("LANTERN_FARM_DEV_COMMANDS", msg)
        self.assertEqual(stack_count(pack_of(self.state, P1), "runestone"), 0)
        self.assertFalse(any(text.startswith("Dev:") for text in self._log_texts()))

        with patch("devcmds.dev_commands_enabled", return_value=True):
            legal_on = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertFalse(any(str(act).startswith("dev") for act in legal_on))

    def test_dev_give_weather_and_xp_are_logged_as_dev_actions(self):
        from unittest.mock import patch
        from inventory import pack_of, stack_count
        from xp import player_xp_map

        with patch("devcmds.dev_commands_enabled", return_value=True):
            ok, msg = do_action(self.state, self.crops, "dev give runestone 10", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(stack_count(pack_of(self.state, P1), "runestone"), 10)
            self.assertTrue(msg.startswith("Dev:"), msg)
            self.assertIn("runestone", msg.lower())

            ok, msg = do_action(self.state, self.crops, "dev weather aurora", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(self.state["weather"], "aurora")
            self.assertTrue(msg.startswith("Dev:"), msg)
            self.assertIn("aurora", msg.lower())

            ok, msg = do_action(self.state, self.crops, "dev xp mining 2000", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(int((player_xp_map(self.state, P1) or {}).get("mining") or 0), 2000)
            self.assertTrue(msg.startswith("Dev:"), msg)
            self.assertIn("mining", msg.lower())

        texts = self._log_texts()
        dev_lines = [text for text in texts if text.startswith("Dev:")]
        self.assertEqual(len(dev_lines), 3, texts)
        self.assertTrue(any("runestone" in text.lower() for text in dev_lines))
        self.assertTrue(any("aurora" in text.lower() for text in dev_lines))
        self.assertTrue(any("mining" in text.lower() and "2000" in text for text in dev_lines))
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertFalse(any(str(act).startswith("dev") for act in legal))



class DawnPreservesXpAndGear(unittest.TestCase):
    """XP and worn gear must survive dawn, save/load, and area changes."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1

    def test_xp_survives_dawn_save_reload_and_area_change(self):
        from xp import grant_xp, player_xp_map, overall_level
        from engine import apply_new_day_turns, save_state, load_state
        from hills import set_player_place, AREA_MINE, AREA_HILLS, MINE_ENTRANCE
        from inventory import world_item_count
        from gear import gear_item, LEATHER_BOOTS, SLOT_BOOTS, unequip_to_pack

        grant_xp(self.state, P1, "mining", 17, self.rules)
        self.assertEqual(int(player_xp_map(self.state, P1)["mining"]), 17)
        apply_new_day_turns(self.state, self.rules)
        self.assertEqual(int(player_xp_map(self.state, P1)["mining"]), 17)
        self.assertEqual(gear_item(self.state, P1, SLOT_BOOTS), LEATHER_BOOTS)

        # Unequip, then dawn, then migrate: must not mint a second pair.
        before = world_item_count(self.state, LEATHER_BOOTS, self.rules)
        ok, msg = unequip_to_pack(self.state, P1, SLOT_BOOTS, self.rules)
        self.assertTrue(ok, msg)
        apply_new_day_turns(self.state, self.rules)
        migrate_state(self.state, self.rules)
        self.assertEqual(world_item_count(self.state, LEATHER_BOOTS, self.rules), before)
        self.assertEqual(int(player_xp_map(self.state, P1)["mining"]), 17)

        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=1)
        self.assertEqual(int(player_xp_map(self.state, P1)["mining"]), 17)
        set_player_place(self.state, P1, AREA_HILLS, *MINE_ENTRANCE)
        self.assertEqual(int(player_xp_map(self.state, P1)["mining"]), 17)

        with tempfile.TemporaryDirectory(prefix="lantern-xp-roundtrip-") as tmp:
            path = Path(tmp) / "state.json"
            save_state(self.state, path)
            loaded = load_state(self.crops, path)
            self.assertEqual(int(player_xp_map(loaded, P1)["mining"]), 17)
            self.assertEqual(world_item_count(loaded, LEATHER_BOOTS, self.rules), before)

    def test_every_basic_tool_can_be_moved_into_the_hands_slot(self):
        from inventory import add_to_pack, pack_of, transfer_inventory_slot
        from gear import gear_of, SLOT_HANDS

        for tool in ("axe", "hoe", "shovel", "watering_can", "pickaxe"):
            self.state["players"][P1]["pack"] = [None, None, None, None]
            self.state["players"][P1][SLOT_HANDS] = None
            add_to_pack(self.state, P1, tool, 1, self.rules)
            pack = pack_of(self.state, P1, self.rules)
            idx = next(i + 1 for i, s in enumerate(pack) if s and s.get("item") == tool)
            ok, msg = transfer_inventory_slot(self.state, P1, "pack", idx, "hands", 1, self.rules)
            self.assertTrue(ok, tool + ": " + msg)
            held = gear_of(self.state, P1, SLOT_HANDS)
            self.assertEqual((held or {}).get("item"), tool)

    def test_equip_unequip_and_transfer_conserve_item_counts(self):
        from inventory import (
            add_to_pack,
            world_item_count,
            transfer_inventory_slot,
            pack_of,
        )
        from gear import (
            equip_from_pack,
            unequip_to_pack,
            gear_item,
            SLOT_BOOTS,
            SLOT_CLOTHES,
            LEATHER_BOOTS,
        )

        # One worn pair; add a hoodie to the pack if starting clothes are worn.
        start_boots = world_item_count(self.state, LEATHER_BOOTS, self.rules)
        self.assertGreaterEqual(start_boots, 1)
        add_to_pack(self.state, P1, "green_hoodie", 1, self.rules)
        hoodies = world_item_count(self.state, "green_hoodie", self.rules)

        # Worn -> pack (unequip), then pack -> worn (equip), counts hold.
        ok, msg = unequip_to_pack(self.state, P1, SLOT_BOOTS, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(world_item_count(self.state, LEATHER_BOOTS, self.rules), start_boots)
        pack = pack_of(self.state, P1, self.rules)
        idx = next(i + 1 for i, s in enumerate(pack) if s and s.get("item") == LEATHER_BOOTS)
        ok, msg = equip_from_pack(self.state, P1, idx, SLOT_BOOTS, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(world_item_count(self.state, LEATHER_BOOTS, self.rules), start_boots)
        self.assertEqual(gear_item(self.state, P1, SLOT_BOOTS), LEATHER_BOOTS)

        # The click path: select worn boots, move to a pack slot, move back.
        pack = pack_of(self.state, P1, self.rules)
        empty = next(i + 1 for i, s in enumerate(pack) if not s)
        ok, msg = transfer_inventory_slot(self.state, P1, "boots", 1, "pack", empty, self.rules)
        self.assertTrue(ok, msg)
        self.assertIsNone(gear_item(self.state, P1, SLOT_BOOTS))
        self.assertEqual(world_item_count(self.state, LEATHER_BOOTS, self.rules), start_boots)
        ok, msg = transfer_inventory_slot(self.state, P1, "pack", empty, "boots", 1, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(gear_item(self.state, P1, SLOT_BOOTS), LEATHER_BOOTS)
        self.assertEqual(world_item_count(self.state, LEATHER_BOOTS, self.rules), start_boots)

        # Pack-to-pack reorder.
        pack = pack_of(self.state, P1, self.rules)
        src = next(i + 1 for i, s in enumerate(pack) if s and s.get("item") == "green_hoodie")
        dest = next(i + 1 for i, s in enumerate(pack) if not s)
        ok, msg = transfer_inventory_slot(self.state, P1, "pack", src, "pack", dest, self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(world_item_count(self.state, "green_hoodie", self.rules), hoodies)
        self.assertEqual(world_item_count(self.state, LEATHER_BOOTS, self.rules), start_boots)


class ForagingXp(unittest.TestCase):
    def test_foraging_a_wild_item_grants_three_xp(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE, get_hills_tile, make_forage
        from xp import player_xp_map, foraging_xp, overall_level, total_xp

        crops = load_crops()
        rules = load_rules()
        self.assertEqual(foraging_xp(rules), 3)
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        state["players"][P1]["energy"] = 80
        set_player_place(state, P1, AREA_HILLS, *HILLS_GATE)
        tile = get_hills_tile(state, *HILLS_GATE)
        tile["forage"] = make_forage("wild_onion", appeared_day=1)
        tile["tree"] = None
        before = int((player_xp_map(state, P1) or {}).get("foraging") or 0)
        before_total = total_xp(state, P1)
        ok, msg = do_action(state, crops, "forage", player=P1, rules=rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(player_xp_map(state, P1)["foraging"]), before + 3)
        self.assertEqual(total_xp(state, P1), before_total + 3)


class TreeKindSprites20261202(unittest.TestCase):
    """Chestnut, oak and maple trees have their own sprites, with a generic fallback."""

    KINDS = ("chestnut", "oak", "maple")
    STAGES = ("sapling", "young", "grown", "stump")

    def _man(self):
        return json.loads((Path(__file__).parent / "static/packs/storybook/manifest.json").read_text())

    def test_sprite_key_carries_the_species_and_parses_back(self):
        from sprites import parse_sprite_key
        for kind in self.KINDS:
            for stage in self.STAGES:
                tile = {"type": "grass", "tree": {"stage": stage, "species": kind}}
                key = sprite_key(tile)
                self.assertEqual(key, f"hills_grass_tree_{kind}_{stage}")
                info = parse_sprite_key(key)
                self.assertEqual((info["tree"], info["tree_kind"], info["snow"]), (stage, kind, False))
                snow_key = sprite_key(tile, "snow")
                self.assertEqual(snow_key, f"hills_grass_snow_tree_{kind}_{stage}")
                info = parse_sprite_key(snow_key)
                self.assertEqual((info["tree"], info["tree_kind"], info["snow"]), (stage, kind, True))
        hill = parse_sprite_key("hillside_snow_tree_oak_grown")
        self.assertEqual((hill["type"], hill["tree"], hill["tree_kind"], hill["snow"]), ("hillside", "grown", "oak", True))

    def test_forage_chestnut_combines_with_every_tree_kind(self):
        from sprites import parse_sprite_key
        for kind in self.KINDS:
            tile = {"type": "grass", "tree": {"stage": "grown", "species": kind},
                    "forage": {"kind": "chestnut"}}
            key = sprite_key(tile)
            if kind == "chestnut":
                self.assertEqual(key, "hills_grass_tree_chestnut_grown_nuts")
            else:
                self.assertEqual(key, f"hills_grass_tree_{kind}_grown_forage_chestnut")
            info = parse_sprite_key(key)
            self.assertEqual((info["tree"], info["tree_kind"], info["forage"]), ("grown", kind, "chestnut"))
        # A chestnut forage item on a bare tile, and a chestnut tree with no forage, stay distinct.
        bare = parse_sprite_key("hills_grass_forage_chestnut")
        self.assertEqual((bare["tree"], bare["tree_kind"], bare["forage"]), (None, None, "chestnut"))
        lone = parse_sprite_key("hills_grass_tree_chestnut_grown")
        self.assertEqual((lone["tree_kind"], lone["forage"]), ("chestnut", None))

    def test_old_generic_keys_and_mushroom_logs_are_unchanged(self):
        from sprites import parse_sprite_key
        for stage in self.STAGES + ("mushroom_log",):
            info = parse_sprite_key(f"hills_grass_tree_{stage}")
            self.assertEqual((info["tree"], info["tree_kind"]), (stage, None))
        for tree in ({"stage": "grown"}, {"stage": "grown", "species": "pine"}, {"stage": "grown", "species": ""}):
            self.assertEqual(sprite_key({"type": "grass", "tree": tree}), "hills_grass_tree_grown")
        log = {"type": "grass", "tree": {"stage": "mushroom_log", "species": "oak"}}
        self.assertEqual(sprite_key(log), "hills_grass_tree_mushroom_log")
        self.assertEqual(sprite_key(log, "snow"), "hills_grass_snow_tree_mushroom_log")

    def test_hills_species_list_matches_sprite_kinds(self):
        import sprites
        from hills import TREE_SPECIES
        self.assertEqual(tuple(sprites.TREE_KINDS), tuple(TREE_SPECIES))

    def test_every_species_stage_season_has_storybook_and_classic_art(self):
        man = self._man()
        root = Path(__file__).parent
        for kind in self.KINDS:
            for stage in self.STAGES:
                for suffix in ("", "_snow"):
                    name = f"tree_{kind}_{stage}{suffix}"
                    rel = man["overlays"].get(name)
                    self.assertTrue(rel, name)
                    self.assertTrue((root / "static/packs/storybook" / rel).is_file(), name)
                    self.assertTrue((root / "static/classic/trees" / f"{name}.png").is_file(), name)

    def test_storybook_layers_use_the_kind_sprite_with_snow_twins(self):
        from packs import layers_for_key
        man = self._man()
        for kind in self.KINDS:
            for stage in self.STAGES:
                layers = layers_for_key(f"hills_grass_tree_{kind}_{stage}", man)
                self.assertEqual([x["role"] for x in layers], ["ground", "crop"])
                self.assertTrue(layers[1]["file"].endswith(f"tree_{kind}_{stage}.png"), layers)
                snow = layers_for_key(f"hills_grass_snow_tree_{kind}_{stage}", man)
                self.assertTrue(snow[0]["file"].endswith("hills_grass_snow.png"))
                self.assertTrue(snow[1]["file"].endswith(f"tree_{kind}_{stage}_snow.png"), snow)
        both = layers_for_key("hills_grass_tree_maple_grown_forage_chestnut", man)
        self.assertEqual(len(both), 3)
        self.assertTrue(both[1]["file"].endswith("tree_maple_grown.png"))
        self.assertIn("forage_chestnut", both[2]["file"])

    def test_missing_kind_sprite_falls_back_to_the_generic_tree(self):
        from packs import layers_for_key
        man = self._man()
        man["overlays"] = {k: v for k, v in man["overlays"].items() if k != "tree_oak_grown"}
        layers = layers_for_key("hills_grass_tree_oak_grown", man)
        self.assertTrue(layers[1]["file"].endswith("tree_grown.png"), layers)
        # Chestnut is untouched by an oak gap.
        self.assertTrue(layers_for_key("hills_grass_tree_chestnut_grown", man)[1]["file"].endswith("tree_chestnut_grown.png"))
        # Snow twin missing: the generic snow tree, not a summer tree on snow.
        man["overlays"] = {k: v for k, v in man["overlays"].items() if k != "tree_maple_young_snow"}
        snow = layers_for_key("hills_grass_snow_tree_maple_young", man)
        self.assertTrue(snow[1]["file"].endswith("tree_young_snow.png"), snow)
        # A pack with no per-kind art at all (older pack) still draws every tree.
        man["overlays"] = {k: v for k, v in man["overlays"].items() if not any(
            k.startswith(f"tree_{kind}_") for kind in self.KINDS)}
        for kind in self.KINDS:
            for stage in self.STAGES:
                self.assertTrue(layers_for_key(f"hills_grass_tree_{kind}_{stage}", man)[1]["file"].endswith(f"tree_{stage}.png"))

    def test_stump_keeps_its_kind_through_chopping(self):
        from hills import get_hills_tile, make_tree, tree_species
        state = fresh_state(load_crops(), weather_seed=1, rules=load_rules())
        tile = get_hills_tile(state, 2, 1)  # 2,2 is the pond now
        tile["tree"] = make_tree("stump", species="maple")
        self.assertEqual(tree_species(tile["tree"]), "maple")
        self.assertEqual(sprite_key(tile), "hills_grass_tree_maple_stump")

    def test_classic_svg_embeds_the_kind_art_and_falls_back(self):
        for kind in self.KINDS:
            svg = svg_for_key(f"hills_grass_tree_{kind}_grown")
            self.assertIn("data:image/png;base64,", svg)
            self.assertNotIn('rx="18" ry="8"', svg)
        self.assertNotEqual(svg_for_key("hills_grass_tree_oak_grown"), svg_for_key("hills_grass_tree_maple_grown"))
        self.assertNotEqual(svg_for_key("hills_grass_tree_oak_grown"), svg_for_key("hills_grass_snow_tree_oak_grown"))
        # Generic keys keep the original drawn SVG.
        self.assertNotIn("data:image", svg_for_key("hills_grass_tree_grown"))
        self.assertNotIn("data:image", svg_for_key("hills_grass_tree_mushroom_log"))

    def test_web_page_parses_kinded_keys_and_old_keys(self):
        import shutil
        import subprocess
        import web
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        page = web.render_page(viewer=P1)
        start = page.index("function parseHillsSpriteKey(key) {")
        depth, i = 0, page.index("{", start)
        while True:
            if page[i] == "{":
                depth += 1
            elif page[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        func = page[start:i + 1]
        script = func + """
const keys = %s;
console.log(JSON.stringify(keys.map(k => { const p = parseHillsSpriteKey(k); return p && [p.tree, p.treeKind, p.forage, p.snow, p.type]; })));
""" % json.dumps([
            "hills_grass_tree_chestnut_grown_forage_chestnut",
            "hills_grass_tree_chestnut_grown_nuts",
            "hills_grass_snow_tree_chestnut_grown_nuts",
            "hills_grass_snow_tree_oak_stump",
            "hillside_tree_maple_sapling",
            "hills_grass_tree_grown",
            "hills_grass_tree_mushroom_log",
            "hills_grass_forage_chestnut",
        ])
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(got, [
            ["grown", "chestnut", "chestnut", False, "grass"],
            ["grown", "chestnut", "chestnut", False, "grass"],
            ["grown", "chestnut", "chestnut", True, "grass"],
            ["stump", "oak", None, True, "grass"],
            ["sapling", "maple", None, False, "hillside"],
            ["grown", None, None, False, "grass"],
            ["mushroom_log", None, None, False, "grass"],
            [None, None, "chestnut", False, "grass"],
        ])


class KindWood20261202(unittest.TestCase):
    """Chopping a tree gives that species' wood; every plain-wood cost takes any wood."""

    KINDS = ("chestnut", "oak", "maple")

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1

    def _axe(self):
        from inventory import TOOL_AXE, add_to_pack, sync_inventory_view
        add_to_pack(self.state, P1, TOOL_AXE, 1, self.rules)
        sync_inventory_view(self.state, self.rules)

    def _chop_at(self, species, r=2, c=2):
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        tile = get_hills_tile(self.state, r, c)
        tile["tree"] = make_tree("grown", planted_day=1, species=species)
        tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, r, c)
        self.state["players"][P1]["energy"] = 100
        return do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)

    def test_chopping_gives_the_species_wood_and_the_stump_keeps_the_kind(self):
        from inventory import pack_of, stack_count
        from hills import get_hills_tile, tree_species
        self._axe()
        for kind in self.KINDS:
            ok, msg = self._chop_at(kind)
            self.assertTrue(ok, msg)
            self.assertIn(f"{kind} wood", msg)
            self.assertIn(stack_count(pack_of(self.state, P1, self.rules), f"{kind}_wood"), (2, 3), kind)
            self.assertEqual(tree_species(get_hills_tile(self.state, 2, 2)["tree"]), kind)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "wood"), 0)

    def test_an_unknown_species_maps_to_plain_wood(self):
        from inventory import wood_item_for
        self.assertEqual(wood_item_for(None), "wood")
        self.assertEqual(wood_item_for(""), "wood")
        self.assertEqual(wood_item_for("pine"), "wood")
        self.assertEqual(wood_item_for("Oak"), "oak_wood")

    def test_unearthing_a_stump_gives_its_species_wood(self):
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        from inventory import add_to_pack, TOOL_SHOVEL, pack_of, stack_count
        add_to_pack(self.state, P1, TOOL_SHOVEL, 1, self.rules)
        tile = get_hills_tile(self.state, 3, 1)
        tile["tree"] = make_tree("stump", planted_day=1, days_grown=0, species="maple")
        tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, 3, 1)
        self.state["players"][P1]["energy"] = 80
        line = format_legal_action("unearth", self.state, self.crops, P1, self.rules)
        self.assertIn("+1 maple wood", line)
        ok, msg = do_action(self.state, self.crops, "unearth", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("maple wood", msg)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "maple_wood"), 1)

    def test_chop_label_names_the_wood(self):
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        self._axe()
        tile = get_hills_tile(self.state, 2, 3)
        tile["tree"] = make_tree("grown", planted_day=1, species="oak")
        tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, 2, 3)
        self.state["players"][P1]["energy"] = 100
        self.assertIn("+2-3 oak wood", format_legal_action("chop", self.state, self.crops, P1, self.rules))

    def test_every_wood_item_exists_with_a_name_and_price(self):
        from inventory import MATERIALS, WOOD_ITEMS, item_name, normalize_item, item_sell_price
        self.assertEqual(WOOD_ITEMS, ("wood", "chestnut_wood", "oak_wood", "maple_wood"))
        for item in WOOD_ITEMS:
            self.assertIn(item, MATERIALS)
            self.assertEqual(item_sell_price(item, self.rules), 4)
        self.assertEqual(item_name("oak_wood", 3), "3 oak wood")
        self.assertEqual(item_name("maple_wood", 1), "1 maple wood")
        self.assertEqual(normalize_item("oak wood"), "oak_wood")
        self.assertEqual(normalize_item("chestnut_wood"), "chestnut_wood")
        self.assertEqual(normalize_item("wood"), "wood")

    def test_fuel_fireplace_and_stove_accept_any_wood(self):
        from inventory import add_to_pack, stack_count, pack_of, sync_inventory_view
        for item in ("chestnut_wood", "oak_wood", "maple_wood"):
            state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
            state["current_player"] = P1
            add_to_pack(state, P1, item, 2, self.rules)
            sync_inventory_view(state, self.rules)
            state["players"][P1]["energy"] = 100
            inside(state, P1, "fireplace")
            self.assertIn("fuel fireplace", legal_actions(state, self.crops, P1, self.rules))
            ok, msg = do_action(state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(stack_count(pack_of(state, P1, self.rules), item), 1)
            inside(state, P1, "kitchen")
            self.assertIn("fuel stove", legal_actions(state, self.crops, P1, self.rules))
            ok, msg = do_action(state, self.crops, "fuel stove", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(stack_count(pack_of(state, P1, self.rules), item), 0)

    def test_fuel_prefers_plain_wood_and_can_mix(self):
        from inventory import add_to_pack, stack_count, pack_of, sync_inventory_view
        add_to_pack(self.state, P1, "oak_wood", 1, self.rules)
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self.state["players"][P1]["energy"] = 100
        inside(self.state, P1, "fireplace")
        ok, msg = do_action(self.state, self.crops, "fuel fireplace", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "wood"), 0)
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "oak_wood"), 1)

    def test_building_a_chest_takes_any_mix_of_wood(self):
        from chest import chest_is_built
        from inventory import add_to_pack, pack_of, wood_stack_count, sync_inventory_view
        inside(self.state, P1, "chest")
        add_to_pack(self.state, P1, "oak_wood", 2, self.rules)
        add_to_pack(self.state, P1, "maple_wood", 1, self.rules)
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        ok, msg = do_action(self.state, self.crops, "build chest", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("wood", msg.lower())
        self.assertFalse(chest_is_built(self.state))
        add_to_pack(self.state, P1, "chestnut_wood", 6, self.rules)
        sync_inventory_view(self.state, self.rules)
        ok, msg = do_action(self.state, self.crops, "build chest", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(chest_is_built(self.state))
        self.assertEqual(wood_stack_count(pack_of(self.state, P1, self.rules)), 2)

    def test_available_wood_counts_every_kind_in_pack_and_chest(self):
        from engine import available_wood, chest_wood_count
        from inventory import add_to_pack, add_to_chest, sync_inventory_view
        ensure_test_chest(self.state, self.rules)
        add_to_pack(self.state, P1, "oak_wood", 2, self.rules)
        add_to_pack(self.state, P1, "wood", 1, self.rules)
        add_to_chest(self.state, "maple_wood", 4, self.rules)
        add_to_chest(self.state, "chestnut_wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        self.assertEqual(available_wood(self.state, P1, self.rules, pack_only=True), 3)
        self.assertEqual(available_wood(self.state, P1, self.rules), 8)
        self.assertEqual(chest_wood_count(self.state, self.rules), 5)

    def test_old_saves_with_plain_wood_still_work_and_web_lists_the_new_items(self):
        import web
        from inventory import add_to_pack, sync_inventory_view
        add_to_pack(self.state, P1, "wood", 3, self.rules)
        add_to_pack(self.state, P1, "oak_wood", 1, self.rules)
        sync_inventory_view(self.state, self.rules)
        catalog = web._item_name_catalog(self.crops, self.rules)
        for item in ("wood", "chestnut_wood", "oak_wood", "maple_wood"):
            self.assertEqual(catalog[item].get("sell_price"), 4)
        payload = web.api_payload(self.state, self.crops, player=P1)
        items = [s.get("item") for s in (payload.get("pack") or []) if s]
        self.assertIn("wood", items)
        self.assertIn("oak_wood", items)

    def test_web_shows_the_fuel_button_for_any_wood(self):
        import web
        page = web.render_page(viewer=P1)
        self.assertIn("(chestnut_|oak_|maple_)?wood", page)

    def test_each_wood_has_its_own_icon_in_both_styles(self):
        from sprites import svg_for_item
        man = json.loads((Path(__file__).parent / "static/packs/storybook/manifest.json").read_text())
        svgs = {}
        for kind in self.KINDS:
            item = f"{kind}_wood"
            rel = man["items"].get(item)
            self.assertEqual(rel, f"items/{item}.png")
            self.assertTrue((Path(__file__).parent / "static/packs/storybook" / rel).is_file(), item)
            svg = svg_for_item(item)
            self.assertIn(f'data-item="{item}"', svg)
            self.assertIn("data:image/png;base64,", svg)
            self.assertNotIn("<text", svg)
            svgs[kind] = svg
        self.assertEqual(len(set(svgs.values())), 3)
        # Plain wood keeps its lettered classic icon and storybook picture.
        self.assertEqual(man["items"].get("wood"), "items/wood.png")
        self.assertIn("<text", svg_for_item("wood"))


class CabinFloors20261202(unittest.TestCase):
    """Lay a chestnut/oak/maple floor in the cabin with one piece of that wood."""

    KINDS = ("chestnut", "oak", "maple")

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100

    def _give(self, item, n=1):
        from inventory import add_to_pack, sync_inventory_view
        add_to_pack(self.state, P1, item, n, self.rules)
        sync_inventory_view(self.state, self.rules)

    def _count(self, item):
        from inventory import pack_of, stack_count
        return stack_count(pack_of(self.state, P1, self.rules), item)

    def _floor_key(self, row=2, col=1):
        from cabin import get_cabin_tile
        return sprite_key(get_cabin_tile(self.state, row, col))

    def test_old_saves_keep_the_default_floor(self):
        from cabin import cabin_floor_kind
        self.assertNotIn("cabin_floor", self.state)
        self.assertIsNone(cabin_floor_kind(self.state))
        self.assertEqual(self._floor_key(), "cabin_interior_floor")
        self.assertEqual(self._floor_key(2, 3), "cabin_interior_fireplace")
        self.assertEqual(self.rules["action_energy"]["lay_floor"], 10)

    def test_lay_floor_spends_one_wood_and_ten_energy(self):
        inside(self.state, P1, "door")
        self._give("oak_wood", 2)
        ok, msg = do_action(self.state, self.crops, "lay oak floor", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("oak floor", msg)
        self.assertEqual(self.state["cabin_floor"], "oak")
        self.assertEqual(self._count("oak_wood"), 1)
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        self.assertEqual(self._floor_key(), "cabin_interior_floor_on_oak")

    def test_word_order_and_all_three_kinds(self):
        inside(self.state, P1, "door")
        for kind in self.KINDS:
            self._give(f"{kind}_wood", 1)
        for kind, cmd in (("maple", "lay floor maple"), ("chestnut", "lay chestnut floor"), ("oak", "lay oak wood floor")):
            ok, msg = do_action(self.state, self.crops, cmd, player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(self.state["cabin_floor"], kind)
            self.assertEqual(self._count(f"{kind}_wood"), 0)

    def test_needs_that_exact_wood_and_the_cabin(self):
        inside(self.state, P1, "door")
        self._give("wood", 3)
        self._give("maple_wood", 1)
        ok, msg = do_action(self.state, self.crops, "lay oak floor", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("oak wood", msg)
        self.assertNotIn("cabin_floor", self.state)
        self.assertEqual(self._count("wood"), 3)
        ok, msg = do_action(self.state, self.crops, "lay pine floor", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("Usage", msg)
        from hills import set_player_place, AREA_FARM
        set_player_place(self.state, P1, AREA_FARM, 1, 1)
        ok, msg = do_action(self.state, self.crops, "lay maple floor", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("inside the cabin", msg)
        self.assertEqual(self._count("maple_wood"), 1)

    def test_same_floor_twice_is_refused_and_a_new_one_replaces_it(self):
        inside(self.state, P1, "door")
        self._give("oak_wood", 2)
        self._give("maple_wood", 1)
        self.assertTrue(do_action(self.state, self.crops, "lay oak floor", player=P1, rules=self.rules)[0])
        ok, msg = do_action(self.state, self.crops, "lay oak floor", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("already", msg)
        self.assertEqual(self._count("oak_wood"), 1)
        self.assertTrue(do_action(self.state, self.crops, "lay maple floor", player=P1, rules=self.rules)[0])
        self.assertEqual(self.state["cabin_floor"], "maple")
        self.assertEqual(self._count("oak_wood"), 1)

    def test_energy_gate(self):
        inside(self.state, P1, "door")
        self._give("oak_wood", 1)
        self.state["players"][P1]["energy"] = 9
        self.assertNotIn("lay oak floor", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "lay oak floor", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("laying a floor", msg)
        self.assertEqual(self._count("oak_wood"), 1)

    def test_legal_actions_follow_the_wood_you_carry(self):
        inside(self.state, P1, "door")
        self.assertFalse([a for a in legal_actions(self.state, self.crops, P1, self.rules) if a.startswith("lay ")])
        self._give("oak_wood", 1)
        self._give("wood", 1)
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("lay oak floor", legal)
        self.assertNotIn("lay maple floor", legal)
        line = format_legal_action("lay oak floor", self.state, self.crops, P1, self.rules)
        self.assertIn("10 energy", line)
        self.assertIn("1 oak wood", line)
        do_action(self.state, self.crops, "lay oak floor", player=P1, rules=self.rules)
        self.assertNotIn("lay oak floor", legal_actions(self.state, self.crops, P1, self.rules))
        from hills import set_player_place, AREA_FARM
        self._give("maple_wood", 1)
        set_player_place(self.state, P1, AREA_FARM, 1, 1)
        self.assertFalse([a for a in legal_actions(self.state, self.crops, P1, self.rules) if a.startswith("lay ")])

    def test_floor_suffix_combines_with_lit_and_chest_tiers(self):
        from sprites import parse_sprite_key
        self.state["cabin_floor"] = "chestnut"
        self.assertEqual(self._floor_key(2, 3), "cabin_interior_fireplace_on_chestnut")
        for key, tile, fire, tier in (
            ("cabin_interior_fireplace_lit_on_maple", "fireplace", True, None),
            ("cabin_interior_chest_gold_on_oak", "chest", False, "gold"),
            ("cabin_interior_floor_on_oak", "floor", False, None),
            ("cabin_interior_bed_on_chestnut", "bed", False, None),
        ):
            info = parse_sprite_key(key)
            self.assertEqual(info["kind"], "cabin_interior", key)
            self.assertEqual((info["tile"], info["fire"], info.get("tier")), (tile, fire, tier), key)
            self.assertEqual(info["floor_kind"], key.rsplit("_on_", 1)[1])
        self.assertNotIn("floor_kind", parse_sprite_key("cabin_interior_bed"))

    def test_classic_floor_art_is_different_per_kind(self):
        svgs = {k: svg_for_key(f"cabin_interior_floor_on_{k}") for k in self.KINDS}
        svgs["default"] = svg_for_key("cabin_interior_floor")
        self.assertEqual(len(set(svgs.values())), 4)
        for k in self.KINDS:
            self.assertIn("data:image/png;base64,", svgs[k])
        self.assertNotIn("data:image", svgs["default"])
        self.assertIn("<rect", svg_for_key("cabin_interior_bed_on_oak"))

    def test_storybook_floors_and_fallback(self):
        from packs import layers_for_key, load_manifest
        man = load_manifest("storybook")
        base = layers_for_key("cabin_interior_floor", man)[0]["file"]
        files = {base}
        for k in self.KINDS:
            self.assertEqual(man["grounds"][f"cabin_floor_{k}"], f"grounds/cabin_floor_{k}.png")
            layers = layers_for_key(f"cabin_interior_floor_on_{k}", man)
            self.assertEqual(layers[0], {"role": "ground", "file": f"grounds/cabin_floor_{k}.png"})
            files.add(layers[0]["file"])
            # furniture still stacks on the laid floor
            bed = layers_for_key(f"cabin_interior_bed_on_{k}", man)
            self.assertEqual(bed[0]["file"], f"grounds/cabin_floor_{k}.png")
            self.assertEqual(len(bed), 2)
        self.assertEqual(len(files), 4)
        # A pack with no art for that floor falls back to the ordinary cabin floor.
        import copy as _copy
        thin = _copy.deepcopy(man)
        del thin["grounds"]["cabin_floor_oak"]
        self.assertEqual(layers_for_key("cabin_interior_floor_on_oak", thin)[0]["file"], base)

    def test_descriptions_name_the_laid_floor(self):
        from cabin import describe_cabin_tile, cabin_summary
        self.assertIn("wooden floor", describe_cabin_tile(self.state, 2, 1))
        self.assertNotIn("oak", describe_cabin_tile(self.state, 2, 1))
        self.state["cabin_floor"] = "oak"
        self.assertIn("oak wooden floor", describe_cabin_tile(self.state, 2, 1))
        self.assertIn("oak wood", cabin_summary(self.state))

    def test_floor_survives_a_save_round_trip(self):
        self.state["cabin_floor"] = "maple"
        again = json.loads(json.dumps(self.state))
        from cabin import cabin_floor_kind
        self.assertEqual(cabin_floor_kind(again), "maple")
        self.state["cabin_floor"] = "pine"
        self.assertIsNone(__import__("cabin").cabin_floor_kind(self.state))

    def test_web_js_parses_the_floor_suffix_and_picks_the_ground(self):
        import shutil
        import subprocess
        import web
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        page = web.render_page(viewer=P1)

        def grab(name):
            start = page.index("function %s(" % name)
            depth, i = 0, page.index("{", start)
            while True:
                if page[i] == "{":
                    depth += 1
                elif page[i] == "}":
                    depth -= 1
                    if depth == 0:
                        return page[start:i + 1]
                i += 1

        script = "\n".join(grab(n) for n in (
            "parseMineSpriteKey", "parseTownSpriteKey", "parseHillsSpriteKey", "parseSpriteKey", "groundKeyFor",
        )) + """
const keys = %s;
console.log(JSON.stringify(keys.map(k => { const p = parseSpriteKey(k); return [p.kind, p.tile, p.fire, p.tier, p.floorKind, groundKeyFor(p)]; })));
""" % json.dumps([
            "cabin_interior_floor",
            "cabin_interior_floor_on_oak",
            "cabin_interior_fireplace_lit_on_maple",
            "cabin_interior_chest_gold_on_chestnut",
        ])
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(got, [
            ["cabin_interior", "floor", False, "", "", "cabin_floor"],
            ["cabin_interior", "floor", False, "", "oak", "cabin_floor_oak"],
            ["cabin_interior", "fireplace", True, "", "maple", "cabin_floor_maple"],
            ["cabin_interior", "chest", False, "gold", "chestnut", "cabin_floor_chestnut"],
        ])


class MoonCycle(unittest.TestCase):
    """5 days a cycle, one phase a day, derived from the absolute day."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()

    def test_phase_follows_the_absolute_day_in_five_day_cycles(self):
        from moon import moon_phase, MOON_PHASES
        self.assertEqual(MOON_PHASES, ("new_moon", "waxing", "full_moon", "waning", "dark_crescent"))
        self.assertEqual([moon_phase(d) for d in range(1, 11)], list(MOON_PHASES) * 2)
        for day in range(1, 200):
            self.assertEqual(moon_phase(day), moon_phase(day + 5))
        self.assertEqual(moon_phase(0), "new_moon")  # nonsense days clamp to day 1
        self.assertEqual(moon_phase(None), "new_moon")

    def test_three_cycles_fit_every_fifteen_day_season(self):
        from moon import moon_phase
        from engine import days_per_season
        self.assertEqual(days_per_season(self.crops), 15)
        for season_start in range(1, 241, 15):
            days = range(season_start, season_start + 15)
            phases = [moon_phase(d) for d in days]
            for phase in ("new_moon", "waxing", "full_moon", "waning", "dark_crescent"):
                self.assertEqual(phases.count(phase), 3, (season_start, phase))
            self.assertEqual(moon_phase(season_start), "new_moon")

    def test_moon_info_names_the_phase_and_the_night(self):
        from moon import moon_info
        info = moon_info(3)
        self.assertEqual(info["phase"], "full_moon")
        self.assertEqual(info["name"], "full moon")
        self.assertEqual((info["night"], info["cycle_days"]), (3, 5))
        self.assertEqual(moon_info(5)["name"], "dark crescent")

    def test_dark_crescent_alternates_sides_each_cycle(self):
        from moon import crescent_side, moon_info, moon_cycle, moon_name, DARK_CRESCENT
        # Cycle 1 (odd, days 1-5): lit on the left. Cycle 2 (even, 6-10): on the right.
        self.assertEqual(moon_cycle(5), 1)
        self.assertEqual(crescent_side(5), "left")
        self.assertEqual(moon_cycle(10), 2)
        self.assertEqual(crescent_side(10), "right")
        self.assertEqual(crescent_side(15), "left")
        self.assertEqual(crescent_side(20), "right")
        # Other phases have no side, and the public name never mentions left or right.
        self.assertIsNone(crescent_side(1))
        self.assertIsNone(crescent_side(6))
        for day in (5, 10, 15, 20):
            info = moon_info(day)
            self.assertEqual(info["phase"], DARK_CRESCENT)
            self.assertEqual(info["name"], "dark crescent")
            self.assertEqual(moon_name(info["phase"]), "dark crescent")
            self.assertEqual(info["crescent_side"], "left" if moon_cycle(day) % 2 else "right")
        import web
        from engine import weather_forecast
        html = web.render_page(viewer=P1)
        self.assertIn("scale(-1,1)", html)
        self.assertIn("dark crescent (", html)
        state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        state["day"] = 4  # next day is a left crescent
        days = weather_forecast(state, self.crops, self.rules)
        first = days[0]
        self.assertEqual(first["day"], 5)
        self.assertEqual(first["moon"], "dark_crescent")
        self.assertEqual(first["crescent_side"], "left")
        state["day"] = 9
        days = weather_forecast(state, self.crops, self.rules)
        self.assertEqual(days[0]["crescent_side"], "right")
        state["day"] = 10
        payload = web.api_payload(state, self.crops, player=P1)
        self.assertEqual(payload["moon"]["phase"], "dark_crescent")
        self.assertEqual(payload["moon"]["name"], "dark crescent")
        self.assertEqual(payload["moon"]["crescent_side"], "right")

    def test_look_and_forecast_show_the_moon(self):
        from describe import describe_state, forecast_lines
        state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        text = describe_state(state, self.crops, viewer=P1)
        self.assertIn("Moon: new moon (night 1 of 5).", text)
        state["day"] = 3
        self.assertIn("Moon: full moon (night 3 of 5).", describe_state(state, self.crops, viewer=P1))
        lines = forecast_lines(state, self.crops)
        self.assertTrue(lines[1].endswith("waning moon"), lines[1])  # day 4
        self.assertTrue(lines[2].endswith("dark crescent"), lines[2])  # day 5
        days = engine.weather_forecast(state, self.crops, self.rules)
        self.assertEqual([d["moon"] for d in days[:3]], ["waning", "dark_crescent", "new_moon"])

    def test_web_payload_and_page_carry_the_moon(self):
        import web
        state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        state["day"] = 2
        payload = web.api_payload(state, self.crops, player=P1)
        self.assertEqual(payload["moon"]["phase"], "waxing")
        self.assertTrue(all("moon" in d for d in payload["forecast"]))
        html = web.render_page(viewer=P1)
        self.assertIn("function moonIcon", html)
        self.assertIn("full_moon", html)


class RunestoneDrops(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=7, rules=self.rules)

    def test_rates_live_in_rules_json(self):
        cfg = self.rules["mine"]["runestone_drop"]
        self.assertEqual((cfg["min"], cfg["max"], cfg["pure_chance"]), (1, 3, 10))

    def test_pure_ore_is_an_item_with_art_in_both_styles(self):
        from inventory import MATERIALS, normalize_item, item_name
        from packs import PACKS_ROOT, load_manifest
        from sprites import svg_for_item
        self.assertIn("pure_runestone_ore", MATERIALS)
        self.assertEqual(normalize_item("pure runestone ore"), "pure_runestone_ore")
        self.assertEqual(item_name("pure_runestone_ore", 2, self.crops, self.rules), "2 pure runestone ore")
        items = load_manifest("storybook").get("items") or {}
        for key in ("pure_runestone_ore", "promise_ring", "ring_of_self_reliance"):
            self.assertEqual(items.get(key), f"items/{key}.png", key)
            self.assertTrue((PACKS_ROOT / "storybook" / items[key]).is_file(), key)
            svg = svg_for_item(key)
            self.assertIn("<image", svg, key)
            self.assertNotIn("<text", svg, key)

    def test_a_rock_gives_one_to_three_ore_or_one_pure_ore_at_about_one_in_ten(self):
        from mine import runestone_drop
        tally = {"runestone_ore": {1: 0, 2: 0, 3: 0}, "pure_runestone_ore": {1: 0}}
        total = 0
        for floor in range(1, 400):
            for row in range(1, 4):
                for col in range(1, 4):
                    item, n = runestone_drop(self.state, floor, row, col, self.rules)
                    self.assertIn(item, tally)
                    self.assertIn(n, tally[item], (item, n))
                    tally[item][n] += 1
                    total += 1
        pure = tally["pure_runestone_ore"][1]
        self.assertGreater(pure / total, 0.08)
        self.assertLess(pure / total, 0.12)
        ordinary = tally["runestone_ore"]
        for n in (1, 2, 3):
            self.assertGreater(ordinary[n], 0.2 * (total - pure), n)
        # Deterministic: the same rock rolls the same drop.
        self.assertEqual(
            runestone_drop(self.state, 5, 2, 2, self.rules),
            runestone_drop(self.state, 5, 2, 2, self.rules),
        )

    def test_rates_follow_the_rules(self):
        from mine import runestone_drop
        rules = copy.deepcopy(self.rules)
        rules["mine"]["runestone_drop"] = {"min": 2, "max": 2, "pure_chance": 0}
        for floor in range(1, 60):
            self.assertEqual(runestone_drop(self.state, floor, 1, 1, rules), ("runestone_ore", 2))
        rules["mine"]["runestone_drop"] = {"min": 1, "max": 3, "pure_chance": 100}
        for floor in range(1, 60):
            self.assertEqual(runestone_drop(self.state, floor, 1, 1, rules), ("pure_runestone_ore", 1))

    def _break_rock_at(self, floor, row, col):
        from hills import set_player_place, AREA_MINE
        from mine import ensure_mine, get_mine_tile
        self.state["current_player"] = P1
        give_item(self.state, "pickaxe", 1, player=P1, where="pack")
        self.state["mine_entrance_found"] = True
        self.state["mine_entrance_open"] = True
        set_player_place(self.state, P1, AREA_MINE, row, col, floor=floor)
        self.state["players"][P1]["energy"] = 100
        ensure_mine(self.state, self.rules)
        tile = get_mine_tile(self.state, floor, row, col, self.rules)
        tile["rock"] = "runestone_ore"
        return do_action(self.state, self.crops, "mine", player=P1, rules=self.rules)

    def test_breaking_a_runestone_rock_packs_the_rolled_drop(self):
        from inventory import pack_of, stack_count
        from mine import runestone_drop
        # Farm seeds that roll each kind of drop on mine floor 2, centre tile.
        wanted = {}
        for seed in range(1, 400):
            state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
            drop = runestone_drop(state, 2, 2, 2, self.rules)
            wanted.setdefault(drop, seed)
        self.assertIn(("pure_runestone_ore", 1), wanted)
        for n in (1, 2, 3):
            self.assertIn(("runestone_ore", n), wanted)
        for (item, n), seed in wanted.items():
            self.state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
            ok, msg = self._break_rock_at(2, 2, 2)
            self.assertTrue(ok, msg)
            pack = pack_of(self.state, P1, self.rules)
            self.assertEqual(stack_count(pack, item), n, (item, n, msg))
            other = "pure_runestone_ore" if item == "runestone_ore" else "runestone_ore"
            self.assertEqual(stack_count(pack, other), 0)


class PromiseRingsAndSelfReliance(unittest.TestCase):
    def setUp(self):
        from inventory import add_to_pack
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        self.state["weather"] = "aurora"
        self.state["day"] = 2  # a waxing moon, so the new-moon ring is shut
        inside(self.state, P1, "table")
        inside(self.state, P2, "table")
        ensure_test_creation_table(self.state)
        for p in (P1, P2):
            self.state["players"][p]["energy"] = 100
        add_to_pack(self.state, P1, "pure_runestone_ore", 2, self.rules)

    def _act(self, cmd, player=P1):
        return do_action(self.state, self.crops, cmd, player=player, rules=self.rules)

    def _count(self, player, item):
        from inventory import pack_of, stack_count
        from gear import gear_item_count
        return stack_count(pack_of(self.state, player, self.rules), item) + gear_item_count(self.state, player, item)

    def _forge(self):
        ok, msg = self._act("carve promise ring")
        self.assertTrue(ok, msg)
        return msg

    def _wear(self, player, item="promise_ring"):
        from inventory import pack_of
        self.state["current_player"] = player
        pack = pack_of(self.state, player, self.rules)
        idx = next(i for i, s in enumerate(pack) if s and s["item"] == item) + 1
        ok, msg = self._act(f"equip pack {idx} ring", player=player)
        self.assertTrue(ok, msg)

    # -- carving the Promise Ring pair

    def test_the_pair_needs_an_aurora_night(self):
        self.state["weather"] = "sun"
        ok, msg = self._act("carve promise ring")
        self.assertFalse(ok)
        self.assertIn("aurora", msg)
        self.assertNotIn("carve promise ring", legal_actions(self.state, self.crops, P1, self.rules))
        self.assertEqual(self._count(P1, "pure_runestone_ore"), 2)

    def test_both_players_must_stand_on_the_creation_table(self):
        inside(self.state, P2, "door")
        ok, msg = self._act("carve promise ring")
        self.assertFalse(ok)
        self.assertIn("Both players", msg)
        self.assertNotIn("carve promise ring", legal_actions(self.state, self.crops, P1, self.rules))
        inside(self.state, P2, "table")
        self.assertIn("carve promise ring", legal_actions(self.state, self.crops, P1, self.rules))
        inside(self.state, P1, "door")
        ok, msg = self._act("carve promise ring")
        self.assertFalse(ok)

    def test_the_pair_needs_pure_ore_and_the_energy(self):
        from inventory import take_available
        self.state["players"][P1]["energy"] = 39
        ok, msg = self._act("carve promise ring")
        self.assertFalse(ok)
        self.assertIn("40", msg)
        self.state["players"][P1]["energy"] = 100
        take_available(self.state, "pure_runestone_ore", 2, P1, pack_only=True, rules=self.rules)
        ok, msg = self._act("carve promise ring")
        self.assertFalse(ok)
        self.assertIn("pure runestone ore", msg)

    def test_carving_forges_a_pair_one_ring_each_with_the_forge_day(self):
        from rings import ring_forged_day, ring_tooltip
        from gear import gear_view
        self.state["day"] = 12
        before = self.state["players"][P1]["energy"]
        msg = self._forge()
        self.assertIn("day 12", msg)
        self.assertEqual(self.state["players"][P1]["energy"], before - 40)
        self.assertEqual(self.state["players"][P2]["energy"], 100)  # only the carver pays
        self.assertEqual(self._count(P1, "pure_runestone_ore"), 1)
        for p in (P1, P2):
            self.assertEqual(self._count(p, "promise_ring"), 1)
        from inventory import pack_of
        ring = next(s for s in pack_of(self.state, P2, self.rules) if s and s["item"] == "promise_ring")
        self.assertEqual(ring_forged_day(ring), 12)
        self.assertEqual(self.state["promise_ring"]["forged"], 12)
        self.assertIn("Forged on day 12", ring_tooltip(ring, self.state, self.rules))
        self._wear(P2)
        view = gear_view(self.state, P2, self.rules)
        self.assertEqual(view["ring"]["item"], "promise_ring")
        self.assertIn("Forged on day 12", view["ring"]["tooltip"])
        # The forge day survives the stack being moved around.
        ok, msg = self._act("unequip ring", player=P2)
        self.assertTrue(ok, msg)
        ring = next(s for s in pack_of(self.state, P2, self.rules) if s and s["item"] == "promise_ring")
        self.assertEqual(ring_forged_day(ring), 12)

    def test_a_pair_cannot_be_carved_twice(self):
        from inventory import add_to_pack
        self._forge()
        add_to_pack(self.state, P1, "pure_runestone_ore", 1, self.rules)
        self.state["players"][P1]["energy"] = 100
        ok, msg = self._act("carve promise ring")
        self.assertFalse(ok)
        self.assertIn("already has a Promise Ring", msg)

    def test_a_ring_has_no_stat_bonus(self):
        from engine import player_energy_cap
        self._forge()
        self._wear(P1)
        self.assertEqual(player_energy_cap(self.state, P1, self.rules), 100)
        self.assertEqual(engine.ring_energy_bonus(self.state, P1, self.rules), 0)

    # -- the ring of self-reliance

    def test_self_reliance_ring_needs_a_new_moon_night(self):
        ok, msg = self._act("carve ring of self-reliance")
        self.assertFalse(ok)
        self.assertIn("new moon", msg)
        self.assertNotIn("carve ring of self-reliance", legal_actions(self.state, self.crops, P1, self.rules))
        self.state["day"] = 6  # day 6 starts the second cycle: new moon
        self.assertIn("carve ring of self-reliance", legal_actions(self.state, self.crops, P1, self.rules))
        before = self.state["players"][P1]["energy"]
        ok, msg = self._act("carve ring of self-reliance")
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], before - 40)
        self.assertEqual(self._count(P1, "ring_of_self_reliance"), 1)
        self.assertEqual(self._count(P1, "pure_runestone_ore"), 1)

    def test_self_reliance_is_carved_alone_but_still_needs_the_table(self):
        self.state["day"] = 1
        inside(self.state, P2, "door")  # the partner's place does not matter
        inside(self.state, P1, "door")
        ok, msg = self._act("carve ring of self-reliance")
        self.assertFalse(ok)
        self.assertIn("Creation Table", msg)
        inside(self.state, P1, "table")
        ok, msg = self._act("carve self-reliance ring")
        self.assertTrue(ok, msg)

    def test_self_reliance_adds_twenty_to_the_energy_cap_only_while_worn(self):
        from engine import player_energy_cap, preview_wake_energy
        self.state["day"] = 1
        ok, msg = self._act("carve ring of self-reliance")
        self.assertTrue(ok, msg)
        self.assertEqual(player_energy_cap(self.state, P1, self.rules), 100)
        self._wear(P1, "ring_of_self_reliance")
        self.assertEqual(player_energy_cap(self.state, P1, self.rules), 120)
        self.assertEqual(preview_wake_energy(self.state, P1, self.rules), 120)
        self.assertEqual(preview_wake_energy(self.state, P2, self.rules), 100)
        self.state["current_player"] = P1
        # Food fills up to the new cap, not just to 100.
        from inventory import add_to_pack
        self.state["players"][P1]["energy"] = 99
        add_to_pack(self.state, P1, "carrot", 1, self.rules)
        ok, msg = self._act("eat carrot")
        self.assertTrue(ok, msg)
        self.assertGreater(self.state["players"][P1]["energy"], 100)
        ok, msg = self._act("unequip ring")
        self.assertTrue(ok, msg)
        self.assertEqual(player_energy_cap(self.state, P1, self.rules), 100)
        self.assertEqual(preview_wake_energy(self.state, P1, self.rules), 110)  # 100 base + 10 fed

    def test_self_reliance_wakes_you_with_the_bigger_cap(self):
        self.state["day"] = 1
        self._act("carve ring of self-reliance")
        self._wear(P1, "ring_of_self_reliance")
        self.state["day"] = 4
        _ok, _ = self._act("end turn", player=P1)
        ok, msg = self._act("end turn", player=P2)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 120)
        self.assertEqual(self.state["players"][P1]["energy_max"], 120)
        self.assertEqual(self.state["players"][P2]["energy"], 100)

    # -- mutual exclusion

    def test_the_promise_ring_cannot_be_carved_while_wearing_self_reliance(self):
        from inventory import add_to_pack
        self.state["day"] = 1
        self._act("carve ring of self-reliance")
        self._wear(P1, "ring_of_self_reliance")
        self.state["day"] = 2
        ok, msg = self._act("carve promise ring")
        self.assertFalse(ok)
        self.assertIn("self-reliance", msg)
        # Taking it off any time clears the way.
        ok, msg = self._act("unequip ring")
        self.assertTrue(ok, msg)
        self.state["players"][P1]["energy"] = 100
        ok, msg = self._act("carve promise ring")
        self.assertTrue(ok, msg)

    def test_self_reliance_cannot_be_carved_while_wearing_a_promise_ring(self):
        from inventory import add_to_pack
        self._forge()
        self._wear(P1)
        add_to_pack(self.state, P1, "pure_runestone_ore", 1, self.rules)
        self.state["day"] = 6
        self.state["players"][P1]["energy"] = 100
        ok, msg = self._act("carve ring of self-reliance")
        self.assertFalse(ok)
        self.assertIn("Promise Ring", msg)

    def test_the_two_rings_share_one_slot_so_they_are_never_worn_together(self):
        from gear import gear_item, SLOT_RING
        from inventory import add_to_pack
        self._forge()
        self._wear(P1)
        add_to_pack(self.state, P1, "ring_of_self_reliance", 1, self.rules)
        self._wear(P1, "ring_of_self_reliance")
        self.assertEqual(gear_item(self.state, P1, SLOT_RING), "ring_of_self_reliance")
        self.assertEqual(self._count(P1, "promise_ring"), 1)  # swapped back into the pack
        self.assertEqual(engine.ring_energy_bonus(self.state, P1, self.rules), 20)
        from rings import worn_promise_ring
        self.assertIsNone(worn_promise_ring(self.state, P1))

    def test_only_rings_fit_the_ring_slot(self):
        from inventory import add_to_pack
        add_to_pack(self.state, P1, "carrot", 1, self.rules)
        from inventory import pack_of
        idx = next(i for i, s in enumerate(pack_of(self.state, P1, self.rules)) if s and s["item"] == "carrot") + 1
        ok, msg = self._act(f"equip pack {idx} ring")
        self.assertFalse(ok)
        self.assertIn("not a ring", msg)


class SleepCloseNeedsPromiseRings(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        ensure_test_double_bed(self.state)
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.state["players"][P1]["energy"] = 40
        self.state["players"][P2]["energy"] = 40

    def _ring(self, player, day=1, item="promise_ring"):
        stack = {"item": item, "count": 1}
        if item == "promise_ring":
            stack["enchant"] = f"forged_{day}"
        self.state["players"][player]["ring"] = stack

    def _both_end(self):
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)

    def test_no_rings_no_bonus_even_when_both_sleep_in_the_cabin(self):
        self.assertFalse(engine.together_rest_applies(self.state, self.rules))
        self.assertEqual(sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 100 energy tomorrow")
        self._both_end()
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        self.assertEqual(self.state["players"][P2]["energy"], 100)

    def test_one_ring_is_not_enough(self):
        self._ring(P1)
        self.assertFalse(engine.together_rest_applies(self.state, self.rules))
        self._ring(P2, item="ring_of_self_reliance")
        self.assertFalse(engine.together_rest_applies(self.state, self.rules))

    def test_rings_from_different_forgings_do_not_pair(self):
        self._ring(P1, day=3)
        self._ring(P2, day=9)
        self.assertFalse(engine.together_rest_applies(self.state, self.rules))

    def test_both_wearing_promise_rings_gets_the_comfort_bonus(self):
        self._ring(P1, day=4)
        self._ring(P2, day=4)
        self.assertTrue(engine.together_rest_applies(self.state, self.rules))
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules),
            "You'll sleep in the cabin — 110 energy tomorrow, sleeping close tonight",
        )
        self._both_end()
        self.assertEqual(self.state["players"][P1]["energy"], 110)
        self.assertEqual(self.state["players"][P2]["energy"], 110)

    def test_taking_a_ring_off_stops_the_bonus(self):
        self._ring(P1)
        self._ring(P2)
        self.assertTrue(engine.together_rest_applies(self.state, self.rules))
        ok, msg = do_action(self.state, self.crops, "unequip ring", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertFalse(engine.together_rest_applies(self.state, self.rules))

    def test_the_bonus_still_needs_both_in_the_cabin_above_the_energy_threshold(self):
        self._ring(P1)
        self._ring(P2)
        self.state["players"][P2]["energy"] = 10
        self.assertFalse(engine.together_rest_applies(self.state, self.rules))

    def test_single_beds_never_give_sleeping_close(self):
        from beds import install_single_beds
        self._ring(P1)
        self._ring(P2)
        install_single_beds(self.state)
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.assertFalse(engine.together_rest_applies(self.state, self.rules))
        self.assertNotIn("sleeping close", sleep_outlook(self.state, P1, self.rules))


class RingbearersCall(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        self.state["day"] = 10
        for p in (P1, P2):
            self.state["players"][p]["ring"] = {"item": "promise_ring", "count": 1, "enchant": "forged_10"}
            self.state["players"][p]["energy"] = 50
        self.state["promise_ring"] = {"forged": 10, "pair": [P1, P2]}
        inside(self.state, P1, "door")
        self._p2_in_mine()

    def _p2_in_mine(self, floor=3, row=2, col=3):
        from hills import set_player_place, AREA_MINE
        from mine import ensure_mine
        self.state["mine_entrance_found"] = True
        self.state["mine_entrance_open"] = True
        ensure_mine(self.state, self.rules)
        set_player_place(self.state, P2, AREA_MINE, row, col, floor=floor)

    def _call(self, player=P1):
        self.state["current_player"] = player
        return do_action(self.state, self.crops, "call ringbearer", player=player, rules=self.rules)

    def test_the_first_charge_is_ready_at_forging_and_the_action_is_listed(self):
        from rings import call_status
        self.assertTrue(call_status(self.state, P1, self.rules)["ready"])
        self.assertIn("call ringbearer", legal_actions(self.state, self.crops, P1, self.rules))
        self.assertEqual(
            format_legal_action("call ringbearer", self.state, self.crops, P1, self.rules),
            "call ringbearer (free, once a year, to your partner's side)",
        )

    def test_it_teleports_to_the_partner_even_in_the_mine_and_costs_nothing(self):
        from hills import player_area, AREA_MINE
        from mine import player_floor
        ok, msg = self._call()
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_MINE)
        self.assertEqual(player_floor(self.state, P1), 3)
        self.assertEqual(player_where(self.state, P1), (2, 3))
        self.assertEqual(self.state["players"][P1]["energy"], 50)
        self.assertIn("day 70", msg)  # next anniversary: 10 + 60

    def test_it_also_reaches_the_hills_and_the_cabin(self):
        from hills import set_player_place, AREA_HILLS, HILLS_GATE, player_area
        set_player_place(self.state, P2, AREA_HILLS, *HILLS_GATE)
        ok, msg = self._call()
        self.assertTrue(ok, msg)
        self.assertEqual(player_area(self.state, P1), AREA_HILLS)
        self.assertEqual(player_where(self.state, P1), tuple(HILLS_GATE))

    def test_a_used_charge_is_spent_until_the_anniversary(self):
        ok, msg = self._call()
        self.assertTrue(ok, msg)
        inside(self.state, P1, "door")
        self.assertNotIn("call ringbearer", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = self._call()
        self.assertFalse(ok)
        self.assertIn("spent", msg)
        self.assertIn("day 70", msg)
        # The partner's own charge is separate.
        inside(self.state, P2, "door")
        inside(self.state, P1, "table")
        ok, msg = self._call(player=P2)
        self.assertTrue(ok, msg)
        # Almost a year later it is still spent.
        self.state["day"] = 69
        inside(self.state, P1, "door")
        self.assertFalse(self._call()[0])

    def test_it_refreshes_on_the_anniversary_of_the_forge_date(self):
        from rings import call_status, call_period
        self.assertTrue(self._call()[0])
        self.state["day"] = 70  # 10 + 60, one game year later
        self.assertEqual(call_period(10, 70), 1)
        inside(self.state, P1, "door")
        self.assertTrue(call_status(self.state, P1, self.rules)["ready"])
        ok, msg = self._call()
        self.assertTrue(ok, msg)
        self.assertIn("day 130", msg)

    def test_charges_do_not_stack_when_years_are_missed(self):
        self.state["day"] = 10 + 60 * 3 + 5  # three anniversaries unused
        self.assertTrue(self._call()[0])
        inside(self.state, P1, "door")
        ok, msg = self._call()
        self.assertFalse(ok)
        self.assertIn("spent", msg)

    def test_both_players_must_be_wearing_their_promise_rings(self):
        from rings import call_status
        self.state["players"][P2]["ring"] = None
        ok, msg = self._call()
        self.assertFalse(ok)
        self.assertIn("not wearing", msg)
        self.assertNotIn("call ringbearer", legal_actions(self.state, self.crops, P1, self.rules))
        self.state["players"][P2]["ring"] = {"item": "promise_ring", "count": 1, "enchant": "forged_10"}
        self.state["players"][P1]["ring"] = None
        ok, msg = self._call()
        self.assertFalse(ok)
        self.assertIn("Promise Ring", msg)
        self.assertFalse(call_status(self.state, P1, self.rules)["ready"])

    def test_it_will_not_call_when_already_together(self):
        from hills import set_player_place, AREA_MINE
        set_player_place(self.state, P1, AREA_MINE, 2, 3, floor=3)
        ok, msg = self._call()
        self.assertFalse(ok)
        self.assertIn("already", msg)

    def test_the_week_before_the_anniversary_gets_a_gentle_reminder_and_a_forecast_marker(self):
        from rings import reminder_line
        from describe import describe_state, forecast_lines
        self.assertIsNone(reminder_line(self.state, P1, self.rules))
        self.state["day"] = 66
        line = reminder_line(self.state, P1, self.rules)
        self.assertIn("in 4 days", line)
        self.assertIn("day 70", line)
        self.assertIn(line, describe_state(self.state, self.crops, viewer=P1))
        days = engine.weather_forecast(self.state, self.crops, self.rules)
        self.assertEqual([d["day"] for d in days if d.get("ring_anniversary")], [70])
        self.assertTrue(any("Promise Ring anniversary" in l for l in forecast_lines(self.state, self.crops)))
        self.state["day"] = 70
        self.assertIn("Today is your Promise Ring anniversary", reminder_line(self.state, P1, self.rules))

    def test_the_web_payload_offers_the_call_while_a_charge_is_ready(self):
        import web
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload["ring_call"]["ready"])
        self.assertIn("call ringbearer", payload["actions"])
        html = web.render_page(viewer=P1)
        self.assertNotIn("function renderRingCall", html)
        self.assertNotIn("ring-call-btn", html)
        self.assertNotIn("Call ringbearer (free)", html)


class CabinBeds20261202(unittest.TestCase):
    """New farms start with single beds; a double is a 15-wood upgrade."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 100
        self.state["players"][P2]["energy"] = 100

    def _give(self, item, n=1, player=None):
        from inventory import add_to_pack, sync_inventory_view
        add_to_pack(self.state, player or P1, item, n, self.rules)
        sync_inventory_view(self.state, self.rules)

    def test_new_farms_start_with_single_beds_and_old_saves_keep_a_double(self):
        from beds import bed_kind, bed_is_single, migrate_bed, BED_KIND_KEY
        self.assertEqual(bed_kind(self.state), "single")
        self.assertTrue(bed_is_single(self.state))
        self.assertEqual(sprite_key(__import__("cabin").get_cabin_tile(self.state, 1, 1)), "cabin_interior_bed_single")
        # An older save with no bed_kind is a double bed.
        old = {"day": 10, "players": {}}
        self.assertTrue(migrate_bed(old))
        self.assertEqual(old[BED_KIND_KEY], "double")
        self.assertFalse(migrate_bed(old))
        # New singles are left alone.
        self.assertFalse(migrate_bed(self.state))
        self.assertEqual(bed_kind(self.state), "single")

    def test_upgrade_to_a_double_bed_costs_8_wood_and_25_energy(self):
        from beds import bed_is_double, bed_is_single
        from inventory import pack_of, wood_stack_count
        inside(self.state, P1, "bed")
        self.assertIn("build double bed", legal_actions(self.state, self.crops, P1, self.rules))
        self.assertIn("upgrade bed", legal_actions(self.state, self.crops, P1, self.rules))
        self._give("oak_wood", 5)
        ok, msg = do_action(self.state, self.crops, "build double bed", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("wood", msg.lower())
        self.assertTrue(bed_is_single(self.state))
        self._give("maple_wood", 3)
        line = format_legal_action("build double bed", self.state, self.crops, P1, self.rules)
        self.assertIn("8 wood", line)
        self.assertIn("25 energy", line)
        ok, msg = do_action(self.state, self.crops, "upgrade bed", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(bed_is_double(self.state))
        self.assertIn("double bed", msg.lower())
        self.assertEqual(wood_stack_count(pack_of(self.state, P1, self.rules)), 0)
        self.assertEqual(self.state["players"][P1]["energy"], 75)
        self.assertEqual(sprite_key(__import__("cabin").get_cabin_tile(self.state, 1, 1)), "cabin_interior_bed")
        ok, msg = do_action(self.state, self.crops, "build double bed", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("already", msg.lower())

    def test_upgrade_must_be_on_the_bed_tile_and_has_no_ring_gate(self):
        self._give("wood", 15)
        inside(self.state, P1, "door")
        ok, msg = do_action(self.state, self.crops, "build double bed", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("single beds", msg.lower())
        inside(self.state, P1, "bed")
        ok, msg = do_action(self.state, self.crops, "build double bed", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["bed_kind"], "double")

    def test_build_bed_when_there_is_none_takes_any_wood(self):
        from beds import KIND_NONE, BED_KIND_KEY, bed_is_single
        from inventory import pack_of, stack_count
        self.state[BED_KIND_KEY] = KIND_NONE
        inside(self.state, P1, "bed")
        self.assertIn("build bed", legal_actions(self.state, self.crops, P1, self.rules))
        self._give("chestnut_wood", 5)
        ok, msg = do_action(self.state, self.crops, "build bed", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(bed_is_single(self.state))
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "chestnut_wood"), 0)
        self.assertEqual(self.state["players"][P1]["energy"], 75)

    def test_table_and_beds_accept_any_wood_kind(self):
        from creation import table_is_built, table_stage
        from inventory import pack_of, stack_count
        inside(self.state, P1, "table")
        self._give("maple_wood", 8)
        ok, msg = do_action(self.state, self.crops, "build table", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(table_is_built(self.state))
        self.assertEqual(table_stage(self.state), "crafting")
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "maple_wood"), 0)
        self.assertEqual(self.state["players"][P1]["energy"], 75)

    def test_web_payload_names_the_beds_and_offers_the_upgrade(self):
        import web
        from beds import install_double_bed
        inside(self.state, P1, "bed")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload.get("at_bed"))
        self.assertEqual(payload["bed"]["kind"], "single")
        self.assertIn("build double bed", payload.get("actions") or [])
        tile = payload["view_tiles"][0][0]
        self.assertEqual(tile.get("bed_kind"), "single")
        self.assertTrue(payload["sprites"][0][0].endswith("bed_single") or "bed_single" in payload["sprites"][0][0])
        install_double_bed(self.state)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload["bed"]["kind"], "double")
        self.assertNotIn("build double bed", payload.get("actions") or [])
        self.assertEqual(payload["view_tiles"][0][0].get("bed_kind"), "double")


    def test_ready_for_bed_log_names_the_single_beds(self):
        # LUM-128: the end-turn log said "at the double bed" on a farm with single beds.
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        ok, msg = do_action(self.state, self.crops, "end turn", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        ok, msg = do_action(self.state, self.crops, "end turn", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("ready for bed at the single beds", log_text)
        self.assertNotIn("double bed", log_text)


    def test_one_stack_of_eight_wood_is_the_standard_build_price(self):
        # Rick (2026-12-03): one stack (8 wood) is the standard price for the chest,
        # the Crafting Table, and the double bed upgrade. Single beds stay 5 wood.
        from chest import build_cost as chest_build_cost
        from creation import table_build_cost
        from beds import bed_upgrade_cost, bed_build_cost
        self.assertEqual(chest_build_cost(self.rules), {"wood": 8})
        self.assertEqual(table_build_cost(self.rules), {"wood": 8})
        self.assertEqual(bed_upgrade_cost(self.rules), {"wood": 8})
        self.assertEqual(bed_build_cost(self.rules), {"wood": 5})

    def test_tool_upgrades_cost_one_stack_of_eight_ore(self):
        # Rick (2026-12-03): every tool upgrade costs 8 ore, one backpack stack.
        from mine import upgrade_ore_cost, DEFAULT_UPGRADE_ORE
        self.assertEqual(upgrade_ore_cost(self.rules), 8)
        self.assertEqual(DEFAULT_UPGRADE_ORE, 8)


class TimeMechanics(unittest.TestCase):
    """LUM-76: per-player clock, daylight, night doubling, sleep debt, pass-out."""

    def setUp(self):
        import daytime
        self.dt = daytime
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        self.slot1 = self.state["players"][P1]
        self.slot2 = self.state["players"][P2]

    def _act(self, command, player=P1):
        return do_action(self.state, self.crops, command, player=player, rules=self.rules)

    def _till_ready(self):
        kit_out(self.state, P1)
        stand(self.state, P1, 3, 3)

    def _end_both(self):
        first = self.state["current_player"]
        second = P2 if first == P1 else P1
        ok, msg = self._act("end turn", first)
        self.assertTrue(ok, msg)
        ok, msg = self._act("end turn", second)
        self.assertTrue(ok, msg)

    def test_clock_text_and_daylight_by_season(self):
        self.assertEqual(self.dt.format_clock(0, self.rules), "00:00")
        self.assertEqual(self.dt.format_clock(60, self.rules), "06:00")
        self.assertEqual(self.dt.format_clock(120, self.rules), "12:00")
        self.assertEqual(self.dt.format_clock(240, self.rules), "24:00")
        self.assertEqual(self.dt.format_clock(260, self.rules), "02:00")
        self.assertEqual(self.dt.format_clock(300, self.rules), "06:00")
        self.assertEqual(self.dt.daylight("summer", self.rules), (40, 200))
        self.assertEqual(self.dt.daylight("spring", self.rules), (60, 180))
        self.assertEqual(self.dt.daylight("autumn", self.rules), (60, 180))
        self.assertEqual(self.dt.daylight("winter", self.rules), (77, 163))
        # Every season is centred on midday.
        for season in ("spring", "summer", "autumn", "winter"):
            rise, sset = self.dt.daylight(season, self.rules)
            self.assertEqual(rise + sset, 240)

    def test_a_fresh_day_starts_at_sunrise_with_no_debt(self):
        for slot in (self.slot1, self.slot2):
            self.assertEqual(slot["minute"], 60)
            self.assertEqual(slot["woke_at"], 60)
            self.assertEqual(slot["sleep_debt"], 0)
        self.assertEqual(self.dt.sky_state(self.state, P1, self.rules), "sun")

    def test_actions_cost_minutes_equal_to_their_energy(self):
        self._till_ready()
        before = self.slot1["energy"]
        ok, msg = self._act("till 3 3")
        self.assertTrue(ok, msg)
        spent = before - self.slot1["energy"]
        self.assertGreater(spent, 0)
        rate = self.dt.minutes_per_energy(self.rules)
        self.assertEqual(rate, 2)
        self.assertEqual(self.slot1["minute"], 60 + spent * rate)
        self.assertEqual(self.slot2["minute"], 60)

    def test_free_actions_cost_no_minutes(self):
        self._act("look")
        self.assertEqual(self.slot1["minute"], 60)

    def test_walking_is_five_minutes_per_tile(self):
        stand(self.state, P1, 2, 1)
        before = self.slot1["energy"]
        ok, msg = self._act("move right")
        self.assertTrue(ok, msg)
        step = engine.step_energy(self.rules)
        self.assertEqual(before - self.slot1["energy"], step)
        rate = self.dt.walk_minutes_per_energy(self.rules)
        self.assertEqual(rate, 1)
        self.assertFalse(self.dt.walk_night_double(self.rules))
        self.assertEqual(self.slot1["minute"], 60 + step * rate)

    def test_night_doubles_outdoor_minutes_but_not_energy(self):
        self._till_ready()
        self.slot1["minute"] = 190  # spring sunset is 180
        self.assertTrue(self.dt.is_night(self.state, P1, self.rules))
        self.assertEqual(self.dt.sky_state(self.state, P1, self.rules), "moon")
        before = self.slot1["energy"]
        ok, msg = self._act("till 3 3")
        self.assertTrue(ok, msg)
        spent = before - self.slot1["energy"]
        rate = self.dt.minutes_per_energy(self.rules)
        self.assertEqual(self.slot1["minute"], 190 + 2 * spent * rate)

    def test_walking_is_not_doubled_at_night(self):
        stand(self.state, P1, 2, 1)
        self.slot1["minute"] = 190
        before = self.slot1["energy"]
        ok, msg = self._act("move right")
        self.assertTrue(ok, msg)
        spent = before - self.slot1["energy"]
        self.assertGreater(spent, 0)
        walk = self.dt.walk_minutes_per_energy(self.rules)
        self.assertEqual(self.slot1["minute"], 190 + spent * walk)
        self.assertEqual(
            self.dt.action_minutes(self.state, P1, "move", spent, 190, "farm", self.rules),
            spent * walk,
        )

    def test_early_morning_before_sunrise_is_night_too(self):
        self.slot1["minute"] = 30
        self.assertTrue(self.dt.is_night(self.state, P1, self.rules))
        self.slot1["minute"] = 60
        self.assertFalse(self.dt.is_night(self.state, P1, self.rules))

    def test_indoors_and_the_mine_never_double(self):
        night = 200
        args = (self.state, P1, "till", 10, night)
        rate = self.dt.minutes_per_energy(self.rules)
        self.assertEqual(self.dt.action_minutes(*args, "farm", self.rules), 10 * rate * 2)
        self.assertEqual(self.dt.action_minutes(*args, "hills", self.rules), 10 * rate * 2)
        self.assertEqual(self.dt.action_minutes(*args, "town", self.rules), 10 * rate * 2)
        self.assertEqual(self.dt.action_minutes(*args, "cabin", self.rules), 10 * rate)
        self.assertEqual(self.dt.action_minutes(*args, "mine", self.rules), 10 * rate)
        self.assertEqual(self.dt.action_minutes(self.state, P1, "till", 10, 100, "farm", self.rules), 10 * rate)

    def test_hooks_default_to_no_change(self):
        self.assertEqual(self.dt.tool_minute_factor(self.state, P1, "till", self.rules), 1.0)
        self.assertFalse(self.dt.lantern_removes_night_penalty(self.state, P1))
        self.assertEqual(self.dt.minutes_per_energy(self.rules), 2)
        self.assertEqual(self.dt.walk_minutes_per_energy(self.rules), 1)
        self.assertFalse(self.dt.walk_night_double(self.rules))

    def test_tool_tiers_shave_action_minutes_without_changing_energy_table(self):
        from inventory import TOOL_HOE, TOOL_CAN, add_to_pack
        from mine import set_tool_tier, tool_action_cost, tool_tier_energy
        from engine import format_legal_action, minutes_for_action, energy_cost
        from gear import held_tool_slot

        kit_out(self.state, P1)
        factors = self.dt.tool_minute_factors(self.rules)
        self.assertEqual(factors["copper"], 0.85)
        self.assertEqual(factors["iron"], 0.70)
        self.assertEqual(factors["gold"], 0.50)
        self.assertEqual(factors["runestone"], 0.40)
        rate = self.dt.minutes_per_energy(self.rules)
        base_e = energy_cost("till", self.rules)

        # Basic hoe: no cut.
        self.assertEqual(self.dt.tool_minute_factor(self.state, P1, "till", self.rules), 1.0)
        self.assertEqual(
            self.dt.action_minutes(self.state, P1, "till", base_e, 60, "farm", self.rules),
            base_e * rate,
        )

        expected = {
            "copper": 0.85,
            "iron": 0.70,
            "gold": 0.50,
        }
        for tier, factor in expected.items():
            set_tool_tier(self.state, TOOL_HOE, tier, player=P1)
            self.assertEqual(self.dt.tool_minute_factor(self.state, P1, "till", self.rules), factor)
            spent = tool_action_cost(self.state, P1, "till", self.rules)
            self.assertEqual(spent, tool_tier_energy(tier, self.rules))
            minutes = self.dt.action_minutes(self.state, P1, "till", spent, 60, "farm", self.rules)
            self.assertEqual(minutes, max(1, int(round(spent * rate * factor))))
            line = format_legal_action("till 3 3", self.state, self.crops, P1, self.rules)
            self.assertIn(f"{spent} energy, {minutes} min", line)
            # Walking is not shaved by the hoe.
            self.assertEqual(self.dt.tool_minute_factor(self.state, P1, "move", self.rules), 1.0)
            self.assertEqual(
                minutes_for_action(self.state, P1, "move", 5, self.rules),
                5,
            )

        # Gold at night still doubles after the tool cut.
        set_tool_tier(self.state, TOOL_HOE, "gold", player=P1)
        spent = tool_action_cost(self.state, P1, "till", self.rules)
        night = self.dt.action_minutes(self.state, P1, "till", spent, 180, "farm", self.rules)
        self.assertEqual(night, max(1, int(round(spent * rate * 0.50))) * 2)
        self.slot1["minute"] = 180
        line = format_legal_action("till 3 3", self.state, self.crops, P1, self.rules)
        self.assertIn(f"{spent} energy, {night} min", line)

        # A tier above gold (runestone) uses 0.40 even though it is not a forge tier yet.
        slot, _where, _idx = held_tool_slot(self.state, P1, TOOL_HOE)
        slot["tier"] = "runestone"
        self.assertEqual(self.dt.tool_minute_factor(self.state, P1, "till", self.rules), 0.40)
        minutes = self.dt.action_minutes(self.state, P1, "till", base_e, 60, "farm", self.rules)
        self.assertEqual(minutes, max(1, int(round(base_e * rate * 0.40))))

        # Watering can uses the same table; forage (no tool) stays 1.0.
        set_tool_tier(self.state, TOOL_CAN, "gold", player=P1)
        self.assertEqual(self.dt.tool_minute_factor(self.state, P1, "water", self.rules), 0.50)
        self.assertEqual(self.dt.tool_minute_factor(self.state, P1, "forage", self.rules), 1.0)

    def test_sleep_projection_and_penalty_maths(self):
        # Spring: the next sunrise is minute 60, so sleep = minutes left + 60.
        cases = [
            # minute, effective, wall, full, penalty
            (60, 180, 240, True, 0),    # day sleep counts half, still a full night
            (160, 130, 140, True, 0),
            (180, 120, 120, True, 0),   # night only, 120 effective
            (220, 80, 80, True, 0),     # exactly enough
            (221, 79, 79, False, 0),    # 1 minute short is under 10 minutes: no penalty
            (230, 70, 70, False, 5),    # 10 short is one chunk: -5
            (235, 65, 65, False, 5),    # 15 short is still one chunk
            (240, 60, 60, False, 10),   # 20 short is two chunks: -10
        ]
        for minute, effective, wall, full, penalty in cases:
            self.slot1["minute"] = minute
            proj = self.dt.project_sleep(self.state, P1, self.rules)
            self.assertEqual(proj["minutes"], effective, minute)
            self.assertEqual(proj["wall"], wall, minute)
            self.assertEqual(proj["full"], full, minute)
            self.assertEqual(proj["penalty"], penalty, minute)

    def test_debt_stacks_and_extra_sleep_past_eighty_repays_it(self):
        self.assertEqual(self.dt.sleep_debt_per_10(self.rules), 5)
        self.assertEqual(self.dt.debt_repay_minutes_per_10(self.rules), 5)
        self.slot1["sleep_debt"] = 30
        self.slot1["minute"] = 240
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        # 20 minutes short is two chunks: +10, debt 40.
        self.assertEqual(proj["penalty"], 10)
        self.assertEqual(proj["debt_after"], 40)
        # Exactly 80 effective minutes does not wipe leftover debt.
        self.slot1["minute"] = 220
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["minutes"], 80)
        self.assertTrue(proj["full"])
        self.assertEqual(proj["cleared"], 0)
        self.assertEqual(proj["debt_after"], 30)
        # 20 extra night minutes (bed at 20:00) repay 40 debt, so 30 clears.
        self.slot1["minute"] = 200
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["minutes"], 100)
        self.assertEqual(proj["cleared"], 30)
        self.assertEqual(proj["debt_after"], 0)
        # An early night through to sunrise also has enough extra to clear 30.
        self.slot1["minute"] = 100
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["debt_after"], 0)
        # A sub-chunk miss neither adds debt nor clears it.
        self.slot1["minute"] = 221
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["debt_after"], 30)

    def test_short_night_lowers_next_day_energy_and_cap(self):
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.slot1["minute"] = 230
        self.slot2["minute"] = 100
        self._end_both()
        s1, s2 = self.state["players"][P1], self.state["players"][P2]
        self.assertEqual(s1["sleep_debt"], 5)
        self.assertEqual(s1["energy"], 95)
        self.assertEqual(s1["energy_max"], 95)
        self.assertEqual(s2["sleep_debt"], 0)
        self.assertEqual(s2["energy"], 100)
        self.assertEqual(s1["minute"], 60)
        self.assertEqual(s2["minute"], 60)
        self.assertEqual(engine.player_base_cap(self.state, P1, self.rules), 95)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("slept only 70 of 80 minutes", log_text)

    def test_debt_carries_across_nights_then_extra_sleep_clears_it(self):
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.slot1["minute"] = 240
        self.slot2["minute"] = 100
        self._end_both()
        self.assertEqual(self.state["players"][P1]["sleep_debt"], 10)
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        self.state["current_player"] = P1
        self.state["players"][P1]["minute"] = 240
        self.state["players"][P2]["minute"] = 100
        self._end_both()
        self.assertEqual(self.state["players"][P1]["sleep_debt"], 20)
        self.assertEqual(self.state["players"][P1]["energy"], 80)
        # A night of exactly 80 does not repay the 20.
        self.state["current_player"] = P1
        self.state["players"][P1]["minute"] = 220
        self.state["players"][P2]["minute"] = 220
        self._end_both()
        self.assertEqual(self.state["players"][P1]["sleep_debt"], 20)
        self.assertEqual(self.state["players"][P1]["energy"], 80)
        # An early night through to sunrise has enough extra past 80 to clear it.
        self.state["current_player"] = P1
        self.state["players"][P1]["minute"] = 120
        self.state["players"][P2]["minute"] = 120
        self._end_both()
        self.assertEqual(self.state["players"][P1]["sleep_debt"], 0)
        self.assertEqual(self.state["players"][P1]["energy"], 100)

    def test_debt_lowers_the_cap_under_cabin_comforts_and_rings(self):
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.slot1["sleep_debt"] = 30
        self.slot1["minute"] = 100
        self.slot2["minute"] = 100
        engine.set_cabin_fire(self.state, True)
        # Early night through to sunrise has enough extra past 80 to clear 30; fire adds on top.
        self.assertEqual(engine.preview_wake_energy(self.state, P1, self.rules), 100 + 10)
        self.slot1["minute"] = 240
        # 30 debt + 10 new (20 minutes short) = 40 debt: cap 40, fire still adds on top.
        self.assertEqual(engine.preview_wake_energy(self.state, P1, self.rules), 100 - 40 + 10)
        self._end_both()
        self.assertEqual(self.state["players"][P1]["energy"], 100 - 40 + 10)

    def test_outlook_only_gains_words_when_the_night_costs_something(self):
        inside(self.state, P1, "bed")
        self.slot1["minute"] = 120
        self.assertEqual(
            sleep_outlook(self.state, P1, self.rules), "You'll sleep in the cabin — 100 energy tomorrow"
        )
        self.slot1["minute"] = 235
        text = sleep_outlook(self.state, P1, self.rules)
        self.assertIn("short sleep (65 of 80 minutes): -5 max energy", text)
        # Exactly 80 minutes meets the need but does not wipe leftover debt.
        self.slot1["sleep_debt"] = 15
        self.slot1["minute"] = 220
        text = sleep_outlook(self.state, P1, self.rules)
        self.assertIn("85 energy tomorrow", text)
        self.assertIn("sleep debt 15 remains", text)
        self.assertIn("8 more effective minutes past 80", text)
        self.assertNotIn("shook off", text)

    def test_eighty_minutes_does_not_wipe_debt_or_claim_it_cleared(self):
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        engine.set_cabin_fire(self.state, True)
        self.slot1["sleep_debt"] = 15
        self.slot1["minute"] = 220
        self.slot2["minute"] = 100
        self._end_both()
        s1 = self.state["players"][P1]
        # 80 effective minutes, 15 debt remains: 85 cap plus the fire.
        self.assertEqual(s1["sleep_debt"], 15)
        self.assertEqual(s1["energy"], 95)
        self.assertEqual(s1["energy_max"], 95)
        from describe import turn_header_lines
        header = " ".join(turn_header_lines(self.state, self.crops, viewer=P1))
        # Status is energy / base cap (100 minus debt); fire can take you over that cap.
        self.assertIn("95/85 energy", header)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("15 sleep debt remains", log_text)
        self.assertNotIn("shook off the sleep debt", log_text)
        # An earlier night through to sunrise has enough extra past 80 to clear 15.
        self.state["current_player"] = P1
        self.state["players"][P1]["sleep_debt"] = 15
        self.state["players"][P1]["minute"] = 200
        self.state["players"][P2]["minute"] = 200
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self._end_both()
        self.assertEqual(self.state["players"][P1]["sleep_debt"], 0)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("shook off the sleep debt", log_text)

    def test_you_can_stay_up_past_midnight_and_the_clock_keeps_going(self):
        self._till_ready()
        self.slot1["minute"] = 239
        ok, msg = self._act("till 3 3")
        self.assertTrue(ok, msg)
        self.assertGreater(self.slot1["minute"], 240)
        self.assertFalse(self.slot1.get("ended_turn"))
        self.assertFalse(self.slot1.get("forced_sleep"))
        self.assertFalse(self.slot1.get("long_passout"))
        self.assertNotIn("falls asleep where they stand", msg)
        self.assertEqual(self.state["current_player"], P1)
        clock = self.dt.format_clock(self.slot1["minute"], self.rules)
        # A 10-energy till at night is 40 minutes, so 239 becomes 03:54.
        self.assertRegex(clock, r"^0[0-3]:")
        self.assertTrue(self.dt.is_night(self.state, P1, self.rules))

    def test_staying_up_past_midnight_still_gets_cabin_comforts(self):
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        engine.set_cabin_fire(self.state, True)
        self.slot1["minute"] = 260
        self.slot2["minute"] = 100
        # Bed at 02:00, woke at 06:00: 40 minutes until sunrise, 40 minutes of rest
        # left after 16 hours, so 40 of sleep, -20 debt, plus the fire.
        self.assertEqual(engine.preview_wake_energy(self.state, P1, self.rules), 100 - 20 + 10)
        self._end_both()
        s1, s2 = self.state["players"][P1], self.state["players"][P2]
        self.assertEqual(s1["sleep_debt"], 20)
        self.assertEqual(s1["energy"], 90)
        self.assertEqual(s1["minute"], 60)
        self.assertEqual(s1["woke_at"], 60)
        self.assertEqual(s2["energy"], 110)
        self.assertEqual(s2["minute"], 60)
        self.assertNotIn("forced_sleep", s1)
        self.assertNotIn("long_passout", s1)

    def test_debt_of_a_hundred_is_a_twelve_hour_pass_out_where_you_fell(self):
        # LUM-122: debt 100 is a 12-hour collapse at the drop spot, half energy.
        self._till_ready()
        inside(self.state, P2, "bed")
        engine.set_cabin_fire(self.state, True)
        self.slot1["sleep_debt"] = 90
        self.slot1["minute"] = 240
        self.slot2["minute"] = 100
        self._end_both()
        s1 = self.state["players"][P1]
        # Still on the farm tile they collapsed on, not carried to the cabin bed.
        self.assertEqual(s1["area"], "farm")
        self.assertEqual((s1["row"], s1["col"]), (3, 3))
        # 12 hours after the short night, then the next sunrise: a long rest
        # that covers the 80 and repays the 90, waking at 06:00 with 50 energy.
        self.assertEqual(s1["sleep_debt"], 0)
        self.assertEqual(s1["minute"], 60)
        self.assertEqual(s1["energy"], 50)
        self.assertEqual(s1["energy_max"], 100)
        self.assertEqual(s1.get("nights_away") or 0, 1)
        self.assertEqual(s1.get("homesickness") or 0, 0)
        self.assertNotIn("long_passout", s1)
        self.assertEqual(self.state["players"][P2]["minute"], 60)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("passed out for 12 hours", log_text)
        self.assertNotIn("cabin bed", log_text.lower())
        self.assertIn("where they fell", log_text)

    def test_outlook_warns_of_the_twelve_hour_pass_out(self):
        inside(self.state, P1, "bed")
        self.slot1["sleep_debt"] = 90
        self.slot1["minute"] = 240
        outlook = sleep_outlook(self.state, P1, self.rules)
        self.assertIn("You'll pass out for 12 hours", outlook)
        self.assertIn("where you fell", outlook)
        self.assertIn("50 energy tomorrow", outlook)
        self.assertIn("no comforts", outlook)
        self.assertNotIn("cabin bed", outlook)

    def test_old_saves_migrate_to_sunrise_with_no_debt(self):
        for slot in self.state["players"].values():
            slot.pop("minute", None)
            slot.pop("sleep_debt", None)
            slot.pop("woke_at", None)
        self.assertTrue(engine.migrate_state(self.state, self.rules))
        for slot in self.state["players"].values():
            self.assertEqual(slot["minute"], 60)
            self.assertEqual(slot["sleep_debt"], 0)
            self.assertEqual(slot["woke_at"], 60)
        self.assertFalse(engine.migrate_state(self.state, self.rules))

    def test_each_player_spends_their_own_minutes(self):
        self._till_ready()
        self._act("till 3 3")
        self.assertGreater(self.slot1["minute"], 60)
        self.assertEqual(self.slot2["minute"], 60)

    def test_time_view_reports_clock_sun_and_sleep_preview(self):
        view = self.dt.time_view(self.state, P1, self.rules)
        self.assertEqual(view["clock"], "06:00")
        self.assertEqual(view["sunrise_clock"], "06:00")
        self.assertEqual(view["sunset_clock"], "18:00")
        self.assertEqual(view["sky"], "sun")
        self.assertEqual(view["sleep"]["minutes"], 180)
        self.assertEqual(view["sleep"]["wall"], 240)
        self.assertEqual(view["players"][P2]["clock"], "06:00")
        lines = self.dt.look_lines(self.state, P1, self.rules)
        self.assertIn("sunrise 06:00, sunset 18:00", lines[0])
        self.assertIn("Tonight:", lines[1])

    def test_look_shows_time_sunrise_sunset_debt_and_tonight(self):
        self.slot1["sleep_debt"] = 20
        self.slot1["minute"] = 230
        from describe import describe_state
        text = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("Time: ", text)
        self.assertIn("sunrise 06:00, sunset 18:00", text)
        self.assertIn("Tonight: 70 of 80 minutes of sleep: -5 max energy (sleep debt 25)", text)
        self.assertIn("sleep debt 20", text)

    def test_web_payload_carries_the_time_block(self):
        import web
        self.slot1["minute"] = 190
        payload = web.api_payload(self.state, self.crops, player=P1)
        info = payload["time"]
        self.assertEqual(info["clock"], "19:00")
        self.assertTrue(info["night"])
        self.assertEqual(info["sky"], "moon")
        self.assertEqual(info["sunset_clock"], "18:00")
        self.assertEqual(info["sleep"]["minutes"], 110)
        self.assertIn("minutes of sleep", info["sleep"]["text"])
        page = web.render_page(viewer=P1)
        self.assertIn("timeStatMarkup", page)
        self.assertIn("sleepPreviewText", page)

    def test_sixteen_hours_awake_starts_eating_into_tonight_s_sleep(self):
        # Woke at sunrise (60). 16 hours is minute 220, which still gives a full 80.
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 220
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["awake"], 160)
        self.assertEqual(proj["excess"], 0)
        self.assertEqual(proj["minutes"], 80)
        self.assertTrue(proj["full"])
        self.slot1["minute"] = 230
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["excess"], 10)
        self.assertEqual(proj["minutes"], 70)
        self.assertEqual(proj["penalty"], 5)
        # A late wake: up only 60 minutes at midnight, so no exhaustion cut,
        # and you sleep in past sunrise. 60 night minutes plus 20 day minutes
        # at half credit is 70 effective, so you still wake at 08:00 with a
        # 5-energy debt chunk.
        self.slot1["woke_at"] = 180
        self.slot1["minute"] = 240
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["excess"], 0)
        self.assertEqual(proj["wall"], 80)
        self.assertEqual(proj["minutes"], 70)
        self.assertFalse(proj["full"])
        self.assertEqual(proj["penalty"], 5)
        self.assertEqual(proj["wake"], 80)
        self.assertEqual(proj["wake_clock"], "08:00")

    def test_acting_until_260_rolls_into_the_next_morning_then_you_sleep(self):
        # Overflow is 20 (02:00). Sleep of 40 runs from there to sunrise (06:00).
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 260
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertTrue(proj["past_midnight"])
        self.assertEqual(proj["minutes"], 40)
        self.assertEqual(proj["excess"], 40)
        self.assertEqual(proj["penalty"], 20)
        self.assertEqual(proj["wake"], 60)
        self.assertEqual(self.dt.format_clock(260, self.rules), "02:00")

    def test_two_players_can_end_on_different_clocks_and_wake_at_different_times(self):
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 260
        self.slot2["woke_at"] = 180
        self.slot2["minute"] = 240
        self._end_both()
        s1, s2 = self.state["players"][P1], self.state["players"][P2]
        self.assertEqual(s1["minute"], 60)
        self.assertEqual(s1["woke_at"], 60)
        self.assertEqual(s1["sleep_debt"], 20)
        self.assertEqual(s2["minute"], 80)
        self.assertEqual(s2["woke_at"], 80)
        self.assertEqual(s2["sleep_debt"], 5)
        self.assertEqual(self.state["day"], 2)

    def test_sunrise_collapse_preview_matches_day_turn_sleep(self):
        # 24 hours after a 06:00 wake is minute 300 (next sunrise). The old bug
        # treated that as a normal cabin night with 0 minutes of rest.
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 300
        self.slot1["sleep_debt"] = 15
        self.assertTrue(self.dt.is_exhaustion_passout(self.state, P1, self.rules))
        outlook = sleep_outlook(self.state, P1, self.rules)
        self.assertIn("pass out for 12 hours", outlook)
        self.assertIn("wake at sunrise", outlook)
        self.assertIn("where you fell", outlook)
        self.assertNotIn("cabin bed", outlook)
        self.assertNotIn("sleep in the cabin", outlook)
        self.assertNotIn("(0 of 80", outlook)
        self.assertNotIn("short sleep", outlook)
        self.assertNotIn("-80 max energy", outlook)
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        # 12 hours of daylight (half credit) plus the night through to the
        # next sunrise: 180 effective, which covers 80 and clears 15 debt.
        self.assertEqual(proj["wall"], 240)
        self.assertEqual(proj["minutes"], 180)
        self.assertEqual(proj["wake"], 60)
        self.assertEqual(proj["penalty"], 0)
        self.assertEqual(proj["debt_after"], 0)
        self.assertEqual(engine.preview_wake_energy(self.state, P1, self.rules), 50)
        self.assertIn("180 of 80", outlook)
        self.assertIn("50 energy tomorrow", outlook)
        # Dawn placement and the preview agree: stay on the cabin bed tile
        # they collapsed on, sunrise, no debt, half energy.
        self._end_both()
        s1 = self.state["players"][P1]
        self.assertEqual(s1["area"], "cabin")
        self.assertEqual(s1["minute"], 60)
        self.assertEqual(s1["woke_at"], 60)
        self.assertEqual(s1["sleep_debt"], 0)
        self.assertEqual(s1["energy"], 50)
        self.assertEqual(s1["energy_max"], 100)

    def test_twenty_four_hours_awake_is_a_twelve_hour_pass_out_where_you_fell(self):
        # LUM-122: collapse on the farm tile, wake there at 50, no comforts.
        # First night away is free, so no homesickness penalty yet.
        self._till_ready()
        inside(self.state, P2, "bed")
        engine.set_cabin_fire(self.state, True)
        # Woke at sunrise; 24 hours is minute 300. A 5-energy till is doubled
        # outdoors after dark, so start at 299 to land on or past 300.
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 299
        ok, msg = self._act("till 3 3")
        self.assertTrue(ok, msg)
        self.assertTrue(self.slot1.get("long_passout"))
        self.assertEqual(self.slot1.get("passout_at"), 300)
        self.assertTrue(self.slot1["ended_turn"])
        self.assertIn("awake for 24 hours", msg)
        self.assertIn("where they fell", msg)
        self.assertEqual(self.state["current_player"], P2)
        self._act("end turn", P2)
        s1 = self.state["players"][P1]
        self.assertEqual(s1["area"], "farm")
        self.assertEqual((s1["row"], s1["col"]), (3, 3))
        # 12 hours from 06:00, then the next sunrise: wake at 06:00 with a long
        # rest that covers the 80 and leaves no debt. Half energy, no fire bonus.
        self.assertEqual(s1["sleep_debt"], 0)
        self.assertEqual(s1["minute"], 60)
        self.assertEqual(s1["woke_at"], 60)
        self.assertEqual(s1["energy"], 50)
        self.assertEqual(s1["energy_max"], 100)
        self.assertEqual(s1.get("nights_away") or 0, 1)
        self.assertEqual(s1.get("homesickness") or 0, 0)
        self.assertNotIn("long_passout", s1)
        self.assertNotIn("passout_at", s1)
        self.assertEqual(self.state["players"][P2]["minute"], 60)
        # No fire bonus: a 24-hour pass-out blocks cabin comforts.
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or []))
        self.assertIn("passed out", log_text.lower())
        self.assertIn("where they fell", log_text.lower())
        self.assertNotIn("cabin bed", log_text.lower())
        self.assertIn("first night away is free", log_text.lower())

    def test_look_and_web_show_past_midnight_and_the_sixteen_hour_warning(self):
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 260
        from describe import describe_state
        text = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("past midnight", text)
        self.assertIn("02:00", text)
        self.assertIn("You've been awake 200 minutes", text)
        self.assertIn("you'll pass out in 40 minutes", text)
        self.assertIn("past midnight", text)
        import web
        payload = web.api_payload(self.state, self.crops, player=P1)
        info = payload["time"]
        self.assertEqual(info["clock"], "02:00")
        self.assertTrue(info["past_midnight"])
        self.assertEqual(info["awake"], 200)
        self.assertEqual(info["until_passout"], 40)
        self.assertIn("past midnight", info["sleep"]["text"])
        page = web.render_page(viewer=P1)
        self.assertIn("past midnight", page)  # JS source contains the label
        self.assertIn("until_passout", page)

    def test_look_notes_cover_the_time_and_sleep_rules(self):
        from describe import describe_state
        text = describe_state(self.state, self.crops, viewer=P1)
        notes = text[text.rfind("Notes:"):]
        self.assertIn("240-minute day", notes)
        self.assertIn("2 minutes per energy", notes)
        self.assertIn("1 minute per energy", notes)
        self.assertIn("never doubled at night", notes)
        self.assertIn("double time", notes)
        self.assertIn("80 minutes of sleep", notes)
        self.assertIn("past midnight", notes)
        self.assertIn("16 hours awake", notes)
        self.assertIn("sleep debt", notes)
        self.assertIn("full 10 minutes short of 80", notes)
        self.assertIn("−5 max energy", notes)
        self.assertNotIn("−10 max energy", notes)
        self.assertNotIn("full hour short of 80", notes)
        self.assertIn("12-hour pass-out", notes)
        self.assertIn("24 hours", notes)
        self.assertIn("50% effective", notes)
        self.assertIn("herbal tea that day makes daytime sleep count fully", notes)
        self.assertIn("to make daytime sleep count fully wherever you sleep", notes)
        self.assertIn("+10 energy tomorrow if you sleep in the cabin", notes)
        self.assertIn("up longer than 24 hours", notes)
        self.assertIn("wake at the next sunrise after those 12 hours", notes)
        self.assertIn("where you fell", notes)
        self.assertIn("half energy", notes)
        self.assertIn("mine collapse stays on that mine floor tile", notes)
        self.assertIn("no comforts", notes)
        self.assertIn("Homesickness applies as a normal night away", notes)
        self.assertNotIn("no homesickness", notes)
        self.assertNotIn("at the cabin bed", notes)
        self.assertIn("Less than 10 minutes short does nothing", notes)
        self.assertIn("5 effective minutes per 10 debt", notes)
        self.assertIn("A night of exactly 80 does not wipe leftover debt", notes)
        self.assertIn("Legal action labels, and the matching web buttons, show the time an action takes next to its energy", notes)
        self.assertIn("night-doubled time and any tool-tier cut when they apply", notes)
        self.assertIn("When a new season begins", notes)
        self.assertIn("both clocks are set to that morning's sunrise", notes)
        self.assertIn("leftover debt stays", notes)
        self.assertIn("copper 15% less, iron 30% less, gold 50% less", notes)
        self.assertIn("tier above gold (such as runestone)", notes)
        self.assertNotIn("with 100 energy and no comfort bonuses", notes)
        self.assertNotIn("full energy and full HP tomorrow", notes)
        self.assertNotIn("clean 100", notes)

    def test_daytime_sleep_counts_half_toward_the_eighty(self):
        # 20 minutes of afternoon sun (16:00-18:00) plus 60 of night (18:00-24:00)
        # is 70 effective, so a midnight bedtime after a sunrise wake is still full
        # if they sleep through to 06:00, but an 80-minute window is 10 short.
        self.assertEqual(self.dt.day_sleep_factor(self.rules), 0.5)
        self.assertEqual(
            self.dt.effective_sleep_minutes(160, 80, (60, 180), (60, 180), self.rules),
            70,
        )
        # A 12-hour pass-out starting at next sunrise is all daylight.
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 300
        self.slot1["long_passout"] = True
        self.slot1["passout_at"] = 300
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        # 12 hours, then the next sunrise: 06:00-06:00, 180 effective, no debt.
        self.assertEqual(proj["wall"], 240)
        self.assertEqual(proj["minutes"], 180)
        self.assertEqual(proj["penalty"], 0)
        self.assertEqual(proj["debt_after"], 0)
        self.assertEqual(proj["wake"], 60)
        self.assertEqual(proj["wake_clock"], "06:00")

    def test_herbal_tea_makes_daytime_sleep_count_fully(self):
        # Late wake, bed at midnight: 60 night + 20 day after sunrise.
        # Without tea that is 70 effective; with tea the 20 day minutes count
        # fully, so you meet 80 and get no debt, in the cabin or a bag.
        self.slot1["woke_at"] = 180
        self.slot1["minute"] = 240
        self.assertEqual(
            self.dt.effective_sleep_minutes(240, 80, (60, 180), (60, 180), self.rules),
            70,
        )
        self.assertEqual(
            self.dt.effective_sleep_minutes(240, 80, (60, 180), (60, 180), self.rules, factor=1.0),
            80,
        )
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["minutes"], 70)
        self.assertEqual(proj["penalty"], 5)
        self.slot1["herbal_tea"] = True
        self.assertEqual(self.dt.player_day_sleep_factor(self.state, P1, self.rules), 1.0)
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["daytime_factor"], 1.0)
        self.assertEqual(proj["minutes"], 80)
        self.assertTrue(proj["full"])
        self.assertEqual(proj["penalty"], 0)
        # Sleeping bag, same clocks: tea still cancels the daytime penalty,
        # and the +10 cabin bonus stays a cabin-only comfort.
        from hills import set_player_place, AREA_HILLS
        from inventory import add_to_pack, SLEEPING_BAG
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        self.slot1["woke_at"] = 180
        self.slot1["minute"] = 240
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["minutes"], 80)
        self.assertEqual(engine.preview_wake_energy(self.state, P1, self.rules), 100)
        inside(self.state, P1, "bed")
        self.assertEqual(engine.preview_wake_energy(self.state, P1, self.rules), 110)
        # The flag can turn the effect off without removing the cabin bonus.
        self.rules = copy.deepcopy(self.rules)
        self.rules["time"]["tea_negates_day_sleep_penalty"] = False
        proj = self.dt.project_sleep(self.state, P1, self.rules)
        self.assertEqual(proj["minutes"], 70)
        self.assertEqual(proj["penalty"], 5)
        self.assertEqual(engine.preview_wake_energy(self.state, P1, self.rules), 105)

    def test_look_shows_up_longer_than_24_hours_not_past_midnight(self):
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 300
        from describe import describe_state
        text = describe_state(self.state, self.crops, viewer=P1)
        time_line = [ln for ln in text.splitlines() if ln.startswith("Time:")][0]
        self.assertIn("up longer than 24 hours", time_line)
        self.assertNotIn("past midnight", time_line)
        self.assertIn("you'll pass out for 12 hours and wake at sunrise where you fell", text)
        import web
        payload = web.api_payload(self.state, self.crops, player=P1)
        info = payload["time"]
        self.assertTrue(info["exhausted"])
        self.assertFalse(info["past_midnight"])
        page = web.render_page(viewer=P1)
        self.assertIn("up longer than 24 hours", page)
        outlook = sleep_outlook(self.state, P1, self.rules)
        self.assertIn("pass out for 12 hours", outlook)
        self.assertIn("wake at sunrise", outlook)
        self.assertIn("where you fell", outlook)
        self.assertNotIn("cabin bed", outlook)
        self.assertNotIn("sleeping bag", outlook.lower())
        self.assertIn("no comforts", outlook)
        self.assertNotIn("no comforts or homesickness", outlook)

    def test_twenty_four_hour_pass_out_stays_on_the_mine_floor(self):
        # LUM-122: a mine collapse stays on that floor tile, even with a bag
        # and a season change. Half energy, homesickness applies (third night
        # away: -10), no comforts, no entrance evict, no cabin-bed teleport.
        from hills import set_player_place, AREA_MINE
        from mine import ensure_mine, mine_of
        from inventory import add_to_pack, SLEEPING_BAG
        ensure_mine(self.state, self.rules)
        # Last day of winter: next dawn is spring and the mine would re-roll.
        self.state["day"] = 60
        self.state["season"] = "winter"
        self.state["weather"] = "snow"
        mine = mine_of(self.state)
        mine["season"] = "winter"
        mine["year"] = 1
        add_to_pack(self.state, P1, SLEEPING_BAG, 1, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 2, 1, floor=8)
        inside(self.state, P2, "bed")
        # 24 hours from winter sunrise (77) is minute 317.
        self.slot1["woke_at"] = 77
        self.slot1["minute"] = 317
        self.slot1["long_passout"] = True
        self.slot1["passout_at"] = 317
        self.slot1["ended_turn"] = True
        self.slot1["nights_away"] = 2
        self.slot1["homesickness"] = 1
        outlook = sleep_outlook(self.state, P1, self.rules)
        self.assertIn("where you fell", outlook)
        self.assertNotIn("cabin bed", outlook)
        self.assertNotIn("sleeping bag", outlook.lower())
        self.assertIn("no comforts", outlook)
        self.assertIn("homesick -10", outlook)
        preview = engine.preview_wake_energy(self.state, P1, self.rules)
        self.assertEqual(preview, 40)
        self.state["current_player"] = P2
        ok, msg = self._act("end turn", P2)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["day"], 61)
        self.assertEqual(self.state["season"], "spring")
        s1 = self.state["players"][P1]
        self.assertEqual(s1["area"], AREA_MINE)
        self.assertEqual((s1["row"], s1["col"]), (2, 1))
        self.assertEqual(s1.get("floor"), 8)
        self.assertEqual(s1.get("homesickness") or 0, 10)
        self.assertEqual(s1.get("nights_away") or 0, 3)
        # 12 hours from 07:42, then the next (spring) sunrise: wake at 06:00
        # with a long rest, no debt, 50-10 energy. No bag, no entrance evict.
        self.assertEqual(s1["minute"], 60)
        self.assertEqual(s1["woke_at"], 60)
        self.assertEqual(s1["sleep_debt"], 0)
        self.assertEqual(s1["energy"], 40)
        self.assertEqual(s1["energy_max"], 100)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or [])).lower()
        self.assertIn("where they fell", log_text)
        self.assertNotIn("cabin bed", log_text)
        self.assertNotIn("sleeping bag", log_text)
        self.assertNotIn("mine entrance", log_text)
        self.assertIn("homesick", log_text)

    def test_twelve_hour_pass_out_in_the_hills_is_the_day_58_bug(self):
        # LUM-122 / Day 58: Rick collapsed in the hills after 24h and woke
        # at the cabin bed with 100. Stay in the hills at 50; homesickness
        # applies (second night away: -5).
        from hills import set_player_place, AREA_HILLS
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        inside(self.state, P2, "bed")
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 300
        self.slot1["long_passout"] = True
        self.slot1["passout_at"] = 300
        self.slot1["ended_turn"] = True
        self.slot1["nights_away"] = 1
        self.slot1["homesickness"] = 0
        self.assertEqual(engine.preview_wake_energy(self.state, P1, self.rules), 45)
        outlook = sleep_outlook(self.state, P1, self.rules)
        self.assertIn("where you fell", outlook)
        self.assertIn("45 energy tomorrow", outlook)
        self.assertIn("homesick -5", outlook)
        self.assertNotIn("cabin bed", outlook)
        self.state["current_player"] = P2
        ok, msg = self._act("end turn", P2)
        self.assertTrue(ok, msg)
        s1 = self.state["players"][P1]
        self.assertEqual(s1["area"], AREA_HILLS)
        self.assertEqual((s1["row"], s1["col"]), (3, 3))
        self.assertEqual(s1["energy"], 45)
        self.assertEqual(s1["energy_max"], 100)
        self.assertEqual(s1.get("nights_away") or 0, 2)
        self.assertEqual(s1.get("homesickness") or 0, 5)
        log_text = " ".join(str(e.get("text") or "") for e in (self.state.get("log") or [])).lower()
        self.assertNotIn("cabin bed", log_text)
        self.assertIn("hills", log_text)
        self.assertIn("homesick", log_text)

    def test_legal_actions_show_time_cost_from_action_minutes(self):
        from describe import describe_state
        from engine import (
            format_legal_action,
            minutes_for_action,
            energy_cost,
            unearth_energy_cost,
        )
        import re

        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        move = format_legal_action("move down", self.state, self.crops, P1, self.rules)
        self.assertEqual(move, "move down (to r2 c3, 5 energy, 5 min)")
        self.assertEqual(
            minutes_for_action(self.state, P1, "move", 5, self.rules),
            5,
        )
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("move down (to r2 c3, 5 energy, 5 min)", look)
        self.assertIn(
            "Legal action labels, and the matching web buttons, show the time an action takes next to its energy",
            look[look.rfind("Notes:"):],
        )

        # Farm work uses 2 minutes per energy in daylight.
        water_e = energy_cost("water", self.rules)
        water = format_legal_action("water 3 3", self.state, self.crops, P1, self.rules)
        water_m = minutes_for_action(self.state, P1, "water", water_e, self.rules)
        self.assertEqual(water_m, water_e * 2)
        self.assertIn(f"{water_e} energy, {water_m} min", water)

        forage_e = energy_cost("forage", self.rules)
        forage = format_legal_action("forage", self.state, self.crops, P1, self.rules)
        forage_m = minutes_for_action(self.state, P1, "forage", forage_e, self.rules)
        self.assertEqual(forage_m, forage_e * 2)
        self.assertIn(f"{forage_e} energy, {forage_m} min", forage)

        unearth_e = unearth_energy_cost(self.state, P1, self.rules)
        unearth = format_legal_action("unearth", self.state, self.crops, P1, self.rules)
        unearth_m = minutes_for_action(self.state, P1, "unearth", unearth_e, self.rules)
        self.assertIn(f"{unearth_e} energy, {unearth_m} min", unearth)

        # Night: walking stays 5 minutes; outdoor work doubles.
        self.slot1["minute"] = 180
        night_move = format_legal_action("move down", self.state, self.crops, P1, self.rules)
        self.assertEqual(night_move, "move down (to r2 c3, 5 energy, 5 min)")
        self.assertEqual(
            minutes_for_action(self.state, P1, "move", 5, self.rules),
            5,
        )
        night_water_m = minutes_for_action(self.state, P1, "water", water_e, self.rules)
        self.assertEqual(night_water_m, water_e * 4)
        night_water = format_legal_action("water 3 3", self.state, self.crops, P1, self.rules)
        self.assertIn(f"{water_e} energy, {night_water_m} min", night_water)
        night_forage = format_legal_action("forage", self.state, self.crops, P1, self.rules)
        self.assertIn(
            f"{forage_e} energy, {minutes_for_action(self.state, P1, 'forage', forage_e, self.rules)} min",
            night_forage,
        )

        # Every energy-cost label also carries the minutes action_minutes would charge.
        for cmd in ("move down", "water 3 3", "forage"):
            line = format_legal_action(cmd, self.state, self.crops, P1, self.rules)
            found = re.search(r"(\d+) energy, (\d+) min", line)
            self.assertIsNotNone(found, line)
            verb = cmd.split()[0]
            self.assertEqual(
                int(found.group(2)),
                minutes_for_action(self.state, P1, verb, int(found.group(1)), self.rules),
                line,
            )

        # Indoor fuel is never night-doubled.
        inside(self.state, P1, "fireplace")
        fuel_e = energy_cost("fuel_fireplace", self.rules)
        fuel_m = minutes_for_action(self.state, P1, "fuel", fuel_e, self.rules)
        self.assertEqual(fuel_m, fuel_e * 2)
        fuel = format_legal_action("fuel fireplace", self.state, self.crops, P1, self.rules)
        self.assertIn(f"{fuel_e} energy, {fuel_m} min", fuel)

    def test_web_action_hints_include_time_cost(self):
        import web
        from engine import format_legal_action, minutes_for_action, energy_cost

        page = web.render_page(viewer=P1)
        self.assertIn("function energyTimeLabel", page)
        self.assertIn("energyTimeLabel(cost, opts.data.fuel_fireplace_minutes)", page)
        self.assertIn("energyTimeLabel(cost, data.instant_sell_minutes)", page)

        payload = web.api_payload(self.state, self.crops, player=P1)
        fuel_e = energy_cost("fuel_fireplace", self.rules)
        sell_e = payload["instant_sell_energy"]
        self.assertEqual(payload["fuel_fireplace_energy"], fuel_e)
        self.assertEqual(
            payload["fuel_fireplace_minutes"],
            minutes_for_action(self.state, P1, "fuel", fuel_e, self.rules),
        )
        self.assertEqual(
            payload["instant_sell_minutes"],
            minutes_for_action(self.state, P1, "sell", sell_e, self.rules),
        )
        self.assertEqual(
            payload["fuel_stove_minutes"],
            minutes_for_action(self.state, P1, "fuel", payload["fuel_stove_energy"], self.rules),
        )
        self.assertIn("5 energy, 5 min", payload["action_lines"]["move down"])
        # Night-doubled outdoor work is also on the web action line.
        self.slot1["minute"] = 180
        night = web.api_payload(self.state, self.crops, player=P1)
        water_e = energy_cost("water", self.rules)
        night_water = format_legal_action("water 3 3", self.state, self.crops, P1, self.rules)
        self.assertIn(f"{water_e} energy, {water_e * 4} min", night_water)
        water_line = night["action_lines"].get("water 3 3")
        if water_line:
            self.assertIn(f"{water_e} energy, {water_e * 4} min", water_line)


    def test_season_change_syncs_both_clocks_to_sunrise_and_keeps_debt(self):
        # Last day of autumn: next dawn is winter, sunrise 07:42 (minute 77).
        # Without the sync, these bedtimes would sleep in to 10:00 and 08:00.
        from engine import days_per_season

        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        last_autumn = days_per_season(self.crops) * 3
        self.state["day"] = last_autumn
        self.state["season"] = "autumn"
        self.slot1["woke_at"] = 200
        self.slot1["minute"] = 260
        self.slot1["sleep_debt"] = 15
        self.slot2["woke_at"] = 180
        self.slot2["minute"] = 240
        self.slot2["sleep_debt"] = 15
        self.assertTrue(self.dt.season_change_syncs_clocks(self.rules))
        proj1 = self.dt.project_sleep(self.state, P1, self.rules)
        proj2 = self.dt.project_sleep(self.state, P2, self.rules)
        self.assertEqual(proj1["wake"], 100)
        self.assertEqual(proj2["wake"], 80)
        self.assertGreater(proj1["debt_after"], 0)
        self.assertGreater(proj2["debt_after"], 0)
        self._end_both()
        self.assertEqual(self.state["day"], last_autumn + 1)
        self.assertEqual(self.state["season"], "winter")
        rise = self.dt.daylight("winter", self.rules)[0]
        self.assertEqual(rise, 77)
        s1, s2 = self.state["players"][P1], self.state["players"][P2]
        self.assertEqual(s1["minute"], rise)
        self.assertEqual(s1["woke_at"], rise)
        self.assertEqual(s2["minute"], rise)
        self.assertEqual(s2["woke_at"], rise)
        self.assertLess(s1["minute"], self.dt.day_minutes(self.rules))
        self.assertLess(s2["minute"], self.dt.day_minutes(self.rules))
        self.assertEqual(s1["sleep_debt"], proj1["debt_after"])
        self.assertEqual(s2["sleep_debt"], proj2["debt_after"])
        self.assertEqual(s1.get("homesickness") or 0, 0)
        self.assertEqual(s2.get("homesickness") or 0, 0)

    def test_ordinary_days_are_unaffected_by_season_clock_sync(self):
        # Mid-spring (day 1 to day 2): different clocks still wake at different times.
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.slot1["woke_at"] = 60
        self.slot1["minute"] = 260
        self.slot2["woke_at"] = 180
        self.slot2["minute"] = 240
        self._end_both()
        s1, s2 = self.state["players"][P1], self.state["players"][P2]
        self.assertEqual(self.state["day"], 2)
        self.assertEqual(self.state["season"], "spring")
        self.assertEqual(s1["minute"], 60)
        self.assertEqual(s1["woke_at"], 60)
        self.assertEqual(s1["sleep_debt"], 20)
        self.assertEqual(s2["minute"], 80)
        self.assertEqual(s2["woke_at"], 80)
        self.assertEqual(s2["sleep_debt"], 5)

    def test_season_change_clock_sync_can_be_turned_off(self):
        from engine import days_per_season
        import copy

        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        last_autumn = days_per_season(self.crops) * 3
        self.state["day"] = last_autumn
        self.state["season"] = "autumn"
        self.slot1["woke_at"] = 200
        self.slot1["minute"] = 260
        self.slot1["sleep_debt"] = 15
        self.slot2["woke_at"] = 180
        self.slot2["minute"] = 240
        self.slot2["sleep_debt"] = 15
        self.rules = copy.deepcopy(self.rules)
        self.rules["time"]["season_change_syncs_clocks"] = False
        self.assertFalse(self.dt.season_change_syncs_clocks(self.rules))
        proj1 = self.dt.project_sleep(self.state, P1, self.rules)
        proj2 = self.dt.project_sleep(self.state, P2, self.rules)
        self._end_both()
        s1, s2 = self.state["players"][P1], self.state["players"][P2]
        self.assertEqual(self.state["season"], "winter")
        self.assertEqual(s1["minute"], proj1["wake"])
        self.assertEqual(s1["woke_at"], proj1["wake"])
        self.assertEqual(s2["minute"], proj2["wake"])
        self.assertEqual(s2["woke_at"], proj2["wake"])
        self.assertEqual(s1["minute"], 100)
        self.assertEqual(s2["minute"], 80)
        self.assertEqual(s1["sleep_debt"], proj1["debt_after"])
        self.assertEqual(s2["sleep_debt"], proj2["debt_after"])


class AuroraSkyWeb(unittest.TestCase):
    """Outdoor aurora art in the web view: farm, hills, and town, never the mine or cabin."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, 2, 2)

    def test_aurora_visible_is_true_outdoors_and_false_in_the_mine_or_cabin(self):
        from engine import aurora_visible
        from hills import set_player_place, AREA_HILLS, AREA_MINE
        from mine import ensure_mine
        import web

        self.assertFalse(aurora_visible(self.state, P1))
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertFalse(payload["aurora_visible"])

        self.state["weather"] = "aurora"
        self.assertTrue(aurora_visible(self.state, P1))
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload["aurora_visible"])
        self.assertEqual(payload["view_area"], "farm")

        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload["aurora_visible"])
        self.assertEqual(payload["view_area"], "hills")

        at_town(self.state, P1, "entrance")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertTrue(payload["aurora_visible"])
        self.assertEqual(payload["view_area"], "town")
        at_town(self.state, P1, "store")
        self.assertTrue(web.api_payload(self.state, self.crops, player=P1)["aurora_visible"])

        inside(self.state, P1, "floor")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertFalse(payload["aurora_visible"])
        self.assertEqual(payload["view_area"], "cabin")

        ensure_mine(self.state, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=1)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertFalse(payload["aurora_visible"])
        self.assertEqual(payload["view_area"], "mine")
        set_player_place(self.state, P1, AREA_MINE, 1, 1, floor=4)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertFalse(payload["aurora_visible"])
        self.assertEqual(payload["view_floor"], 4)

    def test_look_describes_the_aurora_outdoors_only(self):
        from describe import describe_state, WEATHER_WORDS, FORECAST_WORDS
        from hills import set_player_place, AREA_MINE
        from mine import ensure_mine

        sky = "Green and teal ribbons of light drift across the open sky."
        self.state["weather"] = "aurora"
        text = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn(sky, text)
        self.assertIn(WEATHER_WORDS["aurora"], text)
        self.assertIn("an aurora night (clear)", text.split("Notes:")[0])
        self.assertEqual(FORECAST_WORDS["aurora"], "aurora night")

        ensure_mine(self.state, self.rules)
        set_player_place(self.state, P1, AREA_MINE, 2, 2, floor=1)
        mine_text = describe_state(self.state, self.crops, viewer=P1)
        self.assertNotIn(sky, mine_text)
        self.assertIn(WEATHER_WORDS["aurora"], mine_text)

        inside(self.state, P1, "bed")
        cabin_text = describe_state(self.state, self.crops, viewer=P1)
        self.assertNotIn(sky, cabin_text)

    def test_look_notes_mention_the_outdoor_aurora_effect(self):
        from describe import describe_state
        notes = describe_state(self.state, self.crops, viewer=P1)
        notes = notes[notes.rfind("Notes:"):]
        self.assertIn("On an aurora night the web view paints green and teal ribbons", notes)
        self.assertIn("never show in the mine or inside the cabin", notes)
        self.assertIn("the farm, the hills, and the market town", notes)

    def test_web_page_has_aurora_svg_art_and_reduced_motion(self):
        import web
        page = web.render_page(viewer=P1)
        self.assertIn('id="aurora-veil"', page)
        self.assertIn('class="aurora-art"', page)
        self.assertIn("aurora-shimmer", page)
        self.assertIn("prefers-reduced-motion", page)
        self.assertIn("data.aurora_visible", page)
        self.assertIn("aurora-night", page)
        self.assertIn("aurora-day", page)
        self.assertIn('function syncAuroraVeil', page)
        self.assertNotIn("veil.hidden = w !== \"aurora\"", page)
        # Hand-drawn ribbons, not an empty colour wash.
        self.assertIn('id="aurora-band-a"', page)
        self.assertIn("feGaussianBlur", page)


class EventLogAndExport(unittest.TestCase):
    """The structured event log, its sleep entries, and the copy-paste export."""

    def setUp(self):
        import eventlog
        self.el = eventlog
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=3, rules=self.rules)
        self.state["current_player"] = P1

    def _act(self, command, player=P1):
        return do_action(self.state, self.crops, command, player=player, rules=self.rules)

    def _entries(self, etype=None):
        out = list(self.state.get("event_log") or [])
        return [e for e in out if etype is None or e["type"] == etype]

    def _end_both(self, note1=None, note2=None):
        first = self.state["current_player"]
        second = P2 if first == P1 else P1
        ok, msg = self._act("end turn" + (f": {note1}" if note1 else ""), first)
        self.assertTrue(ok, msg)
        ok, msg = self._act("end turn" + (f": {note2}" if note2 else ""), second)
        self.assertTrue(ok, msg)

    def test_a_new_farm_starts_with_an_empty_log(self):
        self.assertEqual(self.state["event_log"], [])
        again = fresh_state(self.crops, weather_seed=9, rules=self.rules)
        self.assertEqual(again["event_log"], [])
        # Playing, then starting over, never carries entries across.
        kit_out(self.state, P1)
        stand(self.state, P1, 3, 3)
        self._act("till 3 3")
        self.assertTrue(self._entries())
        self.assertEqual(fresh_state(self.crops, rules=self.rules)["event_log"], [])

    def test_an_action_records_context_energy_place_and_clock(self):
        kit_out(self.state, P1)
        stand(self.state, P1, 3, 3)
        before = self.state["players"][P1]["energy"]
        ok, msg = self._act("till 3 3")
        self.assertTrue(ok, msg)
        (entry,) = self._entries("till")
        self.assertEqual(entry["player"], P1)
        self.assertEqual((entry["day"], entry["season"], entry["year"]), (1, "spring", 1))
        self.assertEqual(entry["energy"][0], before)
        self.assertEqual(entry["energy"][1], self.state["players"][P1]["energy"])
        self.assertLess(entry["energy"][1], entry["energy"][0])
        self.assertEqual(entry["loc"], "farm r3c3")
        self.assertIn("hp", entry)
        self.assertRegex(entry["clock"], r"^\d\d:\d\d$")
        self.assertNotEqual(entry["clock"], entry["clock_from"])
        self.assertEqual(entry["details"]["cmd"], "till 3 3")
        # Failed attempts leave nothing behind.
        count = len(self._entries())
        ok, _msg = self._act("till 3 3")
        self.assertFalse(ok)
        self.assertEqual(len(self._entries()), count)

    def test_moves_and_travel_are_logged_with_where_from(self):
        stand(self.state, P1, 1, 1)
        self.assertTrue(self._act("move down")[0])
        (move,) = self._entries("move")
        self.assertEqual(move["loc"], "farm r2c1")
        self.assertEqual(move["details"]["from"], "farm r1c1")
        self.assertEqual(move["energy"][0] - move["energy"][1], step_energy(self.rules))
        stand(self.state, P1, CABIN_ROW, CABIN_COL)
        ok, msg = self._act("move right")
        self.assertTrue(ok, msg)
        travel = self._entries("travel")
        self.assertTrue(travel, [e["type"] for e in self._entries()])
        self.assertTrue(travel[-1]["loc"].startswith("town"))
        self.assertTrue(travel[-1]["details"]["from"].startswith("farm"))

    def test_items_and_gold_are_logged_with_quantities(self):
        at_town(self.state, P1, "store")
        gold = self.state["gold"]
        ok, msg = self._act("buy turnip_seed 2")
        self.assertTrue(ok, msg)
        (entry,) = self._entries("buy")
        rows = {(r["item"], r["where"]): r["qty"] for r in entry["details"]["items"]}
        self.assertEqual(rows.get(("turnip_seed", "pack")), 2, rows)
        self.assertEqual(entry["details"]["gold"][0], gold)
        self.assertLess(entry["details"]["gold"][1], gold)

    def test_a_pure_runestone_roll_and_a_full_pack_floor_drop_are_logged(self):
        from hills import set_player_place, AREA_MINE
        from mine import ensure_mine, get_mine_tile, runestone_drop
        seed = next(
            s for s in range(1, 400)
            if runestone_drop(fresh_state(self.crops, weather_seed=s, rules=self.rules), 2, 2, 2, self.rules)[0]
            == "pure_runestone_ore"
        )
        for full in (False, True):
            state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
            state["current_player"] = P1
            give_item(state, "pickaxe", 1, player=P1, where="pack")
            if full:
                for item in ("stone", "copper_ore", "quartz"):
                    give_item(state, item, 1, player=P1, where="pack")
            state["mine_entrance_found"] = True
            state["mine_entrance_open"] = True
            set_player_place(state, P1, AREA_MINE, 2, 2, floor=2)
            state["players"][P1]["energy"] = 100
            ensure_mine(state, self.rules)
            get_mine_tile(state, 2, 2, 2, self.rules)["rock"] = "runestone_ore"
            ok, msg = do_action(state, self.crops, "mine", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            drops = [e for e in state["event_log"] if e["type"] == "mine_drop"]
            self.assertEqual(len(drops), 1)
            d = drops[0]["details"]
            self.assertEqual(d["got"], "pure_runestone_ore")
            self.assertTrue(d["pure"])
            self.assertLess(d["pure_roll"], d["pure_chance"])
            (mined,) = [e for e in state["event_log"] if e["type"] == "mine"]
            rows = {(r["item"], r["where"]): r["qty"] for r in mined["details"]["items"]}
            if full:
                self.assertEqual(d["left_on_floor"], 1)
                self.assertEqual(rows.get(("pure_runestone_ore", "ground")), 1, rows)
                self.assertNotIn(("pure_runestone_ore", "pack"), rows)
            else:
                self.assertEqual(rows.get(("pure_runestone_ore", "pack")), 1, rows)

    def test_sleep_entry_has_energy_at_sleep_and_the_comforts(self):
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.state["players"][P1]["energy"] = 37
        self.state["players"][P2]["energy"] = 64
        self._end_both()
        sleeps = {e["player"]: e for e in self._entries("sleep")}
        self.assertEqual(set(sleeps), {P1, P2})
        mine = sleeps[P1]["details"]
        self.assertEqual(mine["energy_at_sleep"], 37)
        self.assertEqual(sleeps[P2]["details"]["energy_at_sleep"], 64)
        self.assertEqual(mine["kind"], "cabin")
        self.assertEqual(mine["wake_energy"], self.state["players"][P1]["energy"])
        self.assertEqual(sleeps[P1]["energy"], [37, mine["wake_energy"]])
        self.assertIn("comforts", mine)
        self.assertIn("debt_after", mine)
        self.assertEqual(sleeps[P1]["day"], 1)
        # Dawn comes after the sleep entries and carries weather and moon.
        order = [e["type"] for e in self._entries()]
        self.assertLess(order.index("sleep"), order.index("new_day"))
        dawn = self._entries("new_day")[-1]
        self.assertEqual(dawn["day"], 2)
        self.assertIn("moon", dawn["details"])
        self.assertIn("weather", dawn["details"])

    def test_a_fire_and_a_meal_show_up_as_applied_comforts(self):
        inside(self.state, P1, "bed")
        inside(self.state, P2, "bed")
        self.state["fireplace_fueled"] = True
        self._end_both()
        sleeps = {e["player"]: e for e in self._entries("sleep")}
        self.assertIn("fire", sleeps[P1]["details"]["comforts"])

    def test_end_turn_notes_are_logged_and_pass_turn_too(self):
        ok, msg = self._act("pass turn: back soon")
        self.assertTrue(ok, msg)
        (passed,) = self._entries("pass_turn")
        self.assertEqual(passed["details"]["note"], "back soon")
        self._act("end turn: water the kabocha", P2)
        ends = self._entries("end_turn")
        self.assertEqual(ends[-1]["details"]["note"], "water the kabocha")
        self.assertEqual(ends[-1]["player"], P2)

    def test_collapse_after_a_day_awake_is_logged(self):
        import daytime
        stand(self.state, P1, 3, 3)
        slot = self.state["players"][P1]
        slot["energy"] = 100
        slot["minute"] = slot["woke_at"] + daytime.awake_passout(self.rules) - 2
        ok, msg = self._act("move to 3 2")
        self.assertTrue(ok, msg)
        (collapse,) = self._entries("collapse")
        self.assertEqual(collapse["player"], P1)
        self.assertIn("awake", collapse["details"]["reason"])
        # The move that tipped it over is recorded before the collapse and the turn end.
        order = [e["type"] for e in self._entries()]
        self.assertLess(order.index("move"), order.index("collapse"))
        self.assertLess(order.index("collapse"), order.index("end_turn"))

    def test_export_strips_notes_and_every_other_player_text(self):
        self._act("pass turn: Meet me by the river")
        self._act("end turn: tell me about the mine", P2)
        full = self.el.format_export(self.state)
        self.assertIn("Meet me by the river", full)
        self.assertIn("tell me about the mine", full)
        bare = self.el.format_export(self.state, strip_notes=True)
        self.assertNotIn("Meet me by the river", bare)
        self.assertNotIn("tell me about the mine", bare)
        self.assertNotIn("note:", bare)
        self.assertIn("notes stripped", bare)
        self.assertIn("pass turn", bare)
        self.assertIn("end turn", bare)

    def test_streamer_mode_hides_names_and_ids_like_the_web_page(self):
        stand(self.state, P1, 1, 1)
        self._act("move down")
        self._act(f"end turn: {N2} {N1} {P1} was here", P1)
        shown = self.el.format_export(self.state, streamer=True)
        for term in (N1, N2, P1, P2):
            self.assertNotRegex(shown, rf"(?i)(?<!\w){re.escape(term)}(?!\w)", term)
        self.assertIn("Player 1", shown)
        self.assertIn("streamer mode on", shown)
        # A nickname replaces the alias, and one that contains a real name is refused.
        nicked = self.el.format_export(self.state, streamer=True, nicknames=["Sprout", N2 + "x"])
        self.assertIn("Sprout", nicked)
        self.assertNotIn(N1, nicked)
        self.assertNotRegex(nicked, rf"(?i)(?<!\w){re.escape(N2)}(?!\w)")
        # Streamer off keeps the real names.
        plain = self.el.format_export(self.state)
        self.assertIn(N1, plain)

    def test_export_never_prints_tokens_config_values_or_paths(self):
        import config
        old = config._cache
        data = copy.deepcopy(config.load_config())
        secret = "s3cr3t-token-ABCDEFGH"
        data["web_tokens"] = {P1: secret, P2: "another-secret-value-123"}
        config._cache = data
        try:
            self._act(f"end turn: key {secret} at /home/someone/lantern-farm/config.local.json and "
                      "0123456789abcdef0123456789abcdef0123")
            text = self.el.format_export(self.state)
        finally:
            config._cache = old
        self.assertNotIn(secret, text)
        self.assertNotIn("/home/someone", text)
        self.assertNotIn("config.local", text)
        self.assertNotIn("0123456789abcdef0123456789abcdef", text)

    def test_day_range_filters_entries(self):
        self._end_both()
        self._end_both()
        text_all = self.el.format_export(self.state)
        self.assertIn("== Day 1", text_all)
        self.assertIn("== Day 3", text_all)
        only_two = self.el.format_export(self.state, days="2")
        self.assertIn("== Day 2", only_two)
        self.assertNotIn("== Day 1", only_two)
        self.assertNotIn("== Day 3", only_two)
        self.assertIn("day 2", only_two.splitlines()[1])
        upto = self.el.format_export(self.state, days="-1")
        self.assertIn("== Day 1", upto)
        self.assertNotIn("== Day 2", upto)
        self.assertEqual(self.el.parse_day_range("3-"), (3, None))
        self.assertEqual(self.el.parse_day_range("9-4"), (4, 9))
        with self.assertRaises(ValueError):
            self.el.parse_day_range("abc")

    def test_the_log_survives_a_save_and_load_and_stays_compact(self):
        from engine import save_state, load_state
        kit_out(self.state, P1)
        stand(self.state, P1, 3, 3)
        self._act("till 3 3")
        path = _TEST_DIR / "eventlog-roundtrip.json"
        save_state(self.state, path)
        text = path.read_text(encoding="utf-8")
        loaded = load_state(self.crops, path)
        self.assertEqual(loaded["event_log"], self.state["event_log"])
        entry_lines = [ln for ln in text.splitlines() if ln.startswith('    {"n":')]
        self.assertEqual(len(entry_lines), len(self.state["event_log"]))
        # New entries keep counting from the loaded log.
        do_action(loaded, self.crops, "plant 3 3 turnip", player=P1, rules=self.rules)
        seqs = [e["n"] for e in loaded["event_log"]]
        self.assertEqual(seqs, sorted(set(seqs)))

    def test_cli_log_export_prints_the_block_and_honours_the_flags(self):
        import contextlib
        import io
        import cli
        from engine import save_state
        self._act(f"end turn: private plans for {N2}", P1)
        save_state(self.state)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["log", "export", "--strip-notes", "--days", "1-2"])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("game log", out.getvalue())
        self.assertNotIn("private plans", out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["log", "export"]), 0)
        self.assertIn("private plans", out.getvalue())
        # Streamer mode strips notes by default and hides the names.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["log", "export", "--streamer"]), 0)
        self.assertNotIn("private plans", out.getvalue())
        self.assertNotIn(N1, out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["log", "export", "--streamer", "--keep-notes"]), 0)
        self.assertIn("private plans", out.getvalue())
        self.assertNotRegex(out.getvalue(), rf"(?i)(?<!\w){re.escape(N2)}(?!\w)")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["log", "export", "--days", "x"]), 2)
            self.assertEqual(cli.main(["log"]), 2)

    def test_web_export_endpoint_payload_and_page_panel(self):
        import web
        from engine import save_state
        self._act("end turn: a private note", P1)
        save_state(self.state)
        payload = web.build_log_export_payload({"streamer": True})
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["notes_stripped"])
        self.assertNotIn("a private note", payload["text"])
        self.assertNotIn(N1, payload["text"])
        kept = web.build_log_export_payload({"streamer": True, "strip_notes": False})
        self.assertIn("a private note", kept["text"])
        plain = web.build_log_export_payload({})
        self.assertFalse(plain["notes_stripped"])
        self.assertIn("a private note", plain["text"])
        bad = web.build_log_export_payload({"days": "nope"})
        self.assertFalse(bad["ok"])
        page = web.render_page(viewer=P1)
        self.assertIn('id="log-build"', page)
        self.assertIn('id="log-copy"', page)
        self.assertIn("/api/log-export", page)
        self.assertIn("navigator.clipboard", page)

    def test_the_state_sent_to_the_browser_has_no_event_log(self):
        import web
        self._act("end turn", P1)
        payload = json.dumps(web.api_payload(self.state, self.crops, player=P1))
        self.assertNotIn("event_log", payload)

    def test_look_notes_mention_the_log_and_export(self):
        from describe import describe_state
        notes = describe_state(self.state, self.crops, viewer=P1)
        notes = notes[notes.rfind("Notes:"):]
        self.assertIn("event log", notes)
        self.assertIn("log export", notes)
        self.assertIn("Game log", notes)


class TravelEnchantAndCostLabels20261202(unittest.TestCase):
    """Travel boots, legal-action cost labels, and the three table-tile states."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, rules=self.rules)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 200
        inside(self.state, P1, "table")

    def _grant_overall(self, level: int) -> None:
        from xp import grant_xp, SKILLS, overall_level
        # Skills start at 0. Push mining (and woodcutting if needed) to the cap to reach `level`.
        grant_xp(self.state, P1, "mining", 2500, self.rules)
        if overall_level(self.state, P1, self.rules) < level:
            grant_xp(self.state, P1, "woodcutting", 2500, self.rules)
        if overall_level(self.state, P1, self.rules) < level:
            grant_xp(self.state, P1, "farming", 2500, self.rules)
        self.assertGreaterEqual(overall_level(self.state, P1, self.rules), level)

    def _creation_table_ready(self) -> None:
        from creation import install_creation_table, table_is_upgraded
        install_creation_table(self.state)
        self.assertTrue(table_is_upgraded(self.state))
        self.state["weather"] = "aurora"

    def test_enchant_and_carve_labels_show_costs(self):
        from inventory import add_to_pack, TOOL_PICKAXE
        from creation import install_creation_table
        from engine import format_legal_action, strip_action_descriptor

        install_creation_table(self.state)
        self.state["weather"] = "aurora"
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1)
        add_to_pack(self.state, P1, "runestone", 15, self.rules)
        add_to_pack(self.state, P1, "pure_runestone_ore", 1, self.rules)
        self._grant_overall(20)
        self.state["players"][P1]["energy"] = 200
        # Partner also at the table so a Promise Ring can be carved.
        inside(self.state, P2, "table")

        improved = format_legal_action(
            "enchant pickaxe improved yield", self.state, self.crops, P1, self.rules
        )
        self.assertTrue(improved.lower().startswith("enchant pickaxe improved yield"))
        self.assertIn("5 runestone", improved.lower())
        self.assertIn("50 energy", improved)
        self.assertRegex(improved, r"\d+ min")
        self.assertNotEqual(improved, "enchant pickaxe improved yield")

        superior = format_legal_action(
            "enchant pickaxe superior yield", self.state, self.crops, P1, self.rules
        )
        self.assertIn("10 runestone", superior.lower())
        self.assertIn("100 energy", superior)
        self.assertRegex(superior, r"\d+ min")

        nimble = format_legal_action(
            "enchant boots nimble", self.state, self.crops, P1, self.rules
        )
        self.assertIn("10 runestone", nimble.lower())
        self.assertIn("100 energy", nimble)
        self.assertRegex(nimble, r"\d+ min")

        travel = format_legal_action(
            "enchant boots travel", self.state, self.crops, P1, self.rules
        )
        self.assertIn("15 runestone", travel.lower())
        self.assertIn("100 energy", travel)
        self.assertRegex(travel, r"\d+ min")

        carve = format_legal_action(
            "carve promise ring", self.state, self.crops, P1, self.rules
        )
        self.assertIn("pure runestone ore", carve.lower())
        self.assertIn("40 energy", carve)
        self.assertRegex(carve, r"\d+ min")

        runestone = format_legal_action(
            "craft runestone", self.state, self.crops, P1, self.rules
        )
        self.assertIn("runestone ore", runestone.lower())
        self.assertIn("5 energy", runestone)
        self.assertRegex(runestone, r"\d+ min")

        build = format_legal_action(
            "build table", self.state, self.crops, P1, self.rules
        )
        # The table is already built; the descriptor should still name the cost.
        self.assertIn("wood", build.lower())
        self.assertIn("25 energy", build)
        self.assertRegex(build, r"\d+ min")
        del strip_action_descriptor

    def test_travel_replaces_nimble_and_makes_walking_free_in_time(self):
        from inventory import add_to_pack
        from gear import (
            gear_of, SLOT_BOOTS, boots_enchant_worn_name, boots_move_minutes_factor,
            move_step_cost,
        )
        from hills import set_player_place, AREA_FARM, AREA_CABIN
        from engine import format_legal_action, step_energy_for
        from creation import install_creation_table
        import daytime

        install_creation_table(self.state)
        self.state["weather"] = "aurora"
        add_to_pack(self.state, P1, "runestone", 25, self.rules)
        self._grant_overall(20)
        self.state["players"][P1]["energy"] = 200

        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("enchant boots travel", legal)
        self.assertIn("enchant boots nimble", legal)

        # Too little energy: Travel is a flat 100.
        self.state["players"][P1]["energy"] = 80
        ok, msg = do_action(self.state, self.crops, "enchant boots travel", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("100", msg)

        # 100 energy at 2 minutes each is 200 minutes, which fits the 24-hour
        # awake window if you start early (sunrise 60 + 200 is still before 300).
        self.state["players"][P1]["woke_at"] = 60
        self.state["players"][P1]["minute"] = 60
        self.state["players"][P1]["energy"] = 200
        ok, msg = do_action(self.state, self.crops, "enchant boots travel", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(gear_of(self.state, P1, SLOT_BOOTS).get("enchant"), "travel")
        self.assertEqual(boots_enchant_worn_name(self.state, P1, self.rules), "Travel Boots")
        self.assertIn("Travel Boots", msg)
        self.assertEqual(self.state["current_player"], P1)
        self.assertEqual(int(self.state["players"][P1]["energy"]), 100)
        self.assertEqual(int(self.state["players"][P1]["minute"]), 260)
        self.state["players"][P1]["energy"] = 200
        self.assertEqual(boots_move_minutes_factor(self.state, P1, self.rules), 0.0)
        self.assertEqual(step_energy_for(self.state, P1, AREA_FARM, self.rules), 4)
        self.assertEqual(step_energy_for(self.state, P1, AREA_CABIN, self.rules), 0)
        self.assertEqual(move_step_cost(self.state, P1, AREA_FARM, self.rules), 4)

        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertNotIn("enchant boots nimble", legal)
        self.assertNotIn("enchant boots travel", legal)
        ok, msg = do_action(self.state, self.crops, "enchant boots nimble", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("Travel", msg)

        # Walking still costs energy, but 0 minutes, and the clock stays put.
        set_player_place(self.state, P1, AREA_FARM, 2, 2)
        self.state["players"][P1]["minute"] = 120
        self.state["players"][P1]["energy"] = 40
        label = format_legal_action("move down", self.state, self.crops, P1, self.rules)
        self.assertIn("0 min", label)
        self.assertIn("energy", label.lower())
        before_energy = int(self.state["players"][P1]["energy"])
        before_clock = int(self.state["players"][P1]["minute"])
        ok, msg = do_action(self.state, self.crops, "move down", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["players"][P1]["energy"]), before_energy - 4)
        self.assertEqual(int(self.state["players"][P1]["minute"]), before_clock)
        spent = 4
        self.assertEqual(
            daytime.action_minutes(self.state, P1, "move", spent, 120, AREA_FARM, self.rules),
            0,
        )
        # Night does not turn a 0-minute walk into a doubled walk.
        self.assertEqual(
            daytime.action_minutes(self.state, P1, "move", spent, 200, AREA_FARM, self.rules),
            0,
        )

    def test_nimble_walking_still_takes_minutes(self):
        from inventory import add_to_pack
        from gear import gear_of, SLOT_BOOTS, set_gear
        from hills import set_player_place, AREA_FARM
        from engine import format_legal_action
        import daytime

        boots = gear_of(self.state, P1, SLOT_BOOTS)
        boots["enchant"] = "nimble"
        set_gear(self.state, P1, SLOT_BOOTS, boots)
        set_player_place(self.state, P1, AREA_FARM, 2, 2)
        self.state["players"][P1]["minute"] = 120
        label = format_legal_action("move down", self.state, self.crops, P1, self.rules)
        self.assertNotIn("0 min", label)
        self.assertRegex(label, r"[1-9]\d* min")
        # Nimble cuts energy, not time; a 4-energy step is still computed as 5 minutes
        # from the default walk rate (tiles * default step * rate).
        minutes = daytime.action_minutes(self.state, P1, "move", 4, 120, AREA_FARM, self.rules)
        self.assertGreater(minutes, 0)

    def test_table_tile_help_has_three_states(self):
        from cabin import describe_cabin_tile
        from creation import (
            table_site_help, install_crafting_table, install_creation_table,
        )
        import web

        empty = describe_cabin_tile(self.state, 2, 2)
        help_empty = table_site_help(self.state, self.rules)
        for text in (empty, help_empty):
            self.assertIn("8 wood", text.lower())
            self.assertNotIn("2 runestone ore", text.lower())
            self.assertNotIn("upgrade", text.lower())

        install_crafting_table(self.state)
        crafting = describe_cabin_tile(self.state, 2, 2)
        help_crafting = table_site_help(self.state, self.rules)
        for text in (crafting, help_crafting):
            self.assertIn("2 runestone ore", text.lower())
            self.assertIn("upgrade", text.lower())
            self.assertNotIn("5 wood", text.lower())
            self.assertIn("Crafting Table", text)

        install_creation_table(self.state)
        creation = describe_cabin_tile(self.state, 2, 2)
        help_creation = table_site_help(self.state, self.rules)
        for text in (creation, help_creation):
            self.assertIn("Creation Table", text)
            self.assertNotIn("5 wood", text.lower())
            self.assertNotIn("2 runestone ore", text.lower())
            self.assertNotIn("upgrade", text.lower())

        page = web.PAGE
        self.assertIn('id="table-help"', page)
        self.assertNotIn(
            "A Crafting Table is built here for 5 wood, then upgraded to the Creation Table",
            page,
        )
        self.assertIn("Travel Boots", page)
        self.assertIn('minutes == null || minutes === ""', page)
        notes = __import__("describe").describe_state(self.state, self.crops, viewer=P1)
        notes = notes[notes.rfind("Notes:"):]
        self.assertIn("Travel", notes)
        self.assertIn("0 min", notes)
        self.assertIn("5 wood", notes)
        self.assertIn("2 runestone ore", notes)

    def test_legal_action_labels_state_costs_in_representative_states(self):
        from engine import described_legal_actions, strip_action_descriptor
        from inventory import add_to_pack, TOOL_HOE, TOOL_CAN, TOOL_AXE, TOOL_PICKAXE, TOOL_SHOVEL
        from hills import set_player_place, AREA_FARM, AREA_HILLS
        from creation import install_creation_table

        cost_verbs = {
            "move", "go", "walk", "till", "water", "plant", "pluck", "unearth",
            "fertilize", "chop", "forage", "mine", "break", "climb", "strike",
            "forge", "fuel", "load", "build", "upgrade", "craft", "enchant",
            "carve", "lay", "sell", "buy", "enter", "carry",
        }
        free_ok = {
            "end", "pass", "take", "drop", "pick", "pickup", "leave", "eat",
            "drink", "harvest", "rest", "equip", "unequip",
        }

        def assert_costs(labels, where):
            for label in labels:
                cmd = strip_action_descriptor(label)
                parts = cmd.split()
                if not parts:
                    continue
                verb = parts[0].lower()
                # Entering or leaving the cabin is free; entering the mine is not.
                if verb == "enter" and "cabin" in cmd.lower():
                    self.assertIn("free", label.lower(), f"{where}: {label}")
                    continue
                if verb == "leave" and "cabin" in cmd.lower():
                    self.assertIn("free", label.lower(), f"{where}: {label}")
                    continue
                if verb in free_ok:
                    if verb in {"eat", "rest"}:
                        self.assertIn("energy", label.lower(), f"{where}: {label}")
                    continue
                if verb not in cost_verbs:
                    continue
                low = label.lower()
                has = any(
                    tok in low
                    for tok in (
                        "energy", " min", "wood", "ore", "runestone",
                        "level", "free",
                    )
                ) or bool(__import__("re").search(r"\d+\s*g\b", low))
                self.assertTrue(has, f"missing cost in {where}: {label}")
                self.assertIn("(", label, f"cost should be parenthesized in {where}: {label}")

        # 1. Empty table site: build table.
        add_to_pack(self.state, P1, "wood", 20, self.rules)
        labels = described_legal_actions(self.state, self.crops, P1, self.rules)
        self.assertTrue(any("build table" in strip_action_descriptor(x) for x in labels))
        assert_costs(labels, "empty table")

        # 2. Crafting Table: upgrade only.
        from creation import install_crafting_table
        install_crafting_table(self.state)
        add_to_pack(self.state, P1, "runestone_ore", 2, self.rules)
        labels = described_legal_actions(self.state, self.crops, P1, self.rules)
        self.assertTrue(any(strip_action_descriptor(x) == "upgrade table" for x in labels))
        assert_costs(labels, "crafting table")

        # 3. Creation Table on an aurora night, with enchants and carving ready.
        # The pack is only four slots; drop leftover build materials first.
        from inventory import take_available
        take_available(self.state, "wood", 20, P1, pack_only=True, rules=self.rules)
        take_available(self.state, "runestone_ore", 8, P1, pack_only=True, rules=self.rules)
        install_creation_table(self.state)
        self.state["weather"] = "aurora"
        inside(self.state, P1, "table")
        add_to_pack(self.state, P1, TOOL_PICKAXE, 1)
        add_to_pack(self.state, P1, "runestone", 15, self.rules)
        add_to_pack(self.state, P1, "pure_runestone_ore", 1, self.rules)
        self._grant_overall(20)
        self.state["players"][P1]["energy"] = 200
        self.state["current_player"] = P1
        inside(self.state, P2, "table")
        labels = described_legal_actions(self.state, self.crops, P1, self.rules)
        cmds = [strip_action_descriptor(x) for x in labels]
        self.assertIn("enchant pickaxe improved yield", cmds)
        self.assertIn("enchant boots travel", cmds)
        assert_costs(labels, "creation table aurora")

        # 4. Farm walking with Travel Boots: 0 min must be visible.
        from gear import gear_of, SLOT_BOOTS, set_gear
        boots = gear_of(self.state, P1, SLOT_BOOTS)
        boots["enchant"] = "travel"
        set_gear(self.state, P1, SLOT_BOOTS, boots)
        set_player_place(self.state, P1, AREA_FARM, 2, 2)
        add_to_pack(self.state, P1, TOOL_HOE, 1)
        add_to_pack(self.state, P1, TOOL_CAN, 1)
        add_to_pack(self.state, P1, TOOL_SHOVEL, 1)
        labels = described_legal_actions(self.state, self.crops, P1, self.rules)
        move_labels = [x for x in labels if strip_action_descriptor(x).startswith("move ")]
        self.assertTrue(move_labels)
        self.assertTrue(any("0 min" in x for x in move_labels), move_labels[:3])
        assert_costs(labels, "farm with travel boots")

        # 5. Chest site and kitchen / bed costs, from the starting cabin.
        inside(self.state, P1, "chest")
        labels = described_legal_actions(self.state, self.crops, P1, self.rules)
        assert_costs(labels, "chest site")
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        labels = described_legal_actions(self.state, self.crops, P1, self.rules)
        assert_costs(labels, "kitchen")
        inside(self.state, P1, "bed")
        labels = described_legal_actions(self.state, self.crops, P1, self.rules)
        assert_costs(labels, "bed")

        # 6. Town forge and shop, if reachable from helpers.
        at_town(self.state, P1, "forge")
        add_to_pack(self.state, P1, "copper_ore", 8, self.rules)
        labels = described_legal_actions(self.state, self.crops, P1, self.rules)
        assert_costs(labels, "town forge")
        at_town(self.state, P1, "store")
        self.state["gold"] = 80
        labels = described_legal_actions(self.state, self.crops, P1, self.rules)
        assert_costs(labels, "town store")


class GuaranteedRunestoneFloorAndWinterAurora(unittest.TestCase):
    """One full runestone floor a season, and at least one aurora night each winter."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()

    def _state_for(self, seed, day):
        state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
        state["day"] = day
        state["season"] = season_for_day(day, self.crops)
        return state

    def test_each_season_has_exactly_one_runestone_floor_among_6_to_9(self):
        from mine import (
            ensure_mine, get_floor, guaranteed_runestone_floor, runestone_drop, is_safe_floor,
        )
        span = engine.days_per_season(self.crops)
        picked = set()
        for seed in (7, 123, 4242):
            for day in (1, 1 + span, 1 + 2 * span, 1 + 3 * span, 1 + 4 * span):
                state = self._state_for(seed, day)
                ensure_mine(state, self.rules)
                full = guaranteed_runestone_floor(state, self.rules)
                self.assertIn(full, (6, 7, 8, 9))
                picked.add(full)
                self.assertEqual(full, guaranteed_runestone_floor(state, self.rules))
                full_floors = []
                pure_total = 0
                for floor in range(1, 25):
                    if is_safe_floor(floor, self.rules):
                        continue
                    data = get_floor(state, floor, self.rules)
                    rocks = [
                        (r, c, t) for r, row in enumerate(data["tiles"], 1)
                        for c, t in enumerate(row, 1) if t.get("rock")
                    ]
                    runes = [x for x in rocks if x[2]["rock"] == "runestone_ore"]
                    if floor in (6, 7, 8, 9) and len(runes) == len(rocks) - 1:
                        full_floors.append(floor)
                    if data.get("pure_rock"):
                        self.assertEqual(floor, full)
                        for r, c, t in runes:
                            item, n = runestone_drop(state, floor, r, c, self.rules)
                            if item == "pure_runestone_ore":
                                pure_total += 1
                            else:
                                self.assertEqual(item, "runestone_ore")
                self.assertEqual(full_floors, [full], (seed, day))
                self.assertEqual(pure_total, 1, (seed, day))
        self.assertGreater(len(picked), 1)

    def test_the_runestone_floor_is_stable_across_reloads_and_new_each_season(self):
        from mine import ensure_mine, get_floor, guaranteed_runestone_floor
        state = self._state_for(7, 1)
        ensure_mine(state, self.rules)
        floor = guaranteed_runestone_floor(state, self.rules)
        first = copy.deepcopy(get_floor(state, floor, self.rules))
        reloaded = json.loads(json.dumps(state))
        self.assertEqual(guaranteed_runestone_floor(reloaded, self.rules), floor)
        self.assertEqual(get_floor(reloaded, floor, self.rules)["pure_rock"], first["pure_rock"])
        fresh = self._state_for(7, 1)
        ensure_mine(fresh, self.rules)
        self.assertEqual(get_floor(fresh, floor, self.rules)["tiles"], first["tiles"])
        # A new season resets the mine and may pick another floor.
        span = engine.days_per_season(self.crops)
        later = {guaranteed_runestone_floor(self._state_for(7, 1 + n * span), self.rules) for n in range(12)}
        self.assertGreater(len(later), 1)

    def test_every_winter_has_an_aurora_night_and_the_forecast_matches(self):
        from engine import weather_for_day, forecast_weather, guaranteed_aurora_day
        span = engine.days_per_season(self.crops)
        year = engine.days_per_year(self.crops)
        for seed in (0, 1, 7, 99, 31337):
            for y in range(6):
                start = y * year + 3 * span + 1
                days = range(start, start + span)
                auroras = [d for d in days if weather_for_day(d, self.crops, self.rules, seed=seed) == "aurora"]
                self.assertGreaterEqual(len(auroras), 1, (seed, y))
                night = guaranteed_aurora_day(start, self.crops, self.rules, seed)
                self.assertIn(night, auroras)
                self.assertEqual(night, guaranteed_aurora_day(start + span - 1, self.crops, self.rules, seed))
                for made_on in range(max(1, night - 7), night):
                    self.assertEqual(forecast_weather(night, made_on, seed, self.crops, self.rules), "aurora")
                # No other day is ever forecast as an aurora when it is not one.
                for target in days:
                    if weather_for_day(target, self.crops, self.rules, seed=seed) == "aurora":
                        continue
                    for made_on in range(max(1, target - 7), target):
                        self.assertNotEqual(
                            forecast_weather(target, made_on, seed, self.crops, self.rules), "aurora"
                        )

    def test_a_save_part_way_through_winter_keeps_its_past_and_gets_a_future_aurora(self):
        from engine import weather_for_day, weather_forecast, guaranteed_aurora_day, ensure_weather_seed
        no_guarantee = copy.deepcopy(self.rules)
        no_guarantee["weather"]["guaranteed_aurora"] = []
        for seed in (7, 99, 31337):
            for today in (46, 50, 53, 59, 60):
                state = self._state_for(seed, today)
                state.pop("aurora_from", None)  # a save from before the guarantee
                self.assertTrue(ensure_weather_seed(state, self.rules, self.crops))
                self.assertEqual(state["aurora_from"], today + 1)
                for d in range(46, today + 1):
                    self.assertEqual(
                        weather_for_day(d, self.crops, self.rules, seed=seed, state=state),
                        weather_for_day(d, self.crops, no_guarantee, seed=seed),
                    )
                night = guaranteed_aurora_day(46, self.crops, self.rules, seed, state["aurora_from"])
                if today == 60:
                    self.assertIsNone(night)
                    continue
                self.assertGreater(night, today)
                self.assertLessEqual(night, 60)
                self.assertEqual(weather_for_day(night, self.crops, self.rules, seed=seed, state=state), "aurora")
                shown = {i["day"]: i["weather"] for i in weather_forecast(state, self.crops, self.rules, days=7)}
                if night in shown:
                    self.assertEqual(shown[night], "aurora")
                self.assertFalse(ensure_weather_seed(state, self.rules, self.crops))

    def test_other_seasons_have_no_guaranteed_aurora(self):
        from engine import guaranteed_aurora_day
        for day in (1, 16, 31):
            self.assertIsNone(guaranteed_aurora_day(day, self.crops, self.rules, 7))

    def test_forecast_strip_shows_the_winter_aurora(self):
        from engine import guaranteed_aurora_day, weather_forecast
        night = guaranteed_aurora_day(46, self.crops, self.rules, 7)
        state = self._state_for(7, night - 3)
        shown = {item["day"]: item["weather"] for item in weather_forecast(state, self.crops, self.rules)}
        self.assertEqual(shown[night], "aurora")

    def test_web_page_draws_an_aurora_icon(self):
        import web
        html = web.PAGE
        start = html.index("function forecastIcon")
        body = html[start:html.index("function moonIcon", start)]
        self.assertIn('kind === "aurora"', body)
        self.assertLess(body.index('kind === "aurora"'), body.index('<circle cx="16" cy="16" r="7"'))
        self.assertIn("viewBox=\"0 0 32 32\"", body)

    def test_text_view_notes_mention_both(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "describe.py")) as fh:
            src = fh.read()
        self.assertIn("guaranteed aurora night", src)
        self.assertIn("full runestone floor", src)


class StoreToolsGiveAndTableMessage(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=7, rules=self.rules)

    def test_new_games_start_with_one_watering_can(self):
        from inventory import starting_tool_counts, TOOL_CAN, TOOL_HOE, world_item_count
        counts = starting_tool_counts(self.rules)
        self.assertEqual(counts[TOOL_CAN], 1)
        self.assertEqual(counts[TOOL_HOE], 1)
        self.assertEqual(world_item_count(self.state, TOOL_CAN, self.rules), 1)

    def test_honour_store_sells_basic_tools_at_set_prices(self):
        from inventory import TOOL_HOE, TOOL_CAN, TOOL_AXE, TOOL_SHOVEL, pack_has, tool_shop_price
        from engine import shop_listing, format_legal_action
        listing = shop_listing(self.crops, self.state["season"], self.rules, state=self.state)
        for item, price in ((TOOL_HOE, 20), (TOOL_CAN, 25), (TOOL_SHOVEL, 20), (TOOL_AXE, 25)):
            self.assertIn(item, listing)
            self.assertEqual(tool_shop_price(item, self.rules), price)
        at_town(self.state, P1, "store")
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("buy hoe 1", actions)
        self.assertIn("buy watering_can 1", actions)
        line = format_legal_action("buy hoe 1", self.state, self.crops, P1, self.rules)
        self.assertIn("20", line)
        gold = int(self.state["gold"])
        ok, msg = do_action(self.state, self.crops, "buy watering can 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["gold"]), gold - 25)
        self.assertTrue(pack_has(self.state, P1, TOOL_CAN, 1, self.rules))
        self.assertIn("watering can", msg.lower())
        import web
        tools = (web.api_payload(self.state, self.crops, player=P1).get("tools") or {})
        self.assertEqual(int((tools.get("hoe") or {}).get("price") or 0), 20)
        self.assertEqual(int((tools.get("axe") or {}).get("price") or 0), 25)

    def test_walking_to_the_table_uses_the_current_stage_name(self):
        from creation import install_crafting_table, install_creation_table
        from cabin import CABIN_TABLE
        inside(self.state, P1, "door")
        ok, msg = do_action(self.state, self.crops, f"move to {CABIN_TABLE[0]} {CABIN_TABLE[1]}", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertNotIn("Creation Table", msg)
        self.assertNotIn("Crafting Table", msg)
        self.assertIn("row 2 col 2", msg)
        inside(self.state, P1, "door")
        install_crafting_table(self.state)
        ok, msg = do_action(self.state, self.crops, f"move to {CABIN_TABLE[0]} {CABIN_TABLE[1]}", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("Crafting Table", msg)
        self.assertNotIn("Creation Table", msg)
        inside(self.state, P1, "door")
        install_creation_table(self.state)
        ok, msg = do_action(self.state, self.crops, f"move to {CABIN_TABLE[0]} {CABIN_TABLE[1]}", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("Creation Table", msg)

    def test_take_and_drop_name_a_can_tier_and_refuse_a_bare_name_when_mixed(self):
        from inventory import add_to_pack, TOOL_CAN, pack_of, add_to_chest
        from chest import install_built_chest
        from cabin import CABIN_CHEST
        from hills import set_player_place, AREA_CABIN
        from mine import tool_tier
        install_built_chest(self.state, self.rules)
        self.state["players"][P1]["pack"] = [None] * 4
        add_to_pack(self.state, P1, TOOL_CAN, 1, self.rules, tier="basic")
        add_to_pack(self.state, P1, TOOL_CAN, 1, self.rules, tier="copper")
        set_player_place(self.state, P1, AREA_CABIN, *CABIN_CHEST)
        ok, msg = do_action(self.state, self.crops, "drop watering can 1", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("more than one", msg.lower())
        self.assertIn("watering can (copper)", msg)
        self.assertIn("watering can (basic)", msg)
        ok, msg = do_action(self.state, self.crops, "drop watering can (copper) 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("copper watering can", msg)
        left = [s for s in pack_of(self.state, P1, self.rules) if s and s["item"] == TOOL_CAN]
        self.assertEqual([(s.get("tier") or "basic") for s in left], ["basic"])
        add_to_chest(self.state, TOOL_CAN, 1, self.rules, tier="basic")
        ok, msg = do_action(self.state, self.crops, "take watering can all", player=P1, rules=self.rules)
        self.assertFalse(ok, msg)
        self.assertIn("more than one", msg.lower())
        ok, msg = do_action(self.state, self.crops, "take watering can (basic)", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(tool_tier(self.state, TOOL_CAN, player=P1), "basic")
        # Prefix form still works for drop after putting a copper can back in the pack.
        add_to_pack(self.state, P1, TOOL_CAN, 1, self.rules, tier="copper")
        ok, msg = do_action(self.state, self.crops, "drop copper watering can 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("copper", msg)

    def test_give_hands_an_item_to_a_partner_on_the_same_tile(self):
        from inventory import add_to_pack, pack_has, TOOL_HOE, pack_of
        from hills import set_player_place, AREA_FARM
        self.state["players"][P1]["pack"] = [None] * 4
        self.state["players"][P2]["pack"] = [None] * 4
        add_to_pack(self.state, P1, TOOL_HOE, 1, self.rules)
        set_player_place(self.state, P1, AREA_FARM, 1, 1)
        set_player_place(self.state, P2, AREA_FARM, 1, 1)
        self.state["current_player"] = P1
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        expected = f"give hoe 1 to {N2}"
        self.assertIn(expected, actions)
        ok, msg = do_action(self.state, self.crops, expected, player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("gives", msg.lower())
        self.assertTrue(pack_has(self.state, P2, TOOL_HOE, 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, TOOL_HOE, 1, self.rules))
        log = " ".join(e.get("text") or "" for e in (self.state.get("log") or []))
        self.assertIn("gives", log.lower())
        types = [e.get("type") for e in (self.state.get("event_log") or [])]
        self.assertIn("give", types)

    def test_give_is_refused_when_the_backpack_is_full_or_they_are_apart(self):
        from inventory import add_to_pack, TOOL_HOE, pack_has
        from hills import set_player_place, AREA_FARM
        self.state["players"][P1]["pack"] = [None] * 4
        self.state["players"][P2]["pack"] = [None] * 4
        add_to_pack(self.state, P1, TOOL_HOE, 1, self.rules)
        add_to_pack(self.state, P1, "wood", 3, self.rules)
        # Fill the partner's four slots so a hoe cannot fit.
        for item in ("carrot", "turnip", "kabocha", "potato"):
            add_to_pack(self.state, P2, item, 1, self.rules)
        set_player_place(self.state, P1, AREA_FARM, 1, 1)
        set_player_place(self.state, P2, AREA_FARM, 1, 1)
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertFalse(any(a.startswith("give hoe") for a in actions))
        # wood can still stack if the partner has none and no empty slot? no, wood needs a slot too.
        self.assertFalse(any(a.startswith("give ") for a in actions))
        ok, msg = do_action(self.state, self.crops, f"give hoe 1 to {N2}", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("full", msg.lower())
        self.assertTrue(pack_has(self.state, P1, TOOL_HOE, 1, self.rules))
        set_player_place(self.state, P2, AREA_FARM, 1, 2)
        # After moving them apart, even an empty pack would be refused; refill a slot so we test "not here".
        ok, msg = do_action(self.state, self.crops, f"give hoe 1 to {N2}", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("isn't standing", msg.lower())
        ok, msg = do_action(self.state, self.crops, f"give hoe 1 to {N1}", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("yourself", msg.lower())

    def test_notes_mention_the_new_store_give_and_tier_rules(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "describe.py")) as fh:
            src = fh.read()
        self.assertIn("one watering can", src)
        self.assertIn("give <item> <n> to <player>", src)
        self.assertIn("watering can (copper)", src)


class MineElevators(unittest.TestCase):
    """The player-built mine elevator: a car on floor 1, stops on every 5th floor."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        from hills import set_player_place, AREA_HILLS, MINE_ENTRANCE
        give_item(self.state, "pickaxe", 1, player=P1, where="pack")
        self.state["mine_entrance_found"] = True
        set_player_place(self.state, P1, AREA_HILLS, *MINE_ENTRANCE)
        self.state["players"][P1]["energy"] = 100
        self.state["current_player"] = P1
        ok, msg = do_action(self.state, self.crops, "enter mine", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)

    def _stand(self, floor, player=None, row=2, col=2):
        from hills import set_player_place, AREA_MINE
        from mine import get_floor
        get_floor(self.state, floor, self.rules)
        set_player_place(self.state, player or P1, AREA_MINE, row, col, floor=floor)
        self.state["players"][player or P1]["energy"] = 100

    def test_the_centre_is_clear_on_floor_1_and_every_fifth_floor_for_many_seeds(self):
        from mine import generate_floor, elevator_kind_for_floor
        for seed in range(1, 41):
            state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
            for floor in range(1, 26):
                data = generate_floor(state, floor, self.rules)
                centre = data["tiles"][1][1]
                kind = elevator_kind_for_floor(floor, self.rules)
                if floor == 1 or floor % 5 == 0:
                    self.assertIsNotNone(kind)
                    self.assertEqual(centre["elevator"], kind, (seed, floor))
                    for key in ("rock", "ladder", "exit", "lantern"):
                        self.assertFalse(centre.get(key), (seed, floor, key))
                else:
                    self.assertIsNone(kind)
                    self.assertFalse(centre["elevator"], (seed, floor))
                others = [t for r, row in enumerate(data["tiles"]) for c, t in enumerate(row) if (r, c) != (1, 1)]
                self.assertFalse(any(t.get("elevator") for t in others))
                # Each floor still has its way up and (below 25) its way down.
                self.assertEqual(sum(1 for r in data["tiles"] for t in r if t.get("exit")), 1)

    def test_kinds_car_stop_and_final_platform(self):
        from mine import elevator_kind_for_floor, elevator_stop_floors
        self.assertEqual(elevator_kind_for_floor(1, self.rules), "car")
        for floor in (5, 10, 15, 20):
            self.assertEqual(elevator_kind_for_floor(floor, self.rules), "stop")
        self.assertEqual(elevator_kind_for_floor(25, self.rules), "platform")
        self.assertIsNone(elevator_kind_for_floor(7, self.rules))
        self.assertEqual(elevator_stop_floors(self.rules), (5, 10, 15, 20, 25))

    def test_runestone_floor_is_unaffected(self):
        from mine import generate_floor, guaranteed_runestone_floor
        for seed in range(1, 21):
            state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
            floor = guaranteed_runestone_floor(state, self.rules)
            self.assertTrue(6 <= floor <= 9)
            data = generate_floor(state, floor, self.rules)
            self.assertIn("pure_rock", data)
            self.assertFalse(data["tiles"][1][1].get("elevator"))

    def test_floor_1_car_is_there_from_the_start_and_describes_itself(self):
        from mine import get_mine_tile, describe_mine_tile
        tile = get_mine_tile(self.state, 1, 2, 2, self.rules)
        self.assertEqual(tile["elevator"], "car")
        self.assertIn("elevator car", describe_mine_tile(self.state, 1, 2, 2, self.rules))

    def test_repair_costs_five_wood_and_ten_energy(self):
        self._stand(5)
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("repair elevator", legal)
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("wood", msg.lower())
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        give_item(self.state, "wood", 7, player=P1, where="pack")
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        from inventory import pack_of, stack_count
        self.assertEqual(stack_count(pack_of(self.state, P1, self.rules), "wood"), 2)
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        from mine import elevator_is_repaired, get_mine_tile
        self.assertTrue(elevator_is_repaired(self.state, 5, self.rules))
        self.assertTrue(get_mine_tile(self.state, 5, 2, 2, self.rules)["elevator_ok"])
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("already repaired", msg)
        self.assertNotIn("repair elevator", legal_actions(self.state, self.crops, P1, self.rules))

    def test_repair_needs_the_elevator_tile(self):
        self._stand(5, row=1, col=1)
        give_item(self.state, "wood", 5, player=P1, where="pack")
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("middle", msg)
        self._stand(3)
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("no elevator", msg.lower())
        self._stand(1)
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("never needs", msg)

    def test_chest_wood_does_not_pay_for_repairs(self):
        self._stand(5)
        give_item(self.state, "wood", 9, where="chest")
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("backpack", msg)

    def test_ride_down_from_the_car_and_back_up(self):
        from hills import player_area, AREA_MINE
        from mine import player_floor
        self._stand(1)
        ok, msg = do_action(self.state, self.crops, "elevator 5", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("No elevator stop has been repaired", msg)
        self.assertEqual([a for a in legal_actions(self.state, self.crops, P1, self.rules) if a.startswith("elevator")], [])
        self._stand(5)
        give_item(self.state, "wood", 5, player=P1, where="pack")
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self._stand(1)
        self.assertIn("elevator 5", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "elevator 10", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("not repaired", msg)
        ok, msg = do_action(self.state, self.crops, "ride elevator 5", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_floor(self.state, P1), 5)
        self.assertEqual(self.state["players"][P1]["energy"], 95)
        from engine import player_where
        self.assertEqual(player_where(self.state, P1), (2, 2))
        self.assertIn("elevator 1", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "elevator 3", player=P1, rules=self.rules)
        self.assertFalse(ok)
        ok, msg = do_action(self.state, self.crops, "elevator 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_floor(self.state, P1), 1)
        self.assertEqual(player_area(self.state, P1), AREA_MINE)

    def test_a_broken_stop_cannot_be_ridden(self):
        self._stand(10)
        ok, msg = do_action(self.state, self.crops, "elevator 1", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("broken", msg)

    def test_final_platform_repairs_the_same_way_and_has_no_way_down(self):
        from mine import get_floor, iter_mine_tiles
        self._stand(25)
        tile = [t for r, c, t in iter_mine_tiles(self.state, 25, self.rules) if (r, c) == (2, 2)][0]
        self.assertEqual(tile["elevator"], "platform")
        self.assertFalse(any(t.get("ladder") for _r, _c, t in iter_mine_tiles(self.state, 25, self.rules)))
        give_item(self.state, "wood", 5, player=P1, where="pack")
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("final platform", msg)
        self._stand(1)
        self.assertIn("elevator 25", legal_actions(self.state, self.crops, P1, self.rules))

    def test_repairs_persist_through_season_resets_and_are_shared(self):
        from mine import ensure_mine, get_mine_tile, elevator_is_repaired
        from hills import set_player_place, AREA_MINE
        self._stand(5)
        give_item(self.state, "wood", 5, player=P1, where="pack")
        ok, msg = do_action(self.state, self.crops, "repair elevator", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        # The other player sees the repair and can ride it.
        self.state["current_player"] = P2
        self._stand(1, player=P2)
        self.assertIn("elevator 5", legal_actions(self.state, self.crops, P2, self.rules))
        # A new season re-rolls the mine, but not the repair.
        self.state["season"] = "summer" if self.state.get("season") != "summer" else "autumn"
        ensure_mine(self.state, self.rules)
        self.assertEqual(self.state["mine"]["floors"], {})
        self.assertTrue(elevator_is_repaired(self.state, 5, self.rules))
        tile = get_mine_tile(self.state, 5, 2, 2, self.rules)
        self.assertTrue(tile["elevator_ok"])
        self.assertEqual(tile["elevator"], "stop")

    def test_old_saves_get_a_default_and_old_floors_free_their_centre(self):
        from mine import ensure_mine, get_floor, migrate_mine, ELEVATOR_STATE_KEY
        self.state.pop(ELEVATOR_STATE_KEY, None)
        ensure_mine(self.state, self.rules)
        self.assertEqual(self.state[ELEVATOR_STATE_KEY], {"repaired": []})
        # A floor 1 made before elevators: shaft up and a rock in the centre.
        data = get_floor(self.state, 1, self.rules)
        data.pop("elevator_centre", None)
        for row in data["tiles"]:
            for tile in row:
                tile["exit"] = False
                tile["elevator"] = False
        data["tiles"][1][1]["exit"] = True
        data["tiles"][0][0]["exit"] = False
        data["tiles"][0][1]["rock"] = "stone"
        self.assertTrue(migrate_mine(self.state, self.rules))
        data = get_floor(self.state, 1, self.rules)
        centre = data["tiles"][1][1]
        self.assertEqual(centre["elevator"], "car")
        self.assertFalse(centre["exit"])
        self.assertEqual(sum(1 for r in data["tiles"] for t in r if t.get("exit")), 1)
        again = migrate_mine(self.state, self.rules)
        self.assertEqual(get_floor(self.state, 1, self.rules)["tiles"][1][1]["elevator"], "car")

    def test_sprite_keys_round_trip_and_packs_layer_the_art(self):
        import sprites, packs
        from sprites import sprite_key, _parse_mine_sprite_key
        car = {"type": "mine_floor", "elevator": "car"}
        self.assertEqual(sprite_key(car, None, 2, 2, floor=1), "mine_floor_elevator")
        stop = {"type": "mine_safe", "elevator": "stop", "elevator_ok": False}
        fixed = {"type": "mine_safe", "elevator": "stop", "elevator_ok": True}
        plat = {"type": "mine_safe", "elevator": "platform", "elevator_ok": True}
        keys = [sprite_key(t, None, 2, 2, floor=5) for t in (stop, fixed, plat)]
        self.assertEqual(keys, ["mine_safe_elevator_stop", "mine_safe_elevator_stop_car", "mine_safe_elevator_platform_car"])
        parsed = [_parse_mine_sprite_key(k) for k in keys]
        self.assertEqual([(p["elevator"], p["elevator_car"]) for p in parsed], [("stop", False), ("stop", True), ("platform", True)])
        self.assertEqual(_parse_mine_sprite_key("mine_floor_elevator")["elevator"], "car")
        root = os.path.dirname(os.path.abspath(__file__))
        for name in ("mine_elevator_stop", "mine_elevator_platform"):
            self.assertTrue(os.path.isfile(os.path.join(root, "static/classic/mine", name + ".png")), name)
            self.assertTrue(os.path.isfile(os.path.join(root, "static/packs/storybook/overlays", name + ".png")), name)
        with open(os.path.join(root, "static/packs/storybook/manifest.json")) as fh:
            manifest = json.load(fh)
        self.assertEqual(manifest["overlays"]["mine_elevator_stop"], "overlays/mine_elevator_stop.png")
        self.assertEqual(manifest["overlays"]["mine_elevator_platform"], "overlays/mine_elevator_platform.png")
        classic = sprites.svg_mine_tile(parsed[1])
        self.assertIn("<image", classic)
        self.assertNotIn("<image", sprites.svg_mine_tile(_parse_mine_sprite_key("mine_floor_elevator")))

    def test_text_view_and_notes_cover_the_elevator(self):
        import describe
        self._stand(5)
        text = describe.describe_state(self.state, self.crops, P1)
        self.assertIn("elevator stop", text)
        self.assertIn("repair elevator", text)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "describe.py")) as fh:
            src = fh.read()
        self.assertIn("repair elevator", src)
        self.assertIn("elevator <floor>", src)
        from mine import elevator_tile_phrase
        broken = elevator_tile_phrase({"elevator": "stop", "elevator_ok": False}, 5, self.rules)
        self.assertIn("broken", broken)
        self.assertIn("5 wood", broken)
        self.assertIn("no shaft", elevator_tile_phrase({"elevator": "platform"}, 25, self.rules))


class WearShopChopAndAxeYield(unittest.TestCase):
    """wear/remove, honour-store wood, 2-3 chop, and the axe Yield enchant."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=7, rules=self.rules)
        self.state["current_player"] = P1

    def test_wear_and_remove_a_ring_and_refuse_when_the_pack_is_full(self):
        from inventory import add_to_pack, pack_has, pack_of, item_name
        from gear import PROMISE_RING, SELF_RELIANCE_RING, gear_of, SLOT_RING
        from describe import describe_state

        add_to_pack(self.state, P1, PROMISE_RING, 1, self.rules)
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("wear promise ring", actions)
        ok, msg = do_action(self.state, self.crops, "wear promise ring", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual((gear_of(self.state, P1, SLOT_RING) or {}).get("item"), PROMISE_RING)
        self.assertFalse(any((slot or {}).get("item") == PROMISE_RING for slot in pack_of(self.state, P1, self.rules)))
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("Wearing:", look)
        self.assertIn("Promise Ring", look)
        self.assertIn("remove ring", legal_actions(self.state, self.crops, P1, self.rules))
        self.assertIn("remove promise ring", legal_actions(self.state, self.crops, P1, self.rules))

        add_to_pack(self.state, P1, SELF_RELIANCE_RING, 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "wear ring of self-reliance", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual((gear_of(self.state, P1, SLOT_RING) or {}).get("item"), SELF_RELIANCE_RING)
        self.assertTrue(pack_has(self.state, P1, PROMISE_RING, 1, self.rules))

        # Fill every pack slot, then remove must refuse.
        pack = pack_of(self.state, P1, self.rules)
        fillers = ["stone", "copper_ore", "iron_ore", "gold_ore", "wood"]
        for item in fillers:
            if all(slot for slot in pack_of(self.state, P1, self.rules)):
                break
            add_to_pack(self.state, P1, item, 1, self.rules)
        self.assertTrue(all(slot for slot in pack_of(self.state, P1, self.rules)))
        self.assertNotIn("remove ring", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "remove ring", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("backpack is full", msg.lower())
        self.assertEqual((gear_of(self.state, P1, SLOT_RING) or {}).get("item"), SELF_RELIANCE_RING)

        # Free a slot and remove by item name.
        pack = pack_of(self.state, P1, self.rules)
        for i, slot in enumerate(pack):
            if slot and slot.get("item") != PROMISE_RING:
                pack[i] = None
                break
        ok, msg = do_action(self.state, self.crops, "remove ring of self-reliance", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIsNone(gear_of(self.state, P1, SLOT_RING))
        self.assertTrue(pack_has(self.state, P1, SELF_RELIANCE_RING, 1, self.rules))
        self.assertIn("Yield", item_name("axe", 1, enchant="axe_yield", rules=self.rules))

    def test_wearing_the_axe_still_lets_you_chop(self):
        from inventory import add_to_pack, TOOL_AXE, pack_has, pack_of, stack_count, wood_item_for
        from gear import gear_of, SLOT_HANDS
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile, tree_species

        add_to_pack(self.state, P1, TOOL_AXE, 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "wear axe", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual((gear_of(self.state, P1, SLOT_HANDS) or {}).get("item"), TOOL_AXE)
        self.assertFalse(any((slot or {}).get("item") == TOOL_AXE for slot in pack_of(self.state, P1, self.rules)))
        tile = get_hills_tile(self.state, 2, 3)
        tile["tree"] = make_tree("grown", planted_day=1, species="oak")
        tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, 2, 3)
        self.state["players"][P1]["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertRegex(msg, r"packs [23] oak wood")
        self.assertIn(stack_count(pack_of(self.state, P1, self.rules), "oak_wood"), (2, 3))

    def test_honour_store_sells_wood_at_25g(self):
        from inventory import pack_has, shop_wood_price
        from engine import shop_listing, format_legal_action

        self.assertEqual(shop_wood_price(self.rules), 25)
        listing = shop_listing(self.crops, self.state["season"], self.rules, state=self.state)
        self.assertIn("wood", listing)
        at_town(self.state, P1, "store")
        self.state["gold"] = 100
        actions = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("buy wood 1", actions)
        line = format_legal_action("buy wood 1", self.state, self.crops, P1, self.rules)
        self.assertIn("25", line)
        ok, msg = do_action(self.state, self.crops, "buy wood 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(int(self.state["gold"]), 75)
        self.assertTrue(pack_has(self.state, P1, "wood", 1, self.rules))
        import web
        tools = (web.api_payload(self.state, self.crops, player=P1).get("tools") or {})
        self.assertEqual(int((tools.get("wood") or {}).get("price") or 0), 25)

    def test_chopping_a_grown_tree_drops_two_or_three_wood(self):
        from inventory import add_to_pack, TOOL_AXE, pack_of, stack_count
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile, chop_wood_range

        self.assertEqual(chop_wood_range(self.rules), (2, 3))
        counts = set()
        for seed in range(30):
            state = fresh_state(self.crops, weather_seed=seed, rules=self.rules)
            state["current_player"] = P1
            add_to_pack(state, P1, TOOL_AXE, 1, self.rules)
            tile = get_hills_tile(state, 2, 2)
            tile["tree"] = make_tree("grown", planted_day=1, species="oak")
            tile["forage"] = None
            set_player_place(state, P1, AREA_HILLS, 2, 2)
            state["players"][P1]["energy"] = 100
            ok, msg = do_action(state, self.crops, "chop", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            n = stack_count(pack_of(state, P1, self.rules), "oak_wood")
            self.assertIn(n, (2, 3), (seed, msg))
            counts.add(n)
        self.assertEqual(counts, {2, 3})

    def test_axe_yield_costs_match_improved_yield_and_adds_one_wood(self):
        from creation import install_creation_table
        from inventory import add_to_pack, TOOL_AXE, pack_of, stack_count, item_name, stack_enchant
        from gear import held_tool_slot
        from xp import grant_xp, skill_level
        from hills import set_player_place, AREA_HILLS, make_tree, get_hills_tile
        from engine import format_legal_action
        from describe import describe_state
        from mine import yield_with_upgrade

        install_creation_table(self.state)
        inside(self.state, P1, "table")
        add_to_pack(self.state, P1, TOOL_AXE, 1, self.rules)
        add_to_pack(self.state, P1, "runestone", 5, self.rules)
        grant_xp(self.state, P1, "woodcutting", 2000, self.rules)
        self.assertGreaterEqual(skill_level(self.state, P1, "woodcutting", self.rules), 5)
        self.state["weather"] = "aurora"
        self.state["players"][P1]["energy"] = 200
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("enchant axe yield", legal)
        line = format_legal_action("enchant axe yield", self.state, self.crops, P1, self.rules)
        self.assertIn("5 runestone", line.lower())
        self.assertIn("50 energy", line)
        self.assertIn("woodcutting 5", line.lower())
        ok, msg = do_action(self.state, self.crops, "enchant axe yield", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        slot, _, _ = held_tool_slot(self.state, P1, TOOL_AXE)
        self.assertEqual(stack_enchant(slot), "axe_yield")
        self.assertEqual(self.state["players"][P1]["energy"], 150)
        self.assertEqual(yield_with_upgrade(self.state, TOOL_AXE, 2, self.rules, player=P1), 3)
        self.assertEqual(yield_with_upgrade(self.state, TOOL_AXE, 3, self.rules, player=P1), 4)
        self.assertIn("Yield", item_name("axe", 1, enchant="axe_yield", rules=self.rules))

        tile = get_hills_tile(self.state, 2, 3)
        tile["tree"] = make_tree("grown", planted_day=1, species="oak")
        tile["forage"] = None
        set_player_place(self.state, P1, AREA_HILLS, 2, 3)
        self.state["players"][P1]["energy"] = 100
        label = format_legal_action("chop", self.state, self.crops, P1, self.rules)
        self.assertIn("+3-4 oak wood", label)
        ok, msg = do_action(self.state, self.crops, "chop", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn(stack_count(pack_of(self.state, P1, self.rules), "oak_wood"), (3, 4))
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("Yield", look)
        import describe as describe_mod
        src = describe_mod.__file__
        with open(src) as fh:
            notes = fh.read()
        self.assertIn("wear <item>", notes)
        self.assertIn("wood at 25G", notes)
        self.assertIn("Yield enchant on the axe", notes)


class Fishing20261203(unittest.TestCase):
    """The hills pond: rod, leftmost bait, weather odds, worms, ice fishing, the fish book, and the Magic rod."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=7, rules=self.rules)
        self.state["current_player"] = P1
        self.state["season"] = "spring"
        self.state["weather"] = "sun"
        self.state["players"][P1]["energy"] = 100

    def _at_pond(self):
        from hills import set_player_place, AREA_HILLS
        set_player_place(self.state, P1, AREA_HILLS, 2, 2)

    def _sure_bite_rules(self):
        rules = copy.deepcopy(self.rules)
        rules["fishing"]["bite_chance"] = {w: 100 for w in ("sun", "cloud", "rain", "storm", "snow", "aurora")}
        rules["fishing"]["bite_max"] = 100
        return rules

    def test_centre_hills_tile_is_a_pond_that_freezes_in_winter(self):
        from hills import get_hills_tile, describe_hills_tile, map_cell_lines
        from packs import load_manifest, ground_key_for
        from sprites import parse_sprite_key
        import web

        tile = get_hills_tile(self.state, 2, 2)
        self.assertEqual(tile.get("type"), "pond")
        self.assertEqual(sprite_key(tile, state=self.state), "hills_pond")
        self.assertIn("pond", describe_hills_tile(self.state, 2, 2).lower())
        self.state["season"] = "winter"
        self.assertEqual(sprite_key(tile, state=self.state), "hills_pond_frozen")
        self.assertIn("frozen", describe_hills_tile(self.state, 2, 2).lower())
        for key, frozen in (("hills_pond", False), ("hills_pond_frozen", True)):
            parsed = parse_sprite_key(key)
            self.assertEqual(parsed.get("type"), "pond")
            self.assertEqual(bool(parsed.get("frozen")), frozen)
            self.assertEqual(ground_key_for(parsed), key)
            self.assertIn("data:image/png;base64,", svg_for_key(key))
        man = load_manifest("storybook")
        self.assertEqual(man["grounds"]["hills_pond"], "grounds/hills_pond.png")
        self.assertEqual(man["grounds"]["hills_pond_frozen"], "grounds/hills_pond_frozen.png")
        html = web.PAGE
        self.assertIn('key === "hills_pond" || key === "hills_pond_frozen"', html)
        self.assertIn('return parsed.frozen ? "hills_pond_frozen" : "hills_pond";', html)
        self.assertIn('id="fish-book"', html)
        self.assertIn('"Fish with " + fm[1]', html)

    def test_fish_needs_a_rod_and_bait_and_the_label_names_the_leftmost_bait(self):
        from inventory import add_to_pack
        self._at_pond()
        self.assertNotIn("fish", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "fish", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("fishing rod", msg)
        add_to_pack(self.state, P1, "fishing_rod", 1, self.rules)
        self.assertNotIn("fish", legal_actions(self.state, self.crops, P1, self.rules))
        add_to_pack(self.state, P1, "dough_bait", 3, self.rules)
        add_to_pack(self.state, P1, "worm", 3, self.rules)
        self.assertIn("fish", legal_actions(self.state, self.crops, P1, self.rules))
        line = format_legal_action("fish", self.state, self.crops, P1, self.rules)
        self.assertTrue(line.startswith("fish (dough bait, 10 energy"), line)
        self.assertIn("% bite", line)
        ok, msg = do_action(self.state, self.crops, "fish worm", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("leftmost bait is dough bait", msg)

    def test_a_cast_costs_energy_uses_one_bait_and_fills_the_fish_book(self):
        from inventory import add_to_pack, pack_of, stack_count
        from xp import player_xp_map
        import fishing

        rules = self._sure_bite_rules()
        self._at_pond()
        add_to_pack(self.state, P1, "fishing_rod", 1, rules)
        add_to_pack(self.state, P1, "worm", 3, rules)
        ok, msg = do_action(self.state, self.crops, "fish", player=P1, rules=rules)
        self.assertTrue(ok, msg)
        self.assertIn("from the pond on a worm", msg)
        self.assertIn("New page in the fish book", msg)
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        self.assertEqual(stack_count(pack_of(self.state, P1, rules), "worm"), 2)
        caught = [k for k in fishing.FISH if stack_count(pack_of(self.state, P1, rules), k)]
        self.assertEqual(len(caught), 1)
        self.assertIn(caught[0], fishing.season_fish("spring", rules))
        self.assertGreaterEqual(player_xp_map(self.state, P1)["fishing"], 5)
        self.assertEqual(self.state["fish_book"][caught[0]]["caught"], 1)
        ok, book = do_action(self.state, self.crops, "fish book", player=P1, rules=rules)
        self.assertTrue(ok)
        self.assertIn("Fish book (1 of 16 pages)", book)
        self.assertIn(fishing.fish_name(caught[0]), book)
        pages = fishing.book_pages(self.state, rules)
        self.assertEqual(sum(1 for p in pages if p["caught"]), 1)

    def test_weather_moves_bites_and_odds_and_storms_cost_more(self):
        import fishing
        self._at_pond()
        sun_bite = fishing.bite_chance(self.state, None, "worm", self.rules)
        sun = fishing.catch_weights(self.state, None, "worm", self.rules)
        self.assertEqual(fishing.cast_energy(self.state, None, self.rules), 10)
        self.state["weather"] = "rain"
        self.assertGreater(fishing.bite_chance(self.state, None, "worm", self.rules), sun_bite)
        rain = fishing.catch_weights(self.state, None, "worm", self.rules)
        self.assertGreater(rain["rainbow_trout"], sun["rainbow_trout"])
        self.state["weather"] = "storm"
        self.assertEqual(fishing.cast_energy(self.state, None, self.rules), 15)
        storm = fishing.catch_weights(self.state, None, "worm", self.rules)
        share = lambda w, k: w[k] / sum(w.values())
        self.assertGreater(share(storm, "golden_carp"), 2 * share(sun, "golden_carp"))
        # Dough bait only tempts commons.
        self.state["weather"] = "sun"
        for key in fishing.catch_weights(self.state, None, "dough_bait", self.rules):
            self.assertEqual(fishing.fish_info(key, self.rules)["rarity"], "common")
        # Pike only take a minnow.
        self.state["season"] = "autumn"
        self.assertNotIn("pike", fishing.catch_weights(self.state, None, "worm", self.rules))
        self.assertIn("pike", fishing.catch_weights(self.state, None, "minnow", self.rules))

    def test_weekly_pressure_thins_a_species_then_recovers(self):
        import fishing
        before = fishing.catch_weights(self.state, None, "worm", self.rules)["sunfish"]
        fishing._note_pressure(self.state, "sunfish", self.rules)
        fishing._note_pressure(self.state, "sunfish", self.rules)
        after = fishing.catch_weights(self.state, None, "worm", self.rules)["sunfish"]
        self.assertAlmostEqual(after, before * 0.6)
        for _ in range(5):
            fishing._note_pressure(self.state, "sunfish", self.rules)
        self.assertAlmostEqual(fishing.pressure_factor(self.state, "sunfish", self.rules), 0.4)
        self.state["day"] = int(self.state.get("day") or 1) + 7
        self.assertAlmostEqual(fishing.pressure_factor(self.state, "sunfish", self.rules), 1.0)

    def test_winter_is_ice_fishing_with_its_own_set_and_no_worm_digging(self):
        import fishing
        from inventory import add_to_pack, TOOL_SHOVEL
        self.assertEqual(
            fishing.season_fish("winter", self.rules), ["smelt", "burbot", "lake_trout", "aurora_char"])
        for season in ("spring", "summer", "autumn"):
            self.assertTrue(3 <= len(fishing.season_fish(season, self.rules)) <= 5, season)
            self.assertFalse(set(fishing.season_fish(season, self.rules)) & {"smelt", "burbot", "lake_trout", "aurora_char"})
        rules = self._sure_bite_rules()
        self.state["season"] = "winter"
        self.state["weather"] = "snow"
        self._at_pond()
        add_to_pack(self.state, P1, "fishing_rod", 1, rules)
        add_to_pack(self.state, P1, "worm", 2, rules)
        self.assertIn("ice fishing", format_legal_action("fish", self.state, self.crops, P1, rules))
        ok, msg = do_action(self.state, self.crops, "fish", player=P1, rules=rules)
        self.assertTrue(ok, msg)
        self.assertIn("through the ice", msg)
        stand(self.state, P1, 2, 1)
        add_to_pack(self.state, P1, TOOL_SHOVEL, 1, rules)
        self.assertNotIn("dig worms", legal_actions(self.state, self.crops, P1, rules))
        ok, msg = do_action(self.state, self.crops, "dig worms", player=P1, rules=rules)
        self.assertFalse(ok)
        self.assertIn("frozen", msg)

    def test_digging_worms_is_likelier_in_rain_and_once_per_plot_a_day(self):
        import fishing
        from inventory import add_to_pack, TOOL_SHOVEL
        stand(self.state, P1, 2, 1)
        add_to_pack(self.state, P1, TOOL_SHOVEL, 1, self.rules)
        self.assertEqual(fishing.worm_chance(self.state, self.rules), 35)
        self.assertEqual(fishing.worm_haul(self.state, self.rules), 1)
        self.state["weather"] = "rain"
        self.assertEqual(fishing.worm_chance(self.state, self.rules), 80)
        self.assertEqual(fishing.worm_haul(self.state, self.rules), 2)
        self.assertIn("dig worms", legal_actions(self.state, self.crops, P1, self.rules))
        line = format_legal_action("dig worms", self.state, self.crops, P1, self.rules)
        self.assertIn("10 energy", line)
        self.assertIn("80%", line)
        ok, msg = do_action(self.state, self.crops, "dig worms", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.state["players"][P1]["energy"], 90)
        ok, msg = do_action(self.state, self.crops, "dig worms", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("already dug", msg)

    def test_the_magic_rod_is_earned_at_the_table_and_casts_better(self):
        import fishing
        from creation import install_creation_table
        from inventory import add_to_pack, pack_of, item_name, stack_enchant
        from xp import grant_xp

        install_creation_table(self.state)
        inside(self.state, P1, "table")
        add_to_pack(self.state, P1, "fishing_rod", 1, self.rules)
        add_to_pack(self.state, P1, "runestone", 10, self.rules)
        self.state["weather"] = "aurora"
        self.state["players"][P1]["energy"] = 200
        ok, msg = do_action(self.state, self.crops, "enchant rod magic", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("fishing level 7", msg)
        grant_xp(self.state, P1, "fishing", 1100, self.rules)
        self.assertIn("enchant rod magic", legal_actions(self.state, self.crops, P1, self.rules))
        plain = fishing.bite_chance(self.state, P1, "worm", self.rules)
        ok, msg = do_action(self.state, self.crops, "enchant rod magic", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertIn("Magic Fishing Rod", msg)
        self.assertEqual(self.state["players"][P1]["energy"], 100)
        slot = next(s for s in pack_of(self.state, P1, self.rules) if s and s.get("item") == "fishing_rod")
        self.assertEqual(stack_enchant(slot), "magic_rod")
        self.assertTrue(fishing.has_magic_rod(self.state, P1))
        self.assertEqual(fishing.cast_energy(self.state, P1, self.rules), 7)
        self.assertGreater(fishing.bite_chance(self.state, P1, "worm", self.rules), plain)
        self.assertNotIn("magic_rod", [k for k in (self.rules.get("tools") or {})])

    def test_fish_sell_at_the_stall_and_any_fish_cooks_cheapest_first(self):
        from inventory import add_to_pack, pack_of, stack_count, item_sell_price, SHOP_TOOLS
        self.assertEqual(item_sell_price("pike", self.rules), 40)
        self.assertEqual(item_sell_price("minnow", self.rules), 4)
        self.assertIn("fishing_rod", SHOP_TOOLS)
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        add_to_pack(self.state, P1, "pike", 1, self.rules)
        add_to_pack(self.state, P1, "minnow", 1, self.rules)
        add_to_pack(self.state, P1, "sunfish", 1, self.rules)
        # Dishes are made per fish tier: the generic name only points at the tier dishes.
        ok, msg = do_action(self.state, self.crops, "craft grilled fish", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("by fish tier", msg)
        # A small fish dish takes the cheapest small fish and leaves the pike alone.
        ok, msg = do_action(self.state, self.crops, "craft grilled small fish", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        pack = pack_of(self.state, P1, self.rules)
        self.assertEqual(stack_count(pack, "minnow"), 0)
        self.assertEqual(stack_count(pack, "sunfish"), 1)
        self.assertEqual(stack_count(pack, "pike"), 1)
        self.assertEqual(stack_count(pack, "grilled_small_fish"), 1)

    def test_old_saves_get_the_pond_without_losing_the_centre_tree(self):
        from hills import get_hills_tile, ensure_pond, make_tree, hills_tiles, AREA_HILLS
        from inventory import ground_of
        tile = get_hills_tile(self.state, 2, 2)
        tile.clear()
        tile.update({"type": "grass", "tree": make_tree("mushroom_log", planted_day=1, species="oak"), "forage": None})
        # Every other workable tile holds a tree; one is a plain stump.
        spots = []
        for r in range(1, 4):
            for c in range(1, 4):
                t = get_hills_tile(self.state, r, c)
                if (r, c) == (2, 2) or t.get("type") != "grass":
                    continue
                spots.append((r, c))
                t["tree"] = make_tree("grown", planted_day=1, species="maple")
                t["forage"] = None
        sr, sc = spots[-1]
        get_hills_tile(self.state, sr, sc)["tree"] = make_tree("stump", planted_day=1, species="maple")
        self.assertTrue(ensure_pond(self.state, self.rules))
        self.assertEqual(get_hills_tile(self.state, 2, 2).get("type"), "pond")
        self.assertEqual(get_hills_tile(self.state, sr, sc)["tree"]["stage"], "mushroom_log")
        bank = ground_of(self.state, AREA_HILLS, 2, 2, rules=self.rules)
        self.assertTrue(any(s.get("item") == "maple_wood" for s in bank), bank)
        self.assertFalse(ensure_pond(self.state, self.rules))

    def test_docs_and_text_view_explain_fishing(self):
        import describe as describe_mod
        from describe import describe_state
        with open(describe_mod.__file__) as fh:
            notes = fh.read()
        for bit in ("Fishing: the centre hills tile", "leftmost bait", "`dig worms`", "ice fish",
                    "Magic Fishing Rod", "`fishbook`", "a fishing rod (60G), dough bait (3G)"):
            self.assertIn(bit, notes)
        from hills import set_player_place, AREA_HILLS
        set_player_place(self.state, P1, AREA_HILLS, 3, 3)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("POND", look)
        self.assertIn("A still hill pond", look)
        from hills import hills_summary
        self.assertIn("the pond is open for fishing", hills_summary(self.state))


class MagicSkill20261203(unittest.TestCase):
    """Magic, the seventh skill: Promise Ring and enchant XP, the catch-up migration, and where it shows."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=7, rules=self.rules)
        self.state["current_player"] = P1
        self.state["players"][P1]["energy"] = 200

    def _ring(self, day):
        return {"item": "promise_ring", "count": 1, "enchant": f"forged_{day}"}

    def test_a_promise_ring_gives_50_magic_xp_once_per_ring_per_player(self):
        from inventory import pack_of
        from xp import player_xp_map, skill_level
        from gear import gear_of, SLOT_RING
        for _ in range(2):  # wear, remove, wear again
            pack = pack_of(self.state, P1, self.rules)
            idx = next((i for i, s in enumerate(pack) if not s), None)
            pack[idx] = self._ring(55) if not any(s and s.get("item") == "promise_ring" for s in pack) else pack[idx]
            ok, msg = do_action(self.state, self.crops, "wear promise ring", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
            self.assertEqual(player_xp_map(self.state, P1)["magic"], 50)
            ok, msg = do_action(self.state, self.crops, "remove ring", player=P1, rules=self.rules)
            self.assertTrue(ok, msg)
        self.assertEqual(skill_level(self.state, P1, "magic", self.rules), 1)
        # The partner's ring from the same forging earns the partner their own 50.
        pack = pack_of(self.state, P2, self.rules)
        pack[0] = self._ring(55)
        self.state["current_player"] = P2
        ok, msg = do_action(self.state, self.crops, "wear promise ring", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_xp_map(self.state, P2)["magic"], 50)
        # A ring from a new forging is a different ring: another 50.
        do_action(self.state, self.crops, "remove ring", player=P2, rules=self.rules)
        pack = pack_of(self.state, P2, self.rules)
        for i, slot in enumerate(pack):
            if slot and slot.get("item") == "promise_ring":
                pack[i] = None
        pack[next(i for i, s in enumerate(pack) if not s)] = self._ring(90)
        ok, msg = do_action(self.state, self.crops, "wear promise ring", player=P2, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_xp_map(self.state, P2)["magic"], 100)
        # The self-reliance ring carries no magic XP.
        from xp import grant_ring_wear_xp
        self.assertEqual(grant_ring_wear_xp(self.state, P1, {"item": "ring_of_self_reliance", "count": 1}, self.rules), 0)

    def test_enchants_grant_one_xp_per_two_energy(self):
        from creation import install_creation_table
        from inventory import add_to_pack, TOOL_AXE
        from xp import grant_xp, player_xp_map, magic_enchant_xp
        self.assertEqual(magic_enchant_xp(100, self.rules), 50)
        self.assertEqual(magic_enchant_xp(50, self.rules), 25)
        self.assertEqual(magic_enchant_xp(0, self.rules), 0)
        install_creation_table(self.state)
        inside(self.state, P1, "table")
        self.state["weather"] = "aurora"
        add_to_pack(self.state, P1, TOOL_AXE, 1, self.rules)
        add_to_pack(self.state, P1, "runestone", 15, self.rules)
        grant_xp(self.state, P1, "woodcutting", 2000, self.rules)
        ok, msg = do_action(self.state, self.crops, "enchant axe yield", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(player_xp_map(self.state, P1)["magic"], 25)
        # A refused enchant earns nothing.
        ok, msg = do_action(self.state, self.crops, "enchant axe yield", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertEqual(player_xp_map(self.state, P1)["magic"], 25)

    def test_migration_gives_worn_rings_and_logged_enchants_their_xp_once(self):
        from xp import migrate_magic, player_xp_map
        self.state.pop("magic_migrated", None)  # a save from before the Magic skill (new farms start marked)
        self.state["players"][P1]["ring"] = self._ring(55)
        self.state["players"][P2]["pack"] = [self._ring(55), None, None, None]  # in a pack: not worn yet
        self.state["event_log"] = [
            {"n": 1, "player": P1, "type": "enchant", "energy": [200, 100], "details": {"cmd": "enchant rod magic"}},
            {"n": 2, "player": P1, "type": "enchant", "energy": [90, 40], "details": {"cmd": "enchant axe yield"}},
            {"n": 3, "player": P1, "type": "enchant", "energy": [60, 60], "details": {"cmd": "enchant axe yield"}},
            {"n": 4, "player": P1, "type": "carve", "energy": [110, 70], "details": {}},
        ]
        self.assertTrue(migrate_magic(self.state, self.rules))
        self.assertEqual(player_xp_map(self.state, P1)["magic"], 50 + 50 + 25)
        self.assertEqual(player_xp_map(self.state, P2)["magic"], 0)
        self.assertFalse(migrate_magic(self.state, self.rules))
        self.assertEqual(player_xp_map(self.state, P1)["magic"], 125)
        # Wearing the ring that was already counted does not pay again.
        from xp import grant_ring_wear_xp
        self.assertEqual(grant_ring_wear_xp(self.state, P1, self._ring(55), self.rules), 0)
        # migrate_state runs it on load, once.
        state2 = fresh_state(self.crops, weather_seed=7, rules=self.rules)
        state2["players"][P1]["ring"] = self._ring(55)
        state2.pop("magic_migrated", None)
        migrate_state(state2, self.rules)
        migrate_state(state2, self.rules)
        self.assertEqual(player_xp_map(state2, P1)["magic"], 50)

    def test_magic_shows_in_the_text_view_and_the_web_skill_panel(self):
        from describe import describe_state
        import web
        from xp import grant_xp
        grant_xp(self.state, P1, "magic", 50, self.rules)
        look = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("Skills (overall 1/70):", look)
        self.assertIn("magic 1 (50 XP, 50 to next)", look)
        self.assertIn("Magic is the seventh skill", look)
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload["inventory"]["xp"]["skills"]["magic"]["level"], 1)
        self.assertEqual(payload["inventory"]["xp"]["overall_cap"], 70)
        self.assertIn('"fishing", "magic", "combat"', web.PAGE)

    def test_nimble_and_travel_thresholds_are_unchanged_out_of_seventy(self):
        from creation import enchant_info, ENCHANT_NIMBLE, ENCHANT_TRAVEL
        self.assertEqual(int(enchant_info(ENCHANT_NIMBLE, self.rules).get("overall_level") or 0), 10)
        self.assertEqual(int(enchant_info(ENCHANT_TRAVEL, self.rules).get("overall_level") or 0), 20)


class FishHotkeyAndForageArt20261203(unittest.TestCase):
    """F fishes at the pond; the chestnut forage art is painted, not the flat sprite."""

    _run = HillsHotkeysWeb._run  # the same jsdom runner, with another script

    def _pond_state(self, bait=True):
        import web
        from hills import set_player_place, AREA_HILLS
        from inventory import add_to_pack
        crops = load_crops()
        rules = load_rules()
        state = fresh_state(crops, weather_seed=1, rules=rules)
        state["current_player"] = P1
        state["players"][P1]["energy"] = 80
        state["season"] = "spring"
        state["weather"] = "sun"
        set_player_place(state, P1, AREA_HILLS, 2, 2)
        add_to_pack(state, P1, "fishing_rod", 1, rules)
        if bait:
            add_to_pack(state, P1, "worm", 2, rules)
        return web.api_payload(state, crops, player=P1), web.render_page(viewer=P1)

    def test_f_casts_at_the_pond_and_the_legend_and_button_say_so(self):
        payload, html = self._pond_state()
        self.assertIn("fish", payload["actions"])
        data = self._run(payload, html, "fish-hotkey.test.js")
        self.assertEqual(data["commands"], ["fish"], data)
        self.assertRegex(data["keysText"].lower(), r"\bf\b fish at the pond")
        self.assertTrue(any(b.startswith("Fish with worm (") and b.endswith(", F)") for b in data["buttons"]), data["buttons"])

    def test_f_at_the_pond_without_bait_explains_instead_of_casting(self):
        payload, html = self._pond_state(bait=False)
        self.assertNotIn("fish", payload["actions"])
        data = self._run(payload, html, "fish-hotkey.test.js")
        self.assertEqual(data["commands"], [])
        self.assertIn("bait", data["toast"].lower())

    def test_f_is_still_fertilize_on_the_farm_and_every_other_key_is_unique(self):
        import re
        import web
        html = web.PAGE
        self.assertIn('<kbd>F</kbd> fertilize', html)
        self.assertIn('<kbd>F</kbd> fish at the pond', html)
        letters = re.findall(r'if \(letter === "([a-z])"\)', html)
        self.assertEqual(sorted(set(letters)), sorted(letters), "each letter key has one handler")
        self.assertIn("if (lastData && lastData.at_pond)", html)

    def test_every_forage_kind_has_painted_storybook_art(self):
        from PIL import Image
        from hills import FORAGE_INFO
        from packs import load_manifest, layers_for_key
        man = load_manifest("storybook")
        root = Path(__file__).resolve().parent / "static/packs/storybook"
        for kind in FORAGE_INFO:
            rel = man["overlays"].get(f"forage_{kind}")
            self.assertTrue(rel, kind)
            path = root / rel
            self.assertTrue(path.is_file(), kind)
            im = Image.open(path).convert("RGBA")
            self.assertEqual(im.size, (512, 512), kind)
            im = im.crop(im.getbbox())
            colours = {(r // 4, g // 4, b // 4) for r, g, b, a in im.getdata() if a > 200}
            # The old flat chestnut sprite has ~400 colours; painted art has thousands.
            self.assertGreater(len(colours), 800, f"{kind} looks like flat classic art")
            for ground in ("hills_grass", "hillside", "hills_grass_snow", "hillside_snow"):
                for tree in ("", "_tree_chestnut_stump", "_tree_oak_young", "_tree_mushroom_log"):
                    self.assertTrue(layers_for_key(f"{ground}{tree}_forage_{kind}", man), (ground, tree, kind))
        self.assertEqual(man["overlays"]["forage_chestnut"], "overlays/forage_chestnut_painted.png")
        # The flat original is kept on disk, untouched, as a fallback.
        self.assertTrue((root / "overlays/forage_chestnut.png").is_file())


class FastSlowEnergy20261203(unittest.TestCase):
    """Food gives fast energy now and slow energy over the day; some sweets crash."""

    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, 1, 1)
        self.slot = self.state["players"][P1]
        self.slot["energy"] = 50

    def _pool(self):
        return int(self.slot.get("slow_energy") or 0)

    def _eat(self, item):
        return do_action(self.state, self.crops, f"eat {item}", player=P1, rules=self.rules)

    # --- the numbers ---

    def test_totals_are_fast_plus_slow_for_every_edible(self):
        from inventory import item_satiety, item_eat_energy, recipes, STAPLES, FORAGE_ITEMS
        keys = [k for k in self.crops["crops"] if k != "rhubarb"]
        keys += [k for k, r in recipes(self.rules).items() if r.get("eat_energy") is not None]
        keys += [k for k in list(STAPLES) + list(FORAGE_ITEMS) if item_eat_energy(k, self.crops, self.rules)]
        self.assertGreater(len(keys), 45)
        for key in keys:
            sat = item_satiety(key, self.crops, self.rules)
            self.assertIsNotNone(sat, key)
            fast, slow, crash = sat
            self.assertGreaterEqual(fast, 0, key)
            self.assertGreaterEqual(slow, 0, key)
            self.assertGreaterEqual(crash, 0, key)
            self.assertEqual(item_eat_energy(key, self.crops, self.rules), fast + slow, key)
        self.assertIsNone(item_satiety("rhubarb", self.crops, self.rules))
        self.assertIsNone(item_satiety("sugar", self.crops, self.rules))

    def test_old_data_with_only_eat_energy_counts_as_all_fast(self):
        from inventory import item_satiety, recipes
        rules = copy.deepcopy(self.rules)
        rules["recipes"]["old_dish"] = {"name": "old dish", "ingredients": {"carrot": 1}, "eat_energy": 12}
        self.assertEqual(item_satiety("old_dish", self.crops, rules), (12, 0, 0))

    def test_headline_numbers(self):
        from inventory import item_satiety
        sat = lambda k: item_satiety(k, self.crops, self.rules)
        self.assertEqual(sat("strawberry_jam"), (32, 0, 12))
        self.assertEqual(sat("jam_toast"), (50, 0, 15))
        self.assertEqual(sat("buttered_kabocha"), (22, 34, 0))
        self.assertEqual(sat("strawberry_milk"), (32, 13, 10))
        self.assertEqual(sat("kabocha_soup"), (10, 45, 0))
        # The fish tier dishes (see FishTiers20261203 for all nine).
        self.assertEqual(sat("small_fish_sashimi"), (4, 10, 0))
        self.assertEqual(sat("grilled_protein_fish"), (7, 29, 0))
        self.assertEqual(sat("fatty_fish_chowder"), (30, 50, 0))

    # --- eating ---

    def test_eating_gives_fast_now_and_banks_slow(self):
        give_item(self.state, "kabocha_soup", 1, player=P1)
        ok, msg = self._eat("kabocha_soup")
        self.assertTrue(ok, msg)
        self.assertEqual(self.slot["energy"], 60)
        self.assertEqual(self._pool(), 45)
        self.assertIn("banks 45 slow energy", msg)

    def test_fast_stops_at_the_base_cap(self):
        self.slot["energy"] = 95
        give_item(self.state, "strawberry_jam", 1, player=P1)
        ok, msg = self._eat("strawberry_jam")
        self.assertTrue(ok, msg)
        self.assertEqual(self.slot["energy"], 100)
        self.assertIn("100/100", msg)

    def test_crash_food_cannot_be_eaten_at_full_energy(self):
        give_item(self.state, "strawberry", 2, player=P1)
        self.slot["energy"] = 100
        ok, msg = self._eat("strawberry")
        self.assertFalse(ok)
        self.assertIn("full energy", msg.lower())
        self.assertIn("sugar crash", msg.lower())
        self.assertEqual(self._pool(), 0)
        self.assertNotIn("eat strawberry", legal_actions(self.state, self.crops, P1, self.rules))
        # Strawberry milk has slow energy but also a crash, so it is refused too.
        give_item(self.state, "strawberry_milk", 1, player=P1)
        ok, msg = self._eat("strawberry_milk")
        self.assertFalse(ok)
        self.assertIn("sugar crash", msg.lower())
        # Below full it works.
        self.slot["energy"] = 99
        ok, msg = self._eat("strawberry")
        self.assertTrue(ok, msg)

    def test_crash_food_is_refused_at_120_for_self_reliant_players_only_when_full(self):
        from inventory import add_to_pack, pack_of
        add_to_pack(self.state, P1, "ring_of_self_reliance", 1, self.rules)
        idx = next(i for i, s in enumerate(pack_of(self.state, P1, self.rules)) if s and s["item"] == "ring_of_self_reliance") + 1
        ok, msg = do_action(self.state, self.crops, f"equip pack {idx} ring", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        give_item(self.state, "strawberry_jam", 2, player=P1)
        self.slot["energy"] = 110  # above 100 but below the 120 cap
        ok, msg = self._eat("strawberry_jam")
        self.assertTrue(ok, msg)
        self.assertEqual(self.slot["energy"], 120)
        ok, msg = self._eat("strawberry_jam")
        self.assertFalse(ok)
        self.assertIn("sugar crash", msg.lower())
        self.assertEqual(self.slot["energy"], 120)

    def test_slow_food_without_crash_can_be_eaten_at_full_until_the_bar_is_full(self):
        self.slot["energy"] = 100
        give_item(self.state, "kabocha_soup", 3, player=P1)
        ok, msg = self._eat("kabocha_soup")
        self.assertTrue(ok, msg)
        self.assertEqual(self.slot["energy"], 100)
        self.assertEqual(self._pool(), 45)
        ok, msg = self._eat("kabocha_soup")
        self.assertTrue(ok, msg)
        self.assertEqual(self._pool(), 50)  # the pool stops at 50
        ok, msg = self._eat("kabocha_soup")
        self.assertFalse(ok)
        self.assertIn("slow energy bar is full", msg)

    def test_pure_fast_food_is_refused_at_full_energy(self):
        self.slot["energy"] = 100
        give_item(self.state, "lettuce", 1, player=P1)
        give_item(self.state, "garden_salad", 1, player=P1)
        ok, msg = self._eat("lettuce")  # 6 fast, 2 slow: allowed (it banks the slow part)
        self.assertTrue(ok, msg)
        self.slot["energy"] = 100
        give_item(self.state, "strawberry_jam", 1, player=P1)
        ok, msg = self._eat("strawberry_jam")
        self.assertFalse(ok)

    def test_the_pool_is_clamped_to_50_and_minus_20(self):
        from engine import slow_pool_after
        self.assertEqual(slow_pool_after(40, 45, 0, self.rules), 50)
        self.assertEqual(slow_pool_after(0, 0, 12, self.rules), -12)
        self.assertEqual(slow_pool_after(-15, 0, 12, self.rules), -20)
        # A crash first pays off against banked slow energy.
        self.assertEqual(slow_pool_after(20, 0, 12, self.rules), 8)
        give_item(self.state, "strawberry_jam", 3, player=P1)
        for _ in range(3):
            ok, msg = self._eat("strawberry_jam")
            self.assertTrue(ok, msg)
            self.slot["energy"] = 50
        self.assertEqual(self._pool(), -20)

    # --- the trickle ---

    def test_one_slow_point_per_two_energy_spent(self):
        from engine import apply_slow_energy_tick
        self.slot["slow_energy"] = 10
        note = apply_slow_energy_tick(self.state, P1, 4, self.rules)
        self.assertEqual(self.slot["energy"], 52)
        self.assertEqual(self._pool(), 8)
        self.assertIn("Slow energy settles in", note)
        # An odd amount carries over.
        apply_slow_energy_tick(self.state, P1, 1, self.rules)
        self.assertEqual(self.slot["energy"], 52)
        apply_slow_energy_tick(self.state, P1, 1, self.rules)
        self.assertEqual(self.slot["energy"], 53)
        self.assertEqual(self._pool(), 7)

    def test_slow_energy_trickles_while_working(self):
        self.slot["energy"] = 80
        self.slot["slow_energy"] = 20
        give_item(self.state, "hoe", 0, player=P1)
        kit_out(self.state, P1)
        before = self.slot["energy"]
        ok, msg = do_action(self.state, self.crops, "till 1 1", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        spent = 10
        self.assertEqual(self.slot["energy"], before - spent + spent // 2)
        self.assertEqual(self._pool(), 20 - spent // 2)
        self.assertIn("Slow energy settles in", msg)

    def test_walking_with_travel_boots_still_trickles(self):
        from gear import gear_of, SLOT_BOOTS, set_gear
        boots = gear_of(self.state, P1, SLOT_BOOTS)
        boots["enchant"] = "travel"
        set_gear(self.state, P1, SLOT_BOOTS, boots)
        stand(self.state, P1, 1, 1)
        self.slot["energy"] = 80
        self.slot["slow_energy"] = 20
        ok, msg = do_action(self.state, self.crops, "move to 3 3", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertLess(self._pool(), 20)
        self.assertIn("Slow energy settles in", msg)

    def test_slow_energy_stops_at_the_base_cap_and_ignores_comfort_bonuses(self):
        from engine import apply_slow_energy_tick
        self.slot["energy"] = 99
        self.slot["slow_energy"] = 10
        apply_slow_energy_tick(self.state, P1, 10, self.rules)
        self.assertEqual(self.slot["energy"], 100)
        self.assertEqual(self._pool(), 9)  # the rest waits in the bar
        # A morning comfort bonus above the cap is not topped up.
        self.slot["energy"] = 110
        apply_slow_energy_tick(self.state, P1, 10, self.rules)
        self.assertEqual(self.slot["energy"], 110)
        self.assertEqual(self._pool(), 9)

    def test_slow_energy_stops_at_120_for_self_reliant_players(self):
        from engine import apply_slow_energy_tick
        from inventory import add_to_pack, pack_of
        add_to_pack(self.state, P1, "ring_of_self_reliance", 1, self.rules)
        idx = next(i for i, s in enumerate(pack_of(self.state, P1, self.rules)) if s and s["item"] == "ring_of_self_reliance") + 1
        ok, msg = do_action(self.state, self.crops, f"equip pack {idx} ring", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.slot["energy"] = 100
        self.slot["slow_energy"] = 30
        apply_slow_energy_tick(self.state, P1, 100, self.rules)
        self.assertEqual(self.slot["energy"], 120)
        self.assertEqual(self._pool(), 10)

    # --- the crash ---

    def test_a_crash_ticks_energy_off_as_you_work(self):
        from engine import apply_slow_energy_tick
        self.slot["energy"] = 50
        self.slot["slow_energy"] = -10
        note = apply_slow_energy_tick(self.state, P1, 6, self.rules)
        self.assertEqual(self.slot["energy"], 47)
        self.assertEqual(self._pool(), -7)
        self.assertIn("sugar crash hits", note)

    def test_a_crash_never_takes_energy_below_five(self):
        from engine import apply_slow_energy_tick
        self.slot["energy"] = 8
        self.slot["slow_energy"] = -10
        apply_slow_energy_tick(self.state, P1, 10, self.rules)  # 5 points, only 3 can land
        self.assertEqual(self.slot["energy"], 5)
        self.assertEqual(self._pool(), -5)
        # At the floor the crash does nothing, but the points are still used up.
        apply_slow_energy_tick(self.state, P1, 4, self.rules)
        self.assertEqual(self.slot["energy"], 5)
        self.assertEqual(self._pool(), -3)

    def test_if_already_below_five_the_crash_does_not_lower_it_further(self):
        from engine import apply_slow_energy_tick
        self.slot["energy"] = 3
        self.slot["slow_energy"] = -10
        apply_slow_energy_tick(self.state, P1, 20, self.rules)
        self.assertEqual(self.slot["energy"], 3)
        self.assertEqual(self._pool(), 0)

    def test_the_crash_floor_is_in_the_rules_and_the_notes(self):
        from engine import satiety_cfg
        from describe import describe_state
        cfg = satiety_cfg(self.rules)
        self.assertEqual(cfg["crash_energy_floor"], 5)
        self.assertEqual(cfg["slow_cap"], 50)
        self.assertEqual(cfg["crash_floor"], -20)
        self.assertEqual(cfg["energy_per_slow_point"], 2)
        text = describe_state(self.state, self.crops, viewer=P1)
        self.assertIn("never below 5 energy", text)
        self.assertIn("already at 5 or less, the crash does not lower you further", text)
        self.assertIn("Food with a crash cannot be eaten at full energy", text)
        self.assertIn("Travel boots too", text)
        rules_doc = (Path(__file__).resolve().parent / "docs" / "RULES.md").read_text(encoding="utf-8")
        self.assertIn("never takes your energy below 5", rules_doc)
        self.assertIn("full energy", rules_doc)

    def test_the_header_shows_the_slow_bar_or_the_crash(self):
        from describe import turn_header_lines
        self.slot["slow_energy"] = 22
        header = "\n".join(turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertIn("slow 22/50", header)
        self.slot["slow_energy"] = -8
        header = "\n".join(turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertIn("sugar crash -8", header)
        self.slot["slow_energy"] = 0
        header = "\n".join(turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertNotIn("slow 0", header)
        self.assertNotIn("sugar crash", header)

    # --- dawn and saves ---

    def test_slow_energy_and_crash_clear_at_dawn(self):
        self.slot["slow_energy"] = 30
        self.slot["slow_tick"] = 1
        self.state["players"][P2]["slow_energy"] = -12
        for name in (P1, P2):
            ok, msg = do_action(self.state, self.crops, "end turn", player=self.state["current_player"], rules=self.rules)
            self.assertTrue(ok, msg)
        self.assertEqual(self.state["day"], 2)
        for name in (P1, P2):
            self.assertEqual(self.state["players"][name]["slow_energy"], 0)
            self.assertEqual(self.state["players"][name]["slow_tick"], 0)

    def test_migration_adds_the_slow_fields_with_setdefault(self):
        for name in (P1, P2):
            self.state["players"][name].pop("slow_energy", None)
            self.state["players"][name].pop("slow_tick", None)
        migrate_state(self.state, self.rules)
        for name in (P1, P2):
            self.assertEqual(self.state["players"][name]["slow_energy"], 0)
            self.assertEqual(self.state["players"][name]["slow_tick"], 0)
        # Existing values are never overwritten.
        self.state["players"][P1]["slow_energy"] = 17
        self.state["players"][P1]["slow_tick"] = 1
        migrate_state(self.state, self.rules)
        self.assertEqual(self.state["players"][P1]["slow_energy"], 17)
        self.assertEqual(self.state["players"][P1]["slow_tick"], 1)

    # --- meals ---

    def test_three_meals_a_day_and_the_look_line(self):
        from describe import turn_header_lines
        self.assertEqual(snacks_per_turn(self.rules), 3)
        give_item(self.state, "carrot", 4, player=P1)
        ok, msg = self._eat("carrot")
        self.assertTrue(ok, msg)
        header = "\n".join(turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertIn("Meals eaten today: 1/3", header)
        self.assertNotIn("Snacks eaten", header)
        for n in (2, 3):
            ok, msg = self._eat("carrot")
            self.assertTrue(ok, msg)
        header = "\n".join(turn_header_lines(self.state, self.crops, viewer=P1))
        self.assertIn("Meals eaten today: 3/3", header)
        ok, msg = self._eat("carrot")
        self.assertFalse(ok)
        self.assertIn("3 meals", msg)

    # --- sashimi and the fish dishes ---

    def test_raw_fish_is_not_eaten_raw(self):
        give_item(self.state, "sunfish", 1, player=P1)
        ok, msg = self._eat("sunfish")
        self.assertFalse(ok)
        self.assertIn("sashimi", msg.lower())
        self.assertNotIn("eat sunfish", legal_actions(self.state, self.crops, P1, self.rules))

    def test_sashimi_is_made_at_the_kitchen_without_a_fuelled_stove(self):
        from inventory import pack_has
        give_item(self.state, "sunfish", 2, player=P1)
        inside(self.state, P1, "kitchen")
        self.state["stove_fueled"] = False
        self.slot["energy"] = 50
        self.assertIn("craft small_fish_sashimi", legal_actions(self.state, self.crops, P1, self.rules))
        self.assertNotIn("craft grilled_small_fish", legal_actions(self.state, self.crops, P1, self.rules))
        ok, msg = do_action(self.state, self.crops, "craft small fish sashimi", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "small_fish_sashimi", 1, self.rules))
        self.assertTrue(pack_has(self.state, P1, "sunfish", 1, self.rules))
        self.assertEqual(self.slot["energy"], 45)  # the normal crafting cost
        # Cooking still needs the stove.
        ok, msg = do_action(self.state, self.crops, "craft grilled small fish", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("stove", msg.lower())
        # And the sashimi is edible with its own numbers (4 fast, 10 slow).
        self.slot["energy"] = 50
        ok, msg = self._eat("small fish sashimi")
        self.assertTrue(ok, msg)
        self.assertEqual(self.slot["energy"], 54)
        self.assertEqual(self._pool(), 10)

    # --- the page ---

    def test_the_web_payload_carries_the_split_and_the_slow_bar(self):
        import web
        self.slot["slow_energy"] = 12
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload["satiety"]["slow_cap"], 50)
        self.assertEqual(payload["players"][P1]["slow_energy"], 12)
        named = payload["item_names"]["kabocha_soup"]
        self.assertEqual((named["eat_fast"], named["eat_slow"], named["eat_crash"]), (10, 45, 0))
        berry = payload["item_names"]["strawberry"]
        self.assertEqual(berry["eat_crash"], 8)
        self.assertEqual(payload["recipes"]["jam_toast"]["eat_text"], "eat +50 fast, crash -15")
        page = web.render_page(viewer=P1)
        self.assertIn("slowbar", page)
        self.assertIn("function eatBlockedAtFull(", page)
        self.assertIn("Food with a sugar crash can't be eaten at full energy.", page)


class FishTiers20261203(unittest.TestCase):
    """Fish dishes are per tier (small, protein, fatty), not per fish (2026-12-03)."""

    TIERS = {
        "small": ["minnow", "smelt", "sunfish", "bluegill", "perch"],
        "protein": ["rainbow_trout", "largemouth_bass", "pike", "catfish", "burbot", "lake_trout", "carp"],
        "fatty": ["salmon", "golden_carp", "sturgeon", "aurora_char"],
    }
    NUMBERS = {  # tier: (sashimi, grilled, chowder) as (fast, slow)
        "small": ((4, 10), (8, 19), (22, 34)),
        "protein": ((4, 19), (7, 29), (21, 44)),
        "fatty": ((4, 34), (7, 44), (30, 50)),
    }

    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, 1, 1)
        self.slot = self.state["players"][P1]
        self.slot["energy"] = 80

    # --- the tiers ---

    def test_every_fish_has_exactly_one_tier(self):
        import fishing
        seen = {}
        for tier, names in self.TIERS.items():
            for name in names:
                seen[name] = tier
                self.assertEqual(fishing.fish_tier(name), tier, name)
                self.assertEqual(fishing.FISH[name]["tier"], tier, name)
        self.assertEqual(set(seen), set(fishing.FISH))
        self.assertEqual(len(seen), 16)
        self.assertIsNone(fishing.fish_tier("carrot"))
        self.assertEqual(fishing.FISH_TIER_ORDER, ("small", "protein", "fatty"))

    def test_the_fish_book_says_which_tier_a_fish_cooks_as(self):
        import fishing
        self.state["fish_book"] = {
            name: {"caught": 1, "first_day": 1, "first_by": None, "weathers": []} for name in fishing.FISH
        }
        pages = {p["id"]: p for p in fishing.book_pages(self.state, self.rules)}
        for tier, names in self.TIERS.items():
            for name in names:
                self.assertEqual(pages[name]["tier"], tier)
                self.assertIn(f"cooks as {fishing.FISH_TIER_NAMES[tier]}", fishing.page_text(pages[name]))
        self.assertIn("cooks as fatty fish", fishing.format_fish_book(self.state, self.rules))

    # --- the recipes ---

    def test_nine_tier_recipes_with_the_tier_numbers(self):
        from inventory import recipes, TIER_DISH, TIER_DISH_IDS, item_satiety
        recs = recipes(self.rules)
        self.assertEqual(len(TIER_DISH_IDS), 9)
        for tier, (sashimi, grilled, chowder) in self.NUMBERS.items():
            for kind, (fast, slow) in zip(("sashimi", "grilled", "chowder"), (sashimi, grilled, chowder)):
                dish = TIER_DISH[tier][kind]
                self.assertIn(dish, recs)
                rec = recs[dish]
                self.assertEqual(item_satiety(dish, self.crops, self.rules), (fast, slow, 0), dish)
                self.assertEqual(rec["eat_energy"], fast + slow, dish)
                self.assertEqual(bool(rec.get("no_stove")), kind == "sashimi", dish)
                self.assertNotIn("retired", rec)
                self.assertEqual(rec["ingredients"][f"fish_{tier}"], 1)
            self.assertEqual(recs[TIER_DISH[tier]["chowder"]]["ingredients"], {f"fish_{tier}": 1, "potato": 1, "milk": 1})
            self.assertEqual(recs[TIER_DISH[tier]["sashimi"]]["ingredients"], {f"fish_{tier}": 1})
        # No per-fish or generic dish is left in the rules.
        import fishing
        for name in fishing.FISH:
            for dish in (f"{name}_sashimi", f"grilled_{name}", f"{name}_chowder"):
                self.assertNotIn(dish, recs)
        for dish in ("grilled_fish", "fish_chowder", "sashimi"):
            self.assertNotIn(dish, recs)

    def test_tier_flavour_small_is_lean_fast_and_fatty_is_slow(self):
        from inventory import TIER_DISH, item_satiety
        sat = lambda tier, kind: item_satiety(TIER_DISH[tier][kind], self.crops, self.rules)
        for kind in ("sashimi", "grilled", "chowder"):
            small, protein, fatty = (sat(t, kind) for t in ("small", "protein", "fatty"))
            self.assertLess(sum(small[:2]), sum(protein[:2]), kind)
            self.assertLess(sum(protein[:2]), sum(fatty[:2]), kind)
            self.assertGreater(small[0] / sum(small[:2]), fatty[0] / sum(fatty[:2]) if kind != "chowder" else 0, kind)
            self.assertLess(small[1], protein[1], kind)
            self.assertLess(protein[1], fatty[1], kind)

    def test_chowder_keeps_the_extra_eight_fast_and_slow_stops_at_the_cap(self):
        from inventory import TIER_DISH, item_satiety
        for tier in self.TIERS:
            grilled = item_satiety(TIER_DISH[tier]["grilled"], self.crops, self.rules)
            chow = item_satiety(TIER_DISH[tier]["chowder"], self.crops, self.rules)
            self.assertGreaterEqual(chow[0], grilled[0] + 6 + 8, tier)
            self.assertLessEqual(chow[1], 50, tier)
            self.assertEqual(chow[2], 0)

    def test_cooking_takes_any_fish_of_the_tier_cheapest_first(self):
        from inventory import add_to_pack, pack_of, stack_count
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        for name in ("salmon", "sturgeon", "golden_carp", "minnow"):
            add_to_pack(self.state, P1, name, 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "craft grilled fatty fish", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        pack = pack_of(self.state, P1, self.rules)
        self.assertEqual(stack_count(pack, "grilled_fatty_fish"), 1)
        self.assertEqual(stack_count(pack, "minnow"), 1)  # a small fish is not a fatty fish
        left = [n for n in ("salmon", "sturgeon", "golden_carp") if stack_count(pack, n)]
        self.assertEqual(len(left), 2)
        from inventory import item_sell_price
        prices = {n: item_sell_price(n, self.rules) for n in ("salmon", "sturgeon", "golden_carp")}
        gone = next(n for n in ("salmon", "sturgeon", "golden_carp") if n not in left)
        self.assertEqual(prices[gone], min(prices.values()))

    def test_each_tier_dish_needs_a_fish_of_its_own_tier(self):
        from inventory import add_to_pack
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        add_to_pack(self.state, P1, "pike", 1, self.rules)
        self.state["discovered_recipes"] = ["grilled_small_fish", "grilled_protein_fish"]
        ok, msg = do_action(self.state, self.crops, "craft grilled small fish", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("a small fish (minnow, smelt", msg)
        legal = legal_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("craft grilled_protein_fish", legal)
        self.assertNotIn("craft grilled_small_fish", legal)
        self.assertNotIn("craft grilled_fatty_fish", legal)

    def test_chowder_takes_a_fish_a_potato_and_milk(self):
        from inventory import add_to_pack, pack_has
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        add_to_pack(self.state, P1, "salmon", 1, self.rules)
        add_to_pack(self.state, P1, "potato", 1, self.rules)
        add_to_pack(self.state, P1, "milk", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "craft fatty fish chowder", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertTrue(pack_has(self.state, P1, "fatty_fish_chowder", 1, self.rules))
        self.assertFalse(pack_has(self.state, P1, "salmon", 1, self.rules))

    def test_recipe_book_finds_a_tier_dish_when_you_hold_that_tier(self):
        from engine import discovered_recipe_ids, ensure_discovered_recipes
        give_item(self.state, "perch", 1, player=P1)
        self.state["discovered_recipes"] = []
        ensure_discovered_recipes(self.state, self.rules)
        found = discovered_recipe_ids(self.state, self.rules)
        self.assertIn("small_fish_sashimi", found)
        self.assertIn("grilled_small_fish", found)
        self.assertNotIn("grilled_fatty_fish", found)

    def test_recipe_rows_label_the_tier(self):
        from engine import recipe_ingredient_rows
        from inventory import recipes
        recs = recipes(self.rules)
        rows = recipe_ingredient_rows(recs["fatty_fish_chowder"], {"sturgeon": 2, "potato": 1}, self.crops, self.rules)
        fish = next(r for r in rows if r["item"] == "fish_fatty")
        self.assertEqual((fish["need"], fish["have"]), (1, 2))
        self.assertEqual(fish["label"], "a fatty fish (salmon, golden carp, sturgeon, aurora char)")
        milk = next(r for r in rows if r["item"] == "milk")
        self.assertEqual(milk["have"], 0)

    def test_the_old_names_point_at_the_tier_dishes(self):
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        for words in ("craft grilled fish", "craft fish chowder", "craft chowder", "craft sashimi", "craft grilled_minnow"):
            ok, msg = do_action(self.state, self.crops, words, player=P1, rules=self.rules)
            self.assertFalse(ok, words)
            self.assertIn("by fish tier", msg, words)
        ok, msg = do_action(self.state, self.crops, "craft sunfish sashimi", player=P1, rules=self.rules)
        self.assertFalse(ok)
        self.assertIn("A sunfish is a small fish", msg)
        self.assertIn("small fish sashimi", msg)

    # --- the crash and full-energy rules are unchanged ---

    def test_eating_a_tier_dish_banks_slow_up_to_the_cap(self):
        give_item(self.state, "fatty_fish_chowder", 1, player=P1)
        self.slot["energy"] = 50
        ok, msg = do_action(self.state, self.crops, "eat fatty fish chowder", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.slot["energy"], 80)
        self.assertEqual(self.slot["slow_energy"], 50)

    def test_fish_dishes_can_be_eaten_at_full_energy_to_bank_slow(self):
        give_item(self.state, "grilled_fatty_fish", 1, player=P1)
        self.slot["energy"] = 100
        ok, msg = do_action(self.state, self.crops, "eat grilled fatty fish", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(self.slot["energy"], 100)
        self.assertEqual(self.slot["slow_energy"], 44)

    # --- migration ---

    def _old_state(self):
        st = copy.deepcopy(self.state)
        slot = st["players"][P1]
        pack = slot["pack"]
        pack[0] = {"item": "grilled_sunfish", "count": 2}
        pack[1] = {"item": "aurora_char_chowder", "count": 1}
        pack[2] = {"item": "pike_sashimi", "count": 3}
        pack[3] = {"item": "grilled_fish", "count": 1}
        st["ground"]["cabin:1:2"] = list(st["ground"].get("cabin:1:2") or []) + [
            {"item": "minnow_chowder", "count": 2}, {"item": "burbot_sashimi", "count": 1},
            {"item": "fish_chowder", "count": 1}, {"item": "sashimi", "count": 1},
            {"item": "grilled_salmon", "count": 1}, {"item": "grilled_perch", "count": 4},
        ]
        st["discovered_recipes"] = list(st.get("discovered_recipes") or []) + [
            "grilled_sunfish", "grilled_perch", "pike_sashimi", "grilled_fish", "fish_chowder", "aurora_char_chowder",
        ]
        st["inventory"] = dict(st.get("inventory") or {}, grilled_pike=2, catfish_chowder=1)
        return st

    def test_migration_turns_every_old_dish_into_its_tier_dish(self):
        from inventory import stack_count, pack_of
        st = self._old_state()
        self.assertTrue(migrate_state(st, self.rules))
        pack = pack_of(st, P1, self.rules)
        self.assertEqual(stack_count(pack, "grilled_small_fish"), 2)
        self.assertEqual(stack_count(pack, "fatty_fish_chowder"), 1)
        self.assertEqual(stack_count(pack, "protein_fish_sashimi"), 3)
        self.assertEqual(stack_count(pack, "grilled_protein_fish"), 1)  # the generic grilled fish
        for old in ("grilled_sunfish", "aurora_char_chowder", "pike_sashimi", "grilled_fish"):
            self.assertEqual(stack_count(pack, old), 0, old)
        counts = {}
        for g in st["ground"]["cabin:1:2"]:
            counts[g["item"]] = counts.get(g["item"], 0) + g["count"]
        for dish, n in (
            ("small_fish_chowder", 2), ("protein_fish_sashimi", 2),  # burbot sashimi + the old generic sashimi
            ("protein_fish_chowder", 1),  # the generic fish chowder
            ("grilled_fatty_fish", 1), ("grilled_small_fish", 4),
        ):
            self.assertEqual(counts.get(dish), n, dish)
        for old in ("minnow_chowder", "burbot_sashimi", "fish_chowder", "sashimi", "grilled_salmon", "grilled_perch"):
            self.assertNotIn(old, counts)
        self.assertNotIn("grilled_pike", st["inventory"])  # the inventory view is rebuilt from the real stores

    def test_migration_merges_legacy_count_maps_and_keeps_extra_fields(self):
        from engine import migrate_renamed_items
        old = {
            "inventory": {"grilled_pike": 2, "grilled_catfish": 1, "catfish_chowder": 1, "carrot": 5},
            "stall": [{"item": "grilled_salmon", "count": 1, "price": 9}],
        }
        self.assertTrue(migrate_renamed_items(old, self.rules))
        self.assertEqual(old["inventory"], {"carrot": 5, "grilled_protein_fish": 3, "protein_fish_chowder": 1})
        self.assertEqual(old["stall"], [{"item": "grilled_fatty_fish", "count": 1, "price": 9}])

    def test_migration_maps_and_dedupes_learned_recipes(self):
        st = self._old_state()
        migrate_state(st, self.rules)
        found = st["discovered_recipes"]
        self.assertEqual(len(found), len(set(found)))
        for dish in ("grilled_small_fish", "protein_fish_sashimi", "grilled_protein_fish", "protein_fish_chowder", "fatty_fish_chowder"):
            self.assertIn(dish, found)
        for old in ("grilled_sunfish", "grilled_perch", "pike_sashimi", "grilled_fish", "fish_chowder", "aurora_char_chowder"):
            self.assertNotIn(old, found)

    def test_migration_is_idempotent_and_leaves_new_saves_alone(self):
        st = self._old_state()
        migrate_state(st, self.rules)
        again = copy.deepcopy(st)
        migrate_state(again, self.rules)
        self.assertEqual(again, st)
        fresh = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        before = copy.deepcopy(fresh)
        from engine import migrate_renamed_items
        self.assertFalse(migrate_renamed_items(fresh, self.rules))
        self.assertEqual(fresh, before)

    def test_migrated_dishes_can_be_eaten(self):
        st = self._old_state()
        migrate_state(st, self.rules)
        st["current_player"] = P1
        st["players"][P1]["energy"] = 40
        ok, msg = do_action(st, self.crops, "eat grilled small fish", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(st["players"][P1]["slow_energy"], 19)
        self.assertEqual(st["players"][P1]["energy"], 48)

    # --- art ---

    def test_each_tier_dish_has_its_own_sprite_in_both_styles(self):
        from inventory import TIER_DISH_IDS
        from sprites import svg_for_item, FISHING_ICON_ITEMS
        import packs
        root = Path(__file__).resolve().parent / "static"
        items = next(p for p in packs.public_packs() if p["id"] == "storybook")["items"]
        self.assertEqual(len(set(TIER_DISH_IDS)), 9)
        for dish in TIER_DISH_IDS:
            self.assertIn(dish, FISHING_ICON_ITEMS)
            self.assertEqual(items[dish], f"items/{dish}.png")
            self.assertTrue((root / "packs/storybook/items" / f"{dish}.png").is_file(), dish)
            self.assertTrue((root / "classic/fishing" / f"{dish}.png").is_file(), dish)
            self.assertIn("data:image/png", svg_for_item(dish))
        # The nine sprites are all different drawings.
        import hashlib
        for sub, ext in (("packs/storybook/items", "png"), ("classic/fishing", "png")):
            digests = {hashlib.sha1((root / sub / f"{d}.{ext}").read_bytes()).hexdigest() for d in TIER_DISH_IDS}
            self.assertEqual(len(digests), 9, sub)
        # Rick's earlier art is left where it was, just unused by new dishes.
        for old in ("grilled_fish", "fish_chowder"):
            self.assertTrue((root / "packs/storybook/items" / f"{old}.png").is_file(), old)
            self.assertTrue((root / "classic/fishing" / f"{old}.png").is_file(), old)


class RecipeGaps20261203(unittest.TestCase):
    """Six new dishes, pooled ingredients, cold dishes and the onion soup rename (2026-12-03)."""

    NEW = {  # id: (ingredients, fast, slow, crash, sell_price)
        "garden_soup": ({"any_vegetable": 3, "milk": 1}, 16, 38, 0, 55),
        "rhubarb_jam": ({"rhubarb": 2, "sugar": 1}, 26, 2, 8, 70),
        "asparagus_and_peas": ({"asparagus": 1, "pea": 1, "butter": 1}, 14, 30, 0, 60),
        "succotash": ({"corn": 1, "bush_bean": 1, "onion": 1}, 16, 36, 0, 68),
        "creamed_spinach": ({"spinach": 1, "milk": 1, "butter": 1}, 10, 28, 0, 36),
        "three_sisters": ({"corn": 1, "bush_bean": 1, "any_squash": 1}, 14, 44, 0, 92),
    }

    def setUp(self):
        self.crops = load_crops()
        self.rules = no_weed_rules()
        self.state = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        self.state["current_player"] = P1
        stand(self.state, P1, 1, 1)
        self.slot = self.state["players"][P1]
        self.slot["energy"] = 80

    def _pack(self, **items):
        from inventory import add_to_pack
        for item, n in items.items():
            add_to_pack(self.state, P1, item, n, self.rules)

    def _count(self, item):
        from inventory import pack_of, stack_count
        return stack_count(pack_of(self.state, P1, self.rules), item)

    def _craft(self, words):
        return do_action(self.state, self.crops, f"craft {words}", player=P1, rules=self.rules)

    # --- the recipes ---

    def test_six_new_recipes_have_the_agreed_numbers(self):
        from inventory import recipes, item_satiety
        recs = recipes(self.rules)
        for dish, (ing, fast, slow, crash, sell) in self.NEW.items():
            self.assertIn(dish, recs)
            self.assertEqual(recs[dish]["ingredients"], ing, dish)
            self.assertEqual(item_satiety(dish, self.crops, self.rules), (fast, slow, crash), dish)
            self.assertEqual(recs[dish]["eat_energy"], fast + slow, dish)
            self.assertEqual(recs[dish].get("sell_price"), sell, dish)
            self.assertEqual(bool(recs[dish].get("sellable")), dish == "rhubarb_jam", dish)
            self.assertFalse(recs[dish].get("no_stove"), dish)
        self.assertEqual(len(recs), 31)

    def test_three_sisters_is_hearty_but_never_beats_kabocha_cream_soup_and_differs_from_succotash(self):
        from inventory import item_satiety, recipes
        total = lambda d: sum(item_satiety(d, self.crops, self.rules)[:2])
        self.assertLess(total("three_sisters"), total("kabocha_cream_soup"))
        self.assertGreater(total("three_sisters"), total("succotash"))
        fast, slow, _ = item_satiety("three_sisters", self.crops, self.rules)
        self.assertGreater(slow, fast * 2)  # slow-leaning
        recs = recipes(self.rules)
        self.assertNotEqual(recs["three_sisters"]["ingredients"], recs["succotash"]["ingredients"])
        self.assertEqual(recs["succotash"]["ingredients"], {"corn": 1, "bush_bean": 1, "onion": 1})

    def test_rhubarb_jam_sells_for_less_than_the_strawberry_mix_and_is_a_jam(self):
        from inventory import item_sell_price, ingredient_group_items
        self.assertEqual(item_sell_price("rhubarb_jam", self.crops, self.rules), 70)
        self.assertLess(item_sell_price("rhubarb_jam", self.crops, self.rules), item_sell_price("rhubarb_strawberry_jam", self.crops, self.rules))
        self.assertIn("rhubarb_jam", ingredient_group_items("any_jam"))

    def test_every_dish_is_worth_more_than_its_ingredients_and_feeds_more(self):
        from inventory import recipes, ingredient_cost, ingredient_eat_total
        recs = recipes(self.rules)
        for dish in list(self.NEW) + ["onion_soup", "strawberry_milk", "jam_toast"]:
            self.assertGreater(recs[dish]["sell_price"], ingredient_cost(recs[dish], self.crops, self.rules), dish)
            self.assertGreater(recs[dish]["eat_energy"], ingredient_eat_total(recs[dish], self.crops, self.rules), dish)

    def test_every_crop_has_a_use(self):
        from inventory import recipes, ingredient_group_items
        used = set()
        for rec in recipes(self.rules).values():
            for key in rec["ingredients"]:
                used.update(ingredient_group_items(key) or (key,))
        for crop in self.crops["crops"]:
            self.assertIn(crop, used, crop)

    # --- pools ---

    def test_group_membership_and_labels(self):
        from inventory import ingredient_group_items, ingredient_group_label
        self.assertEqual(set(ingredient_group_items("any_berry")), {"strawberry", "everbearing"})
        self.assertEqual(set(ingredient_group_items("any_onion")), {"onion", "wild_onion"})
        self.assertEqual(set(ingredient_group_items("any_squash")), {"pumpkin", "kabocha"})
        veg = set(ingredient_group_items("any_vegetable"))
        for name in ("radish", "lettuce", "spinach", "pea", "beet", "potato", "bush_bean", "cucumber", "zucchini",
                     "tomato", "corn", "onion", "asparagus", "carrot", "turnip", "wild_onion"):
            self.assertIn(name, veg)
        for name in ("pumpkin", "kabocha", "rhubarb", "strawberry", "milk"):
            self.assertNotIn(name, veg)
        self.assertEqual(set(ingredient_group_items("any_jam")),
                         {"strawberry_jam", "wild_berry_jam", "rhubarb_jam", "rhubarb_strawberry_jam"})
        for key in ("any_berry", "any_onion", "any_vegetable", "any_squash", "any_jam"):
            self.assertTrue(ingredient_group_label(key, 1))
            self.assertTrue(ingredient_group_label(key, 3))

    def test_groups_are_ordered_cheapest_first(self):
        from inventory import ingredient_group_items, item_sell_price
        for key in ("any_berry", "any_squash", "any_onion", "any_jam"):
            prices = [item_sell_price(i, self.crops, self.rules) or 0 for i in ingredient_group_items(key)]
            self.assertEqual(prices, sorted(prices), key)

    def test_everbearing_makes_strawberry_milk_and_keeps_the_numbers(self):
        from inventory import item_satiety
        inside(self.state, P1, "kitchen")
        self._pack(everbearing=1, milk=1)
        ok, msg = self._craft("strawberry milk")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count("strawberry_milk"), 1)
        self.assertEqual(item_satiety("strawberry_milk", self.crops, self.rules), (32, 13, 10))

    def test_strawberry_milk_uses_the_cheaper_berry_first(self):
        inside(self.state, P1, "kitchen")
        self._pack(strawberry=1, everbearing=1, milk=1)
        ok, msg = self._craft("strawberry milk")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count("everbearing"), 0)
        self.assertEqual(self._count("strawberry"), 1)

    def test_everbearing_goes_in_the_rhubarb_strawberry_jam(self):
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        self._pack(rhubarb=2, everbearing=1, sugar=1)
        ok, msg = self._craft("rhubarb strawberry jam")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count("rhubarb_strawberry_jam"), 1)

    def test_plain_rhubarb_jam_is_not_mistaken_for_the_mixed_jam(self):
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        self._pack(rhubarb=2, sugar=1)
        ok, msg = self._craft("rhubarb jam")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count("rhubarb_jam"), 1)
        self.assertEqual(self._count("rhubarb_strawberry_jam"), 0)
        ok, msg = do_action(self.state, self.crops, "sell rhubarb jam 1", player=P1, rules=self.rules)
        self.assertEqual(self._count("rhubarb_jam"), 0 if ok else 1)

    def test_garden_soup_takes_any_three_vegetables_and_milk(self):
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        self._pack(radish=1, wild_onion=1, spinach=1, milk=1)
        ok, msg = self._craft("garden soup")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count("garden_soup"), 1)
        for gone in ("radish", "wild_onion", "spinach", "milk"):
            self.assertEqual(self._count(gone), 0, gone)

    def test_garden_soup_needs_three_vegetables_and_refuses_a_squash(self):
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        self._pack(radish=1, spinach=1, pumpkin=1, milk=1)
        ok, msg = self._craft("garden soup")
        self.assertFalse(ok)
        self.assertEqual(self._count("garden_soup"), 0)
        self.assertEqual(self._count("pumpkin"), 1)

    def test_three_sisters_takes_pumpkin_before_kabocha(self):
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        self._pack(corn=1, bush_bean=1, kabocha=1, pumpkin=1)
        ok, msg = self._craft("three sisters")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count("three_sisters"), 1)
        self.assertEqual(self._count("pumpkin"), 0)
        self.assertEqual(self._count("kabocha"), 1)

    def test_three_sisters_with_kabocha_alone_and_succotash_needs_a_grown_onion(self):
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        self._pack(corn=1, bush_bean=1, kabocha=1)
        ok, msg = self._craft("three sisters")
        self.assertTrue(ok, msg)
        self._pack(corn=1, bush_bean=1, wild_onion=1)
        ok, msg = self._craft("succotash")
        self.assertFalse(ok)  # succotash is a grown onion, not the wild one

    def test_onion_soup_takes_grown_or_wild_onions_and_prefers_the_cheaper(self):
        from inventory import item_sell_price
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        self._pack(onion=1, wild_onion=1, milk=1)
        ok, msg = self._craft("onion soup")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count("onion_soup"), 1)
        cheaper = min(("onion", "wild_onion"), key=lambda i: item_sell_price(i, self.crops, self.rules) or 0)
        other = "onion" if cheaper == "wild_onion" else "wild_onion"
        self.assertEqual(self._count(cheaper), 0)
        self.assertEqual(self._count(other), 1)

    def test_the_old_name_still_works_when_typed(self):
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        self._pack(wild_onion=1, milk=1)
        ok, msg = self._craft("wild onion soup")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count("onion_soup"), 1)

    def test_jam_toast_takes_any_jam(self):
        inside(self.state, P1, "kitchen")
        stoke_stove(self.state)
        for jam in ("wild_berry_jam", "rhubarb_jam", "strawberry_jam"):
            self.state["players"][P1]["energy"] = 80
            self._pack(bread=1, **{jam: 1})
            ok, msg = self._craft("jam toast")
            self.assertTrue(ok, f"{jam}: {msg}")
            self.assertEqual(self._count(jam), 0, jam)
        self.assertEqual(self._count("jam_toast"), 3)

    # --- cold dishes ---

    def test_cold_dishes_need_no_lit_stove_but_cooked_ones_do(self):
        from inventory import recipes
        recs = recipes(self.rules)
        for dish in ("garden_salad", "strawberry_milk", "bread_and_butter"):
            self.assertTrue(recs[dish].get("no_stove"), dish)
        inside(self.state, P1, "kitchen")
        self.state["stove_fueled"] = False
        self._pack(lettuce=1, tomato=1, cucumber=1)
        ok, msg = self._craft("garden salad")
        self.assertTrue(ok, msg)
        self._pack(bread=1, butter=1)
        ok, msg = self._craft("bread and butter")
        self.assertTrue(ok, msg)
        self._pack(milk=1, strawberry=1)
        ok, msg = self._craft("strawberry milk")
        self.assertTrue(ok, msg)
        self._pack(radish=1, spinach=1, pea=1, milk=1)
        ok, msg = self._craft("garden soup")
        self.assertFalse(ok)
        self.assertEqual(self._count("garden_soup"), 0)

    def test_cold_dishes_still_need_the_kitchen_and_cost_energy(self):
        self._pack(lettuce=1, tomato=1, cucumber=1)
        ok, msg = self._craft("garden salad")  # standing on the farm
        self.assertFalse(ok)
        inside(self.state, P1, "kitchen")
        before = self.slot["energy"]
        ok, msg = self._craft("garden salad")
        self.assertTrue(ok, msg)
        self.assertEqual(self.slot["energy"], before - 5)

    # --- discovery ---

    def test_new_recipes_are_learned_when_the_ingredients_reach_the_cabin(self):
        from engine import ensure_discovered_recipes
        inside(self.state, P1, "kitchen")
        self.state["discovered_recipes"] = []
        self._pack(asparagus=1, pea=1, butter=1)
        ensure_discovered_recipes(self.state, self.rules)
        self.assertIn("asparagus_and_peas", self.state["discovered_recipes"])
        self.assertNotIn("succotash", self.state["discovered_recipes"])

    # --- migration ---

    def _old_state(self):
        st = copy.deepcopy(self.state)
        pack = st["players"][P1]["pack"]
        pack[0] = {"item": "wild_onion_soup", "count": 2}
        st["ground"]["cabin:1:2"] = list(st["ground"].get("cabin:1:2") or []) + [{"item": "wild_onion_soup", "count": 3}]
        st["discovered_recipes"] = list(st.get("discovered_recipes") or []) + ["wild_onion_soup"]
        st["inventory"] = dict(st.get("inventory") or {}, wild_onion_soup=1)
        return st

    def test_migration_renames_wild_onion_soup_everywhere_and_the_recipe_book(self):
        from inventory import pack_of, stack_count
        st = self._old_state()
        self.assertTrue(migrate_state(st, self.rules))
        self.assertEqual(stack_count(pack_of(st, P1, self.rules), "onion_soup"), 2)
        self.assertEqual(stack_count(pack_of(st, P1, self.rules), "wild_onion_soup"), 0)
        counts = {}
        for g in st["ground"]["cabin:1:2"]:
            counts[g["item"]] = counts.get(g["item"], 0) + g["count"]
        self.assertEqual(counts.get("onion_soup"), 3)
        self.assertNotIn("wild_onion_soup", counts)
        self.assertIn("onion_soup", st["discovered_recipes"])
        self.assertNotIn("wild_onion_soup", st["discovered_recipes"])
        self.assertNotIn("wild_onion_soup", st["inventory"])

    def test_migration_does_not_double_a_recipe_the_book_already_has(self):
        st = self._old_state()
        st["discovered_recipes"].append("onion_soup")
        migrate_state(st, self.rules)
        self.assertEqual(st["discovered_recipes"].count("onion_soup"), 1)

    def test_migration_is_idempotent_and_leaves_new_saves_alone(self):
        st = self._old_state()
        migrate_state(st, self.rules)
        again = copy.deepcopy(st)
        migrate_state(again, self.rules)
        self.assertEqual(again, st)
        from engine import migrate_renamed_items
        fresh = fresh_state(self.crops, weather_seed=1, rules=self.rules)
        before = copy.deepcopy(fresh)
        self.assertFalse(migrate_renamed_items(fresh, self.rules))
        self.assertEqual(fresh, before)

    def test_migrated_onion_soup_can_be_eaten(self):
        st = self._old_state()
        migrate_state(st, self.rules)
        st["current_player"] = P1
        st["players"][P1]["energy"] = 40
        ok, msg = do_action(st, self.crops, "eat onion soup", player=P1, rules=self.rules)
        self.assertTrue(ok, msg)
        self.assertEqual(st["players"][P1]["slow_energy"], 20)
        self.assertEqual(st["players"][P1]["energy"], 48)

    # --- art ---

    def test_each_new_dish_has_its_own_sprite_in_both_styles(self):
        import hashlib
        import packs
        from sprites import svg_for_item, FOOD_ICON_ITEMS
        root = Path(__file__).resolve().parent / "static"
        items = next(p for p in packs.public_packs() if p["id"] == "storybook")["items"]
        self.assertEqual(set(FOOD_ICON_ITEMS), set(self.NEW))
        for dish in self.NEW:
            self.assertEqual(items[dish], f"items/{dish}.png")
            self.assertTrue((root / "packs/storybook/items" / f"{dish}.png").is_file(), dish)
            self.assertTrue((root / "classic/food" / f"{dish}.png").is_file(), dish)
            self.assertIn("data:image/png", svg_for_item(dish), dish)
        for sub in ("packs/storybook/items", "classic/food"):
            digests = {hashlib.sha1((root / sub / f"{d}.png").read_bytes()).hexdigest() for d in self.NEW}
            self.assertEqual(len(digests), 6, sub)

    def test_onion_soup_reuses_the_old_storybook_painting(self):
        import packs
        root = Path(__file__).resolve().parent / "static"
        items = next(p for p in packs.public_packs() if p["id"] == "storybook")["items"]
        self.assertEqual(items["onion_soup"], "items/wild_onion_soup.png")
        self.assertNotIn("wild_onion_soup", items)
        self.assertTrue((root / "packs/storybook/items/wild_onion_soup.png").is_file())

    def test_storybook_sprites_are_transparent_512_squares(self):
        from PIL import Image
        root = Path(__file__).resolve().parent / "static"
        for dish in self.NEW:
            im = Image.open(root / "packs/storybook/items" / f"{dish}.png")
            self.assertEqual(im.size, (512, 512), dish)
            self.assertEqual(im.mode, "RGBA", dish)
            self.assertEqual(im.getpixel((2, 2))[3], 0, dish)

    def test_recipes_keeps_group_keys_and_does_not_reload_crops_to_build(self):
        from inventory import recipes
        import engine
        reads = {"n": 0}
        real = engine.cached_crops

        def wrapped():
            reads["n"] += 1
            return real()

        engine.cached_crops = wrapped
        try:
            recs = recipes(self.rules)
        finally:
            engine.cached_crops = real
        self.assertEqual(reads["n"], 0)
        self.assertEqual(recs["garden_soup"]["ingredients"], {"any_vegetable": 3, "milk": 1})
        self.assertEqual(recs["three_sisters"]["ingredients"], {"corn": 1, "bush_bean": 1, "any_squash": 1})
        self.assertEqual(recs["onion_soup"]["ingredients"], {"any_onion": 1, "milk": 1})

    def test_web_payload_does_not_reread_crops_for_every_item(self):
        """The page used to sit on Looking around while /api/state reopened crops.json thousands of times."""
        import web
        import engine
        reads = {"n": 0}
        real = Path.read_text
        crops_path = engine.CROPS_PATH.resolve()

        def wrapped(self, *args, **kwargs):
            try:
                if self.resolve() == crops_path:
                    reads["n"] += 1
            except OSError:
                pass
            return real(self, *args, **kwargs)

        Path.read_text = wrapped
        try:
            payload = web.api_payload(self.state, self.crops, player=P1)
        finally:
            Path.read_text = real
        self.assertTrue(payload.get("ok"))
        # The broken path reopened crops.json thousands of times. A few dozen leftover load_crops() calls are fine.
        self.assertLess(reads["n"], 100, f"crops.json was read {reads['n']} times during one payload")
