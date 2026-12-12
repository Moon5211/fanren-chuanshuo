"""极乐界兑换、归墟古藤与各系统独立编号边界。"""
import json
from pathlib import Path
import sqlite3
import unittest

from tools.relic_links import build_relic_links, temple_budget, vine_progress


class RelicLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        cls.s, cls.c = build_relic_links(db)

    def test_sources(self):
        self.assertEqual(sum(map(len, self.s.values())), 2798)
        self.assertEqual(len({c["table"] for c in self.c}), 14)
        json.dumps([self.s, self.c], allow_nan=False)
        for key, rows in self.s.items():
            self.assertTrue(key.startswith("relic_"))
            self.assertIsInstance(rows, list)
            for r in rows:
                self.assertTrue(r["name"] and r["raw"] and r["applicability"])
                self.assertEqual(r["source"], "Android APK 1.1.6")

    def test_book_budget(self):
        books = self.s["relic_books"]
        self.assertEqual(temple_budget(books, 1, 10), dict(gold=10010, silver=9100))
        self.assertEqual(temple_budget(books, 1, 1, [12662, 12662, 12772]), dict(gold=400, silver=360))
        self.assertEqual(temple_budget(books, 10, 10), dict(gold=1672, silver=1520))
        for start, end in ((0, 1), (3, 2), (1, 11), (True, 2)):
            with self.assertRaises(ValueError):
                temple_budget(books, start, end)
        with self.assertRaises(ValueError):
            temple_budget(books[1:], 1, 1)

    def test_requests(self):
        tasks = self.s["relic_requests"]
        self.assertEqual(sum(bool(r["enemies"]) for r in tasks), 170)
        self.assertEqual([x["id"] for x in tasks[0]["enemies"]], [5811]*5)
        self.assertEqual(tasks[17]["material"], dict(id=766, name="朱雀果", count=100))
        self.assertEqual((tasks[-1]["gold"], tasks[-1]["silver"]), (0, 19))
        temples = self.s["relic_temples"]
        self.assertEqual(temples[0]["tasks_to_refining"], 50)
        self.assertEqual(temples[-1]["tasks_to_refining"], 46)
        self.assertEqual(temples[-1]["speed"], 132)

    def test_all_fastest_books_per_temple(self):
        temples = self.s["relic_temples"]
        self.assertEqual([len(t["highest_speed_books"]) for t in temples],
                         [2, 3, 4, 4, 3, 3, 6, 2, 3, 2])
        for t in temples:
            books = [b for b in self.s["relic_books"]
                     if b["raw"]["_Temple"] == t["raw"]["_ID"] and b["raw"]["_Type"] == 2]
            fastest = max(b["speed"] for b in books)
            expected = [b["name"] for b in books if b["speed"] == fastest]
            self.assertEqual(t["speed"], fastest)
            self.assertEqual(t["highest_speed_books"], expected)
            self.assertEqual(t["highest_speed_book"], expected[0])
        self.assertEqual(temples[0]["highest_speed_books"], ["烂陀炼体诀卷六", "烂陀炼体诀卷八"])

    def test_vine(self):
        vine = self.s["relic_vine"]
        self.assertEqual([r["progress"] for r in vine if r["mature"]], list(range(54, 541, 54)))
        self.assertEqual(vine_progress(53, 54)["usable"], 1)
        self.assertEqual(vine_progress(54, 107)["usable"], 0)
        self.assertEqual(vine_progress(0, 540)["defence"], 3000)
        self.assertEqual(vine_progress(0, 540, 19)["attack"], 300)
        self.assertEqual(vine_progress(0, 540, 20)["usable"], 0)
        for args in ((0, 541), (5, 4), (0, 10, 21)):
            with self.assertRaises(ValueError):
                vine_progress(*args)

    def test_distinct_progressions(self):
        self.assertEqual(self.s["relic_tower"][50]["raw"]["_MapID"], 2)
        self.assertEqual(self.s["relic_tower"][-1]["enemy"]["name"], "第500层封印魔神")
        self.assertEqual(self.s["relic_tower_source"][27]["raw"]["_Integrity"], "1")
        self.assertEqual(self.s["relic_pools"][27]["raw"]["_stars"], 27)
        self.assertEqual(self.s["relic_lairs"][81]["enemy"]["name"], "第1层开皇劫兽")
        self.assertEqual(self.s["relic_caves"][0]["formation"]["_Name"], "三才阵")
        self.assertEqual(self.s["relic_caves"][0]["guard"]["name"], "守护傀儡")

    def test_item_directions(self):
        row = self.s["relic_destruction"][-1]
        self.assertEqual(row["payment"], dict(id=12199, name="龙族秘藏", count=99))
        self.assertEqual(row["output"], dict(id=34, name="灵石", count=1))
        self.assertEqual([x["points"] for x in self.s["relic_cauldron"][-1]["pills"]], [90,90,450])
        self.assertEqual(self.s["relic_hall"][-1]["upgrade_material"], "玄黄母气")
        self.assertTrue(all(r["reward"] is None for r in self.s["relic_demon_abyss"]))


if __name__ == "__main__":
    unittest.main()
