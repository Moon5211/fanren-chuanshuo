"""Conditional 妖防 subtraction and the one active pet effect per turn rule."""
from dataclasses import replace
from random import Random
import unittest

from tools.combat import Actor, Effect, PROFILES, compare_plans, duel, scenario_actor


class PetDefenseModeTests(unittest.TestCase):
    def setUp(self):
        self.player = Actor(100, 0, 500)
        self.pet = Actor(50, 40, 90)
        self.target = Actor(1, 30, 600, pet_defense=12)

    def combat(self, *enemies, pet=None, rounds=1, **rules):
        return duel(self.player, list(enemies) or [self.target], Random(9),
                    pet=pet or self.pet, round_limit=rounds, trace=True,
                    pet_defense_mode="subtract", **rules)

    def pet_events(self, battle):
        return [e for e in battle["events"] if e["actor"] == "pet"]

    def test_old_inputs_keep_profile_and_override(self):
        enemy = Actor(1, 30, 600)
        for profile, extra, damage in [("baseline", {}, 90), ("candidate", {}, 120),
                                       ("candidate", {"pet_true_damage": False}, 90),
                                       ("baseline", {"pet_true_damage": True}, 120)]:
            r = duel(self.player, [enemy], Random(9), pet=self.pet,
                     profile=profile, round_limit=1, **extra)
            self.assertEqual(r["damage_done"], damage)
            self.assertNotIn("pet_defense_mode", r)

    def test_pet_defense_never_uses_normal_defense(self):
        for profile in PROFILES:
            for ordinary, pet_defense, expected in [(30, 12, 38), (500, 12, 38), (30, 0, 50), (30, 99, 1)]:
                with self.subTest(profile=profile, defense=ordinary, pet_defense=pet_defense):
                    enemy = replace(self.target, defense=ordinary, pet_defense=pet_defense)
                    r = self.combat(enemy, profile=profile, physical_jitter=(0, 0),
                                    pet_jitter=(0, 0), unbroken_jitter=(1, 1))
                    self.assertEqual(self.pet_events(r)[0]["damage"], expected)
                    self.assertEqual(r["damage_done"], max(1, 100 - ordinary) + expected)
                    self.assertIn("假设", r["pet_defense_assumption"])

    def test_wave_specific_pet_defense_and_unknown_not_zero(self):
        first = replace(self.target, hp=108)
        second = replace(self.target, pet_defense=29)
        result = self.combat(first, second, rounds=2)
        self.assertEqual([e["damage"] for e in self.pet_events(result)], [38, 21])
        unknown = replace(second, pet_defense=None)
        for enemies in ([unknown], [first, unknown]):
            with self.assertRaisesRegex(ValueError, "pet_defense"):
                self.combat(*enemies)
        for invalid in (-1, True, "0", float("inf"), float("nan")):
            with self.assertRaisesRegex(ValueError, "pet_defense"):
                replace(self.target, pet_defense=invalid)
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.combat(pet_true_damage=True)
        with self.assertRaisesRegex(ValueError, "pet_defense_mode"):
            duel(self.player, [self.target], Random(0), pet=self.pet, pet_defense_mode="typo")

    def test_each_skill_hit_uses_pet_defense(self):
        skill = Effect("兽诀", "damage", 1, attack_pct=110, hits=2, category="pet_technique",
                       replaces_basic=True, bypass_defense=True)
        pet = replace(self.pet, effects=[skill])
        self.assertEqual([e["damage"] for e in self.pet_events(self.combat(pet=pet))], [43, 43])
        bypass = replace(self.pet, basic_bypass_defense=True)
        self.assertEqual(self.pet_events(self.combat(pet=bypass))[0]["damage"], 38)
        with self.assertRaisesRegex(ValueError, "Elemental"):
            self.combat(pet=replace(pet, effects=[replace(skill, element="火")]))

    def test_active_talent_and_technique_exclude_across_groups_only_for_pet(self):
        talent = Effect("天赋", "damage", 1, flat=40, category="pet_talent",
                        max_triggers=1, group="a")
        technique = Effect("兽诀", "damage", 1, flat=45, category="pet_technique",
                           replaces_basic=True, group="b")
        for mode in ("independent", "catalog_priority", "cumulative", "weighted_prefix"):
            pet = replace(self.pet, effects=[talent, technique])
            events = self.pet_events(self.combat(pet=pet, proc_mode=mode, rounds=2))
            self.assertEqual([(e["round"], e["action"]) for e in events if e["action"] != "basic"],
                             [(1, "天赋"), (2, "兽诀")])
        pet = replace(self.pet, effects=[technique, talent])
        self.assertEqual([e["action"] for e in self.pet_events(self.combat(pet=pet))], ["兽诀"])
        # Unlabelled generic effects and the player's own groups retain their old semantics.
        generic = replace(self.pet, effects=[replace(talent, category="skill"), technique])
        self.assertEqual([e["action"] for e in self.pet_events(self.combat(pet=generic))], ["天赋", "兽诀"])
        player = replace(self.player, effects=[talent, technique])
        r = duel(player, [self.target], Random(9), trace=True, round_limit=1)
        self.assertEqual([e["action"] for e in r["events"] if e["actor"] == "player"], ["天赋", "兽诀"])

    def test_scenario_input_and_plan_propagate_assumption(self):
        enemy = scenario_actor(dict(attack=1, defense=30, hp=600, pet_defense=12))
        result = compare_plans(self.player, [enemy], [{"name": "无符", "cost": 0}],
                               pet=self.pet, profile="candidate", round_limit=1,
                               pet_defense_mode="subtract")
        plan, = result["plans"]
        self.assertEqual(plan["damage_done"], 108)
        self.assertEqual(plan["pet_defense_mode"], "subtract")
        self.assertIn("假设", plan["pet_defense_assumption"])
        self.assertIsNone(plan["win_probability"])
