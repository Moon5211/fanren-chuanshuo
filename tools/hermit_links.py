"""Demon ancestral grounds. Keep map templates, scripts, shop limits and item text separate."""
from collections import Counter, defaultdict
import re

APK = "Android APK 1.1.6"


def _ids(raw):
    return [int(v) for v in raw.rstrip(";").split(";")]


def _pair(raw):
    code, count = map(int, raw.rstrip(";").split(","))
    if count < 1:
        raise ValueError(("祖庭物品数量异常", raw))
    return code, count


def _sites(db, items):
    npcs = {row["_npcid"]: row for row in db.execute(
        "SELECT _npcid,_name,_level FROM apk_tablenpc WHERE _npcid BETWEEN 14601 AND 14753")}

    def guard(code, prefix):
        npc = npcs[code]
        if not npc["_name"].startswith(prefix):
            raise ValueError(("祖庭镇守与区域不匹配", code, prefix))
        return {"npc_id": code, "guard": npc["_name"], "npc_level": npc["_level"]}

    result = {}
    for table, area in (("zulongmountain", "祖龙山"), ("fenghuangchao", "凤凰巢"), ("qilindong", "麒麟洞")):
        for r in db.execute(f"SELECT * FROM apk_tabledemonbase{table} ORDER BY _ID"):
            code, count = _pair(r["_cost1" if table == "qilindong" else "_cost"])
            token, desc = items[code]
            if count != 1 or f"额外探索1次{area}，每百年仅可使用1枚" not in desc:
                raise ValueError(("探索信物用途不符", token, area))
            entry = {"name": r["_Map"], "area": area, "id": r["_ID"], "num1_raw": r["_Num1"],
                     **guard(r["_NpcID"], r["_Map"]), "extra_exploration_token": token,
                     "source": APK, "scope": "镇守等级为NPC模板值。信物用于额外探索，常规探索消耗待核。"}
            if area == "麒麟洞":
                essence, text = items[r["_PropID"]]
                if "用于修复" + r["_Name"] not in text:
                    raise ValueError(("麒麟道源与本源不符", essence))
                entry.update(origin=r["_Name"], byuan_raw=r["_Byuan"], repair_item=essence,
                             repair_item_id=r["_PropID"])
            else:
                entry["positions"] = []
            result[area, r["_ID"]] = entry
    for r in db.execute("SELECT * FROM apk_tabledemonbasezulongstage ORDER BY _Mountain,_Position"):
        parent = result["祖龙山", r["_Mountain"]]
        parent["positions"].append({"id": r["_ID"], "position": r["_Position"], "name": r["_PName"],
                                    **guard(r["_Npc"], parent["name"])})
    prev = None
    for r in db.execute("SELECT * FROM apk_tabledemonbasefenghuangchaochild ORDER BY _ID"):
        parent = result["凤凰巢", r["_Map"]]
        if r["_PreID"] != (prev["_ID"] if prev else 0) or parent["name"].removesuffix("之巢") not in r["_Name"]:
            raise ValueError(("凤凰子巢前置或主巢不符", r["_ID"]))
        parent["positions"].append({"id": r["_ID"], "name": r["_Name"], "prior_id": r["_PreID"],
                                    "prior_name": prev["_Name"] if prev else None, **guard(r["_Npc"], r["_Name"])})
        prev = r
    for (area, key), site in result.items():
        if area == "祖龙山":
            positions = site["positions"]
            if ([x["position"] for x in positions] != list(range(1, 14))
                    or len({x["npc_id"] for x in positions[:10]}) != 1
                    or len({x["npc_id"] for x in positions}) != 4):
                raise ValueError(("观龙台序号或镇守有变", key))
        elif area == "凤凰巢" and len(site["positions"]) != 10:
            raise ValueError(("子巢数量有变", key))
    return list(result.values())


def _orders(db):
    events = {r["_ID"]: r for r in db.execute("SELECT * FROM apk_tabledemonbaseevent")}
    result = []
    for row in db.execute("SELECT * FROM apk_tabledemonbaseeventorder ORDER BY _ID"):
        seq = _ids(row["_Order"])
        counts = Counter(seq)
        kinds = {}
        for key, count in sorted(counts.items()):
            e = events[key]
            if (e["_Type"], e["_Show"]) != (row["_Type"], row["_Show"]):
                raise ValueError(("祖庭事件跨区域引用", row["_ID"], key))
            kind, = [word for word in ("一无所获", "遭遇", "秘境") if word in e["_Text"]]
            kinds[kind] = {"event_id": key, "count": count}
        if len(seq) != 100 or {k: v["count"] for k, v in kinds.items()} != {"一无所获": 20, "遭遇": 60, "秘境": 20}:
            raise ValueError(("祖庭事件序列分布变化", row["_ID"]))
        result.append({"name": row["_Show"], "order_id": row["_ID"], "events": kinds, "sequence": seq,
                       "source": APK, "scope": "配置序列的次数分布。序列选择、实际奖励和掉率待核。"})
    return result


def _totems(db):
    books = {r["_ID"]: r for r in db.execute("SELECT * FROM apk_tabledemonbasethreebook")}
    children = {r["_ID"]: r for r in db.execute("SELECT * FROM apk_tabletutengchild")}
    groups = defaultdict(list)
    for r in db.execute("SELECT * FROM apk_tabletutengmain ORDER BY _DID,_Grade"):
        groups[r["_DID"]].append(r)
    result, used, linked = [], [], []
    for did, group in groups.items():
        main = group[0]
        ids = _ids(main["_Include"])
        if (len(ids) != 9 or [r["_Grade"] for r in group] != list(range(10))
                or len({(r["_Include"], r["_DName"], r["_TName"]) for r in group}) != 1):
            raise ValueError(("主图腾分级或包含项不符", did))
        linked.extend(ids)
        for key in ids:
            child = children[key]
            pages = _ids(child["_Include"])
            used.extend(pages)
            if (len(pages) != child["_Num"] or {books[i]["_Scrip"] for i in pages} != {did}
                    or len({books[i]["_Name"] for i in pages}) != 1):
                raise ValueError(("经文分组不符", key))
            result.append({"name": child["_TName"], "id": key, "main_id": did, "main": main["_DName"],
                           "main_grades": [r["_Grade"] for r in group], "scripture": books[pages[0]]["_Name"],
                           "page_count": len(pages), "page_ids": pages, "source": APK,
                           "scope": "经文编号为子图腾包含项，实际升级消耗和前置等级待核。"})
    if sorted(linked) != sorted(children) or sorted(used) != sorted(books):
        raise ValueError("主图腾、子图腾与经文的覆盖不完整或重复")
    return result


def _offers(db, items):
    result = []
    for r in db.execute("SELECT * FROM apk_tabledemonbasetreasure ORDER BY _Index"):
        item, number = _pair(r["_ItemID"])
        cost_id, qty = _pair(r["_ItemNum"])
        offer = {"name": items[item][0], "item_id": item, "count": number, "id": r["_Index"],
                 "cost": {items[cost_id][0]: qty}, "cost_id": cost_id, "limit_raw": r["_Times"],
                 "source": APK, "scope": "祖庭遗藏单笔兑换。_Times 保留配置值，刷新周期待核。"}
        if "每百年仅可使用" in items[item][1]:
            offer["usage_text"] = items[item][1]
        result.append(offer)
    return result


def _spirits(db, items, offers):
    matrices = defaultdict(list)
    for row in db.execute("SELECT * FROM apk_tabledemonbasematrix ORDER BY _Type,_Grade"):
        matrices[row["_Name"]].append(row)
    boosts = defaultdict(dict)
    bags = []
    for code, (name, desc) in items.items():
        match = re.search(r"上阵后可增幅(.+?大阵)(\d+)%的阵法效果", desc)
        if match:
            boosts[match[1]][name] = int(match[2])
        if "阵灵储纳袋" in desc:
            shard = re.search(r"可获得一颗(.+?碎晶)", desc)[1]
            chance = {spirit: int(p) for spirit, p in re.findall(r"获得([^，。]+?灵)的概率为(\d+)%", desc)}
            if sum(chance.values()) != 100 or len(chance) != 3:
                raise ValueError(("灵袋概率说明不符", name))
            exchange, = [x for x in offers if shard in x["cost"]]
            conversions = {spirit: x["count"] for x in offers for spirit, qty in x["cost"].items()
                           if spirit in chance and qty == 1}
            if set(chance) != conversions.keys() or exchange["name"] not in chance:
                raise ValueError(("阵灵回兑配置不符", name))
            energy, = {x["name"] for x in offers if x["cost"].keys() & chance.keys()}
            bags.append({"name": name, "item_id": code, "guaranteed_shard": shard,
                         "percent_from_text": chance, "exchange_shard_count": exchange["cost"][shard],
                         "shard_offer_id": exchange["id"], "exchange_spirit": exchange["name"],
                         "energy": energy, "energy_per_spirit": conversions,
                         "expected_energy_if_all_exchanged": sum(chance[k] * conversions[k] for k in chance) / 100,
                         "source": APK, "scope": "单袋按道具说明试算。假定随机阵灵全数兑换且额度可用，碎晶另计。"})
    result = []
    for name, grades in matrices.items():
        if (len(boosts[name]) != 4 or [x["_Grade"] for x in grades] != list(range(11))
                or not all(x["_Jwen"] == x["_Type"] and x["_Pro"] == x["_Grade"] for x in grades)):
            raise ValueError(("阵灵或大阵等级不符", name))
        result.append({"name": name, "type": grades[0]["_Type"], "jwen_raw": grades[0]["_Jwen"],
                       "grades": [{"grade": r["_Grade"], "pro_raw": r["_Pro"]} for r in grades],
                       "spirit_boost_percent_text": boosts[name], "source": APK,
                       "scope": "百分比为单个阵灵描述对阵法效果的增幅。_Pro 单位、叠加方法及升级成本待核。"})
    return result, bags

def build_hermit_links(db):
    items = {r["_ID"]: (r["_Name"], r["_Desc"]) for r in db.execute(
        "SELECT _ID,_Name,_Desc FROM apk_tableitem WHERE _ID BETWEEN 16398 AND 16444 OR _ID=1694 ORDER BY _ID")}
    offers = _offers(db, items)
    matrices, bags = _spirits(db, items, offers)
    degrees = list(db.execute("SELECT _ID,_Deg FROM apk_tabledemonbaseqilindongsource ORDER BY _ID"))
    if [(r[0], r[1]) for r in degrees] != [(v + 1, v) for v in range(101)]:
        raise ValueError("麒麟本源配置档位变化")
    veins = [{"id": key, "name": name} for key, name in
             db.execute("SELECT _ID,_Mai FROM apk_tabledemonbaseqilindongmountainrange ORDER BY _ID")]
    origins = [{"name": items[16398][0], "item_id": 16398, "usage_text": items[16398][1], "source": APK,
                "scope": "道具说明列入场所需信物。获取途径、是否消耗与其他门槛待核。"},
               {"name": "麒麟洞", "degrees_raw": [r[1] for r in degrees], "veins": veins,
                "fortune_item": items[16441][0], "usage_text": items[16441][1], "source": APK,
                "scope": "祖脉与本源分表，各自列出。未按编号强配洞天或推定每档修复量。"}]
    sections = {"hermit_sites": _sites(db, items), "hermit_orders": _orders(db),
                "hermit_offers": offers, "hermit_bags": bags, "hermit_totems": _totems(db),
                "hermit_matrix": matrices, "hermit_origins": origins}
    # Methods below are direct reads in the 1.1.6 client. Other links are table or text checks.
    findings = {
        "demonbasezulongmountain": "9龙峰 _NpcID 对应同名镇守龙魂。UIDemonBaseMapNpcChallengeTips.OnRefreshPanel 读取三族地图的 _NpcID。_cost 与龙族信物额外探索描述吻合。",
        "demonbasezulongstage": "UIZuLongShanMountInfoitems.OnRefreshData 读取 _Npc。117 个位置按 _Mountain 分9峰，每峰1至10共用山腰镇守，山脚也在内。山顶人地天另有3个模板。",
        "demonbasefenghuangchao": "9巢按 _NpcID 连对应镇守凤魄，_cost 按凤族信物说明为额外探索。_Num1 与常规消耗关系未证实。",
        "demonbasefenghuangchaochild": "UIFengHuangChaoChallengePanel.OnRefreshPanel 读取 _Npc。90子巢与镇守名称相符。_PreID 除首条外均指前一行编号，跨主巢仍连续，是否必须先通待核。",
        "demonbaseqilindong": "9处洞天 _NpcID 连同名镇守之灵，_PropID 连道源，修复对象与 _Name 相符。_cost1 与麒麟信物额外探索描述一致。",
        "demonbaseqilindongmountainrange": "UIQiLinDongQiYunPanel.OnRefreshPanel 读取 _Mai。10处祖脉与9处洞天数量不同，未强行配对。",
        "demonbaseqilindongsource": "UIQiLinDongDaoYuanPanel.OnRefreshType 同读本源名和 _Deg。101档 _Deg 从0至100，未发现该表配置逐档用量。",
        "demonbaseevent": "DemonBaseMapProcessor.ParseLog 读取 _Text，9条文本按 _Show 区分三地，分别含空手、遭遇、秘境三类。",
        "demonbaseeventorder": "DemonBaseMapProcessor.Set 读取 _Order。30组各100项全部引用同区域事件，每组空手20、遭遇60、秘境20。序列分布不等于掉率。",
        "demonbasematrix": "客户端字段扫描未见直接引用。三阵各0至10级，_Pro 等于 _Grade，_Jwen 等于 _Type，未据此认定升级费用。按说明核对12个阵灵单独增幅5%、8%、10%、20%。",
        "demonbasethreebook": "900项按 _Scrip 分三部经文，完整覆盖27个子图腾包含项。UIDemonTuTengChildUpgradeItemRender2.Update 读取 _Image1、_Image2。",
        "tutengmain": "DemonMainTuTeng.Update 读取 _Grade。三组各0至9级，同组 _Include 相同且各连9个子图腾，未按主图腾等级重复计经文。",
        "tutengchild": "DemonChildTuTeng..ctor 读取 _Include。27条 _Num 与包含的经文编号数相等，各组20至50项，无重复和跨组引用。",
        "demonbasetreasure": "TreasureData..ctor 读取 _ItemID、_ItemNum、_Times。24项区分产物和代价。灵袋按道具说明每袋1碎晶加1随机阵灵，核对随机项的回兑条目。信物百年使用上限另见道具说明。",
    }
    return sections, [{"table": "table" + table, "finding": finding, "source": APK}
                      for table, finding in findings.items()]


def _quantity(value):
    if type(value) is not int or value < 0:
        raise ValueError("数量须为非负整数")
    return value


def hermit_budget(offers, exchanges, stock=None):
    """Compute gross inputs for a basket, without spending its gains automatically."""
    by_id = {r["id"]: r for r in offers}
    selected = set()
    costs, gains = Counter(), Counter()
    for key, times in exchanges.items():
        if not str(key).isdecimal() or int(key) not in by_id or int(key) in selected:
            raise ValueError("祖庭遗藏条目编号无效或重复")
        offer = by_id[int(key)]
        selected.add(offer["id"])
        if not 1 <= _quantity(times) <= offer["limit_raw"]:
            raise ValueError("兑换次数须为正且不超过配置上限")
        for name, amount in offer["cost"].items():
            costs[name] += amount * times
        gains[offer["name"]] += times * offer["count"]
    return {"cost": dict(costs), "received": dict(gains),
            "shortfall": {k: max(0, v - _quantity((stock or {}).get(k, 0))) for k, v in costs.items()},
            "scope": "按条目编号和次数合并备料，不用本次产物抵扣。本期剩余额度及刷新周期须另核。"}


def token_options(offers, token_name, uses, stock=None):
    """Enumerate alternate currencies for the requested number of extra explorations."""
    rows = [x for x in offers if x["name"] == token_name and "usage_text" in x]
    if len(rows) != 2 or any(x["count"] != 1 for x in rows) or not _quantity(uses):
        raise ValueError("请选择三族信物之一并填正整数使用次数")
    have = _quantity((stock or {}).get(token_name, 0))
    needed = max(uses - have, 0)
    a, b = rows
    choices = []
    for n in range(max(0, needed - b["limit_raw"]), min(needed, a["limit_raw"]) + 1):
        times = {k: v for k, v in ((a["id"], n), (b["id"], needed - n)) if v}
        budget = hermit_budget(offers, times, stock)
        choices.append({"times": times, "cost": budget["cost"], "shortfall": budget["shortfall"],
                        "covered": not any(budget["shortfall"].values())})
    return {"name": token_name, "needed": needed, "eligible_centuries": uses, "options": choices,
            "scope": "先扣现有信物，再按两种条目配置上限列出组合。每百年限用一枚，不预设兑换刷新或剩余额度。"}


def totem_progress(totems, owned_ids):
    """Assess coverage of the listed scripture IDs; no inferred upgrade rule."""
    owned = {_quantity(i) for i in owned_ids}
    known = {i for t in totems for i in t["page_ids"]}
    if not owned <= known:
        raise ValueError("包含所选图腾范围外的经文编号")
    return [{"name": t["name"], "main": t["main"], "scripture": t["scripture"],
             "owned": len(owned.intersection(t["page_ids"])), "total": t["page_count"],
             "missing": [i for i in t["page_ids"] if i not in owned]} for t in totems]
