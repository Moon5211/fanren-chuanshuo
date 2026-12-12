"""Offline 神墟 / 九天神藏 projections from the Android 1.1.6 snapshot."""
from collections import Counter, defaultdict
import re

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def _require(test, *where):
    if not test:
        raise ValueError(("divine configuration mismatch", *where))


def _index(rows, field):
    result = {}
    for r in rows:
        key = r[field]
        _require(key not in result, "duplicate", field, key)
        result[key] = r
    return result


def _routes(nodes, total):
    """_Act uses local _Route numbers. Require one rooted tree per map."""
    by_route = _index(nodes, "_Route")
    _require(sorted(by_route) == list(range(1, total + 1)), "route coverage")
    paths = {1: [1]}
    forks = {1: []}
    for pos in sorted(by_route):
        r = by_route[pos]
        children = [int(x) for x in r["_Act"].split(";") if x]
        _require(pos in paths and bool(children) != bool(r["_Jyuan"]), "terminal", r["_ID"])
        for child in children:
            _require(pos < child <= total and child not in paths, "edge", r["_ID"], child)
            paths[child] = paths[pos] + [child]
            forks[child] = forks[pos] + ([[pos, child]] if len(children) > 1 else [])
        if not children:
            yield r, paths[pos], forks[pos]


def statue_budget(sections, statue_type, current, target, owned=0):
    """Count costs on current through target-1. Do not assume a shop reset."""
    stages = {r["grade"]: r for r in sections["divine_statues"] if r["type"] == statue_type}
    if (not all(type(x) is int for x in (statue_type, current, target, owned))
            or current not in stages or target not in stages or target < current or owned < 0):
        raise ValueError("请检查神像类别、起止档位及现有道金数量")
    gold = stages[current]["gold"]
    need = sum(stages[g]["quantity"] for g in range(current, target))
    return dict(gold=gold, required=need, missing=max(0, need-owned),
                gains={k: v*need for k, v in stages[current]["per_gold"].items()})


def build_divine_links(db):
    sections = defaultdict(list)
    checks = []

    def load(table):
        return [dict(r) for r in db.execute("SELECT * FROM apk_table" + table + " ORDER BY 1")]

    def emit(group, table, row, name, applies, **data):
        sections["divine_" + group].append(dict(
            name=name, source=APK, table="table" + table, id=row.get("_ID", row.get("_Index")),
            raw=row, applies=applies, **data))

    def check(table, finding):
        checks.append(dict(table="table" + table, source=APK, finding=finding))

    items = _index(db.execute("""
        SELECT _ID,_Name,_Desc FROM apk_tableitem WHERE _ID IN (34,668,737,1694,16590,17923,17924,17925)
        OR _ID BETWEEN 13146 AND 13151 OR _ID BETWEEN 16278 AND 16370
        OR _ID BETWEEN 17871 AND 17895"""), "_ID")
    named = _index(items.values(), "_Name")
    npcs = _index(db.execute("""
        SELECT _npcid,_name,_level FROM apk_tablenpc WHERE _npcid BETWEEN 18672 AND 19481
        OR _npcid IN (SELECT _Npc FROM apk_tableshenzangjiyuan WHERE _Npc>0)"""), "_npcid")
    levels = dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))

    def npc_info(key, name):
        n = npcs[key]
        _require(n["_name"] == name, "NPC", key)
        return dict(npc_id=key, name=name, level=n["_level"], level_name=levels[n["_level"]])

    def materials(raw):
        return [dict(item_id=i, name=items[i]["_Name"], quantity=n) for i, n in pairs(raw)]

    book = items[16298]
    _require("每次探索九天神藏时会额外增加1点探索度" in book["_Desc"], "exploration book")
    maps = _index(load("shenzangmap"), "_ID")
    lines = defaultdict(list)
    events = _index(load("shenzangjiyuan"), "_ID")
    for r in load("shenzangline"):
        lines[r["_Map"]].append(r)
    _require(lines.keys() == maps.keys(), "map keys")
    for mid, m in maps.items():
        name = m["_Name"]
        prefix = name.removesuffix("神藏")
        keys = []
        for suffix, use in (("取宝符钥", "藏宝楼"), ("神玉", "悟道崖阵法")):
            item = named[prefix + suffix]
            _require(name + use in item["_Desc"], "map item", mid)
            keys.append(dict(item_id=item["_ID"], name=item["_Name"], use=use))
        counts = Counter()
        for node, path, forks in _routes(lines[mid], m["_Total"]):
            event = events.pop(node["_Jyuan"])
            kind = event["_Type"]
            _require(event["_Map"] == mid and kind in (1, 2, 3), "event", node["_ID"])
            counts[kind] += 1
            label = event["_Name"]
            detail = {}
            if kind == 1:
                resource = named[label[:-1]]
                detail["same_name_material"] = dict(item_id=resource["_ID"], name=resource["_Name"])
                note = "同名材料仅供查找，_Inventory 未确认是每次产量。"
            elif kind == 2:
                detail["npc"] = npc_info(event["_Npc"], label)
                note = "NPC 等级仅为模板，战力与奖励未知。"
            else:
                rod = items[event["_Zfa"]]
                _require(rod["_Name"].replace("藏珠阁", "").replace("阵杵", "阵眼") == label
                         and "可破解" in rod["_Desc"], "rod", event["_ID"])
                detail["rod"] = dict(item_id=rod["_ID"], name=rod["_Name"])
                note = "对应阵杵使阵眼可破解，未确认获取途径。"
            emit("encounters", "shenzangjiyuan", event, name + " · " + label,
                 "按 shenzangline._Act 推导图内路径，分叉为[节点,下一节点]，实际可选性未知。" + note,
                 map_name=name, terminal=node, path=path, forks=forks, edges=len(path)-1, **detail)
        emit("maps", "shenzangmap", m, name,
             "道具用途按 tableitem 描述。_Jsuo1至3 为界面配置值，单位和触发条件未知。",
             keys=keys, resources=counts[1], opponents=counts[2], matrices=counts[3],
             exploration_book=dict(item_id=16298, name=book["_Name"], extra_progress_per_visit=1))
    _require(not events, "unlinked encounters")
    check("shenzangmap", "九图 _Total 与图内节点数一致。界面读取 _Tian 及三档 _Jsuo 10/30/50。按图名与描述核对符钥、神玉。")
    check("shenzangline", "按 _Map 和局部 _Route 解 _Act，每图200点构成单根树，180个叶节点的 _Jyuan 与同图机缘一一对应。")
    check("shenzangjiyuan", "每图6资源、6同名NPC、8阵眼。_Zfa 按阵杵名及可破解说明复核，未把阵杵当作掉落。")

    temples = defaultdict(dict)
    ranks = Counter()
    for r in load("shenxuoldgad"):
        country, temple = r["_SgID"], r["_Gdname"]
        order = temples[country].setdefault(temple, len(temples[country])+1)
        ranks[country, temple] += 1
        rank = ranks[country, temple]
        _require(r["_GsName"] == temple + "第" + "一二三四五六七八九"[rank-1] + "位古神",
                 "temple", r["_ID"])
        emit("gods", "shenxuoldgad", r, r["_SgName"] + " · " + r["_GsName"],
             "殿序按配置ID首次出现排序，未证实挑战前置。NPC等级不代表通关要求，_Xrcs含义未知。",
             temple_order=order, rank=rank, npc=npc_info(r["_NpcID"], r["_GsName"]))
    check("shenxuoldgad", "10神国各9殿，每殿按名次9位古神，810个 _NpcID 与 tablenpc 同名。")

    for r in load("shenxubodyworldopencost"):
        emit("opening", "shenxubodyworldopencost", r, f"体内世界开启配置 {r['_ID']}",
             "界面同时读取 _Faith 信仰、_Karma 业力与材料。两项数值是否扣除未知。",
             materials=materials(r["_Cousume"]), faith=r["_Faith"], karma=r["_Karma"])
    check("shenxubodyworldopencost", "OpenTianTingTips 读取三字段，_Cousume 两行分别对应7种和5种材料，信仰与业力单列。")

    offers = defaultdict(list)
    for r in load("shenxubaoku"):
        product, = materials(r["_ItemID"])
        key = product["item_id"]
        offers[key].append(r["_Index"])
        effect = {}
        if key == 17925:
            desc = items[key]["_Desc"]
            _require("增加10%的神墟探索收益" in desc and "每日额外增加1次免费的挑战神国古神次数" in desc,
                     "book", key)
            effect = dict(exploration_bonus_pct=10, extra_daily_free_challenge=1)
        emit("shop", "shenxubaoku", r, f"神墟宝库 {product['name']} 方案{r['_Index']}",
             "兑换方向按神道灵蕴说明，_Times 周期、实际在售未知。效果按道具说明。",
             product=product, costs=materials(r["_ItemNum"]), effect=effect)
    check("shenxubaoku", "TreasureData 读取兑换两侧及 _Times。阴阳道金各有两种报价，香火神道诀下卷配置150上品灵石。")

    for r in load("shenxubodyworldshenxiang"):
        kind, grade = r["_Type"], r["_Grade"]
        key = {1: 17893, 2: 17892}[kind]
        item = items[key]
        _require(pairs(r["_Cost"]) == ([(key, 1)] if grade < 23 else []), "gold", r["_ID"])
        match = re.search(r"每消耗一枚可增加(\d+)点攻击与防御，增加(\d+)点生命", item["_Desc"])
        _require(match and "最多可使用22个" in item["_Desc"], "effect", key)
        stat, hp = map(int, match.groups())
        emit("statues", "shenxubodyworldshenxiang", r, f"{r['_Name']} {r['_Level']}{grade}档",
             "按本档 _Cost 升下一档推算。道金属性来自道具说明，未推算塑造度跨阶段规则。",
             type=kind, grade=grade, gold=item["_Name"], gold_id=key, offer_indices=offers[key],
             quantity=sum(n for _, n in pairs(r["_Cost"])),
             per_gold=dict(attack=stat, defense=stat, hp=hp))
    check("shenxubodyworldshenxiang", "CanUpgradeShenXian1 读取 _Cost。昊天用阳金、酆都用阴金，1至22档各一枚，23档为空，与道具上限22吻合。")

    for r in load("shenxufengshentai"):
        item = named[r["_Name"]]
        side, = [x for x in ("阳神", "阴神") if x + "基础法则" in item["_Desc"]]
        emit("laws", "shenxufengshentai", r, side + " · " + r["_Name"],
             "按道具同名与说明分组，_Pro 单位未知。", item_id=item["_ID"], side=side)
    check("shenxufengshentai", "12种法则按 tableitem 同名描述分成阴阳各6种，未把 _Pro=100 当作概率。")

    for r in load("shenxubodyworldrace"):
        luck = named[r["_Name"] + "气运"]
        emit("races", "shenxubodyworldrace", r, r["_Name"] + " · " + r["_Gjhdmc"],
             "称谓按 _Gjhdmc，气运道具按族名对应。", luck_id=luck["_ID"], luck_name=luck["_Name"])
    check("shenxubodyworldrace", "国家面板同读族名和君主称谓，八族各有同名气运道具。")

    luck = load("shenxubodyworldfanjieqiyun")
    for pos, r in enumerate(luck):
        emit("luck", "shenxubodyworldfanjieqiyun", r, f"凡界气运 {r['_Grade']}{r['_Level']}级",
             "依配置ID列出相邻档，未确认所需气运值。",
             next_id=luck[pos+1]["_ID"] if pos+1 < len(luck) else None)
    check("shenxubodyworldfanjieqiyun", "气运面板读取品级、等级。未入品0至27，一至九品各1至27，跨品重置等级。")

    # Numerical readings of the nine Chinese distance labels, checked against every delta.
    distances = dict(zip("一千 两千五百 四千五百 七千 一万 一万三千五百 一万七千五百 两万二千 两万七千".split(),
                         (1000, 2500, 4500, 7000, 10000, 13500, 17500, 22000, 27000)))
    lands = load("shenxubodyworldfanjiezudi")
    radius = [distances[x["_Zdmj"].removeprefix("方圆").removesuffix("里")] for x in lands]
    for pos, r in enumerate(lands):
        delta = radius[pos+1]-radius[pos] if pos+1 < len(radius) else None
        _require(r["_Zjzdmj"] == (str(delta) if delta else ""), "land", pos)
        emit("lands", "shenxubodyworldfanjiezudi", r, f"凡界族地{r['_Zdlevel']}级 {r['_Zdmj']}",
             "方圆按显示里数比较，未换算面积或人口。", extent_li=radius[pos], next_gain_li=delta)
    check("shenxubodyworldfanjiezudi", "九档 _Zdmj 相邻里数之差逐一等于 _Zjzdmj，末档为空。")

    stone = items[17923]
    _require("提升奇景与神道至宝的必备之物" in stone["_Desc"], "upgrade stone")
    for table, group, label, field, cap, method in (
        ("shenxuzhibao", "treasures", "至宝", "_ZbName", "_MaxLevel", "ShenXuWorldZhiBao"),
        ("shenxutiandiqijing", "wonders", "天地奇景", "_Name", "_Max", "ShenXuWorldTianDiQiJingData"),
    ):
        for r in load(table):
            emit(group, table, r, label + " · " + r[field],
                 "客户端 IsMax 读取上限。必需材料按道具说明，数量及属性效果未知。",
                 cap=r[cap], upgrade_item=dict(item_id=17923, name=stone["_Name"], quantity=None))
        check(table, f"{method}.IsMax 读取 {cap}，本版均为18。tableitem 17923 说明提升需神道原石。")
    return dict(sections), checks
