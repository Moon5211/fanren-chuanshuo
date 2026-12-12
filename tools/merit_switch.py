"""Compare one active merit task with exclusive replacements using public shards."""
if __package__:
    from .encounter_budget import encounter_budget, _integer, _ceil_div, _bounds, _defense_options
else:
    from encounter_budget import encounter_budget, _integer, _ceil_div, _bounds, _defense_options


def _ids(value, allowed, field):
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{field} 需要任务编号列表")
    seen = set()
    for code in value:
        if _integer(code, field, 1) not in allowed or code in seen:
            raise ValueError(f"{field} 含未知或重复的任务编号 {code}")
        seen.add(code)
    return seen


def _by_task(data, selected, field):
    """JSON object keys are decimal strings. Keep task IDs distinct from NPC IDs."""
    if data is None:
        return {}
    if not isinstance(data, dict) or not data:
        raise ValueError(f"{field} 应为按任务编号填写的非空对象")
    result = {}
    for key, value in data.items():
        task = int(key) if isinstance(key, str) and key.isascii() and key.isdecimal() else key
        if (type(task) is not int or task not in selected or task in result
                or str(key) != str(task)):
            raise ValueError(f"{field} 任务编号无效或重复 {key}")
        result[task] = value
    return result


def _timing(selected, settlements, period_seconds, window_seconds):
    if window_seconds is not None:
        _integer(window_seconds, "window_seconds", 1)
    if period_seconds is not None:
        if settlements is not None or window_seconds is None:
            raise ValueError("完整周期须配合 window_seconds，不能同时填写实测结算次数")
        periods = _by_task(period_seconds, selected, "period_seconds")
        return "periods", {k: window_seconds // _integer(v, "period_seconds", 1)
                           for k, v in periods.items()}, periods
    if settlements is not None:
        counts = _by_task(settlements, selected, "settlements")
        return "observed", {k: _integer(v, "settlements") for k, v in counts.items()}, {}
    if window_seconds is not None:
        raise ValueError("只给观察时长不能推算任务周期")
    return None, {}, {}


def _unique_demon(task):
    return task["role"] in ("抵御域外天魔", "抵御域外天魔王") and len(task["npc_ids"]) == 1


def _battle_inputs(tasks, selected, battle, battle_by_task, cat):
    if battle is None:
        if battle_by_task is not None:
            raise ValueError("逐任务战斗输入需要共用角色面板 battle")
        return {}
    required = {"attack", "defense", "hp", "actions"}
    if (not isinstance(battle, dict) or not required <= battle.keys()
            or battle.keys() - required - {"enemy_hits", "defense_talismans"}):
        raise ValueError("共用 battle 只填 attack、defense、hp、actions，可选 enemy_hits、defense_talismans。敌情或净伤须分任务填写")
    # Validate the panel even if no selected task has a unique opponent.
    _integer(battle["attack"], "attack")
    _integer(battle["defense"], "defense")
    _integer(battle["hp"], "hp", 1)
    _bounds(battle["actions"], "actions", 1, 50)
    if "enemy_hits" in battle:
        _bounds(battle["enemy_hits"], "enemy_hits", 0, 50)
    _defense_options(cat, battle.get("defense_talismans", ()))
    overrides = _by_task(battle_by_task, selected, "battle_by_task")
    allowed = {"npc_id", "enemy_attack", "enemy_hp", "enemy_defense", "player_damage",
               "skill_bonus", "pet_damage"}
    for task_id, row in overrides.items():
        t = tasks[task_id]
        if (not _unique_demon(t) or not isinstance(row, dict) or row.keys() - allowed
                or type(row.get("npc_id")) is not int or row["npc_id"] != t["npc_ids"][0]):
            raise ValueError(f"任务 {task_id} 需要唯一域外对手及正确 npc_id，不能覆盖共用面板")
    return overrides


def merit_switch(cat, *, current_task_id, task_ids, settlements=None, completed_task_ids=None,
                 period_seconds=None, window_seconds=None, level_id=None,
                 balance=None, target_merit=None, battle=None, battle_by_task=None):
    """Compare alternatives, never sum their rewards.

    settlements maps task IDs to observed counts for equally long windows.
    Alternatively, supply full cycle lengths keyed by ID plus window_seconds.
    Missing counts, completion status and balance remain unknown.
    """
    routes = cat.get("merit_routes")
    tasks = {r["task_id"]: r for r in routes}
    if len(tasks) != len(routes):
        raise ValueError("功德任务编号不唯一")
    current = _integer(current_task_id, "current_task_id", 1)
    choices = _ids(task_ids, tasks, "task_ids")
    if current not in tasks or not choices or current in choices:
        raise ValueError("需要有效的当前任务，以及至少一个不同的候选任务")
    selected = choices | {current}
    done = None if completed_task_ids is None else _ids(completed_task_ids, tasks, "completed_task_ids")
    if level_id is not None:
        _integer(level_id, "level_id", 1, 141)
    if balance is not None:
        _integer(balance, "balance")
    if target_merit is not None:
        _integer(target_merit, "target_merit", 1)
    gap = (max(0, target_merit - balance)
           if target_merit is not None and balance is not None else None)
    mode, counts, periods = _timing(selected, settlements, period_seconds, window_seconds)
    overrides = _battle_inputs(tasks, selected, battle, battle_by_task, cat)
    opponents = {}
    for npc in cat.get("merit_opponents"):
        key = (npc["task_id"], npc["npc_id"])
        if key[0] not in selected:
            continue
        task = tasks[key[0]]
        if (key in opponents or key[1] not in task["npc_ids"] or npc["name"] not in task["npc_names"]
                or npc["task"] != task["task"] or npc["merit"] != task["merit"]):
            raise ValueError("功德任务对手重复或与任务不符")
        opponents[key] = npc["name"]
    if len(opponents) != sum(len(tasks[code]["npc_ids"]) for code in selected):
        raise ValueError("功德任务对手缺失或关联不唯一")
    baseline = tasks[current]["merit"]
    current_total = baseline * counts[current] if current in counts else None

    def describe(code):
        t = tasks[code]
        points = _integer(t["merit"], "merit", 1)
        complete = None if done is None else code in done
        need = t["need_level_raw"]
        level_met = level_id >= need if need and level_id is not None else None
        earned = points * counts[code] if code in counts else None
        repeat_count = _ceil_div(gap, points) if gap is not None else None
        names = [{"npc_id": i, "name": opponents[code, i]} for i in t["npc_ids"]]
        result = dict(
            task_id=code, map=t["map"], name=t["name"], role=t["role"], task=t["task"],
            opponents=names, scope=t["scope"], need_level_raw=need, level_name=t["level_name"],
            zhen_level_raw=t["zhen_level_raw"], meets_level=level_met, completed=complete,
            needs_first_clear=None if complete is None else not complete,
            merit=points, delta_per_settlement=points-baseline,
            settlements=counts.get(code), period_seconds=periods.get(code), window_merit=earned,
            delta_window_merit=earned-current_total if None not in (earned, current_total) else None,
            settlements_to_beat_current=(current_total // points + 1 if current_total is not None else None),
            settlements_to_target=repeat_count,
            seconds_to_target=(repeat_count * periods[code]
                               if code in periods and repeat_count is not None else None),
            encounter=None)
        if battle is not None and _unique_demon(t):
            result["encounter"] = encounter_budget(cat, task_id=code, level_id=level_id,
                                                    **battle, **overrides.get(code, {}))
        return result

    return dict(current=describe(current), candidates=[describe(code) for code in task_ids],
                time_basis=mode, window_seconds=window_seconds, level_id=level_id, balance=balance,
                target_merit=target_merit, remaining_merit=gap, policy=cat.get("merit_policy"),
                source=tasks[current]["source"], scope=[
                    "同一时间只能执行一项，启动新任务会停止原任务。首通后可自动重复，未填完成清单时不判断是否首通。",
                    "只比较替换方案，不叠加功德。每次差额仅适用于相同结算次数。观察次数须来自等长时段。周期情景从完整一轮起算，向下取整，计时截图不是周期。",
                    "时间与目标预算以已可重复、每次均按配置成功结算为条件，未扣首通、切换等待或中断损失。等级合格或旧包等级为0均不保证可执行。",
                    "战斗只对单一域外对手按相同角色和出手情景比较，敌情、人物和妖宠净伤按任务独立。模板数量不表示波次，预算不证明已通关。"])
