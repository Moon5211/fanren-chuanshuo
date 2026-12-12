"""Separate a furnace's use, the smith needed to learn its drawing, and its crafting cost."""
from collections import defaultdict
import math
import re


def furnace_links(db, sections):
    smiths = dict(db.execute("SELECT _name,_quality FROM apk_tablemixer"))
    items = dict(db.execute("SELECT _ID,_Name FROM apk_tableitem"))
    drawings = defaultdict(list)
    for code,name,word,ref in db.execute("SELECT _ID,_Name,_Desc,_MinAttack FROM apk_tableitem "
                                         "WHERE _Type=23 AND _Name LIKE '%炉图纸'"):
        drawings[name].append((code,word,ref))
    recipes = defaultdict(list)
    markets = defaultdict(list)
    for r in sections["craft_recipes"]:
        if r["kind"]=="forging" and r["item_confirmed"]:
            recipes[(r["item_id"],r["name"])].append(r)
    for r in sections["sect_market"]:
        markets[r["item_id"]].append(r)
    result=[]
    for table,kind in (("tableqifurnace","炼器"),("tabledanfurnace","炼丹")):
        for row in db.execute("SELECT * FROM apk_"+table+" ORDER BY _Level"):
            name,code,pts=row["_Name"],row["_ItemID"],row["_Effect1"]
            if (items[code]!=name or kind not in name or row["_Effect2"] or row["_Effect3"] or
                    row["_Word"]!=(f"{kind}速度提高{pts}%" if pts else "无特殊作用")):
                raise ValueError(("炉具效果或物品别名待核",name))
            # Some unrelated 紫金丹炉 rows reuse an item ID. Join on name too.
            formula, = recipes[code,name]
            drawing = name+"图纸"
            (paper,description,ref), = drawings[drawing]
            if ref!=formula["formula_id"]:
                raise ValueError(("图纸与成品配方不符",paper,ref))
            title, = [n for n in smiths if re.search(re.escape(n)+"方?可学习",description)]
            offers={}
            for sale in markets[paper]:
                if (sale["name"]!=drawing or sale["count"]!=1 or sale["sect"] in offers
                        or set(sale["cost"])!={"宗门贡献"}):
                    raise ValueError(("炉具图纸有多个来源或计价方式",paper))
                offers[sale["sect"]]=dict(id=sale["id"],contribution=sale["cost"]["宗门贡献"],limit=sale["limit"])
            result.append(dict(name=name,display_name=drawing,kind=kind,table=table,
                    furnace_id=row["_ID"],grade=row["_Level"],item_id=code,speed_pct=pts,
                    blueprint_item_id=paper,learn_title=title,learn_title_id=smiths[title],offers=offers,
                    formula_id=formula["formula_id"],ingredients=formula["ingredients"],
                    time_raw=formula["craft_time_raw"],source="Android APK 1.1.6 · tableitem / tablemixer / "
                    "tableforgingformula / 同宗宝库",scope="学习看图纸说明，增速看成品。未给出实际成功率。"))
    return result


def compare_furnaces(cat,stock,*,current,candidates,smith,sect,budget,learned=None,
                     success_pct=None,attempt_seconds=None,additional_speed_pct=None):
    """Alternative targets never spend one another's inventory or contribution."""
    rows=cat.named("furnace_upgrades")
    ranks={r["name"]:r["id"] for r in cat.get("smith_titles")}
    if not isinstance(candidates,list) or not candidates or len(set(candidates))!=len(candidates):
        raise ValueError("candidates 须填不重复的目标炉名")
    if current not in rows or type(budget) is not int or budget<0 or sect not in ("凡宗","仙宗","神宗"):
        raise ValueError("须填当前炉名、宗门类别及非负整数贡献")
    if smith not in ranks:
        raise ValueError("请提供受支持的炼器师称号")
    if learned is None:
        learned=[]
    if not isinstance(learned,list) or not set(learned)<=set(rows):
        raise ValueError("learned 仅填已学图纸对应的成品名")
    for label,values in (("success_pct",success_pct),("attempt_seconds",attempt_seconds)):
        if values is not None and (not isinstance(values,dict) or set(values)-set(candidates) or
                any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 or
                    (label=="success_pct" and v>100) for v in values.values())):
            raise ValueError("每个候选的成功率为 0 到 100 的正百分数，耗时为正秒数")
    if additional_speed_pct is not None and (type(additional_speed_pct) not in (int,float)
            or not math.isfinite(additional_speed_pct) or additional_speed_pct<0):
        raise ValueError("额外速度须为非负百分点")
    result=[]
    old=rows[current]
    for name in candidates:
        if name not in rows or rows[name]["kind"]!=old["kind"] or rows[name]["grade"]<=old["grade"]:
            raise ValueError("必须选同用途更高品级的成品，炼丹炉和炼器炉不能互换")
        r=rows[name]
        known=name in learned
        offer=r["offers"].get(sect)
        price=0 if known else offer["contribution"] if offer else None
        missing={k:v-stock.get(k,0) for k,v in r["ingredients"].items() if v>stock.get(k,0)}
        learn_ok=ranks[smith]>=r["learn_title_id"]
        enough=known or (learn_ok and price is not None and budget>=price)
        chance=(success_pct or {}).get(name)
        seconds=(attempt_seconds or {}).get(name)
        attempts=100/chance if chance is not None else None
        gain=r["speed_pct"]-old["speed_pct"]
        saving=gain/(100+additional_speed_pct+r["speed_pct"]) if additional_speed_pct is not None else None
        duration=attempts*seconds if attempts and seconds else None
        result.append(dict(name=name,drawing=r["display_name"],item_id=r["item_id"],
            blueprint_item_id=r["blueprint_item_id"],learned=known,learn_title=r["learn_title"],
            meets_learning_requirement=learn_ok,offer=offer,price=price,price_gap=None if price is None else max(0,price-budget),
            first_attempt_materials=r["ingredients"],missing_first_attempt=missing,
            drawing_and_stock_ready=enough and not missing,speed_gain_points=gain,
            speed_pct=r["speed_pct"],conditional_time_saving_fraction=saving,success_pct=chance,
            expected_attempts=attempts,expected_seconds=duration,
            expected_materials={k:n*attempts for k,n in r["ingredients"].items()} if attempts else None,
            break_even_old_work_seconds=duration/saving if duration and saving and old["kind"]=="炼器" else None))
    return dict(current=current,kind=old["kind"],sect=sect,options=result,
                scope="假定宝库仍有货。学习资格与一炉材料分开，未判断制作限制。成功率和每次耗时只用实填值，"
                      "假设每次独立、同概率、全耗材。显式填额外速度后假设速度百分点相加。"
                      "回本仅适用于制炉占用同一生产队列，未计学习和等待。")
