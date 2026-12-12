"""Independent read-only checks for the historical APK loot joins."""
from pathlib import Path
import sqlite3
import unittest

from tools.loot_linkage import build_loot


ROOT = Path(__file__).resolve().parents[1]


class LootLinkageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        cls.db = db
        sections, cls.audit = build_loot(db)
        cls.events = sections["map_event_rewards"]
        cls.herbs = sections["herb_sources"]

    def test_world_ids_cannot_be_used_as_region_ids(self):
        groups = dict(self.db.execute("SELECT _mapid1,_name FROM apk_tablethreeworldpower"))
        self.assertEqual(groups[1011], "梵度天")
        self.assertEqual(groups[1025], "始皇天")
        self.assertEqual({r["region"] for r in self.events if r["map_id"] == 1011}, {"南田山南域"})
        self.assertEqual({r["region"] for r in self.events if r["map_id"] == 1025}, {"丹霞洞东域"})
        self.assertEqual(sum(r["map_id"] in groups for r in self.events), 90)
        self.assertFalse({r["group_id"] for r in self.events} & groups.keys())

    def test_event_rewards_without_automatic_drop_rates(self):
        self.assertEqual(len(self.events), 120)
        self.assertEqual(len({(r["table"], r["id"]) for r in self.events}), 120)
        self.assertTrue(all(r["probability"] is None and r["quantity"] > 0 for r in self.events))
        self.assertFalse(any(r["item_id"] == 68 for r in self.events))
        pill, = [r for r in self.events if r["name"] == "养魂丹"]
        self.assertEqual((pill["table"], pill["id"], pill["region"], pill["item_id"], pill["quantity"]),
                         ("tablemapexploreevent3", 1036, "大若岩北域", 183, 10))

    def test_herbs_preserve_seed_and_exchange_requirements(self):
        blood = {r["table"]: r for r in self.herbs if r["item_id"] == 68}
        plant = blood["tablelingcao"]
        self.assertEqual((plant["name"], plant["minimum"], plant["maximum"], plant["required_title"]),
                         ("血精草", 30, 50, "四品灵植师"))
        seed, = plant["seed_offers"]
        self.assertEqual((plant["seed_item_id"], seed["cost"][0]["quantity"], seed["limit_raw"]),
                         (274, 600, 1))
        self.assertEqual(seed["cost"][0]["name"], "宗门贡献")
        exchange = blood["tablefairygangtreasure"]
        self.assertEqual((exchange["id"], exchange["cost"], exchange["quantity"], exchange["limit_raw"]),
                         (40, [{"item_id": 766, "name": "朱雀果", "quantity": 10}], 10, 999))
        self.assertEqual(blood["tablegangtreasure"]["cost"][0]["quantity"], 5)
        self.assertEqual(blood["tablegodgangtreasure"]["id"], 165)

    def test_different_non_exploration_activities(self):
        self.assertEqual(len(self.herbs), 72)
        self.assertEqual(len({r["item_id"] for r in self.herbs}), 12)
        self.assertFalse(any(r["item_id"] == 55 or r["name"] == "灵草" for r in self.herbs))
        tours = [r for r in self.herbs if r["kind"] == "tour_treasure"]
        self.assertEqual(len(tours), 12)
        self.assertEqual(len({i for r in tours for i in r["source_ids"]}), 114)
        tour, = [r for r in tours if r["name"] == "血精草"]
        self.assertEqual(tour["source_ids"], list(range(238, 248)))
        self.assertEqual((tour["number_raw"], tour["text_ids"], tour["probability"]), (50, [141, 171, 197], None))
        search, = [r for r in self.herbs if r["kind"] == "sect_search" and r["name"] == "血精草"]
        self.assertEqual((search["id"], search["quantity"], search["probability"]), (21, 12, None))

    def test_provenance_and_incomplete_data(self):
        tables = {r[0] for r in self.db.execute("SELECT source_table FROM apk_catalog")}
        for row in self.events + self.herbs + self.audit:
            self.assertIn(row["table"], tables)
            self.assertEqual(row["source"], "Android APK 1.1.6")
        self.assertTrue(all(r["condition"] for r in self.events + self.herbs))
        self.assertTrue(all(r["finding"] for r in self.audit))
        db = self.db

        class MissingRegion:
            def execute(self, sql):
                if "FROM apk_tablemapexploreevent1 " in sql:
                    sql = sql.replace(" ORDER BY", " WHERE _mapid<>1011 ORDER BY")
                return db.execute(sql)

        with self.assertRaisesRegex(ValueError, "Missing mortal event regions"):
            build_loot(MissingRegion())


if __name__ == "__main__":
    unittest.main()
