"""Historical activity checks, including an independent match to pet supplies."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.legacy_links import build_legacy_links

ROOT = Path(__file__).resolve().parents[1]


class LegacyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = sqlite3.connect((ROOT/"凡人传说.sqlite3").as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        cls.groups, cls.checks = build_legacy_links(db)

    def test_scope(self):
        json.dumps((self.groups, self.checks), allow_nan=False)
        tables = set()
        for group, rows in self.groups.items():
            self.assertTrue(group.startswith("legacy_"))
            self.assertIsInstance(rows, list)
            for r in rows:
                self.assertIsInstance(r["name"], str)
                self.assertIn("旧包", r["applies"])
                self.assertTrue(r["raw"])
                tables.add(r["table"])
        self.assertEqual(len(tables), 21)
        self.assertEqual(tables, {c["table"] for c in self.checks})
        for c in self.checks:
            self.assertEqual(set(c), {"table","source","finding"})
            self.assertEqual(c["source"], "Android APK 1.1.6")

    def test_pet_parity(self):
        expected = {}
        for path in (ROOT/"data/decision/pet_supplies").glob("*.json"):
            for row in json.loads(path.read_text(encoding="utf8")):
                for trade in row["historical_events"]:
                    if trade["table"] in ("tablechunjietreasure", "tablemaytreasure"):
                        expected[trade["table"], trade["id"]] = (
                            row["id"], trade["quantity"], trade["time_raw"], trade["cost"])
        actual = {}
        for r in self.groups["legacy_trades"]:
            product, = r["output"]
            if product["item_id"] in (1946, 1947):
                actual[r["table"], r["raw"]["_ID"]] = (
                    product["item_id"], product["quantity"], r["time_raw"], r["cost"])
        self.assertEqual(len(actual), 4)
        self.assertEqual(actual, expected)

    def test_tokens_and_limits(self):
        trades = self.groups["legacy_trades"]
        self.assertEqual(len(trades), 48)
        for a, b in zip(trades[:19], trades[19:38]):
            self.assertEqual(a["output"], b["output"])
            self.assertEqual(a["time_raw"], b["time_raw"])
            self.assertIsNone(a["limit_raw"])
            self.assertEqual(a["raw"]["_Need"].replace("17814","17896"), b["raw"]["_Need"])
        offers = [r for r in self.groups["legacy_budgets"] if r["per_trade"]["item_id"] == 12893]
        self.assertEqual([r["token"]["item_id"] for r in offers], [17814,17896,17790])
        self.assertEqual([r["arithmetic_trades"] for r in offers], [3,3,3])
        self.assertEqual([r["capped_output"] for r in offers], [None,None,2])
        self.assertEqual(offers[-1]["capped_remainder"], 1)
        self.assertEqual(self.groups["legacy_yandao"][0]["reward"]["item_id"], 17814)
        self.assertEqual([r["limit_raw"] for r in trades[40:42]], [2,1])

    def test_day_columns(self):
        for r in self.groups["legacy_gifts"]:
            self.assertEqual(len(r["daily"]), 3 if r["table"] == "tableyuanchungift" else 7)
            if r["raw"]["_ID"] == 1:
                self.assertEqual(len(r["total"]), 1)
                self.assertEqual(r["total"][0]["quantity"], len(r["daily"]))
        meeting = self.groups["legacy_meeting"]
        self.assertEqual(len(meeting), 35)
        for i, r in enumerate(meeting):
            key = str(i%5+1)
            self.assertEqual(r["raw"]["_ID"], i//5+1)
            self.assertEqual(r["raw"]["_Need"+key].rstrip(";"),
                             f"{r['condition_type']},{r['condition_value']}")
            self.assertTrue(r["reward"])
        self.assertEqual(meeting[-1]["condition_value"], 201)

    def test_books_and_goods(self):
        self.assertEqual([r["raw"]["_Price"] for r in self.groups["legacy_books"]], [0,100]*3)
        for r in self.groups["legacy_books"]:
            self.assertEqual(len(r["books"]), 6)
            self.assertTrue(all(x["quantity"] == 1 for x in r["books"]))
        for i, r in enumerate(self.groups["legacy_ancient"]):
            self.assertEqual(r["name"], r["item"]["_Name"])
            self.assertEqual(r["initial_exp"], 1000+50*(i//3)+100*(i%3))
        for r in self.groups["legacy_dao_treasure"]:
            self.assertEqual(r["raw"]["_DyNum"], 2)

    def test_years_separate_from_recharge(self):
        years = self.groups["legacy_years"]
        self.assertEqual(len(years), 28)
        self.assertEqual(sum(r["additional_years"] for r in years), 100000)
        self.assertEqual({x["item_id"]:x["quantity"] for x in years[4]["cumulative"]},
                         {38:5,24:5,115:50})
        self.assertEqual([r["raw"]["_Need"] for r in self.groups["legacy_recharge_rewards"]],
                         [100,500,3000,10000,50000,100000])
        for r in self.groups["legacy_recharge"]:
            raw = r["raw"]
            self.assertEqual(raw["_Number"], raw["_Gold"])
            self.assertEqual(raw["_Number"], raw["_Rmb"])
            self.assertNotIn("cumulative", r)

    def test_log_scope(self):
        self.assertEqual(Counter(r["raw"]["_Type"] for r in self.groups["legacy_scholar"]),
                         {1:100, 2:30})
        self.assertEqual(len(self.groups["legacy_discussion_logs"]), 57)
        self.assertEqual(len(self.groups["legacy_scroll"]), 3)
        for i, r in enumerate(self.groups["legacy_discussion"]):
            self.assertEqual(r["raw"], {"_ID":1+10*i, "_Times":10+5*i})
