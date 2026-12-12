"""Cross-check pet projections against the read-only historical database."""
from collections import Counter
from pathlib import Path
import sqlite3
import unittest

from tools.pet_links import build_pet_links, essence_budget, growth_budget


class PetLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        cls.db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.sections, cls.checks = build_pet_links(cls.db)

    def test_metadata_and_coverage(self):
        self.assertEqual({key:len(rows) for key,rows in self.sections.items()}, {
            "pet_levels":100, "pet_potential":9, "pet_aptitude":9, "pet_supplies":5,
            "pet_awakening":5, "pet_talents":93, "pet_techniques":100,
            "pet_feed":132, "pet_essence_trades":120,
        })
        tables = {r[0][4:] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for r in self.checks:
            self.assertIn(r["table"], tables)
            self.assertEqual(r["source"], "Android APK 1.1.6")
            self.assertTrue(r["finding"])
        self.assertEqual(len({r["table"] for r in self.checks}), 13)
        for rows in self.sections.values():
            self.assertEqual(len({r["id"] for r in rows}),len(rows))
            self.assertTrue(all(r["name"] and r["source"] == "Android APK 1.1.6" for r in rows))
        self.assertEqual(self.db.total_changes, 0)

    def test_level_gaps_caps_and_exact_integer_arithmetic(self):
        levels = self.sections["pet_levels"]
        exp = [int(r[0]) for r in self.db.execute("SELECT _Exp2 FROM apk_tablepetlevel ORDER BY _level")]
        self.assertEqual([r["exp_to_next"] for r in levels], [b-a for a,b in zip(exp,exp[1:])]+[None])
        self.assertEqual([r["exp_at_cap"] for r in self.sections["pet_potential"]], exp[19::10])
        self.assertEqual([r["minimum_potential"] for r in levels[19:21]], [1,2])
        self.assertEqual(self.sections["pet_aptitude"][2]["bounds"],
                         {"attack":[250,500], "defense":[250,500], "crit":[250,500], "hp":[750,1500]})
        result = growth_budget(self.sections, 1, 100, 1, feed_id=11489)
        self.assertEqual((result["exp_needed"],result["target_potential"],result["pills_needed"]),
                         (13845380290,9,72))
        self.assertEqual((result["quantity"],result["excess_exp"]), (5128,219710))
        self.assertEqual(growth_budget(self.sections, 100, 100, 9)["exp_needed"], 0)
        step = growth_budget(self.sections, 20, 21, 1, progress=954, feed_id=11483)
        self.assertEqual((step["pills_needed"],step["quantity"],step["excess_exp"]), (1,126,0))

    def test_exp_hypotheses_and_progress(self):
        rows = self.sections["pet_levels"]
        self.assertEqual([r["exp2_raw"] for r in rows[:3]], [0,1063,3132])
        self.assertEqual(rows[1]["per_level_to_next"], 3132)
        self.assertIsNone(rows[-1]["per_level_to_next"])
        self.assertIn("实扣待核", rows[1]["scope"])
        plan = growth_budget(self.sections, 2, 3, 1, progress=69, feed_id=11493)
        self.assertEqual(plan["basis"], "cumulative")
        self.assertEqual(plan["exp_needed"], 2000)
        alt = plan["scenarios"]["per_level"]
        self.assertEqual((alt["exp_needed"], alt["quantity"], alt["excess_exp"]), (3063,2,2937))
        self.assertEqual(plan["quantity"], 1)
        single = growth_budget(self.sections, 2, 3, 1, progress=2069, basis="per_level")
        self.assertEqual(single["exp_needed"], 1063)
        self.assertFalse(single["scenarios"]["cumulative"]["applicable"])
        with self.assertRaises(ValueError):
            growth_budget(self.sections, 2, 3, 1, progress=2069)
        with self.assertRaises(ValueError):
            growth_budget(self.sections, 2, 3, 1, progress=3132, basis="per_level")
        with self.assertRaises(ValueError):
            growth_budget(self.sections, 1, 2, 1, basis="unknown")

    def test_historical_growth_samples_distinguish_only_at_level_seven(self):
        levels = self.sections["pet_levels"]
        for lv, ordinal, progress, needed, single in ((7,3,570,26710,73140), (1,4,0,1063,1063)):
            sample = levels[lv-1]["sample"]
            self.assertEqual((sample["guide_id"], sample["ordinal"]), ("417966507004266001",ordinal))
            self.assertIsNone(sample["version"])
            self.assertEqual((sample["progress"],sample["needed"]), (progress,needed))
            self.assertEqual(sample["per_level_matches"], lv == 1)
            plan = growth_budget(self.sections, lv, lv+1, 2, progress=progress)
            self.assertEqual(plan["exp_needed"], needed-progress)
            self.assertEqual(plan["scenarios"]["per_level"]["exp_needed"], single-progress)
        self.assertEqual(sum("sample" in r for r in levels), 2)

    def test_single_level_total_and_legacy_shards(self):
        old = dict(self.sections, pet_levels=[
            {k: r[k] for k in ("cumulative_exp","exp_to_next","minimum_potential")}
            for r in self.sections["pet_levels"]])
        total, = self.db.execute("SELECT sum(CAST(_Exp2 AS INTEGER)) FROM apk_tablepetlevel "
                                 "WHERE _level BETWEEN 3 AND 100").fetchone()
        self.assertEqual(growth_budget(old, 2, 100, 1, basis="per_level")["exp_needed"], total)
        self.assertEqual(growth_budget(old, 2, 2, 1, progress=500)["exp_needed"], 0)
        for r in self.sections["pet_aptitude"]:
            self.assertEqual(r["qualifications_raw"], r["id"])
            self.assertIn("未证实", r["scope"])

    def test_bad_growth_inputs_are_not_rounded_or_clamped(self):
        for args in [(1,0,1), (2,1,1), (21,22,1), (20,21,0), (1,101,9), (1,2,1,1063),
                     (1,2,1,-1), (1,2,True), (1,2,1,0,1946), (100,100,9,1)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                growth_budget(self.sections,*args)

    def test_awakening_descriptions_and_recipe_vs_trade(self):
        yellow, dark, earth, sky, divine = self.sections["pet_awakening"]
        self.assertEqual(yellow["chance_pct_by_existing_talents"], {"0":50,"1":10,"2":3})
        self.assertEqual(divine["chance_pct_by_existing_talents"], {"0":100,"1":50,"2":20})
        self.assertEqual([r["awake4_5_raw"] for r in (sky, divine)], [[5,1],[8,3]])
        self.assertIsNone(earth["recipe"])
        for r, qty, saved, book in ((yellow,30,20,11726), (dark,60,40,12336)):
            recipe = r["recipe"]
            self.assertEqual(recipe["book_id"],book)
            self.assertEqual([(x["item_id"],x["quantity"]) for x in recipe["ingredients"]],
                             [(11613,qty),(11614,qty),(11615,qty)])
            self.assertEqual(recipe["difference_per_ingredient"],[saved]*3)
            self.assertEqual(len(r["sect_trades"]), 2)
            self.assertEqual([x["item_id"] for x in r["sect_trades"][0]["cost"]], [924,925,926])

    def test_historical_event_tokens_are_separate(self):
        for row in self.sections["pet_supplies"]:
            if row["name"] in ("妖髓丹","化妖丹"):
                self.assertEqual(row["demon_shop"]["cost"],[dict(item_id=737,name="功德",quantity=100)])
                self.assertEqual([(x["cost"][0]["item_id"],x["cost"][0]["quantity"])
                                  for x in row["historical_events"]], [(17814,1),(17896,1),(17669,50)])
            else:
                self.assertEqual(row["historical_events"],[])

    def test_percent_conflict_and_technique_units(self):
        percent = [r for r in self.sections["pet_talents"] if "description_pct" in r]
        self.assertEqual(len(percent),40)
        self.assertEqual([(r["name"],r["description_pct"],r["effect_raw"]) for r in percent
                          if r["scale_conflict"]], [("明目Ⅴ",8,100)])
        books = {r["name"]:r for r in self.sections["pet_techniques"]}
        ids = dict(self.db.execute("SELECT _ID,_MinAttack FROM apk_tableitem WHERE _Type=73"))
        self.assertEqual({r["item_id"]:r["id"] for r in books.values()},ids)
        self.assertEqual(books["天妖诀"]["effects_raw_1_to_10"], list(range(55,101,5)))
        self.assertEqual({name for name,r in books.items() if not r["step_raw"]}, {"御主","霸天诀"})
        self.assertEqual(books["怒意狂击"]["chance_raw"],10)
        self.assertEqual(books["怒意狂击"]["effects_raw_1_to_10"][0],50)
        self.assertEqual(books["兽皇诀"]["fixed_trade"]["cost"][0]["item_id"],1977)
        self.assertEqual(books["兽皇诀"]["random_pool_offer"]["item_id"],11724)
        self.assertEqual(sum("fixed_trade" in r for r in books.values()),10)

    def test_feed_and_scroll_table_links(self):
        food = self.sections["pet_feed"]
        self.assertEqual(Counter(r.get("stat") for r in food),
                         {None:12,"攻击":30,"防御":30,"暴击":30,"生命":30})
        self.assertTrue(all(r["capped_by_aptitude"] for r in food if r["kind"] == "心血"))
        records = self.sections["pet_essence_trades"]
        scroll = {i:(g,fx) for i,g,fx in self.db.execute("SELECT _ItemiD,_Group,_Effect FROM apk_tablewanyaotu")}
        for r in records:
            link = r["wanyaotu"]
            self.assertEqual(link["item_id"],r["grades"]["天品"]["item_id"])
            self.assertEqual(scroll[link["item_id"]], (r["world_id"],f'{link["effect_code_raw"]},{link["value_raw"]};'))
            self.assertEqual([r["grades"][g+"品"]["combined_chance_pct"] for g in "天地玄黄"],[30,50,70,100])

    def test_essence_budget_respects_each_trade_limit(self):
        monkey = self.sections["pet_essence_trades"][0]
        enough = essence_budget(monkey, 1, {"地品":2,"玄品":2,"黄品":2})
        self.assertEqual(enough["trades"], {"天品":1,"地品":0,"玄品":0})
        self.assertEqual(enough["missing_yellow"],0)
        self.assertFalse(enough["above_configured_limit"])
        via_yellow = essence_budget(monkey, 1, {})
        self.assertEqual(via_yellow["trades"], {"天品":1,"地品":2,"玄品":8})
        self.assertEqual(via_yellow["missing_yellow"],26)
        self.assertEqual(via_yellow["above_configured_limit"], {"玄品":5})
        self.assertEqual(essence_budget(monkey,1,{"天品":1})["missing_yellow"],0)
        for invalid in ({"黄品":-1}, {"玄品":False}, {"神品":2}):
            with self.assertRaises(ValueError):
                essence_budget(monkey,1,invalid)


if __name__ == "__main__":
    unittest.main()
