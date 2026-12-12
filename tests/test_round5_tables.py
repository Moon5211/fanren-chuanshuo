"""Validate source alignment, denominators and actual transaction costs."""
import hashlib
import itertools
import json
import re
import sqlite3
import unittest
from decimal import Decimal

from tools.round5_tables import ROOT, DUTIES, REVIEWED_TABLES, optimize_secrets, score_fate


def read(name):
    return json.loads((ROOT / "research" / name).read_text(encoding="utf-8"))


def parse_xp(label):
    """Parse displayed prices without pretending the last rounded digits are exact."""
    rest = label.replace(",", "")
    result = 0
    for unit, factor in (("兆", 10**12), ("亿", 10**8), ("万", 10**4)):
        if unit in rest:
            value, rest = rest.split(unit)
            result += Decimal(value) * factor
    return int(result + Decimal(rest or "0"))


class SourceChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.core = {tb["source_image"]: tb for tb in read("round5_tables.json")}
        cls.extra = read("round5_extra_tables.json")
        cls.paid = cls.extra[0]
        cls.latest = {r["row"]: r for r in cls.paid["records"]}

    def one(self, query, *args):
        row, = self.db.execute(query, args)
        return row

    def test_sources_and_verified_copy_links(self):
        self.assertEqual({k: len(t["records"]) for k, t in self.core.items()},
                         {1: 302, 7: 64, 10: 145, 25: 71, 28: 98, 30: 9})
        for tb in [*self.core.values(), *self.extra]:
            if "source_image" in tb:
                file = next((ROOT / "images").glob(f"{tb['source_image']:02}.*"))
                digest = tb["source_sha256"]
            else:
                file, digest = ROOT / tb["file"], tb["sha256"]
            self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(), digest)
            self.assertEqual(tb["review"], "完整结构化")
            self.assertFalse(tb["unresolved_regions"])
            for key in ("scope", "units", "image_review", "confidence"):
                self.assertTrue(tb[key])
            source = tb["source_post"]
            self.assertTrue(self.db.execute(
                "SELECT 1 FROM guide_assets g JOIN assets a USING(file) "
                "JOIN guides s ON s.id=g.guide_id WHERE s.url=? AND a.sha256=?",
                (source, digest)).fetchone())
        copies = read("round5_duplicate_proof.json")
        self.assertEqual({r["source_image"] for r in copies}, {7, 10, 25, 28, 30})
        for proof in copies:
            self.assertEqual(proof["canonical_sha256"], self.core[proof["source_image"]]["source_sha256"])
            for name in ("canonical", "canonical_asset", "file"):
                digest = hashlib.sha256((ROOT / proof[name]).read_bytes()).hexdigest()
                self.assertEqual(digest, proof["sha256" if name == "file" else "canonical_sha256"])
        reviewed = {r["table"] for r in REVIEWED_TABLES if r["finding"]}
        self.assertEqual(len(reviewed), len(REVIEWED_TABLES))
        self.assertLessEqual(reviewed, {row[0] for row in self.db.execute("SELECT source_table FROM apk_catalog")})

    def test_unlock_grid_and_roles(self):
        sheet = self.core[1]
        occupied = set()
        for r in sheet["records"]:
            for row in range(r["row"], r["row"] + r.get("row_span", 1)):
                for col in range(r["col"], r["col"] + r.get("col_span", 1)):
                    self.assertTrue(1 <= row <= 30 and 1 <= col <= 28)
                    self.assertNotIn((row, col), occupied)
                    occupied.add((row, col))
            if "apk_duty_id" in r:
                sect = {"凡宗": "gang", "仙宗": "fairygang", "神宗": "godgang"}[r["value"][:2]]
                d = self.one(f"SELECT d.*, l._Name AS realm FROM apk_table{sect}duty d "
                             "JOIN apk_tablelevel l ON d._Need1=l._Level WHERE d._Level=?", r["apk_duty_id"])
                self.assertEqual(r["apk_threshold"], d["realm"])
                self.assertEqual(r["apk_required_contribution"], d["_Need2"])
                self.assertEqual(r["apk_required_positions"], [int(k) for k in d["_Need3"].split(";") if k])
            if "apk_world_id" in r:
                fields = self.one("SELECT _Name1,_NPC1,_NPC2 FROM apk_tabledemonworld WHERE _ID=?",
                                  r["apk_world_id"])
                self.assertEqual(tuple(fields), (r["value"], r["guardian_id"], r["king_id"]))
            if "apk_npc_id" in r:
                self.assertEqual(r["apk_npc_name"], self.one(
                    "SELECT _name FROM apk_tablenpc WHERE _npcid=?", r["apk_npc_id"])[0])
            if "stars" in r:
                self.assertEqual(self.one("SELECT _Name FROM apk_tablelevel WHERE _Level=("
                                         "SELECT _Level FROM apk_tablewudaobei WHERE _Star=?)",
                                         r["stars"])[0], r["apk_threshold"])
        self.assertEqual(len(occupied), 526)
        self.assertEqual(sum(r["value"] == "珍宝阁二层" for r in sheet["records"]), 2)
        self.assertEqual(len(sheet["shop_thresholds"]), 10)
        for r in sheet["shop_thresholds"]:
            self.assertEqual(tuple(self.one("SELECT _name,_needlevel,_chongz FROM apk_tableshop WHERE _index=?",
                                            r["index"])), (r["name"], r["level_id"], r["recharge"]))

    def test_2026_priority_dedup_and_conflicts(self):
        self.assertEqual(set(self.latest), set(range(1, 73)) - {43})
        self.assertEqual(self.latest[33]["also_at_row"], 43)
        old = self.core[7]["records"]
        self.assertEqual(old[31]["price"]["per_attempt"], 5)
        self.assertEqual(self.latest[36]["price"]["per_attempt"], 10)
        self.assertEqual(self.latest[36]["effect"]["每日限购次数"], 2)
        self.assertEqual(old[2]["effect"]["图示运转修速"], 10550)
        self.assertEqual(self.latest[22]["effect"]["每日天道法制"], 5400)
        self.assertEqual(self.latest[22]["apk"]["per_book"]["每百年对应儒道心得"], 540)
        self.assertEqual(self.latest[24]["effect"]["合计修速"], 3000)
        self.assertEqual(self.latest[24]["apk"]["match"], "候选")
        self.assertEqual(self.latest[24]["apk"]["per_item"]["生命"], 4500)
        self.assertEqual(self.latest[30]["apk"]["gold_price"], 25)
        self.assertEqual(self.latest[30]["apk"]["trade"]["price_each"], 35)
        self.assertEqual(self.latest[34]["apk"]["gold_price"], 0)
        self.assertEqual(self.latest[34]["apk"]["trade"]["price_each"], 50)

    def test_2026_item_and_trade_references(self):
        item_ids = set()
        candidate_ids = sorted({sku for row in self.latest.values() for sku in row.get("apk", {}).get("item_ids", [])})
        marks = ",".join("?" for _ in candidate_ids)
        unit = dict(self.db.execute(f"SELECT _ID,_GoldPrice FROM apk_tableitem WHERE _ID IN ({marks})", candidate_ids))
        for row in self.latest.values():
            if "apk" not in row:
                continue
            data = row["apk"]
            ids = data["item_ids"]
            item_ids.update(ids)
            prices = [unit[i] for i in ids]
            expected = [data["gold_price"]]*len(ids) if "gold_price" in data else data["gold_prices"]
            self.assertEqual(prices, expected)
            if "shop" in data:
                shop = data["shop"]
                stock = {}
                for idx in shop["indexes"]:
                    products = self.one("SELECT _sell FROM apk_tablewujinhuangyushop WHERE _index=?", idx)[0]
                    for listing in products.strip(";").split(";"):
                        sku, a, b = [int(n) for n in listing.split(",")]
                        stock[sku] = [a, b]
                for i in ids:
                    self.assertEqual(stock[i], shop["sell_pair_each"])
            if "trade" not in data:
                continue
            trade = data["trade"]
            self.assertEqual(trade["currency_id"], 1694)
            self.assertIn(trade["table"], {r["table"] for r in REVIEWED_TABLES})
            for ref in [trade] + ([data["alternative"]] if "alternative" in data else []):
                self.assertEqual(len(ref["indexes"]), len(ids))
                for idx, sku in zip(ref["indexes"], ids):
                    dbrow = self.one(f"SELECT * FROM apk_{trade['table']} WHERE _Index=?", idx)
                    self.assertEqual(dbrow["_ItemID"], f"{sku},1;")
                    self.assertEqual(dbrow["_ItemNum"], f"{ref['currency_id']},{ref['price_each']};")
                    self.assertEqual(dbrow["_Times"], ref["times_each"])
            if "listed" in row["price"]:
                self.assertEqual(row["price"]["listed"], len(ids)*trade["price_each"]*trade["times_each"])
            if "per_item" in row["price"]:
                self.assertEqual(row["price"]["per_item"], trade["price_each"])
        self.assertEqual(len(item_ids), 561)
        self.assertEqual({n for n, r in self.latest.items() if "apk" not in r},
                         {r["row"] for r in self.paid["unverified_apk_rows"]})
        self.assertEqual(self.latest[72]["apk"]["gains"][2]["attack"], 54)
        self.assertEqual(self.latest[65]["apk"]["breakthrough_realms"][0], "散仙")
        for i in self.latest[22]["apk"]["item_ids"]:
            self.assertRegex(self.one("SELECT _Desc FROM apk_tableitem WHERE _ID=?", i)[0],
                             "900点攻击与防御、增加4500点生命，且每百年额外获得540点.道心得")
        for i in self.latest[24]["apk"]["item_ids"]:
            row = self.one("SELECT i._Desc FROM apk_tablehuntianzhu h JOIN apk_tableitem i ON h._Propid=i._ID "
                           "WHERE h._Category=2 AND i._ID=?", i)
            self.assertIn("900点攻击、900点防御、4500点生命", row[0])
            self.assertIn("元丹5%", row[0])
            self.assertNotIn("修速", row[0])

    def test_caps_prices_and_rates_by_sku(self):
        for i in [16, 45, 55, 56, 70]:
            row = self.latest[i]
            data = row["apk"]
            costs, stats = {}, {}
            for sku, qty in zip(data["item_ids"], data["use_limits"]):
                item = self.one("SELECT _UseLimit,_Desc,_GoldPrice FROM apk_tableitem WHERE _ID=?", sku)
                self.assertEqual(item[0], qty)
                amount, stat = re.search(r"永久增加(\d+)点(.*?)，", item[1]).groups()
                stats[stat] = stats.get(stat, 0) + qty * int(amount)
                costs[stat] = costs.get(stat, 0) + qty * item[2]
            self.assertEqual((stats, costs), (data["stat_totals"], data["cost_by_stat"]))
            self.assertEqual(sum(costs.values()), data["cost"])
            if i == 56:
                self.assertEqual(costs["攻击"] + costs["防御"], row["price"]["listed"])
                self.assertEqual(data["cost"], 11700)
            else:
                self.assertEqual(data["cost"], row["price"]["listed"])
        for i in (14, 39):
            row = self.latest[i]
            data = row["apk"]
            total = 0
            for sku in data["item_ids"]:
                raw = self.one("SELECT _Desc FROM apk_tableitem WHERE _ID=?", sku)[0]
                total += int(re.search(r"基础效果为：(\d+)点", raw)[1])
            self.assertEqual(total, data["base_speed_sum"])
            self.assertEqual(sum(data["gold_prices"]), row["price"]["listed"])
            self.assertEqual(total * 8 * 6, row["effect"]["修速"])
        self.assertEqual(sum(self.latest[13]["apk"]["gold_prices"]), 1200)

    def test_pet_store_and_sword_books(self):
        trades = self.latest[64]["apk"]["pet_book_trades"]
        self.assertEqual(len(trades), 10)
        for r in trades:
            raw = self.one("SELECT s._Area, w._Name1, s._ItemID, s._Need, s._MaxTimes, i._Name "
                           "FROM apk_tabledemonshop s JOIN apk_tabledemonworld w ON s._Area=w._ID "
                           "JOIN apk_tableitem i ON s._ItemID=i._ID WHERE s._Index=?", r["index"])
            self.assertEqual(tuple(raw), (r["area"], r["world"], r["item"], "1977,1;", 1, r["name"]))
        self.assertEqual(trades[8]["name"], "兽皇诀")
        for sku in self.latest[21]["apk"]["item_ids"]:
            self.assertEqual((3, 5), tuple(self.one(
                "SELECT _Effect1,_Effect2 FROM apk_tableswordspell s JOIN apk_tableitem i "
                "ON i._ID=s._PropID AND i._Name=s._Jianj WHERE s._PropID=?", sku)))

    def test_god_skill_paths_and_candidate_match(self):
        books = self.latest[5]["apk"]
        raw = self.db.execute("SELECT g.*, i._Name AS item, i._GoldPrice AS price "
                              "FROM apk_tablegongfagod g JOIN apk_tableitem i ON i._ID=g._ID+13668 "
                              "ORDER BY g._ID").fetchall()
        self.assertEqual(len(raw), 54)
        self.assertEqual([(r["_ID"], r["_Name"], r["item"]) for r in raw if r["_Name"] != r["item"]],
                         [(19, "真元通仙妙经", "真元通仙秒经")])
        by_level = {r["_Level"]: r["price"] for r in raw}
        self.assertEqual(sum(by_level.values()), books["price_for_one_per_tier"])
        self.assertTrue(all(by_level[r["_Level"]] == r["price"] for r in raw))
        for ref, table, count, maximum in [("_Primary", "main", 6, 10), ("_Secondary", "assist", 78, 5)]:
            refs = {r["_ID"]: (r["_PlaceID"], r["_Belong"], r["_Max"])
                    for r in self.db.execute(f"SELECT _ID,_PlaceID,_Belong,_Max FROM apk_tablegongfagod{table}")}
            self.assertEqual(len(refs), len(raw)*count)
            for art in raw:
                pairs = art[ref].strip(";").split(";")
                self.assertEqual(len(pairs), count)
                for pair in pairs:
                    pos, key = map(int, pair.split(","))
                    self.assertEqual(refs.pop(key), (pos, art["_ID"], maximum))
            self.assertFalse(refs)

    def test_spending_brackets_are_distinct_from_priority(self):
        tiers = self.extra[1]
        rows = tiers["records"]
        self.assertEqual((tiers["linked_table"], len(rows)), (self.paid["file"], 15))
        self.assertEqual(rows[4]["max_price"], 2999)
        self.assertEqual([r["min_price"] for r in rows[:5]], [0, 100, 200, 400, 722])
        self.assertEqual(rows[4]["strength_rank"], rows[3]["strength_rank"])
        self.assertEqual(rows[8]["boss_progress_range"], [11, 12])
        self.assertEqual(rows[-1]["min_price"], 279717)
        self.assertEqual(rows[-1]["strength_rank"], 1)
        self.assertEqual(rows[12]["min_price"] - rows[10]["min_price"], self.latest[14]["price"]["listed"])

    def test_kids_nodes_keep_unknown_values_and_cost_scenarios(self):
        nodes = self.extra[2]["records"]
        self.assertEqual([r["qi"] for r in nodes[-2:]], [None, None])
        self.assertEqual([(r["qi"], r["apk_Ling_at_start"]) for r in nodes[4:6]], [(126, 123), (156, 153)])
        self.assertEqual(self.extra[3]["records"][-1]["count"], 9)
        sample = self.extra[4]["records"][0]
        self.assertEqual((sample["level"], sample["grade"]), (67, "极品六阶"))
        raw = list(self.db.execute("SELECT * FROM apk_tablekidslinggen WHERE _Level<=110"))
        self.assertEqual(len(raw), 5*110)
        for n, node in enumerate(nodes):
            lo, hi = node["level_range"]
            self.assertEqual((lo, hi), (10*n + 1, 10*n + 10))
            self.assertEqual(node["percent_bonus"], n+1)
            row = self.one("SELECT _name,_Ling FROM apk_tablelinggen WHERE _level=?", lo)
            self.assertEqual(tuple(row), (node["apk_reference_name"], node["apk_Ling_at_start"]))
            for element in range(1, 6):
                elem_id = (212 if hi <= 60 else 810) + element
                key = "灵元" if hi <= 60 else "灵晶"
                for group in range(1, 6):
                    costs = {elem_id: 0, 218: 0, 34: 0}
                    for rec in raw:
                        if rec["_Type"] == element and lo <= rec["_Level"] <= hi:
                            for block in rec[f"_Cost{group}"].strip(";").split(";"):
                                item, amount = map(int, block.split(","))
                                costs[item] += amount
                    self.assertEqual(node["apk_row_cost_sums"][group-1],
                                     {key: costs[elem_id], "灵液": costs[218], "灵石": costs[34]})

    def test_fate_chart_readings_and_rounding_cases(self):
        examples = self.extra[5:8]
        self.assertEqual(len(examples), 3)
        for t in examples:
            actual = score_fate(t["records"])
            self.assertEqual(actual, t["recalculated"])
            self.assertLessEqual(actual["scores"]["ceil"], actual["scores"]["proportional"])
            self.assertLessEqual(actual["scores"]["proportional"], actual["scores"]["floor"])
            name, level, effects = self.one("SELECT _Name,_Level,_Effect FROM apk_tableqiyun WHERE _ID=?",
                                             t["qiyun_id"])
            self.assertIn(name, t["title"])
            self.assertEqual(level, 6)
            labels = {1: "修速", 2: "攻击", 3: "防御"}
            self.assertEqual(t["apk_pairs"], effects)
            pairs = [tuple(map(int, p.split(","))) for p in effects.strip(";").split(";")]
            self.assertEqual([(labels[c], n/10) for c, n in pairs],
                             [(r["stat"], r["percent"]) for r in t["records"] if r["kind"] == "主"])
        actual = examples[1]
        self.assertEqual(actual["article_score"], 68)
        self.assertEqual(actual["recalculated"]["base"] - actual["article_deduction"], 57)
        self.assertEqual(actual["recalculated"]["scores"], {"floor": 67, "proportional": 64.046, "ceil": 63})
        config = examples[0]["altar_config"]
        for r in self.db.execute("SELECT * FROM apk_tabletianmingtan"):
            self.assertEqual(sum(r[k] for k in config["weights"]), 100)
            if r["_Level"] == config["level"]:
                self.assertEqual(config["weights"], {k:r[k] for k in config["weights"]})
                self.assertEqual((r["_Exp"], r["_Qiyun"]), (config["_Exp"], config["_Qiyun"]))

    def test_fate_rules_missing_and_invalid(self):
        example = self.extra[7]["records"]
        perfect = [dict(r, points=55000) if r["kind"] == "副" else dict(r) for r in example]
        self.assertEqual(set(score_fate(perfect)["scores"].values()), {100})
        perfect[2]["stat"] = "生命"
        self.assertEqual(set(score_fate(perfect)["scores"].values()), {30})
        with self.assertRaises(ValueError):
            score_fate(example[:6])
        for index, change in [(1, {"percent": 5}), (2, {"color":"紫"}), (3, {"points":55001}),
                              (2, {"stat":"金抗"}), (0, {"stat":"未知"})]:
            records = [dict(r) for r in example]
            records[index].update(change)
            with self.assertRaises(ValueError):
                score_fate(records)

    def test_145_trials_by_type(self):
        for stage, r in enumerate(self.core[10]["records"], 1):
            self.assertEqual(r["stage"], stage)
            a = self.one("SELECT * FROM apk_tablexuantantrial WHERE _ID=?", stage)
            typ = r["apk_type"]
            self.assertEqual(typ, a["_Type"])
            values = list(map(int, a["_Number"].strip(";").split(",")))
            if typ == 1:
                self.assertEqual(values, [r["npc_id"]])
                self.assertEqual(self.one("SELECT _name FROM apk_tablenpc WHERE _npcid=?", r["npc_id"])[0],
                                 r["npc_name"])
            elif typ == 2:
                self.assertEqual(values, [r["item_id"], r["quantity"]])
            elif typ == 3:
                self.assertEqual(values, [r["level_id"]])
            elif typ in (4, 5):
                self.assertEqual(values, [r["grade"] + 1])
            else:
                self.assertEqual(typ, 6)
                self.assertEqual(values, [r["map_id"]])
                self.assertEqual("通关" + self.one("SELECT _Name FROM apk_tablemap WHERE _ID=?", values[0])[0],
                                 r["requirement"])
        self.assertEqual(self.core[10]["records"][114]["apk_word"], "通关极乐界北域")

    def test_secrets_distinct_prices(self):
        books = self.core[25]["records"]
        self.assertEqual(len({r["skill_id"] for r in books}), 71)
        self.assertEqual(sum("mortal_need" in r for r in books), 15)
        self.assertEqual(sum("divine_need" in r for r in books), 56)
        for b in books:
            skill = self.one("SELECT * FROM apk_tablegongfa WHERE _ID=?", b["skill_id"])
            self.assertEqual(skill["_Name"], b.get("apk_name", b["name"]))
            self.assertEqual(skill["_Level"], b["stars"])
            self.assertEqual(skill["_ItemID"], b["item_id"])
            self.assertEqual(skill["_Effect"], "修炼速度提高")
            self.assertEqual(DUTIES[b["duty_id"] - 1], b["duty"])
            self.assertIn(f"基础效果为：{b['base_speed']}点",
                          self.one("SELECT _Desc FROM apk_tableitem WHERE _ID=?", b["item_id"])[0])
            for label, table in (("contribution", "fairygangxt"), ("mortal_need", "gangxt"),
                                 ("divine_need", "godganghall")):
                entry = self.db.execute(f"SELECT _Need, _Level FROM apk_table{table} WHERE _ItemID=? AND _Type=1",
                                        (b["item_id"],)).fetchone()
                self.assertEqual(entry[0] if entry else None, b.get(label))
                if label == "contribution":
                    self.assertEqual(entry[1], b["duty_id"])
            if "divine_need" in b:
                self.assertEqual(b["divine_need"] * 2, b["contribution"])

    def test_full_inner_display_and_apk_deltas(self):
        sheet = self.core[28]
        records = sheet["records"]
        gains = read("inner_training.json")["gains_by_id"]
        self.assertEqual(sum(len(r["level_costs"]) for r in records), 971)
        total, modeled_total, conflicts = 0, 0, 0
        for k, r in enumerate(records, 1):
            raw = self.one("SELECT * FROM apk_tableinnertraining WHERE _ID=?", k)
            self.assertEqual(k, r["apk_id"])
            self.assertEqual(raw["_Name"], r["name"])
            self.assertEqual(raw["_Max"], len(r["level_costs"]))
            if k != 1:
                self.assertEqual(int(re.search(r"\d+", r["gain"])[0]), gains[k-1])
            if k in (85, 86, 90, 91, 95, 96):
                self.assertEqual(raw["_word"], r["apk_effect"])
                self.assertNotEqual(raw["_word"].format(gains[k-1]), r["gain"])
            else:
                self.assertEqual(raw["_word"].format(gains[k-1]), r["gain"].replace("09700", "9700"))
            errors = []
            subtotal = 0
            for j, cost in enumerate(r["level_costs"], 1):
                precise = int(raw[f"_Cost{j}"])
                total += precise
                if abs(parse_xp(cost) - precise) > 500:
                    errors.append(j)
                if k == 68:
                    precise += (j - 2)*20000
                if k >= 94 and j == 9:
                    precise = int(raw["_Cost6"])
                self.assertLessEqual(abs(parse_xp(cost) - precise), 500)
                subtotal += precise
            self.assertEqual(errors, r.get("cost_conflict_levels", []))
            conflicts += len(errors)
            self.assertLessEqual(abs(parse_xp(r["subtotal"]) - subtotal), 500)
            modeled_total += subtotal
        self.assertEqual(conflicts, 14)
        self.assertEqual(sheet["apk_total_xp"], total)
        self.assertEqual(parse_xp(sheet["source_total"]), sheet["source_total_xp"])
        self.assertEqual(modeled_total, sheet["discrepancies"]["modeled_total_before_display_rounding"])
        self.assertEqual(sheet["source_total_xp"] - modeled_total, -84)

    def test_nine_tablets(self):
        for r in self.core[30]["records"]:
            self.assertEqual((r["name"], r["apk_type"]), tuple(self.one(
                "SELECT _Name,_Type FROM apk_tableshanggujiedidaobei WHERE _ID=? AND _Jyu=1", r["ordinal"])))
            self.assertEqual(len(set(r["red_positions"])), 2)
            self.assertTrue(set(r["red_positions"]) <= set(range(1, 10)))
            self.assertLessEqual(r["observed"], r["cap"])
            self.assertEqual(r["attribute"], {2: "攻击", 3: "防御", 4: "生命"}[r["apk_type"]])


class SecretBudget(unittest.TestCase):
    def test_compare_with_exhaustive_subsets(self):
        records = next(t["records"] for t in read("round5_tables.json") if t["source_image"] == 25)
        chosen = [r for r in records if r["duty_id"] <= 3][:9]
        names = [r["name"] for r in chosen]
        outcomes = []
        for n in range(len(chosen)+1):
            for group in itertools.combinations(chosen, n):
                cost = sum(r["contribution"] for r in group)
                score = sum(round(r["speed_per_contribution"]*1000) * r["contribution"] for r in group)
                outcomes.append((score, -cost))
        for budget in [0, 100, 750, 2499, 3210, 5600, 12800, 10**7]:
            expected = max(pair for pair in outcomes if -pair[1] <= budget)
            plan = optimize_secrets(budget+100, "洞真", "核心弟子", reserve=100, available=names)
            self.assertEqual((round(plan["score"]*1000), -plan["spent"]), expected)
            self.assertEqual(plan["balance"], budget+100-plan["spent"])
            self.assertEqual(len(plan["books"]), len(set(plan["books"])))

    def test_eligibility_ownership_and_limits(self):
        self.assertEqual(optimize_secrets(5000, "洞真", "核心弟子")["books"], ["天师秘诀", "碧云秘诀"])
        self.assertFalse(optimize_secrets(6000, "大乘", "外门弟子", available=["天衍秘诀"])["books"])
        self.assertFalse(optimize_secrets(6000, "洞真", "内门弟子", owned=["碧宵秘诀"],
                                          available=["碧霄秘诀"])["books"])
        self.assertEqual(optimize_secrets(300, "洞虚", "外门弟子", reserve=800)["reserve_shortfall"], 500)
        self.assertFalse(optimize_secrets(9000, "洞真", "核心弟子", available=[])["books"])
        for args in [(-1, "洞虚", "外门弟子"), (2000, "大乘", "真传弟子"), (100, "不明", "外门弟子")]:
            with self.assertRaises(ValueError):
                optimize_secrets(*args)
        with self.assertRaises(ValueError):
            optimize_secrets(100, "洞真", "内门弟子", owned=["不明"])


if __name__ == "__main__":
    unittest.main()
