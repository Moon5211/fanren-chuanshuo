"""天命坛攻略原图与 Android 1.1.6 静态数据的专项复核。"""
from pathlib import Path
import hashlib
import json
import sqlite3
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUIDE = "661152058694436739"


def read(file):
    return json.loads((ROOT / file).read_text(encoding="utf-8"))


def pairs(text):
    return dict(tuple(map(int, part.split(","))) for part in text.strip(";").split(";"))


class DestinyImagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.images = read("research/evidence7_destiny.json")
        cls.by_id = {e["ordinal"]: e for e in cls.images}

    def one(self, sql, *args):
        result = self.db.execute(sql, args).fetchall()
        self.assertEqual(len(result), 1, (sql, args))
        return result[0]

    def rows(self, n):
        return self.by_id[n]["records"]

    def test_sources_and_identity(self):
        required = set(read("research/round5_extra_battle_pk.json")[0]) - {"guide_hypotheses"}
        self.assertEqual([e["ordinal"] for e in self.images], list(range(1, 16)))
        self.assertEqual(len({e["sha256"] for e in self.images}), 15)
        post = self.one("SELECT author,url,edited FROM guides WHERE id=?", GUIDE)
        for n, e in self.by_id.items():
            with self.subTest(ordinal=n):
                self.assertFalse(required - e.keys())
                self.assertEqual(e["guide_id"], GUIDE)
                self.assertEqual((e["author"], e["source_post"], e["post_edited_unix"]), tuple(post))
                sql = ("SELECT ga.file,ga.source_url,a.sha256 FROM guide_assets ga "
                       "JOIN assets a ON ga.file=a.file WHERE ga.guide_id=? AND ga.ordinal=?")
                self.assertEqual(tuple(self.one(sql, GUIDE, n)), (e["file"], e["image_url"], e["sha256"]))
                self.assertEqual(hashlib.sha256((ROOT / e["file"]).read_bytes()).hexdigest(), e["sha256"])
                self.assertTrue(e["records"] and all(isinstance(r, dict) and r for r in e["records"]))
                self.assertEqual(e["review"], "部分字段已核对" if e["unresolved_regions"] else "完整结构化")
                self.assertIsNone(e["version"])

    def test_liquid_and_trial(self):
        e = self.by_id[1]
        offer, = self.rows(1)
        unlock = e["apk_unlock"]
        sql = "SELECT _Name,_Need,_Get,_Item FROM apk_tablexuantiantreasure WHERE _ID=?"
        self.assertEqual(tuple(self.one(sql, unlock["treasure_id"])),
                         ("天命坛", unlock["trial"], unlock["liquid"], unlock["item_id"]))
        trial = self.one("SELECT * FROM apk_tablexuantantrial WHERE _ID=?", unlock["trial"])
        self.assertEqual((trial["_Type"], int(trial["_Number"])), (3, 131))
        level = self.one("SELECT _name FROM apk_tablelevel WHERE _level=?", int(trial["_Number"]))[0]
        self.assertEqual(level, unlock["realm"])
        self.assertIn(level, trial["_Word"])
        self.assertEqual(self.one("SELECT _Word FROM apk_tablexuantantrial WHERE _ID=111")[0], unlock["trial_111"])
        liquid = unlock["liquid_id"]
        self.assertEqual(self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", liquid)[0], "玄天灵液")
        rewards = [pairs(r[0])[liquid] for r in self.db.execute(
            "SELECT _Reward FROM apk_tablexuantantrial WHERE _ID BETWEEN 1 AND 112")]
        self.assertEqual(rewards, [1] * 112)
        self.assertEqual(sum(rewards), e["derived"]["trial_reward_if_claiming_1_to_112_once"])
        self.assertEqual(offer["merit_cost"], offer["liquid"] * offer["derived_merit_per_drop"])
        need = unlock["liquid"]
        count = (need + offer["liquid"] - 1) // offer["liquid"]
        self.assertEqual((count, count * offer["merit_cost"], count * offer["liquid"] - need), (3, 1500, 15))
        self.assertEqual([e["derived"][k] for k in ("offers", "total_merit", "surplus_liquid")], [3, 1500, 15])

    def test_stone_stock_vs_use(self):
        e = self.by_id[2]
        shop = e["apk_shop"]
        sql = "SELECT _name,_mapid,_type,_needlevel,_needreputation,_clientlevel FROM apk_tablethreeworldshop WHERE _index=?"
        self.assertEqual(tuple(self.one(sql, shop["index"])),
                         (e["shop"], shop["map_id"], shop["type"], shop["need_level"],
                          shop["need_reputation"], shop["client_level"]))
        self.assertEqual(self.one("SELECT _name FROM apk_tablelevel WHERE _level=?", shop["need_level"])[0],
                         shop["level_name"])
        for row in self.rows(2):
            self.assertEqual(self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", row["item_id"])[0], row["item"])
        stone = self.rows(2)[0]
        desc = self.one("SELECT _Desc FROM apk_tableitem WHERE _ID=1992")[0]
        self.assertIn("未激活天命坛时无法使用", desc)
        self.assertTrue(stone["requires_active_altar"])
        self.assertIn(f"最多使用{stone['max_uses']}个", desc)
        self.assertIn(f"增加天命坛{stone['luck_per_use']}点", desc)
        self.assertEqual([stone[k] for k in ("unit_price", "stock", "selected", "selector_max")], [100, 3, 3, 3])
        self.assertEqual(stone["selected"] * stone["unit_price"], stone["total_price"])
        self.assertEqual(stone["max_uses"] * stone["luck_per_use"], stone["derived_luck_for_three"])
        self.assertIsNone(stone["permanent_purchase_limit"])

    def test_altar_growth_scenarios(self):
        levels = {r["_Level"]: r for r in self.db.execute("SELECT * FROM apk_tabletianmingtan")}
        self.assertEqual(set(levels), set(range(1, 19)))
        first, second, third = (self.by_id[i] for i in (3, 12, 13))
        for e in (first, second, third):
            level = levels[e["altar_stars"]]
            self.assertEqual((e["growth_target"], e["luck_per_100_years"]), (level["_Exp"], level["_Qiyun"]))
            self.assertEqual(e["alternative_costs"], {"气运之力": 100, "火髓": 50})
            self.assertEqual(e["derived"]["growth_gap"], level["_Exp"] - e["growth"])
            self.assertEqual(e["derived"]["luck_draws_without_income"], e["luck"] // 100)
        self.assertEqual((third["altar_stars"], third["destiny_stars"]), (6, 9))
        costs = [levels[i]["_Exp"] for i in range(1, 6)]
        self.assertEqual(costs, first["apk_comparison"]["levels_1_to_5_exp"])
        self.assertEqual(sum(costs), 12636)
        claims = first["guide_claims"]
        scenario = first["scenario"]
        draws, rest = divmod(claims["estimated_start_luck"] - first["luck"], 100)
        self.assertEqual((draws, rest), (127, 0))
        expected = draws * claims["growth_per_luck_draw"] - sum(costs)
        self.assertEqual(expected, scenario["expected_growth"])
        self.assertEqual(first["growth"] - expected, scenario["observed_minus_expected"])
        self.assertEqual(divmod(sum(costs) + first["growth"], 100), (128, 0))
        comparison = second["comparison"]
        self.assertEqual(second["growth"] - first["growth"], comparison["growth_delta"])
        self.assertEqual(second["luck"] - first["luck"], comparison["luck_delta"])
        self.assertEqual(comparison["growth_delta"] + comparison["luck_delta"], 20)

    def test_probabilities_and_clipping(self):
        rows = list(self.db.execute("SELECT * FROM apk_tabletianmingtan ORDER BY _Level"))
        for r in rows:
            self.assertEqual(sum(r[k] for k in ("_Fan", "_Huang", "_Xuan", "_Di", "_Tian", "_Shen")), 100)
        self.assertEqual(next((r["_Level"], r["_Shen"]) for r in rows if r["_Shen"]), (8, 30))
        fields = {"地": "_Di", "天": "_Tian", "神": "_Shen"}
        for n in (4, 5):
            e = self.by_id[n]
            self.assertEqual(e["altar_stars"], 6)
            for key, val in e["grade_totals_pct"].items():
                self.assertEqual(val, rows[5][fields[key]])
            self.assertEqual([r["clipped"] for r in e["records"]], [False]*7 + [True])
        self.assertEqual(self.rows(4)[-1]["bonuses_pct"], {"生命": 3})
        self.assertEqual(self.rows(5)[-1]["bonuses_pct"], {"防御": 3})
        divine = self.by_id[14]
        self.assertIsNone(divine["altar_stars"])
        self.assertEqual([r["_Level"] for r in rows if r["_Shen"] == divine["grade_totals_pct"]["神"]],
                         divine["apk_matching_levels"])
        self.assertEqual(divine["apk_matching_levels"], [9])
        self.assertEqual([r["name"] for r in self.rows(14) if r["red_box"]], ["鸿蒙道胎", "太上道胎"])

    def test_effects_and_samples(self):
        attributes = {1: "修炼速度", 2: "攻击", 3: "防御", 4: "生命"}
        configs = {r["_ID"]: r for r in self.db.execute("SELECT * FROM apk_tableqiyun WHERE _Level>=4")}
        seen = set()
        for n in (4, 5, 14):
            for row in self.rows(n):
                cfg = configs[row["apk_qiyun_id"]]
                self.assertEqual(cfg["_Name"], row["name"])
                self.assertEqual(cfg["_Level"], {"地": 4, "天": 5, "神": 6}[row["grade"]])
                self.assertEqual(row["grade_total_pct"], self.by_id[n]["grade_totals_pct"][row["grade"]])
                actual = {attributes[i]: v/10 for i, v in pairs(cfg["_Effect"]).items()}
                if row["clipped"]:
                    self.assertLess(row["bonuses_pct"].items(), actual.items())
                else:
                    self.assertEqual(row["bonuses_pct"], actual)
                    seen.add(cfg["_ID"])
        self.assertEqual(seen, set(range(25, 43)))
        for n in (3, 6, 7, 8, 9, 10, 11, 12, 13, 15):
            for row in self.rows(n):
                if row["kind"] == "主":
                    cfg = configs[row["apk_qiyun_id"]]
                    self.assertEqual(cfg["_Name"], row["name"])
                    key = next(k for k, v in attributes.items() if v == row["stat"])
                    self.assertEqual(pairs(cfg["_Effect"])[key], 10*row["percent"])
        self.assertEqual(self.rows(6)[:2], self.rows(7)[:2])
        self.assertEqual(self.rows(7), self.rows(8))
        self.assertEqual(self.rows(10)[:7], self.rows(3))
        self.assertEqual(self.rows(10)[7:], [dict(r, role="可选天命") for r in self.rows(9)])
        before, after = self.rows(9), self.rows(12)
        self.assertEqual([b["points"]-a["points"] for a, b in zip(before, after)], [2, 47, 0, 0, 0, 0, 0])
        self.assertIsNone(self.by_id[8]["confirmation"]["amount"])
        self.assertEqual(self.by_id[11]["confirmation"]["consumes"], "新天命")

    def test_distinct_older_evidence(self):
        old = {e["ordinal"]: e for e in read("research/round5_extra_maps.json")
               if e["guide_id"] == "676554726136876456"}
        for n in (1, 14):
            ref = self.by_id[n]["cross_check"]
            other = old[ref["ordinal"]]
            self.assertEqual(other["guide_id"], ref["guide_id"])
            self.assertNotEqual(other["sha256"], self.by_id[n]["sha256"])
        self.assertEqual(old[9]["records"][0]["trial_stage"], self.by_id[1]["apk_unlock"]["trial"])
        self.assertEqual(old[9]["records"][0]["cost"], self.by_id[1]["apk_unlock"]["liquid"])
        self.assertEqual({r["name"]: r["bonuses_pct"] for r in old[10]["records"]},
                         {r["name"]: r["bonuses_pct"] for r in self.rows(14)})


if __name__ == "__main__":
    unittest.main()
