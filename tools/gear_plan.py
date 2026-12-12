"""已装战斗法宝的多材料精炼选择。仅需 Catalog 的 gear_refinement 分片。"""
from collections import Counter

if __package__:
    from .decision_data import APK
    from .gear_links import gear_budget
else:
    from decision_data import APK
    from gear_links import gear_budget


GAINS = {"flat": "flat_gain_config", "description": "flat_gain_description"}


def _requirements(row):
    """兼容仅在目标物品上列佩用境界的早期导出。"""
    step = row["step"]
    result = {k:step.get(k) for k in ("id", "qi_raw", "lu_raw", "lu2_raw", "mixer_name", "furnace_name",
                                      "furnace_item_id")}
    result.update(item_id=row["item_id"], wear_level_id=step.get("wear_level_id", row["level_id"]),
                  wear_realm=step.get("wear_realm", row["realm"]))
    return result


def _paths(gear, item_id, level_id, stock, field):
    """从原物品逐步延伸。中间任一步不可达，后续档位均不可选。"""
    current = gear[item_id]
    cap = current.get("step", {}).get("cap")
    rows = [current]
    choices = [dict(gain=0, cost={}, steps=[])]
    status = dict(item_id=item_id, name=current["name"], quality=current["quality"], cap=cap)
    warnings = []
    if current["level_id"] > level_id:
        warnings.append(f"{current['name']} 的佩用境界高于输入境界，请复核已装状态。")

    while True:
        prev = rows[-1]
        key = prev.get("next_item_id")
        if cap is not None and prev["quality"] >= cap:
            reason = "capped"
            break
        if key is None:
            reason = "no_next"
            break
        target = gear.get(key)
        step = target.get("step", {}) if target else {}
        cost = step.get("cost")
        limit = step.get("cap")
        if (not target or step.get("table") != "tablejinglian"
                or step.get("previous_item_id") != prev["item_id"]
                or target.get("family_id") != prev.get("family_id")
                or target.get("quality") != prev["quality"] + 1
                or type(limit) is not int or limit < target["quality"] or cap is not None and limit != cap
                or type(target.get("level_id")) is not int or target["level_id"] < 1
                or step.get("wear_level_id", target["level_id"]) != target["level_id"]
                or not isinstance(cost, dict) or not cost or any(type(n) is not int or n <= 0 for n in cost.values())
                or any(type(target.get(label)) is not int for label in ("flat_config", "flat_description"))):
            reason = "unverified"
            warnings.append(f"{prev['name']} 的下级配置不完整或前置、上限不符，后续未参与计算。")
            break
        cap = limit
        rows.append(target)
        # 只给预算函数本件已验证的路径，避免为每个候选反复建立整个物品索引。
        quote = gear_budget({"gear_refinement": rows, "gear_equipment": []}, item_id, key, stock)
        gain = quote[field]
        req = _requirements(target)
        if len(rows) == 2:
            status.update(cap=cap, target_item_id=key, target_name=target["name"],
                          required_level_id=req["wear_level_id"], realm=req["wear_realm"],
                          cost=quote["cost"], missing=quote["missing"],
                          unreported=sorted(set(cost)-stock.keys()), level_ok=req["wear_level_id"] <= level_id,
                          gain=gain, flat_gain_config=quote["flat_gain_config"],
                          flat_gain_description=quote["flat_gain_description"],
                          requirements=req)
        if req["wear_level_id"] > level_id:
            reason = "level_blocked"
            break
        if quote["missing"]:
            reason = "missing_materials"
            break
        choices.append(dict(start_item_id=item_id, start_name=current["name"], target_item_id=key,
                            target_name=target["name"], required_level_id=req["wear_level_id"], realm=req["wear_realm"],
                            cost=quote["cost"], steps=quote["steps"], gain=gain,
                            flat_gain_config=quote["flat_gain_config"],
                            flat_gain_description=quote["flat_gain_description"]))
    status["status"] = "ready" if len(choices) > 1 else reason
    status["reachable_item_id"] = choices[-1].get("target_item_id", item_id)
    status["stop_reason"] = reason
    if any(row["flat_config"] != row["flat_description"] for row in rows):
        warnings.append(f"{current['name']} 的精炼路径存在固定值分歧，配置和物品描述分别列出。")
    if reason == "no_next":
        warnings.append(f"{rows[-1]['name']} 未列下一档，无法据此确认品级上限。")
    return choices, status, warnings


def _choose(groups, stock):
    """Exact multiple-choice knapsack with sparse remaining-inventory states.

    Two materials with identical use in every option share the smaller capacity.
    Unusable surplus beyond all remaining paths is irrelevant to every continuation.
    Each state keeps the best prefix, with ties resolved independently of iteration order.
    """
    materials = sorted({m for group in groups for option in group for m in option["cost"]})
    columns = {}
    for name in materials:
        uses = tuple(tuple(o["cost"].get(name, 0) for o in group) for group in groups)
        if stock[name] < sum(row[-1] for row in uses):
            columns[uses] = min(columns.get(uses, stock[name]), stock[name])
    remaining_max = tuple(sum(row[-1] for row in uses) for uses in columns)
    states = {tuple(columns.values()): (0, 0, 0, ())}
    for i, group in enumerate(groups):
        options = [(tuple(uses[i][j] for uses in columns), o["gain"], sum(o["cost"].values()), j)
                   for j, o in enumerate(group)]
        remaining_max = tuple(n-used for n, used in zip(remaining_max, options[-1][0]))
        next_states = {}
        for balance, (gain, expense, steps, path) in states.items():
            for cost, delta, count, j in options:
                if any(n > left for n, left in zip(cost, balance)):
                    break  # candidates are nested prefixes, all expenditures positive
                after = tuple(min(left-n, limit) for left, n, limit in zip(balance, cost, remaining_max))
                score = (gain+delta, expense-count, steps-j, path+(j,))
                if after not in next_states or score > next_states[after]:
                    next_states[after] = score
        states = next_states
    return max(states.values())[-1]


def optimize_gear(sections, equipped, level_id, inventory, *, mode="flat"):
    """精确比较各件可达的所有档位组合。库存按材料名传入，等级使用 tablelevel._level。"""
    if not isinstance(mode, str) or mode not in GAINS:
        raise ValueError("mode 仅支持 flat 或 description")
    if type(level_id) is not int or level_id < 1:
        raise ValueError("境界 ID 须为正整数")
    if (not isinstance(equipped, (list, tuple)) or not equipped
            or any(type(k) is not int or k <= 0 for k in equipped) or len(set(equipped)) != len(equipped)):
        raise ValueError("已装法宝须为非空且不重复的物品 ID 列表")
    stock = {} if inventory is None else inventory
    if not isinstance(stock, dict) or any(not isinstance(k, str) or not k.strip() or type(n) is not int or n < 0
                                          for k, n in stock.items()):
        raise ValueError("材料库存须按名称提供非负整数")
    records = sections.get("gear_refinement")
    if not records:
        raise ValueError("缺少战斗法宝精炼配置")
    gear = {r["item_id"]:r for r in records}
    if len(gear) != len(records) or any(k not in gear or gear[k].get("item_type") != 26 for k in equipped):
        raise ValueError("法宝配置 ID 重复或包含未知战斗法宝")
    groups, next_steps = [], []
    warnings = ["未提供炼器师和炼器炉状态。请逐步核对称号与炉具，佩用境界不代表可以精炼。"]
    if not stock:
        warnings.append("未提供材料库存，按无可用材料计算。")
    for item in equipped:
        group, status, notes = _paths(gear, item, level_id, stock, GAINS[mode])
        groups.append(group)
        next_steps.append(status)
        warnings.extend(notes)
    selected = _choose(groups, stock)
    plan = [group[index] for group, index in zip(groups, selected) if index]
    cost = Counter()
    for action in plan:
        cost.update(action["cost"])
        action["requirements"] = [_requirements(gear[item]) for item in action["steps"]]
    gains = {field:sum(r[field] for r in plan) for field in GAINS.values()}
    return dict(source=APK, mode=mode, level_id=level_id, exact=True, gain=gains[GAINS[mode]], **gains,
                paths_verified=all(r["stop_reason"] not in ("unverified", "no_next") for r in next_steps),
                cost=dict(cost), remaining={k:n-cost[k] for k,n in stock.items()},
                plan=plan, next_steps=next_steps, unconfirmed=warnings,
                scope="按已装法宝各发动一次，仅比较固定部分增量。flat 取配置，description 取物品描述。"
                      "在可核实路径内，按每档均可佩用且一次成功计算，仅扣精炼表材料。未列材料按零，单件下一步按分配前库存。"
                      "同分优先材料总件数少、步骤少、输入靠前的法宝。未折算触发、器纹、抗性或实际战斗收益。")
