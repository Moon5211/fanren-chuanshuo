"""Evidence-linked breakthrough and body paths for Android 1.1.6 and figures 14/27."""
from collections import defaultdict
import json
from pathlib import Path
import re

APK = "Android APK 1.1.6"
CORE = Path(__file__).resolve().parents[1] / "research/core_verified.json"
STATS = {2: "攻击", 3: "防御", 4: "生命", 5: "闪避", 7: "暴击"}


def _materials(db, levels):
    result = []
    for r in db.execute("""SELECT d.*, i._Name, i._Desc FROM apk_tabledoommaterial d
                         LEFT JOIN apk_tableitem i USING (_ID) ORDER BY d._Level,d._ID"""):
        gains = {}
        for field in ("_Up1", "_Up2", "_Up3"):
            code, value = map(int, r[field].split(";"))
            stat = STATS[code]
            if stat in gains or f"{stat}{value}点" not in (r["_Desc"] or ""):
                raise ValueError(("渡劫材料属性和道具描述不一致", r["_ID"], field))
            gains[stat] = value
        level = r["_Level"]
        if level != 10 and levels[level].removesuffix("1阶") not in r["_Desc"]:
            raise ValueError(("渡劫材料境界不一致", r["_ID"]))
        result.append({"name": r["_Name"], "item_id": r["_ID"], "level_id": level,
                       "level": levels[level], "gains": gains, "source": APK,
                       "scope": "一份炼化的描述值。未核定槽数及叠加方式。" if level != 10 else
                                "练气10阶为配置对应值。道具说明未列境界。"})
    return result


def _pills(db, levels, dooms):
    offers = defaultdict(list)
    for table, sect in (("gangtreasure", "凡宗"), ("fairygangtreasure", "仙宗"), ("godgangtreasure", "神宗")):
        for r in db.execute(f"""SELECT * FROM apk_table{table} WHERE _ItemID IN
                                (SELECT _needitem FROM apk_tabledoom WHERE _needitem>0) ORDER BY _Index"""):
            cost = {}
            for pair in r["_Need"].strip(";").split(";"):
                code, qty = map(int, pair.split(","))
                name, = db.execute("SELECT _Name FROM apk_tableitem WHERE _ID=?", (code,)).fetchone()
                if name in cost or qty <= 0:
                    raise ValueError(("异常兑换材料", table, r["_Index"]))
                cost[name] = qty
            offers[r["_ItemID"]].append({"sect": sect, "id": r["_Index"], "count": r["_ItemNum"],
                                         "cost": cost, "limit_raw": r["_MaxTimes"]})
    result = {}
    for doom, d in dooms.items():
        code = d["_needitem"]
        if not code:
            continue
        name, desc = db.execute("SELECT _Name,_Desc FROM apk_tableitem WHERE _ID=?", (code,)).fetchone()
        match = re.search(r"增加突破至(.+?)(?:期|境界)的渡劫成功率(\d+)%", desc)
        if not match or match[1] + "1阶" != levels[doom + 10]:
            raise ValueError(("天劫编号与丹药目标境界不符", doom, code))
        row = {"name": name, "item_id": code, "doom_id": doom, "target": levels[doom + 10],
               "increase_percent_text": int(match[2]), "exchanges": offers[code], "source": APK,
               "scope": "道具说明增幅。服用上限、叠加方式、可兑换资格及刷新周期待核。"}
        recipe = db.execute("""SELECT f._dan, a._Name, b._Name, c._Name FROM apk_tableelixirsformula f
            JOIN apk_tableitem a ON a._ID=f._needitemid1 JOIN apk_tableitem b ON b._ID=f._needitemid2
            JOIN apk_tableitem c ON c._ID=f._needitemid3 WHERE f._itemid=? AND f._name=?""", (code, name)).fetchone()
        if recipe and any("炼丹炉" in item for item in recipe[1:]):
            row["formula_warning"] = {"formula_id": recipe[0], "names_raw": list(recipe[1:]),
                                      "note": "原料编号对应炼丹炉，未用于备料计算。"}
        result[doom] = row
    return result


def _breakthroughs(db, levels, dooms, pills, logs, image):
    by_name = {("练气" if r["realm"] == "炼气" else r["realm"]) + str(r["stage"]) + "阶": r for r in image}
    if len(by_name) != len(image) or not by_name.keys() <= set(levels.values()):
        raise ValueError("图27境界名称与配置不匹配")
    advances = {}
    for key, text in logs:
        match = re.search(r"晋升到(.+?)[!！]$", text)
        if match:
            target = re.sub(r"(期|境界)$", "1阶", match[1])
            if target in advances:
                raise ValueError(("重复的境界晋升记录", target))
            advances[target] = key
    help_text, = db.execute("SELECT _answer FROM apk_tablehelpcontent WHERE _id=4").fetchone()
    if "小境界渡劫时，提高内修等级可提高渡劫成功率" not in help_text:
        raise ValueError("渡劫与内修的帮助文本已变化")
    inner = {r["_ID"]: r for r in db.execute("SELECT * FROM apk_tableinnertraining")}
    result = []
    for level, raw in db.execute("SELECT _level,_doom FROM apk_tablelevel ORDER BY _level"):
        if level == max(levels):
            break
        name, target = levels[level], levels[level + 1]
        row = {"name": name, "level_id": level, "realm": re.sub(r"\d+阶$", "", name),
               "target": target, "source": APK}
        if name in by_name:
            r = by_name[name]
            row.update(source_image=27, xp_display=r["xp"], precision=r["precision"])
        if level >= 10:
            # The 21 pills anchor the offset. Small stages follow the ordered log names.
            doom_id = level - 9
            doom = dooms[doom_id]
            if doom["_doomname"] != f"{doom_id}重天劫" or (level % 10 == 0) != (doom_id in pills):
                raise ValueError(("天劫阶段不符", level))
            row.update(doom_id=doom_id, log_id=advances[target], time_raw=doom["_time"],
                       doom_exp_raw=int(doom["_exp"]))
            if doom_id in pills:
                row["pill"] = pills[doom_id]["name"]
            else:
                refs = []
                for trio in raw.strip(";").split(";"):
                    code, rank, value = map(int, trio.split(","))
                    t = inner[code]
                    if not 1 <= rank <= t["_Max"] or t["_Level2"] > level:
                        raise ValueError(("内修重数或解锁等级不符", level, trio))
                    refs.append({"id": code, "name": t["_Name"], "rank": rank, "value_raw": value,
                                 "costs": [int(t[f"_Cost{i}"]) for i in range(1, rank + 1)]})
                if len({r["id"] for r in refs}) != 3 or len(refs) != 3:
                    raise ValueError(("渡劫内修引用异常", level))
                row["inner_candidates"] = refs
                row["scope"] = "内修候选按编号与重数试算，第三项含义待核。天劫原值不计入突破修为。"
        result.append(row)
    return result


def _body(db, logs, image):
    events = {}
    for key, text in logs:
        match = re.search(r"(淬体|炼体)成功，肉身境界提升到：【(.+?)】", text)
        if match:
            if match[2] in events:
                raise ValueError(("重复的肉身晋升记录", match[2]))
            events[match[2]] = (key, match[1])
    steps = [(group["realm"] + str(s["stage"]) + "阶", s) for group in image for s in group["steps"]]
    # Keep both names on these positional matches. Figure 14 has no APK identifiers.
    aliases = {"金身之躯": "金骨之躯", "万象之躯": "万象之力"}
    result = []
    for level, name in db.execute("SELECT _ID,_Name FROM apk_tablebodylevel ORDER BY _ID"):
        row = {"name": name, "level_id": level, "source": APK}
        if level > 1:
            row["arrival_log_id"], row["arrival_action"] = events[name]
        if level <= len(steps):
            label, s = steps[level - 1]
            realm = re.sub(r"\d+阶$", "", label)
            if label.replace(realm, aliases.get(realm, realm)) != name:
                raise ValueError(("图14阶序变化", label, name))
            row.update(source_image=14, image_name=label, name_match=label == name,
                       liquid=s["liquid"], hp=s["hp"], defense=s["defense"])
        result.append(row)
    return result


def _channels(db, levels, body):
    # Link to the existing craft_recipes and sect_crafting records by description and name.
    aid, formula = db.execute("""SELECT i._Name, f._dan FROM apk_tableitem i
        JOIN apk_tableelixirsformula f ON f._itemid=i._ID AND f._name=i._Name
        JOIN apk_tablefairygangelixirs g ON g._Dan=f._dan AND g._Name=f._name
        WHERE i._ID=1237 AND i._Desc LIKE '%冲开自身肉身穴位%'""").fetchone()
    points = defaultdict(list)
    for r in db.execute("SELECT * FROM apk_tablechannelpoint ORDER BY _Jingmai,_Index"):
        points[r["_Jingmai"]].append({"index": r["_Index"], "id": r["_ID"], "name": r["_Name"]})
    result = []
    for r in db.execute("SELECT * FROM apk_tablebodychannel ORDER BY _ID"):
        group = points.pop(r["_ID"])
        if [p["index"] for p in group] != list(range(1, r["_Xue"] + 1)):
            raise ValueError(("经脉穴位序号异常", r["_ID"]))
        level = r["_Level"]
        result.append({"name": r["_Name"], "id": r["_ID"], "point_count": r["_Xue"], "points": group,
                       "level_raw": level, "realm_candidate": levels[level], "body_candidate": body[level],
                       "exp_raw": r["_Exp"], "aid_name": aid, "aid_formula_id": formula, "source": APK,
                       "scope": "境界和肉身表均包含该等级号。解锁条件、_Exp 单位及每穴用量待核。"})
    if points:
        raise ValueError(("穴位缺少所属经脉", list(points)))
    return result

def build_ascend_links(db):
    images = {x["source_image"]: x["records"] for x in json.loads(CORE.read_text(encoding="utf-8"))
              if x.get("source_image") in (14, 27)}
    levels = dict(db.execute("SELECT _level,_name FROM apk_tablelevel ORDER BY _level"))
    dooms = {r["_level"]: r for r in db.execute("SELECT * FROM apk_tabledoom ORDER BY _level")}
    logs = list(db.execute("SELECT _ID,_Word FROM apk_tablelevellog ORDER BY _ID"))
    pills = _pills(db, levels, dooms)
    body = _body(db, logs, images[14])
    sections = {"ascend_breakthroughs": _breakthroughs(db, levels, dooms, pills, logs, images[27]),
                "ascend_pills": list(pills.values()), "ascend_materials": _materials(db, levels),
                "ascend_body": body,
                "ascend_channels": _channels(db, levels, {x["level_id"]: x["name"] for x in body})}
    findings = {
        "doom": "21 条非零 _needitem 的丹药描述全部对应 _level+10 的目标境界。其间小阶按顺序与日志匹配，末行211超出境界表。_time、_exp 原值用途待核。",
        "doommaterial": "85 种材料 _ID 连物品。_Up1 至 _Up3 的 255 组属性值逐项核对描述，2攻、3防、4生命、5闪避、7暴击。_Level=10 的五种未明示境界。",
        "bodychannel": "8 脉 _Xue 与穴位行数逐一相等。_Level 同时落入境界及肉身键域，无法单凭编号判定指向。_Exp 保留原值。",
        "channelpoint": "195 穴按 _Jingmai 连经脉 _ID，各脉 _Index 从 1 连续至 _Xue。物品1237破脉丹说明可助冲穴，按物品号和名称核对仙宗丹方152，未推算每穴粒数。",
        "bodylevel": "300 阶名称与晋升日志比对。图14前80阶中金身之躯、万象之躯与配置金骨之躯、万象之力共20阶仅按位置候选关联。表中没有逐阶消耗。",
        "levellog": "按目标阶名核对筑基至准圣的210条渡劫日志与299条肉身晋升日志。升至千山之躯10阶日志写淬体，升至一转金身1阶改写炼体。日志未列成本。",
        "level": "189 条非空 _doom 各含3组三元组。按 tablehelpcontent 第4条的内修提示，567个首项均匹配已解锁内修，第二项均在重数范围，末项20或30未认定为成功率。",
        "elixirsformula": "15 个同名渡劫丹配方中第2至15项按原料编号查到炼丹炉。备料仅按三宗宝库实际兑换条目试算，保留异常原料名。"
    }
    return sections, [{"table": "table" + key, "source": APK, "finding": finding}
                      for key, finding in findings.items()]


def _path(records, start_level, target_level):
    if type(start_level) is not int or type(target_level) is not int or not 1 <= start_level < target_level:
        raise ValueError("起始和目标应为递增的整数等级编号")
    indexed = {r["level_id"]: r for r in records}
    if (target_level - start_level > len(indexed)
            or any(k not in indexed for k in range(start_level, target_level))):
        raise ValueError("缺少所选阶段的配置")
    return [indexed[k] for k in range(start_level, target_level)]


def _natural(value):
    if type(value) is not int or value < 0:
        raise ValueError("数量应为非负整数")
    return value


def ascend_budget(breakthroughs, start_level, target_level, *, trained=None, balance=0):
    """Compare figure 27 thresholds with an optional max-of-referenced-ranks scenario."""
    path = _path(breakthroughs, start_level, target_level)
    _natural(balance)
    ranks = {}
    for key, rank in (trained or {}).items():
        if not str(key).isdecimal() or not 1 <= int(key) <= 103 or int(key) in ranks:
            raise ValueError("内修编号无效或重复")
        if _natural(rank) > (1 if int(key) == 1 else 10):
            raise ValueError("内修重数超出范围")
        ranks[int(key)] = rank
    missing = [x["name"] for x in path if "xp_display" not in x]
    xp = None if missing else sum(x["xp_display"] for x in path)
    candidates = {}
    for step in path:
        for ref in step.get("inner_candidates", []):
            code = ref["id"]
            if code not in candidates or ref["rank"] > candidates[code]["rank"]:
                candidates[code] = ref
    # IDs 12 and 50 both have the name 丹灵. Preserve their costs independently.
    extra = [{"id": code, "name": r["name"], "trained": ranks.get(code, 0),
              "candidate_rank": r["rank"], "cost": sum(r["costs"][ranks.get(code, 0):])}
             for code, r in candidates.items()]
    total = sum(r["cost"] for r in extra)
    return {"start": path[0]["name"], "target": path[-1]["target"], "xp_display_sum": xp,
            "missing_xp": missing, "xp_gap": None if missing else max(0, xp - balance),
            "pill_names": [x["pill"] for x in path if "pill" in x],
            "candidate_inner_costs": extra, "candidate_inner_total": total,
            "gap_with_candidates": None if missing else max(0, xp + total - balance),
            "scope": "图27各当前阶显示值相加。可选内修情景按各编号最高引用重数扣已练，未填按0。未计失败或成功率。"}


def body_budget(body, start_level, target_level):
    """Sum figure 14 current-stage rows; report positional joins explicitly."""
    path = _path(body, start_level, target_level)
    if any("source_image" not in step for step in path):
        raise ValueError("图14仅覆盖一转金身前80阶")
    return {"source_image": 14, "steps": len(path),
            **{k: sum(x[k] for x in path) for k in ("liquid", "hp", "defense")},
            "name_differences": [x["image_name"] for x in path if not x["name_match"]],
            "scope": "按图14把每行视作从该阶升下一阶，异名按图中阶序对照。属性为图示合计。"}


def exchange_budget(offer, times, stock=None):
    """Compute one sect offer independently; no assumed refresh, access or stacking."""
    if not 1 <= _natural(times) <= offer["limit_raw"]:
        raise ValueError("兑换次数须为正且不能超过配置上限")
    need = {k: v * times for k, v in offer["cost"].items()}
    return {"sect": offer["sect"], "count": times * offer["count"], "cost": need,
            "shortfall": {k: max(0, v - _natural((stock or {}).get(k, 0))) for k, v in need.items()}}
