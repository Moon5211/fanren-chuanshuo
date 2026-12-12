import copy
import json
import unittest
from pathlib import Path

from tools.planner import Catalog
from tools.yield_estimates import build


ROOT = Path(__file__).resolve().parents[1]


class YieldEstimatesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = json.loads((ROOT / 'research/exploration_samples.json').read_text(encoding='utf-8'))
        cls.rows = build(copy.deepcopy(cls.inputs))
        cls.maps = {r['map']: r for r in cls.rows}

    def test_names_stars_and_indices(self):
        guards = Catalog().get('region_guards')
        worlds = {g['world_id']: (g['map'], g['stars']) for g in guards if g['stars'] <= 5}
        self.assertEqual(len(self.rows), 37)
        self.assertEqual({r['world_id']: (r['map'], r['stars']) for r in self.rows}, worlds)
        self.assertEqual(len({r['index'] for r in self.rows}), 37)
        self.assertEqual(self.maps['皇笳天']['source_map'], '皇茄天')
        self.assertEqual(self.maps['大罗天']['index'], '天14')
        self.assertEqual(self.maps['枉死地狱']['row'], 15)
        self.assertEqual(self.maps['始皇天']['row'], 16)

    def test_seven_observed_no_estimate_backfill(self):
        observed = {r['map']: r['observed_combined'] for r in self.rows if r['crosscheck']}
        self.assertEqual(observed, {
            '梵度天': 506.05, '玉隆天': 508.99, '妙成天': 513.06,
            '太安天': 533.91, '荣华天': 576.97, '始皇天': 645.46, '黑绳地狱': 709.87,
        })
        for r in self.rows:
            self.assertFalse(r['eligible_for_planning'])
            self.assertNotIn('totals', r)
            self.assertEqual(r['evidence_type'], '攻略作者推算')
            self.assertEqual(r['sha256'], '1573f9a22389054d543086a472cb31dac02d3cfb61c8bcbcf9ac782fee644b9b')
            if r['map'] not in observed:
                self.assertIsNone(r['observed_combined'])
                self.assertIsNone(r['observed_vs_first_pct'])
                self.assertIsNone(r['observed_vs_previous_pct'])
                self.assertIn('100%', r['missing_reason'])
        for name, gross, combined in [('极风天', 924, 653), ('白骨地狱', 928, 657)]:
            r = self.maps[name]
            self.assertEqual((r['gross_estimate'], r['combined_estimate']), (gross, combined))
            self.assertIsNone(r['crosscheck'])
        self.assertEqual(self.maps['黑绳地狱']['combined_estimate'], 713)

    def test_taian_shared_denominator_and_percentages(self):
        row = self.maps['太安天']
        check = row['crosscheck']
        self.assertEqual(check['sha256'], 'bcda7f90c5d2f2cba813a876ba647393a6f85a77124e63bb949ce42322d1b9ad')
        self.assertEqual(check['rounds'], 300)
        self.assertEqual(check['component_means'],
                         {'灵石': 883.86, '洞府灵草': 20.12, '玄铁': 20.24, '灵识碎片': 109.69})
        self.assertEqual(check['combined_per_round'], round((265158 + 6037 + 6071 + 32908) / 300 - 500, 2))
        self.assertIsNone(row['observed_vs_previous_pct'])
        self.assertEqual(self.maps['荣华天']['observed_vs_previous_pct'], 8.06)
        self.assertEqual(self.maps['始皇天']['observed_vs_first_pct'], 27.5)
        self.assertEqual(self.maps['始皇天']['estimate_vs_first_pct'], 27.7)

    def test_only_original_batches_and_no_side_effect(self):
        inputs = copy.deepcopy(self.inputs)
        extra = dict(inputs['additional_batches'][0], source='other', totals={'灵石': 0})
        inputs['additional_batches'].append(extra)
        snapshot = copy.deepcopy(inputs)
        self.assertEqual(build(inputs), self.rows)
        self.assertEqual(snapshot, inputs)
        inputs['additional_batches'].pop(0)
        with self.assertRaisesRegex(ValueError, '缺少同帖'):
            build(inputs)

    def test_refuse_drift_in_duplicate_net_missing_and_swapped_values(self):
        for kind in ('duplicate', 'net', 'missing', 'swapped'):
            with self.subTest(kind=kind):
                data = copy.deepcopy(self.inputs)
                batch = next(b for b in data['additional_batches'] if b['map'] == '太安天')
                if kind == 'duplicate':
                    share = batch['source'].replace('www.', 'm.') + '/?share=1'
                    data['additional_batches'].append(dict(batch, source=share))
                elif kind == 'net':
                    batch['stone_basis'] = 'net'
                elif kind == 'missing':
                    del batch['totals']['玄铁']
                else:
                    batch['totals'].update({'洞府灵草': 6071, '玄铁': 6037})
                with self.assertRaises(ValueError):
                    build(data)
