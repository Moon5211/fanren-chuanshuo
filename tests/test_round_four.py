import random
import unittest

from tools.boss_gap import project
from tools.combat import Actor, Effect, duel
from tools.combat_validation import assess_layers
from tools.development import compare_treasures, inner_options, pill_option, rank_options


class CalibrationTests(unittest.TestCase):
    def test_signed_window_nonbreak_and_lethal_truncation(self):
        hero = Actor(120, 100, 100)
        target = Actor(98, 100, 1000)
        trace = duel(hero, [target], random.Random(21), round_limit=25, profile="calibrated", trace=True)
        landed = [hit["uncapped_damage"] for hit in trace["events"] if hit["actor"] == "player"]
        self.assertLess(min(landed), 20)
        self.assertGreater(max(landed), 20)
        self.assertTrue(all(15 <= n <= 25 for n in landed))
        self.assertTrue(all(1 <= hit["uncapped_damage"] <= 5 for hit in trace["events"] if hit["actor"] == "enemy"))
        self.assertEqual(trace["outcome"], "timeout")
        doomed = duel(Actor(5, 2, 4), [target], random.Random(21),
                      profile="calibrated", trace=True)
        self.assertEqual(doomed["outcome"], "death")
        self.assertTrue(doomed["events"][-1]["hp_capped"])
        self.assertEqual(doomed["events"][-1]["damage"], 4)

    def test_elemental_critical_can_be_toggled(self):
        spell = Effect("test", "damage", 1, flat=20, element="火")
        hero = Actor(120, 100, 100, crit_rate=1, effects=[spell])
        target = Actor(1, 100, 1000)
        kwargs = {"round_limit": 1, "profile": "calibrated", "physical_jitter": (0, 0)}
        self.assertEqual(duel(hero, [target], random.Random(0), **kwargs)["damage_done"], 60)
        self.assertEqual(duel(hero, [target], random.Random(0), element_crit_multiplier=2, **kwargs)["damage_done"], 80)

    def test_screenshot_deduplication_and_partial_fit(self):
        row = {"id": "attack-1", "layer": "L1", "net_physical_base": 100, "observed": [95,105]}
        sample = {"id": "a", "battle_id": "battle", "split": "calibration", "observations": [row]}
        copy = dict(sample, id="b")
        result = assess_layers([sample, copy])["calibration"]["L1"]
        self.assertEqual(result["battle_count"], 1)
        self.assertEqual(result["profiles"]["calibrated"]["samples"], 1)
        self.assertEqual(result["profiles"]["calibrated"]["full_interval_coverage"], 1)
        self.assertEqual(result["profiles"]["historical"]["full_interval_coverage"], 0)
        with self.assertRaises(ValueError):
            assess_layers([sample, dict(copy, split="validation")])


class PlanningTests(unittest.TestCase):
    def test_timeout_output_and_death_defense_are_distinct(self):
        primary = {"enemy_remaining_hp": 600, "effective_player_per_action": 95,
                   "effective_pet_per_action": 5}
        lost = dict(primary, outcome="death", regular_incoming=100, final_hit_loss=50, assumed_action_cap=50)
        self.assertFalse(project(lost, {}, 20)["conditional_pass"])
        self.assertTrue(project(lost, {"defense_delta": 25}, 20)["conditional_pass"])
        timeout = dict(primary, outcome="timeout")
        self.assertEqual(project(timeout, {"defense_delta": 25}, 20)["remaining_gap"], 600)
        self.assertTrue(project(timeout, {"effective_player_gain": 30}, 20)["conditional_pass"])
        self.assertIsNone(project(timeout, {"effective_player_gain": 30, "defense_delta": -25}, 20)["conditional_pass"])

    def test_upgrade_cost_reserve_and_distinct_efficiency_units(self):
        tiers = [{"rank": "A", "purple_pill_count": 2, "purple_pill_tier": 7, "lotus_reduction_years": 10},
                 {"rank": "B", "purple_pill_count": 3, "purple_pill_tier": 7, "lotus_reduction_years": 12,
                  "upgrade_liquid": 25}]
        output = compare_treasures(tiers, {"purple_bottle": 1, "lotus": 1},
            liquid=40, income_per_day=2, days_to_unlock=7, stockpile_target=40, pill_xp={7:100})
        bottle, lotus = output["one_step_options"].values()
        self.assertEqual(bottle["days_after_unlock_until_reserve"], 5.5)
        self.assertEqual(bottle["extra_xp_per_liquid_per_claim"], 4)
        self.assertEqual(lotus["extra_game_years_per_liquid_per_claim"], 0.08)
        self.assertIsNone(lotus["queue_seconds_saved_per_day"])

    def test_known_inventory_and_inner_levels(self):
        recipe = {"safe_use_count": 50, "stat": "攻击", "points": 40, "ingredients": {"草": 120}}
        pill = pill_option(recipe, 40, {"草":200}, {"草":{"per_day":500}},
                           real_seconds_per_pill=1200)
        self.assertEqual(pill["gain"], {"攻击":400})
        self.assertEqual(pill["completion_days_if_perfect_overlap"], 2)
        items = [{"id":10,"name":"test","unlock_level_id":1,"max_level":2,
                   "costs":[100,10000],"effect":"防御提高","gain_per_level_linear_scenario":50}]
        rows = inner_options(items,{"rate_per_tick":10,"balance":10000,"levels":{"10":1},"realm_level_id":1})
        self.assertEqual(rows[0]["cost"]["修为"],10000)
        self.assertEqual(rank_options(rows, {"防御":2})[1]["ranked"][0]["score"],100)
