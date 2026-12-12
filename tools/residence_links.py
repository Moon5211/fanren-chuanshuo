"""紫府、小世界、灵泉与石母阵。成本分资源码累计，攻略解释与 APK 数值独立保留。"""
from collections import Counter, defaultdict
from itertools import groupby

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


LEVEL = "tablepurplemainsionlevel"
SPACE = "tablepurplemainsionspacelevel"
FORTUNE = "tablepurplemainsionfortunepower"
FIELD = "tablepurplespriteearthlevel"
ELEMENT = "tablepurplemainsionfiveelement"
ORIGIN = "tablepurplemansionsourcerule"
CURRENCY = {1: "紫府灵气", 2: "造化之力"}


def _sequence(db, table, first=1):
    rows = list(db.execute(f"SELECT * FROM apk_{table} ORDER BY _ID"))
    if not rows or any(r["_ID"] != i for i, r in enumerate(rows, first)):
        raise ValueError(("等级序列异常", table))
    return rows


def _sources(db):
    # 只保留公开攻略定位与简短结论，原文仍在资料库中。
    sources = []
    for guide, refs, note in (
        ("667266799984707953", {4: "2.6.1", 6: "五行法则", 7: "本源法则", 8: "造化之力", 16: "金仙1阶",
                                53: "116,640", 95: "372600", 97: "644511"},
         "攻略以 2.6.1 为口径。一阶升二阶消耗 116640 灵气。攻略给出极升六品 372600、生升至 6% 共 644511。"
         "历史 APK 的极首行是 349920，生前五行合计 644506。实际扣费档位未核实，两套数值分列。"),
        ("692953341533095065", {6: "1000点用于紫府升阶至一阶小世界", 92: "163级"},
         "攻略将晋升一阶小世界的 1000 造化之力和凝聚灵胎的 100 分列。灵启、塑元、天道起点为 1、82、163。"),
        ("676820039281675282", {13: "105点造化之力"},
         "攻略的九阶紫府与一阶小世界造化之力产出分别为 100、105。单次耗量与周期仍以实际界面为准。"),
        ("630892592623520194", {1: "九天十地"},
         "历史调整公告要求紫府晋升一阶小世界且满足进入九天十地的条件，才可凝聚小世界之灵。"),
    ):
        row = db.execute("SELECT title,author,url,edited FROM guides WHERE id=?", (guide,)).fetchone()
        for index, match in refs.items():
            para = db.execute("SELECT text FROM paragraphs WHERE guide_id=? AND paragraph_index=?",
                              (guide, index)).fetchone()
            if not row or not para or match not in para[0]:
                raise ValueError(("紫府攻略定位变化", guide, index))
        sources.append(dict(name=row["title"], source="攻略或历史公告", guide_id=guide, link=row["url"],
                            author=row["author"], edited=row["edited"], paragraphs=list(refs), finding=note))
    return sources


def _entry_items(db, names):
    """物品说明与历史攻略的条件单独列出，不将背包物品等级当修炼门槛。"""
    entries = []
    for key, name, stage, text, guide, para, note in (
        (12909, "紫府开天秘术", 1, "金仙期方可修炼", "667266799984707953", 16, "攻略标注金仙1阶开启紫府。"),
        (12910, "须弥之种", 1, "金仙期方可使用", "667266799984707953", 16, "攻略标注金仙1阶开启紫府。"),
        (16482, "太乙凝道诀", 10, "紫府晋升为一阶小世界", "630892592623520194", 1,
         "凝聚小世界之灵另核对九天十地进入条件。"),
    ):
        item = db.execute("SELECT _Name,_Desc FROM apk_tableitem WHERE _ID=?", (key,)).fetchone()
        if not item or item["_Name"] != name or text not in item["_Desc"]:
            raise ValueError(("紫府物品说明变化", key))
        entries.append(dict(name=name, item_id=key, source=APK, table="tableitem", stage=names[stage],
                            condition=text, guide_id=guide, paragraph=para, guide_note=note))
    return entries


def _levels(db, check):
    levels = _sequence(db, LEVEL)
    names = {r["_ID"]: r["_Name"] for r in levels}
    spaces = defaultdict(list)
    for r in _sequence(db, SPACE):
        if r["_Number"] != r["_ID"] + 4 or r["_Level"] not in names:
            raise ValueError(("空间规模关联异常", r["_ID"]))
        spaces[r["_Level"]].append(r)
    fortune = {r["_ID"]: r["_Zaohua"] for r in _sequence(db, FORTUNE, 9)}
    if set(spaces) != set(names) or set(fortune) != {i for i in names if i >= 9}:
        raise ValueError("紫府空间或造化之力阶段缺失")
    results = []
    for r in levels:
        key = r["_ID"]
        block = spaces[key]
        low, high = block[0]["_Number"], block[-1]["_Number"]
        (code, amount), = pairs(r["_Cost"])
        if high - low + 1 != len(block) or amount <= 0 or code != (2 if key in fortune else 1):
            raise ValueError(("紫府费用或空间序列异常", key))
        results.append(dict(
            name=names[key], id=key, source=APK, table=LEVEL, next_name=names.get(key + 1),
            need_raw=r["_Need"], space_id_range=[block[0]["_ID"], block[-1]["_ID"]],
            space_number_range=[low, high], need_matches_space_max=r["_Need"] == high,
            cost_raw=r["_Cost"], resource_code=code, resource_by_guide=CURRENCY[code], amount=amount,
            fortune_raw=fortune.get(key),
            scope="本阶行费用按攻略对照解释为升至下一阶。末行无下一阶可核。空间规模与升阶需求分列。"))
    mismatches = sum(not r["need_matches_space_max"] for r in results)
    check(LEVEL, "UIPurpleCaveUpgrade 读取 _Cost 和 _Need。类型 1、2 按攻略 667266799984707953 第 53 段和"
          " 692953341533095065 第 6 段分别对照紫府灵气和造化之力，不连物品 ID。")
    check(SPACE, f"UIPurpleCaveSpaceUpgrade 同读 _Level、_Number 与阶段名。143 条按阶段分组，"
          f"{mismatches} 阶的 _Number 末值与升阶 _Need 不同，未用其中一项替代另一项。")
    check(FORTUNE, "造化界面读取 _Zaohua，按阶段 ID 覆盖九阶紫府至九阶小世界。100、105 与攻略对应，未推断刷新周期。")
    return results, names


def _laws(db, names, check):
    fields = []
    for r in _sequence(db, FIELD):
        key, rate = r["_ID"], r["_Lingqi"]
        fields.append(dict(name=f"紫府灵地第{key}档", id=key, source=APK, table=FIELD, lingqi_raw=rate,
                           gain_from_previous=rate - fields[-1]["lingqi_raw"] if fields else None))
    check(FIELD, "灵地升级界面读取 _Lingqi，按档位计算相邻差。数值未换算成秒产或全天产出。")
    laws = []
    for index, title in ((1, "极"), (2, "生")):
        table = ELEMENT + str(index)
        running = 0
        for r in _sequence(db, table):
            key, need, amount = r["_ID"], r["_Need"], int(r["_Cost"])
            if need not in names or amount <= 0:
                raise ValueError(("五行法则费用或阶段异常", table, key))
            running += amount
            row = dict(name=f"五行法则·{title}第{key}档", source=APK, table=table, id=key, need_id=need,
                       need_stage=names[need], cost=amount, cost_sum_through_id=running,
                       scope="按同表配置 ID 累加。费用单位及实际扣费档位未由客户端引用证实。")
            if index == 1:
                cap = r["_Max"]
                if not 1 <= cap <= len(fields):
                    raise ValueError(("五行法则上限超出灵地等级", cap))
                row.update(field_cap=cap, at_cap_lingqi_raw=fields[cap - 1]["lingqi_raw"])
            laws.append(row)
        check(table, f"五行法则·{title}按 _Need 关联紫府阶段。界面同读阶段名与需求，_Cost 按整数保留。"
              + ("_Max 对照 5 至 22 品灵地。" if index == 1 else "无每档增幅字段，不由 ID 直接推算加成。"))

    origins, totals = [], Counter()
    for r in _sequence(db, ORIGIN):
        key, need = r["_ID"], r["_NeedLevel"]
        code, amount = map(int, r["_Cost"].split(";"))
        if need not in names or code != (1 if need < 9 else 2) or amount <= 0:
            raise ValueError(("本源法则需求异常", key))
        totals[code] += amount
        values = {name: [r[base], r[level]] for name, base, level in (
            ("攻击", "_AttBase", "_AttLevel"), ("防御", "_DefBasr", "_DefLevel"),
            ("生命", "_LifeBase", "_LifeLevel"), ("暴击", "_CriBase", "_CriLevel"),
            ("修炼", "_ExpBase", "_ExpLevel"))}
        origins.append(dict(name=f"本源法则第{key}档", id=key, source=APK, table=ORIGIN, need_id=need,
                            need_stage=names[need], cost_raw=r["_Cost"], resource_code=code, amount=amount,
                            sums_by_code={str(k): v for k, v in totals.items()}, base_and_level_raw=values,
                            scope="同表从第 1 档按码累计。未见 _Cost 直接读取，实际扣款待核。属性依次为基础字段、等级字段，未换算面板。"))
    check(ORIGIN, "按 _NeedLevel 关联阶段名。_Cost 使用分号分隔类型和数量，第 21 档起代码 2。"
          "GetSourceAdd 读取五组基础与等级参数，包括原字段 _DefBasr，未推断叠加公式。")
    return fields, laws, origins


def _springs_and_formation(db, check):
    springs, seen = [], set()
    for r in _sequence(db, "tablelingquan"):
        key = (r["_Number"], r["_Type"])
        values = pairs(r["_Property"])
        if key in seen or [k for k, v in values] != [2, 3, 4] or min(v for k, v in values) <= 0:
            raise ValueError(("灵泉奖励异常", key))
        seen.add(key)
        springs.append(dict(name=f"灵泉奖励（编号{key[0]}，类型{key[1]}）", id=r["_ID"], source=APK,
                            table="tablelingquan", number=key[0], type=key[1],
                            property_by_code={str(k): v for k, v in values},
                            scope="保留奖励属性码，不按物品号解释。位置、结算周期及属性名称待核。"))
    check("tablelingquan", "两处 GetLingQuanReward 同读 _Number、_Type 和 _Property。三种编号、四种类型共十二组奖励。")

    formation, = db.execute("SELECT * FROM apk_tablesetformation WHERE _Name='石母阵'")
    if "土灵根道童" not in formation["_Word"] or "玄铁" not in formation["_Word"]:
        raise ValueError("石母阵效果说明变化")
    setup = {}
    for item, qty in pairs(formation["_Cost"]):
        name, = db.execute("SELECT _Name FROM apk_tableitem WHERE _ID=?", (item,)).fetchone()
        if qty <= 0 or name in setup:
            raise ValueError(("石母阵布阵材料异常", item))
        setup[name] = qty
    milestones = []
    rows = _sequence(db, "tableshimuformation")
    for n, group in groupby(rows, key=lambda r: r["_Yaotong"]):
        levels = [r["_ID"] for r in group]
        if n != len(milestones) + 1:
            raise ValueError(("石母阵道童档位异常", n))
        milestones.append(dict(first=levels[0], last=levels[-1], attendants=n))
    check("tableshimuformation", "UIFormationInfo.InitPanel 同读 _Yaotong 和布阵表 _Level。"
          "按石母阵说明对应土灵根道童数量。布阵材料只列一次，未推断各级消耗或玄铁产量。")
    return springs, [dict(name="石母阵", source=APK, table="tableshimuformation", milestones=milestones,
                          setup_table="tablesetformation", setup_id=formation["_ID"], setup_cost=setup,
                          setup_level_raw=formation["_Level"], output="玄铁", attendant_type="土灵根道童")]


def _spirit(db, check):
    levels = _sequence(db, "tablesmallworldspiritlevelup")
    teas = {r["_Grade2"]: r for r in _sequence(db, "tableskywaytea")}
    phases, starts = [], set()
    for phase, group in groupby(levels, key=lambda r: r["_Name1"]):
        bands = []
        for name, segment in groupby(group, key=lambda r: r["_Name2"]):
            rows = list(segment)
            first, last = rows[0]["_Grade1"], rows[-1]["_Grade1"]
            if any(r["_Grade1"] + 1 != r["_ID"] or r["_Grade2"] != i
                   for i, r in enumerate(rows, int(first != 0))):
                raise ValueError(("小世界之灵等级不连续", phase, name))
            bands.append(dict(name=name, first=first, last=last))
        phase_start = bands[0]["first"]
        info = dict(name="小世界之灵·" + phase, source=APK, table="tablesmallworldspiritlevelup",
                    first=phase_start, last=bands[-1]["last"], bands=bands)
        if phase_start:
            starts.add(phase_start)
            tea = teas[phase_start]
            info["tea"] = dict(table="tableskywaytea", id=tea["_ID"], name=tea["_Grade1"],
                               level=tea["_Grade2"], time_raw=tea["_Time"])
        phases.append(info)
    if starts != set(teas):
        raise ValueError("茶壶阶段与小世界之灵阶段不匹配")
    check("tablesmallworldspiritlevelup", "小世界之灵用 _Grade1 查等级。_ID 比等级大 1，0 为未凝聚，"
          "各小阶段 _Grade2 重新计数。灵启、塑元、天道起点与攻略 692953341533095065 第 92 段相符。")
    check("tableskywaytea", "茶壶界面读取 _Grade2，其值与小世界之灵三个阶段起点 1、82、163 相符。"
          "_Time 只列原值，未据此推定自动解锁或泡茶条件。")
    runes = []
    for r in _sequence(db, "tableskywayfuwen"):
        item = db.execute("SELECT * FROM apk_tableitem WHERE _ID=?", (r["_PropID"],)).fetchone()
        stat, = [(label, item[col]) for label, col in (("攻击", "_MaxAttack"), ("防御", "_MaxDefence"),
                                                       ("生命", "_Body")) if item[col]]
        if r["_Name"] != item["_Name"] or f"永久增加{stat[1]}点{stat[0]}" not in item["_Desc"]:
            raise ValueError(("天道符纹属性异常", r["_ID"]))
        runes.append(dict(name=r["_Name"], source=APK, table="tableskywayfuwen", id=r["_ID"],
                          item_id=r["_PropID"], recipient="小世界之灵", per_item={stat[0]: stat[1]}))
    check("tableskywayfuwen", "小世界之灵界面按 _PropID 读取攻击、防御、生命，三种符纹逐一核对物品名与说明。")
    return phases, runes


def build_residence_links(db):
    checks = []

    def check(table, finding):
        checks.append(dict(table=table, source=APK, finding=finding))

    levels, names = _levels(db, check)
    fields, laws, origins = _laws(db, names, check)
    springs, formation = _springs_and_formation(db, check)
    spirit, runes = _spirit(db, check)
    return dict(residence_levels=levels, residence_entry=_entry_items(db, names),
                residence_elements=laws, residence_origin=origins,
                residence_fields=fields, residence_springs=springs, residence_formation=formation,
                residence_spirit=spirit, residence_runes=runes, residence_sources=_sources(db)), checks


def residence_budget(sections, current, target):
    """按当前行计入、目标行不计的假设计算紫府升阶材料。"""
    rows = {r["id"]: r for r in sections["residence_levels"]}
    if type(current) is not int or type(target) is not int or current not in rows or target not in rows or target < current:
        raise ValueError("必须指定已知紫府阶段，目标不能低于当前阶段")
    cost = Counter()
    for key in range(current, target):
        row = rows[key]
        cost[row["resource_by_guide"]] += row["amount"]
    return dict(source=APK, start=rows[current]["name"], target=rows[target]["name"], cost=dict(cost),
                scope="按攻略对照假设本阶行指升至下阶。只合计升阶费用，未计开地、法则、造化转换或凝聚灵胎。")
