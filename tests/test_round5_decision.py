"""Regression checks against public records and synthetic inventory snapshots."""
from collections import Counter
from itertools import product
import json
import math
from pathlib import Path
import unittest

from tools.discovery import lookup
from tools.inner_optimizer import compare
from tools.planner import Catalog, evaluate, take, skill_steps, DAY
from tools.progression import manual_plan, rank_plan

ROOT = Path(__file__).resolve().parents[1]


class DecisionChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=Catalog()

    def query(self, text):
        return lookup(ROOT, text)

    def test_map_scope_and_linkage(self):
        guards = self.c.get("region_guards")
        offices = self.c.get("world_offices")
        self.assertEqual(len(set(r["map_id"] for r in guards)),268)
        self.assertEqual(len(offices),67*14)
        self.assertTrue(all(r["hp"] is None and r["waves"] is None and r["npc_by_full_name"] for r in guards))
        self.assertTrue(all(r["hp_reference"]==r["alternate_15"]["hp_reference"]
                            for r in offices if r["slot"]=="界主"))
        self.assertEqual(sum(r.get("agreement") is False for r in offices),61)
        self.assertEqual(len(set(r['shop_id'] for r in self.c.get("world_shops"))),201)
        result = self.query('始皇天南')
        record = result['matches'][0]['rows'][0]['value']
        self.assertEqual((record['attack_reference'],record['boss'],record['map_id']),(232223,'始皇天南域魔王',1099))
        self.assertEqual(record,self.query(record['boss'])['matches'][0]['rows'][0]['value'])
        self.assertEqual(self.query("荣华天7功德")["matches"][0]["rows"][0]["value"]["attack"],208000)

    def test_trigger_and_material_alias(self):
        query = self.query('五品坤地符')
        rows = {v["kind"]:v["rows"][0]["value"] for v in query["matches"]}
        self.assertEqual(rows["talisman_stat_buffs"]["points"],23000)
        self.assertEqual(rows["craft_recipes"]["ingredients"],{"龙鳞果":750,"醉龙草":750,"天青菊":750})
        self.assertEqual(rows["craft_recipes"]["item_id"],rows["talisman_stat_buffs"]["item_id"])
        self.assertEqual(self.query("三界的图")["images"][0]["link"].split("/")[-1],
                         "cc65bd2ace20841f1767f857765b531d.jpg")
        self.assertEqual(self.query("天一血精草")["exploration"][0]["observed"]["血精草"]["rounds"],131)
        self.assertEqual(self.query("清玄宗")["matches"][0]["rows"][0]["value"]["entrance"],"荣华天西域乙辰域")
        for n in (9,10,18):
            row=self.query(f"{n}品金灵地")["matches"][-1]
            self.assertTrue(row["rows"])
            self.assertTrue(all(r["value"]["grade"]==n and r["value"]["element"]=="金" for r in row["rows"]))
        self.assertTrue(any(r["kind"]=="stage_unlocks" for r in self.query("洞真")["matches"]))

    def test_every_ref_has_a_target(self):
        index = self.c.get("quick_lookup")
        for row in index["files"]:
            self.assertTrue((ROOT/"data"/row).is_file())
        names = []
        for part, span in index["name_ranges"].items():
            section = json.loads((ROOT/"data"/part).read_text(encoding='utf-8'))
            self.assertEqual([section[0]["name"],section[-1]["name"]],span)
            names.extend(row["name"] for row in section)
            self.assertTrue(all(0<=n<len(index["files"]) for r in section for group in r["refs"].values() for n in group))
        self.assertEqual(names, sorted(set(names)))
        self.assertEqual(len(names),index["name_count"])

    def test_profiles_preserve_effect_conflict(self):
        ranks = self.c.get("inner_ranks")
        conflicts = [r for r in ranks if r["conflict"]]
        self.assertEqual({r['id'] for r in conflicts},{85,86,90,91,95,96})
        self.assertTrue(all(r["linear_delta"] is None for r in conflicts))
        self.assertEqual(len(ranks),sum(row['max_level'] for row in self.c.get("inner_training")))
        src = self.c.get("inner_presets")["formula_check"]
        self.assertEqual(src["incremental_cost"],5332329240)
        self.assertEqual(src["daily_if_full"], 56.5*720*6456)
        self.assertNotEqual(src["daily_if_full"],src["claimed_daily"])
        p=rank_plan(self.c.get("inner_training"),"洞真","05000",current=[0,3,0,0,0])
        self.assertEqual(p["expense"],547339770)
        self.assertEqual(p["speed_per_tick"],1298)
        with self.assertRaises(ValueError):
            rank_plan(self.c.get("inner_training"),"洞真","05000",current=[0,6,0,0,0])

    def test_skill_marginal_rounding(self):
        skill = self.c.named("skill_upgrades")["天道心法"]
        rows,missing = skill_steps(skill,{"level":4,"target":6,"root_percent":180,"seconds_per_cost":100})
        self.assertIsNone(missing)
        self.assertEqual(sum(row["gain"]["防御"] for row in rows),math.floor(53*6*2.8)-math.floor(53*4*2.8))
        self.assertIn("灵根",skill_steps(skill,{"level":4})[1])

    def test_books_vs_bruteforce(self):
        c=self.c
        names = ['极风天器典','玉隆天器典','黑绳地狱器典']
        offers=c.named("craft_offers")
        self.assertEqual(len(offers),96)
        rows = manual_plan(c.get("craft_offers"),c.get("craft_ranks"),track="forging",start="八品",
            progress=40000,target="九品",accessible=names,owned={names[1]:10},budget=500000)
        candidates=[]
        for ns in product(range(31),range(21),range(31)):
            cost = sum(offers[k]["price_stones"] for k,n in zip(names,ns) if n and k!=names[1])
            if cost<=500000 and sum(offers[k]["xp_per_read"]*n for k,n in zip(names,ns))>=11384:
                candidates.append((cost,sum(ns)))
        self.assertEqual(min(candidates),(rows["cheapest"]["stones"],rows["cheapest"]["reads"]))
        self.assertEqual(min((n,cost) for cost,n in candidates),(rows["fastest"]["reads"],rows["fastest"]["stones"]))

    def test_finished_manual_not_reused(self):
        c=self.c
        name='黑绳地狱器典'
        r=manual_plan(c.get("craft_offers"),c.get("craft_ranks"),track="forging",start="九品",
                         progress=90000,target="仙一",accessible=[name],finished=[name],budget=500000)
        self.assertIsNone(r["fastest"])
        self.assertEqual(r["best_if_short"]["short"],4992)

    def test_exact_small_state_exhaustive(self):
        synthetic=[dict(id=i+1,unlock_level_id=1,max_level=2,effect="修炼速度",costs=cost,
                        gain_per_level_linear_scenario=g) for i,(g,cost) in enumerate([(3,[32,64]),(5,[40,80])])]
        config=dict(levels={"1":0,"2":0},realm_level_id=10,rate_per_tick=9,temporary_rate_per_tick=4,
                    balance=6,temporary_seconds=4*3600,tick_seconds=3600,search_mode="exact")
        def brute(xp,rate,levels,tick):
            if tick==24:
                return xp
            options=[brute(xp+rate+(4 if tick<4 else 0),rate,levels,tick+1)]
            for i,row in enumerate(synthetic):
                if levels[i]<2 and xp>=row["costs"][levels[i]]:
                    nxt=list(levels)
                    nxt[i]+=1
                    options.append(brute(xp-row["costs"][levels[i]],rate+row["gain_per_level_linear_scenario"],nxt,tick))
            return max(options)
        optimum=compare(synthetic,config,[1])["horizons_days"][1]["E_自动搜索"]
        self.assertEqual(optimum["xp_balance"],brute(6,9,[0,0],0))
        with self.assertRaises(ValueError):
            compare(synthetic,dict(config,max_states=1),[1])


class PlannerChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=Catalog()

    def run_case(self, **values):
        return evaluate(dict({"horizons":[1],"goal":"攻击"},**values),self.c)

    def test_atomic_trade_and_shared_donor(self):
        stock=Counter(朱雀果=20)
        limits=Counter(血精草=2)
        rule={"血精草":("朱雀果",10,10)}
        self.assertIsNone(take(stock,{"血精草":11,"朱雀果":1},rule,limits))
        self.assertEqual(stock,Counter(朱雀果=20))
        self.assertEqual(limits["血精草"],2)
        self.assertEqual(take(stock,{"血精草":9,"朱雀果":10},rule,limits)["血精草"],1)
        self.assertEqual(stock["血精草"],1)
        self.assertEqual(stock["朱雀果"],0)

    def test_queue_and_stock(self):
        raw={"四品洗髓丹":{"used":47,"seconds_each":50000,"queues":["主","副"]}}
        inventory={"千年人参":360,"千年何首乌":360,"血精草":360}
        a=self.run_case(pills=raw,inventory=inventory,horizons=[1,2],keep={"血精草":120})
        self.assertEqual(a['horizons'][2]['selected']['gains']['攻击'],80)
        b=self.run_case(pills=raw,inventory=inventory,horizons=[1,2],include_timeline=True)
        self.assertEqual(b['horizons'][1]['selected']['gains']['攻击'],80)
        self.assertEqual(b['horizons'][2]['selected']['gains']['攻击'],120)
        self.assertEqual([s['start'] for s in b['horizons'][2]['selected']['timeline']],[0,0,50000])

    def test_per_day_threshold(self):
        a=self.run_case(projects=[{"name":"示例","steps":[{"seconds":0,"gain":{},"per_day":{"攻击":100}}]}],
                        targets={"攻击":25})
        self.assertEqual(a['horizons'][1]['selected']['target_met_by_seconds'],DAY/4)

    def test_pill_and_exploration_conversions(self):
        pills={f"{g}品洗髓丹":{"used":0} for g in "四五六"}
        base=dict(pills=pills,maps=["天一","始皇天","枉死地狱"],daily_rounds=336)
        r=self.run_case(**base)
        self.assertEqual(r["all_pill_materials"],{'千年人参':22500,'千年何首乌':22500,'血精草':22500})
        self.assertEqual(r["earliest_pill_resources"]["days"],34)
        self.assertIn("血精草",r["map_projections"]["始皇天"]["pill_resource_only"]["missing_daily_data"])
        self.assertIn("枉死地狱",r["pending"])
        self.assertIsNone(r["horizons"][1]["selected"])
        fixed=dict(daily_crafts={"养魂丹":{"attempts":10},"金琼酒":{"attempts":1}},
                   daily_income={"忘忧草":10,"灵液":700})
        self.assertEqual(self.run_case(**base,**fixed)["earliest_pill_resources"]["days"],43)
        r=self.run_case(**base,**fixed,sect_exchange="仙宗")
        self.assertEqual(r["earliest_pill_resources"]["days"],40)
        self.assertEqual(r["map_projections"]["梵度天"]["pill_resource_only"]["exchange_lots"],{"千年何首乌":147})

    def test_mix_beats_each_incomplete_input(self):
        samples=[dict(map="甲",source="合成",rounds=1,totals={"人参":5,"何首乌":5}),
                 dict(map="乙",source="合成",rounds=1,totals={"血精草":5})]
        r=self.run_case(only_input_batches=True,additional_batches=samples,mix_step=1,maps=["甲","乙"],
                        daily_rounds=2,pills={"一品洗髓丹":{"used":49,"seconds_each":100}})
        self.assertEqual(r["earliest_pill_resources"],{"days":1,"routes":["甲×1+乙×1"]})
        self.assertEqual(r["horizons"][1]["selected"]["gains"],{"攻击":10})
        with self.assertRaises(ValueError):
            self.run_case(additional_batches=samples*2)

    def test_no_double_spending_and_capacity(self):
        config = {"inventory":{"人参":120,"虫草":120,"何首乌":120,"血精草":120},
                  "pills":{k:{"used":49,"seconds_each":10} for k in ("四品洗髓丹","四品浑天丹")},
                  "weights":{"攻击":1,"防御":2}}
        plan=self.run_case(**config)["horizons"][1]["selected"]
        self.assertEqual(plan["gains"],{"防御":40})
        self.assertEqual(plan["remaining_inventory"]["血精草"],0)
        with self.assertRaises(ValueError):
            self.run_case(pills={"四品洗髓丹":{"used":51}})

    def test_batch_aliases_use_one_denominator(self):
        a=dict(source="one",map="天一",rounds=10,totals={"人参":20,"血精草":0,"灵石":80})
        b=dict(source="two",map="梵度天",rounds=20,totals={"千年人参":10})
        cfg=dict(only_input_batches=True,additional_batches=[a,b],maps=["天一"],daily_rounds=30,
                 pills={"四品洗髓丹":{"used":49}},cost_per_round={"天一":3})
        r=self.run_case(**cfg)["map_projections"]["梵度天"]
        self.assertEqual(r["supply"]["千年人参"],30)
        self.assertEqual(r["supply"]["灵石"],150)
        self.assertEqual(r["sample_rounds"]["千年人参"],30)
        self.assertEqual(r["unobserved_targets"],["千年何首乌"])
        self.assertEqual(r["zero_in_observed_batches"],["血精草"])
        with self.assertRaises(ValueError):
            self.run_case(additional_batches=[dict(a,totals={"人参":10,"千年人参":10})])
        with self.assertRaises(ValueError):
            self.run_case(additional_batches=[dict(a,batch_id="x"),dict(a,map="梵度天",batch_id="x",rounds=20)])

    def test_executable_public_example(self):
        cfg=json.loads((ROOT/"research/规划示例.json").read_text(encoding="utf-8"))
        data=evaluate(cfg,self.c)
        self.assertTrue(all(s["selected"] for s in data["horizons"].values()))
        self.assertEqual(data["manual_alternatives"]["fastest"]["reads"],19)
        self.assertIn("始皇天",data["map_projections"])
