"""核对昆仑攻略本轮十张原图，避免依赖会随导出改变的 pending_images。"""
import hashlib
import json
import re
import sqlite3
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GUIDE = "696782784374506749"
ORDINALS = [1, 2, 3, 4, 5, 6, 7, 8, 11, 13]


class CultivateEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only=ON")
        cls.images = json.loads((ROOT / "research/evidence7_cultivate.json").read_text("utf-8"))
        cls.img = {x["ordinal"]: x for x in cls.images}

    def rows(self, num):
        return self.img[num]["records"]

    def get(self, table, key, column="_ID"):
        row = self.db.execute(f"SELECT * FROM apk_table{table} WHERE {column}=?", (key,)).fetchone()
        self.assertIsNotNone(row, (table, key))
        return row

    def test_original_images(self):
        self.assertEqual([x["ordinal"] for x in self.images], ORDINALS)
        self.assertEqual(sum(len(x["records"]) for x in self.images), 108)
        self.assertEqual(len({x["sha256"] for x in self.images}), 10)
        for img in self.images:
            self.assertEqual(img["guide_id"], GUIDE)
            src = self.db.execute("""
                SELECT g.file,a.sha256,g.source_url,p.author,p.url,p.edited
                FROM guide_assets g JOIN assets a USING(file) JOIN guides p ON p.id=g.guide_id
                WHERE g.guide_id=? AND g.ordinal=?""", (GUIDE, img["ordinal"])).fetchone()
            self.assertEqual(tuple(src), tuple(img[k] for k in (
                "file", "sha256", "image_url", "author", "source_post", "post_edited_unix")))
            self.assertEqual(hashlib.sha256((ROOT / src["file"]).read_bytes()).hexdigest(), img["sha256"])
            self.assertIn("version", img)
            for key in ("title", "units", "scope", "confidence", "image_review", "records"):
                self.assertTrue(img[key])
            self.assertTrue(all(isinstance(x, dict) and x for x in img["records"]))
            partial = img["ordinal"] in {1, 2, 3, 6, 13}
            self.assertEqual(bool(img["unresolved_regions"]), partial)
            self.assertEqual(img["review"], "部分字段已核对" if partial else "完整结构化")

    def test_inner_training(self):
        st = self.img[1]["state"]
        skills = self.rows(1)[:5]
        self.assertEqual([x["id"] for x in skills], list(range(29, 34)))
        for x in skills:
            raw = self.get("innertraining", x["id"])
            self.assertEqual((raw["_Name"], raw["_Level2"]), (x["name"], x["apk_level_id"]))
            self.assertEqual(int(raw[f"_Cost{x['layer'] + 1}"]), x["next_cost"])
        self.assertEqual(self.get("level", skills[-1]["apk_level_id"], "_level")["_name"],
                         skills[-1]["visible_requirement"])
        self.assertEqual(sum(x["next_cost"] for x in skills), st["next_cost_sum"])
        self.assertEqual(st["next_cost_sum"], 286039125)
        self.assertEqual(self.get("bodylevel", st["body_level_id"])["_Name"], st["body_level"])
        self.assertEqual(self.get("bodylevel", st["unlock_id"])["_Name"], st["unlock"])
        self.assertEqual(self.get("trainbodybook", st["book_id"])["_Name"], st["book"])

    def test_treasures_and_reserve(self):
        for num, table in [(2, "fairygangtreasure"), (4, "tianxuanbaoku")]:
            for x in self.rows(num):
                raw = self.get(table, x["apk_index"], "_Index")
                self.assertEqual((raw["_ItemID"], raw["_ItemNum"]), (x["item_id"], x["count"]))
                self.assertEqual(self.get("item", x["item_id"])["_Name"], x["name"])
                self.assertEqual(self.get("item", x["currency_id"])["_Name"], x["currency"])
                self.assertEqual(raw["_Need"], f"{x['currency_id']},{x['cost']};")
                self.assertEqual(raw["_MaxTimes"], int(x["counter"].split("/")[1]))
                self.assertEqual(max(0, x["cost"]-x["owned"]), x["shortfall"])
        budget = self.img[2]["budget"]
        duty = self.get("fairygangduty", 2, "_Level")
        self.assertEqual((duty["_Need1"], duty["_Need2"]), (budget["realm_id"], budget["reserve"]))
        available = budget["owned"] - duty["_Need2"]
        self.assertEqual(available, budget["available_after_reserve"])
        offers = {x["apk_index"]: x["cost"] for x in self.rows(2)}
        self.assertEqual(available-offers[budget["nine_furnace_index"]], budget["nine_furnace_left_after_reserve"])
        self.assertEqual(offers[budget["beast_manual_index"]]-available, budget["beast_manual_gap_after_reserve"])
        total = sum(x["cost"] for x in self.rows(4)[1:])
        self.assertEqual(self.img[4]["blueprints"], {"cost": total, "gap": total-self.rows(4)[0]["owned"]})

    def test_cave(self):
        for x in self.rows(3)[:4]:
            self.assertEqual(self.get("setformation", x["id"])["_Name"], x["name"])
            self.assertEqual(x["cap"]-x["current"], x["gap"])
        book = self.rows(3)[4]
        self.assertEqual(book["training_per_action"]-book["root_bonus"], book["before_bonus"])
        self.assertEqual(book["per_attempt"]-book["seeds"], book["shortfall"])
        for room in self.rows(3)[5:]:
            row = self.get("tuiyanroom", room["room_id"])
            self.assertEqual(row["_Name"], room["name"])
            if "cost" in room:
                self.assertEqual(row["_Cost1"], "".join(f"{i['item_id']},{i['amount']};" for i in room["cost"]))

    def test_cauldron(self):
        st = self.img[5]["state"]
        raw = self.get("xutianding", st["id"])
        self.assertEqual(self.get("item", st["liquid_id"])["_Name"], "玄天灵液")
        odds = self.rows(5)
        self.assertEqual([x["grade"] for x in odds], list("天地玄黄凡"))
        self.assertEqual(raw["_Chance"], "".join(f"{i['slot']},{i['apk_weight']};" for i in odds))
        self.assertEqual(sum(x["pct"] for x in odds), 100)
        self.assertEqual(sum(x["pct"] for x in odds[:2]), st["at_least_earth_pct"])
        for x in odds:
            self.assertEqual(x["pct"]*10, x["apk_weight"])
        mats = self.img[5]["materials"]
        self.assertEqual(raw["_Cost"], "".join(f"{x['item_id']},{x['need']};" for x in mats))
        for x in mats:
            self.assertEqual(self.get("item", x["item_id"])["_Name"], x["name"])
            self.assertEqual(x["owned"]//x["need"], x["crafts"])
        self.assertEqual(min(x["crafts"] for x in mats), st["material_limit"])
        self.assertEqual(min(st["remaining_per_century"], st["material_limit"]), st["available_now"])
        self.assertEqual((st["material_limit"], st["available_now"]), (16, 0))

    def test_sect_exploration(self):
        st = self.img[6]["state"]
        row = self.get("fairygangtreasure", st["token_id"], "_ItemID")
        self.assertEqual(row["_Need"], f"219,{st['token_contribution']};")
        self.assertEqual(row["_MaxTimes"], st["apk_max_times"])
        self.assertIn("宗门秘境", self.get("item", st["token_id"])["_Desc"])
        self.assertEqual([x["quantity"] for x in self.rows(6)], [2, 2, 1, 1] + [None]*6)
        for name, key in [("探索获得", "completed"), ("探索中", "exploring"), ("等待探索", "waiting")]:
            self.assertEqual(sum(x["status"] == name for x in self.rows(6)), st[key])

    def test_manuals(self):
        for x in self.rows(7):
            row = self.get("fairygangxt", x["xt_id"])
            self.assertEqual((row["_ItemID"], row["_Need"]), (x["item_id"], x["cost"]))
            book = self.get("item", x["item_id"])
            self.assertEqual(book["_Name"], x["apk_name"])
            self.assertEqual(book["_Name"] == x["name"], x["apk_match"] == "同名")
            self.assertEqual(int(re.search(r"基础效果为：(\d+)点", book["_Desc"])[1]), x["base"])
            self.assertEqual(round(1000*x["base"]/x["cost"], 4), x["base_per_1000"])
        self.assertEqual([x["name"] for x in self.rows(7) if x["apk_match"] == "候选"], ["碧霄秘诀"])
        self.assertEqual(max(self.rows(7), key=lambda x: x["speed_per_contribution"])["name"], "天师秘诀")
        self.assertEqual(max(self.rows(7), key=lambda x: x["base_per_1000"])["name"], "紫霞神功")

    def test_herbs(self):
        st = self.img[8]["state"]
        garden = self.get("herbalgarden", st["level"])
        self.assertEqual((garden["_Number"], garden["_Yaotong"]), (st["fields"], st["attendant_cap"]))
        self.assertEqual(st["fields"], len(self.rows(8)))
        crop = self.get("lingcao", st["crop_id"])
        self.assertEqual((crop["_Seed"], crop["_cost"]), (st["seed_id"], st["spirit_each"]))
        self.assertEqual(st["fields"]*crop["_cost"], st["spirit"])
        self.assertEqual(st["yield_pct"]-sum(st["attendant_pct"]), st["difference_pp"])
        self.assertEqual(st["max_uses"]*st["defence_each"], st["defence_cap_from_zero"])
        for x in self.rows(8):
            self.assertEqual((crop["_Item"], crop["_Name"]), (x["item_id"], x["name"]))
            h, m, s = map(int, x["time"].split(":"))
            self.assertEqual(3600*h+60*m+s, x["seconds"])

    def test_kunlun(self):
        rules = self.img[11]["rules"]
        self.assertEqual(rules, self.img[13]["rules"])
        self.assertEqual(rules["exclude_if_both"], {"realm_above": "玄仙", "training_years_gt": 100000})
        self.assertEqual(rules["exclusive_with"], "天玄秘境")
        self.assertEqual(self.get("level", rules["min_level_id"], "_level")["_name"], rules["min_realm"]+"1阶")
        for x in self.rows(11)[1:]:
            self.assertEqual(x["years"]-self.img[11]["state"]["years_to_open"], x["after_open"])
        for i in (11, 13):
            guide = self.img[i]["guide_hypotheses"]
            self.assertEqual(self.img[i]["state"]["spirit"]//guide["exploration_cost"],
                             guide["attempts_from_displayed_spirit"])
        st = self.img[13]["state"]
        self.assertEqual(self.get("lingmiaoyuanfloor", st["floor"])["_Level"], st["apk_floor_level"])
        self.assertEqual([self.get("lingmiaoyuanevent", k)["_Name"] for k in st["apk_stele_events"]],
                         ["灵碑1", "灵碑2", "灵碑3"])
        self.assertEqual(sum(x["shape"] == "白碑" for x in self.rows(13)), st["visible_steles"])
        self.assertTrue(all(0 <= x["x"] < 1280 and 0 <= x["y"] < 2800 for x in self.rows(13)))


if __name__ == "__main__":
    unittest.main()
