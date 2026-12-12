import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

try:
    from PIL import Image, ImageChops
except ImportError:
    Image = None

ROOT = Path(__file__).resolve().parents[1]
IDS = {2, 13, 14, 15, 16, 17, 18}


def read(name):
    return json.loads((ROOT / "research" / (name + ".json")).read_text(encoding="utf8"))


class UnderworldVariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.entries = read("variants7_underworld")
        cls.images = {r["source_image"]: r for r in cls.entries}
        cls.tables = {r["source_image"]: r for name in ("round5_maps", "core_verified", "image_tables")
                      for r in read(name) if r["source_image"] in IDS}

    def test_provenance(self):
        variants = read("round5_variants")
        selected = {v["core_id"]:v for v in variants["candidates"] if v["core_id"] in IDS}
        self.assertEqual(len(self.entries), 7)
        self.assertEqual(set(self.images), IDS)
        for i, r in self.images.items():
            v = selected[i]
            self.assertIs(r["equivalent"], True)
            self.assertEqual(r["canonical"], f"images/{i:02d}.jpg")
            self.assertEqual(r["file"], v["file"])
            self.assertEqual(r["canonical_sha256"], v["core_sha256"])
            self.assertEqual(r["sha256"], v["sha256"])
            self.assertEqual(len(r["corrections"]), 3 if i == 13 else 0)
            self.assertIn("仅重复引用", r["evidence"])
            asset, = self.db.execute("SELECT file FROM guide_assets WHERE guide_id=? AND ordinal=?",
                                     (variants["guide_id"],v["ordinal"])).fetchone()
            self.assertEqual(asset, r["file"])
            for key in ("file", "canonical", "canonical_asset"):
                digest = r["sha256" if key == "file" else "canonical_sha256"]
                self.assertEqual(hashlib.sha256((ROOT / r[key]).read_bytes()).hexdigest(), digest)
                if key != "canonical":
                    self.assertEqual(self.db.execute("SELECT sha256 FROM assets WHERE file=?", (r[key],)).fetchone()[0],
                                     digest)

    @unittest.skipIf(Image is None, "Pillow required for paired pixel checks")
    def test_paired_strokes(self):
        # Detect a missing dark stroke anywhere, including the margins and notes.
        # This supplements the text checks and is not an equivalence classifier.
        for i,r in self.images.items():
            with Image.open(ROOT / r["file"]) as source, Image.open(ROOT / r["canonical"]) as core:
                scaled = source.convert("RGB").resize(core.size, Image.Resampling.BICUBIC).convert("L")
                diff = ImageChops.difference(scaled,core.convert("L"))
                self.assertLessEqual(diff.getextrema()[1], 65, i)
                for fix in r["corrections"]:
                    box = fix["box"]
                    small = tuple(round(x * core.size[k%2] / source.size[k%2]) for k,x in enumerate(box))
                    for crop in (source.crop(box), core.crop(small)):
                        lo,hi = crop.convert("L").getextrema()
                        self.assertGreater(hi-lo, 190)

    def test_teachers(self):
        fixes = self.images[13]["corrections"]
        expected = [(9,"茶团真君","茶団真君",16), (47,"韵馨道人","韵磬道人",48), (63,"长狸仙君","苌狸仙君",22)]
        rows = self.tables[13]["records"]
        names = [r["teacher"] for r in rows]
        for fix,(index,old,new,pk) in zip(fixes,expected):
            self.assertEqual((fix["old"],fix["new"]), (old,new))
            self.assertIn(f"records[{index}].teacher", fix["field"])
            self.assertIn(names[index], (old,new))
            names[index] = new
            self.assertEqual(self.db.execute("SELECT _Name FROM apk_tablethreeworldtourgenius WHERE _ID=?",
                                             (pk,)).fetchone()[0],new)
        self.assertEqual(len(set(names)),100)
        codes = {"攻击":2,"防御":3,"生命":4,"闪避":5,"暴击":7}
        for name,r in zip(names,rows):
            reward, desc = self.db.execute("SELECT _Reward,_Word3 FROM apk_tablethreeworldtourgenius WHERE _Name=?",
                                           (name,)).fetchone()
            self.assertEqual(reward, f"{codes[r['effect']]},{r['points']};")
            self.assertIn(f"{r['effect']}提高了{r['points']}点",desc)

    def test_body(self):
        d = self.tables[14]
        steps = [s for r in d["records"] for s in r["steps"]]
        self.assertEqual(len(steps),80)
        self.assertEqual(steps[5]["delta_from_previous"],-6)
        for a,b in zip(steps,steps[1:]):
            self.assertEqual(b["liquid"]-a["liquid"],b["delta_from_previous"])
        for seq,reported in [(r["steps"],r["reported_totals"]) for r in d["records"]] + [(steps,[15961,7992,243267])]:
            self.assertEqual([sum(x[k] for x in seq) for k in ("hp","defense","liquid")],reported)
        self.assertEqual(d["notes"], {"开元炼体诀贡献":3000,"破脉丹丹方贡献":600})

    def test_two_estimates(self):
        gates = self.tables[15]["records"]
        offices = self.tables[16]["records"]
        self.assertEqual([r["map"] for r in gates],[r["map"] for r in offices])
        self.assertEqual([r["lord_hp"] for r in gates],[r["hp"][-1] for r in offices])
        self.assertEqual([g["lord_attack"]-o["attack"][-1] for g,o in zip(gates,offices)],
                         [0]*6+[66]*4+[-3]*57)
        self.assertEqual(gates[14]["gate_reference"],dict(东=216020,西=218714,南=221409,北=224108))
        self.assertEqual(offices[0]["attack"][-2:],[93806,100919])
        self.assertEqual(offices[-1]["attack"][-1],1472465)
        for a,b in zip(offices,offices[1:]):
            for k in ("attack","hp"):
                self.assertEqual([y-x for x,y in zip(a[k],b[k])],self.tables[16][f"row_{k}_increments"])

    def test_tower(self):
        d = self.tables[17]
        self.assertEqual(d["floor_material_cycle"][7]["material"],"墨蚀铁")
        self.assertEqual(d["immunity_by_last_digit"]["8"],["金","木"])
        self.assertEqual(d["milestones"][-1]["initial_effect"],200)
        rows = dict(self.db.execute("SELECT _ID,_Reward FROM apk_tablegangxiandaota WHERE _ID IN (8,11,12,50,51,200)"))
        self.assertIn("773,50;",rows[8])
        self.assertEqual(rows[200],"2989,1;")
        for k,col in (("spirit_stone",0),("material_quantity",1)):
            rule = d[k]
            n = rule["every_floors"]
            before,after = [int(rows[i].split(";")[col].split(",")[1]) for i in (n,n+1)]
            self.assertEqual((before,after-before),(rule["initial"],rule["increment"]))

    def test_map_anchors(self):
        d = self.tables[2]
        self.assertEqual(len(d["records"]),120)
        self.assertTrue(d["event_condition"]["manual_only"] and d["event_condition"]["first_pass_at_position_only"])
        for title,region,path,attack,label in [
            ("南田山","西域","左二上",5500,"地品法宝紫云钺"),
            ("丹霞洞","西域","左二上",34500,"青元灵酒*2"),
            ("大若岩","南域","左",62000,"1w灵石")]:
            row, = [r for r in d["records"] if (r["map"],r["direction"],r["path"]) == (title,region,path)]
            self.assertEqual((row["attack"],row["reward_text"]),(attack,label))
            self.assertIn(label.removeprefix("地品法宝"),self.images[2]["evidence"])
        ruins = self.tables[18]
        self.assertEqual(len(ruins["records"]),72)
        loc = {r["location"]:r for r in ruins["records"]}
        self.assertEqual(loc["白虎天南域己申域"]["points"],300)
        self.assertEqual(loc["大焚天南域庚巳域"]["sect"],"烈阳殿")
        self.assertEqual(loc["大梵天南域壬未域"]["points"],2700)
        self.assertEqual(ruins["exploration"]["holy_place_trigger_total"],21)
        self.assertEqual(ruins["holy_place_exceptions"]["主要"]["魔神界"],"生命")
