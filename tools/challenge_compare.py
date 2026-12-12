"""Single-opponent projections for bare, attack-symbol and defense-symbol plans."""
if __package__:
    from .encounter_budget import encounter_budget, _one
    from .skill_queue import compare_queue
else:
    from encounter_budget import encounter_budget, _one
    from skill_queue import compare_queue


def _symbols(cat, choices):
    if not isinstance(choices, (tuple, list)) or not choices:
        raise ValueError("talismans 需要至少一张待比较的攻符或防符，填写全名或物品 ID")
    seen, result = set(), []
    for choice in choices:
        if type(choice) not in (int, str):
            raise ValueError("仅接受攻防符全名或物品 ID")
        key = "name" if type(choice) is str else "item_id"
        buff = _one(cat, "talisman_stat_buffs", key, choice)
        code = buff["item_id"]
        if buff["stat"] not in ("攻击", "防御") or code in seen:
            raise ValueError("请分别填写不同的单张攻符或防符")
        seen.add(code)
        recipe = _one(cat, "craft_recipes", "item_id", code)
        raw = _one(cat, "talisman_items", "_itemid", code)
        slots = {raw[f"ingredient{i}_name"]:raw[f"_needitemnum{i}"] for i in (1, 2, 3)}
        if (recipe["kind"] != "talisman" or recipe["item_confirmed"] is not True
                or any(buff[k] != recipe[k] for k in ("name", "formula_id", "ink"))
                or (buff["formula_id"], buff["name"], buff["ink"]) !=
                   (raw["_ID"], raw["product_name"], raw["_Mo"])
                or recipe["ingredients"] != slots or len(slots) != 3
                or any(type(q) is not int or q <= 0 for q in (*slots.values(), buff["ink"], buff["points"]))):
            raise ValueError("符方材料、灵墨或成品关联不一致 " + buff["name"])
        result.append((buff, recipe))
    return result


def _queue_plan(cat, queue, budget):
    # Both physical and elemental projections use the very same action count.
    # Elemental estimates already include trigger caps and non-triggering actions.
    low, high = budget["actions"]
    turns = [low] if low == high else [low, high]
    result = compare_queue(cat, attack=budget["panel"]["attack"], turns=turns, **queue)
    base = budget["outgoing"]["capacity"]
    enemy = budget["enemy"]["hp"]
    models = {}
    for mode, projection in result["current"]["models"].items():
        by_turns = projection["horizons"]
        effective = [by_turns[str(n)]["effective_element"][i] for i, n in enumerate((low, high))]
        combined = [round(x+y, 3) for x, y in zip(base, effective)]
        gap = (None if enemy is None else
               [max(0, round(enemy[i] - combined[1-i], 3)) for i in (0, 1)])
        models[mode] = dict(horizons=by_turns, expected_element=effective,
                            capacity_at_mean_element=combined, gap_at_mean_element=gap)
    return dict(attack=result["attack"], slots=result["slots"], models=models,
                source=result["source"], scope=[result["scope"], result["damage_scope"]])


def challenge_compare(cat, *, encounter, talismans, queue=None):
    """Compare mutually exclusive talismans; all input panel stats exclude them.

    Use encounter.actions for the number of eligible landed opportunities.
    queue accepts order, resist and optionally flat_source. All output ranges
    combining elemental expectations are conditional budgets, never roll bounds.
    """
    if not isinstance(encounter, dict) or "defense_talismans" in encounter:
        raise ValueError("encounter 只填未计待比较符的单个目标情景，符箓统一填 talismans")
    choices = _symbols(cat, talismans)
    if encounter.get("player_damage") is not None and any(b["stat"] == "攻击" for b, _ in choices):
        raise ValueError("已有实测物理伤害 player_damage 不可外推攻符增伤，请改用攻击和敌防情景")
    if queue is not None:
        if (not isinstance(queue, dict) or queue.keys() - {"order", "resist", "flat_source"}
                or not queue.get("order") or not queue.get("resist")):
            raise ValueError("queue 须填 order、resist，可选 flat_source。攻击与有效出手次数由 encounter 提供")
        if encounter.get("skill_bonus") is not None:
            raise ValueError("队列元素量不能与手填 skill_bonus 重复计算")
    defense_ids = [buff["item_id"] for buff, _ in choices if buff["stat"] == "防御"]
    try:
        base = encounter_budget(cat, **encounter, defense_talismans=defense_ids)
    except TypeError as exc:
        raise ValueError("请核对 encounter 字段，须含 attack、defense、hp、actions") from exc
    if base["target"]["npc_id"] is None and base["target"]["kind"]!="npc_lord":
        raise ValueError("需先确定唯一对手：" + "、".join(base["missing"]))
    guard = base["guard_comparison"]
    result = {k:base[k] for k in ("target", "entry", "reference", "enemy", "enemy_sources",
                                  "actions", "enemy_hits", "win_probability")}
    result["missing"] = [m for m in base["missing"] if m != "防符在本玩法是否生效、剩余时效"
                         and not (queue is not None and m == "技能额外净伤未计")]
    result["missing"].append("符箓在当前玩法是否生效、能否覆盖该阶段")
    result["scope"] = [*base["scope"][:-1],
        "无符也代表未生效。其余各项单张全程有效，攻防均以未计本符的面板起算，不比较叠加或最优方案。",
        "配方为一次制作耗材及灵墨，未计成功率、库存、领取或重复制作。各方案独立，不合计成本。",
        "固定有效出手、承伤次数和手填摊销净伤。未模拟先后手变化、提前击杀、血量继承及符箓到期。"]
    result["plans"] = []
    result["guard_scope"] = guard["scope"] if guard else None
    indexes = {s["talisman"]["item_id"]:i for i, s in enumerate(base["survival"]) if s["talisman"]}
    queues = {}
    for buff, recipe in [(None, None), *choices]:
        # Defense alternatives are already resolved by encounter_budget, in point order.
        # Attack changes the panel, so both outgoing damage and the queue need re-evaluation.
        budget, index = base, 0
        if buff and buff["stat"] == "攻击":
            args = dict(encounter, attack=encounter["attack"] + buff["points"])
            budget = encounter_budget(cat, **args)
        elif buff:
            index = indexes[buff["item_id"]]
        survival = budget["survival"][index]
        panel = dict(budget["panel"], defense=survival["defense"])
        row = dict(panel=panel, talisman=buff, recipe=recipe, outgoing=budget["outgoing"],
                   survival=survival, queue_models=None, guard_candidates=[])
        if guard:
            row["guard_candidates"] = [dict(c, survival=c["survival"][index]) for c in guard["candidates"]]
        if queue is not None:
            attack = panel["attack"]
            if attack not in queues:
                queues[attack] = _queue_plan(cat, queue, budget)
            q = queues[attack]
            row.update(queue_attack=q["attack"], queue_slots=q["slots"], queue_models=q["models"])
        result["plans"].append(row)
    if queue is not None:
        first = queues[encounter["attack"]]
        result["queue_source"] = first["source"]
        result["scope"].extend([*first["scope"],
            "同一有效出手假设物理与元素相加。outgoing 只含物理和另填的妖宠净伤，不含队列元素。"
            "按两种触发假设分别将抗后元素期望总量加一次。区间取出手数、重数、抗性等情景端点。",
            "gap_at_mean_element 以元素期望估算缺口，不是缺口的期望值、随机伤害上下限或通关保证。"])
    return result
