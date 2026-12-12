"""Planner integration checks with synthetic observations only for new maps."""
import unittest

from tools.planner import Catalog, evaluate


class PillPlanningEdges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def plan(self, **overrides):
        args = dict(goal="攻击", horizons=[1], daily_rounds=336,
                    maps=["天一", "极风天"], sect_exchange="仙宗",
                    pills={grade+"品洗髓丹": {"used": 0} for grade in "四五六"})
        return evaluate({**args, **overrides}, self.cat)

    def test_missing_used_does_not_look_like_finished_inventory(self):
        for bad in ({}, None, {"used": None}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "五品洗髓丹.*used"):
                self.plan(inventory={"四品洗髓丹": 1}, pills={
                    "四品洗髓丹": {"used": 49}, "五品洗髓丹": bad})
        result = self.plan(inventory={"四品洗髓丹": 1}, pills={
            "四品洗髓丹": {"used": 49}, "五品洗髓丹": {"used": 0}})
        self.assertEqual(result["all_pill_materials"]["血精草"], 7500)

    def two_days(self, totals, **overrides):
        config = dict(maps=["极风天"], sample_deadline_days=2,
                      pills={"四品洗髓丹": {"used": 49}}, only_input_batches=True,
                      additional_batches=[dict(map="极风天", source="合成日耗", rounds=336, totals=totals)])
        plan = self.plan(**{**config, **overrides})
        return plan["pill_thresholds"]["maps"]["极风天"]

    def test_tomorrows_trade_cannot_pay_for_todays_wine(self):
        for herbs in (5, 10):
            row = self.two_days({"人参": 160, "何首乌": 60, "血精草": 60,
                                 "虫草": 95, "醉龙草": herbs},
                                daily_crafts={"金琼酒": {"attempts": 1}}, daily_income={"灵液": 700})
            self.assertTrue(all(r["remaining_gap_at_measured_mean"] == 0
                                for r in row["materials"].values()))
            self.assertIs(row["ready_by_deadline"], herbs == 10)
            self.assertIs(row["ready_after_daily_through_deadline"], herbs == 10)
            self.assertEqual(row["daily_shortfall_day"], 1 if herbs == 5 else None)
            self.assertEqual(row["earliest_ready_day"], None if herbs == 5 else 2)

    def test_earliest_payment_and_full_daily_reserve_are_different(self):
        # The target can be paid on day 1, but the 2nd day's reserve also needs blood.
        row = self.two_days({"人参": 120, "何首乌": 120, "血精草": 0, "朱雀果": 0},
                            inventory={"血精草": 130}, daily_reserve={"血精草": 10})
        self.assertEqual(row["earliest_ready_day"], 1)
        self.assertTrue(row["ready_by_deadline"])
        self.assertFalse(row["ready_after_daily_through_deadline"])
        self.assertIsNone(row["daily_shortfall_day"])
        row = self.two_days({"人参": 120, "何首乌": 120, "血精草": 120, "虫草": 0},
                            inventory={"虫草": 1}, daily_reserve={"虫草": 1})
        self.assertEqual((row["earliest_ready_day"], row["daily_shortfall_day"]), (1, 2))
        self.assertFalse(row["ready_after_daily_through_deadline"])

    def test_missing_columns_or_map_are_not_observed_zero(self):
        plan = self.plan(maps=["天一", "始皇天", "极风天"], contribution_budget=0,
                         round_baseline="天1", sample_deadline_days=33)
        maps = plan["pill_thresholds"]["maps"]
        self.assertTrue(maps["梵度天"]["ready_after_daily_through_deadline"])
        for name in ("始皇天", "极风天"):
            self.assertIsNone(maps[name]["ready_by_deadline"])
            self.assertIsNone(maps[name]["ready_after_daily_through_deadline"])
            self.assertIsNone(maps[name]["daily_shortfall_day"])
            race = plan["round_race"]["budget"]["maps"][name]
            self.assertFalse(race["rankable"])
            self.assertIsNone(race["delta_rounds"])

    def test_fixed_baseline_after_batch_filter(self):
        sample = {"人参": 206, "何首乌": 206, "血精草": 206, "天青菊": 0, "活气果": 0, "朱雀果": 0}
        observations = [dict(map="极风天", source="同批合成", rounds=100, totals=sample),
                        dict(map="天1", source="只记人参", rounds=30, totals={"人参": 200})]
        for opts, origin, difference in (({}, "mixed", 125),
                                         ({"same_batch": ["血精草", "朱雀果"]}, "public", -79)):
            plan = self.plan(additional_batches=observations, round_baseline="天一",
                             contribution_budget=0, **opts)
            result = plan["round_race"]
            self.assertEqual(result["baseline"], "梵度天")
            for key in ("zero_contribution", "budget"):
                rows = result[key]["maps"]
                self.assertEqual(rows["梵度天"]["source_kind"], origin)
                self.assertEqual(rows["极风天"]["source_kind"], "input")
                self.assertEqual(rows["极风天"]["delta_rounds"], difference)

    def test_only_input_and_filtered_public_samples_are_distinct(self):
        for area, only in (("天一", True), ("始皇天", False)):
            sample = dict(map=area, source="自填示例", _origin="public", rounds=100,
                          totals={"人参": 200, "何首乌": 200, "血精草": 200, "朱雀果": 0})
            plan = self.plan(maps=[area], round_baseline=area, contribution_budget=0,
                             same_batch=["血精草", "朱雀果"], only_input_batches=only,
                             additional_batches=[sample])
            race = plan["round_race"]
            self.assertEqual(race["budget"]["maps"][race["baseline"]]["source_kind"], "input")

    def test_round_comparison_is_opt_in_and_requires_an_explicit_budget(self):
        with self.assertRaisesRegex(ValueError, "contribution_budget"):
            self.plan(round_baseline="天一")
        self.assertNotIn("round_race", self.plan(contribution_budget=0))
