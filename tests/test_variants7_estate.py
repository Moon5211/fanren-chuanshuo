"""46至52号同版对照，独立于共享导出入口。"""
import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / "research" / (name + ".json")).read_text("utf8"))


class EstateVariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.proof = read("variants7_estate")
        cls.by_id = {x["source_image"]: x for x in cls.proof}
        cls.core = {x["source_image"]: x for name in ("core_verified", "round4_images")
                    for x in read(name) if x["source_image"] in range(46, 53)}
        cls.core[49] = read("wine_table")

    def test_identity(self):
        variants = read("round5_variants")
        candidates = {x["core_id"]: x for x in variants["candidates"] if 46 <= x["core_id"] <= 52}
        self.assertEqual([p["source_image"] for p in self.proof], list(range(46, 53)))
        for i, p in self.by_id.items():
            self.assertIs(p["equivalent"], True)
            self.assertEqual(p["canonical"], f"images/{i}.jpg")
            x = candidates[i]
            self.assertEqual((p["file"], p["sha256"], p["canonical_sha256"]),
                             (x["file"], x["sha256"], x["core_sha256"]))
            row = self.db.execute("SELECT file FROM guide_assets WHERE guide_id=? AND ordinal=?",
                                  (variants["guide_id"], x["ordinal"])).fetchone()
            self.assertEqual(row["file"], p["file"])
            for field in ("canonical", "canonical_asset", "file"):
                h = p["sha256" if field == "file" else "canonical_sha256"]
                self.assertEqual(hashlib.sha256((ROOT / p[field]).read_bytes()).hexdigest(), h)
                if field != "canonical":
                    self.assertEqual(self.db.execute("SELECT sha256 FROM assets WHERE file=?",
                                                     (p[field],)).fetchone()[0], h)
            self.assertIsInstance(p["corrections"], list)
            for change in p["corrections"]:
                self.assertTrue(change["location"] and change["basis"])
                self.assertNotEqual(change["old"], change["new"])

    def test_ink_and_local_alignment(self):
        boxes = {"46":[431,1518,890,1577],"47":[3840,1695,4670,1760],"48":[3710,1240,4910,1308],"49":[620,1108,1610,1164],"50":[750,1341,1430,1388],"51":[510,1040,1440,1090],"52":[265,502,960,548]}
        for i, p in self.by_id.items():
            with Image.open(ROOT / p["file"]) as png, Image.open(ROOT / p["canonical"]) as jpg:
                hi, lo = png.convert("L"), jpg.convert("L")
            box = boxes[str(i)]
            self.assertIn(",".join(map(str, box)), p["evidence"])
            target = tuple(round(v * lo.size[j % 2] / hi.size[j % 2]) for j, v in enumerate(box))
            fit = hi.resize(lo.size, Image.Resampling.BICUBIC)
            self.assertLessEqual(ImageChops.difference(fit, lo).getextrema()[1], 80)
            a, b = fit.crop(target), lo.crop(target)
            peak = ImageChops.difference(a, b).getextrema()[1]
            self.assertIn(f"最大灰差{peak}/255", p["evidence"])
            for sample in (a, b):
                self.assertGreater(sum(sample.histogram()[:100]), 300)
            # 排除白底近似。只在深色字形上验证双向对应。
            for left, right in ((a, b), (b, a)):
                ink = left.point(lambda v: 255 if v < 100 else 0)
                white = right.point(lambda v: 255 if v >= 160 else 0)
                self.assertIsNone(ImageChops.multiply(ink, white).getbbox())

    def test_tower_and_pills(self):
        tower = self.core[46]
        self.assertEqual(len(tower["records"]), 14)
        floors = {r["floor"]: (r["item"], r["initial_effect"]) for r in tower["records"]}
        self.assertEqual(floors[55], ("止仙心法", 102))
        self.assertEqual(floors[100], ("望仙秘诀", 200))
        fire = next(r for r in tower["recurring"] if r["item"] == "火髓")
        self.assertEqual((fire["last_digits"], fire["initial"], fire["every_floors"],
                          fire["increment"]), ([2, 7], 50, 25, 50))
        pills = self.core[47]
        self.assertEqual(len(pills["records"]), 126)
        for r in pills["records"]:
            n = r["rank"]
            qty = {"凡": [5, 45, 90, 120, 150, 180, 210, 270, 330][n - 1],
                   "仙": 399 + n * 100, "神": 1299 + n * 200}[r["band"]]
            self.assertEqual(set(r["ingredients"].values()), {qty})
            if r["band"] == "神":
                self.assertNotIn("道玄丹", r["recipes"])
        self.assertEqual(next(r["ingredients"] for r in pills["specials"] if r["recipe"] == "养魂丹"),
                         {"人参": 50, "何首乌": 50, "忘忧草": 1})

    def test_corrections(self):
        gear = self.core[48]["records"]
        self.assertEqual(next(r["ingredients"] for r in gear if r.get("item") == "极.星辰戒"),
                         {"落青岩": 1999, "星辰晶": 450})
        changes = self.by_id[48]["corrections"]
        ring = next(x for x in changes if x["location"].startswith("轮回戒本体"))
        recipe = self.db.execute("SELECT * FROM apk_tableforgingformula WHERE _dan=352").fetchone()
        self.assertEqual(recipe["_name"], "轮回戒")
        names = dict(self.db.execute("SELECT _ID,_Name FROM apk_tableitem WHERE _ID IN "
                                     "(773,1017,1020,1068,13161,13163,16018,16019)"))
        self.assertEqual(ring["new"], {names[recipe[f"_needitemid{j}"]]: recipe[f"_needitemnum{j}"]
                                      for j in range(1, 4)})
        self.assertEqual([names[k] for k in (1017, 1020, 1068, 13161, 13163)],
                         ["磐龙冠", "肃魂冠", "金蚕戒", "昇阳璃", "九天神露"])
        self.assertTrue(any(x["old"] == 1 and x["new"] == 10 and "虚天鼎" in x["location"]
                            for x in changes))
        wine = next(r for r in self.core[49]["records"] if r["name"] == "轮回酒")
        self.assertEqual((wine["practice_bonus"], wine["defense"], wine["hp"], wine["liquid"]),
                         (170000, 200, 500, 0))
        desc = self.db.execute("SELECT _Desc FROM apk_tableitem WHERE _ID=16064").fetchone()[0]
        self.assertIn("机缘属性攻击200点", desc)
        self.assertTrue(any(x["location"].endswith(".attack") and x["new"] == 200
                            for x in self.by_id[49]["corrections"]))

    def test_buildings(self):
        for i, table, keys in [
            (50, "herbalgarden", ("level", "plots", "attendants", "wood", "grass", "iron")),
            (51, "daotongroom", ("level", "capacity", "spirit_array", "wood", "grass", "iron")),
        ]:
            sql = self.db.execute(f"SELECT * FROM apk_table{table} ORDER BY _ID").fetchall()
            rows = self.core[i]["records"]
            self.assertEqual(len(rows), 23 if i == 50 else 18)
            for x, r in zip(sql, rows):
                self.assertEqual(tuple(x)[:2], (r[keys[0]], r[keys[1]]))
                if r is not rows[-1]:
                    self.assertEqual(tuple(r[k] for k in keys), tuple(x))
            self.assertEqual([rows[-1][k] for k in keys[2:]], [11 if i == 50 else None, None, None, None])
            self.assertEqual(tuple(sql[len(rows)-1])[3:], (2888000, 2166000, 2166000) if i == 50 else (0, 0, 0))
        rows = self.core[52]["records"]
        self.assertEqual("".join(r["slot"] for r in rows), "乾坤震巽坎离艮兑")
        for i, r in enumerate(rows, 1):
            x = self.db.execute("SELECT * FROM apk_tabletuiyanroom WHERE _ID=?", (i,)).fetchone()
            self.assertEqual(x["_Name"], r["slot"] + "位推衍室")
            cost = dict(tuple(map(int, p.split(","))) for p in x["_Cost1"].split(";") if p)
            self.assertEqual([r[k] for k in ("wood", "grass", "iron")],
                             [cost.get(k, 0) for k in (54, 55, 56)])
