"""公开样本、上限假设、整数端点三者不得相互代替。"""
import unittest

from tools.planner import Catalog, plan_actions


class AptitudeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog()
        cls.rows = cls.catalog.get("pet_aptitude")

    def project(self, **changes):
        args = dict(stars=3,current=1,target=2)
        args.update(changes)
        return plan_actions({"aptitude":args}, self.catalog)["aptitude"]

    def test_two_images_and_one_paragraph(self):
        self.assertEqual([r["id"] for r in self.rows if "cap_example" in r], [2,5])
        self.assertEqual([r["id"] for r in self.rows if "attack_example" in r], [3])
        self.assertEqual(self.rows[2]["attack_example"]["per_level"], [250,500])
        self.assertEqual(self.rows[1]["cap_example"]["observed_caps"],
                         {"attack":6700,"defense":1700,"crit":1700,"hp":4100})
        self.assertEqual(self.rows[4]["cap_example"]["observed_caps"], {"crit":4700})
        self.assertEqual(self.rows[4]["cap_example"]["intercept_hypothesis"], 4700-6*700)
        self.assertEqual(sum(r["evidence_kind"] == "仅按同星同档外推" for r in self.rows), 6)
        for r in self.rows:
            self.assertIsNone(r["distribution"])
            self.assertIsNone(r["endpoint_inclusion"])

    def test_no_reader_claim(self):
        item = self.catalog.named("client_tables")["tablepetqualty"]
        self.assertEqual(item["readers"], {})
        self.assertEqual(item["audit_basis"],"仅跨表或原图对照")
        evidence = item["review"]["client_observation"]
        self.assertEqual(sum(evidence["method_counts"].values()),89)
        self.assertEqual(len(evidence["display_read_il"]),4)

    def test_independent_interval_enumeration(self):
        for q,(lo,hi) in enumerate([(100,300),(175,400),(250,500),(325,600),(400,700),
                                    (475,800),(550,900),(625,1000),(700,1100)],1):
            res = self.project(stars=q,current=3,target=10)
            self.assertIsNone(res["expected"])
            for interval,item in res["scenarios"].items():
                self.assertIsNone(item["compatible"])
                for stat,m in (("attack",1),("defense",1),("crit",1),("hp",3)):
                    values = range(m*lo+(interval[0]=="("), m*hi+(interval[1]=="]"))
                    self.assertEqual(item["total_delta"][stat], [min(values)*7,max(values)*7])

    def test_cap_changes_do_not_identify_random_endpoint(self):
        r = self.project(current=2,target=4,caps={"crit":1000},cap_increases={"hp":3000})
        self.assertEqual(r["matching_cap_rows"],[3])
        self.assertEqual(r["projected_caps"],{"crit":2000})
        self.assertTrue(all(v["compatible"] is None for v in r["scenarios"].values()))
        self.assertEqual(self.project(cap_increases={"hp":1000})["matching_cap_rows"],[])
        self.assertEqual(self.project(cap_increases={"hp":1200})["matching_cap_rows"],[2])

    def test_exclude_endpoints_only_on_observed_gains(self):
        for delta,allowed in [(249,[]),(250,["[]","[)"]),(375,["[]","[)","(]","()"]),(500,["[]","(]"])]:
            r=self.project(observed={"attack":delta})
            self.assertEqual([k for k,v in r["scenarios"].items() if v["compatible"]],allowed)

    def test_upper_cap_conflicts_are_distinct_from_roll_compatibility(self):
        for changes, matching in [({"attack":400}, [2]), ({"attack":500,"hp":1200}, [])]:
            result = self.project(observed={"attack":375}, caps={"attack":500}, cap_increases=changes)
            self.assertEqual(result["matching_cap_rows"], matching)
            self.assertIs(result["cap_conflict"], True)
            self.assertIsNone(result["projected_caps"])
            for item in result["scenarios"].values():
                self.assertIs(item["compatible"], True)
                self.assertIs(item["joint_compatible"], False)

    def test_joint_check_does_not_treat_missing_measurements_as_evidence(self):
        for partial in ({}, {"caps":{"attack":500}}, {"observed":{"attack":375}},
                        {"cap_increases":{"attack":500}}):
            result = self.project(**partial)
            self.assertIs(result["cap_conflict"], False if "cap_increases" in partial else None)
            self.assertTrue(all(v["joint_compatible"] is None for v in result["scenarios"].values()))
        for conflict in ({"observed":{"attack":501}}, {"cap_increases":{"attack":501}}):
            self.assertTrue(all(v["joint_compatible"] is False
                                for v in self.project(**conflict)["scenarios"].values()))
        result = self.project(current=2, target=4, observed={"attack":1000}, cap_increases={"hp":3000})
        self.assertIs(result["cap_conflict"], False)
        self.assertEqual({k:v["joint_compatible"] for k,v in result["scenarios"].items()},
                         {"[]":True, "[)":False, "(]":True, "()":False})

    def test_potential_gate_is_independent_of_aptitude(self):
        self.assertIsNone(self.project()["potential_check"])
        for potential, target, minimum, pills in ((1,20,1,0),(1,21,2,1),(2,41,4,5),
                                                  (1,100,9,72),(9,20,1,0)):
            args = dict(current=19, target=target, potential=potential)
            result = self.project(stars=5, **args)
            gate = result["potential_check"]
            self.assertEqual(gate["level_cap"], 10*(potential+1))
            self.assertIs(gate["within_current_cap"], potential >= minimum)
            self.assertEqual(gate["minimum_potential"], minimum)
            self.assertEqual(gate["target_potential"], max(potential,minimum))
            self.assertEqual(gate["pills_needed"], pills)
            self.assertEqual(gate["pills_needed"], plan_actions({"pet":args}, self.catalog)["pet"]["pills_needed"])
            self.assertIsNone(result["scenarios"]["[]"]["joint_compatible"])

    def test_invalid(self):
        for change in (dict(stars=True),dict(stars=10),dict(target=1),dict(current=0),
                       dict(observed={}),dict(caps={"life":1}),dict(observed={"defense":-1}),
                       dict(potential=True),dict(potential=0),dict(potential=10),
                       dict(potential=1,current=21,target=22),dict(rows=[]),dict(potential_rows=[]),
                       dict(cap_increases={"crit":False})):
            with self.assertRaises(ValueError):
                self.project(**change)
