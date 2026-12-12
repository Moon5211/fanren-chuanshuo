"""Preserve the distinction between area templates, title challenges and merit tasks."""
from collections import Counter
from pathlib import Path
import sqlite3
import unittest

from tools.guard_linkage import add_guard_links
from tools.planner import Catalog


class GuardLinkageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.db = sqlite3.connect((root / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only = ON")
        cls.guards = Catalog().get("region_guards")
        cls.before = {g["name"]: g["attack_reference"] for g in cls.guards}
        groups = {"region_guards": cls.guards}
        cls.audit = add_guard_links(cls.db, groups)
        cls.merit = groups["merit_opponents"]

    def test_all_template_sets_are_named_not_scheduled(self):
        self.assertEqual(len(self.guards), 268)
        ids = set()
        for guard in self.guards:
            templates = guard["area_templates"]
            self.assertEqual(len(templates), 4)
            self.assertEqual({n[:-2] for n in templates}, {guard["boss"][:-2]})
            self.assertEqual(len({n["level"] for n in templates.values()}), 1)
            self.assertEqual(templates[guard["boss"]]["picture"], guard["boss_picture_id"])
            self.assertEqual(templates[guard["boss"]]["id"], guard["boss_npc_id"])
            self.assertEqual(guard["attack_reference"], self.before[guard["name"]])
            self.assertEqual(guard["source_image"], 15)
            self.assertTrue(all(guard[k] is None for k in ("hp", "defense", "waves")))
            ids.update(n["id"] for n in templates.values())
        self.assertEqual(ids, set(range(353, 1425)))
        self.assertEqual({r["table"] for r in self.audit},
                         {"tablemap", "tablenpc", "tablethreeworldgongcaodian"})

    def test_same_level_does_not_imply_same_attack(self):
        by_name = {g["name"]: g for g in self.guards}
        south = by_name["始皇天南域"]
        self.assertEqual((south["map_id"], south["boss_picture_id"], south["boss_npc_id"]),
                         (1099, 2, 1219))
        self.assertEqual(south["area_templates"]["始皇天南域魔物"]["id"], 951)
        self.assertIn("极乐界东域魔王", by_name["极乐魔界东域"]["area_templates"])
        same_level = [g for g in self.guards if g["area_templates"][g["boss"]]["level"] == 79]
        self.assertEqual(sorted(g["attack_reference"] for g in same_level), [226810, 229516, 232223])
        with self.assertRaisesRegex(ValueError, "Inconsistent guard map"):
            add_guard_links(self.db, {"region_guards": [dict(south, boss="始皇天北域妖王")]})

    def test_task_reference_counts_preserve_original_lists(self):
        self.assertEqual(len(self.merit), 338)
        self.assertEqual(len({r["task_id"] for r in self.merit}), 137)
        expected = Counter()
        for task_id, raw in self.db.execute("SELECT _TaskID,_Npcs FROM apk_tablethreeworldgongcaodian"):
            expected.update((task_id, int(i)) for i in (raw or "").split(";") if i)
        self.assertEqual(expected, {(r["task_id"], r["npc_id"]): r["reference_count"] for r in self.merit})
        demon, = [r for r in self.merit if r["name"] == "荣华天域外天魔"]
        self.assertEqual((demon["task_id"], demon["task"], demon["merit"], demon["npc_id"],
                          demon["level"], demon["reference_count"]), (2164, "抵御域外天魔", 7, 3578, 98, 9))
        self.assertEqual(demon["npc_refs_raw"], "3578;" * 9)
        self.assertNotIn("waves", demon)
        north = [r for r in self.merit if r["task_id"] == 2103]
        self.assertEqual({r["npc_id"]: r["reference_count"] for r in north}, {416: 1, 684: 1, 952: 1, 1220: 4})
        self.assertTrue(all("北域" in r["name"] for r in north))
