"""Independent inventory, measurement and 24-hour exploration limits."""
import unittest

from tools.planner import Catalog, evaluate, plan_actions


class PlannerLimits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def project(self, **kwargs):
        inputs = dict(goal="攻击", maps=["天一"], daily_rounds=336, horizons=[1])
        inputs.update(kwargs)
        return evaluate(inputs, self.cat)

    def attack(self, **kwargs):
        return self.project(pills={f"{g}品洗髓丹": {"used": 0} for g in "四五六"}, **kwargs)

    def test_inventory_alias_cannot_create_a_free_pill(self):
        stock = {"人参": 60, "何首乌": 120, "血精草": 120}
        dose = {"四品洗髓丹": {"used": 49, "seconds_each": 50}}
        case = dict(maps=["库存"], pills=dose)
        self.assertIsNone(self.project(inventory=stock, **case)["horizons"][1]["selected"])
        duplicate = dict(stock, 千年人参=60)
        for key in ("inventory", "keep", "daily_income", "daily_reserve", "remaining_lots"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "千年人参"):
                self.project(**case, **{key: duplicate})
        with self.assertRaisesRegex(ValueError, "千年人参"):
            plan_actions({"soul": {}, "inventory": duplicate}, self.cat)

    def test_missing_maps_have_a_target_but_no_fabricated_observation(self):
        areas=["天一","玄胎天","始皇天","枉死地狱"]
        base=self.attack(maps=areas,sect_exchange="神宗")
        self.assertEqual(base["earliest_pill_resources"],{"days":33,"routes":["梵度天"]})
        self.assertEqual(base["pill_thresholds"],self.attack(maps=areas,sect_exchange="仙宗")["pill_thresholds"])
        self.assertEqual(base["pill_thresholds"]["days"],32)
        blood={k:r["materials"]["血精草"] for k,r in base["pill_thresholds"]["maps"].items()}
        row=blood["梵度天"]
        self.assertEqual(row["sample_rounds"],131)
        self.assertEqual(row["trade"]["donor_sample_rounds"],231)
        self.assertEqual(row["trade"]["usable_lots"],74)
        self.assertAlmostEqual(row["remaining_gap_at_measured_mean"],22500-740-264*336*32/131)
        self.assertEqual(blood["玄胎天"]["measured_per_100"],0)
        for area in ("始皇天","枉死地狱"):
            other=blood[area]
            self.assertIsNone(other["measured_per_100"])
            self.assertIsNone(other["remaining_gap_at_measured_mean"])
            self.assertEqual(other["trade"]["usable_lots"],0)
            self.assertAlmostEqual(other["direct_per_100_after_available_trades"],22500*100/(32*336))
            self.assertAlmostEqual(other["trade"]["direct_per_100_if_quota_funded"],12510*100/(32*336))

    def test_target_keeps_pill_donors_daily_holds_and_one_initial_quota(self):
        opts=dict(maps=["始皇天"], sect_exchange="神宗",inventory={"朱雀果":101,"血精草":5},
                  daily_reserve={"朱雀果":20,"血精草":12},daily_income={"血精草":2},
                  keep={"朱雀果":12}, sample_deadline_days=3, step_interval_ms=10000)
        result=self.attack(**opts)
        area=result["pill_thresholds"]["maps"]["始皇天"]
        self.assertEqual(area["total_rounds"],3*result["exploration_budgets"]["始皇天"]["max_rounds_24h"])
        blood=area["materials"]["血精草"]
        self.assertEqual(blood["need_from_runs"],22525)
        self.assertEqual(blood["trade"]["usable_lots"],2)
        with_cap=self.attack(**opts,remaining_lots={"血精草":1})
        self.assertEqual(with_cap["pill_thresholds"]["maps"]["始皇天"]["materials"]["血精草"]["trade"]["credit"],10)
        for value in (0, True, 365.1, 366):
            with self.assertRaises(ValueError):
                self.attack(sample_deadline_days=value)

    def test_wine_keeps_energy_distinct_from_liquid_and_includes_daily_reserves(self):
        config=dict(inventory={"灵液":900,"人参":100,"千年虫草":100,"血精草":100,"太玄果":100},
                    keep={"血精草":1},wine={"level_id":91,"wines":["金琼酒","赤元酿"],"ticks_per_drink":12})
        result=plan_actions(config,self.cat)["wine"]
        self.assertEqual(result["fastest_by_stock"],["金琼酒"])
        config["wine"]["energy"]=70
        result=plan_actions(config,self.cat)["wine"]
        self.assertEqual(result["fastest_by_stock"],["金琼酒（仙品）"])
        self.assertEqual(result["options"][1]["extra_xp"],15000*12)
        self.assertEqual(result["options"][-1]["missing"],{"血精草":1})

    def test_keep_and_exchange_lots_use_the_same_alias(self):
        dose = {"四品洗髓丹": {"used": 49, "seconds_each": 50}}
        result = self.project(maps=["库存"], pills=dose, keep={"人参": 1},
                              inventory={"千年人参": 120, "何首乌": 120, "血精草": 120})
        self.assertIsNone(result["horizons"][1]["selected"])
        daily = dict(sect_exchange="仙宗", daily_crafts={"养魂丹": {"attempts": 10}, "金琼酒": {"attempts": 1}},
                     daily_income={"忘忧草": 10, "灵液": 700})
        self.assertEqual(self.attack(**daily)["earliest_pill_resources"]["days"], 40)
        for label in ("何首乌", "千年何首乌"):
            result = self.attack(**daily, remaining_lots={label: 0})
            self.assertEqual(result["earliest_pill_resources"]["days"], 43)
            self.assertEqual(result["map_projections"]["梵度天"]["pill_resource_only"]["exchange_lots"], {})

    def test_same_disputed_source_is_not_a_new_independent_observation(self):
        source = self.cat.get("exploration_samples")["source"]
        for count in (280, 192):
            extra = dict(source=source + "/?from=test", map="天1", totals={"血精草": count},
                         rounds=100, batch_id="other")
            for only in (False, True):
                with self.subTest(count=count, only=only), self.assertRaisesRegex(ValueError, "冲突.*血精草"):
                    self.attack(only_input_batches=only, additional_batches=[extra])
        fresh = dict(source="independent fixture", map="天1", totals={"血精草": 280}, rounds=100)
        result = self.attack(additional_batches=[fresh])["map_projections"]["梵度天"]
        self.assertEqual(result["sample_rounds"]["血精草"], 231)
        self.assertEqual(result["sample_rounds"]["千年何首乌"], 131)

    def test_default_rounds_and_known_step_limit(self):
        initial = self.attack()
        self.assertEqual(initial["earliest_pill_resources"]["days"], 34)
        first = initial["map_projections"]["梵度天"]
        self.assertIsNone(first["max_rounds_24h"])
        self.assertEqual(first["rounds"]["梵度天"], 336)
        self.assertEqual([first["sample_rounds"][k] for k in ("千年人参", "千年何首乌", "血精草")],
                         [231, 131, 131])
        capped = self.attack(step_interval_ms=3000)
        self.assertIn("288", capped["pending"]["梵度天"])
        row = capped["map_projections"]["梵度天"]
        self.assertEqual(row["requested_daily_rounds"], 336)
        self.assertEqual(row["max_rounds_24h"], 288)
        self.assertEqual(row["rounds"], {"梵度天": 288})
        self.assertEqual(row["exploration_seconds_daily"], 86400)
        self.assertEqual(row["stone_expense_per_day"], 288 * 500)
        self.assertAlmostEqual(row["stone_net_per_day"], 288 * (112154/131 - 500))
        self.assertAlmostEqual(row["observation"]["血精草"]["per_day"], 288 * 264/131)
        self.assertEqual(capped["earliest_pill_resources"]["days"], 39)
        manual = self.attack(step_interval_ms=3000, daily_rounds=288)
        self.assertEqual(row["supply"], manual["map_projections"]["梵度天"]["supply"])
        self.assertNotIn("梵度天", manual["pending"])

    def test_no_complete_round_in_day(self):
        blocked = self.attack(step_interval_ms=900000)
        self.assertEqual(blocked["exploration_budgets"]["梵度天"]["effective_daily_rounds"], 0)
        self.assertNotIn("梵度天", blocked["map_projections"])
        self.assertIsNone(blocked["earliest_pill_resources"]["days"])

    def test_different_map_lengths_share_one_clock_and_one_daily_income(self):
        rows = [dict(map="地肺山", source="a", rounds=1, totals={"人参": 5, "何首乌": 5}),
                dict(map="天一", source="b", rounds=1, totals={"血精草": 5})]
        result = self.project(maps=["地肺山", "天一"], daily_income={"忘忧草": 10}, mix_step=32,
                              pills={"一品洗髓丹": {"used": 49, "seconds_each": 20}},
                              step_interval_ms=3000, only_input_batches=True, additional_batches=rows)
        mixed = result["map_projections"]["地肺山×32+梵度天×280"]
        self.assertEqual(mixed["exploration_seconds_daily"], (25*32 + 100*280) * 3)
        self.assertEqual(mixed["effective_daily_rounds"], 312)
        self.assertEqual(mixed["supply"]["忘忧草"], 10)
        self.assertEqual(mixed["supply"]["血精草"], 1400)
        self.assertEqual(mixed["supply"]["千年人参"], 160)

    def test_unknown_or_mixed_stone_basis_stays_out_of_income(self):
        def plan(*rows):
            return self.project(only_input_batches=True, additional_batches=rows,
                                daily_income={"灵石": 42}, cost_per_round={"天1": 500}
                                )["map_projections"]["梵度天"]
        raw = dict(source="a", map="梵度天", rounds=1, totals={"灵石": 856, "血精草": 2})
        self.assertEqual(plan(raw)["stone_net_per_day"], 356 * 336)
        unknown = plan(dict(raw, stone_basis="unknown"))
        self.assertIsNone(unknown["stone_net_per_day"])
        self.assertEqual(unknown["supply"]["灵石"], 42)
        net = dict(raw, source="b", stone_basis="net", totals={"灵石": 356})
        mixed = plan(net, dict(raw, stone_basis="gross"))
        self.assertEqual(mixed["stone_basis"], "mixed")
        self.assertNotIn("灵石", mixed["observation"])
        self.assertEqual(mixed["sample_rounds"]["血精草"], 1)
        self.assertEqual(mixed["supply"]["灵石"], 42)
        self.assertEqual(plan(net)["stone_net_per_day"], 356 * 336)
