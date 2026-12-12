"""Read-only Android 1.1.6 sword projections. UI references establish field usage only."""
from collections import Counter, defaultdict

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def _index(records, field):
    result = {}
    for r in records:
        key = r[field]
        if key in result:
            raise ValueError(("duplicate sword key", field, key))
        result[key] = r
    return result


def _require(ok, *context):
    if not ok:
        raise ValueError(("sword linkage mismatch", *context))


def mountain_budget(sections, cleared, target):
    """Sum configured costs from the first uncleared step through target, once each."""
    route = sections["sword_mountain"]
    if not 0 <= cleared <= target <= len(route):
        raise ValueError("需要 0 ≤ 已过关数 ≤ 目标关数 ≤ 剑山总关数")
    return sum(r["cost"] for r in route[cleared:target])


def sword_fitness_rows(db, chart):
    """Match only visible grade ticks. All prices come from the chart, never the APK."""
    _require(str(chart["guide_id"]) == "730529854058924822" and chart["ordinal"] == 13
             and chart["review"] == "完整结构化", "剑座消耗图来源")
    ui = chart["display_check"]
    assets = {o: (f, h) for o, f, h in db.execute(
        "SELECT ordinal,a.file,s.sha256 FROM guide_assets a JOIN assets s ON a.file=s.file "
        "WHERE guide_id=? AND ordinal IN (8,13)", (chart["guide_id"],))}
    for src in (ui, chart):
        _require(assets.get(src["ordinal"]) == (src["file"], src["sha256"]), "剑座图号、文件或摘要不符")
    ticks = dict(db.execute("SELECT _ID,_Grade FROM apk_tableswordfitness"))
    rows = []
    cumulative = 0
    _require(len(chart["records"]) == 101 and ui["ordinal"] == 8, "剑座档数或实机来源")
    for i, r in enumerate(chart["records"]):
        pct = i / 2
        cost = r["attack_intent_cost"]
        _require(type(cost) is int and (cost == 0 if i == 0 else cost > 0)
                 and cost == r["defense_intent_cost"], "攻防剑意不一致", i)
        cumulative += cost
        _require(r["fitness_pct"] == pct and r["intent_total"] == cumulative and
                 ticks.get(i + 1) == r["apk_grade_raw"] == i * 5, "剑座刻度或累计不一致", i)
        rows.append(dict(name=f"剑座契合度 {pct:g}%", fitness_pct=pct, intent_per_side=cost,
                         cumulative_per_side=cumulative, grade_raw=ticks[i + 1], matched_id=i + 1,
                         source_post=chart["source_post"], source_image=chart["file"],
                         scope="图13单侧剑意。旧包仅间接对照刻度，图8同帖，非独立样本。"))
    _require(ui["attack_pct"] == 41.5 and ui["defense_pct"] == 41 and
             ticks[84] == ui["attack_pct"] * 10 and ticks[83] == ui["defense_pct"] * 10,
             "实机剑座显示档位")
    return rows


def sword_fitness_budget(rows, *, side, current_pct, target_pct, available=None):
    """One seat at a time. Attack and defense use separate intent balances."""
    if side not in ("攻击", "防御"):
        raise ValueError("剑座须指定攻击或防御")
    if available is not None and (type(available) is not int or available < 0):
        raise ValueError("对应剑意须为非负整数")
    ticks = _index(rows, "fitness_pct")
    if any(type(v) not in (int, float) or v not in ticks for v in (current_pct, target_pct)):
        raise ValueError("只支持已核对的 0 至 50%，每档 0.5 个百分点，费用未知时不外推")
    if target_pct < current_pct:
        raise ValueError("目标契合度不能低于当前档")
    paid = ticks[current_pct]["cumulative_per_side"]
    needed = ticks[target_pct]["cumulative_per_side"] - paid
    result = dict(side=side, current_pct=current_pct, target_pct=target_pct, required_intent=needed,
                  available=available, missing=None, reachable_pct=None, remaining=None,
                  source_post=ticks[current_pct]["source_post"], source_image=ticks[current_pct]["source_image"],
                  scope="按攻略单侧累计差估算。两种剑意单独计算，未确认现服费用或实际属性增益。")
    if available is not None:
        best = max(k for k, r in ticks.items() if current_pct <= k <= target_pct
                   and r["cumulative_per_side"] - paid <= available)
        result.update(missing=max(0, needed - available), reachable_pct=best,
                      remaining=available - (ticks[best]["cumulative_per_side"] - paid))
    return result


def build_sword_links(db):
    sections = defaultdict(list)
    checks = []

    def load(kind):
        return [dict(r) for r in db.execute("SELECT * FROM apk_tablesword" + kind + " ORDER BY 1")]

    def emit(kind, r, name, applies, **fields):
        sections["sword_" + kind].append(dict(
            name=name, source=APK, table="tablesword" + kind,
            id=r.get("_ID", r.get("_Index")), raw=r, applies=applies, **fields))

    def check(kind, finding):
        checks.append(dict(table="tablesword" + kind, source=APK, finding=finding))

    items = _index(db.execute(
        "SELECT _ID,_Name,_Desc FROM apk_tableitem WHERE _ID=1694 OR _ID BETWEEN 16190 AND 16263"), "_ID")
    npcs = _index(db.execute(
        "SELECT _npcid,_name FROM apk_tablenpc WHERE _npcid BETWEEN 14331 AND 14501"), "_npcid")

    levels = _index(load("level"), "_ID")
    first = {}
    for i, r in levels.items():
        grade, minor = r["_MaxGrade"], r["_MinGrade"]
        first.setdefault(grade, i)
        _require((grade, minor) == ((0, 0) if i == 1 else
                                    ((i-2)//27+1, (i-2)%27+1)), "level", i)
        emit("level", r, r["_Name"] + str(minor), "剑道境界序列，未提供突破费用。",
             grade=grade, sublevel=minor)
    check("level", "UISwordRoom 读取 _Name、_MinGrade。未入品后九境各27档，_MaxGrade 为境界序号。")

    lines = _index(load("lines"), "_ID")
    gua = _index(load("iamge"), "_ID")
    stages = _index(load("stage"), "_ID")
    for i, stage in stages.items():
        _require(stage["_Name"] == levels[first[i]]["_Name"].replace("之境", "剑台"), "stage", i)
    ways = _index(load("way"), "_Name")
    for name, r in ways.items():
        stage = stages[r["_Jib"]]
        _require(stage["_Name"].replace("剑台", "之剑") == r["_JName"], "way", name)
        emit("way", r, name, "剑台按同阶同名对应，剑纹按 _Jianw 查表。",
             stage=stage["_Name"], line=lines[r["_Jianw"]]["_Jianw"])
    check("way", "UISwordStageItemRender3 同读 _Jianw 与 SwordLines._Jianw。_Jib 与剑台序号、_JName 前缀吻合。")
    check("stage", "九剑台名称与同序境界及道剑组逐一相符，UISwordClimbMountain 展示剑台名。")
    check("lines", "十种剑纹按 _ID 解道剑纹码，天至泽与场景 _Name1 同名，风雷按卦码区分。")

    total = 0
    seen = set()
    for step, r in enumerate(sorted(load("mountain"), key=lambda x: x["_Steps"]), 1):
        grade, gate = r["_Grade1"], r["_Grade3"]
        npc = npcs[r["_NpcID"]]["_name"]
        way = ways[npc.removesuffix("剑灵")]
        _require(step == r["_Steps"] and gate == first[grade] and grade == way["_Jib"]
                 and npc == way["_Name"] + "剑灵" and npc not in seen, "mountain", step)
        seen.add(npc)
        total += r["_Cost"]
        emit("mountain", r, f"剑山第{step}关 {npc}",
             "按 _Grade3 对应境界首档。每关一次累加 _Cost，单位、重试扣费及实际通关条件未知。",
             step=step, npc=npc, way_id=way["_ID"], way_name=way["_Name"],
             stage=stages[grade]["_Name"], gate_level_id=gate, gate_name=levels[gate]["_Name"],
             cost=r["_Cost"], cumulative_cost=total)
    _require(len(seen) == len(ways), "mountain coverage")
    check("mountain", "UISwordClimbMountain 读取 _Grade3、_NpcID、_Cost。_Grade3 对应各境首档，按 _Steps 排序，NPC 去剑灵后缀唯一匹配道剑。")

    broken = _index(load("broken"), "_PropID")
    for prop, r in broken.items():
        item = items[prop]
        emit("broken", r, item["_Name"], "按道具ID查残剑，完好度为道具说明概率，与探索掉率分开。",
             item_id=prop, description=item["_Desc"], name_conflict=item["_Name"] != r["_Name"])
    check("broken", "_PropID 对应 tableitem。16209 残剑表写鸿蒙攻击残剑，道具名与描述为鸿蒙防御残剑，保留冲突。")

    valleys = _index(load("valley"), "_ID")
    for i, r in valleys.items():
        gate = first[r["_MaxGrade"]]
        output = [int(x) for x in r["_Output"].strip(";").split(";")]
        relics = [broken[x] for x in output if x in broken]
        _require(len(relics) == 2 and all(x["_Name1"].replace("之剑", "剑冢") == r["_Name"]
                                        for x in relics), "valley", i)
        emit("valley", r, r["_Name"], "按 _MaxGrade 匹配境界首档。产出为展示清单，概率和数量未知。",
             gate_level_id=gate, gate_name=levels[gate]["_Name"], npc=npcs[r["_Npc"]]["_name"],
             outputs=[dict(item_id=x, name=items[x]["_Name"]) for x in output])
    check("valley", "UISwordValleyitems 同读境界与剑冢 _MaxGrade，首冢为0，其余2至9。_Npc 查剑煞，_Output 含各阶两件残剑。")

    scenes = _index(load("valleysence"), "_Gua")
    labels = defaultdict(list)
    for r in load("valleysencename"):
        labels[r["_type"], r["_Show"]].append(dict(id=r["_ID"], name=r["_Name"]))
    for code, r in scenes.items():
        candidates = labels.pop((r["_Type"], r["_Name1"]))
        _require(candidates and gua[code]["_Gua"] == r["_Name2"]
                 and lines[code]["_Jianw"] == r["_Name1"] + "纹", "scene", code)
        emit("valleysence", r, r["_Name1"] + "卦景 " + r["_Name2"],
             "按场景类型与名称列出候选地点，实际抽取未知。", candidates=candidates)
    _require(not labels, "unused locations")
    counts = Counter()
    for r in sorted(load("valleystep"), key=lambda x: (x["_Jianz"], x["_Steps"])):
        i, code = r["_Jianz"], r["_Gua"]
        counts[i] += 1
        scene = scenes[code]
        valley = valleys[i]["_Name"]
        conflict = r["_Name"] != valley
        _require(not conflict or (i, r["_Name"], valley) == (3, "皇道剑宗", "皇道剑冢"),
                 "valley name", i)
        _require(r["_Steps"] == counts[i]
                 and r["_GuaName"] == scene["_Name2"], "route", r["_ID"])
        emit("valleystep", r, f"{valley}第{r['_Steps']}步 {r['_GuaName']}",
             "按 _Jianz 查剑冢，配置卦序未绑定固定事件。", valley=valley, name_conflict=conflict,
             scene_id=scene["_ID"], scene=scene["_Name1"])
    _require(counts == {i: r["_Steps"] for i, r in valleys.items()}, "route length")
    check("valleystep", "_Jianz 对应九冢各20步连续。3号全写皇道剑宗，剑冢表写皇道剑冢。_GuaName 与场景卦名一致。")
    check("valleysence", "_Gua 对应卦码，风为6巽、雷为5震，不可直接套场景序号。")
    check("iamge", "_ID 3至10的 _Gua 与八种场景及路线卦名对应。")
    check("valleysencename", "_type 和 _Show 对应场景 _Type 和 _Name1，覆盖41个候选地点。")
    for r in load("valleyevent"):
        emit("valleyevent", r, r["_Show"], "剑冢事件文案模板，参数与触发概率未知。")
    check("valleyevent", "UISwordGraveExplorePanel 使用六类事件的 _Type 和 _Text1 至 _Text4，文案占位符不作奖励值。")

    offers = {}
    for r in load("builing"):
        (prop, qty), = pairs(r["_ItemID"])
        (currency, amount), = pairs(r["_ItemNum"])
        offer = dict(index=r["_Index"], item_id=prop, quantity=qty, cost_id=currency,
                     currency=items[currency]["_Name"], amount=amount, times=r["_Times"])
        if r["_Type"] in (1, 2):
            _require(prop not in offers, "duplicate offer", prop)
            offers[prop] = offer
        emit("builing", r, f"剑楼 {amount}{offer['currency']}换{qty}{items[prop]['_Name']}",
             "按两侧道具描述判定兑换方向，_Times 周期和实际在售未知。", **offer)
    check("builing", "TreasureData 读取 _ItemID、_ItemNum、_Times。剑印、剑珠说明支持兑换方向。剑纹5换1珠，1珠换1纹。")

    for r in load("spell"):
        prop = r["_PropID"]
        desc = items[prop]["_Desc"]
        a, b = r["_Effect1"], r["_Effect2"]
        _require(items[prop]["_Name"] == r["_Jianj"] and
                 f"每百年产出的剑气与剑意将增幅{a}%，残剑的残存的剑气与剑意将会增幅{b}%" in desc,
                 "spell", prop)
        emit("spell", r, r["_Jianj"], "剑匣内道剑每百年产出与残剑残存的剑气、剑意，叠加方式未知。兑换仅为配置。",
             production_pct=a, residual_pct=b, description=desc, exchange=offers[prop])
    check("spell", "20本逐项核对道具说明与剑楼配置。每本道剑3%、残剑5%，10本各2500剑印，10本各30上品灵石，未确认在售。")

    for r in load("matrix"):
        prop = r["_PropID"]
        role = {1: "攻击", 2: "防御"}[r["_Type1"]]
        desc = items[prop]["_Desc"]
        _require(items[prop]["_Name"] == r["_Name"] and role + "道剑" in desc, "matrix", prop)
        codes = [r[f"_Pos{i}"] for i in range(1, 9)]
        emit("matrix", r, r["_Name"], "按阵位码对照剑纹，用于核对排列。未确认消耗、加成比例或在售。",
             role=role, description=desc, exchange=offers[prop],
             positions=[lines[x]["_Jianw"] for x in codes])
    check("matrix", "GetPos 读取八位。18阵为3至10排列，两仪微尘全2、太极阴阳全1。_Type1 攻防按20条道具描述核对。")
    for r in load("matrixupgrade"):
        emit("matrixupgrade", r, r["_Name"] + str(r["_Grade"]) + "级",
             "剑阵共用显示序列，升级费用及具体阵法当前等级未知。")
    check("matrixupgrade", "UISwordMatrixInfo 读取 _Name、_Grade。九组各1至9级，与20阵的 _ID 分开。")
    return dict(sections), checks
