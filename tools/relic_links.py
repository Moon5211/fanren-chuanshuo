"""荒域、极乐界等独立配置。编号只在各自系统中解释。"""
from collections import Counter, defaultdict
import re

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def _require(ok, *where):
    if not ok:
        raise ValueError(("配置不符", *where))


def temple_budget(books, first, last, owned=()):
    """按禅寺编号闭区间计算每种未拥有书籍各换一次的珠子需求。"""
    if type(first) is not int or type(last) is not int or not 1 <= first <= last <= 10:
        raise ValueError("禅寺编号需在1至10内且起点不超过终点")
    owned = set(owned)
    total = {12660: 0, 12661: 0}
    selected = [b for b in books if first <= b["raw"]["_Temple"] <= last]
    _require(len(selected) == len({b["raw"]["_Reward"] for b in selected}) == 21*(last-first+1),
             "藏经阁缺项或重复")
    for b in selected:
        if b["raw"]["_Reward"] not in owned:
            total[b["currency_id"]] += b["raw"]["_Cost"]
    return dict(gold=total[12660], silver=total[12661])


def vine_progress(level, target, refined=0):
    """按古藤进度（配置ID减一）估计区间新增成熟果实可提供的固定点数。"""
    if (any(type(v) is not int for v in (level, target, refined))
            or not 0 <= level <= target <= 540 or not 0 <= refined <= 20):
        raise ValueError("进度须在0至540内且不回退，已炼化数须在0至20内")
    fruits = target//54 - level//54
    usable = min(fruits, 20-refined)
    return dict(mature=fruits, usable=usable, attack=300*usable, defence=300*usable,
                cultivation_efficiency=300*usable)


def build_relic_links(db):
    sections, checks = defaultdict(list), []

    def rows(t, cols="*"):
        return [dict(r) for r in db.execute(f"SELECT {cols} FROM apk_table{t} ORDER BY 1")]

    def add(key, t, raw, name, note, **data):
        sections["relic_"+key].append(dict(name=name, source=APK, table="table"+t, raw=raw,
                                            applicability=note, **data))

    def check(t, finding):
        checks.append(dict(table="table"+t, source=APK, finding=finding))

    names = dict(db.execute("SELECT _ID,_Name FROM apk_tableitem"))
    desc = dict(db.execute("SELECT _ID,_Desc FROM apk_tableitem WHERE _ID BETWEEN 12660 AND 12871 "
                           "OR _ID BETWEEN 17663 AND 17721 OR _ID IN (1990,1991,1996,16696,16697)"))
    npc = {r[0]: dict(id=r[0], name=r[1], level=r[2]) for r in db.execute(
        "SELECT _npcid,_name,_level FROM apk_tablenpc WHERE _npcid BETWEEN 5811 AND 5980 "
        "OR _npcid IN (SELECT _guard FROM apk_tableownerlesscave) "
        "OR _npcid IN (SELECT _NPCID FROM apk_tablehuangta) "
        "OR _npcid IN (SELECT _Npc FROM apk_tablejieshouchaoxue)")}
    realms = dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))
    temples = {r["_ID"]: r for r in rows("jileworld")}
    small = dict(db.execute("SELECT _ItemID,_Name FROM apk_tablebodymagicpowersmall"))
    _require("肉身小神通" in desc[12660] and "炼体诀" in desc[12661], "珠子用途")
    for r in rows("jileworldbookroom"):
        temple = temples[r["_Temple"]]
        i = r["_Reward"]
        if r["_Type"] == 1:
            _require(small[i] == names[i] and "肉身小神通" in desc[i], "小神通", i)
            coin, speed = 12660, None
        else:
            match = re.search(r"提高炼体速度(\d+)点", desc[i])
            _require(r["_Type"] == 2 and match and "炼体诀" in names[i], "炼体诀", i)
            coin, speed = 12661, int(match[1])
        add("books", "jileworldbookroom", r, names[i], "单本价格。珠种按物品说明与经书类型核对。",
            temple=temple["_Name"], currency_id=coin, currency=names[coin], speed=speed,
            linked_tables=["tablejileworld", "tableitem"])
    check("jileworldbookroom", "兑换界面读取类型、物品、价格。类型1按物品ID核对小神通，类型2按说明取炼体速度。"
          "物品12660、12661分别注明金珠与银珠用途。")

    tasks = defaultdict(list)
    for r in rows("jileworldtreasureroom"):
        k = r["_TempleID"]
        fight = r["_Type"] in (1, 2)
        enemies, material = [], None
        if fight:
            enemies = [npc[int(i)] for i in r["_Number"].strip(";").split(";")]
            _require(len(enemies) == 5 and all(e["name"] in r["_Word"] for e in enemies), "敌人", r["_ID"])
            label = "、".join(dict.fromkeys(e["name"] for e in enemies))
        else:
            (i, count), = pairs(r["_Number"])
            _require(r["_Type"] in (3, 4) and names[i] in r["_Word"], "交物", r["_ID"])
            material = dict(id=i, name=names[i], count=count)
            label = names[i]
        _require((r["_GoldBall"] > 0) == fight and (r["_SilverBall"] > 0) != fight, "奖励", r["_ID"])
        tasks[k].append(r)
        add("requests", "jileworldtreasureroom", {x: y for x, y in r.items() if x != "_Word"},
            temples[k]["_Name"]+"·"+label, "单条委托，保留重复敌人，不推定出场顺序、刷新次数。",
            enemies=enemies, material=material, reputation=r["_Reputation"],
            gold=r["_GoldBall"], silver=r["_SilverBall"])
    check("jileworldtreasureroom", "委托界面读取 _Number、声望、金银珠。类型1/2逐项匹配五个NPC，"
          "3/4匹配物品与数量，均按任务文本复核名称。")
    for k, t in temples.items():
        rep, = {r["_Reputation"] for r in tasks[k]}
        amount, = {r["_GoldBall"]+r["_SilverBall"] for r in tasks[k]}
        gap = t["_LianReputation"]-t["_Reputation"]
        costs = temple_budget(sections["relic_books"], k, k)
        manuals = [b for b in sections["relic_books"] if b["raw"]["_Temple"] == k and b["speed"]]
        speed = max(b["speed"] for b in manuals)
        # Preserve the original first match in bookroom ID order for older readers.
        fastest = [b["name"] for b in manuals if b["speed"] == speed]
        add("temples", "jileworld", t, t["_Name"],
            "从入寺最低声望起，仅做本寺等声望任务。按金银珠分别从零计算，不推定可重复次数。"
            "炼体时间、效果与费用单位未知。最快卷只比较基础炼体速度。",
            realm=realms[t["_Level"]], reputation_gap=gap, reputation_per_task=rep,
            tasks_to_refining=(gap+rep-1)//rep, book_costs=costs,
            fights_for_all_gold=(costs["gold"]+amount-1)//amount,
            deliveries_for_all_silver=(costs["silver"]+amount-1)//amount,
            highest_speed_book=fastest[0], highest_speed_books=fastest, speed=speed,
            linked_tables=["tablelevel", "tablejileworldtreasureroom", "tablejileworldbookroom"])
    check("jileworld", "CheckEnterTemple 读取境界与声望，禅寺另读 _LianReputation，炼体界面另读时间、费用、效果。"
          "本寺各委托声望相同，可按差额向上取整。")

    regions = {r["_ID"]: r for r in rows("wujinhuangyu")}
    abyss = {r["_ID"]: r for r in rows("guixuzhiyuan")}
    for k, a in abyss.items():
        region = regions[a["_MapID"]]
        _require(a["_Name"][:-2] == region["_Name"][:-2], "归墟", k)
        add("abyss", "guixuzhiyuan", a, a["_Name"], "按地图号与同名前缀匹配，开放状态未知。",
            region=region["_Name"], region_table="tablewujinhuangyu",
            vine_progress=[54*(k-1)+1, 54*k])
    check("guixuzhiyuan", "归墟界面读取渊名，_MapID 对应荒域同名前缀，十段依序与古藤名称一致。")
    _require(all(x in desc[17666] for x in ("300点攻击、防御、修炼效率", "最多可炼化20颗", "可结出10颗"))
             and "归墟古藤" in desc[17668], "归墟之果")
    vine = rows("guixugutengupgrade")
    _require(len(vine) == 541, "古藤总进度")
    for level, r in enumerate(vine):
        k = (level+53)//54
        star = (level-1)%18+1 if level else 0
        show = 4 if level and level%54 == 0 else ((level-1)%54//18+1 if level else 0)
        _require((r["_ID"], r["_Star"], r["_Show"]) == (level+1, star, show)
                 and (not k or r["_Name"].startswith(abyss[k]["_Name"][:-2])), "古藤", level)
        add("vine", "guixugutengupgrade", r, f"{r['_Name']}·进度{level}",
            "进度为ID减一。假设每段成熟取一果并炼化，累计固定点数不含比例效果。旧道法则用量未知。",
            progress=level, mature=show == 4, from_zero=vine_progress(0, level),
            fruit_id=17666, material_id=17668)
    check("guixugutengupgrade", "初始化与果实界面读取 _Show，十段各54步，第54步为成熟。"
          "物品17666确认古藤可结10颗、总炼化上限20颗，17668确认滋养材料。")

    for r in rows("huangta"):
        i = r["_ID"]
        enemy = npc[r["_NPCID"]]
        _require(enemy["name"] == f"第{i}层封印魔神" and r["_MapID"] == (i-1)//50+1, "荒塔", i)
        add("tower", "huangta", r, f"荒塔·{enemy['name']}", "地图号按每50层分段，不据此推定本源进度。",
            enemy=enemy, npc_table="tablenpc")
    check("huangta", "客户端读取 _MapID，_NPCID 接普通NPC，封印魔神名称逐层吻合，地图每50层一组。")
    _require("荒塔之源" in desc[1996] and "修复荒塔本源" in desc[17682], "荒塔修复")
    for r in rows("huangtasource"):
        grade, integrity = int(r["_Grade"]), int(r["_Integrity"])
        _require((grade-1)*27+integrity == r["_ID"] and 1 <= integrity <= 27, "荒塔本源", r)
        add("tower_source", "huangtasource", r, f"荒塔本源·{grade}品·完整度序号{integrity}",
            "完整度保留序号，未按百分比或碎片消耗解读。", relic_id=1996, repair_id=17682)
    check("huangtasource", "本源页同读品级与完整度，十品各27档。物品1996和17682互证修复材料，数量未知。")

    for r in rows("jieshouchaoxue"):
        enemy = npc[r["_Npc"]]
        layer, area = r["_CID"], r["_Name"][:2]
        _require(enemy["name"] == f"第{layer}层{area}劫兽"
                 and r["_Grid"] == (layer-1)//9+1
                 and r["_ID"] == (r["_Jyu"]-1)*81+layer, "劫兽", r)
        add("lairs", "jieshouchaoxue", r, r["_Name"], "重数在各劫域重新计数，不以模板等级推算攻防。",
            enemy=enemy, npc_table="tablenpc")
    check("jieshouchaoxue", "_Npc 对应同劫域同重数敌人，五域各81重，每九重一格。")
    forms = {r["_ID"]: r for r in rows("formation", "_ID,_Name,_Time")}
    for r in rows("ownerlesscave"):
        f = forms[r["_Zhen"]]
        add("caves", "ownerlesscave", r, r["_Name"], "阵法时间单位及减时规则未知，布局按原序保留。",
            guard=npc[r["_guard"]], formation=f, linked_tables=["tablenpc", "tableformation"])
    check("ownerlesscave", "洞府列表同读守卫NPC名和阵法名，详情读取阵法时间。_guard 与 _Zhen 分别按两表编号核对。")

    for r in rows("threepool"):
        n = r["_Level"]
        _require(r["_ID"] == n+1 and r["_Grade"] == (n+26)//27
                 and r["_stars"] == ((n-1)%27+1 if n else 0), "三池", n)
        add("pools", "threepool", r, f"三池{n}级·"+"/".join(r["_Name"+str(i)] for i in (1,2,3)),
            "同级三列名称按面板顺序保留，星数不代表升级消耗。")
    check("threepool", "三池面板同读三列名称与星数，等级0未凝聚，此后每品星数1至27循环。")
    for r in rows("destroytreasure"):
        (i, n), = pairs(r["_ItemNum"])
        (j, amount), = pairs(r["_ItemID"])
        _require(j == 34 and amount == 1 and n > 0, "销毁", r)
        add("destruction", "destroytreasure", r, f"{names[i]}×{n}·销毁配置",
            "按 TreasureData 商品与支付字段解析，只作风险提示，实际操作与确认规则未知。",
            payment=dict(id=i, name=names[i], count=n), output=dict(id=j, name=names[j], count=amount))
    check("destroytreasure", "TreasureData 读取两组物品对。_ItemID 均为1灵石，_ItemNum 含不同支付物和批量，不按字段名反解。")

    _require("混天鼎" in desc[17684], "大道之源")
    for r in rows("huntianding"):
        grade = r["_Grade1"]
        pills = []
        for i in range(17695, 17722):
            if names[i].startswith(grade):
                m = re.search(r"增加(\d+)点(攻击|防御|生命)", desc[i])
                _require(m and "混天鼎" in desc[i] and "大道之源" in desc[i], "元丹", i)
                pills.append(dict(id=i, name=names[i], attribute=m[2], points=int(m[1])))
        _require(len(pills) == 3, "品级", grade)
        add("cauldron", "huntianding", r, "混天鼎·"+grade, "按同品物品说明列服用效果，不推定鼎品解锁、出丹率或配方数量。",
            material_id=17684, pills=pills, linked_table="tableitem")
    check("huntianding", "混天鼎界面读取 _Grade1，按品名对照27种明示混天鼎和大道之源的元丹。")
    _require("提升玄黄母殿" in desc[16696] and "搭建玄黄母殿" in desc[16697], "玄黄母殿材料")
    for r in rows("xuanhuangmudian"):
        _require(r["_ID"] == r["_Level"]+1, "玄黄母殿", r)
        add("hall", "xuanhuangmudian", r, f"玄黄母殿{r['_Level']}级",
            "仅由物品说明核实建造与提升材料用途。未检出该表直接字段引用，各级用量未知。",
            build_materials=[names[16696], names[16697]], upgrade_material=names[16696],
            item_ids=[16696,16697])
    check("xuanhuangmudian", "仅核对 ID=等级+1 的0至100级索引及物品16696、16697的用途，未确认升级公式或客户端读取。")
    _require("魔渊" in desc[1990] and "魔渊" in desc[1991], "魔渊资源")
    for r in rows("demonabyss"):
        _require(r["_Name"].endswith("魔渊"), "魔渊", r)
        add("demon_abyss", "demonabyss", r, r["_Name"], "仅定位奖励界面名称。魔晶、魔神坛为系统关联物，不代表本渊必掉。",
            related_item_ids=[1990,1991], reward=None)
    check("demonabyss", "DemonAbyssItemRender 按 ID 选择，奖励界面读取渊名。物品1990、1991说明魔晶与魔神坛用途，具体奖励未知。")
    return dict(sections), checks
