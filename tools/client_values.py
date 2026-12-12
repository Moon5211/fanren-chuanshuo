"""Money and bloodline rules whose operands were checked in the 1.1.6 client."""
import json
from pathlib import Path

APK = "Android APK 1.1.6"


def map_costs(db):
    areas = {r["_ID"]:r for r in db.execute("SELECT _ID,_ID2,_Name,_Name2,_Step,_Cost FROM apk_tablemap ORDER BY _ID")}
    by_group = {}
    for key,row in areas.items():
        by_group.setdefault(row["_ID2"], []).append(key)
    worlds = {g:(n,s) for g,n,s in db.execute("SELECT _mapid1,_name,_level FROM apk_tablethreeworldpower")}
    names = set()
    visited = set()
    for group, raw in db.execute("SELECT _mapid1,_mapid2 FROM apk_tabletravelmap ORDER BY _mapid1"):
        ids = [int(x) for x in raw.split(";") if x]
        if not ids or len(ids) != len(set(ids)) or visited.intersection(ids):
            raise ValueError(("Invalid travel map", group, ids))
        visited.update(ids)
        terms = {(areas[k]["_ID2"],areas[k]["_Name2"],areas[k]["_Step"],areas[k]["_Cost"]) for k in ids}
        if len(terms) != 1:
            raise ValueError(("Different costs or names in area group", group))
        linked, name, steps, fee = terms.pop()
        if linked != group or name in names or not name or steps <= 0 or fee < 0:
            raise ValueError(("Inconsistent travel group", group))
        full_name, stars = worlds.get(group,(name,None))
        if (ids != by_group[group] or len(ids) != 4
                or (full_name != name and (group,name,full_name)!=(1069,"极乐界","极乐魔界"))
                or any(areas[i]["_Name"]!=full_name+d+"域" for i,d in zip(ids,"东西南北"))):
            raise ValueError(("Recheck first area before using the quick-pass rule", group))
        names.add(name)
        yield {"name":name, "group_id":group, "map_ids":ids, "steps_per_round":steps,
               "stones_per_step":fee, "stones_per_round":fee*steps, "source":APK,
               "world_stars":stars, "area_name":full_name,
               "first_area_id":ids[0], "pass_condition":areas[ids[0]]["_Name"]+"通关",
               "rule_source":"quickpass_ui",
               "method":"UIMapQuickPassMain.UpdateTurnTimes"}


def pet_blood(db):
    races = dict(db.execute("SELECT _ID,_Name FROM apk_tablepetrace"))
    drops = {name:(iid,color) for iid,name,color in
             db.execute("SELECT _ID,_Name,_Color FROM apk_tableitem WHERE _Type=71")}
    used = set()
    for r in db.execute("SELECT * FROM apk_tablepetblood ORDER BY _ID"):
        species = races[r["_ID"]]
        if r["_Name"] != species+"血脉":
            raise ValueError(("Pet race/name mismatch", r["_ID"]))
        grades = {}
        for grade, label in zip((5,4,3,2), "天地玄黄"):
            field = abs(grade-5)+1
            iid, color = drops[f"{species}精血（{label}品）"]
            if color != grade or iid in used:
                raise ValueError(("Invalid essence mapping", species, grade))
            used.add(iid)
            grades[str(grade)] = {"attack_per_level":r[f"_Att{field}"],"defense_per_level":r[f"_Def{field}"],
                                  "grade_candidate":label+"品","essence_item_id":iid}
        yield {"name":r["_Name"],"id":r["_ID"],"level_cap":r["_Max"],"grades":grades,
               "cost_to_next":{str(lv):r[f"_Cost{lv+1}"] for lv in range(1,r["_Max"])},
               "source":APK, "scope":"按 nGrade 和等级计算单条血脉。精血颜色对应 nGrade 待实测。成本按当前等级查进度点，不直接等同物品数。"}
    if len(used) != len(drops):
        raise ValueError("Unlinked essence items")


def blood_upgrade(row, grade, current, target):
    """Single bloodline only. A grade count cannot replace its grade, race and level."""
    if (any(type(v) is not int for v in (grade,current,target)) or str(grade) not in row["grades"]
            or not 1 <= current <= target <= row["level_cap"]):
        raise ValueError("Unknown nGrade or invalid bloodline levels")
    g = row["grades"][str(grade)]
    return {"attack":(target-current)*g["attack_per_level"],
            "defense":(target-current)*g["defense_per_level"],
            "progress":sum(row["cost_to_next"][str(i)] for i in range(current,target))}


def client_values(db, sections):
    costs = list(map_costs(db))
    ui = json.loads((Path(__file__).resolve().parents[1]/"research/quickpass_ui.json").read_text(encoding="utf8"))
    rule, example = ui["unlock"], ui["example"]
    row, = (r for r in costs if r["group_id"] == example["group_id"])
    items = dict(db.execute("SELECT _ID,_Name FROM apk_tableitem"))
    if (len(costs) != rule["checked_groups"] or sum(r["world_stars"] is not None for r in costs) != rule["world_groups"]
            or [r["group_id"] for r in costs] != list(range(rule["group_ids"][0],rule["group_ids"][1]+1))
            or rule["index"] != 0 or row["name"] != example["name"] or row["map_ids"] != example["area_ids"]
            or row["first_area_id"] != example["first_area"] or row["stones_per_round"] != example["cost_per_round"]
            or [items[i] for i in example["target_item_ids"]] != example["target_item_names"]):
        raise ValueError("Quick-pass evidence disagrees with tables")
    sections["exploration_costs"] = costs
    sections["quickpass_ui"] = [ui]
    sections["pet_blood_growth"] = list(pet_blood(db))
    findings = {
        "tablemap":"自动出窍每轮灵石消耗为 _Cost 乘 _Step。SystemMap.IsBigMapPassed 取 _ID2 组的首个分域通关标记。77 组按 tabletravelmap 核对均为东域。预览及结算分别读取返回数据，见 quickpass_ui。",
        "tablepetblood":"PetBloodData 按 abs(nGrade-5)+1 选 _Att 与 _Def 列，乘等级。升级到下一重读取目标等级的 _Cost 列。",
        "tablepetrace":"血脉与种族按 _ID 及去掉血脉后缀的名称双重核对。",
        "tableitem":"_Type=71 的精血按种族全名及品级核对 _Color 和物品 ID。未实测颜色与血脉数值档的对应。",
        "tablespells":"SpellsData.GetHurt 按重数选择 _Level1 到 _Level10，未在该处结算抗性或暴击。"}
    return [{"table":k,"source":APK,"finding":v} for k,v in findings.items()]
