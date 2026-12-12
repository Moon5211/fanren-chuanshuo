"""Read-only joins for mortal exploration events and twelve medicinal ingredients.

Event quantities, task rewards, farming yields and shop prices have distinct
units. No row here estimates an automatic exploration probability.
"""
from collections import defaultdict

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


# Selected by tableitem ID, not by icon or a substring match with 洞府灵草 (55).
HERBS = frozenset((65, 66, 67, 68, 69, 73, 766, 767, 768, 769, 770, 771))


def _ids(value):
    return tuple(int(k) for k in value.strip(";").split(";") if k)


def _events(db, items, audit):
    maps = {r["_ID"]: r for r in db.execute("SELECT _ID,_ID2,_Name,_Name2 FROM apk_tablemap")}
    worlds = {k: _ids(v) for k, v in db.execute("SELECT _mapid1,_mapid2 FROM apk_tablethreeworldpower")}
    region_group = {}
    for group, raw in db.execute("SELECT _mapid1,_mapid2 FROM apk_tabletravelmap"):
        regions = _ids(raw)
        if not regions or group in worlds and worlds[group] != regions:
            raise ValueError(("Travel/world map mismatch", group))
        for key in regions:
            if key in region_group or key not in maps or maps[key]["_ID2"] != group:
                raise ValueError(("Invalid region linkage", group, key))
            region_group[key] = group

    if not worlds.keys() <= set(region_group.values()):
        raise ValueError("Three-world groups missing from travel map")
    results = []
    for i in range(1, 4):
        table = f"tablemapexploreevent{i}"
        seen = set()
        for key, raw, text in db.execute(f"SELECT _mapid,_reward,_word FROM apk_{table} ORDER BY _mapid"):
            if key in seen or key not in region_group or region_group[key] in worlds or "妖兽首领" not in text:
                raise ValueError(("Unexpected event scope", table, key))
            seen.add(key)
            (item, count), = pairs(raw)
            if item not in items or count < 1:
                raise ValueError(("Invalid reward", table, key, raw))
            m = maps[key]
            results.append({
                "name": items[item], "map": m["_Name2"], "region": m["_Name"],
                "map_id": key, "group_id": region_group[key], "item_id": item, "quantity": count,
                "source": APK, "table": table, "id": key, "reward_raw": raw,
                "condition": "凡界寻找妖兽首领时的事件配置，数量按单次事件列出。触发率未知，不计自动出窍收益。",
                "probability": None,
            })
        if seen != {key for key, group in region_group.items() if group not in worlds}:
            raise ValueError(("Missing mortal event regions", table))
        audit(table, f"{len(seen)} 条按分域 ID 关联凡界地图。_reward 按物品 ID 与数量解析，未提供触发概率。")
    collisions = sum(row["map_id"] in worlds for row in results)
    audit("tabletravelmap", f"拆分 _mapid2 后核对 {len(region_group)} 个分域的 tablemap._ID2 与所属组号。"
          f"若把事件 _mapid 当三界组号，会误配 {collisions} 条奖励。")
    audit("tablethreeworldpower", f"{len(worlds)} 个三界组的分域序列与旅行表按相同组号核对。组号和分域 ID 有重叠。")
    return results


def _herbs(db, items, audit):
    result = []
    seeds = defaultdict(list)

    def add(item, kind, table, key, condition, **details):
        result.append(dict(name=items[item], item_id=item, kind=kind, source=APK, table=table, id=key,
                           condition=condition, **details))

    crops = list(db.execute("SELECT * FROM apk_tablelingcao ORDER BY _ID"))
    seed_ids = {r["_Seed"] for r in crops if r["_Item"] in HERBS}
    for sect, table in (("凡宗", "tablegangtreasure"), ("仙宗", "tablefairygangtreasure"),
                        ("神宗", "tablegodgangtreasure")):
        for r in db.execute(f"SELECT * FROM apk_{table} ORDER BY _Index"):
            item = r["_ItemID"]
            if item not in HERBS and item not in seed_ids:
                continue
            cost = [{"item_id": i, "name": items[i], "quantity": n} for i, n in pairs(r["_Need"])]
            offer = dict(sect=sect, cost=cost, quantity=r["_ItemNum"], limit_raw=r["_MaxTimes"],
                         type_raw=r["_Type"], show_raw=r["_Show"] if "_Show" in r.keys() else None)
            if item in HERBS:
                add(item, "sect_exchange", table, r["_Index"], "对应宗门宝库单笔兑换，上限为配置原值，刷新周期未确认。", **offer)
            else:
                seeds[item].append(dict(table=table, id=r["_Index"], **offer))

    titles = dict(db.execute("SELECT _quality,_name FROM apk_tableherbaltitle"))
    descriptions = dict(db.execute("SELECT _ID,_Desc FROM apk_tableitem WHERE _ID IN (SELECT _Seed FROM apk_tablelingcao)"))
    for r in crops:
        item, seed = r["_Item"], r["_Seed"]
        if item not in HERBS:
            continue
        title = titles[r["_Need"]]
        if (items[item] != r["_Name"] or items[item] not in items[seed] or title not in descriptions[seed]
                or not 0 <= r["_Min"] <= r["_Max"]):
            raise ValueError(("Herb/seed mismatch", item, seed))
        add(item, "cultivation", "tablelingcao", r["_ID"],
            "灵药园种植，须有种子并满足灵植称号。区间未假设均匀分布，种子商店限额未假设刷新周期。",
            seed_item_id=seed, seed=items[seed], seed_offers=seeds[seed],
            required_title=title, title_id=r["_Need"], minimum=r["_Min"], maximum=r["_Max"],
            time_raw=r["_Time"], min_time_raw=r["_MinTime"], cost_raw=r["_cost"], hidden_raw=r["_Hide"])
    audit("tableherbaltitle", f"{len(seed_ids)} 种药材按 tablelingcao._Need 对应 _quality，并比对种子说明中的灵植称号。")

    for key, raw, text in db.execute("SELECT _ID,_Reward,_Word1 FROM apk_tablefindgang WHERE _Reward<>'' ORDER BY _ID"):
        (item, count), = pairs(raw)
        if item not in HERBS:
            continue
        if items[item] not in text or ("仙界宗门" not in text and "修真门派" not in text):
            raise ValueError(("Unverified findgang condition", key))
        stage = "仙界宗门" if "仙界宗门" in text else "修真门派"
        add(item, "sect_search", "tablefindgang", key,
            f"寻访{stage}未果时的特定事件。只计命中此事件后的奖励，非每次寻访必得。",
            quantity=count, probability=None, reward_raw=raw)
    audit("tablefindgang", "用 _Word1 核对寻访对象与药材名。_Reward 为命中相应事件的奖励，不代表自动出窍。")

    texts = dict(db.execute("SELECT _ID,_Word FROM apk_tablethreeworldtext"))
    grouped = defaultdict(list)
    for r in db.execute("SELECT * FROM apk_tablethreeworldtourtreasure ORDER BY _ID"):
        item = r["_ItemID"]
        if items[item] != r["_Name"]:
            raise ValueError(("Tour item mismatch", item))
        if item not in HERBS:
            continue
        refs = (r["_Word1"], r["_Word2"], r["_Word3"])
        if not all(items[item] in texts[n] for n in refs):
            raise ValueError(("Tour text mismatch", item, refs))
        grouped[item, r["_Number"], refs].append(r["_ID"])
    for (item, count, refs), keys in grouped.items():
        add(item, "tour_treasure", "tablethreeworldtourtreasure", keys[0],
            "三界游历采集事件。_Number 保留原值，重复行不等于概率权重，不能推定自动出窍产出。",
            number_raw=count, text_ids=list(refs), source_ids=keys, probability=None)
    audit("tablethreeworldtourtreasure", f"按物品、_Number 和三条文本引用分组，{sum(map(len, grouped.values()))} 条合并为 {len(grouped)} 组。")
    audit("tablethreeworldtext", "按 _Word1/2/3 的事件、说明和收获文本分别回查药材名，区分游历采集与自动出窍。")
    return sorted(result, key=lambda row: (row["item_id"], row["kind"], row["table"], row["id"]))


def build_loot(db):
    """Build deterministic sections for the JSON exporter using a read-only Row connection."""
    checks = []

    def audit(table, finding):
        checks.append(dict(table=table, source=APK, finding=finding))

    items = dict(db.execute("SELECT _ID,_Name FROM apk_tableitem"))
    sections = {"map_event_rewards": _events(db, items, audit), "herb_sources": _herbs(db, items, audit)}
    return sections, checks
