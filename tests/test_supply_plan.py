"""Synthetic only. Compare material decisions with original old-client keys."""
from itertools import product
from pathlib import Path
import sqlite3
import unittest

from tools.planner import Catalog, plan_actions
from tools.pre_jinxian import best_pill_batches


class SupplyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()
        path = Path(__file__).resolve().parents[1]/"凡人传说.sqlite3"
        cls.db = sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
        cls.addClassCleanup(cls.db.close)

    def run_case(self, inventory=None, keep=None, **plan):
        return plan_actions(dict(inventory=inventory or {},keep=keep or {},supply=plan), self.cat)["supply"]

    def test_recipe_reverse_links(self):
        pills = self.cat.get("pill_decisions")
        self.assertEqual(len(pills),18)
        for row in pills:
            formula, = self.db.execute("""SELECT r._dan, r._itemid,i._UseLimit,
                a._Name, r._needitemnum1,b._Name, r._needitemnum2,c._Name, r._needitemnum3
                FROM apk_tableitem t JOIN apk_tableelixirsformula r ON r._dan=t._MinAttack
                JOIN apk_tableitem i ON r._itemid=i._ID JOIN apk_tableitem a ON a._ID=r._needitemid1
                JOIN apk_tableitem b ON b._ID=r._needitemid2 JOIN apk_tableitem c ON c._ID=r._needitemid3
                WHERE t._Type=18 AND t._ID=? AND t._Name=? AND i._Name=?""",
                (row["manual_id"],row["manual_name"],row["name"]))
            self.assertEqual(formula[:3],(row["formula_id"],row["item_id"],row["safe_use_count"]))
            self.assertEqual(dict(zip(formula[3::2],formula[4::2])),row["ingredients"])

    def test_all_high_plus_crossing(self):
        orders = {grade+"品仙丹":{"sect":"仙宗","quantity":14} for grade in "一二三四五"}
        pills = {g+"品"+p:{"used":0} for g in "七八九" for p in ("洗髓丹","浑天丹")}
        r = self.run_case(pills=pills,route=dict(start_level=91,orders=orders))
        self.assertEqual(r["target_gain"],{"攻击":12000,"防御":12000})
        self.assertEqual(r["materials"],{"天青菊":97800,"活气果":57300,"醉龙草":57300,"龙鳞果":81000})
        self.assertIsNone(r["best_by_group"])
        self.assertFalse(r["stock_covers_materials"])

    def test_carried_items_and_hold(self):
        orders = {"一品仙丹":{"sect":"仙宗","quantity":2}}
        route = dict(start_level=91,orders=orders)
        stock = {"天青菊":210,"活气果":370,"龙鳞果":210,"醉龙草":160,"一品仙丹":2,"七品洗髓丹":2}
        hold = {"七品洗髓丹":1,"一品仙丹":1}
        r = self.run_case(stock,hold,route=route,pills={"七品洗髓丹":{"used":48}})
        self.assertEqual(r["gap_before_exchange"],{"天青菊":160})
        self.assertEqual(r["carried_gain"],{"攻击":70})
        self.assertEqual(r["target_gain"],{"攻击":140})
        self.assertEqual(r["best_by_group"][0]["craft_gain"],0)
        r = self.run_case(stock,route=route,pills={"七品洗髓丹":{"used":48}})
        self.assertEqual(r["materials"],{})
        self.assertTrue(r["stock_covers_materials"])

    def test_talisman_opportunity(self):
        stock = {"天青菊":1500,"活气果":1500,"龙鳞果":1500,"灵墨":50,"五品乾天符":1}
        r = self.run_case(stock,pills={"七品洗髓丹":{"used":0}},talismans={"五品乾天符":2})
        self.assertEqual(r["symbol_cost"],{"天青菊":750,"活气果":750,"龙鳞果":750,"灵墨":50})
        self.assertEqual(r["without_new_symbols"][0]["craft_gain"],490)
        self.assertEqual(r["best_by_group"][0]["craft_gain"],210)
        self.assertEqual(r["symbols"]["五品乾天符"]["points_per_use"],23000)
        self.assertEqual(r["carried_gain"]["攻击"],0)

    def test_daily_indirect_competition(self):
        stock = {"天青菊":810,"活气果":710,"醉龙草":100,"龙鳞果":210,"忘忧草":10,"灵液":700}
        plan = dict(sect_exchange="仙宗",reserve_days=1,
                    daily_crafts={"养魂丹":{"attempts":10},"金琼酒":{"attempts":1}},
                    pills={"七品洗髓丹":{"used":49}})
        r = self.run_case(stock,**plan)
        self.assertTrue(r["stock_covers_materials"])
        self.assertEqual(r["exchange_lots"],{"千年人参":60,"千年何首乌":50,"千年虫草":10})
        self.assertEqual(r["best_by_group"][0]["craft_gain"],70)
        r = self.run_case(stock,{"天青菊":1},**plan)
        self.assertEqual(r["best_by_group"][0]["craft_gain"],0)
        self.assertFalse(r["stock_covers_materials"])
        self.assertIsNone(self.run_case(stock,remaining_lots={"人参":59},**plan)["best_by_group"])

    def test_shared_surplus_and_groups_are_exclusive(self):
        r = self.run_case({"天青菊":210,"龙鳞果":210,"活气果":210,"醉龙草":210},
                          pills={"七品洗髓丹":{"used":49},"七品浑天丹":{"used":49}})
        self.assertEqual(r["gap_before_exchange"],{"天青菊":210,"龙鳞果":210})
        self.assertEqual([x["craft_gain"] for x in r["best_by_group"]],[70,70])
        self.assertFalse(r["stock_covers_materials"])

    def test_compare_knapsack_with_exhaustive(self):
        rows = [dict(name=n,points=p,craft=3,unit=c) for n,p,c in
                (("七",70,210),("八",80,270),("九",90,330))]
        for cap in range(0,2600,7):
            best = max((70*a+80*b+90*c,-cost) for a,b,c in product(range(4), repeat=3)
                       if (cost:=210*a+270*b+330*c)<=cap)
            plan = best_pill_batches(rows,cap)
            self.assertEqual(best,(plan["craft_gain"],-plan["spend_each"]))

    def test_reserves_not_charged_twice(self):
        r = self.run_case(reserve_days=2,daily_reserve={"天青菊":20},
            exploration={"only_input_batches":True,"daily_rounds":10,"maps":["天一"],
                "additional_batches":[{"source":"fixture","map":"梵度天","rounds":10,"totals":{"天青菊":10}}]})
        self.assertEqual(r["maps"]["梵度天"]["pill_resource_only"]["days"],4)

    def test_sample_coverage_not_zero(self):
        r = self.run_case({"活气果":210,"龙鳞果":210},pills={"七品洗髓丹":{"used":49}},
            exploration={"daily_rounds":336,"maps":["天一","玄胎天","枉死地狱","始皇天"]})
        self.assertIn("枉死地狱",r["pending"])
        self.assertIn("天青菊",r["maps"]["始皇天"]["unobserved_targets"])
        self.assertIsNone(r["maps"]["始皇天"]["pill_resource_only"]["days"])
        self.assertEqual(r["maps"]["玄胎天"]["pill_resource_only"]["days"],1)
        self.assertEqual(r["maps"]["梵度天"]["pill_resource_only"]["days"],3)

    def test_reject_double_bookings_and_unknown(self):
        for bad in (dict(pills={"七品洗髓丹":{}}),dict(pills={"七品洗髓丹":{"used":51}}),
                    dict(pills={"七品洗髓丹":{"used":False}}),dict(pills={"七品仙丹":{"used":1}}),
                    dict(reserve_days=1),dict(daily_reserve={"灵液":1}),
                    dict(remaining_lots={"人参":0},talismans={"五品乾天符":1}),
                    dict(talismans={"丹":1}),dict(talismans={"五品坤地符":True}),
                    dict(daily_crafts={"七品洗髓丹":{"attempts":1}},reserve_days=1,pills={"七品洗髓丹":{"used":1}}),
                    dict(daily_reserve={"五品坤地符":1},reserve_days=1,talismans={"五品坤地符":1})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.run_case(**bad)

    def test_complete_basket_stops_before_map_mix(self):
        from tools.planner import supply_plan
        r = supply_plan(self.cat,{"七品洗髓丹":1},pills={"七品洗髓丹":{"used":49}},
                        exploration={"maps":["天一","玄胎天"],"daily_rounds":336,"mix_step":12})
        self.assertEqual((r["maps"],r["materials_ready_days"]),({},0))
        r = supply_plan(self.cat,{"天青菊":2400,"活气果":2400,"醉龙草":2400},
                        route={"start_level":91,"orders":{"一品仙丹":{"sect":"仙宗","quantity":15}}})
        self.assertTrue(r["stock_covers_materials"])
        self.assertEqual(r["over_raw_exchange_limits"],["一品仙丹"])
        self.assertFalse(r["exchange_access_verified"])

    def test_action_integration(self):
        a = plan_actions({"gear_gate":dict(item_ids=[6150,6152,5333],level_id=140),
                          "encounter":dict(task_id=2164,attack=160000,defense=210000,hp=50000,
                                           actions=50,player_damage=155999,pet_damage=10000)},self.cat)
        self.assertEqual(a["encounter"]["outgoing"]["output_gap"],[50,50])
        self.assertIsNone(a["encounter"]["win_probability"])
        self.assertIsNone(a["gear_gate"]["now"]["missing"])
        self.assertEqual({r["gate"] for r in a["gear_gate"]["items"]},{"pre_jinxian","jinxian_1","beyond"})
