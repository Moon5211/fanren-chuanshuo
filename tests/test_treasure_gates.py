"""Public 1.1.6 exchange checks, independent of progress rows used to display stars."""
import json
import unittest
from pathlib import Path

from tools.planner import Catalog, plan_actions


class TreasureGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def plan(self, liquid=80, *, cat=None, **kwargs):
        args = dict(level_id=101, bottle=0, lotus=0, reserve=[])
        args.update(kwargs)
        return plan_actions({"inventory":{"玄天灵液":liquid, "灵液":999999},
                             "treasure":args}, cat or self.cat)["treasure"]

    def test_floor_and_cleared_have_distinct_boundaries(self):
        for name, floor, cost in (("紫晶瓶",1,1), ("净心莲台",10,5)):
            with self.subTest(name=name):
                blocked = self.plan(cost, current_floor=floor, free_slots=1)
                self.assertEqual(blocked["trial_cleared"], floor-1)
                self.assertFalse(blocked["status"][name]["next_step"]["ready_now"])
                r = self.plan(cost, current_floor=floor+1, free_slots=1)
                self.assertEqual(r, self.plan(cost, trial_cleared=floor, free_slots=1))
                self.assertEqual(r, self.plan(cost, trial_cleared=floor, current_floor=floor+1, free_slots=1))
                self.assertTrue(r["status"][name]["next_step"]["ready_now"])
                self.assertTrue(r["status"][name]["first_purchase"]["exchange_now"])
                low = self.plan(cost-1, current_floor=floor+1, free_slots=1)
                self.assertFalse(low["status"][name]["first_purchase"]["liquid_met"])
                self.assertFalse(low["status"][name]["next_step"]["ready_now"])

    def test_compass_requires_passing_91_and_forty_drops(self):
        opts = dict(reserve=["天引罗盘"], free_slots=1)
        item, = self.plan(40, current_floor=91, **opts)["reserve_items"]
        self.assertEqual((item["trial"],item["gate"],item["gate_id"],item["min_current_floor"]),
                         (91,"剧毒魔界北域",1252,92))
        self.assertEqual((item["realm_trial"],item["min_level_if_sequential"]), (88,101))
        self.assertFalse(item["trial_reached"])
        self.assertFalse(item["exchange_now"])
        self.assertTrue(self.plan(40, current_floor=92, **opts)["reserve_exchange"]["exchange_now"])
        self.assertFalse(self.plan(39, current_floor=92, **opts)["reserve_exchange"]["exchange_now"])
        self.assertIsNone(self.plan(40, **opts)["reserve_exchange"]["exchange_now"])
        self.assertFalse(self.plan(40, level_id=100, **opts)["reserve_exchange"]["exchange_now"])

    def test_full_bag_blocks_acquisition_but_allows_upgrade_and_reserve(self):
        r = self.plan(41, reserve=["天引罗盘"], bottle=1, current_floor=92, free_slots=0)
        self.assertFalse(r["reserve_exchange"]["exchange_now"])
        self.assertEqual(r["now"]["reserved"], 40)
        self.assertIsNone(r["status"]["紫晶瓶"]["first_purchase"])
        step = r["status"]["紫晶瓶"]["next_step"]
        self.assertFalse(step["acquisition"])
        self.assertTrue(step["ready_with_reserve"])
        self.assertFalse(r["status"]["净心莲台"]["next_step"]["ready_now"])
        top, = r["now"]["frontier"]
        self.assertEqual((top["bottle"],top["lotus"],top["remaining"],top["first_purchases"]), (2,0,40,0))
        for key in ("now","without_reserve","by_goal"):
            self.assertTrue(all(p["lotus"]==0 for p in r[key]["frontier"]))
            self.assertEqual(r[key]["slot_recheck_pairs"], 0)

    def test_one_slot_separates_conditional_pairs(self):
        opts = dict(current_floor=11, level_id=26)
        one = self.plan(free_slots=1, **opts)["now"]
        self.assertEqual((one["affordable_pairs"], one["slot_recheck_pairs"]), (7,9))
        self.assertEqual([(p["bottle"],p["lotus"]) for p in one["frontier"]], [(3,0),(0,3)])
        self.assertTrue(all(p["bag_met"] for p in one["frontier"]))
        extra, = one["slot_recheck_frontier"]
        self.assertEqual((extra["bottle"], extra["lotus"], extra["first_purchases"]), (3,3,2))
        self.assertIsNone(extra["bag_met"])
        two = self.plan(free_slots=2, **opts)["now"]
        self.assertEqual((two["affordable_pairs"],two["slot_recheck_pairs"]), (16,0))
        self.assertTrue(two["frontier"][0]["bag_met"])
        unknown = self.plan(**opts)
        self.assertEqual(unknown["now"]["affordable_pairs"], 16)
        self.assertIsNone(unknown["now"]["frontier"][0]["bag_met"])
        self.assertIsNone(unknown["status"]["紫晶瓶"]["next_step"]["ready_now"])

    def test_reserve_checks_are_separate_from_holding_funds(self):
        opts = dict(reserve=["虚天鼎","天引罗盘"], current_floor=92)
        one = self.plan(70, free_slots=1, **opts)
        self.assertTrue(all(p["exchange_now"] for p in one["reserve_items"]))
        self.assertIsNone(one["reserve_exchange"]["exchange_now"])
        self.assertEqual(one["now"]["reserved"], 70)
        self.assertTrue(one["status"]["紫晶瓶"]["next_step"]["ready_now"])
        self.assertFalse(one["status"]["紫晶瓶"]["next_step"]["ready_with_reserve"])
        self.assertFalse(self.plan(69, free_slots=2, **opts)["reserve_exchange"]["exchange_now"])
        self.assertTrue(self.plan(70, free_slots=2, **opts)["reserve_exchange"]["exchange_now"])

    def test_invalid_progress_and_slot_counts(self):
        for kwargs in (dict(current_floor=0), dict(current_floor=True), dict(current_floor=147),
                       dict(current_floor=11, trial_cleared=11), dict(current_floor=11,trial_cleared=True),
                       dict(current_floor=92,level_id=100), dict(current_floor=10,lotus=1),
                       dict(free_slots=-1), dict(free_slots=1.0), dict(free_slots=False)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.plan(**kwargs)

    def test_price_and_conditions_verified_against_ui_evidence(self):
        ui = json.loads((Path(__file__).resolve().parents[1]/"research/mizang_ui.json").read_text(encoding="utf8"))
        cat = Catalog()
        if "xuantian_ui" in cat.keys:
            self.assertEqual(cat.get("xuantian_ui"), [ui])
        else:
            cat.keys["xuantian_ui"] = []
            cat.cache["xuantian_ui"] = [ui]
        rules = self.plan(cat=cat)["exchange_rules"]
        self.assertEqual(rules["evidence"], "xuantian_ui")
        self.assertEqual((rules["cost_column"],rules["bag_slots"]), ("_Get",1))
        cat.get("xuantian_ui")[0]["exchange"]["current_floor_operator"] = ">="
        with self.assertRaisesRegex(ValueError,"兑换规则"):
            self.plan(cat=cat)
