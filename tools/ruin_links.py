"""Historical Android 1.1.6 secret places, relic rewards, arrays and exploration graphs.

Client references in the audit were checked against the managed assembly SHA-256
690b8ae0659dc6071ca644887c15611f23384976886600ad977026792107ba7e
(research/client_numeric.json). They establish field reads, not server behavior.
"""
from collections import Counter, defaultdict, deque
import re

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def _row(table, key, name, **values):
    return dict(table="table"+table, id=key, name=name, source=APK, **values)


def _ids(raw):
    return [int(x) for x in raw.strip(";").split(";") if x]


def _places(db, items, formations):
    insights = {}
    for r in db.execute("""SELECT d.*,g._Name skill,g._ItemID book FROM apk_tabledanengzhenyi d
                           LEFT JOIN apk_tablegongfa g ON g._ID=d._RewardID ORDER BY d._ID"""):
        i, name = r["_ID"], r["_Name"]
        item = items[r["_ItemID"]]
        if (item["_Type"] != 32 or item["_MinAttack"] != i or name not in item["_Name"]
                or r["_RewardType"] != 1 or items[r["book"]]["_Name"] != r["skill"]):
            raise ValueError(("Insight source or skill mismatch", i))
        code, value = _ids(r["_Reward"])
        insights[i] = _row("danengzhenyi",i,item["_Name"], person=name, item_id=r["_ItemID"],
                           schedule_raw=r["_Schedule"], reward_code_raw=code, amount_raw=value,
                           skill_id=r["_RewardID"], skill=r["skill"], book_item_id=r["book"],
                           scope="真意关联功法。参悟进度与附加奖励码保留原值，书籍 ID 仅用于交叉核对。")
    locations, caves = [], {}
    maps = {r["_ID"]:r for r in db.execute("SELECT _ID,_Name,_Preposition,_Step,_Cost FROM apk_tablemap")}
    levels = dict(db.execute("SELECT _Level,_Name FROM apk_tablelevel"))
    for r in db.execute("SELECT * FROM apk_tablesecretplace ORDER BY _ID"):
        i, name, insight = r["_ID"], r["_Name"], r["_Daneng"]
        m = maps[r["_MapID"]]
        pre = m["_Preposition"]
        if name != m["_Name"] or bool(r["_Name2"]) != bool(insight):
            raise ValueError(("Secret place mismatch", i))
        record = _row("secretplace", i, name, map_id=m["_ID"], level_id=r["_Level"], realm=levels[r["_Level"]],
                      map_preposition_raw=pre, preposition_name=maps[pre]["_Name"] if pre else None,
                      map_steps=m["_Step"], map_cost_raw=m["_Cost"], insight_id=insight or None,
                      cave=r["_Name2"] or None, scope="入口与地图配置。前置按同 ID 列名，未确认全部开放条件或闯关难度。")
        if insight:
            if not r["_Name2"].startswith(insights[insight]["person"]+"洞府-") or insight in caves:
                raise ValueError(("Cave owner mismatch", i))
            caves[insight] = record
        locations.append(record)
    npc = dict(db.execute("SELECT _npcid,_name FROM apk_tablenpc"))
    routes, loot = [], []
    # The client looks up (_MapID, _index). SQLite renamed lowercase _index
    # to _index_2 because the table also contains the global _Index.
    grouped = defaultdict(list)
    for r in db.execute("SELECT * FROM apk_tablesecretrelic ORDER BY _MapID,_index_2"):
        grouped[r["_MapID"]].append(r)
    if grouped.keys() != caves.keys():
        raise ValueError("Relics without a corresponding cave")
    for key, rows in grouped.items():
        cave, insight = caves[key], insights[key]
        title = cave["cave"].split("-")[-1]
        if cave["id"] != key or rows[-1]["_Type"] != 4 or title not in rows[-1]["_text"]:
            raise ValueError(("Wrong final cave", key))
        steps, rewards = [], defaultdict(list)
        for local,r in enumerate(rows,1):
            t, raw, action = r["_Type"], r["_itemid"], r["_Name"]
            if r["_index_2"] != local or r["_Index"] != rows[0]["_Index"] + local-1:
                raise ValueError(("Unexpected cave step", key, local))
            step = dict(step=local, global_index=r["_Index"], type_id=t, action=action)
            if t == 1 and raw:
                (item, n), = pairs(raw)
                if n <= 0:
                    raise ValueError(("Invalid reward", key, local))
                step.update(item_id=item, quantity=n, item_name=items[item]["_Name"])
                rewards[item].append(dict(step=local, quantity=n))
            elif t == 2:
                opponents = _ids(raw)
                if action != "开始战斗" or not opponents or not all(title in npc[i] for i in opponents):
                    raise ValueError(("Relic battle mismatch", key, local))
                step["opponents"] = [dict(npc_id=i,name=npc[i]) for i in opponents]
            elif t == 3:
                f = formations[int(raw)]
                if action != "开始破解":
                    raise ValueError(("Relic array mismatch", key, local))
                step.update(formation_id=f["id"], formation=f["name"], time_raw=f["time_raw"])
            elif not ((t == 1 and not raw) or (t == 4 and not raw and local == len(rows) and action == "离开")):
                raise ValueError(("Unknown relic step", key, local, t))
            steps.append(step)
        if rewards.get(insight["item_id"]) != [dict(step=len(rows)-1,quantity=1)]:
            raise ValueError(("Cave insight mismatch", key))
        routes.append(_row("secretrelic", key, cave["name"]+"·"+cave["cave"], place_id=cave["id"],
                           map_id=cave["map_id"], skill=insight["skill"], insight_item_id=insight["item_id"],
                           steps=steps, scope="step 对应局部 _index_2。相同 NPC 多次列出按原序保留，未推定波次或属性。"))
        for item, sources in rewards.items():
            loot.append(_row("secretrelic",f"{key}-{item}",items[item]["_Name"], item_id=item,
                             place=cave["name"], cave=title, relic_map_id=key, occurrences=sources,
                             quantity=sum(x["quantity"] for x in sources),
                             scope="同一洞府内非空类型1事件各计一次。未计重复探索，也未验证实际发放条件。"))
    if sorted(s["global_index"] for r in routes for s in r["steps"]) != list(range(1,308)):
        raise ValueError("Missing or repeated global relic indexes")
    return dict(places=locations, cave_routes=routes, cave_rewards=loot, insights=list(insights.values()))


def _arrays(db, items):
    formations = {i:_row("formation",i,name,time_raw=time,level_raw=lv,
                          scope="破阵基础时间原值，未核对单位及阵图、禁法减时。")
                  for i,name,time,lv in db.execute("SELECT _ID,_Name,_Time,_Level FROM apk_tableformation ORDER BY _ID")}
    skills, papers, practice = [], [], []
    for r in db.execute("SELECT * FROM apk_tablebreakformationspells ORDER BY _ID"):
        i = r["_ID"]
        costs = [r[f"_level{k}"] for k in range(2,r["_Max"]+1)]
        if costs != [10*n+i-1 for n in range(1,10)] or "破阵心得" not in r["_word"]:
            raise ValueError(("Unexpected array skill levels", i))
        skills.append(_row("breakformationspells",i,r["_Name"],level_raw=r["_Level"],base_raw=r["_Base"],
                           upgrade_raw=r["_Upgrade"], levels_2_to_10_raw=costs, sum_2_to_10_raw=sum(costs),
                           scope="按 _level2 至 _level10 求和，升级列与减时字段分开。实扣心得与减时单位待核。"))
    drawings = {}
    for i,r in items.items():
        if r["_Type"] == 62:
            if r["_Name"] in drawings:
                raise ValueError(("Repeated drawing", i))
            drawings[r["_Name"]] = r
        if r["_Type"] == 38:
            minutes = int(re.search(r"减少破阵时间(\d+)分钟", r["_Desc"])[1])
            if minutes != r["_MinAttack"]:
                raise ValueError(("Break charm mismatch",i))
            papers.append(_row("item",i,r["_Name"], reduction_minutes=minutes))
    for r in db.execute("SELECT * FROM apk_tablexiulianformation ORDER BY _ID"):
        i, name, grade = r["_ID"],r["_Name"],r["_Pinji"]
        drawing = drawings[name+"阵图"]
        stat = re.search(r"提高自身(攻击|防御|生命|闪避|暴击)", drawing["_Desc"])[1]
        if (drawing["_MinAttack"] != i+(i<=90) or name not in drawing["_Desc"]
                or int(r["_Cost"]) != (100000000 if i>90 else 5000000*(grade+1))):
            raise ValueError(("Training array mismatch", i))
        practice.append(_row("xiulianformation",i,name, type_id=r["_Type"], grade_raw=grade,
                              cost_raw=int(r["_Cost"]), limit_raw=r["_Limit"], stat=stat,
                              drawing_id=drawing["_ID"], drawing_min_attack_raw=drawing["_MinAttack"],
                              scope="按同名阵图及说明核对，_Cost 的资源单位与 _Limit 周期待核。"))
    return dict(formations=list(formations.values()), break_spells=skills, break_charms=papers,
                practice_arrays=practice)


def tianyuan_path(sections, map_id, start, end, avoid=()):
    """Minimum number of links on the undirected configuration graph."""
    graph = {r["id"]:r["neighbors"] for r in sections["ruin_deep_tianyuan_nodes"]}
    maps = {r["id"]:r for r in sections["ruin_deep_tianyuan_maps"]}
    avoid = tuple(avoid)
    if (type(map_id) is not int or map_id not in maps
            or any(type(i) is not int or i not in graph for i in (start,end,*avoid))
            or start in avoid or end in avoid):
        raise ValueError("Unknown map, node or blocked endpoint")
    blocked = set(avoid)
    queue = deque([start])
    previous = {start:None}
    while queue:
        node = queue.popleft()
        if node == end:
            path = []
            while node is not None:
                path.append(node)
                node = previous[node]
            path.reverse()
            marks = maps[map_id]["marked_nodes"]
            return dict(path=path, links=len(path)-1, marked_nodes=[r for n in path for r in marks if r["node"]==n],
                        scope="按配置相邻点等权计算。未验证移动规则、占领、解锁及事件代价。")
        for neighbor in graph[node]:
            if neighbor not in previous and neighbor not in blocked:
                previous[neighbor] = node
                queue.append(neighbor)
    return None


def _tianyuan(db, items):
    graph = {k:sorted(map(int,raw.rstrip(";").split(","))) for k,raw in
             db.execute("SELECT _ID,_Activate FROM apk_tabletianyuannearpos ORDER BY _ID")}
    nodes = []
    for i,neighbors in graph.items():
        if (i in neighbors or len(neighbors) != len(set(neighbors))
                or any(i not in graph.get(n,[]) for n in neighbors)):
            raise ValueError(("Asymmetric Tianyuan connection",i))
        nodes.append(_row("tianyuannearpos",i,f"天渊路线节点{i}",neighbors=neighbors))
    worlds = dict(db.execute("SELECT _ID,_Name FROM apk_tabletianyuan ORDER BY _ID"))
    roads = defaultdict(dict)
    for i,world,node,event in db.execute("SELECT * FROM apk_tabletianyuanmaproad ORDER BY _Map,_Route"):
        if node in roads[world] or world not in worlds:
            raise ValueError(("Duplicate Tianyuan route",world,node))
        roads[world][node] = (i,event)
    maps = []
    for key,name in worlds.items():
        road = roads[key]
        if road.keys()!=graph.keys() or Counter(v for i,v in road.values())!={0:134,1:3,2:3}:
            raise ValueError(("Incomplete Tianyuan road",key))
        marks = [dict(node=n,road_id=i,sjian_raw=v) for n,(i,v) in road.items() if v]
        maps.append(_row("tianyuan",key,name,marked_nodes=marks, node_count=len(road),
                         scope="各图共用邻接表，仅列非零 _Sjian。码1、2与具体秘境或古藏的映射待核。"))
    positions = defaultdict(list)
    for i,world,site,position,name in db.execute("SELECT * FROM apk_tabletianyuanxiantianmijingpos ORDER BY _Xintian,_Position"):
        positions[site].append(dict(id=i,map_id=world,position=position,name=name))
    sites, vaults, flags = [], [], []
    for i,world,name,category in db.execute("SELECT * FROM apk_tabletianyuanxiantianmijing ORDER BY _ID"):
        slots = positions.pop(i)
        if (name != worlds[world][:-2]+{2:"地",3:"天",4:"人"}[category]+"字道境"
                or [s["position"] for s in slots]!=list(range(1,11))
                or {s["map_id"] for s in slots}!={world}
                or [s["name"] for s in slots]!="外围 南位 东南位 西南位 东位 西位 东北位 西北位 北位 核心位".split()):
            raise ValueError(("Tianyuan site links",i))
        sites.append(_row("tianyuanxiantianmijing",i,name,map_id=world,world=worlds[world],
                          category_raw=category,positions=slots,scope="按位号列名，未推定移动顺序或阵旗位置。"))
    for i,world,name in db.execute("SELECT * FROM apk_tabletianyuanshenjiguzang ORDER BY _ID"):
        if name != worlds[world][:-2]+"人地天"[(i-1)%3]+"级古藏":
            raise ValueError(("Tianyuan vault name",i))
        vaults.append(_row("tianyuanshenjiguzang",i,name,map_id=world,world=worlds[world]))
    if positions or Counter(x["map_id"] for x in sites)!=Counter({w:3 for w in worlds}) or len(vaults)!=len(sites):
        raise ValueError("Tianyuan site coverage")
    for i,name in db.execute("SELECT _ID,_Name FROM apk_tabletianyuanxiantianmijingqi ORDER BY _ID"):
        flag, = [item for item in items.values() if item["_Name"] == name and item["_Type"]==98]
        if "先天秘境五方阵核心阵眼" not in flag["_Desc"] or "提升2.5%" not in flag["_Desc"]:
            raise ValueError(("Tianyuan flag mismatch",i))
        flags.append(_row("tianyuanxiantianmijingqi",i,name,item_id=flag["_ID"],description_pct=2.5,
                          scope="先天秘境五方阵核心阵眼，增幅按物品描述，不叠加推算。"))
    return dict(tianyuan_nodes=nodes, tianyuan_maps=maps, tianyuan_sites=sites,
                tianyuan_vaults=vaults, tianyuan_flags=flags)


def _taixu(db, items, places):
    by_map = defaultdict(list)
    for p in places:
        by_map[p["map_id"]].append(p)
    illusions = []
    order = {t:(i,name,_ids(raw)) for i,t,name,raw in db.execute("SELECT * FROM apk_tabletaixuhuanjingeventorder")}
    texts = {i:(name,text) for i,name,text in db.execute("SELECT * FROM apk_tabletaixuhuanjingevent")}
    for i,name,raw in db.execute("SELECT * FROM apk_tabletaixuhuanjing ORDER BY _ID"):
        p, = by_map[int(raw)]
        key, label, sequence = order.pop(i)
        counts = Counter(sequence)
        if (p["name"] != name or label != name or sorted(counts.values())!=[20,20,60]
                or any(texts[k][0]!=name for k in counts)):
            raise ValueError(("Illusion event path mismatch",i))
        events = []
        for code,n in sorted(counts.items()):
            text = texts[code][1]
            kind, = [s for s in ("一无所获","守卫","秘境") if s in text]
            events.append(dict(id=code,kind=kind,count=n))
        illusions.append(_row("taixuhuanjing",i,name,map_id=int(raw),place_id=p["id"],order_id=key,
                              event_ids=sequence,events=events,
                              scope="按 _Map 严格匹配。事件序列计数不代表独立概率或可领取数量。"))
    labels = {}
    for i,text in db.execute("SELECT * FROM apk_tabletaixuzhidievent"):
        if "一无所获" in text:
            labels[i] = "一无所获"
        elif "总计收获" in text:
            labels[i] = "结算"
        else:
            labels[i] = re.findall(r"\[color=#[0-9a-f]+\](.*?)\[/color\]",text)[2].replace("{1}","")
    orders = defaultdict(list)
    for i,key,step,event in db.execute("SELECT * FROM apk_tabletaixuzhidieventorder ORDER BY _Type1,_Step"):
        if step != len(orders[key])+1 or event not in labels:
            raise ValueError(("Unexpected Taixu event order",i))
        orders[key].append(event)
    sequences = []
    for k,seq in orders.items():
        if len(seq)!=100 or seq.count(21)!=1 or labels[seq[-1]]!="结算":
            raise ValueError(("Unfinished Taixu sequence",k))
        sequences.append(_row("taixuzhidieventorder",k,f"太虚之地神游序列{k}",event_ids=seq,
                              counts=[dict(id=i,name=labels[i],count=n) for i,n in sorted(Counter(seq).items())],
                              scope="按 _Type1 分组，逐 _Step 读取 _Type2。配置次数不代表实际掉率。"))
    npcs = dict(db.execute("SELECT _npcid,_name FROM apk_tablenpc"))
    lands = []
    for r in db.execute("SELECT * FROM apk_tabletaixuzhidi ORDER BY _ID"):
        i, name, key = r["_ID"],r["_Name"],r["_Event"]
        special, shown = _ids(r["_Special"]),_ids(r["_MapShow"])
        if (name[:-2]+"虚灵"!=npcs[r["_Npc"]] or special!=shown[:2] or len(shown)!=9
                or len(set(shown))!=9 or len(orders[key])!=r["_Step"]):
            raise ValueError(("Taixu source mismatch",i))
        lands.append(_row("taixuzhidi",i,name,pro_raw=r["_Pro"],npc_id=r["_Npc"],npc=npcs[r["_Npc"]],
                          steps=r["_Step"],event_order=key,special_ids=special,
                          display=[dict(item_id=k,name=items[k]["_Name"]) for k in shown],
                          scope="特殊物品和展示物品均来自配置，未提供数量和掉率。"))
    occurrences = Counter(k for seq in orders.values() for k in seq)
    if order or labels.keys()-occurrences.keys()!={13}:
        raise ValueError("Unlinked Taixu event data")
    index = [_row("taixuzhidievent",i,"太虚之地·"+labels[i], occurrences=occurrences[i],
                  steps_by_order={str(k):[step for step,v in enumerate(seq,1) if v==i] for k,seq in orders.items()},
                  reward_hint="灵石，数量未列" if i in (18,19,20) else None,
                  scope="仅统计五组配置序列中的位置，不表示概率或其他途径可用性。") for i in sorted(labels)]
    return dict(illusions=illusions, taixu_orders=sequences, taixu_lands=lands, taixu_events=index)


def build_ruin_links(db):
    items = {r["_ID"]:r for r in db.execute("SELECT _ID,_Name,_Type,_MinAttack,_Desc FROM apk_tableitem")}
    sections = _arrays(db,items)
    sections.update(_places(db,items,{r["id"]:r for r in sections["formations"]}))
    sections.update(_tianyuan(db,items))
    sections.update(_taixu(db,items,sections["places"]))
    results = {"ruin_deep_"+k:v for k,v in sections.items()}
    findings = {
        "secretplace":"75条 _MapID 连72个地图 ID 且同名，_Level 均有境界名。仅前5条 _Daneng 非零且有洞府名。同名幻境须按地图 ID 区分。",
        "secretrelic":"SystemSecretPlace.GetTableSecretRelic 读取 _MapID 和小写 _index（SQLite _index_2）。_Index 为全局1至307；5处局部序号均从1起。类型1共135条有物品数量，2为NPC列表，3为阵法，4为离开。",
        "danengzhenyi":"24个 _ItemID 均为类型32且 _MinAttack 等于真意编号。UIFeelWayRealMean.OnGanWuRsp 读取 _RewardID 和功法名，24项功法及书名复核。五洞府倒数第二步均列对应真意。",
        "formation":"35阵的 _Time 由 DaZhenInfo.GetRealBrakeTime 读取。洞府类型3的3、4连风雷阵和五行迷阵。阵法基础时间未换算。",
        "breakformationspells":"18项禁法的目标列 n=2至10 等于10×(n−1)+ID−1。UIBreakOccultTips.RefreshData 读取各列。减时逻辑读取 _Base、_Upgrade，量纲待核。",
        "xiulianformation":"135阵逐一与类型62同名阵图和效果描述核对。1至90的阵图 _MinAttack 比阵号大1，91至135相等。仙阵和神阵存在同类型同 _Pinji，不按品级独立连接。",
        "item":"类型38的9种破阵符 _MinAttack 与物品说明的分钟数一致。类型62中两张不同阵图均为91，不能套用统一映射。",
        "tianyuan":"9个天渊分别以 _ID 连秘境、古藏及路线 _Map。各图3座道境与3座古藏，名称前缀全部对应。",
        "tianyuannearpos":"TianYuanMapItemData 构造时读取 _Activate。140个节点740次相邻引用全部互反，得370条无向边。路径只按边数计算。",
        "tianyuanmaproad":"1260条按 _Map 与 _Route 共同定位，九图均覆盖1至140。UITianYuanMapItem.OnClickedItem 读取 _Sjian，各图码1、2各3个，未强配古藏或道境。",
        "tianyuanxiantianmijing":"27条按 _Map 连天渊。_Category 2、3、4对应地、天、人字道境。每图按类别各一条。",
        "tianyuanxiantianmijingpos":"270条 _Xintian 连道境 _ID，且 _Map 全部同域。每境同一套10个位号，外围至核心位，未作为路径。",
        "tianyuanxiantianmijingqi":"五旗按同名类型98物品核对，五份说明均标核心阵眼及自身增幅2.5%。旗序与物品号顺序不同。",
        "tianyuanshenjiguzang":"27座古藏按 _Map 核对天渊名称，每图人、地、天各一座。编号次序与同图先天秘境类别不同。",
        "taixuhuanjing":"四个 _Map 分别对应2066、2067、2068、2072。用全名和地图号排除其他同名幻境。",
        "taixuhuanjingevent":"12条 _Show 与事件序列所在幻境的名称一致。各有无所获、守卫、发现秘境三类文案，无物品金额。",
        "taixuhuanjingeventorder":"DemonBaseMapProcessor.Set 读取 _Order。四组各100项，空、守卫、秘境计数20、60、20，不能据此推断独立掉率。",
        "taixuzhidi":"180地的 _Npc 均连同前缀虚灵，_Special 两件均是 _MapShow 九件中的前两件。_Event 关联五组序列，_Step 均为100。",
        "taixuzhidievent":"21个文本编号中有20个被序列引用，13号先天之地未见引用。18至20号提到灵石，未写数量。",
        "taixuzhidieventorder":"500条按 _Type1 分五组，每组 _Step 从1到100，末项均为21结算。DemonBaseMapProcessor.ParseLog 读取 _Type2 与事件文案。",
    }
    return results, [dict(table="table"+k,source=APK,finding=v) for k,v in findings.items()]
