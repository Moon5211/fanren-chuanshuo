"""回查第八批实图、旧包与统计边界。正文段号按 guides.text 从 1 起算。"""
import hashlib
import json
from pathlib import Path
import sqlite3
import unittest

from tools.exploration_yield import batches, summarize
from tools.discovery import lookup
from tools.planner import Catalog


ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class Evidence8(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.encounters = {page["ordinal"]: page for page in read("research/evidence8_encounters.json")}
        cls.explore = {page["ordinal"]: page for page in read("research/evidence8_explore.json")}

    def one(self, sql, *values):
        row, = self.db.execute(sql, values)
        return row

    def test_task_join_by_independent_territory_id(self):
        routes = {r["task_id"]:r for r in Catalog().get("merit_routes")}
        self.assertEqual(len(routes),207)
        self.assertEqual(sum(r["map"] is not None for r in routes.values()),204)
        self.assertEqual(sum(bool(r["npc_ids"]) for r in routes.values()),137)
        for i,area,s in self.db.execute("SELECT _id,_name,_level FROM apk_tablethreeworldpower"):
            for offset,bonus,distinct in [(2003,1,0),(2088,3,4),(2155,5,1)]:
                r = routes[i+offset]
                self.assertEqual((r["map"],r["stars"],r["merit"]),(area,s,s+bonus))
                self.assertEqual(len(r["npc_ids"]),distinct)
                self.assertEqual(r["need_level_raw"],51+10*s if not distinct else 0)
                self.assertEqual(r["zhen_level_raw"],0)
                if distinct:
                    self.assertIsNone(r["level_name"])
                    prefix=area.replace("极乐魔界","极乐界")
                    self.assertTrue(all(n.startswith(prefix) for n in r["npc_names"]))
                else:
                    self.assertIsNone(r["guide_candidate"])
        self.assertEqual([routes[n]["map"] for n in (2223,2224,2225)],["无间炼狱","魔神界","玉皇天"])
        self.assertEqual([routes[n]["level_name"] for n in (2001,2002,2003)],["洞虚1阶","大乘1阶","洞真1阶"])

    def test_merit_candidates_are_target_specific(self):
        routes = Catalog().get("merit_routes")
        pairs = {r["task_id"]:r for r in routes if r["guide_candidate"]}
        self.assertEqual(list(sorted(pairs)),[2156,2164,2184,2189,2193,2195,2198,2201,2207,2223])
        guide = next(r for r in read("research/round4_images.json") if r["source_image"]==5)
        for n,r in pairs.items():
            v=r["guide_candidate"]
            original, = [x for x in guide["records"] if x["target"]==v["label"]]
            self.assertEqual((v["enemy_attack"],v["hp"]),(original["attack"],original["hp"]))
            self.assertIsNone(v["enemy_defense"])
            self.assertEqual(r["tasks_with_same_merit"],sum(x["merit"]==r["merit"] for x in routes))
            for hits,amount in v["mean_output_required"].items():
                self.assertAlmostEqual(int(hits)*amount,original["hp"])
        self.assertEqual(pairs[2164]["npc_ids"],[3578])
        self.assertEqual(pairs[2164]["guide_candidate"]["mean_output_required"]["50"],166000)
        self.assertFalse(any(t["guide_candidate"] for t in routes if t["role"]=="开辟小世界"))
        for name in ("始皇天8功德","玉皇天15功德","梵度天4功德"):
            item, = [r for r in lookup(ROOT,name)["matches"] if r["kind"]=="merit_routes"]
            self.assertIsNone(item["rows"][0]["value"]["guide_candidate"])
        row, = lookup(ROOT,"荣华天功德",limit=5)["matches"]
        self.assertEqual([e["value"]["merit"] for e in row["rows"]],[3,5,7])

    def paragraph(self, page, hypothesis):
        text, = self.one("SELECT text FROM guides WHERE id=?", page["guide_id"])
        return text.splitlines()[hypothesis["paragraph"] - 1]

    def test_original_sources_and_review_limits(self):
        self.assertEqual(set(self.encounters), {1, 6, 17, 24})
        self.assertEqual(set(self.explore), {6, 14})
        pages = [*self.encounters.values(), *self.explore.values()]
        self.assertEqual(len({p["sha256"] for p in pages}), 6)
        for page in pages:
            with self.subTest(file=page["file"]):
                source = self.one("""
                    SELECT ga.file,ga.source_url,a.sha256,a.width,a.height,g.url,g.author,g.edited
                    FROM guide_assets ga JOIN assets a USING(file) JOIN guides g ON g.id=ga.guide_id
                    WHERE ga.guide_id=? AND ga.ordinal=?""", page["guide_id"], page["ordinal"])
                self.assertEqual(tuple(source), (page["file"], page["image_url"], page["sha256"],
                                                *page["image_size_px"], page["source_post"],
                                                page["author"], page["post_edited_unix"]))
                self.assertEqual(hashlib.sha256((ROOT / page["file"]).read_bytes()).hexdigest(), page["sha256"])
                partial = page in self.explore.values() or page["ordinal"] == 24
                self.assertEqual(page["review"], "部分核对" if partial else "完整结构化")
                self.assertEqual(bool(page["unresolved_regions"]), partial)
                self.assertTrue(all(page[k] for k in ("scope", "image_review", "units", "unverified_mechanics")))

    def test_seed_prices_and_exchange_lots(self):
        page = self.explore[6]
        shops = {
            "左": ("神宗", "tablegodgangtreasure", 2, [750, 600, 750, 750, 900, 750]),
            "右": ("仙宗", "tablefairygangtreasure", 5, [150, 300, 600, 900, 1200, 1500, 1500]),
        }
        self.assertEqual(len(page["records"]), 13)
        for side, (sect, table, start, prices) in shops.items():
            rows = sorted((r for r in page["records"] if r["side"] == side), key=lambda r: r["row_y_px"])
            self.assertEqual([r["contribution"] for r in rows], prices)
            for index, r in enumerate(rows, start):
                self.assertEqual((r["sect"], r["quantity"], r["remaining"], r["limit"]), (sect, 1, 1, 1))
                item, name, num, cost, cap = self.one(f"""
                    SELECT t._ItemID,i._Name,t._ItemNum,t._Need,t._MaxTimes FROM apk_{table} t
                    JOIN apk_tableitem i ON i._ID=t._ItemID WHERE t._Index=?""", index)
                self.assertEqual(r["apk"], {"table": table, "index": index, "item_id": item})
                self.assertEqual((name, num, cost, cap), (r["name"], 1, f"219,{r['contribution']};", 1))
            common = page["common_offers"]
            self.assertEqual(sum(r["contribution"] for r in rows if r["name"] in common["seeds"]), common[sect])
        self.assertEqual([page["common_offers"][s] for s in ("仙宗", "神宗")], [4200, 2100])
        comparison = page["seed_comparison"]
        for route, title, item in (("direct", "四品灵植师", 68), ("indirect", "九品灵植师", 766)):
            path = comparison[route]
            seed, product, low, high, desc = self.one("""
                SELECT i._Name,l._Item,l._Min,l._Max,i._Desc FROM apk_tablelingcao l
                JOIN apk_tableitem i ON l._Seed=i._ID WHERE l._ID=?""", path["seed_table_id"])
            self.assertEqual((seed, product, [low, high]), (path["seed"], item, path["harvest"]))
            self.assertIn(title, desc)
            price, = [r["contribution"] for r in page["records"] if r["name"] == seed and r["sect"] == path["sect"]]
            self.assertEqual(path["contribution"], price)
        indirect = comparison["indirect"]
        fruit, herb = indirect["fruit_per_batch"], indirect["herb_per_batch"]
        for table, index in (("tablefairygangtreasure", 40), ("tablegodgangtreasure", 165)):
            row = self.one(f"SELECT _Need,_ItemID,_ItemNum FROM apk_{table} WHERE _Index=?", index)
            self.assertIn(f"{table}#{index}", indirect["exchange_sources"])
            self.assertEqual(tuple(row), (f"766,{fruit};", 68, herb))
        low, high = indirect["harvest"]
        self.assertEqual(sorted({n // fruit * herb for n in range(low, high + 1)}),
                         indirect["herb_if_no_starting_fruit"])

    def test_fragment_excluded_from_rate_and_published_means(self):
        page = self.explore[14]
        event, = page["records"]
        self.assertEqual((event["map"], event["event_count"]), ("元载天", 1))
        self.assertIsNone(event["automatic"])
        self.assertIs(event["eligible_for_rate"], False)
        self.assertEqual([(v["name"], v["quantity"]) for v in event["items"]],
                         [("玄铁", 17), ("陨母", 8), ("灵识碎片", 110), ("天青菊", 1)])
        for item in event["items"]:
            name, = self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", item["apk_item_id"])
            self.assertEqual(name, item["name"])
        sample_rows = list(batches(read("research/exploration_samples.json")))
        self.assertFalse(any(row["source"] == page["source_post"] for row in sample_rows))
        with self.assertRaises(ValueError):
            summarize([dict(event, source=page["source_post"])], 336)
        means = summarize(sample_rows, 336)
        index = read("data/latest.json")["indexes"]
        published = [row for p in index["exploration_summary"] for row in read("data/" + p)]
        self.assertEqual(published, [{"map": name, **stats} for name, stats in means.items()])
        for row in published:
            for stats in row["materials"].values():
                self.assertNotIn(page["source_post"], stats["sources"])

    def test_equipped_weapon_and_runes_are_distinct(self):
        page = self.encounters[6]
        item, = page["records"]
        self.assertEqual(item["item_id"], 7516)
        weapon = self.one("SELECT * FROM apk_tableweapon WHERE _ItemID=?", item["item_id"])
        self.assertEqual(dict(weapon), page["apk_check"]["tableweapon"])
        self.assertEqual((weapon["_Name"], int(weapon["_Start1"]), weapon["_Damage"], weapon["_Time"]),
                         (item["name"], item["chance_pct"], item["flat"], item["base_activations_per_battle"]))
        self.assertEqual(weapon["_Effect1"], f"29,{item['attack_pct']},1")
        realm, desc = self.one("""SELECT l._name,i._Desc FROM apk_tableitem i
            JOIN apk_tablelevel l ON i._Level=l._level WHERE i._ID=?""", item["item_id"])
        self.assertEqual((realm, desc), (item["requires"], page["apk_check"]["tableitem_desc"]))
        self.assertEqual(item["runes"], dict(element_bonus_pct=29, element_bonus_flat=4099, ignore_metal_resistance=5955))
        for code, text in zip(page["apk_check"]["tableqiwen_types_in_display_order"],
                              ("金伤害提高百分比", "金伤害提高固定", "无视金抗"), strict=True):
            word, = self.one("SELECT DISTINCT _Word FROM apk_tableqiwen WHERE _Type=?", code)
            self.assertEqual(word, text)

    def test_office_gate_is_not_raw_level_or_gain(self):
        page = self.encounters[17]
        challenge, appoint, gate, change, reward, transfer = page["records"]
        self.assertEqual((challenge["period_game_years"], challenge["max_challenges"]), (100, 1))
        self.assertIsNone(challenge["gain"])
        self.assertIsNone(appoint["cap"])
        self.assertEqual(gate["requires_office"], "大帝")
        self.assertEqual(gate["allowed_heaven"], ["本重天", "势力等级更高天域"])
        self.assertEqual(change["transfer_between_qualifying_offices"], "保留帝君之位")
        self.assertIs(reward["can_reclaim_when_switching_within_period"], False)
        self.assertEqual((transfer["all_challengers_conquest_after"], transfer["wish_power_reward"]), (0, 0))
        self.assertIn("每天挑战一次", self.paragraph(page, page["guide_hypotheses"][0]))
        row = self.one("""SELECT w._Tian,w._Master world_master,h._Master heaven_master,
              w._level world_level,h._level heaven_level,w._Degree world_degree,h._Degree heaven_degree
              FROM apk_tablenineheaveninetyworld w JOIN apk_tablenineheaven h ON w._Tian=h._ID WHERE w._ID=1""")
        self.assertEqual(dict(row), page["apk_check"]["sample"])

    def test_reduction_scenario_is_not_a_confirmed_threshold(self):
        page = self.encounters[1]
        gate, *effects = page["records"]
        self.assertEqual((gate["period_game_years"], gate["max_challenges"], gate["cost_wish_power"],
                          gate["snapshot_power_pct"]), (100, 1, 1000, 80))
        self.assertEqual([(x["reduction_pct"], x["cap_pct"]) for x in effects], [(3, 30), (5, 15), (5, 20)])
        npc = self.one("SELECT * FROM apk_tablenpc WHERE _name=?", gate["target"])
        self.assertEqual(dict(npc), page["apk_check"]["npc_by_name"])
        heaven = self.one("SELECT _ID,_Name FROM apk_tablenineheaven WHERE _Name='元灵天'")
        self.assertEqual(dict(heaven), page["apk_check"]["heaven"])
        requirement, estimate, claim = page["guide_hypotheses"]
        for h, phrase in ((requirement, "元灵天"), (estimate, "300w攻击"), (claim, "135w防御")):
            self.assertIn(phrase, self.paragraph(page, h))
        cap = sum(x["cap_pct"] for x in effects)
        self.assertEqual(cap, claim["claimed_max_reduction_pct"])
        projected = estimate["attack_estimate"] * (100 - cap) // 100
        self.assertEqual(projected, claim["conditional_attack_at_cap"])
        self.assertEqual((projected, claim["claimed_min_defense"]), (1050000, 1350000))
        self.assertNotIn("attack", gate)

    def test_secret_place_realm_and_discovery_state(self):
        rows = self.encounters[24]["records"]
        self.assertEqual([x["name"] for x in rows], ["云梦泽", "古剑冢", "黑水湖"])
        self.assertEqual([x["snapshot_explorations_left"] for x in rows], [0, 0, 1])
        self.assertEqual([x["challenge_required_before_exploration"] for x in rows], [None, None, True])
        for r in rows:
            actual = self.one("""SELECT s._ID,s._MapID,s._Level,l._name,s._Name2 FROM apk_tablesecretplace s
                JOIN apk_tablelevel l ON l._level=s._Level WHERE s._Name=?""", r["name"])
            self.assertEqual(tuple(actual), (r["apk_id"], r["apk_map_id"], r["apk_level"], r["realm"],
                                             f"{r['owner']}洞府-{r['apk_venue']}"))
            self.assertEqual(r["discovered_venue"], r["apk_venue"] if r["discovered_in_snapshot"] else None)
        self.assertFalse(rows[2]["discovered_in_snapshot"])
