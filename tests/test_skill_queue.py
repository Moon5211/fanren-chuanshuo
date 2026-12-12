import unittest
import json
from fractions import Fraction
from pathlib import Path

from tools.planner import Catalog, plan_actions
from tools.skill_queue import _estimate, _effective_range, compare_queue, MODES


def reference(points, caps, turns, mode):
    """Small finite tree with exact arithmetic, no truncation of tail states."""
    states = {caps: Fraction(1)}
    for _ in range(turns):
        after = {}
        for left, weight in states.items():
            eligible = []
            total = 0
            for i, p in enumerate(points):
                if left[i] and total < 100:
                    allotted = min(100-total,p) if mode=="cumulative" else p
                    eligible.append((i,allotted))
                    total += allotted
            denom = max(100,total)
            for i, rate in eligible + [(None,denom-total)]:
                if rate:
                    key = tuple(r-int(k==i) for k,r in enumerate(left))
                    after[key] = after.get(key,0)+weight*Fraction(rate,denom)
        states = after
    assert sum(states.values())==1
    return [sum((cap-left[i])*p for left,p in states.items()) for i,cap in enumerate(caps)]


class QueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()
        cls.example = json.loads((Path(__file__).parents[1]/"research/行动示例.json").read_text("utf8"))["queue"]

    def test_marginals_against_exact_branches(self):
        for pts, caps in [([25,55,25,25],(1,2,1,1)),([100,20,50],(2,1,3)),
                          ([35,65,0],(2,2,1)),([40,5,13],(1,3,1)),([80,80,80],(2,1,2))]:
            for mode in MODES:
                values = _estimate(tuple(x/100 for x in pts),caps,[1,2,5,10],mode)
                for n in (1,2,5,10):
                    ref=reference(pts,caps,n,mode)
                    v=values[str(n)]
                    for a,b in zip(ref, v["uses"]):
                        self.assertAlmostEqual(float(a),b,8)
                    self.assertAlmostEqual(float(sum(ref)),v["total"],8)
                    self.assertAlmostEqual(n,v["no_skill"]+v["total"])

    def test_opens_after_earlier_uses(self):
        for mode in MODES:
            rows=_estimate((1,1),(2,1),[1,2,3,50],mode)
            self.assertEqual(rows["2"]["uses"],[2,0])
            self.assertEqual(rows["3"]["uses"],[2,1])
            self.assertEqual(rows["50"]["no_skill"],47)

    def test_study_is_current_level_not_sum_and_exhaustion_not_chance(self):
        r=plan_actions({"queue":self.example},self.cat)["queue"]
        self.assertEqual(r["current"]["blocked_first"],[r["slots"][-1]["name"]])
        studied=r["slots"][6]
        self.assertEqual((studied["chance_pct"],studied["max_triggers"]),(6,3))
        self.assertEqual(studied["raw_element_per_use"][0],studied["raw_element_per_use"][1])
        self.assertEqual(r["current"]["models"]["cumulative"]["first"][-1],0)
        self.assertGreater(r["current"]["models"]["cumulative"]["horizons"]["5"]["uses"][-1],0)
        self.assertEqual(r["alternative"]["models"]["cumulative"]["first"][-2],0.04)
        self.assertGreater(r["alternative"]["models"]["weighted_prefix"]["first"][-2],0.04)
        rows=self.cat.get("spell_study")
        self.assertEqual([(p["level"],p["chance"],p["times"]) for p in rows],
                         [(i,i//3,int(i>=5)+int(i==9)) for i in range(10)])

    def test_same_ranks_paired_counterfactual(self):
        order=[dict(category="spell",id=i,chance_pct=100,max_triggers=1) for i in (9,26)]
        r=compare_queue(self.cat,order,turns=[1,2],alternative=[2,1],attack=10000)
        left,right=[x["raw_element_per_use"] for x in r["slots"]]
        changes=r["changes"]["cumulative"]
        self.assertEqual(changes["1"]["raw_element_delta"],[right[0]-left[1],right[1]-left[0]])
        self.assertEqual(changes["2"]["raw_element_delta"],[0,0])
        self.assertGreater(r["current"]["models"]["cumulative"]["horizons"]["2"]["raw_element"][1],
                           r["current"]["models"]["cumulative"]["horizons"]["2"]["raw_element"][0])

    def test_conflicting_item_and_identical_rank(self):
        row=next(r for r in self.cat.get("combat_effects") if r.get("conflict") and r["category"]=="artifact")
        order=[dict(category="artifact",id=row["id"])]
        with self.assertRaises(ValueError):
            compare_queue(self.cat,order,attack=100000)
        for basis, val in (("table",row["flat_by_rank"][0]), ("description",row["item_description_flat"])):
            s=compare_queue(self.cat,order,attack=0,flat_source=basis)
            self.assertEqual(s["slots"][0]["raw_element_per_use"],[val,val])

    def test_swap_optimizer_against_all_exchanges_without_prefix_grouping(self):
        from itertools import combinations
        order=[dict(category="artifact",id=i,chance_pct=p) for i,p in
               [(4001,25),(4002,25),(4003,30),(4004,20),(4005,16),(4006,10)]]
        pos=list(range(1,7))
        data=dict(order=order, attack=100000, turns=[1,5], flat_source="table")
        r=compare_queue(self.cat,**data,swap_positions=pos)
        scores={():0}
        for i,j in combinations(pos,2):
            alt=pos.copy()
            alt[i-1],alt[j-1]=j,i
            m=compare_queue(self.cat,**data,alternative=alt)
            scores[i,j]=min(row["raw_element_delta"][0] for model in m["changes"].values()
                            for row in model.values())
        self.assertEqual(r["search"]["minimum_gain"],max(scores.values()))
        self.assertEqual(scores[tuple(r["search"]["selected_pair"])],max(scores.values()))
        self.assertLess(r["search"]["distinct_windows"],len(scores))
        self.assertEqual(r["search"]["plans_including_original"],len(scores))
        data["order"]=order[:3]
        tie=compare_queue(self.cat,**data,swap_positions=[1,2,3])
        self.assertEqual(tie["search"]["selected_pair"],[])
        self.assertEqual(tie["search"]["distinct_windows"],1)
        for bad in ([1,1], [0,2], [True,2], [1], [2,4]):
            with self.assertRaises(ValueError):
                compare_queue(self.cat,**data,swap_positions=bad)
        with self.assertRaises(ValueError):
            compare_queue(self.cat,order=order,swap_positions=[1,2])

    def test_invalid_inputs_and_state_budget(self):
        ok=dict(category="spell",id=9)
        for x in (dict(id=True),dict(id=999999),dict(category="secret",id=97),dict(chance_pct=-1),
                  dict(chance_pct=True),dict(chance_pct=float("nan")),dict(max_triggers=0),
                  dict(study=3,max_triggers=1),dict(study=10),dict(rank=5),dict(unknown=5)):
            with self.assertRaises(ValueError):
                compare_queue(self.cat,[dict(ok,**x)])
        for args in (dict(order=[ok,ok]),dict(turns=[51]),dict(turns=[]),dict(turns=[1,1]),
                     dict(alternative=[0]),dict(alternative=[True]),dict(attack=True)):
            with self.assertRaises(ValueError):
                compare_queue(self.cat,**{"order":[ok],**args})
        with self.assertRaises(ValueError):
            _estimate((.6,.5),(2,2),[2],"cumulative",state_limit=1)

    def test_note_does_not_override_level_or_hide_disagreement(self):
        note=next(r for r in self.cat.get("decision_conflicts") if r.get("source_image")==8 and r["id"]==97)
        self.assertEqual((note["guide_flat"],note["icon_id"],note["apk_flat"]),(10097,10097,23871))
        row=next(r for r in self.cat.get("combat_effects") if r["id"]==97 and r["category"]=="secret")
        self.assertEqual(row["flat_by_rank"][0],note["apk_flat"])
        self.assertEqual(row["secondary"]["hp_below_pct"],50)

    def test_same_resist_and_rank_bounds_bruteforce(self):
        from itertools import product
        import random
        rng = random.Random(618)
        for _ in range(80):
            slots = [dict(element=e, penetration=rng.randrange(6), resist=[2,12],
                          raw_element_per_use=sorted(rng.sample(range(1,12),2))) for e in "水水金"]
            w = [rng.choice((-1,-.5,0,.25,1)) for _ in slots]
            outcomes = [sum(c*max(0,d-max(0,r-slot["penetration"]))
                            for c,d,slot,r in zip(w,ranks,slots,(water,water,metal)))
                        for ranks in product(*(slot["raw_element_per_use"] for slot in slots))
                        for water,metal in product(range(2,13),repeat=2)]
            self.assertEqual(_effective_range(slots,w),[min(outcomes),max(outcomes)])
        # Endpoints alone miss the maximum improvement at the interior breakpoint.
        a = dict(element="木",penetration=0,resist=[0,30],raw_element_per_use=[10,10])
        self.assertEqual(_effective_range([a,dict(a,penetration=8)],[-1,1]),[0,8])
        self.assertEqual(_effective_range([a,a],[-1,1]),[0,0])

    def test_order_reversal_with_default_apk_chances(self):
        order = [dict(category="artifact",id=i) for i in (4018,4066,4078,4126,4156,4174,4234,4270)]
        order += [dict(category="spell",id=i,rank=1) for i in (116,112)]
        data = dict(attack=100000,order=order,turns=[1,5,20])
        resistance = dict.fromkeys("金木水火土雷",0)
        def choose(water):
            return compare_queue(self.cat,**data,resist=dict(resistance,水=water),
                                 swap_positions=[9,10])["search"]["selected_pair"]
        self.assertEqual(choose(0),[9,10])
        self.assertEqual(choose(71),[])
        self.assertEqual(choose([0,72]),[])
        self.assertEqual(choose(1000),[])
        r=compare_queue(self.cat,**data,resist=dict(resistance,水=1000),
                        alternative=[1,2,3,4,5,6,7,8,10,9])
        for mode in MODES:
            for turn,before,after in zip(("1","5","20"),(2.84,2.927,2.438),(-37.16,-38.301,-31.901)):
                change=r["changes"][mode][turn]
                self.assertEqual(change["raw_element_delta"],[before,before])
                self.assertEqual(change["effective_element_delta"],[after,after])
        order[-1]["penetration"]=2
        self.assertEqual(choose(72),[9,10])

    def test_runes_and_input_contract(self):
        art = dict(category="artifact",id=4001, chance_pct=100)
        bonus = dict(extra_triggers=1,element_bonus_pct=20,extra_element_flat=100)
        data = dict(attack=10000, turns=[2],resist={"金":300},flat_source="table")
        for when,expected in [("before",4010),("after",3990)]:
            out = compare_queue(self.cat,[dict(art,runes=bonus,flat_order=when)],**data)
            row = out["current"]["models"]["cumulative"]["horizons"]["2"]
            self.assertEqual(row["uses"],[2])
            self.assertEqual(row["raw_element"],[2*expected]*2)
            self.assertEqual(row["effective_element"],[2*(expected-300)]*2)
        for v in ({"金":True},{"金":[0,-1]},{"火":0},{"金":[2,1]},{"金":2.5},{"金抗":0}):
            with self.assertRaises(ValueError):
                compare_queue(self.cat,[art],attack=1000,resist=v)
        for slots in ([dict(art,runes=bonus)],[dict(art,runes=bonus,max_triggers=5,flat_order="before")],
                      [dict(art,runes={"bad_key":1})],[dict(art,penetration=-1)]):
            with self.assertRaises(ValueError):
                compare_queue(self.cat,slots,**data)
        with self.assertRaises(ValueError):
            compare_queue(self.cat,[dict(art,penetration=1)],attack=1000)
