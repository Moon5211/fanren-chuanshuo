"""Independent arithmetic and source checks for the merged illustrated guides."""
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path

from tools.planner import Catalog, plan_actions
from tools.sword_links import sword_fitness_rows


ROOT = Path(__file__).resolve().parents[1]


def read(key):
    return json.loads((ROOT / "research" / (key + ".json")).read_text(encoding="utf8"))


def page(key, ordinal):
    selected, = [r for r in read("evidence8_" + key) if r["ordinal"] == ordinal]
    return selected


def database():
    return closing(sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True))


class MergedEvidence(unittest.TestCase):
    def test_mansion_scenarios_preserve_start_and_unexplained_rate_difference(self):
        pages = [page("birth", n) for n in (5, 6)]
        cases = {r["case_id"]: r for t in pages for r in t["records"]}
        self.assertEqual(len(cases), 54)
        self.assertEqual(sum("steps_ref" in r for r in cases.values()), 4)
        for r in cases.values():
            source = cases[r.get("steps_ref", r["case_id"])]
            for key in ("stage", "grade", "bonus_pct", "start_plots"):
                self.assertEqual(r[key], source[key])
            # This offset fits the printed ninth-stage minutes. Its cause is unknown.
            offset = 868 + 1 / 18 if r["stage"] == 9 else 0
            subtotal = 0
            for rate, cost, minutes in zip(source["rate_per_5s"], source["cost"], source["minutes"], strict=True):
                actual = cost / (12 * (rate - offset))
                self.assertAlmostEqual(actual, minutes, delta=0.00501)
                subtotal += actual
            self.assertAlmostEqual(subtotal, source["subtotal_minutes"], delta=0.00501)
            for kind in ("grade", "output"):
                expense = r[kind + "_cost"] / (12 * r["upgrade_rate_per_5s"])
                self.assertAlmostEqual(expense, r[kind + "_minutes"], delta=0.00501)
                subtotal += expense
            self.assertAlmostEqual(subtotal, r["total_minutes"], delta=0.00501)
        self.assertEqual((cases["5-41"]["start_grade"], cases["6-01"]["start_grade"]), (7, 8))
        self.assertAlmostEqual(cases["5-38"]["total_minutes"] - cases["5-41"]["total_minutes"], 308.13)

    def test_seats_and_mountain_in_screenshots(self):
        screen = page("swordextra", 8)
        guide = page("swordguide", screen["fitness_display_ref"]["ordinal"])
        self.assertEqual(screen["sha256"], guide["display_check"]["sha256"])
        mountain = {r["step"]: r for r in Catalog().get("sword_mountain")}
        for stage in page("swordextra", 4)["records"]:
            values = stage["apk"]
            low, high = values["step_range"]
            self.assertEqual(high - low + 1, values["steps"])
            costs = [mountain[k]["cost"] for k in range(low, high + 1)]
            self.assertEqual(set(costs), {values["cost_per_step_raw"]})
            self.assertEqual(sum(costs), values["route_cost_raw"])

    def test_shop_unit_count_is_not_the_price(self):
        paired = page("tribunalextra", 12)["records"][0]
        core = next(p for p in read("round5_tables") if p["source_image"] == paired["compared_core_image"])
        prices = {r["row"]: r for r in core["records"]}
        for reference, line in zip(paired["compared_rows"], paired["displayed_rows"]):
            shop = prices[reference]
            self.assertEqual(line["name"], shop["name"])
            self.assertEqual(line["listed_total"], shop["price"]["listed"])
        idea = paired["displayed_rows"][1]
        self.assertEqual(idea["quantity_in_effect"] * prices[8]["price"]["per_item"], idea["listed_total"])
        self.assertEqual(idea["quantity_in_effect"], prices[8]["effect"]["可购个数"])

    def test_sword_chart_marginal_costs_and_budget(self):
        cat = Catalog()
        with database() as db:
            chart = page("swordguide", 13)
            orders = sword_fitness_rows(db, chart)
        self.assertEqual(orders, cat.get("sword_fitness"))
        self.assertEqual((len(orders), orders[-1]["cumulative_per_side"]), (101, 242550))
        for side in ["攻击", "防御"]:
            def budget(**args):
                return plan_actions({"sword_fitness": dict(side=side, **args)}, cat)["sword_fitness"]
            for n, r in enumerate(chart["records"][1:]):
                cost = r["attack_intent_cost"] if side == "攻击" else r["defense_intent_cost"]
                inputs = dict(current_pct=n/2, target_pct=(n+1)/2)
                a = budget(**inputs, available=cost-1)
                self.assertEqual((a["required_intent"], a["reachable_pct"], a["missing"]), (cost, n/2, 1))
                b = budget(**inputs, available=cost)
                self.assertEqual((b["reachable_pct"], b["remaining"]), ((n+1)/2, 0))
            c = budget(current_pct=41, target_pct=50, available=4540)
            self.assertEqual((c["required_intent"], c["reachable_pct"], c["remaining"]), (99890, 41.5, 0))
            self.assertIsNone(budget(current_pct=50, target_pct=50)["missing"])
            for end in (50.5, -1, 41.4, True, None):
                with self.assertRaises(ValueError):
                    budget(current_pct=0, target_pct=end)
            with self.assertRaises(ValueError):
                budget(current_pct=41, target_pct=40)

    def test_sword_evidence_must_match_both_sources(self):
        with database() as db:
            for field in ("intent_total", "apk_grade_raw", "defense_intent_cost", "fitness_pct"):
                chart = page("swordguide", 13)
                chart["records"][31][field] += 1
                with self.assertRaises(ValueError):
                    sword_fitness_rows(db, chart)
            chart = page("swordguide", 13)
            chart["display_check"]["defense_pct"] = 42
            with self.assertRaises(ValueError):
                sword_fitness_rows(db, chart)

    def test_world_spirit_increment_and_cumulative_cost(self):
        rows = page("worldspirit", 17)["records"]
        self.assertEqual(len(rows), 297)
        total = 0
        cost = 250
        for level, row in enumerate(rows, 1):
            if level > 2:
                cost += 20 + 5 * ((level - 1) // 9)
            if level > 1:
                total += cost
            self.assertEqual(row["level"], level)
            self.assertEqual(row["law_cost"], cost if level > 1 else None)
            self.assertEqual(row["total_law"], total if level > 1 else None)
            base = 450 + 50 * level
            self.assertEqual((row["attack"], row["defense"], row["hp"]), (base, base, base * 5))
        self.assertEqual(total, 3275680)

    def test_seal_increment_and_speed_are_different_units(self):
        rows = page("worldspirit", 22)["records"]
        self.assertEqual(len(rows), 270)
        total = 0
        for level, row in enumerate(rows, 1):
            cost = [80, 90, 100, 115][level - 1] if level <= 4 else 20 * level + 30
            total += cost
            self.assertEqual((row["level"], row["fragment_cost"], row["total_fragments"]),
                             (level, cost, total))
            self.assertEqual(row["cultivation_speed_bonus"], 900 + 100 * level)
            self.assertAlmostEqual(row["amplification_pct"], level / 10)
        self.assertEqual(total, 739865)

    def test_reward_missing_coordinates_stay_unknown(self):
        rows = [r for p in read("evidence8_rewards") if p["ordinal"] != 1 for r in p["records"]]
        self.assertEqual(len(rows), 216)
        self.assertEqual(sum(r["coordinate"] is not None for r in rows), 212)
        self.assertEqual({(r["name"], r["reward"]) for r in rows if r["coordinate"] is None},
                         {(name + "祖地", "大礼包") for name in ("莲庭", "妙极", "灵霄", "七霄")})

    def test_world_number_link_never_relabels_guide_attack_as_apk(self):
        t = page("tribunal", 5)
        with database() as db:
            worlds = db.execute("SELECT _ID,_Tian,_SID,_Name,_Master FROM apk_tablenineheaveninetyworld ORDER BY _ID").fetchall()
            refs = db.execute("""
                SELECT a._Word, a._Name, a._Challenge, o._NPC, n._npcid
                FROM apk_tablenineheavearea a
                LEFT JOIN apk_tablenineheaveofficial o ON a._Xing=o._ID
                LEFT JOIN apk_tablenpc n ON o._NPC=n._npcid
            """).fetchall()
        self.assertEqual(len(refs), 1260)
        self.assertEqual(sum(official is not None and official == npc for _, _, _, official, npc in refs), 1080)
        self.assertEqual(len(worlds), len(t["records"]))
        challenges = {(w, n): c for w, n, c, _, _ in refs}
        offsets = t["apk_check"]["guard_offsets"]
        for (i, star, seq, world, master), r in zip(worlds, t["records"]):
            self.assertEqual((i, star, f"{star}-{seq}", world, master),
                             (r["apk_world_id"], r["stars"], r["stage"], r["apk_world"], r["apk_world_master"]))
            self.assertEqual(set(r["attack"]), set(offsets))
            for name, offset in offsets.items():
                suffix = {"天地道场": "天机域", "天府域": "天府域"}.get(name, name + "域")
                self.assertEqual(challenges[i, world + suffix], f"{10021 + (i-1)*14 + offset};" * 3)

    def test_preserve_world_master_conflict_by_position_only(self):
        t = page("tribunal", 5)
        core = next(p for p in read("round4_images") if p["source_image"] == 32)
        master = [r for r in core["records"] if r["role"] == "大帝"]
        self.assertEqual((len(master), len(t["records"])), (90, 90))
        names = []
        for r, ref in zip(t["records"], master):
            self.assertEqual(r["stars"], ref["stars"])
            self.assertEqual(r["大帝原值"] - ref["attack_display"], 0.5)
            if r["apk_world_master"] != ref["name"]:
                names.append(dict(stage=r["stage"], core32=ref["name"], apk=r["apk_world_master"]))
        self.assertEqual(t["display_conflict"]["name_conflicts"], names)

    def test_only_first_world_has_attack_unit_reference(self):
        t = page("tribunal", 5)
        core = next(p for p in read("core_verified") if p["source_image"] == 5)
        points = {r["target"]: r["attack"] for r in core["records"] if "大帝" in r["purpose"]}
        anchors = t["display_conflict"]["unit_check"]["anchors"]
        self.assertEqual(len(anchors), 9)
        for anchor, source in zip(anchors, t["records"][::10]):
            self.assertEqual(anchor["stage"], source["stage"])
            self.assertEqual(anchor["guide_attack_points"], points[anchor["guide_target"]])
            self.assertEqual(source["大帝原值"] * 10000, anchor["guide_attack_points"])

    def test_star_icon_count_and_growth_period_are_not_internal_codes(self):
        with database() as db:
            xing, effect, insight, cost4, cost5 = db.execute(
                "SELECT _Xing,_Effect,_Wueffect,_Cost4,_Cost5 FROM apk_tableheavenearthidea WHERE _ID=226"
            ).fetchone()
        for row, cost in zip(page("deities", 9)["records"], [cost4, cost5]):
            self.assertEqual((row["displayed_stars"], row["star_color"], row["apk_xing_raw"]), (9, "紫", xing))
            self.assertEqual((row["defense"], row["insight_defense"], row["next_cost"]),
                             (effect * row["level"], insight, cost))
        tree = page("deities", 22)["records"][0]
        self.assertEqual(tree["fruit_growth_on_tree_interval_years"], 100)
        self.assertIsNone(tree["growth_amount_per_interval"])

    def test_training_score_short_chart_omission(self):
        t = page("oldroute", 6)
        scores = next(p for p in read("core_verified") if p["source_image"] == 4)
        longer = [r for r in scores["records"] if r["group"] == t["score_overlap"]["group"]]
        def key(row):
            return row["stars"], row["target_level"], row["score"]
        self.assertEqual(key(longer[22]), (7, 5, 15.75))
        self.assertEqual(list(map(key, t["records"])), list(map(key, longer[:22] + longer[23:32])))

    def test_unlock_capability_does_not_describe_user_progress(self):
        row = page("frontier", 14)["records"][0]
        self.assertIs(row["can_unlock_altar"], False)
        self.assertNotIn("altar_unlocked", row)
        position = page("origins", 6)["records"][0]
        parallel = page("frontier", 22)["records"][0]
        self.assertEqual(position["position"] + "位", parallel["position"])
        self.assertEqual(position["extra_per_sacrifice"], parallel["extra_hp_per_ritual"])
