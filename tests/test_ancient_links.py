"""Regression tests against the local, read-only Android 1.1.6 tables."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.ancient_links import build_ancient_links, shortest_route, tower_rewards


class AncientLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        cls.db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only=ON")
        cls.s, cls.c = build_ancient_links(cls.db)

    def test_contract(self):
        json.dumps([self.s, self.c], allow_nan=False)
        self.assertEqual(sum(map(len, self.s.values())), 2852)
        self.assertEqual(len({c["table"] for c in self.c}), 12)
        for c in self.c:
            self.assertEqual(set(c), {"table", "source", "finding"})
            self.assertTrue(c["finding"])
        for k, rows in self.s.items():
            self.assertTrue(k.startswith("ancient_"))
            for r in rows:
                self.assertIsInstance(r["name"], str)
                self.assertTrue(r["table"] and r["name"] and r["applies"])
                self.assertEqual(r["source"], "Android APK 1.1.6")

    def test_reward_bounds(self):
        self.assertEqual(tower_rewards(self.s, 0, 1), {"灵石": 10000, "功德": 100, "玄晶": 500})
        self.assertEqual(tower_rewards(self.s, 99, 100), {"功德": 199, "望仙秘诀": 1, "望仙真诀": 1})
        self.assertEqual(tower_rewards(self.s, 100, 100), {})
        for bounds in [(-1, 0), (1, 0), (0, 101)]:
            with self.assertRaises(ValueError):
                tower_rewards(self.s, *bounds)
        totals = tower_rewards(self.s, 0, 100)
        self.assertEqual((totals["灵石"], totals["功德"]), (5841000, 14950))
        players = dict(self.db.execute("SELECT _ID,_Name FROM apk_tableplayernpc"))
        for i, row in enumerate(self.s["ancient_tower"], 1):
            self.assertEqual(i, row["id"])
            self.assertTrue(row["name"].endswith(players[row["npc_id"]]))
            self.assertEqual(any("base" in item for item in row["rewards"]), i%5 == 0)

    def test_graph(self):
        graph = {(r["_Jyu"], r["_Route"]): set(map(int, r["_Act"].strip(";").split(";")))
                 for r in self.db.execute("SELECT * FROM apk_tableshanggujiediroad")}
        self.assertEqual(len(graph), 2005)
        for j, count in enumerate([119, 54, 71, 107, 140], 1):
            target = 250+50*j
            path = shortest_route(self.s, j, 0, target)
            self.assertEqual((path[0], path[-1], len(path)-1), (0, target, count))
            for a, b in zip(path, path[1:]):
                self.assertIn(b, graph[j, a])
                self.assertIn(a, graph[j, b])
        self.assertEqual(shortest_route(self.s, 1, 1, 1), [1])
        with self.assertRaises(ValueError):
            shortest_route(self.s, 1, 0, 301)
        self.assertEqual([x["edges"] for x in self.s["ancient_realms"]], [321, 378, 439, 495, 563])
        self.assertTrue(all(len(r["candidates"]) == 3 for r in self.s["ancient_stele"]))
        self.assertEqual(len({(r["raw"]["_Jyu"], r["candidate_route"])
                              for r in self.s["ancient_opportunities"]}), 40)

    def test_flower_sources(self):
        flowers = self.s["ancient_flowers"]
        self.assertEqual(Counter(r["pool"] for r in flowers if r["pool"]), {i: 50 for i in range(1,11)})
        self.assertEqual(sum(bool(r["direct"]) for r in flowers), 75)
        self.assertTrue(all(bool(r["direct"]) != bool(r["pool"]) for r in flowers))
        self.assertEqual(flowers[500]["direct"]["initial"],
                         {"攻击": 500, "防御": 500, "生命": 2500, "金抗": 125, "木抗": 125})
        self.assertEqual({a["code"] for r in flowers for a in r["attributes"] if not a["stat"]}, {13})
        self.assertTrue(all(r["levels"] == list(range(1, 11)) for r in self.s["ancient_flower_levels"]))

    def test_other_fields(self):
        self.assertEqual({r["unit"]: len(r["ids"]) for r in self.s["ancient_logs"]},
                         {"枚": 60, "颗": 27, "道": 50, None: 50})
        self.assertEqual(self.s["ancient_fitness"][0]["last"], {"_ID": 201, "_Grade": 1000})
        self.assertEqual(len(self.s["ancient_image_refs"]), 4)
        self.assertEqual("".join(x["raw"]["_Dzhi"] for x in self.s["ancient_branches"]),
                         "子丑寅卯辰巳午未申酉戌亥")
