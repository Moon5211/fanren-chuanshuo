"""Static cultivation references and conditional budgets for Android 1.1.6."""
from collections import Counter, defaultdict
import re

APK = "Android APK 1.1.6"


def _rows(db, table, order="_ID"):
    return db.execute(f"SELECT * FROM apk_table{table} ORDER BY {order}")


def _ids(text):
    return [int(x) for x in text.rstrip(";").split(";")]


def _pairs(text):
    return [tuple(map(int, x.split(","))) for x in text.rstrip(";").split(";")]


def _row(name, table, linked=(), *, scope, **values):
    return dict(name=name, source=APK, table="table"+table, scope=scope,
                linked_tables=["table"+t for t in linked], **values)


def _learning(db, items, levels, out):
    books = []
    for r in _rows(db, "daoshu"):
        name, desc = items[r["_ItemID"]]
        realm = levels[r["_Level"]].removesuffix("1阶")
        if (r["_Name"] != name or f"修为{r['_Exp']}点" not in desc or "只能学习一次" not in desc
                or realm not in desc):
            raise ValueError(("道书描述差异", name))
        books.append(_row(name, "daoshu", ("item", "level"),
                          item_id=r["_ItemID"], level_id=r["_Level"], realm=realm,
                          xp_once=r["_Exp"], scope="说明限读一次。境界条件按原书说明核对。"))
    out["path_books"] = books
    recipes = list(_rows(db, "gongfanoname"))
    keys = {key for r in recipes for key in _ids(r["_Gong"])}
    skills = {s["_ID"]: s for s in db.execute(
        "SELECT * FROM apk_tablegongfa WHERE _ID IN (" + ",".join("?" for _ in keys) + ")", tuple(sorted(keys)))}
    manuals = []
    for r in recipes:
        choices = []
        for key in _ids(r["_Gong"]):
            s = skills[key]
            costs = [s[f"_Cost{i}"] for i in range(2, 11)]
            choices.append({"id": key, "name": s["_Name"], "effect": s["_Effect"], "costs_2_to_10": costs})
        manuals.append(_row(items[r["_ItemID"]][0], "gongfanoname", ("item", "gongfa"),
                            item_id=r["_ItemID"], candidates=choices,
                            scope="悟道室参悟候选。未推定等概率、必得或消耗单位。"))
    out["path_manuals"] = manuals
    graph = {r["_ID"]: _ids(r["_Near"]) for r in _rows(db, "gongfagodnearpos")}
    for r in _rows(db, "gongfagod"):
        primary = {k for k, _ in _pairs(r["_Primary"])}
        other = {k for k, _ in _pairs(r["_Secondary"])}
        if primary != set(range(79, 85)) or other != set(range(1, 79)) or primary | other != graph.keys():
            raise ValueError(("功法位置覆盖不符", r["_ID"]))
    nodes = []
    for key, nearby in graph.items():
        if any(key not in graph[n] for n in nearby):
            raise ValueError(("非双向功法邻接", key))
        nodes.append(_row(f"神功位置{key}", "gongfagodnearpos", ("gongfagod",),
                          scope="主副位按功法配置核对。邻接列表剔除自指，原始列表保留，不推断激活顺序。",
                          id=key, primary=key >= 79, near_raw=nearby,
                          neighbors=[n for n in nearby if n != key]))
    out["path_nodes"] = nodes
    cases = defaultdict(list)
    for r in _rows(db, "daoyandanxia"):
        cases[r["_PropID"]].append(r["_ID"])
    result = []
    for code, refs in cases.items():
        box, text = items[code]
        name = re.search(r"领取(.+?丹)。", text)[1]
        pill, desc = db.execute("SELECT _ID,_Desc FROM apk_tableitem WHERE _Name=?", (name,)).fetchone()
        m = re.search(r"永久增加(\d+)点(.+?)，此枚丹药服用超过(\d+)颗会产生丹毒", desc)
        if not m or len(refs) != 5 or name + "匣" != box:
            raise ValueError(("丹匣说明不符", box))
        result.append(_row(box, "daoyandanxia", ("item",),
                           item_id=code, config_ids=refs, pill=name, pill_id=pill, stat=m[2],
                           gain_per_pill=int(m[1]), toxicity_threshold=int(m[3]),
                           scope="五条引用未标明领取次数、境界或每次数量。"))
    out["path_cases"] = result


def _declines(db, items, levels):
    upgrades = defaultdict(list)
    for r in _rows(db, "tianrenwushuiupgrade"):
        upgrades[r["_Type"]].append(r)
    air = defaultdict(lambda: defaultdict(list))
    for r in _rows(db, "wuqichaoyuan"):
        air[r["_Type"], r["_Name1"]][r["_Name2"]].append(r["_Star"])
    result = []
    for r in _rows(db, "tianrenwushui"):
        rows = upgrades[r["_Type"]]
        fruit_id, = {x["_Needitem"] for x in rows}
        fruit, desc = items[fruit_id]
        repair, repair_text = items[r["_Consume1"]]
        gas, gas_text = items[r["_Consume2"]]
        gain = re.search(r"每服用一颗可增加(.+?)的(\d+)点攻击与防御属性[、，](\d+)点生命属性", desc)
        if (not gain or gain[1] != r["_Air"] or r["_Name4"] not in desc or r["_Name1"] not in repair_text
                or r["_Air"] not in gas_text or r["_Consume2"] != r["_Consume3"]):
            raise ValueError(("衰劫道具不符", fruit))
        stages = []
        if len(rows) != r["_Level1"] or len(rows) % 11:
            raise ValueError("衰相等级总数异常")
        for offset in range(0, len(rows), 11):
            group = rows[offset:offset + 11]
            grade, = {x["_Grade1"] + x["_Grade2"] for x in group}
            if any((x["_Level"], x["_Repair"], x["_Overcome"]) != (offset+i+1, i, int(i == 10))
                   for i, x in enumerate(group)):
                raise ValueError(("衰相进度异常", grade))
            stages.append({"grade": grade, "first_level": offset + 1, "overcome_level": offset + 11})
        stars = air[r["_Type"], r["_Air"]]
        if list(stars.values()) != [[0]] + [list(range(1, 28))] * 10:
            raise ValueError("五气星序异常")
        result.append(_row(r["_Name1"], "tianrenwushui",
                           ("tianrenwushuiupgrade", "wuqichaoyuan", "item", "level"),
                           id=r["_Type"], realm=levels[r["_Level2"]], level_id=r["_Level2"],
                           trial=r["_Name4"], domain=r["_Name2"], nest=r["_Name3"], repair_item=repair,
                           gas=gas, air=r["_Air"], air_grades=list(stars), stages=stages, fruit=fruit,
                           fruit_id=fruit_id, fruit_gain={"攻击": int(gain[2]), "防御": int(gain[2]), "生命": int(gain[3])},
                           scope="每阶段修复标记0至10，末级_Overcome=1。境界为_Level2对应名，过劫用果阈值待核。"))
    return result


def _heaven(db, items, out):
    npcs = {n[0]: {"name": n[1], "level": n[2], "id": n[0]} for n in db.execute(
        "SELECT _npcid,_name,_level FROM apk_tablenpc WHERE _npcid BETWEEN 14845 AND 14954")}
    roads = {r["_LocationID"]: list(map(int, r["_Contact"].split(","))) for r in
             _rows(db, "tianmuxinglu", "_LocationID")}
    pos = defaultdict(list)
    for r in _rows(db, "tianxinyinjiposition"):
        npc = npcs[r["_Npc"]] if r["_Npc"] else None
        if npc and npc["name"] != r["_PName"] + "镇守":
            raise ValueError(("印记守卫异名", r["_ID"]))
        pos[r["_Txyj"]].append({"position": r["_Position"], "name": r["_PName"], "npc": npc})
    grades = defaultdict(list)
    for r in _rows(db, "tianxinyinjiupgrade"):
        grades[r["_Grade"]].append(r["_Stars"])
    sha = {r["_ID"]: r for r in _rows(db, "tiandaozhisha")}
    insight = defaultdict(list)
    for r in _rows(db, "tiandaolingwu"):
        rank = int(r["_Grade"])
        lo, hi = _pairs(r["_Name"])[0]
        if (lo, hi) != (rank*5-4, rank*5) or not lo <= r["_ID"] <= hi:
            raise ValueError("天道感悟分组异常")
        insight[rank].append(r)
    tombs = {}
    for r in _rows(db, "tianmu"):
        key, sky = r["_ID"], r["_Name1"].removesuffix("之墓")
        mark = pos[r["_Skyyj"]]
        avatar = npcs[r["_NpcID"]]
        group = insight[key]
        stages = [x["_Name3"] for x in group]
        foes = [sha[x["_ID"]]["_Name"] for x in group]
        item, = {items[x["_Ganwu"]][0] for x in group}
        if (any(key not in roads[n] for n in roads[key]) or avatar["name"] != sky+"化身"
                or [x["position"] for x in mark] != list(range(1, 12))
                or not all(x["name"].startswith(r["_Name2"]) for x in mark)
                or grades[sky+"境"] != list(range(1, 28)) or item != sky+"之道感悟"
                or any(x["_Name1"] != sky+"境" for x in group) or not all(x.startswith(sky) for x in foes)):
            raise ValueError(("天墓分组不一致", key))
        tombs[key] = _row(r["_Name1"], "tianmu",
                          ("npc", "tianmuxinglu", "tianxinyinjiposition", "tianxinyinjiupgrade",
                           "tiandaolingwu", "tiandaozhisha", "item"),
                          id=key, avatar=avatar, mark=r["_Name2"], positions=mark,
                          neighbors=roads[key], stars=grades[sky+"境"], insight=item, stages=stages,
                          enemies=foes, scope="星路按同号地点关联。五档名与五煞同域，不推定逐档绑定或通行条件。")
    out["path_tombs"] = list(tombs.values())
    bases = {r["_ID"]: r for r in _rows(db, "xiantianjichudadao")}
    paths, used = [], []
    for r in _rows(db, "xiantiandadao"):
        site = tombs[r["_Tmu"]]["name"]
        name = site.removesuffix("之墓") + r["_Name2"]
        ids = _ids(r["_Jcdd"])
        used.extend(ids)
        (code, qty), = _pairs(r["_Cost"])
        mat, text = items[code]
        if (Counter(bases[i]["_Type"] for i in ids) != {2: 9, 3: 9, 4: 9}
                or not all(bases[i]["_Name"].startswith(name) for i in ids) or site not in text):
            raise ValueError(("先天大道材料或基础条目不对应", name))
        paths.append(_row(name, "xiantiandadao", ("tianmu", "xiantianjichudadao", "item"),
                          id=r["_ID"], path=r["_Name2"], tomb=site, cost={mat: qty}, cost_item_id=code,
                          base_ids=ids, scope="按_Cost单笔标价。27个基础编号未作为购买次数。"))
    if sorted(used) != sorted(bases):
        raise ValueError("基础大道引用缺失或重复")
    out["path_dao"] = paths
    rewards = []
    for table, label in (("tiandaokuizeng", "天道馈赠"), ("dadaochouqin", "大道酬勤"),
                         ("dadaochouqinmomei", "磨灭煞气")):
        for r in _rows(db, table):
            reward = {items[k][0]: n for k,n in _pairs(r["_Reward"])}
            info = {}
            if table == "tiandaokuizeng":
                scope = "按指定煞类和净化数量列单档奖励，未确认累领规则。"
                suffix, = {x["_Name"][2:] for x in sha.values() if x["_Type"] == r["_Type"]}
                if r["_Show"] != f"净化{r['_Condition']}只天道{suffix}":
                    raise ValueError(("净化阈值异常", r["_Show"]))
                info.update(enemy=suffix, threshold=r["_Condition"])
            elif table == "dadaochouqin":
                scope = "保留名次范围与条件原值，未确认上榜、名次和参与奖励能否叠加。"
                info.update(rank_raw=r["_Rank"], condition_raw=r["_Condition"])
            else:
                scope = "按展示文本将 _Rank 作为累计磨灭煞气量，按单档列奖励。"
                info.update(threshold=r["_Rank"])
            linked = ("item", "tiandaozhisha") if table == "tiandaokuizeng" else ("item",)
            rewards.append(_row(r["_Show"], table, linked, scope=scope,
                                category=label, id=r["_ID"], reward=reward, **info))
    out["path_rewards"] = rewards

def _origins(db, out):
    pages = {x["_ID"]: x for x in _rows(db, "shenmobenyuan")}
    result, used = [], []
    for r in _rows(db, "shenmobenyuantu"):
        ids = _ids(r["_Include"])
        if len(ids) != 18 or any(pages[i]["_Bytu"] != r["_ID"] or
                                 not pages[i]["_Name"].startswith(r["_Name"][:-1]) for i in ids):
            raise ValueError(("神魔本元引用不符", r["_Name"]))
        used.extend(ids)
        result.append(_row(r["_Name"], "shenmobenyuantu", ("shenmobenyuan",),
                           id=r["_ID"], part_ids=ids, rate_raw=r["_Rate"],
                           add_raw=[list(pair) for pair in _pairs(r["_Add"])],
                           scope="属性代码与倍率保留原值。未将_Rate当作百分比。"))
    if sorted(used) != sorted(pages):
        raise ValueError("本元图覆盖异常")
    out["path_demons"] = result
    origins = defaultdict(list)
    for r in _rows(db, "dadaobenyuan"):
        if not r["_Name"].startswith(r["_DName"]):
            raise ValueError("大道本源标题差异")
        origins[r["_Ddao"], r["_DName"]].append({"id": r["_ID"], "type_raw": r["_Type"]})
    out["path_origins"] = [
        _row(name, "dadaobenyuan", id=key, parts=parts,
             scope="按 _Ddao 与 _DName 分组，组内保留原始ID和类型码，不按编号绑定棋位。")
        for (key, name), parts in origins.items()]
    misc = out["path_misc"] = []
    board = [r["_IP"] for r in _rows(db, "dadaoqipan")]
    misc.append(_row("大道棋盘", "dadaoqipan", positions=board, scope="棋位按编号排列，361个位置与360个本源未强行配对。"))
    titles = [r["_LevelName"] for r in _rows(db, "daoyuandian")]
    if titles != ["未凝聚道源"] + [f"{i}品道源" for i in range(1, 2001)]:
        raise ValueError("道源品阶变化")
    misc.append(_row("道源殿", "daoyuandian", initial=titles[0], first=titles[1], last=titles[-1],
                     scope="仅品阶名称，未列逐级消耗。"))
    for kind, name, lo, hi in db.execute("""SELECT _type,_Name,MIN(_index),MAX(_index)
             FROM apk_tablezichuanggongfa GROUP BY _type,_Name ORDER BY _type"""):
        misc.append(_row("自创功法"+name, "zichuanggongfa", type=kind, first_id=lo, last_id=hi,
                         scope="仅分组和属性名。无法据行数推算增幅。"))
    domains = dict(db.execute("SELECT _ID,_Name FROM apk_tablewujinhuangyu"))
    maps = defaultdict(list)
    for node in db.execute("""SELECT _Type,_Jid,_Map,_Name,_ID FROM apk_tablewujinhuangyumap
                              WHERE _Type IN (2,7) ORDER BY _ID"""):
        maps[node["_Type"], node["_Jid"], node["_Map"], node["_Name"]].append(node["_ID"])
    altars = defaultdict(list)
    for r in _rows(db, "dadaojitai"):
        key = r["_JId"] + 1
        if domains[key].replace("之域", "祭台") != r["_JtName"] or r["_ZProgress"] != 6:
            raise ValueError("祭台所属域名称异常")
        altars[key, r["_JtName"]].append(r["_Progress"])
    for (key, name), progress in altars.items():
        matches = maps.pop((7, key-1, key, name.replace("祭台", "残缺祭台")), [])
        misc.append(_row(name, "dadaojitai", ("wujinhuangyu", "wujinhuangyumap"),
                         domain_by_name=domains[key], progress=progress,
                         matching_map_nodes=matches, scope="同组残缺祭台未逐点绑定进度。"))
    courts = []
    for r in _rows(db, "daoting"):
        if r["_Name"].replace("道庭", "道主") != r["_Master"] or r["_level"] != r["_Map"]:
            raise ValueError("道庭名称或地图组不符")
        matches = maps.pop((2, r["_ID"], r["_Map"], r["_Name"]), [])
        courts.append(_row(r["_Name"], "daoting", ("wujinhuangyu", "wujinhuangyumap"),
                           id=r["_ID"], master=r["_Master"], map_raw=r["_Map"],
                           domain_candidate=domains[r["_Map"]], matching_map_nodes=matches,
                           scope="地图节点同名、同域且_Jid相同。" if matches else "地图缺少对应节点，所属域为同号候选。"))
    if maps:
        raise ValueError("荒域道庭或祭台地图引用有变化")
    out["path_courts"] = courts


FINDINGS = {
    "daoshu": "ShuGeItem.OnClickedItem 读_ItemID。28本名称、_Exp、境界与一次学习限制逐本核对物品说明。",
    "gongfanoname": "SystemCave.GetNoNameMagics 同读_Gong与_ItemID。11卷各连5个功法编号，_Cost2至10取对应功法表原值。",
    "gongfagodnearpos": "GongFaGodItem.Init 读_Near。54部功法主位79至84、副位1至78。邻接双向，78号还含自身，保留原值另列去自身邻接。",
    "daoyandanxia": "UIDanXiaPanel.OnRefreshDanXia 读_PropID。60行指向12款丹匣，各出现5次。按说明匹配丹药属性和超过75颗产生丹毒的提示。",
    "zichuanggongfa": "UIFeelWayCreateMagic.UpdateState 读_Name，90行按5种类型各18行，未列数值。",
    "tianrenwushui": "TianRenWuShuiTypeData.get_state 读_Level2。五衰的_Consume1为劫源，_Consume2与3同为对应元气，道具描述区分用途。",
    "tianrenwushuiupgrade": "UiTianRenWuShuaiAttributeItem1.OnRefreshData 读_Repair与_Needitem。2475级按五衰各45段，每段11行，_Repair 0至10且仅末行_Overcome=1。劫源果的累计数量门槛未明。",
    "wuqichaoyuan": "UiTianRenWuShuaiAttributeItem2.OnRefreshData 读_Name2与_Star。五组_Name1与_Air一致，每组含未凝聚和十境各27星。",
    "tianmu": "10墓_NpcID连同名化身。HeavenTombEntry.SetComponent 读墓名和印记名。",
    "tianmuxinglu": "RoadPointItem..ctor 读_Contact，10地点邻接全部双向。地点与墓按同编号候选关联，实际通行条件待核。",
    "tianxinyinjiposition": "UIHeavenTombMarkitems.Update 读_Npc。_Txyj连_Skyyj，每墓附近位为0，另十位均连同名镇守。",
    "tianxinyinjiupgrade": "UIHeavenTombMarkInfo.OnRefreshPanel 读_Grade与_Stars，未凝聚0星后十境各27星，未列碎片成本。",
    "xiantiandadao": "UIHeavenTombXianTianDaDao.OnRefreshPanel 读_Cost。100条标价均为本墓法则200，物品说明对应该墓。未按基础项数倍乘。",
    "xiantianjichudadao": "UIHeavenTombDaDaoInfoitems.OnRefreshData 读_Type。先天大道_Jcdd各连27项同名基础大道，编号覆盖2700项无重复。各组_Type码2、3、4各9项。",
    "tiandaolingwu": "UIHeavenTombUnderstandPanel.OnRefreshPanel 读_Ganwu及三个名称。十境各五阶，同组指向同名之道感悟。",
    "tiandaozhisha": "50条按天名和类型区分贪嗔痴慢疑，UIHeavenTombDestoryItem.OnRefreshData 读_Name。",
    "tiandaokuizeng": "UIHeavenTombUnderstandRewardItemRender.Update 读取条件与奖励。25行净化数量、煞名和类型逐条核对。",
    "dadaochouqin": "14行阶梯奖励核对道具，UIHeavenTombBoss.OnClickButtons 读取_Condition。名次奖励和参与奖励分列，未假设叠加。",
    "dadaochouqinmomei": "13行总计磨灭煞气档位，_Rank数值与名次表区分。UIHeavenBossRewardItemRender1.Update 读取奖励和文字。",
    "shenmobenyuantu": "ShenMoBenYuanData.IsActiveBenYuanByPos 读取_Include。44图各18项，按编号清单关联，不按图序切分。",
    "shenmobenyuan": "UIWuJinHuangYuShenMoBenYuanAllTipsItemRender2.Update 读_Name。792个_Bytu全部反向指回包含该项的本元图，名称相符。第19项白虎指向图4。",
    "dadaobenyuan": "UIDaoYaunItemRender3.Update 读_Ddao、_Name和_Type。五组各72项，三种类型各24项。",
    "dadaoqipan": "UIDaDaoBenYuanTips.OnRefreshPanel 读_IP，361个不同棋位名，不能用编号直接等同360个本源。",
    "daoyuandian": "UIDaoYuanDianPanel.OnRefreshPanel 读_LevelName，未凝聚及1至2000品全部与编号匹配。",
    "daoting": "HuangYuOfficerData.GetSelfOfficerName 读_Master。90个道庭与道主名对应，前36个按_Jid、_Map和全名匹配荒域地图类型2，其余54个无对应节点。",
    "dadaojitai": "UIDaDaoJiTaiPanel.OnRefreshPanel 读_JtName和_ZProgress。9组各6档，与荒域第2至10域逐名匹配。第2至4域另有18个地图类型7节点同组对应。"
}


def build_path_links(db):
    items = {r[0]: (r[1], r[2]) for r in db.execute("""SELECT _ID,_Name,_Desc FROM apk_tableitem
        WHERE _ID BETWEEN 276 AND 286 OR _ID BETWEEN 372 AND 399 OR _ID BETWEEN 16160 AND 16690
        OR _ID BETWEEN 17910 AND 17930""")}
    levels = dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))
    out = {"path_declines": _declines(db, items, levels)}
    _learning(db, items, levels, out)
    _heaven(db, items, out)
    _origins(db, out)
    return out, [{"table": "table"+k, "source": APK, "finding": v} for k, v in FINDINGS.items()]


def _qty(n):
    if type(n) is not int or n < 0:
        raise ValueError("请输入非负整数")
    return n


def dao_budget(paths, selected_ids, stock=None):
    """One displayed price per selected configuration. No unverified repeat multiplier."""
    by_id = {r["id"]: r for r in paths}
    total, seen = Counter(), set()
    for i in selected_ids:
        if _qty(i) not in by_id or i in seen:
            raise ValueError("先天大道编号无效或重复")
        seen.add(i)
        total.update(by_id[i]["cost"])
    return {"cost": dict(total), "shortfall": {k: max(0, v-_qty((stock or {}).get(k, 0))) for k,v in total.items()}}


def skill_cost(candidate, current, target):
    if not 1 <= _qty(current) <= _qty(target) <= 10:
        raise ValueError("功法重数须在1至10内且不能倒退")
    return sum(candidate["costs_2_to_10"][current-1:target-1])


def case_budget(case, consumed, available):
    remaining = max(0, case["toxicity_threshold"] - _qty(consumed))
    count = min(remaining, _qty(available))
    return {"pill": case["pill"], "remaining_before_toxicity": remaining, "count": count,
            "stat": case["stat"], "gain": case["gain_per_pill"] * count}


def fruit_gain(decline, count):
    return {key: value * _qty(count) for key, value in decline["fruit_gain"].items()}
