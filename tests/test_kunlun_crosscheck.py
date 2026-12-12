"""Two Kunlun tables, their units, and the limits of a 50-round comparison."""
import json
from pathlib import Path
import sqlite3
import unittest

from tools.public_facts import CREATE
from tools.round5_maps_kunlun import GUIDE, SOURCE, _floors


ROOT = Path(__file__).resolve().parents[1]
DB = (ROOT / '凡人传说.sqlite3').as_uri() + '?mode=ro'
SECOND = 'https://www.taptap.cn/moment/701042925768802715'


class KunlunCrosscheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (ROOT / 'research/round5_extra_maps.json').read_text(encoding='utf-8')
        cls.guide = {r['ordinal']: r for r in json.loads(raw) if r['guide_id'] == GUIDE}

    def legacy_db(self):
        db = sqlite3.connect(':memory:', uri=True)
        self.addCleanup(db.close)
        db.execute('ATTACH DATABASE ? AS old', (DB,))
        for name, fields in [('tablenpc', '_npcid,_Name,_level'),
                             ('tablelevel', '_level,_name'),
                             ('tablelingmiaoyuanfloor', '_ID,_Level')]:
            db.execute(f'CREATE TABLE apk_{name} AS SELECT {fields} FROM old.apk_{name}')
        db.execute('DETACH old')
        return db

    def test_legacy_without_table_or_source(self):
        db = self.legacy_db()
        rows = _floors(db, self.guide)
        self.assertTrue(all(row['second_guide'] is None for row in rows))
        self.assertEqual(rows[4]['guide_boss_hp'], 18400000)
        self.assertEqual(rows[4]['guide_avg_damage_50'], 368000)
        self.assertEqual(rows[4]['setup_avg_damage_50_if_wan'], 370000)
        self.assertIsNone(rows[0]['guide_avg_damage_50'])
        db.execute(CREATE)
        self.assertEqual(_floors(db, self.guide), rows)

    def test_partial_guide_never_infers_missing_columns(self):
        db = self.legacy_db()
        db.execute(CREATE)
        db.execute("""INSERT INTO public_guide_facts
            (id, topic, subject, metric, value, unit, condition, basis, url, title, checked)
            VALUES ('kl_damage_2','昆仑墟','二层','建议攻击',200000,'点',
                    '示例','玩家攻略',?,'仅一列','2026-12-13')""", (SECOND,))
        rows = _floors(db, self.guide)
        self.assertIsNone(rows[0]['second_guide'])
        self.assertIsNone(rows[2]['second_guide'])
        partial = rows[1]['second_guide']
        self.assertEqual(partial['suggested_attack'], 200000)
        for key in ('boss_hp', 'boss_attack', 'hp_conflict', 'attack_conflict',
                    'avg_damage_50', 'suggestion_matches_avg'):
            self.assertIsNone(partial[key])
        db.execute("UPDATE public_guide_facts SET unit='万点'")
        with self.assertRaisesRegex(ValueError, 'kl_damage_2'):
            _floors(db, self.guide)

    def test_public_guide_values_against_visible_rows(self):
        db = sqlite3.connect(DB, uri=True)
        self.addCleanup(db.close)
        first, *rows = _floors(db, self.guide)
        self.assertEqual(first['second_guide']['fact_ids'], {'entry':'kl_entry'})
        self.assertEqual(first['second_guide']['entry']['value'], '免挑战')
        self.assertNotIn('boss_hp', first['second_guide'])
        self.assertIsNone(first['guide_avg_damage_50'])
        self.assertEqual(first['guide_boss_attack'], 180000)  # Legacy reference only.
        self.assertEqual([r['floor'] for r in rows], list(range(2,10)))
        # Read directly from the second chart. Starting at floor 5 the written
        # +280万 progression no longer describes the visible health column.
        hp_wan = [1000,1280,1560,2280,3000,3720,4440,5160]
        attack_wan = [25,32,39,46,53,60,67,74]
        suggested = [200000,256000,312000,456000,600000,744000,888000,1032000]
        for i, row in enumerate(rows):
            other = row['second_guide']
            self.assertEqual(row['source'], SOURCE)
            self.assertEqual(other['source'], SECOND)
            self.assertEqual(other['image'], 2)
            self.assertEqual(other['published'], '2025-08-03')
            self.assertEqual(set(other['fact_ids'].values()),
                             {f'kl_{field}_{i+2}' for field in ('atk','hp','damage')})
            self.assertEqual(other['boss_hp'], hp_wan[i] * 10000)
            self.assertEqual(other['boss_attack'], attack_wan[i] * 10000)
            self.assertEqual(other['suggested_attack'], suggested[i])
            self.assertEqual(other['avg_damage_50'], suggested[i])
            self.assertIs(other['suggestion_matches_avg'], True)
            self.assertIs(other['hp_conflict'], row['floor'] >= 5)
            self.assertIs(other['attack_conflict'], False)
            self.assertEqual(row['guide_avg_damage_50'], row['guide_boss_hp'] / 50)
        self.assertEqual([r['floor'] for r in rows if r['hp_conflict_if_wan']], [5])
        self.assertEqual(rows[-1]['guide_avg_damage_50'], 592000)


if __name__ == '__main__':
    unittest.main()
