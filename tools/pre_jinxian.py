"""Realm-limited views using the existing breakthrough, exchange, map and training data."""
from collections import Counter

if __package__:
    from .ascend_links import ascend_budget
else:
    from ascend_links import ascend_budget


def build_pre_jinxian(db, s):
    steps = {r["level_id"]: r for r in s["ascend_breakthroughs"]}
    ids = {steps[i]["name"]: i for i in range(1, 142)}
    if len(ids) != 141 or ids.get("金仙1阶") != 141 or ids.get("天仙10阶") != 140:
        raise ValueError("境界编号变动")
    shops = [dict(id=i, name=name, level_id=level, reputation_raw=rep, recharge_raw=pay)
             for i, name, level, rep, pay in db.execute(
                 "SELECT _index,_name,_needlevel,_needreputation,_chongz FROM apk_tableshop "
                 "WHERE _needlevel>0 AND _needlevel<141 ORDER BY _index")]
    shop_levels = {r["name"]: r["level_id"] for r in shops}
    pages = []
    for first in range(1, 141, 10):
        end = first + 9
        realm = steps[first]["realm"]
        path = [steps[i] for i in range(first, end + 1)]
        if any(r["realm"] != realm or r["target"] != steps[r["level_id"]+1]["name"]
               or r.get("source_image") != 27 for r in path):
            raise ValueError(("修为表断档", realm))
        pill, = [p for p in s["ascend_pills"] if p["doom_id"] == steps[end]["doom_id"]]
        if (pill["target"], pill["name"]) != (steps[end]["target"], steps[end]["pill"]):
            raise ValueError(("大境界渡劫丹错位", realm))
        notes = []
        for r in s["stage_unlocks"]:
            if r["stage"] != realm:
                continue
            entry = dict(category=r["category"], name=r["name"], row=r["row"], col=r["col"])
            if r["name"] in shop_levels:
                entry["shop_level_id"] = shop_levels[r["name"]]
                entry["conflicting_realm"] = not first <= entry["shop_level_id"] <= end
            notes.append(entry)
        inner = [dict(name=r["name"], id=r["id"], unlock=r["unlock"],
                      level_id=ids[r["unlock"]], first_cost=r["cost"])
                 for r in s["inner_ranks"] if r["rank"] == 1 and first <= ids.get(r["unlock"], 0) <= end]
        merit = [dict(task_id=r["task_id"], name=r["name"], level_id=r["need_level_raw"],
                      merit=r["merit"], role=r["role"], zhen_level_raw=r["zhen_level_raw"])
                 for r in s["merit_routes"] if first <= r["need_level_raw"] <= end]
        pages.append(dict(
            name=f"金仙前·{realm}", realm=realm, first_id=first, last_id=end, target=steps[end]["target"],
            xp_by_step=[r["xp_display"] for r in path], xp_precision=[r["precision"] for r in path],
            xp_display_sum=sum(r["xp_display"] for r in path),
            pill={k:pill[k] for k in ("name","item_id","target","increase_percent_text","exchanges")},
            inner=inner, shops=[r for r in shops if first <= r["level_id"] <= end],
            sect_positions=[{k:r[k] for k in ("name","sect","level_id","contribution","previous")}
                            for r in s["sect_ranks"] if first <= r["level_id"] <= end],
            merit_level_refs=merit, guide_topics=notes,
            source="Android 1.1.6 / tablelevel、tableshop、内修、宗门与功曹殿。图01阶段提示，图27当前各阶升下阶的显示修为。",
            scope="攻略阶段只供检索。境界之外可能另有前置、库存或次数要求。功德只列正等级，另查 merit_routes。"))
    return pages


def best_pill_batches(rows, capacity):
    """One identical ingredient vector and stat. Max points, then least herbs.

    The state is points -> minimum spend on EACH ingredient. Bounded by the
    actual pill caps, not the potentially huge amount in the player's bag.
    """
    states = {0: (0, ())}
    for row in rows:
        next_states = {}
        for gain, (cost, quantities) in states.items():
            limit = min(row["craft"], (capacity-cost)//row["unit"])
            for k in range(limit+1):
                points = gain+k*row["points"]
                new_cost = cost+k*row["unit"]
                if points not in next_states or new_cost < next_states[points][0]:
                    next_states[points] = (new_cost, quantities+(k,))
        states = next_states
    best = max(states)
    cost, counts = states[best]
    return dict(craft_gain=best, spend_each=cost,
                batches={r["name"]:n for r,n in zip(rows,counts) if n})


def quote(pill, spec, stock):
    if (not isinstance(spec,dict) or set(spec) != {"sect","quantity"}
            or type(spec["quantity"]) is not int or spec["quantity"] < 0):
        raise ValueError("备丹使用 sect 和非负整数 quantity")
    offers = [o for o in pill["exchanges"] if o["sect"] == spec["sect"]]
    if len(offers) != 1:
        raise ValueError("该丹药无唯一匹配的宗门兑换项 " + pill["name"])
    offer = offers[0]
    need = max(0, spec["quantity"] - stock.get(pill["name"], 0))
    lots = (need + offer["count"] - 1)//offer["count"]
    cost = {k: v*lots for k,v in offer["cost"].items()}
    return dict(name=pill["name"], sect=offer["sect"], offer_id=offer["id"],
                need=need, lots=lots, cost=cost, limit_raw=offer["limit_raw"],
                exceeds_raw_limit=lots>offer["limit_raw"])


def route_budget(cat, stock, *, start_level, target_level=141, balance=0, orders=None,
                 base_per_tick=None, bonus_per_tick=0, bonus_ticks=0, tick_seconds=5):
    """Each order is a desired carried quantity. A finite bonus starts only once."""
    if not (type(start_level) is int and type(target_level) is int and 1 <= start_level < target_level <= 141):
        raise ValueError("限练气1阶至天仙10阶起步，目标不超过金仙1阶")
    if any(type(v) is not int or v < 0 for v in (balance, bonus_per_tick, bonus_ticks, tick_seconds)) or not tick_seconds:
        raise ValueError("余额和增幅须为非负整数，结算间隔须为正整数")
    if base_per_tick is not None and (type(base_per_tick) is not int or base_per_tick <= 0):
        raise ValueError("基础修速须为每次结算的正整数")
    if bool(bonus_per_tick) != bool(bonus_ticks) or (bonus_ticks and base_per_tick is None):
        raise ValueError("临时加成需同时给出基础修速、每次增量和剩余结算次数")
    if orders is not None and not isinstance(orders, dict):
        raise ValueError("备丹须逐项指定名称、宗门和目标携带量")
    orders = dict(orders or {})
    basic = ascend_budget(cat.get("ascend_breakthroughs"), start_level, target_level, balance=balance)
    route, exchange, total, precision = [], [], 0, []
    materials = Counter()
    for p in cat.get("pre_jinxian"):
        left = max(start_level, p["first_id"])
        right = min(target_level, p["last_id"] + 1)
        if right <= left:
            continue
        cut = slice(left - p["first_id"], right - p["first_id"])
        xp = sum(p["xp_by_step"][cut])
        total += xp
        precision.extend(p["xp_precision"][cut])
        gap = max(0, total - balance)
        eta = None
        if base_per_tick:
            fast = base_per_tick + bonus_per_tick
            use = min(bonus_ticks, (gap + fast - 1) // fast)
            rest = max(0, gap - use * fast)
            eta = (use + (rest + base_per_tick - 1) // base_per_tick) * tick_seconds
        pill = p["pill"] if right == p["last_id"] + 1 else None
        route.append(dict(realm=p["realm"], from_id=left, to_id=right, xp=xp,
                          cumulative_xp=total, cumulative_gap=gap, elapsed_seconds=eta,
                          inner_in_path=[r for r in p["inner"] if left <= r["level_id"] < right],
                          pill=None if pill is None else pill["name"]))
        if pill and pill["name"] in orders:
            line = quote(pill, orders.pop(pill["name"]), stock)
            materials.update(line["cost"])
            exchange.append(line)
    if orders:
        raise ValueError("路线未经过对应大境界，不能计入其渡劫丹 " + str(list(orders)))
    if total != basic["xp_display_sum"] or len(precision) != target_level - start_level:
        raise ValueError("金仙前路线和逐阶修为不一致")
    half = sum(p // 2 for p in precision)
    tail = sum(p - 1 for p in precision)
    return dict(start=basic["start"], target=basic["target"], xp_display_sum=total,
                display_scenarios=dict(if_truncated=[total,total+tail], if_half_up=[total-half,total+tail-half]),
                xp_gap=basic["xp_gap"], elapsed_seconds=route[-1]["elapsed_seconds"], route=route,
                exchanges=exchange, total_materials=dict(materials), missing_materials=dict(materials-Counter(stock)),
                scope="余额与临时修速各只计一次。时间按恒定基础修速，不含失败、内修或冷却。取整方式未知。备丹仅算指定的兑换计划，未报库存按零估缺口。未验证兑换资格、刷新、丹药叠加或必过。")
