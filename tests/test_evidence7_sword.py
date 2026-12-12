"""Historical guide image evidence. Run independently before or after data export."""
import hashlib
import json
from pathlib import Path
import sqlite3
import unittest


ROOT = Path(__file__).resolve().parents[1]
GUIDE = "706820252637335143"


class SwordEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only=ON")
        cls.data = json.loads((ROOT / "research/evidence7_sword.json").read_text(encoding="utf8"))
        cls.images = {x["ordinal"]: x for x in cls.data}
        cls.records = {i: x["records"] for i, x in cls.images.items()}

    def one(self, sql, *args):
        row, = self.db.execute(sql, args)
        return row

    def test_original_files_and_review_boundaries(self):
        guide = self.one("SELECT * FROM guides WHERE id=?", GUIDE)
        self.assertEqual(len(self.data), 17)
        self.assertEqual(set(self.images), set(range(1, 19))-{5})
        self.assertEqual(sum(map(len, self.records.values())), 82)
        self.assertEqual(len({x["sha256"] for x in self.data}), 17)
        for ordinal, x in self.images.items():
            with self.subTest(image=ordinal):
                r = self.one("""SELECT a.file, a.sha256, a.bytes, g.source_url
                    FROM guide_assets g JOIN assets a ON a.file=g.file
                    WHERE g.guide_id=? AND g.ordinal=?""", GUIDE, ordinal)
                self.assertEqual(x["guide_id"], GUIDE)
                self.assertEqual((x["author"], x["source_post"], x["post_edited_unix"]),
                                 (guide["author"], guide["url"], guide["edited"]))
                self.assertEqual((x["file"], x["sha256"], x["image_url"]),
                                 (r["file"], r["sha256"], r["source_url"]))
                self.assertTrue(x["file"].startswith("assets/"))
                content = (ROOT / r["file"]).read_bytes()
                self.assertEqual(len(content), r["bytes"])
                self.assertEqual(hashlib.sha256(content).hexdigest(), x["sha256"])
                self.assertIsNone(x["version"])
                for field in ("title", "units", "scope", "image_review", "confidence", "records"):
                    self.assertTrue(x[field])
                self.assertTrue(all(isinstance(v, dict) and v["name"] for v in x["records"]))
                partial = ordinal in {4, 6, 7, 8, 10, 15, 17}
                self.assertEqual(x["review"], "部分字段已核对" if partial else "完整结构化")
                self.assertEqual(bool(x["unresolved_regions"]), partial)

    def test_formulas(self):
        for rec, panel, table in zip(self.records[2], self.images[2]["visible_lists"],
                                     ("tableelixirsformula", "tableforgingformula"), strict=True):
            self.assertEqual(rec["apk_table"], table)
            self.assertEqual([x["name"] for x in panel["entries"] if x["selected"]], [rec["name"]])
            for entry in panel["entries"]:
                self.assertEqual(self.one(f"SELECT _quality FROM apk_{table} WHERE _name=?",
                                          entry["name"])[0], entry["grade"])
            row = self.one(f"SELECT * FROM apk_{table} WHERE _dan=?", rec["apk_dan"])
            self.assertEqual(row["_name"], rec["name"])
            for i, m in enumerate(rec["materials"], 1):
                self.assertEqual((row[f"_needitemid{i}"], row[f"_needitemnum{i}"]), (m["id"], m["need"]))
                self.assertEqual(self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", m["id"])[0], m["name"])
            self.assertEqual(min([rec["batch_cap"]]+[m["owned"]//m["need"] for m in rec["materials"]]),
                             rec["material_limited_batches"])
            h, m, s = map(int, rec["duration"].split(":"))
            self.assertEqual(h*3600+m*60+s, rec["duration_seconds"])
        self.assertEqual([r["material_limited_batches"] for r in self.records[2]], [4, 0])

    def test_techniques_and_production(self):
        self.assertEqual([r["stars"] for r in self.records[1]], [1, 8, 1])
        for r in self.records[3]:
            self.assertEqual(tuple(self.one("SELECT _Name,_Level FROM apk_tablegongfa WHERE _ID=?",
                                            r["apk_id"])), (r["name"], r["stars"]))
        r = self.records[4][0]
        self.assertEqual(self.one("SELECT _Yield FROM apk_tablejulingzhen WHERE _Level=?", r["level"])[0],
                         r["base"])
        self.assertEqual(r["base"]+r["extra"], r["gross"])
        self.assertEqual(r["gross"]-r["herb_garden"], r["net"])
        self.assertNotEqual(r["kids_bonus"]+r["treasure_bonus"], r["extra"])

    def test_sea_and_mines(self):
        r = self.records[6][0]
        self.assertEqual(tuple(self.one("SELECT _Name,_Explore FROM apk_tablefogseaarea WHERE _ID=?",
                                        r["apk_area_id"])), (r["name"], r["cap"]))
        for mine in self.records[7][:2]:
            self.assertEqual(mine["base"]+mine["interior_extra"], mine["with_interior"])
            self.assertEqual(mine["base"]+mine["core_extra"], mine["with_core"])
        self.assertEqual(self.records[7][2]["search_cap_per_century"], 1)

    def test_dragon_store_separates_inventory_and_price(self):
        visible = self.records[8]
        for r in visible[:8]:
            source = self.one("SELECT * FROM apk_tabledragontreasure WHERE _ID=?", r["apk_dragon_id"])
            currency, amount = map(int, source["_Need"].strip(";").split(","))
            self.assertEqual(source["_Name"], r["name"])
            self.assertEqual(self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", currency)[0], r["currency"])
            self.assertEqual(amount, r["price"])
        self.assertIsNone(visible[8]["apk_dragon_id"])
        for calc in self.images[8]["calculations"]:
            chosen = [visible[i-1] for i in calc["rows"]]
            self.assertEqual({(r["currency"], r["owned"]) for r in chosen},
                             {(calc["currency"], calc["owned"])})
            self.assertEqual(sum(r["price"] for r in chosen), calc["total"])
            self.assertEqual(calc["total"]-calc["owned"], calc["missing"])
        cost = self.images[8]["post_crosscheck"]
        prices = [r[0] for r in self.db.execute(
            "SELECT _Need FROM apk_tabledragontreasure WHERE _KuID=1 AND _ID BETWEEN 1 AND 7 ORDER BY _ID")]
        self.assertEqual(prices, ["737,1000;"]+["737,500;"]*6)
        self.assertEqual(cost["blueprint_merit"]+cost["one_embryo_merit"], cost["total_merit"])
        self.assertIn("1000功德买定海珠", self.one("SELECT text FROM guides WHERE id=?", GUIDE)[0])
        self.assertEqual(cost["total_merit"]+cost["entry_merit_guide_only"], cost["from_scratch_merit_scenario"])

    def test_smelting_shapes_and_progress(self):
        progress, *stats = self.records[9]
        self.assertEqual(progress["cap"]-progress["progress"], progress["remaining"])
        self.assertEqual(progress["progress_pct"]*progress["cap"], progress["progress"]*100)
        self.assertEqual([s["current"] for s in stats], [105, 0, 0, 105, 105, 0])
        for r in self.records[10]:
            item = self.one("SELECT * FROM apk_tablemineshape WHERE _ID=?", r["apk_id"])
            self.assertEqual(item["_Name"], r["name"])
            self.assertIn(str(r["increase_pct"])+"%", item["_Word"])
        growth, _, fight = self.records[11]
        self.assertEqual(growth["cap"]-growth["progress"]-growth["per_century"],
                         growth["after_one_gap_if_constant"])
        self.assertEqual((fight["activation_count"], fight["stun_cap_per_battle"]), (2, 1))

    def test_matrix_and_core(self):
        for r in self.records[12]:
            m = self.one("""SELECT m.*, z._name AS job FROM apk_tableminematrix m
                JOIN apk_tablezhenfashi z ON m._Zhen=z._quality WHERE m._ID=?""", r["apk_matrix_id"])
            self.assertEqual((m["_Name"], m["_Num"], m["_Effect"], m["job"]),
                             (r["name"], r["nodes"], r["boost_pct"], r["requirement"]))
            if r["row"] > 2:
                self.assertEqual(m["_Ming"], r["shown_artifact_grade"])
            else:
                self.assertIsNone(r["shown_artifact_grade"])
        a, b = self.records[13]
        self.assertEqual(a["attack"]-b["attack"], self.images[13]["comparison"]["attack_difference"])
        core, = self.records[14]
        loc = core["location"]
        row = self.one("""SELECT a._Name, s._Name, s._MapID, s._Level, s._ID
            FROM apk_tablefogseaisland i JOIN apk_tablefogseaarea a ON i._Area=a._ID
            JOIN apk_tablesecretplace s ON i._TypeID=s._ID AND i._Name=s._Name
            WHERE i._Type=3 AND i._ID=?""",loc["island_id"])
        self.assertEqual(tuple(row), tuple(loc[k] for k in ("area","name","map_id","level_id","secret_place_id")))
        match = self.one("""SELECT h._ID,h._ItemID FROM apk_tableminehe h
            JOIN apk_tableitem i ON h._ItemID=i._ID AND h._Name=i._Name
            WHERE h._Name=? AND instr(h._Word1,?) AND instr(i._Desc,?)""",
                         core["name"], "攻击24%", "攻击24%")
        self.assertEqual(core["heal_pct"], 24)
        self.assertEqual(tuple(match), (core["apk_minehe_id"], core["apk_item_id"]))

    def test_sanxian_and_tower(self):
        *skills, totals = self.records[15]
        for r in skills:
            s = self.one("SELECT * FROM apk_tableinnertraining WHERE _ID=?", r["apk_id"])
            self.assertEqual((s["_Name"], int(s["_Cost"+str(r["current_rank"]+1)])),
                             (r["name"], r["next_cost"]))
            self.assertEqual(r["shortfall"], max(0, r["next_cost"]-totals["cultivation"]))
        floor, *rewards = self.records[16]
        tower = self.one("SELECT * FROM apk_tablewangxianlou WHERE _ID=?", floor["floor"])
        self.assertEqual((tower["_Name"], tower["_XinDe"]), (floor["name"], floor["apk_xinde_raw"]))
        self.assertNotEqual(floor["current_insight_per_century"], tower["_XinDe"])
        self.assertEqual(tower["_Reward"].strip(";"), ";".join(
            f"{r['apk_item_id']},{r['quantity']}" for r in rewards))

    def test_compass_and_hunt(self):
        for r in self.records[17][:-1]:
            self.assertEqual(self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", r["apk_item_id"])[0],
                             r["name"])
            self.assertEqual(r["cap"]-r["displayed"], r["gap"])
        hunt, = self.records[18]
        ids = self.one("SELECT _Type2 FROM apk_tabledemonarea WHERE _Name=?", hunt["name"])[0]
        names = dict(self.db.execute("SELECT _ID,_Name FROM apk_tablepetrace"))
        self.assertEqual([names[int(i)] for i in ids.strip(";").split(";")], hunt["targets"])
