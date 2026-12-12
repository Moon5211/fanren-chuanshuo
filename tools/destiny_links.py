"""Offline calendar and log references. No client execution or random estimates."""
from collections import defaultdict
from datetime import date
import re

APK = "Android APK 1.1.6"
STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
COLUMNS = "Jia Yi Bing Ding Wu Ji Geng Xin Ren Gui".split()


def _slots(s):
    return sorted(set(map(int, re.findall(r"\{(\d+)\}", s))))


def _plain(s):
    return re.sub(r"\[/?color[^]]*\]", "", s)


def _check(ok, key):
    if not ok:
        raise ValueError(("destiny configuration mismatch", key))


def land_changes(sections, event_id, *, population=None, followers=None):
    """Convert observed absolute amounts to signed deltas for explicitly named resources."""
    event = next((r for r in sections["destiny_land_events"] if event_id in r["ids"]), None)
    if not event:
        raise ValueError("未知祖地事件")
    result = {}
    for metric, sign in event["directions"].items():
        amount = population if metric == "人口" else followers
        if type(amount) is not int or amount < 0:
            raise ValueError("请提供日志中的非负整数 " + metric)
        result[metric] = amount * sign
    return result


def day_candidate(sections, when):
    """A continuous day-cycle reconstruction, not verified client arithmetic."""
    y = when.year - int(when.month < 3)
    offsets = {r["year"]: r["offset"] for r in sections["destiny_years"]}
    months = {r["month"]: r["offset"] for r in sections["destiny_months"]}
    if not 1970 <= when.year <= 2030:
        raise ValueError("仅支持1970至2030年")
    idx = (offsets[y] + months[when.month] + when.day - 1) % 60
    return sections["destiny_cycle"][idx]["name"]


def build_destiny_links(db):
    groups = defaultdict(list)
    checks = []

    def rows(table):
        return list(db.execute("SELECT * FROM apk_table" + table + " ORDER BY 1"))

    def emit(group, table, name, applies, **fields):
        groups["destiny_" + group].append(dict(name=name, table="table"+table, source=APK,
                                                applies=applies, **fields))

    def check(t, finding):
        checks.append(dict(table="table"+t, source=APK, finding=finding))

    for r in rows("life"):
        emit("life", "life", r["_Name"], "CalculateLife 名称及 CalculateLuck 文案索引，选取公式未知。",
             id=r["_ID"], word_field="_Word", word_length=len(r["_Word"]))
    check("life", "UIKnowLife 分别读取10项名称和说明，未认定 _ID 等于日干码。")
    lookup = {r["_Word"]: r["_ID"] for r in rows("lifeskyearthfind")}
    cycle = {r["_ID"]: r for r in rows("lifeskyearth")}
    for i, r in cycle.items():
        stem, branch = r["_Name"]
        _check(r["_Day"] == STEMS.index(stem)+1 and lookup[r["_Name"]] ==
               BRANCHES.index(branch)*10+r["_Day"], i)
        emit("cycle", "lifeskyearth", r["_Name"], "五行保留原码，四条运势文案不作为概率。",
             id=i, day=r["_Day"], stem_type=r["_Type1"], branch_type=r["_Type2"],
             find_id=lookup[r["_Name"]], word_fields=[f"_Word{k}" for k in range(1, 5) if r[f"_Word{k}"]])
    check("lifeskyearth", "CalculateDHFont 使用 _Day、_Name 和 _ID，_Day 对应干序。SetFiveElement 读取两种类型码。")
    check("lifeskyearthfind", "120个干支组合按支分组、干排序。按字串对应六十甲子，不能直接互用ID。")
    for r in rows("lifeyearmonth"):
        day = date(r["_Year"], r["_Month"], r["_Day"])
        for field in ("_NianZhu", "_YueZhu"):
            _check(cycle[int(r[field+"ID"])]["_Name"] == r[field], r["_All"])
        emit("calendar", "lifeyearmonth", f"{day} {r['_NianZhu']}年 {r['_YueZhu']}月",
             "按拆分日期展示配置节点，冲突时不推断客户端切换日。",
             raw=dict(r), date=day.isoformat(), conflict=int(day.strftime("%Y%m%d")) != r["_All"])
    check("lifeyearmonth", "CalculateYMFont 读取 _All 及两柱名称和ID。733行柱名一致，19802016 与拆分日期1980-02-16冲突。")
    for r in rows("lifehourfind"):
        for stem, col in zip(STEMS, COLUMNS):
            i = r["_"+col]
            _check(cycle[i]["_Name"][1] == r["_DiZhi"], i)
            emit("hours", "lifehourfind", f"{stem}日{r['_DiZhi']}时 {cycle[i]['_Name']}",
                 "按日干列、时支行查时柱，不换算钟点或换日边界。",
                 id=r["_ID"], column="_"+col, cycle_id=i)
    check("lifehourfind", "CalculateDHFont 读取十干列，12行共120格的甲子ID均与时支一致。")
    for year, offset in rows("lifedayyearcount"):
        emit("years", "lifedayyearcount", f"{year}年日柱偏移", "一二月取上年为连续性推算。",
             year=year, offset=offset)
    for month, offset in rows("lifedaymonthcount"):
        emit("months", "lifedaymonthcount", f"{month}月日柱偏移", "与年偏移和日数相加按60循环，未验证客户端常数。",
             month=month, offset=offset)
    check("lifedayyearcount", "CalculateDHFont 读取 _YearNum。1969至2030逐年模60增加5，闰年增加6。")
    check("lifedaymonthcount", "CalculateDHFont 读取 _MonthNum。三月为0，按三月至次年二月顺序与月长模60相符。")

    caves = {r[0]: r for r in db.execute(
        "SELECT c._ID,c._Name,c._Zhen,f._Name,f._Time,c._guard,n._name FROM apk_tableownerlesscave c "
        "JOIN apk_tableformation f ON f._ID=c._Zhen JOIN apk_tablenpc n ON n._npcid=c._guard WHERE c._ID<=10")}
    travel = defaultdict(list)
    for r in rows("travel"):
        travel[r["_Word"]].append(r)
    for word, records in travel.items():
        ids = [r["_ID"] for r in records]
        slots = _slots(word)
        labels = {14: "败走", 15: "败走", 16: "一卷", 17: "一卷", 18: "一枚", 19: "一枚",
                  20: "物品", 21: "灵石", 22: "灵石", 23: "灵石", 24: "破损储物袋", 25: "无主洞府"}
        label = labels.get(ids[0], "物品及数量")
        emit("travel", "travel", f"凡间游历 {ids[0]} {label}", "同文合并，仅列文案线索，行数不是触发权重。",
             ids=ids, slots=slots, quantity_slot=3 if 3 in slots else None,
             item_id=34 if label == "灵石" else None)
        for r in records:
            if r["_Dongfu"]:
                i, name, z, form, time, guard, npc = caves[r["_Dongfu"]]
                _check("无主洞府" in word, i)
                emit("caves", "travel", f"游历洞府候选 {name}", "按 _Dongfu 同号试配 ownerlesscave，未证实实际目的地或时间单位。",
                     id=r["_ID"], dongfu=i, formation_id=z, formation=form, time_raw=time,
                     guard_id=guard, guard=npc)
    check("travel", "UITravelPanel 同读 _Word 和 _Dongfu。250行25种文案，只有无主洞府10行带非零码1至10。")
    for r in rows("mapexploreaddressname"):
        emit("places", "mapexploreaddressname", r["_Name"], "地图详情事件地点候选，未绑定固定地图或奖励。", id=r["_ID"])
    check("mapexploreaddressname", "UIMapDetailUtils.GetEvent 同读16地点名称池与三种探索事件文案，未见逐地点掉落关联。")

    def pools(t, key, text):
        grouped = defaultdict(list)
        for r in rows(t):
            grouped[r[key] if key else 0].append(r)
        return {k: dict(count=len(v), distinct=len({r[text] for r in v}),
                        first_id=v[0][0], last_id=v[-1][0]) for k, v in grouped.items()}

    for k, stats in pools("smallworldtraveltext", "_Type", "_text").items():
        emit("smallworld", "smallworldtraveltext", f"小世界游历文案类型{k}",
             "GetTravelSpecialText 读取文案，按原文去重，不据此推算收益。", type=k, **stats)
    check("smallworldtraveltext", "SystemSmallWorldSpirit.GetTravelSpecialText 直接读取 _text。六类各28行，原文去重分别28、6、8、6、6、6种。未证实 _Type 对应的玩法。")
    kids = {r["_ID"]: r["_Name"] for r in rows("kidsname")}
    names = {r["_ID"]: r["_Name"] for r in rows("playernpcname")}
    _check(kids == names, "name pools")
    surnames = {r["_LastName"]: r["_ID"] for r in rows("playernpcsurname")}
    reverse = {v: k for k, v in names.items()}
    levels = dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))
    for r in rows("playernpc"):
        name = r["_Name"]
        matches = [dict(surname_id=surnames[name[:i]], name_id=reverse[name[i:]])
                   for i in range(1, len(name)) if name[:i] in surnames and name[i:] in reverse]
        emit("npcs", "playernpc", name, "按ID区分重名角色。姓名仅列可拆分组合，未确认生成来源或实战强度。",
             id=r["_ID"], gender=r["_Gender"], level=r["_Level"], level_name=levels[r["_Level"]],
             possible_splits=matches)
    check("playernpc", "活动界面使用等级、姓名，望仙楼读取性别。348行仅287个不同姓名，按ID保留。")
    for t, label, key, field in (("kidsname", "道童名", "_Sex", "_Name"),
                                 ("playernpcname", "宗门角色名", None, "_Name"),
                                 ("playernpcsurname", "宗门角色姓", None, "_LastName")):
        for k, stats in pools(t, key, field).items():
            emit("names", t, label + (f" 性别码{k}" if key else ""), "按字段分组计数，首末ID只标范围。",
                 filter_code=k, **stats)
    check("kidsname", "DaoTongData 读取 _Name。1069组ID和名字与 playernpcname 完全一致，未跨表套用性别。")
    check("playernpcname", "宗门比试界面同读 _Name 和姓氏，1069个名字均唯一。")
    check("playernpcsurname", "宗门比试读取 _LastName，219个不同姓氏，可按全名拆分回查。")

    country = "shenxubodyworldcountry"
    masters = pools(country+"mastername", "_Race", "_Name")
    kingdoms = pools(country+"name", "_ZzuID", "_Gjname")
    for r in rows("shenxubodyworldrace"):
        i = r["_ID"]
        emit("kingdoms", country+"name", r["_Name"]+"国名与君主名", "按族码分组，君主名来自同族 countrymastername。",
             race=i, title=r["_Gjhdmc"], kingdoms=kingdoms[i], masters=masters[i])
    emit("names", country+"mastersurname", "神墟君主姓氏", "姓氏表不含族码。",
         **pools(country+"mastersurname", None, "_Surname")[0])
    check(country+"mastername", "GetMasterName 读取 _Race、_Name，各族500行，妖灵巫三族去重各492名。")
    check(country+"mastersurname", "GetMasterSurname 读取 _Surname，197个不同姓氏，无分族字段。")
    check(country+"name", "GetCountryNameRandom 读取 _ZzuID 与 _Gjname。人族119名，其余七族各100名。")
    for r in rows(country+"level"):
        emit("country_levels", country+"level", r["_Wcgm"], "国家升级界面展示用语，升级条件未知。",
             id=r["_ID"], code=r["_Gmdw"])
    check(country+"level", "国家升级界面和 GetLogString 同读 _Wcgm，五档 _Gmdw 与ID一致。")
    world = "shenxubodyworldfanjieworld"
    for r in rows(world):
        emit("worlds", world, r["_Name"], "凡界驻地名称，无固定种族归属证据。", id=r["_ID"])
    check(world, "ShenXuWorldFanJieZhuDi.OnRefreshData 读取八洲名称。")
    land = "shenxubodyworldzudieventtext"
    types = defaultdict(list)
    for r in rows(land):
        types[r["_Type"]].append(r)
    for k, events in types.items():
        signatures = set()
        for r in events:
            hits = re.findall(r"(人口|阳神庙信徒|阴神庙信徒)(?:虽|却|依然)?(增加|减少)了\{(\d)\}", _plain(r["_Text"]))
            _check(bool(hits) == (k != 8), r["_ID"])
            signatures.add(tuple(hits))
        _check(len(signatures) == 1, k)
        hits = signatures.pop()
        label = "、".join(a+b for a, b, _ in hits) or "平稳"
        emit("land_events", land, f"神墟祖地 {label}", "逐文案抽取变动方向，数量由日志填入，未列项未知。",
             type=k, ids=[r["_ID"] for r in events], directions={a: 1 if b == "增加" else -1 for a,b,_ in hits},
             slots={a: int(c) for a,_,c in hits})
    check(land, "GetLogString 读取153条祖地模板，15类内方向一致，人口用{2}，阴阳信徒用{4}，8类无明确数额。")
    country_logs = defaultdict(list)
    for r in rows("shenxucountryevent"):
        country_logs[tuple(_slots(r["_Text"]))].append(r["_ID"])
    for slots, ids in country_logs.items():
        emit("country_logs", "shenxucountryevent", "神墟国家日志 参数"+str(len(slots)),
             "按日志参数分组，未绑定具体国家或资源。", ids=ids, slots=list(slots))
    check("shenxucountryevent", "GetLogString 读取 _Text，211行仅用{0}，166号额外用{1}。")
    for r in rows("shenxuevent"):
        for i, label in enumerate(("神殿废墟", "残缺神殿", "残破神宫", "古神禁地", "远古残垣断壁"), 1):
            field = f"_Text{i}"
            text = _plain(r[field])
            _check(label in text and "获得{3}" in text, field)
            emit("exploration", "shenxuevent", "神墟探索 "+label, "奖励为动态参数，未提供掉落表。",
                 id=r["_ID"], field=field, reward_slot=3, slots=_slots(text))
    check("shenxuevent", "UIShenXuMapPanel 读取 _Text1至5，五场景均使用{3}填入收获。")
    return dict(groups), checks
