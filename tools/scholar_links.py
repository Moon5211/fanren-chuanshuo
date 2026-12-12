"""儒圣墟静态关联。仅把配置数值与同库可核对的来源用于预算。"""
from collections import defaultdict
import re

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def _ids(value):
    return [int(x) for x in value.strip(";").split(";")]


def _require(valid, *where):
    if not valid:
        raise ValueError(("儒圣配置不符", *where))


def scholar_budget(cost, stock, books, stones):
    """按物品 ID 输入完整库存，books 为当前可买且未掌握的通鉴商品行。

    在同价且立即掌握、仅计算新增产出的假设下，优先缩短最慢补齐的缺口。
    """
    if not cost or not cost.keys() <= stock.keys():
        raise ValueError("需逐道填写库存，未知库存不能当零")
    if any(type(n) is not int or n < 0 for n in [stones, *cost.values(), *stock.values()]):
        raise ValueError("数量须为非负整数")
    gaps = {i: max(0, n - stock[i]) for i, n in cost.items()}
    options = {}
    for b in books:
        i = b["income_id"]
        if i not in gaps or i in options or {x["id"]: x["count"] for x in b["cost"]} != {1694: 100}:
            raise ValueError("仅接受每道一本、单价100上品灵石的可购通鉴")
        rate = b["per_century"]
        if type(rate) is not int or rate <= 0:
            raise ValueError("心得产出须为正整数")
        if gaps[i]:
            options[i] = ((gaps[i] + rate - 1) // rate, b["item_id"])
    order = sorted(options, key=lambda i: (-options[i][0], -gaps[i], i))
    chosen = order[:stones // 100]
    missing = [i for i, n in gaps.items() if n and i not in chosen]
    return dict(gaps=gaps, buy=[options[i][1] for i in chosen], spend=100 * len(chosen),
                uncovered=missing, centuries=None if missing else
                max((options[i][0] for i in chosen), default=0))


def build_scholar_links(db):
    sections = defaultdict(list)
    checks = []
    base = "tablerusheng"

    def rows(t, cols="*"):
        return [dict(r) for r in db.execute(f"SELECT {cols} FROM apk_{base}{t} ORDER BY 1")]

    def index(t):
        return {r["_ID"]: r for r in rows(t)}

    def add(key, t, raw, name, note, **more):
        sections["scholar_" + key].append(dict(
            name=name, source=APK, table=base+t, raw=raw, applicability=note, **more))

    def check(t, text):
        checks.append(dict(table=base+t, source=APK, finding=text))

    items = {r[0]: (r[1], r[2]) for r in db.execute(
        "SELECT _ID,_Name,_Desc FROM apk_tableitem WHERE _ID BETWEEN 17804 AND 17851 "
        "OR _ID IN (668,1694)")}

    def materials(value):
        return [dict(id=i, name=items[i][0], count=n) for i, n in pairs(value)]

    paths = index("baizilunxinde")
    insights = {k: 17803+k for k in paths}
    for k, d in paths.items():
        _require(d["_Direction2"]+"道" == d["_Direction1"]
                 and items[insights[k]][0] == d["_Direction1"]+"心得", "心得", k)
    check("baizilunxinde", "GetRuDaoName/SubName 对应长短道名，十个长名加心得均与物品名一致。")

    favor = defaultdict(list)
    for r in rows("baizifavor", "_ID,_Diff,_Direction,_Type,_Reward"):
        k = r["_Diff"]
        reward = pairs(r["_Reward"])
        _require([i for i, n in reward] == [insights[k], 17832], "好感", r["_ID"])
        favor[k].append(r["_ID"])
        add("favor", "baizifavor", r, paths[k]["_Direction1"]+"·"+r["_Direction"],
            "按单档列示，不推定自动补领、重复领取或送礼次数。",
            threshold=r["_Type"], rewards=materials(r["_Reward"]))
    check("baizifavor", "InitDatas 读取 _Diff、_Type，结识面板展示档名与奖励。按道别匹配心得和儒道法则。")

    hobbies = dict(db.execute("SELECT _ID,_Hobby FROM apk_tablerushengbaiziaihao"))
    fonts = index("mingzhifont")
    mapping = {}
    used = []
    for r in rows("baizi"):
        k = r["_Type"]
        font = fonts[r["_Character"]]
        used.append(font["_ID"])
        _require(r["_Direction"] == paths[k]["_Direction2"]+"之道" and len(favor[k]) == 3,
                 "百子方向", r["_ID"])
        gifts = []
        for h, i in zip(_ids(r["_Hobby1"]), _ids(r["_Hobby"]), strict=True):
            _require(mapping.setdefault(h, i) == i, "喜好", h)
            gifts.append(dict(hobby_id=h, hobby=hobbies[h], item_id=i, name=items[i][0]))
        _require(len(set(g["item_id"] for g in gifts)) == 4, "赠礼", r["_ID"])
        add("sages", "baizi", r, r["_Name"]+"·"+r["_Direction"],
            "喜好与礼物按位置配对。明志字消耗币种、单次好感增量未知。",
            gifts=gifts, favor_ids=favor[k], font=font, path=paths[k],
            linked_tables=[base+x for x in ("baiziaihao", "baizifavor", "mingzhifont",
                                            "baizilunxinde")] + ["tableitem"])
    _require(mapping.keys() == hobbies.keys() and sorted(used) == sorted(fonts), "喜好与字覆盖")
    check("baizi", "结识面板同时读取 _Character、_Type、_Hobby1、_Hobby。每人四种不同礼物，道名对应好感分组。")
    check("baiziaihao", "按 _Hobby1 顺序连接喜好文本，全部22种喜好各自始终对应同一礼物。")
    check("mingzhifont", "_Character 与字 ID 一一对应。结识面板读取字、攻防生命和 _Consume，未推定支付物。")
    rule, = rows("baizilundaoreward", "_ID,_Favor,_Experience,_Max1,_Max2,_Appreciation")
    add("dialogue", "baizilundaoreward", rule, "百子论道与品鉴",
        "结识面板读取两个 Max 和 Appreciation。未证实上限的周期、对应量或随机分布。",
        favor_raw=_ids(rule["_Favor"]), experience_raw=_ids(rule["_Experience"]))
    check("baizilundaoreward", "结识面板读取 _Max1、_Max2、_Appreciation。_Favor、_Experience 只拆分原数对，未用于收益估计。")

    halls, houses = index("shuge"), index("shushe")
    places = defaultdict(list)
    for p in rows("shushepos"):
        places[p["_ShuID"]].append(p)
    schools = index("daojuan")
    npc = dict(db.execute("SELECT _npcid,_name FROM apk_tablenpc WHERE _npcid IN "
                          "(SELECT _NcpID FROM apk_tablerushenglundaotainpc)"))
    teachers = index("lundaotainpc")
    for k, s in schools.items():
        name = s["_Name1"]
        teacher = teachers[s["_Npc"]]
        _require(halls[k]["_Name"] == name+"书阁" and houses[k]["_Name"] == name+"书舍"
                 and npc[teacher["_NcpID"]] == name+"执勤教习" and len(places[k]) == 8,
                 "书院", k)
        cost = dict(pairs(s["_Consume"]))
        _require(set(cost) == set(insights.values()) and len(set(cost.values())) == 1,
                 "道卷", k)
        add("academies", "daojuan", s, name+"·道卷",
            "单行需求，十道心得不能合并抵扣。教习按同名匹配，不推断战力。",
            cost=materials(s["_Consume"]), hall=halls[k], house=houses[k], positions=places[k],
            teacher=teacher, teacher_name=npc[teacher["_NcpID"]],
            linked_tables=[base+x for x in ("shuge", "shushe", "shushepos", "lundaotainpc")]
                          + ["tablenpc", "tableitem"])
    check("daojuan", "SetTable 读取 _Consume、_Npc。逐院对应同名执勤教习及十种等量心得。")
    check("shuge", "书阁名称与道卷书院同号同名，分卷 _SyuanID=22 无对应书阁。")
    check("shushe", "书舍名称与道卷书院逐院对应，保留 _Level 原值。")
    check("shushepos", "_ShuID 关联书舍，每院八个位置，含后排。")
    _require(all(t["_NcpID"] in npc for t in teachers.values()), "论道台NPC")
    check("lundaotainpc", "BossPanel 读取 _NcpID，逐条匹配 tablenpc._npcid。仅按道卷 _Npc 关联同名教习。")
    for r in rows("lundaoreward"):
        rewards = dict(pairs(r["_Reward"]))
        _require(set(rewards) == set(insights.values()) and len(set(rewards.values())) == 1,
                 "论道积分", r["_ID"])
        add("debate", "lundaoreward", r, f"论道台·{r['_Score']}分",
            "按单档展示。_School 同号书院仅作对照，未确认解锁条件或累领规则。",
            school_candidate=schools[r["_School"]]["_Name1"], rewards=materials(r["_Reward"]))
    check("lundaoreward", "奖励面板读取 _School、_Score、_Reward，每档包含十种等量心得，同一学校可有多档。")

    books = index("book")
    seen = []
    titles = {}
    for r in rows("bookrepair"):
        parts = []
        for j, label in zip(_ids(r["_Include"]), "上中下", strict=True):
            b = books[j]
            seen.append(j)
            hall_id = b["_SyuanID"]
            hall = halls.get(hall_id)
            _require(b["_Include"] == r["_ID"] and b["_Type"] == r["_Type"]
                     and b["_Icon"] == r["_Icon"]
                     and b["_Name1"] == r["_Name"][:-1]+label+"卷》"
                     and (hall["_Level"] == b["_Level"] if hall else
                          (hall_id, b["_Level"], r["_Grade"]) == (22, 8, 10)), "分卷", j)
            parts.append(dict(raw=b, volume=label, hall=hall["_Name"] if hall else None))
        titles[r["_Name"][1:-1]] = r
        add("books", "bookrepair", r, r["_Name"],
            "按卷名与双向编号核对。_Effect 单位及额外修复成本未知。书阁22未配置。",
            parts=parts, linked_tables=[base+"book", base+"shuge"])
    _require(sorted(seen) == sorted(books), "分卷唯一覆盖")
    check("book", "每卷 _Include 回指书目，按卷名识别上中下，不能按 _Type1 判断卷序。"
          "普通卷与书阁等级一致，通鉴分卷等级8、书阁号22。")
    check("bookrepair", "_Include 恰含三卷，书名、图标、类型与反向编号均吻合。通鉴品级10与卷等级不同。")

    gear = {r["_ItemID"]: r for r in rows("benyuanfabao")}
    for r in rows("baoku"):
        (i, count), = pairs(r["_ItemID"])
        name, desc = items[i]
        _require(count == 1, "宝库", i)
        detail = {}
        if i in gear:
            stats = gear[i]
            _require(stats["_Name"] == name, "法宝", i)
            for field, unit in (("_Attack1", "攻击"), ("_Defence1", "防御"),
                                ("_Body1", "生命"), ("_Xiuw1", "修炼效率")):
                if stats[field]:
                    _require(f"{stats[field]}点{unit}" in desc, "初始属性", i, field)
            detail.update(equipment=stats, linked_table=base+"benyuanfabao")
        elif i == 17841:
            m = re.search(r"增加(\d+)%的游历度，同时增加(\d+)%的游历收益", desc)
            _require(m, "笔录")
            detail.update(travel_pct=int(m[1]), travel_reward_pct=int(m[2]))
        else:
            title = titles[name]
            income = insights[title["_Type"]]
            m = re.search(r"增加本尊(\d+)点攻击与防御、增加(\d+)点生命，且每百年额外获得(\d+)点(.+?)。", desc)
            _require(m and m[4] == items[income][0], "通鉴", i)
            detail["guide_comparison"] = dict(
                guide_id="770355251092917948", image=1, audit="tablerushengbaoku",
                finding="2026年氪金优先表的天道资源说法与物品说明不同，本表按各道心得计算。")
            detail.update(book_id=title["_ID"], linked_table=base+"bookrepair",
                          attack=int(m[1]), defence=int(m[1]), hp=int(m[2]),
                          income_id=income, income_name=m[4], per_century=int(m[3]))
        add("shop", "baoku", r, name, "按单笔兑换。通鉴收益以掌握为前提，同名书目不证明修复流程。"
            "_Times 为原值，刷新规则未知。", item_id=i, item_table="tableitem",
            cost=materials(r["_ItemNum"]), **detail)
    check("benyuanfabao", "四件法宝按 _ItemID 接宝库与物品名，初始非零攻击、防御、生命、修炼效率均吻合物品说明。")
    # 宝库已在既有审核中，避免重报。示例仅用于评估十道资源获取速度。
    tomes = [b for b in sections["scholar_shop"] if "income_id" in b]
    for academy in sections["scholar_academies"]:
        cost = {x["id"]: x["count"] for x in academy["cost"]}
        academy["example"] = scholar_budget(cost, dict.fromkeys(cost, 0), tomes, 1000)
        academy["example_note"] = ("假设库存为零，十本通鉴均可购且立即掌握，预算1000上品灵石。"
                                   "按各自百年新增量并行计算完整周期，不含其他来源。")

    upgrades = defaultdict(list)
    luck = defaultdict(list)
    for r in rows("benyuanfabaoupgrade"):
        upgrades[r["_Grade"]].append(r)
    for r in rows("benyuanqiyun"):
        luck[r["_Grade"]].append(r)
    for r in rows("benyuan"):
        k = r["_Grade"]
        _require([x["_Level"] for x in upgrades[k]] == list(range(1, 11))
                 and [x["_Grade2"] for x in luck[k]] == list(range(int(k != 0), 28)),
                 "本源分档", k)
        add("origin", "benyuan", r, "儒道本源·"+r["_Name"],
            "按同品级对照，_Need 保留原值，未确定升级成本或同步要求。",
            equipment_steps=[(x["_ID"], x["_Level"]) for x in upgrades[k]],
            luck_steps=[(x["_ID"], x["_Grade2"]) for x in luck[k]],
            linked_tables=[base+"benyuanfabaoupgrade", base+"benyuanqiyun"])
    check("benyuan", "本源升级判断读取 _Need，按 _Grade 对照法宝与气运分档，未认定 _Need 为消耗量。")
    check("benyuanfabaoupgrade", "CanUpgrade 同读品级和等级，各品级各有1至10级，按两列定位。")
    check("benyuanqiyun", "升级提示同读 _Grade 和 _Grade2。零品从0开始，其余从1开始，均至27。")
    options = defaultdict(list)
    for a in rows("lundaotaianswer"):
        options[a["_Title"]].append(a)
    questions = index("lundaotaiquestion")
    _require(set(options) <= questions.keys(), "论道题号")
    for k, question in questions.items():
        answers = options.get(k, [])
        _require(len(answers) == len({a["_Text"] for a in answers})
                 == (4 if question["_Type"] == 1 else 0), "选项", k)
        add("questions", "lundaotaiquestion", {"_ID": k, "_Type": question["_Type"]},
            f"论道台第{k}题·"+question["_Text1"][:12],
            "按 _Title 关联选项，顺序不代表正误。无匹配的题目不补答案。",
            answer_ids=[a["_ID"] for a in answers], correct_id=None,
            linked_table=base+"lundaotaianswer")
    check("lundaotaiquestion", "题面按 _ID 对照选项 _Title，只有 _Type=1 有匹配，另两类无对应选项。")
    check("lundaotaianswer", "每个关联题号四个不同文本，客户端读取 _Text，未发现答案标志。")

    spells = defaultdict(list)
    for skill in rows("zhenyanjineng"):
        spells[skill["_Type"]].append(skill)
    sayings = defaultdict(list)
    for z in rows("zhenyan"):
        bounds = {f: [z["_Min"+f], z["_Max"+f]] for f in ("Attack", "Defence", "Body")
                  if z["_Min"+f] or z["_Max"+f]}
        _require(len(bounds) == 1 and all(0 < a <= b for a, b in bounds.values()), "真言", z["_ID"])
        sayings[z["_Type"]].append(dict(id=z["_ID"], bounds=bounds))
    _require(sayings.keys() == spells.keys(), "真言类型")
    for k, group in sayings.items():
        skills = spells[k]
        _require(sorted(s["_Grade"] for s in skills) == list(range(1, 11))
                 and len({s["_Text"] for s in skills}) == 1, "真言技能", k)
        add("sayings", "zhenyan", {"_Type": k}, f"儒家真言·类型{k}",
            "按类型对照技能，不将占位符当概率或倍率，不推定与百子同号同道。",
            attributes=group, skill_table=base+"zhenyanjineng",
            skill_ids=[dict(id=s["_ID"], grade=s["_Grade"]) for s in skills])
    check("zhenyan", "真言更换列表读取攻防生命上下界，每条仅一个非零属性区间。")
    check("zhenyanjineng", "GetByTypeAndGrade 以类型和品级定位，每类1至10品共用同一文本模板。")

    quotes = defaultdict(list)
    for r in rows("zhiyan"):
        quotes[r["_Type"]].append(r)
    for k, group in quotes.items():
        label = paths[k]["_Direction1"]+"之言" if k in paths else "儒圣之言"
        _require(all(r["_Text"] == label for r in group), "明志壁", k)
        add("inscriptions", "zhiyan", {"_Type": k}, label,
            "按标题归类，儒圣之言未绑定心得物品。",
            text_ids=[r["_ID"] for r in group], insight_id=insights.get(k))
    check("zhiyan", "明志壁按 _Type、_Text 分组，前十类与心得道名吻合，另有儒圣之言。")
    return dict(sections), checks
