"""Ordered combat effects, conditional on opportunities to select from this group."""
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
from math import comb, fsum, isfinite

if __package__:
    from .combat import priority_window, catalog_effect, ELEMENTS
else:
    from combat import priority_window, catalog_effect, ELEMENTS

MODES = ("cumulative", "weighted_prefix")


@lru_cache(maxsize=4096)
def _limited(n, p, cap):
    """E[min(Binomial(n,p),cap)] after all remaining entries fit in the prefix."""
    if cap >= n:
        return p*n
    return fsum(min(k, cap)*comb(n, k)*p**k*(1-p)**(n-k) for k in range(1, n+1))


def _estimate(probs, caps, horizons, mode, state_limit=100000):
    """Enumerate only saturated states. Aggregate tail marginals at their first entry."""
    totals = {n: [0.0]*len(caps) for n in horizons}
    states = {caps: 1.0}
    for elapsed in range(max(horizons)+1):
        if not states:
            break
        tail = defaultdict(float)
        next_states = defaultdict(float)
        for left, mass in states.items():
            if elapsed in totals:
                for i, rem in enumerate(left):
                    totals[elapsed][i] += (caps[i]-rem)*mass
            if elapsed == max(horizons):
                continue
            active = [p if rem else 0.0 for p, rem in zip(probs, left)]
            if round(fsum(active), 12) <= 1:
                # Once below the threshold, spending other effects can't change p_i.
                for i, rem in enumerate(left):
                    tail[i, rem] += mass
                continue
            for i, p in enumerate(priority_window(active)[mode]):
                if p:
                    after = left[:i]+(left[i]-1,)+left[i+1:]
                    next_states[after] += mass*p
                    if len(next_states) > state_limit:
                        raise ValueError("队列状态过多，请缩短比较期或减少出战数量")
        for (i, rem), mass in tail.items():
            for n in horizons:
                if n > elapsed:
                    expected = caps[i]-rem + (_limited(n-elapsed, probs[i], rem) if rem else 0)
                    totals[n][i] += mass*expected
        states = next_states
    result = {}
    for n, uses in totals.items():
        total = fsum(uses)
        if total > n+1e-8 or any(not -1e-9 <= u <= cap+1e-8 for u, cap in zip(uses, caps)):
            raise ArithmeticError("非法的期望触发数")
        result[str(n)] = {"uses": [round(u, 9) for u in uses], "total": round(total, 9),
                          "no_skill": round(max(0, n-total), 9)}
    return result


def _resolve(cat, order, attack, flat_source):
    effects = {(r["category"], r["id"]): r for r in cat.get("combat_effects")}
    study = {r["level"]: r for r in cat.get("spell_study")}
    seen, slots = set(), []
    for pos, item in enumerate(order, 1):
        if not isinstance(item, dict) or set(item)-{"id","category","chance_pct","max_triggers",
                                                   "study","rank","penetration","runes","flat_order"}:
            raise ValueError("不支持的队列项字段")
        category, code = item.get("category"), item.get("id")
        key = category, code
        if (category not in ("spell", "artifact") or type(code) is not int or
                key in seen or key not in effects):
            raise ValueError(f"不支持、重复或未知的出战项 {pos}")
        seen.add(key)
        row = effects[key]
        source = "combat_effects"
        chance = item.get("chance_pct", row["chance_pct"])
        cap = item.get("max_triggers", row["max_triggers"])
        runes = item.get("runes",{})
        if ("runes" in item and (category!="artifact" or not isinstance(runes,dict) or not runes
                                 or attack is None or "extra_triggers" in runes and "max_triggers" in item)):
            raise ValueError("器纹须指定攻击与战斗法宝，额外次数不得重复计入最终面板次数")
        if "flat_order" in item and (not runes or item["flat_order"] not in ("before","after")):
            raise ValueError("仅器纹情景支持 flat_order=before/after")
        if runes:
            source += "，器纹按输入情景"
            if "extra_triggers" in runes:
                cap = catalog_effect(row, runes=runes, flat_order=item.get("flat_order"),
                                     flat_source=flat_source).max_triggers
        damage_pct = 0
        if "study" in item:
            level = item["study"]
            if (category != "spell" or type(level) is not int or level not in study or
                    "chance_pct" in item or "max_triggers" in item):
                raise ValueError("精研只适用于普通法术，不与最终面板覆盖值混算")
            chance += study[level]["chance"]
            cap += study[level]["times"]
            damage_pct = study[level]["damage"]
            source = f"combat_effects + spell_study[{level}] 假定直接加百分点与次数"
        elif "chance_pct" in item or "max_triggers" in item:
            source += "，面板覆盖 " + ",".join(k for k in ("chance_pct","max_triggers") if k in item)
        if (type(chance) not in (int,float) or not 0 <= chance <= 100 or not isfinite(chance)
                or type(cap) is not int or not 1 <= cap <= 100):
            raise ValueError("触发率为 0–100 的百分数，次数为 1–100 的整数")
        slots.append(dict(original_position=pos, category=category, id=code, name=row["name"],
                          chance_pct=chance, max_triggers=cap, source=source))
        if runes:
            slots[-1].update(runes=runes,flat_order=item.get("flat_order"))
        if "rank" in item and (attack is None or type(item["rank"]) is not int or category != "spell"):
            raise ValueError("rank 仅供指定攻击后的法术重数使用")
        if attack is not None:
            ranks = [item["rank"]] if "rank" in item else range(1, len(row["flat_by_rank"])+1)
            values = [catalog_effect(row, rank=rank, bonus_pct=damage_pct,
                                     runes=runes,flat_order=item.get("flat_order"),
                                     flat_source=flat_source if category=="artifact" else None
                                     ).magnitude(attack) for rank in ranks]
            slots[-1].update(element=row["element"], rank=item.get("rank"),
                             raw_element_per_use=[min(values),max(values)])
    return slots


def _resist_bounds(order, slots, resist, attack):
    """All uses of the same element see the same enemy resistance in a scenario."""
    if resist is None:
        if any("penetration" in item for item in order):
            raise ValueError("穿透需要敌方 resist 情景")
        return
    if attack is None or not isinstance(resist,dict) or set(resist)-set(ELEMENTS):
        raise ValueError("须指定 attack 及六系中文名对应的抗性点数或区间")
    bounds = {}
    for element,value in resist.items():
        pair = [value,value] if type(value) is int else value
        if (not isinstance(pair,list) or len(pair)!=2 or any(type(v) is not int or v<0 for v in pair)
                or pair[0]>pair[1]):
            raise ValueError("抗性使用非负整数或 [下限,上限]")
        bounds[element] = pair
    for item,slot in zip(order,slots):
        element = slot["element"]
        if element not in bounds:
            raise ValueError(f"缺少{element}抗，不能假定为零")
        penetration = item.get("penetration",0)
        if type(penetration) is not int or penetration<0:
            raise ValueError("穿透使用非负整数点")
        slot.update(resist=bounds[element],penetration=penetration)


def _effective_range(slots, weights):
    """Exact extrema of the signed, paired expectation over independent elemental boxes.

    For given resistances each term is monotone in raw damage. After selecting
    the appropriate rank endpoint per sign, the sum is piecewise linear in R.
    Both interior bends (pierce and pierce + raw) matter for a difference.
    """
    def bound(upper):
        by_element = defaultdict(list)
        limits = {}
        for row,w in zip(slots, weights):
            if w:
                el = row["element"]
                limits[el] = row["resist"]
                raw = row["raw_element_per_use"][int(upper == (w>0))]
                by_element[el].append((w,raw,row["penetration"]))
        extrema = []
        for el,terms in by_element.items():
            low, high = limits[el]
            points = {low,high}
            points.update(x for _,d,p in terms for x in (p,p+d) if low<x<high)
            values = (fsum(w*max(0,d-max(0,r-p)) for w,d,p in terms) for r in points)
            extrema.append((max if upper else min)(values))
        return round(fsum(extrema),3)
    return [bound(False),bound(True)]


def _project(slots, turns):
    p = tuple(x["chance_pct"]/100 for x in slots)
    caps = tuple(x["max_triggers"] for x in slots)
    first = priority_window(p)
    return dict(order=[r["original_position"] for r in slots],
                blocked_first=[r["name"] for r, q in zip(slots, first["weighted_prefix"])
                               if not q and r["chance_pct"]],
                models={m: {"first": first[m], "horizons": _estimate(p, caps, turns, m)}
                        for m in MODES})


def _element_range(slots, weights):
    # Deal with a negative weight before summing. Both plans use the SAME ranks.
    terms = [[w*x for x in r["raw_element_per_use"]] for w,r in zip(weights, slots)]
    return [round(fsum(map(bound, terms)), 3) for bound in (min,max)]


def _signature(slots):
    """A prefix of mass <=1 stays inside the window even after uses are spent."""
    total = 0
    for start, row in enumerate(slots):
        total = round(total+row["chance_pct"]/100,12)
        if total > 1:
            return tuple(r["original_position"] for r in slots[start:])
    return ()


def _changes(current, alt, slots):
    changes = {}
    for mode in MODES:
        changes[mode] = {}
        for n, a in current["models"][mode]["horizons"].items():
            b = alt["models"][mode]["horizons"][n]
            by_pos = dict(zip(alt["order"], b["uses"]))
            delta = [round(by_pos[i]-u, 9) for i, u in enumerate(a["uses"], 1)]
            entry = {"total": round(b["total"]-a["total"], 9), "uses_by_original_position":delta}
            if "raw_element_per_use" in slots[0]:
                entry["raw_element_delta"] = _element_range(slots, delta)
            if "resist" in slots[0]:
                entry["effective_element_delta"] = _effective_range(slots, delta)
            changes[mode][n] = entry
    return changes


def _best_swap(slots, turns, current, positions):
    """Compare the no-change plan to every allowed single exchange. Prefer no change on ties."""
    if (not isinstance(positions,list) or not 2 <= len(positions) <= 12 or
            any(type(i) is not int or not 1 <= i <= len(slots) for i in positions) or
            len(set(positions)) != len(positions)):
        raise ValueError("swap_positions 须为 2–12 个互异的原位置编号")
    seen = {_signature(slots)}
    metric = "effective_element_delta" if "resist" in slots[0] else "raw_element_delta"
    best, score, pair = current, 0, []
    for i,j in combinations(sorted(positions),2):
        candidate = slots.copy()
        candidate[i-1], candidate[j-1] = candidate[j-1], candidate[i-1]
        key = _signature(candidate)
        if key in seen:
            continue
        seen.add(key)
        projection = _project(candidate, turns)
        changes = _changes(current, projection, slots)
        worst = min(entry[metric][0] for model in changes.values() for entry in model.values())
        if worst > score:
            best, score, pair = projection, worst, [i,j]
    info = {"selected_pair":pair, "minimum_gain":score, "positions":positions,
            "plans_including_original":1+comb(len(positions),2), "distinct_windows":len(seen),
            "metric":metric,
            "objective":"在允许的单次互换和原排法中，取两种模型、所填出手期及同重数配对下的"
                        "最低期望元素增量最大者。同分优先原排法。"
                        +("按指定抗性和穿透。" if "resist" in slots[0] else "仅限抗性前。")+"不保证实战提升。"}
    return best, info


def compare_queue(cat, order, turns=(5, 20), alternative=None, attack=None, flat_source=None,
                  swap_positions=None, resist=None):
    """Use 1-based permutations. The two outputs use their own displayed order."""
    if not isinstance(order, list) or not 1 <= len(order) <= 40:
        raise ValueError("需要 1–40 个出战项")
    if (not isinstance(turns, (tuple,list)) or not turns or
            any(type(n) is not int or not 1 <= n <= 50 for n in turns) or len(set(turns)) != len(turns)):
        raise ValueError("有效出手机会限 1–50 个，不可重复")
    if attack is not None and (type(attack) is not int or attack < 0):
        raise ValueError("攻击须为非负整数")
    if flat_source not in (None, "table", "description") or (flat_source and attack is None):
        raise ValueError("需先填写 attack，再指定 table 或 description")
    slots = _resolve(cat, order, attack, flat_source)
    _resist_bounds(order,slots,resist,attack)
    if alternative is not None and (not isinstance(alternative, list) or
            any(type(n) is not int for n in alternative) or sorted(alternative) != list(range(1,len(slots)+1))):
        raise ValueError("alternative 必须为从 1 开始的完整原位置排列")
    result = {"slots": slots, "current": _project(slots, turns),
              "scope": "给定普通法术与战斗法宝组的有效出手机会，每次至多触发一项，耗尽退出。"
                       "无冷却、额外条件或中断。秘术、本命、妖宠和实际战斗时长未建模。"
                       "first 是首手机率（0–1），uses 是按该方案顺序的期望次数。"
                       "两种门槛分配均为假设，不能当作实战胜率。",
              "source": "combat_apk_rules.priority_and_runes，combat_effects，spell_study"}
    if swap_positions is not None:
        if alternative is not None or attack is None:
            raise ValueError("自动互换须提供 attack，且不能同时指定 alternative")
        result["alternative"], result["search"] = _best_swap(slots, turns, result["current"], swap_positions)
    elif alternative is not None:
        result["alternative"] = _project([slots[i-1] for i in alternative], turns)
    if "alternative" in result:
        result["changes"] = _changes(result["current"], result["alternative"], slots)
    if attack is not None:
        result.update(attack=attack, flat_source=flat_source,
                      damage_scope="精研伤害按整体增幅假设，器纹仅按输入。未计物理、暴击、命中、减伤和敌方生命。"
                                   "未知重数遍历旧包，各方案共用同一重数。"
                                   +("仅估旧包抗性前元素量。" if resist is None else
                                     "抗后按 max(0,元素量−max(0,抗性−穿透)) 假设，未填穿透按0；"
                                     "双方方案和同系各项共享同一抗性，各系区间独立。"))
        for key in ("current","alternative"):
            if key not in result:
                continue
            ordered = [slots[i-1] for i in result[key]["order"]]
            for model in result[key]["models"].values():
                for entry in model["horizons"].values():
                    entry["raw_element"] = _element_range(ordered, entry["uses"])
                    if resist is not None:
                        entry["effective_element"] = _effective_range(ordered,entry["uses"])
    return result
