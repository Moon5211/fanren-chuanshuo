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


def treasure_budget(cat, stock, *, level_id, bottle, lotus, reserve, trial_cleared=None, goal_level=None):
    """Upper-right frontier for each separate level and reserve scenario."""
    now = _int(level_id,1,140)
    goal = now if goal_level is None else _int(goal_level,now,141)
    if "玄天灵液" not in stock or type(stock["玄天灵液"]) is not int or stock["玄天灵液"]<0:
        raise ValueError("请在 inventory 明填玄天灵液，不用普通灵液代替")
    liquid = stock["玄天灵液"]
    if (not isinstance(reserve,list) or any(n not in ("天引罗盘","虚天鼎") for n in reserve)
            or len(set(reserve))!=len(reserve)):
        raise ValueError("reserve 填尚需预留首购的天引罗盘、虚天鼎或空数组")
    trials = {r["trial"]:r for r in cat.get("xuantian_trial_route") if r["available_record"]}
    if trial_cleared is not None:
        _int(trial_cleared,0,max(trials))
        if any(row["kind"]=="境界" and row["target_id"]>now
               for k,row in trials.items() if k<=trial_cleared):
            raise ValueError("已过试炼与当前境界不符合顺序通关情景")
    shops = cat.named("xuantian_treasures")
    saved = []
    for n in reserve:
        row = shops[n]
        last = row["trial"]
        quote, = (t for t in trials[last]["treasures"] if t["item_id"]==row["item_id"])
        if quote["liquid"]!=row["cost"] or quote["name"]!=n:
            raise ValueError("试炼与首购报价不一致")
        gates = [(k,t["target_id"]) for k,t in trials.items() if k<=last and t["kind"]=="境界"]
        at, threshold = max(gates,key=lambda r:r[1])
        saved.append(dict(name=n,liquid=quote["liquid"],trial=last,gate=trials[last]["gate"],
                          realm_trial=at,min_level_if_sequential=threshold,source=row["source"],
                          trial_reached=None if trial_cleared is None else trial_cleared>=last))
    reserve_cost = sum(r["liquid"] for r in saved)
    steps = cat.get("treasure_steps")
    status, routes = {}, []
    for name,rank in zip(NAMES,(bottle,lotus)):
        rows = [r for r in steps if r["name"]==name]
        _int(rank,0,len(rows))
        initial = rows[rank-1] if rank else None
        trial = rows[0]["first_trial"]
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
                upcoming = dict(target=row["target"],liquid=cost,extra=row["extra"],unit=row["unit"],
                    level_id=row["chain_min_level"],meets_level=now>=row["chain_min_level"],
                    extra_per_liquid=row["extra"]/cost,missing_now=max(0,cost-liquid),
                    missing_with_reserve=max(0,cost+reserve_cost-liquid))
            if confirmed and row["chain_min_level"]<=goal:
                possible.append((row["to_rank"],row["cumulative"]-base_cost,
                                 row["target_effect"]-current,row["chain_min_level"]))
        status[name] = dict(current=rank,first_trial=trial,acquisition_or_trial_reported=confirmed,
                            next_step=upcoming)
        routes.append(possible)

    def choices(level, locked):
        candidates = [dict(bottle=a[0],lotus=b[0],liquid_cost=a[1]+b[1],remaining=liquid-a[1]-b[1],
                           extra_xp_per_claim=a[2],extra_game_years_per_use=b[2])
                      for a,b in product(*routes)
                      if max(a[3],b[3])<=level and a[1]+b[1]+locked<=liquid]
        # Effects strictly increase with rank. Omit lower/lower pairs only
        # for the two effect axes. Unspent liquid has no assigned utility.
        best_lotus = -1
        frontier = []
        for pair in reversed(candidates):
            if pair["lotus"]>best_lotus:
                best_lotus = pair["lotus"]
                frontier.append(pair)
        return dict(level_id=level,reserved=locked,shortfall=max(0,locked-liquid),
                    affordable_pairs=len(candidates),frontier=frontier)

    return dict(available=liquid,reserve_items=saved,status=status,now=choices(now,reserve_cost),
                without_reserve=choices(now,0),by_goal=choices(goal,reserve_cost),
                scope="按旧包、图11及3.2攻略。0为未购，1–9黄星，10为红1。未购且未报通过首购试炼时，不把购入计为可行。"
                      "按当前库存分别试算，只扣一次首购预留，不把未来试炼奖励、日入或已花成本当余额。"
                      "各组合只按两种收益保留不同时落后的档位，不折算剩余灵液价值。罗盘探索另耗，未证明现版开放。")
