"""Join observed rune panels and quote one ordinary reforge at a time."""
from collections import Counter
from pathlib import Path
import json


UI_PATH = Path(__file__).resolve().parents[1]/"research/qiwen_ui.json"


def rune_types(rows):
    evidence=json.loads(UI_PATH.read_text(encoding="utf-8"))
    enum={v["id"]:v["label"] for v in evidence["properties"]}
    elements=dict(zip("金木水火土雷",("Gold","Wood","Water","Fire","Mud","Thunder")))
    # UI enum order is checked independently of the table's ID ordering.
    expected=[(k+"伤害提高固定","Add"+v+"HurtNum","点",k) for k,v in elements.items()]
    expected += [("发动概率提高","AddPercent","%",None),("发动次数提高","AddTimes","次",None)]
    expected += [("无视"+k+"抗","Igore"+v+"Def","点",k) for k,v in elements.items()]
    expected += [(k+"伤害提高百分比","Add"+v+"HurtPercent","%",k) for k,v in elements.items()]
    by_type = {r["type_id"]:r for r in rows}
    if set(by_type)!=set(range(13,33)) or len(by_type)!=len(rows):
        raise ValueError("器纹类型有变")
    for code,(word,client,unit,element) in enumerate(expected,13):
        row=by_type[code]
        if enum[code]!=client or row["name"]!=word:
            raise ValueError(("器纹类型与旧包显示枚举有出入",code))
        row.update(enum=client,unit=unit,element=element,verified_by="gear_rune_ui",
                   scope="按1至27级列出器纹ID。仅核类型与显示单位，未发现直接读取本表的路径，等级不作数值、品质或概率。")
    return evidence


def attach_runes(sections,panels,existing):
    """Use the original image as the unit of review. Don't count close-ups twice."""
    gear = {r["item_id"]:r for k in ("gear_equipment","gear_refinement") for r in sections[k]}
    types = {r["type_id"]:r for r in sections["gear_runes"]}
    evidence=rune_types(sections["gear_runes"])
    sections["gear_rune_ui"]=[evidence]
    records=[]
    for page in panels:
        prior=existing[page["file"]]
        if prior["sha256"]!=page["sha256"] or str(prior["guide_id"])!=str(page["guide_id"]):
            raise ValueError(("器纹与原图证据不符",page["file"]))
        for rec in page["records"]:
            target=gear[rec["item_id"]]
            if rec["name"]!=target["name"]:
                raise ValueError("器纹目标物品发生变化")
            runes=[]
            for rune in rec["runes"]:
                obs=dict(rune)
                if "value_ref" in obs:
                    base=prior["records"][page["record_index"]]
                    if base["item_id"]!=rec["item_id"]:
                        raise ValueError("引用了其他物品的器纹")
                    obs["value"]=base["runes"][obs["value_ref"]]
                code=obs["type_id"]
                if code is not None:
                    ref=types[code]
                    if ref["unit"]!=obs["unit"]:
                        raise ValueError(("器纹单位不符",code))
                    obs["enum"]=ref["enum"]
                    obs["same_element"]=ref["element"]==target["element"] if ref["element"] else None
                else:
                    # The ordinary equipment codes 1–12 are absent from tableqiwen.
                    obs["equipment_enum_hint"]={"攻击":"AddDamage","防御":"AddDefence"}.get(obs["name"])
                runes.append(obs)
            view={k:page[k] for k in ("file","guide_id","ordinal","image_url","source_post","author",
                                        "post_edited_unix","version","scope","image_review")}
            view.update(item_id=rec["item_id"],name=rec["name"],level_id=target["level_id"],
                        stage=rec.get("stage","实物面板"),runes=runes)
            if rec.get("stage")=="精炼后预览":
                view["preview_delta"]=page["preview_delta"]
            elif target["item_type"]==26:
                view["choice"]=dict(name=view["name"],runes=[dict(type_id=r["type_id"],value=r["value"]) for r in runes])
            if rec.get("base"):
                view["base"]=rec["base"]
            records.append(view)
    if len({(r["file"],r["item_id"]) for r in records})!=len(records):
        raise ValueError("重复器纹样本")
    sections["gear_rune_panels"]=records


def reforge_plan(cat, *, item_id, attempts=1, ordinary_furnace=None, inventory=None,
                 level_id=None, trial_cleared=None):
    """Pre-Jinxian, with or without a single rune locked by the ordinary treasure."""
    if (type(item_id) is not int or type(attempts) is not int or attempts<=0
            or ordinary_furnace is not None and type(ordinary_furnace) is not bool
            or level_id is not None and (type(level_id) is not int or not 1<=level_id<=141)
            or trial_cleared is not None and (type(trial_cleared) is not int or trial_cleared<0)):
        raise ValueError("请核对物品编号、正整数重铸次数、元天炉持有状态、境界与已过试炼层数")
    matches=[r for k in ("gear_equipment","gear_refinement") for r in cat.get(k)
             if r["item_id"]==item_id and r["level_id"]<=141]
    if len(matches)!=1:
        raise ValueError("须指定金仙前或金仙一阶准备范围内可核对的重铸物品编号")
    row,=matches
    choices=row["reforge"]
    if (not choices["cost1"] or "火髓" in choices["cost1"] or set(choices["cost2"])!={"火髓"}
            or any(type(n) is not int or n<=0 for k in ("cost1","cost2") for n in choices[k].values())):
        raise ValueError("须重核旧包两种重铸耗材")
    furnace=cat.named("xuantian_treasures")["元天炉"]
    info,=[s for s in cat.get("xuantian_growth") if s["name"]=="元天炉" and s["order"]==1]
    if (furnace["id"],furnace["trial"],furnace["cost"],info["cost"],info["lock_limit"])!=(6,61,25,25,1):
        raise ValueError("元天炉条件有变")
    if ordinary_furnace and trial_cleared is not None and trial_cleared<furnace["trial"]:
        raise ValueError("已持有普通元天炉与试炼层数不一致，请核对版本")
    if inventory is not None and (not isinstance(inventory,dict)
                                  or any(not isinstance(k,str) or not k.strip() for k in inventory)):
        raise ValueError("库存须用非空材料名对应非负整数")
    stock=Counter(inventory or {})
    if any(type(v) is not int or v<0 for v in stock.values()):
        raise ValueError("库存为非负整数")
    entry=dict(item_id=furnace["item_id"],trial=furnace["trial"],trial_text=furnace["trial_text"],
               trial_met=None if trial_cleared is None else trial_cleared>=furnace["trial"],
               cost={"玄天灵液":furnace["cost"]},owned=ordinary_furnace,
               first_cost_gap=None if inventory is None or ordinary_furnace else max(0,furnace["cost"]-stock["玄天灵液"]),
               source=furnace["source"],ordinal=furnace["ordinal"],
               realm_if_sequential=furnace["realm_if_sequential"])
    gates=[r for r in cat.get("xuantian_trial_route")
           if r["trial"]<=furnace["trial"] and r.get("kind")=="境界"]
    gate=max(gates,key=lambda g:g["target_id"])
    if gate["gate"]!=furnace["realm_if_sequential"]:
        raise ValueError("试炼境界记录不一致")
    entry.update(trial_realm_gate=gate["trial"],minimum_level_if_sequential=gate["target_id"],
                 level_met_if_sequential=None if level_id is None else level_id>=gate["target_id"])
    if entry["level_met_if_sequential"] is False and (
            ordinary_furnace or trial_cleared is not None and trial_cleared>=gate["trial"]):
        entry["warning"]="若逐层通过，当前境界与已过试炼或已持炉矛盾，请核对取得途径和版本。"
    low=1+(row["quality"]>9)+(row["quality"]>15)
    plans=[]
    for lock in (0,1):
        costs={}
        for route in ("cost1","cost2"):
            each={k:v*(lock+1) for k,v in choices[route].items()}
            total={k:v*attempts for k,v in each.items()}
            limit=None if inventory is None else min(stock[k]//v for k,v in each.items())
            costs[route]=dict(each=each,total=total,maximum_attempts=limit,
                              gap=None if inventory is None else dict(Counter(total)-stock))
        mix=None
        if inventory is not None:
            a=min(attempts,costs["cost1"]["maximum_attempts"])
            b=min(attempts-a,costs["cost2"]["maximum_attempts"])
            mix=dict(cost1_attempts=a,cost2_attempts=b,unfunded=attempts-a-b,
                     fire_spent=b*costs["cost2"]["each"]["火髓"],
                     total_cost={k:v*n for mode,n in (("cost1",a),("cost2",b)) if n
                                 for k,v in costs[mode]["each"].items()})
        plans.append(dict(locked_runes=lock,furnace_met=True if not lock else ordinary_furnace,
                          new_rune_preview=[max(0,low-lock),low+2-lock],costs=costs,
                          fewest_fire_for_funded_attempts=mix))
    return dict(name=row["name"],item_id=item_id,quality=row["quality"],attempts=attempts,
                wear_level=row["level_id"],wear_met=None if level_id is None else level_id>=row["level_id"],
                furnace=entry,plans=plans,source="gear_rune_ui、tablechongzhu、tableitem、xuantian_treasures",
                scope="仅按旧包普通重铸界面，单次材料与火髓二选一。省火髓方案假定每次可改选，先用材料再用火髓。"
                      "未填库存不估可付次数，已报库存的缺项按0。元天炉仅比较未锁或锁1条器纹，锁定项须实际可选。"
                      "锁定行是条件试算，持有未知不视为拥有。预览是扣除锁定后新增条数，不保证品质、掉率或实际结算。"
                      "佩用境界不作重铸操作门槛，未计特殊活动、免费次数或精炼保留。")
