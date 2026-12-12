"""历史 APK 装备关联、材料累计及配置分歧的只读回归。"""
from collections import Counter
import hashlib
from pathlib import Path
import sqlite3
import unittest

from tools.gear_links import build_gear_links, gear_budget


ROOT = Path(__file__).resolve().parents[1]


class GearLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(db.close)
        db.row_factory = sqlite3.Row
        cls.sections, cls.checks = build_gear_links(db)
        cls.items = {r["item_id"]: r for k in ("gear_refinement", "gear_equipment") for r in cls.sections[k]}

    def test_all_steps_and_materials_link_by_id(self):
        self.assertEqual(len(self.items), 2585)
        self.assertEqual({r["table"] for r in self.checks}, {
            "tablejinglian", "tablechongzhu", "tableqiwen", "tableqifire", "tableweapon", "tableforgingformula",
            "tablemixer", "tableqifurnace"})
        self.assertTrue(all(r["source"] == "Android APK 1.1.6" and r["finding"] for r in self.checks))
        steps = [r["step"] for r in self.items.values() if "step" in r]
        self.assertEqual(Counter(s["table"] for s in steps), {"tablejinglian": 2186, "tableforgingformula": 253})
        self.assertEqual(len({(s["table"], s["id"]) for s in steps}), len(steps))
        materials = {r["name"]: r["item_id"] for r in self.sections["gear_materials"]}
        self.assertEqual((len(materials), materials["火髓"], materials["虚天石"]), (25, 212, 12908))
        for key, row in self.items.items():
            for cost in (row["reforge"]["cost1"], row["reforge"]["cost2"], row.get("step", {}).get("cost", {})):
                self.assertTrue(all(k in materials and v > 0 for k, v in cost.items()))
            if "next_item_id" in row:
                self.assertEqual(self.items[row["next_item_id"]]["step"]["previous_item_id"], key)

    def test_condition_joins_preserve_distinct_identifiers(self):
        mismatched_quality = mismatched_furnace = 0
        for row in self.items.values():
            step = row.get("step")
            if not step:
                continue
            self.assertEqual((step["wear_level_id"], step["wear_realm"]), (row["level_id"], row["realm"]))
            if step["table"] == "tableforgingformula":
                self.assertTrue({"mixer_name", "furnace_name", "furnace_item_id"}.isdisjoint(step))
                continue
            self.assertTrue(step["mixer_name"] and step["furnace_name"] and step["furnace_item_id"] > 0)
            mismatched_quality += step["qi_raw"] != row["quality"]
            mismatched_furnace += step["lu_raw"] != step["lu2_raw"]
        self.assertEqual((mismatched_quality, mismatched_furnace), (433, 1682))
        for key, expected in {
            4200: (2, "一品炼器师", 2, 2, 85, "二品炼器炉", "金丹1阶"),
            6004: (10, "九品炼器师", 10, 12, 956, "一品炼器仙炉", "散仙1阶"),
            12907: (10, "九品炼器师", 18, 20, 964, "九品炼器仙炉", "大乘1阶"),
            13165: (20, "一品神器师", 19, 21, 13182, "一品炼器神炉", "玄仙6阶"),
        }.items():
            step = self.items[key]["step"]
            self.assertEqual(tuple(step[k] for k in ("qi_raw", "mixer_name", "lu_raw", "lu2_raw",
                                                      "furnace_item_id", "furnace_name", "wear_realm")), expected)

    def test_condition_evidence_matches_partial_image_regions(self):
        rows = self.sections["gear_condition_evidence"]
        self.assertEqual([(r["id"], r["item_id"]) for r in rows], [(34, 4200), (1712, 13165)])
        for row in rows:
            self.assertEqual(row["review"], "部分核对")
            self.assertEqual(row["post_url"], "https://www.taptap.cn/moment/" + row["guide_id"])
            self.assertEqual(hashlib.sha256((ROOT / row["file"]).read_bytes()).hexdigest(), row["sha256"])
            width, height = row["size_px"]
            for box in ("items_box", "conditions_box"):
                x0, y0, x1, y1 = row[box]
                self.assertTrue(0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height)
            step = self.items[row["item_id"]]["step"]
            for field in ("table", "id", "previous_item_id", "mixer_name", "furnace_name", "wear_realm"):
                self.assertEqual(row[field], step[field])

    def test_grade_six_cap_and_distinct_seventh_grade_families(self):
        for key, gain, alternative in [(4054, 2184, 7561), (4066, 1992, 7573)]:
            row = self.items[key]
            step = row["step"]
            self.assertEqual((step["cap"], step["mixer_name"], step["furnace_name"], step["wear_realm"]),
                             (6, "五品炼器师", "六品炼器炉", "合体1阶"))
            self.assertEqual(step["cost"], {"金岭砂": 300, "陨母": 300, "蓝晶石": 300})
            self.assertNotIn("next_item_id", row)
            self.assertEqual(gear_budget(self.sections, step["previous_item_id"], key)["flat_gain_config"], gain)
            with self.assertRaises(ValueError):
                gear_budget(self.sections, key, alternative)

    def test_paths_are_disjoint_and_acyclic(self):
        roots = [k for k, r in self.items.items() if "previous_item_id" not in r.get("step", {})]
        self.assertEqual(len(roots), 203)
        visited = set()
        for key in roots:
            while key is not None:
                self.assertNotIn(key, visited)
                visited.add(key)
                key = self.items[key].get("next_item_id")
        self.assertEqual(visited, set(self.items))

    def test_inventory_and_first_craft(self):
        plan = gear_budget(self.sections, 4001, 4006, {"金岭砂": 1000, "蓝晶石": 500, "陨母": 1100})
        self.assertEqual(plan["steps"], [4002, 4003, 4004, 4005, 4006])
        self.assertEqual(plan["cost"], {"金岭砂": 1000, "陨母": 1000, "蓝晶石": 1000})
        self.assertEqual(plan["missing"], {"蓝晶石": 500})
        self.assertEqual(plan["flat_gain_config"], 6438)
        self.assertEqual(gear_budget(self.sections, None, 4006)["cost"],
                         {"金岭砂": 1000, "陨母": 1500, "蓝晶石": 1000, "空冥石": 500, "玄星石": 500})
        self.assertEqual(gear_budget(self.sections, 4006, 4006)["cost"], {})

    def test_weapon_flat_disagreement_and_cross_tier_ids(self):
        weapons = self.sections["gear_refinement"]
        self.assertEqual((len(weapons), len({r["family_id"] for r in weapons})), (2331, 180))
        self.assertEqual([w["item_id"] for w in weapons if w["flat_conflict"]], list(range(7429, 7441)))
        first = gear_budget(self.sections, 7429, 7430)
        self.assertEqual((first["flat_gain_config"], first["flat_gain_description"]), (3577, 3698))
        self.assertEqual(gear_budget(self.sections, 7440, 15344)["cost"],
                         {"落青岩": 13498, "天玄钢": 13498, "紫龙晶": 13498})
        w = self.items[6150]
        self.assertEqual((w["realm"], w["element"], w["attack_pct"], w["flat_config"], w["chance_pct"]),
                         ("地仙1阶", "火", 15, 33980, 4))
        self.assertEqual(gear_budget(self.sections, 6150, 6152)["cost"],
                         {"墨烛铁": 7498, "不周石": 7498, "星蓝石": 7498})

    def test_ring_source_labels_and_endpoints(self):
        step = self.items[12899]["step"]
        self.assertEqual((step["name_raw"], self.items[12899]["name"]), ("虚天戒", "乾.虚天戒"))
        self.assertEqual(gear_budget(self.sections, 12898, 12907)["cost"], {"虚天石": 270})
        self.assertEqual(gear_budget(self.sections, 13164, 13172)["cost"], {"九天神露": 8000})
        plan = gear_budget(self.sections, 12892, 16694)
        self.assertEqual(plan["cost"], {"天元石": 18})
        self.assertEqual(plan["stat_endpoint_gain"], {"攻击": [19000, 19200], "生命": [19200, 19200]})
        self.assertEqual((self.items[1005]["quality"], self.items[1005]["step"]["recipe_quality"]), (6, 3))
        self.assertEqual(gear_budget(self.sections, 1001, 1005)["steps"], [1002, 1003, 1004, 1005])

    def test_defence_recipe_and_separate_reforge(self):
        plan = gear_budget(self.sections, 1012, 1014)
        self.assertEqual(plan["cost"], {"空冥石": 500, "玄星石": 500})
        self.assertEqual(plan["stat_endpoint_gain"], {"防御": [500, 600], "闪避": [500, 600]})
        self.assertEqual(len(gear_budget(self.sections, 1012, 5755)["steps"]), 26)
        glove = self.items[1045]
        self.assertEqual((glove["name"], glove["reforge"]["name_raw"]), ("七星手", "七星护手"))
        self.assertEqual(glove["reforge"]["cost2"], {"火髓": 50})
        self.assertNotIn("火髓", glove["step"]["cost"])

    def test_rune_ids_are_not_bonuses(self):
        runes = self.sections["gear_runes"]
        self.assertEqual(len(runes), 20)
        self.assertEqual(sorted(i for r in runes for i in r["ids_by_level"]), list(range(1, 541)))
        self.assertEqual(next(r["ids_by_level"][0] for r in runes if r["name"] == "发动次数提高"), 190)
        fires = {r["name"]: r for r in self.sections["gear_fires"]}
        self.assertEqual(len(fires), 8)
        self.assertEqual(fires["化金焰"]["success_bonus_pct"], 10)
        self.assertEqual(fires["洞泽焱"]["higher_rune_chance_pct"], 10)
        self.assertEqual((fires["天外火"]["speed_pct"], fires["天外火"]["higher_rune_chance_pct"]), (20, 1))

    def test_unknown_or_unconnected_inputs_do_not_produce_a_price(self):
        for start, target in [(None, 6150), (4002, 4001), (4001, 4008), (1066, 1067), (1, 1012),
                              (1012, 1), (1012, 1013.0)]:
            with self.subTest(start=start, target=target), self.assertRaises(ValueError):
                gear_budget(self.sections, start, target)
        for invalid in [-1, 1.2, True]:
            with self.assertRaises(ValueError):
                gear_budget(self.sections, 1012, 1013, {"空冥石": invalid})


if __name__ == "__main__":
    unittest.main()
