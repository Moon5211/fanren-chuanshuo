import itertools
import json
import random
import unittest
from copy import deepcopy

from tools.planner import Catalog
from tools.seed_budget import seed_plan


class SeedBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def plan(self, **args):
        params = dict(target="人参", quantity=80, sect="仙宗", budget=150)
        params.update(args)
        before = deepcopy(params)
        result = seed_plan(self.cat,**params)
        self.assertEqual(before,params)
        self.assertEqual(json.loads(json.dumps(result,allow_nan=False)),result)
        return result

    def test_actual_cost_and_alias(self):
        r = self.plan(title_id=2,batches=1,stock={"天青菊":49},upstream_need=19)
        low, high = [r[k]["best"] for k in ("conservative","optimistic")]
        self.assertEqual(r["target"],"千年人参")
        self.assertEqual(low["purchase_lots"],{"千年人参种子":1})
        self.assertEqual(low["contribution"],150)
        self.assertEqual(low["exchange"]["remaining"],19)
        self.assertEqual(low["route"],"mixed")
        self.assertEqual((low["exchange"]["lots"],high["exchange"]["lots"]),(3,1))
        self.assertEqual(low["missing"],0)

    def test_six_exchange_pairs_and_different_sects(self):
        donors = ["天青菊","活气果","醉龙草","朱雀果","龙鳞果","长生果"]
        names = ["人参","千年何首乌","虫草","血精草","清灵草","太玄果"]
        for sect,first in (("仙宗",37),("神宗",162)):
            for i,(donor,name) in enumerate(zip(donors,names)):
                r = self.plan(sect=sect,target=name,budget=0,quantity=11,
                              stock={donor:21},keep={donor:2})
                self.assertEqual(r["exchange_offer"]["id"],first+i)
                win = r["optimistic"]["best"]
                self.assertEqual(win["missing"],1)
                self.assertEqual(win["exchange"]["used"],10)
                self.assertEqual(win["exchange"]["remaining"],9)
        r = self.plan(sect="凡宗",budget=300,stock={"天青菊":900})
        self.assertIsNone(r["exchange_offer"])
        self.assertEqual(r["conservative"]["best"]["missing"],30)
        self.assertEqual(r["conservative"]["best"]["contribution"],300)

    def test_single_quotas_even_with_large_budget(self):
        a = self.plan(quantity=50000,budget=500000,stock={"天青菊":40000})
        self.assertEqual(a["conservative"]["best"]["produced"],9990+50)
        self.assertEqual(a["optimistic"]["best"]["produced"],9990+70)
        b = self.plan(limits={"人参种子":0,"37":2},stock={"天青菊":49})
        self.assertEqual(b["optimistic"]["best"]["missing"],60)

    def test_same_seed_different_prices(self):
        for sect,price in (("仙宗",1200),("神宗",600)):
            r = self.plan(target="天青菊",sect=sect,budget=price,quantity=50,title_id=7)
            self.assertEqual(r["conservative"]["best"]["contribution"],price)
            self.assertEqual(r["herbs"]["天青菊"]["seed_offer"]["cost"],{"宗门贡献":price})

    def test_title_and_batch_do_not_block_exchanging_existing_stock(self):
        r = self.plan(stock={"天青菊":20,"千年人参种子":9},title_id=1,budget=50000)
        self.assertEqual(r["optimistic"]["best"]["produced"],20)
        r = self.plan(stock={"人参种子":20},budget=0,batches=0)
        self.assertEqual(r["conservative"]["best"]["produced"],0)
        r = self.plan(stock={"人参种子":20},budget=0,batches=1)
        self.assertEqual(r["conservative"]["best"]["produced"],50)
        self.assertEqual(r["conservative"]["best"]["unconfirmed_titles"],["一品灵植师"])
        self.assertEqual(r["conservative"]["best"]["purchase_lots"],{})

    def test_upstream_deficit_filled_before_trade(self):
        r = self.plan(sect="神宗",target="血精草",quantity=25,budget=750,
                      stock={"朱雀果":5},upstream_need=20,batches=1)
        low,high = [r[k]["best"] for k in ("conservative","optimistic")]
        self.assertEqual((low["produced"],high["produced"]),(10,30))
        self.assertEqual(high["exchange"]["remaining"],25)
        self.assertEqual(low["contribution"],750)
        self.assertEqual(high["surplus"],5)
        self.assertEqual(low["unconfirmed_titles"],["九品灵植师"])

    def test_finished_alternative_separate_and_enabled(self):
        r = self.plan(target="血精草",quantity=30,budget=600)
        self.assertEqual(r["conservative"]["best"]["contribution"],600)
        self.assertEqual(r["without_planting"]["contribution"],150)
        self.assertEqual(r["without_planting"]["purchase_lots"],{"朱雀果":3})
        a = self.plan(target="血精草",quantity=30,budget=600,allow_finished=True,
                      limits={"29":2},stock={"朱雀果":10})
        self.assertEqual(a["conservative"]["best"]["contribution"],100)
        self.assertEqual(a["optimistic"]["best"]["batches"],0)
        b = self.plan(sect="凡宗",quantity=11,budget=33,allow_finished=True,batches=0)
        self.assertEqual(b["conservative"]["best"]["contribution"],33)

    def test_zero_need_and_bad_inputs(self):
        r = self.plan(quantity=0,budget=0)
        self.assertEqual(r["conservative"]["best"]["missing"],0)
        self.assertEqual(r["conservative"]["best"]["batches"],0)
        for kw in ({"budget":False},{"target":"灵草"},{"quantity":3.5},{"sect":"任意"},
                   {"limits":{"人参种子":2}},{"limits":{"人参种子":0,"3":0}},
                   {"batches":-1},{"keep":{"虫草":1}},{"stock":{"人参":2,"千年人参":3}},
                   {"stock":{"虫草种子":1,"千年虫草种子":1}},{"allow_finished":1}):
            with self.assertRaises(ValueError,msg=kw):
                self.plan(**kw)

    def test_conflicting_catalogue_rejected(self):
        cat = Catalog()
        row = next(r for r in cat.get("sect_market") if r["sect"]=="仙宗" and r["id"]==7)
        row["cost"]["宗门贡献"] -= 1
        with self.assertRaisesRegex(ValueError,"不一致"):
            seed_plan(cat,target="血精草",quantity=5,sect="仙宗",budget=600)

    def test_all_supported_targets_are_serializable(self):
        names = {r["name"] for r in self.cat.get("herb_sources") if r["kind"]=="cultivation"}
        for target,sect,finish in itertools.product(names,("凡宗","仙宗","神宗"),(False,True)):
            r = self.plan(target=target,sect=sect,budget=1600,allow_finished=finish)
            self.assertGreaterEqual(r["conservative"]["best"]["missing"],r["optimistic"]["best"]["missing"])

    def test_fairy_ginseng_against_independent_enumeration(self):
        # 穷举有限的自备种子、贡献购买和交换份数，不调用优化器内部函数。
        rng = random.Random(81)
        for _ in range(55):
            need, slots = rng.randrange(1,160),rng.randrange(5)
            cash = rng.choice([0,60,150,300,1200,1500])
            cap = rng.randrange(7)
            own, raw, reserved = rng.randrange(15),rng.randrange(40),rng.randrange(65)
            direct, via = rng.randrange(3),rng.randrange(3)
            finish = rng.choice([False,True])
            plan = self.plan(quantity=need,stock={"人参":own,"天青菊":raw,
                             "人参种子":direct,"天青菊种子":via}, budget=cash,batches=slots,
                             upstream_need=reserved,limits={"37":cap,"26":3},
                             allow_finished=finish)
            for key,y in (("conservative",50),("optimistic",70)):
                optimum = None
                for d,u,x,f in itertools.product(range(direct+2),range(via+2),
                                                  range(cap+1),range(4 if finish else 1)):
                    paid = max(d-direct,0)*150 + max(u-via,0)*1200 + f*30
                    if d+u>slots or paid>cash or x*10>max(0,raw+u*y+f*10-reserved):
                        continue
                    supply = own+d*y+x*10
                    rank = (max(0,need-supply),paid,d+u,x,max(0,supply-need))
                    optimum = min(optimum,rank) if optimum else rank
                win = plan[key]["best"]
                self.assertEqual((win["missing"],win["contribution"],win["batches"],
                                  win["exchange"]["lots"],win["surplus"]),optimum)
