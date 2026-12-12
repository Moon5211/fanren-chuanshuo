"""Exploration recipes use APK ingredient names and public observation labels."""
from collections import Counter
import json
from pathlib import Path
import unittest

from tools.exploration_yield import batches, normalized_samples, summarize


DATA = Path(__file__).resolve().parents[1] / "data"


def read(path):
    return json.loads((DATA / path).read_text(encoding="utf-8"))


def batch(totals, area="天一", **kwargs):
    return {"source": "fixture", "map": area, "rounds": 10, "totals": totals, **kwargs}


class HerbAliases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = read("latest.json")["indexes"]
        cls.samples = list(batches(read(cls.keys["exploration_samples"])))

    def test_published_shards_keep_original_keys_and_values(self):
        expected = [row for path in self.keys["exploration_summary"] for row in read(path)]
        actual = summarize(iter(self.samples), 336)
        self.assertEqual([dict(map=k, **v) for k, v in actual.items()], expected)
        self.assertIn("人参", actual["梵度天"]["materials"])
        self.assertNotIn("千年人参", actual["梵度天"]["materials"])

    def test_attack_recipe_from_apk_without_manual_mapping(self):
        costs = Counter()
        for path in self.keys["stat_pills"]:
            for row in read(path):
                if row["name"] in {"四品洗髓丹", "五品洗髓丹", "六品洗髓丹"}:
                    costs.update({k: n * row["safe_use_count"] for k, n in row["ingredients"].items()})
        self.assertEqual(costs, {"千年人参": 22500, "千年何首乌": 22500, "血精草": 22500})
        result = summarize(self.samples, 336, costs)
        fan = result["梵度天"]
        self.assertEqual(fan["recipe"]["rounds_by_material"],
                         {"千年人参": 3482, "千年何首乌": 7369, "血精草": 11165})
        self.assertEqual(fan["recipe"]["projected_rounds"], 11165)
        self.assertEqual(fan["materials"]["血精草"]["rounds"], 131)
        self.assertIn("血精草", result["始皇天"]["recipe"]["missing"])
        self.assertIsNone(result["始皇天"]["recipe"]["projected_rounds"])

    def test_merge_denominators_preserves_client_spelling(self):
        rows = [batch({"人参": 20, "千年虫草": 10}),
                batch({"千年人参": 10, "虫草": 0}, area="梵度天", rounds=20)]
        recipe = {"千年人参": 6, "虫草": 4}
        inventory = {"人参": 3, "千年虫草": 2}
        raw = summarize(rows, 30, recipe, inventory, {"千年人参": 2, "虫草": 1})["天一"]
        self.assertEqual(set(raw["materials"]), {"人参", "千年虫草"})
        self.assertEqual(raw["materials"]["人参"]["rounds"], 30)
        self.assertEqual(raw["recipe"]["deficits"], {"千年人参": 3, "虫草": 2})
        self.assertEqual(raw["recipe"]["projected_rounds"], 6)
        self.assertEqual(raw["weighted_objective"]["points_per_day"], 70)
        canonical = summarize(normalized_samples(rows), 30, recipe, inventory)["梵度天"]
        self.assertEqual(set(canonical["materials"]), {"千年人参", "千年虫草"})
        self.assertEqual(canonical["recipe"], raw["recipe"])
        self.assertEqual(rows[0]["totals"], {"人参": 20, "千年虫草": 10})

    def test_duplicate_names_are_ambiguous_not_additive(self):
        duplicate = {"千年何首乌": 2, "何首乌": 2}
        with self.assertRaises(ValueError):
            summarize([batch(duplicate)], 10)
        for key in ("recipe", "inventory", "weights"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize([batch({"何首乌": 2})], 10, **{key: duplicate})

    def test_one_batch_seen_twice_under_different_aliases(self):
        rows = [batch({"人参": 2}), batch({"千年人参": 2}, area="梵度天")]
        with self.assertRaises(ValueError):
            summarize(rows, 10)
        for row in rows:
            row["batch_id"] = "same"
        rows[1]["rounds"] = 20
        with self.assertRaises(ValueError):
            summarize(rows, 10)
        rows[1]["batch_id"] = "independent"
        self.assertEqual(summarize(rows, 10)["天一"]["materials"]["人参"]["samples"], 2)

    def test_missing_zero_and_grass_are_distinct(self):
        rows = [batch({"灵草": 100, "洞府灵草": 40, "千年人参": 0})]
        result = summarize(rows, 100, {"人参": 1, "血精草": 1}, weights={"虫草": 1})["天一"]
        self.assertEqual(result["recipe"]["zero_in_observed_batches"], ["人参"])
        self.assertEqual(result["recipe"]["missing"], ["血精草"])
        self.assertEqual(result["weighted_objective"]["missing"], ["虫草"])
        self.assertIsNone(result["weighted_objective"]["points_per_day"])
        self.assertEqual(summarize(rows, 100, {"人参": 4}, {"千年人参": 4})
                         ["天一"]["recipe"]["projected_rounds"], 0)

    def test_exact_batch_size_does_not_round_up(self):
        rows = [batch({"天青菊": 207}, area="妙成天", rounds=100)]
        self.assertEqual(summarize(rows, 100, {"天青菊": 207})
                         ["妙成天"]["recipe"]["projected_rounds"], 100)
