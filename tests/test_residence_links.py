"""紫府与小世界按配置和公开攻略分别核对。"""
import json
from pathlib import Path
import sqlite3
import unittest

from tools.residence_links import build_residence_links, residence_budget


ROOT = Path(__file__).resolve().parents[1]


class ResidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            cls.sections, cls.checks = build_residence_links(db)
        finally:
            db.close()

    def test_client_readers_and_source_scope(self):
        evidence = json.loads((ROOT / "research/client_table_checks.json").read_text(encoding="utf-8"))
        readers = {r["name"]: r["readers"] for r in evidence["tables"]}
        self.assertEqual(len({r["table"] for r in self.checks}), 12)
        for row in self.checks:
            self.assertEqual(row["source"], "Android APK 1.1.6")
            self.assertTrue(readers[row["table"]])
        self.assertIn("_Cost", readers["tablepurplemainsionlevel"])
        self.assertNotIn("_Cost", readers["tablepurplemansionsourcerule"])
        self.assertIn("_DefBasr", readers["tablepurplemansionsourcerule"])
        self.assertTrue(all(k.startswith("residence_") and all(r["name"] for r in rows)
                            for k, rows in self.sections.items()))
        refs = {r["guide_id"]: r for r in self.sections["residence_sources"]}
        self.assertIn("372600", refs["667266799984707953"]["finding"])
        self.assertIn("九天十地", refs["630892592623520194"]["finding"])
        self.assertTrue(all(r["link"].endswith(key) for key, r in refs.items()))

    def test_entry_items_and_guide_conditions_are_separate(self):
        entries = {r["item_id"]: r for r in self.sections["residence_entry"]}
        self.assertEqual(entries[12909]["condition"], "金仙期方可修炼")
        self.assertEqual(entries[12910]["condition"], "金仙期方可使用")
        self.assertEqual(entries[16482]["stage"], "一阶小世界")
        self.assertIn("九天十地", entries[16482]["guide_note"])

    def test_promotion_budget_uses_current_row_and_separate_currencies(self):
        compact = {"residence_levels": self.sections["residence_levels"]}
        self.assertEqual(residence_budget(compact, 1, 2)["cost"], {"紫府灵气": 116640})
        self.assertEqual(residence_budget(compact, 9, 10)["cost"], {"造化之力": 1000})
        self.assertEqual(residence_budget(compact, 1, 18)["cost"],
                         {"紫府灵气": 1217544431, "造化之力": 59665})
        self.assertEqual(residence_budget(compact, 18, 18)["cost"], {})
        for pair in [(0, 1), (1, 19), (2, 1), (True, 2), (1, 2.0)]:
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                residence_budget(compact, *pair)

    def test_stage_need_and_space_ranges_not_merged(self):
        levels = self.sections["residence_levels"]
        self.assertEqual([r["id"] for r in levels if not r["need_matches_space_max"]], list(range(7, 18)))
        self.assertEqual((levels[6]["need_raw"], levels[6]["space_number_range"]), (36, [31, 35]))
        self.assertEqual([i for r in levels for i in range(r["space_id_range"][0], r["space_id_range"][1]+1)],
                         list(range(1, 144)))
        self.assertEqual([r["fortune_raw"] for r in levels[7:11]], [None, 100, 105, 110])
        self.assertIsNone(levels[-1]["next_name"])
        self.assertEqual(levels[-1]["cost_raw"], "2,13666;")

    def test_law_cumulative_costs_keep_large_integers(self):
        rows = self.sections["residence_elements"]
        cap = [r for r in rows if "field_cap" in r]
        output = [r for r in rows if "field_cap" not in r]
        self.assertEqual((len(cap), len(output)), (18, 90))
        self.assertEqual((cap[0]["field_cap"], cap[0]["cost"], cap[0]["need_stage"]), (5, 349920, "五阶紫府"))
        self.assertEqual((cap[-1]["field_cap"], cap[-1]["at_cap_lingqi_raw"]), (22, 205))
        self.assertEqual(cap[-1]["cost_sum_through_id"], 160989139888)
        self.assertEqual(output[4]["cost_sum_through_id"], 644506)
        self.assertEqual(output[-1]["cost_sum_through_id"], 49474539625)
        fields = self.sections["residence_fields"]
        self.assertIsNone(fields[0]["gain_from_previous"])
        self.assertEqual([r["gain_from_previous"] for r in fields[1:]], [5]*21)

    def test_origin_delimiter_and_stat_fields(self):
        rows = self.sections["residence_origin"]
        self.assertEqual(len(rows), 100)
        self.assertEqual(rows[19]["sums_by_code"], {"1": 4009936})
        self.assertEqual((rows[20]["cost_raw"], rows[20]["need_stage"]), ("2;50", "九阶紫府"))
        self.assertEqual(rows[-1]["sums_by_code"], {"1": 4009936, "2": 36645})
        self.assertEqual(rows[-1]["base_and_level_raw"]["防御"], [24800, 100])
        self.assertEqual(rows[-1]["base_and_level_raw"]["生命"], [99200, 1000])

    def test_spring_codes_and_formation_attendant_milestones(self):
        springs = self.sections["residence_springs"]
        self.assertEqual({(r["number"], r["type"]) for r in springs},
                         {(n, k) for n in range(1, 4) for k in range(1, 5)})
        self.assertEqual(springs[-1]["property_by_code"], {"2": 499, "3": 499, "4": 1000})
        formation, = self.sections["residence_formation"]
        self.assertEqual(formation["setup_cost"], {"万年铁精": 999, "墨烛铁": 999, "不周石": 999,
                                                  "七星石": 499, "星蓝石": 499})
        self.assertEqual(formation["milestones"][-1], {"first": 21, "last": 23, "attendants": 11})

    def test_spirit_uses_grade_not_row_id(self):
        phases = self.sections["residence_spirit"]
        self.assertEqual([(r["first"], r["last"]) for r in phases], [(0, 0), (1, 81), (82, 162), (163, 405)])
        self.assertEqual([r["tea"]["level"] for r in phases[1:]], [1, 82, 163])
        self.assertEqual(phases[-1]["bands"][-1], {"name": "道神", "first": 379, "last": 405})
        self.assertEqual({r["item_id"]: r["per_item"] for r in self.sections["residence_runes"]},
                         {16479: {"攻击": 10}, 16480: {"防御": 10}, 16481: {"生命": 50}})


if __name__ == "__main__":
    unittest.main()
