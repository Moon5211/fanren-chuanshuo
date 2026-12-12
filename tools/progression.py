"""Progression price/time and guide-plan checks using verified table joins."""
from collections import Counter
from math import ceil


def craft_catalog(image, manuals):
    """Match one slot per book by topic, grade, region prefix and proficiency."""
    for tag, tab in [("forging", "tableqidaodian"), ("alchemy", "tabledandaodian")]:
        rows = [r for r in manuals if r["table"] == tab]
        for grade, offer in enumerate(image["books"],7):
            for region in offer[tag + "_locations"]:
                matches = [x for x in rows if x["grade"]==grade and x["name"].startswith(region)]
                if len(matches)!=offer["each_location_books"]:
                    raise ValueError(("Unexpected books", tag, region))
                for x in matches:
                    if x["proficiency"] * image["read_hours"] != offer["proficiency"] or x["time_raw"] != 60:
                        raise ValueError(("Inconsistent experience", x["name"]))
                    yield {"name":x["name"],"track":tag,"id":x["id"],"item_id":x["item_id"],
                           "source_image":33,"apk_table":tab,"price_stones":offer["price"],
                           "tier":offer["tier"],"xp_per_read":x["proficiency"],
                           "reads":image["read_hours"],"xp_per_book":offer["proficiency"],
                           "xp_per_100k":offer["proficiency"]*100000/offer["price"]}


def manual_plan(offers, ranks, *, track, start, progress, target, accessible, budget,
                owned=None, finished=(), seconds_per_read=3600):
    """Bounded DP for minimum cost and minimum time. No implied repeat of a book."""
    if track not in ("forging","alchemy"):
        raise ValueError("Expected forging or alchemy")
    for x in (progress,budget,seconds_per_read):
        if type(x) is not int or x<0:
            raise ValueError("Expected a nonnegative integer")
    labels = [r["from"] for r in ranks]+[ranks[-1]["to"]]
    steps = ranks[labels.index(start):labels.index(target)]
    if not steps or progress>=steps[0]["cost"] or not seconds_per_read:
        raise ValueError("Invalid current progress, goal or read duration")
    needed = sum(r["cost"] for r in steps)-progress
    catalog = {row["name"]:row for row in offers if row["track"]==track}
    owned = owned or {}
    if (set(accessible)|set(owned)|set(finished))-set(catalog) or set(owned)&set(finished):
        raise ValueError("Unknown book, wrong track or conflicting ownership")
    options = []
    for name in sorted((set(accessible)|set(owned))-set(finished)):
        book = catalog[name]
        used = owned.get(name,0)
        if type(used) is not int or not 0 <= used <= book["reads"]:
            raise ValueError("Invalid completed readings")
        if used < book["reads"]:
            options.append((name,book["xp_per_read"],book["reads"]-used,
                            0 if name in owned else book["price_stones"]))
    # Any used books can be read in descending XP per read. Each is then
    # finished before a lower-value book starts, except the last partial book.
    states = {(0,0):(0,())}
    wins = []
    for name,xp,available,price in sorted(options,key=lambda x:-x[1]):
        next_states = states.copy()
        for (spent,time),(value,path) in states.items():
            if spent+price>budget:
                continue
            n = min(available,ceil((needed-value)/xp))
            cost,ticks = spent+price,time+n
            total = value+n*xp
            used = path+((name,n,price,n*xp),)
            if total>=needed:
                wins.append((cost,ticks,total,used))
            elif total>next_states.get((cost,ticks),(-1,()))[0]:
                next_states[cost,ticks]=(total,used)
        states = next_states

    def detail(option):
        if option is None:
            return None
        price,n,value,reads = option
        return {"stones":price,"reads":n,"seconds":n*seconds_per_read,"xp":value,"short":max(0,needed-value),
                "books":[{"name":k,"reads":count,"stones":expense,"xp":points} for k,count,expense,points in reads]}

    return {"needed":needed,"rank_steps":steps,"has_author_estimates":any(r["estimated"] for r in steps),
            "cheapest":detail(min(wins,default=None)),
            "fastest":detail(min(wins,key=lambda x:(x[1],x[0]),default=None)),
            "best_if_short":None if wins else detail(max(((p,t,v,path) for (p,t),(v,path) in states.items()),
                                                     key=lambda x:(x[2],-x[0],-x[1]))),
            "scope":"图33三界典籍价格、整本30小时与APK每次熟练度相符。每次默认1小时，可传实耗秒。假设跨级进度结转，已买按剩余次数，融会贯通不再计。未计推衍与炼制。"}


def rank_costs(inner):
    for item in inner:
        total = 0
        gain = item["gain_per_level_linear_scenario"]
        speed = item["effect"].startswith("修炼速度")
        for rank,cost in enumerate(item["costs"],1):
            total+=cost
            yield {"name":item["name"], "id":item["id"], "rank":rank, "unlock":item["unlock"],
                   "cost":cost,"total_cost":total,"effect":item["effect"],"linear_delta":gain,
                   "linear_total":rank*gain if gain is not None else None,
                   "points_per_100m":gain*1e8/cost if gain is not None and cost else None,
                   "payback_seconds_5s":5*ceil(cost/gain) if speed and gain else None,
                   "source_image":28, "conflict":item["effect_conflict"]}


def rank_plan(inner, realm, code, *, current=None, multiplier=1, tick_seconds=5):
    """Compare target digits with a given nonzero starting point, without downgrading."""
    rows = sorted((r for r in inner if r["unlock"].startswith(realm)),key=lambda r:r["unlock_level_id"])
    if not code or len(rows)!=len(code) or multiplier<=0 or tick_seconds<=0:
        raise ValueError("Profile does not match realm")
    if current is None:
        current = [0]*len(rows)
    gains=Counter()
    expense=0
    items=[]
    for item,goal,level in zip(rows,code,current,strict=True):
        goal = int(goal)
        if type(level) is not int or not 0<=level<=goal<=item["max_level"]:
            raise ValueError("No downgrading or excess ranks")
        step = item["gain_per_level_linear_scenario"]
        cost = sum(item["costs"][level:goal])
        expense+=cost
        if step is not None:
            gains[item["effect"]]+=(goal-level)*step
        items.append({"id":item["id"],"name":item["name"],"from":level,"to":goal,"cost":cost,
                      "effect":item["effect"],"linear_gain":(goal-level)*step if step is not None else None,
                      "unlock":item["unlock"]})
    speed = sum(g for k,g in gains.items() if k.startswith("修炼速度"))*multiplier
    return {"realm":realm, "plan":code,"steps":items, "expense":expense,"linear_gains":dict(gains),
            "extra_xp_per_day":int(86400/tick_seconds)*speed, "speed_per_tick":speed}


def presets(inner, evidence):
    normal = next(r for r in evidence["sources"] if "presets" in r)
    sky = next(r for r in evidence["sources"] if r.get("plan")=="91131")
    patterns = {"大乘":["33701","70701","33331"],**{k:[v] for k,v in normal["presets"].items()},
                "天仙":[sky["plan"],sky["baseline"]]}
    plans = [dict(rank_plan(inner,realm,code), source=(sky if realm=="天仙" else normal)["url"])
             for realm,choices in patterns.items() for code in choices]
    a,b = plans[-2:]
    delta,rate = a["expense"]-b["expense"],a["speed_per_tick"]-b["speed_per_tick"]
    hours = sky["equivalent_hours_per_day"]
    daily = rate*hours*720
    bonus = sky["extra_hours_every_five_days"]*rate*720
    # Completion by the end of the first day with enough net XP.
    day = next(d for d in range(1,ceil(delta/daily)+1) if d*daily+d//5*bonus>=delta)
    return {"profiles":plans,"formula_check":{"pair":["91131","33331"],"incremental_cost":delta,
        "speed_gap":rate,"daily_if_full":daily,"claimed_daily":sky["claimed_daily_xp"],
        "claimed_days":sky["claimed_days"],"days_without_bonus":delta/daily,"bonus_every_five_days":bonus,
        "first_full_day_with_bonus":day, "days_flat":delta/(rate*17280)},
        "scope":"按内修ID依次读取数字，从零开始的条件对照。每5秒结算，满重属性线性分摊。未计渡劫概率变化、升级时间、非修速属性机会成本。天仙按作者等效小时与每5天末结算一次对照，非服务器结论。"}
