"""第八批修炼图与九重天总图。按游戏内字段复算，分图不重复计样本。"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import sqlite3
import unittest


ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / "research" / f"{name}.json").read_text(encoding="utf-8"))


def pairs(raw):
    return [tuple(map(int, term.split(","))) for term in raw.strip(";").split(";")]


class Support8(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.training = {r["ordinal"]: r for r in read("evidence8_training")}
        cls.heavens = {r["ordinal"]: r for r in read("variants8_heavens")}
        cls.charts = {r["source_image"]: r for r in read("core_verified")}
        cls.wages = cls.charts[26]
        cls.rulers = next(r["records"] for r in read("round4_images") if r["source_image"] == 32)

    def one(self, sql, *args):
        row, = self.db.execute(sql, args)
        return row

    def item(self, item_id):
        return self.one("SELECT _Name,_Desc FROM apk_tableitem WHERE _ID=?", item_id)

    def test_training_pages_and_post_paragraphs(self):
        self.assertEqual({i: len(p["records"]) for i, p in self.training.items()},
                         {6: 12, 7: 3, 17: 2, 27: 12, 28: 9, 29: 15})
        self.assertEqual({i for i, p in self.training.items() if p["review"] == "部分核对"}, {6, 7, 28})
        lines, = self.one("SELECT text FROM guides WHERE id=385812935169018213")
        for page in self.training.values():
            self.assertEqual(str(page["guide_id"]), "385812935169018213")
            for ref in page["post_locations"]:
                text, = self.one("SELECT text FROM paragraphs WHERE guide_id=? AND paragraph_index=?",
                                 page["guide_id"], ref["paragraphs_index"])
                self.assertEqual(lines.splitlines()[ref["guides_text_line_1based"] - 1], text)
        self.assertIn("金丹开放门派藏经阁", lines.splitlines()[self.training[27]["conflict"]["post_paragraph"] - 1])
        self.assertIn("真传弟子后开放讲道堂", lines.splitlines()[self.training[28]["apk_check"]["post_paragraph"] - 1])

    def test_bookshop_one_time_xp_and_obscured_prices(self):
        page = self.training[6]
        rows, totals = page["records"], page["summary"]
        for r in rows[:8]:
            a = r["apk"]
            book = self.one("""SELECT d._Name,d._ItemID,d._Exp,d._Level,l._name FROM apk_tabledaoshu d
                JOIN apk_tablelevel l ON l._level=d._Level WHERE d._ID=?""", a["book_id"])
            self.assertEqual(book, (r["name"], a["item_id"], a["once_xp"], a["level_id"], a["realm"]))
            self.assertIn(f"修为{a['once_xp']}点", self.item(a["item_id"])[1])
        self.assertEqual(self.item(rows[8]["apk"]["item_id"])[0], rows[8]["name"])
        self.assertTrue(all(r["price"] is None and r["name"] is None for r in rows[9:]))
        selected = [r for r in rows if r["marked"]]
        self.assertEqual(len(selected), 6)
        self.assertEqual(sum(r["price"] for r in selected), totals["marked_price"])
        self.assertEqual(totals["marked_price"] - page["state"]["spirit_stones"], 163)
        self.assertEqual(sum(r["apk"]["once_xp"] for r in selected), totals["marked_once_xp_if_all_unlearned"])
        self.assertTrue(all(r["learned"] for r in selected))
        self.assertEqual(totals["new_xp_from_marked_already_learned"], 0)

    def test_wine_recipe_drinking_gate_and_practice_scaling(self):
        page = self.training[7]
        check, state = page["apk_check"], page["state"]
        name, cost, rank, normal, special = self.one("""SELECT f._Name,f._Cost,w._name,f._Reward1,f._Reward4
            FROM apk_tablewineformula f JOIN apk_tablewinemaker w ON w._quality=f._Level WHERE f._ID=?""",
            check["formula"]["_ID"])
        self.assertEqual((name, rank, normal, special), (state["name"], check["learn_requires"],
                         check["formula"]["_Reward1"], check["formula"]["_Reward4"]))
        self.assertEqual(pairs(cost), [(r["item_id"], r["required"]) for r in page["records"]])
        for r in page["records"]:
            self.assertEqual(self.item(r["item_id"])[0], r["name"])
            self.assertEqual(max(0, r["required"] - r["owned"]), r["short"])
        self.assertEqual([r["short"] for r in page["records"]], [1, 0, 0])
        self.assertIn(rank + "方可学习", self.item(check["recipe_item"])[1])
        desc = self.item(normal)[1]
        self.assertIn(f"{state['years']}年内修炼速度提高{state['speed']}点", desc)
        self.assertIn(check["drink_realm"].removesuffix("1阶") + "期方可饮用", desc)
        for stat, count in check["after_normal_only"].items():
            self.assertIn(f"{stat.removeprefix('机缘')}{count}点", desc)
        practice = self.training[17]
        a, b = practice["records"]
        check = practice["apk_check"]
        self.assertEqual(self.one("""SELECT p._ZhenName,p._Effect,d._Name,l._name FROM apk_tablegangpractice p
            JOIN apk_tablegangduty d ON d._Level=p._Level JOIN apk_tablelevel l ON l._level=d._Need1
            WHERE p._Level=?""", check["practice"]["_Level"]),
            (a["name"], 10*a["extra_multiplier"], practice["state"]["position"], check["duty_realm"]))
        self.assertEqual(self.one("SELECT _Name,_MinAttack FROM apk_tableitem WHERE _ID=?", check["talisman_item_id"]),
                         (b["name"], 10*b["extra_multiplier"]))
        self.assertIsNone(practice["state"]["cost_stones"])

    def test_sect_role_conflict_and_contribution_shortfalls(self):
        page = self.training[27]
        self.assertEqual(page["state"]["header_min_role"], "真传弟子")
        self.assertIn("真传及以上", page["conflict"]["header"])
        self.assertEqual(Counter(r["role"] for r in page["records"]), {"核心弟子": 8, "真传弟子": 4})
        for role in page["apk_check"]["roles"]:
            self.assertEqual(self.one("""SELECT d._Name,d._Need2,l._name FROM apk_tablegangduty d
                JOIN apk_tablelevel l ON l._level=d._Need1 WHERE d._Level=?""", role["id"]),
                (role["name"], role["contribution"], role["realm"]))
        for r in page["records"]:
            a = r["apk"]
            actual = self.one("""SELECT x._ItemID,x._Level,x._Need,d._Name,g._ID,g._Name,g._Level,g._Effect
                FROM apk_tablegangxt x JOIN apk_tablegongfa g ON x._ItemID=g._ItemID
                JOIN apk_tablegangduty d ON x._Level=d._Level WHERE x._ID=?""", a["id"])
            self.assertEqual(actual, (a["item_id"], a["role_id"], r["contribution"], r["role"],
                                      a["skill_id"], r["name"], r["stars"], a["effect"]))
            self.assertIn(f"基础效果为：{a['base']}点", self.item(a["item_id"])[1])
            self.assertEqual(r["price_gap"], r["contribution"] - page["state"]["balance"])
        self.assertEqual(min(r["price_gap"] for r in page["records"]), 345)
        self.assertEqual(page["state"]["visible_purchasable_by_balance"], 0)

    def test_lecture_reservations_and_unidentified_log(self):
        page = self.training[28]
        rows = page["records"]
        self.assertEqual(Counter(r["kind"] for r in rows), {"预约": 3, "日志": 5, "日志残行": 1})
        self.assertEqual([r["column"] for r in rows if r.get("booked")], [page["state"]["selected_column"]])
        for r in rows:
            if r["kind"] == "日志残行":
                self.assertIsNone(r["name"])
                candidates = self.db.execute("SELECT _ID,_Name FROM apk_tablegangjiangdao WHERE _Word2 LIKE ? ORDER BY _ID",
                                             (f"%机缘{r['opportunity_stat']}提高了：{r['points']}点%",))
                self.assertEqual([dict(id=i, name=n) for i, n in candidates],
                                 page["apk_check"]["incomplete_attack_210_candidates"])
                self.assertEqual(len(page["apk_check"]["incomplete_attack_210_candidates"]), 2)
                continue
            a = r.get("apk", r)
            speaker, intro, reward = self.one("SELECT _Name,_Word1,_Word2 FROM apk_tablegangjiangdao WHERE _ID=?",
                                             a.get("id", r.get("apk_id")))
            self.assertEqual(speaker, r["name"])
            self.assertIn(f"《{r['skill']}》", intro)
            self.assertIn(f"机缘{a['opportunity_stat']}提高了：{a.get('points_if_template', r.get('points'))}点", reward)

    def test_garden_timers_growth_and_book_progress(self):
        page = self.training[29]
        plots = [r for r in page["records"] if r["kind"] == "药田"]
        assistants = [r for r in page["records"] if r["kind"] == "药童"]
        book, = [r for r in page["records"] if r["kind"] == "典籍"]
        garden, skill = page["state"]["garden"], page["state"]["cultivation"]
        check, calc = page["apk_check"], page["calculations"]
        chart, = [r for r in self.charts[50]["records"] if r["level"] == garden["level"]]
        self.assertEqual(self.one("SELECT _Number,_Yaotong FROM apk_tableherbalgarden WHERE _ID=?", garden["level"]),
                         (chart["plots"], chart["attendants"]))
        self.assertEqual((len(plots), len(assistants)), (chart["plots"], chart["attendants"]))
        for r in plots:
            hours, minutes, seconds = map(int, r["countdown"].split(":"))
            self.assertEqual(r["seconds"], 3600*hours + 60*minutes + seconds)
            self.assertEqual((r["item_id"], r["name"]), (check["plant"]["_Item"], check["plant"]["_Name"]))
        plant = check["plant"]
        self.assertEqual(self.one("""SELECT p._Name,p._Item,p._Seed,t._name FROM apk_tablelingcao p
            JOIN apk_tableherbaltitle t ON p._Need=t._quality WHERE p._ID=?""", plant["_ID"]),
            (plant["_Name"], plant["_Item"], plant["_Seed"], plant["required_title"]))
        self.assertEqual(sum(r["yield_pct"] for r in assistants), calc["attendant_sum_pct"])
        self.assertEqual(calc["attendant_sum_pct"] + skill["yield_pct"], garden["yield_pct"])
        self.assertEqual(skill["years_saved"], garden["years_saved"])
        self.assertEqual(self.one("SELECT _ItemID,_Proficiency,_Effect2 FROM apk_tableherbalbook WHERE _ID=?",
                                  book["book_id"]), (book["item_id"], book["proficiency_each"], book["yield_pct_when_mastered"]))
        gap = skill["next_proficiency"] - skill["proficiency"]
        gain = (book["progress_cap"] - book["progress"]) * book["proficiency_each"]
        self.assertEqual((gap, gain, gap-gain), (calc["proficiency_gap"], calc["first_ten_proficiency_if_constant"],
                                                 calc["gap_after_ten_if_constant"]))
        entry = check["entry"]
        cost, = self.one("SELECT _Need FROM apk_tablegangtreasure WHERE _ItemID=?", entry["offer"]["_ItemID"])
        self.assertEqual(pairs(cost), [(219, entry["contribution"])])

    def test_heavens_references_identify_two_charts_and_four_crops(self):
        self.assertEqual({i: r["source_image"] for i, r in self.heavens.items()},
                         {16: 32, 19: 26, 20: 26, 23: 26, 24: 26, 29: 26})
        parts = self.heavens[29]["apk_check"]["wage_sections"]
        self.assertEqual(parts, [19, 20, 23, 24])
        for i, page in self.heavens.items():
            self.assertFalse(page["independent_sample"])
            self.assertEqual(page["full_chart"], i not in parts)
            self.assertEqual(page["equivalent"], i not in parts)
            self.assertEqual((page["canonical"],), self.one("SELECT file FROM images WHERE id=?", page["source_image"]))
            self.assertEqual((page["file"],), self.one("SELECT file FROM guide_assets WHERE guide_id=? AND ordinal=?",
                                                       706625801080015931, i))
            if i in parts:
                self.assertEqual(page["alignment"]["guide_ordinal"], 29)
                self.assertEqual(page["canonical_asset"], self.heavens[29]["canonical_asset"])

    def test_fruit_duration_is_not_the_fruit_name_or_permanent_stats(self):
        check = self.heavens[23]["apk_check"]
        fruit = self.wages["heavenly_fruit"]
        self.assertEqual((check["id_inclusive"], check["matches"], len(fruit)), ([13659, 13668], 10, 10))
        for i, prefix in enumerate(["百", "二百", "三百", "四百", "五百", "六百", "七百", "八百", "九百", "千"], 1):
            name, desc = self.item(13658+i)
            f = fruit[i-1]
            self.assertEqual(name, prefix + "年九天神果")
            self.assertEqual((f["reign_years"], f["buff_years"], f["rate_multiple"]), (i*100, i, 2))
            self.assertEqual(desc, f"服用后可在{f['buff_years']}年内提高自身修炼速度{f['rate_multiple']}倍，"
                             f"并永久增加自身防御{f['defense']}点，攻击{f['attack']}点，生命{f['hp']}点。")
        text, = self.one("SELECT text FROM guides WHERE id=?", self.heavens[23]["guide_id"])
        self.assertIn("1重天大帝可以孕育二百年神果", text.splitlines()[46])

    def test_world_qi_by_tian_and_sid_and_two_name_conflicts(self):
        by_heaven = defaultdict(list)
        for r in self.rulers:
            if r["role"] == "大帝":
                by_heaven[r["stars"]].append(r)
        conflicts, hits = [], 0
        query = """SELECT w._ID,w._Tian,w._SID,w._Qi,w._Master,h._Name FROM apk_tablenineheaveninetyworld w
                   JOIN apk_tablenineheaven h ON w._Tian=h._ID ORDER BY w._Tian,w._SID"""
        speeds = defaultdict(list)
        for world, star, sid, qi, master, area in self.db.execute(query):
            self.assertEqual(sid, len(speeds[star])+1)
            speeds[star].append(qi)
            self.assertEqual(qi, 30000 + 5000*(star-1) + 500*(sid-1))
            r = by_heaven[star][sid-1]
            self.assertEqual((r["map"], r.get("apk_name", r["name"])), (area, master))
            if r["name"] != master:
                conflicts.append(dict(world_id=world, chart=r["name"], apk=master))
            else:
                hits += 1
        identity = self.heavens[16]["apk_check"]
        self.assertEqual((hits, conflicts), (identity["world_name_matches"], identity["world_name_conflicts"]))
        self.assertEqual((hits, [r["world_id"] for r in conflicts]), (88, [53, 71]))
        check = self.heavens[20]["apk_check"]
        self.assertEqual((sum(map(len, speeds.values())), len(speeds)), (check["matches"], check["range_matches"]))
        self.assertEqual(len(self.wages["emperors"]), 9)
        for r in self.wages["emperors"]:
            self.assertEqual(speeds[r["stars"]], list(range(r["speed_min"], r["speed_max"]+1, 500)))
        self.assertEqual(self.one("""SELECT COUNT(*) FROM apk_tablenineheaveninetyworld w
            JOIN apk_tablenpc n ON w._Master=n._name"""), (0,))

    def test_monarch_rewards_have_six_materials_and_no_wish_power(self):
        check = self.heavens[24]["apk_check"]
        for i in (19, 24):
            for name, item in self.heavens[i]["apk_check"]["item_ids"].items():
                self.assertEqual(self.item(item)[0], name)
        rulers = {r["stars"]: r for r in self.rulers if r["role"] == "帝君"}
        bosses = {r["target"]: r for r in self.charts[5]["records"]}
        rows = list(self.db.execute("""SELECT h._ID,h._Master,h._Dailyreward,n._npcid FROM apk_tablenineheaven h
            JOIN apk_tablenpc n ON n._name=h._Master ORDER BY h._ID"""))
        self.assertEqual((len(rows), check["matches"], len(rulers)), (9, 9, 9))
        self.assertEqual(check["material_ids"], list(range(13146, 13152)))
        for i, master, raw, npc in rows:
            r = self.wages["monarchs"][i-1]
            self.assertEqual((master, npc), (r["title"], 13350+i))
            self.assertEqual(bosses[rulers[i]["name"]]["attack"], rulers[i]["attack_display"] * 10000)
            expected = {13163: r["heavenly_artifacts"], 31: r["seventh_gold_pills"], 212: r["fire_marrow"]}
            expected.update(dict.fromkeys(check["material_ids"], r["technique_material"]))
            self.assertCountEqual(pairs(raw), expected.items())
        rules, = [p for p in read("evidence8_encounters") if p["ordinal"] == 17]
        self.assertEqual(rules["guide_id"], self.heavens[24]["guide_id"])
        claim, = [r for r in rules["records"] if r["name"] == "帝君领奖"]
        self.assertEqual((claim["period_game_years"], claim["max_claims"]), (100, 1))
        self.assertIs(claim["can_reclaim_when_switching_within_period"], False)

    def test_three_world_speed_uses_sorted_values_within_star_tiers(self):
        tiers = defaultdict(list)
        for stars, speed in self.db.execute("SELECT _level,_Qiyun FROM apk_tablethreeworldpower"):
            tiers[stars].append(speed)
        self.assertEqual((len(tiers), sum(map(len, tiers.values()))), (9, 67))
        for r in self.wages["records"]:
            self.assertEqual(sorted(tiers[r["stars"]]), list(range(r["speed_min"], r["speed_max"]+1, 500)))
        self.assertEqual(dict(self.db.execute("SELECT _name,_Qiyun FROM apk_tablethreeworldpower WHERE _level=9")),
                         {"无间炼狱": 37000, "魔神界": 37500, "玉皇天": 38000})
