"""历史客户端界面回归。公开截图不代表切换前后人物面板实测。"""
import unittest

from tools.skill_points import skill_points, skill_running


# TapTap《个人心得(功法篇)》2023-03-22，第 10 至 12 图。
# https://www.taptap.cn/moment/387744897404243338
# 图 12 按行读取，初值据 1.1.6 同名书。逐重基础增量等于初值仅作本组试算条件。
RUNNING_ROWS = (
    ("天音心法", 34, 9, 3825, 2295),
    ("灵山心法", 35, 8, 3500, 2100),
    ("月音心法", 26, 8, 2600, 1560),
    ("法华心法", 34, 5, 2125, 1275),
    ("寒毒心法", 26, 6, 1950, 1170),
    ("神意心法", 24, 6, 1800, 1080),
    ("古月心法", 23, 6, 1725, 1035),
)


class SkillRunningTests(unittest.TestCase):
    def test_running_rows_and_paired_passive_panel(self):
        for name, initial, rank, total, display_bonus in RUNNING_ROWS:
            with self.subTest(name=name):
                panel = skill_running(initial, initial, rank, 150)["current"]
                self.assertEqual((panel["running"], panel["running_root_display"]),
                                 (total, display_bonus))
        # 图 11 与图 12 为同一本、同重、同灵根。五倍作用于整个常驻栏。
        result = skill_running(34, 34, 9, 150)
        current = result["current"]
        self.assertEqual((current["passive"], current["passive_root_display"]), (765, 459))
        self.assertEqual((current["raw"], current["root_bonus"]), (306, 459))
        self.assertEqual(current["net_vs_passive"], {"additive": 3825, "replacement": 3060})
        self.assertEqual(result["next"], skill_running(34, 34, 10, 150)["current"])
        self.assertEqual(result["upgrade_gain"],
                         {"passive": 85, "running": 425, "additive": 510, "replacement": 425})

    def test_swap_only_changes_active_contribution(self):
        old = skill_running(35, 35, 8, 150)["current"]["net_vs_passive"]
        new = skill_running(34, 34, 9, 150)["current"]["net_vs_passive"]
        self.assertEqual({k: new[k] - old[k] for k in old}, {"additive": 325, "replacement": 260})

    def test_queue_labels_are_not_differences_of_rounded_panels(self):
        # 图 10 七行队列。灵根条件据同帖相邻图，未取得角色升级后的实测差。
        for name, initial, target, label in (
                ("灵山诀", 35, 8, 87),
                ("青羽诀", 24, 2, 60), ("太朴诀", 25, 2, 62),
                ("青羽诀", 24, 3, 60), ("太朴诀", 25, 3, 62),
                ("青羽诀", 24, 4, 60), ("太朴诀", 25, 4, 62)):
            with self.subTest(name=name, target=target):
                self.assertEqual(skill_points(initial, 1, 150)["float32"], label)
                result = skill_running(initial, initial, target - 1, 150)
                self.assertEqual(result["next"]["passive"], skill_points(initial, target, 150)["float32"])
        self.assertEqual(skill_running(35, 35, 7, 150)["upgrade_gain"]["passive"], 88)
        self.assertEqual([skill_running(25, 25, i, 150)["upgrade_gain"]["passive"]
                          for i in (1, 2, 3)], [63, 62, 63])

    def test_increment_independent_and_brackets_computed_from_display(self):
        result = skill_running(initial=18, increment=3, rank=5, root_percent=150)
        self.assertEqual(result["current"]["raw"], 30)
        following = result["next"]
        self.assertEqual((following["raw"], following["root_bonus"]), (33, 49))
        self.assertEqual((following["passive"], following["running"]), (82, 410))
        # 截断常驻后乘五。运转栏括号另由 410 - 410/2.5 反推，不等于 49×5。
        self.assertEqual(following["running_root_display"], 246)
        self.assertEqual(result["upgrade_gain"],
                         {"passive": 7, "running": 35, "additive": 42, "replacement": 35})

    def test_single_precision_precedes_running_multiplier(self):
        result = skill_running(45, 45, 7, 420)
        self.assertEqual(result["current"]["passive"], 1638)
        self.assertEqual(result["next"]["passive"], 1871)
        self.assertEqual(result["next"]["running"], 9355)
        self.assertEqual(result["upgrade_gain"]["running"], 1165)

    def test_custom_cap_no_gain_and_explicit_zero(self):
        for cap in (1, 7, 10):
            result = skill_running(18, 0, cap, 0, max_rank=cap, work_value=1)
            self.assertIsNone(result["next"])
            self.assertIsNone(result["upgrade_gain"])
            self.assertEqual(result["current"]["running"], 18)
            self.assertEqual(result["current"]["net_vs_passive"]["replacement"], 0)
        self.assertEqual(skill_running(18, 0, 1, 0)["upgrade_gain"]["passive"], 0)

    def test_reject_missing_or_invalid_inputs(self):
        values = dict(initial=12, increment=1, rank=2, root_percent=0)
        for key, cases in dict(initial=[None, 0, -1, True, 1.2], increment=[None, -1, False, 1.2],
                               rank=[0, 11, True, 2.0], root_percent=[None, -1, True, float("nan"),
                               float("inf"), 1e90], work_value=[0, True, 1.0, 2**32],
                               max_rank=[0, 1, 12, True, 8.0]).items():
            for bad in cases:
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    skill_running(**{**values, key: bad})
