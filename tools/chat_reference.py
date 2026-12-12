"""Portable, offline public-data excerpt for chats without repository access."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import argparse
import json

if __package__:
    from .planner import Catalog
else:
    from planner import Catalog


def ingredients(parts):
    return "、".join(f"{k}×{v}" for k, v in parts.items())


def render(cat):
    # Read only explicitly selected shared game fields. No account or case input.
    digest = sha256()
    def data(key):
        rows = cat.get(key)
        digest.update(key.encode() + b"\0")
        digest.update(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode())
        return rows

    lines = [
        "# 凡人传说 · 金仙前普通聊天速查", "",
        "来源为 Moon5211/fanren-chuanshuo 的本地数据分片，Android 1.1.6 旧包与文中标明的攻略。"
        "这是独立快照，无账号数据，不会自动更新。现服规则、人物库存及未知机制需另行核对。",
        "公开库索引为 data/latest.json。下文括号内为分片键，未发布的键仅在本地存在。", ""
    ]

    def table(title, note, headings, records):
        lines.extend([f"## {title}", "", note, "", "| " + " | ".join(headings) + " |",
                      "|" + "---|" * len(headings)])
        for record in records:
            if len(record) != len(headings):
                raise ValueError(title)
            lines.append("| " + " | ".join(str(x).replace("|", "／") for x in record) + " |")
        lines.append("")

    pets = data("pet_aptitude")
    potential = data("pet_potential")
    bounds = []
    for p in pets:
        n, b = p["id"], p["bounds"]
        lo, hi = 100 + 75 * (n - 1), 300 + 100 * (n - 1)
        if (any(b[x] != [lo, hi] for x in ("attack", "defense", "crit"))
                or b["hp"] != [lo * 3, hi * 3]):
            raise ValueError("资质公式须重核")
        bounds.append((n, f"{lo}–{hi}", f"{lo*3}–{hi*3}", p["evidence_kind"]))
    table("妖宠资质浮动（pet_aptitude）",
          "旧包 tablepetqualty 按档 n 的攻、防、暴击两列为 100+75×(n−1) 和 300+100×(n−1)，生命两列各乘3。"
          "下表假设资质星数等于档号。2、5 星有上限旁证，3 星有攻击攻略例值。"
          "其余星级的对应关系为外推。暴击列为属性点，不能直接当百分比。生命边界的三倍关系不保证每次随机值也有三倍关系。"
          "未查到实际随机分布、各项是否独立或端点能否取到，不能用中点冒充实测均值。"
          "若逐级抽整数且没有其他加成，升 k 级的宽区间为 k×下界 至 k×上界。若排除某端点，相应边界向内收 k 点。",
          ["假设资质星数", "攻、防、暴各项点数/级", "生命点数/级", "星数对应证据"], bounds)
    for p in pets:
        if "cap_example" in p:
            ex = p["cap_example"]
            lines.append(f"- [{ex['pet']}面板]({ex['image_url']})，资质{p['id']}星，{ex['level']}级。"
                         f"假设初始上限 {ex['intercept_hypothesis']}，暴击上限 "
                         f"{ex['intercept_hypothesis']} + {ex['cap_increments']} × {p['bounds']['crit'][1]}"
                         f" = {ex['observed_caps']['crit']}。这是面板上限，不能确定每次实际抽值。")
        if "attack_example" in p:
            lines.append(f"- [攻略正文第24、25段]({p['attack_example']['post']}) 给出三星攻击每级250–500。")
    lines.extend(["", "核对同宠升级前后时，把实际净增量和面板上限增量分开。先排除血脉、变异、天赋、兽诀与心血变动。"
                  "若妖力Ⅰ的5000点已进入面板，不重复相加。上限反推档号与所填星数冲突时，先核查来源。", ""])
    table("妖宠潜力（pet_potential）", "潜力限制可升等级。升多星取目标星和当前星的累计丹数之差。",
          ["潜力星数", "等级上限", "升下一星妖髓丹", "从1星累计丹数"],
          [(p["id"], p["level_cap"], (p["cost_to_next"] or {}).get("quantity", "满"),
            p["pills_from_rank_1"]) for p in potential])

    stages = data("pre_jinxian")
    table("境界修为与渡劫丹（pre_jinxian，图27与旧包）",
          "每行10个数依次为当前1至10阶升下一阶所需修为显示值。只加尚未通过的阶，减已有可用修为。"
          "未计失败损失。丹药增幅按文案，未假设可叠加或必须使用。兑换各行替代，需另核门派、次数和可用库存。",
          ["当前境界", "每阶修为", "显示精度", "突破丹及标称增幅", "单批兑换"],
          [(r["realm"], ",".join(map(str, r["xp_by_step"])), "/".join(map(str, sorted(set(r["xp_precision"])))),
            f"{r['pill']['name']} +{r['pill']['increase_percent_text']}%",
            " 或 ".join(f"{e['sect']}换{e['count']}颗需{ingredients(e['cost'])}" for e in r["pill"]["exchanges"]))
           for r in stages])
    ranks = defaultdict(list)
    for row in data("inner_ranks"):
        ranks[row["id"]].append(row)
    detail = []
    for r in stages:
        for member in r["inner"]:
            rows = sorted(ranks[member["id"]], key=lambda s: s["rank"])
            head = rows[0]
            if (any(t["name"] != member["name"] or t["rank"] != i or t["conflict"]
                    or t["linear_delta"] != head["linear_delta"] for i, t in enumerate(rows, 1))
                    or head["cost"] != member["first_cost"]):
                raise ValueError("内修须分重核对")
            delta = head["linear_delta"]
            effect = head["effect"].format(f"{delta:g}" if delta is not None else "未知")
            detail.append((head["unlock"], head["name"], effect, ",".join(str(t["cost"]) for t in rows)))
    table("内修（inner_ranks，图28与旧包）",
          "费用列从第1重开始，逐重列出。已 m 重升到 n 重仅求第 m+1 至 n 项之和。"
          "增益按图示总量均分的线性情景，实际每重舍入需实测。修速回本秒数 = 新增费用 × 结算秒数 ÷ 每次实际新增修为，"
          "临时增幅分时段算。出窍上限收益取决于多出的次数是否用完。",
          ["解锁", "名称", "每重候选增益", "逐重边际修为"], detail)

    pills = [r for r in data("stat_pills") if r["stat"] in ("攻击","防御","生命")
             and (relevant_pill(r["name"]))]
    table("属性丹（stat_pills）", "普通一至九品及仙一至仙五。所缺颗数 = max(0, 目标−已服−可用成品)。"
          "一次产多颗时按实际单炉产量向上取整计算炉数，失败损耗另计。先预留日常炼丹、酿酒与制符材料。",
          ["丹药", "每颗", "安全数", "每炉材料"],
          [(p["name"], f"{p['stat']}+{p['points']}", p["safe_use_count"], ingredients(p["ingredients"])) for p in pills])
    drops = data("exploration_samples")
    area_data = data("exploration_costs")
    costs = {r["name"]: r["stones_per_round"] for r in area_data}
    sample_rows = []
    for name, batch in drops["maps"].items():
        sample_rows.append((f"[{name}]({drops['source']})", drops["author"], batch["rounds"],
                            costs.get(name, "待核"), ingredients(batch["totals"])))
    for batch in drops["additional_batches"]:
        if batch["stone_basis"] != "gross":
            raise ValueError("出现其他灵石口径")
        name = batch["map"]
        sample_rows.append((f"[{name}]({batch['source']})", batch["author"], batch["rounds"],
                            costs.get(name, "待核"), ingredients(batch["totals"])))
    table("出窍原始批次（exploration_samples、exploration_costs）",
          "每百轮估计 = 同地图该材料的已报批次总数之和 × 100 ÷ 对应批次轮数之和。"
          "灵石按毛收入列出，算净收入时每轮扣一次旧包出窍成本。批次版本未注明。缺项不作零，样本零也不代表永不掉落。"
          "洞府灵草和药材分开。南雅梵度天100轮的血精草、朱雀果库存差之和292与作者汇总192冲突，"
          "这批血精草不参与均值。始皇天300轮缺药材，枉死地狱无完整批次，不能据此判断三星更赚。",
          ["地图及出处", "作者", "轮数", "每轮灵石成本", "该批实测总量"], sample_rows)
    observed = {r["map"]:r["materials"] for r in data("exploration_summary")}
    def rate(name, item):
        sample = observed.get(name,{}).get(item)
        return ("待测" if sample is None else
                f"{sample['per_100_rounds']:.2f}（{sample['rounds']}轮）")
    table("一至三星出窍药材（quickpass_ui、exploration_summary）",
          "旧包普通出窍列表取首域通关标记，还要满足玩法、次数和资源条件。客户端从返回信息读取预览物品号和实际结算，"
          "未查到每图数量分布。三界游历采集的50不能算成出窍数量。各列是直接掉落样本折算的每百轮数量，括号内为各自样本量。"
          "待测表示缺少有效样本。0表示该批报告为零。仙宗另可用10天青菊换10千年人参、10龙鳞果换10清灵草，换出材料需从库存扣除。",
          ["地图", "星", "列表通关条件", "灵石/轮", "千年人参", "天青菊", "龙鳞果", "血精草", "朱雀果"],
          [(r["name"],r["world_stars"],r["pass_condition"],r["stones_per_round"],
            *(rate(r["name"],item) for item in ("人参","天青菊","龙鳞果","血精草","朱雀果")))
           for r in area_data if r.get("world_stars") in (1,2,3)])
    buffs = defaultdict(list)
    for t in data("talisman_stat_buffs"):
        if t["quality"] <= 14:
            buffs[t["quality"]].append(t)
    labels = "、".join(t["name"][2:-1]+"加"+t["stat"] for t in buffs[1])
    prices = []
    for group in buffs.values():
        if len(group) != 12 or len({(t["points"],t["ink"]) for t in group}) != 1 or any(
                t["duration_game_years"] != 1 or t["applies_to_pvp"] is not False for t in group):
            raise ValueError("符箓规则有变化")
        first = group[0]
        prices.append((first["name"].replace("乾天",""), first["points"], first["ink"]))
    table("属性符（talisman_stat_buffs）", labels+"。旧包每张持续游戏内一年，仅部分功能生效，PVP无效。"
          "攻防符能否共存及同类能否叠加需单独验证。灵墨以外还需原料。",
          ["品阶", "对应属性加点", "灵墨"], prices)

    maps = defaultdict(dict)
    for r in data("map_thresholds"):
        maps[r["map"]][r["direction"]] = r["value"]
    table("普通过图（map_thresholds，图15）", "原作者推算的方向参考值，不能代替守卫实测攻防血或硬性防御门槛。"
          "前置消耗、有效出手、闪避、技能、血量继承、敌方属性不全时仅作条件判断。",
          ["地图", "东", "西", "南", "北"], [(k, *(row[d] for d in "东西南北")) for k,row in maps.items()])
    offices = []
    for r in data("world_offices"):
        if r["slot"] != "界主" or r["stars"] > 3:
            continue
        alt = r["alternate_15"]
        if r["hp_reference"] != alt["hp_reference"]:
            raise ValueError("界主血量冲突，需分列")
        offices.append((r["map"],r["stars"],alt["attack_reference"],r["attack_reference"],
                        r["hp_reference"],costs.get(r["map"],"未知")))
    table("一至三星初始界主（world_offices）",
          "[图15](https://img2-tc.tapimg.com/moment/etag/c3e5a670387a99bcfaca969ad01cc719.jpg) 与"
          "[图16](https://img2-tc.tapimg.com/moment/etag/2a1e20081134dd53f0e9284bbd2456f7.jpg) "
          "为两位作者推算，无法套用到其他玩家。假设血量全归末段，所需均伤为图示血量除以剩余有效出手数。"
          "承伤按入场余血另算，需核实前置和回合共享。攻防差大于0时按差值上下浮动5点且至少1点、无破防时1–5点试算，"
          "未计敌方额外伤害。最后一列仅为出窍费用，与挑战界主无关。同星同价不能证明同掉率。",
          ["地图","星级","图15末位攻","图16界主攻","两图参考生命","每轮出窍灵石"], offices)
    tasks = []
    for r in data("merit_routes"):
        g = r.get("guide_candidate")
        if g:
            tasks.append((r["merit"], r["map"], r["task"], g["enemy_attack"], g["hp"],
                          (g["hp"]+49)//50, (g["hp"]+39)//40))
    table("功德任务（merit_routes）",
          "[图05 三界与神界重要Boss](https://img2-tc.tapimg.com/moment/etag/cc65bd2ace20841f1767f857765b531d.jpg) "
          "按地图和点数匹配的候选，不能套用到守关、星君或界主。假设单场满血无回血，所需均伤取总血量除以有效机会并向上取整，"
          "包含人宠所有实际扣血。未知敌防、触发数和存活时长时不承诺胜率。",
          ["功德", "地图", "任务", "攻参考", "血参考", "50次所需均伤", "40次所需均伤"], sorted(tasks))
    table("玄天秘藏（xuantian_treasures）", "境界下限按依次通关推算，只代表前置条件之一。玄天灵液和普通灵液分开记。"
          "旧包首购须已通过对应层，当前挑战层须更高，背包还需一格。旧包紫晶瓶、净心莲台、净魂玉按显示等级分别达到16、18、18判满。"
          "无字天书50和道玄符18按内部进度判满，不能作为显示等级。见 xuantian_ui。",
          ["秘藏", "试炼层", "本层要求", "此前境界下限", "玄天灵液", "另见条件"],
          [(r["name"], r["trial"], r["trial_text"], r["realm_if_sequential"] or "未定",
            r["cost"], "、".join(r["other_visible_requirements"]) or "未列") for r in data("xuantian_treasures")
           if r["trial"] <= 120])
    gear_notes(data, table, lines)
    lines.append("所读公开分片内容指纹 SHA-256  " + digest.hexdigest())
    result = "\n".join(lines) + "\n"
    if len(result.encode("utf-8")) > 60000:
        raise ValueError("上传版超过60 KB，需分主题")
    return result


def relevant_pill(name):
    return name.startswith(tuple(c+"品" for c in "一二三四五六七八九")) and (
        name.endswith(("洗髓丹","浑天丹","体魄丹"))
        or name[0] in "一二三四五" and name.endswith(("洗髓仙丹","浑天仙丹","体魄仙丹")))


def gear_notes(data, table, lines):
    ui = data("gear_rune_ui")[0]
    table("战斗法宝器纹（gear_runes）",
          "旧包 tableqiwen 与客户端枚举对照。1–27级是记录档号，不代表加成点数。"
          "只将同元素的词条用于本系试算。触发率、穿透和百分比伤害各自处理，固定值与百分比先后未确认。",
          ["类型号", "含义", "单位"], [(r["type_id"],r["name"],r["unit"]) for r in data("gear_runes")])
    lines.extend(["### 普通重铸（gear_rune_ui、gear_equipment、gear_refinement）", "",
                  "旧版 UIRefiningRoom 界面显示，每次从一组完整材料和火髓中二选一。锁 k 条时，所选一组内每项乘 (k+1)。"
                  "普通元天炉按最多锁一条，实际须已持炉、可选择该词条。未锁时品质1–9、10–15、16以上分别预览1–3、2–4、3–5条，"
                  "锁定时从两端各减 k，最低0。未证实当前服实扣、重铸随机权重及精炼保留。"
                  "同品质不同物品的火髓价格可能不同。", "",
                  "以太玄天罡剑【仙一】为例，锁一条时，每次墨烛铁、不周石、星蓝石各1000，或火髓100。"
                  "若逐次可改选付款方式，先算整组材料能支持几次，再用火髓补足。", "",
                  "旧版客户端证据指纹 " + ui["sha256"], ""])
    def display(rune):
        value = rune.get("value")
        if value is None:
            value = "–".join(map(str, rune["value_range"]))
        return f"{rune['name']}+{value}{rune['unit']}"
    table("器纹实物与精炼预览（gear_rune_panels）",
          "图中各版本未注明。土灵珠精炼预览的固定土伤器纹从183变为170–226，词条自身可少13点，也可多43点。"
          "另一条无视雷抗不用于本系土伤。预览区间不能确定随机分布。",
          ["原图", "阶段", "词条"], [(f"[{r['name']}]({r['image_url']})",r["stage"],
                                  "、".join(map(display,r["runes"]))) for r in data("gear_rune_panels")])
    by_grade = defaultdict(set)
    for row in data("gear_refinement"):
        if row["level_id"] <= 140:
            name, grade = row["name"][:-1].split("【")
            by_grade[(grade, ingredients(row["reforge"]["cost1"]), row["reforge"]["cost2"]["火髓"])].add(name)
    groups = defaultdict(list)
    for (grade, materials, fire), names in by_grade.items():
        groups[(tuple(sorted(names)), materials, fire)].append(grade)
    table("战斗法宝普通重铸基价", "名称和品阶须同时匹配。费用为每次不锁的两种选项。",
          ["法宝名称", "品阶", "材料组", "或火髓"],
          [("、".join(names), "、".join(grades), mats, fire)
           for (names,mats,fire),grades in groups.items()])
    groups = defaultdict(list)
    for r in data("gear_equipment"):
        if r["level_id"] <= 140:
            groups[ingredients(r["reforge"]["cost1"]), r["reforge"]["cost2"]["火髓"]].append(r["name"])
    table("穿戴装备普通重铸基价", "按完整名称查，不省略前缀。", ["装备", "材料组", "或火髓"],
          [("、".join(names),mats,fire) for (mats,fire),names in groups.items()])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="新建 Markdown 快照文件")
    destination = parser.parse_args().path
    if destination.suffix.lower() != ".md":
        parser.error("仅写入新的 .md 文件")
    content = render(Catalog())
    with destination.open("x", encoding="utf-8", newline="\n") as f:
        f.write(content)
    print(destination, len(content.encode("utf-8")), "bytes")
