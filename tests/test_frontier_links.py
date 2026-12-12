"""Regression checks for frontier links on the packaged read-only database."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.frontier_links import build_frontier_links


class FrontierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        cls.groups, cls.checks = build_frontier_links(db)

    def test_contract(self):
        json.dumps((self.groups, self.checks), allow_nan=False)
        self.assertEqual(len({c["table"] for c in self.checks}), 22)
        for c in self.checks:
            self.assertEqual(set(c), {"table", "source", "finding"})
            self.assertEqual(c["source"], "Android APK 1.1.6")
        for key, rows in self.groups.items():
            self.assertTrue(key.startswith("frontier_"))
            self.assertIsInstance(rows, list)
            for r in rows:
                self.assertIsInstance(r["name"], str)
                self.assertTrue(r["raw"] and r["table"] and r["applies"])

    def test_permits(self):
        lands = self.groups["frontier_lands"]
        self.assertEqual(len(lands), 10)
        self.assertIsNone(lands[0]["prior_taixu"])
        self.assertFalse(lands[0]["cost"])
        for i, land in enumerate(lands):
            self.assertEqual(land["raw"]["_Open"], int(i < 4))
            self.assertEqual(len(land["vault_ids"]), 10)
            if i:
                self.assertEqual(land["prior_taixu"]["land"], i)
                self.assertEqual(land["prior_taixu"]["id"], i*18)
                self.assertEqual(land["permit"]["_Name"], land["name"]+"路引")
                self.assertEqual(land["cost"][0]["quantity"], 1)
        self.assertEqual(lands[1]["prior_taixu"]["name"], "元珏之地")

    def test_land_points(self):
        points = {r["raw"]["_ID"]: r for r in self.groups["frontier_points"]}
        self.assertEqual(len(points), 418)
        for r in points.values():
            self.assertEqual(len(r["office_ids"]), {1:7, 2:8, 3:3}.get(r["raw"]["_Type"], 0))
        officers = self.groups["frontier_land_offices"]
        self.assertEqual(sum(bool(r["location"]) for r in officers), 748)
        for r in officers:
            self.assertEqual(r["npc"], r["name"])
            if r["location"]:
                self.assertEqual(r["location"][:2], r["name"][:2])
        for tag, count in (("taixuzhidi", 72), ("huangyuzudi", 36), ("huangyushenmo", 108)):
            rows = self.groups["frontier_"+tag]
            self.assertEqual(sum(bool(r["point_id"]) for r in rows), count)
            for r in rows:
                self.assertEqual(r["npc"], r["name"].replace("之地","虚灵").replace("祖地","祖灵"))
                if r["point_id"]:
                    p = points[r["point_id"]]
                    self.assertEqual((p["name"], p["land"]), (r["name"], r["land"]))
                if tag == "taixuzhidi":
                    self.assertTrue(set(r["special"]) <= set(r["display"]))

    def test_shops(self):
        self.assertEqual(Counter(r["raw"]["_index"] for r in self.groups["frontier_jade_shop"]),
                         {1:11, 2:13, 3:25, 4:17})
        worlds = self.groups["frontier_worlds"]
        self.assertEqual(len(worlds), 90)
        self.assertEqual(worlds[0]["map"]["_ID"], 1309)
        self.assertEqual(worlds[0]["previous"], "玉皇天北域")
        self.assertEqual(self.groups["frontier_gate"][0]["raw"]["_Cost"], 1000000)
        for w in worlds:
            self.assertEqual([s["_type"] for s in w["shops"].values()], [1,2,4])
            for s in w["shops"].values():
                self.assertEqual(s["_mapid"], w["raw"]["_ID"])
                self.assertEqual(s["_needlevel"], 151)
            self.assertEqual(len(w["title_ids"]), 10)
            for i in w["title_ids"]:
                r = self.groups["frontier_titles"][i-1]
                self.assertEqual((r["world"], r["raw"]["_Type"]), (w["name"], 1))

    def test_areas(self):
        roles = self.groups["frontier_titles"]
        self.assertEqual(len(roles), 2070)
        self.assertTrue(all(r["npc"] == r["name"] for r in roles))
        areas = self.groups["frontier_areas"]
        self.assertEqual(len(areas), 1260)
        asymmetric = set()
        for i, r in enumerate(areas, 1):
            self.assertEqual(r["guard"], r["name"]+"守卫")
            self.assertEqual(r["raw"]["_Challenge"], f"{10020+i};"*3)
            if r["title"]:
                self.assertEqual(roles[r["raw"]["_Xing"]-1]["area"], r["name"])
            for j in r["adjacent_ids"]:
                target = areas[j-1]
                self.assertEqual(r["raw"]["_Level"], target["raw"]["_Level"])
                if i not in target["adjacent_ids"]:
                    asymmetric.add((r["raw"]["_PlaceID"],target["raw"]["_PlaceID"]))
        self.assertEqual(asymmetric, {(51,85),(71,41),(85,61)})

    def test_ideas(self):
        self.assertEqual(len(self.groups["frontier_sites"]), 90)
        for site in self.groups["frontier_sites"]:
            self.assertEqual(site["area"], site["raw"]["_Name"]+"天机域")
        for idea in self.groups["frontier_ideas"]:
            self.assertEqual(idea["raw"]["_Name"], idea["item"]["_Name"])

    def test_exchange_budget(self):
        deals = self.groups["frontier_treasure"]
        self.assertEqual([r["item"]["_Name"] for r in deals if r["name_conflict"]], ["冢土"])
        for r in deals[:6]:
            self.assertEqual((r["need"][0]["quantity"], r["raw"]["_ItemNum"]), (100,500))
        self.assertEqual(deals[7]["claims_by_sky"]["丹阳天"], 30)
        self.assertEqual(deals[7]["alternative_material_quantity"], 15000)
        self.assertEqual(deals[-1]["claims_by_sky"]["中极天"], 53)
        self.assertEqual(deals[-1]["base_effect"], 700)
