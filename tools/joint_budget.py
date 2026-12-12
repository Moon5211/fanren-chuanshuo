"""Discrete, integer resource scheduling. No account access or implied purchases."""
from collections import Counter
from copy import deepcopy
from math import ceil


def _nat(n):
    if type(n) is not int or n < 0:
        raise ValueError("需要非负整数")
    return n


def bundle(data):
    return {key: _nat(value) for key, value in data.items()}


def queue_view(rows, levels=None, completed=()):
    """Normalise queue entries without inferring payment/completion from an old screenshot."""
    result = {}
    for entry in rows:
        row = {"name": entry} if isinstance(entry, str) else dict(entry)
        name = row["name"]
        target = row.get("level")
        status = row.get("status", "queued")
        if status not in ("running", "queued", "completed", "cancelled"):
            raise ValueError("队列状态无效")
        if name in completed or (target is not None and (levels or {}).get(row.get("group"), -1) >= target):
            status = "completed"
        if name in result and result[name]["status"] == "completed":
            continue
        if type(row.get("paid")) not in (bool, type(None)):
            raise ValueError("付款状态无效")
        result[name] = dict(row, status=status)
    for name in completed:
        result.setdefault(name, {"name": name, "status": "completed"})
    return list(result.values())


class Ledger:
    """Capped natural stocks plus separately funded external sources. All spending is atomic."""
    def __init__(self, balances, capacities=None, sources=None, *, overflow=False):
        self.cash = Counter(bundle(balances))
        self.cap = bundle(capacities or {})
        self.external = {src: Counter(bundle(stock)) for src, stock in (sources or {}).items()}
        if type(overflow) is not bool:
            raise ValueError("超限开关需要明确布尔值")
        self.overflow = overflow
        self.income, self.spent, self.discarded = Counter(), Counter(), Counter()
        self.used = {src: Counter() for src in self.external}

    def quote(self, cost):
        gaps, after_fill, after_external, blocked = {}, {}, {}, {}
        for k, n in bundle(cost).items():
            now = self.cash[k]
            limit = max(now, self.cap.get(k, now))
            outside = sum(x[k] for x in self.external.values())
            available = now + outside
            if k in self.cap and not self.overflow:
                available = min(limit, available)
                if n > limit:
                    blocked[k] = n - limit
            for result, v in ((gaps, n-available), (after_fill,n-limit), (after_external,n-limit-outside)):
                if v > 0:
                    result[k] = v
        return {"gap":gaps, "above_cap":blocked, "gap_at_full":after_fill,
                "gap_at_full_with_external":after_external}

    def pay(self, cost):
        if self.quote(cost)["gap"]:
            return False
        for k, n in bundle(cost).items():
            self.spent[k] += n
            take = min(self.cash[k], n)
            self.cash[k] -= take
            n -= take
            for source, stock in self.external.items():
                if not n:
                    break
                take = min(stock[k], n)
                if take:
                    stock[k] -= take
                    self.used[source][k] += take
                    n -= take
            if n:
                raise RuntimeError("来源扣除后仍有缺口")
        return True

    def deposit(self, items):
        for k, n in bundle(items).items():
            received = min(n, max(0, self.cap[k]-self.cash[k])) if k in self.cap else n
            self.cash[k] += received
            self.income[k] += received
            self.discarded[k] += n-received

    def snapshot(self):
        return {"cash":dict(self.cash), "external":{k:dict(v) for k,v in self.external.items()},
                "spent":dict(self.spent), "used":{k:dict(v) for k,v in self.used.items() if +v},
                "income":dict(+self.income), "discarded":dict(+self.discarded)}


def schedule(ledger, projects, *, checkpoints=(0,86400,259200,604800,2592000),
             tick=10, rates=None, events=(), done=()):
    """Simulate a priority list on independent lanes. Unknown durations cannot unlock successors.

    Events at a boundary settle after completed jobs, before new reservations.
    Production uses full ticks, never credits the future. An event requiring a fee
    is skipped without its yield if that fee was not affordable.
    """
    if not _nat(tick) or not checkpoints:
        raise ValueError("需要正结算周期及截止时点")
    rates = dict(rates or {})
    if any(type(v) is not int or (v<0 and k!="食物") for k,v in rates.items()):
        raise ValueError("仅允许食物净产量为负")
    limits = sorted(set(map(_nat,checkpoints)))
    tasks = list(projects)
    names = [t["name"] for t in tasks]
    if len(names)!=len(set(names)):
        raise ValueError("同一项目不能重复排入")
    ledger = deepcopy(ledger)
    future = {}
    event_ids = set()
    for row in events:
        if row["id"] in event_ids:
            raise ValueError("重复的产出或兑换流水")
        event_ids.add(row["id"])
        future.setdefault(_nat(row["at"]),[]).append(row)
    running, started, complete = {}, set(), set(done)
    receipts, schedule_log, result = [], [], []
    gain = Counter()
    t = 0
    def advance(to):
        nonlocal t
        ticks = to//tick-t//tick
        food = rates.get("食物",0)
        if food<0:
            ticks = min(ticks, ledger.cash["食物"]//-food)
            if ticks:
                if not ledger.pay({"食物":-food*ticks}):
                    raise RuntimeError("食物结算错误")
        if ticks:
            ledger.deposit({k:n*ticks for k,n in rates.items() if n>0})
        t = to

    def finish():
        for lane,(end, task) in list(running.items()):
            if end>t:
                continue
            del running[lane]
            complete.add(task["name"])
            gain.update(task.get("gain",{}))
            for k,n in bundle(task.get("capacity_gain",{})).items():
                ledger.cap[k]=ledger.cap[k]+n
            ledger.deposit(task.get("output",{}))

    while limits:
        finish()
        for event in future.pop(t,[]):
            ok = ledger.pay(event.get("cost",{}))
            if ok:
                ledger.deposit(event["income"])
            receipts.append({"id":event["id"], "applied":ok, "at":t})
        retry = True
        while retry:
            retry = False
            waits, blocked = [], {}
            for job in tasks:
                name, lane = job["name"],job.get("lane","建造")
                if name in complete or name in started:
                    continue
                if job.get("missing") or job.get("seconds") is None or job.get("cost") is None and job.get("paid") is not True:
                    blocked[name]=job.get("missing") or "费用或工期待核"
                    continue
                if lane in running or not set(job.get("after",())).issubset(complete):
                    blocked[name]="等待工位或前置"
                    continue
                earliest = _nat(job.get("earliest",0))
                if earliest>t:
                    waits.append(earliest)
                    blocked[name]="尚未到达开始时刻"
                    continue
                cost = {} if job.get("paid") is True else job["cost"]
                q = ledger.quote(cost)
                if q["gap"]:
                    blocked[name]=q["gap"]
                    if (not q["above_cap"] and ledger.cash["食物"]+rates.get("食物",0)>=0
                            and all(rates.get(k,0)>0 for k in q["gap"])):
                        dt = max(ceil(n/rates[k]) for k,n in q["gap"].items())
                        waits.append((t//tick+dt)*tick)
                    continue
                end = t+_nat(job["seconds"])
                if not ledger.pay(cost):
                    raise RuntimeError("费用结算错误")
                started.add(name)
                running[lane]=(end,job)
                schedule_log.append({"name":name,"start":t,"end":end,"cost":cost})
                if end == t:
                    finish()
                    retry=True
                    break
        if t == limits[0]:
            limits.pop(0)
            result.append(dict(at=t, **ledger.snapshot(), gain=dict(gain),
                               finished=sorted(complete-set(done)), running=sorted(x['name'] for _,x in running.values()),
                               blocked=blocked))
        if not limits:
            break
        advance(min([limits[0],*future,*waits,*(end for end,_ in running.values())]))
    return {"checkpoints":result, "orders":schedule_log, "events":receipts}


def budget_plan(stock, reserved, projects, capacities=None, sources=None, overflow=False, **timing):
    limits={k:max(0,n-reserved.get(k,0)) for k,n in bundle(capacities or {}).items()}
    return schedule(Ledger(stock, limits, sources, overflow=overflow), projects, **timing)
