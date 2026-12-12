"""只读核对金仙前物品进阶边界。预期覆盖率按旧分片的目标反查得到。"""
from collections import Counter
from copy import deepcopy
import unittest

from tools.gear_gate import build_gear_gates, gate_plan
from tools.planner import Catalog


class GearGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()
        cls.gear = {r["item_id"]:r for group in ("gear_refinement", "gear_equipment") for r in cls.cat.get(group)}
        cls.rows = build_gear_gates(cls.cat)
        cls.index = {r["item_id"]:r for r in cls.rows}

    def test_reverse_links_and_threshold_buckets(self):
        expected = {}
        for target in self.gear.values():
            step = target.get("step", {})
            start = step.get("previous_item_id")
            if start is None or self.gear[start]["level_id"] > 140:
                continue
            self.assertNotIn(start, expected)
            expected[start] = (target["item_id"], target["level_id"],step["table"], step["id"], step["cost"])
        found = {r["item_id"]:(r["next_item_id"],r["target_level_id"],r["table"],r["id"],r["cost"])
                 for r in self.rows if "cost" in r}
        self.assertEqual(found,expected)
        self.assertEqual(len(self.index),len(self.rows))
        self.assertEqual(len(expected),1471)
        self.assertEqual(Counter(r["gate"] for r in self.rows),
                         {"pre_jinxian":1333, "jinxian_1":132, "beyond":6, "capped":50,"no_next":14})
        self.assertTrue(all(r["source"]=="Android APK 1.1.6" and r["name"] and 1<=r["level_id"]<=140
                            for r in self.rows))

    def test_boundary_horizon_changes_only_target_budget(self):
        args = dict(level_id=140,item_ids=[6150,6152,5333],inventory={"墨烛铁":5000})
        current = gate_plan(self.rows, target_level=140, **args)
        crossing = gate_plan(self.rows, **args)
        self.assertEqual([r["status"] for r in current["items"]],["wear_now","above_goal","beyond"])
        self.assertEqual([r["status"] for r in crossing["items"]],["wear_now","within_goal","beyond"])
        self.assertEqual(crossing["now"],current["now"])
        self.assertEqual(current["now"],current["by_target"])
        self.assertEqual(crossing["now"]["cost"]["墨烛铁"],3499)
        self.assertEqual(crossing["by_target"]["cost"]["墨烛铁"],7998)
        self.assertEqual(crossing["by_target"]["missing"]["墨烛铁"],2998)
        self.assertNotIn("赤云石",crossing["by_target"]["cost"])
        first,second,last = crossing["items"]
        self.assertEqual((first["target_level_id"],second["target_level_id"],last["target_level_id"]),(131,141,151))
        self.assertEqual((second["levels_to_target"],last["levels_to_target"]),(1,11))
        self.assertNotIn("status",self.index[6152])

    def test_same_step_number_different_table_and_materials(self):
        crown, whip = self.index[1012], self.index[4223]
        self.assertEqual(crown["id"],whip["id"])
        self.assertEqual((crown["table"],whip["table"]),("tableforgingformula","tablejinglian"))
        self.assertEqual(crown["cost"],{"空冥石":200,"玄星石":200})
        self.assertEqual(whip["cost"],{"金岭砂":100,"陨母":100,"蓝晶石":100})
        self.assertNotIn("清风冠",crown["cost"])
        self.assertNotIn("mixer_name",crown)
        self.assertEqual((whip["mixer_name"],whip["furnace_item_id"]),("一品炼器师",85))
        self.assertEqual(self.index[4199]["evidence"],{"guide_id":"385812935169018213","ordinal":23})

    def test_ring_level_drop_and_recipe_quality_are_independent(self):
        plan = gate_plan(self.rows,level_id=1,target_level=31,item_ids=[12892,1001,1002])
        ring,same_grade,other = plan["items"]
        self.assertEqual((ring["name"],ring["step_name_raw"],ring["target_name"]),("天元之戒","天元之戒","乾.天元之戒"))
        self.assertEqual((ring["level_id"],ring["target_level_id"]),(31,1))
        self.assertTrue(ring["lower_target_gate"] and ring["target_wearable_now"])
        self.assertEqual(ring["status"],"source_locked")
        self.assertNotIn("天元石",plan["now"]["cost"])
        self.assertEqual(plan["by_target"]["cost"]["天元石"],1)
        self.assertEqual((same_grade["recipe_quality"],same_grade["target_quality"]),(3,3))
        self.assertEqual((other["recipe_quality"],other["target_quality"]),(3,4))

    def test_known_cap_vs_absent_path_and_cost(self):
        plan = gate_plan(self.rows,level_id=100,item_ids=[4006,12907,1066,999999])
        self.assertEqual([r["status"] for r in plan["items"]],["capped","capped","no_next","unknown_item"])
        self.assertTrue(all("cost" not in r for r in plan["items"]))
        self.assertEqual(plan["now"]["item_ids"],[])
        self.assertIsNone(plan["now"]["missing"])

    def test_historical_conflict_preserved(self):
        result = gate_plan(self.rows,level_id=81,item_ids=[7429], inventory={})
        row, = result["items"]
        self.assertEqual(row["flat_conflict"],{"flat_config":[13896,17473],"flat_description":[13940,17638]})
        self.assertEqual(row["missing"],row["cost"])
        self.assertEqual(row["status"],"wear_now")
        self.assertIn("不代表",result["scope"])

    def test_missing_or_corrupt_reciprocal_links_do_not_spend(self):
        for key,value in (("wear_level_id",1),("previous_item_id",4007),("previous_name","异名"),
                          ("table","tableforgingformula"),("cost",{}),("cost",{"陨母":0})):
            with self.subTest(key=key):
                a,b = deepcopy(self.gear[4001]),deepcopy(self.gear[4002])
                b["step"][key]=value
                rows=build_gear_gates(dict(gear_refinement=[a,b]))
                plan=gate_plan(rows,level_id=21,item_ids=[4001])
                self.assertEqual(plan["items"][0]["status"],"unverified")
                self.assertEqual(plan["by_target"]["item_ids"],[])
        alone, = build_gear_gates(dict(gear_refinement=[self.gear[4001]]))
        self.assertEqual(alone["gate"],"unverified")

    def test_formula_and_level_independent_crosschecks(self):
        a,b = self.gear[1012],self.gear[1013]
        recipe = next(r for r in self.cat.get("craft_recipes") if r["kind"]=="forging" and r["formula_id"]==38)
        for extra in (dict(craft_recipes=[dict(recipe,item_id=1014)]),
                      dict(craft_recipes=[dict(recipe,ingredients={"空冥石":200})]),
                      dict(ascend_breakthroughs=[dict(level_id=1,name="不同境界")])):
            rows=build_gear_gates(dict(gear_equipment=[a,b],**extra))
            self.assertEqual(rows[0]["gate"],"unverified")
            self.assertNotIn("cost",rows[0])

    def test_duplicate_step_ids_are_only_legal_across_tables(self):
        records=deepcopy([self.gear[k] for k in (4001,4002,4007,4008)])
        records[-1]["step"]["id"]=records[1]["step"]["id"]
        rows=build_gear_gates(dict(gear_refinement=records))
        self.assertTrue(all(r["gate"]=="unverified" for r in rows if r["item_id"] in (4001,4007)))

    def test_invalid_requests(self):
        for args in (dict(level_id=0),dict(level_id=141),dict(level_id=True),dict(target_level=142),
                     dict(target_level=4),dict(item_ids=[1012,1012]),dict(item_ids=[]),dict(item_ids=["1012"]),
                     dict(inventory={"陨母":-1}),dict(inventory={"陨母":True})):
            with self.subTest(args=args),self.assertRaises(ValueError):
                gate_plan(self.rows,**{**dict(level_id=10,item_ids=[1012]),**args})
        with self.assertRaises(ValueError):
            build_gear_gates(dict(gear_equipment=[self.gear[1012],self.gear[1012]]))


if __name__ == "__main__":
    unittest.main()
