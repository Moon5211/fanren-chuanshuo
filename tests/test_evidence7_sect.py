"""仙宗攻略原图及 APK 交叉校验，独立于导出后的待审队列。"""
import hashlib
import json
import math
import re
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = "693485218966798504"


class SectEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only=ON")
        cls.images = json.loads((ROOT / "research/evidence7_sect.json").read_text("utf-8"))
        cls.photos = {x["ordinal"]: x for x in cls.images}

    def records(self, n):
        return self.photos[n]["records"]

    def one(self, sql, key):
        row = self.db.execute(sql, (key,)).fetchone()
        self.assertIsNotNone(row, key)
        return row

    def test_sources(self):
        sources = self.db.execute("""
            SELECT g.ordinal,g.file,a.sha256,g.source_url,s.author,s.url,s.edited
            FROM guide_assets g JOIN assets a USING(file) JOIN guides s ON g.guide_id=s.id
            WHERE g.guide_id=? ORDER BY g.ordinal""", (GUIDE,)).fetchall()
        self.assertEqual((len(sources), len(self.images), len(self.photos)), (27, 27, 27))
        self.assertEqual(sum(len(x["records"]) for x in self.images), 526)
        partial = {1, 2, 6, 11, 14, 15, 17, 19, 27}
        for source, img in zip(sources, self.images):
            self.assertEqual(img["guide_id"], GUIDE)
            self.assertEqual(tuple(source), tuple(img[k] for k in (
                "ordinal", "file", "sha256", "image_url", "author", "source_post", "post_edited_unix")))
            self.assertEqual(hashlib.sha256((ROOT / source["file"]).read_bytes()).hexdigest(), img["sha256"])
            self.assertIn("version", img)
            for key in ("title", "units", "scope", "image_review", "confidence", "records"):
                self.assertTrue(img[key])
            self.assertTrue(all(isinstance(x, dict) and x for x in img["records"]))
            self.assertEqual(bool(img["unresolved_regions"]), img["ordinal"] in partial)
            self.assertEqual(img["review"], "部分字段已核对" if img["ordinal"] in partial else "完整结构化")

    def test_merit_and_officers(self):
        tasks = self.records(2)[1:] + self.records(25)
        self.assertEqual([x["task_id"] for x in tasks], [2001, 2004, 2089, 2156, 2156])
        for x in tasks:
            t = self.one("SELECT * FROM apk_tablethreeworldgongcaodian WHERE _TaskID=?", x["task_id"])
            self.assertEqual((x["name"], x["merit"], x["level_id"]),
                             (t["_Title"], t["_Merit"], t["_NeedLevel"] or None))
            if not x["level_id"]:
                self.assertEqual(x["requirement"], "战胜所有敌人")
                self.assertEqual(len(t["_Npcs"].rstrip(";").split(";")), {2089: 7, 2156: 9}[x["task_id"]])
            if "seconds" in x:
                h, m, s = map(int, x["display_time"].split(":"))
                self.assertEqual(x["seconds"], 3600*h + 60*m + s)
        self.assertEqual({x["apk_id"] for x in self.records(19)}, set(range(1, 11)))
        for x in self.records(19):
            row = self.one("SELECT * FROM apk_tablethreeworldofficer WHERE _id=?", x["apk_id"])
            self.assertEqual((row["_mapid"], row["_Title"], row["_Merit"]), (1011, x["title"], x["apk_merit"]))
            self.assertEqual(x["difference"], x["per_century"] - row["_Merit"])
            self.assertEqual(x["difference"], 1)

    def test_haotian_budget(self):
        state, plan = self.photos[21]["state"], self.photos[21]["apk_comparison"]
        self.assertEqual(self.one("SELECT _name FROM apk_tablegang WHERE _id=?", state["gang_id"])[0], state["name"])
        duty = self.one("SELECT * FROM apk_tablefairygangduty WHERE _Level=?", state["rank_id"] + 1)
        self.assertEqual((duty["_Name"], duty["_Need1"], duty["_Need2"]),
                         (plan["next_rank"], plan["realm_id"], plan["required"]))
        token = self.one("SELECT * FROM apk_tablefairygangtreasure WHERE _ItemID=?", plan["token_id"])
        self.assertEqual((token["_ItemNum"], token["_Need"], token["_MaxTimes"]), (1, "219,500;", 3))
        cost = int(token["_Need"].rstrip(";").split(",")[1])
        balance = state["contribution"]
        self.assertEqual((plan["token_cost"], plan["token_gap"], plan["gap"], plan["reserve_and_one_gap"]),
                         (cost, cost-balance, duty["_Need2"]-balance, duty["_Need2"]+cost-balance))

    def test_ruins_pattern_and_path(self):
        tiles = self.records(12)
        match = self.photos[12]["apk_match"]
        self.assertEqual([x["pos"] for x in tiles], list(range(1, 51)))
        signature = {x["pos"]: x["apk_code"] for x in tiles if x["landmark"]}
        self.assertEqual(len(signature), 9)
        candidates = []
        for rid, raw in self.db.execute("SELECT _ID,_Map FROM apk_tablefairygangruins"):
            parsed = [tuple(map(int, triple.split(","))) for triple in raw.strip(";").split(";")]
            if {p: code for p, code, _ in parsed if code != 1} == signature:
                candidates.append(rid)
                self.assertEqual(sorted(parsed), [(x["pos"], x["apk_code"], x["apk_variant"]) for x in tiles])
        self.assertEqual(candidates, [1])
        self.assertEqual(match["ruins_id"], 1)
        rewards = dict(self.db.execute("SELECT _Place,_Name FROM apk_tablefairygangruinsreward WHERE _Ruins=1"))
        self.assertEqual(rewards, {x["apk_code"]: x["landmark"] for x in tiles if x["apk_code"] not in (0, 1, 6)})
        path = [match["entry"]] + match["blue_route"]
        self.assertEqual(signature[path[0]], 0)
        self.assertEqual(len(path)-1, match["edges_including_entry"])
        for order, (a, b) in enumerate(zip(path, path[1:]), 1):
            self.assertEqual(tiles[b-1]["blue_order"], order)
            near = self.one("SELECT _Near FROM apk_tablefairygangruinspos WHERE _ID=?", a)[0]
            self.assertIn(str(b), near.split(";"))

    def test_skills(self):
        for x in self.records(16):
            job = {"tablefairygangelixirs": "pharmacist", "tablefairygangforging": "mixer"}[x["table"]]
            row = self.one(f"""SELECT a._Name,a._Skill,a._Cost,p._name,d._Name
                FROM apk_{x['table']} a JOIN apk_table{job} p ON p._quality=a._Level
                JOIN apk_tablefairygangduty d ON d._Level=a._Job WHERE a._ID=?""", x["id"])
            self.assertEqual(tuple(row), (x["name"], x["required_proficiency"], x["cost"],
                                          x["profession"], x["required_role"]))
            self.assertEqual(x["shortfall_if_unlearned"], max(0, x["cost"] - x["balance"]))

    def test_manuals(self):
        base = {}
        for x in self.records(3):
            row = self.one("""SELECT g._Name,g._Level,g._ItemID,i._Desc FROM apk_tablegongfa g
                JOIN apk_tableitem i ON i._ID=g._ItemID WHERE g._ID=?""", x["gongfa_id"])
            self.assertEqual(tuple(row)[:3], (x["name"], x["stars"], x["item_id"]))
            value = int(re.search(r"(?:初始|基础)效果为：?([0-9]+)", row[3])[1])
            base[x["gongfa_id"]] = value
            self.assertEqual((x["apk_initial"], x["conflict"]), (value, value != x["initial"]))
            self.assertEqual((x["attribute"], x["running"]), (10*x["initial"], 50*x["initial"]))
        self.assertEqual([x["name"] for x in self.records(3) if x["conflict"]], ["天师心法"])
        for x in self.records(4):
            self.assertEqual(x["before_bonus"], x["defence"] - x["bonus"])
            self.assertEqual(x["before_bonus"], x["layer"] * base[x["gongfa_id"]])

    def test_fields_and_essence(self):
        fields = self.records(7)
        self.assertEqual(len(fields), 195)
        for x in fields:
            element = dict(zip("金木水火土", ("gold", "wood", "water", "fire", "earth")))[x["element"]]
            table = "tablethreeworldtourspirtfield" + element
            self.assertEqual(x["apk_table"], table)
            row = self.one(f"SELECT _Level,_Place FROM apk_{table} WHERE _ID=?", x["apk_id"])
            self.assertEqual(tuple(row), (x["grade"], f"{x['map_id']},{x['position']};"))
            region = self.one("SELECT _name FROM apk_tablemap WHERE _id=?", x["map_id"])[0]
            branch, stem = divmod(x["position"] - 1, 10)
            expected = region + "甲乙丙丁戊己庚辛壬癸"[stem] + "子丑寅卯辰巳午未申酉戌亥"[branch] + "域"
            self.assertEqual(x["conflict"], expected != x["location"])
            if x["conflict"]:
                self.assertEqual((x["element"], x["row"], expected), ("火", 24, "元载天西域癸巳域"))
        self.assertEqual([x["location"] for x in fields if x["conflict"]], ["元载西域癸巳域（水）"])
        conflicts = [x for x in self.records(10) if x.get("value_conflict")]
        self.assertEqual([(x["points"], x["apk_points"]) for x in conflicts], [(300, 800)])
        self.assertIn("暴击800点", self.one("SELECT _Desc FROM apk_tableitem WHERE _ID=?", conflicts[0]["same_grade_item"])[0])

    def test_resources_and_times(self):
        x = self.records(22)[0]
        cost = self.one("SELECT _cost FROM apk_tablewudaobei WHERE _ID=?", x["apk_cost_match"])[0]
        self.assertEqual(cost, x["cost"])
        self.assertEqual(divmod(x["fragments"], cost), (x["affordable"], x["left"]))
        self.assertEqual(2*cost-x["fragments"], x["missing_for_second"])
        state = self.photos[26]["state"]
        self.assertEqual(state["capacity"]-state["blood"], state["gap"])
        self.assertEqual([math.ceil(state["gap"]/state[k]) for k in ("max_gain", "min_gain")],
                         [state["min_ticks"], state["max_ticks"]])
        times = self.records(27)
        self.assertEqual([b["seconds"]-a["seconds"] for a, b in zip(times, times[1:])],
                         [x["delta_seconds"] for x in times[1:]])


if __name__ == "__main__":
    unittest.main()
