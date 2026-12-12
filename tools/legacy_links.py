"""Historical Android configuration, with no live availability or purchase assumptions."""
from collections import Counter
import re

APK = "Android APK 1.1.6"
HISTORY = "旧包静态记录，当前开放、价格和领取资格未知。"


def build_legacy_links(db):
    sections, checks, items = {}, [], {}

    def rows(table):
        return [dict(row) for row in db.execute(f"SELECT * FROM apk_table{table} ORDER BY 1")]

    def add(group, table, raw, name, applies, **data):
        record = dict(name=name, raw=raw, table="table"+table, source=APK,
                      applies=HISTORY+applies, **data)
        sections.setdefault("legacy_"+group, []).append(record)
        return record

    def check(table, finding):
        checks.append(dict(table="table"+table, source=APK, finding=HISTORY+finding))

    def item(key):
        if key not in items:
            r = db.execute("SELECT _ID,_Name,_Desc FROM apk_tableitem WHERE _ID=?", (key,)).fetchone()
            if not r:
                raise ValueError(("Missing historical item", key))
            items[key] = dict(r)
        return items[key]

    def amount(key, quantity):
        return dict(item_id=key, name=item(key)["_Name"], quantity=quantity)

    def pairs(value):
        return [amount(*map(int, pair.split(","))) for pair in value.rstrip(";").split(";") if pair]

    def totals(counts):
        return [amount(k, v) for k, v in sorted(counts.items())]

    for prefix, token, days, renderer in (
        ("chunjie", 17814, 7, "ChunJieGiftItemRender"),
        ("may", 17896, 7, "May2024SingInItemRender"),
        ("yuanchun", 17790, 3, "YuanChunGiftItemRender"),
    ):
        event = item(token)["_Name"].removesuffix("信物")
        gift = prefix+"gift"
        available = None
        for r in rows(gift):
            daily = [pairs(r[f"_Day{i}"]) for i in range(1, days+1)]
            counts = Counter()
            for day in daily:
                for x in day:
                    counts[x["item_id"]] += x["quantity"]
            if r["_ID"] == 1:
                available = counts[token]
            add("gifts", gift, r, f"{event}·礼包配置{r['_ID']}",
                "仅同一行各日各领一次的合计。_ID疑似境界档，不跨行相加，不假设补领。",
                daily=daily, total=totals(counts))
        check(gift, f"{renderer}.Update读_ID及{days}个日字段。9行中_ID=1每列均为{event}信物1枚。")

        store = prefix+"treasure"
        for r in rows(store):
            cost = pairs(r["_Need"])
            if prefix == "yuanchun":
                output = [amount(r["_ItemID"], r["_ItemNum"])]
                limit = r["_MaxTimes"]
                note = "_MaxTimes为配置上限，重置周期未知。"
            else:
                output = pairs(r["_Get"])
                limit = None
                note = "_Time照录，未确认是否为限次或刷新周期。"
            product, = output
            payment, = cost
            if product["name"] != r["_Name"]:
                raise ValueError((store, r["_Name"], product))
            add("trades", store, r, f"{event}·{product['name']}（以{payment['name']}兑换）",
                "单次兑换，信物按物品ID独立核算。"+note, cost=cost, output=output,
                time_raw=r.get("_Time"), limit_raw=limit, event_token=token)
            if payment["item_id"] == token:
                count, rest = divmod(available, payment["quantity"])
                capped = min(count, limit) if limit is not None else None
                add("budgets", store, r, f"{event}·{product['name']}信物预算",
                    "假设礼包_ID=1各日各领一次且全部信物只用于此项。算术次数和余数未套用_Time，"
                    "仅元春另列_MaxTimes约束结果。各方案互斥，不代表实际可兑。",
                    gift_table="table"+gift, gift_id=1, token=amount(token, available),
                    unit_cost=payment, per_trade=product, arithmetic_trades=count,
                    arithmetic_output=count*product["quantity"], arithmetic_remainder=rest,
                    capped_output=None if capped is None else capped*product["quantity"],
                    capped_remainder=None if capped is None else available-capped*payment["quantity"])
        if prefix == "yuanchun":
            check(store, "TreasureData..ctor读取_ItemID、_ItemNum、_Need、_MaxTimes。"
                  "第3项戒换石最多2次，第4项石换戒最多1次，均为1换1。")
        else:
            check(store, "TreasureData..ctor读取_Get、_Need、_Time、_PlaceID。前18项支付"
                  +event+"信物，第19项以天元之戒换天元石。妖髓丹、化妖丹各1信物换1颗，_Time=10原样保留。")

    for table, label, panel in (("chunjiebook", "丙午法会", "UIChunJieBook"),
                                ("may1book", "第三届修真大会", "UI2024MayBook"),
                                ("tianyuanbook", "天元", "UITianYuanBook")):
        for r in rows(table):
            books = pairs(r["_Item"])
            add("books", table, r, label+"·"+books[0]["name"]+"等功法",
                "_Price仅为历史字段，单位未知。未确认整组发放或任选。",
                books=books, descriptions=[item(x["item_id"])["_Desc"] for x in books])
        check(table, panel+".OnRefreshPanel读取_Type、_Price、_Item。两档原值0/100，各列6种功法各1本。")

    table = "tianyuanmeetingdailygife"
    for r in rows(table):
        for slot in range(1, 6):
            need, reward = f"_Need{slot}", f"_Reward{slot}"
            code, value = map(int, r[need].rstrip(";").split(","))
            add("meeting", table, {"_ID": r["_ID"], need: r[need], reward: r[reward]},
                f"天元大会·第{r['_ID']}组第{slot}项",
                "条件与奖励按相同后缀配对。条件不是物品成本，类型分支未验证，不据0,0断定无条件。",
                condition_type=code, condition_value=value, reward=pairs(r[reward]))
    check(table, "UITianYuanMeetPanel.CanReward读取5列条件。TianYaunGifeItemRender.Update"
          "还读地图、境界、炼器、炼丹和九天名称。7组35项，保留条件码，未确定逐码映射。")
    for r in rows("tianyuanshanggumishu"):
        book = item(r["_ItemID"])
        initial = re.search(r"初始可增进(\d+)点修为", book["_Desc"])
        add("ancient", "tianyuanshanggumishu", r, r["_Name"],
            "仅物品描述中的初始修为，随领悟度变化，未推算成长公式。",
            item=book, initial_exp=int(initial[1]) if initial else None)
    check("tianyuanshanggumishu", "UITianYuanShangGuMiFaPanelItemRender1.Update读_Name。"
          "27条_ItemID与物品同名，初始修为取各自描述。")

    for r in rows("xiuzhendaobaotreasure"):
        goods, = pairs(r["_Goods"])
        add("dao_treasure", "xiuzhendaobaotreasure", r, "道缘宝库·"+goods["name"],
            "_DyNum保留原码，未确认扣除方式。使用或学习门槛见物品说明。",
            goods=goods, item=item(goods["item_id"]))
    check("xiuzhendaobaotreasure", "DaoYuanBaoKuItem.SetIndex读取_DyNum、_Goods、物品名。"
          "3项_DyNum均2，道宝法囊需元婴，仙、神图纸分别需洞虚五品、大罗金仙九品炼器师。")
    for r in rows("xiuzhendaoyuanreward"):
        add("door", "xiuzhendaoyuanreward", r, "道缘之门·"+r["_Name"],
            "仅角色、形象与两段对话。未列奖励物品与概率。")
    check("xiuzhendaoyuanreward", "UI2024MayDoorPanel.OnRefreshPanel读取5个角色的名称、形象和对话，"
          "无法由有缘人文本推出具体奖励。")

    for r in rows("recharge"):
        add("recharge", "recharge", r, "历史档位·"+r["_Name"],
            "_Rmb、_Number与_Gold为旧包字段，未核验平台商品、币种、到账或首充规则。")
    check("recharge", "UIShangLingPanel.OnOpen读_Number和_Rmb，UIRechargePanel.OnOpen读_Gold。"
          "六行三列数值相同，无现价推定。")
    for r in rows("rechargereward"):
        add("recharge_rewards", "rechargereward", r, "历史奖励·"+r["_Name"],
            "仅列单档_Need及奖励。未验证后两档单位、累计范围、重置及叠领规则。",
            reward=pairs(r["_Reward"]))
    check("rechargereward", "SkyRewardItem.Update读取_ID、_Name、_Reward。前四档名称与_Need相符，"
          "末两档仅保留50000、100000原值。")
    previous = 0
    cumulative = Counter()
    for r in rows("yearreward"):
        reward = pairs(r["_Reward"])
        for x in reward:
            cumulative[x["item_id"]] += x["quantity"]
        add("years", "yearreward", r, r["_Name"],
            "按修真年数。累计仅假设自首档至本档各领一次，未确认漏领补发，不折现实时间。",
            reward=reward, additional_years=r["_Need"]-previous, cumulative=totals(cumulative))
        previous = r["_Need"]
    check("yearreward", "UITrain.GetSkyRewardState、SkyRewardItem.GetState直接读_Need。"
          "28个修真年数档从100至100000，和累充奖励分表。")

    for r in rows("yuanchunyandao"):
        reward, = pairs(r["_Reward"])
        add("yandao", "yuanchunyandao", r, f"演道记录{r['_ID']}·{reward['name']}",
            "客户端有多个界面引用。按实际物品ID归属，未合入元春礼包预算。", reward=reward)
    check("yuanchunyandao", "ChunJieYanDaoItemRender与YuanCunYanDaoItemRender均读_Reward。"
          "第1项17814为丙午法会信物，与乙巳元春信物17790分开。")
    for r in rows("yuanchunlundao"):
        add("discussion", "yuanchunlundao", r, f"元春论道配置{r['_ID']}",
            "_Times为原值，未确认_ID代表境界或次数重置周期。")
    check("yuanchunlundao", "24项_ID从1至231每10一档，_Times从10至125每档加5。"
          "未见直接字段读取，不能确定适用境界。")
    for r in rows("yuanchunlundaoevent"):
        add("discussion_logs", "yuanchunlundaoevent", r, f"法会论道日志{r['_ID']}",
            "多活动共用文案，角色与内容不作掉落或奖励证据。")
    check("yuanchunlundaoevent", "UIChunJieLunDao、UI2024MayLunDao、UIYuanChunLunDao和"
          "UITianYuanLunDao均在OnItem1Render读取_Word，57条为共享日志。")
    for r in rows("rushengdaojuanevent"):
        label = {1:"游学所得", 2:"途中斗法", 3:"大儒道场斗法"}[r["_Type"]]
        add("scroll", "rushengdaojuanevent", r, "儒圣道卷·"+label,
            "按_Text1概括，保留各列模板，奖励占位符及胜负未知。")
    check("rushengdaojuanevent", "UIRuShengYuanMapPanel.Onlist_logItemRender读取_Text1至10。"
          "3类首列分别涉及游学所得、途中斗法、大儒道场斗法。")
    for r in rows("rushenglundaoevent"):
        add("scholar", "rushenglundaoevent", r, f"儒圣论道日志{r['_ID']}",
            "日志类型和原文，不推算抽取概率或奖励。")
    check("rushenglundaoevent", "RuShengYuanLunDaoTaiData.GetLogContent读取_Text2，"
          "UIRuShengYuanLogRender.OnLinkClicked同读_Type。类型1有100项，类型2有30项。")
    return sections, checks
