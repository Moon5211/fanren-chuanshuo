"""从旧包原始耗材与逐次支付枚举独立复核普通重铸报价。"""
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path
import sqlite3
import unittest

from tools.planner import Catalog, plan_actions
from tools.reforge import reforge_plan, rune_types


ROOT = Path(__file__).resolve().parents[1]
LEGS = ("空冥石", "陨母", "玄星石")
SWORD = ("墨烛铁", "不周石", "星蓝石")
MIX = "fewest_fire_for_funded_attempts"


def enumerate_payments(count, costs, stock):
    """每次可不做、付金属或付火髓，先最大化次数再最小化火髓。"""
    outcomes = []
    for sequence in product((None, *costs), repeat=count):
        spent = Counter()
        for choice in sequence:
            if choice is not None:
                spent.update(choice)
        if all(n <= stock.get(k, 0) for k, n in spent.items()):
            outcomes.append((sequence.count(None), spent["火髓"], dict(spent)))
    return min(outcomes, key=lambda outcome: outcome[:2])


class ReforgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def quote(self, item_id=7516, **options):
        return reforge_plan(self.cat, item_id=item_id, **options)

    def test_pre_jinxian_costs_by_item_against_sqlite(self):
        db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        self.addCleanup(db.close)
        names = dict(db.execute("SELECT _ID, _Name FROM apk_tableitem"))

        def cost(raw):
            pairs = [part.split(",") for part in raw.rstrip(";").split(";")]
            return {names[int(k)]: int(n) for k, n in pairs}

        counts = Counter()
        for key, level, quality, raw1, raw2 in db.execute("""
            SELECT c._ItemID,i._Level,i._Quality,c._Cost1,c._Cost2
              FROM apk_tablechongzhu c JOIN apk_tableitem i ON i._ID=c._ItemID
             WHERE i._Level BETWEEN 1 AND 140"""):
            with self.subTest(item_id=key):
                result = self.quote(key)
                self.assertEqual((result["wear_level"], result["quality"]), (level, quality))
                metals, fire = cost(raw1), cost(raw2)
                self.assertEqual((len(metals), len(set(metals.values())), set(fire)), (3, 1, {"火髓"}))
                counts[fire["火髓"]] += 1
                for factor, plan in enumerate(result["plans"], 1):
                    for mode, materials in (("cost1", metals), ("cost2", fire)):
                        expected = {k: n * factor for k, n in materials.items()}
                        self.assertEqual(plan["costs"][mode]["each"], expected)
        self.assertEqual(counts, {30: 345, 50: 1190})

    def test_identical_grade_and_metals_do_not_imply_same_fire_price(self):
        ring, crown = [self.quote(item) for item in (802, 1018)]
        self.assertEqual((ring["quality"], crown["quality"]), (7, 7))
        a, b = [r["plans"][0]["costs"] for r in (ring, crown)]
        self.assertEqual(a["cost1"]["each"], b["cost1"]["each"])
        self.assertEqual([r["cost2"]["each"]["火髓"] for r in (a, b)], [30, 50])

    def test_two_attempts_one_lock_and_switching_required(self):
        stock = {**dict.fromkeys(LEGS + SWORD, 1200), "火髓": 150}
        before = stock.copy()
        options = dict(attempts=2, ordinary_furnace=True, inventory=stock)
        legs = self.quote(1052, **options)
        sword = self.quote(7516, **options)
        self.assertEqual(stock, before)
        self.assertEqual([p[MIX]["total_cost"] for p in legs["plans"]],
                         [dict.fromkeys(LEGS, 500), dict.fromkeys(LEGS, 1000)])
        free, locked = sword["plans"]
        self.assertEqual(free[MIX]["total_cost"], dict.fromkeys(SWORD, 1000))
        self.assertEqual(locked["costs"]["cost1"]["gap"], dict.fromkeys(SWORD, 800))
        self.assertEqual(locked["costs"]["cost2"]["gap"], {"火髓": 50})
        self.assertEqual([r["maximum_attempts"] for r in locked["costs"].values()], [1, 1])
        self.assertEqual(locked[MIX], dict(cost1_attempts=1, cost2_attempts=1, unfunded=0,
                                         fire_spent=100, total_cost={**dict.fromkeys(SWORD, 1000), "火髓": 100}))
        self.assertIn("每次可改选", sword["scope"])

    def test_payment_frontier_matches_independent_enumeration(self):
        for item, metals, single, fire in ((1052, LEGS, 250, 30), (7516, SWORD, 500, 50)):
            for lock in (0, 1):
                n, f = single * (lock + 1), fire * (lock + 1)
                prices = [dict.fromkeys(metals, n), {"火髓": f}]
                for ore, flames in product((0, n-1, n, 2*n-1, 2*n, 4*n), (0, f-1, f, 2*f, 3*f)):
                    stock = {**dict.fromkeys(metals, 4*n), metals[-1]: ore, "火髓": flames}
                    with self.subTest(item=item, lock=lock, ore=ore, fire=flames):
                        result = self.quote(item, attempts=3, ordinary_furnace=True, inventory=stock)
                        mix = result["plans"][lock][MIX]
                        self.assertEqual((mix["unfunded"], mix["fire_spent"], mix["total_cost"]),
                                         enumerate_payments(3, prices, stock))

    def test_unknown_stock_differs_from_zero_and_missing_one_material(self):
        unknown = self.quote()
        self.assertIsNone(unknown["plans"][0][MIX])
        self.assertIsNone(unknown["plans"][0]["costs"]["cost1"]["gap"])
        self.assertIsNone(unknown["plans"][1]["furnace_met"])
        self.assertIsNone(unknown["furnace"]["trial_met"])
        self.assertIsNone(unknown["furnace"]["first_cost_gap"])
        empty = self.quote(inventory={})["plans"][0]
        self.assertEqual(empty[MIX]["unfunded"], 1)
        self.assertEqual(empty["costs"]["cost1"]["gap"], dict.fromkeys(SWORD, 500))
        partial = self.quote(inventory={"不周石": 5000, "墨烛铁": 5000, "火髓": 49})["plans"][0]
        self.assertEqual(partial["costs"]["cost1"]["gap"], {"星蓝石": 500})
        self.assertEqual(partial[MIX]["total_cost"], {})

    def test_vault_and_wear_conditions_are_not_payment(self):
        for trial, liquid, met, gap in ((60, 24, False, 1), (61, 25, True, 0)):
            result = self.quote(ordinary_furnace=False, trial_cleared=trial, level_id=100,
                                inventory={"玄天灵液": liquid, "火髓": 100})
            furnace = result["furnace"]
            self.assertEqual((furnace["item_id"], furnace["trial"], furnace["cost"]),
                             (1964, 61, {"玄天灵液": 25}))
            self.assertEqual((furnace["trial_met"], furnace["first_cost_gap"]), (met, gap))
            self.assertFalse(result["wear_met"])
            self.assertEqual([p["furnace_met"] for p in result["plans"]], [True, False])
            self.assertEqual(result["plans"][0][MIX]["fire_spent"], 50)
        owned = self.quote(ordinary_furnace=True, trial_cleared=61, level_id=101, inventory={})
        self.assertTrue(owned["wear_met"])
        self.assertIsNone(owned["furnace"]["first_cost_gap"])
        self.assertTrue(owned["plans"][1]["furnace_met"])
        with self.assertRaises(ValueError):
            self.quote(ordinary_furnace=True, trial_cleared=60)

    def test_conditional_realm_gate_is_earlier_than_the_map_gate(self):
        # apk_tablexuantantrial: 47=(3,66), 61=(6,1044).
        unknown = self.quote()["furnace"]
        self.assertEqual((unknown["trial_realm_gate"], unknown["minimum_level_if_sequential"],
                          unknown["realm_if_sequential"]), (47, 66, "合体6阶"))
        self.assertIsNone(unknown["level_met_if_sequential"])
        for trial in (46, 47, 60, 61):
            with self.subTest(trial=trial):
                low = self.quote(1052, level_id=65, trial_cleared=trial)
                self.assertTrue(low["wear_met"])
                self.assertFalse(low["furnace"]["level_met_if_sequential"])
                self.assertEqual("warning" in low["furnace"], trial >= 47)
                eligible = self.quote(1052, level_id=66, trial_cleared=trial)["furnace"]
                self.assertTrue(eligible["level_met_if_sequential"])
                self.assertEqual(eligible["trial_met"], trial >= 61)
                self.assertNotIn("warning", eligible)
        self.assertIn("warning", self.quote(1052, level_id=65, ordinary_furnace=True)["furnace"])

    def test_grade_preview_and_preparation_boundary(self):
        for key, grade, expected in ((7515, 9, [1, 3]), (7516, 10, [2, 4]),
                                     (5330, 15, [2, 4]), (5331, 16, [3, 5])):
            result = self.quote(key)
            self.assertEqual(result["quality"], grade)
            self.assertEqual([p["locked_runes"] for p in result["plans"]], [0, 1])
            self.assertEqual([p["new_rune_preview"] for p in result["plans"]],
                             [expected, [n-1 for n in expected]])
        self.assertFalse(self.quote(7521, level_id=140)["wear_met"])
        self.assertTrue(self.quote(7521, level_id=141)["wear_met"])
        with self.assertRaises(ValueError):
            self.quote(7522)

    def test_planner_applies_reserve_once_and_rejects_nested_inventory(self):
        args = dict(item_id=7516, attempts=2, ordinary_furnace=True)
        config = dict(reforge=args, inventory={**dict.fromkeys(SWORD, 1200), "火髓": 150},
                      keep={"星蓝石": 201, "火髓": 50})
        before = deepcopy(config)
        plan = plan_actions(config, self.cat)["reforge"]["plans"][1]
        self.assertEqual(config, before)
        self.assertEqual((plan[MIX]["unfunded"], plan[MIX]["total_cost"]), (1, {"火髓": 100}))
        for key in ("inventory", "keep"):
            with self.assertRaises(ValueError):
                plan_actions({"reforge": {**args, key: {}}}, self.cat)

    def test_invalid_inputs_are_not_counts(self):
        for key, invalid in (("item_id", (True, -1, "7516")), ("attempts", (False, 0, -1, 1.5)),
                             ("ordinary_furnace", (1, "是")), ("level_id", (0, 142, True)),
                             ("trial_cleared", (-1, True)), ("inventory", ([], ["火髓"], False, 1, {212: 1}, {" ": 0},
                              {"火髓": -1}, {"火髓": 1.5}, {"火髓": True}))):
            for value in invalid:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.quote(**{key: value})

    def test_observed_runes_separate_points_percent_and_preview(self):
        rows = deepcopy(self.cat.get("gear_runes"))
        evidence = rune_types(rows)
        self.assertEqual(self.cat.get("gear_rune_ui"), [evidence])
        self.assertEqual(Counter(r["unit"] for r in rows), {"点": 12, "%": 7, "次": 1})
        with self.assertRaises(ValueError):
            rune_types(rows[:-1] + [rows[0]])
        panels = {r["item_id"]: r for r in self.cat.get("gear_rune_panels")}
        self.assertEqual([(r["name"], r["value"]) for r in panels[1052]["runes"]],
                         [("防御", 1024), ("攻击", 344)])
        self.assertEqual([(r["type_id"], r["value"], r["unit"]) for r in panels[7516]["runes"]],
                         [(27, 29, "%"), (13, 4099, "点"), (21, 5955, "点")])
        self.assertNotIn("choice", panels[1052])
        self.assertNotIn("choice", panels[4200])
        self.assertEqual(panels[4200]["stage"], "精炼后预览")
