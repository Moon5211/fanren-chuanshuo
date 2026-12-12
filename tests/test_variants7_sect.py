"""六组对照图的原件、局部像素、核心转录和版本差异。"""
import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

from PIL import Image, ImageChops, ImageStat


ROOT = Path(__file__).resolve().parents[1]
IDS = (4, 6, 8, 9, 11, 12)
# 核心图左上为原点。顺次覆盖数值与说明、塔奖励、秘术、卦位、秘藏、跨格字样。
BOXES = {
    4: [(604, 718, 713, 747), (362, 865, 716, 968), (955, 1015, 1068, 1043)],
    6: [(19, 964, 993, 1010), (345, 1196, 982, 1242), (346, 1816, 992, 1872)],
    8: [(9, 356, 916, 411), (933, 86, 1064, 107), (464, 451, 918, 480)],
    9: [(494, 179, 584, 269), (720, 266, 808, 356), (494, 802, 584, 890)],
    11: [(731, 558, 1073, 576), (733, 516, 1070, 533), (14, 601, 300, 617)],
    12: [(390, 101, 481, 198), (515, 102, 603, 155), (305, 380, 347, 407)],
}


def read(name):
    return json.loads((ROOT / "research" / name).read_text("utf-8-sig"))


class SectVariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only=ON")
        cls.rows = read("variants7_sect.json")
        cls.proofs = {r["source_image"]: r for r in cls.rows}
        cls.core = {r["source_image"]: r for name in ("core_verified.json", "treasure_tables.json", "round5_maps.json")
                    for r in read(name) if r["source_image"] in IDS}

    def test_originals_and_crops(self):
        data = read("round5_variants.json")
        sources = {r["core_id"]: r for r in data["candidates"] if r["core_id"] in IDS}
        self.assertEqual([r["source_image"] for r in self.rows], list(IDS))
        self.assertEqual(set(self.core), set(IDS))
        for i, row in self.proofs.items():
            src = sources[i]
            self.assertIs(row["equivalent"], True)
            self.assertEqual(row["canonical"], f"images/{i:02}.jpg")
            self.assertEqual(row["canonical_sha256"], src["core_sha256"])
            self.assertEqual((row["file"], row["sha256"]), (src["file"], src["sha256"]))
            self.assertIn("重复引用", row["evidence"])
            if i != 11:
                self.assertEqual(row["corrections"], [])
            for path, key in (("file", "sha256"), ("canonical", "canonical_sha256"),
                              ("canonical_asset", "canonical_sha256")):
                self.assertEqual(hashlib.sha256((ROOT / row[path]).read_bytes()).hexdigest(), row[key])
                if path != "canonical":
                    asset = self.db.execute("SELECT sha256 FROM assets WHERE file=?", (row[path],)).fetchone()
                    self.assertEqual(asset[0], row[key])
            link = self.db.execute("SELECT file FROM guide_assets WHERE guide_id=? AND ordinal=?",
                                   (data["guide_id"], src["ordinal"])).fetchone()
            self.assertEqual(link[0], row["file"])
            with Image.open(ROOT / row["canonical"]) as a, Image.open(ROOT / row["file"]) as b:
                self.assertEqual(list(a.size), src["core_size"])
                self.assertEqual(list(b.size), src["other_size"])
                low = a.convert("L")
                high = b.convert("L").resize(a.size, Image.Resampling.BICUBIC)
            delta = ImageChops.difference(low, high)
            peak = delta.getextrema()[1]
            self.assertLessEqual(peak, 55)
            self.assertIn(f"{peak}/255", row["evidence"])
            for box in BOXES[i]:
                self.assertGreater(ImageStat.Stat(low.crop(box)).stddev[0], 20, (i, box))
                self.assertLess(ImageStat.Stat(delta.crop(box)).rms[0], 13, (i, box))

    def test_ranking(self):
        rows = self.core[4]["records"]
        factors = (1, 2, 3, 10, 20, 30, 90, 180, 360)
        self.assertEqual(len(rows), 99)
        self.assertEqual({(r["stars"], r["target_level"]) for r in rows},
                         {(s, t) for s in range(1, 12) for t in range(2, 11)})
        for n, r in enumerate(rows):
            s = r["stars"]
            self.assertEqual(r["order"], n+1 if n < 63 else n-62)
            self.assertEqual(r["group"], "凡界与仙界早期" if s <= 7 else "洞真后并入对照")
            self.assertEqual(r["score"], s*(45 if s < 6 else 22.5)/factors[r["target_level"]-2])
        self.assertEqual([rows[n]["score"] for n in (57, 62, 63, 97)], [0.4375, 0.125, 247.5, 0.5625])

    def test_tower(self):
        tower = self.core[6]
        self.assertEqual(tower["rules"]["no_immunity_last_digits"], [4, 5, 9, 0])
        self.assertEqual(tower["records"][-1], {"floor": 11, "immunity": "金", "material": "蓝晶石"})
        special = {r["floor"]: r for r in tower["special"]}
        self.assertEqual(special[10]["reward"], "一品体魄丹丹方")
        self.assertEqual(special[100]["initial_effect"], 50)
        raw = dict(self.db.execute("SELECT _ID,_Reward FROM apk_tablegangshilian"))
        self.assertEqual(raw[10], "34,300;93,15;115,1;")
        self.assertEqual(raw[100], "2424,1;")
        self.assertEqual(self.db.execute("SELECT _Name FROM apk_tableitem WHERE _ID=115").fetchone()[0], "玄术令")
        for floor in range(1, 100):
            amounts = [int(p.split(",")[1]) for p in raw[floor].strip(";").split(";")]
            step = (floor+9)//10
            self.assertEqual(amounts[:2], [step*300, step*15])

    def test_package_and_trigrams(self):
        note = self.core[8]["secret"]
        self.assertEqual((note["hp_fraction_below"], note["attack_fraction"], note["lightning_damage"],
                          note["heals_max_hp_fraction"], note["max_casts"]), (0.5, 0.3, 10097, 0.2, 1))
        raw = self.db.execute("SELECT _Name,_Icon,_Level1 FROM apk_tablespells WHERE _ID=97").fetchone()
        self.assertEqual(tuple(raw), (note["name"], 10097, 23871))
        self.assertIn("23871", self.proofs[8]["evidence"])
        self.assertEqual([(x["lord_progress_from"], x["lord_progress_to"]) for x in self.core[8]["records"]],
                         [(5, 7)]*3 + [(8, 10), (11, 12), (13, 15), (14, 15), (14, 15)])
        self.assertEqual([x["direction"] for x in self.core[9]["records"]], "上 右上 右 右下 下 左下 左 左上".split())
        self.assertEqual("".join(x["trigram"] for x in self.core[9]["records"]), "乾巽坎艮坤震离兑")

    def test_treasure_notes(self):
        chart = self.core[11]
        self.assertEqual(chart["blank_book"][5], dict(realm="洞虚", volume=6, cost_per_book=21, books=5))
        for key, val in (("lotus", 38), ("soul_jade", 44)):
            self.assertEqual(chart["after_immortal_one"][key]["extras"][-1], [9, val, None, None])
        raw = self.db.execute("SELECT _Chance,_Need FROM apk_tablexutianding WHERE _ID<=3 ORDER BY _ID")
        self.assertEqual([[int(s.split(";")[0].split(",")[1])/10, n] for s, n in raw],
                         [r[1:] for r in chart["void_cauldron"]["ranks"]])
        changes = {r["field"]: r for r in self.proofs[11]["corrections"]}
        for change in changes.values():
            self.assertTrue(change["position"] and change["evidence"])
            self.assertNotEqual(change["original"], change["corrected"])
        self.assertEqual(changes["other[2].name"]["corrected"], "醉仙酿")
        factor = changes["other[2].liquid_per_wine_rank"]
        self.assertEqual((factor["original"], factor["corrected"]), (0.1, 10))
        self.assertIsNone(changes["other[0].later_material_each"]["corrected"])
        self.assertIsNone(changes["other[0].reforge_cost_multiplier"]["corrected"])
        self.assertEqual(self.db.execute("SELECT _Name FROM apk_tablexuantiantreasure WHERE _ID=10").fetchone()[0], "醉仙葫")
        costs = list(self.db.execute("SELECT _Level,_LinCost FROM apk_tablewineformula"))
        self.assertEqual(len(costs), 18)
        self.assertTrue(all(k*10 == c for k, c in costs))

    def test_mystery_geometry(self):
        maze = self.core[12]
        self.assertEqual(set(map(tuple, maze["shared_label_boxes"].values())), set(BOXES[12][:2]))
        cells = maze["records"]
        self.assertEqual(len(cells), 87)
        raw = dict(self.db.execute("SELECT _ID,_Level FROM apk_tabletianxuanmystery WHERE _Bei<>0"))
        self.assertEqual(len(raw), 45)
        self.assertEqual({i: r["floor"] for i, r in enumerate(cells, 1) if r["skill"]}, raw)
        self.assertEqual([cells[i-1]["skill"] for i in (6, 49, 54, 55, 56, 69)],
                         ["身法", "遁术", "遁术", "真诀", "真诀", "攻诀"])


if __name__ == "__main__":
    unittest.main()
