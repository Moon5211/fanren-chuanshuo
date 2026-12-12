"""图33至38同版核对与核心抄录勘误。无需共享导出。"""
import hashlib
import json
import re
import sqlite3
import unittest
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageFilter
except ImportError:
    Image = None

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / "research" / (name + ".json")).read_text("utf8"))


def materials(s):
    return {int(k): int(v) for k, v in (x.split(",") for x in s.rstrip(";").split(";"))}


class HeavensVariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.proofs = read("variants7_heavens")
        cls.core = {r["source_image"]: r for f in ("core_verified", "round4_images")
                    for r in read(f) if 34 <= r["source_image"] <= 38}

    def test_identity(self):
        variants = read("round5_variants")
        self.assertEqual([x["source_image"] for x in self.proofs], list(range(33, 39)))
        for t in self.proofs:
            n = t["source_image"]
            v, = [r for r in variants["candidates"] if r["core_id"] == n]
            self.assertEqual(t["canonical"], f"images/{n}.jpg")
            self.assertEqual((t["file"], t["sha256"], t["canonical_sha256"]),
                             (v["file"], v["sha256"], v["core_sha256"]))
            self.assertIs(t["equivalent"], True)
            self.assertIsInstance(t["corrections"], list)
            self.assertEqual(len(t["corrections"]), int(n == 36))
            self.assertIn(["5716200", "急律符", "赤元果", "糜长老", "147900", "1711"][n-33], t["evidence"])
            link = self.db.execute("SELECT file FROM guide_assets WHERE guide_id=? AND ordinal=?",
                                   (variants["guide_id"], v["ordinal"])).fetchone()
            self.assertEqual(link["file"], t["file"])
            for key in ("file", "canonical", "canonical_asset"):
                digest = hashlib.sha256((ROOT / t[key]).read_bytes()).hexdigest()
                self.assertEqual(digest, t["sha256" if key == "file" else "canonical_sha256"])
                if key != "canonical":
                    row = self.db.execute("SELECT sha256 FROM assets WHERE file=?", (t[key],)).fetchone()
                    self.assertEqual(row["sha256"], digest)

    @unittest.skipIf(Image is None, "逐像素检查需要 Pillow")
    def test_strokes(self):
        for t in self.proofs:
            with Image.open(ROOT / t["canonical"]) as src, Image.open(ROOT / t["file"]) as alt:
                a = src.convert("L")
                b = alt.convert("RGB").resize(src.size, Image.Resampling.BICUBIC).convert("L")
                for left, right in ((a, b), (b, a)):
                    ink = left.point(lambda x: 255 if x < 96 else 0)
                    blank = right.point(lambda x: 255 if x >= 160 else 0).filter(ImageFilter.MinFilter(3))
                    self.assertIsNone(ImageChops.darker(ink, blank).getbbox(), t["source_image"])
                if t["source_image"] == 36:
                    for im, box in [(alt, (550, 170, 600, 228)), (src, (404, 125, 441, 168))]:
                        self.assertGreater(sum(im.crop(box).convert("L").histogram()[:96]), 90)

    def test_books(self):
        p = read("proficiency_table")
        self.assertEqual((p["source_image"], p["read_hours"], p["exclusions"]), (33, 30, ["凡界", "奇珍会"]))
        steps = p["upgrades"]
        self.assertEqual([s["estimated"] for s in steps], [False]*13 + [True]*14)
        self.assertEqual([s["cost"] for s in steps[12:14]], [320598, 480897])
        for prev, curr in zip(steps[12:], steps[13:]):
            self.assertEqual(curr["cost"], (3*prev["cost"] + 1)//2)
        for kind in ("alchemy", "forging"):
            counts = [len(r[kind+"_locations"])*r["each_location_books"] for r in p["books"]]
            self.assertEqual(counts, [4]*12)
            self.assertEqual(sum(c*r["proficiency"] for c, r in zip(counts, p["books"])), 5716200)
            self.assertEqual(p["total_proficiency"][kind], 5716200)
        self.assertEqual(p["total_proficiency"]["herbs"], 11318100)

    def test_properties_and_sources(self):
        names = self.core[34]["records"]
        self.assertIsNone(names[1]["暴击"])
        self.assertIsNone(names[4]["速度"])
        self.assertEqual((names[5]["闪避"], names[5]["速度"]), ("解退符", "急律符"))
        rows = self.core[35]["records"]
        self.assertEqual([r["cap"] for r in rows[20:]], [100]*6+[150]*6+[200]*6)
        item = self.db.execute("SELECT _ID,_Name,_Desc FROM apk_tableitem WHERE _ID BETWEEN 816 AND 923")
        by_name = {r["_Name"]: r["_Desc"] for r in item}
        for r in rows[6:18]:
            attr, = r["effects"]
            self.assertEqual((names[6] | names[8])[attr], r["name"])
            self.assertEqual(r["effects"][attr], [60, 90])
            for grade, prefix in enumerate("一二三四五六七八九"):
                desc = by_name[prefix+"品"+r["name"]]
                value = int(re.search("自身"+attr+r"(\d+)点", desc).group(1))
                self.assertEqual(value, (50+5*grade)*(3 if attr == "生命" else 1))
        for idx, row in zip((1572, 1578, 1584), rows[24::6]):
            name, desc = self.db.execute("SELECT _Name,_Desc FROM apk_tableitem WHERE _ID=?", (idx,)).fetchone()
            self.assertEqual((name, row["effects"]["生命"]), (row["name"], 30))
            self.assertIn("生命90点", desc)
        counts = self.db.execute("SELECT substr(_Name,3),count(*) FROM apk_tableitem "
                                 "WHERE _Name LIKE '%宝露' GROUP BY 1")
        self.assertEqual(sorted(r[1] for r in counts), [9]*6)

    def test_elder(self):
        fix, = self.proofs[3]["corrections"]
        self.assertEqual((fix["old"], fix["new"]), ("麋长老", "糜长老"))
        self.assertIn("水抗", fix["position"])
        self.assertIn("17", fix["basis"])
        records = self.core[36]["records"]
        self.assertEqual(len(records), 55)
        self.assertIn(records[19]["elder"], (fix["old"], fix["new"]))
        self.assertEqual(records[19]["resist"], "水抗")
        for i, r in enumerate(records):
            name = fix["new"] if i == 19 else r["elder"]
            found = self.db.execute("SELECT _ID,_Word2 FROM apk_tablefairygangjiangdao WHERE _Name=?",
                                    (name,)).fetchall()
            self.assertTrue(any(r["resist"] in x["_Word2"] and (i != 19 or x["_ID"] == 17) for x in found))

    def test_arrays(self):
        stone = self.core[37]
        raw = self.db.execute("SELECT _Cost FROM apk_tablesetformation WHERE _Name='石母阵'").fetchone()
        items = dict(self.db.execute("SELECT _ID,_Name FROM apk_tableitem WHERE _ID BETWEEN 772 AND 776"))
        self.assertEqual({items[k]: v for k, v in materials(raw[0]).items()}, stone["construction"])
        helpers = dict(self.db.execute("SELECT _ID,_Yaotong FROM apk_tableshimuformation"))
        self.assertEqual(len(stone["records"]), 23)
        for r in stone["records"]:
            n = r["level"]
            self.assertEqual((r["attendants"], r["daily_base"]), (helpers[n], 5000+1500*(n-1)))
            for k in ("wood", "grass", "iron"):
                self.assertEqual(r[k] is None, n == 12 or n >= 14)
        self.assertEqual(stone["records"][12]["wood"], 147900)
        attack = self.core[38]
        self.assertEqual(attack["max_level"], 10)
        self.assertEqual([tuple(r[k] for k in ("wood", "grass", "iron")) for r in attack["upgrade_costs"]],
                         [(1711, 2757, 1728), (3411, 5457, 2728)])
        source = dict(self.db.execute("SELECT _TypeID,_Cost FROM apk_tablesetformation WHERE _Type=1"))
        self.assertEqual(len(attack["records"]), 18)
        for r in attack["records"]:
            self.assertEqual(r["level_ten_cap"], 10*r["level_one_cap"])
            for offset in range(0, 90, 18):
                self.assertEqual(materials(source[r["grade"]+offset]),
                                 {54: r["build_wood"], 55: r["build_grass"], 56: r["build_iron"]})


if __name__ == "__main__":
    unittest.main()
