import json
from pathlib import Path
import sqlite3
import unittest

from tools.skill_time_evidence import build


DATABASE = (Path(__file__).resolve().parents[1] / "凡人传说.sqlite3").as_uri() + "?mode=ro"


class SkillTimeTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", uri=True)
        self.addCleanup(self.db.close)
        self.db.execute("ATTACH DATABASE ? AS archive", (DATABASE,))

    def test_all_books_and_minutes(self):
        low, high = build(self.db)
        self.assertEqual([low["apk_count"], high["apk_count"]], [182, 240])
        costs = [3, 6, 9, 30, 60, 90, 270, 540, 1080]
        for tier, bounds, mult, total in [(low, (1, 5), 1, 34.8), (high, (6, 11), 2, 69.6)]:
            self.assertEqual((tier["min_stars"], tier["max_stars"]), bounds)
            n = tier["apk_count"] // 2
            self.assertEqual(tier["counts_by_kind"], {"心法": n, "攻诀": n})
            self.assertEqual(len(tier["steps"]), 9)
            for rank, step in enumerate(tier["steps"], 1):
                self.assertEqual((step["from_rank"], step["to_rank"]), (rank, rank+1))
                self.assertEqual(step["raw_cost"], costs[rank-1] * mult)
                self.assertEqual(step["base_hours"], costs[rank-1] * mult / 60)
                self.assertEqual(step["game_years"], costs[rank-1] * mult / 15)
            self.assertEqual(tier["steps"][-1]["cumulative_hours"], total)
        check = low["time_check"]
        self.assertEqual(check["operate_from"], {"心法": "筑基期", "攻诀": "金丹期"})
        self.assertEqual(check["minutes_per_game_year"], 15)
        self.assertEqual(len(check["bookings"]), 6)
        self.assertIn("100年", check["note"])
        self.assertEqual(len(low["book_issues_by_skill_id"]["书号反查不符"]), 16)
        self.assertEqual(high["book_issues_by_skill_id"],
                         {"书名不符": [512, 592], "学习说明不符": [1349]})
        json.dumps([low, high], ensure_ascii=False, allow_nan=False)

    def test_client_truncates_before_running(self):
        tier = build(self.db)[1]
        check = tier["running_check"]
        # 神兽图的首重基础 79，425% 灵根增量 335.75。先乘五再截断会误得 2073。
        self.assertEqual([(p["before_bonus"], p["bonus"], p["learned"], p["running"])
                          for p in check["defense_panels"] if p["skill_id"] == 515],
                         [(79, 335, 414, 2070), (158, 671, 829, 4145)])
        self.assertEqual(tier["work_value_raw"], 5)
        self.assertEqual(check["attack_example"]["effect"]["运转攻击"], 8100)
        client = check["client"]
        self.assertIn("无法确定实际面板净增", client["scope"])
        self.assertEqual(client["methods"]["GongFaData.get_nextUsedEffect"], "0x06002AA2")
        self.assertEqual(client["package"], "Android 1.1.6")
        rounding = client["rounding_check"]
        self.assertEqual(rounding["observations"], 16)
        self.assertEqual(rounding["mismatches"]["float32"], [])
        self.assertEqual([(r["observed"], r["estimated"]) for r in rounding["mismatches"]["decimal"]],
                         [(233, 234), (129, 130), (155, 156), (155, 156)])

    def test_reject_bad_records_in_isolated_copy(self):
        self.db.execute("CREATE TABLE apk_tablegongfa AS SELECT * FROM archive.apk_tablegongfa")
        for query, error in [
            ("UPDATE apk_tablegongfa SET _Cost8=539 WHERE _ID=576", "时长不一致"),
            ("UPDATE apk_tablegongfa SET _Cost8=NULL WHERE _ID=576", "时长无效"),
            ("UPDATE apk_tablegongfa SET _WorkValue=4 WHERE _ID=576", "运转标记异常"),
            ("DELETE FROM apk_tablegongfa WHERE _ID=576", "数量变化"),
        ]:
            with self.subTest(query=query):
                self.db.execute(query)
                with self.assertRaisesRegex(ValueError, error):
                    build(self.db)
                self.db.rollback()

    def test_stop_time_estimate_when_faq_changes(self):
        self.db.execute("CREATE TABLE apk_tablehelpcontent AS SELECT * FROM archive.apk_tablehelpcontent")
        self.db.execute("UPDATE apk_tablehelpcontent SET _answer=NULL WHERE _id=9")
        with self.assertRaisesRegex(ValueError, "FAQ"):
            build(self.db)
