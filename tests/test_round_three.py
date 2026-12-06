import unittest
from random import Random

from tools.combat import Actor, duel
from tools.combat_validation import validate
from tools.exploration_yield import summarize
from tools.inner_optimizer import compare


class OptimizationTests(unittest.TestCase):
    def test_optimizer_values_incremental_rate_and_breakthroughs(self):
        rows = [
            {"id": 26, "unlock_level_id": 63, "effect": "修炼速度", "max_level": 2,
             "costs": [20, 100], "gain_per_level_linear_scenario": 10},
            {"id": 40, "unlock_level_id": 93, "effect": "修炼速度", "max_level": 5,
             "costs": [100] * 5, "gain_per_level_linear_scenario": 100},
        ]
        config = {"realm_level_id": 91, "balance": 40, "rate_per_tick": 10, "levels": {"26": 1, "40": 0},
                  "temporary_rate_per_tick": 10, "temporary_seconds": 10,
                  "breakthroughs": [
                      {"realm_level_id": 93, "cost": 80, "failure_loss": 20, "success_probability": 0.5},
                      {"realm_level_id": 101, "cost": 200, "failure_loss": 0, "success_probability": 1},
                  ]}
        routes = compare(rows, config, (1,))["horizons_days"][1]
        true = routes["A_真元五重"]
        self.assertEqual(true["breakthrough_seconds"][93], 20)
        self.assertEqual(len(true["upgrades"]), 5)
        self.assertEqual(routes["B_神意炼精化气"]["upgrades"][0]["level"], 2)
        self.assertEqual(routes["B_神意炼精化气"]["upgrades"][0]["payback_seconds"], 50)
        self.assertIn(101, routes["D_先散仙再回补"]["breakthrough_seconds"])
        self.assertGreaterEqual(routes["E_自动搜索"]["score_xp_equivalent"], true["score_xp_equivalent"])

    def test_exploration_weights_batches_and_preserves_missing(self):
        samples = [
            {"map": "A", "rounds": 10, "totals": {"herb": 10}, "source": "a"},
            {"map": "A", "rounds": 30, "totals": {"herb": 0}, "source": "b"},
            {"map": "B", "rounds": 30, "totals": {"stone": 15}, "source": "a"},
        ]
        result = summarize(samples, 100, {"herb": 18}, {"herb": 8}, {"herb": 1})
        self.assertEqual(result["A"]["materials"]["herb"]["per_100_rounds"], 25)
        self.assertEqual(result["A"]["materials"]["herb"]["batch_spread_per_100"], [0, 100])
        self.assertEqual(result["A"]["recipe"]["projected_rounds"], 40)
        self.assertIsNone(result["B"]["recipe"]["projected_rounds"])
        self.assertIsNone(result["B"]["weighted_objective"]["points_per_day"])


class ValidationTests(unittest.TestCase):
    def test_waves_trace_and_profile_errors(self):
        player = {"attack": 100, "defense": 100, "hp": 1000}
        enemy = {"attack": 100, "defense": 100, "hp": 1000}
        pet = {"attack": 50, "defense": 0, "hp": 100}
        one = duel(Actor(**player), [Actor(**enemy)], Random(0), pet=Actor(**pet),
                   trace=True, profile="candidate", round_limit=1)
        self.assertEqual([row["actor"] for row in one["events"]], ["player", "pet", "enemy"])
        self.assertEqual(one["events"][1]["uncapped_damage"], 50)
        case = {"id": "synthetic", "split": "validation", "source": "test fixture", "player": player,
                "enemies": [enemy], "pet": pet, "rules": {"round_limit": 1},
                "observed": {"damage_done": 51, "win": False}}
        partial = {"id": "partial", "split": "calibration", "source": "test fixture"}
        result = validate([case, partial], trials=3)
        self.assertEqual(result["validation"]["candidate"]["metrics"]["damage_done"]["mae"], 0)
        self.assertEqual(result["validation"]["baseline"]["metrics"]["damage_done"]["mae"], 49)
        self.assertEqual(result["calibration"]["baseline"]["cases"], 0)
        self.assertIn("enemies", result["skipped"][0]["missing"])
        with self.assertRaises(ValueError):
            validate([case, dict(case, split="calibration")])


if __name__ == "__main__":
    unittest.main()
