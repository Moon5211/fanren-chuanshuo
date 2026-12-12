"""Android 1.1.6 offline routes, reward configurations and field cross-checks."""
from collections import Counter, defaultdict, deque
import re

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def _verify(ok, key):
    if not ok:
        raise ValueError(("ancient configuration mismatch", key))


def _codes(raw):
    return [int(s) for s in raw.split(";") if s]


def _parents(graph, start):
    parent = {start: None}
    queue = deque([start])
    while queue:
        pos = queue.popleft()
        for nxt in graph[pos]:
            if nxt not in parent:
                parent[nxt] = pos
                queue.append(nxt)
    return parent


def shortest_route(sections, realm, start, target):
    """Fewest _Act edges within one realm, ignoring all dynamic locks and costs."""
    graph = {n["raw"]["_Route"]: n["neighbors"] for n in sections["ancient_roads"]
             if n["raw"]["_Jyu"] == realm}
    if start not in graph or target not in graph:
        raise ValueError("请使用同一劫域内的路线编号")
    parent = _parents(graph, start)
    if target not in parent:
        return None
    path = []
    while target is not None:
        path.append(target)
        target = parent[target]
    return path[::-1]


def tower_rewards(sections, cleared, target):
    """Configured rewards for each row in (cleared, target] counted once."""
    rows = sections["ancient_tower"]
    if type(cleared) is not int or type(target) is not int or not 0 <= cleared <= target <= len(rows):
        raise ValueError("请检查望仙楼已完成与目标编号")
    counts = Counter()
    for r in rows[cleared:target]:
        for item in r["rewards"]:
            counts[item["name"]] += item["quantity"]
    return dict(counts)


def build_ancient_links(db):
    sections = defaultdict(list)
    checks = []

    def load(t):
        return [dict(r) for r in db.execute("SELECT * FROM apk_table" + t + " ORDER BY 1")]

    def emit(group, table, name, applies, **fields):
        sections["ancient_" + group].append(dict(name=name, source=APK, table="table"+table,
                                                 applies=applies, **fields))

    def check(t, message):
        checks.append(dict(table="table"+t, source=APK, finding=message))

    tower = load("wangxianlou")
    reward_ids = sorted({i for row in tower for i, _ in pairs(row["_Reward"])})
    placeholders = ",".join("?" for _ in reward_ids)
    items = {i: (name, text) for i, name, text in db.execute(
        f"SELECT _ID,_Name,_Desc FROM apk_tableitem WHERE _ID IN ({placeholders}) "
        "OR _ID BETWEEN 16594 AND 16629 OR _ID BETWEEN 16706 AND 16786", reward_ids)}
    players = {r["_ID"]: r for r in db.execute(
        "SELECT _ID,_Name,_Level,_Gender FROM apk_tableplayernpc WHERE _ID BETWEEN 170 AND 269")}
    for r in tower:
        p = players[r["_NPCID"]]
        _verify(p["_Name"] == r["_Name"], r["_NPCID"])
        rewards = []
        for key, qty in pairs(r["_Reward"]):
            name, text = items[key]
            reward = dict(item_id=key, name=name, quantity=qty)
            if 5657 <= key <= 5677:
                stat = re.search(r"增加([^，]+)，基础效果为：(\d+)点", text)
                _verify(stat, key)
                reward.update(stat=stat[1], base=int(stat[2]))
            rewards.append(reward)
        emit("tower", "wangxianlou", f"望仙楼第{r['_ID']}位 {r['_Name']}",
             "按配置编号列奖励。角色等级来自 playernpc，_XinDe 原码及重复领取规则未解。",
             id=r["_ID"], npc_id=r["_NPCID"], level=p["_Level"], gender=p["_Gender"],
             xinde=r["_XinDe"], reward_raw=r["_Reward"], rewards=rewards)
    check("wangxianlou", "面板同读 PlayerNPC._Gender 和 _NPCID。100人全部同名。每5号含功法，100号双功法且无灵石。")

    base = "shanggujiedi"
    roads = defaultdict(dict)
    events = defaultdict(list)
    npcs = dict(db.execute("SELECT _npcid,_name FROM apk_tablenpc WHERE _npcid BETWEEN 15360 AND 15379"))
    for r in load(base+"road"):
        realm, pos = r["_Jyu"], r["_Route"]
        _verify(pos not in roads[realm], r["_ID"])
        roads[realm][pos] = r
        if r["_Sjian"]:
            events[realm, r["_Sjian"]].append(r)
    names = {}
    for r in load(base+"daobei"):
        j = r["_Jyu"]
        label = r["_Name"].split("座")[1].removesuffix("应劫道碑")
        _verify(names.setdefault(j, label) == label, j)
        matches = [n for k in (1, 2, 3) for n in events[j, k] if n["_Dbei"] == r["_ID"]]
        _verify([n["_Sjian"] for n in matches] == [1, 2, 3], r["_ID"])
        emit("stele", base+"daobei", r["_Name"],
             "同域同号列三种事件候选，不指定哪一种触发道碑。属性按延康已核对类型码，其他域仅供对照。",
             raw=r, type_reference={2: "攻击", 3: "防御", 4: "生命"}[r["_Type"]],
             candidates=[dict(kind=n["_Sjian"], route=n["_Route"]) for n in matches])
    check(base+"daobei", "五域各9碑，_Jyu 与名称前缀一致。事件1至3均覆盖同域九个 _Dbei，不能单凭编号断言具体触发。")
    for r in load(base+"leifeng"):
        emit("rifts", base+"leifeng", f"{names[r['_Jyu']]}劫域 虚空裂缝配置{r['_ID']}",
             "按 _Jyu 分组，_Place 不作路线编号。", raw=r)
    check(base+"leifeng", "UIXuKongLieFengPanel 按 _Jyu 读取，五域各9行，_Place 均为10，未唯一定位。")
    for r in load(base+"jiyuan"):
        j = r["_Jyu"]
        matches = [n for n in events[j, 4] if n["_Dbei"] == r["_ID"]]
        _verify(len(matches) == 1, r["_ID"])
        emit("opportunities", base+"jiyuan", f"{names[j]}劫域 机缘{r['_ID']}",
             "事件4同域同号唯一候选，实际触发和奖励未知。", raw=r, candidate_route=matches[0]["_Route"])
    check(base+"jiyuan", "界面读取 _Jyu。五域6至10条，40个ID与事件4的同域 _Dbei 集合吻合，属结构推断。")
    for j, nodes in roads.items():
        label = names[j]+"劫域"
        graph = {p: _codes(n["_Act"]) for p,n in nodes.items()}
        _verify(all(p in graph[q] for p, links in graph.items() for q in links), j)
        parents = _parents(graph, 0)
        _verify(len(parents) == len(graph), label)
        distance = {}
        for pos, prev in parents.items():
            distance[pos] = 0 if prev is None else distance[prev]+1
        for pos, n in nodes.items():
            npc = npcs[n["_Npc"]] if n["_Npc"] else None
            _verify(not npc or npc.startswith(label), n["_ID"])
            emit("roads", base+"road", f"{label} 节点{pos}" + (f" {npc}" if npc else ""),
                 "按域内 _Act 邻接计算从0起最少边数，忽略动态限制及战斗消耗。",
                 raw=n, neighbors=graph[pos], edges_from_zero=distance[pos], npc=npc)
        crystal, = [i for i in range(16595, 16600) if items[i][0] == names[j]+"劫晶"]
        essence = re.search("五气朝元之(.)元", items[crystal][1])[1]+"元"
        beads = []
        for i in range(16605, 16625):
            name, text = items[i]
            if label in text:
                _verify("5%的"+essence+"属性" in text and "5%的"+essence+"之气产出" in text
                        and "最多可使用2颗" in text, i)
                beads.append(dict(item_id=i, name=name, attribute_pct=5, output_pct=5, limit=2))
        _verify(len(beads) == 4 and "额外增加1次每百年探索" in items[16594][1], j)
        emit("realms", base+"road", label, "按 tableitem 说明关联用途，未认定节点产出。五劫开元诀为全局说明。",
             jyu=j, nodes=len(graph), edges=sum(map(len, graph.values()))//2,
             crystal_id=crystal, crystal=items[crystal][0], essence=essence, beads=beads,
             book=dict(item_id=16594, name=items[16594][0], extra_per_century=1))
    check(base+"road", "UIJieDiMapItem 使用 _Act、_Xshi 与 _Npc。五域2005节点各自连通且边双向，非零NPC按劫域名核对。")

    pools = {}
    for r in load("yaochiflowerproduce"):
        for i in _codes(r["_Flower"]):
            _verify(i not in pools, i)
            pools[i] = r["_Map"]
    flowers = load("yaochiflower")
    by_name = {items[i][0]: i for i in range(16712, 16787)}
    meanings = {}
    direct = {}
    for r in flowers:
        i = r["_ID"]
        if i in pools:
            _verify(pools[i] == r["_Star"], i)
            continue
        key = by_name["道花·"+r["_Name"]]
        text = items[key][1]
        _verify("无需以大道碎片蕴结" in text and "道花："+r["_Name"] in text, key)
        stats = re.findall(r"(\d+)([^、。]+)", text.split("初始可获得：")[-1])
        codes = _codes(r["_Text"])
        _verify(len(stats) == len(codes) == 5, key)
        for code, (_, stat) in zip(codes, stats):
            _verify(meanings.setdefault(code, stat) == stat, code)
        direct[i] = dict(item_id=key, initial={stat: int(n) for n, stat in stats})
    for r in flowers:
        i = r["_ID"]
        emit("flowers", "yaochiflower", f"{r['_Name']} {r['_Star']}星道花",
             "直接道具的初值按描述。池内属性名按同码推测，未套用直接道具数值，未知码留空。",
             raw=r, pool=pools.get(i), direct=direct.get(i),
             attributes=[dict(code=c, stat=meanings.get(c)) for c in _codes(r["_Text"])])
    check("yaochiflower", "75种池外道花同名道具逐项核对，375个属性位置对应9种码。13未解。")
    check("yaochiflowerproduce", "GetQualityMaxCount 使用 _Flower。十池各50种且无重复，_Map 等于对应星数，不推定地图或概率。")
    for i in range(16706, 16712):
        name, desc = items[i]
        _verify("提升道花" in desc or "蕴结大道之花" in desc, i)
        emit("materials", "item", name, "依据道具用途，单次用量及具体星级要求未知。",
             id=i, use="提升道花" if "提升道花" in desc else "瑶池蕴结")
    grades = defaultdict(list)
    for r in load("yaochiflowerupgrade"):
        grades[r["_Grade"]].append(r)
    for grade, entries in grades.items():
        emit("flower_levels", "yaochiflowerupgrade", f"道花配置第{grade}档",
             "仅列档级序列，无直接读取证据，未关联星级或费用。",
             grade=grade, ids=[n["_ID"] for n in entries], levels=[n["_Level"] for n in entries])
    check("yaochiflowerupgrade", "仅核对结构，_Grade 1至10各有 _Level 1至10，未核定升级机制。")

    logs = defaultdict(list)
    for r in load("huangyuexploreevent"):
        text = re.sub(r"\[/?color[^]]*\]", "", r["_Text"])
        match = re.search(r"\{3\}([枚颗道])\{4\}", text)
        _verify("探索度+{5}" in text and bool(match) == ("{3}" in text), r["_ID"])
        logs[match[1] if match else None].append(r["_ID"])
    for unit, ids in logs.items():
        emit("logs", "huangyuexploreevent", "荒域探索 " + (unit or "无物品参数"),
             "仅解析日志参数，未给物品ID或概率。", ids=ids, unit=unit, progress_slot=5,
             quantity_slot=3 if unit else None, item_slot=4 if unit else None)
    check("huangyuexploreevent", "OnLogRender 读取187条文案，均含探索度参数5，137条含数量和物品参数3、4。")
    for r in load("huangyuchuangfadian"):
        emit("branches", "huangyuchuangfadian", "创法殿 "+r["_Dzhi"],
             "界面展示序号，未绑定钟点或刷新周期。", raw=r)
    check("huangyuchuangfadian", "UIChuangFaDian.OnItemRender1 读取 _Dzhi，ID 1至12依次子至亥。")
    for r in load("image"):
        emit("image_refs", "image", r["_Path"]+"/"+r["_Name"],
             "客户端资源路径字段，非完整URL，未确定文件扩展名。", raw=r)
    check("image", "GameUtils.GetImageURL 同读 _Path、_Name、_IsBigImage，两组路径各2个资源名。")
    fitness = load("swordfitness")
    _verify(all(r["_Grade"] == (r["_ID"]-1)*5 for r in fitness), "fitness")
    emit("fitness", "swordfitness", "剑系 fitness 配置刻度",
         "旧包仅有刻度，参照 sword_fitness 单独核对攻略契合度显示值。此表不含费用，不能据末行确定上限。",
         first=fitness[0], last=fitness[-1], count=len(fitness), grade_step=5)
    check("swordfitness", "201项 _Grade=5×(_ID−1)，未见直接字段引用。数列自身不证明用途。")
    return dict(sections), checks
