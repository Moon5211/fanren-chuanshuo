"""精炼、装备配方与器纹的只读关联。按物品 ID 逐步回溯，拒绝跨系或倒推缺失配方。"""
from collections import Counter, defaultdict
import re

if __package__:
    from .combat_validation import apk_damage_catalog
    from .decision_data import APK, pairs
else:
    from combat_validation import apk_damage_catalog
    from decision_data import APK, pairs


def _label(name):
    # 初级法宝有“含光剑【一品】”和“一品含光剑”两种写法。
    return re.sub(r"^(.+)【([一二三四五六]品)】$", r"\2\1", name)


def _stats(item):
    stats = {}
    for column, key in (("Attack", "攻击"), ("Defence", "防御"), ("Bang", "暴击"),
                        ("Dodge", "闪避"), ("ASpeed", "速度")):
        lo, hi = item["_Min" + column], item["_Max" + column]
        if lo or hi:
            if not 0 <= lo <= hi or f"{key}{lo}-{hi}点" not in item["_Desc"]:
                raise ValueError(("装备属性与描述不符", item["_ID"], key))
            stats[key] = [lo, hi]
    if item["_Body"]:
        if f"生命{item['_Body']}点" not in item["_Desc"]:
            raise ValueError(("装备生命与描述不符", item["_ID"]))
        stats["生命"] = [item["_Body"], item["_Body"]]
    return stats


def _runes_and_fires(db, items):
    groups = defaultdict(dict)
    for key, kind, level, text in db.execute("SELECT _ID,_Type,_Level,_Word FROM apk_tableqiwen ORDER BY _ID"):
        if level in groups[kind]:
            raise ValueError(("器纹等级重复", kind, level))
        groups[kind][level] = (key, text)
    runes = []
    for kind, rows in groups.items():
        if set(rows) != set(range(1, 28)) or len({word for key, word in rows.values()}) != 1:
            raise ValueError(("器纹等级或词条不一致", kind))
        runes.append(dict(name=rows[1][1], type_id=kind, table="tableqiwen", source=APK,
                          ids_by_level=[rows[i][0] for i in range(1, 28)],
                          scope="按 1 至 27 级依次列出器纹 ID。表中没有每级增幅、权重或出现概率。"))

    fires = []
    for row in db.execute("SELECT * FROM apk_tableqifire ORDER BY _ID"):
        item = items[row["_ItemID"]]
        speed, success, quality = row["_Effect1"], row["_Effect2"], row["_Effect3"]
        word = row["_Word"]
        if (item["_Name"] != row["_Name"] or
                re.findall(r"(\d+)%", word) != re.findall(r"(\d+)%", item["_Desc"]) or
                re.findall(r"(\d+)%", word) != [str(n) for n in (speed, success, quality) if n]
                or bool(speed) != ("炼器速度" in word) or bool(success) != ("炼器成功率" in word)
                or bool(quality) != ("重铸" in word and "更高品质器纹" in word)):
            raise ValueError(("器火效果与物品不符", row["_ID"]))
        fires.append(dict(name=row["_Name"], item_id=item["_ID"], id=row["_ID"], source=APK,
                          table="tableqifire", speed_pct=speed, success_bonus_pct=success,
                          higher_rune_chance_pct=quality, effect=word))
    return runes, fires


def _condition_evidence(db, gear):
    """原图只校验两个精炼界面的前后档位、需要境界与所需条件，其他档位按旧包关联。"""
    examples = (
        ("385812935169018213", 23, "4e6163b28e2381e0238c3fee5dd1489276e54222e3fd40b463249600c6df8c26",
         34, 4199, 4200, "土灵珠【一品】", "土灵珠【二品】", "筑基1阶", "金丹1阶",
         "一品炼器师", "二品炼器炉", [50, 535, 1030, 760], [45, 1340, 1020, 1495]),
        ("706625801080015931", 27, "decf5e6ebae00169b1f5d905423f7f4fb1fb7c74b485f742869b48c1e62898ce",
         1712, 13164, 13165, "丹阳帝君之戒", "焚炎帝君之戒", "玄仙1阶", "玄仙6阶",
         "一品神器师", "一品炼器神炉", [25, 448, 855, 635], [15, 1090, 855, 1225]),
    )
    evidence = []
    for (guide, ordinal, digest, step_id, previous, target, before, after, old_realm, realm,
         mixer, furnace, items_box, conditions_box) in examples:
        asset = db.execute(
            "SELECT ga.file,ga.source_url,a.sha256,a.width,a.height,g.url,g.author,g.edited,g.title "
            "FROM guide_assets ga JOIN assets a ON a.file=ga.file JOIN guides g ON g.id=ga.guide_id "
            "WHERE ga.guide_id=? AND ga.ordinal=?", (guide, ordinal)).fetchone()
        if asset is None or asset["sha256"] != digest:
            raise ValueError(("精炼条件原图变动，需重新核对", guide, ordinal))
        step = gear[target]["step"]
        if ((step["table"], step["id"], step["previous_item_id"], step["previous_name"],
             gear[target]["name"], gear[previous]["realm"], step["wear_realm"],
             step["mixer_name"], step["furnace_name"]) !=
                ("tablejinglian", step_id, previous, before, after, old_realm, realm, mixer, furnace)):
            raise ValueError(("精炼要求与已核原图不符", step_id, guide, ordinal))
        evidence.append(dict(
            name=f"{before}→{after} 精炼条件", source="原图已人工核对", review="部分核对",
            guide_id=guide, ordinal=ordinal, file=asset["file"], sha256=digest, image_url=asset["source_url"],
            title=asset["title"], post_url=asset["url"], author=asset["author"], edited_unix=asset["edited"],
            size_px=[asset["width"], asset["height"]], box_format="左上原点，像素 [左,上,右,下)，右下不含",
            items_box=items_box, conditions_box=conditions_box, previous_item_id=previous, item_id=target,
            previous_name=before, target_name=after, previous_realm=old_realm, wear_realm=realm,
            mixer_name=mixer, furnace_name=furnace, table="tablejinglian", id=step_id, apk=APK,
            links={"_Qi": "tablemixer._quality", "_Lu2": "tableqifurnace._ID",
                   "_Lu": "tableqifurnace._Level", "_Level": "tableitem._Level → tablelevel._level"},
            scope="图中版本未标明。精炼师从学徒编号 1 起排，不能把编号当品级或从成品反推。"
                  "炉 ID 与炉等级分列。需要境界在物品栏，未验证为精炼操作条件。"
                  "仅核对上述区域，未核其余属性、材料与实际扣除。"))
    return evidence


def build_gear_links(db, effects=None):
    """每个物品一行。step 是获得本档的单次配置，前置装备独列，重铸两栏分别保留。"""
    items = {r["_ID"]: r for r in db.execute(
        "SELECT * FROM apk_tableitem WHERE _ID IN (SELECT _ItemID FROM apk_tablechongzhu "
        "UNION SELECT _ItemID FROM apk_tableqifire)")}
    levels = dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))
    names = dict(db.execute("SELECT _ID,_Name FROM apk_tableitem"))
    if effects is None:
        effects = apk_damage_catalog(db)
    weapons = {r["id"]: r for r in effects if r["category"] == "artifact"}
    families = dict(db.execute("SELECT _ItemID,_LimitID FROM apk_tableweapon"))
    materials = {}
    checks = []

    def check(table, finding):
        checks.append(dict(table=table, source=APK, finding=finding))

    def cost(entries):
        result = Counter()
        for mid, qty in entries:
            if mid not in names or qty <= 0 or mid in items:
                raise ValueError(("装备材料异常", mid, qty))
            name = names[mid]
            if materials.setdefault(name, mid) != mid:
                raise ValueError(("同名材料 ID 不唯一", name))
            result[name] += qty
        if not result:
            raise ValueError("装备材料缺失")
        return dict(result)

    gear = {}
    aliases = 0
    for row in db.execute("SELECT * FROM apk_tablechongzhu ORDER BY _ItemID"):
        key = row["_ItemID"]
        item = items[key]
        kind, level, name = item["_Type"], item["_Level"], item["_Name"]
        if key in gear or (kind != 26 and not 10 <= kind <= 16):
            raise ValueError(("重铸物品异常", key))
        reforge = dict(cost1=cost(pairs(row["_Cost1"])), cost2=cost(pairs(row["_Cost2"])))
        if row["_Name"] != _label(name):
            reforge["name_raw"] = row["_Name"]
            aliases += 1
        record = dict(name=name, item_id=key, source=APK, item_type=kind, quality=item["_Quality"],
                      level_id=level, realm=levels[level], reforge=reforge)
        if kind == 26:
            weapon = weapons[key]
            if name != weapon["name"]:
                raise ValueError(("战斗法宝名称不符", key))
            flat, = weapon["flat_by_rank"]
            record.update(family_id=families[key], element=weapon["element"], chance_pct=weapon["chance_pct"],
                          attack_pct=weapon["attack_pct"], activations=weapon["max_triggers"], flat_config=flat,
                          flat_description=weapon.get("item_description_flat", flat), flat_conflict="conflict" in weapon)
        else:
            record["stats"] = _stats(item)
        gear[key] = record
    if set(weapons) != set(families) or set(weapons) != {key for key, r in gear.items() if r["item_type"] == 26}:
        raise ValueError("战斗法宝与重铸清单不一致")
    check("tablechongzhu", f"{len(gear)} 件按 _ItemID 关联。去掉低阶品级写法差异后有 {aliases} 件异名，保留原名。"
          "UIRefiningRoom.RefreshResetItem 在 _Cost1 与 _Cost2 中选一，数量乘以锁定数加1。"
          "IsCanReset 使用该清单检查材料。只确认旧包普通重铸显示，详见 gear_rune_ui。")

    def connect(target, previous, **step):
        dest = gear[target]
        if "step" in dest:
            raise ValueError(("重复目标", target))
        step.update(wear_level_id=dest["level_id"], wear_realm=dest["realm"])
        if previous is not None:
            src = gear[previous]
            if ("next_item_id" in src or src["item_type"] != dest["item_type"]
                    or src.get("family_id") != dest.get("family_id")):
                raise ValueError(("装备进阶分支或跨系", previous, target))
            src["next_item_id"] = target
            step.update(previous_item_id=previous, previous_name=src["name"])
        dest["step"] = step

    recipes = 0
    for row in db.execute("SELECT * FROM apk_tableforgingformula ORDER BY _dan"):
        target = row["_itemid"]
        if target not in gear:
            continue
        if row["_name"] != _label(gear[target]["name"]):
            raise ValueError(("图纸名称不符", target))
        entries = [(row[f"_needitemid{i}"], row[f"_needitemnum{i}"]) for i in (1, 2, 3)]
        previous = None
        if entries[0][0] in gear:
            previous, qty = entries.pop(0)
            if qty != 1:
                raise ValueError(("前置装备数量不符", target))
        connect(target, previous, table="tableforgingformula", id=row["_dan"],
                recipe_quality=row["_quality"], cost=cost(entries))
        recipes += 1
    check("tableforgingformula", f"{recipes} 张装备与法宝图纸按产物 ID 和品级名称核对。前置装备按第一栏物品 ID 关联，"
          "单独列出，不按品级推断。天玄灵戒的图纸品级与成品品级分别保留。")

    refinements = input_labels = mixer_diff = furnace_diff = 0
    # _Qi 指向含学徒的编号，_Lu2 是炉表主键。不能统一由目标品级倒推，也不要在炉 ID 上做算术。
    for row in db.execute(
            "SELECT j.*,m._name AS mixer_name,f._Name AS furnace_name,f._ItemID AS furnace_item_id,"
            "f._Level AS furnace_level,i._Name AS item_name,i._Quality AS item_quality,i._Type AS item_type "
            "FROM apk_tablejinglian j LEFT JOIN apk_tablemixer m ON j._Qi=m._quality "
            "LEFT JOIN apk_tableqifurnace f ON j._Lu2=f._ID LEFT JOIN apk_tableitem i ON f._ItemID=i._ID "
            "ORDER BY j._ID"):
        src, dst = gear[row["_ID1"]], gear[row["_ID2"]]
        if (not row["mixer_name"] or not row["furnace_name"] or row["_Lu"] != row["furnace_level"]
                or row["item_type"] != 24 or row["item_name"] != row["furnace_name"]
                or row["item_quality"] != row["_Lu"]):
            raise ValueError(("精炼师、炉等级或炉物品不符", row["_ID"]))
        mixer_diff += row["_Qi"] != dst["quality"]
        furnace_diff += row["_Lu"] != row["_Lu2"]
        if (row["_Level"] != dst["level_id"] or src["quality"] + 1 != dst["quality"]
                or row["_Name"] not in (_label(dst["name"]), src["name"])):
            raise ValueError(("精炼等级或名称不符", row["_ID"]))
        if "family_id" in src:
            if any(src[k] != dst[k] for k in ("element", "chance_pct", "attack_pct", "activations")):
                raise ValueError(("精炼前后战斗参数不一致", row["_ID"]))
        connect(dst["item_id"], src["item_id"], table="tablejinglian", id=row["_ID"],
                cost=cost(pairs(row["_cost"])), cap=row["_Limmit"], qi_raw=row["_Qi"],
                lu_raw=row["_Lu"], lu2_raw=row["_Lu2"], mixer_name=row["mixer_name"],
                furnace_name=row["furnace_name"], furnace_item_id=row["furnace_item_id"])
        if row["_Name"] == src["name"]:
            dst["step"]["name_raw"] = row["_Name"]
            input_labels += 1
        refinements += 1
    for record in gear.values():
        step = record.get("step", {})
        if step.get("table") == "tablejinglian":
            after = gear.get(record.get("next_item_id"))
            if (after and after["step"]["cap"] != step["cap"]) or (not after and record["quality"] != step["cap"]):
                raise ValueError(("精炼上限不一致", record["item_id"]))
    evidence = _condition_evidence(db, gear)
    check("tablejinglian", f"{refinements} 条按 _ID1 到 _ID2 核对物品、成品等级、相邻品质与链尾 _Limmit。"
          f"{input_labels} 条名称为前置物品。_Level 与成品需要境界一致，不另作精炼操作限制。"
          f"条件映射有 {len(evidence)} 条界面样本，见 gear_condition_evidence，未逐档实测。")
    check("tablemixer", f"{refinements} 条精炼的 _Qi 对应 _quality，1 为学徒，2 为一品炼器师。"
          f"{mixer_diff} 条与成品品质编号不同，不将此关联套用到图纸或其他系统。")
    check("tableqifurnace", f"精炼 _Lu2 对应炉 _ID，_Lu 对应炉 _Level。{furnace_diff} 条等级与 ID 不同。"
          "逐项按炉 _ItemID 核对物品类别、名称与品质，未推断高阶炉替代规则。")
    check("tableweapon", f"{len(weapons)} 件按 _LimitID 关联 {len(set(families.values()))} 系，"
          "精炼前后元素、发动率、次数和攻击系数一致。沿用战斗效果表，"
          f"{sum(r.get('flat_conflict', False) for r in gear.values())} 件固定伤害有分歧，配置与描述分别列出。")

    runes, fires = _runes_and_fires(db, items)
    check("tableqiwen", f"{len(runes)} 类器纹各1–27级，_Type 与 EnumQiwenProperty 13–32 名称、显示单位及实物图交叉核对。"
          "第19类百分比，第20类次数；_Level 不能直接当词条数值。未见直接读取表。详见 gear_rune_ui 和 gear_rune_panels。")
    check("tableqifire", f"{len(fires)} 种器火按物品 ID、名称和说明核对速度、成功率及高品质器纹几率。叠加方式未知。")
    return {
        "gear_refinement": [r for key, r in gear.items() if key in weapons],
        "gear_equipment": [r for key, r in gear.items() if key not in weapons],
        "gear_materials": [dict(name=name, item_id=mid, table="tableitem", source=APK)
                           for name, mid in sorted(materials.items())],
        "gear_runes": runes, "gear_fires": fires, "gear_condition_evidence": evidence,
    }, checks


def gear_budget(sections, start_item_id, target_item_id, inventory=None):
    """从已持有装备开始累计每步材料。起点为 None 时，必须能追溯到无前置装备的图纸。"""
    gear = {r["item_id"]: r for group in ("gear_refinement", "gear_equipment") for r in sections[group]}
    if (type(target_item_id) is not int or target_item_id not in gear or
            start_item_id is not None and (type(start_item_id) is not int or start_item_id not in gear)):
        raise ValueError("未知装备 ID")
    inventory = {} if inventory is None else inventory
    if not isinstance(inventory, dict) or any(type(n) is not int or n < 0 for n in inventory.values()):
        raise ValueError("库存须为非负整数")
    total, path, seen = Counter(), [], set()
    current = target_item_id
    while current != start_item_id:
        if current in seen or current not in gear or "step" not in gear[current]:
            raise ValueError("该起点无法按已知图纸或精炼路径到达目标")
        seen.add(current)
        step = gear[current]["step"]
        total.update(step["cost"])
        path.append(current)
        current = step.get("previous_item_id")
    origin = "含首件图纸的炼制材料" if start_item_id is None else "从已持有起点算起"
    result = dict(source=APK, start_item_id=start_item_id, target_item_id=target_item_id,
                  steps=path[::-1], cost=dict(total), missing=dict(total - Counter(inventory)),
                  scope=f"{origin}，每步一次成功。未计图纸获取、重铸、失败和其他加成。属性按配置端点比较。")
    if start_item_id is not None:
        start, end = gear[start_item_id], gear[target_item_id]
        if "flat_config" in end:
            result["flat_gain_config"] = end["flat_config"] - start["flat_config"]
            result["flat_gain_description"] = end["flat_description"] - start["flat_description"]
        else:
            result["stat_endpoint_gain"] = {
                name: [a - b for a, b in zip(values, start["stats"][name])]
                for name, values in end["stats"].items()}
    return result
