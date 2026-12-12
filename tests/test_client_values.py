"""Published values must be usable without the APK or an account snapshot."""
from pathlib import Path
import unittest

from tools.client_values import blood_upgrade
from tools.discovery import lookup
from tools.planner import Catalog, evaluate, exploration_budget

ROOT=Path(__file__).resolve().parents[1]


class ClientValueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat=Catalog()
        cls.costs=cls.cat.named("exploration_costs")

    def projection(self,**kwargs):
        config = dict(goal="攻击", daily_rounds=336, horizons=[1], maps=["天一"])
        config.update(kwargs)
        return evaluate(config,self.cat)

    def test_cost_groups(self):
        self.assertEqual(len(self.costs),77)
        costs = {k:v["stones_per_round"] for v in self.costs.values() for k in v["map_ids"]}
        self.assertEqual(len(costs),308)
        self.assertEqual({costs[g["map_id"]] for g in self.cat.get("region_guards")},{500})
        self.assertEqual(self.costs["地肺山"]["stones_per_round"],50)
        self.assertEqual(self.costs["梵度天"]["map_ids"],[1041,1042,1043,1044])
        self.assertEqual(exploration_budget(self.costs["剧毒魔界"],1,1000)["exploration_seconds_daily"],100)
        with self.assertRaises(ValueError):
            exploration_budget(self.costs["梵度天"],1,0)

    def test_daily_totals_and_missing_values(self):
        output = self.projection(maps=["天一","始皇天","枉死地狱","玄胎天"])
        areas = output["map_projections"]
        for name, gross, rounds in [("梵度天",112154,131),("始皇天",275009,300)]:
            row=areas[name]
            self.assertEqual(row["stone_expense_per_day"],168000)
            self.assertAlmostEqual(row["stone_net_per_day"],gross/rounds*336-168000)
            self.assertAlmostEqual(row["supply"]["灵石"],row["stone_net_per_day"])
            self.assertIsNone(row["exploration_seconds_daily"])
        self.assertNotIn("血精草",areas["始皇天"]["supply"])
        self.assertAlmostEqual(areas["梵度天"]["supply"]["血精草"],264/131*336)
        self.assertIsNone(areas["玄胎天"]["stone_net_per_day"])
        self.assertNotIn("枉死地狱",areas)
        self.assertEqual(output["exploration_budgets"]["枉死地狱"]["stone_expense_per_day"],168000)

    def test_custom_stone_basis_and_fee(self):
        sample = dict(source="mock",map="天一",rounds=10,totals={"灵石":9000})
        def run(*samples,**kwargs):
            return self.projection(only_input_batches=True,additional_batches=samples,
                                   daily_income={"灵石":42},**kwargs)["map_projections"]["梵度天"]
        self.assertEqual(run(sample)["supply"]["灵石"],42)
        net=dict(sample,stone_basis="net")
        self.assertEqual(run(net,cost_per_round={"天一":100})["supply"]["灵石"],900*336+42)
        gross=dict(sample,stone_basis="gross",source="mock2")
        self.assertEqual(run(gross,cost_per_round={"天一":150})["supply"]["灵石"],750*336+42)
        self.assertIsNone(run(net,gross)["stone_net_per_day"])
        self.assertEqual(run(net,gross)["supply"]["灵石"],42)

    def test_npc_scope(self):
        def first(query):
            return lookup(ROOT,query)["matches"][0]["rows"][0]["value"]
        self.assertEqual(first("始皇天南")["prerequisite_name"],"始皇天西域")
        self.assertEqual(first("火山地狱东")["prerequisite_name"],"枉死地狱北域")
        self.assertEqual(first("极风天东")["prerequisite_name"],"始皇天北域")
        monster = first("始皇天南域魔物")
        self.assertEqual((monster["id"],monster["level"]),(951,79))
        self.assertNotIn("attack_reference",monster)
        task=first("荣华天域外天魔")
        self.assertEqual((task["npc_id"],task["merit"]),(3578,7))
        self.assertIn("client_numeric_evidence",lookup(ROOT,"战斗")["domain"])

    def test_pet_growth(self):
        records=self.cat.named("pet_blood_growth")
        self.assertEqual(len(records),120)
        self.assertEqual(len({g["essence_item_id"] for r in records.values() for g in r["grades"].values()}),480)
        monkey = records["三眼猴血脉"]
        self.assertEqual(blood_upgrade(monkey,5,1,4),{"attack":120,"defense":174,"progress":58})
        self.assertEqual(blood_upgrade(monkey,2,3,4),{"attack":23,"defense":34,"progress":25})
        self.assertEqual(blood_upgrade(monkey,3,10,10)["progress"],0)
        for args in [(1,1,2),(3,2,1),(5,0,3),(5,1,11)]:
            with self.assertRaises(ValueError):
                blood_upgrade(monkey,*args)
