"""三宗配置、异名与塔层边界。"""
import json
from pathlib import Path
import sqlite3
import unittest

from tools.clan_links import build_clan_links, tower_rewards


class ClanLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        cls.s, cls.c = build_clan_links(db)

    def test_contract(self):
        json.dumps([self.s, self.c], allow_nan=False)
        self.assertEqual(sum(map(len, self.s.values())), 1605)
        self.assertEqual(len({x["table"] for x in self.c}), 20)
        for key, rows in self.s.items():
            self.assertTrue(key.startswith("clan_"))
            for r in rows:
                self.assertTrue(r["name"] and r["raw"] and r["applicability"])
                self.assertEqual(r["source"], "Android APK 1.1.6")

    def test_lectures_and_heads(self):
        self.assertEqual(self.s["clan_schools"][0]["boss"]["_Name"], "宵雨道人")
        lectures = self.s["clan_lectures"]
        self.assertEqual(len(lectures), 310)
        self.assertEqual(lectures[0]["points"], 246)
        self.assertEqual([(x["sect"], x["raw"]["_ID"]) for x in lectures if x["art_id"] is None],
                         [("神宗", 43), ("神宗", 110)])
        self.assertEqual(len(self.s["clan_competition"]), 18)

    def test_towers(self):
        rows = self.s["clan_towers"]
        trial, fairy, god = "tablegangshilian", "tablegangxiandaota", "tablegodgangxiandaota"
        self.assertEqual(tower_rewards(rows, trial, 0, 100)[34], 162000)
        self.assertEqual(tower_rewards(rows, fairy, 0, 200)[34], 2480000)
        self.assertEqual(tower_rewards(rows, god, 0, 400)[668], 230000)
        self.assertEqual(tower_rewards(rows, fairy, 199, 200), {2989: 1})
        self.assertEqual(tower_rewards(rows, trial, 33, 33), {})
        for a, b in ((0, 101), (-1, 1), (3, 2)):
            with self.assertRaises(ValueError):
                tower_rewards(rows, trial, a, b)
        with self.assertRaises(ValueError):
            tower_rewards(rows[1:], trial, 0, 2)

    def test_spells_and_exchange(self):
        self.assertEqual(len(self.s["clan_spells"]), 192)
        self.assertEqual(self.s["clan_spell_exchange"][18]["spell"]["_ID"], 104)
        self.assertEqual(len(self.s["clan_god_spells"]), 114)
        routes = self.s["clan_exchanges"][-2:]
        self.assertEqual([(r["cost"][0]["id"], r["cost"][0]["count"]) for r in routes],
                         [(1424, 2), (219, 200)])
        self.assertEqual(len(self.s["clan_exchanges"][6]["cost"]), 3)

    def test_library_and_formation(self):
        self.assertEqual(sum(x["stone_once_each"] for x in self.s["clan_library"]), 2580000)
        self.assertEqual(sum(len(x["arts"]) for x in self.s["clan_inheritance"]), 45)
        shared = [r for r in self.s["clan_formations"] if r["fairy_id"]]
        self.assertEqual(len(shared), 39)
        self.assertTrue(all(r["cost_raw"]*2 == r["fairy_cost_raw"] for r in shared))
        self.assertTrue(any(r["raw"]["_Level"] != r["raw"]["_Pinji"] for r in shared))


if __name__ == "__main__":
    unittest.main()
