"""Independent SQL and path checks for the historical relic projections."""
from collections import Counter, defaultdict
from pathlib import Path
import sqlite3
import unittest

from tools.ruin_links import build_ruin_links, tianyuan_path


class RuinLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        cls.db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.all, cls.checks = build_ruin_links(cls.db)
        cls.data = {k.removeprefix("ruin_deep_"):v for k,v in cls.all.items()}

    def test_evidence_and_coverage(self):
        self.assertEqual(len(self.checks),20)
        self.assertEqual(len(self.all),17)
        self.assertEqual(sum(map(len,self.all.values())),799)
        tables = {r[0][4:] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for r in self.checks:
            self.assertIn(r["table"],tables)
            self.assertEqual(r["source"],"Android APK 1.1.6")
            self.assertTrue(r["finding"])
        for k,v in self.all.items():
            self.assertTrue(k.startswith("ruin_deep_"))
            self.assertEqual(len({r["id"] for r in v}),len(v))
            self.assertTrue(all(r["name"] and r["source"]=="Android APK 1.1.6" for r in v))
        self.assertEqual(self.db.total_changes,0)

    def test_global_and_local_indexes_and_distinct_map_keys(self):
        routes = self.data["cave_routes"]
        self.assertEqual([len(r["steps"]) for r in routes],[51,57,59,66,74])
        self.assertEqual([r["map_id"] for r in routes],[2001,2002,2003,2004,2005])
        self.assertEqual([r["steps"][0]["global_index"] for r in routes],[1,52,109,168,234])
        local = {(m,s):i for i,m,s in self.db.execute("SELECT _Index,_MapID,_index_2 FROM apk_tablesecretrelic")}
        for r in routes:
            self.assertEqual([s["step"] for s in r["steps"]],list(range(1,len(r["steps"])+1)))
            self.assertEqual(r["steps"][-1]["action"],"离开")
            for s in r["steps"]:
                self.assertEqual(local[r["id"],s["step"]],s["global_index"])
        self.assertEqual(len({r["map_id"] for r in self.data["places"]}),72)
        self.assertEqual([(r["realm"],r["preposition_name"]) for r in self.data["places"][:2]],
                         [("筑基1阶","地肺山北域"),("金丹1阶","盖竹山北域")])

    def test_battles_and_formations_never_become_loot(self):
        first,_,_,fourth,fifth = self.data["cave_routes"]
        self.assertEqual(first["steps"][1]["opponents"],[{"npc_id":290,"name":"富贵居傀儡"}])
        self.assertEqual([n["npc_id"] for n in fourth["steps"][8]["opponents"]],[291]*3)
        self.assertEqual((fourth["steps"][3]["formation"],fifth["steps"][3]["formation"]),("风雷阵","五行迷阵"))
        loot = self.data["cave_rewards"]
        self.assertEqual(sum(len(x["occurrences"]) for x in loot),135)
        # The same numeric IDs occur in another step as valid wine rewards.
        self.assertEqual([(r["relic_map_id"],r["name"],r["occurrences"]) for r in loot
                          if r["item_id"] in (290,291)],
                         [(3,"清元灵酒",[dict(step=55,quantity=3)]),(4,"赤灵醉",[dict(step=61,quantity=1)])])
        self.assertEqual({r["name"]:r["quantity"] for r in loot if r["relic_map_id"]==1 and r["item_id"] in (37,55)},
                         {"极品灵石":7,"灵草":2000})
        totals = Counter()
        for key,raw in self.db.execute("SELECT _MapID,_itemid FROM apk_tablesecretrelic WHERE _Type=1 AND _itemid<>''"):
            item,n = map(int,raw.strip(";").split(","))
            totals[key,item] += n
        self.assertEqual({(r["relic_map_id"],r["item_id"]):r["quantity"] for r in loot},totals)

    def test_insights_link_to_skills_instead_of_equally_numbered_items(self):
        insights = self.data["insights"]
        self.assertEqual(len(insights),24)
        self.assertEqual([(x["item_id"],x["skill"]) for x in insights[:5]],
                         [(107,"富贵诀"),(108,"金鳌真诀"),(109,"妖人心法"),(110,"黑风遁术"),(21,"暮雪秘诀")])
        first = insights[0]
        self.assertEqual((first["skill_id"],first["book_item_id"]),(425,2425))
        self.assertEqual(self.db.execute("SELECT _Name FROM apk_tableitem WHERE _ID=425").fetchone()[0],"陈靖如传")
        for c in self.data["cave_routes"]:
            self.assertEqual(c["steps"][-2]["item_id"],c["insight_item_id"])

    def test_same_drawing_code_different_arrays(self):
        rows = self.data["practice_arrays"]
        collisions = [(r["id"],r["drawing_id"],r["stat"]) for r in rows if r["drawing_min_attack_raw"]==91]
        self.assertEqual(collisions,[(90,1693,"暴击"),(91,13344,"攻击")])
        self.assertEqual(Counter(r["drawing_min_attack_raw"]-r["id"] for r in rows),{1:90,0:45})
        self.assertEqual([r["reduction_minutes"] for r in self.data["break_charms"]],[15,30,45,60,90,150,300,450,750])
        self.assertEqual([x["sum_2_to_10_raw"] for x in self.data["break_spells"]],[450+i*9 for i in range(18)])

    def test_tianyuan_all_nodes_and_shortest_route(self):
        graph = {i:set(map(int,s.rstrip(";").split(","))) for i,s in self.db.execute("SELECT * FROM apk_tabletianyuannearpos")}
        self.assertEqual(len(graph),140)
        self.assertEqual(sum(map(len,graph.values())),740)
        for node,neighbors in graph.items():
            self.assertTrue(all(node in graph[n] for n in neighbors))
        # Independent breadth layers establish the shortest distance and connectivity.
        seen = set()
        layer = {1}
        distance = {}
        while layer:
            seen |= layer
            distance.update({n:len(set(distance.values())) for n in layer})
            layer = set().union(*(graph[n] for n in layer))-seen
        self.assertEqual(seen,set(graph))
        self.assertEqual(distance[140],16)
        for node,d in distance.items():
            r = tianyuan_path(self.all,1,1,node)
            self.assertEqual(r["links"],d)
            self.assertTrue(all(b in graph[a] for a,b in zip(r["path"],r["path"][1:])))
        self.assertIsNone(tianyuan_path(self.all,1,1,140,avoid=graph[1]))
        for args in [(0,1,2), (1,True,2), (1,1,141), (1,1,140,[140])]:
            with self.assertRaises(ValueError):
                tianyuan_path(self.all,*args)

    def test_tianyuan_map_ids_and_site_ids(self):
        marks = defaultdict(dict)
        for world,node,event in self.db.execute("SELECT _Map,_Route,_Sjian FROM apk_tabletianyuanmaproad WHERE _Sjian<>0"):
            marks[world][node]=event
        self.assertEqual(len(marks),9)
        for world in self.data["tianyuan_maps"]:
            self.assertEqual({r["node"]:r["sjian_raw"] for r in world["marked_nodes"]},marks[world["id"]])
        for r in self.data["tianyuan_sites"]:
            self.assertEqual({p["map_id"] for p in r["positions"]},{r["map_id"]})
            self.assertEqual((r["positions"][0]["name"],r["positions"][-1]["name"]),("外围","核心位"))
        self.assertEqual(self.data["tianyuan_sites"][0]["name"],"丹阳地字道境")
        self.assertEqual(self.data["tianyuan_vaults"][0]["name"],"丹阳人级古藏")
        self.assertEqual([r["item_id"] for r in self.data["tianyuan_flags"]],[17725,17726,17723,17722,17724])

    def test_taixu_event_order_is_not_a_drop_rate(self):
        self.assertEqual([r["map_id"] for r in self.data["illusions"]],[2066,2067,2068,2072])
        for r in self.data["illusions"]:
            self.assertEqual({x["kind"]:x["count"] for x in r["events"]},{"一无所获":20,"守卫":60,"秘境":20})
        seq = self.data["taixu_orders"]
        self.assertEqual([r["event_ids"].count(1) for r in seq],[63,69,69,65,65])
        self.assertEqual([r["event_ids"][-1] for r in seq],[21]*5)
        events = self.data["taixu_events"]
        self.assertEqual(sum(r["occurrences"] for r in events),500)
        self.assertEqual([r["name"] for r in events if not r["occurrences"]],["太虚之地·先天之地"])
        self.assertEqual([r["name"] for r in events if r["reward_hint"]],
                         ["太虚之地·残缺大陆","太虚之地·先天神山","太虚之地·道庭废墟"])
        for r in self.data["taixu_lands"]:
            self.assertEqual(r["special_ids"],[x["item_id"] for x in r["display"][:2]])


if __name__ == "__main__":
    unittest.main()
