"""实图累计点数与未实测的重数外推分别校验。"""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unittest

from tools.skill_points import skill_points


ROOT = Path(__file__).resolve().parents[1]


class SkillPointsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)

    def screenshot(self, file, guide_id, status):
        pages = json.loads((ROOT / "research" / file).read_text(encoding="utf8"))
        page, = [p for p in pages if p["guide_id"] == guide_id and p["ordinal"] == 4]
        self.assertEqual(page["review"], status)
        self.assertEqual(hashlib.sha256((ROOT / page["file"]).read_bytes()).hexdigest(), page["sha256"])
        return page["records"]

    def apk_base(self, code, name):
        row, = self.db.execute("""
            SELECT g._Name, g._Linggen, i._Desc FROM apk_tablegongfa g
            JOIN apk_tableitem i ON i._ID=g._ItemID AND i._MinAttack=g._ID AND i._Type=40
            WHERE g._ID=? AND g._Name=i._Name
        """, (code,))
        self.assertEqual(row[0], name)
        return int(re.search(r"(?:基础|初始)效果为[：:](\d+)", row[2])[1]), row[1]

    def test_420_percent_same_screenshot_sixteen_rows(self):
        # 只是一张图的十六行，不能作为十六份独立验收战报。
        rows = self.screenshot("evidence7_sect.json", "693485218966798504", "完整结构化")
        self.assertEqual(len(rows), 16)
        mismatches = set()
        for row in rows:
            with self.subTest(side=row["side"], row=row["row"]):
                base, receives_bonus = self.apk_base(row["gongfa_id"], row["name"])
                self.assertEqual((receives_bonus, row["root_bonus_pct"]), (1, 420))
                self.assertEqual(row["before_bonus"], base * row["layer"])
                points = skill_points(base, row["layer"], row["root_bonus_pct"])
                self.assertEqual(points["float32"], row["defence"])
                self.assertEqual(points["float32"] - row["before_bonus"], row["bonus"])
                if points["decimal"] != row["defence"]:
                    self.assertEqual(points["decimal"] - row["defence"], 1)
                    mismatches.add(row["name"])
        self.assertEqual(mismatches, {"青霞心法", "天心心法", "茅山心法", "斗狂心法"})

    def test_first_rank_no_bonus_six_visible_rows(self):
        # 部分核对的截图仅取已核的六本功法，不读取角色或倒计时。
        rows = self.screenshot("evidence8_practice.json", "448647843897410594", "部分核对")
        books = [r for r in rows if "points" in r]
        self.assertEqual(len(books), 6)
        for row in books:
            with self.subTest(book=row["name"]):
                base, receives_bonus = self.apk_base(row["apk_id"], row["name"])
                self.assertEqual(receives_bonus, int(row["attribute"] != "生命"))
                self.assertEqual(row["rank"], 1)
                self.assertEqual(skill_points(base, 1, 0),
                                 {"decimal": row["points"], "float32": row["points"]})

    def test_conditional_margins_keep_same_rounding_at_both_ranks(self):
        base, _ = self.apk_base(51, "灵寂心法")
        points = [skill_points(base, rank, 420) for rank in range(1, 11)]
        self.assertEqual([r["decimal"] for r in points], [234 * rank for rank in range(1, 11)])
        # 灵寂心法只见七重。以下七升八、八升九均为算法外推。
        self.assertEqual(points[7]["decimal"] - points[6]["decimal"], 234)
        self.assertEqual(points[7]["float32"] - points[6]["float32"], 233)
        self.assertEqual(points[8]["float32"] - points[7]["float32"], 234)
        self.assertEqual(skill_points(53, 8, 420), {"decimal": 2204, "float32": 2204})

    def test_fractional_percent_and_opposite_rounding_direction(self):
        self.assertEqual(skill_points(10, 8, 182.5), {"decimal": 226, "float32": 226})
        self.assertEqual(skill_points(10, 1, 9.9999999), {"decimal": 10, "float32": 11})
        self.assertEqual(skill_points(45, 1, 420), skill_points(45, 1, 420.0))

    def test_reverse_book_candidates_check_basis_separately_from_ownership(self):
        # 仅校验静态候选的基础值，不根据物品等级推断活动资格或持有状态。
        origins, candidates = set(), set()
        for prefix in ("乙巳", "道极", "道禄", "道云", "天灵", "天相", "道灵", "道玄"):
            for suffix, effect, value in (("心法", "防御", 43), ("诀", "攻击", 43), ("秘诀", "修炼速度", 25)):
                name = prefix + suffix
                with self.subTest(name=name):
                    skill, = self.db.execute(
                        "SELECT _ID,_ItemID,_Icon,_Level FROM apk_tablegongfa WHERE _Name=?", (name,))
                    code, original, icon, stars = skill
                    book, = self.db.execute(
                        "SELECT _ID,_Name,_Icon,_Quality,_Level,_Use,_Desc FROM apk_tableitem "
                        "WHERE _Type=40 AND _MinAttack=?", (code,))
                    named, = self.db.execute("SELECT _ID FROM apk_tableitem WHERE _Name=?", (name,))
                    self.assertEqual(book[:6], (named[0], name, icon, stars, 1, 1))
                    self.assertNotEqual(book[0], original)
                    self.assertIn(f"《{name}》", book[6])
                    self.assertIn(f"增加{effect}，基础效果为：{value}点", book[6])
                    origins.add(original)
                    candidates.add(book[0])
                    p = [skill_points(value, level, 420) for level in range(6, 10)]
                    gains = [b["float32"] - a["float32"] for a, b in zip(p, p[1:])]
                    self.assertEqual(gains, [129, 130, 130] if value == 25 else [224, 223, 224])
        self.assertEqual((len(origins), len(candidates)), (12, 24))

    def test_reject_invalid_values(self):
        for bad in (0, -1, True, "1", 1.5):
            with self.assertRaises(ValueError):
                skill_points(bad, 1, 0)
        for bad in (0, 11, True, 7.0, "8"):
            with self.assertRaises(ValueError):
                skill_points(45, bad, 0)
        for bad in (-0.1, None, False, "420", float("nan"), float("inf"), 1e99):
            with self.assertRaises(ValueError):
                skill_points(45, 8, bad)
