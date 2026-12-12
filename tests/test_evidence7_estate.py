"""紫府历史攻略原图与表内关系，独立于导出入口。"""
import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = "676820039281675282"


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def key(row):
    return row["grade"], row["bonus_pct"]


class EstateImages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = ROOT / "凡人传说.sqlite3"
        cls.db = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.images = read("research/evidence7_estate.json")
        cls.plans, cls.ranks, cls.power = [x["records"] for x in cls.images]

    def test_sources(self):
        rows = self.db.execute("""
            SELECT guide_id,ordinal,file,source_url AS image_url,sha256,
                   author,edited AS post_edited_unix,g.url AS source_post
            FROM guide_assets b JOIN guides g ON g.id=b.guide_id
            JOIN assets a USING(file) WHERE guide_id=? ORDER BY ordinal
        """, (GUIDE,)).fetchall()
        self.assertEqual(len(rows), 3)
        self.assertEqual([len(x["records"]) for x in self.images], [9, 9, 10])
        for x, row in zip(self.images, rows):
            self.assertEqual({k: x[k] for k in row.keys()}, dict(row))
            self.assertEqual(hashlib.sha256((ROOT / x["file"]).read_bytes()).hexdigest(),
                             x["sha256"])
            self.assertEqual(x["review"], "完整结构化")
            self.assertIsNone(x["version"])
            self.assertEqual(x["unresolved_regions"], [])
            for field in ("title", "units", "scope", "image_review", "confidence"):
                self.assertTrue(x[field].strip())

    def test_land_and_ranking(self):
        totals = {}
        for plan in self.plans:
            grade, pct = key(plan)
            rate = {21: (163, 169, 175), 26: (170, 176, 182),
                    31: (176, 183, 189)}[pct][grade - 8]
            cost = {8: 900720513, 9: 905405958, 10: 921278262}[grade]
            self.assertEqual([s["target_land"] for s in plan["steps"]], list(range(49, 60)))
            total = 0
            for s in plan["steps"]:
                self.assertEqual(s["rate"], rate * (s["target_land"] - 1))
                self.assertEqual(s["qi"], cost)
                minutes = cost * 1440 / (s["rate"] * 17280 - 15000000)
                self.assertEqual(s["minutes"], round(minutes, 2))
                total += minutes
            self.assertEqual(plan["land_minutes"], round(total, 2))
            for field, qi in [
                ("grade_upgrade", {8: 0, 9: 365464710, 10: 1682865942}[grade]),
                ("output_upgrade", {21: 0, 26: 438843350, 31: 1178075730}[pct]),
            ]:
                minutes = qi / (7824 * 12)
                self.assertEqual(plan[field], dict(rate=7824, qi=qi, minutes=round(minutes, 2)))
                total += minutes
            self.assertEqual(plan["total_minutes"], round(total, 2))
            totals[key(plan)] = total
        self.assertEqual(len(totals), 9)
        best = min(totals.values())
        self.assertEqual(self.images[1]["minutes_per_day"], 1440)
        self.assertEqual(list(map(key, self.ranks)), sorted(totals, key=totals.get))
        for i, row in enumerate(self.ranks, 1):
            t = totals[key(row)]
            self.assertEqual(row["rank"], i)
            for field, value in (("total_minutes", t), ("days", t / 1440),
                                 ("extra_minutes", t - best), ("extra_days", (t - best) / 1440),
                                 ("relative_pct", t * 100 / best)):
                self.assertEqual(row[field], round(value, 2), (i, field))
        self.assertEqual(round(totals[9, 26] - totals[8, 26], 2), 570.76)

        eighth = self.ranks[7]
        self.assertEqual(key(eighth), (10, 26))
        self.assertEqual(eighth["extra_minutes"], 12694.76)
        shown = round(eighth["total_minutes"] - self.ranks[0]["total_minutes"], 2)
        self.assertEqual(shown, 12694.75)
        self.assertEqual(eighth["difference_of_displayed_minutes"], shown)

    def test_upgrade_deduction(self):
        scenario = self.images[0]["upgrade_sensitivity"]
        self.assertEqual(scenario["daily_deduction"], 15000000)
        self.assertEqual(scenario["upgrade_rate_per_minute"], 7824 * 12)
        totals = {key(r): r["total_minutes"] for r in scenario["scenarios"]}
        self.assertEqual(len(totals), 9)
        for plan in self.plans:
            parts = plan["steps"] + [plan["grade_upgrade"], plan["output_upgrade"]]
            t = sum(x["qi"] * 1440 / (x["rate"] * 17280 - 15000000) for x in parts)
            self.assertEqual(totals[key(plan)], round(t, 2))
        self.assertEqual(key(self.ranks[0]), (8, 26))
        self.assertEqual(min(totals, key=totals.get), (8, 21))
        self.assertEqual(round(totals[8, 26] - totals[8, 21], 2), 390.38)

    def test_power(self):
        config = dict(self.db.execute("""
            SELECT _ID,_Zaohua FROM apk_tablepurplemainsionfortunepower WHERE _ID IN (9,10)
        """))
        self.assertEqual(config, {9: 100, 10: 105})
        rates = {key(p): p["steps"][0]["rate"] for p in self.plans}
        self.assertEqual(key(self.power[0]), (8, 21))
        self.assertCountEqual(list(map(key, self.power[1:])), list(rates))
        for i, row in enumerate(self.power):
            energy = 18000000 if i else 15000000
            power = config[10 if i else 9]
            self.assertEqual(row["stage"], "一阶小世界紫府" if i else "九阶紫府")
            self.assertEqual(row["daily_energy"], energy)
            self.assertEqual(row["daily_power"], power)
            self.assertEqual(row["energy_per_power"], round(energy / power))
            self.assertEqual(row["rate"], rates[key(row)])
            minutes = energy / power / row["rate"] / 12
            self.assertEqual(row["hours_per_power"], round(minutes, 2))
            self.assertIn("图头h", self.images[2]["unit_conflict"])
            self.assertEqual(self.images[2]["assumed_ticks_per_minute"], 12)
            self.assertEqual(row["inferred_minutes_per_power"], round(minutes, 6))
            self.assertEqual(row["inferred_hours_per_power"], round(minutes / 60, 8))
            self.assertEqual(row["relative_pct"], round(minutes * 12 * 7824 / 150000 * 100, 2))
