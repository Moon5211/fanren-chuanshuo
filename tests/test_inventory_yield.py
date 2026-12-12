"""Stock-interval inputs are alternative transcriptions, never extra public observations."""
import unittest
from copy import deepcopy

from tools.exploration_yield import batches, normalized_samples, summarize
from tools.planner import Catalog, evaluate


def interval(**fields):
    row = dict(source="合成区间", map="极风天", rounds=100, single_map=True, complete=True,
               before={"人参":45,"龙鳞果":20}, after={"千年人参":42,"龙鳞果":30},
               consumed={"人参":8,"龙鳞果":3}, other_income={"人参":1,"龙鳞果":2})
    row.update(fields)
    return row


class InventoryYield(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()
        cls.public = cls.cat.get("exploration_samples")

    def test_corrections_are_signed_and_normalization_is_idempotent(self):
        original = interval()
        before = deepcopy(original)
        rows = normalized_samples([original])
        self.assertEqual(rows[0]["totals"], {"千年人参":4,"龙鳞果":11})
        self.assertEqual(rows, normalized_samples(rows))
        self.assertEqual(original, before)
        report = summarize([original], 200, recipe={"千年人参":8,"龙鳞果":11})["极风天"]
        self.assertEqual(report["materials"]["人参"]["per_day"],8)
        self.assertEqual(report["materials"]["龙鳞果"]["per_100_rounds"],11)
        self.assertEqual(report["recipe"]["projected_rounds"],200)

    def test_planner_combines_only_observed_items(self):
        cfg = dict(goal="攻击", horizons=[1], maps=["极风天"], daily_rounds=200, only_input_batches=True,
                   additional_batches=[interval(),dict(map="极风天",source="合成补充",rounds=50,
                                                       totals={"千年人参":11})])
        plan = evaluate(cfg,self.cat)["map_projections"]["极风天"]
        self.assertEqual(plan["sample_rounds"],{"千年人参":150,"龙鳞果":100})
        self.assertEqual(plan["supply"],{"千年人参":20,"龙鳞果":22})
        same = evaluate(dict(cfg,same_batch=["人参","龙鳞果"]),self.cat)["map_projections"]["极风天"]
        self.assertEqual(same["sample_origins"],["input"])
        self.assertEqual(same["supply"],{"千年人参":8,"龙鳞果":22})

    def test_zero_requires_all_four_values(self):
        zero = interval(map="白骨地狱", before={"人参":0}, after={"人参":0},
                        consumed={"人参":0},other_income={"人参":0})
        r = summarize([zero],100,recipe={"人参":1,"龙鳞果":1})["白骨地狱"]
        self.assertEqual(r["recipe"]["zero_in_observed_batches"],["人参"])
        self.assertEqual(r["recipe"]["missing"],["龙鳞果"])
        for key in ("before","after","consumed","other_income"):
            bad = interval()
            del bad[key]
            with self.subTest(absent=key), self.assertRaises(ValueError):
                normalized_samples([bad])
            for val in ({},None,[],{"人参":0},{"人参":0,"龙鳞果":0,"虫草":2},
                        {"人参":0,"千年人参":1,"龙鳞果":1},
                        *({"人参":n,"龙鳞果":0} for n in (-1,0.2,False,None))):
                with self.subTest(key=key, value=val), self.assertRaises(ValueError):
                    normalized_samples([interval(**{key:val})])

    def test_reject_ambiguous_intervals_and_stone_fees(self):
        for fields in (dict(single_map=False),dict(single_map=1),dict(complete=None),dict(complete=1),
                       dict(map="极风天、白骨地狱"),dict(totals={}),dict(totals={"人参":4}),
                       dict(other_income={"千年人参":6,"龙鳞果":0}),dict(stone_basis="net"),
                       dict(eligible_for_rate=False),dict(rounds=False),dict(rounds=0)):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                normalized_samples([interval(**fields)])
        stone = interval(before={"灵石":10},after={"灵石":20},consumed={"灵石":5},other_income={"灵石":0})
        with self.assertRaisesRegex(ValueError,"灵石"):
            normalized_samples([stone])
        direct = dict(map="极风天",source="合成区间",rounds=100,totals={"灵石":300},stone_basis="net")
        measured = summarize([interval(),direct],100,fees={"极风天":500})["极风天"]
        self.assertEqual(measured["stone_net_per_day"],300)

    def test_public_replay_uses_original_denominator_and_conflict_policy(self):
        # Recompute the published difference only, without claiming absence of
        # other flows or appending this illustrative transcription to the data.
        evidence = self.public
        differences = evidence["conflicts"][0]["alternatives"][0]
        for area in ("梵度天","玄胎天"):
            counts = differences[area]
            for item,(low,high) in counts.items():
                raw = interval(map="天1" if area=="梵度天" else area,
                    source=evidence["source"].replace("www.","m.")+"/?share=1#photo",
                    before={item:low},after={item:high},consumed={item:0},other_income={item:0})
                if item not in evidence["maps"][area]["totals"]:
                    with self.assertRaisesRegex(ValueError,"冲突.*血精草"):
                        normalized_samples([dict(raw,batch_id="copy")])
                    continue
                row, = normalized_samples([raw])
                self.assertEqual(row["totals"][item],evidence["maps"][area]["totals"][item])
                with self.assertRaisesRegex(ValueError,"Duplicate observation"):
                    normalized_samples([*batches(evidence),raw])

    def test_duplicate_intervals_and_aliases(self):
        first = interval(map="天一",batch_id=1)
        for duplicate in (interval(map="梵度天",batch_id=" 1 "),interval(map="天1"),
                          dict(source="合成区间",map="梵度天",rounds=100,totals={"千年人参":4})):
            with self.subTest(duplicate=duplicate), self.assertRaisesRegex(ValueError,"Duplicate observation"):
                normalized_samples([first,duplicate])
