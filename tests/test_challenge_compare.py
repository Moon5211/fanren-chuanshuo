"""Synthetic cross-checks: one target, independent symbols, one elemental addend."""
import copy
import json
import unittest

from tools.challenge_compare import challenge_compare
from tools.planner import Catalog


class ChallengeCompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def setUp(self):
        self.case = dict(task_id=2164, attack=100000, defense=190000, hp=200000,
                         actions=1, enemy_hits=1, enemy_hp=130000, enemy_attack=201000,
                         enemy_defense=0, pet_damage=1200)
        self.queue = dict(order=[dict(category="spell", id=9, rank=1, chance_pct=80),
                                 dict(category="artifact", id=6150, chance_pct=80)],
                          resist={"水":474, "火":980})

    def run_case(self, **changes):
        args = dict(encounter=self.case, talismans=[5001, "一品坤地符"], queue=self.queue)
        return challenge_compare(self.cat, **{**args, **changes})

    def test_paired_multipliers_and_no_double_physical_component(self):
        result = self.run_case()
        bare, attack, defense = result["plans"]
        self.assertIsNone(result["win_probability"])
        self.assertIsNone(bare["recipe"])
        self.assertEqual([p["queue_attack"] for p in result["plans"]],[100000,103000,100000])
        self.assertEqual([p["panel"]["defense"] for p in result["plans"]],[190000,190000,193000])
        self.assertEqual(attack["outgoing"]["capacity"], [104195,104205])
        self.assertEqual(bare["outgoing"]["capacity"], [101195,101205])
        self.assertEqual(bare["outgoing"], defense["outgoing"])
        self.assertEqual(bare["survival"],attack["survival"])
        self.assertEqual(defense["survival"]["incoming_per_hit"],[7995,8005])
        self.assertEqual(bare["queue_models"],defense["queue_models"])
        # 1474 + 8% and 33980 + 15%, net of 474 and 980 respectively.
        # Cumulative uses 80:20, weighted uses 50:50. Physical hits are already counted.
        for item, water, fire in ((bare,9000,48000), (attack,9240,48450)):
            for mode, expected in (("cumulative",(water*4+fire)//5),
                                   ("weighted_prefix",(water+fire)//2)):
                model = item["queue_models"][mode]
                self.assertEqual(model["expected_element"], [expected,expected])
                combined = [v+expected for v in item["outgoing"]["capacity"]]
                self.assertEqual(model["capacity_at_mean_element"],combined)
                gap = [max(0,130000-v) for v in reversed(combined)]
                self.assertEqual(model["gap_at_mean_element"],gap)
        self.assertEqual(bare["queue_models"]["weighted_prefix"]["gap_at_mean_element"],[295,305])

    def test_turn_endpoints_trigger_cap_and_missing_hp(self):
        case = dict(self.case, map_id=1173, actions=[2,50], defense=216500, enemy_hits=10)
        for field in ("task_id","enemy_hp","enemy_attack"):
            del case[field]
        queue = dict(order=[dict(category="spell",id=9,rank=1,chance_pct=100,max_triggers=1)],
                     resist={"水":[0,9500]})
        bare, attack, defense = self.run_case(encounter=case,queue=queue)["plans"]
        for row, element in ((bare,[0,9474]),(attack,[214,9714]),(defense,[0,9474])):
            for model in row["queue_models"].values():
                self.assertEqual(set(model["horizons"]), {"2","50"})
                self.assertEqual(model["horizons"]["50"]["uses"], [1])
                self.assertEqual(model["expected_element"],element)
                self.assertIsNone(model["gap_at_mean_element"])
                self.assertEqual(model["capacity_at_mean_element"][1],row["outgoing"]["capacity"][1]+element[1])
        self.assertEqual(bare["guard_candidates"][1]["survival"]["incoming_total"],[4950,5050])
        self.assertEqual(defense["guard_candidates"][1]["survival"]["incoming_total"],[10,50])

    def test_attack_does_not_add_points_to_blocked_damage(self):
        blocked = dict(self.case,enemy_defense=120000,pet_damage=0)
        bare, attack, _ = self.run_case(encounter=blocked,queue=None)["plans"]
        self.assertEqual(bare["outgoing"]["capacity"],[1,5])
        self.assertEqual(attack["outgoing"]["capacity"],[1,5])
        self.assertIsNone(attack["queue_models"])
        measured = dict(self.case,player_damage=[50,150])
        with self.assertRaisesRegex(ValueError,"player_damage"):
            self.run_case(encounter=measured)
        defense = self.run_case(encounter=measured,talismans=[5002])["plans"][1]
        self.assertEqual(defense["outgoing"]["physical"],[50,150])

    def test_ink_and_materials_are_per_formula_not_multiple_plans(self):
        raw = sorted((row for row in self.cat.get("talisman_stat_buffs")
                      if row["stat"] in ("攻击","防御")),key=lambda x:-x["points"])
        options = [r["item_id"] for r in raw]
        result = self.run_case(talismans=options)
        self.assertEqual(len(result["plans"]),37)
        for buff, entry in zip(raw,result["plans"][1:],strict=True):
            self.assertEqual(buff["item_id"],entry["recipe"]["item_id"])
            self.assertEqual(entry["recipe"]["ink"],buff["quality"]*10)
            self.assertEqual(sum(entry["recipe"]["ingredients"].values()),buff["quality"]*450)
            self.assertEqual(entry["survival"]["defense"],entry["panel"]["defense"])
            self.assertEqual(entry["panel"]["attack"]+entry["panel"]["defense"],290000+buff["points"])
        _, attack, defense = self.run_case(talismans=["五品乾天符",5050])["plans"]
        self.assertEqual(attack["recipe"]["ingredients"],{"天青菊":750,"活气果":750,"龙鳞果":750})
        self.assertEqual(defense["recipe"]["ingredients"],{"天青菊":750,"醉龙草":750,"龙鳞果":750})
        self.assertEqual(defense["recipe"]["ink"],50)
        json.dumps(result, allow_nan=False)

    def test_corrupt_recipe_rejected(self):
        cat = Catalog()
        entry = next(r for r in cat.get("craft_recipes") if r["item_id"]==5001)
        entry["ingredients"]["天青菊"] += 1
        with self.assertRaisesRegex(ValueError,"符方材料"):
            challenge_compare(cat,encounter=self.case,talismans=[5001])

    def test_inputs_unchanged_and_no_duplicate_skill(self):
        before = copy.deepcopy((self.case,self.queue))
        self.run_case()
        self.assertEqual(before,(self.case,self.queue))
        with self.assertRaisesRegex(ValueError,"skill_bonus"):
            self.run_case(encounter=dict(self.case,skill_bonus=1000))
        manual = self.run_case(encounter=dict(self.case,skill_bonus=1000),queue=None)["plans"][0]
        self.assertEqual(manual["outgoing"]["capacity"],[102195,102205])

    def test_reject_ambiguous_or_missing_arguments(self):
        for q in (dict(self.queue,turns=[1]),dict(self.queue,attack=200000),dict(self.queue,resist={}),
                  dict(self.queue,resist={"水":0}),dict(self.queue,order=[dict(id=9,category="pet")])):
            with self.subTest(queue=q), self.assertRaises(ValueError):
                self.run_case(queue=q)
        for choices in ([], [5001,"一品乾天符"],[5003], [True], [1], "一品乾天符"):
            with self.subTest(talismans=choices),self.assertRaises(ValueError):
                self.run_case(talismans=choices)
        for values in (dict(defense_talismans=[]),dict(actions=[]),dict(actions=51),dict(map_id=1173)):
            with self.subTest(values=values),self.assertRaises(ValueError):
                self.run_case(encounter=dict(self.case,**values))
        with self.assertRaises(ValueError):
            self.run_case(encounter=dict(attack=1,defense=0,hp=1,actions=1,task_id=2089))
        with self.assertRaises(ValueError):
            self.run_case(encounter=dict(attack=1,defense=0,hp=1,task_id=2164))
