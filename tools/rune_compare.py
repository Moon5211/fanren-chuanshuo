"""Paired, conditional queue projections for one combat artifact's entered runes."""
from itertools import product
from math import isfinite

if __package__:
    from .combat import ELEMENTS
    from .skill_queue import MODES, _effective_range, compare_queue
else:
    from combat import ELEMENTS
    from skill_queue import MODES, _effective_range, compare_queue


def _kind(code):
    if code == 19:
        return "发动概率提高", None, "chance"
    if code == 20:
        return "发动次数提高", None, "extra_triggers"
    if 13 <= code <= 18:
        element = ELEMENTS[code-13]
        return element+"伤害提高固定", element, "extra_element_flat"
    if 21 <= code <= 26:
        element = ELEMENTS[code-21]
        return "无视"+element+"抗", element, "penetration"
    element = ELEMENTS[code-27]
    return element+"伤害提高百分比", element, "element_bonus_pct"


def _variants(choice, types, target):
    entries = choice.get("runes")
    if not isinstance(entries, list) or not entries:
        raise ValueError("每个方案至少需要一项器纹")
    applied, skipped, effects, seen = [], [], {}, set()
    for item in entries:
        if not isinstance(item, dict) or set(item) != {"type_id", "value"}:
            raise ValueError("每条器纹只填 type_id 和实际增量 value")
        code, value = item["type_id"], item["value"]
        if type(code) is not int or not 13 <= code <= 32 or code not in types or code in seen:
            raise ValueError("需要 13–32 的不同器纹类型，不填器纹等级或重复类型")
        seen.add(code)
        label, element, key = _kind(code)
        if types[code]["name"] != label:
            raise ValueError(f"gear_runes 类型 {code} 与已核对名称不符")
        if not (type(value) is int and value > 0 or
                code == 19 and type(value) is float and isfinite(value) and value > 0):
            raise ValueError("器纹增量用正整数，概率可填正小数，百分比按百分数填")
        rune = dict(item, name=label)
        if element and target["element"] != element:
            skipped.append(dict(rune, reason="与法宝元素不同，未计入该件或其他格"))
        else:
            applied.append(rune)
            effects[key] = value

    mixed = "extra_element_flat" in effects and "element_bonus_pct" in effects
    ordering = choice.get("flat_order")
    if ordering is not None and (not mixed or ordering not in ("before", "after")):
        raise ValueError("仅同系固定与百分比共存时可指定 flat_order=before 或 after")
    orders = ("before", "after") if mixed and ordering is None else (ordering,)
    chance, penetration = effects.pop("chance", None), effects.pop("penetration", None)
    probability = target["chance_pct"]
    rates = [("unchanged", probability)]
    if chance is not None:
        rates = [("points", probability + chance), ("relative", probability * (1 + chance/100))]
    for (rate_mode, rate), flat in product(rates, orders):
        params = {}
        if effects:
            params["runes"] = effects
        if penetration is not None:
            params["penetration"] = penetration
        if flat is not None:
            params["flat_order"] = flat
        if chance is not None:
            if not isfinite(rate):
                raise ValueError("概率情景超出可计算范围")
            params["chance_pct"] = min(100, round(rate, 12))
        yield dict(name=choice["name"], applied=applied, skipped=skipped, flat_order=flat,
                   chance_model=rate_mode, chance_before_cap_pct=round(rate, 12),
                   chance_capped=rate > 100), params


def _project(base, other, idx):
    """Use shared ranks for unchanged slots and one common resistance per element."""
    slots = base["slots"]
    old, new = slots[idx], other["slots"][idx]
    pair = [new, old]
    # Both sides have a single fixed raw amount for an artifact. Unknown spell
    # ranks in the remaining slots must be paired BEFORE finding extrema.
    if any(row["raw_element_per_use"][0] != row["raw_element_per_use"][1] for row in pair):
        raise ValueError("战斗法宝单次基础伤害不唯一，需先核实相同档位")
    rest = slots[:idx] + slots[idx+1:]
    result = dict(chance_pct=new["chance_pct"], max_triggers=new["max_triggers"],
                  penetration=new["penetration"], raw_element_per_use=new["raw_element_per_use"][0],
                  effective_element_per_use=_effective_range([new],[1]),
                  element_delta_per_use=_effective_range(pair,[1,-1]), models={})
    for mode in MODES:
        before = base["current"]["models"][mode]
        after = other["current"]["models"][mode]
        horizons = {}
        for n, row in after["horizons"].items():
            previous = before["horizons"][n]["uses"]
            uses = row["uses"]
            delta = [round(y-x, 9) for x,y in zip(previous, uses, strict=True)]
            rest_weights = delta[:idx] + delta[idx+1:]
            target_weights = [uses[idx], -previous[idx]]
            # Combine terms before optimizing: adding target and other extrema
            # would incorrectly allow different resistances for the same element.
            horizons[n] = dict(target_uses=uses[idx], target_uses_delta=delta[idx],
                uses_delta_by_position=delta, queue_uses=row["total"],
                target_effective_element=_effective_range([new], [uses[idx]]),
                target_element_delta=_effective_range(pair, target_weights),
                other_element_delta=_effective_range(rest, rest_weights),
                queue_effective_element=row["effective_element"],
                queue_element_delta=_effective_range(pair+rest, target_weights+rest_weights))
        result["models"][mode] = dict(first_probability=after["first"][idx], horizons=horizons)
    return result


def compare_runes(cat, *, order, position, attack, resist, choices, turns=(5,20), flat_source=None):
    """Use one-based positions. The target item starts at its unrune'd APK stats."""
    if not isinstance(order, list) or type(position) is not int or not 1 <= position <= len(order):
        raise ValueError("position 需指向从 1 开始的出战格")
    idx = position-1
    item = order[idx]
    if not isinstance(item, dict) or set(item) != {"category","id"} or item.get("category") != "artifact":
        raise ValueError("目标格须为未装器纹的战斗法宝，仅填 category 和 id，避免再叠加最终面板")
    if attack is None or not isinstance(resist,dict) or not resist:
        raise ValueError("须提供 attack 和出战元素对应的 resist 情景")
    if not isinstance(choices, list) or not choices:
        raise ValueError("至少填写一组待比较的器纹")
    rows = cat.get("gear_runes")
    types = {r["type_id"]:r for r in rows}
    if len(types) != len(rows):
        raise ValueError("器纹类型编号不唯一")
    options = dict(attack=attack, turns=turns, resist=resist, flat_source=flat_source)
    base = compare_queue(cat, order, **options)
    slot = base["slots"][idx]
    results, names = [], set()
    for choice in choices:
        if (not isinstance(choice,dict) or choice.keys()-{"name","runes","flat_order"}
                or not isinstance(choice.get("name"),str) or not choice["name"].strip()
                or choice["name"].strip() in names):
            raise ValueError("器纹方案需非空且不同的名称，字段限 name、runes、flat_order")
        names.add(choice["name"].strip())
        for variant, params in _variants(choice, types, slot):
            if params:
                alt = order.copy()
                alt[idx] = dict(item, **params)
                other = compare_queue(cat, alt, **options)
            else:
                other = base
            results.append(dict(variant, **_project(base, other, idx)))
    return dict(position=position, attack=attack, flat_source=flat_source, slots=base["slots"],
                baseline=_project(base, base, idx), plans=results,
                source=[base["source"],"gear_runes / Android APK 1.1.6 tableqiwen，增量由使用者提供"],
                scope=[base["scope"],base["damage_scope"],
                       "19按加百分点和相对增幅分列，单格概率超100%按100%情景。20增加次数。同系穿透只作用本法宝，异系未计。",
                       "同系固定与百分比并存时 before 先加固定、after 后加固定。未指定顺序则两种均列。",
                       "各方案以同一队列无器纹目标格为基准。净变化按同一重数、同一抗性联算，含其他格触发变化。"
                       "目标与其他格的各自极值未必同时出现，不相加。均为条件期望，不推定词条能共存或可实战达成。"])
