"""Cross-check source maps with the Android 1.1.6 configuration and query exported JSON.

The source and APK stay independent. Orientation/position decoding is inferred from
matching labels, never a live-server or coordinate-unlock guarantee.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import re

if __package__:
    from .round5_maps_xuantian import XUANTIAN_AUDIT, xuantian_indexes
    from .round5_maps_kunlun import KUNLUN_AUDIT, kunlun_indexes, ring_budget, spell_budget
else:
    from round5_maps_xuantian import XUANTIAN_AUDIT, xuantian_indexes
    from round5_maps_kunlun import KUNLUN_AUDIT, kunlun_indexes, ring_budget, spell_budget

ROOT = Path(__file__).resolve().parents[1]
APK = 'Android APK 1.1.6'
ELEMENTS = dict(zip('金木水火土', ('gold', 'wood', 'water', 'fire', 'earth')))
STEMS = '甲乙丙丁戊己庚辛壬癸'
BRANCHES = '子丑寅卯辰巳午未申酉戌亥'
SPRITES = '入口 普通格 炼丹房废墟 炼器室废墟 荒废灵药园 宗门大阵遗迹 门派宝库废墟 符阁废墟 讲道堂废墟 宗门大殿废墟'.split()
FIELD_PREFIX = 'tablethreeworldtourspirtfield'
REVIEWED_TABLES = [
    {'table': FIELD_PREFIX + tag,
     'finding': f'{element}灵地334条。_Level为品，_Place首数对应tablemap._ID，次数据图43–45推定每10格换一地支、天干先变。位置分歧见spirit_field_comparison。'}
    for element, tag in ELEMENTS.items()
] + [
    {'table': FIELD_PREFIX + tag + 'out',
     'finding': f'{element}灵地_ID与1至18品级范围相符，_Reward1和_Reward2的道具ID均指向tableitem「{item}」，分别保留数量，不叠加、不猜发放条件或周期。'}
    for (element, tag), item in zip(ELEMENTS.items(), ('仙灵母矿', '灵草', '灵液', '火髓', '玄铁'))
] + [
    {'table': 'tablefairygangruins',
     'finding': '9个_Place入口与图18逐一核对。_Map每组为格号、类型、末位原值，9幅×50格，入口与八个具名建筑逐格对应图19–21。_Cost与探索标价相符。'},
    {'table': 'tablefairygangruinspos',
     'finding': '_ID对应遗址格号，从底到顶逐行、行内从左到右。_Near为邻格列表，50个节点互指连通。'},
    {'table': 'tablefairygangruinsreward',
     'finding': '以_Ruins及_Place匹配遗址ID和建筑类型（不是格号），63池387项关联tableitem。类型6门派宝库无独立池，第二个数保留原值，不当成掉率。'},
    {'table': 'tablethreeworldtourchancefield',
     'finding': '54组按_Level、_Word的属性对齐图18。_Reward关联道具及首次生效点数。三品暴击_ID为54，不能按编号推星级；坐标仍仅来自图。'},
    {'table': 'tablethreeworldtourholyplace',
     'finding': '_Type=2至7经_Word2分别对应攻防生闪速暴。_Max和图18属性基数或生命3倍相符，_Cost为灵石标值。不能推断品质和触发率。'},
    {'table': 'tabletianxuanmystery',
     'finding': '3层各29格，_Bei非零位置与图12彩字位置对应。_Near有6条单向边。_Type=2的_Event关联二、三层守卫NPC，_Type=3关联事件，重复ID不能推断波数。'},
    {'table': 'tabletianxuanevent',
     'finding': '60条_ID被天玄秘境普通格_Event引用，按_Name和图标识别资源与探索事件。文本带占位符，未给实际数量和抽取权重。'},
    {'table': 'tabletianxuangongfa',
     'finding': '三条_Gong的15个ID直连tablegongfa，每组的5类与图12一致。逐层映射是候选，未见单格直连功法ID。'},
] + KUNLUN_AUDIT + XUANTIAN_AUDIT


def _parts(raw):
    return [int(n) for n in raw.split(';') if n]


def _groups(raw):
    return [tuple(int(n) for n in block.split(',')) for block in raw.split(';') if block]


def decode_place(raw, maps):
    """Decode the 1-based _Place convention inferred across independent image rows."""
    ((region, pos),) = _groups(raw)
    if not 1 <= pos <= 120:
        raise ValueError(f'无效干支坐标 {raw}')
    branch, stem = divmod(pos - 1, 10)
    return maps[region] + STEMS[stem] + BRANCHES[branch] + '域'


def _spirit_fields(db, tables, maps, items):
    rows = {}
    for i in (43, 44, 45):
        for record in tables[i]['records']:
            key = record['element'], record['grade'], record['location']
            if key in rows:
                raise ValueError(f'重复灵地记录 {key}')
            rows[key] = dict(record, source_image=i, comparison='仅原图')
    rewards = []
    for element, tag in ELEMENTS.items():
        table = FIELD_PREFIX + tag
        for identity, grade, raw in db.execute(f'SELECT _ID,_Level,_Place FROM apk_{table} ORDER BY _ID'):
            location = decode_place(raw, maps)
            key = element, grade, location
            row = rows.setdefault(key, dict(element=element, grade=grade, location=location))
            if 'apk_id' in row:
                raise ValueError(f'重复APK灵地键 {key}')
            # Never silently resolve the printed 水 annotation in the 火 column.
            comparison = ('列位吻合但括注矛盾' if 'annotation' in row else
                          '两表一致' if 'source_image' in row else '仅APK')
            row.update(comparison=comparison, apk_id=identity, apk_table=table, place_raw=raw)
        for level, first, second in db.execute(f'SELECT _ID,_Reward1,_Reward2 FROM apk_{table}out ORDER BY _ID'):
            out = dict(element=element, grade_candidate=level, apk_table=table + 'out',
                       scope='两组配置独立列示，触发条件和周期未核实，不相加。')
            for label, raw in [('reward1', first), ('reward2', second)]:
                out[label] = [dict(item_id=i, name=items[i], quantity=n) for i, n in _groups(raw)]
            rewards.append(out)
    ordered = sorted(rows.values(), key=lambda r: (r['grade'], r['element'], r['location']))
    return {'spirit_field_comparison': ordered, 'spirit_field_rewards': rewards}


def _attribute_fields(db, table):
    chance, holy = {}, {}
    for idx, name, level, item_id, text, item, desc in db.execute("""
            SELECT c._ID,c._Name,c._Level,c._Reward,c._Word,i._Name,i._Desc
            FROM apk_tablethreeworldtourchancefield c
            JOIN apk_tableitem i ON c._Reward=i._ID"""):
        observed = re.findall(r'自身(.{2})(\d+)点', text)
        if not observed or observed != re.findall(r'自身(.{2})(\d+)点', desc):
            raise ValueError(f'福地与精粹说明不一致 {idx}')
        (stat, points), = observed
        chance[level, stat] = dict(field_id=idx, field=name, item_id=item_id, item=item,
                                   apk_points=int(points), first_only='只有第一次炼化时有效' in desc)
    for idx, level, kind, maximum, cost, text in db.execute("""
            SELECT _ID,_Level,_Type,_Max,_Cost,_Word2 FROM apk_tablethreeworldtourholyplace"""):
        (stat,) = re.findall(r'(.{2})提高了\{1\}点', text)
        holy[level, stat] = dict(holy_place_id=idx, type_code=kind, apk_max=maximum, spirit_stone_cost=cost)
    records = []
    for row in table['records']:
        star = row['star']
        if row['kind'] == '机缘之地':
            reward = chance[star, row['stat']]
            records.append(dict(row, source_image=18, **reward, same_points=reward['apk_points'] == row['points'],
                                comparison='同星级与属性的候选关联，APK未直接验证此坐标'))
        elif row['kind'] == '悟道圣地':
            for stat in ('攻击', '防御', '生命', '闪避', '速度', '暴击'):
                points = row['base_points'] * (row['life_multiplier'] if stat == '生命' else 1)
                current = holy[star, stat]
                records.append(dict(row, source_image=18, stat=stat, guide_points=points, **current,
                                    same_points=current['apk_max'] == points,
                                    comparison='六种属性为候选类别，对应旧配置上限，不相加'))
    return {'attribute_sites': records}


def shortest_path(graph, start, target):
    """Minimum hops, with no inferred reverse edges or diagonal shortcuts."""
    if start not in graph or target not in graph:
        raise ValueError('目标或起点不在当前地图')
    seen, queue = {start}, deque([[start]])
    while queue:
        path = queue.popleft()
        if path[-1] == target:
            return path
        for nxt in sorted(graph[path[-1]]):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(path + [nxt])
    return None


def _ruin_indexes(db, tables, maps, items):
    graph = {idx: _parts(neighbors) for idx, neighbors in db.execute(
        'SELECT _ID,_Near FROM apk_tablefairygangruinspos ORDER BY _ID')}
    if any(a not in graph[b] for a in graph for b in graph[a]):
        raise ValueError('遗址邻接关系发生变化，请重新核对')
    entrances = {r['sect']: r for r in tables[18]['records'] if r['kind'] == '仙宗遗址'}
    nodes, sites, pools = [], [], []
    by_site = {}
    for i in (19, 20, 21):
        for panel in tables[i]['panels']:
            sect = panel['sect']
            cells = {(10 - r['row_from_top']) * 5 + r['column']: r
                     for r in tables[i]['records'] if r['sect'] == sect}
            by_site[panel['name']] = (i, panel, cells, entrances[sect])
    labels = {}
    for site, name, loc, raw_map, cost in db.execute(
            'SELECT _ID,_Name,_Place,_Map,_Cost FROM apk_tablefairygangruins ORDER BY _ID'):
        image, panel, cells, entrance = by_site[name]
        origin = decode_place(loc, maps)
        sites.append(dict(panel, source_image=image, entrance_image=18, ruin_id=site,
                          entrance=entrance['location'], place_raw=loc, apk_location=origin,
                          apk_cost=cost, same_location=origin == entrance['location'],
                          same_cost=cost == panel['explore_price']))
        root, = [p for p, r in cells.items() if r['entry']]
        for node, kind, icon in _groups(raw_map):
            cell = cells[node]
            label = SPRITES[kind]
            observed = cell['label'] or ('入口' if cell['entry'] else '普通格')
            path = shortest_path(graph, root, node)
            nodes.append(dict(cell, source_image=image, ruin_id=site, node_id=node,
                              apk_type=kind, apk_graphic_raw=icon, same_label=label == observed,
                              neighbors=graph[node], from_entry=path, hops=None if not path else len(path)-1))
            if kind > 1:
                labels[site, kind] = (node, label, panel['sect'])
    for pool, site, code, name, raw in db.execute(
            'SELECT _ID,_Ruins,_Place,_Name,_Item FROM apk_tablefairygangruinsreward ORDER BY _ID'):
        node, label, sect = labels[site, code]
        if label != name:
            raise ValueError(f'奖励池标签变更 {pool}')
        pools.append(dict(pool_id=pool, ruin_id=site, sect=sect, label=name, node_id=node,
                          place_type=code, items=[dict(item_id=i, name=items[i], parameter=n)
                                                  for i,n in _groups(raw)],
                          scope='旧配置候选物品，parameter为原始第二数，非已核概率或必得数量。'))
    return {'ruin_sites': sites, 'ruin_nodes': nodes, 'ruin_reward_groups': pools}


def _tianxuan_indexes(db, table):
    raw = list(db.execute('SELECT _ID,_Level,_Bei,_Type,_Event,_Near FROM apk_tabletianxuanmystery ORDER BY _ID'))
    graph = {i: _parts(edges) for i, _, _, _, _, edges in raw}
    mutual = {i: [n for n in graph[i] if i in graph[n]] for i in graph}
    origins = {floor: idx for idx, floor, _, kind, _, _ in raw if kind == 1}
    events = dict(db.execute('SELECT _ID,_Name FROM apk_tabletianxuanevent'))
    guardians = dict(db.execute("SELECT _npcid,_Name FROM apk_tablenpc WHERE _Name LIKE '天玄秘境%层守卫'"))
    source = sorted(table['records'], key=lambda r: (r['floor'], r['row_from_bottom'], r['column']))
    nodes = []
    for (node, floor, tablet, kind, event, _), img in zip(raw, source, strict=True):
        if floor != img['floor']:
            raise ValueError('天玄秘境层数与图片不匹配')
        row = dict(img, source_image=12, node_id=node, apk_type=kind, tablet_id=tablet,
                   has_matching_marker=bool(tablet) == bool(img['skill']), raw_neighbors=graph[node],
                   neighbors=mutual[node], from_entry=shortest_path(mutual, origins[floor], node))
        if kind == 2:
            row['npc_slots'] = _parts(event)
            row['guardian_names'] = [guardians[n] for n in sorted(set(row['npc_slots']))]
        elif kind == 3:
            row['event_ids'] = _parts(event)
            if any(e not in events for e in row['event_ids']):
                raise ValueError(f'未知天玄事件 {node}')
        nodes.append(row)
    skills = []
    for idx, refs in db.execute('SELECT _ID,_Gong FROM apk_tabletianxuangongfa ORDER BY _ID'):
        for gid in _parts(refs):
            name, level, effect = db.execute(
                'SELECT _Name,_Level,_Effect FROM apk_tablegongfa WHERE _ID=?', (gid,)).fetchone()
            skills.append(dict(group_id=idx, gongfa_id=gid, name=name, stars=level, effect=effect,
                               guide_floor=idx, guide_url='https://www.taptap.cn/moment/409184504507269659',
                               scope='按_Gong关联整组，楼层参考好无聊的攻略，无_Bei到单本功法的直接对应'))
    return {'tianxuan_nodes': nodes, 'tianxuan_skills': skills,
            'tianxuan_events': [dict(event_id=k, name=v) for k,v in sorted(events.items())]}


def _walk(code):
    # Only the initial counted segment is finite. Never assume a length for the last leg.
    if code == '直走':
        return [{'direction': '北'}]
    compass = {'左': '西', '右': '东', '上': '北'}
    turns = [{'direction': compass[code[-1]]}]
    if len(code) == 3:
        turns.insert(0, dict(direction=compass[code[0]], steps='零一二三'.index(code[1])))
    elif len(code) != 1:
        raise ValueError(f'未知探索方式 {code}')
    return turns


def _mortal_indexes(db, table, items):
    by_name = {name: (i,boss) for i,name,boss in db.execute(
        'SELECT _ID,_Name,_BossName FROM apk_tablemap WHERE _ID BETWEEN 1001 AND 1040')}
    slots = {}
    for num in (1, 2, 3):
        for idx, reward in db.execute(f'SELECT _mapid,_reward FROM apk_tablemapexploreevent{num}'):
            ((item, count),) = _groups(reward)
            slots[idx, num] = {'apk_event_table': 'tablemapexploreevent' + str(num),
                               'item_id': item, 'apk_name': items[item], 'apk_count': count}
    materials = {r['apk_name'] for (i,n),r in slots.items() if n == 2}
    groups = {}
    for r in table['records']:
        name = r['map'] + r['direction']
        idx, boss = by_name[name]
        factor = table['health_over_attack_by_map'][(idx-1001)//4]
        group = groups.setdefault(idx, dict(source_image=2, map_id=idx, name=name, boss=boss,
                                             guide_attack=r['attack'], health_factor=factor,
                                             inferred_guide_health=r['attack'] * factor, routes=[],
                                             scope='攻略倍数推算生命，APK仅提供名字与事件奖励。地图内按物品类别关联，非出窍掉率。'))
        if group['guide_attack'] != r['attack']:
            raise ValueError(f'同域Boss攻击冲突 {name}')
        item = r['item']
        num = 1 if item.endswith('万年草') else 2 if item in materials else 3
        slot = slots[idx, num]
        route = dict(code=r['path'], walk=_walk(r['path']), guide_label=r['reward_text'],
                     highlighted=r['highlighted'], **slot)
        if item == '灵石':
            conversion = db.execute('SELECT _Desc FROM apk_tableitem WHERE _ID=?', (slot['item_id'],)).fetchone()[0]
            value, = re.findall(r'增加(\d+)点灵石', conversion)
            route.update(guide_stones=r['count'], apk_total_stones=slot['apk_count'] * int(value))
        if item == '青元灵酒':
            route['note'] = '原图青元灵酒，APK清元灵酒，异文并存'
        group['routes'].append(route)
    return {'mortal_encounters': list(groups.values())}


def map_indexes(db):
    """Used by the exporter. No file writes, no live queries and no account state."""
    tables = {t['source_image']: t for t in json.loads(
        (ROOT / 'research/round5_maps.json').read_text(encoding='utf-8'))}
    maps = dict(db.execute('SELECT _ID,_Name FROM apk_tablemap'))
    items = dict(db.execute('SELECT _ID,_Name FROM apk_tableitem'))
    result = {**_spirit_fields(db, tables, maps, items), **_attribute_fields(db, tables[18]),
              **_ruin_indexes(db, tables, maps, items), **_tianxuan_indexes(db, tables[12]),
              **_mortal_indexes(db, tables[2], items), **kunlun_indexes(db, items),
              **xuantian_indexes(db, items, maps)}
    result['map_walks'] = [
        query_route(section, str(ident), ['全部'], read=result.__getitem__)
        for section, count in [('遗址', 9), ('天玄', 3)] for ident in range(1, count+1)
    ]
    return result


def shortest_walk(graph, start, targets, finish=None):
    """Minimum unit steps to visit all targets. No assumption of a full refill.

    Search states are (cell, visited targets). Bound the target set to the
    actual 15 tablets per Tianxuan floor, avoiding unbounded memory use.
    """
    goals = sorted(set(targets))
    if len(goals) > 15:
        raise ValueError('单次寻路最多支持15个目标')
    if any(i not in graph for i in [start, *goals]) or (finish is not None and finish not in graph):
        raise ValueError('目标或起点不在当前地图')
    from array import array
    cells = sorted(graph)
    index = {p: i for i,p in enumerate(cells)}
    flags = [1 << goals.index(p) if p in goals else 0 for p in cells]
    edges = [[index[n] for n in sorted(graph[p])] for p in cells]
    total = len(cells)
    max_mask = (1 << len(goals))-1
    first = total * flags[index[start]] + index[start]
    parent = array('i', [-1]) * (total * (max_mask+1))
    parent[first] = first
    queue = deque([first])
    while queue:
        state = queue.popleft()
        mask, cell = divmod(state, total)
        if mask == max_mask and (finish is None or cells[cell] == finish):
            result = []
            while True:
                result.append(cells[state % total])
                if state == first:
                    return result[::-1]
                state = parent[state]
        for neighbor in edges[cell]:
            nxt = total * (mask | flags[neighbor]) + neighbor
            if parent[nxt] == -1:
                parent[nxt] = state
                queue.append(nxt)
    return None


def plan_walk(nodes, targets, start=None, finish=None):
    """Return the route plus display coordinates for one floor or one sect."""
    lookup = {node['node_id']: node for node in nodes}
    if not nodes or len(lookup) != len(nodes):
        raise ValueError('需要一个遗址或一层秘境的完整节点')
    is_ruin = 'sect' in nodes[0]
    if start is None:
        (start,) = (i for i,n in lookup.items() if n.get('entry') or (not is_ruin and n['apk_type'] == 1))
    graph = {i:n['neighbors'] for i,n in lookup.items()}
    route = shortest_walk(graph, start, targets, finish)
    if route is None:
        raise ValueError('已核对的互指边无法连接全部指定目标')
    field = 'row_from_top' if is_ruin else 'row_from_bottom'
    coords = [[lookup[node][field],lookup[node]['column']] for node in route]
    return dict(hops=len(route)-1, node_ids=route, coordinates=coords, targets=sorted(set(targets)),
                axes=('从顶部向下计行' if is_ruin else '从底部向上计行')+'，每行从左向右计列，均从1开始',
                scope='基于Android 1.1.6互相列出的相邻格，每条边按1步计算。未验证移动限制、探索消耗或在线可达性。')


def _read_index(section, root=ROOT):
    directory = root/'data'
    index = json.loads((directory/'latest.json').read_text(encoding='utf-8'))['indexes']
    if section not in index:
        raise ValueError('未导出地图数据，请先运行 python tools/export_data.py')
    return [row for part in index[section] for row in json.loads((directory/part).read_text(encoding='utf-8'))]


def query_route(section, name, targets, start=None, finish=None, read=_read_index):
    if section == '遗址':
        sites = [r for r in read('ruin_sites') if name in (r['sect'], r['name'], str(r['star']))]
        if len(sites) != 1:
            raise ValueError('请指定唯一宗门全称或1–9星级数字')
        site = sites[0]
        nodes = [r for r in read('ruin_nodes') if r['sect'] == site['sect']]
        key = 'label'
        result = dict(name=site['name'], entrance=site['entrance'], source_image=site['source_image'])
    else:
        if name not in ('1','2','3'):
            raise ValueError('楼层请输入1、2或3')
        nodes = [r for r in read('tianxuan_nodes') if r['floor'] == int(name)]
        key = 'skill'
        result = dict(floor=int(name), source_image=12,
                      guide_url='https://www.taptap.cn/moment/409184504507269659',
                      warning='仅按图12定位。二层有跨格大字，另一攻略曾勘误其配图的该层遁术与真诀，原圈图缺失，不能据此调换图12。')
    requested = set()
    for label in targets or ['全部']:
        if label == '全部':
            selection = [r['node_id'] for r in nodes if r[key]]
        elif label.isdecimal():
            selection = [int(label)]
        else:
            selection = [r['node_id'] for r in nodes if r[key] and label in r[key]]
        if not selection:
            raise ValueError(f'未找到目标 {label}')
        requested.update(selection)
    result['target_labels'] = {r['node_id']:r[key] for r in nodes if r['node_id'] in requested}
    result.update(plan_walk(nodes, requested, start, finish))
    return result


def treasure_details(name, rank=None, read=_read_index):
    if name == '天元炉':
        name = '元天炉'
    panel = [r for r in read('xuantian_treasures') if r['name']==name]
    if not panel and name!='玄天灵阵':
        raise ValueError('未找到该玄天秘藏')
    result = dict(exchange=panel[0] if panel else None)
    if rank is None:
        if not panel:
            raise ValueError('玄天灵阵请用 --rank 指定等级')
        return result
    if name == '虚天鼎':
        rows = [r for r in read('xutianding_chances') if rank==r['rank']]
    elif name == '造化玉碟':
        rows = [r for r in read('xuantian_jade') if rank==r['grade']]
    elif name in ('道玄符','无字天书'):
        raise ValueError('此秘藏按领悟条目收费，请查 xuantian_growth 的 order，不使用星级')
    else:
        rows = [r for r in read('xuantian_growth') if name==r['name'] and rank==r['order']]
    if not rows:
        raise ValueError('该秘藏无对应档位数据')
    result['target'] = rows[0]
    return result


def main():
    parser = argparse.ArgumentParser(description='读取本地 data/latest.json 地图分片，计算历史配置下的路径')
    modes = parser.add_subparsers(dest='mode', required=True)
    for mode, help_text in [('遗址','宗门名或星级数字'),('天玄','层号1–3')]:
        command = modes.add_parser(mode)
        command.add_argument('name', help=help_text)
        command.add_argument('targets', nargs='*', help='建筑名、功法类别或格号，省略则全部')
        command.add_argument('--start', type=int, help='APK起点格号')
        command.add_argument('--finish', type=int, help='APK终点格号')
    spirit = modes.add_parser('灵地')
    spirit.add_argument('grade', type=int, choices=range(1,19))
    spirit.add_argument('--element', choices=ELEMENTS)
    spirit.add_argument('--map', default='')
    spirit.add_argument('--all-sources', action='store_true', help='包含来源不一致的记录')
    modes.add_parser('凡界').add_argument('target', help='如地肺山东域、紫乌酒')
    modes.add_parser('机缘').add_argument('target', help='如荣华天、白虎天')
    floor = modes.add_parser('灵缈园', aliases=['昆仑墟','昆仑虚'])
    floor.add_argument('floor', type=int, choices=range(1,10))
    spell = modes.add_parser('秘术')
    spell.add_argument('name', help='上古仙术名或1–9序号')
    spell.add_argument('--trained', type=int, required=True, help='当前修炼点，不是战斗重数')
    spell.add_argument('--learned', type=int, help='已领悟点数，尚未解锁时填0')
    ring = modes.add_parser('昆仑戒')
    ring.add_argument('target', type=int, choices=range(10), help='目标等级0–9')
    ring.add_argument('--from-rank', type=int, required=True, help='未兑换填-1，原始戒指填0，乾至极填1–9')
    modes.add_parser('昆仑宝库').add_argument('item', help='兑换产物，例如青鸾剑、仙源气')
    treasure = modes.add_parser('玄天秘藏')
    treasure.add_argument('name', help='如天引罗盘、净心莲台或虚天鼎')
    treasure.add_argument('--rank', type=int, help='查询目标档位。黄1–9填1–9，红1–9填10–18。')
    args = parser.parse_args()
    try:
        if args.mode == '玄天秘藏':
            result = treasure_details(args.name,args.rank)
        elif args.mode in ('灵缈园','昆仑墟','昆仑虚'):
            result, = [r for r in _read_index('kunlun_floors') if r['floor']==args.floor]
        elif args.mode == '秘术':
            result = spell_budget(_read_index('kunlun_spells'),args.name,args.trained,args.learned)
        elif args.mode == '昆仑戒':
            result = ring_budget(_read_index('kunlun_rings'),args.from_rank,args.target)
        elif args.mode == '昆仑宝库':
            result = [r for r in _read_index('kunlun_exchange') if args.item in r['name']]
        elif args.mode == '灵地':
            rows = [r for r in _read_index('spirit_field_comparison') if r['grade']==args.grade
                    and (args.element is None or r['element']==args.element) and args.map in r['location']]
            view = [r for r in rows if args.all_sources or r['comparison']=='两表一致']
            result = dict(matches=view, excluded_unconfirmed=len(rows)-len(view),
                          scope='图43–45与Android 1.1.6对照，默认仅两表完全一致；当前版本和占用情况待核实。')
        elif args.mode == '凡界':
            result = [r for r in _read_index('mortal_encounters') if args.target in r['name']
                      or any(args.target in x['guide_label'] or args.target in x['apk_name'] for x in r['routes'])]
        elif args.mode == '机缘':
            result = [r for r in _read_index('attribute_sites') if r['kind']=='机缘之地'
                      and args.target in (r.get('map_candidate','')+' '+r['location'])]
        else:
            result = query_route(args.mode,args.name,args.targets,args.start,args.finish)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
