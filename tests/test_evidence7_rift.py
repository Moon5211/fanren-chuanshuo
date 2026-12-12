"""天渊初探原图与静态表专项，独立于共享导出。"""
import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None

ROOT = Path(__file__).resolve().parents[1]
GUIDE = "742102653135226280"


class RiftEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.data = json.loads((ROOT / "research/evidence7_rift.json").read_text("utf8"))
        cls.old = json.loads((ROOT / "research/evidence7_heavens.json").read_text("utf8"))
        cls.by = {t["ordinal"]: t for t in cls.data}
        cls.items = dict(cls.db.execute(
            "SELECT _ID,_Name FROM apk_tableitem WHERE _ID BETWEEN 17684 AND 17765 "
            "OR _ID IN (34,668,1694)"))

    def rows(self, n):
        return self.by[n]["records"]

    def test_sources(self):
        src = self.db.execute("""
            SELECT r.ordinal,r.file,r.source_url,a.sha256,a.width,a.height,g.author,g.url,g.edited
            FROM guide_assets r JOIN assets a ON r.file=a.file JOIN guides g ON g.id=r.guide_id
            WHERE r.guide_id=? ORDER BY r.ordinal
        """, (GUIDE,)).fetchall()
        self.assertEqual((len(src), len(self.data)), (17, 17))
        self.assertEqual(len({t["sha256"] for t in self.data}), 17)
        self.assertFalse({t["sha256"] for t in self.data} & {t["sha256"] for t in self.old})
        for n, (s, t) in enumerate(zip(src, self.data), 1):
            self.assertEqual((t["ordinal"], s["ordinal"], t["guide_id"]), (n, n, GUIDE))
            for key, col in [("file", "file"), ("sha256", "sha256"), ("image_url", "source_url"),
                             ("source_post", "url"), ("post_edited_unix", "edited"), ("author", "author")]:
                self.assertEqual(t[key], s[col])
            path = ROOT / t["file"]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), s["sha256"])
            if Image:
                with Image.open(path) as im:
                    self.assertEqual(im.size, (s["width"], s["height"]))
            for k in ("title", "units", "scope", "image_review", "confidence", "version", "records"):
                self.assertTrue(t[k])
            self.assertTrue(all(isinstance(r, dict) and r for r in t["records"]))
            self.assertEqual(t["review"], "部分字段已核对" if t["unresolved_regions"] else "完整结构化")
            if "cross_check" in t:
                self.assertEqual(t["cross_check"]["guide_id"], self.old[0]["guide_id"])
                self.assertEqual(t["cross_check"]["additional_samples"], 0)

    def test_map_and_formation(self):
        maps = dict(self.db.execute("SELECT _ID,_Name FROM apk_tabletianyuan"))
        self.assertEqual({r["map_id"]: r["map_name"] for r in self.rows(2)}, maps)
        ref = self.old[0]
        for c in self.rows(8):
            self.assertEqual(c["routes"], ref["columns"][c["column"]-1]["routes"])
        highlights = {n for c in self.rows(8) for n in c["highlighted"]}
        self.assertEqual(highlights, {2, 3, 5, 7, 10, 12, 14})
        self.assertEqual((self.by[8]["cell_target"], self.by[8]["limit"]), (2, 6))
        new = {r["route"]: r for r in self.rows(17)}
        self.assertEqual((len(new), len(self.rows(17))), (34, 34))
        self.assertEqual(sum(key in r for r in new.values() for key in ("flag", "realm", "treasure")), 35)
        self.assertEqual(self.by[17]["formation_columns"], ref["formation_columns"])
        for old in ref["records"]:
            row = new[old["route"]]
            for k in ("flag", "realm", "attribute", "formation", "treasure"):
                self.assertEqual(row.get(k), old.get(k))
            if "treasure" in row:
                self.assertEqual(self.items[row["fragment_item_id"]], "丹阳"+row["treasure"]+"残图")
        self.assertEqual((new[133]["flag"], new[133]["treasure"]), ("乙木旗", "地级古藏"))
        special = {r[0] for r in self.db.execute(
            "SELECT _Route FROM apk_tabletianyuanmaproad WHERE _Map=1 AND _Sjian=1")}
        self.assertEqual(special, {n for n in new if "realm" in new[n]})
        state = self.by[9]["state"]
        self.assertTrue(state["optimal"])
        self.assertEqual(state["formation"], new[11]["formation"])
        self.assertEqual(state["formation_columns"], ref["formation_columns"])
        self.assertEqual([r["direction"] for r in self.rows(10)], ref["formation_columns"])
        self.assertEqual([r["flag"] for r in self.rows(10)], new[11]["formation"])
        pos = dict(self.db.execute(
            "SELECT _Position,_Name FROM apk_tabletianyuanxiantianmijingpos WHERE _Map=1 AND _Xintian=1"))
        for r in self.rows(9):
            if r["position_id"] is not None:
                self.assertEqual(pos[r["position_id"]], r["region"])
        self.assertEqual(self.by[9]["log"]["quantity"], 19)

    @unittest.skipIf(Image is None, "原图色块检查需要 Pillow")
    def test_formation_pixels(self):
        # JPEG 压缩与白字会干扰单像素，以色块内侧背景的最近色识别。
        palette = dict(zip("金水土木火", [(245,196,60), (60,140,200), (228,130,62),
                                           (98,168,125), (195,68,55)]))
        with Image.open(ROOT / self.by[17]["file"]) as im:
            for r in self.rows(17):
                if "formation" not in r:
                    continue
                y = {11: 225, 90: 945, 127: 1285}[r["route"]]
                for x, flag in zip([426, 549, 668, 790, 912], r["formation"]):
                    rgb = im.getpixel((x, y))
                    def distance(key):
                        return sum((a-b)**2 for a, b in zip(rgb, palette[key]))
                    self.assertEqual(min(palette, key=distance), flag[1])

    def test_shop(self):
        shop = {r["_Index"]: r for r in self.db.execute("SELECT * FROM apk_tabletianyuanbaoku")}
        seen = set()
        for n in (5, 15, 16):
            for r in self.rows(n):
                idx = r["shop_index"]
                self.assertNotIn(idx, seen)
                seen.add(idx)
                src = shop[idx]
                self.assertEqual(src["_ItemID"], f'{r["item_id"]},{r["quantity"]};')
                self.assertEqual(self.items[r["item_id"]], r["item"])
                self.assertEqual(src["_Times"], r["limit"])
                self.assertLessEqual(r["remaining"], r["limit"])
                self.assertEqual(src["_ItemNum"], "".join(
                    f'{c["item_id"]},{c["required"]};' for c in r["costs"]))
                for c in r["costs"]:
                    self.assertEqual(self.items[c["item_id"]], c["item"])
        self.assertEqual(seen, set(range(1, 9)) | set(range(11, 21)))
        self.assertEqual(sum(r["costs"][0]["required"] for r in self.rows(16)[:5]), 2500000)
        for n, terms in [(6, ["900点攻击", "900点防御", "4500点生命", "5%", "4.5%"]),
                         (15, ["1次", "20%", "50%"]), (12, ["1100点修为"])]:
            desc = self.db.execute("SELECT _Desc FROM apk_tableitem WHERE _ID=?",
                                   (self.rows(n)[0]["item_id"],)).fetchone()[0]
            for term in terms:
                self.assertIn(term, desc)

    def test_treasure_and_costs(self):
        self.assertEqual(self.rows(3)[0]["gift"], 660)
        self.assertEqual((self.rows(3)[0]["displayed_cost"], self.rows(3)[0]["duration_seconds"]), (50, 600))
        self.assertEqual(sum(r["quantity"] for r in self.rows(4)), self.by[4]["state"]["proficiency"])
        ids = [r["route"] for r in self.rows(11) if r["kind"] == "残图"]
        self.assertCountEqual(ids, [r["route"] for r in self.old[7]["records"]
                                    if r["map_id"] == 1 and r["treasure"] == "地级古藏"])
        self.assertCountEqual(ids, [r["route"] for r in self.rows(17) if r.get("treasure") == "地级古藏"])
        rewards = [r for r in self.rows(11) if r["kind"] == "奖励"]
        self.assertEqual([r["quantity"] for r in rewards], [600, 600, 600, 400, 1])
        self.assertEqual([r["candidate_item_id"] for r in rewards[:2]], [None, None])
        self.assertEqual(rewards[-1]["candidate_item_id"], self.rows(12)[0]["item_id"])
        treasures = dict(self.db.execute("SELECT _ID,_Name FROM apk_tabletianyuanshenjiguzang WHERE _Map=1"))
        for r in self.rows(14):
            self.assertEqual(treasures[r["treasure_id"]], r["name"])
            self.assertEqual(r["required"], len(ids))
        study = self.rows(13)[0]
        self.assertEqual(study["item_id"], self.rows(12)[0]["item_id"])
        self.assertEqual(self.items[study["item_id"]], study["name"])
        self.assertEqual(study["law_cost"] - study["law_balance"], study["law_shortfall"])
        self.assertEqual((study["law_shortfall"], study["wish_cost"]), (598, 1500))


if __name__ == "__main__":
    unittest.main()
