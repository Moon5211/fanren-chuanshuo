"""Cross-check the product descriptions against both historic wine charts."""
import json
from pathlib import Path
import sqlite3
import unittest

from tools.decision_data import _wine_effect, assemble


ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("duration_game_years", "speed", "attack", "dodge", "crit")


class WineEffects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        rows = assemble(cls.db)[0]["wine_costs"]
        cls.wines = {row["name"]: row for row in rows}
        cls.row_count = len(rows)
        basic = json.loads((ROOT / "research/wine_table.json").read_text(encoding="utf-8"))
        extra = json.loads((ROOT / "research/round5_extra_maps.json").read_text(encoding="utf-8"))
        page = next(p for p in extra if p["guide_id"] == "676554726136876456" and p["ordinal"] == 4)
        cls.normal = {r["name"]: r for r in basic["records"]}
        cls.premium = {r["name"]: r for r in page["records"]}

    def test_exchange_only_row_not_upgraded(self):
        self.assertEqual((self.row_count, len(self.wines)), (18, 18))
        self.assertEqual(self.wines.keys(), self.premium.keys())
        self.assertEqual(self.normal.keys() - self.wines.keys(), {"轮回酒"})
        self.assertEqual(self.db.execute(
            "SELECT count(*) FROM apk_tablehellmengpotreasure WHERE _ItemID='16064,1;'"
        ).fetchone()[0], 10)
        self.assertNotIn(16064, {w[k]["item_id"] for w in self.wines.values() for k in ("normal", "premium")})

    def test_real_formula_links_and_cost_units(self):
        for src in self.db.execute("""SELECT w._Name,w._Reward1,w._Reward4,w._LinCost,
                a._Desc,a._Level,b._Level,l._Name FROM apk_tablewineformula w
                JOIN apk_tableitem a ON a._ID=w._Reward1 JOIN apk_tableitem b ON b._ID=w._Reward4
                JOIN apk_tablelevel l ON l._level=a._Level"""):
            name, ordinary, premium, energy, desc, base_level, premium_level, realm = src
            with self.subTest(name=name):
                row = self.wines[name]
                self.assertEqual((row["normal"]["item_id"], row["premium"]["item_id"]), (ordinary, premium))
                self.assertEqual((row["effect"], row["premium_variant"]), (desc, name + "（仙品）"))
                self.assertEqual((row["drink_level_id"], row["drink_realm"]), (base_level, realm))
                self.assertEqual(base_level, premium_level)
                self.assertEqual(row["ingredients"]["灵液"], self.normal[name]["liquid"])
                self.assertNotIn("玄天灵液", row["ingredients"])
                self.assertNotIn("灵力", row["ingredients"])
                self.assertEqual((row["lin_cost_raw"], row["premium_energy"]), (energy, self.premium[name]["energy"]))
                self.assertIn("tableitem", row["source"])
                self.assertEqual(set(row["image_comparison"]), {"11", "49"})

    def test_all_effects_match_charts_and_deltas(self):
        for name, row in self.wines.items():
            with self.subTest(name=name):
                a, b = self.normal[name], self.premium[name]
                base = [a["duration_game_years"], a["practice_bonus"], a["attack"], a["dodge"], a["crit"]]
                enhanced = [b["years"], b["speed"], b["attack"], b["dodge"], b["crit"]]
                self.assertEqual([row["normal"][k] for k in FIELDS], base)
                self.assertEqual([row["premium"][k] for k in FIELDS], enhanced)
                self.assertEqual(enhanced, [v * f for v, f in zip(base, (1, 3, 2, 2, 2))])
                self.assertEqual(row["premium_gain"], {k: y - x for k, x, y in zip(FIELDS, base, enhanced)})
                self.assertIn("结束后", row["effect_timing"])

    def test_parse_description_without_assuming_a_multiplier(self):
        text = "使用后8年内修炼速度提高7点，修炼加速效果结束后，提高自身机缘属性攻击2点，闪避3点，暴击4点。金仙6阶方可饮用。"
        parsed = _wine_effect(1, "示例", text)
        self.assertEqual([parsed[k] for k in FIELDS], [8, 7, 2, 3, 4])
        with self.assertRaises(ValueError):
            _wine_effect(1, "缺少闪避", text.replace("闪避3点，", ""))
