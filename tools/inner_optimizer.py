"""Compare paid-as-you-go inner training routes using the published JSON shards."""
import argparse
import json
import math
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class State:
    levels: tuple
    tick: int
    balance: float
    rate: float
    spent: float = 0
    unlock_ticks: tuple = ()
    actions: tuple = ()


def compare(records, config, horizons=(1, 3, 7, 14, 30, 60)):
    mode = config.get("search_mode", "beam")
    if mode not in ("beam","exact"):
        raise ValueError("search_mode must be beam or exact")
    max_states = config.get("max_states",100000)
    if type(max_states) is not int or max_states<=0:
        raise ValueError("Invalid max_states")
    current = {int(id): level for id, level in config["levels"].items()}
    items = sorted((row for row in records if row["id"] in current), key=lambda row: row["id"])
    if len(items) != len(current):
        raise ValueError("Unknown inner training ID")
    levels = tuple(current[row["id"]] for row in items)
    realm = config["realm_level_id"]
    base_rate = config["rate_per_tick"]
    tick_seconds = config.get("tick_seconds", 5)
    multiplier = config.get("inner_rate_multiplier", 1)
    balance = config["balance"]
    boost = config.get("temporary_rate_per_tick", 0)
    if min(base_rate, tick_seconds, multiplier) <= 0 or min(balance, boost, config.get("temporary_seconds",0)) < 0:
        raise ValueError("Invalid cultivation rate, tick, boost or balance")
    boost_end = math.floor(config.get("temporary_seconds", 0) / tick_seconds)
    milestones = config.get("breakthroughs", [config["breakthrough"]] if config.get("breakthrough") else [])
    prior = realm
    for milestone in milestones:
        chance = milestone["success_probability"]
        if not 0 < chance <= 1 or not 0 <= milestone["failure_loss"] <= milestone["cost"]:
            raise ValueError("Invalid breakthrough probability or loss")
        if milestone["realm_level_id"] <= prior:
            raise ValueError("Breakthroughs must advance in realm order")
        prior = milestone["realm_level_id"]
    initial = State(levels, 0, balance, base_rate)
    values = config.get("xp_value_per_point", {})
    needs = config.get("attribute_deficits", {})
    usage = config.get("exploration_use_fraction", 0)
    progress_credit = config.get("breakthrough_progress_credit", 1)
    if not 0 <= usage <= 1 or not 0 <= progress_credit <= 1:
        raise ValueError("Exploration use and breakthrough progress credit must be between 0 and 1")
    for row, level in zip(items, levels):
        if type(level) is not int or not 0 <= level <= row["max_level"] or (level and row["unlock_level_id"]>realm):
            raise ValueError(f"Invalid current level for {row['id']}")

    def funds(state, tick):
        boosted_ticks = max(0, min(tick, boost_end) - state.tick)
        return state.balance + (tick - state.tick) * state.rate + boosted_ticks * boost

    def pay(state, required, deadline):
        if funds(state, deadline) + 1e-8 < required:
            return None
        low, high = state.tick, deadline
        while low < high:
            middle = (low + high) // 2
            if funds(state, middle) + 1e-8 >= required:
                high = middle
            else:
                low = middle + 1
        return replace(state, tick=low, balance=max(0, funds(state, low) - required),
                       spent=state.spent + required)

    def advance(state, index, deadline):
        if index is None:
            step = len(state.unlock_ticks)
            if step == len(milestones):
                return None
            milestone = milestones[step]
            # Expected XP cost scenario. Simulate the effective amount as one payment.
            cost = milestone["cost"] + (1 / milestone["success_probability"] - 1) * milestone["failure_loss"]
            paid = pay(state, cost, deadline)
            return None if paid is None else replace(paid, unlock_ticks=paid.unlock_ticks + (paid.tick,),
                actions=state.actions + (("breakthrough", milestone["realm_level_id"], paid.tick, cost),))
        row = items[index]
        level = state.levels[index]
        gain = row["gain_per_level_linear_scenario"]
        available = milestones[len(state.unlock_ticks)-1]["realm_level_id"] if state.unlock_ticks else realm
        if gain is None or level == row["max_level"] or row["unlock_level_id"] > available:
            return None
        cost = row["costs"][level]
        paid = pay(state, cost, deadline)
        if paid is None:
            return None
        rate_gain = gain * multiplier if row["effect"].startswith("修炼速度") else 0
        return replace(paid, levels=state.levels[:index] + (level + 1,) + state.levels[index+1:],
                       rate=state.rate + rate_gain,
                       actions=state.actions + ((row["id"], level + 1, paid.tick, cost),))

    def report(state, deadline, baseline):
        gains = {}
        expected_extra_explorations = 0.0
        indices = {row["id"]: i for i, row in enumerate(items)}
        for code, _, tick, _ in state.actions:
            if code == "breakthrough":
                continue
            row = items[indices[code]]
            effect, step = row["effect"], row["gain_per_level_linear_scenario"]
            gains[effect] = gains.get(effect, 0) + step
            if "出窍" in effect:
                cadence = (config.get("exploration_dispatches_per_day", 0) if effect.startswith("单次") else
                           config.get("exploration_hundred_year_periods_per_day", 1))
                expected_extra_explorations += step * cadence * usage * (deadline - tick) * tick_seconds / 86400
        available_xp = funds(state, deadline)
        attributes = sum(values.get(effect, 0) * min(points, needs.get(effect, points))
                         for effect, points in gains.items() if "出窍" not in effect)
        unlock_value = sum((deadline - tick) * tick_seconds / 86400 * milestone.get("unlock_value_per_day_xp", 0)
                           for tick, milestone in zip(state.unlock_ticks, milestones))
        realm_investment = sum(m["cost"] for m in milestones[:len(state.unlock_ticks)])
        unlock_seconds = {m["realm_level_id"]: tick * tick_seconds for tick, m in zip(state.unlock_ticks, milestones)}
        delays = {m["realm_level_id"]: (tick - reference) * tick_seconds for tick, reference, m in
                  zip(state.unlock_ticks, baseline.unlock_ticks, milestones)}
        inner_spend = sum(action[3] for action in state.actions if action[0] != "breakthrough")
        marginal = []
        for code, level, tick, cost in state.actions:
            if code == "breakthrough":
                continue
            row = items[indices[code]]
            step = row["gain_per_level_linear_scenario"]
            speed_gain = step * multiplier if row["effect"].startswith("修炼速度") else 0
            marginal.append({"id": code, "level": level, "seconds": tick * tick_seconds,
                "cost": cost, "gain": step, "effect": row["effect"],
                "payback_seconds": math.ceil(cost / speed_gain) * tick_seconds if speed_gain > 0 else None})
        return {"score_xp_equivalent": available_xp + realm_investment * progress_credit + attributes + unlock_value +
                values.get("每次实际出窍", 0) * expected_extra_explorations,
                "xp_balance": available_xp, "total_xp_earned": available_xp + state.spent - balance,
                "inner_spend": inner_spend, "realm_xp_invested": realm_investment,
                "final_rate_per_tick": state.rate,
                "gain_by_effect": gains, "points_per_100m_inner_xp": {
                    effect: points * 1e8 / inner_spend for effect, points in gains.items()} if inner_spend else {},
                "expected_extra_explorations": expected_extra_explorations,
                "breakthrough_seconds": unlock_seconds, "breakthrough_delay_seconds": delays, "upgrades": marginal}

    options = tuple(range(len(items))) + ((None,) if milestones else ())
    exploration_codes = {row["id"] for row in items if "出窍" in row["effect"]}
    true, early, speed = [], [], []
    for i, row in enumerate(items):
        if row["id"] == 40 and levels[i] < 5 <= row["max_level"]:
            true += [i] * (5 - levels[i])
        if row["id"] in (21, 26):
            early += [i] * (row["max_level"] - levels[i])
        if row["effect"].startswith("修炼速度") and row["gain_per_level_linear_scenario"]:
            g = row["gain_per_level_linear_scenario"]
            speed.extend((cost / g, i) for cost in row["costs"][levels[i]:])
    # Ranked by per-track cheapest available marginal step, preserving predecessors.
    remaining = {i: levels[i] for _, i in speed}
    sorted_speed = []
    while remaining:
        i = min(remaining, key=lambda j: items[j]["costs"][remaining[j]] /
                 items[j]["gain_per_level_linear_scenario"])
        sorted_speed.append(i)
        remaining[i] += 1
        if remaining[i] == items[i]["max_level"]:
            del remaining[i]

    result = {}
    breakthroughs = [None] * len(milestones)
    need_true = next((i+1 for i, m in enumerate(milestones) if m["realm_level_id"] >= 93), None) if realm < 93 else 0
    need_immortal = next((i+1 for i, m in enumerate(milestones) if m["realm_level_id"] >= 101), None) if realm < 101 else 0
    beam_width = config.get("beam_width", 32)
    if type(beam_width) is not int or beam_width < 1 or not horizons or any(days <= 0 for days in horizons):
        raise ValueError("Positive horizons and beam width required")
    searched = {}
    for days in horizons:
        deadline = math.floor(days * 86400 / tick_seconds)
        baseline = initial
        for _ in milestones:
            next_state = advance(baseline, None, deadline)
            if next_state is None:
                break
            baseline = next_state

        def follow(sequence):
            state = initial
            for index in sequence:
                next_state = advance(state, index, deadline)
                if next_state is None:
                    break
                state = next_state
            return report(state, deadline, baseline)

        routes = {
            "A_真元五重": follow(breakthroughs[:need_true] + true + breakthroughs[need_true:]) if true and need_true is not None else None,
            "B_神意炼精化气": follow(early + breakthroughs) if early else None,
            "C_按修速边际成本回补": follow(
                [i for i in sorted_speed if items[i]["unlock_level_id"] <= realm] + breakthroughs),
            "D_先散仙再回补": follow(breakthroughs[:need_immortal] + [
                i for i in sorted_speed if items[i]["unlock_level_id"] <= max(realm, 101)]) if need_immortal is not None else None,
        }
        beam = [initial]
        visited = 1
        best = report(initial, deadline, baseline)
        for _ in range(sum(row["max_level"] - level for row, level in zip(items, levels)) + len(milestones)):
            candidates = {}
            for state in beam:
                for index in options:
                    next_state = advance(state, index, deadline)
                    if next_state is None:
                        continue
                    # Two states with equal balances can earn different rewards if
                    # exploration capacity was unlocked at different times.
                    earlier = tuple((code, tick) for code,_,tick,_ in next_state.actions
                                    if code in exploration_codes)
                    key = (next_state.levels, next_state.tick, next_state.unlock_ticks, earlier)
                    if mode=="exact" and visited+len(candidates)>=max_states and key not in candidates:
                        raise ValueError("Exact search exceeds max_states. Narrow levels or select beam explicitly.")
                    if key not in candidates or candidates[key].balance < next_state.balance:
                        candidates[key] = next_state
            ranked = sorted(((report(s, deadline, baseline), s) for s in candidates.values()),
                            key=lambda pair: pair[0]["score_xp_equivalent"], reverse=True)
            if not ranked:
                break
            if ranked[0][0]["score_xp_equivalent"] > best["score_xp_equivalent"]:
                best = ranked[0][0]
            visited += len(candidates)
            beam = [state for _, state in (ranked if mode=="exact" else ranked[:beam_width])]
        searched[days] = visited
        routes["E_自动搜索"] = max([best] + [value for value in routes.values() if value is not None],
                                    key=lambda route: route["score_xp_equivalent"])
        result[days] = routes
    return {"assumptions": {
        "gain": "满重增益线性分配情景，实际每重曲线待验证",
        "search": ("已提供重数与里程碑的穷举（等价状态合并）。仅在本情景目标下成立" if mode=="exact"
                   else f"束宽 {beam_width}，只搜索已提供当前重数的内修，无全局最优保证"),
        "states_scored":searched,
        "excluded_unverified":[row["id"] for row in items if row["gain_per_level_linear_scenario"] is None],
        "breakthrough": "按输入顺序支付各里程碑期望成本，未逐劫模拟；解锁收益以输入估值加入评分。",
        "breakthrough_progress_credit": progress_credit,
        "exploration": "按每天使用比例持续兑现，不模拟百年刷新时点"},
        "horizons_days": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    args = parser.parse_args()
    def read(path):
        return path.read_text(encoding="utf-8")
    index = json.loads(read(args.data / "latest.json"))
    records = [row for shard in index["indexes"]["inner_training"]
               for row in json.loads(read(args.data / shard))]
    print(json.dumps(compare(records, json.loads(read(args.config))), ensure_ascii=False, indent=2))
