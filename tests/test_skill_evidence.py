from collections import Counter
import json
from pathlib import Path
import sqlite3
import unittest

from tools.planner import Catalog, evaluate, plan_actions, skill_steps


class BookProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(__file__).resolve().parents[1]
        cls.cat=Catalog()
        cls.skills=cls.cat.named("skill_upgrades")
        cls.db=sqlite3.connect((cls.root/"凡人传说.sqlite3").as_uri()+"?mode=ro",uri=True)
        cls.addClassCleanup(cls.db.close)

    def test_each_reverse_link(self):
        sources=Counter()
        for row in self.skills.values():
            alt=row.get("book_candidate")
            if alt is None:
                continue
            name=row["name"]
            found,=self.db.execute("""SELECT _ID,_Name,_Desc FROM apk_tableitem WHERE
                _Type=40 AND _Use=1 AND _MinAttack=?""",(row["id"],))
            self.assertEqual((alt["item_id"],alt["item_name"]),found[:2])
            self.assertIn(f"《{name}》",found[2])
            self.assertIn("基础效果为："+str(alt["base"])+"点",found[2])
            self.assertIsNone(row["base"])
            self.assertIn("book_id",skill_steps(row,{"level":7})[1])
            data,_=skill_steps(row,{"level":7,"book_id":found[0],"root_percent":0})
            self.assertEqual([r["gain"] for r in data],[{row["effect"].replace("增加","").replace("提高",""):alt["base"]}]*3)
            sources[found[0]==row["item_id"]]+=1
        self.assertEqual(sources,{False:48,True:8})

    def test_unresolved_titles_never_gain(self):
        conflict=[row for row in self.skills.values() if "unresolved_book" in row]
        self.assertEqual({r["id"] for r in conflict},{426,834,1075,1349})
        for row in conflict:
            self.assertIsNone(row["base"])
            self.assertIn("冲突",skill_steps(row,{"level":7})[1])
            with self.assertRaises(ValueError):
                skill_steps(row,{"level":7,"book_id":row["item_id"]})
        self.assertEqual(self.skills["金鳌真诀"]["unresolved_book"]["description_titles"],["金鳌真诀","绝尘真诀"])

    def test_forward_key_not_accepted(self):
        row=self.skills["乙巳心法"]
        with self.assertRaises(ValueError):
            skill_steps(row,dict(level=7,book_id=row["item_id"],root_percent=420))
        self.assertEqual(row["book_candidate"]["item_id"],16569)
        self.assertEqual(self.skills["万佛心法"]["book_candidate"]["base"],79)

    def test_rounding_scenario_propagates_to_planner(self):
        for mode,value in (("float32",233),("decimal",234)):
            params=dict(level=7,target=8,seconds_per_cost=10,root_percent=420,rounding=mode)
            out=evaluate(dict(goal="防御",skills={"灵寂心法":params},horizons=[1]),self.cat)
            row=out["skill_steps"]["灵寂心法"][0]
            self.assertEqual(row["gain_scenarios"],dict(float32=233,decimal=234))
            self.assertEqual(row["gain"],{"防御":value})
            self.assertEqual(out["horizons"][1]["selected"]["gains"]["防御"],value)

    def test_synthetic_merit(self):
        request=json.loads((self.root/"research/金仙前联算示例.json").read_text(encoding="utf8"))
        r=plan_actions(request,self.cat)["merit_switch"]
        self.assertEqual(r["current"]["settlements_to_target"],143)
        rows={c["task_id"]:c for c in r["candidates"]}
        self.assertEqual(rows[2126]["delta_per_settlement"],0)
        self.assertEqual(rows[2189]["delta_window_merit"],-6)
        self.assertIsNone(rows[2193]["window_merit"])
        self.assertEqual(rows[2195]["settlements_to_target"],100)
