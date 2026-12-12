"""Image-grounded APK field checks for core sheets 01, 07, 25, 30 and the 2026 chart."""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REVIEWED_TABLES = [
    {"table": "tabledemonworld", "finding": "01 图十妖国 _Name1 及 _Level 经 tablelevel 核对，_NPC1 和 _NPC2 区分守卫与妖王，均不等于玩家推荐属性。"},
    {"table": "tablegangduty", "finding": "01 图凡宗职位，_Level 职阶，_Need1→tablelevel._Level，_Need2 为贡献，_Need3 另有前置条件。"},
    {"table": "tablefairygangduty", "finding": "01 图仙宗职位及 25 图秘诀门槛，_Level 连接 tablefairygangxt._Level，_Need1 为境界键，_Need2 为贡献。"},
    {"table": "tablegodgangduty", "finding": "01 图神宗职位按 _Level 和 _Name 连接，_Need1→tablelevel._Level，_Need2 为贡献，不能根据合并格推断全部门槛。"},
    {"table": "tablefairygangxt", "finding": "25 图，_Type=1 通过 _ItemID 对应 tablegongfa、tableitem；按 _Effect=修炼速度提高筛出 71 项，_Need 为仙宗贡献，_Level 为职阶。"},
    {"table": "tablegangxt", "finding": "25 图，按 _ItemID 与 _Type=1 匹配 15 种同名仙宗修速功法，_Need 为凡宗价格，不能沿用仙宗价。"},
    {"table": "tablegodganghall", "finding": "25 图，按 _ItemID 与 _Type=1 匹配 56 种同名仙宗修速功法，神宗 _Need 为对应仙宗的 1/2，未向其他物品外推。"},
    {"table": "tableshanggujiedidaobei", "finding": "30 图，_Jyu=1 延康九座道碑，_ID、_Name 与图一一对应，_Type 2 攻击、3 防御、4 生命。属性上下限需另取。"},
    {"table": "tableshop", "finding": "01、07 图，10 层 _needlevel 关联境界表，_chongz 在奇珍会三层、顶层为 500、3000。珍宝阁二层需元婴，图中练气行亦写二层存在冲突。"},
    {"table": "tablewujinhuangyushop", "finding": "2026 氪金表，_type=2 两层 _sell 的三元组首项连接 tableitem。两层道花分别有 18、17 个 ID，青龙、朱雀本元匣分别显示 18,18。余两数未推断刷新。"},
    {"table": "tablehellmengpoprivatetreasure", "finding": "2026 表第 20、35、57 行，_ItemID 为物品与数量，_ItemNum 支付 1694（上品灵石）各 20，_Times 分别为 15、2、5。轮回印可用上限 30 与私库购买次数独立。"},
    {"table": "tabledemonbasetreasure", "finding": "2026 表祖灵与三族信物，_ItemNum 用 1694 时单价 35、10，符合原图且不同于道具 _GoldPrice。信物另有用各族材料兑换的方案。"},
    {"table": "tablejieyutreasure", "finding": "2026 表五劫珠与五劫开元诀，_Jyu=1 至 5，20 类劫珠均有本域材料和 50 上品灵石两条兑换，_Times 每条为 1。"},
    {"table": "tablerushengbaoku", "finding": "2026 表儒圣笔录与古籍，_Index=5 至 15 以 _ItemNum 中的 1694 支付，_ItemID 17842–17851 为十本通鉴，合计每百年 5400 点不同儒道心得，非原图写的天道资源。"},
    {"table": "tabletiandaobaoku", "finding": "2026 表天道至宝、极品天道法旨和茶壶本源，_Index=4 至 14 以 1694 支付，法旨 10、另十种 50 上品灵石。"},
    {"table": "tableskywaytreasure", "finding": "2026 表天道至宝，_ID=82 至 90 通过 _ItemID 对应天道宝库 16581 至 16589 九件完整至宝，每件说明写每百年额外获取 105 天道法则。"},
    {"table": "tabletianyuanbaoku", "finding": "2026 表第 12 行天渊灵引诀及第 24 行候选五件混天珠，_Type=2 且 _ItemNum 支付 1694，_Times 各为 1，单价 200、100。"},
    {"table": "tablehuntianzhu", "finding": "2026 表第 24 行候选。_Category=2 五种 _Propid 对应九品混天珠和天渊宝库，属性为攻防生命，修速说法待证。_Category=1 为另一组一品珠。"},
    {"table": "tabledemonshop", "finding": "2026 表第 64 行，_Need=1977,1; 通过 _Area 匹配十妖国，_ItemID 关联兽诀，各 _MaxTimes=1，兽皇诀在第九区。"},
    {"table": "tableswordspell", "finding": "2026 表第 21 行，20 组 _PropID 关联剑诀，各 _Effect1=3 和 _Effect2=5 对应道剑与残剑的剑气和剑意百分比。未确认商店在售十本。"},
    {"table": "tablegongfagod", "finding": "2026 表第 5 行，_Level=19–27 每档六本，53 本名称与物品对应，余一条 19 妙经和 13687 秒经为候选。_Primary、_Secondary 均按部位和配置 ID 引用。"},
    {"table": "tablegongfagodmain", "finding": "54 本神功的 _Primary 共 324 个引用，逐一匹配 _PlaceID、_ID 与 _Belong；每本 6 处，_Max 为 10。未强推 _Type 属性名。"},
    {"table": "tablegongfagodassist", "finding": "54 本神功的 _Secondary 共 4212 个引用，逐一匹配 _PlaceID、_ID 与 _Belong；每本 78 处，_Max 为 5。"},
    {"table": "tableqiyun", "finding": "八星案例：鸿蒙道胎 37 和混沌道胎 40，_Effect 为属性和千分数对。对照 3 张图可核类型 1 修速、2 攻击、3 防御。_Number 未证实为面板副词条。"},
    {"table": "tabletianmingtan", "finding": "18 个 _Level 的 _Fan 至 _Shen 每行之和为 100。8 级地、天、神为 10、60、30。与 tableqiyun._Level 气运品级 1–6 区分，未据此推算具体组合出现概率。"},
]


REALMS = "洞虚 大乘 洞真 散仙 游仙 地仙 天仙 金仙 大罗金仙 玄仙 仙君 仙尊 准帝仙 帝仙 准圣".split()
DUTIES = ("外门弟子", "内门弟子", "核心弟子", "真传弟子", "宗门长老", "宗门供奉", "本派掌门")


def _load_sheet_25(data):
    def read(path):
        return json.loads((Path(data) / path).read_text(encoding="utf-8"))

    parts = read("latest.json")["indexes"]["core_image_review"]
    entry = next(row for part in parts for row in read(part) if row["source_image"] == 25)
    sheet = next(s for s in read(entry["table_part"]) if s.get("source_image") == 25)
    if entry.get("record_parts"):
        sheet["records"] = [row for part in entry["record_parts"] for row in read(part)]
    return sheet


def optimize_secrets(contribution, realm, duty, *, owned=(), available=None,
                     reserve=0, data=ROOT / "data"):
    """Maximize image 25's estimated speed score, buying each book at most once.

    Uses only public JSON. Respect current position, budget after reserve, and
    an optional whitelist from an actual shop. Never turn the historical
    three-decimal scores into claimed integer gains at the user's current rank.
    """
    if any(type(v) is not int or v < 0 for v in (contribution, reserve)):
        raise ValueError("贡献与预留必须为非负整数")
    if realm not in REALMS or duty not in DUTIES:
        raise ValueError("请输入仙宗适用的大境界和完整职位名")
    minimum = ("洞虚", "大乘", "洞真", "散仙", "地仙", "金仙", "地仙")
    if REALMS.index(realm) < REALMS.index(minimum[DUTIES.index(duty)]):
        raise ValueError("所填境界未达到该职位的 APK 境界条件")
    sheet = _load_sheet_25(data)
    rows = sheet["records"]
    names = {alias: row["name"] for row in rows
             for alias in {row["name"], row.get("apk_name", row["name"])}}

    def canonical(entries):
        if isinstance(entries, str):
            entries = [entries]
        result = set()
        for name in entries:
            if name not in names:
                raise ValueError(f"仙宗 71 本修速功法中未找到 {name}")
            result.add(names[name])
        return result

    options = (set(names.values()) if available is None else canonical(available)) - canonical(owned)
    budget = max(0, contribution - reserve)
    candidates = [row for row in rows if row["name"] in options
                  and row["duty_id"] <= DUTIES.index(duty) + 1
                  and REALMS.index(row["realm"]) <= REALMS.index(realm)]
    # Sparse 0/1 knapsack, costs in contribution and value in milli-points.
    # Descending costs ensure no book is used more than once.
    best = {0: (0, ())}
    for i, row in enumerate(candidates):
        cost = row["contribution"]
        value = cost * round(1000 * row["speed_per_contribution"])
        for used in sorted(best, reverse=True):
            if used + cost > budget:
                continue
            score, indices = best[used]
            if score + value > best.get(used + cost, (-1, ()))[0]:
                best[used + cost] = score + value, indices + (i,)
    spent = max(best, key=lambda key: (best[key][0], -key))
    score, selected = best[spent]
    return {
        "score": score / 1000, "spent": spent, "balance": contribution - spent,
        "reserve": reserve, "reserve_shortfall": max(0, reserve - contribution),
        "candidate_count": len(candidates),
        "books": [candidates[i]["name"] for i in selected],
        "assumptions": sheet["image_assumptions"], "source": sheet["image_url"],
        "scope": "仅按图 25 历史修速/贡献分数 × 仙宗单价求最高总分。以境界与职阶均满足为候选，"
                 "未传可购名单时假设满足条件即可购。未计升重时间、当前灵根和运转，分数不是面板实增值。"
    }


def score_fate(records):
    """Compare three interpretations of the guide's per-1000 rounding.

    Only for the source's five-attribute eight-star examples. Do not project
    this subjective score to combat damage or a success probability.
    """
    main = [r for r in records if r["kind"] == "主"]
    extra = [r for r in records if r["kind"] == "副"]
    if len(records) != 7 or len(main) != 2 or len(extra) != 5:
        raise ValueError("仅支持八星攻略中的两主五副实例")
    if any(r["color"] not in ("红", "金") for r in records):
        raise ValueError("该评分仅定义红色或金色词条")
    for group in [main, extra]:
        if len({r["stat"] for r in group}) != len(group):
            raise ValueError("同一组词条重复")
    base = 0
    for r in main:
        if r["stat"] not in ("攻击", "修速", "生命", "防御"):
            raise ValueError("未知主词条")
        if r["color"] == "红":
            if r["stat"] == "防御":
                if r.get("percent") not in (2, 3):
                    raise ValueError("评分仅定义红色主防御为 2% 或 3%")
                base += {2: 10, 3: 15}[r["percent"]]
            elif r["stat"] in ("攻击", "修速"):
                base += 5
    core = {"防御": 50, "攻击": 30, "修速": 30}
    missing = sum(core[k] for k in core.keys() - {r["stat"] for r in extra})
    penalty = dict(floor=0, proportional=0, ceil=0)
    for r in extra:
        stat, red = r["stat"], r["color"] == "红"
        if stat in core:
            base += 20 if red else 5
            weight = 2 if stat == "防御" else 1
        elif stat in ("金抗", "木抗", "水抗", "火抗", "土抗", "雷抗"):
            base += 10 if red else 3
            weight = 0.5
        elif stat in ("生命", "暴击", "速度", "闪避"):
            continue
        else:
            raise ValueError("未知副词条")
        if red:
            value = r["points"]
            if type(value) is not int or not 50000 <= value <= 55000:
                raise ValueError("红色计分副词条超出原攻略区间")
            delta = 55000 - value
            penalty["floor"] += (delta // 1000) * weight
            penalty["ceil"] += ((delta + 999) // 1000) * weight
            penalty["proportional"] += delta / 1000 * weight
    return {"base": base, "missing": missing,
            "scores": {k: round(base - missing - cost, 4) for k, cost in penalty.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="按 25 图历史分值和仙宗贡献预算选择修速功法")
    parser.add_argument("contribution", type=int)
    parser.add_argument("realm", choices=REALMS)
    parser.add_argument("duty", choices=DUTIES)
    parser.add_argument("--owned", nargs="*", default=[])
    parser.add_argument("--available", nargs="*")
    parser.add_argument("--reserve", type=int, default=0)
    args = parser.parse_args()
    try:
        print(json.dumps(optimize_secrets(**vars(args)), ensure_ascii=False, indent=2))
    except ValueError as error:
        parser.error(str(error))
