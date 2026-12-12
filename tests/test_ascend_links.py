"""Guard ordinal offsets, source boundaries and incremental resource budgets."""
import json
from pathlib import Path
import sqlite3
import unittest

from tools.ascend_links import build_ascend_links, ascend_budget, body_budget, exchange_budget


class AscendLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        cls.db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only = ON")
        cls.sections, cls.checks = build_ascend_links(cls.db)
        cls.steps = cls.sections["ascend_breakthroughs"]
        cls.pills = cls.sections["ascend_pills"]
        cls.body = cls.sections["ascend_body"]

    def test_sources_and_keys(self):
        self.assertEqual({k: len(v) for k, v in self.sections.items()}, {
            "ascend_breakthroughs": 219, "ascend_pills": 21, "ascend_materials": 85,
            "ascend_body": 300, "ascend_channels": 8})
        self.assertTrue(all(row["name"] for rows in self.sections.values() for row in rows))
        self.assertEqual(len({r["table"] for r in self.checks}), len(self.checks))
        for r in self.checks:
            self.assertTrue(r["finding"])
            self.assertEqual(r["source"], "Android APK 1.1.6")
            self.assertIsNotNone(self.db.execute("SELECT 1 FROM apk_catalog WHERE source_table=?",
                                                 (r["table"],)).fetchone())
        json.dumps(self.sections, allow_nan=False)
        self.assertEqual(self.db.total_changes, 0)

    def test_doom_offset_pill_targets_and_raw_values(self):
        self.assertEqual([r["doom_id"] for r in self.steps if "doom_id" in r], list(range(1, 211)))
        self.assertEqual([r["target"] for r in self.steps if "pill" in r],
                         [p["target"] for p in self.pills])
        self.assertEqual(sum("xp_display" in r for r in self.steps), 200)
        self.assertEqual(sum(len(r.get("inner_candidates", [])) for r in self.steps), 567)
        step = self.steps[99]
        self.assertEqual((step["name"], step["target"], step["doom_id"], step["log_id"], step["pill"]),
                         ("洞真10阶", "散仙1阶", 91, 119, "一品仙丹"))
        self.assertEqual(self.steps[100]["doom_exp_raw"], 1015824082)
        self.assertNotEqual(self.steps[100]["doom_exp_raw"], self.steps[100]["xp_display"])
        self.assertEqual(self.pills[0]["increase_percent_text"], 50)

    def test_pill_exchange_not_suspect_recipe_or_boost_stacking(self):
        pill = self.pills[9]
        self.assertEqual(pill["increase_percent_text"], 5)
        self.assertEqual(sum("formula_warning" in p for p in self.pills), 14)
        self.assertIn("五品炼丹炉", pill["formula_warning"]["names_raw"])
        offer, = pill["exchanges"]
        self.assertEqual((offer["sect"], offer["id"], offer["limit_raw"]), ("仙宗", 51, 14))
        budget = exchange_budget(offer, 14, {"醉龙草": 3000, "活气果": 1240})
        self.assertEqual(budget["cost"], {"天青菊": 2240, "活气果": 2240, "醉龙草": 2240})
        self.assertEqual(budget["shortfall"], {"天青菊": 2240, "活气果": 1000, "醉龙草": 0})
        for invalid in (0, 15, 0.5, True):
            with self.assertRaises(ValueError):
                exchange_budget(offer, invalid)

    def test_breakthrough_and_optional_training_are_separate(self):
        plan = ascend_budget(self.steps, 91, 101, balance=1000)
        self.assertEqual(plan["xp_display_sum"], 27751467000)
        self.assertEqual(plan["xp_gap"], 27751466000)
        self.assertEqual(plan["pill_names"], ["一品仙丹"])
        self.assertEqual(plan["candidate_inner_total"], 18207490600)
        # Overlapping references from successive steps charge each additional rank once.
        learned = ascend_budget(self.steps, 91, 101, trained={"37": 7, "38": 10})
        self.assertEqual(learned["candidate_inner_total"], 18207490600 - 28 * 79218660 - 45 * 99023325)
        self.assertEqual(learned["xp_display_sum"], plan["xp_display_sum"])
        long_path = ascend_budget(self.steps, 11, 121)
        self.assertEqual([x["id"] for x in long_path["candidate_inner_costs"] if x["name"] == "丹灵"],
                         [12, 50])
        unknown = ascend_budget(self.steps, 200, 202)
        self.assertIsNone(unknown["gap_with_candidates"])
        self.assertIsNone(unknown["xp_display_sum"])
        self.assertEqual(unknown["missing_xp"], ["帝仙1阶"])
        for bounds in [(11, 11), (100, 90), (220, 221)]:
            with self.assertRaises(ValueError):
                ascend_budget(self.steps, *bounds)
        for bad_ranks in ({37: -1}, {1: 2}, {104: 1}, {"37": 3, 37: 4}):
            with self.assertRaises(ValueError):
                ascend_budget(self.steps, 91, 101, trained=bad_ranks)

    def test_materials_description_gains(self):
        by_name = {r["name"]: r for r in self.sections["ascend_materials"]}
        self.assertEqual(by_name["万年玉玄草"]["gains"], {"攻击": 54, "防御": 55, "生命": 56})
        self.assertEqual(by_name["万年玉玄草"]["level"], "洞真1阶")
        self.assertEqual(by_name["碧澜草"]["gains"], {"防御": 59, "闪避": 60, "暴击": 61})
        self.assertEqual(by_name["碧澜草"]["level"], "散仙1阶")

    def test_body_logs_costs_and_name_differences(self):
        self.assertNotIn("arrival_log_id", self.body[0])
        self.assertEqual((self.body[79]["arrival_action"], self.body[80]["arrival_action"]), ("淬体", "炼体"))
        self.assertEqual(self.body[80]["arrival_log_id"], 352)
        self.assertNotIn("liquid", self.body[80])
        plan = body_budget(self.body, 1, 81)
        self.assertEqual((plan["liquid"], plan["hp"], plan["defense"]), (243267, 15961, 7992))
        self.assertEqual(len(plan["name_differences"]), 20)
        self.assertEqual(body_budget(self.body, 80, 81)["liquid"], 9004)
        with self.assertRaises(ValueError):
            body_budget(self.body, 80, 82)

    def test_channel_membership_and_ambiguity(self):
        channels = self.sections["ascend_channels"]
        self.assertEqual([r["point_count"] for r in channels], [23, 27, 25, 25, 24, 18, 24, 29])
        self.assertEqual([p["id"] for r in channels for p in r["points"]], list(range(1, 196)))
        self.assertEqual(channels[-1]["points"][-1]["name"], "龈交")
        self.assertEqual((channels[0]["realm_candidate"], channels[0]["body_candidate"]),
                         ("地仙1阶", "五转金身1阶"))
        self.assertEqual((channels[0]["aid_name"], channels[0]["aid_formula_id"]), ("破脉丹", 152))
        self.assertNotIn("total_exp", channels[0])
