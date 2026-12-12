"""独立核验紫府二三阶原图，保留图表与配置的分歧。"""
import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = "703268646566232669"
PAIRS = {1: 2, 4: 5, 7: 10, 8: 11, 9: 12}


def key(row):
    return row["grade"], row["bonus_pct"]


def duration(plan, daily=None, adjustment=0):
    daily = plan["inferred_daily_deduction"] if daily is None else daily
    land = sum(s["qi"] * 1440 / (17280 * s["rate"] - daily) for s in plan["steps"])
    grade, output = plan["grade_upgrade"], plan["output_upgrade"]
    return land + (grade["qi"] + output["qi"] + adjustment) / (12 * grade["rate"])


class Estate23(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = ROOT / "凡人传说.sqlite3"
        cls.db = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.images = [None] + json.loads((ROOT / "research/evidence7_estate23.json").read_text("utf8"))
        cls.rows = {i: img["records"] for i, img in enumerate(cls.images) if i}

    def test_originals(self):
        sql = """SELECT guide_id,ordinal,file,source_url AS image_url,sha256,
                        author,edited AS post_edited_unix,g.url AS source_post
                 FROM guide_assets b JOIN assets USING(file) JOIN guides g ON g.id=b.guide_id
                 WHERE guide_id=? ORDER BY ordinal"""
        rows = self.db.execute(sql, (GUIDE,)).fetchall()
        self.assertEqual(len(rows), 13)
        self.assertEqual(len(self.images), 14)
        for i, row in enumerate(rows, 1):
            img = self.images[i]
            self.assertEqual({k: img[k] for k in row.keys()}, dict(row))
            self.assertEqual(hashlib.sha256((ROOT / row["file"]).read_bytes()).hexdigest(),
                             row["sha256"])
            self.assertEqual(len(self.rows[i]), {3: 10, 6: 10, 13: 6}.get(i, 9))
            self.assertEqual(img["review"], "完整结构化")
            self.assertEqual(img["unresolved_regions"], [])
            self.assertIsNone(img["version"])
            for field in ("scope", "units", "confidence", "image_review", "title"):
                self.assertTrue(img[field].strip())

    def test_costs(self):
        costs = dict(self.db.execute(
            "SELECT _ID,_Cost FROM apk_tablepurplemainsionfiveelement2 WHERE _ID BETWEEN 26 AND 45"))
        need = dict(self.db.execute(
            "SELECT _ID,_Need FROM apk_tablepurplemainsionlevel WHERE _ID BETWEEN 10 AND 12"))
        self.assertEqual(need, {10: 59, 11: 70, 12: 81})
        for i in PAIRS:
            img = self.images[i]
            a, b = img["start_grade"], img["start_bonus_pct"]
            for j, p in enumerate(self.rows[i]):
                self.assertEqual(key(p), (a + j % 3, b + j // 3 * 5))
                first, last = (60, 69) if i < 7 else (70, 81)
                self.assertEqual([s["target_land"] for s in p["steps"]], list(range(first, last + 1)))
                unit, rem = divmod(p["steps"][0]["rate"], first - 1)
                self.assertEqual(rem, 0)
                daily = 24000000 if i < 7 else (30000000 if j == 0 or (i, j) == (7, 3) else 15000000)
                self.assertEqual(p["inferred_daily_deduction"], daily)
                land = 0
                for s in p["steps"]:
                    self.assertEqual(s["rate"], (s["target_land"] - 1) * unit)
                    minutes = s["qi"] / (s["rate"] * 12 - daily / 1440)
                    self.assertEqual(round(minutes, 2), s["minutes"])
                    land += minutes
                self.assertEqual(round(land, 2), p["land_minutes"])
                for field in ("grade_upgrade", "output_upgrade"):
                    u = p[field]
                    self.assertEqual(u["rate"], self.rows[i][0]["steps"][0]["rate"])
                    self.assertEqual(u["minutes"], round(u["qi"] / 12 / u["rate"], 2))
                expected = 5 * sum(costs[k] for k in range(b, p["bonus_pct"]))
                gap = expected - p["output_upgrade"]["qi"]
                self.assertEqual(gap, 1116625000 if i == 7 and j >= 3 else 0)
                self.assertEqual(round(duration(p), 2), p["total_minutes"])
        check = self.images[7]["cost_check"]
        self.assertEqual(check["apk_fivefold_sum"], 5 * sum(costs[k] for k in range(31, 36)))
        self.assertEqual(check["image_qi"], self.rows[7][3]["output_upgrade"]["qi"])
        self.assertEqual(check["additional_minutes"], round(check["difference"] / 12627 / 12, 2))

    def test_rankings(self):
        anomalies = {}
        for i, n in PAIRS.items():
            plans = {key(x): x for x in self.rows[i]}
            base = duration(self.rows[i][0])
            self.assertEqual(self.images[n]["minutes_per_day"], 1440)
            self.assertCountEqual([key(x) for x in self.rows[n]], list(plans))
            self.assertEqual(self.images[n]["fastest_image_rank"], 1 if n == 5 else 2)
            self.assertEqual(min(self.rows[n], key=lambda r: r["total_minutes"])["rank"],
                             self.images[n]["fastest_image_rank"])
            for j, r in enumerate(self.rows[n], 1):
                self.assertEqual(r["rank"], j)
                plan = plans[key(r)]
                t = duration(plan)
                self.assertEqual(r["total_minutes"], round(t))
                self.assertEqual(r["days"], round(t / 1440, 2))
                self.assertEqual(r["extra_minutes"], round(t - base, 2))
                self.assertEqual(r["extra_days"], round((t - base) / 1440, 2))
                self.assertEqual(r["relative_pct"], round(t / base * 100, 2))
                rates = [s["rate"] for s in plan["steps"]]
                full = 2 * rates[-1] - rates[-2]
                if r["full_rate"] != full:
                    anomalies[n, j] = r["full_rate"], full
        self.assertEqual(anomalies, {(5, 6): (13590, 13593), (10, 5): (16254, 16524),
                                     (11, 5): (16254, 16524), (11, 9): (17793, 17739)})

    def test_power(self):
        config = dict(self.db.execute(
            "SELECT _ID,_Zaohua FROM apk_tablepurplemainsionfortunepower WHERE _ID IN (10,11)"))
        self.assertEqual(config, {10: 105, 11: 110})
        for n in (3, 6):
            starts = {key(x): x["steps"][0]["rate"] for x in self.rows[n - 2]}
            for j, r in enumerate(self.rows[n]):
                self.assertEqual(r["daily_power"], config[9 + r["stage"]])
                self.assertEqual(r["daily_energy"], 24000000 if j else 18000000)
                cost = r["daily_energy"] / r["daily_power"]
                minutes = cost / 12 / r["rate"]
                self.assertEqual(round(cost), r["energy_per_power"])
                self.assertEqual(round(minutes, 2), r["hours_per_power"])
                self.assertIn("图头h", self.images[n]["unit_conflict"])
                self.assertEqual(self.images[n]["assumed_ticks_per_minute"], 12)
                self.assertEqual(r["inferred_minutes_per_power"], round(minutes, 6))
                self.assertEqual(r["inferred_hours_per_power"], round(minutes / 60, 8))
                if n == 6:
                    relative = minutes * 12 * self.rows[n][0]["rate"] * 105 / 180000
                    self.assertEqual(r["relative_pct_vs_shown_first"], round(relative, 2))
                self.assertEqual(r["relative_pct"], round(minutes * 12 * 10384 * 105 / 180000, 2) if j else 100)
                self.assertEqual(r["rate"] - starts[key(r)], 27 if n == 6 and j in (2, 3) else 0)

    def test_routes(self):
        totals = []
        for row in self.rows[13]:
            pct = row["first"]["bonus_pct"]
            rate, upgrade = {26: (176, 438843350), 31: (183, 1178075730)}[pct]
            def first_stage(daily):
                return (365464710 + upgrade) / 93888 + sum(
                    905405958 / (12 * rate * k - daily / 1440) for k in range(48, 59))
            self.assertEqual(round(first_stage(15000000) / 1440, 2), {26: 74.37, 31: 76.96}[pct])
            total = first_stage(18000000)
            self.assertEqual(round(total / 1440, 2), row["first"]["days"])
            for field, column, src in [
                ("second", "two_stage_days", 1 if pct == 26 else 4),
                ("third", "total_days", {(9, 31): 7, (9, 36): 8, (10, 36): 9}[key(row["second"])]),
            ]:
                t = duration(next(x for x in self.rows[src] if key(x) == key(row[field])))
                self.assertEqual(round(t / 1440, 2), row[field]["days"])
                total += t
                self.assertEqual(round(total / 1440, 2), row[column])
            totals.append(total)
        comp = self.images[13]["comparison"]
        self.assertEqual(totals.index(min(totals)) + 1, comp["shortest_row"])
        self.assertEqual(round(totals[5] - totals[3], 2), comp["extra_minutes_from_detail"])
        gain = self.rows[12][1]["full_rate"] - self.rows[10][1]["full_rate"]
        self.assertEqual(gain, comp["full_rate_gain"])
        self.assertEqual(round(gain / 15957 * 100, 2), comp["full_rate_gain_pct"])

    def test_sensitivity(self):
        scenarios = self.images[13]["sensitivity"]
        self.assertEqual(len(scenarios), 6)
        for s in scenarios:
            i = s["source_ordinal"]
            values = [(duration(p, s["daily_deduction"],
                                1116625000 if i == 7 and p["bonus_pct"] >= 36 else 0), key(p))
                      for p in self.rows[i]]
            t, target = min(values)
            self.assertEqual(target, key(s))
            self.assertEqual(target, (10 if i == 9 else 9, 36))
            self.assertEqual(round(t, 2), s["minutes"])
