"""Synthetic player inputs against the public ordinary / merit catalog."""
import json
import unittest

from tools.encounter_budget import encounter_budget
from tools.planner import Catalog


class EncounterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def calc(self, **scenario):
        data = dict(attack=150000, defense=200000, hp=100000, actions=50)
        return encounter_budget(self.cat, **{**data, **scenario})

    def test_named_guard_and_precursor_not_an_office(self):
        r = self.calc(map_id=1099, level_id=140, cleared_map_ids=[1097])
        self.assertEqual((r["target"]["name"], r["target"]["npc_id"]), ("始皇天南域魔王", 1219))
        self.assertEqual(r["entry"]["prerequisite_id"], 1098)
        self.assertFalse(r["entry"]["prerequisite_cleared"])
        self.assertIsNone(r["entry"]["unlocked"])
        self.assertEqual(r["enemy"], dict(attack=[232223,232223], defense=None, hp=None))
        self.assertEqual(r["reference"]["source_image"], 15)
        self.assertEqual(r["outgoing"]["physical"], [1,150005])
        self.assertIsNone(r["outgoing"]["output_gap"])
        self.assertEqual(r["enemy_hits"], [0,50])
        self.assertIsNone(r["win_probability"])
        r = self.calc(map_id=1099, cleared_map_ids=[1098], enemy_hp=123456,
                      enemy_attack=50000, enemy_defense=150000)
        self.assertTrue(r["entry"]["prerequisite_cleared"])
        self.assertEqual(r["reference"]["attack"], 232223)
        self.assertEqual(r["enemy"]["attack"], [50000,50000])
        self.assertEqual(r["outgoing"]["physical"], [1,5])
        self.assertEqual(r["outgoing"]["output_gap"], [123206,123406])

    def test_guide_candidate_retains_strict_task_identity(self):
        r = self.calc(task_id=2164, player_damage=150000, enemy_defense=999999,
                      pet_damage=[8000,12000], skill_bonus=5000, actions=[40,50])
        self.assertEqual((r["target"]["npc_id"], r["reference"]["source_image"]), (3578,5))
        self.assertIsNone(r["entry"]["meets_level"])
        self.assertEqual(r["enemy_sources"]["hp"], "攻略候选")
        out = r["outgoing"]
        self.assertEqual(out["per_action"], [163000,167000])
        self.assertEqual(out["capacity"], [6520000,8350000])
        self.assertEqual(out["output_gap"], [0,1780000])
        self.assertEqual(out["extra_per_action_ceil"], [0,44500])
        self.assertEqual(out["mean_needed_ceil"], [166000,207500])
        self.assertEqual(out["actions_needed"], [50,51])
        other = next(t for t in self.cat.get("merit_routes") if t["merit"]==7
                     and len(t["npc_ids"])==1 and t["task_id"]!=2164)
        second = self.calc(task_id=other["task_id"])
        self.assertIsNone(second["reference"])
        self.assertIsNone(second["survival"][0]["incoming_total"])
        self.assertIsNone(second["outgoing"]["actions_needed"])

    def test_same_guard_two_conditional_sources_and_defense_boundary(self):
        result = self.calc(map_id=1173, defense=216500, enemy_hits=10,
                           defense_talismans=["一品坤地符"])
        comparison = result["guard_comparison"]
        self.assertEqual(comparison["area"], "枉死地狱东域")
        self.assertEqual(comparison["difference_05_minus_15"], 980)
        self.assertEqual(comparison["active_source"], "图15")
        main, alternate = comparison["candidates"]
        self.assertEqual([(x["source_image"],x["attack"]) for x in (main,alternate)],
                         [(15,216020),(5,217000)])
        self.assertEqual(main["survival"], result["survival"])
        self.assertEqual(main["survival"][0]["incoming_total"], [10,50])
        self.assertEqual(alternate["survival"][0]["incoming_total"], [4950,5050])
        self.assertEqual(alternate["survival"][1]["incoming_total"], [10,50])
        self.assertIsNone(result["enemy"]["hp"])
        self.assertIsNone(result["outgoing"]["output_gap"])
        self.assertIsNone(self.calc(map_id=1174)["guard_comparison"])
        # The 8-merit task in the same map has its own NPC, attack and HP.
        self.assertIsNone(self.calc(task_id=2189)["guard_comparison"])

    def test_input_overrides_both_images_without_replacing_their_values(self):
        r = self.calc(map_id=1073, defense=152100, enemy_attack=[154000,154200], enemy_hp=12345,
                      enemy_hits=[4,5], player_damage=300, actions=10)
        refs = r["guard_comparison"]
        self.assertEqual(refs["active_source"], "输入情景")
        self.assertEqual(refs["difference_05_minus_15"], -288)
        self.assertEqual([x["survival"][0]["incoming_per_hit"] for x in refs["candidates"]],
                         [[183,193],[1,5]])
        self.assertEqual(r["survival"][0]["incoming_per_hit"], [1895,2105])
        self.assertEqual(r["enemy_sources"]["attack"], "输入情景")
        self.assertEqual(r["outgoing"]["output_gap"], [9345,9345])
        self.assertEqual(self.calc(map_id=1076)["guard_comparison"]["difference_05_minus_15"], -160)
        self.assertIsNone(self.calc(map_id=1041)["guard_comparison"])  # mixed header, player attack
        self.assertIsNone(self.calc(map_id=1099)["guard_comparison"])  # north does not cover south

    def test_ambiguity_and_dissimilar_labels_do_not_supply_stats(self):
        self.assertEqual(self.calc(map_id=1148)["guard_comparison"]["difference_05_minus_15"], -120)
        self.assertIsNone(self.calc(map_id=1197)["guard_comparison"])  # 血莲
        self.assertEqual(self.calc(map_id=1201)["guard_comparison"]["difference_05_minus_15"], -34978)
        cat = Catalog()
        page = next(p for p in cat.get("image_tables") if p["source_image"] == 5)
        row = next(x for x in page["records"] if x.get("target") == "枉死地狱东域")
        sample = dict(map_id=1173, attack=10000, defense=10000, hp=3000, actions=1)
        page["records"].append(dict(row))
        self.assertIsNone(encounter_budget(cat, **sample)["guard_comparison"])
        page["records"].pop()
        for changed in (dict(purpose="功德任务"), dict(purpose="推荐防御"), dict(hp=50000),
                        dict(attack=None), dict(player_attack_reference=50000)):
            original = dict(row)
            row.update(changed)
            r = encounter_budget(cat, **sample)
            self.assertIsNone(r["guard_comparison"])
            self.assertIsNone(r["enemy"]["hp"])
            row.clear()
            row.update(original)

    def test_multiple_templates_need_one_actor_not_north_reference(self):
        r = self.calc(task_id=2103)
        self.assertIsNone(r["outgoing"])
        self.assertFalse(r["survival"])
        self.assertIsNone(r["reference"])
        r = self.calc(task_id=2103, npc_id=1220)
        self.assertEqual(r["target"]["name"], "始皇天北域妖王")
        self.assertIsNone(r["enemy"]["attack"])
        self.assertIsNone(r["survival"][0]["hp_needed"])
        no_hits = self.calc(task_id=2103, npc_id=1220, enemy_hits=0)
        self.assertEqual(no_hits["survival"][0]["incoming_total"], [0,0])
        r = self.calc(task_id=2103, npc_id=952, enemy_attack=[200010,200020],
                      enemy_hp=[501,511], actions=[4,5], player_damage=100, enemy_hits=[1,3])
        self.assertEqual(r["target"]["name"], "始皇天北域魔物")
        self.assertEqual(r["outgoing"]["output_gap"], [1,111])
        self.assertEqual(r["outgoing"]["extra_per_action_ceil"], [1,28])
        self.assertEqual(r["survival"][0]["incoming_total"], [5,75])

    def test_talismans_are_alternatives_and_survival_is_strict(self):
        result = self.calc(task_id=2164, defense_talismans=["五品坤地符",5002],
                           enemy_hits=50, hp=100000)
        bare, one, five = result["survival"]
        self.assertIsNone(bare["talisman"])
        self.assertEqual(bare["incoming_total"], [399750,400250])
        self.assertEqual(bare["hp_gap"], [299751,300251])
        self.assertEqual(bare["defense_gap"], [5996,6006])
        self.assertEqual(one["defense"],203000)
        self.assertEqual(five["defense"],223000)
        self.assertEqual(five["talisman"]["item_id"],5050)
        self.assertFalse(five["talisman"]["applies_to_pvp"])
        self.assertEqual(five["incoming_total"], [50,250])
        self.assertEqual(five["hp_needed"], [51,251])
        self.assertEqual(five["hp_gap"], [0,0])
        # 250 HP dies to the fiftieth high roll, even with unbounded defense.
        edge = self.calc(task_id=2164, defense=208000, hp=250, enemy_hits=50)["survival"][0]
        self.assertEqual(edge["hp_gap"], [0,1])
        self.assertEqual(edge["defense_gap"], [0,None])
        self.assertEqual(edge["nonlethal_hits"], [49,249])
        zero = self.calc(task_id=2164, hp=1, enemy_hits=0)["survival"][0]
        self.assertEqual(zero["hp_needed"], [1,1])
        self.assertEqual(zero["defense_gap"], [0,0])

    def test_minimum_defense_against_exhaustive_integer_hits(self):
        for attack in (0, 1, 7, 17):
            for hp in (1, 3, 6, 11, 20, 25, 222):
                for hits in (1, 2, 3):
                    r = self.calc(map_id=1099, enemy_attack=attack, defense=0, hp=hp, enemy_hits=hits)
                    bounds = []
                    for delta in (-5,5):
                        bounds.append(next((d for d in range(attack+1)
                                            if max(1, max(0,attack-d)+delta)*hits < hp), None))
                    self.assertEqual(r["survival"][0]["defense_gap"], bounds)

    def test_no_unlock_from_level_or_missing_template(self):
        for level, enough in [(70,False),(71,True),(140,True),(None,None)]:
            r = self.calc(task_id=2001, level_id=level)
            self.assertIs(r["entry"]["meets_level"],enough)
            self.assertIsNone(r["entry"]["unlocked"])
            self.assertIsNone(r["outgoing"])
            self.assertIsNone(r["win_probability"])
            self.assertTrue(r["missing"])

    def test_invalid_or_ambiguous_inputs(self):
        for args in ({}, {"map_id":1099,"task_id":2164}, {"map_id":1099,"npc_id":951},
                     {"task_id":2103,"npc_id":1219}, {"task_id":2164,"cleared_map_ids":[]},
                     {"task_id":7}, {"map_id":"始皇天南域"}, {"task_id":True},
                     {"task_id":2103,"enemy_hp":1}, {"task_id":2001,"player_damage":1}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.calc(**args)
        for args in (dict(actions=0), dict(actions=[5,4]), dict(actions=51), dict(actions=[40,True]),
                     dict(enemy_hp=0), dict(enemy_hits=51), dict(player_damage=-1), dict(hp=0),
                     dict(skill_bonus="0"), dict(attack=1.5), dict(defense=False), dict(level_id=142),
                     dict(defense_talismans=["五品坤地符",5050]), dict(defense_talismans=[5001]),
                     dict(defense_talismans="五品坤地符"), dict(defense_talismans=[False])):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.calc(task_id=2164, **args)

    def test_all_shards_serializable_without_catalog_mutation(self):
        before = json.dumps(self.cat.get("merit_routes"))
        guards, candidates = 0, 0
        for section, key in (("region_guards","map_id"), ("merit_routes","task_id")):
            for row in self.cat.get(section):
                r = self.calc(**{key:row[key]})
                self.assertIsNone(r["win_probability"])
                json.dumps(r, allow_nan=False)
                if section == "region_guards":
                    guards += 1
                    self.assertIsNone(r["enemy"]["hp"])
                elif r["reference"]:
                    candidates += 1
                    self.assertIn(row["role"], ("抵御域外天魔","抵御域外天魔王"))
        self.assertEqual((guards,candidates),(268,10))
        self.assertEqual(before, json.dumps(self.cat.get("merit_routes")))
