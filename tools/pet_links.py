"""Read-only joins for the historical Android pet tables. No server or account data."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def _row(table, key, name, **fields):
    return dict(name=name, id=key, table="table"+table, source=APK, **fields)


def _cost(items, entries):
    result = []
    for item, count in entries:
        if item not in items or count < 1:
            raise ValueError(("Invalid pet cost", item, count))
        result.append(dict(item_id=item, name=items[item]["_Name"], quantity=count))
    return result


EXP_SCOPE = ("_Exp2未见客户端直接读取。主情景按累计值相减，历史图3、4两例相符，"
             "仅图3能排除把下一行当单级需求。逐级加总只作对照。截图版本未注明，全等级实扣待核。")
GUIDE_ID = "417966507004266001"


def _check_growth_samples(levels):
    source = "research/round5_extra_battle_pk.json"
    data = json.loads((Path(__file__).resolve().parents[1] / source).read_text(encoding="utf-8"))
    for ordinal in (3, 4):
        image, = [r for r in data if r["guide_id"] == GUIDE_ID and r["ordinal"] == ordinal]
        pet = image["records"][0] if ordinal == 3 else image["pet"]
        row = levels[pet["level"] - 1]
        if (row["name"] != "妖宠" + pet["realm"] or row["exp_to_next"] != pet["needed"]
                or not 0 <= pet["xp"] < pet["needed"]):
            raise ValueError(("妖宠升级样本与相邻差不符", GUIDE_ID, ordinal))
        row["sample"] = dict(source=source, guide_id=GUIDE_ID, ordinal=ordinal,
                             url=image["source_post"], version=image["version"],
                             pet=pet["name"], progress=pet["xp"], needed=pet["needed"],
                             per_level_matches=pet["needed"] == row["per_level_to_next"])


def _aptitude_evidence(db, rows):
    """Separate evidence for displayed caps from evidence for actual random rolls."""
    root = Path(__file__).resolve().parents[1]
    guide = json.loads((root / "guides" / (GUIDE_ID + ".json")).read_text(encoding="utf-8"))
    p = {r["index"]:r["text"] for r in guide["paragraphs"]}
    if "资质【最高9星】" not in p[24] or "3星资质妖宠每次升级增加250~500攻击" not in p[25]:
        raise ValueError("Check the source of the three-star example")
    matching = [r["id"] for r in rows if r["bounds"]["attack"] == [250,500]]
    if matching != [3]:
        raise ValueError("Ambiguous three-star attack range")
    rows[2]["attack_example"] = dict(post=guide["url"], paragraphs=[24,25], author=guide["author"],
        edited=guide["edited"], version=None, stars=3, per_level=[250,500], stat="攻击",
        scope="攻略正文例值。没有给出随机端点是否可取。")
    talent, = db.execute("SELECT _Effect FROM apk_tablepettalent WHERE _ID=1 AND _Name='妖力Ⅰ'").fetchone()
    for filename, source, ordinal, star in (("evidence7_guard","696782784374506749",10,2),
                                            ("round5_extra_battle_pk",GUIDE_ID,3,5)):
        path = f"research/{filename}.json"
        pic, = (r for r in json.loads((root/path).read_text(encoding="utf-8"))
                if str(r["guide_id"]) == source and r["ordinal"] == ordinal)
        pet = pic["records"][0]
        steps = pet["level"] - 1
        if star != pet["qualification_stars"] or steps <= 0:
            raise ValueError(("Aptitude image mismatch", path))
        # Infer the intercept on one picture. Use the second for a separate cap check.
        if star == 2:
            if pet["talent"] != "妖力Ⅰ" or any(pet["bloodline"].values()):
                raise ValueError("Recheck cap modifiers")
            intercept = pet["critical"][1] - steps * rows[star-1]["bounds"]["crit"][1]
            fields = {"critical":"crit", "attack":"attack", "defense":"defense", "life":"hp"}
        else:
            # Bloodline and per-level talents obscure the other stats.
            fields = {"critical":"crit"}
        caps = {s:pet[k][1] for k,s in fields.items()}
        fits = [r["id"] for r in rows if all(
            intercept + steps*r["bounds"][s][1] + (talent if s=="attack" else 0) == value
            for s,value in caps.items())]
        if intercept != 500 or fits != [star]:
            raise ValueError(("Aptitude cap hypothesis no longer fits", source, fits))
        rows[star-1]["cap_example"] = dict(post=pic["source_post"],ordinal=ordinal,
            image=pic["file"],image_url=pic["image_url"],author=pic["author"],version=pic["version"],
            edited=pic["post_edited_unix"],evidence=path,stars=star,pet=pet["name"],level=pet["level"],
            observed_caps=caps,intercept_hypothesis=intercept,cap_increments=steps,
            fixed_bonus={"attack":talent} if star==2 else {},matching_rows=fits,
            scope=("按二星第2行暴击上限反推截距，用血防攻核对，攻击另计一次妖力Ⅰ。"
                   if star==2 else "沿用二星截距，独立核对五星暴击。血脉、天赋等可能改变其他三项。")
                   +"上限不等于升级实际加点。")


def _aptitude_potential(rows, potential, current, target):
    """Check the level gate separately from evidence about attribute gains."""
    if potential is None:
        return None
    ranks = {r["id"]:r for r in rows or ()}
    if type(potential) is not int or potential not in ranks:
        raise ValueError("潜力须为潜力表中已有的星数")
    rank = ranks[potential]
    if current > rank["level_cap"]:
        raise ValueError("当前妖宠等级已超过所填潜力上限，请核对等级和潜力")
    minimum = min(k for k,r in ranks.items() if r["level_cap"] >= target)
    goal = max(potential, minimum)
    return dict(current_potential=potential, level_cap=rank["level_cap"],
                within_current_cap=target <= rank["level_cap"], minimum_potential=minimum,
                target_potential=goal, pills_needed=ranks[goal]["pills_from_rank_1"] - rank["pills_from_rank_1"],
                scope="仅核对潜力等级上限。妖髓丹按当前潜力行逐档计，不检查库存和修为。")


def aptitude_plan(rows, *, stars, current, target, observed=None, caps=None, cap_increases=None,
                  potential=None, potential_rows=None):
    """Conditional additive roll envelopes, not final stats or expected gains."""
    if (any(type(x) is not int for x in (stars,current,target))
            or not 1 <= stars <= 9 or not 1 <= current < target <= 100):
        raise ValueError("资质1至9星，等级1至100，目标须高于当前等级")
    row, = (r for r in rows if r["qualifications_raw"] == stars)
    count = target-current
    gate = _aptitude_potential(potential_rows, potential, current, target)
    for key, data in (("observed",observed), ("caps",caps), ("cap_increases",cap_increases)):
        if data is not None and (not isinstance(data,dict) or not data or
                any(k not in row["bounds"] or type(v) is not int or v < 0 for k,v in data.items())):
            raise ValueError(key+" 仅填非负整数，键为 attack/defense/crit/hp")
    # A cap delta does not identify the endpoints for actual rolls.
    matching = None if cap_increases is None else [
        r["qualifications_raw"] for r in rows
        if all(r["bounds"][s][1]*count == delta for s,delta in cap_increases.items())]
    conflict = None if matching is None else stars not in matching
    predicted = None if caps is None or conflict else {
        s:v+count*row["bounds"][s][1] for s,v in caps.items()}
    scenarios = {}
    for interval,l,r in (("[]",0,0),("[)",0,1),("(]",1,0),("()",1,1)):
        changes = {s:[count*(lo+l),count*(hi-r)] for s,(lo,hi) in row["bounds"].items()}
        fits = None if observed is None else all(changes[k][0] <= v <= changes[k][1] for k,v in observed.items())
        # A contradiction is decisive, but one compatible observation is insufficient.
        joint = None
        if fits is False or conflict:
            joint = False
        elif fits is True and conflict is False:
            joint = True
        scenarios[interval] = dict(total_delta=changes, compatible=fits, joint_compatible=joint)
    return dict(row=row, upgrades=count, scenarios=scenarios, expected=None,
                projected_caps=predicted, matching_cap_rows=matching, cap_conflict=conflict,
                potential_check=gate,
                cap_scope="仅当上限按第2列累加、附加项不随升级变化。cap_increases 填同一妖宠升级前后各项上限之差（点）。"
                          "与资质档号冲突时暂停上限外推，先核对星数和加成。",
                check_scope="compatible 只核对实际净增量。joint_compatible 同时核对净增量与上限变化，"
                            "任一矛盾为假，缺证且无矛盾时为未知。相容不能证明抽样规则。潜力上限另见 potential_check。",
                scope="同星同档、每级整数相加且能升到目标的假设。方括号含端点，圆括号不含。"
                      "仅检验净增量能否相容，不推定分布或概率。未加心血、血脉、变异、天赋及兽诀，"
                      "不含初值，不代表面板总值。显示上限不证明随机抽中上端点。")


def _growth(db, items):
    potential, levels, aptitude = [], [], []
    total = 0
    for r in db.execute("SELECT * FROM apk_tablepetpotential ORDER BY _Potential"):
        rank, cap = r["_Potential"], r["_MaxLevel"]
        if rank != len(potential)+1 or cap != 10*(rank+1):
            raise ValueError(("Potential level cap", rank, cap))
        cost = _cost(items, pairs(r["_Cost"]))
        if (rank < 9 and (len(cost) != 1 or cost[0]["name"] != "妖髓丹")) or (rank == 9 and cost):
            raise ValueError(("Unexpected potential cost", rank))
        potential.append(_row("petpotential", rank, f"妖宠潜力{rank}星", level_cap=cap,
                              pills_from_rank_1=total, cost_to_next=cost[0] if cost else None,
                              scope="按当前潜力行 _Cost 逐档求和，末档无后续。exp_at_cap仅为上限等级_Exp2原值，未确认累计。"))
        if cost:
            total += cost[0]["quantity"]
    for lv, name, raw in db.execute("SELECT _level,_Name,_Exp2 FROM apk_tablepetlevel ORDER BY _level"):
        exp = int(raw)
        if lv != len(levels)+1 or (not levels and exp != 0):
            raise ValueError(("Missing pet level", lv))
        if levels:
            previous = levels[-1]
            delta = exp - previous["cumulative_exp"]
            if delta <= 0:
                raise ValueError(("Non-increasing pet experience", lv))
            previous["exp_to_next"] = delta
            previous["per_level_to_next"] = exp
        rank = next(p["id"] for p in potential if p["level_cap"] >= lv)
        levels.append(_row("petlevel", lv, "妖宠"+name, cumulative_exp=exp,
                           exp2_raw=exp, exp_to_next=None, per_level_to_next=None,
                           minimum_potential=rank, scope=EXP_SCOPE+"旧字段cumulative_exp、exp_to_next按累计假设。"))
    if len(potential) != 9 or len(levels) != potential[-1]["level_cap"] or total != 72:
        raise ValueError("Incomplete pet progression")
    _check_growth_samples(levels)
    for p in potential:
        p["exp_at_cap"] = levels[p["level_cap"]-1]["cumulative_exp"]
    for r in db.execute("SELECT * FROM apk_tablepetqualty ORDER BY _Qualifications"):
        rank = r["_Qualifications"]
        bounds = {stat: [r[f"_{key}1"], r[f"_{key}2"]] for stat, key in
                  (("attack","Att"), ("defense","Def"), ("crit","Cri"), ("hp","Lif"))}
        base = [100+75*(rank-1), 300+100*(rank-1)]
        if (rank != len(aptitude)+1 or not bounds["attack"] == bounds["defense"] == bounds["crit"] == base
                or bounds["hp"] != [v*3 for v in base]):
            raise ValueError(("Unexpected aptitude range", rank))
        aptitude.append(_row("petqualty", rank, f"妖宠资质{rank}星", bounds=bounds,
                             qualifications_raw=rank, unit="点/升级一次（候选）",
                             evidence_kind={2:"面板上限反推",3:"攻略正文攻击示例",5:"暴击上限交叉核对"}.get(rank,"仅按同星同档外推"),
                             endpoint_inclusion=None, distribution=None,
                             scope="按资质星数对应同号档试算。攻防暴两列为100+75×(档号−1)、300+100×(档号−1)，生命为三倍。"
                             "全星映射、端点可取性和随机分布未证实，不能据此推定个体面板。"))
    if len(aptitude) != 9:
        raise ValueError("Incomplete aptitude rows")
    _aptitude_evidence(db, aptitude)
    return dict(pet_levels=levels, pet_potential=potential, pet_aptitude=aptitude)


def growth_budget(sections, current, target, potential, progress=0, feed_id=None, *, basis="cumulative"):
    """Compare two historical hypotheses. Top-level fields retain the selected scenario."""
    if basis not in ("cumulative", "per_level"):
        raise ValueError("Unknown pet experience basis")
    levels, ranks = sections["pet_levels"], sections["pet_potential"]
    if (any(type(v) is not int for v in (current, target, potential, progress))
            or not 1 <= current <= target <= len(levels) or not 1 <= potential <= len(ranks)
            or current > ranks[potential-1]["level_cap"] or progress < 0):
        raise ValueError("Invalid pet level, potential or progress")
    start, end = levels[current-1], levels[target-1]
    rank = max(potential, end["minimum_potential"])
    # Older exported shards expose the raw value only under cumulative_exp.
    def raw(row):
        return row["exp2_raw"] if "exp2_raw" in row else row["cumulative_exp"]

    next_raw = raw(levels[current]) if current < len(levels) else None
    limits = {"cumulative": next_raw - raw(start) if next_raw is not None else 1,
              "per_level": next_raw if next_raw is not None else 1}
    if progress >= limits[basis]:
        raise ValueError("Progress exceeds the selected scenario's current level")
    totals = {"cumulative": raw(end)-raw(start),
              "per_level": sum(raw(r) for r in levels[current:target])}
    pills = ranks[rank-1]["pills_from_rank_1"] - ranks[potential-1]["pills_from_rank_1"]
    scope = EXP_SCOPE+"进度按当前级已积修为扣一次。顶层沿用所选情景，默认累计。潜力按当前档消耗。"
    scenarios = {}
    if feed_id is not None:
        feed = {x["id"]: x["exp"] for x in sections["pet_feed"]}
        if type(feed_id) is not int or feed_id not in feed:
            raise ValueError("Expected a spirit or heart blood item ID")
        unit = feed[feed_id]
        scope += "单一道具按总缺口向上取整，假设跨级保留溢出。"
    for key, total in totals.items():
        if progress >= limits[key]:
            scenarios[key] = dict(applicable=False, reason="进度已达到或超过该假设下的升级需求。")
            continue
        exp = total-progress if target > current else 0
        projection = dict(exp_needed=exp)
        if feed_id is not None:
            count = (exp+unit-1)//unit
            projection.update(feed_id=feed_id, quantity=count, excess_exp=count*unit-exp)
        scenarios[key] = dict(applicable=True, **projection)
    return dict(target_potential=rank, pills_needed=pills, basis=basis,
                scenarios=scenarios, scope=scope, **scenarios[basis])


def _supplies(db, items, shop):
    history, sect = defaultdict(list), defaultdict(list)
    for table in ("chunjietreasure", "maytreasure", "tianyuantreasure"):
        for r in db.execute(f"SELECT * FROM apk_table{table} WHERE _Name IN ('妖髓丹','化妖丹') ORDER BY _ID"):
            (item, n), = pairs(r["_Get"])
            if items[item]["_Name"] != r["_Name"] or n != 1:
                raise ValueError((table, item))
            history[item].append(dict(table="table"+table, id=r["_ID"], quantity=n, time_raw=r["_Time"],
                                      cost=_cost(items, pairs(r["_Need"]))))
    for table in ("fairygangtreasure", "godgangtreasure"):
        for r in db.execute(f"SELECT * FROM apk_table{table} WHERE _ItemID BETWEEN 1945 AND 1954 ORDER BY _Index"):
            sect[r["_ItemID"]].append(dict(table="table"+table, id=r["_Index"], quantity=r["_ItemNum"],
                                           limit_raw=r["_MaxTimes"], cost=_cost(items, pairs(r["_Need"]))))
    goods = [_row("item", i, items[i]["_Name"], description=items[i]["_Desc"], demon_shop=shop.get(i),
                  sect_trades=sect[i], historical_events=history[i],
                  scope="历史活动单列，未确认当前开放或重置周期。未列出渠道不代表没有其他来源。")
             for i in range(1945,1955) if i not in range(1948,1953)]
    formula = {r["_itemid"]:r for r in db.execute("SELECT * FROM apk_tableelixirsformula WHERE _itemid BETWEEN 1948 AND 1952")}
    awake = []
    for r in db.execute("SELECT * FROM apk_tablepettalentawake ORDER BY _ID"):
        i = r["_ID"]
        item = items[i]
        chances = [int(v) for v in re.findall(r"(\d+)%几率", item["_Desc"])]
        if len(chances) != 3 or chances != [r[f"_Awake{n}"] for n in (1,2,3)]:
            raise ValueError(("Awakening chance mismatch", i))
        recipe = None
        if i in formula:
            f = formula[i]
            book, = [b for b in items.values() if b["_Type"] == 18 and b["_MinAttack"] == f["_dan"]]
            if book["_Name"] != item["_Name"]+"丹方" or f["_name"] != item["_Name"]:
                raise ValueError(("Pet formula mismatch", i))
            ingredients = _cost(items, [(f[f"_needitemid{k}"], f[f"_needitemnum{k}"]) for k in range(1,4)])
            direct = {x["item_id"]:x["quantity"] for x in shop[i]["cost"]}
            if set(direct) != {x["item_id"] for x in ingredients} or shop[i]["quantity"] != 1:
                raise ValueError(("Noncomparable awakening materials", i))
            recipe = dict(formula_id=f["_dan"], book_id=book["_ID"], book_trade=shop[book["_ID"]],
                          ingredients=ingredients, time_raw=f["_Time"],
                          difference_per_ingredient=[direct[x["item_id"]]-x["quantity"] for x in ingredients],
                          scope="同序比较商店兑换一份减单炉配方用量。未计丹方、成功率及每炉产量。")
        awake.append(_row("pettalentawake", i, item["_Name"], chance_pct_by_existing_talents=dict(zip("012",chances)),
                          awake4_5_raw=[r["_Awake4"],r["_Awake5"]], demon_shop=shop.get(i), sect_trades=sect[i],
                          recipe=recipe, scope="觉醒一个可觉醒天赋的描述概率。第4、5列未获文案印证，不据此认定可突破上限。"))
    return dict(pet_supplies=goods, pet_awakening=awake)


def _skills(db, items, shop):
    # Percentage units here are supported by the talent text, not by combat observations.
    talents, techniques = [], []
    for r in db.execute("SELECT * FROM apk_tablepettalent ORDER BY _ID"):
        t, raw, text = r["_Type"], r["_Effect"], r["_Word1"]
        record = _row("pettalent", r["_ID"], r["_Name"], type_id=t, effect_raw=raw, description=text,
                      chance_raw=r["_Chance"], times_raw=r["_Times"], need_raw=r["_Need"])
        if t in (9,10,11,12,13,15,20,21):
            pct = int(re.findall(r"(\d+)%", text)[-1])
            record["description_pct"] = pct
            record["scale_conflict"] = pct*10 != raw
            if pct*10 != raw:
                record["scope"] = "同类百分数通常等于原值除以10，此处与文案冲突，实际效果待核。"
        elif t not in (16,17,18):
            points = int(re.search(r"(\d+)点", text)[1])
            if points != raw:
                raise ValueError(("Pet talent effect mismatch", r["_ID"]))
            record["description_points"] = points
        talents.append(record)
    books = {v["_MinAttack"]:v for v in items.values() if v["_Type"] == 73}
    if len(books) != sum(v["_Type"] == 73 for v in items.values()):
        raise ValueError("Repeated pet technique key")
    boxes = {v["world_id"]:i for i,v in shop.items() if items[i]["_Name"] == v["world"]+"兽诀"}
    for r in db.execute("SELECT * FROM apk_tablepetdecision ORDER BY _ID"):
        key, name = r["_ID"], r["_Name"]
        book = books.pop(key)
        if name != book["_Name"] or name not in book["_Desc"]:
            raise ValueError(("Technique name mismatch", key))
        effects = [r[f"_Effect{k}"] for k in range(1,11)]
        if len({b-a for a,b in zip(effects,effects[1:])}) != 1:
            raise ValueError(("Nonlinear technique values", key))
        record = _row("petdecision", key, name, item_id=book["_ID"], type_id=r["_Type"],
                      description_template=r["_Word1"], effects_raw_1_to_10=effects,
                      step_raw=effects[1]-effects[0], chance_raw=r["_Chance"], xing_raw=r["_Xing"],
                      view_type_raw=r["_ViewType"], need_raw=r["_Need"])
        if r["_ViewType"] == 1:
            record["scope"] = "百分比占位符，保留原值。不可直接视作百分数或触发率。"
        elif "{0}点" in r["_Word1"]:
            record["unit"] = "点"
        offer = shop.get(book["_ID"])
        if offer:
            box = boxes.pop(offer["world_id"])
            if f"包括{name}在内" not in items[box]["_Desc"] or "19本兽诀" not in items[box]["_Desc"]:
                raise ValueError(("Random technique pool mismatch", box, name))
            record.update(fixed_trade=offer, random_pool_offer=shop[box],
                          pool_scope="道具描述列为19本随机池之一，未提供权重。")
        techniques.append(record)
    if boxes or books or len(techniques) != 100:
        raise ValueError("Unlinked technique items")
    percent = [t for t in talents if "description_pct" in t]
    if len(percent) != 40 or [t["id"] for t in percent if t["scale_conflict"]] != [93]:
        raise ValueError("Recheck percentage talent descriptions")
    return dict(pet_talents=talents, pet_techniques=techniques)


def _feed(db, items, shop):
    regions, feed, trades = {}, [], []
    for area, name, world, raw in db.execute("SELECT _ID,_Name,_From,_Type2 FROM apk_tabledemonarea ORDER BY _ID"):
        for race in map(int, raw.strip(";").split(";")):
            if race in regions:
                raise ValueError(("Duplicate pet region", race))
            regions[race] = (area, name, world)
    races = dict(db.execute("SELECT _ID,_Name FROM apk_tablepetrace"))
    hearts = {name+"心血":key for key,name in races.items()}
    cloud = {k:list(map(int,v.strip(";").split(";"))) for k,v in
             db.execute("SELECT _Txm,_Glxm FROM apk_tablepetbloodclould")}
    scroll = {i:(g, pairs(e)) for i,g,e in db.execute("SELECT _ItemiD,_Group,_Effect FROM apk_tablewanyaotu")}
    essences = defaultdict(dict)
    for i, item in items.items():
        t, name, text, xp = item["_Type"], item["_Name"], item["_Desc"], item["_Soul"]
        if t not in (70,71,72):
            continue
        if f"提高自身修为{xp}点" not in text or xp <= 0:
            raise ValueError(("Pet feed experience mismatch", i))
        if t == 71:
            race, chance = item["_MinAttack"], item["_MaxAttack"]
            grade = name[-3:-1]
            if (name != races[race]+f"精血（{grade}）" or grade in essences[race]
                    or f"有{chance}%几率感悟该妖兽的血脉或提高血脉品级" not in text):
                raise ValueError(("Essence mismatch", i))
            essences[race][grade] = dict(item_id=i, exp=xp, combined_chance_pct=chance)
            continue
        row = _row("item", i, name, exp=xp, kind="灵血" if t == 72 else "心血")
        if t == 70:
            stats = {label:[item["_Min"+k],item["_Max"+k]] for label,k in
                     (("攻击","Attack"),("防御","Defence"),("暴击","Bang")) if item["_Max"+k]}
            if item["_Body"]:
                stats["生命"] = [item["_Body"]]*2
            (stat,(lo,hi)), = stats.items()
            value = str(lo) if lo == hi else f"{lo}-{hi}"
            if stat+value+"点" not in text or "无法超过自身资质上限" not in text:
                raise ValueError(("Heart blood stat mismatch", i))
            row.update(race_id=hearts.pop(name), stat=stat, range_points=[lo,hi], capped_by_aptitude=True)
        feed.append(row)
    if hearts or races.keys() != essences.keys() or races.keys() != regions.keys():
        raise ValueError("Unlinked pet food or regions")
    groups = Counter()
    for race in sorted(races):
        species = races[race]
        area, region, world = regions[race]
        grades = essences[race]
        ids = [grades[g+"品"]["item_id"] for g in "天地玄黄"]
        sky, earth, dark, yellow = ids
        group, effects = scroll.pop(sky)
        (code, amount), = effects
        expected = 400+100*group if code in (2,3) else 1500+500*group if code == 4 else None
        if group != world or amount != expected or cloud.pop(sky) != ids[1:]:
            raise ValueError(("Scroll group or blood recipe mismatch", race))
        groups[group,code] += 1
        for grade, i, ingredients in zip(("天品","地品","玄品"), ids,
                                         ([(earth,2),(dark,2),(yellow,2)], [(dark,3)], [(yellow,3)])):
            offer = shop[i]
            if (offer["world_id"] != world or offer["quantity"] != 1 or offer["limit_raw"] != 3
                    or offer["cost"] != _cost(items, ingredients)):
                raise ValueError(("Invalid essence trade", i))
            grades[grade].update(trade_id=offer["id"], cost=offer["cost"], limit_raw=offer["limit_raw"])
        trades.append(_row("petrace", race, species+"精血兑换与万妖图", region_id=area, region=region,
                           world_id=world, grades=grades, wanyaotu=dict(table="tablewanyaotu", item_id=sky, group=group,
                           effect_code_raw=code, value_raw=amount),
                           scope="概率合指感悟或升品。万妖图只取天品，效果码未映射。兑换上限周期未知。"))
    if scroll or cloud or len(feed) != 132 or groups != Counter({(g,k):4 for g in range(1,11) for k in (2,3,4)}):
        raise ValueError("Unmatched scroll or essence groups")
    return dict(pet_feed=feed, pet_essence_trades=trades)


def essence_budget(row, target, available):
    """Use the same species' stocks first, then exchange lower grades up to the target."""
    grades = row["grades"]
    if (type(target) is not int or target < 0 or not isinstance(available, dict)
            or any(k not in grades or type(v) is not int or v < 0 for k,v in available.items())):
        raise ValueError("Invalid target quantity or graded essence stocks")
    by_id = {v["item_id"]:k for k,v in grades.items()}
    need = Counter({"天品":target})
    swaps, above_limit = {}, {}
    for grade in ("天品","地品","玄品"):
        missing = max(0, need[grade]-available.get(grade, 0))
        swaps[grade] = missing
        if missing > grades[grade]["limit_raw"]:
            above_limit[grade] = missing - grades[grade]["limit_raw"]
        for cost in grades[grade]["cost"]:
            need[by_id[cost["item_id"]]] += missing*cost["quantity"]
    return dict(trades=swaps, missing_yellow=max(0,need["黄品"]-available.get("黄品",0)),
                above_configured_limit=above_limit,
                scope="从同种库存补足目标天品总数，仅按配方逆推。超上限的链条无法按单份限额完成，重置周期未知。")


def build_pet_links(db):
    """Produce shardable rows and table-level findings from a sqlite3.Row connection."""
    items = {r["_ID"]:r for r in db.execute("""SELECT _ID,_Name,_Type,_Desc,_Soul,_Body,
        _MinAttack,_MaxAttack,_MinDefence,_MaxDefence,_MinBang,_MaxBang FROM apk_tableitem ORDER BY _ID""")}
    worlds = dict(db.execute("SELECT _ID,_Name1 FROM apk_tabledemonworld"))
    shop = {}
    for r in db.execute("SELECT * FROM apk_tabledemonshop ORDER BY _Index"):
        i, world = r["_ItemID"], r["_Area"]
        if i in shop or items[i]["_Name"] != r["_Name"]:
            raise ValueError(("Ambiguous demon offer", i))
        shop[i] = dict(table="tabledemonshop", id=r["_Index"], item_id=i, world_id=world, world=worlds[world],
                       quantity=r["_ItemNum"], limit_raw=r["_MaxTimes"], cost=_cost(items, pairs(r["_Need"])))
    sections = _growth(db, items)
    sections.update(_supplies(db, items, shop))
    sections.update(_skills(db, items, shop))
    sections.update(_feed(db, items, shop))
    findings = {
        "petlevel":"_Exp2相邻差与公开攻略417966507004266001图3凝血7阶26710、图4凝血1阶1063相符。首级两解一致，7阶下一行原值73140不符。仅两例，版本未注明，全等级实扣未知。",
        "petpotential":"9档上限等于10×(潜力+1)。从1星到9星按当前行 _Cost 累加需妖髓丹72颗，末档为空。",
        "petqualty":"417966507004266001正文§24–25明确三星每级攻击250~500，仅第3行匹配。以初值500试算，696782784374506749图10二星四项上限及前帖图3五星暴击上限吻合。见 pet_aptitude，未见直接读取，随机分布、端点和其余星档仍待证。",
        "pettalentawake":"_ID 连天妖髓，_Awake1..3 的15项与持有0、1、2个天赋时的觉醒百分数逐项吻合。第4、5列仅保留原值。",
        "pettalent":"40个百分比天赋中39个文案符合 _Effect÷10。明目Ⅴ ID 93 原值100，文案8%，实际效果待核。",
        "petdecision":"100本兽诀按道具 _Type=73 的 _MinAttack 连同名 _ID。逐本十级原值等差，御主、霸天诀恒定，天妖诀55起每级加5。百分比保留原值。",
        "item":"_Type=71 时 _MinAttack 指种族，_MaxAttack 与480条感悟或升品合并概率相符。70、71、72类的 _Soul 与612条修为描述一致。心血攻击、防御、暴击、生命另核对上限说明。",
        "elixirsformula":"天妖髓黄玄两方由丹方物品 _MinAttack 连 _dan，成品 ID 连觉醒表。妖丹、妖骨、妖筋单炉各30/60，对比直接兑换各50/100，未计成功率和产量。",
        "demonshop":"360条精血兑换按物种和分域核对。天品需地玄黄各2，地品需玄品3，玄品需黄品3，各 _MaxTimes=3。十国信物兽诀均出现在同国随机道具描述中。",
        "wanyaotu":"120条 _ItemiD 均连天品精血与 _Txm，_Group 与妖国商店及对应分域 _From 一致。每国码2、3、4各4条，值分别为400+100×组号、400+100×组号、1500+500×组号。属性名与单位未定。",
    }
    for table in ("chunjietreasure", "maytreasure", "tianyuantreasure"):
        offers = [x for row in sections["pet_supplies"] for x in row["historical_events"] if x["table"] == "table"+table]
        if len(offers) != 2 or offers[0]["cost"] != offers[1]["cost"]:
            raise ValueError(("Historical pet trade mismatch", table))
        token, = offers[0]["cost"]
        findings[table] = (f"妖髓丹和化妖丹按 _Get 对照道具，每颗各需{token['name']}×{token['quantity']}。"
                           "仅历史活动兑换，_Time 保留原值，不推定现行渠道。")
    return sections, [dict(table="table"+table, source=APK, finding=value) for table,value in findings.items()]
