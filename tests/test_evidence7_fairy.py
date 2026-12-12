"""仙界攻略附图与 Android APK 1.1.6 静态配置的独立核对。"""
import hashlib
import json
from pathlib import Path
import sqlite3
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUIDE = "406784100133766389"


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def pairs(raw):
    return dict(tuple(map(int, field.split(","))) for field in raw.strip(";").split(";"))


class FairyEvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.data = read("research/evidence7_fairy.json")
        cls.images = {e["ordinal"]: e for e in cls.data}

    def one(self, sql, *args):
        result = self.db.execute(sql, args).fetchall()
        self.assertEqual(len(result), 1, (sql, args))
        return result[0]

    def rows(self, n):
        return self.images[n]["records"]

    def test_sources(self):
        self.assertEqual(len(self.data), 24)
        self.assertEqual(set(self.images), set(range(1, 26)) - {17})
        required = set(read("research/round5_extra_battle_pk.json")[0]) - {"guide_hypotheses"}
        guide = self.one("SELECT author,url,edited FROM guides WHERE id=?", GUIDE)
        for n, e in self.images.items():
            with self.subTest(image=n):
                self.assertFalse(required - e.keys())
                self.assertEqual(e["guide_id"], GUIDE)
                self.assertEqual((e["author"], e["source_post"], e["post_edited_unix"]), tuple(guide))
                asset = self.one("SELECT file,source_url FROM guide_assets WHERE guide_id=? AND ordinal=?", GUIDE, n)
                self.assertEqual((e["file"], e["image_url"]), tuple(asset))
                self.assertEqual(hashlib.sha256((ROOT / e["file"]).read_bytes()).hexdigest(), e["sha256"])
                self.assertTrue(e["records"] and all(isinstance(r, dict) and r for r in e["records"]))
                self.assertEqual(e["review"], "部分字段已核对" if e["unresolved_regions"] else "完整结构化")

    def test_shop(self):
        e = self.images[8]
        self.assertEqual(e["restock_hours"], [0, 12])
        for s in e["apk_shops"] + self.images[9]["apk_shops"]:
            self.assertIn(s["table"], ("apk_tablethreeworldshop", "apk_tablenineheavenshop"))
            row = self.one("SELECT * FROM " + s["table"] + " WHERE _index=?", s["_index"])
            self.assertEqual(dict(row), {k: s[k] for k in row.keys()})
            self.assertEqual(self.one("SELECT _name FROM apk_tablelevel WHERE _level=?", s["_needlevel"])[0],
                             s["level_name"])
        self.assertEqual([s["_needlevel"] for s in e["apk_shops"]], [51]*3)
        cards = self.rows(8)
        self.assertEqual(len({(r["panel"], r["row"], r["column"]) for r in cards}), 35)
        self.assertEqual({r["item"] for r in cards if r["price"] is None},
                         {"天青酿酒方", "仙酒原浆"})
        self.assertEqual([r["price"] for r in cards[-3:]], [10, 30, 30])
        for r in cards:
            self.assertIsNone(r["purchase_limit"])
            self.assertEqual(self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", r["apk_item_id"])[0], r["item"])
            if "fragments_per_pack" in r:
                self.assertEqual(r["fragments_per_pack"], r["price"])
        self.assertEqual([(r["currency"], r["price"], r["stock"]) for r in cards if r["item"] == "悟道茶"],
                         [("功德", 100, 8), ("上品灵石", 10, 10)])
        self.assertEqual([(r["item"], r["price"]) for r in cards if not r["stock"]], [("洞玄灵宝妙诀.卷一", 1000)])
        locations = {r["item"]: r for r in self.rows(9)}
        self.assertEqual(len(locations), 14)
        self.assertEqual({r["item"] for r in cards if r["shop"] == "玉隆天奇珍会"} & locations.keys(),
                         {"妖髓丹", "化妖丹", "化灵丹", "天妖髓（地品）"})
        stone = locations["天命石"]
        desc = self.one("SELECT _Desc FROM apk_tableitem WHERE _ID=?", stone["apk_item_id"])[0]
        self.assertIn(f"最多使用{stone['apk_max_uses']}个", desc)
        self.assertIn(str(stone["apk_luck_per_use"]), desc)

    def test_locations(self):
        regions = dict(self.db.execute("SELECT _ID,_Name FROM apk_tablemap"))
        suffix = dict(zip("金木水火土", ("gold", "wood", "water", "fire", "earth")))
        self.assertEqual(len({(r["row"], r["element"]) for r in self.rows(2)}), 345)
        for r in self.rows(2):
            address = r["location"]
            code = 10 * "子丑寅卯辰巳午未申酉戌亥".index(address[-2]) + "甲乙丙丁戊己庚辛壬癸".index(address[-3]) + 1
            sql = "SELECT _Level,_Place FROM apk_tablethreeworldtourspirtfield" + suffix[r["element"]]
            grade, place = self.one(sql + " WHERE _ID=?", r["row"])
            self.assertEqual((grade, place), (r["grade"], r["apk_place"]))
            self.assertEqual(regions[int(place.split(",")[0])], address[:-3])
            self.assertEqual(int(place.split(",")[1].rstrip(";")), code)
        gold = self.one("SELECT _Reward1 FROM apk_tablethreeworldtourspirtfieldgoldout WHERE _ID=1")
        core = self.rows(10)[0]
        self.assertEqual(pairs(gold[0])[933] * (100 + sum(core["bonuses_pct"])), core["yield_per_100_years"] * 100)

    def test_ruins_and_holy_places(self):
        ruins = [r for r in self.rows(11) if r.get("type") == "遗址"]
        self.assertEqual(len(ruins), 9)
        for r in sum((self.rows(n) for n in (12, 13, 14)), []):
            i = r["apk_ruin_id"]
            sql = "SELECT _Name,_Place,_Cost FROM apk_tablefairygangruins WHERE _ID=?"
            self.assertEqual(tuple(self.one(sql, i)), (r["name"], r["apk_place"], r["cost_stones"]))
            self.assertEqual((ruins[i-1]["position"], ruins[i-1]["ruin"]+"秘境"), (r["apk_location"], r["name"]))
        holy = {r["stars"]: r for r in self.rows(11) if r.get("type") == "悟道圣地"}
        for level, kind, cap in self.db.execute("SELECT _Level,_Type,_Max FROM apk_tablethreeworldtourholyplace"):
            self.assertEqual(cap, holy[level]["points"] * (3 if kind == 4 else 1))
        self.assertEqual(self.rows(15)[0]["maximum"], holy[1]["points"])
        tiger = next(r for r in self.rows(11) if r.get("position") == "白虎天南域己申域")
        self.assertEqual(tiger["points"], 300)
        self.assertIn("暴击800", self.one("SELECT _Desc FROM apk_tableitem WHERE _ID=?", tiger["apk_candidate_item_id"])[0])

    def test_challenges_and_merit(self):
        bosses = self.rows(1)
        maps = [r for r in bosses if "apk_map_id" in r]
        self.assertEqual([r["stars"] for r in maps], list(range(2, 10)))
        for r in maps:
            name, steps, cost = self.one("SELECT _Name,_Step,_Cost FROM apk_tablemap WHERE _ID=?", r["apk_map_id"])
            self.assertEqual((name, steps, cost), (r["target"], r["apk_steps"], r["apk_step_cost"]))
            self.assertEqual(steps * cost, r["derived_round_cost"])
        self.assertEqual([r["grade"] for r in bosses if "grade" in r], list(range(2, 19)))
        self.assertEqual([r["merit"] for r in bosses if "merit" in r], list(range(6, 16)))
        for r in bosses:
            if "merit" in r:
                sql = "SELECT count(*) FROM apk_tablethreeworldgongcaodian WHERE _Title=? AND _Merit=?"
                self.assertEqual(self.one(sql, r["apk_candidate_title"], r["merit"])[0], r["apk_same_merit_count"])
                self.assertGreater(r["apk_same_merit_count"], 1)
        self.assertEqual([(r["attack"], r["spell_damage"]) for r in bosses if r["spell_damage"]],
                         [(410000, 120000), (None, 400000)])
        e = self.images[6]
        level = self.one("SELECT * FROM apk_tablethreeworldlucklevel WHERE _Level=?", e["luck_level"])
        self.assertEqual(e["luck_target"], level["_Luck"])
        for r in self.rows(6):
            if "role" in r:
                self.assertEqual(level[r["apk_column"]], r["extra_merit_per_100_years"])
            else:
                sql = "SELECT _Title,_Luck FROM apk_tablethreeworldlucktask WHERE _ID=? AND _Job=3 AND _Level=1"
                self.assertEqual(tuple(self.one(sql, r["apk_task_id"])), (r["task"], r["luck_reward"]))
        ape = self.rows(16)[-1]
        self.assertEqual(round(ape["hp"] * 100 / ape["max_hp"]), ape["percent"])
        self.assertEqual(sum((r["end"]-r["start"]+1)*r["cost"] for r in self.rows(3)), 110693600)

    def test_tower(self):
        rewards = {i: pairs(v) for i, v in self.db.execute("SELECT _ID,_Reward FROM apk_tablegangxiandaota")}
        mats = self.rows(18)[:11]
        for r in mats:
            name = self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", r["apk_item_id"])[0]
            self.assertEqual(r["apk_material"], name)
            self.assertEqual(r["material"] != name, r["floor"] == 8)
        for i in range(1, 200):
            loot = rewards[i]
            self.assertEqual(loot[34], 5000 * (1 + (i-1)//50))
            self.assertEqual(loot[mats[(i-1)%11]["apk_item_id"]], 50 + 25 * ((i-1)//11))
            if i % 10 == 5:
                self.assertEqual(loot[669], 10)
            if i % 20 == 0:
                self.assertEqual(loot[212], 50 + 50*(i//20))
            if i >= 30 and i % 20 == 10:
                self.assertEqual(loot[790 + i//20], 1)
        self.assertEqual(rewards[10][801], 1)
        self.assertEqual(rewards[200], {self.rows(18)[-1]["apk_item_id"]: 1})
        self.assertIn("200点", self.one("SELECT _Desc FROM apk_tableitem WHERE _ID=2989")[0])

    def test_crafting(self):
        for r in self.rows(21):
            recipe = self.one("SELECT * FROM apk_tablefuzhuan WHERE _ID=?", r["apk_id"])
            self.assertEqual((recipe["_name"], recipe["_Mo"]), (r["name"], r["ink"]))
            if "seconds" in r:
                self.assertEqual(recipe["_Time"]*60, r["seconds"])
                self.assertEqual([recipe[f"_needitemid{i}"] for i in (1, 2, 3)], r["apk_material_ids"])
                self.assertEqual([recipe[f"_needitemnum{i}"] for i in (1, 2, 3)], r["needed"])
        for r in self.rows(22)[:5]:
            level = self.one("SELECT _Level FROM apk_tableformation WHERE _Name=?", r["name"])[0]
            self.assertEqual(500 + 100 * level, r["contribution"])
        stone, attack = self.rows(23)
        for level in stone["locked_until_levels"]:
            self.assertEqual(self.one("SELECT _Yaotong FROM apk_tableshimuformation WHERE _ID=?", level)[0],
                             3 + stone["locked_until_levels"].index(level))
        cost = self.one("SELECT _Cost FROM apk_tablexiulianformation WHERE _Name=?", attack["name"])[0]
        self.assertEqual(int(cost), attack["cost"])
        self.assertEqual(attack["energy"] - attack["cost"], 48498880)
        weights = pairs(self.one("SELECT _Chance FROM apk_tablexutianding WHERE _ID=1")[0])
        self.assertEqual(sum(weights.values()), 1000)
        self.assertEqual({r["apk_key"]: r["percent"]*10 for r in self.rows(24)}, weights)


if __name__ == "__main__":
    unittest.main()
