"""Independent checks on the Android 1.1.6 read-only snapshot."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.divine_links import build_divine_links, statue_budget


class DivineLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        cls.db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only=ON")
        cls.s, cls.checks = build_divine_links(cls.db)

    def test_contract(self):
        json.dumps([self.s, self.checks], allow_nan=False)
        self.assertEqual(sum(map(len, self.s.values())), 1640)
        audited = {c["table"] for c in self.checks}
        self.assertEqual(len(audited), 13)
        for c in self.checks:
            self.assertEqual(set(c), {"table", "source", "finding"})
            self.assertTrue(c["finding"])
            self.assertEqual(c["source"], "Android APK 1.1.6")
        for section, rows in self.s.items():
            self.assertTrue(section.startswith("divine_"))
            for r in rows:
                self.assertIn(r["table"], audited)
                self.assertEqual(r["source"], "Android APK 1.1.6")
                self.assertIsInstance(r["name"], str)
                self.assertTrue(r["name"] and r["raw"] and r["applies"])

    def test_routes_against_raw_edges(self):
        lines = {(r["_Map"], r["_Route"]): r for r in self.db.execute(
            "SELECT * FROM apk_tableshenzangline")}
        covered = set()
        encounters = self.s["divine_encounters"]
        self.assertEqual({e["id"] for e in encounters}, set(range(1, 181)))
        for e in encounters:
            mid, path = e["raw"]["_Map"], e["path"]
            self.assertEqual(path[0], 1)
            forks = []
            for a, b in zip(path, path[1:]):
                raw = lines[mid, a]["_Act"].strip(";").split(";")
                self.assertIn(str(b), raw)
                if len(raw) > 1:
                    forks.append([a, b])
            self.assertEqual(e["forks"], forks)
            self.assertEqual(lines[mid, path[-1]]["_Jyuan"], e["id"])
            covered.update((mid, p) for p in path)
        self.assertEqual(covered, set(lines))
        self.assertEqual(len(covered), 1800)
        self.assertEqual(encounters[2]["forks"], [[4, 10], [13, 14], [19, 25]])
        self.assertEqual(encounters[2]["rod"]["item_id"], 16299)
        self.assertEqual(encounters[-1]["rod"]["name"], "中极藏珠阁北域阵杵")

    def test_map_and_npc_links(self):
        for m in self.s["divine_maps"]:
            self.assertEqual(m["exploration_book"]["extra_progress_per_visit"], 1)
            self.assertEqual((m["resources"], m["opponents"], m["matrices"]), (6, 6, 8))
            self.assertEqual([k["use"] for k in m["keys"]], ["藏宝楼", "悟道崖阵法"])
        gods = self.s["divine_gods"]
        self.assertEqual(len({g["npc"]["npc_id"] for g in gods}), 810)
        self.assertEqual(Counter(g["raw"]["_SgID"] for g in gods), {i: 81 for i in range(1, 11)})
        self.assertEqual([g["rank"] for g in gods], list(range(1, 10))*90)
        self.assertEqual(gods[-1]["npc"]["level_name"], "准圣9阶")

    def test_statue_costs(self):
        self.assertEqual(statue_budget(self.s, 1, 1, 23, 11), dict(
            gold="阳神道金", required=22, missing=11,
            gains=dict(attack=19800, defense=19800, hp=99000)))
        self.assertEqual(statue_budget(self.s, 2, 11, 13, 4), dict(
            gold="阴神道金", required=2, missing=0,
            gains=dict(attack=1800, defense=1800, hp=9000)))
        self.assertEqual(statue_budget(self.s, 2, 23, 23)["required"], 0)
        for args in [(0, 1, 23), (1, 1, 24), (1, 3, 2), (2, 1, 2, -1)]:
            with self.assertRaises(ValueError):
                statue_budget(self.s, *args)
        for r in self.s["divine_statues"]:
            self.assertEqual(r["offer_indices"], [2, 5] if r["type"] == 1 else [1, 4])
            self.assertEqual(r["quantity"], int(r["grade"] < 23))

    def test_opening_shop_growth(self):
        a, b = self.s["divine_opening"]
        self.assertEqual([len(a["materials"]), len(b["materials"])], [7, 5])
        self.assertEqual((b["faith"], b["karma"]), (15000000, 15000000))
        book = self.s["divine_shop"][2]
        self.assertEqual(book["costs"], [dict(item_id=1694, name="上品灵石", quantity=150)])
        self.assertEqual(book["effect"], dict(exploration_bonus_pct=10, extra_daily_free_challenge=1))
        self.assertEqual([r["raw"]["_Level"] for r in self.s["divine_luck"]],
                         [0] + list(range(1, 28))*10)
        self.assertIsNone(self.s["divine_luck"][-1]["next_id"])
        self.assertEqual([r["next_gain_li"] for r in self.s["divine_lands"]],
                         list(range(1500, 5001, 500)) + [None])
        self.assertEqual(Counter(x["side"] for x in self.s["divine_laws"]), {"阳神": 6, "阴神": 6})
        for key in ["divine_treasures", "divine_wonders"]:
            self.assertTrue(all(r["upgrade_item"] == dict(item_id=17923, name="神道原石", quantity=None)
                                for r in self.s[key]))
            self.assertEqual({r["cap"] for r in self.s[key]}, {18})
