"""Cross-check automatic exploration against source batches and the archived APK."""
import json
from pathlib import Path
import sqlite3
import unittest

from tools.client_values import map_costs
from tools.discovery import lookup


ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf8"))


class QuickPassLookupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.ui = read("research/quickpass_ui.json")
        cls.indexes = read("data/latest.json")["indexes"]

    def rows(self, query):
        return lookup(ROOT, query, limit=1)["exploration"]

    def test_first_area_and_cost_by_place(self):
        # Observe _Place independently of the exporter's travel list and _ID order.
        groups = {}
        for row in self.db.execute("""
                SELECT m._ID2, m._ID, m._Name, m._Place, m._Step * m._Cost AS fee
                FROM apk_tablemap m JOIN apk_tabletravelmap t ON m._ID2=t._mapid1
                ORDER BY m._ID2, m._Place"""):
            groups.setdefault(row["_ID2"], []).append(row)
        costs = list(map_costs(self.db))
        rule = self.ui["unlock"]
        self.assertEqual((rule["rule"], rule["index"]), ("first_area_passed", 0))
        self.assertEqual((len(groups), rule["checked_groups"]), (77, 77))
        self.assertEqual([min(groups), max(groups)], rule["group_ids"])
        self.assertEqual(sum(r["world_stars"] is not None for r in costs), rule["world_groups"])
        self.assertEqual([r["group_id"] for r in costs], sorted(groups))
        self.assertEqual(costs, [r for p in self.indexes["exploration_costs"] for r in read("data/" + p)])
        for cost in costs:
            areas = groups[cost["group_id"]]
            with self.subTest(group=cost["group_id"]):
                self.assertEqual([r["_Place"] for r in areas], [1, 2, 3, 4])
                self.assertEqual([r["_ID"] for r in areas], cost["map_ids"])
                self.assertTrue(areas[0]["_Name"].endswith("东域"))
                self.assertEqual(areas[0]["_ID"], cost["first_area_id"])
                self.assertEqual(areas[0]["_Name"] + "通关", cost["pass_condition"])
                self.assertEqual({r["fee"] for r in areas}, {cost["stones_per_round"]})

    def test_map_ids_and_item_ids_do_not_imply_drops(self):
        example = self.ui["example"]
        self.assertEqual(example["group_id"], 1026)
        names = self.db.execute("SELECT _Name FROM apk_tablemap WHERE _ID=1026").fetchone()
        self.assertEqual(names[0], "丹霞洞西域")
        ids = [r[0] for r in self.db.execute(
            "SELECT _ID FROM apk_tablemap WHERE _ID2=1026 ORDER BY _Place")]
        self.assertEqual(ids, [1101, 1102, 1103, 1104])
        self.assertEqual((example["area_ids"], example["first_area"]), (ids, ids[0]))
        items = dict(self.db.execute("SELECT _ID,_Name FROM apk_tableitem WHERE _ID IN (66,769)"))
        self.assertEqual(items, {66: "千年人参", 769: "龙鳞果"})
        self.assertEqual(dict(zip(example["target_item_ids"], example["target_item_names"])), items)
        self.assertEqual(example["cost_per_round"], 500)

    def test_preview_zero_is_not_a_yield(self):
        checks = read("research/client_table_checks.json")
        self.assertEqual(self.ui["sha256"], checks["managed_game_sha256"])
        self.assertEqual(self.ui["apk_sha256"], checks["apk_sha256"])
        readers = next(t["readers"] for t in checks["tables"] if t["name"] == "tablemap")
        paths = {p["token"]: p["method"] for p in self.ui["paths"] if p["il"]}
        self.assertEqual(paths["0x06005312"], "UIMapQuickPassMain.UpdateTurnTimes")
        for key in ("_Step", "_Cost"):
            self.assertIn(paths["0x06005312"], readers[key])
        self.assertIn(paths["0x06002B95"], readers["_ID2"])
        self.assertEqual(paths["0x06002BA1"], "SystemMap.IsBigMapPassed")
        self.assertEqual(paths["0x0600530A"], "UIMapQuickPassMain.ItemRenderFun_listOutputs")
        self.assertEqual(paths["0x06002E00"], "AutoExplorerProcessor.GetItemDesc")
        direct = self.ui["direct_check"]
        self.assertEqual({paths[k] for k in direct["preview_writer_tokens"]},
                         {"SystemMap.S2CMapPassInfo", "SystemMap.S2CSingleMapInfo"})
        self.assertEqual({paths[k] for k in direct["result_writer_tokens"]},
                         {"NormalAutoMapProcessor.Set", "SpecialAutoMapProcessor.Set"})
        for key in ("quantity_known", "weights_known"):
            self.assertIs(self.ui["preview"][key], False)
        for key in ("generation_known", "mean_known"):
            self.assertIs(self.ui["settlement"][key], False)
        self.assertEqual([r for p in self.indexes["quickpass_ui"] for r in read("data/" + p)], [self.ui])

    def test_unobserved_maps_and_alias(self):
        results = self.rows("极风天和白骨地狱每百轮千年人参、龙鳞果")
        self.assertEqual({r["map"]: r["group_id"] for r in results}, {"极风天": 1026, "白骨地狱": 1046})
        for r in results:
            self.assertEqual(r["pass_condition"], r["map"] + "东域通关")
            self.assertEqual(r["stones_per_round"], 500)
            self.assertEqual(r["observed"], {})
            self.assertIsNone(r["source"])
            self.assertEqual(r["missing_materials"], ["千年人参", "龙鳞果"])
            self.assertEqual(r["rule_sources"], ["data/" + p for p in self.indexes["quickpass_ui"]])
            self.assertIn(r["cost_source"], ["data/" + p for p in self.indexes["exploration_costs"]])
        short, = self.rows("极乐界出窍")
        self.assertEqual([short], self.rows("极乐魔界出窍"))
        self.assertEqual((short["group_id"], short["pass_condition"]), (1069, "极乐魔界东域通关"))

    def test_explicit_map_precedes_alias(self):
        for rounds in ("一轮", "1轮", "一次", "100轮"):
            with self.subTest(rounds=rounds):
                result, = self.rows("极风天" + rounds + "人参")
                self.assertEqual(result["map"], "极风天")
                self.assertEqual(result["missing_materials"], ["千年人参"])

    def test_tianyi_pools_rounds_not_batch_means(self):
        samples = read("research/exploration_samples.json")
        batches = [samples["maps"]["梵度天"]] + [
            b for b in samples["additional_batches"] if b["map"] == "梵度天"]
        result, = self.rows("天一人参龙鳞果")
        self.assertEqual([result], self.rows("天1千年人参和龙鳞果"))
        self.assertEqual(result["map"], "梵度天")
        self.assertEqual(result["missing_materials"], [])
        self.assertEqual(set(result["observed"]), {"人参", "龙鳞果"})
        for k, count in (("人参", 1493), ("龙鳞果", 27)):
            value = result["observed"][k]
            self.assertEqual(sum(b["totals"][k] for b in batches), count)
            self.assertEqual(sum(b["rounds"] for b in batches), 231)
            self.assertEqual((value["samples"], value["rounds"]), (2, 231))
            self.assertAlmostEqual(value["per_round"], count / 231)
            self.assertAlmostEqual(value["per_100_rounds"], count * 100 / 231)
            self.assertEqual(set(value["sources"]), {samples["source"], batches[1]["source"]})

    def test_measured_zero_versus_unreported_material(self):
        zero, = self.rows("玄胎天血精草")
        self.assertEqual(zero["missing_materials"], [])
        self.assertIsNotNone(zero["source"])
        batch = zero["observed"]["血精草"]
        self.assertEqual((batch["rounds"], batch["per_round"]), (100, 0))
        partial, = self.rows("始皇天龙鳞果")
        self.assertEqual(partial["missing_materials"], ["龙鳞果"])
        self.assertEqual(partial["observed"], {})
        self.assertIsNone(partial["source"])
        disputed, = self.rows("天一血精草")
        self.assertEqual(disputed["observed"]["血精草"]["rounds"], 131)
        self.assertAlmostEqual(disputed["observed"]["血精草"]["per_round"], 264 / 131)
