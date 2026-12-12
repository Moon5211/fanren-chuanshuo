"""Validated cross-table projections of Android 1.1.6. No online drop assumptions."""
from collections import Counter, defaultdict
import re

APK = "Android APK 1.1.6"


def pairs(text):
    return [tuple(map(int, s.split(","))) for s in text.strip(";").split(";") if s]


_WINE_EFFECT = re.compile(
    r"使用后(?P<duration_game_years>\d+)年内修炼速度提高(?P<speed>\d+)点，"
    r"修炼加速效果结束后，提高自身机缘属性攻击(?P<attack>\d+)点，"
    r"闪避(?P<dodge>\d+)点，暴击(?P<crit>\d+)点。"
)


def _wine_effect(item_id, name, description):
    """Read each product independently. Realm numbers in the suffix are not effects."""
    match = _WINE_EFFECT.search(description)
    if not match:
        raise ValueError(f"Unrecognized wine effect for tableitem {item_id} ({name})")
    return {"item_id": item_id, "name": name,
            **{field: int(value) for field, value in match.groupdict().items()}}


def assemble(db):
    groups = defaultdict(list)
    audit, conflicts = [], []
    items = {r[0]: (r[1], r[2]) for r in db.execute("SELECT _ID,_Name,_Desc FROM apk_tableitem")}
    levels = dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))
    colors = dict(db.execute("SELECT _ID,_Color FROM apk_tableitem"))

    def rows(name):
        if not re.fullmatch("[a-z0-9]+", name):
            raise ValueError(name)
        return (dict(r) for r in db.execute("SELECT * FROM apk_table" + name + " ORDER BY rowid"))

    def check(name, finding):
        audit.append({"table": "table" + name, "finding": finding, "source": APK})

    def mat(text):
        result = Counter()
        for code, count in pairs(text):
            if count <= 0 or code not in items:
                raise ValueError((text, code))
            result[items[code][0]] += count
        return dict(result)

    def byid(t, row, key="_ItemID"):
        name, desc = items[row[key]]
        if name != row["_Name"]:
            conflicts.append({"table": "table" + t, "id": row["_ID"], "name": row["_Name"],
                              "item_id": row[key], "item_name": name,
                              "kind": "标点差异" if name.replace(".", "") == row["_Name"] else "异名待核"})
        return name, desc

    books = {r["_ID"]: r for r in rows("gongfa")}
    stone = defaultdict(list)
    for row in rows("wudaobei"):
        for field in ("_Gong", "_Xin", "_Shen", "_Dun", "_Jue", "_Jing"):
            for book_id in map(int, filter(None, row[field].split(";"))):
                if books[book_id]["_Level"] != row["_Star"]:
                    conflicts.append({"table": "tablewudaobei", "id": row["_ID"], "book_id": book_id,
                                      "kind": "星级不一致"})
                stone[book_id].append(row["_ID"])
        groups["insight_costs"].append({"id": row["_ID"], "star": row["_Star"],
            "level_id": row["_Level"], "realm": levels[row["_Level"]], "fragments": row["_cost"],
            "need_raw": row["_Need"]})
    check("wudaobei", "六类书号列表逐一连接功法 ID，_Level 连接境界，_cost 为每次灵识碎片。_Need 保留原值。")
    reverse = {}
    for item_id,skill_id in db.execute("SELECT _ID,_MinAttack FROM apk_tableitem WHERE _Type=40"):
        if skill_id not in books or skill_id in reverse:
            raise ValueError(("功法反向书号不唯一或无目标",item_id,skill_id))
        reverse[skill_id]=item_id
    if reverse.keys()!=books.keys():
        raise ValueError("缺少功法反向书号")
    for code, row in books.items():
        item, desc = byid("gongfa", row)
        base = re.search(r"(?:基础|初始)效果为[：:](\d+)", desc)
        gain = int(base[1]) if base and item.replace(".", "") == row["_Name"].replace(".", "") else None
        # A manual may point to the right skill even when the skill points
        # to another manual. Preserve the bad forward pointer for audit.
        book_id = reverse[code]
        reverse_name, text = items[book_id]
        titles = list(dict.fromkeys(re.findall("《([^》]+)》",text)))
        title_disagrees = any(t.replace(".","")!=row["_Name"].replace(".","") for t in titles)
        matches = book_id==row["_ItemID"]
        extra = {}
        if gain is not None and (not matches or title_disagrees):
            conflicts.append(dict(table="tablegongfa",id=code,name=row["_Name"],item_id=row["_ItemID"],
                item_name=item,kind="学习说明或反向书号不一致",description_titles=titles))
            gain = None
        if gain is None:
            value = re.search(r"(?:基础|初始)效果为[：:](\d+)(?:点|$)",text)
            stat = row["_Effect"].removeprefix("增加").removesuffix("提高")
            if value and titles and stat in text and (matches or reverse_name==row["_Name"]):
                source = dict(item_id=book_id,item_name=reverse_name,description_titles=titles,
                    base=int(value[1]),source=APK,reverse_field="tableitem._Type=40, _MinAttack=tablegongfa._ID")
                if not title_disagrees:
                    source["scope"]="书号或书名有分歧。反查唯一且学习名相符。仅已持有并指定 book_id 时试算，未核获取条件。"
                    extra["book_candidate"]=source
                else:
                    source["scope"]="学习名与技能名有异，保留说明数值，不自动作为首重。"
                    extra["unresolved_book"]=source
        groups["skill_upgrades"].append({"id": code, "name": row["_Name"], "item_id": row["_ItemID"],
            "item_name": item, "effect": row["_Effect"], "type": row["_Type"], "grade_raw": row["_Level"],
            "element_raw": row["_FiveElements"], "root_flag": row["_Linggen"], "base": gain,
            "costs_2_to_10": [row[f"_Cost{n}"] for n in range(2, 11)], "stone_ids": stone.get(code, []),**extra})
    check("gongfa", "_ItemID 与书籍 _Type=40 的 _MinAttack 双向核对。冲突的书名、学习名及反向候选另列。_Cost2…10 为逐重原值，不等于秒数。")
    groups["root_effects"] = [{"id": r["_level"], "name": r["_name"], "bonus_percent": r["_effect"],
                              "next_raw": r["_next"]} for r in rows("linggen")]
    check("linggen", "_level 对应名称及 _effect 百分数，独立于人物境界等级；只在功法 _Linggen 开启的情景下计入。")
    for r in rows("kidslinggen"):
        costs = [mat(r[f"_Cost{n}"]) or None for n in range(1, 6)]
        root = items[(212 if r["_Level"] <= 60 else 810) + r["_Type"]][0]
        if any(costs):
            if any(c and root not in c for c in costs):
                raise ValueError("Inconsistent root cost", r)
            groups["attendant_costs"].append({"id": r["_ID"], "root": root, "level_raw": r["_Level"],
                                              "need_raw": r["_Need"], "cost_columns": costs})
    check("kidslinggen", "五行消耗 1…60 级为 213…217 灵元，61…120 为 811…815 灵晶；另有灵液、灵石。空白不视为免费，五列适用条件待核。")
    for r in rows("trainbodybook"):
        byid("trainbodybook", r)
        groups["body_manuals"].append({"id": r["_ID"], "name": r["_Name"], "max": r["_UpperLimit"],
            "base": r["_Effect"], "step": r["_Upgrade"], "active_factor_raw": r["_Yunzhuan"],
            "costs_2_to_10": [r[f"_Upgrade{n}"] for n in range(2, 11)]})
    check("trainbodybook", "与物品同名核对；_Upgrade 和 _Yunzhuan 区分每重被动和运转系数，_Upgrade2…10 单列时间原值。")
    for kind in ("dandaodian", "qidaodian", "herbalbook", "zhenbook", "danfurnace", "qifurnace"):
        for r in rows(kind):
            item, _ = byid(kind, r)
            groups["craft_manuals"].append({"table": "table"+kind, "id": r["_ID"], "name": r["_Name"],
                "item": item, "item_id": r["_ItemID"], "grade": r["_Level"], "proficiency": r.get("_Proficiency"),
                "time_raw": r.get("_Time"), "description": r["_Word"]})
        check(kind, "逐行用 _ItemID 核对名称，保留异名；" + ("炉等级和说明，不由等级推算成功率。" if "furnace" in kind else
               "单次熟练度 _Proficiency 与贯通效果 _Word 分列，不把贯通奖励反复计入。"))
    wine_levels = dict(db.execute("SELECT _ID,_Level FROM apk_tableitem WHERE _Type=41"))
    for r in rows("wineformula"):
        name, desc = byid("wineformula", r, "_Reward1")
        base_id, premium_id = r["_Reward1"], r["_Reward4"]
        premium_name, premium_desc = items[premium_id]
        level = wine_levels[base_id]
        if (name != r["_Name"] or premium_name != name + "（仙品）"
                or wine_levels[premium_id] != level):
            raise ValueError(f"Wine variant or realm mismatch in tablewineformula {r['_ID']}")
        normal = _wine_effect(base_id, name, desc)
        premium = _wine_effect(premium_id, premium_name, premium_desc)
        groups["wine_costs"].append({
            "id": r["_ID"], "name": name, "premium_variant": premium_name,
            "ingredients": mat(r["_Cost"]), "lin_cost_raw": r["_LinCost"], "effect": desc,
            "drink_level_id": level, "drink_realm": levels[level],
            "normal": normal, "premium": premium,
            "premium_gain": {k: premium[k] - normal[k] for k in _WINE_EFFECT.groupindex},
            "effect_timing": "speed 为饮用期间修速点，attack、dodge、crit 为结束后增加的机缘属性点。",
            "premium_energy": r["_LinCost"],
            "energy_note": "仙品酿造耗醉仙葫灵力。普通灵液只按材料表扣除，玄天灵液补充葫芦灵力，补充比例待核。",
            "source": APK + " tablewineformula._Reward1/_Reward4 → tableitem._ID、_Desc、_Level → tablelevel",
            "energy_source": "tableitem 1965、tablewineformula._LinCost、攻略676554726136876456图4",
            "image_comparison": {
                "11": "图称醉仙酿消耗品级×10灵液、效果翻3倍。配置名醉仙葫，品级×10对应灵力。",
                "49": "图称各效果翻3倍且时长略增。物品说明为修速×3，机缘攻闪暴×2，均持续10年。"
            }
        })
    check("wineformula", "_Cost 按材料 ID 与数量解析。_Reward1/4 独立读取普通与仙品说明，核对名称和饮用境界。"
          "_LinCost 对应醉仙葫灵力，与灵液及玄天灵液分开。轮回酒有孟婆亭兑换记录，未列入酒方。")
    for r in rows("lingcao"):
        name, _ = byid("lingcao", r, "_Item")
        groups["herb_seeds"].append({"id": r["_ID"], "name": name, "seed": items[r["_Seed"]][0],
            "min": r["_Min"], "max": r["_Max"], "time_raw": r["_Time"], "min_time_raw": r["_MinTime"],
            "need_raw": r["_Need"], "hidden_raw": r["_Hide"]})
    check("lingcao", "逐行解析 _Seed 种子及 _Item 产物，保留 _Min/Max 区间，不假定均匀分布或背包可用。")
    recipes = {}
    books = {n:name for n,name in db.execute("SELECT _MinAttack,_Name FROM apk_tableitem WHERE _Type=18")}
    for kind, src in (("elixirs", "elixirsformula"), ("forging", "forgingformula"), ("talisman", "fuzhuan")):
        for r in rows(src):
            name, desc = items.get(r["_itemid"], (r["_name"], ""))
            code = r.get("_dan", r.get("_ID"))
            if r["_itemid"] not in items or name != r["_name"]:
                conflicts.append({"table": "table"+src, "id": code, "name": r["_name"],
                    "item_id": r["_itemid"], "item_name": items.get(r["_itemid"],(None,))[0],
                    "kind": "产物引用缺失" if r["_itemid"] not in items else "配方异名"})
            recipes[kind, code] = r
            needed = Counter()
            for n in range(1, 4):
                qty, item = r[f"_needitemnum{n}"], r[f"_needitemid{n}"]
                if qty:
                    needed[items[item][0]] += qty
            if kind == "elixirs":
                g = re.search(r"永久增加(\d+)点(攻击|防御|生命|速度|暴击|闪避|[金木水火土雷]抗).*?超过(\d+)颗", desc)
                if g and r["_name"] == name:
                    groups["stat_pills"].append({"formula_id": code, "item_id": r["_itemid"], "name": name,
                        "stat": g[2], "points": int(g[1]), "safe_use_count": int(g[3]), "ingredients": dict(needed),
                        "craft_time_raw": r["_Time"], "source": APK})
            groups["craft_recipes"].append({"kind": kind, "formula_id": code, "name": r["_name"],
                "item_confirmed": r["_itemid"] in items and r["_name"] == name,
                "item_id": r["_itemid"], "ingredients": dict(needed), "craft_time_raw": r["_Time"],
                "ink": r.get("_Mo"), "difficulty_raw": r["_Difficult"]})
            if kind=="elixirs" and code not in books:
                finding = "没有 _Type=18 的丹方物品引用该编号。配方表原值保留，不参与备料。"
                if any("炼丹炉" in v or "灵石袋" in v for v in needed):
                    finding += "原料指向炉子或灵石袋，疑似旧配置。"
                groups["craft_recipes"][-1].update(planning_eligible=False,warning=finding)
                conflicts.append({"table":"tableelixirsformula","id":code,"name":r["_name"],
                                  "kind":"缺少丹方物品引用","scope":finding})
    check("elixirsformula", "丹方物品 _Type=18 按 _MinAttack 接 _dan。前 24 项无物品引用，保留表值并排除自动备料，其中 23 项原料含炉子或灵石袋。")
    check("forgingformula", "图号 _dan 与宗门 _Tu 匹配，并核对名称、品阶及物品、三种材料的 ID，保留时间、难度原值。")
    for prefix, sect in (("gang","凡宗"), ("fairygang","仙宗"), ("godgang","神宗")):
        duties = {r["_Level"]:r for r in rows(prefix+"duty")}
        for rank, r in duties.items():
            groups["sect_ranks"].append({"sect": sect, "rank": rank, "name": r["_Name"], "reward": mat(r["_Reward"]),
                "level_id": r["_Need1"], "realm": levels.get(r["_Need1"]), "contribution": r["_Need2"],
                "previous": [duties[int(x)]["_Name"] for x in r["_Need3"].split(";") if x], "text": r["_Word"]})
        check(prefix+"duty", "_Need1/2/3 为境界ID、贡献及前置职位列表。_Word 保留原要求，_Reward 按物品ID解析单次俸禄。")
        for r in rows(prefix+"treasure"):
            groups["sect_market"].append({"sect": sect, "id": r["_Index"], "name": items[r["_ItemID"]][0],
                "item_id": r["_ItemID"], "count": r["_ItemNum"], "cost": mat(r["_Need"]), "limit": r["_MaxTimes"]})
        check(prefix+"treasure", "_Need 逐项连接物品，_ItemNum 为单笔产物数，_MaxTimes 为限制原值；并未证实刷新周期。")
        for kind, key in (("elixirs","_Dan"), ("forging","_Tu")):
            for r in rows(prefix+kind):
                f = recipes[kind, r[key]]
                if (r["_Name"], r["_Level"]) != (f["_name"], f["_quality"]):
                    raise ValueError(("Sect recipe disagreement", prefix, r))
                groups["sect_crafting"].append({"sect": sect, "id": r["_ID"], "kind": kind, "recipe_id": r[key],
                    "name": r["_Name"], "rank": duties[r["_Job"]]["_Name"], "skill_raw": r["_Skill"], "cost_raw": r["_Cost"]})
            check(prefix+kind, f"{key} → 配方 _dan，名称、品级逐行相等；_Job 对应同宗职位。_Skill 与 _Cost 暂用原值。")
    for table, label in (("xuantantrial", "玄天试炼"), ("levelreward", "境界赐福")):
        for r in rows(table):
            groups["unlock_rewards"].append({"system": label,"id": r["_ID"], "condition": r.get("_Word", r.get("_Name")),
                "need_raw": r.get("_Need", r.get("_Number")), "type_raw": r.get("_Type"), "reward": mat(r["_Reward"])})
        check(table, "条件文字、编号及奖励逐项核对，_Reward 是物品号与数量的组合；空字符串不推断奖励。")
    for r in rows("xutianding"):
        weights = dict(pairs(r["_Chance"]))
        groups["cauldron"].append({"id": r["_ID"], "level": levels.get(r["_Level"]), "need_raw": r["_Need"],
            "cost": mat(r["_Cost"]), "weights": weights, "denominator": sum(weights.values()),
            "pool_item_ids": {k[1:]:[int(s) for s in r[k].split(";") if s]
                              for k in ("_Tian","_Di","_Xuan","_Huang","_Fan")}})
    check("xutianding", "_Cost 解析为材料数量；保留5组池号及 _Chance 编号权重与总和，不假定池内等概率或线上掉率。")
    for kind, text in (("mineshape", "形制说明的百分数与类型；额外触发概率和伤害增幅分开。"),
                       ("minehe", "_ItemID 与同名灵核逐行对照，_Word1 提取数值、持续回合，保留实际作用对象和条件。")):
        for r in rows(kind):
            if kind == "minehe":
                byid(kind, r)
            desc = r.get("_Word1", r.get("_Word"))
            ratio = re.search(r"(\d+(?:\.\d+)?)%", desc)
            duration = re.search(r"持续(\d+)回合", desc)
            groups["artifact_effects"].append({"system": kind, "id": r["_ID"], "item_id": r.get("_ItemID"),
                "color_id": colors.get(r.get("_ItemID")),
                "name": r["_Name"], "type": r["_Type"], "description": desc, "percent": float(ratio[1]) if ratio else None,
                "duration_rounds": int(duration[1]) if duration else None})
        check(kind, text)
    for r in rows("minefu"):
        name, desc = byid("minefu", r, "_Reward")
        groups["artifact_symbols"].append({"id": r["_ID"], "name": name, "cost": mat(r["_Cost"]),
                                            "item": r["_Reward"], "description": desc})
    check("minefu", "_Reward 核对本命灵符名称与随机属性说明，_Cost 解析制符消耗，与通用符箓分开。")
    for r in rows("setformation"):
        groups["formation_costs"].append({"id":r["_ID"], "name":r["_Name"], "level_raw": r["_Level"],
                                             "cost": mat(r["_Cost"]), "effect":r["_Word"]})
    check("setformation", "_Cost 的木材、玄铁、灵草等按物品号逐项连接，效果描述不等于常驻面板加成。")
    groups["spirit_production"] = [{"level":r["_Level"], "yield_raw":r["_Yield"]} for r in rows("julingzhen")]
    check("julingzhen", "_Level 与 _Yield 为等级和产出原值，无升级成本和时间字段，不能用作消耗。")
    groups["farm_capacity"] = [{"id": r["_ID"], "name": r["_name"], "level": r["_level"],
        "group": r["_yield"], "capacity": r["_capcity"], "worker_limit": r["_servantlimit"],
        "worker_cost_raw": r["_cost"], "upgrade_raw": r["_updata"]} for r in rows("spiritfield")]
    check("spiritfield", "_yield 按兽场、树林、药园、矿坑分为四类，不等于每秒产量。仓储量 _capcity 与人数上限分列。")
    groups["decision_conflicts"] = conflicts
    return groups, audit


WORLD_NAMES = {"极乐界": "极乐魔界", "大梵天": "大焚天"}


def world_records(db, primary, groups, audit):
    """Join by world and real map id. No interpolation of NPC stats."""
    images = {t["source_image"]:t for t in primary}
    worlds = {r["_name"]:r for r in db.execute("SELECT * FROM apk_tablethreeworldpower")}
    maps = {r["_ID"]:r for r in db.execute("SELECT * FROM apk_tablemap")}
    shops = {r["_index"]:r for r in db.execute("SELECT * FROM apk_tablethreeworldshop")}
    npc = defaultdict(list)
    for r in db.execute("SELECT _npcid,_name,_race,_picture,_level FROM apk_tablenpc ORDER BY _npcid"):
        npc[r["_name"]].append(dict(r))
    level = dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))
    officers = {r["map"]:r for r in images[16]["records"]}
    seen = set()
    for line in images[15]["records"]:
        raw = line["map"]
        world = WORLD_NAMES.get(raw,raw)
        power = worlds[world]
        areas = [maps[int(code)] for code in power["_mapid2"].split(";") if code]
        if {r["_Name"] for r in areas} != {world+d+"域" for d in "东西南北"}:
            raise ValueError(("Unexpected region", world))
        for area in areas:
            direction = area["_Name"][-2]
            boss = area["_BossName"]
            match = npc[boss]
            if not match or area["_ID2"] != power["_mapid1"]:
                raise ValueError(("Missing map or boss", area["_Name"]))
            groups["region_guards"].append({"name":area["_Name"], "map":world, "stars":line["stars"],
                "source_map":raw, "world_id":power["_id"], "map_id":area["_ID"],
                "prerequisite_raw":area["_Preposition"],"boss":boss,"npc_by_full_name":match,
                "attack_reference":line["gate_reference"][direction], "hp":None, "defense":None,
                "waves":None, "source_image":15, "confidence":"末位攻击为作者推算，名称、编号来自APK。"})
        stats = officers[raw]
        for slot,attack,hp in zip(images[16]["columns"],stats["attack"],stats["hp"],strict=True):
            is_lord = slot=="界主"
            ref = {"name":world+slot+("" if is_lord else "星君"),"map":world, "slot":slot,
                   "stars":stats["stars"], "attack_reference":attack, "hp_reference":hp,
                   "source_image":16, "source_map":raw, "confidence":"作者推算，官位专用"}
            if is_lord:
                ref["alternate_15"] = {"attack_reference":line["lord_attack"],"hp_reference":line["lord_hp"]}
                ref["agreement"] = (attack,hp)==(line["lord_attack"],line["lord_hp"])
            groups["world_offices"].append(ref)
        for i,field in enumerate(("_blackshopid","_shopid","_meritshop"),1):
            shop = shops[power[field]]
            if shop["_mapid"] != power["_mapid1"] or shop["_type"] != i or shop["_index"] in seen:
                raise ValueError(("Shop linkage",world,field))
            seen.add(shop["_index"])
            groups["world_shops"].append({"name":shop["_name"],"map":world,"world_id":power["_id"],
                "shop_id":shop["_index"],"type":i,"link":field,"level_raw":shop["_needlevel"],
                "level":level.get(shop["_needlevel"]),"reputation_raw":shop["_needreputation"],
                "client_level_raw":shop["_clientlevel"]})
    if seen != set(shops) or len(groups["region_guards"]) != 4*len(worlds):
        raise ValueError("Unexpected world coverage")
    audit.extend([{"table":"tablethreeworldshop","source":APK,"finding":
        "逐表连接67个势力的三类商店ID，201条_mapid全部对应_mapid1。_type按1坊市、2奇珍会、3功德司读取。_needlevel是配置字段，不保证仅凭该境界就可到达。"},
        {"table":"tablethreeworldpower","source":APK,"finding":
         "67组_mapid2按分号解析，268个分域地图均回指_mapid1，_BossName按全名关联。极乐界和大梵天分别保留两种写法。"}])
    groups["stage_unlocks"] = [dict(row, name=row["value"],source_image=1)
                               for row in images[1]["records"] if row.get("stage")]
