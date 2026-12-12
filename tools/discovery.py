"""Compact Chinese lookup shared by SQLite-free readers and the local CLI."""
from collections import defaultdict
import json
import re

ALIASES = {"天一":"梵度天","天1":"梵度天","人参":"千年人参","何首乌":"千年何首乌","虫草":"千年虫草",
           "荣华天7功德":"荣华7功德","防御符":"坤地符","攻击符":"乾天符","攻击丹":"洗髓丹","防御丹":"浑天丹"}
NUMERALS = "零一二三四五六七八九十"
GRADES = list(NUMERALS)+["十"+c for c in NUMERALS[1:10]]
TOPICS = {
    "灵地位置": [43,44,45], "仙宗遗址": [18,19,20,21], "天玄秘境":[12], "境界解锁":[1],
    "三界重要Boss":[5], "普通守关":[15], "功德任务":[5], "星君":[16], "内修":[28],
    "秘藏":[11], "丹器熟练度":[33], "养魂丹升级":[29], "功法性价比":[4], "聚灵阵":[3],
    "三界机缘":[13,18], "仙宗秘诀":[25], "奇珍会":[7], "玄天试炼":[10], "炼体":[14],
    "妖宠":[39,40,41], "本命法宝":[42], "炼丹":[47], "炼器":[48], "酿酒":[49]}
DOMAINS = {
    "攻略补充":["public_guide_facts","public_search"],
    "金仙前":["pre_jinxian","gear_gates","pill_decisions","treasure_steps","ascend_breakthroughs","ascend_pills","inner_ranks","merit_routes","sect_ranks","stage_unlocks","heart_routes","pet_aptitude"],
    "妖宠资质":["pet_aptitude"],
    "器纹":["gear_runes","gear_rune_ui","gear_rune_panels"],
    "重铸":["gear_rune_ui","gear_rune_panels","gear_equipment","gear_refinement"],
    "炉具":["furnace_upgrades","smith_titles","craft_recipes","sect_market"],
    "功德任务":["merit_routes","merit_policy","merit_opponents","merit_npc_references","world_offices"],
    "灵地异版":["spirit_field_variants","spirit_field_comparison"],
    "出战队列":["combat_effects","combat_apk_rules","spell_study"],
    "法术精研":["spell_study","combat_effects","combat_apk_rules"],
    "地图":["region_guards","world_offices","world_shops","stage_unlocks","spirit_field_comparison","spirit_field_rewards","attribute_sites","ruin_sites","ruin_nodes",
          "ruin_reward_groups","tianxuan_nodes","tianxuan_skills","mortal_encounters","map_walks"],
    "功法":["skill_upgrades","heart_routes","insight_costs","root_effects","skill_time_evidence"], "炼体":["body_manuals"],
    "出窍折价":["exploration_estimates"],
    "心法来源":["heart_routes","insight_costs"],
    "修为":["inner_training","inner_ranks","inner_presets","core_image_review"],"炼制":["stat_pills","craft_recipes","craft_manuals","craft_ranks","craft_offers","herb_seeds","wine_costs"],
    "门派":["sect_market","sect_ranks","sect_crafting"], "战斗":["combat_effects","combat_apk_rules","talisman_stat_buffs","merit_opponents","client_numeric_evidence"],
    "妖宠":["pet_blood_growth","pet_technique_comparison"],
    "洞府":["spirit_production","farm_capacity","attendant_costs","formation_costs"],
    "秘藏":["cauldron","treasure_decisions","treasure_steps","xuantian_treasures","xuantian_growth"], "本命法宝":["artifact_effects","artifact_symbols"],
    "出窍":["exploration_summary","exploration_samples","exploration_costs","quickpass_ui","map_event_rewards","herb_sources","liquid_conversion"], "试炼":["unlock_rewards"],
    "迷雾之海":["combat_apk_rules"],"版本":["version_evidence","decision_conflicts","apk_audit","client_tables"]}

DOMAIN_PREFIXES = {
    "装备":"gear_", "妖宠":"pet_", "渡劫":"ascend_", "宗门":"sect_", "剑道":"sword_",
    "冥界":"underworld_", "三界机缘":"tour_", "紫府":"residence_", "妖界祖庭":"hermit_",
    "秘境":"ruin_deep_", "儒圣":"scholar_", "神墟":"divine_", "荒域":"frontier_",
    "玄天试炼":"xuantian_trial_", "先天大道":"path_", "副职":"vocation_", "轮回":"fate_",
    "三宗":"clan_", "历法":"destiny_", "活动":"legacy_", "遗迹":"relic_", "上古":"ancient_",
    "养魂":"vocation_soul", "悟道茶":"vocation_tea", "储物扩容":"vocation_bags", "天玄宝库":"tianxuan_vault"}


def material_use(sections, observed):
    mats = defaultdict(lambda: {"used_by": [], "exchange": [], "observed_per_100": {}})
    for k in ("craft_recipes","wine_costs","formation_costs","artifact_symbols"):
        for row in sections[k]:
            if not row.get("planning_eligible",True):
                continue
            for name, cost in row.get("ingredients", row.get("cost", {})).items():
                mats[name]["used_by"].append([row["name"], cost, row.get("kind",k), row.get("item_confirmed")])
    for r in sections["sect_market"]:
        mats[r["name"]]["exchange"].append([r["sect"],r["id"],r["count"],r["cost"]])
    for area, data in observed.items():
        for material, rate in data["materials"].items():
            name = ALIASES.get(material,material)
            mats[name]["observed_per_100"][area] = [round(rate["per_100_rounds"], 5), rate["rounds"]]
    return [{"name": k, **v} for k,v in sorted(mats.items())]


def build_lookup(joins, sections, effects, images, core, placements, aliases, shards, write, additional=()):
    paths = defaultdict(lambda: defaultdict(set))
    for key, rows in [*sections.items(), ("combat_effects",effects)]:
        for r in rows:
            if "name" in r:
                paths[r["name"]][key].add(placements[id(r)])
            if key in ("merit_routes","furnace_upgrades"):
                paths[r["display_name"]][key].add(placements[id(r)])
            if key in ("stage_unlocks","ruin_sites","region_guards"):
                col = {"stage_unlocks":"stage","ruin_sites":"sect","region_guards":"boss"}[key]
                paths[r[col]][key].add(placements[id(r)])
            if key == "region_guards":
                for name in r["area_templates"]:
                    paths[name][key].add(placements[id(r)])
            if key == "map_event_rewards":
                for name in (r["map"],r["region"]):
                    paths[name][key].add(placements[id(r)])
            if key == "tour_mentors":
                for name in (r["dialogue_name"],"大能传道"+r["stat"]+str(r["points"])):
                    paths[name][key].add(placements[id(r)])
            if key == "tianxuan_vault":
                paths[r["display_name"]][key].add(placements[id(r)])
    for r in images:
        image = r["source_image"]
        if image in (5,15,25,27,28,35,46):
            for entry in r.get("records", []):
                name = next((entry[k] for k in ("target","map","name","realm") if entry.get(k)),None)
                if name:
                    paths[name][f"图{image:02}"].add(placements[id(r)])
    codes = sorted({key for targets in paths.values() for files in targets.values() for key in files})
    lookup = {name:i for i,name in enumerate(codes)}
    route = [{"name": name,"refs":{k:[lookup[p] for p in sorted(v)] for k,v in row.items()}}
             for name,row in sorted(paths.items())]
    parts = shards("lookup/by_name", route)
    ranges = {}
    for row in route:
        part = placements[id(row)]
        ranges.setdefault(part,[row["name"],None])[1] = row["name"]
    domains = {k:{i:joins[i] for i in keys} for k,keys in DOMAINS.items()}
    for label,prefix in DOMAIN_PREFIXES.items():
        values = {k:v for k,v in joins.items() if k.startswith(prefix)}
        if values:
            domains.setdefault(label,{}).update(values)
    extra = {k:domains.pop(k) for k in DOMAIN_PREFIXES if k in domains and k not in DOMAINS}
    titles = [[r["title"], placements[id(r)],r["file"]] for r in additional]
    return write("lookup/index.json", {
        "extra_domains":write("lookup/domains.json",extra),
        "use":"优先看下方专题和原图编号。精确名称按 Unicode 排序读取闭区间 name_ranges 对应的一份文件，refs 中的整数是从 0 起算的 files 下标。",
        "source":"Android APK 1.1.6 历史快照与原图。图号按 source_index.json 回溯，产出按 exploration_samples 查样本，缺列不表示零。",
        "fields":{"materials.used_by":"[名称,每次用量,类别,产物名称和ID是否相符或不适用]",
                  "materials.exchange":"[门派,条目ID,产物数,单笔成本]","materials.observed_per_100":"[每百轮数量,观测轮数]"},
        "aliases":{**aliases,**ALIASES}, "topics":TOPICS,
        "additional":titles[:105],
        "additional_parts":shards("lookup/additional", titles[105:]) if len(titles)>105 else [],
        "images":{x["source_image"]:{"name":x["topic"],"link":x["image_url"],"table":x["table_part"],
                  "grids":x["record_parts"]} for x in core},
        "domains":{**domains,
                   "玄天秘藏":{i:p for i,p in joins.items() if i.startswith(("xuantian_","xutianding_","treasure_"))},
                   "昆仑墟":{i:p for i,p in joins.items() if i.startswith("kunlun_")}},
        "name_ranges":{p:ranges[p] for p in parts},"files":codes,"name_count":len(paths)})


def lookup(root, query, limit=5):
    if not isinstance(limit,int) or limit<=0:
        raise ValueError("limit must be positive")
    data = root / "data"
    cache = {}
    def read(p):
        if p not in cache:
            cache[p] = json.loads((data / p).read_text(encoding="utf-8"))
        return cache[p]
    joins = read("latest.json")["indexes"]
    idx = read(joins["quick_lookup"])
    if "extra_domains" in idx:
        idx["domains"].update(read(idx["extra_domains"]))
    query = query.strip()
    keyword = idx["aliases"].get(query,query)
    if re.search(r"(?:天|冥|魔)\d",keyword):
        names = {r["index"]:r["map"] for p in joins.get("exploration_estimates",()) for r in read(p)}
        keyword = re.sub(r"(?<![\u4e00-\u9fff])(?:天|冥|魔)\d+(?!轮|次|天|品|级|层|星|功德|\d)",
                         lambda m:names.get(m[0],m[0]),keyword)
    keyword = re.sub(r"(?<!\d)(1\d|[1-9])品",lambda m: GRADES[int(m[1])]+"品",keyword)
    keyword = re.sub(r"(始皇天|枉死地狱|荣华天|极风天|火山地狱)([东西南北])$",r"\1\2域",keyword)
    candidates = [row for part,(lo,hi) in idx["name_ranges"].items() if lo <= keyword <= hi
                  for row in read(part) if row["name"]==keyword]
    if not candidates and len(keyword) >= 2 and not keyword.isdigit() and keyword!="三界的图" and "灵地" not in keyword:
        candidates = [row for part in idx["name_ranges"] for row in read(part)
                      if keyword in row["name"] or len(row["name"])>=2 and row["name"] in keyword][:limit]
    found = []
    for candidate in candidates:
        name = candidate["name"]
        priority = {"ascend_pills":-1, "merit_opponents":1, "merit_routes":2}
        for kind, ids in sorted(candidate["refs"].items(), key=lambda pair:priority.get(pair[0],0)):
            results = []
            for i in ids:
                path = idx["files"][i]
                rows = read(path)
                if kind.startswith("图"):
                    rows = [r for t in rows if t["source_image"]==int(kind[1:]) for r in t.get("records",[])]
                for row in rows:
                    if kind=="tour_mentors" and name in (row["dialogue_name"],"大能传道"+row["stat"]+str(row["points"])):
                        results.append({"source":"data/"+path,"value":row})
                        continue
                    if kind=="region_guards" and name in row["area_templates"] and name != row["boss"]:
                        row = {"name":name,**row["area_templates"][name],"area":row["name"],
                               "scope":"分域关联模板，出场顺序和攻防血未知。守关王的参考攻击不适用于此模板。"}
                    if name in (row.get("name"),row.get("display_name"),row.get("target"),row.get("map"),row.get("realm"),
                                row.get("stage"),row.get("boss"),row.get("sect"),row.get("region")):
                        if kind=="materials":
                            row = dict(row,uses_count=len(row["used_by"]), used_by=row["used_by"][:limit],
                                       exchange=row["exchange"][:limit])
                        results.append({"source":"data/"+path, "value":row})
            found.append({"name":name,"kind":kind,"matches":len(results),"rows":results[:limit]})
    numbered = list(idx["topics"].get(query,idx["topics"].get(keyword, [])))
    if "灵地" in keyword:
        numbered = [43,44,45]
        grade = re.search("(十[一二三四五六七八九]?|[一二三四五六七八九])品",keyword)
        element = re.search("[金木水火土]",keyword)
        if grade:
            values = [{"source":"data/"+path,"value":row} for path in joins["spirit_field_comparison"]
                      for row in read(path) if row["grade"]==GRADES.index(grade[1])
                      and (not element or row["element"]==element[0])]
            agree = [row for row in values if row["value"]["comparison"]=="两表一致"]
            variants = [{"source":"data/"+path,"value":row} for path in joins.get("spirit_field_variants",[])
                        for row in read(path) if row["grade"]==GRADES.index(grade[1])
                        and (not element or row["element"]==element[0])]
            found.append({"kind":"灵地位置（仅展示图表与APK相同的坐标）","matches":len(agree),
                          "others":len(values)-len(agree),"rows":agree[:limit]})
            if variants:
                found.append({"kind":"灵地异版图与旧包一致，图43有异文","matches":len(variants),
                              "rows":variants[:limit]})
    if keyword=="三界的图":
        numbered = [5]
    images = [idx["images"][str(n)] for n in numbered]
    if len(keyword)>=2:
        titles = list(idx.get("additional",[]))
        for part in idx.get("additional_parts",[]):
            titles.extend(read(part))
        for title,path,file in [(s,p,f) for s,p,f in titles if keyword in s][:limit]:
            row, = [r for r in read(path) if r["file"]==file]
            parts = row.get("record_parts",[])
            sample = read(parts[0]) if parts else row["records"]
            found.append({"name":title,"kind":"攻略附图","source":"data/"+path,"file":file,
                          "link":row.get("image_url"),"post":row.get("source_post"),"review":row["review"],
                          "units":row["units"],"unresolved_regions":row["unresolved_regions"],
                          "matches":row.get("record_count",len(sample)),"rows":sample[:limit],"parts":parts})
    yield_rows = exploration_lookup(keyword, joins, read)
    estimates = []
    if any(w in keyword for w in ("折价","灵石推测","出窍推算","灵石估算")):
        estimates = [r for p in joins["exploration_estimates"] for r in read(p)
                     if r["map"] in keyword or keyword=="出窍折价"
                     or r["map"]=="梵度天" and keyword.startswith("天一")]
    if keyword.isdigit() or keyword.startswith("聚灵阵"):
        level = re.search(r"\d+",keyword)
        if level:
            for part in joins["spirit_array"]:
                for r in read(part):
                    if r["level"]==int(level[0]):
                        found.append({"kind":"聚灵阵原图节点","source":"data/"+part,"value":r})
            for part in joins["spirit_production"]:
                for r in read(part):
                    if r["level"]==int(level[0]):
                        found.append({"kind":"聚灵阵产出原值（不代表升级消耗）","source":"data/"+part,"value":r})
    supplemental = []
    if len(keyword)>=2:
        for path in joins.get("public_guide_facts",()):
            for row in read(path):
                if (yield_rows or re.match(r"^(天|冥|魔)\d",keyword)) and row["topic"]=="出窍":
                    continue
                terms = (row["subject"], row["metric"])
                if row["topic"]==keyword or any(keyword in term or term in keyword for term in terms):
                    supplemental.append(row)
        supplemental.sort(key=lambda r:(r["subject"]!=keyword, r["subject"] not in keyword,
                                        r["metric"]!=keyword, r["metric"] not in keyword,
                                        -len(r["subject"]) if r["subject"] in keyword else 0,
                                        r["basis"]!="版本公告", r["basis"]=="条件推算",
                                        len(r["subject"])))
    return {"keyword":keyword, "scope":idx["source"],"matches":found,"images":images,"exploration":yield_rows,
            "guide_facts":supplemental[:limit],"non_planning_estimates":estimates[:limit],
            "domain":idx["domains"].get(keyword,{}),
            "unit_reference":idx["fields"] if any(x["kind"]=="materials" for x in found) else {}}


def exploration_lookup(keyword, joins, read):
    """Look up a named map even when only its cost is known. Keep reported zeroes."""
    # Match explicit names first so 极风天一轮 and 玄胎天100轮 keep their 天.
    maps = [(r,p) for p in joins.get("exploration_costs",()) for r in read(p)]
    names = {r["name"] for r,_ in maps} | {r["area_name"] for r,_ in maps if r.get("area_name")}
    pattern = "|".join(re.escape(n) for n in sorted(names,key=lambda n:(-len(n),n)))
    if not pattern:
        return []
    query = re.sub(pattern+r"|天1(?!\d)|天一(?![星层品])", lambda m: ALIASES.get(m[0],m[0]), keyword)
    targets = {}
    for cost,path in maps:
        if cost["name"] in query or cost.get("area_name",cost["name"]) in query:
            targets[cost["name"]] = (cost, path)
    if not targets:
        return []
    rows = {r["map"]:(r["materials"],path)
            for path in joins["exploration_summary"] for r in read(path)}
    material_names = {ALIASES.get(s,s) for items,_ in rows.values() for s in items}
    material_names.update(r["name"] for path in joins.get("herb_sources",()) for r in read(path))
    wanted = {m for m in material_names if m in query}
    wanted.update(v for k,v in ALIASES.items() if v in material_names and k in query)
    result = []
    for area,(cost,cost_path) in targets.items():
        items,source = rows.get(area,({},None))
        all_items = (area == query or cost.get("area_name")==query or
                     any(w in query for w in ("出窍","掉落","产出","收益","药材","资源")))
        if not wanted and not all_items:
            continue
        selected = {k:v for k,v in items.items() if not wanted or ALIASES.get(k,k) in wanted}
        missing = sorted(wanted.difference(ALIASES.get(k,k) for k in selected))
        result.append(dict(map=area,observed=selected,missing_materials=missing,
                           source="data/"+source if selected else None,
                           cost_source="data/"+cost_path,stones_per_round=cost["stones_per_round"],
                           pass_condition=cost.get("pass_condition"),group_id=cost["group_id"],
                           rule_sources=["data/"+p for p in joins.get("quickpass_ui",())],
                           scope="自动出窍。样本缺项不作零，未用游历、种植或同星地图代替。"
                                 + ("没有该图已核对的结算批次。" if not source else "")))
    return result
