"""Keep trial conditions, logbook shortcuts and historical guide upgrades separate."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
if __package__:
    from .decision_data import APK, pairs
    from .gear_links import gear_budget
else:
    from decision_data import APK, pairs
    from gear_links import gear_budget


def trial_plan(rows, cleared, target, *, level_id=None, passed=(), liquid=None, reserve=None):
    """Only count completed stages claimed by input. Reached maps do not imply victories."""
    if type(cleared)!=int or type(target)!=int or not 0<=cleared<=target:
        raise ValueError("Invalid trial span")
    indexed={r["trial"]:r for r in rows}
    if target>max(indexed) or any(i not in indexed or not indexed[i]["available_record"]
                                  for i in range(max(1,cleared),target+1)):
        raise ValueError("Target has no playable configuration")
    if level_id is not None and (type(level_id)!=int or level_id<=0):
        raise ValueError("Expected level ID, not a display stage")
    if not isinstance(passed,(list,tuple,set)) or not set(passed)<={r["gate"] for r in rows if r["kind"]=="地图"}:
        raise ValueError("Use full map names of confirmed clears")
    for n in (liquid,reserve):
        if n is not None and (type(n)!=int or n<0):
            raise ValueError("Liquid must be a non-negative whole number")
    need=Counter()
    rewards=Counter()
    route=[]
    for i in range(cleared+1,target+1):
        r=indexed[i]
        state="待核实"
        if r["kind"]=="境界" and level_id is not None:
            state="境界已达" if level_id>=r["target_id"] else "境界不足"
        if r["kind"]=="地图" and r["gate"] in passed:
            state="已报通关"
        if r["kind"]=="物品":
            need[r["gate"]]+=r["count"]
        rewards.update(r["rewards"])
        route.append(dict(trial=i,kind=r["kind"],gate=r["gate"],status=state))
    after=None if liquid is None else liquid+rewards["玄天灵液"]
    return dict(route=route,first_unconfirmed=next((r for r in route if r["status"] in ("待核实","境界不足")),None),
                conditional_rewards=dict(rewards),item_requirements=dict(need),conditional_liquid=after,
                reserve_gap=None if after is None or reserve is None else max(0,reserve-after),
                scope="按顺序逐层完成、每层奖励各领一次的旧包情景。未通过的层不计入现有库存。物品条件未推断是否扣除。")


def _trial_rows(db,items,unlocks):
    maps=dict(db.execute("SELECT _ID,_Name FROM apk_tablemap"))
    levels=dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))
    alchemy=dict(db.execute("SELECT _quality,_name FROM apk_tablepharmacist"))
    smith=dict(db.execute("SELECT _quality,_name FROM apk_tablemixer"))
    npc=dict(db.execute("SELECT _npcid,_name FROM apk_tablenpc"))
    for r in db.execute("SELECT * FROM apk_tablexuantantrial ORDER BY _ID"):
        i,typ,raw,text=r["_ID"],r["_Type"],r["_Number"],r["_Word"]
        row=dict(name=f"玄天试炼第{i}层",source=APK,table="tablexuantantrial",trial=i,
                 available_record=bool(r["_Reward"]),type_raw=typ,number_raw=raw,
                 requirement_text=text,treasures=unlocks.get(i,[]))
        awards=Counter()
        for item,qty in pairs(r["_Reward"]):
            awards[items[item]]+=qty
        row["rewards"]=dict(awards)
        if not row["available_record"]:
            if i!=146 or "尚未达到" not in text:
                raise ValueError(("Unrecognized terminal entry",i))
            row.update(kind="未开放提示",gate=None)
        elif typ==2:
            (item,qty),=pairs(raw)
            row.update(kind="物品",target_id=item,gate=items[item],count=qty)
        else:
            key=int(raw.rstrip(";"))
            kind,source={1:("幻象",npc),3:("境界",levels),4:("炼丹师",alchemy),
                         5:("炼器师",smith),6:("地图",maps)}[typ]
            name=source[key]
            if typ==1:
                if not name.endswith("幻象") or "幻象" not in text:
                    raise ValueError(("Illusion link",i))
            elif name.replace("极乐魔界","极乐界") not in text:
                raise ValueError(("Trial text mismatch",i,text,name))
            row.update(kind=kind,gate=name,target_id=key)
        yield row


def _vault(db,items):
    for key,item,label,n,raw,limit in db.execute("SELECT * FROM apk_tabletianxuanbaoku ORDER BY _Index"):
        (currency,price),=pairs(raw)
        kind,ref,desc=db.execute("SELECT _Type,_MinAttack,_Desc FROM apk_tableitem WHERE _ID=?",(item,)).fetchone()
        row=dict(name=items[item],display_name=label,source=APK,table="tabletianxuanbaoku",
                 id=key,item_id=item,count=n,cost={items[currency]:price},limit_raw=limit,
                 scope="天玄宝库单次兑换。次数刷新周期未知，与玄天秘藏及玄天灵戒分开。")
        if kind==23:
            product,title=db.execute("SELECT _itemid,_name FROM apk_tableforgingformula WHERE _dan=?",(ref,)).fetchone()
            if title+"图纸"!=items[item] or items[product]!=title:
                raise ValueError(("Blueprint mismatch",key))
            row.update(formula_id=ref,product_id=product,product=title)
        if m:=re.search(r"永久增加(\d+)点(攻击|防御|生命|闪避|暴击|速度)，此枚丹药服用超过(\d+)颗",desc):
            row.update(stat=m[2],points=int(m[1]),safe_use_count=int(m[3]))
            if m[2]=="生命":
                body,=db.execute("SELECT _Body FROM apk_tableitem WHERE _ID=?",(item,)).fetchone()
                if body!=row["points"]:
                    raise ValueError("Vitality disagrees with item text")
                row["conflict"]="图35将六种青灵丹概括为各50点。该品旧包 _Body 和描述均为150生命，当前版本待核。"
        yield row


def ring_budget(sections, current, target, *, known=(), inventory=None):
    """Rank 0 means no ring. Known contains item IDs of learned blueprints."""
    if type(current)!=int or type(target)!=int or not 0<=current<=target<=5:
        raise ValueError("戒指品级依次为无、凡、黄、玄、地、天")
    vault=sections["tianxuan_vault"]
    plans={r["product_id"]:r for r in vault if "product_id" in r}
    if not set(known)<={row["item_id"] for row in plans.values()}:
        raise ValueError("需提供天玄灵戒已学图纸的物品编号")
    start,= [r for r in vault if r["name"]=="凡.天玄灵戒"]
    ids=[start["item_id"]]+[next(r["product_id"] for r in plans.values()
         if r["product"]==grade+".天玄灵戒") for grade in "黄玄地天"]
    raw=gear_budget(sections,ids[max(current-1,0)],ids[max(target-1,0)],inventory)
    purchases=([start] if not current and target else [])+[
        plans[t] for t in raw["steps"] if plans[t]["item_id"] not in known]
    total=Counter(raw["cost"])
    for r in purchases:
        total.update(r["cost"])
    return dict(purchase=[r["name"] for r in purchases],cost=dict(total),
                missing=dict(total-Counter(inventory or {})),target=ids[target-1] if target else None,
                scope="已持有戒指按当前品起算，已学图纸不重复买。默认尚能兑换未购项，每步成功一次，不含重铸。")


def build_xuantian_links(db):
    items=dict(db.execute("SELECT _ID,_Name FROM apk_tableitem"))
    treasures={}
    unlocks=defaultdict(list)
    for key,name,trial,cost,item in db.execute("SELECT _ID,_Name,_Need,_Get,_Item FROM apk_tablexuantiantreasure ORDER BY _ID"):
        if name!=items[item]:
            raise ValueError(("Treasure name mismatch",item))
        treasures[key]=name
        unlocks[trial].append(dict(name=name,liquid=cost,item_id=item))
    trial_rows=list(_trial_rows(db,items,unlocks))
    daily=[]
    checks=[]
    def checked(table,finding):
        checks.append({"table":"table"+table,"source":APK,"finding":finding})
    checked("xuantantrial","145 个有奖励的关卡逐项拆解。_Number 根据 _Type 分开关联幻象、物品、境界、丹器师称号或地图，第 146 行是未开放提示。")
    for code,label in (("xuantianmapluck","机缘"),("xuantianmappractice","修炼")):
        count=0
        for i,name,sort,kind,value in db.execute(f"SELECT _ID,_Name,_Sequence,_OpenType,_OpenNum FROM apk_table{code} ORDER BY _Sequence,_ID"):
            row=dict(name=name,source=APK,table="table"+code,id=i,section=label,order=sort,
                     open_type_raw=kind,open_value_raw=value,scope="玄天图录显示顺序。开放类型和实际可领取条件分开。")
            if kind==2:
                if treasures[value]!=name:
                    raise ValueError(("Treasure shortcut",name))
                row["treasure_id"]=value
            daily.append(row)
            count+=1
        checked(code,f"{count} 个{label}入口。客户端界面用 _Sequence 排序、_Name 显示，存在同名行，不能按名称合并。")
    rings=[]
    for i,raw in db.execute("SELECT _ID,_Reward FROM apk_tablexuantanringreward ORDER BY _ID"):
        (item,n),=pairs(raw)
        rings.append(dict(name=items[item],id=i,table="tablexuantanringreward",source=APK,
                          item_id=item,quantity=n,scope="玄天灵戒界面关联奖励。非每日收益，未推断刷新或获取概率。"))
    checked("xuantanringreward","UIXuanTianRing.InitData 读取 _Reward，10 项原值都是一个物品编号及数量。区分物品 55 灵草和 68 血精草。")
    ui=json.loads((Path(__file__).resolve().parents[1]/"research/mizang_ui.json").read_text(encoding="utf8"))
    checked("xuantiantreasure","旧包兑换界面查已通过试炼层数 ≥ _Need、玄天灵液 ≥ _Get 和背包一格。当前试炼关须严格大于 _Need。_Level 用于首兑星级显示。")
    domains=[]
    for t,treasure,col in (("mizangzijingping",1,"_Level"),("mizangjingxinliantai",2,"_Level"),
                           ("mizangwuzitianshu",3,"_ID"),("mizangdaoxuanfu",4,"_ID"),("mizangjinghunyu",5,"_Level")):
        source=list(db.execute(f"SELECT * FROM apk_table{t} ORDER BY 1"))
        nums=[v[0] for v in source]
        if list(source[0].keys())!=[col] or nums!=list(range(1,len(nums)+1)):
            raise ValueError(("Mizang structure changed",t))
        row,=(r for r in ui["domains"] if r["id"]==treasure)
        if (row["table"]!="table"+t or row["generic_type"].lower()!=row["table"] or row["column"]!=col
                or row["name"]!=treasures[treasure] or row["threshold"]!=len(nums)
                or row["display_level_cap"]!=(len(nums) if row["compared_to_display_level"] else None)):
            raise ValueError(("Mizang count evidence changed",t))
        scope=("显示等级" if row["compared_to_display_level"] else "内部进度（与显示等级分开）")
        finding=f'{row["method"]} 用 GetAll<{row["generic_type"]}> 的行数判满，{scope}达到 {len(nums)} 即判满。无单档价格或增益字段。'
        checked(t,finding)
        domains.append(dict(row,source=APK,values=nums,scope=finding,evidence="xuantian_ui"))
    vault=list(_vault(db,items))
    checked("tianxuanbaoku","MortalSecretTreasureItem.Show 读取物品、数量、成本、限次。18 项经物品 ID 逐项核对，四张戒指图纸按 _MinAttack 接炼器配方。")
    jewels=[]
    for i,name,icon in db.execute("SELECT _ID,_Name,_Icon FROM apk_tablezaohuazhu ORDER BY _ID"):
        jewels.append(dict(name=name,id=i,icon=icon,source=APK,table="tablezaohuazhu",
                           scope="造化珠升级及玉碟界面显示。编号不等于修复顺序，品级参数另见 xuantian_beads。"))
    checked("zaohuazhu","UIXuanTianMiZangZaoHuaZhuItemRender1.Update 读取名称及图标。九枚珠的显示编号与十八品升级参数分开，未跨表按序号硬接。")
    return dict(xuantian_trial_route=trial_rows,xuantian_daily=daily,xuantian_ring=rings,
                xuantian_ui=[ui],
                xuantian_partial=domains,xuantian_jewels=jewels,tianxuan_vault=vault),checks
