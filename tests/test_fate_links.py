"""Checks on the historical reincarnation records and conditional budgets."""
from collections import Counter
from pathlib import Path
import sqlite3
import unittest

from tools.fate_links import build_fate_links, karma_group, life_stage, milestone_budget, seal_budget


class FateLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        uri = (Path(__file__).resolve().parents[1]/"凡人传说.sqlite3").as_uri()+"?mode=ro"
        cls.db = sqlite3.connect(uri,uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.s,cls.audit = build_fate_links(cls.db)

    def test_all_16_tables_and_exchange_crosscheck(self):
        expected = set("""fruitlines fruitrulebody reincarnationcountry reincarnationjob reincarnationevent
            reincarnationdeathevent sanshengqingyuan sanshengstoneicon sanshengstonename sanshengstonesurname
            spiritwish spiritwishachieve strengthenheart wangxiangtainpcname wangxiangtaiyinguo washbody
            mengpotreasure""".split())
        self.assertEqual({c["table"].removeprefix("tablehell") for c in self.audit},expected)
        self.assertEqual(len(self.audit),17)
        self.assertEqual(sum(map(len,self.s.values())),327)
        for key,rows in self.s.items():
            self.assertTrue(key.startswith("fate_"))
            self.assertTrue(all(x["name"] and x["source"]=="Android APK 1.1.6" for x in rows))
        self.assertEqual(self.db.total_changes,0)

    def test_fruit_slots_and_powers(self):
        flat = {(r["dao"],r["grade"],slot):key for r in self.s["fate_fruits"]
                for slot,key in enumerate(r["line_ids_by_slot"],1)}
        self.assertEqual(len(flat),540)
        self.assertEqual(flat,{(dao,grade,slot):i for dao,grade,slot,i in self.db.execute(
            "SELECT _DId,_Grade,_DIp,_ID FROM apk_tablehellfruitlines")})
        self.assertEqual(flat[5,1,1],19)
        self.assertEqual(flat[4,1,1],28)
        self.assertEqual([len(r["countries"]) for r in self.s["fate_worlds"]],[40,40,30,21,44,30])
        for w in self.s["fate_worlds"]:
            self.assertEqual(w["power_id"],16175+w["id"])
            self.assertEqual(len(w["achievement_ids"]),6)
            self.assertEqual([x["sex_raw"] for x in w["icons"]],[1,2])

    def test_milestone_window_skips_previously_reached_tiers(self):
        full = milestone_budget(self.s,2,0,500)
        self.assertEqual((full["power_total"],full["truth_total"]),(17500,7700))
        partial = milestone_budget(self.s,3,30,100)
        self.assertEqual(partial["thresholds"],[50,100])
        self.assertEqual((partial["power"],partial["power_total"],partial["truth_total"]),("鬼界之力",4500,2000))
        self.assertEqual(milestone_budget(self.s,1,500,501)["thresholds"],[])
        self.assertEqual(milestone_budget(self.s,4,0,10)["open_raw"],0)
        for args in [(True,0,10),(7,0,5),(1,-1,10),(1,50,30)]:
            with self.assertRaises(ValueError):
                milestone_budget(self.s,*args)

    def test_job_gaps_and_death_columns(self):
        self.assertEqual(life_stage(self.s,1,16)["label"],"少年")
        self.assertEqual(life_stage(self.s,14,1)["id"],85)
        self.assertEqual(life_stage(self.s,15,300)["id"],96)
        self.assertEqual([n for n in range(1,301) if life_stage(self.s,9,n) is None],
                         [16,17,31,32,52,53,106,107,196,197])
        all_stages = [r for job in self.s["fate_jobs"] for r in job["stages"]]
        self.assertEqual(len(all_stages),90)
        self.assertEqual(sum(r["death_row"] is not None for r in all_stages),30)
        self.assertEqual(sum(len(r["death_columns"]) for r in all_stages),66)
        self.assertEqual(sum(1 not in r["event_columns"] for r in all_stages),22)
        self.assertEqual(life_stage(self.s,7,1)["death_columns"],[])
        with self.assertRaises(ValueError):
            life_stage(self.s,0,1)

    def test_wishes_are_joined_by_realm_and_name(self):
        wishes = {r["id"]:r for r in self.s["fate_wishes"]}
        self.assertEqual(len(wishes),200)
        self.assertEqual(Counter(r["kind"] for r in wishes.values()),{"冤屈在身":88,"遗愿未了":112})
        self.assertEqual(wishes[1001]["country_name"],"西楚国境")
        self.assertEqual(wishes[1001]["country_id"],41)
        self.assertEqual([k for k,r in wishes.items() if not r["country_id"]],[2006,2013,2044])
        self.assertEqual(wishes[2006]["place_text"],"流霜鬼国")
        self.assertEqual((wishes[2066]["world"],wishes[2066]["world_text"]),("饿鬼道","人间道"))
        self.assertEqual(wishes[2066]["country_name"],"太幽鬼国")
        self.assertEqual(wishes[2079]["review"],["回访台词用字有别"])

    def test_all_nets_roundtrip_without_using_name_ids(self):
        self.assertEqual(sum(x["group_count"] for x in self.s["fate_karma"]),335)
        for key,raw in self.db.execute("SELECT _ID,_Net FROM apk_tablehellwangxiangtaiyinguo"):
            self.assertEqual(karma_group(self.s,key),[int(x) for x in raw.rstrip(",").split(",")])
        for invalid in (None,True,0,1453):
            with self.assertRaises(ValueError):
                karma_group(self.s,invalid)
        pools = self.s["fate_name_pools"]
        self.assertEqual([p["count"] for p in pools],[127,600,300,300])
        self.assertEqual(set(pools[1]["shared_text"]),{"清歌","知秋"})
        self.assertEqual([x["count"] for x in self.s["fate_relationships"]],[100,80,70,60,50,50,40,30,15,5])

    def test_cultivation_grades_and_item_text_conflict(self):
        for t in ("strengthenheart","washbody"):
            stages = [r for r in self.s["fate_tiers"] if r["table"]=="tablehell"+t]
            bounds = [(r["first_id"],r["last_id"]) for r in stages]
            self.assertEqual(bounds,[(1,1)]+[(i*27+2,i*27+28) for i in range(10)])
            item = stages[0]["item_text"]
            self.assertEqual(item["name"],"因果" if t=="strengthenheart" else "情缘")
            self.assertIn("情缘之力" if t=="strengthenheart" else "因果之力",item["description"])
        book = self.s["fate_resources"][0]
        self.assertEqual((book["trial"],book["currency"],book["exchange_drops"]),(115,"玄天灵液",35))

    def test_seal_budget_against_exhaustive_trade_combinations(self):
        for used in [(0,0,0),(25,0,0),(12,3,4),(0,0,5)]:
            direct,pills,private = used
            for target in range(57):
                options = [(500*d+3000*p,p,d) for d in range(26-direct)
                           for p in range(6-max(pills,private)) if d+6*p>=target]
                result = seal_budget(self.s,target,*used)
                if options:
                    self.assertEqual((result["virtue_cost"],result["pills_exchanged"],result["direct_seals"]),
                                     min(options))
                else:
                    self.assertIsNone(result)
        for args in [(1,26),(1,0,6),(1,0,0,6),(-1,),(False,)]:
            with self.assertRaises(ValueError):
                seal_budget(self.s,*args)


if __name__ == "__main__":
    unittest.main()
