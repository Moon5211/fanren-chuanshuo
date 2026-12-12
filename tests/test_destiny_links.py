"""Read-only tests for calendar offsets, identity pools and event slots."""
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3
import unittest

from tools.destiny_links import build_destiny_links, day_candidate, land_changes


class DestinyLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        cls.s, cls.c = build_destiny_links(db)

    def test_contract(self):
        json.dumps([self.s, self.c], allow_nan=False)
        self.assertEqual(sum(map(len, self.s.values())), 1450)
        self.assertEqual(len({c["table"] for c in self.c}), 22)
        for c in self.c:
            self.assertEqual(set(c), {"table", "source", "finding"})
            self.assertEqual(c["source"], "Android APK 1.1.6")
        for k, rows in self.s.items():
            self.assertTrue(k.startswith("destiny_"))
            for r in rows:
                self.assertIsInstance(r["name"], str)
                self.assertTrue(r["table"] and r["source"] and r["applies"])

    def test_calendar(self):
        conflicts = [r for r in self.s["destiny_calendar"] if r["conflict"]]
        self.assertEqual([(r["date"], r["raw"]["_All"]) for r in conflicts], [("1980-02-16", 19802016)])
        start = date(1970, 1, 1)
        for i in range((date(2031, 1, 1)-start).days):
            self.assertEqual(day_candidate(self.s, start+timedelta(days=i)),
                             self.s["destiny_cycle"][(17+i)%60]["name"])
        with self.assertRaises(ValueError):
            day_candidate(self.s, date(2031, 1, 1))
        self.assertEqual(len(self.s["destiny_hours"]), 120)
        self.assertEqual(self.s["destiny_hours"][0]["name"], "甲日子时 甲子")
        self.assertEqual(self.s["destiny_hours"][-1]["cycle_id"], 60)

    def test_land(self):
        events = self.s["destiny_land_events"]
        self.assertEqual(sorted(i for r in events for i in r["ids"]), list(range(1, 154)))
        self.assertEqual(land_changes(self.s, 59, population=50, followers=7),
                         {"人口": 50, "阳神庙信徒": -7})
        self.assertEqual(land_changes(self.s, 104, followers=9), {"阴神庙信徒": -9})
        self.assertEqual(land_changes(self.s, 71), {})
        for event in (0, 1, 154):
            with self.assertRaises(ValueError):
                land_changes(self.s, event)
        self.assertEqual(self.s["destiny_country_logs"][1]["ids"], [166])
        self.assertTrue(all(r["reward_slot"] == 3 for r in self.s["destiny_exploration"]))

    def test_travel(self):
        self.assertEqual([r["ids"] for r in self.s["destiny_travel"]],
                         [list(range(i, 251, 25)) for i in range(1, 26)])
        self.assertEqual([r["id"] for r in self.s["destiny_caves"]], list(range(25, 251, 25)))
        self.assertEqual([r["distinct"] for r in self.s["destiny_smallworld"]], [28, 6, 8, 6, 6, 6])
        self.assertEqual(sum(r["item_id"] == 34 for r in self.s["destiny_travel"]), 3)

    def test_names(self):
        self.assertEqual(sum(bool(r["possible_splits"]) for r in self.s["destiny_npcs"]), 33)
        self.assertEqual(sum(r["masters"]["count"] for r in self.s["destiny_kingdoms"]), 4000)
        self.assertEqual(sum(r["kingdoms"]["count"] for r in self.s["destiny_kingdoms"]), 819)
        self.assertEqual(len({r["name"] for r in self.s["destiny_npcs"]}), 287)
