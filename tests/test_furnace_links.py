"""从图纸配方号独立回查炉具，核对同炉种候选的成本与条件估算。"""
from collections import Counter
from pathlib import Path
import sqlite3
import unittest

from tools.furnace_links import furnace_links
from tools.planner import Catalog, plan_actions


ROOT = Path(__file__).resolve().parents[1]
ORE = ("万年铁精", "墨烛铁", "不周石")
QI1, QI2, QI3, QI4 = [grade + "品炼器仙炉" for grade in "一二三四"]


class FurnaceLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.cat = Catalog()
        cls.rows = cls.cat.get("furnace_upgrades")

    def test_all_recipes_from_blueprint_pointer(self):
        sections = {key: self.cat.get(key) for key in ("craft_recipes", "sect_market")}
        self.assertEqual(self.rows, furnace_links(self.db, sections))
        sql = """
            WITH furnaces AS (
                SELECT 'tableqifurnace' source,* FROM apk_tableqifurnace
                UNION ALL SELECT 'tabledanfurnace',* FROM apk_tabledanfurnace
            )
            SELECT b._ID paper,b._Name drawing,m._quality rank_id,m._name title,
                   p.*,f.source,f._ID fid,f._Level grade,f._Effect1 speed,f._Effect2 rate
            FROM apk_tableitem b
            JOIN apk_tableforgingformula p ON p._dan=b._MinAttack
            JOIN apk_tableitem i ON i._ID=p._itemid AND i._Name=p._name
            JOIN furnaces f ON f._ItemID=i._ID AND f._Name=i._Name
            JOIN apk_tablemixer m ON instr(b._Desc,m._name)>0
            WHERE b._Type=23 AND b._Name=i._Name||'图纸'
        """
        actual = list(self.db.execute(sql))
        self.assertEqual((len(actual), len(self.rows)), (54, 54))
        self.assertEqual(Counter(r["kind"] for r in self.rows), {"炼丹": 27, "炼器": 27})
        by_id = {r["blueprint_item_id"]: r for r in self.rows}
        self.assertEqual(set(by_id), {s["paper"] for s in actual})
        items = dict(self.db.execute("SELECT _ID,_Name FROM apk_tableitem"))
        for s in actual:
            with self.subTest(drawing=s["drawing"]):
                r = by_id[s["paper"]]
                self.assertEqual((r["name"], r["display_name"], r["item_id"], r["formula_id"]),
                                 (s["_name"], s["drawing"], s["_itemid"], s["_dan"]))
                self.assertEqual((r["table"], r["furnace_id"], r["grade"], r["speed_pct"]),
                                 (s["source"], s["fid"], s["grade"], s["speed"]))
                self.assertEqual(s["rate"], 0)
                self.assertEqual((r["learn_title"], r["learn_title_id"]), (s["title"], s["rank_id"]))
                recipe = Counter()
                for k in range(1, 4):
                    if amount := s[f"_needitemnum{k}"]:
                        recipe[items[s[f"_needitemid{k}"]]] += amount
                self.assertEqual((r["ingredients"], r["time_raw"]), (dict(recipe), s["_Time"]))

    def test_exclude_purple_furnace_id_collisions(self):
        same_id = dict(self.db.execute("SELECT _dan,_name FROM apk_tableforgingformula WHERE _itemid=89"))
        self.assertEqual(same_id, {24: "六品炼器炉", 36: "九品紫金炼丹炉", 224: "九品紫金炼丹仙炉"})
        row, = [r for r in self.rows if r["item_id"] == 89]
        self.assertEqual((row["formula_id"], row["name"]), (24, "六品炼器炉"))
        excluded = set(range(28, 37)) | set(range(216, 225))
        self.assertFalse(excluded.intersection(r["formula_id"] for r in self.rows))
        # 同一炉表序号可在两类炉中指向不同品阶。
        self.assertEqual({r["name"] for r in self.rows if r["furnace_id"] == 24},
                         {"四品炼丹仙炉", "四品炼器神炉"})

    def test_wrong_formula_id_even_when_name_and_product_match(self):
        recipes = [dict(r, formula_id=210) if r["kind"] == "forging" and r["formula_id"] == 228 else r
                   for r in self.cat.get("craft_recipes")]
        with self.assertRaises(ValueError):
            furnace_links(self.db, {"craft_recipes": recipes, "sect_market": self.cat.get("sect_market")})

    def test_market_will_not_assume_non_contribution_prices(self):
        market = self.cat.get("sect_market")
        sale, = [r for r in market if r["item_id"] == 986 and r["sect"] == "仙宗"]
        for replacement in (dict(sale, cost={"功德": 1300}), dict(sale, count=2)):
            altered = [replacement if row is sale else row for row in market]
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                furnace_links(self.db, {"craft_recipes": self.cat.get("craft_recipes"), "sect_market": altered})

    def test_offers_and_all_smith_titles(self):
        titles = {r["name"]: r["id"] for r in self.cat.get("smith_titles")}
        self.assertEqual(titles, dict(self.db.execute("SELECT _name,_quality FROM apk_tablemixer")))
        for sect, table, expected_count in (("凡宗", "gang", 10), ("仙宗", "fairygang", 24),
                                            ("神宗", "godgang", 36)):
            offers = {r["blueprint_item_id"]: r["offers"][sect] for r in self.rows if sect in r["offers"]}
            self.assertEqual(len(offers), expected_count)
            for paper, offer in offers.items():
                row, = self.db.execute(f"SELECT _Index,_ItemNum,_Need,_MaxTimes FROM apk_table{table}treasure "
                                       "WHERE _ItemID=?", (paper,))
                self.assertEqual(tuple(row), (offer["id"], 1, f"219,{offer['contribution']};", offer["limit"]))

    def options(self, *, inventory=None, keep=None, **params):
        args = dict(current="九品炼器炉", candidates=[QI1], smith="九品炼器师", sect="仙宗", budget=1300)
        args.update(params)
        config = {"inventory": dict.fromkeys(ORE, 6999) if inventory is None else inventory,
                  "keep": keep or {}, "furnace": args}
        return plan_actions(config, self.cat)["furnace"]["options"]

    def test_fourth_immortal_requires_higher_smith(self):
        rows = self.options(candidates=[QI1, QI2, QI3, QI4])
        self.assertEqual([r["price"] for r in rows], [1000, 1100, 1200, 1300])
        self.assertEqual([r["learn_title"] for r in rows], ["七品炼器师", "八品炼器师", "九品炼器师", "一品仙器师"])
        self.assertEqual([r["drawing_and_stock_ready"] for r in rows], [True, True, True, False])
        self.assertEqual([r["speed_gain_points"] for r in rows], [5, 10, 15, 20])
        self.assertFalse(rows[-1]["meets_learning_requirement"])
        self.assertEqual((rows[-1]["item_id"], rows[-1]["blueprint_item_id"]), (959, 986))
        for smith in ("一品仙器师", "准器圣", "器圣"):
            fourth, = self.options(candidates=[QI4], sect="神宗", smith=smith, budget=650)
            self.assertEqual(fourth["price"], 650)
            self.assertTrue(fourth["drawing_and_stock_ready"])
            self.assertEqual(fourth["first_attempt_materials"], dict.fromkeys(ORE, 6999))

    def test_reservation_contribution_and_learned_are_independent(self):
        scarce, = self.options(keep={"不周石": 3001}, budget=999)
        self.assertEqual(scarce["missing_first_attempt"], {"不周石": 1})
        self.assertEqual(scarce["price_gap"], 1)
        self.assertFalse(scarce["drawing_and_stock_ready"])
        missing, = self.options(sect="凡宗")
        self.assertIsNone(missing["price"])
        self.assertFalse(missing["drawing_and_stock_ready"])
        learned, = self.options(sect="凡宗", budget=0, learned=[QI1])
        self.assertEqual(learned["price"], 0)
        self.assertTrue(learned["drawing_and_stock_ready"])
        no_stock, = self.options(learned=[QI1], inventory={})
        self.assertFalse(no_stock["drawing_and_stock_ready"])

    def test_no_success_or_duration_inferred_from_speed(self):
        row, = self.options()
        self.assertEqual(row["speed_pct"], 50)
        for field in ("success_pct", "expected_attempts", "expected_seconds", "expected_materials",
                      "conditional_time_saving_fraction", "break_even_old_work_seconds"):
            self.assertIsNone(row[field])
        first, second = self.options(candidates=[QI1, QI2], success_pct={QI1: 71},
                                     attempt_seconds={QI1: 710}, additional_speed_pct=38)
        self.assertAlmostEqual(first["expected_attempts"], 100 / 71)
        self.assertAlmostEqual(first["expected_seconds"], 1000)
        self.assertAlmostEqual(first["expected_materials"]["不周石"], 3999 * 100 / 71)
        self.assertAlmostEqual(first["conditional_time_saving_fraction"], 1 - 183 / 188)
        self.assertAlmostEqual(first["break_even_old_work_seconds"], 37600)
        self.assertIsNone(second["success_pct"])
        self.assertIsNone(second["expected_seconds"])

    def test_alchemy_saves_time_in_a_different_queue(self):
        dan = "四品炼丹仙炉"
        row, = self.options(current="九品炼丹炉", candidates=[dan], smith="一品仙器师",
                            success_pct={dan: 100}, attempt_seconds={dan: 600}, additional_speed_pct=0)
        self.assertEqual((row["item_id"], row["blueprint_item_id"]), (941, 968))
        self.assertAlmostEqual(row["conditional_time_saving_fraction"], 20 / 165)
        self.assertEqual(row["expected_seconds"], 600)
        self.assertIsNone(row["break_even_old_work_seconds"])

    def test_reject_wrong_kind_and_invalid_inputs(self):
        for params in ({"candidates": ["一品炼丹仙炉"]}, {"candidates": ["九品炼器炉"]},
                       {"candidates": [QI1, QI1]}, {"candidates": [QI1 + "图纸"]},
                       {"smith": "九品炼丹师"}, {"budget": -1}, {"budget": True},
                       {"success_pct": {QI1: 101}}, {"success_pct": {QI1: 0}},
                       {"success_pct": {QI2: 90}}, {"attempt_seconds": {QI1: float("inf")}},
                       {"additional_speed_pct": -1}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.options(**params)
