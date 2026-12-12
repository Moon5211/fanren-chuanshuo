"""Cross-check the Xuantian guides (author reports 3.2) against the local 1.1.6 APK."""
import json
from pathlib import Path

TOP = "676554870316076230"
BOTTOM = "676554726136876456"

XUANTIAN_AUDIT = [
    {'table':'tablexuantiantreasure',
     'finding':'17项_Item直连物品、_Need直连试炼层、_Get为兑换滴数，全部与对应游戏界面吻合。无字天书表价与造化玉碟正文有异。'},
    {'table':'tablexuantantrial',
     'finding':'17项兑换门槛中_Type=6按_Number连地图，3连人物境界，1可匹配幻象NPC。前置境界仅在顺序通关前提下成立。146为未开放提示，奖励为空。'},
    {'table':'tablexuantanformation',
     'finding':'前70级_Yield和上篇图2效果逐项相符，原表只有等级及效果，不能从中验证铁木草配方。'},
    {'table':'tablexutianding',
     'finding':'五档权重各级合计1000，首档与图17全部18项天品百分数一致。_Need和_Level对应下一星，不能当作本星已花费用。红4、红9图示境界存在差异。'},
    {'table':'tabledemongod',
     'finding':'30项_GongName及六维上限与下篇图8逐项匹配，_NPCID另连化身。_Effect奇偶对应法术或法宝类，+1%以原图为据。不能作为敌方面板。'},
    {'table':'tablezaohuayudierepair',
     'finding':'_Integrity覆盖1–270，与下篇图16等级可对齐，_Petal、_Bead仅作进度原值，攻防血只来自攻略。'},
    {'table':'tablezaohuazhuupgrade',
     'finding':'_Grade覆盖1–18，_Ceiling与下篇图17每百年产出持续呈十倍关系，但不是升级花费，不能替换产出。'},
]


def _pairs(raw):
    return [tuple(map(int,x.split(','))) for x in raw.split(';') if x]


def _entrances(db, shots, items, maps, levels):
    by_name = {img['records'][0]['name']:img for img in shots.values() if '兑换面板' in img['title']}
    trials = {num:(kind,data,desc) for num,kind,data,desc in db.execute(
        'SELECT _ID,_Type,_Number,_Word FROM apk_tablexuantantrial')}
    npcs = dict(db.execute('SELECT _npcid,_Name FROM apk_tablenpc WHERE _npcid=292'))
    out = []
    for ident,floor,name,stars,stage,price,item in db.execute("""
            SELECT _ID,_Chognshu,_Name,_Level,_Need,_Get,_Item FROM apk_tablexuantiantreasure ORDER BY _ID"""):
        image = by_name[name]
        card = image['records'][0]
        context = image['guide_context']
        gate_type,key,word = trials[stage]
        key = int(key.strip(';'))
        if gate_type==6:
            gate = dict(kind='地图',id=key,name=maps[key])
        elif gate_type==3:
            gate = dict(kind='境界',id=key,name=levels[key])
        else:
            gate = dict(kind='幻象候选',id=key,name=npcs.get(key))
        previous = [int(raw) for number,(kind,raw,_) in trials.items() if kind==3 and number<=stage]
        out.append(dict(id=ident,floor=floor,name=name,item_id=item,trial=stage,trial_text=word,gate=gate,
                        realm_if_sequential=levels[max(previous)] if previous else None,
                        cost=price,unit='玄天灵液滴数',guide_context=context,
                        screenshot_agrees=items[item]==name and price==card['cost'] and stage==card['trial_stage']
                                          and stars==card['initial_stars']+(9 if card['star_color']=='红' else 0),
                        other_visible_requirements=card.get('requires',[]),
                        source=image['source_post'],ordinal=image['ordinal'],
                        scope='APK 1.1.6目标层。按前面所有境界关依次通过推算下限，未计额外玩法或版本限制。'))
    return out


def _cauldron(db, table, items, levels):
    colors = dict(db.execute('SELECT _ID,_Color FROM apk_tableitem WHERE _Quality=7'))
    names = '天地玄黄凡'
    static_pools = {}
    rows = []
    for rank,need,realm,cost,chances,*pools in db.execute("""
            SELECT _ID,_Need,_Level,_Cost,_Chance,_Tian,_Di,_Xuan,_Huang,_Fan
            FROM apk_tablexutianding ORDER BY _ID"""):
        current = table['records'][rank-1]
        following = table['records'][rank] if rank<len(table['records']) else None
        weights = dict(_pairs(chances))
        denom = sum(weights.values())
        if set(weights)!=set(range(1,6)) or denom<=0:
            raise ValueError('虚天鼎概率配置变化')
        for pos,raw in enumerate(pools,1):
            ids = [int(x) for x in raw.split(';') if x]
            if ids != static_pools.setdefault(pos,ids):
                raise ValueError('虚天鼎各级池不同，需分级读取')
        next_realm = levels[realm] if following else None
        display_realm = following['realm'] if following else None
        match = display_realm.replace('大罗','大罗金仙')==next_realm if following else None
        rows.append(dict(rank=rank,grade=current['tier']+str(current['stars'])+'星',guide_cost=current['cost'],
                         guide_cumulative=current['cumulative'],guide_realm=current['realm'],
                         guide_heaven_pct=current['heaven_pct'],apk_cost_per_use={items[k]:v for k,v in _pairs(cost)},
                         raw_weights={names[i-1]:weights[i] for i in range(1,6)},weight_total=denom,
                         candidate_pct={names[i-1]:weights[i]*100/denom for i in range(1,6)},
                         heaven_agrees=weights[1]*100/denom==current['heaven_pct'],apk_level_raw=realm,
                         next_cost_raw=need,guide_next_cost=following['cost'] if following else None,
                         next_realm_candidate=next_realm,guide_next_realm=display_realm,next_realm_agrees=match,
                         source=table['source_post'],ordinal=table['ordinal'],
                         scope='APK 1.1.6五档按列序和颜色推定。天品与表核对，其余仅权重换算。满星没有下一档。'))
    pool = [dict(tier=names[pos-1],slot=pos,item_id=i,name=items[i],item_color=colors[i],
                 scope='APK 1.1.6虚天鼎五池，18档共用。未证实同池等概率。')
            for pos,ids in static_pools.items() for i in ids]
    return rows,pool


def _growth(db, pages):
    rows = []
    names = {2:'玄天灵阵',4:'紫晶瓶',6:'净心莲台',8:'无字天书',10:'道玄符',13:'净魂玉',15:'元天炉',26:'古帝玉'}
    yields = dict(db.execute('SELECT _Level,_Yield FROM apk_tablexuantanformation'))
    for page,name in names.items():
        source = pages[page]
        for i,r in enumerate(source['records'],1):
            row = dict(name=name,order=i,source=source['source_post'],ordinal=source['ordinal'],
                       units=source['units'],scope=source['scope'],**r)
            if page==2:
                row['apk_effect_agrees'] = yields[r['level']]==r['effect']
            rows.append(row)
    return rows


def _demon_skills(db, table):
    rows = []
    for seq,npc,name,code,*stats in db.execute("""
            SELECT _ID,_NPCID,_GongName,_Effect,_MaxATT,_MaxDEF,_MaxLIF,_MaxDOG,_MaxSPE,_MaxCRI
            FROM apk_tabledemongod ORDER BY _ID"""):
        image = table['records'][seq-1]
        values = [image[k] for k in ('attack','defense','health','dodge','speed','crit')]
        rows.append(dict(**image,npc_id=npc,apk_effect=code,apk_name=name,stats_agree=values==stats,
                         name_agrees=name==image['name'],source=table['source_post'],ordinal=table['ordinal'],
                         scope=table['scope']))
    return rows


def xuantian_indexes(db,items,maps):
    extra = json.loads((Path(__file__).resolve().parents[1]/
                        'research/round5_extra_maps.json').read_text(encoding='utf-8'))
    pages = {r['ordinal']+(20 if r['guide_id']==BOTTOM else 0):r for r in extra if r['guide_id'] in (TOP,BOTTOM)}
    levels = dict(db.execute('SELECT _level,_name FROM apk_tablelevel'))
    ranks,pool = _cauldron(db,pages[17],items,levels)
    jade = [dict(**pages[36]['records'][progress-1],apk_petal=petal,apk_bead=bead,
                 source=pages[36]['source_post'],ordinal=16,scope=pages[36]['scope'])
            for progress,petal,bead in db.execute(
                'SELECT _Integrity,_Petal,_Bead FROM apk_tablezaohuayudierepair ORDER BY _Integrity')]
    beads = [dict(**pages[37]['records'][grade-1],apk_ceiling=cap,source=pages[37]['source_post'],
                  ordinal=17,units=pages[37]['units'])
             for grade,cap in db.execute('SELECT _Grade,_Ceiling FROM apk_tablezaohuazhuupgrade ORDER BY _Grade')]
    return {'xuantian_treasures':_entrances(db,pages,items,maps,levels),
            'xutianding_chances':ranks,'xutianding_pools':pool,
            'xuantian_growth':_growth(db,pages),'xuantian_demon_skills':_demon_skills(db,pages[28]),
            'xuantian_jade':jade,'xuantian_beads':beads}
