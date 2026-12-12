"""Regression checks against the read-only Android 1.1.6 snapshot."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.sword_links import build_sword_links, mountain_budget


class SwordLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        cls.sections, cls.checks = build_sword_links(db)

    def test_contract(self):
        json.dumps([self.sections, self.checks], allow_nan=False)
        self.assertEqual(sum(map(len, self.sections.values())), 970)
        for key, rows in self.sections.items():
            self.assertTrue(key.startswith("sword_"))
            for row in rows:
                self.assertIsInstance(row["name"], str)
                self.assertTrue(row["name"] and row["raw"] and row["applies"])
                self.assertEqual(row["source"], "Android APK 1.1.6")
                self.assertEqual(row["table"], key.replace("sword_", "tablesword"))
        self.assertEqual(len({c["table"] for c in self.checks}), 16)
        for c in self.checks:
            self.assertEqual(set(c), {"table", "source", "finding"})
            self.assertNotEqual(c["table"], "tableswordfitness")

    def test_order_and_budget(self):
        route = self.sections["sword_mountain"]
        self.assertEqual([x["step"] for x in route], list(range(1, 163)))
        self.assertEqual({x["way_id"] for x in route}, set(range(1, 163)))
        self.assertEqual((route[1]["way_id"], route[1]["npc"]), (10, "陨星道剑剑灵"))
        self.assertEqual([r["gate_level_id"] for r in route[::18]], list(range(2, 219, 27)))
        self.assertEqual(mountain_budget(self.sections, 17, 20), 5)
        self.assertEqual(mountain_budget(self.sections, 162, 162), 0)
        self.assertEqual(mountain_budget(self.sections, 0, 162), 810)
        self.assertEqual(route[-1]["cumulative_cost"], 810)
        for bounds in [(-1, 2), (20, 19), (0, 163)]:
            with self.assertRaises(ValueError):
                mountain_budget(self.sections, *bounds)

    def test_valley(self):
        valleys = self.sections["sword_valley"]
        self.assertEqual([x["gate_level_id"] for x in valleys], [1] + list(range(29, 219, 27)))
        self.assertEqual(valleys[6]["outputs"][-1]["name"], "鸿蒙防御残剑")
        conflicts = [x for x in self.sections["sword_broken"] if x["name_conflict"]]
        self.assertEqual([(x["item_id"], x["raw"]["_Name"]) for x in conflicts],
                         [(16209, "鸿蒙攻击残剑")])
        steps = self.sections["sword_valleystep"]
        self.assertEqual([x["raw"]["_Steps"] for x in steps], list(range(1, 21))*9)
        self.assertEqual([x["id"] for x in steps if x["name_conflict"]], list(range(41, 61)))
        self.assertEqual((steps[41]["valley"], steps[41]["scene"]), ("皇道剑冢", "雷"))
        self.assertEqual({r["scene"] for r in steps if r["raw"]["_Gua"] == 6}, {"风"})
        self.assertEqual(sum(len(x["candidates"]) for x in self.sections["sword_valleysence"]), 41)

    def test_spells_and_matrix(self):
        spells = self.sections["sword_spell"]
        self.assertEqual({(s["production_pct"], s["residual_pct"]) for s in spells}, {(3, 5)})
        self.assertEqual(Counter((s["exchange"]["currency"], s["exchange"]["amount"]) for s in spells),
                         {("剑印", 2500): 10, ("上品灵石", 30): 10})
        matrices = self.sections["sword_matrix"]
        for x in spells + matrices:
            self.assertEqual(x["raw"]["_PropID"], x["exchange"]["item_id"])
        for x in matrices[:18]:
            self.assertCountEqual(x["positions"], [n+"纹" for n in "天地雷风水火山泽"])
        self.assertEqual(matrices[18]["positions"], ["阳纹"]*8)
        self.assertEqual(matrices[19]["positions"], ["阴纹"]*8)
        self.assertEqual([x["raw"]["_Grade"] for x in self.sections["sword_matrixupgrade"]],
                         list(range(1, 10))*9)
