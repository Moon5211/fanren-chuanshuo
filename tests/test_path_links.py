"""Cultivation projection, cross-table conflicts and planning boundaries."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.path_links import build_path_links, case_budget, dao_budget, fruit_gain, skill_cost


class PathLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        cls.db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only = ON")
        cls.groups, cls.checks = build_path_links(cls.db)

    def test_projection_and_audit(self):
        self.assertEqual(len(self.groups), 12)
        self.assertEqual(len({x["table"] for x in self.checks}), 26)
        catalog = {r[0] for r in self.db.execute("SELECT source_table FROM apk_catalog")}
        for row in self.checks:
            self.assertIn(row["table"], catalog)
            self.assertTrue(row["finding"])
            self.assertEqual(row["source"], "Android APK 1.1.6")
        self.assertTrue(all(k.startswith("path_") for k in self.groups))
        self.assertTrue(all(x["name"] for group in self.groups.values() for x in group))
        self.assertEqual(self.groups, json.loads(json.dumps(self.groups, allow_nan=False)))
        self.assertEqual(self.db.total_changes, 0)

    def test_row_sources_and_scopes(self):
        catalog = {r[0] for r in self.db.execute("SELECT source_table FROM apk_catalog")}
        primary = {
            "path_books": "daoshu", "path_manuals": "gongfanoname", "path_nodes": "gongfagodnearpos",
            "path_cases": "daoyandanxia", "path_declines": "tianrenwushui", "path_tombs": "tianmu",
            "path_dao": "xiantiandadao", "path_demons": "shenmobenyuantu",
            "path_origins": "dadaobenyuan", "path_courts": "daoting",
        }
        referenced = set()
        for key, records in self.groups.items():
            for r in records:
                if key in primary:
                    self.assertEqual(r["table"], "table"+primary[key])
                self.assertTrue(r["scope"].strip())
                self.assertEqual(r["source"], "Android APK 1.1.6")
                self.assertNotIn(r["table"], r["linked_tables"])
                referenced.update([r["table"], *r["linked_tables"]])
        self.assertTrue(referenced <= catalog)
        self.assertTrue({c["table"] for c in self.checks} <= referenced)
        self.assertEqual(Counter(r["table"] for r in self.groups["path_misc"]),
                         {"tabledadaoqipan": 1, "tabledaoyuandian": 1,
                          "tablezichuanggongfa": 5, "tabledadaojitai": 9})
        self.assertEqual(set(self.groups["path_tombs"][0]["linked_tables"]),
                         {"tablenpc", "tabletianmuxinglu", "tabletianxinyinjiposition",
                          "tabletianxinyinjiupgrade", "tabletiandaolingwu", "tabletiandaozhisha", "tableitem"})

    def test_books_and_manual_candidates(self):
        books = self.groups["path_books"]
        self.assertEqual(len(books), 28)
        self.assertEqual(sum(r["xp_once"] for r in books if r["realm"] == "合体"), 179233560)
        manuals = self.groups["path_manuals"]
        self.assertEqual(len({s["id"] for r in manuals for s in r["candidates"]}), 55)
        first = manuals[0]["candidates"][0]
        self.assertEqual((manuals[0]["name"], first["name"]), ("无名功法[一]", "天心心法"))
        self.assertEqual(skill_cost(first, 1, 10), 2088)
        self.assertEqual(skill_cost(first, 2, 4), 15)
        self.assertEqual(skill_cost(manuals[-1]["candidates"][-1], 9, 10), 2160)
        for bounds in ((5, 4), (0, 1), (1, 11), (True, 2)):
            with self.assertRaises(ValueError):
                skill_cost(first, *bounds)

    def test_near_position_retains_self_reference(self):
        nodes = self.groups["path_nodes"]
        self.assertEqual([x["id"] for x in nodes if x["primary"]], list(range(79, 85)))
        self.assertEqual([x["id"] for x in nodes if x["id"] in x["near_raw"]], [78])
        self.assertEqual(nodes[77]["neighbors"], [75, 76, 77, 84])
        self.assertEqual(sum(len(x["neighbors"]) for x in nodes), 230)

    def test_cases_and_toxicity_threshold(self):
        cases = self.groups["path_cases"]
        self.assertEqual(len(cases), 12)
        self.assertEqual(sorted(i for r in cases for i in r["config_ids"]), list(range(1, 61)))
        self.assertEqual(Counter(r["stat"] for r in cases), {"攻击": 3, "防御": 3, "生命": 3, "修炼速度": 3})
        self.assertEqual(case_budget(cases[0], 73, 8)["gain"], 100)
        self.assertEqual(case_budget(cases[-1], 0, 100)["gain"], 1125)
        self.assertEqual(case_budget(cases[-1], 76, 5)["count"], 0)
        with self.assertRaises(ValueError):
            case_budget(cases[0], -1, 5)

    def test_fruit_gain_and_progress_are_separate(self):
        declines = self.groups["path_declines"]
        self.assertEqual([r["level_id"] for r in declines], [181, 191, 196, 201, 210])
        for r in declines:
            self.assertEqual(len(r["air_grades"]), 11)
            self.assertEqual([x["overcome_level"] for x in r["stages"]], list(range(11, 496, 11)))
            self.assertNotIn("fruit_required", r)
        self.assertEqual(fruit_gain(declines[0], 3), {"攻击": 60, "防御": 60, "生命": 300})
        self.assertEqual(fruit_gain(declines[-1], 1), {"攻击": 28, "防御": 28, "生命": 140})

    def test_tombs_cost_once_per_config(self):
        tombs = self.groups["path_tombs"]
        self.assertEqual(len(tombs), 10)
        self.assertEqual(tombs[0]["avatar"]["name"], "青天化身")
        self.assertEqual(tombs[0]["neighbors"], [2, 3, 4])
        self.assertEqual(sum(p["npc"] is None for t in tombs for p in t["positions"]), 10)
        self.assertEqual(tombs[0]["positions"][-1]["npc"]["name"], "青天印记甲位镇守")
        paths = self.groups["path_dao"]
        self.assertEqual(len(paths), 100)
        self.assertEqual(sorted(i for r in paths for i in r["base_ids"]), list(range(1, 2701)))
        plan = dao_budget(paths, [1, 2, 11], {"青天法则": 500})
        self.assertEqual(plan["cost"], {"青天法则": 400, "阳天法则": 200})
        self.assertEqual(plan["shortfall"], {"青天法则": 0, "阳天法则": 200})
        for seq in ([1, 1], [0], [101], [1.0]):
            with self.assertRaises(ValueError):
                dao_budget(paths, seq)

    def test_reward_scopes(self):
        rewards = self.groups["path_rewards"]
        self.assertEqual(Counter(r["category"] for r in rewards), {"天道馈赠": 25, "大道酬勤": 14, "磨灭煞气": 13})
        self.assertEqual(rewards[0]["reward"], {"天道法则": 1000, "天心印记碎片": 250, "天道印记": 5})
        self.assertEqual(rewards[-1]["threshold"], 1000000000)
        self.assertEqual(rewards[25]["condition_raw"], 15000000)
        sources = {"天道馈赠": "tabletiandaokuizeng", "大道酬勤": "tabledadaochouqin",
                   "磨灭煞气": "tabledadaochouqinmomei"}
        for row in rewards:
            table = sources[row["category"]]
            self.assertEqual(row["table"], table)
            self.assertIn("tableitem", row["linked_tables"])
            self.assertEqual("tabletiandaozhisha" in row["linked_tables"], row["category"] == "天道馈赠")
            raw = self.db.execute(f"SELECT _Show FROM apk_{table} WHERE _ID=?", (row["id"],)).fetchone()
            self.assertEqual(row["name"], raw["_Show"])

    def test_demon_pages_follow_includes_and_misc_boundaries(self):
        parts = self.groups["path_demons"]
        self.assertEqual(sorted(i for r in parts for i in r["part_ids"]), list(range(1, 793)))
        self.assertEqual(parts[3]["name"], "白虎本元图")
        self.assertEqual(parts[3]["part_ids"][0], 19)
        self.assertEqual(parts[1]["part_ids"][0], 37)
        self.assertEqual(len(self.groups["path_courts"]), 90)
        self.assertEqual(self.groups["path_courts"][0]["matching_map_nodes"], [8])
        self.assertEqual(sum(bool(x["matching_map_nodes"]) for x in self.groups["path_courts"]), 36)
        self.assertEqual(sum(len(r["parts"]) for r in self.groups["path_origins"]), 360)
        misc = self.groups["path_misc"]
        self.assertEqual(len(set(misc[0]["positions"])), 361)
        self.assertEqual(misc[1]["last"], "2000品道源")
        self.assertEqual(sum(r.get("progress") == [1, 2, 3, 4, 5, 6] for r in misc), 9)
        self.assertEqual(sum(len(r.get("matching_map_nodes", [])) for r in misc), 18)
