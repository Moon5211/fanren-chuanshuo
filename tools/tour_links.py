"""Three-world encounters: cross-check narrative, reward keys and task contexts."""
from collections import defaultdict
import re

APK = "Android APK 1.1.6"
STATS = {2:"攻击",3:"防御",4:"生命",5:"闪避",7:"暴击"}


def _mentors(db):
    for r in db.execute("SELECT * FROM apk_tablethreeworldtourgenius ORDER BY _ID"):
        kind,points = map(int,r["_Reward"].rstrip(";").split(","))
        stat = STATS[kind]
        header = re.match(r"(.+?)游历(三界|凡间)时",r["_Word2"])
        if header is None or "每位道友只能接受指点1次" not in r["_Word2"] or r["_Limmit2"]!=1:
            raise ValueError(("Missing mentor identity",r["_ID"]))
        name,scope=header.groups()
        for col in ("_Word3","_Word4"):
            if f"机缘{stat}提高了{points}点" not in r[col] or name not in r[col]:
                raise ValueError(("Mentor amount or name differs",r["_ID"],col))
        yield dict(name=r["_Name"],dialogue_name=name, alias_conflict=name!=r["_Name"],
                   id=r["_ID"],source=APK,table="tablethreeworldtourgenius",world=scope,
                   stat=stat,points=points,reward_type=kind,limit_raw=r["_Limmit1"],
                   personal_limit_text=1,scope="讲道奖励，未核实刷新、星级分配及跨场次限制。不等同悟道圣地坐标。")


def rank_mentors(mentors, available, deficits, slots=1):
    """One event per slot. Compare clipped gains on one chosen stat at a time."""
    if not isinstance(available,(list,tuple)) or not all(isinstance(k,str) for k in available):
        raise ValueError("Expected a list of available mentor names")
    if not isinstance(deficits,dict) or len(deficits)!=1 or type(slots) is not int or slots < 1:
        raise ValueError("Select a single stat and a positive number of slots")
    stat,need=next(iter(deficits.items()))
    if stat not in STATS.values() or type(need) is not int or need<0:
        raise ValueError("Invalid target or remaining gap")
    known={}
    for m in mentors:
        for key in (m["name"],m["dialogue_name"]):
            if key in known and known[key]!=m:
                raise ValueError(("Ambiguous mentor",key))
            known[key]=m
    seen=set()
    options=[]
    unknown=[]
    for name in available:
        if name not in known:
            unknown.append(name)
            continue
        row=known[name]
        if row["stat"]==stat and row["id"] not in seen:
            options.append(row)
            seen.add(row["id"])
    chosen=[]
    for row in sorted(options,key=lambda m:(-m["points"],m["id"])):
        if not need or len(chosen)==slots:
            break
        chosen.append(row["name"])
        need=max(0,need-row["points"])
    return {"stat":stat,"selected":chosen,"remaining":need,"unknown_names":unknown,
            "scope":"只比较输入的本次可选讲道，不预判出现概率、已领状态或其他活动价值。"}


def _tasks(db):
    npcs={r[0]:r[1:] for r in db.execute("SELECT _npcid,_name,_level FROM apk_tablenpc")}
    targets={"平息兽潮":"兽潮妖兽","平息鬼灾":"鬼灾鬼怪","平息魔祸":"魔祸魔物","抵御天魔":"入侵天魔"}
    for r in db.execute("SELECT * FROM apk_tablethreeworldlucktask ORDER BY _ID"):
        need=r["_Need"]
        row=dict(name=r["_Title"],id=r["_ID"],source=APK,table="tablethreeworldlucktask",
                 job_raw=r["_Job"],level_raw=r["_Level"],type_raw=r["_Type"],luck_raw=r["_Luck"],
                 requirement_raw=need,scope="本界气运事务，与功德任务、分域守关分开。")
        if ";" in need:
            ids=[int(v) for v in need.split(";") if v]
            if len(set(ids))!=1 or npcs[ids[0]][0]!=targets[row["name"]]:
                raise ValueError(("Ambiguous task NPC",r["_ID"]))
            name,level=npcs[ids[0]]
            row.update(npc_id=ids[0],npc_name=name,npc_level=level,ref_count=len(ids),
                       scope="气运任务专用。重复引用不能换算为战斗波数或回合数。")
        elif "," in need:
            code,value=map(int,need.split(","))
            row.update(requirement_type_raw=code,requirement_value_raw=value)
            if r["_Type"]==2:
                row["warning"]="与战斗任务的类型码相同，条件为逗号对，不能按 NPC 解析。"
        else:
            row["warning"]="原值缺少分隔符，保留原值，未推断条件。"
        yield row


def _narrative_pairs(db):
    texts = dict(db.execute("SELECT _ID,_Word FROM apk_tablethreeworldtext"))
    grouped=defaultdict(list)
    for r in db.execute("SELECT * FROM apk_tablethreeworldtoureventempty ORDER BY _ID"):
        a,b=r["_Words"],r["_record1"]
        if (b-a!=57 or r["_Button1"]!="确认" or any(r[k] for k in (
                "_Need1","_Need2","_Button2","_Button3","_words1","_words2","_record2","_record3","_record4"))):
            raise ValueError(("Check event branches",r["_ID"]))
        grouped[a,b].append(r["_ID"])
    def clean(v):
        return re.sub(r"\[.*?\]|\{\d+\}","",v).replace("【年】","").strip()
    for (a,b),ids in sorted(grouped.items()):
        yield dict(name=f"三界游历文本{a}",source=APK,table="tablethreeworldtoureventempty",
                   text_id=a,log_id=b,event_ids=ids,equal_after_removing_placeholders=clean(texts[a])==clean(texts[b]),
                   scope="事件与日志文本对照。引用次数不能作为掉率，未按表名推断无奖励。")


def build_tour_links(db):
    teachers=list(_mentors(db))
    missions=list(_tasks(db))
    narrative=list(_narrative_pairs(db))
    ranks=[]
    for lv,luck,a,b,c,d in db.execute("SELECT _Level,_Luck,_UP1,_UP2,_UP3,_UP4 FROM apk_tablethreeworldlucklevel ORDER BY _Level"):
        if (luck,a,b,c,d)!=(100*(lv+1),lv+4*(lv//10),(lv+1)//2,(lv+2)//3,(lv+4)//5):
            raise ValueError(("Luck curve changed",lv))
        ranks.append(dict(name=f"本界气运{lv}级",source=APK,table="tablethreeworldlucklevel",level=lv,
                          luck_raw=luck,up_raw=[a,b,c,d],scope="原始档位，未推定百分比、奖励单位或升级扣款。"))
    bursts=[dict(name=f"灵气爆发配置{code}",source=APK,table="tablethreeworldtourspiritburst",id=code,
                 effect_raw=value,scope="UIThreeWorldTourSpiritBurst.SetPages 读取此值，尚未核实映射地图和修为单位。")
            for code,value in db.execute("SELECT _ID,_Effect FROM apk_tablethreeworldtourspiritburst ORDER BY _ID")]
    checks={
        "threeworldtourgenius":f"{len(teachers)} 条讲道按 _Word2 分凡间和三界，_Reward 对照结果及日志文本。{sum(t['alias_conflict'] for t in teachers)} 项配置名与对白称谓不同。",
        "threeworldtourspiritburst":"37 项 _Effect 由界面读取，28 号起重回低值。不能按 ID 连续推定星级或给出每秒修为。",
        "threeworldlucklevel":"UIThreeWorldLuck.SetAddQiYun 读取 _UP1 至 _UP4，未见 _Luck 直接引用。0–100 级旧表中 _Luck=100×(等级+1)，_UP1=等级+4×整十级数，其余三列为等级除以 2、3、5 向上取整。",
        "threeworldlucktask":"气运任务 _Need 按分号串对照 NPC 名称和等级。18 项培育仙草同为类型 2 却使用逗号条件，3 项巡视原值 1100 分隔符缺失。",
        "threeworldtoureventempty":f"游历确认事件 _Words 和 _record1 对照 {len(narrative)} 组文本，后者编号均高 57。事件行数不等于权重。",
        "threeworldtext":"游历事件和日志文本去掉颜色、年份及占位符后，7/64 和 26/83 两组仍有措辞差异。"}
    return dict(tour_mentors=teachers,tour_luck_tasks=missions,tour_luck_ranks=ranks,tour_bursts=bursts,
                tour_event_texts=narrative),[dict(table="table"+k,source=APK,finding=v) for k,v in checks.items()]
