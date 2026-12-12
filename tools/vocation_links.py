"""职业、养魂、悟道茶与洞府配置。原图成本、客户端展示字段和物品描述分列。"""
from collections import Counter, defaultdict
from itertools import groupby
import json
from pathlib import Path
import re

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


RESEARCH = Path(__file__).resolve().parents[1] / "research"


def _series(db, table, key="_ID", first=1):
    rows = list(db.execute(f"SELECT * FROM apk_table{table} ORDER BY {key}"))
    if not rows or any(r[key] != i for i, r in enumerate(rows, first)):
        raise ValueError(("序号不连续", table))
    return rows


def _recipe(r, items):
    return {items[r[f"_needitemid{i}"]]["_Name"]: r[f"_needitemnum{i}"] for i in (1, 2, 3)}


def _ranks(db, items, out, check):
    steps = json.loads((RESEARCH / "proficiency_table.json").read_text(encoding="utf-8"))["upgrades"]
    wine_books = {r["_Name"]: r for r in items.values() if r["_Name"].endswith("酒方")}
    wines = {r["_Level"]: r for r in _series(db, "wineformula")}
    for table, skill in (("pharmacist", "炼丹"), ("mixer", "炼器"), ("winemaker", "灵酒"), ("fushi", "制符")):
        rows = _series(db, table, "_quality")
        if not rows[0]["_name"].endswith("学徒") or len({r["_name"] for r in rows}) != len(rows):
            raise ValueError(("职业称号序列异常", table))
        for r in rows:
            key, title = r["_quality"], r["_name"]
            row = dict(name=title, source=APK, table="table"+table, skill=skill, quality=key)
            if skill != "灵酒" and key <= len(steps):
                row["next_by_image_33"] = dict(title=rows[key]["_name"], **steps[key-1])
            if skill == "灵酒" and key in wines:
                formula = wines[key]
                name = formula["_Name"]
                if items[formula["_Reward1"]]["_Name"] != name:
                    raise ValueError(("灵酒成品异名", name))
                book = wine_books.get(name + "酒方")
                if book and title not in book["_Desc"]:
                    raise ValueError(("灵酒师称号不符", title, name))
                row["wine"] = dict(name=name, formula_id=formula["_ID"], book_id=book["_ID"] if book else None,
                                   title_in_description=bool(book))
            out["vocation_ranks"].append(row)
        note = ("按 wineformula._Level 对照，17 本酒方说明与称号相符。千年参酒无同名酒方可核。"
                if skill == "灵酒" else "图 33 仅独立列出前 27 步熟练度，保留作者推测标记。")
        check(table, f"{len(rows)} 个{skill}称号，_quality 从学徒 1 起算。"+note)
    for r in _series(db, "danfire"):
        item = items[r["_ItemID"]]
        speed, success, extra = r["_Effect1"], r["_Effect2"], r["_Effect3"]
        values = [str(n) for n in (speed, success, extra) if n]
        if (item["_Name"] != r["_Name"] or any(re.findall(r"(\d+)%", s) != values
                                                for s in (item["_Desc"], r["_Word"]))
                or bool(speed) != ("炼丹速度" in r["_Word"])
                or bool(success) != ("炼丹成功率" in r["_Word"])
                or bool(extra) != ("炼丹成功时" in item["_Desc"] and "额外获得一枚" in item["_Desc"])):
            raise ValueError(("丹火效果异常", r["_Name"]))
        out["vocation_fires"].append(dict(name=r["_Name"], id=r["_ID"], item_id=r["_ItemID"], source=APK,
            table="tabledanfire", speed_pct=speed, success_bonus_pct=success, extra_on_success_pct=extra,
            effect=r["_Word"]))
    check("danfire", "8 种丹火按物品 ID、名称和百分数核对。速度、成功率分列。额外一枚的概率依物品说明以炼丹成功为条件。")


SOUL_SCOPE = "养魂丹183须在养魂室服用。自行炼制需掌握丹方658，合体期方可掌握。"


def _souls(db, items, out, check):
    chart = next(r for r in json.loads((RESEARCH/"core_verified.json").read_text(encoding="utf-8"))
                 if r["source_image"] == 29)
    souls = _series(db, "feedspirit", "_level", 0)
    recipe, = db.execute("SELECT * FROM apk_tableelixirsformula WHERE _itemid=?", (souls[0]["_itemid"],))
    if recipe["_name"] != "养魂丹" or items[recipe["_itemid"]]["_Name"] != recipe["_name"]:
        raise ValueError("养魂丹配方不符")
    pill, book = items[183], items[658]
    link = db.execute(
        "SELECT i._MinAttack,i._Level,l._name FROM apk_tableitem i "
        "JOIN apk_tablelevel l ON i._Level=l._level WHERE i._ID=658").fetchone()
    if (recipe["_itemid"] != 183 or "需在养魂室方可服用" not in pill["_Desc"]
            or book["_Name"] != "养魂丹丹方" or book["_Type"] != 18
            or "合体期方可掌握" not in book["_Desc"] or not link
            or tuple(link) != (recipe["_dan"], 61, "合体1阶")):
        raise ValueError("养魂丹服用场所或丹方条件不符")
    start = total = 0
    for group in chart["records"]:
        low, high = group["current_level_from"] or 0, group["current_level_to"] or 0
        end = start + high - low
        cost = group["next_level_pills"]
        block = souls[start:end+1]
        if len(block) != high - low + 1 or any(r["_itemnum"] != cost or r["_itemid"] != recipe["_itemid"]
                                               or r["_normalnum"] != 200+2*r["_level"] for r in block):
            raise ValueError(("图 29 与养魂配置费用差异", start, end))
        total += len(block) * cost
        out["vocation_soul"].append(dict(name=block[0]["_name"], through=block[-1]["_name"], source=APK,
            table="tablefeedspirit", first=start, last=end, image_29_realm=group["realm"],
            normal_raw=[block[0]["_normalnum"], block[-1]["_normalnum"]], pills_per_step=cost,
            pills_through_last=total))
        start = end+1
    last, = souls[start:]
    if (last["_itemid"] != recipe["_itemid"] or total != chart["recomputed_total_pills"]
            or total + last["_itemnum"] != chart["reported_total_pills"]):
        raise ValueError("图 29 总计差异变化")
    out["vocation_soul_total"].append(dict(name="养魂丹升级", source=APK, table="tablefeedspirit",
        item_id=recipe["_itemid"], formula_id=recipe["_dan"], per_craft=_recipe(recipe, items),
        use_location="养魂室", use_description=pill["_Desc"], recipe_book_id=book["_ID"],
        book_level_id=link["_Level"], book_realm=link["_name"], book_description=book["_Desc"],
        last_level=last["_level"], last_name=last["_name"], terminal_raw=last["_itemnum"],
        target_cost=total, image_29_reported=chart["reported_total_pills"],
        scope=SOUL_SCOPE+"从凡品境升至合道境一百重只计 0 至 639 行。末行另有 470 颗，无下一档可核。"))
    check("feedspirit", "图 29 展开 640 个当前等级，费用与 _itemnum 全部一致，合计 121970 颗。"
          "图中至元境对应 APK 圣元境。末行 470 颗恰等于图末总计差额，不推断还有下一重。"+SOUL_SCOPE)


def _tea_and_bags(db, items, out, check):
    books = {r["_ItemID"]: r for r in db.execute("SELECT _ID,_ItemID,_Name,_Effect,_WorkValue FROM apk_tablegongfa")}
    tea = _series(db, "trainwudao", "_level")
    for count, group in groupby(tea, key=lambda r: r["_neednum"]):
        rows = list(group)
        first, last = rows[0]["_level"], rows[-1]["_level"]
        if any(r["_exp"] != 9800000 + 200000*r["_level"] for r in rows):
            raise ValueError(("悟道茶修为序列变化", first))
        out["vocation_tea"].append(dict(name=f"悟道茶第{first}至{last}档", source=APK, table="tabletrainwudao",
            first=first, last=last, need_per_row=count, first_exp=rows[0]["_exp"], exp_step=200000,
            exp_sum=sum(r["_exp"] for r in rows), need_sum=len(rows)*count))
        for r in rows:
            key = r["_itemid"]
            if not key:
                continue
            book = books[key]
            if (book["_Name"] != items[key]["_Name"] or "悟道茶" not in items[key]["_Desc"]
                    or book["_Effect"] != "修炼速度提高"):
                raise ValueError(("悟道茶功法不一致", key))
            out["vocation_tea_books"].append(dict(name=book["_Name"], source=APK, table="tabletrainwudao",
                level=r["_level"], need=r["_neednum"], exp=r["_exp"], item_id=key, skill_id=book["_ID"],
                effect=book["_Effect"], work_value_raw=book["_WorkValue"]))
    check("trainwudao", "1800 档按 _neednum 分段，_exp 每档增加 20 万。90 个非零 _itemid 核对物品说明、"
          "功法名与修速效果。按档汇总，不推断领取或叠加。")
    formulas = {r["_itemid"]: r for r in db.execute("SELECT * FROM apk_tableforgingformula")}
    for r in _series(db, "bag", "_level"):
        key, cap, name = r["_itemid"], r["_capcity"], r["_name"]
        item, recipe = items[key], formulas.get(key)
        if (name not in item["_Desc"] or f"增加1格空间，最多可使用{cap}个" not in item["_Desc"]
                or recipe and recipe["_name"] != item["_Name"]):
            raise ValueError(("储物道具不符", key))
        out["vocation_bags"].append(dict(name=name, source=APK, table="tablebag", level=r["_level"],
            item_id=key, stone=item["_Name"], extra_slots=cap, formula_id=recipe["_dan"] if recipe else None,
            per_stone=_recipe(recipe, items) if recipe else None))
    check("bag", "36 档储物器具逐项核对须弥石说明。每枚增加一格，每档 12 枚。仅前 27 档有对应炼器配方。")
    servants = _series(db, "buyservant", "_count")
    if any(r["_food"] != r["_count"]*100 for r in servants):
        raise ValueError("仆役食物费用序列变化")
    out["vocation_servants"].append(dict(name="洞府仆役", source=APK, table="tablebuyservant",
        first=1, last=servants[-1]["_count"], first_food=servants[0]["_food"], food_step=100,
        all_rows_food=sum(r["_food"] for r in servants), scope="按配置序号求和，实际购买前须核对当前序号。"))
    check("buyservant", "洞府升级条件读取 _food，200 行均为 _count 乘 100。序号与当前已有人数的偏移待核。")


def _shelves(db, items, out, check):
    books = {}
    for kind, table in ((1, "daoshu"), (2, "yiwen"), (3, "gongfa")):
        books[kind] = {r["_ID"]: r for r in db.execute("SELECT * FROM apk_table"+table)}
    for r in _series(db, "shuge"):
        kind = r["_Type"]
        ids = [int(i) for i in r["_Include"].strip(";").split(";")]
        if len(set(ids)) != len(ids) or len(ids) != r["_Number"]:
            raise ValueError(("书阁数量不一致", r["_ID"]))
        volumes = []
        for key in ids:
            b = books[kind][key]
            item = items[b["_ItemID"]]
            if item["_Name"] != b["_Name"] or kind != 3 and f"修为{b['_Exp']}点" not in item["_Desc"]:
                raise ValueError(("书阁书目与物品不一致", kind, key))
            volume = dict(name=b["_Name"], id=key, item_id=b["_ItemID"])
            if kind != 3:
                volume.update(exp=b["_Exp"], level_raw=b["_Level"])
            if kind == 2:
                volume.update(jiu_raw=b["_Jiu"], cost_raw=b["_Cost"])
            volumes.append(volume)
        out["vocation_shelves"].append(dict(name=r["_Name"]+"书阁", source=APK, table="tableshuge",
            id=r["_ID"], kind=kind, book_table=("tabledaoshu","tableyiwen","tablegongfa")[kind-1],
            books=volumes, up_by_code={str(k):v for k,v in pairs(r["_Up"])}))
    check("shuge", "按 _Type 1、2、3 分别关联道书、轶闻、功法。88 组核对 _Include 数量、物品号与名称。"
          "同编号可属不同表，_Up 保留属性代码。")
    check("yiwen", "56 本轶闻按 _ItemID 核对书名和修为点数，并分 14 组进入书阁。_Jiu 与 _Cost 单位未核。")


def _sea(db, items, out, check):
    seas = {r["_Treasury"]: r for r in _series(db, "fogsea")}
    areas = {r["_ID"]: r for r in _series(db, "fogseaarea")}
    islands = {r["_ID"]: r for r in _series(db, "fogseaisland")}
    npc = dict(db.execute("SELECT _npcid,_name FROM apk_tablenpc"))
    for table, material, code in (("lingsui", 11735, 2), ("xuanjing", 12029, 1)):
        name = items[material]["_Name"]
        for r in _series(db, table):
            island = islands[r["_Island"]]
            area = areas[island["_Area"]]
            guards = [r[k] for k in ("_NPC", "_NPC1", "_NPC2")]
            if (island["_Type"] != code or island["_TypeID"] != r["_ID"] or island["_Name"] != name+"矿脉"
                    or [npc[i] for i in guards] != ["矿脉妖兽", "矿脉腹地妖兽", "矿脉核心妖兽"]):
                raise ValueError(("矿脉关联错误", table, r["_ID"]))
            out["vocation_mines"].append(dict(name=f"{area['_Name']}{name}矿脉（岛{r['_Island']}）", source=APK,
                table="table"+table, id=r["_ID"], area_id=area["_ID"], item_id=material, island_id=r["_Island"],
                npc_ids=guards, base=r["_Base"], pvp1=r["_PVP1"], pvp2=r["_PVP2"]))
        check(table, f"60 条{name}矿脉按 _Island 双向核对岛编号、类型、_TypeID，另核对普通、腹地、核心三组 NPC。"
              "GetProduce 读取三档产量，实际结算周期和占领条件未核。")
    offers = {}
    for r in _series(db, "dragontreasure"):
        (item, qty), = pairs(r["_Get"])
        if "御海诀" in r["_Name"] and qty == 1:
            offers[item] = r
    for r in _series(db, "opreationspells"):
        key = r["_ItemID"]
        offer, item = offers.get(key), items[key]
        sea, = [s for s in seas.values() if r["_Name"].startswith(s["_Name"]+"御海诀")]
        if r["_Name"] != item["_Name"] or f"提高御海术{r['_Base']}点" not in item["_Desc"]:
            raise ValueError(("御海诀关联异常", key))
        payment = None
        if offer:
            (mid, n), = pairs(offer["_Need"])
            if (offer["_KuID"] != sea["_Treasury"] or offer["_Name"] != item["_Name"]
                    or items[mid]["_Name"] != "龙元草" or n <= 0):
                raise ValueError(("御海诀宝库兑换异常", key))
            payment = {items[mid]["_Name"]: n}
        cost = [r[f"_Cost{i}"] for i in range(2,11)]
        out["vocation_sea_books"].append(dict(name=r["_Name"], source=APK, table="tableopreationspells",
            id=r["_ID"], item_id=key, sea=sea["_Name"], shop_id=offer["_ID"] if offer else None, purchase=payment,
            level_raw=r["_Level"], base=r["_Base"], costs_2_to_10_raw=cost, cost_sum_raw=sum(cost)))
    check("opreationspells", "100 卷按物品、海域核对卷名与御海术初值。各海仅前三卷能连龙宫龙元草兑换，"
          "其余 70 卷来源未核。GetCost 读取第 2 至 10 重费用，未将其并入龙元草。")


def _metadata(db, items, out, check):
    practice = _series(db, "practiceincrease")
    if sorted(r["_Sequence"] for r in practice) != list(range(1,len(practice)+1)):
        raise ValueError("修炼加成序号缺失")
    for r in sorted(practice, key=lambda r:r["_Sequence"]):
        out["vocation_practice"].append(dict(name=r["_Name"], id=r["_ID"], source=APK,
            table="tablepracticeincrease", type_raw=r["_Type"], sequence=r["_Sequence"], time_raw=r["_Time"]))
    check("practiceincrease", "修炼加成界面 34 个显示项，按 _Sequence 排序，同名秘境保留不同 ID。没有具体增幅数值。")
    types = {r[0] for r in db.execute("SELECT _ID FROM apk_tablevaluetypeitemtype")}
    keys = {r[0] for r in db.execute("SELECT _ID FROM apk_tableonekeyuse")}
    if not keys <= items.keys() or not types <= {item["_Type"] for item in items.values()}:
        raise ValueError("道具类型或一键物品缺失")
    groups = defaultdict(list)
    for key in sorted(items):
        kind = items[key]["_Type"]
        if key in keys or kind in types:
            groups[kind, key in keys].append([key, items[key]["_Name"]])
    for (kind, quick), values in sorted(groups.items()):
        out["vocation_use"].append(dict(name=f"道具类型{kind}（{'列入' if quick else '未列入'}一键使用）",
            source=APK, tables=["tableonekeyuse","tablevaluetypeitemtype","tableitem"],
            item_type=kind, listed_one_key=quick, value_type=kind in types, ids_and_names=values))
    check("onekeyuse", "GetOneKeyUseItems 读取 1164 个物品 ID，逐一对应物品名称和类型。名单不保证当前状态可用。")
    check("valuetypeitemtype", "IsValueTypeItem 将 _ID 对应物品的 _Type。10 个类型与一键名单仅交叉 31 件。")
    for r in _series(db, "winemessage"):
        out["vocation_tips"].append(dict(name=f"商店提示第{r['_ID']}条", source=APK, table="tablewinemessage",
                                          id=r["_ID"], text=r["_Word"]))
    check("winemessage", "SystemShop.OnSCMessage 读取 11 条跨玩法提示，含功法、丹药和精炼等，未用作酿酒数值。")


def build_vocation_links(db):
    items = {r["_ID"]:r for r in db.execute("SELECT _ID,_Name,_Type,_Desc FROM apk_tableitem")}
    out, checks = defaultdict(list), []

    def check(table, finding):
        checks.append(dict(table="table"+table, source=APK, finding=finding))

    for build in (_ranks, _souls, _tea_and_bags, _shelves, _sea, _metadata):
        build(db, items, out, check)
    return dict(out), checks


def soul_budget(sections, current, target, owned=0):
    """取当前等级至目标前一级。缺口假设每炉成丹一枚。"""
    info, = sections["vocation_soul_total"]
    if not all(type(i) is int for i in (current, target, owned)) or not 0 <= current <= target <= info["last_level"] or owned < 0:
        raise ValueError("养魂等级或已有丹数无效")
    count = sum(max(0,min(target, r["last"]+1)-max(current, r["first"]))*r["pills_per_step"]
                for r in sections["vocation_soul"])
    missing = max(0, count-owned)
    return dict(pills=count, missing=missing, materials={k:v*missing for k,v in info["per_craft"].items()},
                use_location=info.get("use_location", "养魂室"),
                recipe_book_id=info.get("recipe_book_id", 658), book_level_id=info.get("book_level_id", 61),
                scope=SOUL_SCOPE+"仅按图 29 与配置一致的升级档计。缺口按每炉成功一枚计算，未计额外成丹。")


def tea_budget(sections, current, target):
    """按已完成档至目标档求和，保留配置需求数量原值。"""
    bands = sections["vocation_tea"]
    if type(current) is not int or type(target) is not int or not 0 <= current <= target <= bands[-1]["last"]:
        raise ValueError("悟道茶档位无效")
    need = exp = 0
    for r in bands:
        start, end = max(current+1, r["first"]), min(target, r["last"])
        if end < start:
            continue
        n = end-start+1
        need += n*r["need_per_row"]
        exp += n*r["first_exp"] + (start+end-2*r["first"])*n*r["exp_step"]//2
    return dict(need_sum=need, exp_sum=exp, books=[r["name"] for r in sections["vocation_tea_books"]
                                                 if current < r["level"] <= target],
                scope="从已完成档的下一档累加到目标档。按配置列需求、修为与关联功法，不推断实际修速增幅。")


def bag_budget(sections, used_slots, target_slots):
    """按已增加的格数计算增量。没有配方的须弥石单列，不能估算其原料。"""
    bags = sections["vocation_bags"]
    limit = sum(r["extra_slots"] for r in bags)
    if type(used_slots) is not int or type(target_slots) is not int or not 0 <= used_slots <= target_slots <= limit:
        raise ValueError("储物扩容格数无效")
    stones, materials, unknown = {}, Counter(), {}
    start = 0
    for r in bags:
        end = start + r["extra_slots"]
        count = min(end, target_slots) - max(start, used_slots)
        if count > 0:
            stones[r["stone"]] = count
            if r["per_stone"] is None:
                unknown[r["stone"]] = count
            else:
                materials.update({k:v*count for k,v in r["per_stone"].items()})
        start = end
    return dict(stones=stones, known_materials=dict(materials), missing_recipes=unknown,
                scope="按已扩容格数而非背包总容量，假设顺序用满每档，每次成功炼制一枚。仅合计有配方的材料。")
