"""A shared round limit can expire just after a wave is cleared."""
import random
import unittest

from tools.combat import Actor, duel, evaluate


class WaveBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.hero = Actor(10, 0, 100)
        self.enemies = [Actor(90, 0, 10, speed=1), Actor(50, 0, 10, speed=1)]

    def test_unentered_wave_does_not_restore_health(self):
        for carry_hp in (False, True):
            with self.subTest(carry_hp=carry_hp):
                report = duel(self.hero, self.enemies, random.Random(0), round_limit=1,
                              round_scope="battle", carry_hp=carry_hp, carry_effects=False, trace=True)
                self.assertEqual(report["outcome"], "timeout")
                self.assertEqual((report["rounds"], report["waves_cleared"]), (1, 1))
                self.assertEqual((report["damage_taken"], report["remaining_hp"]), (90, 10))
                self.assertEqual(report["remaining_enemy_hp"], 10)
                first, waiting = report["wave_log"]
                self.assertEqual(first["exit_hp"], 10)
                self.assertFalse(waiting["entered"])
                self.assertEqual((waiting["rounds"], waiting["entry_hp"], waiting["exit_hp"]), (0, 10, 10))
                self.assertTrue(all(event["wave"] == 1 for event in report["events"]))

    def test_default_fifty_round_limit_preserves_health_in_summary(self):
        enemies = [Actor(1, 0, 500, speed=1), self.enemies[-1]]
        summary = evaluate(self.hero, enemies, carry_hp=False, trials=2)
        self.assertEqual(summary["outcome_counts"]["timeout"], 2)
        self.assertEqual(summary["remaining_hp"], 50)
        self.assertEqual(summary["remaining_enemy_hp"], 10)

    def test_actual_entry_still_restores_health(self):
        for scope, limit in (("battle", 2), ("wave", 1)):
            with self.subTest(scope=scope):
                report = duel(self.hero, self.enemies, random.Random(0), round_limit=limit,
                              round_scope=scope, carry_hp=False, trace=True)
                self.assertTrue(report["win"])
                self.assertEqual(report["rounds"], 2)
                self.assertTrue(report["wave_log"][1]["entered"])
                self.assertEqual(report["wave_log"][1]["entry_hp"], 100)
                self.assertEqual(report["remaining_hp"], 50)
