"""Fixed orders replayed against the real pre-Jinxian shards and a tick oracle."""
from copy import deepcopy
import json
import unittest

from tools.inner_route import inner_route
from tools.planner import Catalog
from tools.pre_jinxian import route_budget


def order(at=5, code=2, current=0, target=1, **kwargs):
    return dict(at_level=at, id=code, current=current, target=target, **kwargs)


class InnerRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def scenario(self, orders, **kwargs):
        params = dict(start_level=5, target_level=6, balance=0, base_per_tick=10, orders=orders)
        return inner_route(self.cat, **dict(params, **kwargs))

    def test_empty_schedule_matches_all_140_breakthroughs(self):
        args = dict(start_level=1, target_level=141, balance=23, base_per_tick=17173,
                    bonus_per_tick=200, bonus_ticks=30, tick_seconds=3)
        plan = self.scenario([], **args)
        self.assertEqual(len(plan["breakthroughs"]), 140)
        self.assertEqual(plan["target"], "金仙1阶")
        self.assertEqual(plan["baseline"], plan["cost_only"])
        self.assertEqual(plan["baseline"], plan["with_speed"])
        reference = route_budget(self.cat, {}, **args)
        self.assertEqual(plan["xp_display_sum"], reference["xp_display_sum"])
        self.assertEqual(plan["display_scenarios"], reference["display_scenarios"])
        for r in reference["route"]:
            self.assertEqual(r["elapsed_seconds"], plan["breakthroughs"][r["to_id"]-2]["elapsed_seconds"])
        json.dumps(plan, allow_nan=False)

    def test_paid_per_rank_and_rate_starts_next_tick(self):
        plan = self.scenario([order(target=2)])
        self.assertEqual(plan["xp_display_sum"], 414)
        self.assertEqual([plan[k]["ticks"] for k in ("baseline", "cost_only", "with_speed")], [42, 44, 37])
        self.assertEqual(plan["delay_seconds"], -25)
        self.assertEqual([r["elapsed_seconds"] for r in plan["upgrades"]], [5, 10])
        self.assertEqual([r["balance"] for r in plan["upgrades"]], [0, 1])
        self.assertEqual(plan["with_speed"]["balance"], 7)
        self.assertEqual(plan["with_speed"]["inner_cost"], 20)
        self.assertTrue(all(r["gain_basis"] == "linear_scenario" for r in plan["upgrades"]))

    def test_tick_oracle_with_late_unlocks_shared_bonus_and_split_id(self):
        orders = [order(), order(7, 3, measured_per_tick=[4]), order(7, 2, 1, 2)]
        snapshot = deepcopy(orders)
        for duration in (1, 3, 25, 1000):
            plan = self.scenario(orders, start_level=4, target_level=8, balance=272, base_per_tick=7,
                                 bonus_per_tick=5, bonus_ticks=duration, tick_seconds=4)
            # Current-stage XP, with purchases inserted before leaving each stage.
            timeline = [(276, 0), (10, 1), (414, 0), (685, 0), (20, 4), (10, 1), (853, 0)]
            ticks, rate, bank = 0, 7, 272
            paid, crossed = [], []
            for cost, gain in timeline:
                while bank < cost:
                    bank += rate + (5 if ticks < duration else 0)
                    ticks += 1
                bank -= cost
                rate += gain
                (paid if gain else crossed).append((ticks*4, bank, rate))
            for key, expected in (("upgrades", paid), ("breakthroughs", crossed)):
                self.assertEqual([(v["elapsed_seconds"], v["balance"], v["rate_per_tick"])
                                  for v in plan[key]], expected)
            self.assertEqual(plan["with_speed"]["bonus_xp"], 5*min(ticks, duration))
            self.assertEqual([r["id"] for r in plan["upgrades"]], [2, 3, 2])
            self.assertEqual(plan["upgrades"][1]["gain_basis"], "measured_input")
        self.assertEqual(orders, snapshot)

    def test_zero_measured_is_not_missing_and_initial_rate_already_includes_prior_ranks(self):
        measured = self.scenario([order(current=1, target=3, measured_per_tick=[0, 0])])
        self.assertEqual(measured["with_speed"], measured["cost_only"])
        self.assertEqual(measured["with_speed"]["inner_cost"], 30)
        self.assertEqual(measured["delay_seconds"], 15)
        self.assertEqual(measured["with_speed"]["rate_per_tick"], 10)
        self.assertEqual(self.scenario([order(current=1, target=3)])["with_speed"]["rate_per_tick"], 12)

    def test_same_level_order_matters_and_non_speed_has_no_xp_value(self):
        fast, attack = order(11), order(11, 4)
        early = self.scenario([fast, attack], start_level=11, target_level=12)
        late = self.scenario([attack, fast], start_level=11, target_level=12)
        self.assertLess(early["delay_seconds"], late["delay_seconds"])
        self.assertEqual(early["cost_only"], late["cost_only"])
        self.assertEqual(early["upgrades"][1]["gain_basis"], "not_speed")
        self.assertEqual(early["with_speed"]["rate_per_tick"], 11)
        self.assertEqual(early["with_speed"]["inner_cost"], 203)
        auto = self.scenario([order(3, 1)], start_level=3, target_level=4)
        self.assertEqual(auto["with_speed"], auto["cost_only"])

    def test_no_elapsed_time_does_not_spend_bonus_and_no_payments_before_unlock(self):
        order40 = order(93, 40, 0, 1)
        # Exact balance for stages 91-92, 真元 rank 1, and stage 93.
        funds = 2305957000 + 2404770000 + 60815530 + 2505627000
        plan = self.scenario([order40], start_level=91, target_level=94, balance=funds,
                             bonus_ticks=10, bonus_per_tick=100)
        self.assertEqual(plan["with_speed"]["bonus_ticks_used"], 0)
        self.assertEqual(plan["with_speed"]["balance"], 0)
        self.assertEqual([v["rate_per_tick"] for v in plan["breakthroughs"]], [10, 10, 659])
        self.assertEqual(plan["upgrades"][0]["elapsed_seconds"], 0)

    def test_path_across_realms_counts_only_requested_costs(self):
        plan = self.scenario([order(94, 40, 1, 3), order(101, 44)], start_level=94, target_level=141,
                             balance=1000, base_per_tick=50000)
        self.assertEqual(plan["xp_display_sum"], 478637580000)
        self.assertEqual(plan["with_speed"]["inner_cost"], 121631060 + 182446590 + 173003460)
        self.assertEqual(plan["with_speed"]["rate_per_tick"], 50000 + 2*649 + 761)
        self.assertEqual([r["name"] for r in plan["upgrades"]], ["真元", "真元", "仙胎"])

    def test_candidate_reference_is_not_a_payment_or_an_inferred_zero(self):
        args = dict(start_level=93, target_level=94)
        bare = self.scenario([], **args)
        noted = self.scenario([], trained={"38": 0, 39: 5}, **args)
        for key in ("baseline", "cost_only", "with_speed", "delay_seconds", "xp_display_sum", "upgrades"):
            self.assertEqual(bare[key], noted[key])
        refs = noted["breakthroughs"][0]["inner_candidates"]
        self.assertEqual([(r["id"], r["reference_rank"], r["current_rank"], r["progress_source"],
                           r["covered"]) for r in refs],
                         [(38, 7, 0, "trained", False), (39, 5, 5, "trained", True),
                          (40, 1, None, "unknown", None)])
        self.assertIsNone(refs[-1]["progress_level"])
        self.assertTrue(all(r["covered"] is None for r in bare["breakthroughs"][0]["inner_candidates"]))

    def test_reference_snapshot_changes_only_after_the_scheduled_upgrade(self):
        # Even with enough XP to finish immediately, level order still matters.
        args = dict(start_level=93, target_level=97, balance=10**12)
        orders = [order(94, 40, 1, 3), order(96, 40, 3, 7)]
        plan = self.scenario(orders, **args)
        history = [next(r for r in step["inner_candidates"] if r["id"] == 40)
                   for step in plan["breakthroughs"]]
        self.assertEqual([r["current_rank"] for r in history], [1, 3, 3, 7])
        self.assertEqual([r["reference_rank"] for r in history], [1, 3, 5, 7])
        self.assertEqual([r["progress_level"] for r in history], [93, 94, 94, 96])
        self.assertEqual([r["covered"] for r in history], [True, True, False, True])
        self.assertEqual([r["progress_source"] for r in history], ["order_current"] + ["upgrade"]*3)
        explicit = self.scenario(orders, trained={"40": 1}, **args)
        self.assertEqual(explicit["breakthroughs"][0]["inner_candidates"][-1]["progress_source"], "trained")
        self.assertEqual(explicit["with_speed"], plan["with_speed"])

    def test_two_danling_ids_do_not_share_progress(self):
        plan = self.scenario([], start_level=28, target_level=114, trained={12: 10})
        by_level = {r["level_id"]: r["inner_candidates"] for r in plan["breakthroughs"]}
        a, b = by_level[28][-1], by_level[113][-1]
        self.assertEqual((a["name"], b["name"]), ("丹灵", "丹灵"))
        self.assertEqual((a["id"], a["covered"], b["id"], b["covered"]), (12, True, 50, None))
        self.assertEqual(by_level[30], [])
        self.assertEqual(plan["with_speed"]["inner_cost"], 0)

    def test_invalid_trained_or_conflicting_initial_progress(self):
        for ranks in ([], {2: 1, "2": 1}, {True: 1}, {2: False}, {"2": -1}, {2: 11}, {1: 2},
                      {3: 1}, {64: 0}, {"凝气术": 1}, {2: None}, {2: 1}):
            with self.subTest(trained=ranks), self.assertRaises(ValueError):
                self.scenario([order()], trained=ranks)

    def test_bad_inputs_and_missing_current_are_not_silently_repaired(self):
        bad = [None, {}, [1], [dict(at_level=5, id=2, target=1)], [order(current=False)],
               [order(current=-1)], [order(target=1.0)], [order(target=11)], [order(5, 1, 0, 2)],
               [order(target=0)], [order(current=2, target=1)], [order(4)], [order(12)],
               [order(5, 3)], [order(7, 3, 1, 2)], [order(5, 64)], [order(5, 999)],
               [order(7), order(6, 2, 1, 2)], [order(), order()], [order(), order(6, 2, 2, 3)],
               [order(11, 4, measured_per_tick=[1])], [order(extra=1)]]
        for value in (None, 1, [], [-1], [True], [0.5], [1, 2]):
            bad.append([order(measured_per_tick=value)])
        for orders in bad:
            with self.subTest(orders=orders), self.assertRaises(ValueError):
                self.scenario(orders, target_level=12)
        for kwargs in ({"target_level": 142}, {"balance": -1}, {"base_per_tick": None},
                       {"base_per_tick": 0}, {"bonus_ticks": 2}, {"bonus_per_tick": 1}, {"tick_seconds": 0}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.scenario([], **kwargs)

    def test_conflicting_evidence_does_not_supply_a_linear_rate(self):
        catalog = {k: deepcopy(self.cat.get(k)) for k in
                   ("pre_jinxian", "ascend_breakthroughs", "inner_training", "inner_ranks")}
        catalog["inner_training"][1]["effect_conflict"] = True
        args = dict(start_level=5, target_level=6, balance=0, base_per_tick=10)
        with self.assertRaisesRegex(ValueError, "实测"):
            inner_route(catalog, orders=[order()], **args)
        plan = inner_route(catalog, orders=[order(measured_per_tick=[3])], **args)
        self.assertEqual(plan["with_speed"]["rate_per_tick"], 13)
