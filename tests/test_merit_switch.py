"""功德切换的结算口径、来源隔离与边界。只用合成角色输入。"""
import json
import unittest

from tools.merit_switch import merit_switch
from tools.planner import Catalog


class MeritSwitchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()
        cls.panel = dict(attack=150000, defense=190000, hp=150000, actions=[40,50],
                         enemy_hits=45, defense_talismans=["五品坤地符"])

    def calc(self, **fields):
        return merit_switch(self.cat, **{**dict(current_task_id=2089, task_ids=[2156,2164]), **fields})

    def test_timer_is_not_period_and_completion_is_unknown(self):
        r = self.calc(target_merit=1000)
        policy = r["policy"]
        self.assertEqual(policy["source_post"], "https://www.taptap.cn/moment/693485218966798504")
        self.assertEqual(policy["example_task_id"],2156)
        self.assertEqual({x["ordinal"] for x in policy["proof"] if x["task_id"]==2156}, {2,25})
        self.assertIn("同时仅执行一项", policy["scope"])
        self.assertIn("计时", policy["limitation"])
        self.assertIsNone(r["time_basis"])
        self.assertIsNone(r["remaining_merit"])
        self.assertEqual([row["delta_per_settlement"] for row in r["candidates"]], [2,3])
        for row in [r["current"], *r["candidates"]]:
            for k in ("settlements","period_seconds","window_merit","delta_window_merit",
                      "settlements_to_target","seconds_to_target","completed","meets_level","encounter"):
                self.assertIsNone(row[k], k)

    def test_equal_horizon_can_reverse_order(self):
        r = self.calc(settlements={"2089":15,2156:11,"2164":8}, window_seconds=7200)
        self.assertEqual(r["time_basis"], "observed")
        self.assertEqual(r["current"]["window_merit"], 60)
        low, high = r["candidates"]
        self.assertEqual((low["window_merit"],high["window_merit"]), (66,56))
        self.assertEqual([x["delta_window_merit"] for x in (low,high)],[6,-4])
        self.assertEqual(low["settlements_to_beat_current"],11)  # 10 is a tie
        self.assertEqual(high["settlements_to_beat_current"],9)
        self.assertIsNone(low["period_seconds"])

    def test_zero_observations_and_partial_windows(self):
        r = self.calc(settlements={2089:0,2156:0})
        self.assertEqual(r["candidates"][0]["delta_window_merit"],0)
        self.assertEqual(r["candidates"][0]["settlements_to_beat_current"],1)
        self.assertIsNone(r["candidates"][1]["delta_window_merit"])
        r = self.calc(settlements={2156:10})
        self.assertEqual(r["candidates"][0]["window_merit"],60)
        self.assertIsNone(r["candidates"][0]["delta_window_merit"])
        self.assertIsNone(r["candidates"][0]["settlements_to_beat_current"])

    def test_periods_count_only_full_cycles_and_round_targets_up(self):
        r = self.calc(period_seconds={"2089":60,2156:90,2164:150}, window_seconds=299,
                      target_merit=1000, balance=0)
        rows = [r["current"],*r["candidates"]]
        self.assertEqual(r["remaining_merit"],1000)
        self.assertEqual([x["settlements"] for x in rows],[4,3,1])
        self.assertEqual([x["delta_window_merit"] for x in rows],[0,2,-9])
        self.assertEqual([x["settlements_to_target"] for x in rows],[250,167,143])
        self.assertEqual([x["seconds_to_target"] for x in rows],[15000,15030,21450])
        r = self.calc(balance=2001,target_merit=2000)
        self.assertEqual(r["remaining_merit"],0)
        self.assertEqual(r["candidates"][1]["settlements_to_target"],0)
        self.assertIsNone(r["candidates"][1]["seconds_to_target"])

    def test_levels_and_completion_are_independent(self):
        r = self.calc(current_task_id=2004, task_ids=[2001,2156,2089], level_id=70,
                      completed_task_ids=[2004,2089])
        self.assertIs(r["current"]["meets_level"],True)
        self.assertEqual(r["current"]["opponents"],[])
        a, b, c = r["candidates"]
        self.assertEqual((a["level_name"],a["meets_level"],a["needs_first_clear"]),("洞虚1阶",False,True))
        self.assertIsNone(b["meets_level"])
        self.assertIs(b["completed"],False)
        self.assertIs(c["completed"],True)
        self.assertEqual(len(c["opponents"]),4)
        self.assertEqual(c["opponents"][-1],{"npc_id":1160,"name":"梵度天北域妖王"})

    def test_battle_overrides_are_local_to_task_and_npc(self):
        r = self.calc(battle=self.panel, battle_by_task={"2156":dict(
            npc_id=3570,enemy_hp=9000000,enemy_defense=1,enemy_attack=150001,
            player_damage=120000,pet_damage=5000,skill_bonus=[100,500])})
        self.assertIsNone(r["current"]["encounter"])  # multiple templates
        a,b = [x["encounter"] for x in r["candidates"]]
        self.assertEqual(a["target"]["npc_id"],3570)
        self.assertEqual(a["enemy"]["hp"],[9000000,9000000])
        self.assertEqual(a["outgoing"]["per_action"],[125100,125500])
        self.assertEqual(a["outgoing"]["output_gap"],[2725000,3996000])
        self.assertEqual(b["target"]["npc_id"],3578)
        self.assertEqual(b["enemy"],dict(hp=[8300000,8300000],attack=[208000,208000],defense=None))
        self.assertEqual(b["outgoing"]["per_action"],[1,150005])
        self.assertEqual(b["survival"][0]["incoming_per_hit"],[17995,18005])
        self.assertEqual(b["survival"][1]["incoming_per_hit"],[1,5])
        self.assertIsNone(b["win_probability"])

    def test_same_merit_has_different_opponents_and_evidence(self):
        r = self.calc(current_task_id=2223, task_ids=[2224,2225], battle=self.panel, level_id=140)
        base = r["current"]["encounter"]
        self.assertEqual(base["reference"]["source_image"],5)
        self.assertEqual(base["target"]["npc_id"],6049)
        for item,npc_id in zip(r["candidates"], [6050,6051]):
            self.assertEqual(item["delta_per_settlement"],0)
            self.assertEqual(item["encounter"]["target"]["npc_id"],npc_id)
            self.assertIsNone(item["encounter"]["reference"])
            self.assertIsNone(item["encounter"]["outgoing"]["output_gap"])

    def test_disallow_sharing_measured_damage_or_target_overrides(self):
        for k in ("npc_id","task_id","map_id","enemy_hp","enemy_defense","enemy_attack",
                  "player_damage","pet_damage","skill_bonus"):
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.calc(battle={**self.panel,k:1})
        for row in ({2156:{"npc_id":3578}}, {2156:{"npc_id":3570,"hp":5}},
                    {2156:{"enemy_hp":1}}, {2089:{"npc_id":1160}}, {2223:{"npc_id":6049}}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.calc(battle=self.panel,battle_by_task=row)

    def test_invalid_inputs_never_relabel_or_guess_settlements(self):
        for fields in (dict(current_task_id=7),dict(task_ids=[]),dict(task_ids=[2089]),
                       dict(task_ids=[2164,2164]),dict(task_ids=[True]),dict(task_ids=[7]),
                       dict(completed_task_ids=[3570]),dict(level_id=142),dict(balance=False),
                       dict(balance=-1),dict(target_merit=0),dict(window_seconds=60),
                       dict(settlements=20),dict(settlements={2089:False}),
                       dict(settlements={"2089":5,2089:5}), dict(settlements={3570:2}),
                       dict(settlements={2156:-1}),dict(period_seconds={2089:60}),
                       dict(period_seconds={2156:0},window_seconds=90),
                       dict(period_seconds={2156:30},window_seconds=90,settlements={2089:1}),
                       dict(battle_by_task={2156:{"npc_id":3570}})):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.calc(**fields)

    def test_full_catalog_strict_task_identity_and_no_spending(self):
        data = self.cat.get("merit_routes")
        before = json.dumps(data)
        remaining = [t["task_id"] for t in data if t["task_id"] != 2089]
        r = self.calc(task_ids=remaining, balance=99, target_merit=1000)
        rows = [r["current"],*r["candidates"]]
        self.assertEqual(len(rows),207)
        self.assertEqual(sum(len(t["opponents"]) for t in rows),338)
        for row in rows:
            count = row["settlements_to_target"]
            self.assertLess((count-1)*row["merit"],901)
            self.assertGreaterEqual(count*row["merit"],901)
        self.assertEqual(before,json.dumps(data))
        json.dumps(r,allow_nan=False)

    def test_bad_joins_cannot_supply_a_different_task(self):
        cat = Catalog()
        opponents = cat.get("merit_opponents")
        npc = next(x for x in opponents if x["task_id"] == 2156)
        npc["task"] = "开辟小世界"
        with self.assertRaisesRegex(ValueError, "与任务不符"):
            merit_switch(cat, current_task_id=2089, task_ids=[2156])
        opponents.remove(npc)
        with self.assertRaisesRegex(ValueError, "缺失"):
            merit_switch(cat, current_task_id=2089, task_ids=[2156])
        routes = cat.get("merit_routes")
        routes.append(dict(routes[0]))
        with self.assertRaisesRegex(ValueError, "编号不唯一"):
            merit_switch(cat, current_task_id=2089, task_ids=[2156])
