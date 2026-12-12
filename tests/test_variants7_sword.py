"""Independent duplicate and transcription checks. No exported indexes needed."""
import hashlib
import json
from pathlib import Path
import sqlite3
import unittest

from PIL import Image, ImageChops


ROOT = Path(__file__).resolve().parents[1]
IDS = (39, 40, 41, 43, 44, 45)


def read(name):
    return json.loads((ROOT / "research" / (name + ".json")).read_text(encoding="utf8"))


def compare(canonical, file, rows):
    with Image.open(canonical) as core, Image.open(file) as hd:
        def ink(im):
            return im.convert("L").point(lambda p: 255 if p < 148 else 0)
        a = ink(core)
        b = ink(hd.convert("L").resize(core.size, Image.Resampling.BICUBIC))
        both = ImageChops.darker(a, b)
        either = ImageChops.lighter(a, b)
        def overlap(box):
            hit = both.crop(box).histogram()[255]
            total = either.crop(box).histogram()[255]
            return hit / total if total else 1.0
        return [overlap(box) for box in rows]


def boxes(i, records):
    if i >= 43:
        return [r["image_box"] for r in records]
    h, full, start, step, n = {39: (3208, 7212, 87, 59.2, 120),
                              40: (887, 1751, 167, 68, 23),
                              41: (1414, 2839, 167, 68, 39)}[i]
    if i == 39:
        cuts = [start]
        # HD row separators, including the taller first rows of kingdom groups.
        for j in range(n):
            delta = {0: 61, 11: 57}.get(j % 12, 59)
            cuts.append(cuts[-1] + {0: 65, 24: 76, 25: 63}.get(j, delta))
        cuts = [round(y*h/full) for y in cuts]
    else:
        cuts = [round((start + j*step)*h/full) for j in range(n+1)]
    return [(8, y, 1072, z) for y,z in zip(cuts, cuts[1:])]


class VariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri()+"?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.proofs = read("variants7_sword")
        cls.core = {r["source_image"]: r for f in ("round4_images", "pet_tables", "round5_maps")
                    for r in read(f) if r["source_image"] in IDS}

    def test_sources_and_ink(self):
        candidates = read("round5_variants")
        variants = {r["core_id"]: r for r in candidates["candidates"] if r["core_id"] in IDS}
        self.assertEqual([r["source_image"] for r in self.proofs], list(IDS))
        for proof, count, lowest in zip(self.proofs, (120, 21, 36, 820, 472, 375),
                                        (.812, .779, .730, .727, .755, .700), strict=True):
            i = proof["source_image"]
            candidate = variants[i]
            with self.subTest(source=i):
                self.assertIs(proof["equivalent"], True)
                self.assertIsInstance(proof["corrections"], list)
                self.assertIn("不新增样本", proof["evidence"])
                self.assertEqual(proof["canonical"], f"images/{i}.jpg")
                self.assertEqual(proof["file"], candidate["file"])
                self.assertEqual(proof["sha256"], candidate["sha256"])
                self.assertEqual(proof["canonical_sha256"], candidate["core_sha256"])
                source, = self.db.execute("SELECT file FROM guide_assets WHERE guide_id=? AND ordinal=?",
                                          (candidates["guide_id"], candidate["ordinal"]))
                self.assertEqual(source["file"], proof["file"])
                for key in ("file", "canonical_asset", "canonical"):
                    sha = proof["sha256" if key == "file" else "canonical_sha256"]
                    path = proof[key]
                    self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), sha)
                    table = "images" if key == "canonical" else "assets"
                    row, = self.db.execute(f"SELECT sha256 FROM {table} WHERE file=?", (path,))
                    self.assertEqual(row["sha256"], sha)
                records = self.core[i]["records"]
                self.assertEqual(len(records), count)
                overlaps = compare(ROOT / proof["canonical"], ROOT / proof["file"], boxes(i, records))
                self.assertAlmostEqual(min(overlaps), lowest, delta=.005)

    def test_pet_labels(self):
        rows = {r["row"]: r for r in self.core[39]["records"]}
        levels = dict(self.db.execute("""SELECT w._Name1,l._name FROM apk_tabledemonworld w
                                      JOIN apk_tablelevel l ON l._level=w._Level"""))
        for r in rows.values():
            self.assertEqual(r["realm"], levels[r["country"]])
        self.assertEqual([k for k,r in rows.items() if not r["awakenable"]], [78, 80])
        self.assertEqual(len(rows[67]["awakenable"]), 4)
        self.assertEqual(rows[84]["awakenable"][1]["image_label"], "妖魄Ⅳ")
        corrections = self.proofs[0]["corrections"]
        self.assertEqual([(r["row"],r["column"]) for r in corrections],
                         [(11,5),(12,5),(14,5),(18,5),(25,2),(32,1),(32,2),(33,1),(34,2),(36,2)])
        with Image.open(ROOT / self.proofs[0]["file"]) as hd:
            im = hd.convert("L")
            # Actual top separators, measured in the high-resolution table.
            starts = {11: 683, 12: 742, 14: 860, 18: 1096, 25: 1507,
                      32: 1941, 33: 2000, 34: 2059, 36: 2177, 42: 2531}
            def span(row, col):
                x, y = 968 + (col-1)*288, starts[row]
                cell = im.crop((x+6, y+10, x+282, y+56)).point(lambda p: 255 if p < 100 else 0)
                left, _, right, _ = cell.getbbox()
                return right - left
            for c in corrections:
                row, col = c["row"], c["column"]
                talent = rows[row]["awakenable"][col-1]
                self.assertIn(talent["image_label"], (c["old"], c["new"]))
                self.assertEqual(c["old"], c["new"]+"Ⅰ")
                self.assertEqual(talent["tier"], 1)
                self.assertIn(c["new"], self.core[40]["tiers"]["single"])
                self.assertLess(span(row, col), 90)
            self.assertEqual(span(42, 5), 97)

    def test_pet_scope(self):
        t, b = self.core[40], self.core[41]
        self.assertEqual(t["records"][5], dict(name="狂化", attack_buff=10000, chance_pct=10,
                                               rounds=10, uses=1))
        self.assertEqual(t["records"][17]["owner_heal_pct_of_pet_attack"], 30)
        self.assertEqual((t["species_fixed_available"], t["normal_pet_max"]), (5, 3))
        self.assertEqual(b["records"][7]["damage_pct_of_attack"], 1.6)
        self.assertEqual((b["extra_per_levels"], b["max_slots"]), (10, 10))
        self.assertEqual(b["blue_books"]["price_upper_spirit"], 200)
        self.assertEqual([r["name"] for r in b["records"][9:11]], ["霸天诀", "妖玄诀"])
        with Image.open(ROOT / self.proofs[2]["file"]) as image:
            im = image.convert("RGB")
            blue = [j+1 for j in range(36) if im.getpixel((32, 187+j*68))[2]
                    > im.getpixel((32, 187+j*68))[0]+30]
            self.assertEqual(blue, self.proofs[2]["corrections"][0]["new"])
        for r in [t["records"][3], t["records"][4], b["records"][1],
                  b["records"][7], *b["records"][12:24]]:
            self.assertEqual(r["chance_pct"], 10)

    def test_field_coordinates(self):
        for i in (43, 44, 45):
            table = self.core[i]
            cells = {(r["row"],r["element"]): r for r in table["records"]}
            self.assertEqual(len(cells), len(table["records"]))
            missing = {(j,e) for j in range(1,max(k[0] for k in cells)+1)
                       for e in "金木水火土"} - cells.keys()
            self.assertEqual(missing, {(34,"木"), (35,"木"), (35,"水")} if i == 44 else set())
            self.assertEqual(self.proofs[IDS.index(i)]["corrections"], [])
            if i == 43:
                self.assertEqual(cells[24,"火"]["source_text"], "元载西域癸巳域（水）")
                self.assertEqual(cells[24,"火"]["annotation"], "水")
                self.assertEqual(cells[164,"土"]["location"], "玉皇天西域乙子域")
            elif i == 44:
                self.assertEqual([cells[35,e]["grade"] for e in "金火土"], [11,10,11])
                self.assertEqual(cells[35,"火"]["location"], "血莲地狱西域己戌域")
            else:
                self.assertEqual(cells[24,"火"]["location"], "深渊魔界南域甲巳域")
                self.assertEqual(cells[24,"土"]["location"], "深渊魔界西域己寅域")
                self.assertEqual(cells[75,"土"]["location"], "魔神界北域丁丑域")


if __name__ == "__main__":
    unittest.main()
