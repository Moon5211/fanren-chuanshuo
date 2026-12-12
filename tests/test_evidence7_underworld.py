"""Check historical source images, independent arithmetic and scoped APK joins."""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUIDE = "670104113182146655"


class UnderworldEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only=ON")
        rows = json.loads((ROOT / "research/evidence7_underworld.json").read_text(encoding="utf8"))
        cls.images = {r["ordinal"]: r for r in rows}
        if list(cls.images) != [i for i in range(1, 27) if i != 2] or len(rows) != 25:
            raise ValueError("Expected 25 unique images excluding the navigation screenshot")

    def records(self, i):
        return self.images[i]["records"]

    def test_guide_files_and_scope(self):
        expected = set("file sha256 guide_id ordinal title review units scope image_review "
                       "unresolved_regions version author source_post post_edited_unix image_url "
                       "confidence records".split())
        source = self.db.execute(
            "SELECT g.author,g.url,g.edited,ga.ordinal,ga.file,ga.source_url,a.sha256,a.bytes "
            "FROM guides g JOIN guide_assets ga ON g.id=ga.guide_id JOIN assets a ON a.file=ga.file "
            "WHERE g.id=?", (GUIDE,))
        assets = {r["ordinal"]: r for r in source}
        self.assertEqual(len(assets), 26)
        for i, data in self.images.items():
            with self.subTest(image=i):
                self.assertTrue(expected <= data.keys())
                self.assertTrue(all(data[k] for k in expected - {"version","unresolved_regions"}))
                self.assertEqual(data["guide_id"], GUIDE)
                self.assertEqual(data["author"], "伸爪爪剑圣")
                self.assertEqual(data["version"], "2.6.1")
                self.assertEqual(data["image_version"], "2.6.1" if i == 6 else None)
                self.assertEqual(data["review"], "部分字段已核对" if data["unresolved_regions"] else "完整结构化")
                for key, field in (("source_post","url"), ("post_edited_unix","edited"),
                                   ("author","author"), ("image_url","source_url"),
                                   ("file","file"), ("sha256","sha256")):
                    self.assertEqual(data[key], assets[i][field])
                raw = (ROOT/data["file"]).read_bytes()
                self.assertEqual(len(raw), assets[i]["bytes"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(), data["sha256"])
                self.assertTrue(all(isinstance(r,dict) and r for r in data["records"]))
        self.assertEqual(sum(len(self.records(i)) for i in self.images), 337)

    def test_guide_claims_remain_separate_from_images(self):
        body, = self.db.execute("SELECT text FROM guides WHERE id=?", (GUIDE,)).fetchone()
        for phrase in ("2.6.1版本编写", "无间地狱北域", "最多兑换4枚", "累计轮回100世", "135001"):
            self.assertIn(phrase, body)
        self.assertEqual(self.images[10]["guide_hypotheses"]["guide_limit"], 4)
        self.assertEqual(self.records(10)[1]["limit"], 5)
        self.assertEqual(self.records(13)[1]["limit"], 15)
        self.assertNotEqual(self.images[1]["guide_hypotheses"]["required_map_raw"],
                            self.db.execute("SELECT _Name FROM apk_tablemap WHERE _ID=1248").fetchone()[0])
        for band in self.images[14]["soul_segments"]:
            rows = self.records(14)[band["first"]-1:band["last"]]
            self.assertEqual(sum(r["soul"] for r in rows), band["sum"])

    def test_gate_and_enemy_context(self):
        self.assertEqual([(x["currency"],x["cost"]) for x in self.records(1)],
                         [("上品灵石",100),("功德",1000)])
        gate = self.images[3]
        boss = self.db.execute("SELECT b._Name,b._Npc,b._Reward1,n._name AS npc FROM "
                               "apk_tablehellguimenguanboss b JOIN apk_tablenpc n ON n._npcid=b._Npc "
                               "WHERE b._ID=7").fetchone()
        self.assertEqual((gate["gate"],gate["guard"],gate["npc_id_apk"]), tuple(boss[k] for k in ("_Name","npc","_Npc")))
        self.assertEqual("".join(f"{x['item_id']},{x['quantity']};" for x in self.records(3)),boss["_Reward1"])
        guards = [r for r in self.records(4) if r["kind"] == "鬼门关"]
        self.assertEqual([x["attack"] for x in guards],
                         [809000,829000,849000,884000,940000,1021000,1133000,1281000,1470000,1680000])
        names = [r[0] for r in self.db.execute("SELECT _Name FROM apk_tablehellguimenguanboss ORDER BY _ID")]
        self.assertEqual([r["apk_gate"] for r in guards], names)
        self.assertEqual([r["number"] for r in guards if r["name"] != r["apk_gate"]+"鬼王"], [3])
        self.assertTrue(guards[2]["name_conflict"])
        self.assertTrue(all(r["hp"] is None for r in guards))
        self.assertEqual(self.records(4)[0]["attack"], 190000)
        for r in self.records(8):
            row = self.db.execute("SELECT n._name FROM apk_tablehellguimenguanorder o "
                                  "JOIN apk_tablenpc n ON n._npcid=o._NpcID WHERE n._npcid=?",
                                  (r["npc_id_apk"],)).fetchone()
            self.assertEqual(row[0], r["name"])
        self.assertIsNone(self.records(8)[-1]["jade"])

    def test_road_and_inheritance(self):
        logs = self.records(5)
        self.assertEqual(sum(r["quantity"] for r in logs if r["reward"]=="魂力"),255)
        self.assertEqual(sum(r["reward"] is None for r in logs),2)
        for r in logs:
            if r["defeated"]:
                self.assertEqual(self.db.execute("SELECT _name FROM apk_tablenpc WHERE _npcid=?",
                                                  (r["apk_npc_id"],)).fetchone()[0], r["defeated"])
        for row in self.records(7):
            levels = self.db.execute("SELECT _Degree FROM apk_tablehellhuangquanluoldspirit "
                                     "WHERE _Name=? ORDER BY _Degree",(row["name"],))
            self.assertEqual([x["threshold_pct"] for x in row["rewards"]],[r[0] for r in levels])
            for x in row["rewards"]:
                self.assertEqual(x["claimed"],row["recovery_pct"]>=x["threshold_pct"])

    def test_books_version_and_totals(self):
        rows = self.records(6)
        self.assertEqual([sum(r["stars"]==s for r in rows) for s in range(6,12)],[30,32,17,17,14,9])
        for r in rows:
            self.assertEqual((r["attribute"],r["running"]),(10*r["initial"],50*r["initial"]))
        hell = [r for r in rows if r["source"] == "地府"]
        self.assertEqual([sum(r[k] for r in hell) for k in ("initial","attribute","running")],
                         [590,5900,29500])
        books = self.db.execute("SELECT i._Name,i._Desc FROM apk_tablehellhuangquanlubook b "
                                "JOIN apk_tableitem i ON i._ID=b._Gfa WHERE i._Name LIKE '%心法' ORDER BY i._ID")
        self.assertEqual([(r["name"],r["initial"]) for r in hell],
                         [(n,int(re.search(r"基础效果为：(\d+)点",d)[1])) for n,d in books])
        for name, value in self.images[6]["apk_comparison"]["exact_name_initial_conflicts"].items():
            desc = self.db.execute("SELECT _Desc FROM apk_tableitem WHERE _Name=?",(name,)).fetchone()[0]
            self.assertIn(f"基础效果为：{value}点",desc)
            self.assertNotEqual(next(r["initial"] for r in rows if r["name"]==name),value)

    def test_exchange_directions_counts_and_limits(self):
        def decode(raw):
            result = []
            for pair in raw.rstrip(";").split(";"):
                item, n = map(int,pair.split(","))
                name = self.db.execute("SELECT _Name FROM apk_tableitem WHERE _ID=?",(item,)).fetchone()[0]
                result.append((name,n))
            return result

        for i in range(9,14):
            data = self.images[i]
            table = "tablehellmengpoprivatetreasure" if i==13 else "tablehellmengpotreasure"
            self.assertEqual(data["apk_table"],table)
            self.assertEqual(data["reset"],"每百年重置" if i==9 else "永不重置")
            for r in data["records"]:
                offer = self.db.execute(f"SELECT * FROM apk_{table} WHERE _Index=?",(r["apk_index"],)).fetchone()
                self.assertEqual(decode(offer["_ItemID"]),[(r["name"],r["quantity"])])
                self.assertEqual(decode(offer["_ItemNum"]),[(c["name"],c["need"]) for c in r["cost"]])
                self.assertEqual(offer["_Times"],r["limit"])
                self.assertEqual(min([r["remaining"]]+[c["owned"]//c["need"] for c in r["cost"]]),
                                 r["max_exchanges_with_shown_stock"])
        self.assertEqual([r["max_exchanges_with_shown_stock"] for r in self.records(9)],[0,8,4,30,99])
        self.assertEqual([r["max_exchanges_with_shown_stock"] for r in self.records(13)],[0,15,5,0])

    def test_bridge_and_rules(self):
        path = self.records(14)
        self.assertEqual([r["step"] for r in path],list(range(1,101)))
        total = 0
        for r in path:
            total += r["soul"]
            self.assertEqual(r["cumulative_soul"],total)
        self.assertEqual(total,135001)
        self.assertEqual([r["cumulative_soul"] for r in path[9::10]],
                         [1486,4181,8341,14321,22576,33661,48396,68331,96016,135001])
        self.assertEqual(path[84]["soul"],self.images[16]["background_soul_counter"][1])
        guard, = self.records(15)
        rule, name = self.db.execute("SELECT a._Fze,n._name FROM apk_tablehellnaiheqiao a "
                                     "JOIN apk_tablenpc n ON a._NpcID=n._npcid WHERE a._Steps=?",
                                     (guard["step"],)).fetchone()
        self.assertEqual((rule,name),(guard["apk_rule_id"],guard["name"]))
        rules = self.db.execute("SELECT _Name,_Type FROM apk_tablehellrule ORDER BY _ID LIMIT 7")
        self.assertEqual([(name,{2:"攻击",3:"防御",4:"生命"}[t]) for name,t in rules],
                         [(r["name"],r["stat"]) for r in self.records(16)])
        self.assertEqual(sum(r["need"] for r in self.records(16)),950)

    def test_reincarnation(self):
        wish = self.db.execute("SELECT _NName,_DName FROM apk_tablehellspiritwish WHERE _ID=1049").fetchone()
        for i in (17,18):
            row, = self.records(i)
            self.assertEqual((row["name"],row["realm"]), tuple(wish))
            self.assertEqual((row["count"],row["required"]), (3,3))
        self.assertEqual(sum(r["lives"] for r in self.records(19)),self.images[19]["log"]["life"])
        worlds = self.db.execute("SELECT _DName FROM apk_tablehellsixworld WHERE _Open=1")
        self.assertEqual({r["name"] for r in self.records(19)},{r[0] for r in worlds})
        self.assertEqual(self.records(20)[0]["value"],self.images[21]["owned"])
        self.assertEqual(sum(r["current"] for r in self.records(21)),45)
        self.assertEqual(self.images[21]["owned"]-self.images[21]["required"],1446)
        matrix, upgrade = self.images[22], self.images[23]
        background = upgrade["background"]
        self.assertEqual(upgrade["review"], "部分字段已核对")
        self.assertIn("星级", upgrade["unresolved_regions"][0])
        self.assertEqual((upgrade["stars"], upgrade["popup_displayed_multiplier"]), (4, 4))
        self.assertEqual(background["name"], "四品六道轮回大阵")
        self.assertEqual(background["displayed_total_bonus"], 4.5)
        self.assertEqual(background["duration_years"], 10)
        self.assertEqual(background["remaining"], [1, 1])
        for key in ("grade", "duration_years", "displayed_total_bonus", "remaining", "true_meaning", "actions"):
            self.assertEqual(background[key], matrix[key])
        meaning = upgrade["records"][1]
        self.assertEqual(background["true_meaning"], [meaning["owned"], meaning["required"]])
        for r in upgrade["records"]:
            self.assertEqual(r["shortfall"],max(0,r["required"]-r["owned"]))
        self.assertEqual(matrix["true_meaning"],[1150,3950])
        self.assertEqual(upgrade["records"][1]["shortfall"],2800)

    def test_heart_and_body_conflicting_item_text(self):
        heart,body = self.records(24)[0], self.images[25]["body"]
        for record,table in ((heart,"strengthenheart"),(body,"washbody")):
            self.assertEqual(tuple(self.db.execute(
                f"SELECT _Name,_Grade FROM apk_tablehell{table} WHERE _ID=34").fetchone()),
                (record["realm"],record["stars"]))
        self.assertEqual((heart["resource"],heart["owned"]-heart["need"]),("情缘",1730))
        self.assertEqual((body["resource"],body["need"]-body["owned"]),("因果",625))
        for code, expected_name, phrase in ((16184,"因果","淬炼道心"), (16185,"情缘","洗涤道身")):
            name,desc = self.db.execute("SELECT _Name,_Desc FROM apk_tableitem WHERE _ID=?",(code,)).fetchone()
            self.assertEqual(name, expected_name)
            self.assertIn(phrase,desc)
        self.assertEqual(sum(r["karma"] for r in self.records(25)),800)
        self.assertEqual(self.records(26)[0]["recorded"],84)


if __name__ == "__main__":
    unittest.main()
