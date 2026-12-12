"""Read-only Android 1.1.6 links. UI method names refer to table-usage.json."""
import re

APK = "Android APK 1.1.6"


def build_underworld_links(db):
    sections, checks = {}, []

    def rows(table, order="_ID"):
        return db.execute(f"SELECT * FROM apk_table{table} ORDER BY {order}")

    def index(table):
        return {r["_ID"]: r for r in rows(table)}

    def add(group, name, table, raw, applies, **data):
        record = dict(name=name, source=APK, table="table" + table, raw=dict(raw),
                      applies=applies, **data)
        sections.setdefault("underworld_" + group, []).append(record)
        return record

    def checked(table, finding):
        checks.append(dict(table="table" + table, source=APK, finding=finding))

    items = {r["_ID"]: dict(r) for r in db.execute(
        "SELECT _ID,_Name,_Desc,_UseLimit FROM apk_tableitem "
        "WHERE _ID BETWEEN 16001 AND 16189 OR _ID IN (34,1694)")}
    npcs = {r["_npcid"]: r["_name"] for r in db.execute(
        "SELECT _npcid,_name FROM apk_tablenpc WHERE _npcid=3638 OR _npcid BETWEEN 14001 AND 14230")}

    def amounts(value):
        result = []
        for pair in value.rstrip(";").split(";"):
            key, qty = map(int, pair.split(","))
            result.append(dict(id=key, name=items[key]["_Name"], quantity=qty))
        return result

    gate = index("bigworldentry")[2]
    add("entry", npcs[gate["_NPC"]], "bigworldentry", gate,
        "仅入口挑战。太明天是实力提示，未证实为硬前置。_Need、_Level 保留原码。",
        npc_table="tablenpc", deposit_stones=gate["_Cost"], success_net_cost=0,
        failure_net_cost=gate["_Cost"], failure_lock="百年内无法再次挑战")
    checked("bigworldentry", "UIBigWorldEntry.OnOpen/OnClickButtons/UpdateStep 读取守卫、费用与提示。"
            "第2行守卫3638，押金20000灵石，成功全退，失败不退且百年内不能再战。")
    for world in rows("threeworldentry"):
        if world["_World"] != 3:
            continue
        areas = [dict(r) for r in db.execute(
            "SELECT _ID,_Name,_Name2,_BossName,_Preposition FROM apk_tablemap "
            "WHERE _Name2=? ORDER BY _ID", (world["_Name"],))]
        same_id = db.execute("SELECT _Name FROM apk_tablemap WHERE _ID=?",
                             (world["_MapID"],)).fetchone()
        add("regions", world["_Name"], "threeworldentry", world,
            "三界分域按 tablemap._Name2 同名归组。_MapID 同号地图仅供排错。"
            "分域守关王与冥界之门守卫、鬼门关镇守鬼王分开。",
            areas=areas, same_number_map=same_id[0] if same_id else None)
    checked("threeworldentry", "_World=3 的19项按名称各对应4域。枉死地狱_MapID=1044，"
            "同号地图为梵度天北域，不能直接作分域外键。")
    checked("map", "核对_Name2 与三界冥界19个名称及76个分域_BossName。枉死地狱分域ID为1173至1176。")

    for key in (16001, 16012, 16013, 16014, 16184, 16185, 16186, 16187, 16188, 16189):
        add("resources", items[key]["_Name"], "item", items[key],
            "按物品说明。因果、情缘的描述用词交叉，保留原文。轮回符按大世界时间，不折算现实时间。")
    bosses = index("hellguimenguanboss")
    tasks = index("hellguimenguanorder")
    for key, task in tasks.items():
        add("orders", npcs[task["_NpcID"]], "hellguimenguanorder", task,
            "鬼门关关联任务，tablenpc 按 _NpcID 匹配。通缉犯遭遇概率未知。",
            gate_ids=[b["_ID"] for b in bosses.values()
                      if str(key) in b["_TaskID"].split(",")])
    for road in rows("hellhuangquanlu"):
        boss = bosses[road["_Gmg"]]
        token = items[road["_Prop"]]
        reward = amounts(boss["_Reward1"])
        if (road["_Name"] not in token["_Desc"] or
                not any(x["id"] == road["_Prop"] for x in reward)):
            raise ValueError(("令牌与冥域不符", road["_ID"]))
        spirits = [dict(r) for r in db.execute(
            "SELECT _ID,_Xling,_Name,_Degree,_Text FROM apk_tablehellhuangquanluoldspirit "
            "WHERE _Xling=? ORDER BY _Degree", (road["_ID"],))]
        add("roads", "黄泉路·" + road["_Name"] + "·" + boss["_Name"], "hellhuangquanlu", road,
            "城隍路引用于召出鬼门关。冥域须缴相应令牌，扣取频率未知。"
            "_Max 仅确认用于产出界面。任务序列不代表必须逐一击败。先灵档位不推算奖励量。",
            entry_item=items[16001], token=token, boss_table="tablehellguimenguanboss",
            boss=dict(boss), npc=npcs[boss["_Npc"]], reward=reward,
            task_count=len(boss["_TaskID"].rstrip(",").split(",")),
            spirit_table="tablehellhuangquanluoldspirit", spirits=spirits)
    checked("hellhuangquanlu", "UIHellHuangQuanLu.GetMapItemPass 读_Gmg，OnCheckMapPass 读_Prop与物品名。"
            "10域令牌均与对应关卡奖励及道具描述一致。")
    checked("hellguimenguanboss", "UIHellBossSubPanel1.OnRefreshPanel 读_Npc与_Reward1。"
            "十关各奖对应令牌1枚、魂晶、冥玉和灵石。_TaskID 为逐关扩展的前缀。")
    checked("hellguimenguanorder", "HellBossTaskItem.OnRefresh 读_NpcID及NPC名。200项对应关卡_TaskID引用。")
    checked("hellhuangquanluoldspirit", "UIHellHuangQuanLuRewardItemRender2.Update 读_Degree、_Text等。按_Xling与冥域同名核对，每域5档。")
    for event in rows("hellhuangquanluexploreevent"):
        texts=[event[f"_Text{i}"] for i in range(1,11)]
        typ=event["_Type"]
        flag=(event["_NPC"],event["_Play"])
        if typ in (1,4):
            label,indices={1:("无收获",set()),4:("通缉犯",{9,10})}[typ]
            if flag!=(0,0) or not all(("通缉犯" if typ==4 else "所获") in s for s in texts):
                raise ValueError(("黄泉路特殊日志",event["_ID"]))
        else:
            label,indices={(0,0):("残魂碎片" if typ==3 else f"收获·类型{typ}",{6,7} if typ==3 else {3}),
                           (1,0):(f"遭遇·NPC标记{typ}",{4,8 if typ==3 else 5}),
                           (0,1):(f"遭遇·Play标记{typ}",{2,8 if typ==3 else 5})}[flag]
        tokens=[{int(i) for i in re.findall(r"\{(\d+)\}",s)} for s in texts]
        if not all(v-{11}=={0,1}|indices for v in tokens):
            raise ValueError(("黄泉路日志参数",event["_ID"]))
        add("events","黄泉路探索·"+label,"hellhuangquanluexploreevent",event,
            "按文案与占位符分组。不能由模板数量或标记推断各域掉率、对手或实际奖励。",
            fields_used=sorted(set.union(*tokens)),different_texts=len(set(texts)))
    checked("hellhuangquanluexploreevent", "20 组共 200 条文案逐条核对占位参数。"
            "YellowRoadExplorEvent.GetTableText 可见读取 _Text1–7、9、10，未见 _Text8。")
    for book in rows("hellhuangquanlubook", "_PropID"):
        page, target = items[book["_PropID"]], items[book["_Gfa"]]
        add("books", page["_Name"], "hellhuangquanlubook", book,
            "黄泉路残页与功法按 tableitem 原文核对，集齐数量和具体掉落域未知。",
            fragment=page, book=target)
    checked("hellhuangquanlubook", "30对_PropID残页与_Gfa功法物品同名，"
            "UIHellHuangQuanLuRewardItemRender1.Update 读_Gfa和物品名称、品质。")
    rules = index("hellrule")
    for step in rows("hellnaiheqiao"):
        if step["_NpcID"]:
            npc = npcs[step["_NpcID"]]
            add("bridge", f"奈何桥{step['_Steps']}步·{npc}", "hellnaiheqiao", step,
                "仅列配置有NPC的步位。法则关联不证明击败即解锁或需满级。",
                npc=npc, rule_table="tablehellrule", rule=dict(rules[step["_Fze"]]))
    checked("hellnaiheqiao", "UIHellBridgePanel.OnShowRule 同读_NpcID、_Fze及NPC、法则名。"
            "0至100步仅5的正倍数有法则身。")
    checked("hellrule", "20个_ID与桥上_Fze逐一匹配，_Name用于展示，_Max和_Type不解释为战力门槛。")
    checked("npc", "复核入口3638、鬼门关十王、200个任务NPC及20个桥上法则身的ID与名称，不推算战斗属性。")

    offers = {}
    for table, label in (("hellmengpotreasure", "孟婆亭"), ("hellmengpoprivatetreasure", "孟婆私库")):
        for row in rows(table, "_Index"):
            cost, output = amounts(row["_ItemNum"]), amounts(row["_ItemID"])
            item = items[output[0]["id"]]
            offer = add("exchanges", f"{label}·{item['_Name']}（{row['_Index']}）", table, row,
                        "单次兑换。_Times 为配置次数，刷新周期未知。物品_UseLimit另列，0不推定无限。",
                        cost=cost, output=output, item=item,
                        full_cost=[dict(x, quantity=x["quantity"] * row["_Times"]) for x in cost],
                        full_output=output[0]["quantity"] * row["_Times"])
            if label == "孟婆亭":
                offers[row["_Index"]] = offer
    checked("hellmengpotreasure", "TreasureData..ctor 读_Index、_ItemID、_ItemNum、_Times。"
            "35项中1为汤，2、3为材料换魂晶，32为400魂力换1轮回符，33至35支付阴德。")
    checked("hellmengpoprivatetreasure", "TreasureData..ctor 同字段。前三项各支付20上品灵石，"
            "第4项用1轮回丹换6地藏印，与服用轮回丹增加连续次数互斥。")
    soup = offers[1]
    alternatives = {offers[i]["cost"][0]["id"]: offers[i] for i in (2, 3)}
    gain = re.search(r"(\d+)点攻击、(\d+)点防御、(\d+)点生命", soup["item"]["_Desc"])
    if not gain:
        raise ValueError("无法解析孟婆汤属性")
    for bowls in range(1, soup["raw"]["_Times"] + 1):
        crystals = 0
        leftovers = {}
        for material in soup["cost"]:
            alt = alternatives[material["id"]]
            total = bowls * material["quantity"]
            unit = alt["cost"][0]["quantity"]
            count = min(total // unit, alt["raw"]["_Times"])
            crystals += count * alt["output"][0]["quantity"]
            leftovers[material["name"]] = total - count * unit
        add("budgets", f"孟婆汤{bowls}碗与换魂晶比较", "hellmengpotreasure",
            {"_Index": [1, 2, 3], "item_id": 16015},
            "假设三项次数未用且境界、剩余服用额度允许。两方案互斥，换晶受各99次限制。"
            "优先永久属性时先留足汤料，仅把余料换晶。",
            materials={x["name"]: bowls * x["quantity"] for x in soup["cost"]},
            permanent_gain=dict(zip(("攻击", "防御", "生命"), (int(v)*bowls for v in gain.groups()))),
            alternative_crystals=crystals, alternative_left=leftovers)
    checked("item", "核查城隍路引与十域入关令牌用途、残页与功法、孟婆汤每碗属性、聚魂珠取用条件、"
            "轮回符4小时口径及六界之力金仙使用条件。轮回印与轮回丹使用上限分别为30与5。")

    worlds = index("hellsixworld")
    previous = {}
    for row in rows("hellreincarnationbook", "_Dao,_Condition"):
        dao = row["_Dao"]
        world = worlds[dao]
        power = items[world["_Reward"]]
        reward = amounts(row["_Reward"])
        if world["_DName"] not in row["_Name"] or reward[0]["id"] != power["_ID"]:
            raise ValueError(("轮回道与奖励不符", row["_ID"]))
        add("reincarnation", row["_Name"], "hellreincarnationbook", row,
            "本档奖励，非每世收入。_Open仅保留配置，未确认实时开放。金仙要求针对界力使用，"
            "不推定为轮回入场条件。未将轮回印加成计入档位奖励。",
            world_table="tablehellsixworld", world=dict(world), power=power,
            reward=reward, additional_lives=row["_Condition"] - previous.get(dao, 0))
        previous[dao] = row["_Condition"]
    checked("hellsixworld", "_Reward逐道对应tableitem界力及轮回档位首项。仅人间道、饿鬼道_Open=1，"
            "未见直接读取该标志的证据。")
    checked("hellreincarnationbook", "UIHellReincarnationBookItemRender1.Update 同读名称、条件、奖励。"
            "六道各7档，10至500世，均为本界之力和轮回真意。")
    return sections, checks
