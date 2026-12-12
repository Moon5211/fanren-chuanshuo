import json
import sqlite3
import unittest
from pathlib import Path

from tools.planner import Catalog, plan_actions

ROOT = Path(__file__).resolve().parents[1]


class BeforeGoldenImmortal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.cat = Catalog()
        cls.pages = cls.cat.get("pre_jinxian")

    def route(self, start=91, target=141, inventory=None, keep=None, **kwargs):
        return plan_actions(dict(pre_jinxian=dict(start_level=start,target_level=target,**kwargs),
                                 inventory=inventory or {},keep=keep or {}), self.cat)["pre_jinxian"]

    def test_all_140_transitions(self):
        levels = dict(self.db.execute("SELECT _level,_name FROM apk_tablelevel WHERE _level<=141"))
        self.assertEqual(len(self.pages), 14)
        for p in self.pages:
            self.assertEqual(len(p["xp_by_step"]), 10)
            for pos, value in enumerate(p["xp_by_step"], p["first_id"]):
                out = self.route(pos, pos+1)
                self.assertEqual((out["start"], out["target"]), (levels[pos], levels[pos+1]))
                self.assertEqual(out["xp_display_sum"], value)
                self.assertEqual(out["route"][0]["pill"], p["pill"]["name"] if pos%10 == 0 else None)

    def test_inner_and_shop_boundaries(self):
        all_inner = {r["id"]:r["level_id"] for p in self.pages for r in p["inner"]}
        self.assertEqual(all_inner, dict(self.db.execute(
            "SELECT _ID,_Level2 FROM apk_tableinnertraining WHERE _Level2 BETWEEN 1 AND 140")))
        self.assertEqual((len(all_inner),all_inner[1],all_inner[40]), (63,3,93))
        self.assertEqual([r["level_id"] for r in self.pages[-1]["inner"]],[131,133,135,137,139])
        treasure = [r for p in self.pages for r in p["guide_topics"] if r["name"] == "珍宝阁二层"]
        self.assertEqual([(r["shop_level_id"],r["conflicting_realm"]) for r in treasure],[(31,True),(31,False)])
        elder, = [r for p in self.pages for r in p["sect_positions"]
                  if r["sect"] == "仙宗" and r["name"] == "宗门长老"]
        self.assertEqual((elder["level_id"],elder["contribution"],elder["previous"]), (121,20000,["真传弟子"]))

    def test_merit_is_filtered_by_explicit_minimum_not_npc(self):
        by_id = {r["task_id"]:r for p in self.pages for r in p["merit_level_refs"]}
        self.assertEqual(len(by_id),67)
        self.assertEqual(by_id[2012]["level_id"],71)
        self.assertEqual(set(by_id),{r["task_id"] for r in self.cat.get("merit_routes")
                                    if 1 <= r["need_level_raw"] <= 140})
        self.assertTrue({2097,2164}.isdisjoint(by_id))

    def test_current_stage_included_destination_excluded(self):
        a = self.route()
        self.assertEqual(a["xp_display_sum"],485853934000)
        self.assertEqual(a["display_scenarios"]["if_half_up"],[485853909000,485853958950])
        self.assertEqual(a["display_scenarios"]["if_truncated"],[485853934000,485853983950])
        self.assertEqual(self.route(94)["xp_display_sum"],478637580000)
        self.assertEqual(self.route(1,11)["display_scenarios"]["if_truncated"],[7035,7035])
        self.assertEqual(self.route(140)["route"][-1]["pill"],"五品仙丹")
        self.assertEqual(a["exchanges"],[])
        self.assertIsNone(a["elapsed_seconds"])

    def test_temporary_bonus_expires_once_and_no_double_spend(self):
        a = self.route(100,102,base_per_tick=100,bonus_per_tick=100,bonus_ticks=3,
                       balance=3268868000-200,tick_seconds=4)
        self.assertEqual(a["route"][0]["elapsed_seconds"],4)
        ticks = 3 + (a["xp_gap"]-600 + 99)//100
        self.assertEqual(a["elapsed_seconds"],ticks*4)
        self.assertEqual(self.route(140,balance=20000000000,base_per_tick=1)["elapsed_seconds"],0)
        for bad in (dict(bonus_ticks=3),dict(base_per_tick=0),dict(bonus_ticks=1,bonus_per_tick=1),
                    dict(tick_seconds=-1),dict(balance=-1)):
            with self.assertRaises(ValueError):
                self.route(**bad)

    def test_materials_once_per_exchange_with_pills_and_reserves(self):
        orders = {n+"品仙丹":{"sect":"仙宗","quantity":14} for n in "一二三四五"}
        a = self.route(orders=orders)
        self.assertEqual(a["total_materials"],dict.fromkeys(["天青菊","活气果","醉龙草"],16800))
        b = self.route(orders=orders,inventory={"一品仙丹":10,"天青菊":16000,"活气果":16000},
                       keep={"一品仙丹":1,"天青菊":1000})
        self.assertEqual(b["missing_materials"],{"醉龙草":15360,"天青菊":360})
        self.assertEqual(b["exchanges"][0]["lots"],5)
        self.assertEqual(orders["一品仙丹"]["quantity"],14)
        self.assertTrue(self.route(orders={"五品仙丹":{"sect":"仙宗","quantity":15}})["exchanges"][0]["exceeds_raw_limit"])

    def test_invalid_domain_and_inapplicable_pills(self):
        for start, end in ((141,142),(0,101),(91,142),(91,91),(True,10)):
            with self.assertRaises(ValueError):
                self.route(start,end)
        for key, sect in (("六品仙丹","仙宗"),("一品仙丹","凡宗"),("洞真丹","仙宗")):
            with self.assertRaises(ValueError):
                self.route(orders={key:dict(sect=sect,quantity=1)})

    def test_direct_example(self):
        example = json.loads((ROOT/"research/金仙前备料示例.json").read_text(encoding="utf8"))
        out = plan_actions(example,self.cat)["pre_jinxian"]
        self.assertEqual(out["total_materials"]["天青菊"],1200)
        self.assertEqual(out["target"], "金仙1阶")
