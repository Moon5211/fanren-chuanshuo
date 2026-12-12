"""Compare acquisition, upgrades and earmarked purchases without pooling incompatible rewards."""
from itertools import product


NAMES = ("紫晶瓶", "净心莲台")
UNITS = ("每次修为点", "每次缩短游戏年")


def build_treasure_steps(maps, sections, figure, pill_xp):
    """Fig. 11: benefits at the current star, costs and realm for going OUT of that star."""
    levels = {r["name"]:r["level_id"] for r in sections["ascend_breakthroughs"]}
    rows = []
    for name,unit,field in zip(NAMES, UNITS, ("cultivation","years_saved")):
        shop, = (r for r in maps["xuantian_treasures"] if r["name"]==name)
        source = []
        for r in maps["xuantian_growth"]:
            if r["name"]!=name:
                continue
            source.append(r)
            if levels[r["realm"]]==141:
                break
        old = figure["common_levels"]
        if (len(old)!=10 or len(source)!=15 or levels[source[-1]["realm"]]!=141 or not shop["screenshot_agrees"] or
                source[0]["cost"]!=shop["cost"] or source[0]["realm"]!=shop["guide_context"]["realm"]):
            raise ValueError(("秘藏首购或图11行数有异",name))
        prior_cost = prior_value = gate = 0
        for number, r in enumerate(source,1):
            if (r["order"]!=number or r["stage"]!=number or r["cumulative"]!=prior_cost+r["cost"]
                    or r["cost"]<=0 or r[field]<=prior_value):
                raise ValueError(("秘藏档位或累计不符",name,number))
            if number<=len(old):
                here = old[number-1]
                expected = (here["purple_pill_count"]*pill_xp[here["purple_pill_tier"]]
                            if name==NAMES[0] else here["lotus_reduction_years"])
                if r[field]!=expected:
                    raise ValueError(("图11当前收益与3.2成长表不一致",name,number))
            cross = 1<number<=len(old)+1
            if cross:
                before = old[number-2]
                if before["upgrade_liquid"]!=r["cost"] or before["realm"]+"1阶"!=r["realm"]:
                    raise ValueError(("图11上档升本档与3.2不一致",name,number))
            gate = max(gate,levels[r["realm"]])
            rows.append(dict(name=name,from_rank=number-1,to_rank=number,target=r["tier"]+str(r["stars"]),
                             acquisition=number==1,cost=r["cost"],cumulative=r["cumulative"],
                             target_effect=r[field],extra=r[field]-prior_value,unit=unit,
                             step_realm=r["realm"],chain_min_level=gate,first_trial=shop["trial"],
                             source=r["source"],ordinal=r["ordinal"],image11_cost_match=cross or None,
                             scope="3.2攻略。首购另核旧包兑换和试炼，后续为逐档进入费。链上最低境界含首购。"))
            prior_cost, prior_value = r["cumulative"],r[field]
    return rows


def _int(value, low, high):
    if type(value) is not int or not low<=value<=high:
        raise ValueError(f"须填 {low}–{high} 范围的整数")
    return value


def _exchange_rules(cat):
    # The old catalog has the prices and trial IDs but predates the UI evidence shard.
    fields = dict(table="tablexuantiantreasure", trial_column="_Need", current_floor_operator=">",
                  cleared_floor_operator=">=", cost_column="_Get", balance_operator=">=",
                  currency="玄天灵液", bag_slots=1)
    if "xuantian_ui" not in cat.keys:
        return dict(fields, source="Android APK 1.1.6 · research/mizang_ui.json")
    ui, = cat.get("xuantian_ui")
    rule = ui["exchange"]
    if any(rule.get(k)!=v for k,v in fields.items()) or type(rule["bag_slots"]) is not int:
        raise ValueError("玄天秘藏兑换规则有变化，需复核试炼、价格和背包条件")
    return dict(fields, source=ui["source"], evidence="xuantian_ui")


def _checks(*conditions):
    """Return false on a known blocker, otherwise preserve unverified conditions."""
    return False if False in conditions else None if None in conditions else True


def _slot_check(free_slots, purchases):
    if not purchases:
        return True
    if free_slots == 0:
        return False
    # One free slot is checked on each exchange. Its reuse is not established.
    return True if free_slots is not None and free_slots>=purchases else None


def _frontier(candidates):
    # Pairs arrive in ascending bottle, then lotus order. Both effects increase
    # strictly with rank. Unspent liquid has no assigned utility.
    best_lotus, frontier = -1, []
    for pair in reversed(candidates):
        if pair["lotus"]>best_lotus:
            best_lotus = pair["lotus"]
            frontier.append(pair)
    return frontier


def treasure_budget(cat, stock, *, level_id, bottle, lotus, reserve, trial_cleared=None, goal_level=None,
                    current_floor=None, free_slots=None):
    """Upper-right frontier for each separate level and reserve scenario."""
    now = _int(level_id,1,140)
    goal = now if goal_level is None else _int(goal_level,now,141)
    if "玄天灵液" not in stock or type(stock["玄天灵液"]) is not int or stock["玄天灵液"]<0:
        raise ValueError("请在 inventory 明填玄天灵液，不用普通灵液代替")
    liquid = stock["玄天灵液"]
    if (not isinstance(reserve,list) or any(n not in ("天引罗盘","虚天鼎") for n in reserve)
            or len(set(reserve))!=len(reserve)):
        raise ValueError("reserve 填尚需预留首购的天引罗盘、虚天鼎或空数组")
    rules = _exchange_rules(cat)
    if free_slots is not None and (type(free_slots) is not int or free_slots<0):
        raise ValueError("free_slots 须填背包空格数，使用非负整数")
    trials = {r["trial"]:r for r in cat.get("xuantian_trial_route") if r["available_record"]}
    if trial_cleared is not None:
        _int(trial_cleared,0,max(trials))
    if current_floor is not None:
        _int(current_floor,1,max(trials)+1)
        if trial_cleared is not None and current_floor!=trial_cleared+1:
            raise ValueError("按顺序通关，当前试炼关应等于已过最高关加一")
        trial_cleared = current_floor-1
    if trial_cleared is not None:
        current_floor = trial_cleared+1
        if any(row["kind"]=="境界" and row["target_id"]>now
               for k,row in trials.items() if k<=trial_cleared):
            raise ValueError("已过试炼与当前境界不符合顺序通关情景")
    shops = cat.named("xuantian_treasures")
    def first_purchase(n, first_level=None):
        row = shops[n]
        last = row["trial"]
        quote, = (t for t in trials[last]["treasures"] if t["item_id"]==row["item_id"])
        if (quote["liquid"]!=row["cost"] or quote["name"]!=n or
                row["gate"]["id"]!=trials[last]["target_id"]):
            raise ValueError("试炼与首购报价不一致")
        gates = [(k,t["target_id"]) for k,t in trials.items() if k<=last and t["kind"]=="境界"]
        at, threshold = max(gates,key=lambda r:r[1],default=(None,None))
        reached = None if current_floor is None else current_floor>last
        bag = _slot_check(free_slots,1)
        level_met = threshold is None or now>=threshold
        funded = liquid>=quote["liquid"]
        return dict(name=n,liquid=quote["liquid"],trial=last,gate=trials[last]["gate"],
                    gate_id=trials[last]["target_id"],realm_trial=at,min_level_if_sequential=threshold,
                    source=row["source"],trial_reached=reached,min_current_floor=last+1,
                    meets_sequential_level=level_met,liquid_met=funded,bag_met=bag,
                    exchange_now=_checks(level_met,first_level is None or now>=first_level,reached,funded,bag))

    saved = [first_purchase(n) for n in reserve]
    reserve_cost = sum(r["liquid"] for r in saved)
    reserve_bag = _slot_check(free_slots,len(saved))
    reserve_exchange = dict(liquid=reserve_cost,bag_met=reserve_bag,
        exchange_now=_checks(reserve_bag,liquid>=reserve_cost,*(r["exchange_now"] for r in saved)) if saved else None)
    steps = cat.get("treasure_steps")
    status, routes = {}, []
    for name,rank in zip(NAMES,(bottle,lotus)):
        rows = [r for r in steps if r["name"]==name]
        _int(rank,0,len(rows))
        initial = rows[rank-1] if rank else None
        trial = rows[0]["first_trial"]
        first = first_purchase(name,rows[0]["chain_min_level"]) if not rank else None
        if first and (first["trial"]!=trial or first["liquid"]!=rows[0]["cost"]):
            raise ValueError("成长表与旧包首购报价或试炼不一致 "+name)
        if initial and (initial["chain_min_level"]>now or trial_cleared is not None and trial_cleared<trial):
            raise ValueError("已购档位与攻略首购或境界条件不一致 "+name)
        confirmed = bool(rank or trial_cleared is not None and trial_cleared>=trial)
        current = initial["target_effect"] if rank else 0
        base_cost = initial["cumulative"] if rank else 0
        possible = [(rank,0,0,0)]
        upcoming = None
        for row in rows[rank:]:
            if not upcoming:
                cost = row["cost"]
                ready = first["exchange_now"] if first else now>=row["chain_min_level"] and liquid>=cost
                upcoming = dict(target=row["target"],liquid=cost,extra=row["extra"],unit=row["unit"],
                    level_id=row["chain_min_level"],meets_level=now>=row["chain_min_level"],
                    acquisition=not rank,ready_now=ready,
                    ready_with_reserve=_checks(ready,liquid>=cost+reserve_cost),
                    extra_per_liquid=row["extra"]/cost,missing_now=max(0,cost-liquid),
                    missing_with_reserve=max(0,cost+reserve_cost-liquid))
            if confirmed and (rank or free_slots!=0) and row["chain_min_level"]<=goal:
                possible.append((row["to_rank"],row["cumulative"]-base_cost,
                                 row["target_effect"]-current,row["chain_min_level"]))
        status[name] = dict(current=rank,first_trial=trial,acquisition_or_trial_reported=confirmed,
                            first_purchase=first,next_step=upcoming)
        routes.append(possible)

    def choices(level, locked):
        candidates, recheck = [], []
        for a,b in product(*routes):
            cost = a[1]+b[1]
            if max(a[3],b[3])>level or cost+locked>liquid:
                continue
            purchases = int(bottle==0<a[0])+int(lotus==0<b[0])
            bag = _slot_check(free_slots,purchases)
            pair = dict(bottle=a[0],lotus=b[0],liquid_cost=cost,remaining=liquid-cost,
                        extra_xp_per_claim=a[2],extra_game_years_per_use=b[2],
                        first_purchases=purchases,bag_met=bag)
            # Keep the legacy liquid-only frontier if no inventory count was supplied.
            if bag is None and free_slots is not None:
                recheck.append(pair)
            else:
                candidates.append(pair)
        return dict(level_id=level,reserved=locked,shortfall=max(0,locked-liquid),
                    affordable_pairs=len(candidates),frontier=_frontier(candidates),
                    slot_recheck_pairs=len(recheck),slot_recheck_frontier=_frontier(recheck))

    return dict(available=liquid,current_floor=current_floor,trial_cleared=trial_cleared,
                free_slots=free_slots,exchange_rules=rules,reserve_items=saved,
                reserve_exchange=reserve_exchange,status=status,now=choices(now,reserve_cost),
                without_reserve=choices(now,0),by_goal=choices(goal,reserve_cost),
                scope="按旧包、图11及3.2攻略。0为未购，1–9黄星，10为红1。未购且未报通过首购试炼时，不把购入计为可行。"
                      "顺序通关时，当前试炼关须高于所需层，已过最高关可等于所需层。秘藏所在层另计。"
                      "每次首购检查一格，升级和留款不占首购格。未填空格保留预算，bag_met 为空的首购须核实背包。"
                      "仅一格时多件首购另列 slot_recheck_frontier。逐件核实空位，不假定首件消耗或释放格子。"
                      "reserve_items 各按整笔余额独立检查，reserve_exchange 另算合购。预留不表示已经兑换。"
                      "按当前库存分别试算，只扣一次首购预留，不把未来试炼奖励、日入或已花成本当余额。"
                      "各组合只按两种收益保留不同时落后的档位，不折算剩余灵液价值。罗盘探索另耗，未证明现版开放。")
