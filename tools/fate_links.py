"""Read-only Android 1.1.6 reincarnation cross-checks and conditional budgets.

UI references are field consumers in the managed assembly recorded by
research/client_numeric.json. They do not establish server-side awards.
"""
from collections import Counter, defaultdict
import re

if __package__:
    from .decision_data import APK, pairs
else:
    from decision_data import APK, pairs


def _row(table, key, name, **details):
    return dict(name=name,id=key,table="tablehell"+table,source=APK,**details)


def _worlds(db, items, worlds):
    icons, countries, achieves = defaultdict(list), defaultdict(list), defaultdict(list)
    for i,world,label,sex,icon in db.execute("SELECT * FROM apk_tablehellsanshengstoneicon ORDER BY _ID"):
        if worlds[world]["_DName"]!=label:
            raise ValueError(("Stone icon world",i))
        icons[world].append(dict(id=i,sex_raw=sex,icon=icon))
    for i,name,dao in db.execute("SELECT * FROM apk_tablehellreincarnationcountry ORDER BY _ID"):
        countries[dao].append(dict(id=i,name=name))
    for i,dao,label,title in db.execute("SELECT * FROM apk_tablehellspiritwishachieve ORDER BY _ID"):
        if worlds[dao]["_DName"]!=label or title!="渡化"+label+"亡魂":
            raise ValueError(("Spirit achievement world",i))
        achieves[dao].append(i)
    groups = []
    for dao,w in worlds.items():
        power = items[w["_Reward"]]
        if (power["_MinAttack"]!=dao or power["_Name"]!=w["_JName"]+"之力"
                or w["_DName"]+"道果" not in power["_Desc"] or "金仙期" not in power["_Desc"]
                or len(achieves[dao])!=6 or {x["sex_raw"] for x in icons[dao]}!={1,2}):
            raise ValueError(("World power or identity",dao))
        milestones = []
        for i,threshold,raw in db.execute("""SELECT _ID,_Condition,_Reward FROM apk_tablehellreincarnationbook
                                            WHERE _Dao=? ORDER BY _Condition""",(dao,)):
            (item,n),(truth,m) = pairs(raw)
            if item!=w["_Reward"] or items[truth]["_Name"]!="轮回真意" or min(n,m)<=0:
                raise ValueError(("Reincarnation milestone",i))
            milestones.append(dict(id=i,lives=threshold,power=n,truth=m))
        if [r["lives"] for r in milestones]!=[10,30,50,100,150,250,500]:
            raise ValueError(("Reincarnation thresholds",dao))
        groups.append(_row("sixworld",dao,w["_DName"]+"道果与轮回条件",world=w["_DName"],open_raw=w["_Open"],
                           power_id=power["_ID"],power=power["_Name"],power_use_realm="金仙期",
                           milestones=milestones,countries=countries[dao],icons=icons[dao],
                           achievement_ids=achieves[dao],
                           scope="金仙为界力使用条件。轮回奖励按档列出，六条渡化成就无目标数或奖励列。"))
    return groups


def milestone_budget(sections, dao, completed, target):
    """Sum only newly crossed milestones, without assuming a per-life yield."""
    worlds = {x["id"]:x for x in sections["fate_worlds"]}
    if (any(type(v) is not int for v in (dao,completed,target)) or dao not in worlds
            or not 0 <= completed <= target):
        raise ValueError("Unknown world or invalid life counts")
    w = worlds[dao]
    crossed = [r for r in w["milestones"] if completed < r["lives"] <= target]
    return dict(power_id=w["power_id"], power=w["power"], added_lives=target-completed, open_raw=w["open_raw"],
                thresholds=[r["lives"] for r in crossed], power_total=sum(r["power"] for r in crossed),
                truth_total=sum(r["truth"] for r in crossed),
                scope="仅合计区间内各档一次，未计逐世收入或轮回印。开放标记按历史配置。")


def _fruits(db, worlds):
    lines = defaultdict(dict)
    for r in db.execute("SELECT * FROM apk_tablehellfruitlines ORDER BY _ID"):
        dao,grade,slot = r["_DId"],r["_Grade"],r["_DIp"]
        group = lines[dao,grade]
        if worlds[dao]["_DName"]!=r["_DName"] or slot in group or not r["_Icon"].endswith(f"{slot:02}"):
            raise ValueError(("Fruit line mismatch",r["_ID"]))
        group[slot] = r["_ID"]
    result = []
    for i,fruit,dao,name,grade in db.execute("SELECT * FROM apk_tablehellfruitrulebody ORDER BY _ID"):
        group = lines.pop((dao,grade))
        if fruit!=dao or name!=worlds[dao]["_DName"] or not 1<=grade<=10 or set(group)!=set(range(1,10)):
            raise ValueError(("Fruit body mismatch",i))
        result.append(_row("fruitrulebody",i,f"{name}道果第{grade}档",dao=dao,grade=grade,
                           line_ids_by_slot=[group[n] for n in range(1,10)], power_id=worlds[dao]["_Reward"],
                           scope="按同道同档列出九个 _DIp 槽位。实际消耗、合成和升档规则未确认。"))
    if lines or len(result)!=60:
        raise ValueError("Incomplete fruit lines")
    return result


def _jobs(db, worlds):
    deaths = {}
    for r in db.execute("SELECT * FROM apk_tablehellreincarnationdeathevent ORDER BY _ID"):
        k = (r["_Dao"],r["_Work"],r["_life"])
        if k in deaths or worlds[k[0]]["_DName"]!=r["_Name"]:
            raise ValueError(("Invalid death event",k))
        deaths[k] = r
    by_job = defaultdict(list)
    for r in db.execute("SELECT * FROM apk_tablehellreincarnationevent ORDER BY _Work,_life"):
        dao,work,life = r["_Dao"],r["_Work"],r["_life"]
        death = deaths.pop((dao,work,life),None)
        active = [n for n in range(1,11) if r[f"_Event{n}"]]
        alternatives = [n for n in range(1,4) if death and death[f"_DEvent{n}"]]
        if (worlds[dao]["_DName"]!=r["_Name"] or (life<=2)!=(death is not None)
                or death and (death["_Show"]!=r["_Show"] or (1 in active)==bool(alternatives))):
            raise ValueError(("Death event and main event disagree",work,life))
        by_job[dao,work].append(dict(id=r["_ID"],stage=life,label=r["_Show"],min_age=r["_MinAge"],
                                     max_age=r["_MaxAge"],event_columns=active,
                                     death_row=death["_ID"] if death else None,death_columns=alternatives))
    jobs = []
    for i,sex,name,dao in db.execute("SELECT * FROM apk_tablehellreincarnationjob ORDER BY _ID"):
        phases = by_job.pop((dao,i))
        if [r["stage"] for r in phases]!=list(range(1,7)):
            raise ValueError(("Missing life stage",i))
        gaps = []
        for a,b in zip(phases,phases[1:]):
            if a["max_age"]>=b["min_age"]:
                raise ValueError(("Overlapping life stages",i))
            if a["max_age"]+1<b["min_age"]:
                gaps.append([a["max_age"]+1,b["min_age"]-1])
        jobs.append(_row("reincarnationjob",i,worlds[dao]["_DName"]+"轮回·"+name,dao=dao,job=name,
                         sex_raw=sex,stages=phases,uncovered_ranges=gaps,
                         scope="按配置年龄区间查找。所列数字为非空文本列号，不能当概率、寿命上限或必定死亡的条件。"))
    if by_job or deaths:
        raise ValueError("Unlinked life event rows")
    return jobs


def life_stage(sections, job_id, age):
    """Return None in a historical age gap. Never fill with the preceding stage."""
    jobs = {r["id"]:r for r in sections["fate_jobs"]}
    if type(job_id) is not int or job_id not in jobs or type(age) is not int or age<1:
        raise ValueError("Invalid job or age")
    return next((r for r in jobs[job_id]["stages"] if r["min_age"]<=age<=r["max_age"]),None)


def _wishes(db, worlds):
    countries = {(g["id"],r["name"]):r["id"] for g in worlds for r in g["countries"]}
    valid_names = {g["id"]:g["world"] for g in worlds}
    results = []
    for r in db.execute("SELECT * FROM apk_tablehellspiritwish ORDER BY _ID"):
        i,dao,realm = r["_ID"],r["_DId"],r["_DName"]
        if realm!=valid_names[dao] or not all(r[f"_Text{n}"] for n in range(1,6)):
            raise ValueError(("Missing spirit dialogue",i))
        kind, = [k for k in ("冤屈在身","遗愿未了") if k in r["_Text1"]]
        dialogue_world, = [n for n in valid_names.values() if n in r["_Text2"]]
        place = re.search(r"\[color=#[a-f0-9]+\](.*?)\[/color\]",r["_Text2"])[1]
        country = place+"境" if dao==2 else place
        linked = countries.get((dao,country))
        flags = []
        if linked is None:
            flags.append("同道国名未匹配")
        if dialogue_world!=realm:
            flags.append("对话道别与配置不同")
        if r["_Text3"] not in r["_Text4"]:
            flags.append("回访台词用字有别")
        results.append(_row("spiritwish",i,r["_NName"],dao=dao,world=realm,kind=kind,place_text=place,
                            world_text=dialogue_world,country_id=linked,country_name=country if linked else None,
                            review=flags,scope="按对话地名匹配同道国家，人间道补“境”字。未确认触发路线或每次所得阴德。"))
    return results


def _tiers(db, items):
    result = []
    for table,label,item,usage in (("strengthenheart","道心",16184,"三生石"),
                                    ("washbody","道身",16185,"望乡台")):
        groups = defaultdict(list)
        for i,stage,name,grade in db.execute(f"SELECT * FROM apk_tablehell{table} ORDER BY _ID"):
            if i!=((stage-1)*27+grade+1 if stage else 1):
                raise ValueError(("Unexpected cultivation grade",table,i))
            groups[stage,name].append((i,grade))
        if len(groups)!=11 or label not in items[item]["_Desc"]:
            raise ValueError(("Unexpected progression",table))
        for (stage,name),rows in groups.items():
            if [grade for i,grade in rows]!=([0] if stage==0 else list(range(1,28))):
                raise ValueError(("Incomplete stage",table,name))
            result.append(_row(table,f"{label}-{stage}",f"{usage}·{label}·{name}",stage=stage,
                               first_id=rows[0][0],last_id=rows[-1][0],grades=[rows[0][1],rows[-1][1]],
                               item_text=dict(id=item,name=items[item]["_Name"],description=items[item]["_Desc"]),
                               scope="仅按物品说明列出。16184、16185的名称和说明交叉提及因果、情缘，未确认扣款对象或数量。"))
    return result


def _identities(db):
    surname = dict(db.execute("SELECT * FROM apk_tablehellsanshengstonesurname ORDER BY _ID"))
    names = {i:(sex,name) for i,sex,name in db.execute("SELECT * FROM apk_tablehellsanshengstonename ORDER BY _ID")}
    other = dict(db.execute("SELECT * FROM apk_tablehellwangxiangtainpcname ORDER BY _ID"))
    if (len(set(surname.values()))!=127 or len(set(other.values()))!=600 or set(names)!=set(other)
            or len({n for s,n in names.values()})!=600 or any(names[i][1]==other[i] for i in other)):
        raise ValueError("Unexpected name pools")
    shared = sorted({n for s,n in names.values()} & set(other.values()))
    identities = [_row("sanshengstonesurname",1,"三生石与望乡台姓氏库",count=len(surname),
                       compound=sum(len(s)>1 for s in surname.values()),
                       scope="两类姓名生成均读取此姓氏库。未验证抽取机制。"),
                  _row("wangxiangtainpcname",1,"望乡台名字库",count=len(other),shared_text=shared,
                       scope="两库同号名字全异，重合文字不等于同一个角色。")]
    for sex in (1,2):
        ids = [k for k,(s,n) in names.items() if s==sex]
        if ids!=list(range(ids[0],ids[-1]+1)) or len(ids)!=300:
            raise ValueError(("Unexpected name range",sex))
        identities.append(_row("sanshengstonename",sex,f"三生石名字库·性别码{sex}",
                               first_id=ids[0],last_id=ids[-1],count=len(ids)))
    romance = []
    for n,title,lo,hi,count in db.execute("""SELECT _Num,_Show,min(_ID),max(_ID),count(*)
                                          FROM apk_tablehellsanshengqingyuan GROUP BY _Num,_Show ORDER BY _Num"""):
        if hi-lo+1!=count or lo!=(romance[-1]["last_id"]+1 if romance else 1):
            raise ValueError(("Non-contiguous relationship records",n))
        romance.append(_row("sanshengqingyuan",n,title,first_id=lo,last_id=hi,count=count,
                            scope="按连续 ID 汇总 _Num 和 _Show。配置条数不等于抽取概率。"))
    return dict(name_pools=identities, relationships=romance)


def _karma(db):
    nets = defaultdict(list)
    for i,n,raw in db.execute("SELECT * FROM apk_tablehellwangxiangtaiyinguo ORDER BY _ID"):
        net = tuple(int(x) for x in raw.rstrip(",").split(","))
        if len(net)!=n or i not in net or net!=tuple(range(net[0],net[0]+n)):
            raise ValueError(("Invalid karma net",i))
        nets[net].append(i)
    groups = defaultdict(list)
    for net,entries in nets.items():
        if tuple(entries)!=net:
            raise ValueError(("Incomplete symmetric karma group",net))
        groups[len(net)].extend(entries)
    result = []
    for n,ids in sorted(groups.items()):
        if ids!=list(range(ids[0],ids[-1]+1)):
            raise ValueError(("Non-contiguous karma section",n))
        result.append(_row("wangxiangtaiyinguo",n,f"望乡台因果·{n}条一组",first_id=ids[0],last_id=ids[-1],
                           size=n,group_count=len(ids)//n,
                           scope="各组成员按 _Net 自包含且互相引用。与望乡台姓名 ID 不直接关联，未验证消耗或奖励。"))
    return result


def karma_group(sections, record_id):
    """Find the exact _Net of a configuration row, not a personal-name ID."""
    if type(record_id) is int:
        for r in sections["fate_karma"]:
            if r["first_id"]<=record_id<=r["last_id"]:
                first = record_id-(record_id-r["first_id"])%r["size"]
                return list(range(first,first+r["size"]))
    raise ValueError("Unknown karma record")


def _resources(db, items):
    book = db.execute("SELECT * FROM apk_tablexuantiantreasure WHERE _Item=1993").fetchone()
    if book["_Name"]!=items[1993]["_Name"] or "望乡台上因果已了" not in items[1993]["_Desc"]:
        raise ValueError("Book requirement mismatch")
    journal = dict(table="tablexuantiantreasure",source=APK,id=book["_ID"],name="望乡台·生死簿",
                   item_id=1993,trial=book["_Need"],exchange_drops=book["_Get"],currency=items[24]["_Name"],
                   scope="按秘藏配置列试炼层与兑换滴数。道具说明要求因果已了，未列每次录名的属性收益。")
    direct = {}
    for idx,raw,cost,limit in db.execute("""SELECT _Index,_ItemID,_ItemNum,_Times FROM apk_tablehellmengpotreasure
                                           WHERE _ItemNum LIKE '16186,%' ORDER BY _Index"""):
        (item,n), = pairs(raw)
        (currency,price), = pairs(cost)
        if currency!=16186 or n!=1 or price<=0 or item in direct:
            raise ValueError(("Invalid virtue trade",idx))
        direct[item] = dict(id=idx,item_id=item,name=items[item]["_Name"],cost=price,limit_raw=limit)
    via = db.execute("SELECT * FROM apk_tablehellmengpoprivatetreasure WHERE _Index=4").fetchone()
    (seal,output), = pairs(via["_ItemID"])
    (pill,unit), = pairs(via["_ItemNum"])
    if (pill,unit,seal)!=(16183,1,16182) or direct[seal]["cost"]*output!=direct[pill]["cost"]:
        raise ValueError("Non-equivalent seal trades")
    plan = _row("mengpotreasure","33-35","渡化亡魂·阴德与地藏印",currency=items[16186]["_Name"],
                direct=direct[seal],via_pill=direct[pill],alternative=direct[16145],
                conversion=dict(table="tablehellmengpoprivatetreasure",id=via["_Index"],
                                output=output,limit_raw=via["_Times"]),
                scope="按配置比较同量地藏印。轮回丹转兑后不能同时服用。未计刷新、实际开放或渡化一次可得阴德。")
    return [journal,plan]


def seal_budget(sections, target, direct_used=0, pills_used=0, private_used=0):
    """Cheapest merit-only route to at least target seals, preferring fewer conversions on ties."""
    plan, = [r for r in sections["fate_resources"] if r["table"]=="tablehellmengpotreasure"]
    direct, pill, private = plan["direct"],plan["via_pill"],plan["conversion"]
    if (any(type(n) is not int or n<0 for n in (target,direct_used,pills_used,private_used))
            or any(taken>row["limit_raw"] for taken,row in
                   ((direct_used,direct),(pills_used,pill),(private_used,private)))):
        raise ValueError("Invalid seal target or spent quotas")
    cap = min(pill["limit_raw"]-pills_used,private["limit_raw"]-private_used)
    options = []
    for converted in range(cap+1):
        bought = max(0,target-converted*private["output"])
        if bought<=direct["limit_raw"]-direct_used:
            options.append((bought*direct["cost"]+converted*pill["cost"],converted,bought))
    if not options:
        return None
    cost,converted,bought = min(options)
    return dict(virtue_cost=cost,direct_seals=bought,pills_exchanged=converted,
                total_seals=bought+converted*private["output"],
                scope="仅用阴德且兑换渠道开放，按各项剩余额度，成本相同时优先直兑。未计现有轮回丹。")


def build_fate_links(db):
    items = {r["_ID"]:r for r in db.execute("""SELECT _ID,_Name,_MinAttack,_Desc FROM apk_tableitem
                                               WHERE _ID BETWEEN 16176 AND 16187 OR _ID IN (24,1993,16145)""")}
    worlds = {r["_ID"]:r for r in db.execute("SELECT * FROM apk_tablehellsixworld ORDER BY _ID")}
    groups = _worlds(db,items,worlds)
    sections = dict(worlds=groups, fruits=_fruits(db,worlds), jobs=_jobs(db,worlds),
                    wishes=_wishes(db,groups), tiers=_tiers(db,items), karma=_karma(db),
                    resources=_resources(db,items), **_identities(db))
    result = {"fate_"+k:v for k,v in sections.items()}
    findings = {
        "fruitlines":"540行按 _DId、_Grade、_DIp 组成6道×10档×9槽，单一 _Grade 不能定位。UIHellReincarnationFruitLineTips1 读取 _Grade 和道名，消费量未知。",
        "fruitrulebody":"60个 _Dguo 均等于 _DId，按道和档与九槽对应，六种界力 _MinAttack 均同道。仅为配置对照，未确认升档规则。",
        "reincarnationcountry":"六道205个地名。亡魂对话中97条同道同名、100条人间道补“境”匹配；3条流霜鬼国无同名项，不并到流鬼鬼国。",
        "reincarnationjob":"人间道8、饿鬼道7个职业。_ID 与事件 _Work 对照，须同时验证 _Dao。性别码保留原值。",
        "reincarnationevent":"90条按职业和人生阶段关联，_ID 缺79至84。饿鬼道16至17、31至32、52至53、106至107、196至197无区间覆盖。星级事件字段来自 TableExtensions.GetReincarnationTableStarEvent。",
        "reincarnationdeathevent":"30行仅覆盖出生和幼年。职业7、8、14、15的8行全空；另22行有三列且对应普通事件首列为空。不能据此推断死亡概率。",
        "sanshengqingyuan":"QingYuanData 读取 _Num、_Show。500个 ID 分十段，一世100条，十世5条。无均匀抽样依据。",
        "sanshengstoneicon":"六道各两种性别码，12项按道名和 _DId 核对。UIHellSanShengStoneItemRender1 读取图标。",
        "sanshengstonename":"600个不同名字，性别码1与2各300个，不套用望乡台的名字序号。",
        "sanshengstonesurname":"127条不同姓氏，含29条双字姓。QingYuanData 与 SystemHell.GetWangXiangTaiNpcName 均读取 _Surname。",
        "spiritwish":"200条均有五段对话。2066司徒涛标饿鬼道、太幽鬼国，对话却写人间道；2079回访文案用字有别。未列每次所得阴德。",
        "spiritwishachieve":"六道各6个渡化成就 ID。HellBridgeSpiritWish.Update 同读道名与标题；仅人间道和饿鬼道有亡魂对话。未列奖励或阈值。",
        "strengthenheart":"三生石页面读取道心名称及品级，初始加10境各27级。物品16184名因果，说明写情缘之力淬炼道心，未据此确认扣款。",
        "wangxiangtainpcname":"600名与三生石名字库同号全部不同。知秋、清歌两项重名，跨库不可按姓名或编号认定同一对象。",
        "wangxiangtaiyinguo":"SystemHell.GetCurNpcYinGuo 读 _Net。1452行组成335个互不重叠的组，均含自身，组长等于 _Xbu，范围2至9。非姓名 ID。",
        "washbody":"望乡台页面读取道身名称及品级，初始加10境各27级。物品16185名情缘，说明写因果之力洗涤道身，实际消耗待核。",
        "mengpotreasure":"按配置用3000阴德直换6地藏印与先换1轮回丹再转兑等价。直兑次数25，另一路需同时满足两处剩余次数，不重复计入服用。",
    }
    return result,[dict(table="tablehell"+k,source=APK,finding=v) for k,v in findings.items()]
