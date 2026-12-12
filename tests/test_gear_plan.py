"""用独立穷举复核短列表，所有输入仅使用公开 JSON。"""
from collections import Counter
from copy import deepcopy
from itertools import product
import unittest

from tools.gear_plan import optimize_gear
from tools.planner import Catalog


def stock(mortal=0, immortal=0, divine=0):
    return {**dict.fromkeys(("金岭砂", "陨母", "蓝晶石"), mortal),
            **dict.fromkeys(("墨烛铁", "不周石", "星蓝石"), immortal),
            **dict.fromkeys(("落青岩", "天玄钢", "紫龙晶"), divine)}


def brute_force(items, equipped, level, bank, field):
    """独立枚举物品终点笛卡尔积，逐件累加直接步骤费用。"""
    choices = []
    for start in equipped:
        row = items[start]
        total = Counter()
        options = [(0, Counter())]
        while "next_item_id" in row:
            row = items[row["next_item_id"]]
            if row["level_id"] > level:
                break
            total.update(row["step"]["cost"])
            options.append((row[field]-items[start][field], total.copy()))
        choices.append(options)
    best = 0
    for selection in product(*choices):
        used = Counter()
        for _, expense in selection:
            used.update(expense)
        if all(n <= bank.get(k, 0) for k, n in used.items()):
            best = max(best, sum(delta for delta, _ in selection))
    return best


class GearPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog()
        cls.gear = {r["item_id"]:r for r in cls.catalog.get("gear_refinement")}

    def fixture(self, *ids):
        return {"gear_refinement": [deepcopy(self.gear[k]) for k in ids]}

    def test_exact_cartesian_comparison_both_modes(self):
        cases = [
            ([4001, 4013, 6150, 7157], 141, stock(450, 6498)),
            ([7429, 7201, 6001], 111, stock(0, 5397)),
            ([7438, 7224, 4005], 171, stock(300, 11498, 13498)),
            ([7439, 7224, 6151], 166, stock(0, 9998, 11000)),
        ]
        for equipped, level, bank in cases:
            for mode, field in (("flat", "flat_config"), ("description", "flat_description")):
                with self.subTest(equipped=equipped, mode=mode):
                    before = bank.copy()
                    result = optimize_gear(self.catalog, equipped, level, bank, mode=mode)
                    self.assertTrue(result["exact"])
                    self.assertEqual(result["gain"], brute_force(self.gear, equipped, level, bank, field))
                    self.assertEqual(bank, before)
                    self.assertEqual(result["gain"], sum(p["gain"] for p in result["plan"]))
                    for name, n in bank.items():
                        self.assertEqual(result["remaining"][name], n-result["cost"].get(name,0))
                        self.assertGreaterEqual(result["remaining"][name], 0)

    def test_consecutive_steps_outperform_one_each(self):
        result = optimize_gear(self.catalog, [6150,7157], 131, stock(0,6498))
        plan, = result["plan"]
        self.assertEqual(plan["steps"], [7158,7159])
        self.assertEqual(len(plan["requirements"]), 2)
        self.assertEqual(result["gain"], 13934)
        self.assertEqual(sum(s["gain"] for s in result["next_steps"]), 13557)
        self.assertEqual(result["cost"], {"墨烛铁":6498, "不周石":6498, "星蓝石":6498})

    def test_conflicting_endpoint_can_change_winner(self):
        bank = stock(0,999)
        config = optimize_gear(self.catalog, [7429,7201], 81, bank)
        description = optimize_gear(self.catalog, [7429,7201], 81, bank, mode="description")
        self.assertEqual((config["plan"][0]["target_item_id"],config["gain"]), (7202,3656))
        self.assertEqual((description["plan"][0]["target_item_id"],description["gain"]), (7430,3698))
        self.assertEqual((description["flat_gain_config"],description["flat_gain_description"]), (3577,3698))
        self.assertEqual(config["next_steps"][0]["flat_gain_description"], 3698)
        self.assertTrue(any("分歧" in warning for warning in description["unconfirmed"]))

    def test_asymmetric_material_vectors(self):
        rows = self.fixture(4001,4002,4003,4004,4007,4008,4009,4010,4013,4014,4015,4016)
        gear = {r["item_id"]:r for r in rows["gear_refinement"]}
        for item, (a,b) in zip((4002,4003,4008,4009,4014,4015), ((1,4),(1,1),(3,1),(2,2),(1,2),(4,2))):
            gear[item]["step"]["cost"] = {"金岭砂":a, "陨母":b}
        for count1, count2 in product(range(3,9),repeat=2):
            bank = {"金岭砂":count1, "陨母":count2}
            equipped = [4001,4007,4013]
            result = optimize_gear(rows,equipped,31,bank)
            self.assertEqual(result["gain"],brute_force(gear,equipped,31,bank,"flat_config"))

    def test_capped_and_level_scenarios(self):
        r = optimize_gear(self.catalog, [4006,6300,6150], 121, stock(10000,10000))
        self.assertEqual([s["status"] for s in r["next_steps"]], ["capped","capped","level_blocked"])
        self.assertEqual([s["cap"] for s in r["next_steps"]], [6,18,27])
        self.assertEqual(r["next_steps"][2]["required_level_id"],131)
        self.assertEqual(r["next_steps"][2]["gain"],6958)
        self.assertEqual(r["plan"], [])
        self.assertEqual(r["cost"], {})
        r = optimize_gear(self.catalog, [6150],131,stock(0,100000))
        self.assertEqual(r["plan"][0]["steps"],[6151])
        self.assertEqual(r["next_steps"][0]["stop_reason"],"level_blocked")

    def test_inventory_omissions_and_distinct_material_limits(self):
        budget = {"墨烛铁":9999, "星蓝石":9999}
        r = optimize_gear(self.catalog, [6150],151,budget)
        next_step, = r["next_steps"]
        self.assertEqual(next_step["status"],"missing_materials")
        self.assertEqual(next_step["missing"],{"不周石":3499})
        self.assertEqual(next_step["unreported"],["不周石"])
        self.assertEqual(r["remaining"],budget)
        budget["不周石"] = 3499
        r = optimize_gear(self.catalog,[6150],151,budget)
        self.assertEqual(r["remaining"],{"墨烛铁":6500,"星蓝石":6500,"不周石":0})
        r = optimize_gear(self.catalog,[6150],151,None)
        self.assertTrue(r["unconfirmed"])
        self.assertEqual(r["plan"], [])

    def test_cross_grade_mat_changes_without_skipping(self):
        r = optimize_gear(self.catalog,[7439],160,stock(0,5999,6499))
        self.assertEqual(r["plan"][0]["steps"],[7440,15343])
        self.assertEqual((r["cost"]["不周石"],r["cost"]["天玄钢"]), (5999,6499))
        self.assertEqual(optimize_gear(self.catalog,[7439],160,stock(0,0,6499))["plan"],[])

    def test_wear_constraints_and_crafting_info(self):
        data = self.fixture(4001,4002)
        _, target = data["gear_refinement"]
        step = target["step"]
        for k in ("wear_level_id","wear_realm","mixer_name","furnace_name","furnace_item_id"):
            step.pop(k,None)
        result = optimize_gear(data,[4001],21,stock(100))
        self.assertEqual(result["next_steps"][0]["requirements"]["wear_level_id"],21)
        self.assertIsNone(result["plan"][0]["requirements"][0]["mixer_name"])
        step.update(wear_level_id=21,wear_realm="金丹1阶",mixer_name="一品炼器师",
                    furnace_name="二品炼器炉",furnace_item_id=85)
        result = optimize_gear(data,[4001],21,stock(100))
        req, = result["plan"][0]["requirements"]
        self.assertEqual(req,result["next_steps"][0]["requirements"])
        self.assertEqual((req["wear_realm"],req["mixer_name"],req["furnace_item_id"]),("金丹1阶","一品炼器师",85))
        self.assertIn("佩用",result["scope"])

    def test_unknown_link_and_corrupt_or_missing_cost(self):
        rows = self.fixture(4001,4002)
        current, target = rows["gear_refinement"]
        current.pop("next_item_id")
        self.assertEqual(optimize_gear(rows,[4001],61,stock(999))["next_steps"][0]["status"], "no_next")
        current["next_item_id"] = 4002
        for key, value in (("cost",{}),("cap",1),("previous_item_id",4007)):
            with self.subTest(key=key):
                saved = target["step"][key]
                target["step"][key] = value
                result = optimize_gear(rows,[4001],61,stock(999))
                self.assertEqual(result["next_steps"][0]["status"],"unverified")
                self.assertFalse(result["paths_verified"])
                self.assertEqual(result["plan"],[])
                target["step"][key] = saved

    def test_trigger_rate_does_not_change_fixed_gain_or_ties(self):
        rows = self.fixture(4001,4002,4007,4008)
        first, a, second, b = rows["gear_refinement"]
        b["flat_config"] = second["flat_config"]+a["flat_config"]-first["flat_config"]
        first["chance_pct"] = 1
        second["chance_pct"] = 99
        for order in ([4001,4007], [4007,4001]):
            r = optimize_gear(rows,order,21,stock(100))
            self.assertEqual(r["plan"][0]["start_item_id"], order[0])
            self.assertEqual(r["gain"],444)

    def test_invalid_identifiers_and_amounts(self):
        for ids in ([], [4001,4001], [1012], [4001.0], [True], [9999999], "6150"):
            with self.assertRaises(ValueError):
                optimize_gear(self.catalog, ids, 201, {})
        for level in (0, True, 21.0, None):
            with self.assertRaises(ValueError):
                optimize_gear(self.catalog,[4001],level,{})
        for value in (-1, 10.5, False, "10"):
            with self.assertRaises(ValueError):
                optimize_gear(self.catalog,[4001],21,{"陨母":value})
        with self.assertRaises(ValueError):
            optimize_gear(self.catalog,[4001],21,{},mode="chance")


if __name__ == "__main__":
    unittest.main()
