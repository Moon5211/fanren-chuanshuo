"""Regression checks for image/APK joins and conservative map routes."""
import hashlib
import itertools
import json
import sqlite3
import re
import unittest
from collections import Counter
from contextlib import closing

from tools.round5_maps import (
    ROOT, REVIEWED_TABLES, decode_place, map_indexes, query_route, shortest_walk, shortest_path,
    ring_budget, spell_budget, treasure_details,
)


class MapEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = {r['source_image']: r for r in json.loads(
            (ROOT/'research/round5_maps.json').read_text(encoding='utf-8'))}
        with closing(sqlite3.connect((ROOT/'凡人传说.sqlite3').as_uri()+'?mode=ro', uri=True)) as db:
            cls.data = map_indexes(db)
            cls.tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    def test_source_and_audit(self):
        self.assertEqual(set(self.images), {2,12,18,19,20,21,43,44,45})
        for image, table in self.images.items():
            self.assertEqual(table['review'],'完整结构化')
            self.assertFalse(table['unresolved_regions'])
            self.assertEqual(hashlib.sha256((ROOT/f'images/{image:02d}.jpg').read_bytes()).hexdigest(),
                             table['source_sha256'])
        self.assertEqual(len({t['table'] for t in REVIEWED_TABLES}),len(REVIEWED_TABLES))
        self.assertTrue(all('apk_'+t['table'] in self.tables for t in REVIEWED_TABLES))

    def test_place_codec(self):
        names = {1043:'梵度天南域'}
        for index, text in [(1,'甲子'),(10,'癸子'),(11,'甲丑'),(66,'己午'),(120,'癸亥')]:
            self.assertEqual(decode_place(f'1043,{index};',names), '梵度天南域'+text+'域')
        for index in (0,121):
            with self.assertRaises(ValueError):
                decode_place(f'1043,{index};', names)

    def test_field_disagreements_are_preserved(self):
        records = self.data['spirit_field_comparison']
        self.assertEqual(Counter(r['comparison'] for r in records),
                         {'两表一致':1650,'仅原图':16,'仅APK':19,'列位吻合但括注矛盾':1})
        self.assertEqual([len(self.images[n]['records']) for n in [43,44,45]],[820,472,375])
        self.assertEqual(len(self.images[44]['blank_cells']),3)
        self.assertEqual(Counter(r['element'] for r in records if 'apk_id' in r),dict.fromkeys('金木水火土',334))
        self.assertEqual({int(r['place_raw'].strip(';').split(',')[1]) for r in records
                          if r['comparison']=='两表一致'},set(range(1,121)))
        odd, = [r for r in records if r.get('annotation')]
        self.assertEqual((odd['location'],odd['element'],odd['annotation']),('元载天西域癸巳域','火','水'))
        guide, = [r for r in records if r['location']=='太明天南域丁巳域' and r['element']=='金']
        self.assertEqual(guide['comparison'],'仅原图')
        self.assertEqual(len(self.data['spirit_field_rewards']),90)
        item, = [r for r in self.data['spirit_field_rewards'] if r['element']=='木' and r['grade_candidate']==1]
        self.assertEqual((item['reward1'][0]['name'],item['reward2'][0]['quantity']),('灵草',8000))

    def test_nine_ruins(self):
        sites = self.data['ruin_sites']
        self.assertEqual([r['star'] for r in sites],list(range(1,10)))
        self.assertTrue(all(r['same_location'] and r['same_cost'] for r in sites))
        nodes = self.data['ruin_nodes']
        self.assertEqual(len(nodes),450)
        self.assertEqual(sum(r['entry'] for r in nodes),9)
        self.assertEqual(sum(bool(r['label']) for r in nodes),72)
        self.assertTrue(all(r['same_label'] and r['from_entry'][0]==3 for r in nodes))
        prizes = self.data['ruin_reward_groups']
        self.assertEqual(len(prizes),63)
        self.assertEqual(sum(len(r['items']) for r in prizes),387)
        self.assertFalse(any(r['place_type']==6 for r in prizes))
        route = query_route('遗址','清玄宗',['讲道堂','炼器室'],read=self.data.get)
        self.assertEqual((route['entrance'],route['targets'],route['hops']),('荣华天西域乙辰域',[15,37],8))
        self.assertEqual(route['coordinates'][0],[10,3])

    def test_stars_and_disputed_crit(self):
        sites = self.data['attribute_sites']
        self.assertEqual(len(sites),108)
        conflict, = [r for r in sites if not r['same_points']]
        self.assertEqual((conflict['location'],conflict['points'],conflict['apk_points']),
                         ('白虎天南域己申域',300,800))
        site, = [r for r in sites if r.get('field_id')==54]
        self.assertEqual((site['star'],site['stat']),(3,'暴击'))
        self.assertTrue(all(r.get('first_only',True) for r in sites))
        self.assertEqual(sum(r.get('life_multiplier',0)==3 and r['stat']=='生命' for r in sites),9)

    def test_tianxuan_directed_edges(self):
        nodes = self.data['tianxuan_nodes']
        self.assertEqual(len(nodes),87)
        self.assertTrue(all(r['has_matching_marker'] for r in nodes))
        self.assertEqual(sum(len(r['raw_neighbors'])-len(r['neighbors']) for r in nodes),6)
        self.assertEqual(Counter((r['floor'],r['skill']) for r in nodes if r['skill']),
                         {(f,s):3 for f in (1,2,3) for s in ('心法','攻诀','身法','遁术','真诀')})
        self.assertEqual({i for r in nodes for i in r.get('event_ids',[])},set(range(1,61)))
        self.assertEqual([r['guardian_names'] for r in nodes if 'guardian_names' in r],
                         [['天玄秘境二层守卫'],['天玄秘境三层守卫']])
        walk = query_route('天玄','3',['身法'],read=self.data.get)
        self.assertEqual(walk['targets'],[70,72,73])
        self.assertEqual(walk['coordinates'][0],[1,1])

    def test_map_walks(self):
        paths = self.data['map_walks']
        self.assertEqual(len(paths),12)
        for route in paths:
            if 'floor' in route:
                nodes = [r for r in self.data['tianxuan_nodes'] if r['floor']==route['floor']]
                count = 15
            else:
                nodes = [r for r in self.data['ruin_nodes'] if r['sect']+'秘境'==route['name']]
                count = 8
            self.assertEqual(len(route['targets']),count)
            self.assertTrue(set(route['targets']).issubset(route['node_ids']))
            self.assertEqual(len(route['node_ids']),route['hops']+1)
            graph = {r['node_id']:r['neighbors'] for r in nodes}
            for a,b in itertools.pairwise(route['node_ids']):
                self.assertIn(b,graph[a])
                self.assertIn(a,graph[b])

    def test_shortest_walk_against_permutation(self):
        graph = {1:[2,4],2:[1,3],3:[2,4],4:[1,3,5],5:[4],6:[]}
        goals = [2,3,5]
        path = shortest_walk(graph,1,goals,finish=1)
        optimum = min(sum(len(shortest_path(graph,a,b))-1
                          for a,b in itertools.pairwise((1,*order,1)))
                      for order in itertools.permutations(goals))
        self.assertEqual(len(path)-1,optimum)
        self.assertIsNone(shortest_walk(graph,1,[6]))
        with self.assertRaises(ValueError):
            shortest_walk(graph,1,[9])
        with self.assertRaises(ValueError):
            query_route('遗址','未知宗门',[],read=self.data.get)

    def test_mortal_rewards(self):
        maps = self.data['mortal_encounters']
        self.assertEqual(len(maps),40)
        for row in maps:
            self.assertEqual({r['apk_event_table'] for r in row['routes']},
                             {'tablemapexploreevent1','tablemapexploreevent2','tablemapexploreevent3'})
        self.assertEqual(maps[-1]['inferred_guide_health'],80500*25)
        stones = [r for m in maps for r in m['routes'] if 'guide_stones' in r]
        self.assertEqual([r['guide_stones'] for r in stones],[1000,5000,10000])
        self.assertTrue(all(r['guide_stones']==r['apk_total_stones'] for r in stones))
        wine, = [r for m in maps for r in m['routes'] if r['guide_label']=='青元灵酒*2']
        self.assertEqual(wine['apk_name'],'清元灵酒')

    def test_kunlun_images(self):
        extra = json.loads((ROOT/'research/round5_extra_maps.json').read_text(encoding='utf-8'))
        pages = {r['ordinal']:r for r in extra if r['guide_id']=='661991362199030975'}
        self.assertEqual(set(pages),set(range(1,19)))
        for image in pages.values():
            self.assertEqual(image['review']=='完整结构化',not image['unresolved_regions'])
            self.assertTrue(image['records'] and image['image_review'])
            self.assertEqual(hashlib.sha256((ROOT/image['file']).read_bytes()).hexdigest(),image['sha256'])
        conflict = [pages[n]['entry']['excluded_if_both']['cultivation_years_above'] for n in (2,6)]
        self.assertEqual(conflict,[200000,100000])

    def test_kunlun_entry_is_not_first_boss(self):
        floors = self.data['kunlun_floors']
        self.assertEqual([r['floor'] for r in floors],list(range(1,10)))
        self.assertEqual(floors[0]['guide_entry'],'大乘')
        self.assertIsNone(floors[0]['npc_id_by_name'])
        self.assertIsNone(floors[0]['required_realm'])
        self.assertEqual(floors[0]['guide_boss_attack'],180000)
        self.assertEqual(floors[1]['required_realm'],'洞真1阶')
        self.assertTrue(floors[6]['selector_agrees'])
        self.assertEqual([x['npc_id_by_name'] for x in floors[1:]],list(range(5981,5989)))
        self.assertEqual([x['floor'] for x in floors if x['hp_conflict_if_wan']],[5])
        self.assertEqual(floors[4]['guide_boss_hp'],18400000)
        self.assertEqual(floors[4]['guide_setup']['boss_health'],1850)

    def test_kunlun_spells_and_queue(self):
        spells = self.data['kunlun_spells']
        self.assertEqual(len(spells),9)
        self.assertEqual([s['learn_points'] for s in spells],list(range(3,28,3)))
        self.assertTrue(all(all(s['matches_image'].values()) for s in spells))
        self.assertEqual([s['full_cost']['仙源气'] for s in spells],
                         [6000,9000,12000,15000,18000,21000,24000,30000,36000])
        for s in spells:
            self.assertEqual(s['training_points'],120)
            self.assertEqual(len(s['damage_by_rank']),10)
            self.assertEqual(s['full_cost']['灵石'],100*s['full_cost']['仙源气'])
        self.assertEqual(spells[0]['rank_costs'][2]['years_candidate'],1.2)
        self.assertEqual(spells[4]['rank_costs'][7]['years_candidate'],72)
        self.assertEqual(spell_budget(spells,'元仙',3)['remaining_cost'],{'灵石':585000,'仙源气':5850})
        self.assertEqual(spell_budget(spells,'霸仙秘术',0,5)['events_left_best_case'],8)
        self.assertIsNone(spell_budget(spells,'9',0)['events_left_best_case'])
        with self.assertRaises(ValueError):
            spell_budget(spells,'元仙',1,0)
        with self.assertRaises(ValueError):
            spell_budget(spells,'元仙',121)

    def test_kunlun_exchange_and_upgrades(self):
        shop = self.data['kunlun_exchange']
        self.assertEqual(len(shop),27)
        self.assertTrue(all(s['output_name_matches'] for s in shop))
        self.assertEqual([r['image_16_matches'] for r in shop],[True]*8+[None]*19)
        rings = self.data['kunlun_rings']
        self.assertEqual(len(rings),10)
        self.assertTrue(rings[0]['image_18_matches'] and rings[-1]['image_18_matches'])
        from_scratch = ring_budget(rings,-1,9)
        self.assertEqual(from_scratch['needed'],{'天灵砂':2700,'地元砂':2700,'仙源气':17200})
        self.assertEqual(from_scratch['base_attack_delta_bounds'],[12800,13900])
        step = ring_budget(rings,0,1)
        self.assertEqual(step['needed'],{'天灵砂':100,'地元砂':100,'仙源气':1000})
        self.assertEqual(step['base_attack_delta_bounds'],[0,1800])
        self.assertEqual(step['health_added'],900)
        self.assertEqual(ring_budget(rings,5,5)['base_attack_delta_bounds'],[0,0])
        with self.assertRaises(ValueError):
            ring_budget(rings,1,0)
        with self.assertRaises(ValueError):
            ring_budget(rings,-1,-1)

    def test_kunlun_sword_conflicts(self):
        swords = self.data['kunlun_swords']
        self.assertEqual(len(swords),12)
        self.assertEqual([r['item_id'] for r in swords if r['trigger_name_conflict']],[7369,7417,7429])
        thunder, = [r for r in swords if r['damage_conflict']]
        self.assertEqual(thunder['name'],'九龙雷元剑【七品】')
        self.assertEqual([thunder[k] for k in ('weapon_damage','item_desc_damage','image_17_damage')],
                         [13896,13940,13940])
        self.assertTrue(all(s['item_desc_element']==s['element'] for s in swords))

    def test_kunlun_nodes_are_not_fixed_events(self):
        nodes = self.data['kunlun_nodes']
        self.assertEqual(len(nodes),133)
        self.assertEqual(Counter(r['dist_if_start_zero'] for r in nodes),
                         Counter({0:1,1:6,2:12,3:18,4:24,5:30,6:30,7:12}))
        self.assertEqual(sum(len(r['nonreciprocal']) for r in nodes),6)
        self.assertEqual([r['node'] for r in nodes if r['nonreciprocal']],[0])
        selected = [r for r in nodes if r['special_group'] is not None]
        self.assertEqual(len(selected),93)
        self.assertTrue(all(4<=r['dist_if_start_zero']<=7 for r in selected))
        self.assertTrue(all('event_id' not in r for r in nodes))
        groups = {r['icon']:r for r in self.data['kunlun_events']}
        self.assertEqual(sum(len(r['events']) for r in groups.values()),132)
        self.assertIsNone(groups[24]['image_10_candidate'])
        self.assertEqual(set(groups[24]['possible_resources']),{'天青菊','天魂菊'})
        self.assertEqual([len(groups[i]['chance_plants']) for i in range(11,23)],[1]*12)
        self.assertEqual(groups[11]['chance_plants'][0]['per_item'],1)

    def test_xuantian_source_and_unlocks(self):
        extra = json.loads((ROOT/'research/round5_extra_maps.json').read_text(encoding='utf-8'))
        for gid, count in (('676554870316076230',20),('676554726136876456',18)):
            pages = [r for r in extra if r['guide_id']==gid]
            self.assertEqual({p['ordinal'] for p in pages},set(range(1,count+1)))
            for img in pages:
                self.assertEqual(img['review']=='完整结构化',not img['unresolved_regions'])
                self.assertEqual(hashlib.sha256((ROOT/img['file']).read_bytes()).hexdigest(),img['sha256'])
        rows = self.data['xuantian_treasures']
        self.assertEqual(len(rows),17)
        self.assertTrue(all(r['screenshot_agrees'] for r in rows))
        chart = treasure_details('天引罗盘',read=self.data.get)['exchange']
        self.assertEqual((chart['cost'],chart['trial'],chart['gate']['name']),(40,91,'剧毒魔界北域'))
        self.assertEqual(chart['realm_if_sequential'],'散仙1阶')
        jade = treasure_details('造化玉碟',read=self.data.get)['exchange']
        self.assertEqual((jade['cost'],jade['guide_context']['price']),(45,40))
        with self.assertRaises(ValueError):
            treasure_details('无字天书',1,read=self.data.get)

    def test_xuantian_growth_and_conflicting_price(self):
        rows = self.data['xuantian_growth']
        formation = [r for r in rows if r['name']=='玄天灵阵']
        self.assertEqual(len(formation),70)
        self.assertTrue(all(r['apk_effect_agrees'] for r in formation))
        self.assertEqual((formation[41]['grass'],formation[49]['grass']),(331704,698904))
        for name in ('紫晶瓶','净心莲台','无字天书','道玄符','净魂玉','元天炉','古帝玉'):
            subtotal = 0
            for r in (row for row in rows if row['name']==name):
                subtotal += r['cost']
                self.assertEqual(subtotal,r['cumulative'])
        book = [row for row in rows if row['name']=='无字天书']
        self.assertEqual(len(book),50)
        self.assertEqual(book[0]['cost'],20)
        self.assertEqual(treasure_details('无字天书',read=self.data.get)['exchange']['cost'],10)
        self.assertEqual(book[-1]['skill'],'遁术')
        self.assertEqual(treasure_details('净心莲台',10,read=self.data.get)['target']['years_saved'],22)

    def test_xutianding_weighted_pools(self):
        ranks = self.data['xutianding_chances']
        self.assertEqual(len(ranks),18)
        for r in ranks:
            self.assertEqual(r['weight_total'],1000)
            self.assertAlmostEqual(sum(r['candidate_pct'].values()),100)
            self.assertTrue(r['heaven_agrees'])
            self.assertEqual(r['apk_cost_per_use'],{'万年铁精':100,'七星石':100,'星蓝石':100})
            if r['rank']<18:
                self.assertEqual(r['next_cost_raw'],r['guide_next_cost'])
        self.assertEqual([r['rank']+1 for r in ranks if r['next_realm_agrees'] is False],[13,18])
        self.assertEqual([ranks[0]['guide_heaven_pct'],ranks[-1]['guide_heaven_pct']],[1.5,5])
        pool = self.data['xutianding_pools']
        self.assertEqual(len({r['item_id'] for r in pool}),102)
        self.assertEqual(Counter(r['tier'] for r in pool),{'天':30,'地':24,'玄':18,'黄':18,'凡':12})
        self.assertTrue(all('凡黄玄地天'[r['item_color']-1]==r['tier'] for r in pool))

    def test_xuantian_jade_and_demon_arts(self):
        jade = self.data['xuantian_jade']
        self.assertEqual(len(jade),270)
        self.assertEqual([jade[i]['attack'] for i in [0,1,-1]],[550,625,34125])
        self.assertTrue(all(r['health']==r['attack']*10==r['defense']*10 for r in jade))
        self.assertTrue(all(r['apk_ceiling']==10*r['qi_per_100_years'] for r in self.data['xuantian_beads']))
        skills = self.data['xuantian_demon_skills']
        self.assertEqual(len(skills),30)
        self.assertTrue(all(r['stats_agree'] and r['name_agrees'] for r in skills))
        self.assertEqual(sum(r['health'] for r in skills),442500)
        self.assertEqual(sum(r['attack'] for r in skills),88500)
        self.assertTrue(all(r['apk_effect']==(1 if r['spell_pct'] else 2) for r in skills))

    def test_xuantian_materials_and_wine(self):
        extra = json.loads((ROOT/'research/round5_extra_maps.json').read_text(encoding='utf-8'))
        pages = {(r['guide_id'],r['ordinal']):r['records'] for r in extra}
        elixirs = pages['676554870316076230',11]
        wines = pages['676554726136876456',4]
        self.assertEqual((len(elixirs),len(wines)),(17,18))
        with closing(sqlite3.connect((ROOT/'凡人传说.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
            items = dict(db.execute('SELECT _ID,_Name FROM apk_tableitem'))
            for entry in elixirs:
                ingredients = db.execute("""
                    SELECT _needitemid1,_needitemid2,_needitemid3,_needitemnum1,_needitemnum2,_needitemnum3
                    FROM apk_tableelixirsformula WHERE _name=?""",(entry['name'],)).fetchone()
                self.assertEqual([items[a] for a in ingredients[:3]],entry['ingredients'])
                self.assertEqual(list(ingredients[3:]),[entry['quantity_each']]*3)
            for wine in wines:
                raw,energy,text = db.execute("""
                    SELECT w._cost,w._LinCost,i._Desc FROM apk_tablewineformula w
                    JOIN apk_tableitem i ON i._ID=w._Reward4 WHERE w._Name=?""",(wine['name'],)).fetchone()
                parts = {items[int(a)]:int(q) for a,q in (g.split(',') for g in raw.split(';') if g)}
                self.assertEqual(parts.pop('灵液'),wine['liquid'])
                self.assertEqual(set(parts),{s.replace('原酿','原浆') for s in wine['materials']})
                self.assertEqual(energy,wine['energy'])
                actual = list(map(int,re.findall(r'\d+',text)))[:5]
                self.assertEqual(actual,[wine[k] for k in ('years','speed','attack','dodge','crit')])
