"""A relinked or partial copy cannot add rounds to a public material mean."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tools.exploration_yield import batches, main, normalized_samples, stone_bases, summarize


RESEARCH = Path(__file__).resolve().parents[1] / "research"
PUBLIC = RESEARCH / "exploration_samples.json"


def cli(scenario):
    """Run argument parsing and JSON output without writing a scenario file."""
    read_text = Path.read_text
    def read(path, *args, **kwargs):
        if path == Path("scenario.json"):
            return json.dumps(scenario)
        return read_text(path, *args, **kwargs)
    with patch.object(Path, "read_text", read), redirect_stdout(StringIO()) as output:
        main([str(PUBLIC), "--daily-rounds", "336", "--scenario", "scenario.json"])
    return json.loads(output.getvalue())


class ReplayProtection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = json.loads(PUBLIC.read_text(encoding="utf-8"))
        cls.samples = list(batches(cls.evidence))
        cls.original = next(r for r in cls.samples if r["map"] == "梵度天" and r["rounds"] == 100)
        cls.link = cls.original["source"] + "/?utm_medium=copy#comment"

    def test_relink_and_partial_copy_in_either_order(self):
        for copy in (dict(self.original, source=self.link), dict(self.original, totals={"朱雀果": 12}),
                     dict(self.original, source=self.link, map=" 天1 ", totals={"千年人参": 673}),
                     dict(self.original, source=self.link, map="天一", batch_id="copy", totals={" 人参 ": 674})):
            for rows in ([copy, self.original], [self.original, copy]):
                with self.subTest(copy=copy), self.assertRaisesRegex(ValueError, "Duplicate observation"):
                    summarize(rows, 336)
            with self.assertRaisesRegex(ValueError, "Duplicate observation"):
                cli({"additional_batches": [copy]})

    def test_one_source_identity_but_independent_rounds(self):
        other = dict(self.original, source=self.link.replace("www.", "m."), map="天1",
                     rounds=20, totals={"千年人参": 47})
        report = summarize([self.original, other], 336)["梵度天"]["materials"]["人参"]
        self.assertEqual((report["rounds"], report["per_round"]), (120, 6))
        self.assertEqual(report["sources"], [self.original["source"]])
        self.assertEqual(report["confidence"], "单一来源")
        first = dict(self.original, batch_id=1)
        second = dict(other, rounds=100, batch_id="2")
        self.assertEqual(summarize([first, second], 1)["梵度天"]["materials"]["人参"]["rounds"], 200)
        with self.assertRaisesRegex(ValueError, "batch_id"):
            normalized_samples([first, dict(other, batch_id=" 1 ")])

    def test_disputed_field_cannot_be_reintroduced_in_isolation(self):
        for value in (280, 192, 180, 0):
            row = dict(self.original, map="天一", source=self.link, totals={"血精草": value}, batch_id="extra")
            with self.assertRaisesRegex(ValueError, "冲突.*血精草"):
                summarize([row], 336)
            with self.assertRaisesRegex(ValueError, "冲突.*血精草"):
                cli({"only_input_batches": True, "additional_batches": [row]})
        extra = dict(row, source="独立记录", totals={"血精草": 180})
        result = summarize([*self.samples, extra], 336)
        self.assertEqual(result["梵度天"]["materials"]["血精草"]["rounds"], 231)
        self.assertEqual(result["玄胎天"]["materials"]["血精草"]["per_round"], 0)

    def test_local_dispute_uses_original_source_and_canonical_alias(self):
        evidence = {"source": "book", "maps": {"天一": {"rounds": 10, "source": "chapter",
                    "totals": {"人参": 15}}}, "conflicts": [{"alternatives": [
                        {"梵度天": {"千年人参": [0, 15], "虫草": [10, 20]}}]}]}
        row = dict(map="天1", source="chapter", rounds=10, totals={"千年虫草": 10})
        with self.assertRaisesRegex(ValueError, "冲突.*千年虫草"):
            summarize([row], 1, evidence=evidence)
        self.assertEqual(normalized_samples(batches(evidence), evidence=evidence)[0]["totals"], {"千年人参": 15})

    def test_event_fragment_stays_ineligible_with_filled_totals_and_rounds(self):
        pages = json.loads((RESEARCH / "evidence8_explore.json").read_text(encoding="utf-8"))
        page = next(page for page in pages if page["ordinal"] == 14)
        event, = page["records"]
        row = dict(event, source=page["source_post"], rounds=1,
                   totals={item["name"]: item["quantity"] for item in event["items"]})
        with self.assertRaisesRegex(ValueError, "eligible_for_rate"):
            normalized_samples([row])
        with self.assertRaisesRegex(ValueError, "eligible_for_rate"):
            cli({"additional_batches": [row]})

    def test_public_recipe_denominators_and_missing_three_star_items(self):
        recipe = dict.fromkeys(["千年人参", "何首乌", "血精草"], 22500)
        maps = summarize(iter(self.samples), 336, recipe)
        report = cli({"recipe": recipe})
        self.assertEqual(report["maps"], maps)
        self.assertNotIn("始皇天", report["recipe_rank_comparable_maps"])
        self.assertCountEqual(maps["始皇天"]["recipe"]["missing"], recipe.keys())
        fan = maps["梵度天"]
        self.assertEqual([fan["materials"][k]["rounds"] for k in ("人参", "何首乌", "血精草", "朱雀果")],
                         [231, 131, 131, 231])
        self.assertEqual(fan["recipe"]["projected_rounds"], 11165)


class StoneBasis(unittest.TestCase):
    gross = dict(map="天一", source="a", rounds=10, stone_basis="gross", totals={"灵石": 80, "人参": 20})
    net = dict(map="梵度天", source="b", rounds=10, stone_basis="net", totals={"灵石": 50})

    def test_net_income_used_once_for_both_objectives(self):
        for sample in (self.gross, self.net):
            data = summarize([sample], 30, {"灵石": 51}, weights={"灵石": 2}, fees={"天1": 3})[sample["map"]]
            self.assertEqual(data["stone_net_per_day"], 150)
            self.assertEqual(data["materials"]["灵石"]["per_day"], sample["totals"]["灵石"] * 3)
            self.assertEqual(data["recipe"]["projected_rounds"], 11)
            self.assertEqual(data["weighted_objective"]["points_per_day"], 300)
        legacy = {k: v for k, v in self.gross.items() if k != "stone_basis"}
        self.assertEqual(stone_bases([legacy], {"天1": 3}), {"梵度天": "gross"})
        self.assertEqual(stone_bases([legacy]), {"梵度天": "unknown"})

    def test_mixed_unknown_and_gross_without_fees_cannot_rank_as_net(self):
        for rows, fees, basis in (([self.gross, self.net], {"天1": 3}, "mixed"),
                                  ([dict(self.gross, stone_basis="unknown")], {"天1": 3}, "unknown"),
                                  ([self.gross], {}, "gross")):
            report = cli({"only_input_batches": True, "additional_batches": rows,
                          "cost_per_round": fees, "recipe": {"灵石": 1}, "weights": {"灵石": 2}})
            result = report["maps"]["天一"]
            self.assertEqual(result["stone_basis"], basis)
            self.assertIsNone(result["stone_net_per_day"])
            self.assertEqual(result["materials"]["人参"]["rounds"], 10)
            if basis == "mixed":
                self.assertNotIn("灵石", result["materials"])
            self.assertEqual(report["recipe_rank_comparable_maps"], [])
            self.assertEqual(report["objective_rank_comparable_maps"], [])

    def test_negative_net_yield_cannot_cover_a_deficit(self):
        result = summarize([self.gross], 30, {"灵石": 1}, fees={"梵度天": 9}, weights={"灵石": 2})["天一"]
        self.assertEqual(result["weighted_objective"]["points_per_day"], -60)
        self.assertIsNone(result["recipe"]["projected_rounds"])
        for fees in ({"天1": -1}, {"天1": 3, "梵度天": 3}):
            with self.assertRaisesRegex(ValueError, "cost_per_round"):
                summarize([self.gross], 1, fees=fees)
