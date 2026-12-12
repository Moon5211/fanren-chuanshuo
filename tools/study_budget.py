"""Budgeted fusion of already paid, active and purchasable readings with timed XP."""
from math import ceil
if __package__:
    from .progression import manual_plan
    from .joint_budget import _nat
else:
    from progression import manual_plan
    from joint_budget import _nat


def fund_limit(balance, items=0, pending=0, ceiling=None, reserve=0):
    """Return separate cash, conversion and claim scenarios, never their sum."""
    _nat(reserve)
    if ceiling is not None:
        _nat(ceiling)
    def limit(x):
        n=max(0,x-reserve)
        return min(ceiling,n) if ceiling is not None else n
    cash=_nat(balance)
    converted=cash+_nat(items)
    return {"cash":limit(cash),"with_items":limit(converted),"with_claims":limit(converted+_nat(pending))}


def study(offers,ranks,*,start,progress,target,budget,track="forging",accessible=(),owned=None,
          finished=(),seconds_per_read=3600,active=None,insight_xp=0,practice=None,
          stones_per_hour=None):
    """Enumerate non-dominated book prefixes. Practice is a separate, confirmed parallel queue.

    Use the existing manual_plan rules for eligible books. A confirmed active read occupies
    the first interval. Remaining work from each purchased book sorts by marginal XP.
    No trade of time for stones is made unless an explicit hourly price is provided.
    """
    owned=dict(owned or {})
    if active and active["name"] not in finished:
        if active["name"] not in owned:
            raise ValueError("在读书须登记已购及已读次数")
    prior=manual_plan(offers,ranks,start=start,progress=progress,target=target,budget=budget,track=track,
                      accessible=accessible,owned=owned,finished=finished,seconds_per_read=seconds_per_read)
    needed=prior["needed"]
    remaining=max(0,needed-_nat(insight_xp))
    ref={r["name"]:r for r in offers if r["track"]==track}
    locked=duration=0
    current=None
    if active and active["name"] not in finished and remaining:
        current=active["name"]
        if owned[current]>=ref[current]["reads"]:
            raise ValueError("在读次数已用尽")
        duration=_nat(active["remaining_seconds"])
        locked=ref[current]["xp_per_read"]
        owned[current]+=1
    work=practice or {}
    count=_nat(work.get("attempts",0))
    step=_nat(work.get("seconds",0))
    rate=_nat(work.get("xp",0))
    if count and (not step or not rate):
        raise ValueError("同步炼制需要实测每次用时和熟练度")
    rows=[]
    for name in sorted((set(accessible)|set(owned))-set(finished)):
        item=ref[name]
        left=item["reads"]-owned.get(name,0)
        if left:
            rows.append((name,item["xp_per_read"],left,0 if name in owned else item["price_stones"]))
    # For a fixed spend and reading count a higher XP prefix always dominates.
    states={(0,0):(0,())}
    wins=[]
    def candidate(price,ticks,points,books):
        end=duration+ticks*seconds_per_read
        missing=max(0,remaining-locked-points)
        if missing and (not count or missing>rate*count):
            return
        if missing:
            end=max(end,ceil(missing/rate)*step)
        if not ticks and count and ceil(remaining/rate)<=count:
            end=min(end,ceil(remaining/rate)*step)
        wins.append((price,end,ticks,points,books))
    candidate(0,0,0,())
    for name,xp,n,price in sorted(rows,key=lambda row:-row[1]):
        nxt=states.copy()
        for (cost,ticks),(score,path) in states.items():
            if cost+price>budget or score+locked>=remaining:
                continue
            # Only the final book in decreasing XP order may need a partial read.
            end_n=min(n,ceil((remaining-locked-score)/xp))
            for k in range(1,end_n+1):
                path1=path+((name,k,price),)
                candidate(cost+price,ticks+k,score+k*xp,path1)
                if score+k*xp+locked+min(count,(duration+(ticks+k)*seconds_per_read)//(step or 1))*rate>=remaining:
                    break
            if score+end_n*xp+locked<remaining and score+end_n*xp>nxt.get((cost+price,ticks+end_n),(-1,))[0]:
                nxt[cost+price,ticks+end_n]=(score+end_n*xp,path+((name,end_n,price),))
        states=nxt
    def detail(x):
        price,end,ticks,points,path=x
        active_done=bool(current and end>=duration)
        attempts=min(count,end//step) if count else 0
        total=points+int(active_done)*locked+attempts*rate+insight_xp
        return dict(stones=price,seconds=end,reads=ticks+int(active_done),xp=total,
                    short=max(0,needed-total),practice=attempts,active_completed=active_done,
                    books=[dict(name=k,reads=n,stones=s,xp=n*ref[k]["xp_per_read"]) for k,n,s in path])
    out={"needed":needed,"budget":budget,"insight_xp":insight_xp,"active":current,
         "cheapest":None,"fastest":None,"balanced":None,"best_if_short":None}
    if not wins:
        cost,ticks,xp,path=max(((p,n,s,r) for (p,n),(s,r) in states.items()),key=lambda x:(x[2],-x[0],-x[1]))
        out["best_if_short"]=detail((cost,max(duration+ticks*seconds_per_read,count*step),ticks,xp,path))
        return out
    least=min(wins)
    fast=min(wins,key=lambda x:(x[1],x[0],x[2]))
    if stones_per_hour is None:
        # Minimise worst relative regret over the attainable endpoints.
        def rank(x):
            cost=(x[0]-least[0])/max(1,fast[0]-least[0])
            delay=(x[1]-fast[1])/max(1,least[1]-fast[1])
            return max(cost,delay),cost+delay,x[:3]
    else:
        _nat(stones_per_hour)
        def rank(x):
            return x[0]*3600+x[1]*stones_per_hour,x[:3]
    out.update(cheapest=detail(least),fastest=detail(fast),balanced=detail(min(wins,key=rank)))
    return out
