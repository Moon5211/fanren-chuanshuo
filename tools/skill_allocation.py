"""已学功法的单属性、单预算升级选择。每本只能取当前重数之后的连续前缀。"""
from fractions import Fraction
import math


_EFFECTS = {"攻击": "增加攻击", "防御": "增加防御", "修炼速度": "修炼速度提高"}
_MODES = ("decimal", "float32")


def _number(value, positive=False):
    if (type(value) not in (int, float) or value < 0 or (positive and not value)
            or (type(value) is float and not math.isfinite(value))):
        raise ValueError("预算须为非负有限数，每单位实耗秒数须大于零")
    return Fraction(str(value))


def _prefix_plan(options, cap):
    """保留不可被更便宜方案支配的支出。每处理一本才更新可用状态。"""
    if sum(book[-1][0] for book in options) <= cap:
        return [max(range(len(book)), key=lambda n: book[n][1]) for book in options]
    # 每个选项是 (累计成本, 累计新增)，含 (0,0)。每本最多九步。
    states = {0: (0, b"")}
    for book in options:
        best = {}
        for used, (points, path) in states.items():
            for n, (cost, gain) in enumerate(book):
                new = used + cost
                if new > cap:
                    break
                if new not in best or points + gain > best[new][0]:
                    best[new] = (points + gain, path, n)
        states = {}
        peak = -1
        for spent in sorted(best):
            value, path, n = best[spent]
            if value > peak:
                states[spent] = (value, path + bytes([n]))
                peak = value
    return states[max(states)][1]


def allocate_skills(catalog, **request):
    known = catalog.named("skill_upgrades")
    result = _allocate(known, **request)
    if result["stat"] != "防御":
        return result
    hearts = catalog.named("heart_routes")
    changes, alternative = {}, known.copy()
    for name in result["allocation"]:
        ref = hearts.get(name)
        if not ref or not ref.get("initial_conflict"):
            continue
        row = known[name]
        if (row["id"],row["base"]) != (ref["skill_id"],ref["apk_base"]):
            raise ValueError("心法来源版本与功法表不符，请同步数据")
        changes[name] = dict(apk=row["base"],guide=ref["initial"],picture=ref["picture"])
        alternative[name] = dict(row,base=ref["initial"])
    if changes:
        second = _allocate(alternative, **request)
        second["source"] = "仅用攻略图6初始值替换冲突项，费用及其他输入不变。"
        result.update(conflicts=changes, guide_scenario=second,
                      choice_changed=any(r["to_level"] != second["allocation"][k]["to_level"]
                                         for k,r in result["allocation"].items()))
    return result


def _allocate(known, *, skills, budget, stat, unit="raw", seconds_per_cost=None,
              rounding="decimal", level_id=None):
    """在同一预算下求最终属性增量最大、同增量花费最少的补修方案。

    skills 沿用 planner.skill_steps 的已学功法字典。target 为允许升到的上限。
    raw 比较旧包 _Cost 原值；seconds 按全局或逐本实测 seconds_per_cost 换算。
    """
    if __package__:
        from .planner import skill_steps
    else:
        from planner import skill_steps

    if stat == "修速":
        stat = "修炼速度"
    if not isinstance(stat, str) or stat not in _EFFECTS:
        raise ValueError("只比较攻击、防御或修炼速度中的一项")
    if level_id is not None and (type(level_id) is not int or not 1 <= level_id <= 141):
        raise ValueError("限境界编号 1 至 140 及金仙 1 阶准备（141）")
    if unit not in ("raw", "seconds") or rounding not in _MODES:
        raise ValueError("预算单位为 raw 或 seconds，取整为 decimal 或 float32")
    if not isinstance(skills, dict) or not skills or not all(isinstance(k, str) for k in skills):
        raise ValueError("须按功法名指定已学功法和当前重数")
    limit = _number(budget)
    if seconds_per_cost is not None:
        _number(seconds_per_cost, positive=True)

    books, seen = {}, set()
    for name in sorted(skills):
        info, row = skills[name], known.get(name)
        if not row or row["effect"] != _EFFECTS[stat] or row["id"] in seen:
            raise ValueError(f"功法不存在、属性不符或重复计入 {name}")
        seen.add(row["id"])
        allowed = {"level", "target", "root_percent", "book_id", "rounding", "seconds_per_cost"}
        if not isinstance(info, dict) or "level" not in info or info.keys() - allowed:
            raise ValueError(f"请核对已学功法字段与当前重数 {name}")
        if info.get("rounding", rounding) != rounding:
            raise ValueError("同一计划须使用同一取整情景")
        scale = info.get("seconds_per_cost", seconds_per_cost)
        if unit == "raw" and scale is not None:
            raise ValueError("已提供实耗秒数时请使用 seconds 单位")
        if unit == "seconds" and scale is None:
            raise ValueError(f"{name} 缺少实测 seconds_per_cost")
        rate = _number(scale, positive=True) if unit == "seconds" else Fraction(1)
        # 这里只取增量和原始费用。按 1:1 读取原值，实际单位换算统一在下方做，
        # 使已到目标的功法也能区分缺失书号、未知灵根与零增量。
        steps, issue = skill_steps(row, dict(info, rounding=rounding, seconds_per_cost=1))
        if issue:
            raise ValueError(f"{name} {issue}")
        if any(type(s["raw_cost"]) is not int or s["raw_cost"] <= 0 for s in steps):
            raise ValueError(f"{name} 缺少可比较的逐重费用")
        books[name] = (row, info, rate, steps)

    # 统一为整数计价，避免 0.1 + 0.2 之类的舍入误差挤掉恰好可行的方案。
    factor = math.lcm(limit.denominator, *(r.denominator for _, _, r, _ in books.values()))

    def display(ticks):
        return ticks // factor if ticks % factor == 0 else ticks / factor

    options = []
    for _, _, rate, steps in books.values():
        prefixes = [(0, 0)]
        for step in steps:
            prev_cost, prev_gain = prefixes[-1]
            prefixes.append((prev_cost + step["raw_cost"] * int(rate * factor),
                             prev_gain + step["gain"][stat]))
        options.append(prefixes)
    capacity = int(limit * factor)
    counts = _prefix_plan(options, capacity)

    allocation, selected = {}, []
    total, spent = dict.fromkeys(_MODES, 0), 0
    for (name, (row, info, rate, steps)), count in zip(books.items(), counts):
        gains, cost = dict.fromkeys(_MODES, 0), 0
        for step in steps[:count]:
            ticks = int(rate * factor) * step["raw_cost"]
            cost += ticks
            for key in _MODES:
                gains[key] += step["gain_scenarios"][key]
                total[key] += step["gain_scenarios"][key]
            selected.append(dict(name=name, level=step["level"], raw_cost=step["raw_cost"],
                                 cost=display(ticks), gain=step["gain"][stat],
                                 gain_scenarios=step["gain_scenarios"]))
        spent += cost
        allocation[name] = dict(skill_id=row["id"], book_id=info.get("book_id", row["item_id"]),
            from_level=info["level"], target=info.get("target", 10), to_level=info["level"] + count,
            root_percent=info.get("root_percent", 0) if row["root_flag"] else 0,
            spent=display(cost), gain=gains[rounding], gain_scenarios=gains)
    return dict(stat=stat, level_id=level_id, unit=unit, budget=budget, spent=display(spent),
                remaining=display(capacity - spent), gain=total[rounding], rounding=rounding,
                gain_scenarios=total, allocation=allocation, steps=selected,
                source="skill_upgrades / Android APK 1.1.6 · tablegongfa、tableitem",
                scope="仅比较已学功法的常驻新增，假设灵根不变且从当前重数起完整升级。"
                      "不计获取、运转、加速变动或在修进度。境界编号只限定范围，不证明功法可获取。"
                      "按所选取整情景优化，另一情景复算同一分配。步骤按书名列出，未优化中途收益。"
                      "raw 是原始费用，不直接换算为游戏年或现实秒。")
