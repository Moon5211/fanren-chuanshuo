"""Public guide captions checked independently against the two assets and APK rows."""
import hashlib
import json
import sqlite3
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GUIDE = "698260898921316949"


class QueueEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.images = json.loads((ROOT / "research/queue_evidence.json").read_text(encoding="utf-8"))
        cls.by_order = {row["ordinal"]: row for row in cls.images}

    def test_source_hash_and_link(self):
        guide = json.loads((ROOT / "guides" / (GUIDE + ".json")).read_text(encoding="utf-8"))
        self.assertEqual([row["ordinal"] for row in self.images], [4, 5])
        for row in self.images:
            with self.subTest(ordinal=row["ordinal"]):
                ref = guide["images"][row["ordinal"] - 1]
                db_row, = self.db.execute("""
                    SELECT a.sha256, a.file, g.source_url FROM assets a
                    JOIN guide_assets g ON g.file=a.file WHERE g.guide_id=? AND g.ordinal=?
                """, (GUIDE, row["ordinal"]))
                self.assertEqual((row["file"], row["image_url"]), (ref["file"], ref["url"]))
                self.assertEqual(tuple(db_row), (row["sha256"], row["file"], row["image_url"]))
                self.assertEqual(hashlib.sha256((ROOT / ref["file"]).read_bytes()).hexdigest(), row["sha256"])
                self.assertEqual((row["guide_id"], row["source_post"], row["author"], row["post_edited_unix"]),
                                 (GUIDE, guide["url"], guide["author"], guide["edited"]))
                self.assertIsNone(row["version"])
                self.assertEqual(row["apk_check"]["version"], "Android 1.1.6")
                self.assertEqual(row["review"], "完整结构化")
                self.assertFalse(row["unresolved_regions"])
                self.assertTrue(all(row[k] for k in ("image_review", "units", "scope", "unverified_mechanics")))
                self.assertEqual(len(row["records"]), 1)

    def test_spell_preview_is_not_a_second_cast(self):
        image = self.by_order[4]
        spell, = image["records"]
        preview = spell["next_rank_preview"]
        row, = self.db.execute("SELECT * FROM apk_tablespells WHERE _ID=?", (spell["spell_id"],))
        self.assertEqual((row["_ID"], row["_Name"], row["_Grade"]), (340, spell["name"], spell["purple_stars"]))
        self.assertEqual((spell["displayed_affinity"], spell["element"]), ("特殊", "雷"))
        self.assertEqual((spell["rank"], preview["rank"]), (8, 9))
        for data in (spell, preview):
            self.assertEqual(data["flat"], row["_Level" + str(data["rank"])])
            self.assertEqual(row["_Word"].format(data["flat"]),
                             f"战斗中有{data['chance_pct']}%几率发动{spell['effect_name']}对敌人造成"
                             f"自身攻击{data['attack_pct']}%加上{data['flat']}点{data['element']}属性伤害。"
                             f"每场战斗仅能触发{data['base_activations_per_battle']}次。")
        self.assertEqual(row["_cost9"], image["apk_check"]["next_cost_raw"])
        level = int(row["_cost9"].split(";")[0])
        gate, = self.db.execute("SELECT _name FROM apk_tablelevel WHERE _level=?", (level,))
        self.assertEqual((preview["requires"], preview["training_years"]), (gate[0], 72))

    def test_study_is_one_current_level_not_a_sum(self):
        spell, = self.by_order[4]["records"]
        study = spell["study"]
        upgrade, = self.db.execute("SELECT _Damage,_Times,_Chance FROM apk_tablespellupgrade WHERE _Level=?",
                                   (study["rank"],))
        self.assertEqual(study["rank"], 6)
        self.assertEqual(tuple(upgrade), (study["damage_bonus_pct"], study["extra_triggers"],
                                          study["chance_bonus_pct"]))
        self.assertEqual((spell["chance_pct"], spell["base_activations_per_battle"]), (4, 2))
        self.assertEqual(tuple(upgrade), (18, 1, 2))

    def test_artifact_base_and_equip_requirement(self):
        item, = self.by_order[5]["records"]
        row, = self.db.execute("""
            SELECT w.*, i._Desc, i._Level, l._name AS realm FROM apk_tableweapon w
            JOIN apk_tableitem i ON i._ID=w._ItemID JOIN apk_tablelevel l ON l._level=i._Level
            WHERE w._ItemID=?
        """, (item["item_id"],))
        self.assertEqual((row["_Name"], row["realm"]), (item["name"], item["requires"]))
        self.assertEqual((row["_ItemID"], row["_Level"], row["_LimitID"]), (15409, 176, 175))
        self.assertEqual((int(row["_Start1"]), row["_Time"], row["_Damage"]),
                         (item["chance_pct"], item["base_activations_per_battle"], item["flat"]))
        self.assertEqual(row["_Effect1"], f"29,{item['attack_pct']},1")
        self.assertIn(f"{item['chance_pct']}%几率", row["_Desc"])
        self.assertIn(f"自身攻击{item['attack_pct']}%加上{item['flat']}点{item['element']}属性伤害", row["_Desc"])
        self.assertIn(f"每场战斗仅可发动{item['base_activations_per_battle']}次", row["_Desc"])

    def test_five_runes_preserve_elements_and_base_values(self):
        image = self.by_order[5]
        item, = image["records"]
        types = image["apk_check"]["qiwen_types_in_display_order"]
        words = [self.db.execute("SELECT DISTINCT _Word FROM apk_tableqiwen WHERE _Type=?", (t,)).fetchone()[0]
                 for t in types]
        self.assertEqual(words, ["发动次数提高", "金伤害提高百分比", "无视金抗", "无视木抗", "发动概率提高"])
        self.assertEqual(item["runes"], {
            "extra_triggers": 3, "element_bonus_pct": 30, "ignore_metal_resistance": 48596,
            "ignore_wood_resistance": 21967, "chance_bonus_pct": 1,
        })
        self.assertEqual((item["refinement_level"], item["refinement_bonus_pct"]), (0, 0))
        self.assertEqual((item["chance_pct"], item["base_activations_per_battle"]), (8, 2))


if __name__ == "__main__":
    unittest.main()
