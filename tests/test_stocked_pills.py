from fractions import Fraction
import unittest
from tools.planner import Catalog, evaluate, plan_actions


class StockedPills(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=Catalog()
        cls.goal={f"{n}品洗髓丹":{"used":0} for n in "四五六"}

    def plan(self, **kw):
        cfg=dict(goal="攻击",pills=self.goal,horizons=[1],maps=["天一"],daily_rounds=336,
                 sect_exchange="仙宗",contribution_budget=900)
        return evaluate(dict(cfg,**kw),self.c)

    def test_two_planners_same_cost(self):
        stock={"六品洗髓丹":50}
        expected=plan_actions(dict(inventory=stock,supply=dict(pills=self.goal)),self.c)["supply"]
        plan=self.plan(inventory=stock)
        self.assertEqual(plan["all_pill_materials"],expected["pill_cost"])
        self.assertEqual(plan["all_pill_materials"]["血精草"],13500)
        self.assertEqual(plan["earliest_pill_resources"]["days"],20)
        self.assertEqual(plan["use_from_inventory"]["gain"],{"攻击":3000})
        self.assertNotIn("六品洗髓丹",plan["pending"])

    def test_all_carried_no_queue(self):
        plan=self.plan(inventory={n:54 for n in self.goal},targets={"攻击":7000},
                       maps=["未录入的地图"],mix_step=10,sample_deadline_days=4)
        self.assertEqual(plan["earliest_pill_resources"],dict(days=0,routes=["库存"]))
        self.assertEqual(plan["all_pill_materials"],{})
        route=plan["horizons"][1]["selected"]
        self.assertEqual(route["gains"],{"攻击":7500})
        self.assertEqual(route["target_met_by_seconds"],0)
        self.assertEqual(route["completed_batches"],{})
        self.assertEqual(route["remaining_inventory"],{n:4 for n in self.goal})
        self.assertEqual(route["gross_expenses"],{n:50 for n in self.goal})

    def test_hold_and_multiple_per_furnace(self):
        key="四品洗髓丹"
        result=self.plan(pills={key:dict(used=43,target=49,yield_each=2,seconds_each=10)},
                         keep={key:1},inventory={key:4},include_timeline=True,targets={"攻击":200})
        p=result["pill_totals"][key]
        self.assertEqual([p["pills"],p["carried"],p["craft"],p["expected_attempts"]],[6,3,3,2])
        self.assertEqual(p["ingredients"]["血精草"],240)
        route=result["horizons"][1]["selected"]
        self.assertEqual(route["gains"]["攻击"],200)
        self.assertEqual(route["target_met_by_seconds"],10)
        self.assertEqual(route["gross_expenses"][key],3)
        self.assertEqual(route["remaining_inventory"][key],0)

    def test_available_finished_pill_cannot_fund_another_project(self):
        name="四品洗髓丹"
        x=self.plan(pills={name:dict(used=49)},inventory={name:1},projects=[
            dict(name="复用",steps=[dict(cost={name:1},gain={"攻击":1000},seconds=0)])])
        self.assertEqual(x["horizons"][1]["selected"]["gains"]["攻击"],40)
        with self.assertRaises(ValueError):
            self.plan(daily_reserve={name:1})
        with self.assertRaises(ValueError):
            self.plan(inventory={name:1.5})

    def test_same_batch_is_a_filter_not_another_sample(self):
        opts=dict(same_batch=["朱雀果","血精草"])
        for plan,rounds,price in ((self.plan(),231,500),(self.plan(**opts),131,2600)):
            row=plan["market_pill_resources"]["maps"]["梵度天"]
            self.assertEqual(row["deadline"]["minimum_contribution"],price)
            self.assertEqual(row["deadline"]["days"],32)
            self.assertEqual(plan["map_projections"]["梵度天"]["sample_rounds"]["朱雀果"],rounds)
            self.assertEqual(plan["earliest_pill_resources"]["days"],33)
        for invalid in ([],["人参","千年人参"],"朱雀果"):
            with self.assertRaises(ValueError):
                self.plan(same_batch=invalid)

    def test_daily_wine_same_material_ledger(self):
        base=dict(daily_crafts={"养魂丹":{"attempts":10},"金琼酒":{"attempts":1}},daily_income={"忘忧草":10})
        self.assertIsNone(self.plan(**base)["earliest_pill_resources"]["days"])
        p=self.plan(daily_liquid={"清灵草":175},**base)
        self.assertEqual(p["daily_liquid"]["produced"],700)
        self.assertEqual(p["reserved_daily"],{"忘忧草":10,"千年人参":600,"千年何首乌":500,
                                              "千年虫草":100,"清灵草":175})
        self.assertEqual(p["earliest_pill_resources"]["days"],40)
        deadline=p["market_pill_resources"]["maps"]["梵度天"]["deadline"]
        self.assertEqual(deadline["days"],39)
        x=Fraction(39*336,131)
        short=22500+39*500-400*x
        lots=int(-(-short//10)-17*x//10)
        self.assertEqual((deadline["purchase_lots"],deadline["minimum_contribution"]),
                         ({"活气果":lots},lots*30))

    def test_explicit_conversion_never_invents_an_input(self):
        for invalid in ({"清灵草":0.5},{"玄天灵液":1},{"灵液":1}):
            with self.assertRaises(ValueError):
                self.plan(daily_liquid=invalid)
        p=self.plan(daily_liquid={"清灵草":176},daily_reserve={"灵液":700})
        self.assertEqual(p["daily_liquid"]["net_added"],4)
        self.assertEqual(p["map_projections"]["梵度天"]["supply"]["灵液"],4)
        p=self.plan(daily_liquid={"清灵草":175},daily_reserve={"灵液":700},maps=["库存"],
                    inventory={"清灵草":175},keep={"清灵草":1})
        self.assertEqual(p["map_projections"]["库存"]["pill_resource_only"]["daily_shortfall_day"],1)

    def test_filtered_maps_keep_partial_inventory_and_queue(self):
        name="四品洗髓丹"
        config=dict(goal="攻击",horizons=[1],pills={name:dict(used=48,seconds_each=10)},
                    inventory={name:1,"人参":120,"何首乌":120,"血精草":120},
                    maps=["始皇天"],daily_rounds=1,same_batch=["朱雀果","血精草"])
        for target,seconds in ((40,0),(80,10)):
            plan=evaluate(dict(config,targets={"攻击":target}),self.c)
            self.assertEqual(plan["pending"]["始皇天"],"缺少指定材料同批观测")
            self.assertEqual(plan["earliest_pill_resources"],dict(days=0,routes=["库存"]))
            self.assertEqual(plan["horizons"][1]["selected"]["target_met_by_seconds"],seconds)
        partial=evaluate(dict(config,inventory={name:1}),self.c)
        self.assertIsNone(partial["earliest_pill_resources"]["days"])
        self.assertEqual(partial["horizons"][1]["selected"]["gains"],{"攻击":40})

    def test_mix_budget_is_paid_once_on_actual_split(self):
        def project(stones):
            rows=[dict(map="甲",source="原料甲",rounds=1,stone_basis="gross",
                       totals={"人参":120,"何首乌":0,"血精草":0,"灵石":0}),
                  dict(map="乙",source="原料乙",rounds=1,stone_basis="gross",
                       totals={"人参":0,"何首乌":120,"血精草":120,"灵石":stones})]
            return evaluate(dict(goal="攻击",horizons=[1],daily_income={"灵石":10},
                maps=["甲","乙"],same_batch=["人参","血精草"],daily_rounds=2,mix_step=1,
                additional_batches=rows,only_input_batches=True,cost_per_round={"甲":10,"乙":10},
                pills={"四品洗髓丹":dict(used=49,seconds_each=10)}),self.c)
        for gross in (20,10):
            plan=project(gross)
            self.assertNotIn("甲",plan["map_projections"])
            self.assertEqual(plan["earliest_pill_resources"],dict(days=1,routes=["甲×1+乙×1"]))
            route=plan["horizons"][1]["selected"]
            self.assertEqual(route["gains"],{"攻击":40})
            self.assertEqual(route["remaining_inventory"]["灵石"],10+gross-2*10)
        self.assertIsNone(project(5)["horizons"][1]["selected"])

    def test_optional_craft_cannot_starve_later_liquid(self):
        name="四品洗髓丹"
        config=dict(goal="攻击",horizons=[1,2],targets={"攻击":80},
                    pills={name:dict(used=48,seconds_each=10)},
                    inventory={name:1,"人参":120,"何首乌":120,"血精草":121},
                    daily_liquid={"血精草":1},daily_reserve={"灵液":4})
        routes=evaluate(config,self.c)["horizons"]
        self.assertEqual(routes[1]["selected"]["target_met_by_seconds"],10)
        second=routes[2]["selected"]
        self.assertEqual(second["gains"],{"攻击":40})
        self.assertEqual(second["gross_expenses"],{name:1,"血精草":2})
        self.assertEqual(second["remaining_inventory"]["血精草"],119)
        blocked=evaluate(dict(config,inventory={name:1,"血精草":1}),self.c)["horizons"][2]
        self.assertIsNone(blocked["selected"])
        self.assertEqual(blocked["map_scores"][0]["daily_shortfall"]["day"],2)

    def test_whole_lots_cannot_borrow_future_donor_income(self):
        name="四品洗髓丹"
        def run(income,lots):
            return evaluate(dict(goal="攻击",horizons=[3],targets={"攻击":80},
                pills={name:dict(used=48,seconds_each=10)},sect_exchange="仙宗",
                inventory={name:1,"人参":120,"何首乌":120,"血精草":121},
                daily_income={"朱雀果":income},daily_reserve={"血精草":1},
                remaining_lots={"血精草":lots}),self.c)["horizons"][3]["selected"]
        # Day 2 needs ten fruits for one lot if the pill was made on day 1.
        for income,seconds in ((4,2*86400+10),(5,10)):
            route=run(income,1)
            self.assertEqual(route["target_met_by_seconds"],seconds)
            self.assertEqual(route["exchange_lots"],{"血精草":1})
            self.assertEqual(route["remaining_inventory"]["朱雀果"],3*income-10)
            self.assertEqual(route["remaining_inventory"]["血精草"],8)
        self.assertEqual(run(5,0)["gains"],{"攻击":40})

    def test_only_pill_batches_are_parallel(self):
        name="四品洗髓丹"
        project=dict(name=name,queues=["甲","乙"],
                     steps=[dict(gain={"攻击":n},seconds=50000) for n in (30,60)])
        config=dict(goal="攻击",horizons=[1],inventory={name:1},projects=[project])
        for used in (49,48):
            with self.assertRaises(ValueError):
                evaluate(dict(config,pills={name:dict(used=used)}),self.c)
        sequential=evaluate(dict(config,pills={name:dict(used=49)},
                                 projects=[dict(project,name="逐步投入")]),self.c)
        self.assertEqual(sequential["horizons"][1]["selected"]["gains"],{"攻击":70})
        parallel=evaluate(dict(goal="攻击",horizons=[1],inventory={"人参":240,"何首乌":240,"血精草":240},
                          pills={name:dict(used=48,seconds_each=50000,queues=["甲","乙"])}),self.c)
        self.assertEqual(parallel["horizons"][1]["selected"]["gains"],{"攻击":80})

    def test_zero_count_is_not_a_daily_booking(self):
        name="四品洗髓丹"
        base=dict(pills={name:dict(used=49)},daily_crafts={name:dict(attempts=0)},daily_reserve={name:0})
        plan=evaluate(dict(base,goal="攻击",horizons=[1],inventory={name:1}),self.c)
        self.assertEqual(plan["reserved_daily"],{})
        self.assertEqual(plan["horizons"][1]["selected"]["gross_expenses"],{name:1})
        for days in (0,1):
            result=plan_actions(dict(inventory={name:1},supply=dict(base,reserve_days=days)),self.c)["supply"]
            self.assertEqual(result["fixed_daily_stock"],{})
        with self.assertRaises(ValueError):
            evaluate(dict(base,goal="攻击",horizons=[1],daily_crafts={name:dict(attempts=1)}),self.c)

    def test_surplus_only_settles_on_completed_batches(self):
        name="四品洗髓丹"
        config=dict(goal="攻击",horizons=[1,2],include_timeline=True,
                    inventory={name:2,"人参":120,"何首乌":120,"血精草":120},
                    pills={name:dict(used=47,yield_each=2,seconds_each=86401)},
                    projects=[dict(name="不可先用",steps=[dict(cost={name:1},gain={"攻击":500},seconds=1)])])
        rows=evaluate(config,self.c)["horizons"]
        before,after=(rows[d]["selected"] for d in (1,2))
        self.assertEqual(before["gains"],{"攻击":80})
        self.assertEqual(before["remaining_inventory"][name],0)
        self.assertEqual(before["timeline"],[])
        self.assertEqual(after["gains"],{"攻击":120})
        self.assertEqual(after["remaining_inventory"][name],1)
        self.assertEqual(after["gross_expenses"][name],2)
        self.assertEqual(after["completed_batches"],{name:1})
        event,=after["timeline"]
        self.assertEqual((event["end"],event["surplus_at_end"]),(86401,{name:1}))
