"""功法时长档位与运转栏的证据。只读取旧包心法、攻诀，不修改规划器。"""
from collections import Counter
import json
from pathlib import Path
import re

if __package__:
    from .skill_points import skill_points
else:
    from skill_points import skill_points


RESEARCH = Path(__file__).resolve().parents[1] / "research"
KINDS = {1: ("心法", "增加防御"), 2: ("攻诀", "增加攻击")}
RANKS = range(2, 11)


def _pages(file, guide_id):
    rows = json.loads((RESEARCH / file).read_text(encoding="utf-8"))
    return {x["ordinal"]: x for x in rows if x["guide_id"] == guide_id}


def _time_checks(db):
    faq = db.execute("SELECT _answer FROM apk_tablehelpcontent WHERE _id=9").fetchone()
    if not faq or not all(s in (faq[0] or "") for s in ("1年对应现实时间15分钟", "百年的描述对应现实时间1天",
                                               "100年对应现实时间25小时")):
        raise ValueError("旧包 FAQ #9 单位有变，暂停时长折算")
    page = _pages("evidence8_practice.json", "448647843897410594")[4]
    text = db.execute("SELECT text FROM paragraphs WHERE guide_id=? AND paragraph_index=28",
                      (page["guide_id"],)).fetchone()
    if not text or "15分钟=游戏中的一年" not in (text[0] or ""):
        raise ValueError("预约功法攻略第28段与旧包时长口径不符")
    # 截图的下一重紧跟预约终点，不一定紧跟当前已学重数。
    samples, gates = [], {}
    for row in page["records"]:
        if "operate_from" in row:
            if row["name"] in ("心法", "攻诀"):
                gates[row["name"]] = row["operate_from"]
            continue
        target = (row["reserved_to"] or row["rank"]) + 1
        if target not in RANKS:
            raise ValueError("图中预约终点异常")
        book = db.execute(f"SELECT _Name, _Cost{target} FROM apk_tablegongfa WHERE _ID=?",
                          (row["apk_id"],)).fetchone()
        if (not book or tuple(book) != (row["name"], row["apk_cost_raw"])
                or row["next_booking_years"] * 15 != book[1]):
            raise ValueError(f"图中预约与功法耗时不符 {row['name']}")
        samples.append(dict(id=row["apk_id"], name=book[0], to_rank=target,
                            raw_cost=book[1], shown_years=row["next_booking_years"]))
    if len(samples) != 6 or len(gates) != 2:
        raise ValueError("功法预约或运转条件的图中证据不完整")
    return dict(faq="tablehelpcontent #9", minutes_per_game_year=15,
                note="1游戏年为现实15分钟。周期字样“百年”对应现实1天，时长“100年”对应25小时。",
                source=page["source_post"], image=4, paragraph=28, bookings=samples,
                operate_from=gates)


def _client_checks(db):
    """记录旧版显示链，图中灵根前的小计用于隔离取整，不反推初值与逐重增量。"""
    version = json.loads((RESEARCH / "client_numeric.json").read_text(encoding="utf-8"))
    if (version["package"] != "Android 1.1.6" or version["managed_game_sha256"] !=
            "690b8ae0659dc6071ca644887c15611f23384976886600ad977026792107ba7e"):
        raise ValueError("客户端版本有变，必须重新核对功法显示方法")
    page = _pages("evidence7_sect.json", "693485218966798504")[4]
    errors = {"decimal": [], "float32": []}
    for r in page["records"]:
        target = r["layer"] + 1
        if target not in RANKS:
            raise ValueError("心法对照图重数有变")
        book = db.execute(f"""SELECT _Name, _Level, _Cost{target} FROM apk_tablegongfa
            WHERE _ID=? AND _UpType=1""", (r["gongfa_id"],)).fetchone()
        if (not book or tuple(book) != (r["name"], r["stars"], r["next_years"] * 15)
                or r["defence"] - r["bonus"] != r["before_bonus"]):
            raise ValueError(f"心法对照图与旧包或防御小计不符 {r['name']}")
        values = skill_points(r["before_bonus"], 1, r["root_bonus_pct"])
        for method in errors:
            if values[method] != r["defence"]:
                errors[method].append(dict(skill_id=r["gongfa_id"], observed=r["defence"],
                                           estimated=values[method], side=r["side"], row=r["row"]))
    if len(page["records"]) != 16 or errors["float32"]:
        raise ValueError("心法图对照样本或单精度计算有变化，需复核")
    return dict(
        package=version["package"], apk_sha256=version["apk_sha256"],
        managed_game_sha256=version["managed_game_sha256"],
        methods={
            "GongFaData.get_baseEffect": "0x06002A9F",
            "GongFaData.get_usedAddEffect": "0x06002AA0",
            "GongFaData.get_nextEffect": "0x06002AA1",
            "GongFaData.get_nextUsedEffect": "0x06002AA2",
            "GongFaData.GetLingGengAddPercent": "0x06002AA3",
            "GongFaData.GetLingGengAdd": "0x06002AA4",
            "GongFaData..ctor": "0x06002AA5",
            "UIGongFaTips.InitPanel": "0x06003F6C",
            "UIUsedGongFaPanel.OnSortGongFa": "0x06003EF7",
        },
        current_raw="v = initEffect + (Level - 1) * upgradeEffect",
        next_raw="v = initEffect + Level * upgradeEffect，Max == 1 时下一重返回 0",
        learned="无表时返回 0。_Linggen > 0 时取对应五行 TableLingGen._effect，"
                "百分数经 conv.r4 后除以 100f。v 转单精度后乘该倍率，再经 conv.u4 正值截断，"
                "加回 v。未启用灵根或无灵根资料时直接取 v。",
        running="当前及下一重均将截断后的修炼栏整项乘 _WorkValue。",
        scope="构造时初值与逐重增量分开传入，不能默认相等。仅证实客户端显示、排序，"
              "无法确定实际面板净增、与旧运转功法替换时的结算或战斗加成。",
        rounding_check=dict(source=page["source_post"], image=4, observations=len(page["records"]),
                            mismatches=errors, note="同图16行均核对下一重预约时长。以图示总值减灵根增量为输入，"
                            "对比十进制与倍率、乘积均舍入单精度两种截断模拟。该图为校准样本，"
                            "不能证明不同运行环境中间精度一致。"))


def _running_checks(db):
    pages = _pages("round5_extra_battle_pk.json", "416326388568557774")
    panels = []
    for i in (5, 6):
        page = pages[i]
        skill = db.execute("""SELECT i._Desc, g._Level FROM apk_tablegongfa g
            JOIN apk_tableitem i ON g._ItemID=i._ID AND i._MinAttack=g._ID
            WHERE g._ID=? AND g._UpType=1""", (page["apk_gongfa_id"],)).fetchone()
        match = skill and re.search(r"基础效果为：(\d+)点", skill[0] or "")
        if not match:
            raise ValueError(f"心法预览无法核对图书 #{page['apk_gongfa_id']}")
        base, stars = int(match[1]), skill[1]
        for row in page["records"]:
            observed_raw = row["defense"] - row["bonus"]
            learned = skill_points(observed_raw, 1, page["root_bonus_pct"])["float32"]
            if (stars != page["stars"] or observed_raw != base * row["rank"]
                    or row["defense"] != learned
                    or row["running_defense"] != 5 * row["defense"]
                    or row["running_bonus"] != 5 * row["bonus"]):
                raise ValueError("运转栏与修炼栏倍数变化，需复核原图")
            panels.append(dict(image=i, skill_id=page["apk_gongfa_id"], rank=row["rank"],
                               root_pct=page["root_bonus_pct"], before_bonus=observed_raw,
                               bonus=row["bonus"], learned=row["defense"],
                               running=row["running_defense"]))
    prices = json.loads((RESEARCH / "round5_extra_tables.json").read_text(encoding="utf-8"))
    chart, = (p for p in prices if p.get("guide_id") == "770355251092917948"
              and p["title"] == "2026 年氪金优先级")
    attack, = (v for v in chart["records"] if v["name"] == "奇珍会2层6星攻诀")
    effect = attack["effect"]
    if effect["运转倍数"] != 5 or effect["运转攻击"] != 5 * effect["攻击"]:
        raise ValueError("攻诀示例与表内运转倍数不符")
    return dict(source=pages[5]["source_post"], defense_panels=panels, client=_client_checks(db),
                attack_example=dict(source=chart["source_post"], row=attack["row"],
                                    name=attack["name"], effect=effect),
                scope="图5、6为心法当重和下一重预览。运转栏为修炼栏的5倍，含灵根加成。"
                      "攻诀示例取自独立攻略估算，未指明书名。"
                      "未见切换前后同一人物面板，未证实净增倍数。运转条件与学习条件分开。")


def build(db):
    """对每个档位逐本核对九步。档内冲突不取均值，图书错链与耗时异常分开处理。"""
    times = _time_checks(db)
    running = _running_checks(db)
    costs = ", ".join(f"g._Cost{n}" for n in RANKS)
    query = db.execute(f"""
        SELECT g._ID, g._Name, g._Level, g._UpType, g._Effect, g._Linggen, g._WorkValue,
               i._Type, i._MinAttack, i._Name, i._Desc, {costs}
        FROM apk_tablegongfa g LEFT JOIN apk_tableitem i ON i._ID=g._ItemID
        WHERE g._UpType IN (1,2) OR g._Effect IN ('增加防御','增加攻击')
        ORDER BY g._ID""")
    tiers = {(1, 5): [], (6, 11): []}
    for ident, name, stars, kind, effect, root, factor, item_type, ref, title, desc, *steps in query:
        if (kind not in KINDS or KINDS[kind][1] != effect or type(stars) is not int or not 1 <= stars <= 11
                or (root, factor) != (1, 5)):
            raise ValueError(f"功法分类、灵根或运转标记异常 #{ident} {name}")
        if any(type(v) is not int or v <= 0 for v in steps):
            raise ValueError(f"功法时长无效 #{ident} {name}")
        issue = None
        if (item_type, ref) != (40, ident):
            issue = "书号反查不符"
        elif (title or "").replace(".", "") != name.replace(".", ""):
            issue = "书名不符"
        elif name.replace(".", "") not in re.findall("《([^》]+)》", (desc or "").replace(".", "")):
            issue = "学习说明不符"
        tiers[(1, 5) if stars <= 5 else (6, 11)].append((ident, KINDS[kind][0], steps, issue))

    output = []
    for (low, high), rows in tiers.items():
        counts = Counter(row[1] for row in rows)
        expected = 91 if low == 1 else 120
        if counts != {"心法": expected, "攻诀": expected}:
            raise ValueError(f"{low}至{high}星功法数量变化，须复核档位 {counts}")
        issues = {}
        for ident, _, steps, issue in rows:
            if steps != rows[0][2]:
                raise ValueError(f"{low}至{high}星功法时长不一致，复核 #{ident} 与 #{rows[0][0]}")
            if issue:
                issues.setdefault(issue, []).append(ident)
        schedule, total = [], 0
        for rank, minutes in zip(RANKS, rows[0][2], strict=True):
            total += minutes
            schedule.append(dict(from_rank=rank-1, to_rank=rank, raw_cost=minutes,
                                 base_hours=minutes / 60, game_years=minutes / 15,
                                 cumulative_hours=total / 60))
        output.append(dict(name=f"{low}至{high}星心法与攻诀", min_stars=low, max_stars=high,
                           apk_count=len(rows), counts_by_kind=dict(counts), steps=schedule,
                           work_value_raw=5, time_check=times, running_check=running,
                           book_issues_by_skill_id=issues,
                           source="Android APK 1.1.6 · tablegongfa、tableitem、tablehelpcontent",
                           scope="按 _Cost2 至 _Cost10 的原值以分钟估算，基础小时不含加速，累计从一重起。"
                                 "预约画面只直接核对部分低星步骤，其他步骤按相同单位推算。"
                                 "书籍异常只标记关联问题，时间取功法本身。限心法、攻诀，未验证现服。"))
    return output
