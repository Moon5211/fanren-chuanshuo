"""Cross-system checks of guide conflicts and the public planning example."""
import json
import unittest
from pathlib import Path

from tools.planner import Catalog,plan_actions


class HeartChannels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()
        cls.h = cls.cat.named("heart_routes")

    def test_guide_vs_old_rewards(self):
        self.assertEqual({n:(v["tower"]["guide_floor"],v["tower"]["reward_id"],v["tower"]["conflict"])
                          for n,v in self.h.items() if "tower" in v},
                         {"沅仙心法":(10,5,True),"灵仙心法":(35,30,True),"止仙心法":(55,55,False)})
        self.assertEqual([r["id"] for r in self.h["九华心法"]["search_rewards"]],[56,83])
        self.assertEqual([r["id"] for r in self.h["神空心法"]["search_rewards"]],[88])
        self.assertEqual(sum("pool" in r for r in self.h.values()),5)
        self.assertEqual(sum("fragment" in r and r["preparation_only"] for r in self.h.values()),10)

    def test_sea_scope(self):
        rows = sorted((r for r in self.h.values() if "sea" in r),key=lambda r:r["sea"]["sea_id"])
        self.assertEqual([r["sea"]["pearls"] for r in rows],list(range(5,15)))
        self.assertEqual([r["sea"]["level_id"] for r in rows],list(range(91,182,10)))
        self.assertEqual(sum(r["outside_level_scope"] for r in rows),4)
        self.assertTrue(self.h["漓海心法"]["preparation_only"])

    def test_blank_manual_and_compass(self):
        costs=[r["blank_book"] for r in self.h.values() if "blank_book" in r]
        self.assertEqual(len(costs),5)
        self.assertTrue(all(r["cumulative"]-r["if_shop_price"]==10 for r in costs))
        self.assertEqual([(r["compass"]["trial"],r["compass"]["first_cost"]) for r in self.h.values()
                          if "compass" in r],[(91,40)]*3)

    def test_picture_changes_order_without_mutating_defaults(self):
        req = dict(budget=540,stat="防御",skills={k:dict(level=7,target=8,root_percent=0)
                                                for k in ("太元心法","太和心法")})
        x=plan_actions({"skill_budget":req},self.cat)["skill_budget"]
        self.assertTrue(x["choice_changed"])
        self.assertEqual((x["steps"][0]["name"],x["gain"]),("太元心法",90))
        alt=x["guide_scenario"]
        self.assertEqual((alt["steps"][0]["name"],alt["gain"]),("太和心法",89))
        self.assertEqual(self.cat.named("skill_upgrades")["太元心法"]["base"],90)

    def test_skill_and_challenge_example(self):
        src=Path(__file__).resolve().parents[1]/"research/金仙前联算示例.json"
        result=plan_actions(json.loads(src.read_text(encoding="utf-8")),self.cat)
        self.assertEqual(result["skill_budget"]["gain_scenarios"],{"decimal":1103,"float32":1102})
        c=result["challenge"]
        self.assertIsNone(c["win_probability"])
        plain,attack,defense=c["plans"]
        self.assertEqual(plain["survival"]["incoming_total"],[319800,320200])
        self.assertEqual(defense["survival"]["incoming_total"],[40,200])
        self.assertEqual(attack["outgoing"]["capacity"],[7239800,7240200])
        for plan,cap in ((plain,42477),(attack,46847),(defense,42477)):
            expected=round(cap*(1-0.94**40),3)
            for mode in ("cumulative","weighted_prefix"):
                self.assertEqual(plan["queue_models"][mode]["expected_element"],[expected]*2)
