"""Compare final levels with an independent exhaustive enumeration of public APK examples."""
from copy import deepcopy
from fractions import Fraction
from itertools import product
import json
import unittest

from tools.planner import Catalog
from tools.skill_allocation import allocate_skills


def book(level, target=10, root=420, **extra):
    return dict(level=level, target=target, root_percent=root, **extra)


class AllocationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def plan(self, skills, budget, stat="防御", **args):
        return allocate_skills(self.cat, skills=skills, budget=budget, stat=stat, **args)

    def test_shared_budget_not_greedy_or_reused(self):
        skills = {n: book(6, 9) for n in ("天道心法", "灵寂心法", "魔月心法")}
        before = deepcopy(skills)
        # 灵寂七重的单位收益更高，但 180 的预算只够一项时魔月的总收益更高。
        one = self.plan(skills, 180, level_id=140)
        self.assertEqual((one["gain"], one["spent"]), (359, 180))
        self.assertEqual([s["name"] for s in one["steps"]], ["魔月心法"])
        both = self.plan(skills, 360, level_id=141)
        self.assertEqual((both["gain"], both["remaining"]), (635, 0))
        self.assertEqual(both["allocation"]["灵寂心法"]["to_level"], 6)
        self.assertEqual(skills, before)
        self.assertEqual(self.plan(dict(reversed(list(skills.items()))), 360, level_id=141), both)
        json.dumps(both, allow_nan=False)

    def test_tie_minimizes_cost(self):
        # 同为基础45的两本，七重需90、八重需270。
        result = self.plan({"灵寂心法": book(7, 8), "无为心法": book(6, 7)}, 270)
        self.assertEqual((result["gain"], result["spent"], result["remaining"]), (234, 90, 180))
        self.assertEqual(result["steps"][0]["name"], "无为心法")

    def test_rank_three_through_ten(self):
        skills = {"灵寂心法": book(3)}
        full = self.plan(skills, 1000000, level_id=1)
        self.assertEqual([x["level"] for x in full["steps"]], list(range(4, 11)))
        self.assertEqual([x["cost"] for x in full["steps"]], [9, 30, 60, 90, 270, 540, 1080])
        self.assertEqual((full["spent"], full["gain"]), (2079, 1638))
        self.assertEqual(self.plan(skills, 2078)["allocation"]["灵寂心法"]["to_level"], 9)
        for partial in (self.plan(skills, 0), self.plan({"灵寂心法": book(10)}, 1000)):
            self.assertEqual((partial["gain"], partial["steps"], partial["spent"]), (0, [], 0))

    def test_reverse_candidate_requires_exact_id(self):
        entry = book(6, 7, book_id=16569)
        r = self.plan({"乙巳心法": entry}, 90)
        self.assertEqual((r["gain"], r["allocation"]["乙巳心法"]["book_id"]), (224, 16569))
        for bad in (book(6, 7), book(10), book(6, 7, book_id=5690), book(6, 7, book_id=16570)):
            with self.assertRaises(ValueError):
                self.plan({"乙巳心法": bad}, 90)

    def test_stat_and_title_are_separate(self):
        result = self.plan({"青云诀": book(6, 7), "地元秘诀": book(6, 7)}, 180, "修速")
        self.assertEqual((result["stat"], result["gain"], result["spent"]), ("修炼速度", 520, 90))
        self.assertEqual(self.plan({"大禅诀": book(7, 8)}, 540, "攻击")["gain"], 375)
        with self.assertRaises(ValueError):
            self.plan({"大禅诀": book(7), "青云诀": book(7)}, 2000, "攻击")

    def test_rounding_scenario_and_independent_budgets(self):
        s = {"灵寂心法": book(7, 8)}
        ordinary = self.plan(s, 270)
        single = self.plan(s, 270, rounding="float32")
        self.assertEqual((ordinary["gain"], single["gain"]), (234, 233))
        self.assertEqual(ordinary["gain_scenarios"], {"decimal": 234, "float32": 233})
        self.assertEqual(ordinary["gain_scenarios"], single["gain_scenarios"])

    def test_seconds_exact_boundaries_and_override(self):
        a = self.plan({"灵寂心法": book(1, 2)}, 0.3, unit="seconds", seconds_per_cost=0.1)
        self.assertEqual((a["gain"], a["spent"], a["remaining"]), (234, 0.3, 0))
        scaled = self.plan({"灵寂心法": book(6, 7), "魔月心法": book(6, 7, seconds_per_cost=2)},
                           180, unit="seconds", seconds_per_cost=1.5)
        self.assertEqual((scaled["gain"], scaled["spent"], scaled["remaining"]), (234, 135, 45))

    def test_exhaustive_reference_four_known_books(self):
        # 独立列出旧包 #49、51、461、498 的首重数值和耗时，逐一枚举末重。
        table = [
            ("碧云心法", 44, 1, 3, 8, 420),
            ("灵寂心法", 45, 1, 5, 10, 380),
            ("天道心法", 53, 2, 6, 9, 180),
            ("魔月心法", 69, 2, 4, 9, 315),
        ]
        costs = [0, 0, 3, 6, 9, 30, 60, 90, 270, 540, 1080]
        for unit, rates in (("raw", [1, 1, 1, 1]), ("seconds", [0.1, 0.15, 0.3, 0.125])):
            skills, choices = {}, []
            for (name, base, rate, level, target, root), scale in zip(table, rates):
                skills[name] = book(level, target, root)
                if unit == "seconds":
                    skills[name]["seconds_per_cost"] = scale
                choices.append([
                    (base * end * (100+root)//100 - base * level * (100+root)//100,
                     rate * sum(costs[level+1:end+1]) * Fraction(str(scale)))
                    for end in range(level, target+1)])
            reference = [(sum(x[0] for x in row), -sum(x[1] for x in row))
                         for row in product(*choices)]
            for budget in range(0, 1801, 23):
                best = max(p for p in reference if -p[1] <= budget)
                actual = self.plan(skills, budget, unit=unit)
                self.assertEqual((actual["gain"], -Fraction(str(actual["spent"]))), best)
                self.assertEqual(sum(s["gain"] for s in actual["steps"]), actual["gain"])
                self.assertAlmostEqual(sum(s["cost"] for s in actual["steps"]), actual["spent"])
                for name, rec in actual["allocation"].items():
                    self.assertEqual([x["level"] for x in actual["steps"] if x["name"] == name],
                                     list(range(rec["from_level"]+1, rec["to_level"]+1)))

    def test_invalid_missing_or_unverified(self):
        skills = {"灵寂心法": book(6)}
        for kw in (dict(level_id=0), dict(level_id=142), dict(level_id=True), dict(unit="seconds"),
                   dict(unit="years"), dict(seconds_per_cost=1), dict(unit="seconds", seconds_per_cost=0),
                   dict(rounding="rounded"), dict(stat="攻击"), dict(stat="生命")):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.plan(skills, 300, **kw)
        for bad in ({}, {"不存在": book(1)}, {"灵寂心法": {"level": 6}}, {"天道心法": book(1, book_id=1)},
                    {"灵寂心法": book(1, active=True)}, {"灵寂心法": book(1, rounding="float32")},
                    {"灵寂心法": book(0)}, {"灵寂心法": book(7, 6)}, {"灵寂心法": book(7, 11)}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.plan(bad, 300)
        for budget in (True, -1, float("inf"), float("nan"), "10"):
            with self.assertRaises(ValueError):
                self.plan(skills, budget)
