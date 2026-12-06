import random
import unittest

from tools.combat import Actor, Effect, compare_plans, duel, evaluate, minimum_stat
from tools.economy import production_budget, project_yields
from tools.inner_training import route


class CombatTests(unittest.TestCase):
    def test_historical_phys_element_penetration_and_jitter(self):
        skill = Effect("木伤", "damage", 1, flat=40, element="木", penetration=10)
        hero = Actor(100, 10, 200, effects=[skill])
        enemy = Actor(0, 40, 500, resist={"木":25})
        result = duel(hero, [enemy], random.Random(5), profile="historical",
                      physical_jitter=(3, 3), round_limit=1)
        self.assertEqual(result["damage_done"], 88)

    def test_cumulative_exclusive_and_baseline_independent(self):
        effects = [Effect("甲", "damage", 1, flat=20), Effect("乙", "damage", 1, flat=30)]
        hero = Actor(10, 1, 200, effects=effects)
        enemy = Actor(0, 0, 400)
        self.assertEqual(duel(hero, [enemy], random.Random(0), proc_mode="cumulative", round_limit=1)["damage_done"], 20)
        self.assertEqual(duel(hero, [enemy], random.Random(0), round_limit=1)["damage_done"], 60)

    def test_pet_follows_owner_and_bypasses_defense(self):
        pet = Actor(30, 0, 100)
        hero = Actor(10, 0, 100, speed=3)
        enemy = Actor(200, 50, 31, speed=2)
        self.assertFalse(duel(hero, [enemy], random.Random(0), round_limit=1, pet=pet)["win"])
        self.assertTrue(duel(hero, [enemy], random.Random(0), round_limit=1,
                             profile="candidate", pet=pet)["win"])

    def test_pet_damage_runs_its_own_defense_calculation(self):
        hero = Actor(100, 50, 100)
        pet = Actor(20, 10, 50)
        enemy = Actor(10, 30, 200)
        outcome = duel(hero, [enemy], random.Random(0), pet=pet, round_limit=1)
        self.assertEqual(outcome["damage_done"], 71)

    def test_elemental_skill_replaces_basic_and_caps_uses(self):
        skill = Effect("木术", "damage", 1, flat=80, hits=2, max_triggers=1,
                       element="木", replaces_basic=True)
        hero = Actor(50, 100, 100, effects=[skill])
        foe = Actor(10, 20, 250, resist={"木": 10})
        outcome = duel(hero, [foe], random.Random(1), round_limit=2)
        self.assertEqual(outcome["damage_done"], 170)

    def test_wave_health_and_round_scope(self):
        hero = Actor(100, 0, 80)
        foes = [Actor(45, 0, 150, speed=1)] * 2
        self.assertFalse(duel(hero, foes, random.Random(0))["win"])
        hero = Actor(100, 0, 100)
        self.assertFalse(duel(hero, foes, random.Random(0), round_limit=2, carry_hp=False)["win"])
        self.assertTrue(duel(hero, foes, random.Random(0), round_limit=2, round_scope="wave", carry_hp=False)["win"])

    def test_no_probability_for_uncalibrated_trials(self):
        hero, foe = Actor(10, 0, 100, crit_rate=.5), Actor(0, 0, 100)
        self.assertEqual(evaluate(hero, [foe], trials=40, seed=63), evaluate(hero, [foe], trials=40, seed=63))
        self.assertIsNone(evaluate(hero, [foe], trials=40)["win_probability"])

    def test_minimum_and_talisman_cost(self):
        hero, foe = Actor(10, 0, 11), Actor(10, 0, 42, speed=1)
        self.assertEqual(minimum_stat(hero, [foe], "attack", 100), 42)
        plans = compare_plans(hero, [foe], [{"name": "无符", "cost": 0},
                              {"name": "低档", "defense": 8, "cost": 1},
                              {"name": "高档", "defense": 10, "cost": 2}])
        self.assertEqual(plans["lowest_cost_scenario_plan"]["talisman"]["name"], "低档")

    def test_control_heal_and_reduction(self):
        skills = [Effect("晕", "stun", 1, max_triggers=1),
                  Effect("疗", "heal", 1, flat=10),
                  Effect("盾", "reduction", 1, flat=.5)]
        result = duel(Actor(10, 0, 100, effects=skills), [Actor(20, 0, 100)],
                      random.Random(0), round_limit=3)
        self.assertEqual(result["damage_taken"], 20)
        self.assertEqual(result["remaining_hp"], 90)


class EconomyTests(unittest.TestCase):
    def test_inner_route_uses_incremental_gain_and_existing_levels(self):
        rows = [{"id": 40, "name":"真元", "effect":"修炼速度提高{0}点", "max_level":5,
                 "costs":[100,200,300,400,500], "gain_per_level_linear_scenario":10}]
        result = route(rows, [(40, 3, 5)], 100, breakthrough=1000)
        self.assertEqual(result["cost"], 900)
        self.assertEqual(result["gain_by_effect"]["修炼速度提高{0}点"], 20)
        self.assertEqual(result["payback_seconds_at_final_increment"], 225)
        self.assertGreater(result["breakthrough_delay_seconds"], 0)

    def test_unknown_sample_and_production_deficit(self):
        result = project_yields({"a": 40}, 20, 10, keep={"a": 4}, conversion={"a": 3, "b": 1})
        self.assertEqual(result["converted_subtotal"], 48)
        self.assertEqual(result["missing_conversion_or_sample"], ["b"])
        self.assertEqual(production_budget({"a": 3}, 4, {"a": 10}, 600)["deficit"], {"a": 2})
