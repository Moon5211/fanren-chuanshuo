"""Static public evidence. Purposely no live account or combat simulations."""
import hashlib
import json
import sqlite3
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class SpellStudyEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = read_json("research/evidence7_study.json")
        cls.by_order = {im["ordinal"]: im for im in cls.images}
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)

    def test_public_provenance_and_review_scope(self):
        self.assertEqual(len(self.images), 3)
        self.assertEqual(set(self.by_order), {21, 22, 3})
        self.assertEqual(len({im["sha256"] for im in self.images}), 3)
        for im in self.images:
            with self.subTest(ordinal=im["ordinal"]):
                guide = read_json(f"guides/{im['guide_id']}.json")
                source = guide["images"][im["ordinal"] - 1]
                link, = self.db.execute("""
                    SELECT a.sha256, g.file, g.source_url FROM guide_assets g
                    JOIN assets a USING(file) WHERE g.guide_id=? AND g.ordinal=?
                """, (im["guide_id"], im["ordinal"]))
                self.assertEqual(tuple(link), (im["sha256"], im["file"], im["image_url"]))
                self.assertEqual((source["file"], source["url"]), (im["file"], im["image_url"]))
                self.assertEqual((im["author"], im["source_post"], im["post_edited_unix"]),
                                 (guide["author"], guide["url"], guide["edited"]))
                self.assertEqual(hashlib.sha256((ROOT / im["file"]).read_bytes()).hexdigest(), im["sha256"])
                self.assertIsNone(im["version"])
                self.assertEqual(im["apk_check"]["version"], "Android 1.1.6")
                self.assertTrue(all(im[k] for k in ("records", "units", "image_review", "scope")))
                full = im["ordinal"] != 21
                self.assertEqual(im["review"] == "完整结构化", full)
                self.assertEqual(bool(im["unresolved_regions"]), not full)

    def test_loadout_slots_have_different_conditions(self):
        image = self.by_order[21]
        active, spells, artifacts = image["records"]
        entry = active["active"]
        skill, = self.db.execute("SELECT _Name,_Level FROM apk_tablegongfa WHERE _ID=?", (entry["gongfa_id"],))
        self.assertEqual(tuple(skill), (entry["name"], entry["gold_stars"]))
        self.assertEqual(len(active["locked_until"]), 5)
        self.assertEqual(spells["locked_slots_left_to_right"], ["金丹1阶", "元婴1阶", "出窍1阶", "分神1阶", "合体1阶"])
        gates = [self.db.execute("SELECT _name FROM apk_tablelevel WHERE _level=?", (key,)).fetchone()[0]
                 for key in image["apk_check"]["spell_unlock_level_ids"]]
        self.assertEqual(gates, spells["locked_slots_left_to_right"])
        equipped = spells["first_slot"]
        detail, = self.by_order[22]["records"]
        for key in ("spell_id", "name", "rank", "gold_stars"):
            self.assertEqual(equipped[key], detail[key])
        self.assertEqual(equipped["icon_element"], detail["element"])
        slots = [v for row in artifacts["slot_rows"] for v in row]
        self.assertEqual((len(slots), slots.count("锁"), slots.count("珠状图标")), (12, 11, 1))
        self.assertNotIn("item_id", artifacts)

    def test_base_effects_grades_and_ranks(self):
        for ordinal, color in ((22, "gold_stars"), (3, "red_stars")):
            with self.subTest(ordinal=ordinal):
                spell, = self.by_order[ordinal]["records"]
                row, = self.db.execute("SELECT * FROM apk_tablespells WHERE _ID=?", (spell["spell_id"],))
                self.assertEqual((row["_Name"], row["_Grade"], row["_Type"]), (spell["name"], spell[color], 1))
                self.assertEqual((spell["displayed_affinity"], spell["element"]), ("特殊", "雷"))
                self.assertEqual(row["_Level" + str(spell["rank"])], spell["flat"])
                self.assertEqual(row["_Word"].format(spell["flat"]),
                                 f"战斗中有{spell['chance_pct']}%几率发动{spell['name']}对敌人造成"
                                 f"自身攻击{spell['attack_pct']}%加上{spell['flat']}点{spell['element']}属性伤害。"
                                 f"每场战斗仅能触发{spell['base_activations_per_battle']}次。")
                if spell.get("at_max_rank"):
                    self.assertEqual(row["_Max"], spell["rank"])

    def test_zero_study_and_first_preview_are_separate(self):
        im = self.by_order[22]
        spell, = im["records"]
        self.assertEqual((spell["spell_id"], spell["rank"], spell["study"]["rank"]), (21, 1, 0))
        self.assertEqual(spell["study"]["displayed_effect"], "无")
        next_study = spell["next_study_preview"]
        zero, first = self.db.execute(
            "SELECT _Level,_Damage,_Times,_Chance FROM apk_tablespellupgrade WHERE _Level IN (0,1) ORDER BY _Level"
        )
        self.assertEqual(tuple(zero), (0, 0, 0, 0))
        self.assertEqual(tuple(first), (next_study["rank"], next_study["damage_bonus_pct"],
                                        next_study["extra_triggers"], next_study["chance_bonus_pct"]))
        self.assertNotIn("next_rank_preview", spell)
        self.assertIsNone(spell["displayed_study_cost"])
        item, = self.db.execute("SELECT _Name FROM apk_tableitem WHERE _ID=?", (im["apk_check"]["study_material_id"],))
        self.assertEqual(item[0], spell["study_material"])

    def test_god_spell_is_not_a_study_increment(self):
        image = self.by_order[3]
        original, = image["records"]
        related, = [i for i in read_json("research/queue_evidence.json")
                    if i["guide_id"] == image["guide_id"] and i["ordinal"] == image["apk_check"]["related_image_ordinal"]]
        upgraded, = related["records"]
        mapping, = self.db.execute("SELECT _Xian,_Shen FROM apk_tablegodgangspell WHERE _ID=6")
        self.assertEqual(tuple(mapping), (original["spell_id"], upgraded["spell_id"]))
        self.assertNotEqual(original["spell_id"], upgraded["spell_id"])
        self.assertEqual(upgraded["spell_id"], image["apk_check"]["god_spell_id"])
        self.assertEqual((original["flat"], original["rank"]), (68223, 10))
        self.assertIsNone(original["study"])
        self.assertEqual(upgraded["study"]["rank"], 6)


if __name__ == "__main__":
    unittest.main()
