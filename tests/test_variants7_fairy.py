"""七张高清对应图。核实同版、图内锚点与独立配置差异，不增加样本。"""
import hashlib
import json
from pathlib import Path
import sqlite3
import unittest

from PIL import Image, ImageChops


ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / "research" / (name + ".json")).read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


class FairyVariantTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.proofs = read("variants7_fairy")
        cls.by_id = {r["source_image"]: r for r in cls.proofs}
        cls.core = {r["source_image"]: r for name in ("core_verified", "round4_images")
                    for r in read(name) if r["source_image"] in cls.by_id}

    def test_provenance_and_pixels(self):
        variants = read("round5_variants")
        wanted = {22, 23, 26, 27, 29, 31, 32}
        self.assertEqual(set(self.by_id), wanted)
        self.assertEqual(len(self.proofs), 7)
        for v in variants["candidates"]:
            i = v["core_id"]
            if i not in wanted:
                continue
            with self.subTest(core=i):
                r = self.by_id[i]
                self.assertIs(r["equivalent"], True)
                self.assertIsInstance(r["corrections"], list)
                for change in r["corrections"]:
                    self.assertTrue(all(change[k] for k in ("kind", "position", "old", "new", "basis")))
                    self.assertNotEqual(change["old"], change["new"])
                self.assertEqual(r["canonical"], f"images/{i:02d}.jpg")
                self.assertEqual(r["file"], v["file"])
                self.assertEqual(sha(r["file"]), r["sha256"])
                self.assertEqual(v["sha256"], r["sha256"])
                self.assertEqual(v["core_sha256"], r["canonical_sha256"])
                self.assertEqual(sha(r["canonical"]), r["canonical_sha256"])
                self.assertEqual(sha(r["canonical_asset"]), r["canonical_sha256"])
                sql = "SELECT file FROM guide_assets WHERE guide_id=? AND ordinal=?"
                self.assertEqual(self.db.execute(sql, (variants["guide_id"], v["ordinal"])).fetchone()[0], r["file"])
                with Image.open(ROOT / r["file"]) as hi, Image.open(ROOT / r["canonical"]) as lo:
                    self.assertEqual(list(hi.size), v["other_size"])
                    self.assertEqual(list(lo.size), v["core_size"])
                    x = lo.convert("L")
                    y = hi.convert("RGB").resize(lo.size, Image.Resampling.BICUBIC).convert("L")
                peak = ImageChops.difference(x, y).getextrema()[1]
                self.assertIn(f"最大亮度差{peak}/255", r["evidence"])
                for a, b in ((x, y), (y, x)):
                    dark = a.point(lambda p: 255 if p < 96 else 0)
                    light = b.point(lambda p: 255 if p > 159 else 0)
                    self.assertIsNone(ImageChops.multiply(dark, light).getbbox())

    def test_icon_grid_and_merged_shop_cells(self):
        icons = {(r["row"], r["column"]): r["label"] for r in self.core[22]["records"]}
        self.assertEqual(icons[7, 2], "紫韵草／速度")
        self.assertEqual(icons[9, 1], "火焱芝／火抗")
        self.assertEqual(icons[10, 2], "天魂菊")
        self.assertNotIn((10, 3), icons)
        self.assertIsNone(icons[11, 3])
        with Image.open(ROOT / self.by_id[22]["file"]) as im:
            self.assertLess(im.crop((860, 1520, 985, 1620)).convert("L").getextrema()[0], 70)
            self.assertGreater(im.crop((1010, 1520, 1150, 1620)).convert("L").getextrema()[0], 220)
        rows = self.core[23]["records"]
        self.assertEqual([r["location"] for r in rows[3:6]], ["荣华天功德司/奇珍会"]*3)
        self.assertEqual(rows[-2], {"items": ["天命石"], "location": "太皇天奇珍会"})
        with Image.open(ROOT / self.by_id[23]["file"]) as im:
            for y in (426, 494):
                self.assertLess(im.convert("L").getpixel((30, y)), 96)
                self.assertGreater(im.convert("L").getpixel((970, y)), 159)

    def test_titles_and_units(self):
        data = self.core[26]
        self.assertEqual([(r["speed_min"], r["speed_max"]) for r in data["records"]][5], (23500, 27500))
        self.assertTrue(all((r["liquid"], r["fragments"], r["stones"]) == (1000, 9999, 10000)
                            for r in data["records"]))
        self.assertEqual(data["wilderness_unreported_stars"], list(range(2, 11)))
        self.assertEqual(data["heavenly_fruit"][-1]["hp"], 750)
        fixes = {c["old"]: c["new"] for c in self.by_id[26]["corrections"]}
        names = [r[0] for r in self.db.execute("SELECT _Master FROM apk_tablenineheaven ORDER BY _ID")]
        self.assertEqual([fixes.get(x["title"], x["title"]) for x in data["monarchs"]], names)
        self.assertEqual(names[2:5], ["晖明帝君", "皓元帝君", "元灵帝君"])
        items = dict(self.db.execute("SELECT _ID,_Name FROM apk_tableitem WHERE _ID IN (13163,16711)"))
        self.assertEqual(items, {13163: fixes["heavenly_artifacts"], 16711: fixes["道碎片"]})
        self.assertEqual([r["fire_marrow"] for r in data["monarchs"]], list(range(218, 379, 20)))
        xp = {(r["realm"], r["stage"]): (r["xp"], r["precision"]) for r in self.core[27]["records"]}
        self.assertEqual(xp["炼气", 1], (11, 1))
        self.assertEqual(xp["金丹", 1], (70000, 1000))
        self.assertEqual(xp["合体", 8], (597493000, 1000))
        self.assertEqual(xp["大罗金仙", 5], (25502673000, 1000))
        self.assertEqual(xp["准帝仙", 8], (10**12 + 413*10**8 + 38977*1000, 1000))
        self.assertEqual(xp["准帝仙", 10], (1260020162000, 1000))
        self.assertEqual(self.core[27]["empty_realm_columns"], ["帝仙", "准圣", "圣人", "一转圣人"])

    def test_soul_terminal_level(self):
        data = self.core[29]
        values = []
        for r in data["records"]:
            length = (r["current_level_to"] or 1) - (r["current_level_from"] or 1) + 1
            values.extend([r["next_level_pills"]] * length)
        sql = "SELECT _level,_itemnum FROM apk_tablefeedspirit WHERE _itemid=183 ORDER BY _level"
        apk = dict(self.db.execute(sql))
        self.assertEqual(dict(enumerate(values)), {n: apk[n] for n in range(640)})
        self.assertEqual(sum(values), data["recomputed_total_pills"])
        self.assertEqual(apk[640], 470)
        self.assertEqual(sum(values) + apk[640], data["reported_total_pills"])
        self.assertEqual(sum(apk.values()), 122440)

    def test_tower_exceptions(self):
        data = self.core[31]
        self.assertEqual(data["rules"]["step_rewards"][0]["every_floors"], 50)
        self.assertEqual(self.by_id[31]["corrections"][0]["new"], 20)
        self.assertEqual([r["initial_effect"] for r in data["special"][-2:]], [250, 300])
        sql = "SELECT _ID,_Reward FROM apk_tablegodgangxiandaota ORDER BY _ID"
        floors = {n: dict(tuple(map(int, p.split(","))) for p in raw.strip(";").split(";"))
                  for n, raw in self.db.execute(sql)}
        self.assertEqual(set(floors), set(range(1, 401)))
        for n, loot in floors.items():
            step = (n-1)//20
            self.assertEqual(loot[668], 100 + step*50)
            if n % 40 == 10:
                self.assertEqual(set(loot), {668, 14014+n//40, 14024})
                self.assertEqual(loot[14024], (n//40+1)*50)
                continue
            offset = n-1 if n < 397 else n-396
            self.assertEqual(loot[13152 + offset%11], 100 + step*50)
            if n % 10 == 5:
                self.assertEqual(loot[32], 3)
            elif n % 100 == 0:
                self.assertEqual(loot[14024+n//100], 1)
            else:
                code = 13146 + (n-1)%6 if n < 397 else {397: 13150, 398: 13151, 399: 13146}[n]
                self.assertEqual(loot[code], 50 + step*25)
        for id_, effect in ((14025, 250), (14028, 300)):
            desc = self.db.execute("SELECT _Desc FROM apk_tableitem WHERE _ID=?", (id_,)).fetchone()[0]
            self.assertIn(str(effect)+"点", desc)

    def test_emperor_names_and_display_scale(self):
        rows = self.core[32]["records"]
        emperors = [r for r in rows if r["role"] == "大帝"]
        self.assertEqual([r["attack_display"] for r in emperors], list(range(125, 393, 3)))
        self.assertEqual([r["attack_display"] for r in rows if r["role"] == "帝君"], list(range(160, 401, 30)))
        apk = dict(self.db.execute("SELECT _ID,_Master FROM apk_tablenineheaveninetyworld"))
        changes = self.by_id[32]["corrections"]
        mapping = {c["old"]: c["new"] for c in changes}
        self.assertEqual([mapping.get(r["name"], r["name"]) for r in emperors], [apk[i] for i in range(1, 91)])
        self.assertEqual([apk[i] for i in (19, 64)], ["天煊大帝", "天寰大帝"])
        self.assertEqual({c["old"] for c in changes if c["kind"] == "配置异名"}, {"天恒大帝", "玄魄大帝"})


if __name__ == "__main__":
    unittest.main()
