"""Compare held-out hand calculations and matched-rank resistance extrema."""
from copy import deepcopy
import json
import math
import unittest

from tools.planner import Catalog
from tools.rune_compare import compare_runes


def option(name, *values, **extra):
    return dict(name=name, runes=[dict(type_id=code,value=x) for code,x in values], **extra)


def at(plan, n=1, mode="cumulative"):
    return plan["models"][mode]["horizons"][str(n)]


class RuneComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()

    def calc(self, **args):
        inputs = dict(position=1, attack=100000, turns=[1], resist={"金":9000},
                      order=[dict(category="artifact", id=7516)],
                      choices=[option("图6",(27,29),(13,4099),(21,5955))])
        return compare_runes(self.cat, **{**inputs, **args})

    def test_public_artifact_7516_both_flat_orders(self):
        # evidence8_encounters, image 6. Attack and resistance are synthetic.
        result = self.calc()
        bare = result["baseline"]
        self.assertEqual(bare["raw_element_per_use"],51320)
        self.assertEqual(bare["effective_element_per_use"],[42320]*2)
        self.assertEqual(at(bare)["queue_effective_element"],[3385.6]*2)
        before, after = result["plans"]
        for plan, order, raw, net, delta in ((before,"before",71490,68445,2090),
                                               (after,"after",70301,67256,1994.88)):
            self.assertEqual(plan["flat_order"],order)
            self.assertEqual(plan["raw_element_per_use"],raw)
            self.assertEqual(plan["effective_element_per_use"],[net]*2)
            self.assertEqual(plan["penetration"],5955)
            for mode in ("cumulative","weighted_prefix"):
                self.assertEqual(at(plan,mode=mode)["target_uses"],0.08)
                self.assertEqual(at(plan,mode=mode)["queue_element_delta"],[delta]*2)
        explicit = self.calc(choices=[option("图6",(27,29),(13,4099),(21,5955),flat_order="after")])
        self.assertEqual(explicit["plans"],[after])
        json.dumps(result,allow_nan=False)

    def test_increasing_trigger_chance_can_reduce_total_output(self):
        # Fire cannot penetrate while a following water spell still hits.
        result = self.calc(order=[dict(category="artifact",id=6150),
                                  dict(category="spell",id=9,rank=1,chance_pct=100)],
                           resist={"水":0,"火":50000}, choices=[option("发动",(19,2))])
        pts, relative = result["plans"]
        self.assertEqual((pts["chance_model"],relative["chance_model"]),("points","relative"))
        self.assertEqual([p["chance_pct"] for p in (pts,relative)],[6,4.08])
        self.assertEqual(at(pts)["uses_delta_by_position"],[.02,-.02])
        self.assertEqual(at(pts)["target_element_delta"],[0,0])
        self.assertEqual(at(pts)["queue_element_delta"],[-189.48]*2)
        self.assertEqual(at(relative)["queue_element_delta"],[-7.579]*2)
        alt = at(pts,mode="weighted_prefix")
        self.assertNotEqual(alt["queue_element_delta"],at(pts)["queue_element_delta"])
        self.assertAlmostEqual(alt["queue_element_delta"][0],9474*(100/106-100/104),delta=.001)

    def test_matched_resistance_extrema_and_neighboring_spell_ranks(self):
        result = self.calc(order=[dict(category="artifact",id=7516),
                                  dict(category="spell",id=26,chance_pct=100)],
                           resist={"金":[0,60000]},choices=[option("穿透",(19,10),(21,20000))])
        row = at(result["plans"][0])
        self.assertEqual(row["uses_delta_by_position"], [0.1,-0.1])
        # Same unknown rank for the unchanged spell. The maximum occurs at an
        # interior resistance, not an endpoint or the sum of independent extrema.
        spell = next(x for x in self.cat.get("combat_effects") if x["category"]=="spell" and x["id"]==26)
        def exact(r, raw):
            existing = max(0,raw-r)
            baseline = 8*max(0,51320-r) + 92*existing
            new = 18*max(0,51320-max(0,r-20000)) + 82*existing
            return (new-baseline)/100
        outcomes=[exact(r,6000+flat) for flat in spell["flat_by_rank"] for r in range(0,60001,100)]
        self.assertEqual(row["queue_element_delta"],[min(outcomes),max(outcomes)])
        self.assertEqual(row["queue_element_delta"],[2037.6,6732])
        self.assertGreater(row["queue_element_delta"][0],
                           row["target_element_delta"][0]+row["other_element_delta"][0])

    def test_added_cap_no_double_count(self):
        result = self.calc(order=[dict(category="artifact",id=6150)],resist={"火":0},turns=[1,2],
                           choices=[option("次数",(20,1))])
        plan, = result["plans"]
        self.assertEqual(plan["max_triggers"],2)
        self.assertEqual(at(plan)["queue_element_delta"],[0,0])
        # Independent single-effect opportunities at p=.04, second use adds p^2.
        self.assertEqual(at(plan,2)["target_uses_delta"],0.0016)
        self.assertEqual(at(plan,2)["queue_element_delta"],[78.368]*2)

    def test_unrelated_runes_cannot_affect_other_slots(self):
        order=[dict(category="spell",id=9,rank=5),dict(category="artifact",id=7516)]
        before=deepcopy(order)
        r=self.calc(order=order,position=2,resist={"水":1900,"金":2000},
                    choices=[option("水",(15,400),(23,800),(29,20))])
        p, = r["plans"]
        self.assertEqual(len(p["skipped"]),3)
        self.assertEqual(p["applied"],[])
        self.assertEqual(p["models"],r["baseline"]["models"])
        self.assertEqual(at(p)["queue_element_delta"],[0,0])
        self.assertEqual(order,before)

    def test_all_twenty_types_and_hypothesis_product(self):
        used=set()
        for i,element in enumerate("金木水火土雷"):
            # Unconflicted combat artifact for each element.
            code=next(x["id"] for x in self.cat.get("combat_effects")
                      if x["category"]=="artifact" and x["element"]==element and not x.get("conflict"))
            r=self.calc(order=[dict(category="artifact",id=code)],resist={element:500},
                        choices=[option("组合",(13+i,105),(21+i,120),(27+i,10),(19,2.5),(20,1))])
            self.assertEqual({(p["chance_model"],p["flat_order"]) for p in r["plans"]},
                             {(k,v) for k in ("points","relative") for v in ("before","after")})
            for p in r["plans"]:
                self.assertEqual(p["skipped"],[])
                used.update(row["type_id"] for row in p["applied"])
        self.assertEqual(used,set(range(13,33)))

    def test_conflicting_source_and_trigger_cap_are_explicit(self):
        params=dict(order=[dict(category="artifact",id=7429)],resist={"雷":0},
                    choices=[option("加率",(19,99))])
        with self.assertRaisesRegex(ValueError,"flat_source"):
            self.calc(**params)
        table=self.calc(**params,flat_source="table")
        desc=self.calc(**params,flat_source="description")
        self.assertEqual(desc["baseline"]["raw_element_per_use"]-table["baseline"]["raw_element_per_use"],44)
        points,rel=table["plans"]
        self.assertEqual(points["chance_pct"],100)
        self.assertTrue(points["chance_capped"])
        self.assertEqual(rel["chance_pct"],7.96)
        self.assertFalse(rel["chance_capped"])

    def test_input_guards(self):
        for bad in (dict(attack=None),dict(position=True),dict(choices=[]),dict(resist={}),dict(resist={"木":0}),
                    dict(order=[dict(category="spell",id=26)]),dict(position=0),dict(turns=[0])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.calc(**bad)
        for prefilled in (dict(runes={"extra_triggers":1}),dict(max_triggers=2),
                          dict(chance_pct=8),dict(penetration=5)):
            with self.subTest(prefilled=prefilled), self.assertRaises(ValueError):
                self.calc(order=[dict(category="artifact",id=7516,**prefilled)])
        for choices in ([option("",(20,1))],[option("a",(20,1)),option("a",(13,1))],
                        [option("a",(20,1),(20,2))],[option("a",(21,1),flat_order="before")],
                        [option("a",(20,1.1))],[option("a",(19,math.nan))],[option("a",(27,False))],
                        [option("a",(13,-5))],[option("a",(33,1))],[option("a",(12,1))],
                        [option("a",(20,1000))],[dict(name="a",runes=[dict(type_id=13,level=5)])]):
            with self.subTest(choices=choices), self.assertRaises(ValueError):
                self.calc(choices=choices)
