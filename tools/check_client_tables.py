"""Reconcile a provided decoded table directory against SQL and game field references.

No game installation needed for a normal export. To repeat the initial offline audit,
provide authorized local .bin files and the JSON produced by Read-TableUsage.ps1.
Public evidence contains schema, consumers and hashes only.
"""
import argparse
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import struct

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "research/client_table_checks.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inspect_header(payload):
    stream = io.BytesIO(payload)
    def read(fmt):
        return struct.unpack("<"+fmt,stream.read(struct.calcsize("<"+fmt)))[0]

    def identifier():
        size = 0
        for shift in range(0,35,7):
            b = read("B")
            size += (b & 127) << shift
            if b<128:
                return stream.read(size).decode("utf8")
        raise ValueError("Invalid column name length")

    columns = [(identifier(),read("H")) for _ in range(read("H"))]
    count = read("I")
    if read("I") != len(columns) or not columns or any(t not in range(1,6) for n,t in columns):
        raise ValueError("Inconsistent static table schema")
    return columns, count, stream.tell()


def sql_names(names):
    used = set()
    for name in names:
        candidate, i = name, 1
        while candidate.lower() in used:
            i += 1
            candidate = f"{name}_{i}"
        used.add(candidate.lower())
        yield candidate


def encoded_rows(rows, types):
    # Re-encode SQL values, independent of the original value reader.
    data = bytearray()
    for row in rows:
        for code, value in zip(types,row,strict=True):
            if code == 5:
                if not isinstance(value,str):
                    raise ValueError("Expected a string field")
                raw = value.encode("utf8")
                length = len(raw)
                while length >= 128:
                    data.append(128 | (length & 127))
                    length >>= 7
                data.append(length)
                data.extend(raw)
            else:
                if code not in (1,2,3,4) or isinstance(value,float):
                    raise ValueError("Invalid integer")
                data.extend(int(value).to_bytes(1<<(code-1),"little",signed=False))
    return bytes(data)


def sql_data(db, table, names, codes):
    if not re.fullmatch(r"table[a-z0-9_]+",table):
        raise ValueError(("Invalid table",table))
    cur = db.execute(f'SELECT * FROM "apk_{table}" ORDER BY rowid')
    if [r[0] for r in cur.description] != list(sql_names(names)):
        raise ValueError(("Unexpected SQL column order",table))
    return encoded_rows(cur,codes)


def read_refs(usage):
    fields = {k.lower():v for k,v in usage["fields"].items()}
    readers = defaultdict(lambda:defaultdict(set))
    for m in usage["methods"]:
        for field in m["reads"]:
            owner, col = field.split(".",1)
            readers[owner.lower()][col].add(m["method"])
    return fields,readers


def compare(db, decoded, usage, client):
    fields, readers = read_refs(usage)
    if usage["sha256"].lower()!=client["managed_game_sha256"]:
        raise ValueError("Unexpected client version")
    tables = dict(db.execute("SELECT source_table,row_count FROM apk_catalog ORDER BY source_table"))
    if set(p.stem for p in decoded.glob("*.bin"))!=tables.keys():
        raise ValueError("Decoded file inventory differs from SQL")
    out=[]
    for name,count in tables.items():
        data = (decoded/(name+".bin")).read_bytes()
        columns,n,offset = inspect_header(data)
        names = [k for k,v in columns]
        codes = [v for k,v in columns]
        extra = ["all","cache"] if name=="tablehuangyuofficer" else []
        if n!=count or fields[name]!=names+extra:
            raise ValueError(("Managed field or row mismatch",name))
        if sql_data(db,name,names,codes)!=data[offset:]:
            raise ValueError(("Content differs from supplied table",name))
        consumers = {k:sorted(readers[name][k]) for k in names if readers[name][k]}
        out.append(dict(name=name, rows=n, columns=names, codes=codes, readers=consumers,
                        payload_sha256=digest(data),values_sha256=digest(data[offset:])))
    return dict(apk_sha256=client["apk_sha256"], managed_game_sha256=client["managed_game_sha256"],
                scope="仅对本地已解出的静态表逐字段、逐值重新编码比对。直接读或取地址的调用只说明客户端引用关系。无直接引用并不等于未使用。方法同名重载合并。", tables=out)


def verify(db, evidence, client):
    for key in ("apk_sha256","managed_game_sha256"):
        if evidence[key]!=client[key]:
            raise ValueError(("Client audit mismatch",key))
    inventory = dict(db.execute("SELECT source_table,row_count FROM apk_catalog"))
    rows=[]
    for record in evidence["tables"]:
        table = record["name"]
        names = record["columns"]
        if inventory.pop(table,None)!=record["rows"] or not set(record["readers"])<=set(names):
            raise ValueError(("Bad table audit",table))
        if digest(sql_data(db,table,names,record["codes"]))!=record["values_sha256"]:
            raise ValueError(("Recheck upstream SQL changes",table))
        rows.append({**record,"sqlite_columns":list(sql_names(names))})
    if inventory:
        raise ValueError(("Unverified client tables",sorted(inventory)))
    return rows


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("decoded",type=Path)
    ap.add_argument("usage",type=Path)
    args=ap.parse_args()
    game=json.loads((ROOT/"research/client_numeric.json").read_text(encoding="utf8"))
    with sqlite3.connect((ROOT/"凡人传说.sqlite3").as_uri()+"?mode=ro",uri=True) as db:
        report=compare(db,args.decoded,json.loads(args.usage.read_text(encoding="utf-8-sig")),game)
        checked=verify(db,report,game)
    EVIDENCE.write_bytes((json.dumps(report,ensure_ascii=False,indent=1)+"\n").encode())
    print(len(checked),"tables,",sum(r["rows"]*len(r["columns"]) for r in checked),"cells verified")
