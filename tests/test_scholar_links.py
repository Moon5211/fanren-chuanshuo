"""独立验证三类资源、百子与儒圣书阁。"""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.scholar_links import build_scholar_links, scholar_budget


class ScholarLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        db = sqlite3.connect((root / "凡人传说.sqlite3").as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        cls.s, cls.c = build_scholar_links(db)
        cls.books = [r for r in cls.s["scholar_shop"] if "income_id" in r]

    def test_contract(self):
        json.dumps([self.s, self.c], allow_nan=False, sort_keys=True)
        self.assertEqual(sum(map(len, self.s.values())), 540)
        self.assertEqual(len(self.c), 23)
        self.assertEqual(len({x["table"] for x in self.c}), 23)
        for x in self.c:
            self.assertTrue(x["table"].startswith("tablerusheng") and x["finding"])
            self.assertNotEqual(x["table"], "tablerushengbaoku")
        for key, rows in self.s.items():
            self.assertTrue(key.startswith("scholar_"))
            self.assertIsInstance(rows, list)
            for r in rows:
                self.assertTrue(r["name"] and r["raw"] and r["applicability"])
                self.assertEqual(r["source"], "Android APK 1.1.6")

    def test_favor(self):
        sages = self.s["scholar_sages"]
        self.assertEqual(len(sages), 180)
        self.assertEqual(len({g["hobby_id"] for s in sages for g in s["gifts"]}), 22)
        self.assertEqual([x["name"] for x in sages[0]["gifts"]], ["玉笔", "佳酿", "仙茶", "棋谱"])
        self.assertEqual(sages[-1]["favor_ids"], [28, 29, 30])
        self.assertEqual(Counter(r["threshold"] for r in self.s["scholar_favor"]),
                         {40: 10, 70: 10, 100: 10})
        self.assertEqual([x["count"] for x in self.s["scholar_favor"][-1]["rewards"]], [2000, 300])
        self.assertEqual(self.s["scholar_dialogue"][0]["favor_raw"], [5, 7])

    def test_book_links(self):
        books = self.s["scholar_books"]
        self.assertEqual(len(books), 80)
        self.assertEqual([p["raw"]["_ID"] for p in books[0]["parts"]], [1, 11, 21])
        self.assertEqual(sum(p["hall"] is None for b in books for p in b["parts"]), 30)
        self.assertEqual(books[-1]["raw"]["_Grade"], 10)
        self.assertEqual(books[-1]["parts"][0]["raw"]["_Level"], 8)
        self.assertEqual([b["book_id"] for b in self.books], list(range(71, 81)))

    def test_prices_and_production(self):
        shop = self.s["scholar_shop"]
        self.assertEqual([(c["name"], c["count"]) for c in shop[0]["cost"]],
                         [("儒道法则", 160), ("愿力", 10000)])
        self.assertEqual(shop[4]["travel_reward_pct"], 20)
        self.assertEqual(shop[4]["cost"][0]["count"], 150)
        self.assertEqual({r["income_id"] for r in self.books}, set(range(17804, 17814)))
        self.assertEqual(sum(r["per_century"] for r in self.books), 5400)
        self.assertEqual(sum(r["hp"] for r in self.books), 45000)
        self.assertEqual(self.s["scholar_origin"][0]["luck_steps"][0][1], 0)
        self.assertEqual(self.s["scholar_origin"][1]["luck_steps"][0][1], 1)

    def test_budget(self):
        rows = self.s["scholar_academies"]
        self.assertEqual(len(rows), 21)
        self.assertEqual([rows[j]["example"]["centuries"] for j in (0, -1)], [2, 8])
        cost = {x["id"]: x["count"] for x in rows[0]["cost"]}
        stock = dict.fromkeys(cost, 10000)
        self.assertEqual(scholar_budget(cost, stock, self.books, 0)["centuries"], 0)
        stock.update({17804: 460, 17805: 459})
        partial = scholar_budget(cost, stock, self.books, 199)
        self.assertEqual(partial["buy"], [17843])
        self.assertEqual(partial["uncovered"], [17804])
        self.assertIsNone(partial["centuries"])
        self.assertEqual(scholar_budget(cost, stock, self.books, 200)["centuries"], 2)
        with self.assertRaises(ValueError):
            scholar_budget(cost, {}, self.books, 1000)
        with self.assertRaises(ValueError):
            scholar_budget(cost, stock, self.books, -1)

    def test_debate(self):
        rewards = self.s["scholar_debate"]
        self.assertEqual(len(rewards), 13)
        self.assertEqual(rewards[-1]["raw"]["_Score"], 4200)
        self.assertEqual([x["count"] for x in rewards[-1]["rewards"]], [800]*10)
        questions = self.s["scholar_questions"]
        self.assertEqual(Counter(len(q["answer_ids"]) for q in questions), {4: 108, 0: 60})
        self.assertTrue(all(q["correct_id"] is None for q in questions))
        self.assertIsNone(self.s["scholar_inscriptions"][-1]["insight_id"])
        self.assertEqual(sum(len(x["attributes"]) for x in self.s["scholar_sayings"]), 180)


if __name__ == "__main__":
    unittest.main()
