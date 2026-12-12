"""One target, one sect and one displayed quota. No assumed shop refresh or average harvest."""
from collections import Counter

if __package__:
    from .discovery import ALIASES
else:
    from discovery import ALIASES


def _integer(n):
    if type(n) is not int or n < 0:
        raise ValueError("数量、额度与贡献须为非负整数")
    return n


def _name(label):
    if not isinstance(label,str) or not label:
        raise ValueError("药材须用名称")
    if label.endswith("种子"):
        return ALIASES.get(label[:-2],label[:-2])+"种子"
    return ALIASES.get(label,label)


def _amounts(values):
    if values is not None and not isinstance(values,dict):
        raise ValueError("库存与保留量须为对象")
    out = Counter()
    for label,n in (values or {}).items():
        name = _name(label)
        if name in out:
            raise ValueError(f"重复录入别名：{name}")
        out[name] = _integer(n)
    return out


def _lots(short, size):
    return max(0,(short+size-1)//size)


def _inputs(cat, target, sect, title_id, limits):
    crops = {r["name"]:r for r in cat.get("herb_seeds")}
    sources = cat.get("herb_sources")
    cultivation = {r["name"]:r for r in sources if r["kind"]=="cultivation"}
    if target not in cultivation:
        raise ValueError("仅支持有药材来源交叉记录的炼丹药材，不含洞府灵草")
    market = {r["id"]:r for r in cat.get("sect_market") if r["sect"]==sect}
    if not market:
        raise ValueError("未知宗门类别")
    rules = [r for r in sources if r["kind"]=="sect_exchange" and r["sect"]==sect
             and r["name"]==target and len(r["cost"])==1 and r["cost"][0]["name"] in crops]
    if len(rules)>1:
        raise ValueError("多种上游配方需分别核验")
    donor = rules[0]["cost"][0]["name"] if rules else None
    route = [target]+([donor] if donor else [])
    offers, herbs = {}, {}

    def link(r, ref=None):
        if ref and (r["item_id"]!=ref.get("item_id",r["item_id"]) or
                    (r["id"],r["limit"],r["count"],r["cost"]) !=
                    (ref["id"],ref["limit_raw"],ref["quantity"],
                     {c["name"]:c["quantity"] for c in ref["cost"]})):
            raise ValueError("宝库价格、数量或限额与药材索引不一致")
        if r["count"]<=0 or len(r["cost"])!=1 or next(iter(r["cost"].values()))<=0:
            raise ValueError("宝库每笔商品及消耗须为正数")
        row = dict(r,remaining=_integer(r["limit"]))
        offers[row["id"]] = row
        return row

    def buy(name, ref):
        rows = [r for r in market.values() if r["name"]==name and set(r["cost"])=={"宗门贡献"}]
        if len(rows)>1 or ref and not rows:
            raise ValueError("宝库贡献购入行缺失或冲突")
        return link(rows[0],ref) if rows else None

    exchange = None
    if donor:
        exchange = link(market[rules[0]["id"]],rules[0])
        if exchange["name"]!=target:
            raise ValueError("宝库兑换目标不一致")
    for name in route:
        r = crops[name]
        ref = cultivation.get(name)
        if ref and (r["id"],r["seed"],r["min"],r["max"],r["need_raw"]) != (
                ref["id"],ref["seed"],ref["minimum"],ref["maximum"],ref["title_id"]):
            raise ValueError("收成或称号与药材索引不一致")
        if not 0<r["min"]<=r["max"]:
            raise ValueError("收成范围异常")
        seed_ref = next((v for v in ref["seed_offers"] if v["sect"]==sect),None) if ref else None
        finished_ref = next((v for v in sources if v["kind"]=="sect_exchange" and v["sect"]==sect
                             and v["name"]==name and v["cost"][0]["name"]=="宗门贡献"),None)
        seed_offer = buy(r["seed"],seed_ref)
        if ref and seed_offer and (not seed_ref or seed_offer["item_id"]!=ref["seed_item_id"]):
            raise ValueError("种子物品引用未匹配")
        herbs[name] = dict(r, title=ref["required_title"] if ref else None,
                           eligible=None if title_id is None else title_id>=r["need_raw"],
                           seed_offer=seed_offer, finished_offer=buy(name,finished_ref))
    if sum(h["finished_offer"] is not None for h in herbs.values())>1:
        raise ValueError("多渠道同时购买成品未验证")
    if limits is not None and not isinstance(limits,dict):
        raise ValueError("limits 应为商品名或编号到剩余次数的映射")
    seen = set()
    for key,val in (limits or {}).items():
        label = _name(str(key))
        matches = [r for i,r in offers.items() if label in (r["name"],str(i))]
        if len(matches)!=1 or matches[0]["id"] in seen:
            raise ValueError(f"商品额度重复或不明确，请指定对应的宝库编号：{key}")
        row, left = matches[0], _integer(val)
        if left>row["limit"]:
            raise ValueError("本次剩余额度不能超过旧包单次限额")
        row["remaining"] = left
        seen.add(row["id"])
    return donor, herbs, exchange


def _price(offer):
    return offer["cost"]["宗门贡献"] if offer else 0


def _seed_choices(h, stock, budget, enabled):
    if not enabled or not h or h["eligible"] is False:
        yield 0,0,0
        return
    have, offer = stock[h["seed"]],h["seed_offer"]
    yield have,0,0
    if offer:
        for lots in range(1,min(offer["remaining"],budget//_price(offer))+1):
            yield have+lots*offer["count"],lots,lots*_price(offer)


def _scenario(target, quantity, stock, donor, upstream_need, herbs, exchange, budget,
              batches, endpoint, allow_finished, planting=True):
    """Enumerate exchange lots and paid seed offers. Owned seeds need no per-unit search.

    With one possible contribution purchase of harvested herbs, first reserve the fewest
    plots needed for the exchange given that budget. Fill the target with direct seeds,
    then spare plots replace paid herbs. Both purchases and exchanges use integer lots.
    """
    direct, via = herbs[target],herbs.get(donor)
    yd, yu = direct[endpoint],via[endpoint] if via else 1
    price, out = (exchange["cost"][donor],exchange["count"]) if exchange else (0,1)
    gap = max(0,quantity-stock[target])
    max_x = min(exchange["remaining"],_lots(gap,out)) if exchange else 0
    finished = next((r["finished_offer"] for r in herbs.values()
                     if allow_finished and r["finished_offer"]),None)
    pack = finished["count"] if finished else 1
    scores, options = {}, {}
    for dmax,db,dc in _seed_choices(direct,stock,budget,planting):
        for umax,ub,uc in _seed_choices(via,stock,budget-dc,planting):
            slots = dmax+umax if batches is None else batches
            max_f = min(finished["remaining"],(budget-dc-uc)//_price(finished)) if finished else 0
            via_paid = finished and finished["name"]==donor
            for x in range(max_x+1):
                raw = max(0,x*price+upstream_need-stock[donor]) if x else 0
                least_u = _lots(raw-(max_f*pack if via_paid else 0),yu)
                if least_u>min(umax,slots):
                    break
                for only_via in ((False,True) if x else (False,)):
                    remaining = max(0,gap-x*out)
                    d = 0 if only_via else min(dmax,slots-least_u,_lots(remaining,yd))
                    f = 0
                    if via_paid:
                        f = _lots(raw-min(umax,slots-d)*yu,pack)
                    elif finished and not only_via:
                        f = min(max_f,_lots(remaining-d*yd,pack))
                        d = min(d,_lots(remaining-f*pack,yd))
                    u = _lots(raw-(f*pack if via_paid else 0),yu)
                    direct_output = d*yd+(0 if via_paid else f*pack)
                    produced = direct_output+x*out
                    spend = dc+uc+f*_price(finished)
                    route = "direct" if not x else ("mixed" if direct_output else "upstream")
                    rank = (max(0,gap-produced),spend,d+u,x,max(0,produced-gap))
                    if route in scores and scores[route]<=rank:
                        continue
                    scores[route] = rank
                    options[route] = (d,u,db,ub,x,f,produced,spend)

    def explain(route):
        d,u,db,ub,x,f,produced,spend = options[route]
        buys, planted, harvest, checks = {}, {}, {}, []
        for herb,count,purchased in ((direct,d,db),(via,u,ub)):
            if count:
                planted[herb["seed"]] = count
                harvest[herb["name"]] = count*herb[endpoint]
                if herb["eligible"] is None:
                    checks.append(herb["title"] or f"灵植称号编号{herb['need_raw']}")
            if purchased:
                buys[herb["seed"]] = purchased
        if f:
            buys[finished["name"]] = f
        trade = None
        if donor:
            left = stock[donor]+u*yu+(f*pack if finished and finished["name"]==donor else 0)-x*price
            trade = dict(donor=donor,lots=x,used=x*price,received=x*out,remaining=left,
                         upstream_need=upstream_need,unmet_own_need=max(0,upstream_need-left))
        return dict(route=route,missing=max(0,gap-produced),produced=produced,
                    surplus=max(0,stock[target]+produced-quantity),contribution=spend,
                    contribution_left=budget-spend,purchase_lots=buys,planted=planted,
                    batches=d+u,harvest=harvest,exchange=trade,unconfirmed_titles=checks)

    routes = {k:explain(k) for k in options}
    return {"best":routes[min(scores,key=scores.get)],"by_route":routes}


def seed_plan(cat, *, target, quantity, sect, budget, stock=None, keep=None, batches=None,
              title_id=None, limits=None, upstream_need=0, allow_finished=False):
    """按目标总量比较单次购种和一跳换药。stock 同时接受成品名和种子名。

    例 seed_plan(cat,target="人参",quantity=80,sect="仙宗",budget=150,
                 stock={"天青菊":49},upstream_need=19,batches=1,title_id=2)。
    keep 是已锁库存，upstream_need 是另需预留的上游药材，可超过现有库存。
    limits 为本次可用的宝库购买/兑换次数。batches 为允许种植的总份数。
    """
    target = _name(target)
    for n in (quantity,budget,upstream_need):
        _integer(n)
    for n in (title_id,batches):
        if n is not None:
            _integer(n)
    if type(allow_finished) is not bool:
        raise ValueError("allow_finished 须为布尔值")
    available, reserved = _amounts(stock), _amounts(keep)
    if reserved-available:
        raise ValueError("已锁库存不能超过现有数量")
    available.subtract(reserved)
    donor, herbs, exchange = _inputs(cat,target,sect,title_id,limits)
    if upstream_need and not donor:
        raise ValueError("该宗门没有对应的上游换药途径")
    args = target,quantity,available,donor,upstream_need,herbs,exchange,budget,batches
    return dict(target=target,quantity=quantity,stock=available[target],sect=sect,budget=budget,
                batches=batches,title_id=title_id,allow_finished=allow_finished,
                herbs=herbs,exchange_offer=exchange,
                conservative=_scenario(*args,"min",allow_finished),
                optimistic=_scenario(*args,"max",allow_finished),
                without_planting=_scenario(*args,"min",True,planting=False)["best"],
                source="herb_seeds / herb_sources / sect_market · Android APK 1.1.6",
                scope="各案独立。先最小化目标缺口，再比贡献、种植份数、兑换次数和溢出。"
                      "只比本宗买种、自有种子和一级上游整批换药，不计跨宗、二跳、刷新或时间收益。"
                      "默认不买成品，without_planting 单列允许买成品且不种植的备选。"
                      "未填称号或可种份数仅作条件预算，须核对称号、田位及当期余量。"
                      "配置收成上下界分别独立优化，非均值或实测保证。")
