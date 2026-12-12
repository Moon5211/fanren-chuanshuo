"""Conditional, single-target budgets from the public decision shards.

An action is a landed player attack. Extra damage is amortized over *those*
actions, including zeroes. Incoming hits have a separate count. These budgets
do not select a combat timeline, a victory probability, or a wave order.
"""
if __package__:
    from .combat import observed_physical_bounds
else:
    from combat import observed_physical_bounds


def _integer(value, field, low=0, high=None):
    if type(value) is not int or value < low or high is not None and value > high:
        raise ValueError(f"{field} 超出范围或不是整数")
    return value


def _bounds(value, field, low=0, high=None):
    if type(value) is int:
        value = (value, value)
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{field} 需要整数或 [下界, 上界]")
    left = _integer(value[0], field, low, high)
    return [left, _integer(value[1], field, left, high)]


def _one(cat, group, key, value):
    matches = [r for r in cat.get(group) if r[key] == value]
    if len(matches) != 1:
        raise ValueError(f"{group} 无法唯一确定 {key}={value}")
    return matches[0]


def _identify(cat, map_id, task_id, npc_id, level_id, cleared_map_ids, npc_lord=None):
    if sum(v is not None for v in (map_id, task_id, npc_lord)) != 1:
        raise ValueError("只填普通分域 map_id、功德任务 task_id、初始界主 npc_lord 之一")
    if level_id is not None:
        _integer(level_id, "level_id", 1, 141)
    if npc_id is not None:
        _integer(npc_id, "npc_id", 1)
    entry = dict(level_id=level_id, unlocked=None)
    if npc_lord is not None:
        if (not isinstance(npc_lord,str) or not npc_lord.strip()
                or npc_id is not None or cleared_map_ids is not None):
            raise ValueError("npc_lord 仅填初始NPC界主的地图全名，不引用分域、其他对手或玩家")
        # The office is the guide's unit of observation. No single template
        # in _personchanllenge has been established as the final opponent.
        office = _one(cat,"world_offices","name",npc_lord+"界主")
        alt = office.get("alternate_15")
        if (office["slot"] != "界主" or office["map"] != npc_lord
                or office["source_image"] != 16 or not alt):
            raise ValueError("缺少同地图的两份界主参考")
        candidates = [dict(source_image=i, attack=_integer(row["attack_reference"],"界主攻击",1),
                           hp=_integer(row["hp_reference"],"界主生命",1))
                      for i,row in ((15,alt),(16,office))]
        if candidates[0]["hp"] != candidates[1]["hp"]:
            raise ValueError("两图的界主血量不同，不能合并成同一目标")
        target = dict(kind="npc_lord",map=npc_lord,slot="界主",npc_id=None,name=office["name"],
                      scope="仅初始NPC界主。玩家在位时不适用。击败与争夺进度分别判断。")
        ref = dict(attack=sorted(c["attack"] for c in candidates),hp=office["hp_reference"],
                   defense=None,candidates=candidates,source_map_16=office["source_map"],
                   scope="图15与图16作者推算。按末位攻击及图示血量同属目标阶段试算。"
                         "车轮战前置消耗、血量涵盖范围和剩余出手机会需另核。")
        return target,entry,ref
    if map_id is not None:
        guard = _one(cat, "region_guards", "map_id", _integer(map_id, "map_id", 1))
        if npc_id is not None and npc_id != guard["boss_npc_id"]:
            raise ValueError("普通分域只接受该域守关王，不把其攻击套给同域模板")
        prior = guard["prerequisite_raw"]
        if cleared_map_ids is not None:
            if not isinstance(cleared_map_ids, (list, tuple)):
                raise ValueError("cleared_map_ids 需为已通关分域编号列表")
            cleared_map_ids = {_integer(i, "cleared_map_ids", 1) for i in cleared_map_ids}
        entry.update(prerequisite_id=prior, prerequisite_name=guard["prerequisite_name"],
                     prerequisite_cleared=None if cleared_map_ids is None else prior in cleared_map_ids)
        target = dict(kind="guard", map_id=map_id, area=guard["name"], npc_id=guard["boss_npc_id"],
                      name=guard["boss"], scope="只算守关王阶段。其他模板和波次未计。")
        reference = dict(attack=guard["attack_reference"], hp=guard["hp"], defense=guard["defense"],
                         source_image=guard["source_image"], scope=guard["confidence"])
        return target, entry, reference

    if cleared_map_ids is not None:
        raise ValueError("功德任务不能套用普通分域的通关条件")
    task = _one(cat, "merit_routes", "task_id", _integer(task_id, "task_id", 1))
    need = task["need_level_raw"]
    entry.update(need_level_raw=need, level_name=task["level_name"], zhen_level_raw=task["zhen_level_raw"],
                 meets_level=None if not need or level_id is None else level_id >= need)
    ids = task["npc_ids"]
    if npc_id is not None and npc_id not in ids:
        raise ValueError("对手不属于所选功德任务")
    if len(ids) == 1:
        npc_id = ids[0]
    name = None
    if npc_id is not None:
        # Names and sorted IDs in merit_routes are separate lists. Do not zip them.
        matches = [r for r in cat.get("merit_opponents")
                   if r["task_id"] == task_id and r["npc_id"] == npc_id]
        if len(matches) != 1 or matches[0]["name"] not in task["npc_names"]:
            raise ValueError("功德对手关联不唯一或不符")
        name = matches[0]["name"]
    target = dict(kind="merit", task_id=task_id, task=task["task"], map=task["map"],
                  merit=task["merit"], role=task["role"], scope=task["scope"],
                  npc_ids=ids, npc_id=npc_id, name=name)
    guide = task["guide_candidate"]
    if guide and (len(ids) != 1 or not task["role"].startswith("抵御域外")):
        raise ValueError("图05功德候选仅用于唯一域外对手")
    reference = None if not guide else dict(
        attack=guide["enemy_attack"], hp=guide["hp"], defense=guide["enemy_defense"],
        source_image=guide["source_image"], label=guide["label"], scope=guide["scope"])
    return target, entry, reference


def _defense_options(cat, choices):
    if not isinstance(choices, (list, tuple)):
        raise ValueError("defense_talismans 需要防符全名或物品 ID 的列表")
    seen, rows = set(), []
    for item in choices:
        if type(item) not in (str, int):
            raise ValueError("防符只能按全名或物品 ID 指定")
        row = _one(cat, "talisman_stat_buffs", "name" if isinstance(item, str) else "item_id", item)
        key = row["item_id"]
        if row["stat"] != "防御" or key in seen:
            raise ValueError("只比较不同防御符，不叠加或重复计入")
        seen.add(key)
        rows.append({k: row[k] for k in ("name", "item_id", "points", "duration_game_years",
                                         "applies_to_pvp", "ink", "source")})
    return [None, *sorted(rows, key=lambda r: r["points"])]


def _guard_comparison(cat, target, primary, hits, defense, hp, options, override):
    """Compare two named area rows only. Neither image is a verified NPC stat block."""
    area = target["area"]
    guards = [g for g in cat.get("region_guards") if g["name"] == area]
    if len(guards) != 1 or primary["source_image"] != 15:
        return None
    guard = guards[0]
    if (area[-1:] != "域" or area[-2] not in "东西南北" or area[:-2] != guard["map"]
            or guard["boss"] not in {area + k for k in ("妖王", "鬼王", "魔王")}
            or guard["area_templates"].get(guard["boss"], {}).get("id") != target["npc_id"]):
        return None
    # No alias matching or ID inference from a nearby number, star or reward.
    pages = cat.get("image_tables")
    fifth = [p for p in pages if p["source_image"] == 5]
    fifteenth = [p for p in pages if p["source_image"] == 15]
    if len(fifth) != 1 or len(fifteenth) != 1:
        return None
    rows = [r for r in fifth[0]["records"] if r.get("target") == area]
    if len(rows) != 1:
        return None
    row = rows[0]
    stars = guard["stars"]
    # Whitelist the attack-only area rows reviewed in image 05. A newly added
    # metric or HP entry needs its own identity review before it can be used.
    purposes = {f"{stars}星天出窍", f"{stars}星仙宗遗址", "天引罗盘", "魔神坛、天命坛",
                "5星仙宗遗址、醉仙葫", "9星仙宗遗址、三界毕业"}
    if (set(row) != {"target", "attack", "hp", "purpose"} or row["purpose"] not in purposes
            or row["hp"] is not None or type(row["attack"]) is not int or row["attack"] <= 0):
        return None
    originals = [r for r in fifteenth[0]["records"] if r["map"] == guard["source_map"]]
    if (len(originals) != 1 or originals[0]["stars"] != stars
            or originals[0]["gate_reference"].get(area[-2]) != primary["attack"]):
        return None
    values = [primary["attack"], row["attack"]]
    note = "图15为末位推算，图05仅列分域，未点名守关王。仅比较假设两者指同一末位普攻时的承伤，不推断血量、胜率或推荐防御。"
    if guard["source_map"] != guard["map"]:
        # Preserve the historical transcription. The original chart (天27)
        # and APK agree on the written name, not just a similar attack number.
        if (guard["source_map"], area, guard["map_id"], guard["boss_npc_id"]) != (
                "大梵天", "大焚天北域", 1148, 1352):
            return None
        note += "图15天27原图（x271–316、y1390–1406）作大焚天，旧转录作大梵天。图05与旧包1148同为大焚天北域。"
    if area == "血池地狱东域":
        note += "血池和血莲在图15分列，不按数值接近改挂血莲。"
    candidates = []
    for page, value in zip((fifteenth[0], fifth[0]), values):
        candidates.append(dict(source_image=page["source_image"], image_url=page["image_url"],
                               attack=value, survival=[_survival([value, value], hits, defense, hp, item)
                                                       for item in options]))
    return dict(area=area, scope=note, active_source="输入情景" if override else "图15",
                purpose_05=row["purpose"], difference_05_minus_15=values[1]-values[0],
                candidates=candidates)


def _ceil_div(n, d):
    return (n + d - 1) // d


def _outgoing(attack, actions, enemy, player_damage, pet_damage, skill_bonus):
    defense, hp = enemy["defense"], enemy["hp"]
    if player_damage is not None:
        physical = _bounds(player_damage, "player_damage", 1)
        basis = "输入的实际物理伤害，不再扣防"
    else:
        # Zero and at least panel attack span all unobserved nonnegative defenses.
        low, high = defense if defense is not None else [0, attack]
        physical = [observed_physical_bounds(attack-high)[0], observed_physical_bounds(attack-low)[1]]
        basis = "按敌防区间算非暴击物理" if defense is not None else "敌防未知，覆盖未破防至零防"
    pet = _bounds(pet_damage, "pet_damage") if pet_damage is not None else [0, 0]
    skill = _bounds(skill_bonus, "skill_bonus") if skill_bonus is not None else [0, 0]
    per_action = [sum(values) for values in zip(physical, pet, skill)]
    capacity = [n*d for n, d in zip(actions, per_action)]
    result = dict(physical=physical, physical_basis=basis, pet=pet, skill_extra=skill,
                  per_action=per_action, capacity=capacity, mean_needed_ceil=None,
                  output_gap=None, extra_per_action_ceil=None, actions_needed=None)
    if hp is not None:
        # Optimistic bound uses low health and high action capacity, and vice versa.
        gap = [max(0, hp[i] - capacity[1-i]) for i in (0, 1)]
        result.update(output_gap=gap,
                      mean_needed_ceil=[_ceil_div(hp[i], actions[1-i]) for i in (0, 1)],
                      extra_per_action_ceil=[_ceil_div(gap[i], actions[1-i]) for i in (0, 1)],
                      actions_needed=[_ceil_div(hp[i], per_action[1-i]) for i in (0, 1)])
    return result


def _required_defense(attack, hits, hp, bound):
    """Smallest total defense that leaves at least one HP at a given endpoint."""
    if not hits:
        return 0
    cap = (hp - 1) // hits
    if observed_physical_bounds(0)[bound] > cap:
        return None  # even all unbroken hits can be lethal
    low, high = 0, attack
    while low < high:
        mid = (low + high) // 2
        if observed_physical_bounds(attack-mid)[bound] > cap:
            low = mid + 1
        else:
            high = mid
    return low


def _survival(enemy_attack, hits, defense, hp, item):
    bonus = item["points"] if item else 0
    total = defense + bonus
    row = dict(talisman=item, defense=total, incoming_per_hit=None, incoming_total=None,
               hp_needed=None, hp_gap=None, defense_gap=None, nonlethal_hits=None)
    if enemy_attack is None:
        if hits[1] == 0:
            row.update(incoming_total=[0, 0], hp_needed=[1, 1], hp_gap=[0, 0], defense_gap=[0, 0])
        return row
    incoming = [observed_physical_bounds(enemy_attack[i]-total)[i] for i in (0, 1)]
    damage = [n*d for n, d in zip(hits, incoming)]
    needed = [_required_defense(enemy_attack[i], hits[i], hp, i) for i in (0, 1)]
    row.update(incoming_per_hit=incoming, incoming_total=damage,
               hp_needed=[v+1 for v in damage], hp_gap=[max(0, v+1-hp) for v in damage],
               defense_gap=[None if v is None else max(0, v-total) for v in needed],
               nonlethal_hits=[(hp-1)//v for v in reversed(incoming)])
    return row


def encounter_budget(cat, *, attack, defense, hp, actions, map_id=None, task_id=None, npc_lord=None,
                     npc_id=None, level_id=None, cleared_map_ids=None, enemy_hits=None,
                     enemy_hp=None, enemy_attack=None, enemy_defense=None, player_damage=None,
                     pet_damage=None, skill_bonus=None, defense_talismans=()):
    """Read-only budget for one opponent. Use pre-talisman defense and stage-entry HP.

    Use integers or inclusive [low, high] for actions, enemy_hits, enemy stats and
    net per-action damage components. Only explicit enemy inputs override guide values.
    """
    target, entry, ref = _identify(cat, map_id, task_id, npc_id, level_id, cleared_map_ids, npc_lord)
    _integer(attack, "attack")
    _integer(defense, "defense")
    _integer(hp, "hp", 1)
    actions = _bounds(actions, "actions", 1, 50)
    hits = [0, 50] if enemy_hits is None else _bounds(enemy_hits, "enemy_hits", 0, 50)
    options = _defense_options(cat, defense_talismans)
    result = dict(target=target, entry=entry, reference=ref, round_cap_scenario=50, guard_comparison=None,
                  panel=dict(attack=attack, defense=defense, hp=hp), enemy=None, enemy_sources={},
                  actions=actions, enemy_hits=hits, win_probability=None, outgoing=None,
                  survival=[], missing=[], scope=[
                      "单个目标剩余阶段，按50回合内双方各至多50次有效普攻情景。双方命中次数独立输入，未用出手数推断承伤次数。",
                      "等级与前置只查已知配置。0门槛、满足等级或满足预算均不能确认已开放或通关。"])
    if target["kind"]=="npc_lord":
        result["scope"].extend([target["scope"],ref["scope"]])
        result["missing"].append("前置消耗、界主血量覆盖范围和回合数是否跨波共享")
    elif target["npc_id"] is None:
        if any(v is not None for v in (enemy_attack, enemy_defense, enemy_hp, player_damage,
                                       pet_damage, skill_bonus, enemy_hits)):
            raise ValueError("缺少唯一对手，不能将指定属性或伤害挂到整个任务")
        result["missing"].append("该任务含多个模板，需选 npc_id" if target["npc_ids"]
                                 else "任务没有给出对手编号，不能推定无战斗")
        return result

    enemy, sources = {}, {}
    for key, value in (("hp", enemy_hp), ("attack", enemy_attack), ("defense", enemy_defense)):
        source = "输入情景"
        if value is None:
            value = (ref or {}).get(key)
            source = "攻略候选" if value is not None else None
        enemy[key] = None if value is None else _bounds(value, "enemy_"+key, int(key == "hp"))
        sources[key] = source
        if source != "输入情景":
            result["missing"].append({"hp":"目标实际阶段血量", "attack":"目标实际攻击",
                                     "defense":"目标实际防御"}[key])
    if enemy_hits is None:
        result["missing"].append("实际承伤次数，暂列0至50次边界")
    if pet_damage is None:
        result["missing"].append("妖宠净伤未计")
    if skill_bonus is None:
        result["missing"].append("技能额外净伤未计")
    result["missing"].append("实际先后手、波次、继承、回合限制及其他战斗机制")
    if len(options) > 1:
        result["missing"].append("防符在本玩法是否生效、剩余时效")
    result.update(enemy=enemy, enemy_sources=sources,
                  outgoing=_outgoing(attack, actions, enemy, player_damage, pet_damage, skill_bonus),
                  survival=[_survival(enemy["attack"], hits, defense, hp, item) for item in options])
    if target["kind"] == "guard":
        result["guard_comparison"] = _guard_comparison(cat, target, ref, hits, defense, hp, options,
                                                       enemy_attack is not None)
    result["scope"].extend([
        "区间按各端点独立组合，输出与承伤分别算，不保证能在同一战斗内实现。出手需求按同一每次区间外推，不代表实际回合。",
        "采用 combat.observed_physical_bounds 情景，破防浮动±5，未破防1至5。未额外推算暴击、控制、回血或减伤。",
        "人物只填物理部分。妖宠与技能填分摊到每次有效出手的额外净伤，含未触发时的零值，不能填面板或整段技能伤害。",
        "hp 用当前阶段入场生命。承伤为未截断需求，生命至少剩1。防御缺口端点为空表示仅加防无法满足该端点，整项为空表示攻击未知。",
        "第一项按未用符或未生效，其他项各按单张全程生效。防御输入不含待比较的符，不推定叠加。"])
    return result
