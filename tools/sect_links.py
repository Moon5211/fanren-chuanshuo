"""三宗事务、悬赏与升职预算。只使用静态配置，次数不折算成天数。"""
if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def sect_budget(balance, reserve, income, price, remaining, *, settled_bonus=0):
    """balance 尚未含另列的已结算悬赏。remaining 是玩家确认的可兑次数。"""
    values = balance, reserve, income, price, remaining, settled_bonus
    if any(type(x) is not int or x < 0 for x in values) or not income or not price:
        raise ValueError("贡献、次数须为非负整数，事务收入与单价须为正")
    free = balance + settled_bonus - reserve

    def cycles(target):
        return (max(0, target - free) + income - 1) // income

    return dict(promotion_gap=max(0, -free), settlements_to_reserve=cycles(0),
                exchanges_now=min(remaining, max(0, free) // price),
                settlements_with_one=cycles(price) if remaining else None)


def build_sect_links(db):
    sections = {f"sect_{k}": [] for k in ("tasks", "orders", "practice", "promotion_plans")}
    checks = []
    query = db.execute
    items = dict(query("SELECT _ID,_Name FROM apk_tableitem"))
    levels = dict(query("SELECT _level,_name FROM apk_tablelevel"))
    dan = dict(query("SELECT _quality,_name FROM apk_tablepharmacist"))
    qi = dict(query("SELECT _quality,_name FROM apk_tablemixer"))
    npc = dict(query("SELECT _npcid,_name FROM apk_tablenpc WHERE _npcid IN (351,352)"))
    help_text = query("SELECT _answer FROM apk_tablehelpcontent WHERE _id=20").fetchone()[0]
    if "每百年" not in help_text or items[219] != "宗门贡献":
        raise ValueError("悬赏帮助或贡献物品变更")

    for school_type, prefix, sect, token in ((1, "gang", "凡宗", 114), (2, "fairygang", "仙宗", 738),
                                            (3, "godgang", "神宗", 13997)):
        def rows(kind):
            return query(f"SELECT * FROM apk_table{prefix}{kind} ORDER BY 1")

        def record(kind, raw, name, **fields):
            return dict(name=f"{sect}·{name}", sect=sect, source=APK,
                        table=f"table{prefix}{kind}", raw=dict(raw), **fields)

        def check(kind, finding):
            checks.append(dict(table=f"table{prefix}{kind}", source=APK, finding=finding))

        duties = {r["_Level"]: r for r in rows("duty")}
        tasks = list(rows("task"))
        schools = [(i, name, set(map(int, ids.split(",")))) for i, name, ids in query(
            "SELECT _id,_name,_tasks FROM apk_tablegang WHERE _type=? ORDER BY _id", (school_type,))]
        if not schools:
            raise ValueError((sect, "缺少门派列表"))
        shared = set.intersection(*(ids for _, _, ids in schools))
        for r in tasks:
            rank = r["_NeedLevel"]
            if any(r[k] for k in ("_Stone", "_RootType", "_RootLevel")) or r["_Contribute"] <= 0:
                raise ValueError((sect, "事务条件或收益变更", r["_TaskID"]))
            sections["sect_tasks"].append(record(
                "task", r, r["_Title"], duty=duties[rank]["_Name"],
                school_table="tablegang", school_type=school_type,
                listed_schools=[dict(id=i, name=name) for i, name, ids in schools if r["_TaskID"] in ids],
                applicability="同宗事务候选，仅列 tablegang._tasks 含该编号的门派。实际接取仍须核对职位及技能。",
                alchemist=dan[r["_LianDanLevel"]] if r["_LianDanLevel"] else None,
                smith=qi[r["_LianQiLevel"]] if r["_LianQiLevel"] else None,
                contribution=r["_Contribute"], interval=None))
        check("task", "TaskItem.GetConReward 读取 _Contribute（贡献），周期未知。_NeedLevel 接同宗 duty，"
              "GetPharmacist/GetMixer 的非零条件按 pharmacist/mixer._quality 查名。"
              "按 tablegang._type、_tasks 取交集，未证实客户端实际接取规则。")

        for r in rows("order"):
            kind, cond = r["_TaskType"], r["_Condition"]
            need = pairs(r["_Need"])
            if (kind not in (1, 2, 3) or len(need) != int(kind == 1)
                    or bool(r["_NPC"]) != (kind == 3) or r["_Time"] != (60 if kind == 2 else 0)
                    or (kind == 1 and (items[need[0][0]] != r["_Title"] or need[0][1] <= 0))
                    or (kind != 1 and (cond not in duties or r["_Contribute"] != 25 * (cond + 1)))):
                raise ValueError((sect, "悬赏配置变更", r["_TaskID"]))
            duty_name = duties[cond]["_Name"] if cond else None
            conflict = None
            if duty_name == "宗门供奉" and "长老" in r["_Desc"] and "供奉" not in r["_Desc"]:
                conflict = "_Condition=6 对应宗门供奉，_Desc 只提长老。实际接取职位未核实。"
            sections["sect_orders"].append(record(
                "order", r, "悬赏·" + r["_Title"], contribution=r["_Contribute"],
                category={1: "交物", 2: "计时", 3: "关联对手"}[kind],
                condition_duty=duty_name, duty_conflict=conflict,
                material=dict(id=need[0][0], name=items[need[0][0]], count=need[0][1]) if need else None,
                opponent=npc[int(r["_NPC"])] if r["_NPC"] else None,
                time_unit=None, release="每百年发布（tablehelpcontent #20）",
                extra_orders=None, completion_limit=None))
        check("order", "SpecialTask 构造读取 _Type，展示读取 _TaskType、_Condition 与贡献。"
              "1 的 _Need 逐行对上物品名称和数量，2 的 _Time=60（单位未知），3 按 _NPC 接 tablenpc。"
              "非交物贡献均为25×(_Condition+1)，条件对应同宗职位，未判定比较方式。"
              "职位码与文案不一致时并列保留。每百年发布不等于完成次数，额外悬赏另计。")

        for r in rows("practice"):
            rank = r["_Level"]
            sections["sect_practice"].append(record(
                "practice", r, r["_ZhenName"], duty_candidate=duties[rank]["_Name"],
                effect_raw=r["_Effect"], effect_unit=None,
                applicability="按同宗同级列出候选职位，未证实开启条件或倍率"))
        check("practice", "练功房 InitAttribute 同读阵名、_Effect 与职位名，刷新读取 _Effect。"
              "按 _Level 对照同宗职位，仅作候选，保留效果原值。")

        market, = (r for r in rows("treasure") if r["_ItemID"] == token)
        (currency, price), = pairs(market["_Need"])
        if currency != 219 or market["_ItemNum"] != 1:
            raise ValueError((sect, "令牌兑换条件变更"))
        for rank, duty in duties.items():
            # 保守选取本职任务，避免假定可跨职接取或具备丹器资格。
            available = [t for t in tasks if t["_NeedLevel"] == rank
                         and not t["_LianDanLevel"] and not t["_LianQiLevel"]]
            for target in duties.values():
                cost = target["_Need2"]
                if cost <= 0 or str(rank) not in target["_Need3"].split(";"):
                    continue
                best = max(t["_Contribute"] for t in available)
                # 通用预算只用所有门派都列出的同收益事务，个别门派的其他选择见 sect_tasks。
                common = [dict(id=t["_TaskID"], name=t["_Title"]) for t in available
                          if t["_TaskID"] in shared and t["_Contribute"] == best]
                if not common:
                    raise ValueError((sect, rank, "无共同最高收益事务，须按门派分别预算"))
                sections["sect_promotion_plans"].append(record(
                    "duty", target, f"{duty['_Name']}升{target['_Name']}与{items[token]}",
                    current_rank=rank, required_realm=levels[target["_Need1"]], reserve=cost,
                    task_table=f"table{prefix}task", contribution=best,
                    tasks=common, school_table="tablegang", school_type=school_type,
                    salary_before=_salary(duty, items), salary_after=_salary(target, items),
                    exchange_table=f"table{prefix}treasure", exchange_raw=dict(market),
                    token=items[token], price=price, reserve_with_one=cost + price,
                    example=sect_budget(0, cost, best, price, 1),
                    applicability="从零贡献起，仅列同宗各门派 _tasks 共有且无需丹器条件的最高收益本职事务。"
                    "仅比较能匹配同宗事务表的编号，每次按配置结算。"
                    "先留晋升贡献，另有一笔可兑额度时再换令牌。须满足境界和前置职位。"
                    "悬赏及额外次数未计入，俸禄按单次，兑换刷新周期未知。"))
    return sections, checks


def _salary(duty, items):
    return [dict(id=i, name=items[i], count=n) for i, n in pairs(duty["_Reward"])]
