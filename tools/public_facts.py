"""Append only reviewed public observations. No external fetch or account import."""
from datetime import date
import json
import math
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

if __package__:
    from .exploration_yield import source_key
else:
    from exploration_yield import source_key

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "research/public_facts.json"
KINDS = {"版本公告", "玩家记录", "攻略作者推算", "玩家攻略", "条件推算"}
COLUMNS = ("id","topic","subject","metric","value","unit","condition","basis",
           "url","title","author","published","version","checked")
CREATE = """CREATE TABLE IF NOT EXISTS public_guide_facts(
    id TEXT PRIMARY KEY, topic TEXT NOT NULL, subject TEXT NOT NULL, metric TEXT NOT NULL,
    value NOT NULL, unit TEXT, condition TEXT NOT NULL, basis TEXT NOT NULL,
    url TEXT NOT NULL, title TEXT NOT NULL, author TEXT, published TEXT, version TEXT,
    checked TEXT NOT NULL)"""


def verified_rows(doc):
    if doc["game"] != "凡人传说" or doc["app"] != 308659:
        raise ValueError("游戏标识不匹配")
    if doc.get("fields")!=list(COLUMNS[:8]) or not doc.get("sources"):
        raise ValueError("补充攻略缺来源或列定义与格式不同")
    seen, signatures, urls = set(), set(), set()
    out=[]
    for entry in doc["sources"]:
        url = entry["url"]
        parts = urlsplit(url)
        checked = date.fromisoformat(entry["checked"])
        published = entry.get("published")
        if published:
            if re.fullmatch(r"\d{2}/\d{2}",published):
                date.fromisoformat("2000-"+published.replace("/","-"))  # 无年份的月日不强补年份
            elif date.fromisoformat(published) > checked:
                raise ValueError("核对日期早于来源发布日")
        key_url = source_key(url)
        if (parts.scheme!="https" or not parts.hostname or parts.username or parts.password
                or parts.fragment or parts.query or key_url in urls or not entry["facts"]
                or any(c in url for c in " \t\n()<>")):
            raise ValueError(("来源链接须唯一并去掉跟踪字段",url))
        urls.add(key_url)
        for fact in entry["facts"]:
            item = {k:entry[k] for k in COLUMNS[8:]}
            item.update(dict(zip(COLUMNS[:8],fact,strict=True)))
            key = item["id"]
            if not re.fullmatch("[a-z][a-z0-9_]{1,64}",key) or key in seen or item["basis"] not in KINDS:
                raise ValueError(("检查事实编号和证据类别",key))
            if item["basis"]=="版本公告" and not item["version"]:
                raise ValueError(("版本公告须标明版本",key))
            seen.add(key)
            val = item["value"]
            if type(val) not in (int,float,str) or (type(val)!=str and (not math.isfinite(val) or not item["unit"])):
                raise ValueError(("数值须为有限数并注明单位",key))
            for k in COLUMNS:
                if k=="value" and type(val)!=str:
                    continue
                if item[k] is None and k in ("published","author","version","unit"):
                    continue
                if not isinstance(item[k],str) or not item[k].strip() or "\n" in item[k]:
                    raise ValueError(("缺失或无效字段",key,k))
            sig=tuple(item[k] for k in ("url","subject","metric","condition"))
            if sig in signatures:
                raise ValueError(("同一来源和条件出现重复记录",key))
            signatures.add(sig)
            out.append(item)
    return sorted(out,key=lambda r:r["id"])


def requested():
    return verified_rows(json.loads(FILE.read_text(encoding="utf-8")))


def from_db(db):
    return [dict(zip(COLUMNS,r,strict=True)) for r in db.execute(
        "SELECT "+",".join(COLUMNS)+" FROM public_guide_facts ORDER BY id")]


def checked_facts(db, expected=None):
    records = from_db(db)
    if records != (requested() if expected is None else expected):
        raise ValueError("补充资料与数据库不一致，核对后运行 python tools/public_facts.py")
    return records


def append_facts(db, rows):
    """A conflict aborts the batch. Corrections require a separately reviewed change."""
    wanted = {r["id"]:r for r in rows}
    if not rows or len(wanted)!=len(rows):
        raise ValueError("批次为空或重复")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(CREATE)
        current = {r["id"]:r for r in from_db(db)}
        changes = [k for k,r in current.items() if wanted.get(k)!=r]
        if changes:
            raise ValueError(("原有记录被替换或缺失",changes[:3]))
        extra = [tuple(r[k] for k in COLUMNS) for r in rows if r["id"] not in current]
        db.executemany("INSERT INTO public_guide_facts ("+",".join(COLUMNS)+") VALUES ("
                       +",".join("?" for _ in COLUMNS)+")",extra)
        checked_facts(db, rows)
    return len(extra)


def render(rows):
    """Compact reader view. Every item links to the source that supports it."""
    lines = ["# 公开攻略补充", "",
             "先按玩法找记录，再点来源查看原文。版本取原公告，未标版本的攻略保留日期。"
             "推算只供比较，不能替代单图实测或当前服结算。"
             "出窍批次和地图条件见[金仙前速查](金仙前速查.md)。", ""]
    topics = {}
    for row in rows:
        topics.setdefault(row["topic"], []).append(row)
    for topic, items in sorted(topics.items()):
        lines += [f"## {topic}", "", "| 对象 | 项目 | 数值或规则 | 条件 | 证据 | 来源 |",
                  "|---|---|---|---|---|---|"]
        for r in sorted(items,key=lambda r:(r["subject"],r["basis"]=="条件推算",r["metric"])):
            label = " · ".join(filter(None,(r["author"],r["version"],r["published"]))) or r["title"]
            values = (r["subject"],r["metric"],str(r["value"])+(r["unit"] or ""),
                      r["condition"],r["basis"],f"[{label}]({r['url']})")
            lines.append("| "+" | ".join(x.replace("|",r"\|") for x in values)+" |")
        lines.append("")
    return "\n".join(lines)


if __name__=="__main__":
    uri=(ROOT/"凡人传说.sqlite3").as_uri()+"?mode=rw"
    conn=sqlite3.connect(uri,uri=True)
    try:
        rows=requested()
        added=append_facts(conn,rows)
        print(f"新增 {added} 条，已复核 {len(rows)} 条，来自 {len({r['url'] for r in rows})} 个原始页面")
    finally:
        conn.close()
