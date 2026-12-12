"""Check the ancestral grounds tables against each other and the item text."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.hermit_links import build_hermit_links, hermit_budget, token_options, totem_progress


class HermitLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        cls.db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only = ON")
        cls.sections, cls.checks = build_hermit_links(cls.db)
        cls.sites = cls.sections["hermit_sites"]
        cls.offers = cls.sections["hermit_offers"]

    def test_projection_and_evidence(self):
        expected = {r[0] for r in self.db.execute(
            "SELECT source_table FROM apk_catalog WHERE source_table LIKE 'tabledemonbase%'")}
        self.assertEqual({r["table"] for r in self.checks}, expected | {"tabletutengchild", "tabletutengmain"})
        self.assertTrue(all(r["source"] == "Android APK 1.1.6" and r["finding"] for r in self.checks))
        self.assertTrue(all(k.startswith("hermit_") for k in self.sections))
        self.assertTrue(all(row["name"] for value in self.sections.values() for row in value))
        json.dumps(self.sections, allow_nan=False)
        self.assertEqual(self.db.total_changes, 0)

    def test_guard_positions_and_cross_nest_predecessors(self):
        self.assertEqual(Counter(x["area"] for x in self.sites), {"祖龙山": 9, "凤凰巢": 9, "麒麟洞": 9})
        dragon = [p for x in self.sites if x["area"] == "祖龙山" for p in x["positions"]]
        self.assertEqual((len(dragon), len({p["npc_id"] for p in dragon})), (117, 36))
        self.assertEqual((dragon[0]["name"], dragon[0]["guard"]), ("山脚观龙台", "第一龙峰山腰镇守"))
        self.assertEqual([p["npc_id"] for p in dragon[9:13]], [14628, 14629, 14630, 14631])
        nests = [p for x in self.sites if x["area"] == "凤凰巢" for p in x["positions"]]
        self.assertEqual([x["prior_id"] for x in nests], list(range(90)))
        self.assertIsNone(nests[0]["prior_name"])
        self.assertEqual((nests[10]["name"], nests[10]["prior_name"]), ("第一座紫凤子巢", "第十座青凤子巢"))
        self.assertEqual(nests[-1]["npc_id"], 14753)
        self.assertNotIn("attack", nests[0])

    def test_origins_and_entry_item(self):
        entry, origins = self.sections["hermit_origins"]
        self.assertEqual((entry["name"], entry["item_id"]), ("妖界祖庭信物", 16398))
        self.assertEqual(origins["degrees_raw"], list(range(101)))
        self.assertEqual(len(origins["veins"]), 10)
        caves = [x for x in self.sites if x["area"] == "麒麟洞"]
        self.assertEqual([c["repair_item_id"] for c in caves], list(range(16432, 16441)))
        self.assertEqual(caves[0]["extra_exploration_token"], "麒麟信物")
        self.assertEqual(caves[-1]["origin"], "始麒麟本源")
        self.assertEqual(caves[-1]["repair_item"], "始麒麟道源")
        self.assertNotIn("repair_cost", caves[-1])

    def test_event_slots_are_counts_only(self):
        orders = self.sections["hermit_orders"]
        self.assertEqual(len(orders), 30)
        self.assertEqual(len({tuple(x["sequence"]) for x in orders}), 30)
        for r in orders:
            self.assertEqual(len(r["sequence"]), 100)
            self.assertEqual({k: v["count"] for k, v in r["events"].items()},
                             {"一无所获": 20, "遭遇": 60, "秘境": 20})
            self.assertEqual(Counter(r["sequence"]), {v["event_id"]: v["count"] for v in r["events"].values()})
            self.assertNotIn("drop_rate", r)

    def test_totem_coverage_ignores_duplicates(self):
        rows = self.sections["hermit_totems"]
        self.assertEqual(len(rows), 27)
        self.assertEqual([i for r in rows for i in r["page_ids"]], list(range(1, 901)))
        report = totem_progress(rows, [1, 2, 1, 300, 301, 900])
        self.assertEqual(sum(t["owned"] for t in report), 5)
        self.assertEqual((report[0]["name"], report[0]["missing"]), ("蒲牢", list(range(3, 21))))
        self.assertEqual((report[9]["main"], report[9]["scripture"], report[9]["owned"]),
                         ("元凤道藏", "凤凰经", 1))
        self.assertEqual(report[-1]["missing"], list(range(851, 900)))
        with self.assertRaises(ValueError):
            totem_progress(rows, [901])

    def test_spirits_bags_and_guaranteed_shard(self):
        self.assertEqual(len(self.sections["hermit_matrix"]), 3)
        for matrix in self.sections["hermit_matrix"]:
            self.assertEqual(sorted(matrix["spirit_boost_percent_text"].values()), [5, 8, 10, 20])
            self.assertEqual([r["grade"] for r in matrix["grades"]], list(range(11)))
        bags = self.sections["hermit_bags"]
        self.assertEqual([b["guaranteed_shard"] for b in bags], ["龙灵碎晶", "凤灵碎晶", "麒灵碎晶"])
        for bag in bags:
            self.assertEqual(sorted(bag["percent_from_text"].values()), [5, 15, 80])
            self.assertEqual(bag["exchange_shard_count"], 10)
            self.assertEqual(bag["expected_energy_if_all_exchanged"], 125)
            self.assertEqual(self.offers[bag["shard_offer_id"] - 1]["name"], bag["exchange_spirit"])

    def test_alternate_token_cost_and_period_limit(self):
        self.assertEqual(len(self.offers), 24)
        plan = token_options(self.offers, "龙族信物", 4, {"龙族信物": 1, "祖龙石": 200, "上品灵石": 10})
        self.assertEqual((plan["needed"], plan["eligible_centuries"]), (3, 4))
        self.assertEqual([x["times"] for x in plan["options"] if x["covered"]], [{1: 2, 4: 1}])
        self.assertEqual(token_options(self.offers, "麒麟信物", 21)["options"], [])
        self.assertTrue(token_options(self.offers, "凤族信物", 1, {"凤族信物": 1})["options"][0]["covered"])
        with self.assertRaises(ValueError):
            token_options(self.offers, "妖界祖庭信物", 1)

    def test_basket_shared_currency_and_limits(self):
        budget = hermit_budget(self.offers, {"4": 2, 13: 1, 5: 1}, {"上品灵石": 25})
        self.assertEqual(budget["cost"], {"上品灵石": 65})
        self.assertEqual(budget["shortfall"], {"上品灵石": 40})
        self.assertEqual(budget["received"], {"龙族信物": 2, "龙族祖灵": 1, "凤族信物": 1})
        conversion = hermit_budget(self.offers, {16: 1, 17: 2, 18: 3})
        self.assertEqual(conversion["received"], {"祖龙之气": 1400})
        for invalid in ({7: 2}, {1: -1}, {2: 1.5}, {1: 2, "1": 1}, {1: True}, {25: 1}):
            with self.assertRaises(ValueError):
                hermit_budget(self.offers, invalid)
