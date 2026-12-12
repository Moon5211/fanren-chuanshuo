import itertools
import unittest
from tools.joint_budget import Ledger, schedule, queue_view
from tools.study_budget import study, fund_limit
from tools.planner import plan_actions


def job(name,amount,seconds=5,**kw):
    return dict(name=name,cost={"铁":amount},seconds=seconds,**kw)


class JointBudget(unittest.TestCase):
    def test_full_store_overflow_and_reuse(self):
        l=Ledger({"铁":7},{"铁":10},{"包":{"铁":4},"待领":{"铁":3}})
        self.assertFalse(l.pay({"铁":12}))
        self.assertEqual(l.quote({"铁":12})["gap_at_full"],{"铁":2})
        self.assertEqual(l.cash["铁"],7)
        l.overflow=True
        self.assertTrue(l.pay({"铁":12}))
        self.assertFalse(l.pay({"铁":3}))
        self.assertEqual(l.external["待领"]["铁"],2)

    def test_produce_until_actual_tick_and_pay_once(self):
        l=Ledger({"铁":1})
        r=schedule(l,[job("A",2,7,gain={"攻击":20}),job("B",2,0,after=["A"])],
                   rates={"铁":1},checkpoints=[0,10,16,17,29,30])
        self.assertEqual([x["start"] for x in r["orders"]],[10,30])
        self.assertEqual([x["gain"].get("攻击",0) for x in r["checkpoints"]],[0,0,0,20,20,20])
        self.assertEqual(l.cash["铁"],1)

    def test_events_locked_jobs_missing_duration_and_conservation(self):
        r=schedule(Ledger({"铁":4},{"铁":5}),
                   [job("已付款",7,4,paid=True),job("并行",3,0,lane="读书"),
                    job("待核",1,None),job("已完成",3)],done=["已完成"],checkpoints=[0,3,5],
                   events=[dict(id="x",at=2,cost={"灵石":8},income={"铁":1}),
                           dict(id="y",at=3,income={"铁":8})])
        self.assertEqual(len(r["orders"]),2)
        self.assertEqual([e["applied"] for e in r["events"]],[False,True])
        end=r["checkpoints"][-1]
        self.assertEqual(end["spent"]["铁"],3)
        self.assertEqual(end["discarded"],{"铁":4})
        self.assertEqual(end["cash"]["铁"],5)
        self.assertIn("待核",end["blocked"])

    def test_unknown_queued_vs_completed(self):
        rows=queue_view(["甲",dict(name="乙",level=2,group="阵"),dict(name="丙",status="cancelled")],
                        {"阵":2},["甲"])
        self.assertEqual([r["status"] for r in rows],["completed","completed","cancelled"])

    def test_reserve_and_starvation(self):
        r=plan_actions({"inventory":{"铁":2,"食物":3},"keep":{"铁":1},
          "joint_budget":{"projects":[job("A",5)],"rates":{"食物":-2,"铁":2},"checkpoints":[99]}})
        self.assertEqual(r["joint_budget"]["checkpoints"][0]["cash"],{"铁":3,"食物":1})
        self.assertEqual(r["joint_budget"]["orders"],[])

    def test_invalid_duplicate_or_negative(self):
        with self.assertRaises(ValueError):
            schedule(Ledger({}),[job("A",None)])
        with self.assertRaises(ValueError):
            schedule(Ledger({}),[],events=[dict(id="a",at=0,cost={"x":None},income={"铁":10})])
        result=plan_actions({"inventory":{"铁":10},"keep":{"铁":3},"joint_budget":{
            "projects":[job("A",10)],"capacities":{"铁":10},"rates":{"铁":1}}})
        self.assertFalse(result["joint_budget"]["orders"])
        with self.assertRaises(ValueError):
            schedule(Ledger({}),[job("A",0),job("A",1)])
        with self.assertRaises(ValueError):
            schedule(Ledger({}),[],events=[dict(id="a",at=9)]*2)
        with self.assertRaises(ValueError):
            Ledger({}).pay({"铁":-1})

    def test_interleaved_trade_and_shared_lanes(self):
        r=schedule(Ledger({"草":10}),[
            dict(name="兑换",seconds=0,cost={"草":10},output={"根":2}),
            dict(name="丹",seconds=60,cost={"根":2},lane="炉"),
            dict(name="酒",seconds=60,cost={"草":1},lane="酒坊")])
        self.assertEqual(r["checkpoints"][-1]["finished"],["丹","兑换"])


class Study(unittest.TestCase):
    def calc(self,**args):
        rows=[dict(track="forging",name=name,xp_per_read=xp,reads=4,price_stones=price)
              for name,xp,price in (("甲",2,2),("乙",4,5),("丙",5,7))]
        base=dict(start="a",target="b",progress=0,budget=20,seconds_per_read=20,accessible=["甲","乙","丙"])
        return study(rows,[dict(cost=22,estimated=False,**{"from":"a","to":"b"})],**{**base,**args})

    def test_funds_cap(self):
        self.assertEqual(fund_limit(9,6,1,12,2),{"cash":7,"with_items":12,"with_claims":12})

    def test_small_bruteforce(self):
        for n in range(22):
            for budget in (0,3,8,20):
                r=self.calc(progress=n,budget=budget)
                possible=[(2*(a>0)+5*(b>0)+7*(c>0),20*(a+b+c)) for a,b,c in itertools.product(range(5),repeat=3)
                          if 2*a+4*b+5*c>=22-n and 2*(a>0)+5*(b>0)+7*(c>0)<=budget]
                if possible:
                    for label,output in (("cheapest",min(possible)),("fastest",min(possible,key=lambda x:x[::-1]))):
                        self.assertEqual((r[label]["stones"],r[label]["seconds"]),output)
                else:
                    self.assertIsNone(r["fastest"])
                    self.assertGreater(r["best_if_short"]["short"],0)

    def test_active_and_pending_once(self):
        r=self.calc(budget=0,finished=["甲","乙"],owned={"丙":2},
                    active={"name":"丙","remaining_seconds":8},insight_xp=12)
        self.assertEqual((r["fastest"]["seconds"],r["fastest"]["xp"]),(28,22))
        self.assertEqual(self.calc(insight_xp=22)["cheapest"]["seconds"],0)
        self.assertRaises(ValueError,self.calc,active={"name":"甲","remaining_seconds":1})

    def test_while_reading(self):
        r=self.calc(owned={"乙":1},practice={"attempts":3,"xp":4,"seconds":20},budget=0)
        self.assertEqual((r["fastest"]["seconds"],r["fastest"]["practice"]),(60,3))
