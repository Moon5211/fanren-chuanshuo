"""Fixed reference, partial observations and indivisible two-hop herb trades."""
from copy import deepcopy
import unittest

from tools.planner import Catalog, evaluate
from tools.round_race import compare_rounds


class RoundRace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def project(self, totals, **overrides):
        args = dict(goal="攻击", horizons=[1], maps=["天一", "极风天", "白骨地狱"],
                    daily_rounds=336, sect_exchange="仙宗", contribution_budget=0,
                    pills={grade+"品洗髓丹": {"used": 0} for grade in "四五六"},
                    additional_batches=[dict(map="极风天", source="合成对照", rounds=100,
                                             totals=totals)])
        result = evaluate({**args, **overrides}, self.cat)
        quotes = result["market_pill_resources"]["maps"]
        before = deepcopy(quotes)
        comparison = compare_rounds(quotes, "天一", projections=result["map_projections"],
                                    areas=result["exploration_budgets"], input_maps=["极风天"],
                                    public_maps=["梵度天"])
        self.assertEqual(quotes, before)
        return comparison

    def test_order_changes_with_matched_sample_not_calendar_day(self):
        sample = dict.fromkeys(["人参", "何首乌", "血精草"], 206)
        sample.update(dict.fromkeys(["天青菊", "活气果", "朱雀果"], 0))
        for extra, n, delta in [({}, 10798, 125), ({"same_batch": ["血精草", "朱雀果"]}, 11002, -79)]:
            result = self.project(sample, **extra)
            self.assertEqual(result["baseline"], "梵度天")
            for key in ("zero_contribution", "budget"):
                s = result[key]
                self.assertEqual(s["baseline_rounds"], n)
                self.assertEqual(s["strictly_faster_max_rounds"], n-1)
                self.assertEqual(s["previous_day_end_max_rounds"], 10752)
                self.assertEqual(s["full_day_earlier_max_rounds"], n-336)
                self.assertEqual(s["maps"]["梵度天"]["source_kind"], "public")
                row = s["maps"]["极风天"]
                self.assertEqual(row["source_kind"], "input")
                self.assertTrue(row["rankable"])
                self.assertEqual(row["rounds"], (22500*100+205)//206)
                self.assertEqual(row["delta_rounds"], delta)
                missing = s["maps"]["白骨地狱"]
                self.assertIsNone(missing["rounds"])
                self.assertIsNone(missing["delta_rounds"])
                self.assertFalse(missing["rankable"])

    def test_two_free_trades_can_reverse_single_trade_comparison(self):
        sample = dict.fromkeys(["人参", "何首乌", "血精草"], 200)
        sample.update(dict.fromkeys(["天青菊", "活气果", "朱雀果"], 0))
        sample.update(dict.fromkeys(["万星草", "玄幽花", "星璇草"], 10))
        result = self.project(sample, contribution_budget=500)
        row = result["zero_contribution"]["maps"]["极风天"]
        self.assertEqual((row["rounds"], row["minimum_contribution"], row["delta_rounds"]),
                         (10715, 0, -83))
        # The raw input supplies a tenth of a root per run, converted in tens.
        for n, ready in ((10714, False), (10715, True)):
            self.assertEqual(2*n + 10*(n//100) >= 22500, ready)
        budget = result["budget"]
        self.assertEqual(budget["baseline_rounds"], 10748)
        paid = budget["maps"]["极风天"]
        # At 10699 runs, 111 lots minus 106 observed lots costs 550.
        # At 10700 runs, 110 minus 107 costs 3*(30+30+50).
        self.assertEqual((paid["rounds"], paid["minimum_contribution"], paid["delta_rounds"]),
                         (10700, 330, -48))

    def test_inventory_does_not_fill_sample_columns(self):
        result = self.project({"人参": 200, "血精草": 200}, inventory={"何首乌": 120},
                              pills={"四品洗髓丹": {"used": 49}})
        row = result["zero_contribution"]["maps"]["极风天"]
        self.assertEqual((row["status"], row["rounds"]), ("partial", 60))
        self.assertIn("千年何首乌", row["unobserved_targets"])
        self.assertFalse(row["rankable"])
        self.assertIsNone(row["delta_rounds"])

    def test_no_day_interpolation_or_substitution_for_reference(self):
        result = self.project({"人参": 200, "血精草": 200, "何首乌": 200},
                              daily_reserve={"血精草": 1})
        self.assertIsNone(result["budget"]["baseline_rounds"])
        self.assertIsNone(result["budget"]["strictly_faster_max_rounds"])
        self.assertIsNone(result["budget"]["maps"]["极风天"]["rounds"])
        result = self.project({"人参": 200, "血精草": 200, "何首乌": 200},
                              maps=["极风天"])
        self.assertIsNone(result["budget"]["baseline_rounds"])
        self.assertFalse(result["budget"]["maps"]["极风天"]["rankable"])
        self.assertIsNone(result["budget"]["maps"]["极风天"]["delta_rounds"])

    def test_zero_is_real_only_when_quoted(self):
        timing = {"earliest": {"rounds": 0, "minimum_contribution": 100},
                  "zero_contribution": None, "rounds_per_day": 336}
        q = {"梵度天": {"by_round": timing}}
        result = compare_rounds(q, "天1", input_maps=["天一"], public_maps=["梵度天"])
        self.assertIsNone(result["zero_contribution"]["baseline_rounds"])
        self.assertEqual(result["budget"]["baseline_rounds"], 0)
        self.assertIsNone(result["budget"]["strictly_faster_max_rounds"])
        self.assertEqual(result["budget"]["maps"]["梵度天"]["source_kind"], "mixed")
        self.assertFalse(result["budget"]["maps"]["梵度天"]["rankable"])
