import json
import unittest
from pathlib import Path

from tools.development import compare_treasures
from tools.planner import Catalog,plan_actions


class BeforeGoldenTreasure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def plan(self,liquid,**args):
        return plan_actions(dict(inventory={"玄天灵液":liquid,"灵液":999999},
            treasure={"level_id":91,"bottle":9,"lotus":8,"reserve":["天引罗盘"],**args}),self.cat)["treasure"]

    def test_all_enter_costs(self):
        rows = self.cat.get("treasure_steps")
        old = self.cat.get("treasure_decisions")
        self.assertEqual(len(rows),30)
        for name,base in (("紫晶瓶",1),("净心莲台",5)):
            items = [r for r in rows if r["name"]==name]
            self.assertEqual([r["cost"] for r in items],[base,1,3,5,7,9,11,15,20,25,30,40,50,60,70])
            self.assertEqual([r["cost"] for r in items[1:11]], [r["upgrade_liquid"] for r in old["levels"]])
            self.assertEqual(items[13]["cumulative"],276+base)
            self.assertEqual(items[14]["chain_min_level"],141)
            self.assertEqual(sum(bool(r["image11_cost_match"]) for r in items),10)
            self.assertEqual([r["chain_min_level"] for r in items[:3]],
                             [11,11,21] if name=="紫晶瓶" else [26,26,26])

    def test_legacy_nine_moves(self):
        old = self.cat.get("treasure_decisions")
        for i in range(1,10):
            a = compare_treasures(old["levels"],dict(purple_bottle=i,lotus=i),
                liquid=65,income_per_day=0,days_to_unlock=1,stockpile_target=40,
                pill_xp={int(k):v for k,v in old["pill_xp"].items()})
            for k,r in a["one_step_options"].items():
                self.assertEqual(r["liquid_cost"],old["levels"][i-1]["upgrade_liquid"])
                self.assertEqual(r["reserve_shortfall_at_unlock"],0)
        self.assertEqual(a["one_step_options"]["purple_bottle"]["extra_xp_per_liquid_per_claim"],4000000)

    def test_compass_and_paired_budget(self):
        row = self.plan(65,trial_cleared=80)
        compass, = row["reserve_items"]
        self.assertEqual([compass[k] for k in ("trial","gate","realm_trial","min_level_if_sequential","liquid")],
                         [91,"剧毒魔界北域",88,101,40])
        self.assertFalse(compass["trial_reached"])
        self.assertEqual([(r["bottle"],r["lotus"],r["remaining"]) for r in row["now"]["frontier"]],
                         [(10,8,40),(9,9,45)])
        self.assertEqual(row["now"]["affordable_pairs"],3)
        self.assertEqual(row["without_reserve"]["affordable_pairs"],5)
        self.assertEqual(self.plan(39)["now"]["frontier"],[])

    def test_first_purchase_and_missing_trial(self):
        r = self.plan(80,bottle=0,lotus=0,level_id=26)
        self.assertEqual(r["now"]["affordable_pairs"],1)
        r = self.plan(80,bottle=0,lotus=0,level_id=26,trial_cleared=10)
        self.assertEqual(r["now"]["affordable_pairs"],16)
        top, = r["now"]["frontier"]
        self.assertEqual((top["bottle"],top["lotus"],top["liquid_cost"]), (3,3,14))
        self.assertEqual((top["extra_xp_per_claim"],top["extra_game_years_per_use"]),(100000,8))

    def test_maximum_realm_and_rollover(self):
        row = self.plan(800,bottle=10,lotus=10,level_id=140,goal_level=141,reserve=[])
        for key,n in (("now",14),("by_goal",15)):
            point, = row[key]["frontier"]
            self.assertEqual((point["bottle"],point["lotus"]),(n,n))
        self.assertEqual(row["now"]["frontier"][0]["liquid_cost"],360)
        self.assertEqual(row["status"]["紫晶瓶"]["next_step"]["extra"],100000000)

    def test_reject_contradictions(self):
        for args in (dict(level_id=92,trial_cleared=91),dict(level_id=141),dict(level_id=1),
                     dict(bottle=1.0),dict(lotus=-1),dict(trial_cleared=1),dict(goal_level=90),
                     dict(reserve=["天引罗盘"]*2)):
            with self.subTest(args=args),self.assertRaises(ValueError):
                self.plan(65,**args)
        with self.assertRaises(ValueError):
            plan_actions(dict(inventory={"灵液":65},treasure=dict(level_id=91,bottle=9,lotus=8,reserve=[])),self.cat)

    def test_demo_inner_timeline(self):
        request=json.loads((Path(__file__).resolve().parents[1]/"research/金仙前联算示例.json").read_text(encoding="utf8"))
        for boost,earlier in (({},0),({"bonus_ticks":720,"bonus_per_tick":50000},240)):
            r=plan_actions({"inner_route":dict(request["inner_route"],**boost)},self.cat)["inner_route"]
            self.assertEqual((r["baseline"]["ticks"],r["with_speed"]["ticks"]),(185010-earlier,187770-earlier))
            self.assertEqual(r["with_speed"]["inner_cost"],912232950)
            self.assertEqual(r["with_speed"]["delay_seconds"],13800)
            self.assertEqual(r["with_speed"]["balance"],72396)
            self.assertEqual(r["with_speed"]["rate_per_tick"],153245)
            self.assertEqual([row["elapsed_seconds"]//5+earlier for row in r["upgrades"]],
                             [31811,32618,33824,35425,37418])
