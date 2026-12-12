"""Cross-check NPC lord stages with the two guide tables, using synthetic panels."""
import json
import unittest

from tools.challenge_compare import challenge_compare
from tools.encounter_budget import encounter_budget
from tools.planner import Catalog


class LordBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def setUp(self):
        # One HP above the high-roll loss of four synthetic hits.
        self.example = dict(npc_lord="赤明天", attack=100000, defense=225600,
                            hp=305, actions=50, enemy_hits=4, enemy_defense=0)

    def calc(self, **updates):
        return encounter_budget(self.cat, **{**self.example, **updates})

    def test_two_distinct_attacks_one_hp_pool_and_strict_survival(self):
        r = self.calc()
        self.assertEqual((r["target"]["kind"], r["target"]["name"]), ("npc_lord","赤明天界主"))
        self.assertIsNone(r["target"]["npc_id"])
        self.assertIn("玩家", r["target"]["scope"])
        self.assertIsNone(r["guard_comparison"])
        self.assertEqual({x["source_image"]:(x["attack"],x["hp"]) for x in r["reference"]["candidates"]},
                         {15:(225671,6240000),16:(225605,6240000)})
        self.assertEqual(r["enemy"]["attack"],[225605,225671])
        self.assertEqual(r["enemy"]["hp"],[6240000,6240000])
        self.assertEqual(r["outgoing"]["mean_needed_ceil"],[124800,124800])
        self.assertEqual(r["outgoing"]["output_gap"],[1239750,1240250])
        self.assertEqual(r["survival"][0]["incoming_per_hit"],[1,76])
        self.assertEqual(r["survival"][0]["hp_needed"],[5,305])
        self.assertEqual(r["survival"][0]["hp_gap"],[0,0])
        self.assertEqual(self.calc(hp=304)["survival"][0]["hp_gap"],[0,1])

    def test_unknowns_are_not_proof_of_unlock_or_fifty_available_turns(self):
        r = self.calc(enemy_hits=None, enemy_defense=None, actions=[40,50], level_id=140)
        self.assertIsNone(r["entry"]["unlocked"])
        self.assertIsNone(r["win_probability"])
        self.assertIsNone(r["enemy"]["defense"])
        self.assertEqual(r["enemy_hits"],[0,50])
        self.assertEqual(r["outgoing"]["physical"],[1,100005])
        self.assertEqual(r["outgoing"]["mean_needed_ceil"],[124800,156000])
        self.assertIn("前置", "".join(r["missing"]))
        self.assertIn("跨波", "".join(r["missing"]))
        self.assertEqual(r["outgoing"]["pet"], [0,0])
        self.assertTrue(any("妖宠" in x for x in r["missing"]))

    def test_independent_stage_observations_do_not_change_author_values(self):
        r = self.calc(enemy_attack=230000, enemy_hp=[200000,400000],
                      actions=3, player_damage=90000)
        self.assertEqual(r["reference"]["attack"],[225605,225671])
        self.assertEqual(r["reference"]["hp"],6240000)
        self.assertEqual(r["enemy"]["attack"],[230000,230000])
        self.assertEqual(r["enemy_sources"]["attack"],"输入情景")
        self.assertEqual(r["outgoing"]["output_gap"],[0,130000])
        self.assertEqual(self.calc()["enemy"]["hp"],[6240000,6240000])

    def test_separate_map_task_and_star_office(self):
        # The adjacent 破军 column is not a lord, despite its higher HP.
        star = self.cat.named("world_offices")["赤明天破军星君"]
        self.assertEqual((star["attack_reference"],star["hp_reference"]),(165806,6632240))
        guard = self.calc(npc_lord=None,map_id=1068)
        self.assertEqual((guard["target"]["npc_id"],guard["enemy"]["attack"]),(1184,[139228]*2))
        self.assertIsNone(guard["enemy"]["hp"])
        task = self.calc(npc_lord=None,task_id=2162)
        self.assertEqual(task["target"]["npc_id"],3576)
        self.assertIsNone(task["enemy"]["attack"])
        self.assertIsNone(task["enemy"]["hp"])
        for bad in ("赤明天界主","赤明大帝","赤明天北域","赤明天破军星君",
                    "赤明天域外天魔","赤明天6功德","赤明","",True,7,["赤明天"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.calc(npc_lord=bad)
        for extra in (dict(map_id=1068),dict(task_id=2162),dict(npc_id=1494),dict(npc_id=2185),
                      dict(cleared_map_ids=[]),dict(cleared_map_ids=[1068])):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.calc(**extra)

    def test_challenge_symbols_reuse_lord_without_a_fabricated_template(self):
        r = challenge_compare(self.cat, encounter=self.example, talismans=[5001,5002],
                              queue=dict(order=[dict(category="spell",id=9,rank=1)],resist={"水":0}))
        self.assertIsNone(r["target"]["npc_id"])
        self.assertEqual(r["reference"],self.calc()["reference"])
        self.assertIsNone(r["win_probability"])
        bare, attack, defense = r["plans"]
        self.assertEqual(attack["outgoing"]["output_gap"],[1089750,1090250])
        self.assertEqual(defense["outgoing"],bare["outgoing"])
        self.assertEqual(defense["survival"]["incoming_total"],[4,20])
        self.assertEqual([p["queue_attack"] for p in r["plans"]],[100000,103000,100000])
        self.assertTrue(all(not p["guard_candidates"] for p in r["plans"]))
        self.assertIsNotNone(bare["queue_models"]["cumulative"]["gap_at_mean_element"])
        # Do not bypass the original ambiguity check for tasks lacking a single opponent.
        with self.assertRaises(ValueError):
            challenge_compare(self.cat, encounter=dict(task_id=2089,attack=1,defense=1,hp=1,actions=1),
                              talismans=[5001])

    def test_all_lords_by_original_chart_columns_including_agreements(self):
        pages = {p["source_image"]:p for p in self.cat.get("image_tables") if p["source_image"] in (15,16)}
        c = pages[16]["columns"].index("界主")
        a = {r["map"]:r for r in pages[15]["records"]}
        b = {r["map"]:r for r in pages[16]["records"]}
        offices = [x for x in self.cat.get("world_offices") if x["slot"]=="界主"]
        self.assertEqual(len(offices),67)
        self.assertEqual(set(a),set(b))
        agreements = 0
        for office in offices:
            source = office["source_map"]
            expected = {15:(a[source]["lord_attack"],a[source]["lord_hp"]),
                        16:(b[source]["attack"][c],b[source]["hp"][c])}
            r = self.calc(npc_lord=office["map"])
            rows = r["reference"]["candidates"]
            self.assertEqual(len(rows),2)
            self.assertEqual({i["source_image"]:(i["attack"],i["hp"]) for i in rows},expected)
            self.assertEqual(r["enemy"]["attack"],sorted(x[0] for x in expected.values()))
            self.assertEqual(r["enemy"]["hp"],[expected[15][1],expected[16][1]])
            self.assertEqual(expected[15][1],expected[16][1])
            agreements += expected[15]==expected[16]
            json.dumps(r,allow_nan=False)
        self.assertEqual(agreements,6)

    def test_missing_conflicting_and_ambiguous_sources_fail_closed(self):
        cat = Catalog()
        rows = cat.get("world_offices")
        office = next(r for r in rows if r["name"]=="赤明天界主")
        rows.append(dict(office))
        with self.assertRaises(ValueError):
            encounter_budget(cat, **self.example)
        rows.pop()
        office["alternate_15"]["hp_reference"] += 1
        with self.assertRaises(ValueError):
            encounter_budget(cat, **self.example)
        del office["alternate_15"]
        with self.assertRaises(ValueError):
            encounter_budget(cat, **self.example)
