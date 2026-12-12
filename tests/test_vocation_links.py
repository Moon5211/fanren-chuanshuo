"""从公开 SQLite 与原图结构化记录复算职业、养魂、书阁和海域配置。"""
from pathlib import Path
import sqlite3
import unittest

from tools.vocation_links import bag_budget, build_vocation_links, soul_budget, tea_budget


ROOT = Path(__file__).resolve().parents[1]


class VocationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT/"凡人传说.sqlite3").as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.s, cls.checks = build_vocation_links(cls.db)

    def test_scope_and_uninterpreted_rows(self):
        tables = {r["table"] for r in self.checks}
        self.assertEqual(len(tables), 18)
        self.assertNotIn("tableshenshipoint", tables)
        self.assertTrue(all(r["source"]=="Android APK 1.1.6" and r["finding"] for r in self.checks))
        self.assertTrue(all(k.startswith("vocation_") and all(r["name"] for r in rows) for k, rows in self.s.items()))
        self.assertEqual(len(self.s["vocation_tips"]), 11)
        rows = self.s["vocation_practice"]
        self.assertEqual([r["sequence"] for r in rows], list(range(1,35)))
        self.assertEqual([r["sequence"] for r in rows if r["name"]=="百花秘境"], [19,24])

    def test_ranks_separate_proficiency_from_wine(self):
        ranks = {r["name"]:r for r in self.s["vocation_ranks"]}
        self.assertEqual(len(ranks), 4*39)
        self.assertEqual(ranks["炼丹学徒"]["next_by_image_33"]["cost"], 64)
        self.assertTrue(ranks["四品仙器师"]["next_by_image_33"]["estimated"])
        self.assertEqual(ranks["符圣"]["quality"], 39)
        self.assertNotIn("next_by_image_33", ranks["一品灵酒师"])
        self.assertEqual(ranks["一品灵酒师"]["wine"]["book_id"], 293)
        self.assertIsNone(ranks["灵酒学徒"]["wine"]["book_id"])
        self.assertEqual(sum(r.get("wine", {}).get("title_in_description",False) for r in ranks.values()), 17)
        fires = {r["name"]:r for r in self.s["vocation_fires"]}
        self.assertEqual(fires["九玄火"]["success_bonus_pct"], 10)
        self.assertEqual(fires["天玄火"]["extra_on_success_pct"], 10)
        self.assertEqual(fires["天灵火"]["speed_pct"], 20)

    def test_soul_rows_exclude_terminal_charge(self):
        info, = self.s["vocation_soul_total"]
        rows = self.s["vocation_soul"]
        self.assertEqual(len(rows), 88)
        self.assertEqual([i for r in rows for i in range(r["first"],r["last"]+1)], list(range(640)))
        self.assertEqual(next(r["name"] for r in rows if r["image_29_realm"]=="至元境"), "圣元境第一重")
        self.assertEqual((info["target_cost"], info["image_29_reported"], info["terminal_raw"]), (121970,122440,470))
        self.assertEqual(soul_budget(self.s, 0,640)["pills"], 121970)
        self.assertEqual(soul_budget(self.s, 639,640)["pills"], 470)
        self.assertEqual(soul_budget(self.s, 640,640)["pills"], 0)
        plan = soul_budget(self.s, 9,12, owned=2)
        self.assertEqual((plan["pills"], plan["missing"]), (5,3))
        self.assertEqual(plan["materials"], {"忘忧草":3,"千年人参":150,"千年何首乌":150})

    def test_soul_use_and_recipe_requirements(self):
        info, = self.s["vocation_soul_total"]
        self.assertEqual((info["item_id"],info["use_location"]), (183,"养魂室"))
        self.assertIn("需在养魂室方可服用", info["use_description"])
        self.assertEqual((info["recipe_book_id"],info["formula_id"]), (658,151))
        self.assertEqual((info["book_level_id"],info["book_realm"]), (61,"合体1阶"))
        self.assertIn("合体期方可掌握", info["book_description"])
        old = dict(self.s, vocation_soul_total=[{"last_level":640, "per_craft":info["per_craft"]}])
        for sections in (self.s, old):
            plan = soul_budget(sections, 0, 1, owned=1)
            self.assertEqual(plan["missing"], 0)
            self.assertEqual(plan["use_location"], "养魂室")
            self.assertIn("自行炼制", plan["scope"])
            self.assertEqual(plan["recipe_book_id"], 658)

    def test_tea_piecewise_sums_and_skill_rewards(self):
        self.assertEqual(len(self.s["vocation_tea_books"]), 90)
        for start, end in ((0,0),(0,1800),(175,195),(360,541),(669,801),(1799,1800)):
            plan = tea_budget(self.s,start,end)
            actual = self.db.execute("SELECT coalesce(sum(_neednum),0),coalesce(sum(_exp),0),count(nullif(_itemid,0)) "
                                     "FROM apk_tabletrainwudao WHERE _level>? AND _level<=?", (start,end)).fetchone()
            self.assertEqual((plan["need_sum"],plan["exp_sum"],len(plan["books"])), tuple(actual))
        self.assertEqual(tea_budget(self.s, 0,10)["books"], ["无名秘诀十一卷"])

    def test_budget_bounds(self):
        for calc, cap in ((tea_budget,1800), (soul_budget,640), (bag_budget,432)):
            for start, target in ((-1,1),(1,cap+1),(4,3),(True,1),(1,1.5)):
                with self.assertRaises(ValueError):
                    calc(self.s,start,target)
        with self.assertRaises(ValueError):
            soul_budget(self.s, 0,1,-1)

    def test_bag_missing_recipes_and_food(self):
        bags = self.s["vocation_bags"]
        self.assertEqual(sum(r["extra_slots"] for r in bags),432)
        self.assertEqual(bags[0]["per_stone"], {"空冥石":30,"金岭砂":30,"陨母":30})
        self.assertEqual(bags[26]["formula_id"],314)
        self.assertTrue(all(r["per_stone"] is None for r in bags[27:]))
        self.assertEqual(self.s["vocation_servants"][0]["all_rows_food"],2010000)

    def test_bag_budget_across_recipe_boundary(self):
        plan = bag_budget(self.s, 11,14)
        self.assertEqual(plan["stones"], {"一品须弥石":1, "二品须弥石":2})
        self.assertEqual(plan["known_materials"], {"空冥石":150, "金岭砂":150, "陨母":150})
        self.assertFalse(plan["missing_recipes"])
        plan = bag_budget(self.s, 323,325)
        self.assertEqual(plan["missing_recipes"], {"一品混沌须弥石":1})
        self.assertEqual(plan["known_materials"], {"赤云石":810, "落青岩":810, "天玄钢":810})

    def test_shelf_ids_not_item_ids(self):
        shelves = self.s["vocation_shelves"]
        self.assertEqual(len(shelves),88)
        self.assertEqual(shelves[0]["books"][0],{"id":1084,"item_id":2945,"name":"开元心法"})
        first = [s["books"][0] for s in shelves if s["books"][0]["id"]==1]
        self.assertEqual({r["item_id"] for r in first}, {2001,372,400})
        self.assertEqual(shelves[74]["books"][0]["exp"],43)

    def test_mines_and_sea_exchange_limits(self):
        mines = self.s["vocation_mines"]
        self.assertEqual(len({r["island_id"] for r in mines}),120)
        self.assertEqual(mines[0]["npc_ids"],[5471,5531,5591])
        self.assertEqual([r["island_id"] for r in mines if r["id"]==1],[3,2])
        spells = self.s["vocation_sea_books"]
        self.assertEqual(len(spells),100)
        self.assertEqual([r["id"] for r in spells if r["purchase"]], [i for i in range(1,101) if i%10 in (1,2,3)])
        self.assertEqual(spells[0]["purchase"],{"龙元草":10})
        self.assertEqual(spells[90]["purchase"],{"龙元草":100})
        self.assertEqual(spells[-1]["cost_sum_raw"],99)
        self.assertIsNone(spells[-1]["purchase"])

    def test_item_types_and_individual_item_ids(self):
        groups = self.s["vocation_use"]
        quick = {k for r in groups if r["listed_one_key"] for k, name in r["ids_and_names"]}
        values = {k for r in groups if r["value_type"] for k, name in r["ids_and_names"]}
        self.assertEqual((len(quick),len(values),len(quick & values)), (1164,622,31))


if __name__ == "__main__":
    unittest.main()
