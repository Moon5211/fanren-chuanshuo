"""Use published catalog rows and synthetic actors only."""
import json
import unittest
from pathlib import Path

from tools.combat import Actor, apply_talisman, compare_plans


class TalismanAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1] / "data"
        paths = json.loads((root / "latest.json").read_text("utf-8"))["indexes"]["talisman_stat_buffs"]
        cls.rows = [row for path in paths for row in json.loads((root / path).read_text("utf-8"))]
        cls.by_id = {row["item_id"]: row for row in cls.rows}

    def test_all_catalog_stats_and_no_mutation(self):
        self.assertEqual(len(self.rows), 216)
        self.assertEqual(len(self.by_id), len(self.rows))
        hero = Actor(19, 41, 93, speed=11, resist={"木": 17}, crit_rating=7, dodge_rating=9)
        flat = {"攻击": "attack", "防御": "defense", "生命": "hp", "速度": "speed"}
        for row in self.rows:
            with self.subTest(item=row["item_id"]):
                before = row.copy()
                stat, points = row["stat"], row["points"]
                if stat in flat:
                    buffed = apply_talisman(hero, row)
                    self.assertEqual(buffed, apply_talisman(hero, {flat[stat]: points}))
                elif stat in ("暴击", "闪避"):
                    attr = "crit" if stat == "暴击" else "dodge"
                    with self.assertRaisesRegex(ValueError, "rate delta"):
                        apply_talisman(hero, row)
                    buffed = apply_talisman(hero, {**row, attr + "_rate_delta": 0.25})
                    self.assertEqual(getattr(buffed, attr + "_rate"), 0.25)
                    self.assertEqual(getattr(buffed, attr + "_rating"), getattr(hero, attr + "_rating") + points)
                else:
                    element = stat[0]
                    buffed = apply_talisman(hero, row)
                    self.assertEqual(buffed.resist, {**hero.resist, element: hero.resist.get(element, 0) + points})
                    self.assertEqual(hero.resist, {"木": 17})
                self.assertEqual(row, before)
                self.assertEqual(apply_talisman(hero, row, pvp=True), hero)
                self.assertEqual(apply_talisman(hero, dict(row, active=False)), hero)

    def test_fifth_grade_alternatives_and_disabled_plans(self):
        hero, foe = Actor(1, 0, 10), Actor(8, 0, 3, speed=1)
        attack, defense = self.by_id[5049], self.by_id[5050]
        self.assertEqual(apply_talisman(hero, attack), Actor(23001, 0, 10))
        self.assertEqual(apply_talisman(hero, defense), Actor(1, 23000, 10))
        plans = [{"name": "无符", "cost": 0}, attack, defense, dict(defense, active=False)]
        result = compare_plans(hero, [foe], plans)
        self.assertEqual([p["scenario_wins"] for p in result["plans"]], [0, 1, 1, 0])
        self.assertFalse(result["plans"][-1]["applied"])
        self.assertTrue(result["plans"][1]["activation_unverified"])
        self.assertIsNone(result["lowest_cost_scenario_plan"])
        for plan in compare_plans(hero, [foe], plans, pvp=True)["plans"]:
            self.assertFalse(plan["applied"])
            self.assertEqual(plan["scenario_wins"], 0)

    def test_recommend_only_active_priced_rows_or_bare_plan(self):
        hero, foe = Actor(5, 0, 10), Actor(1, 0, 2)
        row = self.by_id[5050]
        for item in (dict(row, active=True), dict(row, cost=0), dict(row, cost=0, active=False)):
            self.assertIsNone(compare_plans(hero, [foe], [item])["lowest_cost_scenario_plan"])
        priced = dict(row, active=True, cost=0)
        result = compare_plans(hero, [foe], [priced])
        self.assertEqual(result["lowest_cost_scenario_plan"]["talisman"], priced)
        bare = {"name": "无符", "cost": 0}
        result = compare_plans(hero, [foe], [priced, bare], pvp=True)
        self.assertEqual(result["lowest_cost_scenario_plan"]["talisman"], bare)

    def test_reject_unknown_malformed_and_double_counted_effects(self):
        hero = Actor(1, 0, 10)
        row = self.by_id[5049]
        bad = [None, [row], {"attakc": 10}, {"stat": "攻击"}, {"points": 10},
               {"item_id": 5049}, {"crit_rating": -1, "crit_rate_delta": 0.1},
               dict(row, stat="减伤"), dict(row, stat=[]), dict(row, attack=23000),
               dict(row, defense=1, stacking_confirmed=True), dict(row, active="false"),
               dict(row, duration_game_years=0), dict(row, applies_to_pvp="false"),
               dict(self.by_id[5004], crit_rate_delta=.2), dict(self.by_id[5006], crit_rate_delta=2)]
        for value in (-1, 0, True, 3.5, "23000", None, float("nan")):
            bad.append(dict(row, points=value))
        for entry in bad:
            with self.subTest(entry=entry):
                with self.assertRaises(ValueError):
                    apply_talisman(hero, entry)
                with self.assertRaises(ValueError):
                    compare_plans(hero, [hero], [entry])

    def test_legacy_stack_requires_confirmation_for_recommendation(self):
        hero, foe = Actor(1, 0, 1), Actor(5, 0, 5, speed=0)
        pair = {"attack": 10, "defense": 10, "speed": 2, "cost": 1}
        with self.assertRaises(ValueError):
            apply_talisman(hero, pair)
        with self.assertRaises(ValueError):
            compare_plans(hero, [foe], [dict(pair, stacking_confirmed=False)])
        hypothetical = compare_plans(hero, [foe], [pair])
        self.assertTrue(hypothetical["plans"][0]["stacking_unverified"])
        self.assertIsNone(hypothetical["lowest_cost_scenario_plan"])
        chosen = compare_plans(hero, [foe], [dict(pair, stacking_confirmed=True)])
        self.assertEqual(chosen["lowest_cost_scenario_plan"]["scenario_wins"], 1)
