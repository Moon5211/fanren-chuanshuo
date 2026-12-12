"""三宗静态配置。保留讲道文本差异，分开各塔与各类兑换。"""
from collections import Counter, defaultdict
import re

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def _ids(text):
    return [int(s) for s in text.strip(";").split(";")]


def _verify(value, *context):
    if not value:
        raise ValueError(("宗门配置不符", *context))


def tower_rewards(records, table, cleared, target):
    """指定来源，累计 (cleared, target] 各奖励一次。"""
    if table not in ("tablegangshilian", "tablegangxiandaota", "tablegodgangxiandaota"):
        raise ValueError("需指定试炼塔、仙道塔或神道塔原表")
    available = [r for r in records if r["table"] == table]
    if (type(cleared) is not int or type(target) is not int or not 0 <= cleared <= target
            or not available or target > max(r["floor"] for r in available)):
        raise ValueError("层数越界")
    selected = [r for r in available if cleared < r["floor"] <= target]
    _verify(sorted(r["floor"] for r in selected) == list(range(cleared+1, target+1)), "层号缺失或重复")
    counts = Counter()
    for r in selected:
        for x in r["rewards"]:
            counts[x["id"]] += x["count"]
    return dict(counts)


def build_clan_links(db):
    groups, checks = defaultdict(list), []

    def rows(t, cols="*"):
        return [dict(r) for r in db.execute(f"SELECT {cols} FROM apk_table{t} ORDER BY 1")]

    def indexed(t, cols="*"):
        return {r["_ID"]: r for r in rows(t, cols)}

    def add(key, t, r, name, note, **data):
        groups["clan_"+key].append(dict(name=name, table="table"+t, source=APK,
                                        raw=r, applicability=note, **data))

    def check(t, finding):
        checks.append(dict(table="table"+t, source=APK, finding=finding))

    items = indexed("item", "_ID,_Name,_MinAttack")

    def materials(text):
        return [dict(id=i, name=items[i]["_Name"], count=n) for i, n in pairs(text)]

    sects = {1: ("gang", "凡宗"), 2: ("fairygang", "仙宗"), 3: ("godgang", "神宗")}
    bosses = indexed("playernpc", "_ID,_Name,_Level")
    for r in rows("gang", "_id,_name,_quality,_type,_Boss,_Justice"):
        boss = bosses[r["_Boss"]]
        add("schools", "gang", r, r["_name"], "大殿配置人物，等级不代表挑战门槛。",
            sect=sects[r["_type"]][1], boss=boss, boss_table="tableplayernpc")
    check("gang", "大殿 OnRefreshDuty 同读 _Boss 与 PlayerNPC._Name，逐门接 tableplayernpc，不能接普通 NPC。")

    arts = indexed("gongfa", "_ID,_Name,_Level,_Effect")
    gods = indexed("gongfagod", "_ID,_Name,_Level,_Wu")
    for p, sect in sects.values():
        t = p+"competition"
        for r in rows(t):
            add("competition", t, r, f"{sect}大比·奖励档{r['_ID']}",
                "按配置档列出，不推断名次、次数或报名成本。", rewards=materials(r["_Reward"]))
        check(t, "大比 OnDataRefresh 读取 _Reward，六档分别按物品号与数量解析。")
        t = p+"jiangdao"
        god = p == "godgang"
        by_name = {x["_Name"]: x["_ID"] for x in (gods if god else arts).values()}
        for r in rows(t):
            title = re.search("《(.+?)》", r["_Word1"])
            result = re.search(r"自身机缘(.+?)提高了：(\d+)点", r["_Word2"])
            _verify(title and result and title[0] in r["_Word2"]
                    and all(r["_Name"] in r[k] for k in ("_Word1", "_Word2")), t, r["_ID"])
            label, points = result[1], int(result[2])
            aid = by_name.get(title[1])
            _verify(aid or god and title[1] == "真元通仙秒经", t, title[1])
            add("lectures", t, dict(_ID=r["_ID"], _Name=r["_Name"], _Icon=r["_Icon"],
                                    _Word1_title=title[0], _Word2_result=result[0]),
                f"{sect}·{r['_Name']}{title[0]}·{label}+{points}",
                "讲道日志机缘点数，未证实可自选、出现概率或听讲成本。",
                sect=sect, attribute=label, points=points, art_id=aid,
                art_table="tablegongfagod" if god else "tablegongfa",
                conflict=None if aid else "原文作秒经，功法19作妙经，未强行关联")
        check(t, "讲道预告与日志核对长老、书名，从 _Word2 提取机缘属性和点数。"
              + ("43、110 的秒经与妙经不完全同名。" if god else "逐项同名关联功法。"))

    for t, label in (("gangshilian", "试炼塔"), ("gangxiandaota", "仙道塔"),
                     ("godgangxiandaota", "神道塔")):
        data = rows(t)
        for r in data:
            add("towers", t, r, f"{label}第{r['_ID']}层", "单层静态奖励，未推定重置周期、挑战次数或考核开销。",
                floor=r["_ID"], rewards=materials(r["_Reward"]))
        sums = tower_rewards(groups["clan_towers"], "table"+t, 0, len(data))
        add("tower_totals", t, dict(first=1, last=len(data)), label+"·全层奖励合计",
            "每层领取一次的算术和，不含额外奖励。",
            totals=[dict(id=i, name=items[i]["_Name"], count=n) for i, n in sorted(sums.items())])
        check(t, f"挑战提示读取 _Reward，逐项连接物品并验证层号1至{len(data)}连续，单独汇总。")

    for r in rows("gangshenshou"):
        add("exchanges", "gangshenshou", r, "神兽兑换·"+items[r["_ItemID"]]["_Name"],
            "仙宗面板读取分类，保留限制原值，999不按无限处理。",
            cost=materials(r["_Need"]), quantity=r["_ItemNum"], limit_raw=r["_MaxTimes"])
    check("gangshenshou", "神兽面板 IsEnough 读取 _Need，区分贡献与多种药材。Update 读取产物量与限制。")

    duty = dict(db.execute("SELECT _Level,_Name FROM apk_tablegangduty"))
    for r in rows("gangxg"):
        entries = [arts[i] for i in _ids(r["_Include"])]
        add("library", "gangxg", r, f"玄功阁第{r['_ID']}层", "灵石单价参照攻略，假设每本付费一次，"
            "未计免费次数或重复抽取。", duty=duty[r["_Need"]], books=entries,
            guide_id="406433571226520806", paragraph=[14,15,21,28,34,41][r["_ID"]-1],
            stone_each=r["_cost"], stone_once_each=r["_cost"]*len(entries))
    check("gangxg", "BtnUpClicked 同读 _Need 与职位，抽取面板读取 _cost；_Include 对应功法号，灵石单位另据攻略。")
    for r in rows("godganginhertstarsea"):
        entries = [gods[i] for i in _ids(r["_Inclued"])]
        _verify(len(entries) == 5 and len({x["_Level"] for x in entries}) == 1, "星海", r)
        add("inheritance", "godganginhertstarsea", r, f"神宗星海传承第{r['_ID']}组",
            "只取明列功法，不补同级第六本，_Wu 单位未知。", arts=entries, art_table="tablegongfagod")
    check("godganginhertstarsea", "GetLearnGongFaTableId 读取 _Inclued，各组对应五本同级神宗功法。")

    spells = indexed("spells", "_ID,_Name,_Level,_Grade")
    for p, sect in list(sects.values())[:2]:
        t = p+"xs"
        pool = {}
        for r in rows(t):
            spell = spells[r["_Fa"]]
            _verify(spell["_Grade"] == r["_Level"], t, r)
            pool[r["_Fa"]] = r
            add("spells", t, r, sect+"·"+spell["_Name"], "抽取面板读取心得值，未证实每抽必得或重复规则。",
                spell=spell, xinde=r["_Xinde"])
        check(t, "按 _Fa 接 spells，_Level 等于 _Grade。OnLotteryData 读取 _Xinde，未推断概率。")
        t = p+"xstreasure"
        for r in rows(t):
            item = items[r["_ItemID"]]
            i = item["_MinAttack"]
            _verify(item["_Name"] == spells[i]["_Name"] and i in pool, t, r)
            add("spell_exchange", t, r, sect+"兑换·"+item["_Name"],
                "通过物品 _MinAttack 取法术号，需求单位与实际可兑次数未知。",
                spell=spells[i], pool_id=pool[i]["_ID"], need_raw=r["_Need"])
        check(t, "兑换面板同读 _Need、物品 _MinAttack 与法术名，逐条同名并匹配本宗法术池。")
    for r in rows("godgangspell"):
        lower, upper = spells[r["_Xian"]], spells[r["_Shen"]]
        _verify("神·"+lower["_Name"] == upper["_Name"]
                and lower["_Grade"] == upper["_Grade"] == r["_Level"], "神术", r)
        add("god_spells", "godgangspell", r, upper["_Name"],
            "同名同品对应，不推断消耗仙术、学习前置或 _Cost 币种。",
            fairy=lower, god=upper, cost_raw=r["_Cost"])
    check("godgangspell", "兑换读取 _Shen、_Cost，_Xian 经名称前缀和品级双重验证。")
    for r in rows("godgangtreasure"):
        if r["_ItemID"] == 13996:
            add("exchanges", "godgangtreasure", r, "神术修炼心得·"+materials(r["_Need"])[0]["name"]+"兑换",
                "单笔价格，不能据此指定神术 _Cost 支付物。", cost=materials(r["_Need"]),
                quantity=r["_ItemNum"], limit_raw=r["_MaxTimes"])

    targets = {1: "setformation", 2: "formation", 3: "breakformationspells"}
    catalogs = {i: indexed(t) for i, t in targets.items()}
    jobs = dict(db.execute("SELECT _Level,_Name FROM apk_tablefairygangduty"))
    fairy = {}
    for t, sect in (("qixing", "仙宗"), ("godgangqixing", "神宗")):
        for r in rows(t):
            kind, i = key = (r["_Type"], r["_TypeID"])
            base = catalogs[kind][i]
            _verify(base["_Name"] == r["_Name"] and base["_Level"] == r["_Pinji"]
                    and r["_Skill"] == 10*r["_Pinji"], t, r)
            other = fairy.get(key)
            if t == "qixing":
                fairy[key] = r
            elif other:
                _verify(other["_Cost"] == 2*r["_Cost"], "共有阵法", key)
            add("formations", t, r, sect+"七星阁·"+r["_Name"],
                "仙宗学习贡献口径据攻略，神宗单位待核。布阵材料与学习分列，不折算考核次数。",
                target_table="table"+targets[kind], duty_label=jobs[r["_Job"]],
                cost_raw=r["_Cost"], guide_id="406784100133766389" if t=="qixing" else None,
                guide_paragraph=113 if t=="qixing" else None,
                setup=materials(base["_Cost"]) if kind==1 else None,
                fairy_id=other["_ID"] if other else None,
                fairy_cost_raw=other["_Cost"] if other else None)
        check(t, "按类型与编号连接布阵、阵图、禁法，名称匹配，目标等级等于 _Pinji，_Skill 为其十倍。"
              "两宗 Update 均读取仙宗职位名。")
    return dict(groups), checks
