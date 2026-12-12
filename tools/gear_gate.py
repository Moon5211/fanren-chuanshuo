"""金仙前逐件看下一档佩用门槛。图纸进阶、精炼和重铸互不替代。"""
from collections import Counter

if __package__:
    from .decision_data import APK
else:
    from decision_data import APK


FORMULA = "tableforgingformula"
REFINE = "tablejinglian"
LAST = 140
GOAL = 141


def _positive(value):
    return type(value) is int and value > 0


def _verify(current, target, step, levels, recipes, materials):
    """逐项核对双向物品键。名称仅参与复核，不用于寻找替代物品。"""
    table, cost = step.get("table"), step.get("cost")
    if (target.get("source") != APK or current.get("source") != APK
            or not _positive(step.get("id")) or step.get("previous_item_id") != current["item_id"]
            or step.get("previous_name") != current["name"]):
        return "来源、步骤编号或前置物品不一致"
    if (current["item_id"] == target["item_id"] or current["item_type"] != target.get("item_type")
            or current.get("family_id") != target.get("family_id")):
        return "前后类型、系列或目标编号异常"
    if any(not _positive(row.get("level_id")) or not row.get("realm")
           or levels and levels.get(row["level_id"]) != row["realm"] for row in (current, target)):
        return "物品佩用境界缺失或与等级表不符"
    if (step.get("wear_level_id") != target["level_id"] or step.get("wear_realm") != target["realm"]):
        return "步骤所列佩用境界缺失或不同于成品"
    if (not isinstance(cost, dict) or not cost or any(not isinstance(k,str) or not k.strip() or not _positive(v)
            or materials and k not in materials for k, v in cost.items())):
        return "材料费用缺失或无法核对"
    if table == FORMULA:
        if current["item_type"] == 26 or not _positive(step.get("recipe_quality")):
            return "图纸不能代替战斗法宝精炼，或缺图纸品级"
        if recipes is not None:
            formula = recipes.get(step["id"])
            if (not formula or not formula.get("item_confirmed") or formula.get("item_id") != target["item_id"]
                    or formula.get("name") != target["name"] or current["name"] in cost
                    or formula.get("ingredients") != {current["name"]:1, **cost}):
                return "图纸产物、前置装备或单次原料与炼器配方不符"
    elif table == REFINE:
        cap = step.get("cap")
        if (current["item_type"] not in (16,26) or not _positive(cap)
                or target["quality"] != current["quality"]+1 or target["quality"] > cap
                or (current.get("step") or {}).get("cap",cap) != cap):
            return "精炼对象、相邻品质或封顶信息不符"
        if (step.get("name_raw") not in (None,current["name"],target["name"])
                or current["item_type"] == 26 and not _positive(current.get("family_id"))):
            return "精炼原名或法宝系列缺少对应记录"
    else:
        return "不是已核对的图纸进阶或精炼步骤"
    return None


def build_gear_gates(sections):
    """按起件索引。起件限 1–140，保留跨出 141 的第一步作边界提示。"""
    equipment, weapons = sections.get("gear_equipment"), sections.get("gear_refinement")
    records = [*(equipment or ()), *(weapons or ())]
    gear = {r["item_id"]:r for r in records}
    if not records or len(gear) != len(records) or any(not _positive(k) for k in gear):
        raise ValueError("装备物品编号无效或重复")
    levels = {r["level_id"]:r["name"] for r in sections.get("ascend_breakthroughs") or ()}
    materials = {r["name"] for r in sections.get("gear_materials") or ()}
    crafts = sections.get("craft_recipes")
    recipes = None if crafts is None else {r["formula_id"]:r for r in crafts if r["kind"]=="forging"}
    evidence = {(r["previous_item_id"],r["item_id"]):r for r in sections.get("gear_condition_evidence") or ()}
    reverse = Counter((r.get("step") or {}).get("previous_item_id") for r in records)
    step_ids = Counter((r["step"].get("table"),r["step"].get("id")) for r in records if r.get("step"))
    results = []
    for key, current in gear.items():
        level = current.get("level_id")
        if _positive(level) and level > LAST:
            continue
        row = dict(name=current["name"], item_id=key, source=APK, level_id=level, realm=current.get("realm"),
                   kind="战斗法宝" if current["item_type"]==26 else "穿戴装备")
        results.append(row)
        next_id = current.get("next_item_id")
        cap = (current.get("step") or {}).get("cap")
        if (not _positive(level) or not current.get("realm") or levels and levels.get(level) != current["realm"]
                or current.get("source") != APK):
            row.update(gate="unverified", issue="起件佩用等级或来源无法确认")
            continue
        if reverse[key] > 1 or next_id is None and reverse[key]:
            row.update(gate="unverified", issue="后继记录与起件指向不唯一或断开")
            continue
        if next_id is None:
            if cap is None:
                row.update(gate="no_next")
            elif cap == current["quality"] and current["step"].get("table") == REFINE:
                row.update(gate="capped", cap=cap, table=REFINE, id=current["step"]["id"])
            else:
                row.update(gate="unverified", issue="未达配置上限但缺少下一档")
            continue
        row["next_item_id"] = next_id
        if not _positive(next_id) or next_id not in gear:
            row.update(gate="unverified", issue="下一档物品不存在")
            continue
        target = gear[next_id]
        step = target.get("step") or {}
        row.update(target_name=target["name"], target_level_id=target.get("level_id"),
                   target_realm=target.get("realm"), table=step.get("table"), id=step.get("id"))
        if step_ids[row["table"],row["id"]] > 1:
            row.update(gate="unverified", issue="同表步骤编号不唯一")
            continue
        issue = _verify(current,target,step,levels,recipes,materials)
        if issue:
            row.update(gate="unverified", issue=issue)
            continue
        wear = target["level_id"]
        row.update(gate="pre_jinxian" if wear <= LAST else "jinxian_1" if wear == GOAL else "beyond",
                   cost=dict(step["cost"]))
        if step["table"] == FORMULA:
            row.update(recipe_quality=step["recipe_quality"], target_quality=target["quality"])
        else:
            row.update(cap=step["cap"], mixer_name=step.get("mixer_name"), furnace_name=step.get("furnace_name"),
                       furnace_item_id=step.get("furnace_item_id"))
            if "name_raw" in step:
                row["step_name_raw"] = step["name_raw"]
        if level > wear:
            row["lower_target_gate"] = True
        if (key,next_id) in evidence:
            ref = evidence[key,next_id]
            row["evidence"] = dict(guide_id=ref["guide_id"], ordinal=ref["ordinal"])
        if current.get("flat_conflict") or target.get("flat_conflict"):
            row["flat_conflict"] = {k:[current[k],target[k]] for k in ("flat_config","flat_description")}
    return results


def _budget(items, threshold, inventory):
    # 起件按每件已持有一份。两份预算独立，各自在整个名单内合并同名材料。
    cost = Counter()
    selected = []
    for r in items:
        if (r.get("gate") in ("pre_jinxian", "jinxian_1") and r.get("cost")
                and max(r["level_id"], r["target_level_id"]) <= threshold):
            cost.update(r["cost"])
            selected.append(r["item_id"])
    missing = None if inventory is None else dict(cost-Counter(inventory))
    return dict(level_id=threshold, item_ids=selected, cost=dict(cost), missing=missing)


def gate_plan(rows, *, level_id, item_ids, target_level=GOAL, inventory=None):
    """只读查询指定物品各进一档，不对候选排序，不自动分配共享库存。"""
    if not _positive(level_id) or level_id > LAST or not _positive(target_level) or not level_id <= target_level <= GOAL:
        raise ValueError("起点限练气1阶至天仙10阶，目标不得低于起点或超过金仙1阶")
    if (not isinstance(item_ids,(list,tuple)) or not item_ids or any(not _positive(i) for i in item_ids)
            or len(set(item_ids)) != len(item_ids)):
        raise ValueError("请填不重复的起件物品 ID 列表")
    if inventory is not None and (not isinstance(inventory,dict) or
            any(not isinstance(k,str) or not k.strip() or type(v) is not int or v<0 for k,v in inventory.items())):
        raise ValueError("库存须按材料名填写非负整数")
    index = {r["item_id"]:r for r in rows}
    if len(index) != len(rows):
        raise ValueError("起件物品 ID 不唯一")
    items = []
    for key in item_ids:
        if key not in index:
            items.append(dict(item_id=key, status="unknown_item", issue="起件未收录或超出金仙前范围"))
            continue
        row = dict(index[key])
        items.append(row)
        row["status"] = row["gate"]
        row["current_wearable"] = row["level_id"] <= level_id if _positive(row["level_id"]) else None
        if row["gate"] not in ("pre_jinxian","jinxian_1","beyond"):
            continue
        target = row["target_level_id"]
        row.update(target_wearable_now=target <= level_id, target_wearable_by_goal=target <= target_level,
                   levels_to_target=max(0, target-level_id))
        if row["gate"] != "beyond":
            row["status"] = ("source_locked" if not row["current_wearable"] else
                             "wear_now" if target <= level_id else
                             "within_goal" if target <= target_level else "above_goal")
        row["missing"] = None if inventory is None else dict(Counter(row["cost"])-Counter(inventory))
    return dict(source=APK, items=items, now=_budget(items,level_id,inventory),
                by_target=_budget(items,target_level,inventory),
                scope="仅判断物品佩用境界。两份预算各自假定起件已持有且前后均可佩用，每件只进一档并一次成功，"
                      "目标预算包含当前可用项，不可相加。路径缺失或冲突不计，伤害异文不改材料。未填库存不估缺口，已填时漏项按零。"
                      "未核图纸掌握、炼器师、炉具或成功率，不代表能炼制。")
