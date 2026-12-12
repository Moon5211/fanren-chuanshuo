"""Independent checks against the chart cells, skill manuals and _Xin ID lists."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re
import sqlite3
import unittest

from tools.decision_data import assemble
from tools.heart_routes import build_heart_routes
from tools.underworld_links import build_underworld_links


ROOT = Path(__file__).resolve().parents[1]


class HeartRoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = sqlite3.connect((ROOT/"凡人传说.sqlite3").as_uri()+"?mode=ro",uri=True)
        db.row_factory = sqlite3.Row
        cls.db = db
        cls.addClassCleanup(db.close)
        evidence = json.loads((ROOT/"research/evidence7_underworld.json").read_text(encoding="utf8"))
        cls.picture, = [r for r in evidence if r["guide_id"]=="670104113182146655" and r["ordinal"]==6]
        cls.sections,_ = assemble(db)
        cls.sections.update(build_underworld_links(db)[0])
        cls.rows = build_heart_routes(cls.sections,cls.picture)
        cls.named = {r["name"]:r for r in cls.rows}

    def test_picture_preserves_values_and_attribution(self):
        self.assertEqual((len(self.rows),len(self.named)),(120,120))
        self.assertEqual(Counter(r["match"] for r in self.rows),{"exact":116,"guide_only":2,"apk_only":2})
        self.assertEqual(sum(r["picture"] is not None for r in self.rows),118)
        for cell in self.picture["records"]:
            if cell["stars"]==11 and cell["source"]!="悟道碑":
                self.assertNotIn(cell["name"],self.named)
                continue
            row = self.named[cell["name"]]
            for key in ("stars","initial","attribute","running"):
                self.assertEqual(row[key],cell[key])
            self.assertEqual(row["picture"]["row"],cell["row"])
            self.assertEqual(row["guide_source"],cell["source"])
            self.assertEqual(row["picture"]["image_version"],"2.6.1")
            self.assertEqual(row["picture"]["source_post"],"https://www.taptap.cn/moment/670104113182146655")
            self.assertEqual(row["picture"]["image_url"],self.picture["image_url"])
            self.assertEqual(row["picture"]["author"],self.picture["author"])

    def test_stone_membership_from_ids_not_star_or_caption(self):
        pool = {int(k):(i,star,lv,cost,need) for i,star,lv,cost,need,ids in self.db.execute(
            "SELECT _ID,_Star,_Level,_cost,_Need,_Xin FROM apk_tablewudaobei")
            for k in ids.rstrip(";").split(";")}
        self.assertEqual(len(pool),80)
        self.assertEqual({row["skill_id"] for row in self.rows if row["in_stone_pool"]},pool.keys())
        for r in self.rows:
            if r["stone"]:
                self.assertEqual(tuple(r["stone"][k] for k in ("id","star","level_id","fragments","need_raw")),
                                 pool[r["skill_id"]])
        pre = [r for r in self.rows if not r["preparation_only"]]
        self.assertEqual(Counter(r["guide_source"] for r in pre if r["in_stone_pool"]),
                         {"悟道碑":41,"奇珍会":29,None:2})
        self.assertEqual(Counter(r["stars"] for r in pre if r["in_stone_pool"]),{6:20,7:20,8:12,9:11,10:9})
        self.assertFalse(self.named["神空心法"]["in_stone_pool"])
        self.assertEqual(self.named["神空心法"]["guide_source"],"寻仙问道")
        boundary = [r for r in self.rows if r["preparation_only"]]
        self.assertEqual(len(boundary),8)
        self.assertTrue(all(r["stars"]==11 and r["stone"]["level_id"]==141 for r in boundary))
        self.assertNotIn("洞阳心法",self.named)

    def test_independent_reverse_book_reading(self):
        books = {i:(name,grade,item,book,desc) for i,name,grade,item,book,desc in self.db.execute("""
            SELECT g._ID,g._Name,g._Level,b._ID,b._Name,b._Desc FROM apk_tablegongfa g
            JOIN apk_tableitem b ON b._Type=40 AND b._MinAttack=g._ID WHERE g._Effect='增加防御'""")}
        for r in self.rows:
            if r["skill_id"] is None:
                continue
            name,grade,item,book,desc = books[r["skill_id"]]
            self.assertEqual((name,grade,item,book),(r["name"],r["grade_raw"],r["item_id"],r["item_name"]))
            self.assertEqual(r["apk_version"],"Android APK 1.1.6")
            initial = int(re.search(r"(?:基础|初始)效果为：(\d+)",desc)[1])
            if r["picture"]:
                self.assertTrue(r["stars_match"])
                self.assertEqual(r["apk_minus_initial"],initial-r["initial"])
            if r.get("book_candidate"):
                self.assertIsNone(r["apk_base"])
                self.assertEqual(r["book_candidate"]["base"],initial)
            else:
                self.assertEqual(r["apk_base"],initial)
        self.assertEqual([r["name"] for r in self.rows if "book_candidate" in r],["万佛心法"])
        special = self.named["万佛心法"]
        self.assertEqual((special["skill_id"],special["item_id"],special["item_name"]),(512,2512,"万禅心法"))
        self.assertEqual(special["book_candidate"]["description_titles"],["万佛心法"])
        self.assertEqual((special["initial"],special["apk_minus_initial"]),(79,0))

    def test_disagreements_and_unmatched_spellings_stay_visible(self):
        self.assertEqual(Counter(r["initial_conflict"] for r in self.rows),{True:7,False:109,None:4})
        self.assertEqual({r["name"]:(r["initial"],r["apk_base"]) for r in self.rows if r["initial_conflict"]},
                         {"七曜心法":(52,53),"虹月心法":(52,53),"无量心法":(51,50),"星月心法":(51,50),
                          "朝天心法":(51,53),"剑符心法":(51,50),"太元心法":(80,90)})
        for printed,other,n,key,source in [("缥缈心法","飘渺心法",13,487,"奇珍会"),
                                          ("紫宵心法","紫霄心法",17,491,"悟道碑")]:
            chart,apk = self.named[printed],self.named[other]
            self.assertEqual((chart["variant_name"],apk["variant_name"]),(other,printed))
            self.assertEqual((chart["picture"]["row"],chart["guide_source"]),(n,source))
            self.assertEqual((chart["initial"],chart["skill_id"],chart["in_stone_pool"]),(63,None,None))
            self.assertEqual((apk["skill_id"],apk["initial"],apk["stone"]["id"]),(key,None,2))
            self.assertEqual(apk["variant_guide_row"],n)
            self.assertIsNone(apk["picture"])
            self.assertIsNone(chart["apk_minus_initial"])

    def test_hell_pages_by_book_key(self):
        fragments = {r["item_id"]:r["fragment"]["item_id"] for r in self.rows if "fragment" in r}
        self.assertEqual(len(fragments),10)
        self.assertEqual(fragments,dict(self.db.execute("""SELECT h._Gfa,h._PropID
            FROM apk_tablehellhuangquanlubook h JOIN apk_tableitem i ON h._Gfa=i._ID
            WHERE i._Name LIKE '%心法'""")))
        self.assertEqual(self.named["太合心法"]["item_id"],16075)
        self.assertNotIn("fragment",self.named["太和心法"])

    def test_missing_value_is_not_reconstructed_from_grade(self):
        changed = [dict(r) if r["id"]!=512 else {k:v for k,v in r.items() if k!="book_candidate"}
                   for r in self.sections["skill_upgrades"]]
        rows = build_heart_routes(dict(self.sections,skill_upgrades=changed),self.picture)
        row, = [r for r in rows if r["skill_id"]==512]
        self.assertIsNone(row["apk_minus_initial"])
        self.assertIsNone(row["initial_conflict"])
        bad = deepcopy(self.sections["insight_costs"])
        bad[0]["star"] = 99
        with self.assertRaises(ValueError):
            build_heart_routes(dict(self.sections,insight_costs=bad),self.picture)
        with self.assertRaises(ValueError):
            build_heart_routes(self.sections,dict(self.picture,ordinal=5))
        wrong = deepcopy(self.picture)
        variant, = [r for r in wrong["records"] if r["name"]=="紫宵心法"]
        variant["row"] = 13
        with self.assertRaises(ValueError):
            build_heart_routes(self.sections,wrong)


if __name__ == "__main__":
    unittest.main()
