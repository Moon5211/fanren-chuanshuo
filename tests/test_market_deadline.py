"""Independent per-day transaction enumeration and exact rational sample checks."""
from collections import Counter
from fractions import Fraction
import random
import unittest

from tools.planner import Catalog, evaluate, herb_exchanges, market_window, plan_actions


class MarketDeadline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=Catalog()

    def attack(self, sect, cash, **extra):
        config=dict(goal="攻击",maps=["天一"],daily_rounds=336,horizons=[1],sect_exchange=sect,
                    contribution_budget=cash,pills={f"{i}品洗髓丹":{"used":0} for i in "四五六"})
        return evaluate({**config,**extra},self.c)["market_pill_resources"]["maps"]["梵度天"]

    def test_first_round_and_deadline_are_different_questions(self):
        def affordable(n,lots):
            # Two sources for ginseng and fruit, only one for blood and knotweed.
            blood=Fraction(n*264,131)
            fruit=Fraction(n*16,231)
            return (blood+10*(fruit//10+lots)>=22500 and
                    n*1493>=22500*231 and n*400>=22500*131)

        for sect,herb,code in (("仙宗","朱雀果",29),("神宗","星璇草",54)):
            paid=self.attack(sect,500)
            deadline=paid["deadline"]
            self.assertEqual((deadline["days"],deadline["minimum_contribution"]),(32,500))
            self.assertEqual(deadline["exchange_lots"]["血精草"],84)
            self.assertEqual(deadline["purchase_lots"],{herb:10})
            self.assertEqual(deadline["purchase_ids"],{herb:code})
            self.assertEqual(deadline["upstream_exchange_ids"],{"朱雀果":62} if sect=="神宗" else {})
            t=paid["by_round"]
            for entry,lots,n in ((t["earliest"],10,10748),(t["zero_contribution"],0,10798),
                                 (self.attack(sect,450)["by_round"]["earliest"],9,10753)):
                self.assertEqual(entry["rounds"],n)
                self.assertTrue(affordable(n,lots))
                self.assertFalse(affordable(n-1,lots))
            q=t["full_day_earlier"]
            self.assertEqual((q["rounds"],q["minimum_contribution"]),(10462,3500))
            self.assertTrue(affordable(10462,70))
            self.assertFalse(affordable(10462,69))

    def test_seed_comparison_shares_holdbacks_and_market_quota(self):
        for sect,paid in (("神宗","星璇草"),("仙宗","朱雀果")):
            cfg=dict(seed=dict(sect=sect,quantity=30,target="血精草",budget=300,upstream_need=10),
                     inventory={"血精草":30,"星璇草":25},keep={"血精草":30,"星璇草":5})
            def quote(**extra):
                return plan_actions(dict(cfg,seed={**cfg["seed"],**extra}),self.c)["seed"]["immediate_chain"]
            self.assertEqual(quote()["purchase_lots"],{paid:2})
            self.assertEqual(quote()["minimum_contribution"],100)
            self.assertIsNone(quote(limits={"血精草":2})["minimum_contribution"])
            self.assertIsNone(quote(chain_purchase_lots={paid:1})["minimum_contribution"])
            self.assertEqual(quote(chain_exchange_lots={"朱雀果":1})["minimum_contribution"],
                             150 if sect=="仙宗" else None)
            if sect=="仙宗":
                self.assertIsNone(quote(limits={"朱雀果":1})["minimum_contribution"])
            self.assertFalse(quote(budget=99)["within_budget"])
            self.assertEqual(quote(quantity=0)["minimum_contribution"],0)

    def test_quotas_budgets_reservations_and_multiple_uses(self):
        for sect,k in (("神宗","星璇草"),("仙宗","朱雀果")):
            r=self.attack(sect,500,inventory={"星璇草":96},keep={"星璇草":16})
            self.assertEqual(r["deadline"]["minimum_contribution"],100)
            self.assertEqual(r["deadline"]["exchange_lots"]["朱雀果"],10 if sect=="神宗" else 8)
            for caps in (dict(purchase_lots={k:9}),dict(remaining_lots={"血精草":83})):
                q=self.attack(sect,5000,**caps)
                self.assertIsNone(q["deadline"]["minimum_contribution"])
                self.assertEqual(q["earliest"]["days"],33)
            q=self.attack(sect,500,daily_reserve={"朱雀果":3},sample_deadline_days=32)
            self.assertIsNone(q["by_round"])
            self.assertEqual(q["deadline"]["minimum_contribution"],1000)
        self.assertIsNone(self.attack("神宗",500,remaining_lots={"朱雀果":9})["deadline"]["minimum_contribution"])
        self.assertTrue(self.attack("仙宗",500,remaining_lots={"朱雀果":0})["deadline"]["within_budget"])
        with self.assertRaises(ValueError):
            self.attack("神宗",500,purchase_lots={"朱雀果":1})

    def test_earlier_daily_trade_not_funded_by_later_drops(self):
        # Seven fruit/day. The first 1-unit daily blood reserve needs an immediate
        # 10-unit trade. Twenty-one fruit at day 3 do not erase that first purchase.
        get=lambda sect:market_window(self.c,sect,50,{},Counter({"血精草":7}),Counter(),
                         Counter({"血精草":1}),{"朱雀果":7},*herb_exchanges(self.c,sect),3,{})
        for sect in ("仙宗","神宗"):
            self.assertEqual(get(sect)["deadline"]["minimum_contribution"],50)

    def test_short_horizons_against_brute_force(self):
        rng=random.Random(3472)
        def sample(max_n):
            return Counter({k:rng.randint(0,max_n) for k in ("血精草","朱雀果","星璇草")})
        for sect in ("神宗","仙宗"):
            exchange,limits=herb_exchanges(self.c,sect)
            buy="星璇草" if sect=="神宗" else "朱雀果"
            for _ in range(100):
                days=rng.randint(1,4)
                stock,daily,income,need=sample(14),sample(7),sample(10),sample(14)
                top,base,allowed=(rng.randint(0,3) for _ in range(3))
                limits["血精草"]=base
                def possible(paid):
                    # State is the set of cumulative (top -> donor, donor -> blood) lots.
                    states={(0,0)}
                    for day in range(1,days+1):
                        b=Counter({k:stock[k]+day*(income[k]-daily[k]) for k in need})
                        b[buy]+=paid*10
                        if day==days:
                            b.subtract(need)
                        states={(x,y) for x0,y0 in states for x in range(x0,top+1) for y in range(y0,base+1)
                                if b["星璇草"]>=10*x and b["朱雀果"]+10*x>=10*y and b["血精草"]+10*y>=0}
                    return bool(states)
                expected=next((50*n for n in range(allowed+1) if possible(n)),None)
                res=market_window(self.c,sect,200,{buy:allowed},need,stock,daily,income,exchange,limits,
                                  days,{"朱雀果":top},max_days=days)
                actual=res["deadline"] and res["deadline"]["minimum_contribution"]
                self.assertEqual(actual,expected,(sect,days,stock,daily,income,need,top,base,allowed))
