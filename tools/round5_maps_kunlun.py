"""Cross-check Kunlun screenshots with static Android 1.1.6 tables.

Image ordinals refer to SOURCE unless a second guide is identified. A matching
game label is not evidence that a player tested the configured server behaviour.
"""
from collections import Counter, defaultdict, deque
import json
from pathlib import Path
import re

GUIDE = "661991362199030975"
SOURCE = "https://www.taptap.cn/moment/" + GUIDE
ELEMENTS = '金木水火土雷'
KUNLUN_AUDIT = [
    {'table':'tablelingmiaoyuanfloor',
     'finding':'按_ID分1–9层，_Level第1层为0，其余指向tablelevel。第七层与选择界面金仙1阶吻合。按名称联到2–9层守卫NPC，不把一层参考攻血作入场门槛。'},
    {'table':'tablelingmiaoyuannearblock',
     'finding':'_Near为有向邻接，0号向外6条无回边，余132格相互连接。图6仅支持邻接探索，不证明固定事件位。'},
    {'table':'tablelingmiaoyuanspecialblock',
     'finding':'6组_Include是93个互不重复的格号，落在从0出发4–7步范围。无法由此判定具体落点、抽取权重或事件种类。'},
    {'table':'tablelingmiaoyuanevent',
     'finding':'132条事件对应34种_Icon。23至25为混合药材图标，24含天魂菊和天青菊。11至22按_Word核对属性草与tableitem。无固定格号外键。'},
    {'table':'tableancientspell',
     'finding':'_Need是领悟点，_Mi连tablespells._ID，九个名称一致。图7首格3/120是修炼，不能覆盖领悟门槛。'},
    {'table':'tableancientspellupgrade',
     'finding':'_XianID连tableancientspell。每术10个_Type各12个_TypeID，_Cost逐步消耗灵石和仙源气，_Up逐项累计与图9十二维面板一致。'},
    {'table':'tablespells',
     'finding':'上古仙术9项_Level1至_Level10为各重面板中固定值。按队列末重查_costN，首数连境界表，次数除15与九格所示游戏年对应。其他法术不外推。'},
    {'table':'tablekunluntreasure',
     'finding':'27项_Get和_Need连tableitem。前8项数量、售价和_Time均与图16一致。图纸名称再对应9条昆仑戒锻造配方。'},
    {'table':'tableforgingformula',
     'finding':'昆仑戒配方234至242按_itemid、_needitemid1串成9次进阶，每次消耗上一枚戒指及两种砂。时间原值与成功率不可混用。'},
    {'table':'tableweapon',
     'finding':'七品太玄和九龙12件按_ItemID连tableitem。九龙雷元剑_Damage与图17及物品描述相差44，候选值并存。'},
]


def _pairs(raw):
    return [tuple(map(int, group.split(','))) for group in raw.split(';') if group]


def _kunlun_facts(db):
    """Old databases predate the optional public observations table."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='public_guide_facts'").fetchone():
        return {}
    cur = db.execute("""SELECT id, metric, value, unit, condition, basis, url, author,
                               published, version, checked
                        FROM public_guide_facts WHERE id GLOB 'kl_*'""")
    columns = [c[0] for c in cur.description]
    return {row[0]: dict(zip(columns, row)) for row in cur}


def _second_guide(facts, floor, attack, hp):
    keys = {'entry': 'kl_entry'} if floor == 1 else {
        'boss_attack': f'kl_atk_{floor}', 'boss_hp': f'kl_hp_{floor}',
        'suggested_attack': f'kl_damage_{floor}'}
    observed = {field: facts[key] for field, key in keys.items() if key in facts}
    if not observed:
        return None
    source = next(iter(observed.values()))
    if any(row['url'] != source['url'] for row in observed.values()):
        raise ValueError(f'灵缈园第{floor}层第二份攻略来源混用')
    result = dict(source=source['url'], author=source['author'], published=source['published'],
                  version=source['version'], checked=source['checked'],
                  fact_ids={k: row['id'] for k, row in observed.items()})
    if floor == 1:
        # The first row is crossed out on the chart. Only cite the text.
        result.update(entry={k: source[k] for k in ('metric','value','unit','condition','basis')},
                      scope='首层按攻略正文说明，图中首行已划去，不计算守卫输出需求。')
        return result
    values = dict.fromkeys(keys)
    for field, row in observed.items():
        if row['unit'] != '点' or type(row['value']) is not int or row['value'] <= 0:
            raise ValueError(f"灵缈园攻略 {row['id']} 需正整数点数")
        values[field] = row['value']
    other_hp, other_atk, suggested = (values[k] for k in ('boss_hp','boss_attack','suggested_attack'))
    result.update(values, image=2, unit='点',
                  avg_damage_50=other_hp / 50 if other_hp is not None else None,
                  hp_conflict=other_hp != hp if other_hp is not None else None,
                  attack_conflict=other_atk != attack if other_atk is not None else None,
                  suggestion_matches_avg=(suggested * 50 == other_hp
                                          if other_hp is not None and suggested is not None else None),
                  scope='图2逐行取值，与原攻略图3同层比较。过图攻击是作者建议，是否含宠物不明。'
                        '第5层起血量与图头每层增280万的说法矛盾，未按规律补值。')
    return result


def _floors(db, guide):
    facts = _kunlun_facts(db)
    notes = {r['floor']:r for r in guide[4]['records']}
    reference = {r['floor']:r for r in guide[3]['records']}
    selectors = {r['floor']:r for r in guide[5]['records']}
    guards = {name:(ident, level) for ident,name,level in db.execute(
        "SELECT _npcid,_Name,_level FROM apk_tablenpc WHERE _Name LIKE '灵缈园%层守卫'")}
    rows = []
    for floor, raw, realm in db.execute("""
            SELECT f._ID,f._Level,l._name FROM apk_tablelingmiaoyuanfloor f
            LEFT JOIN apk_tablelevel l ON f._Level=l._level ORDER BY f._ID"""):
        label = '灵缈园' + '一二三四五六七八九'[floor-1] + '层守卫'
        npc, level = guards.get(label, (None,None))
        ref = reference[floor]
        if raw and not realm:
            raise ValueError(f'无效灵缈园境界 {raw}')
        selector = selectors[floor]['challenge_condition']
        note = notes.get(floor)
        attack = ref['boss_attack_wan'] * 10000
        hp = ref['boss_health_wan'] * 10000
        alt = note and note.get('boss_health')
        rows.append(dict(floor=floor, raw_level=raw, required_realm=realm if raw else None,
                         guide_entry=guide[3]['guide_context']['entry_realm'] if floor==1 else None,
                         selector_agrees=selector==realm if selector else None,
                         npc_id_by_name=npc, npc_level=level, npc=label if npc else None,
                         guide_boss_attack=attack, guide_boss_hp=hp,
                         guide_setup=note, hp_conflict_if_wan=hp!=alt*10000 if alt else None,
                         guide_avg_damage_50=hp / 50 if floor > 1 else None,
                         setup_avg_damage_50_if_wan=alt * 10000 / 50 if alt and floor > 1 else None,
                         second_guide=_second_guide(facts, floor, attack, hp),
                         damage_scope='假设单个满血目标不回血，打满50回合。生命÷50是全队所需平均有效伤害（点/回合），'
                                      '不等同于人物面板攻击或保证通关的门槛。' if floor > 1 else None,
                         source=SOURCE, images=[3,4,5], unit='攻血为点，guide_setup保留原文缩写，单位万仅为推测。',
                         scope='正文说大乘直接进第一层，不用18万攻击作为入场门槛。' if floor==1 else
                               '按攻略层号关联，NPC未含攻防血。图4配置是个例，不代替实测最低门槛。'))
    return rows


def _spells(db, guide, items):
    effects = {r['name']:r for r in guide[8]['records']}
    progress = {r['name']:r for r in guide[7]['records']}
    bonuses = {r['name']:r for r in guide[9]['records']}
    levels = dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))
    query = db.execute('SELECT * FROM apk_tablespells WHERE _ID IN (SELECT _Mi FROM apk_tableancientspell)')
    spells = {row[0]:dict(zip([c[0] for c in query.description],row)) for row in query}
    training = defaultdict(list)
    for sid,phase,step,change,price in db.execute("""
            SELECT _XianID,_Type,_TypeID,_Up,_Cost FROM apk_tableancientspellupgrade
            ORDER BY _XianID,_Type,_TypeID"""):
        training[sid].append((phase,step,change,price))
    rows = []
    for sid,name,need,mi in db.execute('SELECT _ID,_Name,_Need,_Mi FROM apk_tableancientspell ORDER BY _ID'):
        skill, image, bar, full = spells[mi], effects[name], progress[name], bonuses[name]
        if name != skill['_Name']:
            raise ValueError(f'上古仙术名称与_Mi不符 {name}')
        stats = Counter()
        costs = Counter()
        steps = training.pop(sid)
        expected = [(phase,step) for phase in range(1,11) for step in range(1,13)]
        if [(p,s) for p,s,_,_ in steps] != expected:
            raise ValueError(f'上古仙术进度缺失 {name}')
        for _,_,change,price in steps:
            for code,delta in _pairs(change):
                stats[code] += delta
            for item,num in _pairs(price):
                costs[items[item]] += num
        price_steps = {price for _,_,_,price in steps}
        per_step = {items[i]:q for i,q in _pairs(steps[0][3])} if len(price_steps)==1 else None
        check_values = [full[k] for k in ('attack','defense','health','dodge','speed','crit')]
        check_values.extend(full['resistances'][e] for e in ELEMENTS)
        rank = image['current_rank']
        preview = [skill[f'_Level{i}'] for i in range(1,skill['_Max']+1)]
        rank_costs = []
        for i in range(2,len(preview)+1):
            level_id,time = map(int,skill[f'_cost{i}'].split(';'))
            rank_costs.append(dict(to_rank=i,realm=levels[level_id],time_raw=time,years_candidate=time/15))
        next_cost = rank_costs[(image['queued_to'] or rank)-1]
        word = skill['_Word']
        text_values = re.search(r'有(\d+)%几率.*?自身攻击(\d+)%加上\{0\}点(.)属性.*?触发(\d+)次',word)
        if not text_values:
            raise ValueError(f'上古仙术描述无法定位 {name}')
        rate,part,element,limit = text_values.groups()
        matches = {
            'progress_total':bar['progress_total']==(need if bar['stage']=='领悟' else len(steps)),
            'full_panel':check_values==[stats[i] for i in range(2,14)],
            'damage_pair':preview[rank-1:rank+1]==[image['current_flat'],image['next_flat']],
            'trigger_and_attack':[int(rate),int(part),element,int(limit)]==
                                 [image['chance_pct'],image['attack_pct'],image['element'],image['uses_per_battle']],
            'queued_cost':next_cost['realm']==image['displayed_next_requirement']
                          and next_cost['years_candidate']==image['displayed_next_years']}
        rows.append(dict(id=sid,name=name,spell_id=mi,learn_points=need,training_points=len(steps),
                         cost_per_training_point=per_step,full_cost=dict(costs),
                         sum_by_stat_code={str(k):v for k,v in stats.items()},matches_image=matches,preview=image,
                         damage_by_rank=preview,rank_costs=rank_costs,source=SOURCE,images=[7,8,9],
                         scope='领悟、修炼进度、战斗重数是三套数值。时间次值÷15为按图拟合的游戏年。'
                               '图9属性同值者不能仅凭数值确认其编码顺序。触发率是面板值。'))
    if training:
        raise ValueError('上古仙术存在无主进度')
    return rows


def _exchange(db, guide, items):
    seen = {r['item']:r for r in guide[16]['records']}
    rows = []
    for identity,pos,output,name,raw,limit in db.execute("""
            SELECT _ID,_PlaceID,_Get,_Name,_Need,_Time FROM apk_tablekunluntreasure ORDER BY _PlaceID"""):
        ((item,qty),) = _pairs(output)
        needs = {items[i]:count for i,count in _pairs(raw)}
        image = seen.get(name)
        match = (needs==image['cost'] and qty==image['count'] and limit==image['limit']) if image else None
        rows.append(dict(id=identity,position=pos,item_id=item,name=name,count=qty,cost=needs,
                         apk_limit=limit,output_name_matches=items[item]==name,apk_table='tablekunluntreasure',
                         image_16_matches=match,source=SOURCE if image else None,
                         scope='限额为静态_Time，不能由此推断刷新周期或账号剩余。'))
    return rows


def _rings(db, guide, shop, items):
    shots = {r['item']:r for r in guide[18]['records']}
    prices = {r['name']:r for r in shop if '昆仑戒' in r['name']}
    rings = {r[0]:r[1:] for r in db.execute("""
             SELECT _ID,_Name,_MinAttack,_MaxAttack,_Body FROM apk_tableitem WHERE _Name LIKE '%昆仑戒'""")}
    links = {}
    for row in db.execute("""
            SELECT _dan,_itemid,_needitemid1,_needitemid2,_needitemid3,
                   _needitemnum1,_needitemnum2,_needitemnum3
            FROM apk_tableforgingformula WHERE _name LIKE '%昆仑戒'"""):
        recipe,output,previous,ore1,ore2,qty,n1,n2 = row
        if previous in links or qty!=1:
            raise ValueError('昆仑戒配方不再是单前置升级链')
        links[previous] = (output,recipe,{items[ore1]:n1,items[ore2]:n2})
    rows = []
    current,formula,sand = prices['昆仑戒']['item_id'],None,{}
    total = Counter()
    while True:
        name,low,high,life = rings.pop(current)
        offer = prices[name+'图纸' if formula else name]
        shot = shots.get(name)
        cost = {**offer['cost'],**sand}
        total.update(cost)
        rows.append(dict(rank=len(rows),name=name,item_id=current,attack_range=[low,high],health=life,
                         upgraded_from=rows[-1]['name'] if rows else None,recipe_id=formula,
                         shop_id=offer['id'],purchase=offer['name'],step_cost=cost,cumulative_cost=dict(total),
                         image_18_matches=(low<=shot['attack']<=high and [low,high]==shot['attack_range']
                                           and life==shot['health']) if shot else None,
                         source=SOURCE if shot else None,
                         scope='按每张图纸换一次、每次炼制一次成功计，消耗上一枚戒指。不计器纹、炉具、损耗和失败。'))
        if current not in links:
            break
        current,formula,sand = links.pop(current)
    if links or rings:
        raise ValueError('昆仑戒升级链未闭合')
    return rows


def _sword_checks(db, guide, shop):
    images = {r['item']:r for r in guide[17]['records']}
    index = {r['name']:r['id'] for r in shop if '剑' in r['name']}
    rows = []
    for identity,name,wuxing,flat,chance,cap,effect,desc in db.execute("""
            SELECT w._ItemID,w._Name,w._Wuxing,w._Damage,w._Start1,w._Time,w._Effect1,i._Desc
            FROM apk_tableweapon w JOIN apk_tableitem i ON i._ID=w._ItemID
            WHERE w._Name LIKE '九龙%剑【七品】' OR w._Name LIKE '太玄%剑【七品】'
            ORDER BY w._ItemID"""):
        if name not in images and name not in index:
            continue
        shot = images.get(name)
        title, = re.findall(r'发动(.+?)对敌人',desc)
        pct,value,element = re.search(r'自身攻击(\d+)%加上(\d+)点(.)属性伤害',desc).groups()
        rows.append(dict(item_id=identity,name=name,element=ELEMENTS[wuxing-1],shop_id=index.get(name),
                         weapon_damage=flat,item_desc_damage=int(value),damage_conflict=flat!=int(value),
                         item_desc_element=element,chance_raw=chance,uses=cap,effect_raw=effect,
                         item_desc_attack_pct=int(pct),item_desc_trigger=title,source=SOURCE,
                         image_17_damage=shot['flat'] if shot else None,
                         image_17_trigger=shot['displayed_trigger'] if shot else None,
                         trigger_name_conflict=shot['displayed_trigger']!=title if shot else None,
                         scope='七品面板与配置对照。九龙雷元剑固定值有分歧，不自动设为任一实战值。'))
    return rows


def _tile_indexes(db, guide):
    graph = {i:[int(x) for x in raw.split(';') if x] for i,raw in db.execute(
        'SELECT _ID,_Near FROM apk_tablelingmiaoyuannearblock ORDER BY _ID')}
    special = {}
    for section,raw in db.execute('SELECT _ID,_Include FROM apk_tablelingmiaoyuanspecialblock'):
        for node in (int(x) for x in raw.split(';') if x):
            if node in special or node not in graph:
                raise ValueError(f'灵缈园特殊格编号异常 {node}')
            special[node] = section
    # Directed from node zero. The original table does not declare a return edge to zero.
    q = deque([0])
    dist = {0:0}
    while q:
        node = q.popleft()
        for neighbor in graph[node]:
            if neighbor not in dist:
                dist[neighbor] = dist[node]+1
                q.append(neighbor)
    nodes = [dict(node=i,neighbors=edges,dist_if_start_zero=dist.get(i),
                  special_group=special.get(i),nonreciprocal=[v for v in edges if i not in graph[v]],
                  scope='格号不对应同编号事件；0号为候选起点。') for i,edges in graph.items()]
    icons = defaultdict(list)
    for identity,name,icon,word in db.execute("""
            SELECT _ID,_Name,_Icon,_Word FROM apk_tablelingmiaoyuanevent ORDER BY _ID"""):
        label = re.search(r'发现了(?:一[小大]?片|少量|一些|大量)(.+?)(?:矿脉)?，',word)
        icons[int(icon)].append(dict(event_id=identity,name=name,word_resource=label[1] if label else None))
    plant_map = {}
    for ident,name,desc in db.execute("SELECT _ID,_Name,_Desc FROM apk_tableitem WHERE _ID BETWEEN 12346 AND 12357"):
        stat,change = re.search(r'增加自身机缘(.+?)(\d+)点',desc).groups()
        plant_map[name] = dict(item_id=ident,stat=stat,per_item=int(change))
    slots = {(r['row'],r['column']):r for r in guide[10]['records']}
    # Candidate visual matches only. 23 and 24 contain multiple herbs and the guides
    # disagree on which image means 天魂菊. The APK sprite itself is not in the table.
    by_icon = {1:21,2:11,3:12,4:13,5:41,7:42,8:51,10:52,
               11:61,12:62,13:63,14:73,15:72,16:71,17:81,18:82,19:83,
               20:91,21:92,22:93,25:101,26:31,27:32,28:33,29:113,
               30:43,32:22,33:23,34:53}
    groups = []
    for code,events in sorted(icons.items()):
        coord = divmod(by_icon[code],10) if code in by_icon else None
        slot = slots.get(coord)
        resources = sorted({e['word_resource'] for e in events if e['word_resource']})
        plants = [dict(name=name,**plant_map[name]) for name in resources if name in plant_map]
        note = ('图10的天魂菊在11行2列，核心图22在10行2列，23/24两图标暂不指定物品格。'
                if code in (23,24) else '按事件文字候选匹配，不代表实测掉率或固定坐标。')
        groups.append(dict(icon=code,events=events,possible_resources=resources,
                           image_10_candidate=coord,legend_label=slot['label'] if slot else None,
                           chance_plants=plants,source=SOURCE,scope=note))
    return nodes,groups


def kunlun_indexes(db,items):
    guide = {r['ordinal']:r for r in json.loads((Path(__file__).resolve().parents[1]/
             'research/round5_extra_maps.json').read_text(encoding='utf-8')) if r['guide_id']==GUIDE}
    offers = _exchange(db,guide,items)
    nodes,groups = _tile_indexes(db,guide)
    return {'kunlun_floors':_floors(db,guide),'kunlun_spells':_spells(db,guide,items),
            'kunlun_exchange':offers,'kunlun_rings':_rings(db,guide,offers,items),
            'kunlun_swords':_sword_checks(db,guide,offers),
            'kunlun_nodes':nodes,'kunlun_events':groups}


def spell_budget(spells, name, trained, learned=None):
    """Budget for one selected spell after earlier unlocks. No guessed player state."""
    found = [s for s in spells if name in (s['name'],s['name'].removesuffix('秘术'),str(s['id']))]
    if len(found)!=1:
        raise ValueError('请选择一个上古仙术名或1–9的序号')
    spell = found[0]
    points, need = spell['training_points'],spell['learn_points']
    if not 0 <= trained <= points or (learned is not None and not 0 <= learned <= need):
        raise ValueError('领悟或修炼进度超出范围')
    if trained and learned is not None and learned != need:
        raise ValueError('尚未领悟完成时不能已有修炼进度')
    if trained and learned is None:
        learned = need
    per_point = spell['cost_per_training_point']
    if not per_point:
        raise ValueError('各步费用不同，需按当前节点选择逐项预算')
    remaining = points-trained
    return dict(name=spell['name'],minimum_floor_from_guide=spell['id'],learn_points_total=need,
                learned=learned,events_left_best_case=None if learned is None else (need-learned+2)//3,
                remaining_training_points=remaining,remaining_cost={k:n*remaining for k,n in per_point.items()},
                all_points_bonus_by_code=spell['sum_by_stat_code'],source=SOURCE,
                scope='假定前置秘术已解锁且能进对应层，每次活动拿3碑。剩余费用不含战斗重数，属性仅列120点合计。')


def ring_budget(steps, current, target):
    """One copy of each missing blueprint, one successful forge per upgrade."""
    if not -1 <= current <= target < len(steps) or target < 0:
        raise ValueError('当前等级应为-1至目标等级，目标应为0至9')
    costs = Counter()
    route = steps[current+1:target+1]
    for row in route:
        costs.update(row['step_cost'])
    existing = steps[current] if current>=0 else {'name':'未兑换','attack_range':[0,0],'health':0}
    low,high = existing['attack_range']
    new = steps[target]
    attack_change = [new['attack_range'][0]-high,new['attack_range'][1]-low] if route else [0,0]
    return dict(current=existing['name'],target=new['name'],purchases=[r['purchase'] for r in route],
                needed=dict(costs),base_attack_delta_bounds=attack_change,health_added=new['health']-existing['health'],
                scope=new['scope']+' 等级0为初始昆仑戒，-1为未兑换。攻击增量取新旧区间的极端差，不是实测概率。')
