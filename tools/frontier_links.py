"""Android 1.1.6 frontier configuration. Only SELECTs, no runtime client needed."""
from collections import defaultdict
import re

APK = "Android APK 1.1.6"


def _ids(value):
    return [int(v) for v in value.rstrip(";").split(";") if v]


def build_frontier_links(db):
    sections, checks = {}, []

    def read(table, key="_ID"):
        return {r[key]: dict(r) for r in db.execute(
            f"SELECT * FROM apk_table{table} ORDER BY {key}")}

    def add(section, table, raw, name, applies, **data):
        sections.setdefault("frontier_" + section, []).append(dict(
            name=name, source=APK, table="table" + table, raw=raw, applies=applies, **data))

    def check(table, finding):
        checks.append(dict(table="table" + table, source=APK, finding=finding))

    items = {r["_ID"]: dict(r) for r in db.execute(
        "SELECT _ID,_Name,_Desc,_UseLimit FROM apk_tableitem WHERE _ID IN (31,34,212,668,17666) "
        "OR _ID BETWEEN 13146 AND 13181 OR _ID BETWEEN 13389 AND 13658 OR _ID BETWEEN 16695 AND 16906")}
    npcs = {r["_npcid"]: r["_name"] for r in db.execute(
        "SELECT _npcid,_name FROM apk_tablenpc WHERE _npcid=3642 OR _npcid BETWEEN 10021 AND 13350 "
        "OR _npcid BETWEEN 15381 AND 17880")}

    def amounts(value):
        result = []
        for part in value.rstrip(";").split(";"):
            if part:
                key, quantity = map(int, part.split(","))
                result.append(dict(id=key, name=items[key]["_Name"], quantity=quantity))
        return result

    lands = read("wujinhuangyu")
    points = read("wujinhuangyumap")
    taixu = read("taixuzhidi")
    vault = defaultdict(list)
    for entry in read("huangyubaoku").values():
        vault[entry["_Map"]].append(entry["_ID"])
    check("huangyubaoku", "UIWuJinHuangYuMapEntry.OnRefreshPrompt及UIHuangYuBaoKu.OnRefreshData"
          "均读取_Map，每域10个编号，无物品数量与价格字段。")
    for land in lands.values():
        prior = taixu.get(land["_Map"])
        cost = amounts(land["_Cost"])
        add("lands", "wujinhuangyu", land, land["_Name"],
            "入口引用太虚之地与路引。首域字段为空或0。_Open为静态标志，具体通关判定和扣取频率未知。",
            prior_taixu=prior and dict(id=prior["_ID"], name=prior["_Name"], land=prior["_Pro"]),
            vault_ids=vault[land["_ID"]], cost=cost, permit=items[cost[0]["id"]] if cost else None)
    check("wujinhuangyu", "UIWuJinHuangYuMapEntry.OnClickButtons 同读_Open、_Map、_Cost、"
          "太虚之地名及物品名。后9域_Map对应上一域末个太虚之地，_Cost为本域路引1份。前4域_Open=1。")

    offices = defaultdict(list)
    for officer in read("huangyuofficer").values():
        point = points.get(officer["_Mapid"])
        if point:
            offices[point["_ID"]].append(officer["_ID"])
        add("land_offices", "huangyuofficer", officer, officer["_Name"],
            "按_Mapid定位地图点，0保留未定位。_Level为官职配置序号，不作人物境界。",
            location=point and point["_Name"], land=point and lands[point["_Map"]]["_Name"],
            npc=npcs[officer["_Npc"]])
    check("huangyuofficer", "TableHuangYuOfficer.GetAllByMap 读_Mapid。748条非零关联关、道庭、道殿，"
          "分别每处7、8、3职。另1122条_Mapid=0。1870条_Npc均与官职同名。")
    locations = {}
    for point in points.values():
        kind = point["_Type"]
        if not kind:
            continue
        locations[kind, point["_Jid"]] = point["_ID"]
        add("points", "wujinhuangyumap", point, point["_Name"],
            "按_Map归域。_Jid须分类型使用。残缺祭台同名多点，按原始_ID区分。",
            land=lands[point["_Map"]]["_Name"], office_ids=offices[point["_ID"]])
    check("wujinhuangyumap", "1054行中418个命名点在前4域，后6域636行_Type=0且空名。"
          "类型4/5/6分别以_Jid同名匹配72处太虚之地、36祖地、108魔神。")
    for kind, table, key in ((4, "taixuzhidi", "_Pro"), (5, "huangyuzudi", "_Map"),
                             (6, "huangyushenmo", "_Map")):
        records = taixu if kind == 4 else read(table)
        for i, row in records.items():
            location = locations.get((kind, i))
            land = lands[row[key]]
            extra = {}
            if kind == 4:
                extra["special"] = [items[j]["_Name"] for j in _ids(row["_Special"])]
                extra["display"] = [items[j]["_Name"] for j in _ids(row["_MapShow"])]
            add(table, table, row, row["_Name"],
                "仅静态配置，未定位地图点不推断开放。太虚特产与展示清单无掉率，祖地_Total单位未知。",
                land=land["_Name"], open_flag=land["_Open"], point_id=location,
                npc=npcs[row["_Npc" if kind == 4 else "_NpcId"]], **extra)
    check("taixuzhidi", "UIHuangYuTaiXuChallenge.OnRefreshPanel 同读_Npc、_Special及_MapShow。"
          "180处按_Pro分为十组，每组18处。UpdateTurnTimes 读_Step，均100。")
    check("huangyuzudi", "UIHuangYuZuDiChallengeTips.OnRefreshPanel 读_NpcId。90处按_Map各9处，"
          "祖地名与对应祖灵前缀相符。")
    check("huangyushenmo", "UIHuangYuShenMoList 按_Map读取，每域27项。270个_NpcId逐一对应同名魔神。")
    for shop in read("wujinhuangyushop", "_index").values():
        for triplet in shop["_sell"].rstrip(";").split(";"):
            item_id, _, _ = map(int, triplet.split(","))
            item = items[item_id]
            add("jade_shop", "wujinhuangyushop", dict(_index=shop["_index"], _sell=triplet,
                _type=shop["_type"], _shownum=shop["_shownum"]), shop["_name"] + "·" + item["_Name"],
                "三元组首项关联tableitem。后两项、售价、抽取与刷新规则未知。", item=item)
    check("wujinhuangyushop", "四店_sell首项逐一匹配物品。奇珍会首层含极品混沌方舟与大荒灵诀，"
          "每百年分别加1次免费探索、1次免费挑战祖灵。_shownum与候选总数分开。")
    for i in (16695, 16696, 16697, 16698, 16705, 16706, 16707, 16708, 16709, 16710, 16711, 13163):
        add("materials", "item", items[i], items[i]["_Name"], "物品说明限定用途，未推算单位产率。")
    for start, end in ((0, 0), (1, 18), (19, 36), (37, 180)):
        values = [dict(r) for r in db.execute(
            "SELECT * FROM apk_tablehuangyumingdaodian WHERE _Grade BETWEEN ? AND ? ORDER BY _Grade",
            (start, end))]
        add("flower", "huangyumingdaodian", values, f"明道殿{start}至{end}级",
            "点击界面读取等级与道花字段，未确认消耗、槽位或升级要求。", dhua=values[0]["_Dhua"])
    check("huangyumingdaodian", "UIMingDaoDainItem.OnClickedCom 读_Grade和_Dhua，"
          "0、1至18、19至36、37至180级对应0、1、2、3。")

    skies = read("nineheaven")
    worlds = read("nineheaveninetyworld")
    shops = read("nineheavenshop", "_index")
    areas = read("nineheavearea")
    roles = read("nineheaveofficial")
    neighbors = read("nineheavenearpos")
    positions = {(a["_Level"], a["_PlaceID"]): a["_ID"] for a in areas.values()}
    maps = {r["_ID"]: dict(r) for r in db.execute(
        "SELECT _ID,_Name,_Preposition FROM apk_tablemap WHERE _ID BETWEEN 1078 AND 1172 "
        "OR _ID BETWEEN 1309 AND 1398")}
    by_name = {m["_Name"]: m for m in maps.values()}
    gate = read("bigworldentry")[6]
    level = db.execute("SELECT _name FROM apk_tablelevel WHERE _level=?", (gate["_Level"],)).fetchone()[0]
    add("gate", "bigworldentry", gate, gate["_Name"],
        "入口原文称通关玉皇天具备一定实力。挑战成功全退，失败损失押金且百年内不可再战。"
        "同号地图和境界仅供核对，未验证服务端判定。",
        npc=npcs[gate["_NPC"]], need_map=maps[gate["_Need"]], level=level)
    check("bigworldentry", "仅第6行，_Need=1172对应玉皇天北域，与丹云界_Preposition相同。"
          "_Level=151同号大罗金仙1阶。_Word3与_Cost均为100万灵石挑战押金。")
    daily = {}
    for i, sky in skies.items():
        reward = amounts(sky["_Dailyreward"])
        daily[i] = next(x["quantity"] for x in reward if x["id"] == 13163)
        add("skies", "nineheaven", sky, sky["_Name"] + "·" + sky["_Master"],
            "静态_Dailyreward清单，领取身份、周期和在线发放未验证。", reward=reward)
    check("nineheaven", "OneHeavenDatas.InitBaseData 读宫名、等级、_Degree。9条_Dailyreward"
          "均含九天神露100至180、六材、七转金丹、火髓。")
    for i, world in worlds.items():
        area_map = by_name[world["_Name"]]
        channels = {k: shops[world[k]] for k in ("_Lingshi", "_Shangling", "_Yuanli")}
        add("worlds", "nineheaveninetyworld", world, world["_Name"],
            "同名tablemap提供配置前置。_mapid1不能直连分域。三种商店字段是索引，"
            "_needlevel为同号境界参考，未验证购买门槛或库存。",
            sky=skies[world["_Tian"]]["_Name"], map=area_map,
            previous=maps[area_map["_Preposition"]]["_Name"],
            shops=channels, shop_level_name=level,
            title_ids=_ids(world["_personchanllenge"]))
    check("nineheaveninetyworld", "九天各10界。UINineHeavenOfficialMain.OnClickButtons读取三店索引。"
          "_personchanllenge每界10项匹配同界天尊。丹云界_mapid1=1078同号玄明天西域，同名地图为1309。")
    check("nineheavenshop", "270店_index与界表三列逐一匹配，_mapid回指本界，类型1/2/4，"
          "_needlevel均151。OnOpen读店名、类型，未见直接读取该门槛。")
    for i, role in roles.items():
        add("titles", "nineheaveofficial", role, role["_Name"],
            "九天官职模板。_Area为0时不绑定具体分域。_Level为官职配置，战力条件未知。",
            world=worlds[role["_Word"]]["_Name"], npc=npcs[role["_NPC"]],
            area=areas[role["_Area"]]["_Name"] if role["_Area"] else None)
    check("nineheaveofficial", "每界10天尊、12尊者、1神将。2070个_NPC均同名，"
          "尊者_Area与分域_Xing互指。")
    for area in areas.values():
        pos, layer = area["_PlaceID"], area["_Level"]
        near = _ids(neighbors[pos]["_Near"])
        ids = _ids(area["_Challenge"])
        add("areas", "nineheavearea", area, area["_Name"],
            "_Challenge同号守卫重复不推算波数。_Reward为探索奖励界面配置。"
            "邻接按同层位置原方向列出，不保证实际可达。",
            world=worlds[area["_Word"]]["_Name"], guard=npcs[ids[0]],
            title=roles[area["_Xing"]]["_Name"] if area["_Xing"] else None,
            reward=amounts(area["_Reward"]), near_source=neighbors[pos],
            adjacent_ids=[positions[layer, j] for j in near])
    check("nineheavearea", "每界14域。1260条_Challenge各含3个相同守卫ID。"
          "OneHeavenWorldData.InitOfficialInfo读_Xing，1080域对应尊者。天府、天机域为0。")
    check("nineheavenearpos", "OneHeavenBlockData.InitBlockData读取_Near。每层140位置复用。"
          "51到85、71到41、85到61缺反向记录，未补边。")
    for source in read("nineheavensource", "_Level").values():
        add("source", "nineheavensource", source, f"九天本源{source['_Level']}级",
            "官职本源加成界面配置，四项UP对应属性和_Benyuan扣除方式未知。")
    check("nineheavensource", "UINineHeavenOfficalSourceAdd.OnRefreshPanel 读_Benyuan与_UP1至4。"
          "0至100级_Benyuan为100至10100，未按消耗累加。")

    ideas = read("heavenearthidea")
    for site in read("heavenearthsite").values():
        links = []
        for pair in site["_Zhenyi"].rstrip(";").split(";"):
            key, value = map(int, pair.split(","))
            links.append(dict(id=key, name=ideas[key]["_Name"], value=value))
        add("sites", "heavenearthsite", site, site["_Name"] + "天地道场",
            "按_AreaID匹配天机域。_Cost货币与真意第二数含义未确认，属性保留原字段。",
            area=areas[site["_AreaID"]]["_Name"], ideas=links)
    check("heavenearthsite", "90处_AreaID均对应同界天机域。UIHeavenEarthSiteFastEntryItemRender1.Update"
          "读取_Cost、属性与_Zhenyi。后者每项首数匹配天地真意ID。")
    for idea in ideas.values():
        add("ideas", "heavenearthidea", idea, "天地真意·" + idea["_Name"],
            "悟道效果以物品原文为准。Cost2至10仅按界面字段列出，支付单位未知。",
            item=items[idea["_ItemID"]])
    check("heavenearthidea", "270条_ItemID与物品同名。UIHeavenEarthIdeaItemRender2.Update"
          "读取_Wueffect、_Effect、_Type、_Cost2至10。")
    deals = read("nineheavemastertreasure", "_Index")
    material = deals[1]
    unit_cost = amounts(material["_Need"])[0]["quantity"]
    for deal in deals.values():
        item = items[deal["_ItemID"]]
        need = amounts(deal["_Need"])
        cost = need[0]["quantity"]
        budget = {skies[i]["_Name"]: (cost + n - 1) // n for i, n in daily.items()}
        effect = re.search(r"基础效果为：(\d+)点", item["_Desc"])
        add("treasure", "nineheavemastertreasure", deal, "帝君宝库·" + deal["_Name"],
            "静态情景，未见 _Dailyreward 直接读取。单次兑换假设从零库存、只领指定天 _Dailyreward 的神露、无其他支出，向上取整为所需领取次数。"
            "未承诺领取资格或现实天数。六材折算仅表示同预算可选其一，须有剩余额度。",
            item=item, name_conflict=item["_Name"] != deal["_Name"], need=need, claims_by_sky=budget,
            alternative_material_quantity=min(cost // unit_cost, material["_MaxTimes"]) * material["_ItemNum"],
            base_effect=int(effect[1]) if effect else None)
    check("nineheavemastertreasure", "TreasureData..ctor 读_ItemID、_ItemNum、_Need与_MaxTimes。"
          "前六项各100神露换500单材，后十项各限1次，丹阳戒及丹阳秘诀均需3000神露。第5项中土对应物品13150冢土。")
    check("item", "核对九天神露兑换用途、帝君秘诀基础效果、九域路引、祖地材料、"
          "五类道花源晶、大道碎片及道玄石的使用说明。")
    check("npc", "仅核九天守卫与官职、荒域官职、虚灵、祖灵和魔神的模板名，未推算挑战数值。")
    return sections, checks
