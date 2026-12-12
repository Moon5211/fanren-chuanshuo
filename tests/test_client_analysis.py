"""Independent checks of local table evidence and JSON-only player decisions."""
from pathlib import Path
import json
import unittest

from tools.check_client_tables import encoded_rows, sql_names
from tools.discovery import lookup
from tools.planner import Catalog, plan_actions, prepare
from tools.tour_links import rank_mentors
from tools.vocation_links import soul_budget
from tools.xuantian_links import ring_budget, trial_plan


ROOT=Path(__file__).resolve().parents[1]


class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=Catalog()
        cls.trials=cls.c.get("xuantian_trial_route")
        cls.mentors=cls.c.get("tour_mentors")

    def test_integer_widths_utf8_and_collision(self):
        self.assertEqual(list(sql_names(("_Index","_index","_index_2"))),
                         ["_Index","_index_2","_index_2_2"])
        value="水"*43
        raw=encoded_rows([[255,65535,2**32-1,2**64-1,value]],[1,2,3,4,5])
        self.assertEqual(raw,b"\xff"*15+b"\x81\x01"+value.encode())
        with self.assertRaises(ValueError):
            encoded_rows([[1.9]],[3])
        with self.assertRaises(ValueError):
            encoded_rows([["1",1]],[5])

    def test_sql_reference_and_coverage(self):
        tables=self.c.named("client_tables")
        self.assertEqual((len(tables),sum(x["rows"] for x in tables.values())),(455,122797))
        self.assertEqual(sum(t["rows"]*len(t["columns"]) for t in tables.values()),978713)
        self.assertIn("_index_2",tables["tablesecretrelic"]["sqlite_columns"])
        self.assertIn("_index",tables["tablesecretrelic"]["readers"])
        fitness=tables["tableswordfitness"]
        self.assertEqual(fitness["readers"], {})
        self.assertEqual(fitness["audit_basis"], "仅跨表或原图对照")
        self.assertEqual(fitness["review"]["source"], "https://www.taptap.cn/moment/730529854058924822")
        self.assertNotIn("pending",fitness)
        for n in ("shenshipoint","demonbasematrix","xuanhuangmudian","yuanchunlundao","yaochiflowerupgrade"):
            self.assertIsNone(tables["table"+n]["review"])
            self.assertTrue(tables["table"+n]["pending"])
        ui, = self.c.get("xuantian_ui")
        self.assertEqual(len(ui["domains"]),5)
        for d in self.c.get("xuantian_partial"):
            r=tables[d["table"]]
            self.assertEqual(r["audit_basis"],"客户端读取整表行数")
            self.assertFalse(r["readers"])
            self.assertEqual((r["rows"],d["threshold"]), (len(d["values"]),len(d["values"])))
            self.assertIn(d["method"],r["review"]["finding"])
            self.assertEqual(d["display_level_cap"] is None, d["name"] in ("道玄符","无字天书"))
        self.assertIn("MortalSecretTreasureItem.Show",tables["tabletianxuanbaoku"]["readers"]["_Need"])

    def test_no_fake_breakthrough_recipes(self):
        bad={r["name"] for r in self.c.get("craft_recipes") if not r.get("planning_eligible",True)}
        self.assertEqual(len(bad),24)
        self.assertTrue(all(x[0] not in bad for r in self.c.get("materials") for x in r["used_by"]))
        with self.assertRaisesRegex(ValueError,"一品仙丹"):
            prepare({"daily_crafts":{"一品仙丹":{"attempts":1}}},self.c)
        offer=self.c.named("ascend_pills")["一品仙丹"]["exchanges"][0]
        self.assertEqual(offer["cost"],dict.fromkeys(("天青菊","活气果","醉龙草"),160))

    def test_mentor_alias_and_clipping(self):
        m=next(x for x in self.mentors if x["name"]=="韵磬道人")
        self.assertEqual(sum(x["alias_conflict"] for x in self.mentors),4)
        r=rank_mentors(self.mentors,["韵磬仙子","韵磬道人","未知"],{m["stat"]:10000},2)
        self.assertEqual(r["selected"],["韵磬道人"])
        self.assertEqual(r["remaining"],10000-m["points"])
        self.assertEqual(r["unknown_names"],["未知"])
        self.assertEqual(rank_mentors(self.mentors,["迪加帝君"],{"防御":20})["remaining"],0)
        with self.assertRaises(ValueError):
            rank_mentors(self.mentors,"迪加帝君",{"防御":20})

    def test_event_and_task_boundaries(self):
        rows=self.c.get("tour_luck_tasks")
        self.assertEqual(len(rows),270)
        self.assertEqual(sum("npc_id" in r for r in rows),108)
        self.assertEqual(sum(r["type_raw"]==2 and "requirement_type_raw" in r for r in rows),18)
        self.assertEqual(sum(r["requirement_raw"]=="1100" and "warning" in r for r in rows),3)
        stories=self.c.get("tour_event_texts")
        self.assertEqual(len({n for t in stories for n in t["event_ids"]}),727)
        self.assertEqual([t["text_id"] for t in stories if not t["equal_after_removing_placeholders"]],[7,26])

    def test_sequential_trial_gates(self):
        r=trial_plan(self.trials,82,88,level_id=94,liquid=1,reserve=40)
        self.assertEqual(r["first_unconfirmed"]["gate"],"极风天北域")
        self.assertEqual(r["route"][1]["status"],"境界不足")
        self.assertEqual(r["conditional_rewards"],{"玄天灵液":6,"灵石":180000,
                          "木材":18000,"灵草":18000,"玄铁":18000})
        self.assertEqual(r["reserve_gap"],33)
        p=trial_plan(self.trials,82,88,level_id=96,passed=["极风天北域"])
        self.assertEqual(p["first_unconfirmed"]["gate"],"白骨地狱北域")
        self.assertIsNone(p["conditional_liquid"])
        for a,b in ((145,146),(146,146),(-1,1),(10,8)):
            with self.assertRaises(ValueError):
                trial_plan(self.trials,a,b)
        self.assertEqual(trial_plan(self.trials,145,145)["conditional_rewards"],{})

    def test_vault_budgets_not_treasure_prices(self):
        s={k:self.c.get(k) for k in ("gear_equipment","gear_refinement","tianxuan_vault")}
        self.assertEqual(ring_budget(s,0,5)["cost"],{"仙石":1000,"空冥石":1800,"玄星石":1800})
        p=ring_budget(s,2,4,known=[1007],inventory={"仙石":200,"玄星石":910})
        self.assertEqual(p["purchase"],["地.天玄灵戒图纸"])
        self.assertEqual(p["missing"],{"仙石":50,"空冥石":900})
        self.assertEqual(ring_budget(s,0,0)["cost"],{})
        with self.assertRaises(ValueError):
            ring_budget(s,5,4)
        with self.assertRaises(ValueError):
            ring_budget(s,1,5,known=[1002])
        life=self.c.named("tianxuan_vault")["青灵体魄丹"]
        self.assertIn("图35",life["conflict"])
        self.assertEqual((life["points"],life["safe_use_count"]),(150,10))

    def test_soul_chart_independent_bands(self):
        s={k:self.c.get(k) for k in ("vocation_soul","vocation_soul_total")}
        early=[1,2,3,4,5,7,9,11,13,15,18,21,24,27,30,35,40,45,50,60,70,80,90]
        def chart29(i):
            return early[i//10] if i<230 else 100+10*((i-230)//11)
        expected=[chart29(i) for i in range(640)]
        observed=[soul_budget(s,i,i+1)["pills"] for i in range(640)]
        self.assertEqual(expected,observed)
        self.assertEqual(sum(observed),121970)
        self.assertEqual(soul_budget(s,640,640)["pills"],0)

    def test_sql_free_search(self):
        self.assertEqual(lookup(ROOT,"大能传道防御500")["matches"][0]["matches"],6)
        self.assertEqual(lookup(ROOT,"天玄灵戒.凡品")["matches"][0]["kind"],"tianxuan_vault")
        self.assertIn("xuantian_trial_route",lookup(ROOT,"玄天试炼")["domain"])
        self.assertIn("vocation_soul",lookup(ROOT,"养魂")["domain"])
        self.assertIn("client_tables",lookup(ROOT,"版本")["domain"])

    def test_action_example_follows_hold_and_limits(self):
        example=json.loads((ROOT/"research/行动示例.json").read_text("utf8"))
        out=plan_actions(example,self.c)
        self.assertEqual(out["gear"]["plan"][0]["steps"],[4002])
        self.assertEqual(out["available"]["陨母"],200)
        self.assertEqual(out["seed"]["stock"],0)
        self.assertEqual(out["seed"]["conservative"]["best"]["contribution"],600)
        self.assertEqual(out["seed"]["without_planting"]["contribution"],150)
        self.assertEqual(out["seed"]["without_planting"]["purchase_lots"],{"朱雀果":3})
        self.assertEqual(out["trials"]["first_unconfirmed"]["gate"],"始皇天北域")
        self.assertEqual(out["ring"]["target"],1002)
        self.assertEqual(out["soul"]["missing"],57)
        self.assertEqual(out["mentors"]["remaining"],0)
        self.assertEqual(out["pet"]["exp_needed"],26706)
        self.assertGreater(out["tea"]["need_sum"],0)
        self.assertTrue(out["ascend"]["xp_display_sum"])
        for config in ({"gears":{}},{"tea":{},"keep":{"奇珍":1}},{"gear":[]},
                       {"soul":{},"inventory":{"仙石":0.5}}):
            with self.assertRaises(ValueError):
                plan_actions(config,self.c)
