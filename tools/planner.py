"""Resource-constrained projections. Reads the public JSON shards only."""
import argparse
import json
import math
from collections import Counter
from itertools import combinations
from pathlib import Path

if __package__:
    from .discovery import ALIASES
    from .development import compare_treasures
    from .progression import manual_plan, rank_plan
    from .exploration_yield import batches, summarize
    from .inner_optimizer import compare as inner_compare
else:
    from discovery import ALIASES
    from development import compare_treasures
    from progression import manual_plan, rank_plan
    from exploration_yield import batches, summarize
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
        out[ALIASES.get(k,k)] += amount(v)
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
    if row["base"] is None:
        return [], "缺同名物品基础值"
    if row["root_flag"] and info.get("root_percent") is None:
        return [], "缺对应灵根增幅"
    root = amount(info.get("root_percent",0)) if row["root_flag"] else 0
    scale = info.get("seconds_per_cost")
    effect = row["effect"].removeprefix("增加").removesuffix("提高")
    def value(level):
        return math.floor(row["base"]*level*(100+root)/100)
    result = []
    for level in range(start+1,end+1):
        raw = row["costs_2_to_10"][level-2]
        duration = amount(scale, positive=True)*raw if scale is not None else None
        gain = value(level)-value(level-1)
        result.append({"level":level, "gain":{effect:gain}, "raw_cost":raw,
                       "gain_per_raw_cost":gain/raw if raw else None,
                       "seconds":duration, "gain_per_hour":gain*3600/duration if duration else None})
    return result, None if scale is not None else "缺实际时间换算，按原值比较"


def prepare(config, cat):
    known_pills = cat.named("stat_pills")
    recipes = cat.named("craft_recipes")
    wines = cat.named("wine_costs")
    need, daily, daily_queue = Counter(), amounts(config.get("daily_reserve",{})), Counter()
    data, pending, manual, skill_ranks = [], {}, {}, {}
    for key, entry in config.get("daily_crafts",{}).items():
        row = recipes.get(key) or wines.get(key)
        if not row or not row.get("item_confirmed",True):
            raise ValueError("Unverified daily recipe: "+key)
        count = amount(entry["attempts"],integer=True)
        accumulate(daily,row["ingredients"],count)
        if row.get("ink"):
            daily["灵墨"] += row["ink"]*count
        if entry.get("queue") and count:
            daily_queue[entry["queue"]] += amount(entry["seconds"],positive=True)*count
        elif count and row.get("kind")=="elixirs":
            pending[key] = "固定日常只预留材料，缺丹房或占用时长"
    for key, entry in config.get("pills",{}).items():
        if entry.get("used") is None:
            pending[key] = "缺已服用数量"
            continue
        row = known_pills[key]
        used = amount(entry["used"],integer=True)
        target = amount(entry.get("target",row["safe_use_count"]),integer=True)
        if not used <= target <= row["safe_use_count"]:
            raise ValueError(f"丹毒上限或目标不合法 {key}")
        remaining = target-used
        if not remaining:
            continue
        batch = amount(entry.get("yield_each",1),integer=True,positive=True)
        probability = amount(entry.get("success",1),positive=True)
        if probability > 1:
            raise ValueError("Probability exceeds 1")
        attempts = math.ceil(remaining/batch)/probability
        accumulate(need,row["ingredients"],attempts)
        manual[key] = {"pills":remaining,"expected_attempts":attempts, "gain":{row["stat"]:row["points"]*remaining},
                       "ingredients":{k:v*attempts for k,v in row["ingredients"].items()}}
        if entry.get("seconds_each") is None:
            pending[key] = "缺单次实耗秒数，仅计算材料"
            continue
        seconds = amount(entry["seconds_each"],positive=True)/probability
        steps = [{"cost":{n:q/probability for n,q in row["ingredients"].items()},
                  "gain":{row["stat"]:row["points"]*min(remaining-i,batch)}, "seconds":seconds}
                 for i in range(0,remaining,batch)]
        data.append({"name":key, "queues":entry.get("queues",["主丹房"]), "steps":steps})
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
    if not enabled:
        return {},Counter()
    allowed = {"千年人参","千年虫草","千年何首乌","清灵草","血精草","太玄果"}
    exchange,limits = {}, Counter()
    for row in cat.get("sect_market"):
        if row["sect"]=="仙宗" and row["name"] in allowed and 37 <= row["id"] <= 42:
            ((donor,price),) = row["cost"].items()
            exchange[row["name"]] = (donor,price,row["count"])
            limits[row["name"]] = row["limit"]
    return exchange, limits


def resource_window(need, stock, yields, daily, exchange, limits, max_days=365):
    """At most one fixed exchange quota over the full period; no guessed refresh."""
    relevant = list(sorted(set(need)|set(daily)))
    required = Counter({k:max(0,v-stock[k]) for k,v in need.items()})
    unknown = sorted(k for k in relevant if k not in yields and (required[k] or daily[k]))
    if not need:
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
        bank = running.copy()
        paid = take(bank,need,exchange,quotas.copy())
        if paid is not None:
            return {"days":days,"stock_gap":dict(required),"missing_daily_data":unknown,
                    "exchange_lots":dict(daily_lots+paid),
                    "leftover":{k:round(bank[k],3) for k in relevant}, "previous_gap_before_exchange":failed}
        failed = {k:round(need[k]-bank[k],3) for k in need if need[k]>bank[k]+1e-8}
    return {"days":None,"stock_gap":dict(required),"missing_daily_data":unknown,
            "short_before_exchange_at_limit": failed, "day_limit":max_days}


def score(gains, weights, goals):
    return sum(w*min(gains[k], goals.get(k,math.inf)) for k,w in weights.items())

def simulate(projects, stock, yields, daily, daily_queue, exchange, limits, config, days, policy):
    """Single ledger for one independent route. Interval queues carry between days."""
    bank, quotas = stock.copy(), limits.copy()
    positions = [0]*len(projects)
    weights, goals = config["weights"], config.get("targets",{})
    busy = Counter(config.get("queue_seconds_left",{}))
    for key,n in busy.items():
        amount(n)
    total, planned, trades, spending, income = (Counter() for _ in range(5))
    events, finished = [], Counter()
    recurring = Counter()
    unmet = {}
    reached = 0 if goals and not any(goals.values()) else None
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
                if take(bank.copy(),cost,exchange,quotas.copy()) is None:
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


def normalized_samples(rows):
    """Unify labels before calculating denominators, without filling unreported fields."""
    seen=set()
    result=[]
    for row in rows:
        if not row.get("source") or not row.get("map") or not row.get("totals"):
            raise ValueError("Each sample requires a map, source and observed totals")
        area=ALIASES.get(row["map"],row["map"])
        totals={}
        for k,v in row["totals"].items():
            name=ALIASES.get(k,k)
            if name in totals:
                raise ValueError("Two names for one ingredient in a single sample: "+name)
            totals[name]=v
        batch_id=row.get("batch_id")
        key=(row["source"],area,batch_id)
        if batch_id is None:
            key+=(row["rounds"],tuple(sorted(totals.items())))
        if key in seen:
            raise ValueError("Duplicate observation. Use distinct batch_id values for independent samples.")
        seen.add(key)
        result.append(dict(row,map=area,totals=totals))
    return result


def evaluate(config, cat=None):
    cat = cat or Catalog()
    days = config.get("horizons", DEFAULT_DAYS)
    if not days or any(type(d) is not int or not 1<=d<=365 for d in days):
        raise ValueError("Choose horizons of 1–365 whole days")
    projects,daily,queue,need,pills,skills,pending = prepare(config,cat)
    for p in projects:
        p["parallel"] = p["name"] in pills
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
    stock = amounts(config.get("inventory",{}))
    other = amounts(config.get("daily_income",{}))
    hold = amounts(config.get("keep",{}))
    for item,qty in hold.items():
        if stock[item]<qty:
            raise ValueError("Cannot reserve unavailable stock: "+item)
        stock[item] -= qty
    exchange,limits = herb_exchanges(cat, config.get("sect_exchange")=="仙宗")
    for item,n in config.get("remaining_lots",{}).items():
        limits[item] = min(limits[item],amount(n,integer=True))
    rounds = amount(config.get("daily_rounds",0),integer=True)
    samples = [*batches(cat.get("exploration_samples")),*config.get("additional_batches",[])]
    if config.get("only_input_batches"):
        samples = config.get("additional_batches",[])
    measured = summarize(normalized_samples(samples),rounds)
    fees = {ALIASES.get(k,k): amount(v) for k,v in config.get("cost_per_round",{}).items()}
    maps = config.get("maps") or ([config["map"]] if config.get("map") else ["库存"])
    if not isinstance(maps,list) or any(not isinstance(m,str) or not m for m in maps):
        raise ValueError("maps must be a list of accessible maps")
    maps = [ALIASES.get(m,m) for m in maps]
    route_rows = {d:[] for d in days}
    detail = {}
    for area in dict.fromkeys(maps):
        if area not in measured and area != "库存":
            pending[area] = "无已录入的同口径实测样本"
            continue
        observed = measured.get(area,{}).get("materials",{})
        yields = other.copy()
        accumulate(yields,amounts({k:v["per_day"] for k,v in observed.items()}))
        fee = fees.get(area)
        if fee is not None:
            yields["灵石"] -= amount(fee)*rounds
        elif "灵石" in observed:
            del yields["灵石"]
            if "灵石" in other:
                yields["灵石"] = other["灵石"]
        if yields["灵石"]<0:
            pending[area]="出窍净消耗灵石，请单独提供灵石日预算"
            continue
        detail[area] = {"supply":dict(yields), "rounds":{area:rounds if area!="库存" else 0},
            "observation":observed, "unobserved_targets":sorted(set(need)-set(observed)),
            "zero_in_observed_batches":sorted(k for k in need if k in observed and not observed[k]["per_round"]),
            "sample_rounds":{k:r["rounds"] for k,r in observed.items()},
            "stone_gross_per_day":observed.get("灵石",{}).get("per_day"), "stone_fee_each":fee,
            "pill_resource_only":resource_window(need,stock,yields,daily,exchange,limits)}
    # Optional fixed daily split. Compare all requested pairs on the same round
    # budget. Run the queue projection only for the earliest material mix per pair.
    step = config.get("mix_step")
    if step is not None:
        amount(step,positive=True,integer=True)
        if not 0 < step < rounds or not need:
            raise ValueError("mix_step requires a pill gap and must be less than daily_rounds")
        for a,b in combinations([m for m in detail if m!="库存"],2):
            ra,rb = detail[a],detail[b]
            candidates = []
            for n in range(step,rounds,step):
                mix = Counter()
                accumulate(mix,ra["supply"],n/rounds)
                accumulate(mix,rb["supply"],(rounds-n)/rounds)
                window = resource_window(need,stock,mix,daily,exchange,limits)
                if window["days"] is not None:
                    candidates.append((window["days"],n,window,mix))
            if candidates:
                _,n,window,mix = min(candidates,key=lambda t:t[:2])
                detail[f"{a}×{n}+{b}×{rounds-n}"] = {"supply":dict(mix),"pill_resource_only":window,
                    "rounds":{a:n,b:rounds-n},"feasible_splits":len(candidates),
                    "incomplete":sorted(set(ra["sample_rounds"])^set(rb["sample_rounds"]))}
    for area,projection in detail.items():
        yields=Counter(projection["supply"])
        for d in days:
            scenarios = [simulate(projects,stock,yields,daily,queue,exchange,limits,config,d,p)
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
    earliest = min(windows.values(),default=None)
    out = {"weights":weights, "pill_totals":pills,"all_pill_materials":dict(need),
           "earliest_pill_resources":{"days":earliest,"routes":[a for a,d in windows.items() if d==earliest]},
           "reserved_daily":dict(daily),"queue_seconds_daily":dict(queue),"held_aside":dict(hold),
           "skill_steps":skills, "map_projections":detail,"horizons":selected,"pending":pending,
           "assumptions":["只比较输入的可用地图。按各材料观察均值在每天开始入账，没观察到的材料不增加，不能据此断言不掉。",
           "三种排程启发式按目标权重比较。mix_step 可对两张地图按固定日轮数分配，只保留各对中最早凑齐药材的一组分配。无全局最优或完成时间保证。",
           "日常先扣，仙宗仅用已核实六种整批兑换，整个计划共用一次初始限额。缺灵石手续费时不将毛收入计入可用库存。",
           "丹药默认每炉一颗、100%成功，可输入实测值。失败按几何期望耗材与时长，项目逐批扣款，副炉需显式指定。",
           "功法按基础值乘重数再计灵根向下取整情景，输入换算系数必须反映当前队列实际耗时。",
           "日增益仅计分，不再作为其他项目收入。内修与秘藏单独对照，不叠加到共用库存方案。"]}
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
    args=parser.parse_args()
    print(json.dumps(evaluate(json.loads(read(args.config)),Catalog(args.data)),ensure_ascii=False,indent=2))
