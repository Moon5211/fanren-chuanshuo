import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = "723157408389532054"


class TrialsEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only=ON")
        cls.images = json.loads((ROOT / "research/evidence7_trials.json").read_text(encoding="utf8"))

    def one(self, sql, *args):
        row, = self.db.execute(sql, args)
        return row

    def test_sources(self):
        self.assertEqual([d["ordinal"] for d in self.images], [1, 2, 3, 4])
        for d, count in zip(self.images, [3, 6, 9, 14]):
            src = self.one("""SELECT g.author,g.url,g.edited,ga.file,ga.source_url,a.sha256,a.width,a.height
                FROM guides g JOIN guide_assets ga ON g.id=ga.guide_id JOIN assets a ON ga.file=a.file
                WHERE g.id=? AND ga.ordinal=?""", GUIDE, d["ordinal"])
            self.assertEqual(d["guide_id"], GUIDE)
            for key, column in (("author","author"), ("source_post","url"), ("post_edited_unix","edited"),
                                ("file","file"), ("image_url","source_url"), ("sha256","sha256")):
                self.assertEqual(d[key], src[column])
            self.assertEqual(hashlib.sha256((ROOT / src["file"]).read_bytes()).hexdigest(), d["sha256"])
            self.assertEqual(d["review"], "部分字段已核对" if d["unresolved_regions"] else "完整结构化")
            self.assertEqual(len(d["records"]), count)
            for r in d["records"]:
                x, y = r.get("center_px") or r["label_center_px"]
                self.assertTrue(0 < x < src["width"] and 0 < y < src["height"])

    def test_gate_and_labels(self):
        first, second = self.images[:2]
        body, = self.one("SELECT text FROM guides WHERE id=?", GUIDE)
        for r in first["records"] + second["records"] + second["guide_only"]:
            self.assertIn(r["name"] + "（", body)
            self.assertIn(r["guide_unlock"].replace("5","五"), body.split(r["name"]+"（")[1].split("）")[0])
            self.assertEqual(self.one("SELECT _name FROM apk_tablelevel WHERE _level=?", r["apk_level_reference"])[0],
                             r["apk_level_name"])
        self.assertIsNone(second["guide_only"][0]["label_center_px"])
        g = first["apk_gate"]
        gate = self.one("""SELECT b.*,m._Name AS map FROM apk_tablebigworldentry b
            JOIN apk_tablemap m ON b._Need=m._ID JOIN apk_tablenpc n ON b._NPC=n._npcid WHERE b._ID=?""", g["id"])
        for key, field in zip(("deposit","guard_id","level","need_map_id","map_name","name"),
                              ("_Cost","_NPC","_Level","_Need","map","_Name")):
            self.assertEqual(g[key], gate[field])
        self.assertIn("全额退还", gate["_Word3"])
        self.assertIn("不会退还且百年内无法再次挑战", gate["_Word3"])
        self.assertEqual([g["refund_if_win"], g["refund_if_lose"], g["retry_block_years_if_lose"]], [1000000,0,100])

    def test_exploration(self):
        sky = self.images[2]
        office = sky["current_office"]
        self.assertEqual(self.one("SELECT _Name FROM apk_tablenineheaveofficial WHERE _ID=?", office["apk_office_id"])[0],
                         office["name"])
        for r in sky["records"]:
            rows = list(self.db.execute("""SELECT w._ID,count(*) FROM apk_tablenineheaven t
                JOIN apk_tablenineheaveninetyworld w ON w._Tian=t._ID
                JOIN apk_tablenineheavearea a ON a._Word=w._ID AND a._Level=t._ID
                WHERE t._ID=? AND t._Name=? GROUP BY w._ID ORDER BY w._ID""", (r["apk_sky_id"], r["name"])))
            self.assertEqual([w for w,c in rows], r["apk_world_ids"])
            self.assertEqual([c for w,c in rows], [14]*10)
            self.assertEqual(r["capacity"], sum(c for w,c in rows))
            self.assertEqual(r["remaining"], r["capacity"]-r["explored"])
        self.assertEqual([r["explored"] for r in sky["records"]], [55]+[0]*8)
        self.assertEqual(sky["total"], {k:sum(r[k] for r in sky["records"]) for k in ("explored","remaining","capacity")})

    def test_graph_and_shortest_path(self):
        d = self.images[3]
        tiles = {r["marker"]:r for r in d["records"]}
        self.assertEqual(set(tiles), set(range(1,15)))
        self.assertEqual({r["apk_area_id"] for r in tiles.values()}, set(range(1,15)))
        for i, r in tiles.items():
            x, y = r["center_px"]
            adjacent = {j for j,s in tiles.items() if j != i and
                        (x-s["center_px"][0])**2 + (y-s["center_px"][1])**2 < 270**2}
            self.assertEqual(adjacent, set(r["adjacent_markers"]))
            raw, = self.one("SELECT _Near FROM apk_tablenineheavenearpos WHERE _ID=?", r["apk_area_id"])
            ids = {tiles[j]["apk_area_id"] for j in adjacent}
            for ext in r["apk_external_neighbors"]:
                self.assertEqual(self.one("SELECT _Name FROM apk_tablenineheavearea WHERE _ID=? AND _Word<>1",
                                          ext["area_id"])[0], ext["name"])
                ids.add(ext["area_id"])
            self.assertEqual(ids, set(map(int,raw.strip(";").split(";"))))
        self.assertEqual(sum(len(r["adjacent_markers"]) for r in tiles.values()), 58)
        path = d["static_path"]
        self.assertEqual(path["markers"], [14,9,3,1])
        for a,b in zip(path["markers"],path["markers"][1:]):
            self.assertIn(b, tiles[a]["adjacent_markers"])
        self.assertEqual(path["edges"], 3)
        self.assertNotIn(1, tiles[14]["adjacent_markers"])
        self.assertTrue(set(tiles[14]["adjacent_markers"]).isdisjoint(tiles[1]["adjacent_markers"]))

    def test_area_rewards_and_rank(self):
        rows = self.images[3]["records"]
        for i,r in enumerate(rows,1):
            a = self.one("SELECT * FROM apk_tablenineheavearea WHERE _Word=1 AND _ID=?", r["apk_area_id"])
            self.assertEqual((a["_Name"],a["_Type"],a["_Xing"] or None),
                             (r["apk_area_name"],r["apk_area_type"],r["apk_office_id"]))
            self.assertEqual(a["_Name"], "丹云界"+{3:"天机域",10:"紫微域"}.get(i,r["name"]))
            self.assertEqual(i,r["guide_attribute_rank"])
            self.assertEqual(a["_Challenge"], "".join(f"{n};" for n in r["apk_challenge_ids"]))
            for npc in set(r["apk_challenge_ids"]):
                self.assertEqual(self.one("SELECT _name FROM apk_tablenpc WHERE _npcid=?", npc)[0],a["_Name"]+"守卫")
            rewards = r["apk_explore_reward"]
            self.assertEqual(a["_Reward"], "".join(f"{v['item_id']},{v['quantity']};" for v in rewards))
            for v in rewards:
                self.assertEqual(self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", v["item_id"])[0], v["name"])
            if a["_Xing"]:
                level, = self.one("SELECT _Level FROM apk_tablenineheaveofficial WHERE _ID=? AND _Area=? AND _Word=1",
                                  a["_Xing"],a["_ID"])
                self.assertEqual(level,r["apk_office_level"])
                self.assertEqual(23-level,r["guide_salary_rank"])
            else:
                self.assertIn(i,(3,9))
                self.assertIsNone(r["guide_salary_rank"])

    def test_map_and_services(self):
        d = self.images[3]
        w = d["apk_world"]
        m = self.one("""SELECT m.*,w._Lingshi,w._Shangling,w._Yuanli FROM apk_tablenineheaveninetyworld w
            JOIN apk_tablemap m ON w._mapid1=m._ID2 AND w._Name=m._Name WHERE w._ID=? AND w._Tian=?""",
                     w["world_id"], w["sky_id"])
        self.assertEqual([m[k] for k in ("_ID","_ID2","_Preposition","_Cost","_Name")],
                         [w[k] for k in ("map_id","map_id2","preposition","map_cost_raw","name")])
        site = d["records"][2]
        self.assertEqual(site["apk_tableheavenearthsite"],dict(self.one(
            "SELECT * FROM apk_tableheavenearthsite WHERE _AreaID=?",site["apk_area_id"])))
        self.assertEqual(d["records"][8]["apk_tablenineheavenshop"],[dict(self.one(
            "SELECT * FROM apk_tablenineheavenshop WHERE _index=? AND _mapid=1",m[k]))
            for k in ("_Lingshi","_Shangling","_Yuanli")])
