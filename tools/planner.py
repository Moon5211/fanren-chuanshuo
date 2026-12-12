"""Resource-constrained projections. Reads the public JSON shards only."""
import argparse
import json
import math
from collections import Counter
from itertools import combinations
from pathlib import Path

if __package__:
    from .joint_budget import budget_plan
    from .ascend_links import ascend_budget
    from .gear_plan import optimize_gear
    from .skill_queue import compare_queue
    from .seed_budget import seed_plan
    from .furnace_links import compare_furnaces
    from .sword_links import sword_fitness_budget
    from .pre_jinxian import route_budget, best_pill_batches
    from .gear_gate import gate_plan
    from .encounter_budget import encounter_budget
    from .treasure_budget import treasure_budget
    from .inner_route import inner_route
    from .merit_switch import merit_switch
    from .skill_points import skill_points, skill_running
    from .skill_allocation import allocate_skills
    from .pet_links import growth_budget, aptitude_plan
    from .challenge_compare import challenge_compare
    from .reforge import reforge_plan
    from .rune_compare import compare_runes
    from .tour_links import rank_mentors
    from .vocation_links import soul_budget, tea_budget
    from .xuantian_links import trial_plan, ring_budget
    from .discovery import ALIASES
    from .development import compare_treasures
    from .progression import manual_plan, rank_plan
    from .exploration_yield import batches, summarize, normalized_samples, stone_bases
    from .round_race import compare_rounds
    from .inner_optimizer import compare as inner_compare
else:
    from joint_budget import budget_plan
    from ascend_links import ascend_budget
    from gear_plan import optimize_gear
    from skill_queue import compare_queue
    from seed_budget import seed_plan
    from furnace_links import compare_furnaces
    from sword_links import sword_fitness_budget
    from pre_jinxian import route_budget, best_pill_batches
    from gear_gate import gate_plan
    from encounter_budget import encounter_budget
    from treasure_budget import treasure_budget
    from inner_route import inner_route
    from merit_switch import merit_switch
    from skill_points import skill_points, skill_running
    from skill_allocation import allocate_skills
    from pet_links import growth_budget, aptitude_plan
    from challenge_compare import challenge_compare
    from reforge import reforge_plan
    from rune_compare import compare_runes
    from tour_links import rank_mentors
    from vocation_links import soul_budget, tea_budget
    from xuantian_links import trial_plan, ring_budget
    from discovery import ALIASES
    from development import compare_treasures
    from progression import manual_plan, rank_plan
    from exploration_yield import batches, summarize, normalized_samples, stone_bases
    from round_race import compare_rounds
    from inner_optimizer import compare as inner_compare

DAY = 86400
DEFAULT_DAYS = (1, 3, 7, 14, 30, 60)
DATA = Path(__file__).resolve().parents[1] / "data"


def read(path):
    return path.read_text(encoding="utf-8-sig")


class Catalog:
    def __init__(self, data=DATA):
        self.data = Path(data)
        self.keys = json.loads(read(self.data / "latest.json"))["indexes"]
        self.cache = {}

    def get(self, key):
        if key not in self.cache:
            parts = self.keys[key]
            if isinstance(parts, str):
                self.cache[key] = json.loads(read(self.data / parts))
            else:
                self.cache[key] = [r for p in parts for r in json.loads(read(self.data / p))]
        return self.cache[key]

    def named(self, key):
        return {r["name"]: r for r in self.get(key)}


def amount(n, *, positive=False, integer=False):
    if type(n) not in (int, float) or not math.isfinite(n) or n < 0 or (integer and type(n) is not int) or (positive and not n):
        raise ValueError(f"Invalid amount {n!r}")
    return n


def amounts(d):
    out = Counter()
    for k,v in d.items():
        name = ALIASES.get(k,k)
        if name in out:
            raise ValueError(f"同一份输入重复填写别名，请只保留一项 {name}")
        out[name] = amount(v)
    return out


def accumulate(stock, needed, multiple=1):
    for key, value in needed.items():
        stock[key] += multiple*value


def take(stock, cost, exchange, limits):
    """Atomic payment. Convert only whole lots, never consume a direct ingredient twice."""
    trial = stock.copy()
    trades = Counter()
    for item, qty in cost.items():
        trial[item] -= qty
    for item in sorted(cost):
        if trial[item] >= -1e-8:
            continue
        if item not in exchange:
            return None
        donor, price, batch = exchange[item]
        lots = math.ceil((-trial[item]-1e-8)/batch)
        if lots > limits[item] or trial[donor] + 1e-8 < price*lots:
            return None
        trial[donor] -= price*lots
        trial[item] += batch*lots
        trades[item] += lots
    stock.clear()
    stock.update({k:max(0,v) for k,v in trial.items()})
    limits.subtract(trades)
    return trades


def skill_steps(row, info):
    """First level is already learned. Linear base and rounding are explicit hypotheses."""
    start = amount(info["level"], positive=True, integer=True)
    end = amount(info.get("target",10), positive=True, integer=True)
    if not 1 <= start <= end <= 10:
        raise ValueError("Skill levels must be 1–10 and non-decreasing")
    base = row["base"]
    if "book_id" in info:
        supplied = amount(info["book_id"],positive=True,integer=True)
        if base is None and row.get("book_candidate",{}).get("item_id")==supplied:
            base = row["book_candidate"]["base"]
        elif base is None or supplied!=row.get("item_id"):
            raise ValueError("功法与指定书号不符或书中没有可用基础值")
    if base is None:
        if "book_candidate" in row:
            return [], "正向引用有异文，需核对并指定候选 book_id 后试算"
        if "unresolved_book" in row:
            return [], "书籍学习说明与技能名冲突，需核实首重"
        return [], "缺同名物品基础值"
    if row["root_flag"] and info.get("root_percent") is None:
        return [], "缺对应灵根增幅"
    root = amount(info.get("root_percent",0)) if row["root_flag"] else 0
    scale = info.get("seconds_per_cost")
    effect = row["effect"].removeprefix("增加").removesuffix("提高")
    mode = info.get("rounding","decimal")
    if mode not in ("decimal","float32"):
        raise ValueError("功法取整情景为 decimal 或 float32")
    prev = skill_points(base,start,root)
    result = []
    for level in range(start+1,end+1):
        raw = row["costs_2_to_10"][level-2]
        duration = amount(scale, positive=True)*raw if scale is not None else None
        next_points = skill_points(base,level,root)
        gains = {k:next_points[k]-prev[k] for k in next_points}
        prev = next_points
        gain = gains[mode]
        result.append({"level":level, "gain":{effect:gain}, "raw_cost":raw,
                       "rounding":mode,"gain_scenarios":gains,"book_id":info.get("book_id",row.get("item_id")),
                       "gain_per_raw_cost":gain/raw if raw else None,
                       "seconds":duration, "gain_per_hour":gain*3600/duration if duration else None})
    return result, None if scale is not None else "缺实际时间换算，按原值比较"


def _available(config):
    stock, hold = amounts(config.get("inventory",{})), amounts(config.get("keep",{}))
    for item,qty in hold.items():
        if stock[item]<qty:
            raise ValueError("Cannot reserve unavailable stock: "+item)
        stock[item] -= qty
    return stock,hold


def _daily_liquid(config, cat, daily, other):
    """Fixed, explicit daily conversions. Pay the ingredient from the same ledger."""
    request = config.get("daily_liquid")
    if request is None:
        return None
    if not isinstance(request,dict) or not request:
        raise ValueError("daily_liquid 请写每天实际愿意转化的物品和整数数量")
    table = cat.named("liquid_conversion")
    entries, total = [], 0
    for key, count in amounts(request).items():
        amount(count,integer=True,positive=True)
        if key not in table or key in ("玄天灵液","灵液"):
            raise ValueError("没有可核对的转液记录 "+key)
        row=table[key]
        per=amount(row["liquid"],integer=True,positive=True)
        daily[key] += count
        total += count*per
        entries.append(dict(name=key,item_id=row["item_id"],quantity=count,each=per,drops=count*per))
    consumed=min(total,daily["灵液"])
    if consumed:
        daily["灵液"]-=consumed
        if not daily["灵液"]:
            del daily["灵液"]
    if total>consumed:
        other["灵液"]+=total-consumed
    return dict(entries=entries,produced=total,used_for_daily=consumed,net_added=total-consumed,
                source="Android APK 1.1.6 · tablelingyeexchange × tableitem",
                scope="固定日转化量，与日常共用药材。多余灵液计入日收入，外部日收入不应再含此笔。不可抵玄天灵液。")


def prepare(config, cat, *, available=None):
    if available is None:
        available,_ = _available(config)
    known_pills = cat.named("stat_pills")
    recipes = cat.named("craft_recipes")
    wines = cat.named("wine_costs")
    need, daily, daily_queue = Counter(), amounts(config.get("daily_reserve",{})), Counter()
    data, pending, manual, skill_ranks = [], {}, {}, {}
    daily_products = set()
    for key, entry in config.get("daily_crafts",{}).items():
        row = recipes.get(key) or wines.get(key)
        if not row or not row.get("item_confirmed",True) or not row.get("planning_eligible",True):
            raise ValueError("Unverified daily recipe: "+key)
        count = amount(entry["attempts"],integer=True)
        if not count:
            continue
        daily_products.add(key)
        accumulate(daily,row["ingredients"],count)
        if row.get("ink"):
            daily["灵墨"] += row["ink"]*count
        if entry.get("queue"):
            daily_queue[entry["queue"]] += amount(entry["seconds"],positive=True)*count
        elif row.get("kind")=="elixirs":
            pending[key] = "固定日常只预留材料，缺丹房或占用时长"
    for key, entry in config.get("pills",{}).items():
        if not isinstance(entry,dict) or entry.get("used") is None:
            raise ValueError(f"{key} 缺已服用数量 used，尚未服用请填 0")
        row = known_pills[key]
        used = amount(entry["used"],integer=True)
        target = amount(entry.get("target",row["safe_use_count"]),integer=True)
        if not used <= target <= row["safe_use_count"]:
            raise ValueError(f"丹毒上限或目标不合法 {key}")
        remaining = target-used
        if not remaining:
            continue
        if key in daily_products or daily[key]:
            raise ValueError("待服丹药不可同时列作每日炼制或日常消耗 "+key)
        ready = min(remaining,amount(available.get(key,0),integer=True))
        craft = remaining-ready
        batch = amount(entry.get("yield_each",1),integer=True,positive=True)
        probability = amount(entry.get("success",1),positive=True)
        if probability > 1:
            raise ValueError("Probability exceeds 1")
        attempts = math.ceil(craft/batch)/probability
        if attempts:
            accumulate(need,row["ingredients"],attempts)
        manual[key] = {"pills":remaining,"carried":ready,"craft":craft,"expected_attempts":attempts,
                       "carried_gain":{row["stat"]:row["points"]*ready},
                       "craft_gain":{row["stat"]:row["points"]*craft},
                       "gain":{row["stat"]:row["points"]*remaining},
                       "ingredients":{k:v*attempts for k,v in row["ingredients"].items()}}
        if not craft:
            continue
        if entry.get("seconds_each") is None:
            pending[key] = "缺单次实耗秒数，仅计算材料"
            continue
        seconds = amount(entry["seconds_each"],positive=True)/probability
        steps = [{"cost":{n:q/probability for n,q in row["ingredients"].items()},
                  "gain":{row["stat"]:row["points"]*min(craft-i,batch)}, "seconds":seconds}
                 for i in range(0,craft,batch)]
        surplus = (-craft) % batch
        if surplus:
            steps[-1]["surplus"] = {key:surplus}
        data.append({"name":key, "queues":entry.get("queues",["主丹房"]), "steps":steps, "parallel":True})
    skills = cat.named("skill_upgrades") if config.get("skills") else {}
    for key, entry in config.get("skills",{}).items():
        steps, missing = skill_steps(skills[key],entry)
        skill_ranks[key] = steps
        if missing:
            pending[key] = missing
        elif steps:
            data.append({"name":key, "queues":entry.get("queues",["功法"]), "steps":steps})
    for entry in config.get("projects",[]):
        key = entry["name"]
        if key in config.get("pills",{}):
            raise ValueError("Duplicate project name: "+key)
        if entry.get("requires"):
            pending[key] = entry["requires"]
            continue
        if entry.get("unlock_level") and (config.get("realm_level_id") or 0)<entry["unlock_level"]:
            pending[key] = "未确认达到解锁境界"
            continue
        steps = [{"cost":dict(amounts(step.get("cost",{}))),"gain":step["gain"],
                  "seconds":amount(step["seconds"]),"per_day":step.get("per_day",{})} for step in entry["steps"]]
        data.append({"name":key,"steps":steps,"queues":entry.get("queues",["单项投入"])})
    if len({e["name"] for e in data}) != len(data):
        raise ValueError("Duplicate project name")
    for project in data:
        if not project["queues"] or not isinstance(project["queues"],list):
            raise ValueError("Provide at least one queue")
        for step in project["steps"]:
            for value in (*step["gain"].values(),*step.get("per_day",{}).values()):
                amount(value)
    return data, daily, daily_queue, need, manual, skill_ranks, pending


def herb_exchanges(cat, enabled):
    if enabled is True:
        enabled = "仙宗"
    ranges = {"仙宗":range(37,43), "神宗":range(162,168)}
    if enabled not in ranges:
        return {},Counter()
    allowed = {"千年人参","千年虫草","千年何首乌","清灵草","血精草","太玄果"}
    exchange,limits = {}, Counter()
    for row in cat.get("sect_market"):
        if row["sect"]==enabled and row["name"] in allowed and row["id"] in ranges[enabled]:
            ((donor,price),) = row["cost"].items()
            exchange[row["name"]] = (donor,price,row["count"])
            limits[row["name"]] = row["limit"]
    return exchange, limits


def resource_window(need, stock, yields, daily, exchange, limits, max_days=365, *, at_deadline=False):
    """One fixed quota. Optionally defer the entire target payment to the last day."""
    relevant = list(sorted(set(need)|set(daily)))
    required = Counter({k:max(0,v-stock[k]) for k,v in need.items()})
    unknown = sorted(k for k in relevant if k not in yields and (required[k] or daily[k]))
    if not need and not at_deadline:
        return {"days":0,"stock_gap":{},"missing_daily_data":[],"exchange_lots":{}}
    failed = None
    running, quotas, daily_lots = stock.copy(),limits.copy(),Counter()
    for days in range(max_days+1):
        if days:
            accumulate(running,yields)
            trades = take(running,daily,exchange,quotas)
            if trades is None:
                return {"days":None,"stock_gap":dict(required),"missing_daily_data":unknown,
                        "daily_shortfall_day":days,"short_before_exchange": {
                            k:round(daily[k]-running[k],4) for k in daily if daily[k]>running[k]}}
            daily_lots.update(trades)
        if at_deadline and days < max_days:
            continue
        bank = running.copy()
        paid = take(bank,need,exchange,quotas.copy())
        if paid is not None:
            return {"days":days,"stock_gap":dict(required),"missing_daily_data":unknown,
                    "exchange_lots":dict(daily_lots+paid),
                    "leftover":{k:round(bank[k],3) for k in relevant}, "previous_gap_before_exchange":failed}
        failed = {k:round(need[k]-bank[k],3) for k in need if need[k]>bank[k]+1e-8}
    return {"days":None,"stock_gap":dict(required),"missing_daily_data":unknown,
            "short_before_exchange_at_limit": failed, "day_limit":max_days}


def pill_thresholds(need, stock, daily, other, exchange, limits, budgets, measured, days,
                    *, projections=None):
    """Solo-map necessary average yields. No inference from other maps or generic grass.

    Only the six audited one-hop trades are eligible. Each has a distinct donor,
    which must cover its own pill and daily requirements before conversion.
    """
    def quantity(k):
        return need[k] + daily[k]*days - stock[k] - other[k]*days
    maps = {}
    for area, budget in budgets.items():
        rounds = budget["effective_daily_rounds"]*days
        if not rounds or area=="库存":
            continue
        rates = measured.get(area,{}).get("materials",{})
        rows = {}
        for name in sorted(set(need) | set(daily)):
            if name=="灵石":  # Fee and net/gross handling remains in the projection.
                continue
            gap = max(0,quantity(name))
            source = rates.get(name,{})
            direct = source.get("per_round")
            row = {"need_from_runs":gap,"direct_per_100":100*gap/rounds,
                   "measured_per_100":None if direct is None else 100*direct,
                   "sample_rounds":source.get("rounds",0)}
            credit = 0
            if name in exchange:
                donor,price,batch = exchange[name]
                upstream = rates.get(donor,{})
                surplus = max(0,rounds*upstream.get("per_round",0)-quantity(donor))
                possible = min(limits[name],math.floor((surplus+1e-8)/price))
                lots = min(possible,math.ceil(max(0,gap-1e-8)/batch))
                credit = lots*batch
                row["trade"] = {
                    "donor":donor, "donor_sample_rounds":upstream.get("rounds",0),
                    "surplus_before_swap":surplus, "usable_lots":lots,
                    "donor_cost":price*lots, "credit":credit, "quota":limits[name],
                    "direct_per_100_if_quota_funded":max(0,gap-limits[name]*batch)*100/rounds}
            required = max(0,gap-credit)
            row["direct_per_100_after_available_trades"] = 100*required/rounds
            row["remaining_gap_at_measured_mean"] = (None if direct is None and required>0
                                                    else max(0,required-rounds*(direct or 0)))
            rows[name] = row
        # Cumulative donor surplus can hide a shortfall in an earlier daily
        # payment. Reuse the ledger and its exact fee-adjusted supply.
        projection = (projections or {}).get(area)
        timing = dict(earliest_ready_day=None, ready_by_deadline=None,
                      ready_after_daily_through_deadline=None, daily_shortfall_day=None)
        if projection is not None:
            first = projection["pill_resource_only"]["days"]
            last = resource_window(need, stock, Counter(projection["supply"]), daily,
                                   exchange, limits, days, at_deadline=True)
            early = first is not None and first <= days
            missing = last["missing_daily_data"]
            timing.update(earliest_ready_day=first if early else None,
                          ready_by_deadline=True if early else (None if missing else False),
                          ready_after_daily_through_deadline=True if last["days"] is not None
                          else (None if missing else False),
                          daily_shortfall_day=last.get("daily_shortfall_day"),
                          missing_daily_data=missing)
        maps[area] = {"total_rounds":rounds, "materials":rows, **timing}
    return {"days":days, "maps":maps,
            "scope":"单图备料必要均值，非掉落预测。未测为 null。只抵扣库存、日入及本图已测的上游余量，"
                    "整批兑换共用一次初始限额。全额兑换列仅为上游充足情景。"
                    "ready_by_deadline 表示截至该日曾可备齐，含期初库存。ready_after_daily_through_deadline "
                    "要求每日先扣日常，到截止日再付目标。daily_shortfall_day 为仅按已知供给的首次日常缺口日。"
                    "缺观测且供给不足或无单图推算时留空。未核实炼制成功或完工日期。"}


def market_window(cat, sect, budget, purchase_caps, need, stock, daily, supply,
                  exchange, limits, deadline, remaining, max_days=365, rounds_per_day=None):
    """Quote six disjoint herb chains. One offer per chain accepts contribution.

    Track peak cumulative shortages at each prefix, not just final balances.
    A future harvest cannot pay for a daily craft already missed. Compare each
    finish date independently without spending trial lots on the next date.
    """
    market = [r for r in cat.get("sect_market") if r["sect"]==sect]
    ids = range(189,195) if sect=="仙宗" else range(62,68)
    links = {r["name"]:r for r in market if r["id"] in ids}
    donors = {d for d,_,_ in exchange.values()}
    upstream = {k:next(iter(r["cost"])) for k,r in links.items()}
    roots = set(upstream.values())
    if (len(exchange)!=6 or donors!=set(links) or len(roots)!=6 or
            len(roots|donors|set(exchange))!=18 or
            any(len(r["cost"])!=1 or r["count"]!=10 or r["cost"][upstream[k]]!=10
                for k,r in links.items())):
        raise ValueError("须复核六条独立上游十换十配方")
    stock_to_buy = donors if sect=="仙宗" else roots
    offers = {r["name"]:r for r in market if r["name"] in stock_to_buy and set(r["cost"])=={"宗门贡献"}}
    if set(offers)!=stock_to_buy or any(r["count"]!=10 for r in offers.values()):
        raise ValueError("须复核贡献购药价格和批量")
    if set(purchase_caps)-set(offers):
        raise ValueError("purchase_lots 仅填本宗可用贡献直接买的上游药材")
    caps = {k:min(r["limit"],amount(purchase_caps.get(k,r["limit"]),integer=True))
            for k,r in offers.items()}
    link_caps = {k:min(r["limit"],remaining.get(k,r["limit"])) for k,r in links.items()}
    income = Counter(supply)
    items = sorted(set(need)|set(daily)|donors|roots)

    def lots(deficit, size=10):
        return math.ceil(max(0,deficit-1e-8)/size)

    def requirements(day, final, prior):
        gaps = {k:day*(daily[k]-income[k])-stock[k]+(need[k] if final else 0) for k in items}
        short, trades = {}, {}
        # No shared inputs. Downstream trades and gross donor demand are
        # monotone cumulative quantities even with indivisible batches.
        bridge_need, paid = (v.copy() for v in prior)
        for k in items:
            if k in donors or k in roots or gaps[k]<=1e-8:
                continue
            if k in exchange:
                donor,price,batch = exchange[k]
                n = min(limits[k],lots(gaps[k],batch))
                if n:
                    trades[k] = n
                    gaps[donor] += price*n
                    gaps[k] -= batch*n
            if gaps[k]>1e-8:
                short[k] = gaps[k]
        for donor,root in upstream.items():
            n = bridge_need[donor] = max(bridge_need[donor],lots(gaps[donor]))
            if sect=="仙宗":
                # Buy the intermediate directly. Free transformations must
                # respect stock reserved for the root herb at every prefix.
                available=max(0,math.floor((-gaps[root]+1e-8)/10))
                required=max(paid[donor],n-min(available,link_caps[donor]))
                if gaps[root]>1e-8:
                    short[root]=gaps[root]
                if required>caps[donor]:
                    short[donor]=(required-caps[donor])*10
                paid[donor]=min(caps[donor],required)
                used=min(n-paid[donor],available,link_caps[donor])
            else:
                # Only the upstream item can be bought in this sect.
                used=min(n,link_caps[donor])
                if used<n:
                    short[donor]=(n-used)*10
                required=max(paid[root],lots(gaps[root]+used*10))
                if required>caps[root]:
                    short[root]=(required-caps[root])*10
                paid[root]=min(caps[root],required)
            if used:
                trades[donor]=used
        if not final:
            return (bridge_need,paid), short
        purchases={k:v for k,v in paid.items() if v}
        cost=sum(n*offers[k]["cost"]["宗门贡献"] for k,n in purchases.items())
        return dict(days=day, exchange_lots=trades, purchase_lots=purchases,
                    upstream_exchange_ids={k:links[k]["id"] for k in trades if k in links},
                    purchase_ids={k:offers[k]["id"] for k in purchases},
                    remaining_shortfall=short, minimum_contribution=None if short else cost,
                    within_budget=not short and cost<=budget)

    first = target = None
    prior, blocked = (Counter(),Counter()), None
    for day in range(max_days+1):
        if day:
            prior, short = requirements(day,False,prior)
            if short:
                blocked = dict(day=day, daily_shortfall=short)
                break
        quote = requirements(day,True,prior)
        if first is None and quote["within_budget"]:
            first=quote
        if day==deadline:
            target=quote
        if first and (deadline is None or target):
            break
    timing = None
    if rounds_per_day and not any(daily.values()) and first:
        # Here all inflow is linear in rounds. No calendar income, fixed
        # obligations, map split or speculative shop resets are interpolated.
        empty=(Counter(),Counter())
        def at(n):
            quote = requirements(n/rounds_per_day,True,empty)
            quote.update(rounds=n,days=(n+rounds_per_day-1)//rounds_per_day,
                         round_in_day=1+(n-1)%rounds_per_day if n else 0)
            return quote

        def first_affordable(cash):
            lo, hi = -1,max_days*rounds_per_day
            def meets(n):
                price=at(n)["minimum_contribution"]
                return price is not None and price<=cash
            if not meets(hi):
                return None
            while hi-lo>1:
                mid=(lo+hi)//2
                if meets(mid):
                    hi=mid
                else:
                    lo=mid
            return at(hi)

        base=first_affordable(0)
        timing=dict(earliest=first_affordable(budget),zero_contribution=base,
                    full_day_earlier=at(base["rounds"]-rounds_per_day)
                    if base and base["rounds"]>=rounds_per_day else None,
                    rounds_per_day=rounds_per_day)
    return dict(earliest=first, deadline=target, blocked=blocked, purchase_caps=caps,by_round=timing,
                intermediate_caps=link_caps, horizon_days=max_days)


def score(gains, weights, goals):
    return sum(w*min(gains[k], goals.get(k,math.inf)) for k,w in weights.items())


def _covers_daily(bank, yields, daily, exchange, quotas, days):
    """Can the balance after an optional purchase still fund every fixed day?"""
    if not days or not daily:
        return True
    # With constant daily flows the lowest direct balance is at one endpoint.
    short = [k for k,v in daily.items() if bank[k]+days*(yields.get(k,0)-v)<-1e-8]
    if not short:
        return True
    if any(k not in exchange for k in short):
        return False
    # Reject an overall shortage before simulating up to 365 individual days.
    closing = bank.copy()
    accumulate(closing,yields,days)
    if take(closing,{k:v*days for k,v in daily.items()},exchange,quotas.copy()) is None:
        return False
    # Whole lots can require donors before later income arrives. Only trial
    # balances and quotas are passed in, so no future income is spendable today.
    for _ in range(days):
        accumulate(bank,yields)
        if take(bank,daily,exchange,quotas) is None:
            return False
    return True


def simulate(projects, stock, yields, daily, daily_queue, exchange, limits, config, days, policy,
             *, carried=None, carried_gain=None):
    """Single ledger for one independent route. Interval queues carry between days."""
    bank, quotas = stock.copy(), limits.copy()
    positions = [0]*len(projects)
    weights, goals = config["weights"], config.get("targets",{})
    busy = Counter(config.get("queue_seconds_left",{}))
    for key,n in busy.items():
        amount(n)
    total, planned, trades, spending, income = (Counter() for _ in range(5))
    # The caller removed these finished pills before either map or queue planning.
    if carried:
        total.update(carried_gain)
        planned.update(carried_gain)
        spending.update(carried)
    events, finished = [], Counter()
    recurring = Counter()
    unmet = {}
    reached = 0 if goals and all(total[k]>=v for k,v in goals.items()) else None
    horizon = days*DAY
    locked = {}
    for d in range(days):
        start = d*DAY
        # This is a daily-bucket scenario, not a promise of intraday drop timing.
        accumulate(bank, yields)
        accumulate(income, yields)
        used = take(bank, daily, exchange, quotas)
        if used is None:
            unmet = {"day":d+1,"short_before_exchange":{k:round(v-bank[k],4) for k,v in daily.items() if v>bank[k]}}
            break
        trades.update(used)
        spending.update(daily)
        for q, seconds in daily_queue.items():
            busy[q] = max(start,busy[q])+seconds
            if busy[q] > start+DAY:
                unmet = {"day":d+1, "queue":q,"excess_seconds":busy[q]-start-DAY}
                break
        if unmet:
            break
        while True:
            offers = []
            for i,p in enumerate(projects):
                if positions[i] == len(p["steps"]):
                    continue
                step = p["steps"][positions[i]]
                t,q = min((max(start,busy[q],locked.get(p["name"],0)),q) for q in p["queues"])
                end = t+step["seconds"]
                if t >= start+DAY or end>horizon:
                    continue
                if q in daily_queue and end>start+DAY and d+1<days and end+daily_queue[q]>start+2*DAY:
                    continue
                cost = step.get("cost",{})
                trial, remaining = bank.copy(), quotas.copy()
                if take(trial,cost,exchange,remaining) is None:
                    continue
                if cost and not _covers_daily(trial,yields,daily,exchange,remaining,days-d-1):
                    continue
                next_gains = planned.copy()
                next_gains.update(step["gain"])
                accumulate(next_gains,step.get("per_day",{}),(horizon-end)/DAY)
                improvement = score(next_gains,weights,goals)-score(planned,weights,goals)
                if improvement<=0:
                    continue
                if policy=="time":
                    priority = -improvement/max(1,step["seconds"])
                elif policy=="scarcity":
                    pressure = max((v/max(1,bank[n]) for n,v in cost.items()),default=0)
                    priority = -improvement/max(.0001,pressure)
                else:
                    priority = i
                offers.append((t,priority,end,i,q,next_gains))
            if not offers:
                break
            t,_,end,i,q,planned = min(offers,key=lambda o:o[:5])
            p = projects[i]
            step = p["steps"][positions[i]]
            cost = step.get("cost",{})
            used = take(bank,cost,exchange,quotas)
            if used is None:
                raise RuntimeError("Budget changed before payment")
            spending.update(cost)
            trades.update(used)
            busy[q] = end
            # Pills are independent. Higher ranks of a skill require the previous rank.
            if not p.get("parallel"):
                locked[p["name"]] = end
            positions[i] += 1
            events.append({"name":p["name"],"queue":q,"start":t,"end":end,"cost":cost,"gain":step["gain"],
                           "per_day":step.get("per_day",{}),"level":step.get("level")})
            if "surplus" in step:
                events[-1]["surplus_at_end"] = step["surplus"]
    # Results accrue only when completed. Recurring gains do not finance other projects.
    prev = 0
    def crossing(start,end):
        if not goals:
            return None
        wait = 0
        for stat,goal in goals.items():
            if total[stat]<goal:
                if recurring[stat]<=0:
                    return None
                wait = max(wait, (goal-total[stat])*DAY/recurring[stat])
        return start+wait if start+wait<=end else None
    for event in sorted(events,key=lambda r:r["end"]):
        t = event["end"]
        if reached is None:
            reached = crossing(prev,t)
        accumulate(total,recurring,(t-prev)/DAY)
        total.update(event["gain"])
        bank.update(event.get("surplus_at_end",{}))
        recurring.update(event["per_day"])
        prev=t
        finished[event["name"]] += 1
        if reached is None and goals and all(total[k]>=v for k,v in goals.items()):
            reached = t
    if reached is None:
        reached = crossing(prev,horizon)
    accumulate(total,recurring,(horizon-prev)/DAY)
    return {"policy":policy,"completed_batches":dict(finished),
            "feasible":not unmet,"daily_shortfall":unmet or None,
            "gains":dict(total),"score":score(total,weights,goals) if not unmet else None,
            "remaining_targets":{k:max(0,v-total[k]) for k,v in goals.items()},
            "target_met_by_seconds":reached if not unmet else None,
            "daily_average":{k:v/days for k,v in total.items()}, "exchange_lots":dict(trades),
            "gross_expenses":dict(spending),"net_inputs":dict(income),"remaining_inventory":dict(bank),
            "timeline":events}


def exploration_budget(cost, rounds, interval_ms=None, override=None):
    """Bound a single exploration queue to 24 h only with a measured step time."""
    amount(rounds,integer=True)
    fee = amount(override) if override is not None else cost.get("stones_per_round")
    requested = rounds
    ms_per_round = cap = None
    if interval_ms is not None and cost:
        ms_per_round = amount(interval_ms,positive=True)*cost["steps_per_round"]
        cap = math.floor(DAY*1000/ms_per_round)
        rounds = min(cap, requested)
    return {"stone_fee_each":fee,"stone_expense_per_day":fee*rounds if fee is not None else None,
            "stone_fee_source":"input" if override is not None else cost.get("source"),
            "requested_daily_rounds":requested, "effective_daily_rounds":rounds,
            "max_rounds_24h":cap, "ms_per_round":ms_per_round,
            "exploration_seconds_daily":ms_per_round*rounds/1000 if ms_per_round is not None else None}


def wine_options(cat, stock, *, level_id, wines, count=1, energy=None, ticks_per_drink=None):
    """Project each alternative alone. Rank only options with enough known stock."""
    amount(level_id,integer=True,positive=True)
    amount(count,integer=True,positive=True)
    if energy is not None:
        amount(energy,integer=True)
    if ticks_per_drink is not None:
        amount(ticks_per_drink,integer=True,positive=True)
    table=cat.named("wine_costs")
    if (not isinstance(wines,list) or not wines or any(not isinstance(n,str) or n not in table for n in wines)
            or len(set(wines))!=len(wines)):
        raise ValueError("请填写非重复的配方名，不含轮回酒等直接兑换的成品")
    plans=[]
    for name in wines:
        row=table[name]
        cost=Counter({k:n*count for k,n in row["ingredients"].items()})
        for key, power in (("normal",0),("premium",row["premium_energy"]*count)):
            effects=row[key]
            energy_shortfall=None if power and energy is None else max(0, power-(energy or 0))
            plans.append(dict(name=effects["name"],item_id=effects["item_id"],count=count,
                         cost=dict(cost),missing=dict(cost-stock),realm=row["drink_realm"],
                         energy=power,energy_shortfall=energy_shortfall,
                         level_ok=row["drink_level_id"]<=level_id,
                         feasible_by_input=row["drink_level_id"]<=level_id and not cost-stock and energy_shortfall==0,
                         speed=effects["speed"],years=effects["duration_game_years"]*count,
                         extra_xp=effects["speed"]*count*ticks_per_drink if ticks_per_drink else None,
                         after={s:effects[s]*count for s in ("attack","dodge","crit")}))
    available=[r for r in plans if r["feasible_by_input"]]
    best=max((r["speed"] for r in available),default=None)
    return dict(options=plans,fastest_by_stock=[r["name"] for r in available if r["speed"]==best],
                scope="已学酒方且每次成功，连续饮用并完整结算，未计产酒时间、日限、机缘上限或额外倍率。"
                      "每案独用保留后的库存，按修速比较。after 为结束后机缘属性。"
                      "仙品须有醉仙葫，energy 是葫内灵力，不从任何灵液推算。未填灵力时不推荐仙品。"
                      "额外修为仅在提供每份实际结算次数后计算。",source="wine_costs / Android APK 1.1.6")


def seed_action(cat, stock, *, chain_purchase_lots=None, chain_exchange_lots=None, **args):
    """Compare planting with an immediate purchase using the same stock and holdbacks."""
    result=seed_plan(cat,stock=dict(stock),**args)
    name,sect=result["target"],result["sect"]
    trades,limits=herb_exchanges(cat,sect)
    if name not in trades:
        if chain_purchase_lots is not None or chain_exchange_lots is not None:
            raise ValueError("只有六种基础药材可以比较两级兑换")
        return result
    donor=trades[name][0]
    limits[name]=result["exchange_offer"]["remaining"]
    caps=amounts(chain_purchase_lots or {})
    allowed=amounts(chain_exchange_lots or {})
    for k,n in allowed.items():
        amount(n,integer=True)
        if k!=donor:
            raise ValueError("chain_exchange_lots 只填中间药材的兑换批次，末级请填 limits")
    offer=result["herbs"][donor]["finished_offer"]
    if offer:
        caps[donor]=min(amount(caps.get(donor,offer["remaining"]),integer=True),offer["remaining"])
    goal=Counter({name:result["quantity"]})
    if stock[name]<goal[name]:
        goal[donor]=args.get("upstream_need",0)
    price=market_window(cat,sect,result["budget"],caps,goal,stock,Counter(),{},trades,limits,0,allowed,
                        max_days=0)
    result["immediate_chain"]=price["deadline"]
    result["scope"]+=" immediate_chain 另算不种植、允许两级兑换的当期达标最低贡献，保留上游自用量。"
    return result


def _pill_frontiers(groups, fixed, stock, exchange, limits):
    """Each group competes alone for the same inventory after commitments."""
    bank, quotas = stock.copy(), limits.copy()
    paid = take(bank, fixed, exchange, quotas)
    if paid is None:
        return None
    results = []
    for (stat, names), rows in groups.items():
        low, high = 0, sum(r["unit"]*r["craft"] for r in rows)
        while low < high:
            mid = (low+high+1)//2
            if take(bank.copy(),dict.fromkeys(names,mid),exchange,quotas.copy()) is not None:
                low = mid
            else:
                high = mid-1
        best = best_pill_batches(rows,low)
        extra = take(bank.copy(),dict.fromkeys(names,best["spend_each"]),exchange,quotas.copy())
        if extra is None:
            raise ValueError("最优配方无法按原库存和整批额度复算")
        results.append(dict(stat=stat, ingredients=list(names), exchange_lots=dict(paid+extra), **best))
    return results


def supply_plan(cat, stock, *, route=None, pills=None, talismans=None, daily_crafts=None,
                daily_reserve=None, reserve_days=0, sect_exchange=None, remaining_lots=None,
                exploration=None):
    """One fixed basket, with optional map projections. No repeat charging of reserves."""
    if not isinstance(stock,dict):
        raise ValueError("库存须为对象")
    stock = amounts(stock)
    for n in stock.values():
        amount(n,integer=True)
    for data in (route,pills,talismans,daily_crafts,daily_reserve,remaining_lots,exploration):
        if data is not None and not isinstance(data,dict):
            raise ValueError("备料分项须为对象")
    pills, talismans, daily_crafts = pills or {}, talismans or {}, daily_crafts or {}
    if amount(reserve_days,integer=True)>365 or (reserve_days and not (daily_crafts or daily_reserve)):
        raise ValueError("固定预留须同时指定日常消耗和1至365天的 reserve_days")
    if not any((pills,talismans,reserve_days,route)):
        raise ValueError("缺少备料目标")
    if sect_exchange not in (None,"仙宗","神宗"):
        raise ValueError("药材兑换须指定仙宗或神宗，未启用请省略")
    exchange, limits = herb_exchanges(cat,sect_exchange)
    for k,n in amounts(remaining_lots or {}).items():
        if k not in limits:
            raise ValueError("未找到已启用的药材兑换 "+k)
        limits[k] = min(limits[k],amount(n,integer=True))
    path = route_budget(cat,stock,**route) if route is not None else None
    crossing = Counter(path["total_materials"] if path else {})
    goals = set(pills)|set(talismans)
    if path:
        goals.update(r["name"] for r in path["exchanges"])
    if any(not isinstance(spec,dict) or set(spec)!={"attempts"} for spec in daily_crafts.values()):
        raise ValueError("日常只按实填的每日制作次数 attempts 计算材料")
    daily = prepare(dict(daily_crafts=daily_crafts,daily_reserve=daily_reserve or {}),cat)[1]
    if any(type(v) is not int for v in daily.values()):
        raise ValueError("日耗须为整数")
    daily = +daily
    if daily and not reserve_days:
        raise ValueError("固定预留须同时指定日常消耗和1至365天的 reserve_days")
    if any(daily_crafts[k]["attempts"] for k in goals.intersection(daily_crafts)):
        raise ValueError("同一成品不能同时报为日常和备料目标")
    if goals.intersection(daily):
        raise ValueError("目标成品不能同时作为日常保留材料重复抵扣")
    buffer = Counter({k:v*reserve_days for k,v in daily.items()})
    buffs, recipes = cat.named("talisman_stat_buffs"), cat.named("craft_recipes")
    symbols, symbol_cost = {}, Counter()
    for name, count in talismans.items():
        count = amount(count,integer=True)
        buff, recipe = buffs.get(name), recipes.get(name)
        if (not buff or not recipe or recipe["kind"]!="talisman" or not recipe["item_confirmed"]
                or any(buff[k]!=recipe[k] for k in ("item_id","formula_id","ink"))):
            raise ValueError("缺可核对的符方及对应成品 "+name)
        craft = max(0,count-stock[name])
        cost = {k:n*craft for k,n in recipe["ingredients"].items()}
        cost["灵墨"] = buff["ink"]*craft
        symbols[name] = dict(target=count, carried=count-craft, craft=craft, cost=cost,
                             item_id=buff["item_id"],formula_id=buff["formula_id"],
                             stat=buff["stat"],points_per_use=buff["points"])
        symbol_cost.update(cost)
    ordinary = cat.named("pill_decisions")
    gains, carried, pill_cost, groups, plans = Counter(), Counter(), Counter(), {}, {}
    for name,spec in pills.items():
        if (name not in ordinary or not isinstance(spec,dict) or "used" not in spec
                or set(spec)-{"used","target"}):
            raise ValueError("须指定一至九品普通攻防丹、已服 used 及可选目标 target")
        row = ordinary[name]
        used = amount(spec["used"],integer=True)
        target = amount(spec.get("target",row["safe_use_count"]),integer=True)
        if not used <= target <= row["safe_use_count"]:
            raise ValueError("服用目标超限 "+name)
        remaining, stat = target-used,row["stat"]
        ready = min(remaining,stock[name])
        craft = remaining-ready
        gains[stat] += remaining*row["points"]
        carried[stat] += ready*row["points"]
        materials = row["ingredients"]
        if len(materials)!=3 or len(set(materials.values()))!=1 or min(materials.values())<=0:
            raise ValueError("配方不再符合三种等量材料，须复核优化模型")
        cost = {k:v*craft for k,v in materials.items()}
        pill_cost.update(cost)
        line = dict(name=name, stat=stat, points=row["points"], used=used, target=target, carried=ready,
                    craft=craft, formula_id=row["formula_id"], unit=min(materials.values()), cost=cost)
        plans[name] = line
        if craft:
            groups.setdefault((stat,tuple(sorted(materials))),[]).append(line)
    fixed = crossing+buffer+symbol_cost
    need = fixed+pill_cost
    gap = need-stock
    windows = resource_window(need,stock,Counter(),Counter(),exchange,limits,max_days=0)
    alternatives = _pill_frontiers(groups,fixed,stock,exchange,limits)
    over = [x["name"] for x in path["exchanges"] if x["exceeds_raw_limit"]] if path else []
    out = dict(route=path, pills=plans, symbols=symbols, target_gain=dict(gains), carried_gain=dict(carried),
               reserve_days=reserve_days, daily=dict(daily), fixed_daily_stock=dict(buffer),
               symbol_cost=dict(symbol_cost), pill_cost=dict(pill_cost), committed=dict(fixed),
               materials=dict(need), gap_before_exchange=dict(gap),
               stock_covers_materials=windows["days"]==0, exchange_lots=windows.get("exchange_lots"),
               over_raw_exchange_limits=over, exchange_access_verified=False,
               best_by_group=alternatives)
    if symbol_cost and groups:
        out["without_new_symbols"] = _pill_frontiers(groups,crossing+buffer,stock,exchange,limits)
    if exploration is not None:
        if exploration.keys()-{"daily_income","daily_rounds","maps","step_interval_ms","cost_per_round",
                                "mix_step","additional_batches","only_input_batches","same_batch"}:
            raise ValueError("出窍估算请只填地图、轮数、步时、轮费、日入及样本")
        if out["stock_covers_materials"]:
            out.update(maps={},pending={},materials_ready_days=0)
    if exploration is not None and not out["stock_covers_materials"]:
        pending = {}
        detail,_,_ = map_resources(cat,exploration,need,stock,Counter(),amounts(exploration.get("daily_income",{})),
                                   exchange,limits,pending)
        out["materials_ready_days"] = min((r["pill_resource_only"]["days"] for r in detail.values()
            if r["pill_resource_only"]["days"] is not None),default=None)
        out["maps"] = {area:{k:v for k,v in r.items() if k in ("rounds","pill_resource_only","sample_rounds",
            "unobserved_targets","zero_in_observed_batches","incomplete","stone_net_per_day")} for area,r in detail.items()}
        out["pending"] = pending
    out["scope"] = [
        "一至九品普通攻防丹。库存先扣保留量，已有成品先抵目标。假定每次制作成功一件。未填库存按零，未验丹师、图纸、耗时和兑换资格。",
        "一次性备齐指定天数日常、指定渡劫兑换、制符和全部目标丹。日常按尝试数预留，不随出窍等待天数追加。不押注刷新，超限兑换另核。",
        "best_by_group 先保日常、渡劫和符，再按各组独占余料求最高新增属性。组间不可相加，不含已有成品，空值表示固定开销都不足。without_new_symbols 不再制符。",
        "符数值为每次临时加成，不作常驻或叠加。出窍仅按已报地图的样本均值估到货天数，缺项不补，交易与日入仅供情景。"]
    return out


def plan_actions(config, cat=None):
    """Independent JSON-only projections. Never spend conditional rewards in another module."""
    cat=cat or Catalog()
    names={"gear","trials","ascend","soul","mentors","pet","ring","tea","queue","wine","seed","furnace","sword_fitness",
           "pre_jinxian","encounter","gear_gate","supply","treasure","inner_route","merit_switch","skill_budget",
           "challenge","aptitude","rune_compare","reforge","skill_running","joint_budget"}
    if not isinstance(config,dict) or not names.intersection(config) or set(config)-names-{"inventory","keep"}:
        raise ValueError("请指定行动，库存与保留量分别填写 inventory、keep")
    def sections(*keys):
        return {k:cat.get(k) for k in keys}
    stock=amounts(config.get("inventory",{}))
    keep=amounts(config.get("keep",{}))
    if any(type(n) is not int for n in (*stock.values(),*keep.values())) or keep-stock:
        raise ValueError("库存及保留量须为整数，且保留量不能超过库存")
    for k,n in keep.items():
        stock[k]-=n
    actions={
        "joint_budget":lambda args:budget_plan(stock,keep,**args),
        "pre_jinxian":lambda args:route_budget(cat,stock,**args),
        "encounter":lambda args:encounter_budget(cat,**args),
        "challenge":lambda args:challenge_compare(cat,**args),
        "aptitude":lambda args:aptitude_plan(cat.get("pet_aptitude"),
                    potential_rows=cat.get("pet_potential") if "potential" in args else None,**args),
        "reforge":lambda args:reforge_plan(cat,inventory=dict(stock) if "inventory" in config else None,**args),
        "rune_compare":lambda args:compare_runes(cat,**args),
        "gear_gate":lambda args:gate_plan(cat.get("gear_gates"),inventory=dict(stock) if "inventory" in config else None,**args),
        "supply":lambda args:supply_plan(cat,stock,**args),
        "treasure":lambda args:treasure_budget(cat,stock,**args),
        "inner_route":lambda args:inner_route(cat,**args),
        "merit_switch":lambda args:merit_switch(cat,**args),
        "skill_budget":lambda args:allocate_skills(cat,**args),
        "skill_running":lambda args:skill_running(**args),
        "furnace":lambda args:compare_furnaces(cat,stock,**args),
        "sword_fitness":lambda args:sword_fitness_budget(cat.get("sword_fitness"),**args),
        "seed":lambda args:seed_action(cat,stock,**args),
        "wine":lambda args:wine_options(cat,stock,**args),
        "queue":lambda args:compare_queue(cat,**args),
        "gear":lambda args:optimize_gear(cat,inventory=dict(stock),**args),
        "trials":lambda args:trial_plan(cat.get("xuantian_trial_route"),**args),
        "ascend":lambda args:ascend_budget(cat.get("ascend_breakthroughs"),**args),
        "soul":lambda args:soul_budget(sections("vocation_soul","vocation_soul_total"),**args),
        "mentors":lambda args:rank_mentors(cat.get("tour_mentors"),**args),
        "pet":lambda args:growth_budget(sections("pet_levels","pet_potential","pet_feed"),**args),
        "ring":lambda args:ring_budget(sections("tianxuan_vault","gear_equipment","gear_refinement"),
                                       inventory=dict(stock),**args),
        "tea":lambda args:tea_budget(sections("vocation_tea", "vocation_tea_books"),**args)}
    out={"available":dict(stock),"scope":"独立情景，不合并收益。购种、精炼、灵酒和戒指各自按扣除保留量后的整份库存比较，其他模块用各自输入。试炼按逐层通过和各领一次算。"}
    for key in config:
        if key not in actions:
            continue
        if key=="joint_budget":
            out["scope"]="joint_budget 内按优先级和时间共用同一份余额。外层其他行动仅供单独比较。"
        args=config[key]
        if not isinstance(args,dict):
            raise ValueError("行动参数必须为对象 "+key)
        if key=="seed" and ("stock" in args or "keep" in args):
            raise ValueError("购种请使用最外层 inventory 和 keep，避免重复扣款")
        if key=="reforge" and ("inventory" in args or "keep" in args):
            raise ValueError("重铸只用最外层 inventory 和 keep")
        if key=="aptitude" and {"rows","potential_rows"}.intersection(args):
            raise ValueError("资质与潜力表由资料库提供，请只填写实际参数")
        out[key]=actions[key](args)
    return out


def map_resources(cat, config, need, stock, daily, other, exchange, limits, pending):
    """Project one common material basket. Separate daily upkeep from fixed reserves."""
    rounds = amount(config.get("daily_rounds",0),integer=True)
    evidence = cat.get("exploration_samples")
    samples = ([] if config.get("only_input_batches") else
               [dict(r, _origin="public") for r in batches(evidence)])
    samples.extend(dict(r, _origin="input") for r in config.get("additional_batches",[]))
    samples = normalized_samples(samples,evidence=evidence)
    if "same_batch" in config:
        requested = config["same_batch"]
        if not isinstance(requested,list) or any(not isinstance(k,str) or not k.strip() for k in requested):
            raise ValueError("same_batch 必须是需要同批观测的材料名称列表")
        together = {ALIASES.get(k.strip(),k.strip()) for k in requested}
        if len(together)<2 or len(together)!=len(requested):
            raise ValueError("same_batch 至少指定两种不重复的材料")
        samples = [r for r in samples if together.issubset(r["totals"])]
    origins = {}
    for row in samples:
        origins.setdefault(row["map"], set()).add(row["_origin"])
    costs = cat.named("exploration_costs") if "exploration_costs" in cat.keys else {}
    fees = amounts(config.get("cost_per_round",{}))
    bases = stone_bases(samples,fees)
    measured = summarize(samples,rounds,evidence=evidence,fees=fees)
    maps = config.get("maps") or ([config["map"]] if config.get("map") else ["库存"])
    if not isinstance(maps,list) or any(not isinstance(m,str) or not m for m in maps):
        raise ValueError("maps must be a list of accessible maps")
    maps = [ALIASES.get(m,m) for m in maps]
    detail, mix_sources = {}, {}
    budgets = {}
    for area in dict.fromkeys(maps):
        budget = exploration_budget(costs.get(area,{}),rounds if area!="库存" else 0,
                                    config.get("step_interval_ms"),fees.get(area))
        budgets[area] = budget
        active = budget["effective_daily_rounds"]
        if active < budget["requested_daily_rounds"]:
            pending[area] = f"计划每天{rounds}轮，单队列24小时上限{active}轮，已按上限计算"
            if not active:
                continue
        if area not in measured and area != "库存":
            pending[area] = ("缺少指定材料同批观测" if "same_batch" in config else "无已录入的同口径实测样本")
            continue
        observed = measured.get(area,{}).get("materials",{})
        basis = bases.get(area)
        if basis == "mixed":
            # A gross/net average has no interpretable unit, even as an observation.
            observed.pop("灵石", None)
        if active != rounds:
            for rate in observed.values():
                rate["per_day"] = active*rate["per_round"]
        yields = other.copy()
        accumulate(yields,amounts({k:v["per_day"] for k,v in observed.items() if k!="灵石"}))
        daily_stones = observed.get("灵石",{}).get("per_day")
        gross = daily_stones if basis=="gross" else None
        net = daily_stones if basis=="net" else None
        if gross is not None and budget["stone_expense_per_day"] is not None:
            net = gross-budget["stone_expense_per_day"]
        if net is not None:
            yields["灵石"] += net
        elif basis is None and area in fees:
            yields["灵石"] -= budget["stone_expense_per_day"]
        projection = {"supply":dict(yields), "rounds":{area:active},
            "sample_origins":sorted(origins.get(area, ())),
            "observation":observed, "unobserved_targets":sorted(set(need)-set(observed)),
            "zero_in_observed_batches":sorted(k for k in need if k in observed and not observed[k]["per_round"]),
            "sample_rounds":{k:r["rounds"] for k,r in observed.items()},
            **budget, "stone_basis":basis,"stone_gross_per_day":gross, "stone_net_per_day":net}
        # A costlier map can still fit the daily budget as part of a split.
        if active:
            mix_sources[area] = projection
        if yields["灵石"]<0:
            pending[area]="单刷净消耗灵石超出日预算"
            continue
        projection["pill_resource_only"] = resource_window(need,stock,yields,daily,exchange,limits)
        detail[area] = projection
    # Optional fixed daily split. Compare all requested pairs on the same round
    # budget. Run the queue projection only for the earliest material mix per pair.
    step = config.get("mix_step")
    if step is not None:
        amount(step,positive=True,integer=True)
        if not 0 < step < rounds or not need:
            raise ValueError("mix_step requires a pill gap and must be less than daily_rounds")
        for a,b in combinations(mix_sources,2):
            ra,rb = mix_sources[a],mix_sources[b]
            time_a,time_b = ra["ms_per_round"],rb["ms_per_round"]
            max_a,max_b = ra["rounds"][a],rb["rounds"][b]
            # Only the exploration component scales with the split. Other income
            # is earned once, even when each solo route has a different time cap.
            from_a,from_b = Counter(ra["supply"]),Counter(rb["supply"])
            from_a.subtract(other)
            from_b.subtract(other)
            candidates = []
            for n in range(step,min(rounds,max_a+1),step):
                m = min(rounds-n,max_b)
                seconds = None
                if time_a is not None and time_b is not None:
                    m = min(m, math.floor((DAY*1000-n*time_a)/time_b))
                    if m <= 0:
                        continue
                    seconds = (n*time_a+m*time_b)/1000
                mix = other.copy()
                accumulate(mix,from_a,n/max_a)
                accumulate(mix,from_b,m/max_b)
                if mix["灵石"] < -1e-8:
                    continue
                if mix["灵石"] < 0:
                    mix["灵石"] = 0
                window = resource_window(need,stock,mix,daily,exchange,limits)
                if window["days"] is not None:
                    candidates.append((window["days"],n,m,window,mix,seconds))
            if candidates:
                _,n,m,window,mix,seconds = min(candidates,key=lambda t:t[:2])
                detail[f"{a}×{n}+{b}×{m}"] = {"supply":dict(mix),"pill_resource_only":window,
                    "rounds":{a:n,b:m},"feasible_splits":len(candidates),
                    "exploration_seconds_daily":seconds,"effective_daily_rounds":n+m,
                    "incomplete":sorted(set(ra["sample_rounds"])^set(rb["sample_rounds"]))}
    return detail, budgets, measured


def evaluate(config, cat=None):
    cat = cat or Catalog()
    days = config.get("horizons", DEFAULT_DAYS)
    if not days or any(type(d) is not int or not 1<=d<=365 for d in days):
        raise ValueError("Choose horizons of 1–365 whole days")
    stock,hold = _available(config)
    projects,daily,queue,need,pills,skills,pending = prepare(config,cat,available=stock)
    daily = +daily
    weights = config.get("weights",config.get("stat_weights",{}))
    if not weights and config.get("goal"):
        weights = {config["goal"]:1}
    if not weights or not any(amount(v) for v in weights.values()):
        raise ValueError("Set one goal or explicit nonnegative comparable weights")
    for v in weights.values():
        amount(v)
    for v in config.get("targets",{}).values():
        amount(v)
    config = dict(config, weights=weights)
    other = amounts(config.get("daily_income",{}))
    conversion = _daily_liquid(config,cat,daily,other)
    carried = {k:v["carried"] for k,v in pills.items() if v["carried"]}
    carried_gain = Counter()
    for k,n in carried.items():
        stock[k] -= n
        carried_gain.update(pills[k]["carried_gain"])
    stocked = bool(carried) and not need
    if stocked:
        config = {k:v for k,v in config.items() if k!="mix_step"}
        if isinstance(config.get("maps"),list) or not config.get("maps"):
            areas=config.get("maps") or ([config["map"]] if config.get("map") else [])
            config["maps"] = [*areas,"库存"]
    exchange,limits = herb_exchanges(cat, config.get("sect_exchange"))
    remaining = amounts(config.get("remaining_lots",{}))
    for item,n in remaining.items():
        limits[item] = min(limits[item],amount(n,integer=True))
    detail,budgets,measured = map_resources(cat,config,need,stock,daily,other,exchange,limits,pending)
    if not detail and (carried or need and take(stock.copy(),need,exchange,limits.copy()) is not None):
        fallback = dict(config,maps=["库存"])
        fallback.pop("mix_step",None)
        detail,_,_ = map_resources(cat,fallback,need,stock,daily,other,exchange,limits,pending)
    route_rows = {d:[] for d in days}
    for area,projection in detail.items():
        yields=Counter(projection["supply"])
        for d in days:
            scenarios = [simulate(projects,stock,yields,daily,queue,exchange,limits,config,d,p,
                                  carried=carried,carried_gain=carried_gain)
                         for p in ("time","scarcity","order")]
            best = max(scenarios,key=lambda r:(r["feasible"],r["score"] or 0,
                       -(r["target_met_by_seconds"] if r["target_met_by_seconds"] is not None else math.inf)))
            route_rows[d].append(dict(best,map=area))
    selected = {}
    for d, rows in route_rows.items():
        viable = [r for r in rows if r["feasible"]]
        best = max(viable,key=lambda r:(r["score"], -(r["target_met_by_seconds"]
                   if r["target_met_by_seconds"] is not None else math.inf)),default=None)
        summary = [{k:r[k] for k in ("map","policy","score","daily_shortfall","gains")} for r in rows]
        tied = [r["map"] for r in viable if best and r["score"]==best["score"]]
        if best:
            actions = best.pop("timeline")
            best["today"] = [r for r in actions if r["start"]<DAY][:8]
            if config.get("include_timeline"):
                best["timeline"]=actions
        selected[d] = {"selected":best if best and best["score"]>0 else None, "map_scores":summary,
                       "tied_on_score":tied if best and best["score"]>0 else []}
    windows = {area:row["pill_resource_only"]["days"] for area,row in detail.items()
               if need and row["pill_resource_only"]["days"] is not None}
    if stocked:
        windows = {"库存":0}
    earliest = min(windows.values(),default=None)
    out = {"weights":weights, "pill_totals":pills,"all_pill_materials":dict(need),
           "earliest_pill_resources":{"days":earliest,"routes":[a for a,d in windows.items() if d==earliest]},
           "reserved_daily":dict(daily),"queue_seconds_daily":dict(queue),"held_aside":dict(hold),
           "skill_steps":skills, "map_projections":detail,"exploration_budgets":budgets,"horizons":selected,"pending":pending,
           "assumptions":["只比较输入的可用地图。按各材料观察均值在每天开始入账，没观察到的材料不增加，不能据此断言不掉。",
           "已提供实际步时且地图步数已知时，按单队列24小时可完成整轮数限制出窍，混刷共用时长。未提供步时或步数未知时，轮数可行性待确认。",
           "三种排程启发式按目标权重比较。mix_step 可对两张地图按固定日轮数分配，只保留各对中最早凑齐药材的一组分配。无全局最优或完成时间保证。",
           "日常先扣，仙宗或神宗仅用所选宗门已核实六种整批兑换，整个计划共用一次初始限额。毛收入扣实填费用或旧包步费，净收入不重复扣。缺灵石观测或口径不清时另核预算，不计推测净收益。",
           "丹药默认每炉一颗、100%成功，可输入实测值。失败按几何期望耗材与时长，项目逐批扣款，副炉需显式指定。已完工批次多出的成品只结入期末库存，不抵本期其他项目。",
           "功法按逐重累计值相减。默认 decimal 精确截断，float32 是单张图拟合候选，均未计运转。换算系数须反映当前队列实耗。",
           "日增益仅计分，不再作为其他项目收入。内修与秘藏单独对照，不叠加到共用库存方案。"]}
    if carried:
        out["use_from_inventory"]=dict(quantity=carried,gain=dict(carried_gain),at_seconds=0)
        out["assumptions"].append("已服数量不再计入。保留后已有的目标成品按期初服用，不占炼丹时间、不重复制备，超出目标的成品留库。")
    if conversion:
        out["daily_liquid"]=conversion
    if "same_batch" in config:
        out["same_batch"]=config["same_batch"]
        out["assumptions"].append("只纳入同一批内有指定全部材料数量的记录，零计入，缺列剔除。其他材料仍按有读数的批次平均。")
    target_days = config.get("sample_deadline_days")
    if target_days is not None:
        if amount(target_days,positive=True,integer=True)>365 or not (need or stocked):
            raise ValueError("sample_deadline_days 须指定未完成的丹药目标与 1–365 天期限")
    elif earliest is not None and earliest>1:
        target_days = earliest-1
    if target_days and not stocked:
        out["pill_thresholds"] = pill_thresholds(need,stock,daily,other,exchange,limits,
                                                 budgets,measured,target_days,projections=detail)
    if "contribution_budget" in config:
        sect=config.get("sect_exchange")
        if sect not in ("仙宗","神宗") or not (need or stocked):
            raise ValueError("贡献备料需要指定仙宗或神宗及未完成的丹药目标")
        budget=amount(config["contribution_budget"],integer=True)
        caps=amounts(config.get("purchase_lots",{}))
        quotes={area:market_window(cat,sect,budget,caps,need,stock,daily,row["supply"],
                                  exchange,limits,None if stocked else target_days,remaining,
                                  rounds_per_day=row["effective_daily_rounds"]
                                  if area in budgets and not any(other.values()) else None)
                for area,row in detail.items()}
        out["market_pill_resources"]=dict(
            sect=sect,budget=budget,deadline_days=target_days,maps=quotes,
            scope="各图独立按已知供给均值估算。先满足逐日日常，再补全部丹药，未测药材不计。"
                  "仅支持当前贡献和额度下六条两级兑换链，不计跨宗、刷新、种植或未来贡献。"
                  "仙宗可直接买中间药，神宗先买上游药再换中间药。与单跳基准独立比较，预算案不改原排程。"
                  "by_round 只用于单图无外部日入和日耗时，按均值线性推算。提前到上一日末与节省整日轮数分别计算。")
        if "round_baseline" in config:
            out["round_race"] = compare_rounds(
                quotes, config["round_baseline"], projections=detail, areas=budgets,
                input_maps=[a for a,r in detail.items() if "input" in r.get("sample_origins",())],
                public_maps=[a for a,r in detail.items() if "public" in r.get("sample_origins",())])
    elif "round_baseline" in config:
        raise ValueError("round_baseline 须显式填写 contribution_budget，零贡献请填 0")
    elif "purchase_lots" in config:
        raise ValueError("purchase_lots 需要 contribution_budget")
    if config.get("inner_panel"):
        out["inner_alternatives"]=inner_compare(cat.get("inner_training"),config["inner_panel"],days)
    if config.get("inner_plans"):
        out["inner_plans"]=[rank_plan(cat.get("inner_training"), **row) for row in config["inner_plans"]]
    if config.get("manual_plan"):
        out["manual_alternatives"]=manual_plan(cat.get("craft_offers"),cat.get("craft_ranks"),**config["manual_plan"])
        out["assumptions"].append("丹器典籍按传入灵石预算单独比较，未计入其他方案支出。")
    if config.get("treasure_plan"):
        source = cat.get("treasure_decisions")
        out["treasure_alternatives"] = compare_treasures(source["levels"],**config["treasure_plan"],
                                            pill_xp={int(k):v for k,v in source["pill_xp"].items()})
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config",type=Path)
    parser.add_argument("--data",type=Path,default=DATA)
    parser.add_argument("--actions",action="store_true",help="按行动输入比较金仙前路线、心法与功法预算、攻防符与队列、妖宠资质、备料、守关与功德、佩用门槛、炉具、剑座、购种、酿酒、试炼、渡劫、精炼、戒指、养魂、悟道茶、妖宠或传道")
    args=parser.parse_args()
    evaluate_input=plan_actions if args.actions else evaluate
    print(json.dumps(evaluate_input(json.loads(read(args.config)),Catalog(args.data)),ensure_ascii=False,indent=2))
