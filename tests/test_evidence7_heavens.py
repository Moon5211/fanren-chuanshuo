"""离线复核天渊攻略原图。只读库，不依赖导出后的待核状态。"""
import hashlib
import json
import sqlite3
import struct
import unittest
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None


ROOT = Path(__file__).resolve().parents[1]
GUIDE = "742423143037012314"
GRADES = ["人级古藏", "地级古藏", "天级古藏"]


class HeavensEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.images = json.loads((ROOT / "research/evidence7_heavens.json").read_text("utf8"))

    def test_provenance(self):
        rows = self.db.execute("""
            SELECT g.author,g.url,g.edited,r.ordinal,r.file,r.source_url,a.sha256,a.width,a.height
            FROM guides g JOIN guide_assets r ON g.id=r.guide_id
            JOIN assets a ON r.file=a.file WHERE g.id=? ORDER BY r.ordinal
        """, (GUIDE,)).fetchall()
        self.assertEqual((len(rows), len(self.images)), (8, 8))
        for i, (r, t) in enumerate(zip(rows, self.images), 1):
            self.assertEqual((t["guide_id"], t["ordinal"], r["ordinal"]), (GUIDE, i, i))
            for key, col in [("author", "author"), ("file", "file"), ("sha256", "sha256"),
                             ("image_url", "source_url"), ("source_post", "url"),
                             ("post_edited_unix", "edited")]:
                self.assertEqual(t[key], r[col])
            path = ROOT / r["file"]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), r["sha256"])
            with path.open("rb") as stream:
                header = stream.read(24)
            self.assertEqual(header[12:16], b"IHDR")
            self.assertEqual(struct.unpack(">II", header[16:24]), (r["width"], r["height"]))
            self.assertEqual(t["review"], "部分字段已核对" if i == 7 else "完整结构化")
            self.assertEqual(bool(t["unresolved_regions"]), i == 7)
            for key in ("title", "units", "scope", "image_review", "confidence", "version", "records"):
                self.assertTrue(t[key])
            self.assertTrue(all(isinstance(x, dict) and x for x in t["records"]))

    def test_geometry_and_road(self):
        sql = self.db.execute
        near = {n: set(map(int, s.rstrip(";").split(","))) for n, s in
                sql("SELECT _ID,_Activate FROM apk_tabletianyuannearpos")}
        names = dict(sql("SELECT _ID,_Name FROM apk_tabletianyuan"))
        for i, t in enumerate(self.images[:7], 1):
            self.assertEqual((t["map_id"], t["map_name"]), (i, names[i]))
            xy = {}
            for c, col in enumerate(t["columns"], 1):
                self.assertEqual(c, col["column"])
                for j, n in enumerate(col["routes"]):
                    if n is not None:
                        self.assertNotIn(n, xy)
                        xy[n] = (c, col["top_half"] + 2*j)
            self.assertEqual(set(xy), set(range(1, 141)))
            self.assertEqual((xy[140], xy[1], xy[60]), ((12, 0), (9, 29), (1, 17)))
            edges = 0
            for n, (x, y) in xy.items():
                adj = {m for m, (u, v) in xy.items()
                       if (abs(u-x), abs(v-y)) in ((0, 2), (1, 1))}
                self.assertEqual(adj, near[n])
                edges += len(adj)
            self.assertEqual(edges, 740)
            road = dict(sql("SELECT _Route,_Sjian FROM apk_tabletianyuanmaproad WHERE _Map=?", (i,)))
            self.assertEqual(set(road), set(xy))
            rows = {r["route"]: r for r in t["records"]}
            count = [34, 30, 30, 30, 30, 30, 15][i-1]
            self.assertEqual((len(rows), len(t["records"]), t["marked_cells"]), (count,)*3)
            self.assertEqual(t["marker_count"], count + (i == 1))
            for n, r in rows.items():
                self.assertEqual((r["column"], r["top_half"]), xy[n])
                self.assertEqual(r["adjacent"], sorted(near[n]))
                self.assertEqual(r["apk_sjian"], road[n])
            for value in (1, 2):
                hits = sorted(n for n in road if road[n] == value)
                self.assertEqual(t["apk_check"][f"sjian_{value}"], hits)
                if value == 1:
                    self.assertEqual(set(hits) - ({74, 140} if i == 7 else set()),
                                     {n for n in rows if "realm" in rows[n]})
                else:
                    self.assertCountEqual([rows[n]["treasure"] for n in hits], GRADES)

    @unittest.skipIf(Image is None, "像素比对需要 Pillow")
    def test_image_colors_and_flags(self):
        flags = {116: "庚金旗", 30: "丁火旗", 80: "戊土旗", 64: "癸水旗", 133: "乙木旗"}
        colors = dict(zip("金木水火土", ["f5c400", "45b076", "00a3f5", "de3c36", "f88825"]))
        self.assertEqual(set(flags.values()), {r[0] for r in self.db.execute(
            "SELECT _Name FROM apk_tabletianyuanxiantianmijingqi")})
        # 按图中天、地、人三行独立读取道境格号。
        locations = [(127, 11, 90), (81, 119, 25), (133, 95, 37), (124, 19, 83),
                     (116, 78, 18), (126, 37, 103), (None, None, 118)]
        for i, t in enumerate(self.images[:7], 1):
            rows = {r["route"]: r for r in t["records"]}
            self.assertEqual({n: r["flag"] for n, r in rows.items() if "flag" in r},
                             flags if i == 1 else {})
            with Image.open(ROOT / t["file"]) as original:
                im = original.convert("RGB")
            def rgb(x, y):
                return bytes(im.getpixel((x, y))).hex()

            for j, (key, value) in enumerate(t["legend"].items()):
                self.assertEqual(value, "#" + rgb(2760, 110+198*j))
            for col in t["columns"]:
                for j, n in enumerate(col["routes"]):
                    if n is None:
                        continue
                    r = rows.get(n, {})
                    tag = "阵旗" if "flag" in r else "上古道境" if "realm" in r else r.get("treasure")
                    expected = t["legend"].get(tag, "#ffffff")
                    if (i, n) == (3, 17):
                        self.assertEqual(tag, "天级古藏")
                        expected = "#ffe270"
                    x = 160*col["column"] + 20
                    y = 66*(col["top_half"] + 2*j)
                    self.assertEqual(rgb(x, 65+y), "000000")
                    self.assertEqual("#" + rgb(x, 88+y), expected, (i, n))
            self.assertEqual(t["formation_columns"], ["北方位", "西方位", "中央位", "东方位", "南方位"])
            for j, n in enumerate(locations[i-1]):
                if n is not None:
                    r = rows[n]
                    self.assertEqual((r["realm"], r["attribute"], r["formation_row"]),
                                     ("天地人"[j]+"字道境", ["防御", "攻击", "生命"][j], j+1))
                    if i == 7:
                        self.assertIsNone(r["formation"])
                    else:
                        self.assertCountEqual(r["formation"], flags.values())
                for k in range(5):
                    x, y = 2320+160*k, 1950+66*j
                    pixels = im.crop((x-60, y-18, x+60, y+18)).getcolors(4320)
                    dominant = bytes(max(pixels)[1]).hex()
                    self.assertEqual(dominant, "ffffff" if i == 7 else colors[r["formation"][k][1]])

    def test_fragment_index(self):
        index = self.images[7]["records"]
        self.assertEqual(len(index), 162)
        for i, t in enumerate(self.images[:6], 1):
            for j, grade in enumerate(GRADES, 1):
                cells = [r for r in index if r["map_id"] == i and r["grade_column"] == j]
                self.assertEqual([r["index_in_column"] for r in cells], list(range(1, 10)))
                self.assertEqual([r["route"] for r in cells],
                                 sorted(r["route"] for r in t["records"] if r.get("treasure") == grade))
                for r in cells:
                    self.assertEqual((r["panel_column"], r["panel_row"]), (1+(i-1)//3, 1+(i-1)%3))
                    self.assertEqual((r["map_name"], r["treasure"]), (t["map_name"], grade))


if __name__ == "__main__":
    unittest.main()
