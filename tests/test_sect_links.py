"""独立核对 Android 1.1.6 的三宗关联和预算边界。"""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.sect_links import build_sect_links, sect_budget


class SectLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        cls.db = db
        cls.sections, cls.checks = build_sect_links(db)

    def test_sources(self):
        json.dumps([self.sections, self.checks], allow_nan=False)
        self.assertEqual({k: len(v) for k, v in self.sections.items()},
                         dict(sect_tasks=30, sect_orders=258, sect_practice=20, sect_promotion_plans=15))
        self.assertEqual(len(self.checks), 9)
        self.assertEqual({c["table"] for c in self.checks},
                         {"table" + p + k for p in ("gang", "fairygang", "godgang")
                          for k in ("task", "order", "practice")})
        for rows in self.sections.values():
            for r in rows:
                self.assertTrue(r["name"].startswith(r["sect"]) and r["raw"])
                self.assertEqual(r["source"], "Android APK 1.1.6")

    def test_orders(self):
        rows = self.sections["sect_orders"]
        by_id = {(r["sect"], r["raw"]["_TaskID"]): r for r in rows}
        self.assertEqual(len(by_id), len(rows))
        self.assertNotIn(("神宗", 1024), by_id)
        self.assertEqual(Counter(r["category"] for r in rows), {"交物": 57, "计时": 191, "关联对手": 10})
        self.assertEqual(by_id["凡宗", 1001]["material"], dict(id=65, name="清灵草", count=50))
        self.assertEqual(by_id["仙宗", 1001]["category"], "计时")
        self.assertIsNone(by_id["仙宗", 1051]["condition_duty"])
        self.assertEqual(by_id["凡宗", 1064]["opponent"], "袭扰妖王")
        self.assertEqual(by_id["神宗", 1062]["contribution"], 200)
        for r in rows:
            for key in ("extra_orders", "completion_limit", "time_unit"):
                self.assertIsNone(r[key])

    def test_order_duty_conflicts(self):
        orders = {(r["sect"], r["raw"]["_TaskID"]): r for r in self.sections["sect_orders"]}
        for i in (1065, 1066):
            row = orders["凡宗", i]
            self.assertEqual(row["condition_duty"], "宗门供奉")
            self.assertIn("长老", row["raw"]["_Desc"])
            self.assertIn("长老", row["duty_conflict"])
            self.assertIsNone(orders["仙宗", i]["duty_conflict"])
        self.assertIsNone(orders["神宗", 1054]["duty_conflict"])  # 明写长老或供奉
        self.assertEqual(Counter(r["sect"] for r in orders.values() if r["duty_conflict"]),
                         {"凡宗": 2, "仙宗": 13, "神宗": 1})

    def test_school_lists(self):
        listed = {(r["sect"], r["raw"]["_TaskID"]): {x["name"] for x in r["listed_schools"]}
                  for r in self.sections["sect_tasks"]}
        self.assertEqual([len(listed[s, 1009]) for s in ("凡宗", "仙宗", "神宗")], [20, 18, 9])
        self.assertEqual(listed["仙宗", 1010], {"星帝宗", "天玑宗", "神禾宗"})
        self.assertEqual(listed["神宗", 1010], {"太一殿", "南极宫"})
        for sect, name in (("仙宗", "问道宗"), ("神宗", "太初殿")):
            self.assertNotIn(name, listed[sect, 1009])
            self.assertNotIn(name, listed[sect, 1010])
            self.assertIn(name, listed[sect, 1008])

    def test_recommended_tasks_per_school(self):
        prefixes = {"凡宗": (1, "gang"), "仙宗": (2, "fairygang"), "神宗": (3, "godgang")}
        for plan in self.sections["sect_promotion_plans"]:
            kind, prefix = prefixes[plan["sect"]]
            rank = plan["current_rank"]
            recommended = {t["id"] for t in plan["tasks"]}
            self.assertTrue(recommended)
            if kind in (2, 3) and rank == 5:
                self.assertEqual(recommended, {1007, 1008})
                self.assertEqual(plan["contribution"], 20)
            schools = {}
            for school, task, income in self.db.execute(
                    f"SELECT g._id,t._TaskID,t._Contribute FROM apk_tablegang g "
                    f"JOIN apk_table{prefix}task t ON instr(','||g._tasks||',', ','||t._TaskID||',')>0 "
                    "WHERE g._type=? AND t._NeedLevel=? AND t._LianDanLevel=0 AND t._LianQiLevel=0",
                    (kind, rank)):
                schools.setdefault(school, {})[task] = income
            self.assertEqual(len(schools), {1: 20, 2: 24, 3: 17}[kind])
            for incomes in schools.values():
                self.assertEqual(max(incomes.values()), plan["contribution"])
                self.assertTrue(recommended <= incomes.keys())
                self.assertTrue(all(incomes[t] == plan["contribution"] for t in recommended))

    def test_tasks_and_practice(self):
        tasks = {(r["sect"], r["raw"]["_TaskID"]): r for r in self.sections["sect_tasks"]}
        self.assertEqual(tasks["凡宗", 1004]["smith"], "二品炼器师")
        self.assertEqual(tasks["凡宗", 1008]["alchemist"], "四品炼丹师")
        self.assertIsNone(tasks["仙宗", 1004]["smith"])
        self.assertEqual(tasks["神宗", 1010]["contribution"], 25)
        effects = {(r["sect"], r["raw"]["_Level"]): r["effect_raw"]
                   for r in self.sections["sect_practice"]}
        self.assertNotIn(("凡宗", 1), effects)
        self.assertEqual(effects["凡宗", 7], effects["仙宗", 1])
        self.assertEqual(effects["仙宗", 7], effects["神宗", 1])

    def test_plans(self):
        plans = {(p["sect"], p["current_rank"]): p for p in self.sections["sect_promotion_plans"]}
        self.assertEqual({k[1] for k in plans}, set(range(1, 6)))
        self.assertEqual(plans["凡宗", 3]["contribution"], 9)
        self.assertEqual(plans["凡宗", 3]["example"]["settlements_to_reserve"], 56)
        self.assertEqual(plans["凡宗", 1]["exchange_raw"]["_MaxTimes"], 2)
        fairy = plans["仙宗", 1]
        self.assertEqual(fairy["reserve_with_one"], 1500)
        self.assertEqual(fairy["example"]["settlements_with_one"], 150)
        self.assertEqual(fairy["salary_after"], [dict(id=34, name="灵石", count=20000)])
        self.assertEqual(plans["神宗", 5]["token"], "神宗令牌")

    def test_budget(self):
        self.assertEqual(sect_budget(1499, 1000, 10, 500, 3)["exchanges_now"], 0)
        exact = sect_budget(1300, 1000, 10, 500, 3, settled_bonus=200)
        self.assertEqual((exact["exchanges_now"], exact["settlements_with_one"]), (1, 0))
        self.assertEqual(sect_budget(4000, 1000, 10, 500, 2)["exchanges_now"], 2)
        self.assertIsNone(sect_budget(4000, 1000, 10, 500, 0)["settlements_with_one"])
        for value in (-1, True, 0.5):
            with self.assertRaises(ValueError):
                sect_budget(0, 1000, 10, 500, value)


if __name__ == "__main__":
    unittest.main()
