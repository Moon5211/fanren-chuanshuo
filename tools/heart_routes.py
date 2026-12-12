"""Compare guide 670104113182146655, image 6, with 1.1.6 defense skills.

Only exact skill names link the two sources. The manual's name, the place
listed by the guide, and the insight stone's ID pool are separate evidence.
"""
from collections import Counter

if __package__:
    from .decision_data import APK
else:
    from decision_data import APK


_GUIDE = "670104113182146655"
# Seven-star chart row and related APK spelling. Never use these as join keys.
_SPELLINGS = ((13, "缥缈心法", "飘渺心法"), (17, "紫宵心法", "紫霄心法"))
_STONE_SCOPE = "入池不代表已学、必得或唯一出处。灵识碎片按单次列出，_Need 保留原值。"


def _index(rows, field):
    out = {}
    for r in rows:
        key = r[field]
        if key in out:
            raise ValueError(("心法证据键重复", field, key))
        out[key] = r
    return out


def _stone(skill, stones):
    ids = skill["stone_ids"]
    if not ids:
        return None
    if len(ids) != 1 or ids[0] not in stones:
        raise ValueError(("悟道碑编号无效", skill["id"], ids))
    gate = stones[ids[0]]
    if (gate["star"] != skill["grade_raw"] or type(gate["fragments"]) is not int
            or gate["fragments"] <= 0 or type(gate["level_id"]) is not int
            or not 1 <= gate["level_id"] <= 141):
        raise ValueError(("心法与碑档不符", skill["id"], gate["id"]))
    return dict(gate, table="tablewudaobei", scope=_STONE_SCOPE)


def _manual(skill):
    """A book candidate can corroborate an image without becoming the default base."""
    candidate = skill.get("book_candidate")
    if not candidate:
        return skill["base"]
    if (skill["base"] is not None or skill.get("unresolved_book")
            or candidate["description_titles"] != [skill["name"]]
            or type(candidate["base"]) is not int or candidate["base"] <= 0):
        raise ValueError(("心法书籍候选与学习说明矛盾", skill["id"]))
    return candidate["base"]


def build_heart_routes(sections, picture):
    """Return the union of chart rows and stone-listed skills up to the 141 boundary."""
    if (picture["guide_id"],picture["ordinal"]) != (_GUIDE,6):
        raise ValueError("需提供地府全阶段实用指南第6图")
    records = picture["records"]
    lengths = {6:30,7:32,8:17,9:17,10:14,11:9}
    positions = Counter((r["stars"],r["row"]) for r in records)
    if positions != Counter((star,n) for star,size in lengths.items() for n in range(1,size+1)):
        raise ValueError("心法图星级或行号不完整")
    evidence = {k:picture[k] for k in ("guide_id","ordinal","source_post","image_url","file",
                                       "image_version","author","post_edited_unix")}
    chart = _index(records, "name")
    skills = _index((s for s in sections["skill_upgrades"] if s["effect"] == "增加防御"), "name")
    stones = _index(sections["insight_costs"], "id")
    variants = {}
    for row,printed,other in _SPELLINGS:
        fig = chart.get(printed)
        if not fig or (fig["stars"],fig["row"]) != (7,row) or other in chart:
            raise ValueError(("心法图异文行号有变",row,printed))
        variants[printed] = (other,row)
        variants[other] = (printed,row)
    fragments = {r["raw"]["_Gfa"]:r for r in sections.get("underworld_books",())}
    # A chart-only name and a similarly spelled stone-only name get separate rows.
    names = list(chart) + [s["name"] for s in sorted(skills.values(), key=lambda row:row["id"])
                           if s["name"] not in chart and s["stone_ids"] and 6 <= s["grade_raw"] <= 11]
    result = []
    for name in names:
        fig, skill = chart.get(name), skills.get(name)
        stone = _stone(skill,stones) if skill else None
        stars = fig["stars"] if fig else skill["grade_raw"]
        if stars == 11 and (not stone or stone["level_id"] != 141):
            continue
        if stone and (stars == 11) != (stone["level_id"] == 141):
            raise ValueError(("金仙准备项境界不符",name))
        image_source = fig["source"] if fig else None
        compared = _manual(skill) if skill else None
        delta = compared - fig["initial"] if fig and compared is not None else None
        route = dict(name=name, stars=stars, preparation_only=stars==11,
                     match="exact" if fig and skill else "guide_only" if fig else "apk_only",
                     source=picture["source_post"] if fig else APK, apk_version=APK if skill else None,
                     picture=dict(evidence, row=fig["row"]) if fig else None,
                     guide_source=image_source, initial=fig["initial"] if fig else None,
                     attribute=fig["attribute"] if fig else None, running=fig["running"] if fig else None,
                     skill_id=skill["id"] if skill else None, item_id=skill["item_id"] if skill else None,
                     item_name=skill["item_name"] if skill else None,
                     grade_raw=skill["grade_raw"] if skill else None,
                     stars_match=skill["grade_raw"]==stars if fig and skill else None,
                     apk_base=skill["base"] if skill else None, apk_minus_initial=delta,
                     initial_conflict=delta!=0 if delta is not None else None,
                     in_stone_pool=stone is not None if skill else None, stone=stone,
                     scope="图示初始、属性、运转分别保留。星级不代替数值，图示出处不保证现行获取条件。")
        if name in variants:
            alternate,number = variants[name]
            route.update(variant_name=alternate,variant_guide_row=number,
                         variant_note="字形有异，分列待核。图表按星级和行号统计，悟道碑按技能 ID 统计，两者不相加。")
        if skill:
            if skill.get("book_candidate"):
                route["book_candidate"] = dict(skill["book_candidate"])
                route["comparison_basis"] = "书籍说明候选，须持有并指定对应书号方可试算"
            elif skill.get("unresolved_book"):
                route["unresolved_book"] = dict(skill["unresolved_book"])
            if skill["item_id"] in fragments:
                link = fragments[skill["item_id"]]
                if link["book"]["_Name"] != name or link["fragment"]["_ID"] != link["raw"]["_PropID"]:
                    raise ValueError(("黄泉路心法残页不符", name))
                route["fragment"] = dict(table=link["table"], item_id=link["fragment"]["_ID"],
                                         name=link["name"], scope=link["applies"])
        result.append(route)
    return result


def attach_heart_sources(db, sections, maps):
    """Add evidence for the acquisition channel. Do not infer drop chances or a floor unlock."""
    if __package__:
        from .decision_data import pairs
    else:
        from decision_data import pairs
    routes = sections["heart_routes"]
    by_item = _index((r for r in routes if r["item_id"] is not None),"item_id")
    by_skill = _index((r for r in routes if r["skill_id"] is not None),"skill_id")
    levels = {r["level_id"]:r["name"] for r in sections["ascend_breakthroughs"]}
    for s in sections["ancient_tower"]:
        for reward in s["rewards"]:
            item = reward["item_id"]
            if item not in by_item:
                continue
            r = by_item[item]
            if reward["name"]!=r["name"] or reward["base"]!=r["apk_base"] or "tower" in r:
                raise ValueError(("望仙楼奖励无法核对",s["id"],item))
            label = r["guide_source"]
            if not label.startswith("望仙楼") or not label.endswith("层"):
                raise ValueError(("望仙楼出处冲突",r["name"]))
            number = int(label[3:-1])
            r["tower"] = dict(table=s["table"],reward_id=s["id"],guide_floor=number,
                              conflict=number!=s["id"],npc_id=s["npc_id"],
                              scope="配置的奖励编号与图示楼层分列。不将对手等级当作角色解锁条件。")
    for code,raw,words in db.execute("SELECT _ID,_Reward,_Word1 FROM apk_tablefindgang WHERE _Reward<>''"):
        for item,count in pairs(raw):
            if item in by_item:
                r = by_item[item]
                if r["name"] not in words or r["guide_source"]!="寻仙问道":
                    raise ValueError(("寻仙问道文案或来源不符",code))
                realm, = [term for term in ("仙界宗门","神界宗门") if term in words]
                r.setdefault("search_rewards",[]).append(dict(table="tablefindgang",id=code,
                    text_context=realm,count=count,scope="仅代表该事件奖励，不是出窍或必得。"))
    for pool in sections["path_manuals"]:
        for candidate in pool["candidates"]:
            if candidate["id"] not in by_skill:
                continue
            r = by_skill[candidate["id"]]
            if r["name"]!=candidate["name"] or r["guide_source"] not in ("无名功法","无名心法"):
                raise ValueError(("无名功法候选异名",r["name"]))
            r["pool"] = dict(item_id=pool["item_id"],name=pool["name"],table=pool["table"],
                             candidates=len(pool["candidates"]),scope=pool["scope"])
    pearl, = db.execute("SELECT _ID FROM apk_tableitem WHERE _Name='龙珠'")
    for sea,name,level,shop,slot,manual,raw,cost in db.execute("""
            SELECT f._ID,f._Name,f._Level,f._Treasury,t._ID,t._Name,t._Get,t._Need
            FROM apk_tablefogsea f JOIN apk_tabledragontreasure t ON t._KuID=f._Treasury
            WHERE t._Name LIKE '%心法'"""):
        (item,qty), = pairs(raw)
        (currency,n), = pairs(cost)
        r = by_item[item]
        if (r["name"]!=manual or r["guide_source"]!="迷雾海" or currency!=pearl[0]
                or n<=0 or qty!=1 or "sea" in r):
            raise ValueError(("迷雾海商店心法引用异常",slot))
        r["sea"] = dict(source="tablefogsea._Treasury → tabledragontreasure._KuID",
                        sea_id=sea,sea=name,shop_id=shop,offer_id=slot,level_id=level,
                        realm=levels[level],pearls=n,scope="海域等级与报价。未证明进入后即可兑换。")
        r["preparation_only"] = level==141
        r["outside_level_scope"] = level>141
    shops = _index(maps["xuantian_treasures"],"name")
    sky = [r for r in maps["xuantian_growth"] if r["name"]=="无字天书"]
    for r in routes:
        if r["guide_source"]=="无字天书":
            entry, = [s for s in sky if s.get("skill")=="心法" and s["stars"]==r["stars"]]
            store = shops["无字天书"]
            if entry["base"]!=r["apk_base"] or entry["base"]!=r["initial"]:
                raise ValueError(("无字天书初值冲突",r["name"]))
            r["blank_book"] = dict(order=entry["order"],source=entry["source"],ordinal=entry["ordinal"],
                cost=entry["cost"],realm=entry["realm"],cumulative=entry["cumulative"],
                if_shop_price=entry["cumulative"]-sky[0]["cost"]+store["cost"],scope=entry["scope"])
        if r["guide_source"]=="天引罗盘":
            s = shops["天引罗盘"]
            r["compass"] = dict(trial=s["trial"],realm=s["realm_if_sequential"],first_cost=s["cost"],
                                source=s["source"],scope="图示来源。罗盘兑换条件不是单本心法的保底。")
        if r.get("fragment"):
            r["preparation_only"] = True
            r["fragment"].update(guide_level_id=141,paragraphs=[13,15,18],
                condition="图源帖称地府需金仙、冥界末图北域及1000功德或100上品灵石。仅作开启准备。")
