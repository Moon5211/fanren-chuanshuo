"""Replay a fixed order of inner upgrades before each named breakthrough."""
from collections import defaultdict
from dataclasses import replace

if __package__:
    from .ascend_links import _path
    from .inner_optimizer import State
    from .pre_jinxian import route_budget
else:
    from ascend_links import _path
    from inner_optimizer import State
    from pre_jinxian import route_budget


def _upgrades(cat, orders, start, target, trained):
    if not isinstance(orders, list):
        raise ValueError("orders 必须按执行顺序列出各组内修")
    unlocks = {r["id"]: r for page in cat.get("pre_jinxian") for r in page["inner"]}
    skills = {r["id"]: r for r in cat.get("inner_training")}
    ranks = {(r["id"], r["rank"]): r for r in cat.get("inner_ranks")}
    required = {"at_level", "id", "current", "target"}
    if trained is not None and not isinstance(trained, dict):
        raise ValueError("trained 须按内修编号填写起点重数")
    initial = {}
    for key, rank in (trained or {}).items():
        if type(key) not in (int, str) or not str(key).isdecimal():
            raise ValueError("trained 的内修编号须为正整数")
        code = int(key)
        if code in initial or code not in unlocks or code not in skills:
            raise ValueError(f"trained 中的内修编号 {code} 重复或不在金仙前范围")
        if (type(rank) is not int or not 0 <= rank <= skills[code]["max_level"]
                or (rank and start < unlocks[code]["level_id"])):
            raise ValueError(f"内修 {code} 的起点重数超出上限或尚未解锁")
        initial[code] = (rank, "trained", start)
    # Track future targets only for validating continuity, never as starting ranks.
    learned = {code: entry[0] for code, entry in initial.items()}
    by_level = defaultdict(list)
    previous = start
    for spec in orders:
        if (not isinstance(spec, dict) or not required <= spec.keys()
                or spec.keys() - required - {"measured_per_tick"}
                or any(type(spec[k]) is not int for k in required)):
            raise ValueError("每组须明确填写整数 at_level、id、current、target，可另填 measured_per_tick")
        stage, code = spec["at_level"], spec["id"]
        current, goal = spec["current"], spec["target"]
        if not previous <= stage < target:
            raise ValueError("加点时点须按境界递增或同阶，包含起点，不含终点")
        previous = stage
        if code not in unlocks or code not in skills:
            raise ValueError(f"内修 {code} 不在金仙前解锁范围")
        item, unlock = skills[code], unlocks[code]
        if (item["name"], item["unlock_level_id"], item["costs"][0]) != (
                unlock["name"], unlock["level_id"], unlock["first_cost"]):
            raise ValueError(f"内修 {code} 的解锁条件或首重消耗不一致")
        if stage < unlock["level_id"] or (code not in learned and current and start < unlock["level_id"]):
            raise ValueError(f"{item['name']} 须到{item['unlock']}方能学习，起点尚未解锁时已学重数须填0")
        if not 0 <= current < goal <= item["max_level"] or current != learned.get(code, current):
            raise ValueError(f"{item['name']} 当前重数须与上组终点衔接，目标须更高且不超过上限")
        initial.setdefault(code, (current, "order_current", start))
        learned[code] = goal
        speed = item["effect"].startswith("修炼速度")
        measured = spec.get("measured_per_tick")
        if "measured_per_tick" in spec and (
                not speed or not isinstance(measured, list) or len(measured) != goal - current
                or any(type(v) is not int or v < 0 for v in measured)):
            raise ValueError("仅修速内修可提供 measured_per_tick，每个新增重数须逐项填非负整数增量")
        for index, rank in enumerate(range(current + 1, goal + 1)):
            row = ranks.get((code, rank))
            if (not row or row["cost"] != item["costs"][rank-1] or row["effect"] != item["effect"]
                    or row["unlock"] != item["unlock"] or row["name"] != item["name"]):
                raise ValueError(f"内修 {code} 第{rank}重资料缺失或不一致")
            gain, basis = 0, "not_speed"
            if measured is not None:
                gain, basis = measured[index], "measured_input"
            elif speed:
                delta = row["linear_delta"]
                if (item["effect_conflict"] or row["conflict"] or delta is None or delta < 0
                        or int(delta) != delta or delta * item["max_level"] != item["max_gain"]):
                    raise ValueError(f"{item['name']} 无可用的逐重修速推算，请提供实测增量")
                gain, basis = int(delta), "linear_scenario"
            by_level[stage].append(dict(at_level=stage, id=code, name=item["name"], rank=rank,
                                        unlock_level_id=unlock["level_id"], cost=row["cost"],
                                        gain_per_tick=gain, gain_basis=basis))
    return by_level, initial


def _candidates(step, progress):
    """Snapshot the planned ranks before leaving this level, including purchases just made."""
    result = []
    for ref in step.get("inner_candidates", ()):
        current, source, at = progress.get(ref["id"], (None, "unknown", None))
        result.append(dict(id=ref["id"], name=ref["name"], reference_rank=ref["rank"],
                           current_rank=current, progress_source=source, progress_level=at,
                           covered=None if current is None else current >= ref["rank"]))
    return result


def _pay(state, cost, bonus, end, gain=0):
    """Integer time to the next payment. A purchased gain begins on the next tick."""
    gap = max(0, cost - state.balance)
    fast = state.rate + bonus
    boosted = min(max(0, end - state.tick), (gap + fast - 1) // fast)
    normal = (max(0, gap - boosted * fast) + state.rate - 1) // state.rate
    balance = state.balance + boosted * fast + normal * state.rate - cost
    return replace(state, tick=state.tick + boosted + normal, balance=balance,
                   rate=state.rate + gain, spent=state.spent + cost)


def inner_route(cat, *, start_level, target_level, balance, base_per_tick, orders,
                bonus_per_tick=0, bonus_ticks=0, tick_seconds=5, trained=None):
    """Replay orders [{at_level, id, current, target, measured_per_tick?}] in input order.

    at_level is the current realm before paying for its next breakthrough.
    Optional measured_per_tick lists incremental XP per tick for each purchased rank.
    Optional trained maps IDs to initial ranks, including skills absent from orders.
    """
    if type(base_per_tick) is not int or base_per_tick <= 0:
        raise ValueError("基础修速须为每次结算的正整数")
    reference = route_budget(cat, {}, start_level=start_level, target_level=target_level,
                             balance=balance, base_per_tick=base_per_tick, bonus_per_tick=bonus_per_tick,
                             bonus_ticks=bonus_ticks, tick_seconds=tick_seconds)
    path = _path(cat.get("ascend_breakthroughs"), start_level, target_level)
    scheduled, progress = _upgrades(cat, orders, start_level, target_level, trained)
    # Rank continuity is prevalidated once for the fixed order. There is no search.
    base = paid = active = State(levels=(), tick=0, balance=balance, rate=base_per_tick)
    upgrades, breakthroughs = [], []
    for step in path:
        level = step["level_id"]
        for action in scheduled.get(level, ()):
            paid = _pay(paid, action["cost"], bonus_per_tick, bonus_ticks)
            active = _pay(active, action["cost"], bonus_per_tick, bonus_ticks, action["gain_per_tick"])
            progress[action["id"]] = (action["rank"], "upgrade", level)
            upgrades.append(dict(action, elapsed_seconds=active.tick * tick_seconds,
                                 cost_only_seconds=paid.tick * tick_seconds, rate_per_tick=active.rate,
                                 balance=active.balance, bonus_ticks_used=min(active.tick, bonus_ticks)))
        xp = step["xp_display"]
        base = _pay(base, xp, bonus_per_tick, bonus_ticks)
        paid = _pay(paid, xp, bonus_per_tick, bonus_ticks)
        active = _pay(active, xp, bonus_per_tick, bonus_ticks)
        breakthroughs.append(dict(level_id=level, name=step["name"], target=step["target"],
                                  inner_candidates=_candidates(step, progress),
                                  xp_display=xp, precision=step["precision"],
                                  baseline_seconds=base.tick * tick_seconds,
                                  cost_only_seconds=paid.tick * tick_seconds,
                                  elapsed_seconds=active.tick * tick_seconds,
                                  delay_seconds=(active.tick - base.tick) * tick_seconds,
                                  balance=active.balance, rate_per_tick=active.rate))
    if base.tick * tick_seconds != reference["elapsed_seconds"] or base.spent != reference["xp_display_sum"]:
        raise ValueError("基准路线与金仙前预算不一致")

    def result(state):
        used = min(state.tick, bonus_ticks)
        return dict(ticks=state.tick, elapsed_seconds=state.tick * tick_seconds,
                    delay_seconds=(state.tick - base.tick) * tick_seconds,
                    balance=state.balance, rate_per_tick=state.rate,
                    bonus_ticks_used=used, bonus_xp=used * bonus_per_tick,
                    inner_cost=state.spent - base.spent)

    return dict(start=reference["start"], target=reference["target"], tick_seconds=tick_seconds,
                xp_display_sum=base.spent, display_scenarios=reference["display_scenarios"],
                baseline=result(base), cost_only=result(paid), with_speed=result(active),
                delay_seconds=(active.tick - base.tick) * tick_seconds, upgrades=upgrades,
                breakthroughs=breakthroughs,
                candidate_scope="按内修编号对照旧包参考重数。起点取 trained 或该编号首组 current，"
                                "只计该阶突破前已执行的加点。未报为未知，未列参考项时列表为空。"
                                "覆盖情况不代表必需条件或成功率，不另扣修为。",
                scope="基准不加点，第二种只扣加点成本，第三种从付费后下一跳起增加修速。"
                      "相对基准的秒差为正表示延误，负表示提前。基础修速应含已学效果，不含另填的限时加成。"
                      "按图27当前阶显示修为和旧包1.1.6逐重成本计算。逐重增量优先用输入实测值，"
                      "未填则按图28满重均分推算。每种情景只用一次限时加成，跨阶保留余额。"
                      "未计失败、冷却、内修耗时及非修速收益，未把内修设为渡劫必需条件。")
