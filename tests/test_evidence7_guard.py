"""独立从原帖、原图哈希和只读旧包核对战斗条件，不把攻略估计计为战报。"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3
import unittest


ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / "research" / name).read_text(encoding="utf-8"))


class GuardEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.images = read("evidence7_guard.json")
        cls.rows = {i["ordinal"]: i for i in cls.images}

    def one(self, sql, *params):
        row, = self.db.execute(sql, params)
        return row

    def test_source_and_scope(self):
        self.assertEqual([r["ordinal"] for r in self.images], [7, 9, 10, 14])
        self.assertEqual(len({r["sha256"] for r in self.images}), 4)
        for r in self.images:
            db_row = self.one("""
                SELECT ga.file,ga.source_url,a.sha256,a.width,a.height,g.url,g.author,g.edited
                FROM guide_assets ga JOIN assets a USING(file) JOIN guides g ON g.id=ga.guide_id
                WHERE ga.guide_id=? AND ga.ordinal=?
            """, r["guide_id"], r["ordinal"])
            self.assertEqual(tuple(db_row), (r["file"], r["image_url"], r["sha256"], *r["image_size_px"],
                                             r["source_post"], r["author"], r["post_edited_unix"]))
            self.assertEqual(hashlib.sha256((ROOT / r["file"]).read_bytes()).hexdigest(), r["sha256"])
            self.assertIsNone(r["version"])
            self.assertEqual(r["apk_check"]["version"], "Android 1.1.6")
            self.assertTrue(all(r[k] for k in ("image_review", "scope", "units", "unverified_mechanics")))
            self.assertEqual(r["review"], "部分核对" if r["ordinal"] == 7 else "完整结构化")
            self.assertEqual(bool(r["unresolved_regions"]), r["ordinal"] == 7)

    def test_spell_table_columns_and_caps(self):
        rows = self.rows[7]["records"]
        self.assertEqual([r["name"] for r in rows], "天雷剑 焚天斩 血狱诀 天外炎 闪雷破 水龙剑 森罗诀 穿云诀".split())
        self.assertEqual([r["row_center_y_px"] for r in rows], [128, 158, 187, 217, 247, 277, 306, 335])
        for r in rows:
            a = r["apk"]
            s = self.one("SELECT * FROM apk_tablespells WHERE _Name=?", r["name"])
            self.assertEqual((s["_ID"], s["_Grade"], s["_Level1"]), (a["spell_id"], a["grade"], r["flat"]))
            self.assertEqual(s["_Word"].format(r["flat"]),
                             f"战斗中有{r['chance_pct']}%几率发动{r['name']}对敌人造成自身攻击{r['attack_pct']}%"
                             f"加上{r['flat']}点{a['element']}属性伤害。每场战斗仅能触发{a['base_activations_per_battle']}次。")
        counts = Counter()
        for grade, word in self.db.execute("SELECT _Grade,_Word FROM apk_tablespells WHERE _ID BETWEEN 1 AND 96"):
            n = 1 if grade <= 3 else 2
            self.assertIn(f"仅能触发{n}次", word)
            counts[n] += 1
        self.assertEqual(counts, {1: 48, 2: 48})

    def test_realm_gate_does_not_count_as_kill(self):
        rows = self.rows[9]["records"]
        self.assertEqual([r["cleared_label"] for r in rows], [True, None, None, None])
        for r in rows:
            actual = self.one("""SELECT d._ID,d._Level,l._name FROM apk_tabledemonworld d
                                 JOIN apk_tablelevel l ON d._Level=l._level WHERE d._Name1=?""", r["name"])
            self.assertEqual(tuple(actual), (r["apk"]["demonworld_id"], r["apk"]["level_id"], r["requires"]))

    def test_guide_estimates_do_not_mix_guard_merit_and_gate(self):
        page = self.rows[9]
        guard, merit, gate = page["guide_hypotheses"]
        paragraphs = dict(self.db.execute("SELECT paragraph_index,text FROM paragraphs WHERE guide_id=?",
                                          (page["guide_id"],)))
        self.assertIn("20.5万防", paragraphs[57])
        self.assertIn("六品防御符", paragraphs[59])
        self.assertIn(merit["author_composite_raw"], paragraphs[64])
        self.assertIn("16万防，9.2万攻", paragraphs[67])
        self.assertEqual((gate["target"], gate["defense"], gate["attack"]), ("妖界之门", 160000, 92000))
        c = guard["comparison"]
        self.assertEqual(tuple(self.one("SELECT _Name,_BossName FROM apk_tablemap WHERE _ID=?", c["map_id"])),
                         (guard["target"], c["terminal_npc"]))
        npc = self.one("SELECT _name FROM apk_tablenpc WHERE _npcid=?", c["terminal_npc_id"])
        self.assertEqual(npc[0], c["terminal_npc"])
        buff = self.one("SELECT _MinDefence FROM apk_tableitem WHERE _ID=?", c["buff_item_id"])[0]
        attack = self.one("SELECT value FROM map_thresholds WHERE map='始皇天' AND direction='北'")[0]
        self.assertEqual((buff, attack), (c["buff_defense"], c["reference_attack"]))
        self.assertEqual((guard["base_defense"] + buff, attack - c["conditional_defense"]),
                         (c["conditional_defense"], c["remaining_difference"]))
        c = merit["comparison"]
        task = self.one("SELECT * FROM apk_tablethreeworldgongcaodian WHERE _TaskID=?", c["task_id"])
        self.assertEqual((task["_Title"], task["_Merit"]), (c["task_name"], 7))
        self.assertEqual(set(task["_Npcs"].strip(";").split(";")), {str(c["npc_id"])})
        self.assertEqual(self.one("SELECT _name FROM apk_tablenpc WHERE _npcid=?", c["npc_id"])[0], c["npc_name"])
        chart = next(i for i in read("round4_images.json") if i["source_image"] == 5)
        source = next(i for i in chart["records"] if i["target"] == "荣华7功德")
        self.assertEqual((source["attack"], source["hp"]), (c["reference_attack"], c["reference_life"]))
        self.assertEqual(c["assumed_actions"] * c["conditional_mean_damage_required"], source["hp"])

    def test_displayed_pet_exp_and_talent_are_separate(self):
        image = self.rows[10]
        r, = image["records"]
        a = image["apk_check"]
        self.assertEqual(self.one("SELECT _Name FROM apk_tablepetrace WHERE _ID=?", a["race_id"])[0], r["name"])
        self.assertEqual(self.one("SELECT _Number FROM apk_tablepethome WHERE _ID=?", r["home_level"])[0],
                         r["capacity"])
        talent = self.one("SELECT _Name,_Effect FROM apk_tablepettalent WHERE _ID=?", a["talent_id"])
        self.assertEqual(tuple(talent), (r["talent"], a["talent_attack"]))
        self.assertEqual(r["attack"][1] - r["defense"][1], a["cap_difference"])
        self.assertEqual(r["attack"][1] - r["critical"][1], talent[1])
        self.assertEqual(r["attack"][0] - talent[1], a["attack_without_talent_if_included"])
        base = self.one("SELECT * FROM apk_tablepetqualty WHERE _Qualifications=?", r["qualification_stars"])
        self.assertEqual(len({(base[f"_{k}1"], base[f"_{k}2"]) for k in ("Att", "Def", "Cri")}), 1)
        levels = list(self.db.execute("SELECT _Name,_Exp2 FROM apk_tablepetlevel WHERE _level IN (?,?) ORDER BY _level",
                                      (r["level"], r["level"] + 1)))
        self.assertEqual(levels[0][0], r["realm"])
        self.assertEqual([int(x[1]) for x in levels], a["exp_thresholds"])
        self.assertEqual(int(levels[1][1]) - int(levels[0][1]), r["exp_required"])
        self.assertEqual((r["exp_required"], r["exp_required"] - r["exp"]), (a["level_cost"], a["exp_remaining"]))

    def test_healing_stays_constant_and_background_is_not_damage(self):
        image = self.rows[14]
        r, = image["records"]
        a, nxt = image["apk_check"], r["next_rank_preview"]
        spell = self.one("""SELECT s.* FROM apk_tableancientspell a JOIN apk_tablespells s ON a._Mi=s._ID
                            WHERE a._ID=? AND a._Name=?""", a["ancient_spell_id"], r["name"])
        self.assertEqual((spell["_ID"], spell["_cost2"]), (r["spell_id"], a["next_cost_raw"]))
        self.assertEqual(self.one("SELECT _name FROM apk_tablelevel WHERE _level=?",
                                  int(spell["_cost2"].split(";")[0]))[0], nxt["requires"])
        for v in (r, nxt):
            self.assertEqual(spell[f"_Level{v['rank']}"], v["flat"])
            self.assertEqual(spell["_Word"].format(v["flat"]),
                             f"战斗中有{v['chance_pct']}%几率发动{r['effect_name']}对敌人造成自身攻击{v['attack_pct']}%"
                             f"加上{v['flat']}点{v['element']}属性伤害。并恢复自身{v['heal_self']}点生命。"
                             f"每场战斗仅能触发{v['base_activations_per_battle']}次。")
        self.assertEqual((nxt["flat"]-r["flat"], nxt["heal_self"]-r["heal_self"]),
                         (a["next_flat_gain"], a["next_heal_gain"]))
        details = list(self.db.execute("SELECT _Up,_Cost FROM apk_tableancientspellupgrade WHERE _XianID=?",
                                       (a["ancient_spell_id"],)))
        self.assertEqual(len(details), a["upgrade_rows"])
        totals, costs = Counter(), Counter()
        for up, cost in details:
            key, value = map(int, up.rstrip(";").split(","))
            totals[key] += value
            for pair in cost.rstrip(";").split(";"):
                item, amount = map(int, pair.split(","))
                costs[item] += amount
        self.assertEqual(sorted(totals.values()), sorted(r["background_totals"].values()))
        names = dict(self.db.execute("SELECT _ID,_Name FROM apk_tableitem WHERE _ID IN (34,12337)"))
        self.assertEqual({names[k]: v for k, v in costs.items()}, a["all_node_cost_if_each_once"])


if __name__ == "__main__":
    unittest.main()
