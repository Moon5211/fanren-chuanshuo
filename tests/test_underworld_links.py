"""Regression checks against the read-only Android 1.1.6 tables."""
import json
from pathlib import Path
import sqlite3
import unittest

from tools.underworld_links import build_underworld_links


class UnderworldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        cls.groups, cls.checks = build_underworld_links(db)

    def test_contract(self):
        json.dumps((self.groups, self.checks), allow_nan=False)
        self.assertEqual(len({c["table"] for c in self.checks}), 17)
        for c in self.checks:
            self.assertEqual(set(c), {"table", "source", "finding"})
            self.assertEqual(c["source"], "Android APK 1.1.6")
        for key, rows in self.groups.items():
            self.assertTrue(key.startswith("underworld_"))
            self.assertIsInstance(rows, list)
            for row in rows:
                self.assertIsInstance(row["name"], str)
                self.assertTrue(row["raw"] and row["applies"] and row["table"])

    def test_guard_scope(self):
        gate, = self.groups["underworld_entry"]
        self.assertEqual((gate["raw"]["_NPC"], gate["name"]), (3638, "冥界之门守卫"))
        self.assertEqual((gate["success_net_cost"], gate["failure_net_cost"]), (0, 20000))
        self.assertIn("灵石全额退还", gate["raw"]["_Word3"])
        self.assertIn(gate["failure_lock"], gate["raw"]["_Word3"])
        regions = self.groups["underworld_regions"]
        self.assertEqual(len(regions), 19)
        self.assertEqual(regions[0]["same_number_map"], "梵度天北域")
        self.assertEqual([a["_ID"] for a in regions[0]["areas"]], [1173, 1174, 1175, 1176])
        for region in regions:
            self.assertEqual(len(region["areas"]), 4)
            for area in region["areas"]:
                self.assertTrue(area["_BossName"].startswith(region["name"]))

    def test_gate_links(self):
        roads = self.groups["underworld_roads"]
        orders = self.groups["underworld_orders"]
        self.assertEqual((len(roads), len(orders)), (10, 200))
        for i, road in enumerate(roads, 1):
            self.assertEqual(road["npc"], road["raw"]["_Name"] + "镇守鬼王")
            self.assertEqual([(x["id"], x["quantity"]) for x in road["reward"]],
                             [(16001+i, 1), (16013, 40+10*i), (16014, 195+50*i), (34, 5000+5000*i)])
            self.assertEqual(road["token"]["_ID"], 16001+i)
            self.assertEqual([x["raw"]["_ID"] for x in orders if i in x["gate_ids"]],
                             list(range(1, i*20+1)))
            self.assertEqual([r["_Degree"] for r in road["spirits"]], [1, 25, 50, 75, 100])
            self.assertTrue(all(road["raw"]["_Name"] in r["_Name"] for r in road["spirits"]))
        events={r["raw"]["_ID"]:r for r in self.groups["underworld_events"]}
        self.assertEqual(set(events),set(range(1,21)))
        self.assertIn("通缉犯", events[8]["raw"]["_Text1"])
        self.assertEqual(events[5]["fields_used"],[0,1,6,7])
        self.assertEqual(events[20]["fields_used"],[0,1,2,5])

    def test_books_and_bridge(self):
        books = self.groups["underworld_books"]
        self.assertEqual(len(books), 30)
        for b in books:
            self.assertEqual(b["name"], b["book"]["_Name"] + "残页")
            self.assertIn(b["book"]["_Name"], b["fragment"]["_Desc"])
        bridge = self.groups["underworld_bridge"]
        self.assertEqual([(r["raw"]["_Steps"], r["rule"]["_ID"]) for r in bridge],
                         [(5*i, i) for i in range(1, 21)])
        self.assertEqual(bridge[-1]["npc"], "酆都大帝法则身")

    def test_exchange_limits(self):
        offers = self.groups["underworld_exchanges"]
        self.assertEqual(len(offers), 39)
        self.assertTrue(all(len(r["output"]) == 1 for r in offers))
        self.assertEqual(offers[31]["full_cost"][0]["quantity"], 4000)
        self.assertEqual(offers[31]["item"]["_Name"], "轮回符")
        seal = offers[-3]
        self.assertEqual((seal["full_output"], seal["item"]["_UseLimit"]), (15, 30))
        self.assertEqual(seal["full_cost"][0]["quantity"], 300)
        self.assertEqual(offers[-1]["cost"][0]["name"], "轮回丹")
        self.assertEqual(offers[-1]["full_output"], 30)

    def test_soup_opportunity_cost(self):
        options = self.groups["underworld_budgets"]
        self.assertEqual(len(options), 10)
        self.assertEqual(options[0]["alternative_crystals"], 95)
        self.assertEqual(options[5]["alternative_crystals"], 570)
        self.assertEqual(options[6]["alternative_crystals"], 647)
        self.assertEqual(options[-1]["alternative_crystals"], 797)
        self.assertEqual(options[-1]["alternative_left"]["忘川露"], 51)
        self.assertEqual(options[-1]["permanent_gain"], {"攻击":1000, "防御":1000, "生命":5000})

    def test_milestones(self):
        rows = self.groups["underworld_reincarnation"]
        self.assertEqual(len(rows), 42)
        for dao in range(1, 7):
            group = [r for r in rows if r["world"]["_ID"] == dao]
            self.assertEqual([r["additional_lives"] for r in group], [10, 20, 20, 50, 50, 100, 250])
            for r in group:
                self.assertEqual(r["world"]["_Open"], int(dao in (2, 3)))
                self.assertIn("金仙", r["power"]["_Desc"])
                self.assertEqual(r["reward"][1]["name"], "轮回真意")
                self.assertIn(str(r["raw"]["_Condition"]) + "世", r["name"])


if __name__ == "__main__":
    unittest.main()
