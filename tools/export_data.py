"""Export versioned, size-bounded JSON from the existing library."""
import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LIMIT = 60000
APK = "Android APK 1.1.6"
TOPICS = {
    "maps": ("map", "npc", "worldentry", "worldpower"),
    "combat": ("fight", "spell", "weapon", "secret", "damage"),
    "pets": ("pet",),
    "talismans": ("fu", "symbol", "talisman"),
    "exploration": ("explore", "travel", "chuxiao"),
    "alchemy": ("alchemy", "dan", "medicine"),
    "forging": ("forging", "qifurnace", "qidao", "mixer"),
    "skills": ("gongfa", "innertraining", "linggen"),
    "merit": ("gongcaodian", "threeworldshop"),
    "treasures": ("xuantiantreasure", "xuantantrial"),
    "buildings": ("building", "build", "gather", "lingzhen"),
    "artifacts": ("benming", "linghe", "lingzhen", "xuanjing", "lingsui"),
}


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"


def records(connection, query, params=()):
    return (dict(row) for row in connection.execute(query, params))


def topic_for(name):
    if "furnace" in name:
        return "forging" if "qifurnace" in name else "alchemy"
    for topic, words in TOPICS.items():
        if any(word in name for word in words):
            return topic
    return "other"


def export(check):
    expected = set()
    failures = []

    def write(path, value):
        expected.add(path)
        encoded = dump(value).encode()
        if len(encoded) > LIMIT:
            raise ValueError(f"Shard exceeds limit: {path}")
        target = DATA / path
        if check:
            if not target.exists() or target.read_bytes() != encoded:
                failures.append(path)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or target.read_bytes() != encoded:
                target.write_bytes(encoded)
        return path

    def shards(prefix, items):
        result = []
        batch, size = [], 3
        for row in items:
            cost = len(dump(row).encode())
            if batch and size + cost > LIMIT:
                result.append(write(f"{prefix}/{len(result)+1:03}.json", batch))
                batch, size = [], 3
            batch.append(row)
            size += cost
        if batch or not result:
            result.append(write(f"{prefix}/{len(result)+1:03}.json", batch))
        return result

    with sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        sources = list(records(db, "SELECT id,title,url,author,created,edited,version_status FROM guides ORDER BY id"))
        apk_metadata = dict(db.execute("SELECT key,value FROM metadata WHERE key LIKE 'apk_%'"))
        links = {}
        for row in records(db, "SELECT * FROM guide_assets ORDER BY guide_id,ordinal"):
            links.setdefault(row["file"], []).append(row)
        originals = list(records(db, "SELECT * FROM images ORDER BY id"))
        curated = ROOT / "research" / "reviewed.json"
        evidence = json.loads(curated.read_text(encoding="utf-8"))
        indexed_images = {item["id"]: item for item in originals}
        for row in evidence:
            original = indexed_images[row["source_image"]]
            row["original"] = original["file"]
            row["image_url"] = original["url"]
            row["sources"] = links.get(next((r[0] for r in db.execute("SELECT file FROM assets WHERE sha256=?", (original["sha256"],))), None), [])
            row["confidence"] = "高（图中文字抄录）；当前游戏适用性待核实"
        reviewed_ids = {row["source_image"] for row in evidence}
        for table in ("map_thresholds", "spirit_array"):
            reviewed_ids.update(row[0] for row in db.execute(f"SELECT DISTINCT source_image FROM {table}"))
        asset_by_hash = dict(db.execute("SELECT sha256,file FROM assets"))
        for item in originals:
            item["asset"] = asset_by_hash.get(item["sha256"])
            item["guide_references"] = links.get(item["asset"], [])
        reviewed_assets = {item["asset"] for item in originals if item["id"] in reviewed_ids and item["asset"]}
        images = []
        for item in records(db, "SELECT * FROM assets ORDER BY file"):
            item["guide_references"] = links.get(item["file"], [])
            item["review_status"] = "部分字段已核对" if item["file"] in reviewed_assets else "待逐图结构化复核"
            images.append(item)
        source_index = write("source_index.json", {"guides": sources, "apk": {"version": APK, "metadata": apk_metadata},
                            "numbered_images": shards("sources/numbered", originals),
                            "guide_images": shards("sources/images", images)})
        catalog = {}
        for table in records(db, "SELECT * FROM apk_catalog ORDER BY source_table"):
            name = table["table_name"]
            columns = list(records(db, f'PRAGMA table_info("{name}")'))
            rows = list(records(db, f'SELECT * FROM "{name}" ORDER BY rowid'))
            if len(rows) != table["row_count"]:
                raise ValueError(f"Catalog row count mismatch: {name}")
            topic = topic_for(table["source_table"])
            parts = shards(f"{topic}/{table['source_table']}", rows)
            catalog.setdefault(topic, []).append(dict(table, columns=columns, parts=parts))
        topics = {topic: write(f"{topic}/index.json", {
            "source": APK, "evidence_type": "APK已验证", "scope": "原始静态记录，分组用于导航，尚未逐表解释运行含义。",
            "table_catalog_parts": shards(f"{topic}/catalog", tables)}) for topic, tables in sorted(catalog.items())}
        map_query = """SELECT m.*,n._npcid AS npc_id,n._level AS npc_level,
                      e._Name AS realm_entry_name,p._Name AS prerequisite_name
                      FROM apk_tablemap m
                      LEFT JOIN apk_tablenpc n ON n._name=m._BossName
                      LEFT JOIN apk_tablethreeworldentry e ON e._MapID=m._ID2
                      LEFT JOIN apk_tablemap p ON p._ID=m._Preposition
                      ORDER BY m._ID,n._npcid"""
        # Name matches are candidates. Exact integer links are separately retained.
        joins = {
            "map_npc_name_candidates": shards("maps/map_npc_links", records(db, map_query)),
            "gate_npc_id": shards("maps/gate_npc_links", records(db, """SELECT g._ID AS gate_id,g._Name AS gate,n.*
                FROM apk_tablebigworldentry g LEFT JOIN apk_tablenpc n ON n._npcid=g._NPC ORDER BY g._ID""")),
        }
        for key, table in [("alchemy_items", "apk_tableelixirsformula"), ("forging_items", "apk_tableforgingformula"),
                           ("talisman_items", "apk_tablefuzhuan")]:
            joins[key] = shards(f"relations/{key}", records(db, f"""SELECT r.*,
                p._Name AS product_name, p._Desc AS product_description, a._Name AS ingredient1_name,
                b._Name AS ingredient2_name, c._Name AS ingredient3_name
                FROM {table} r LEFT JOIN apk_tableitem p ON p._ID=r._itemid
                LEFT JOIN apk_tableitem a ON a._ID=r._needitemid1
                LEFT JOIN apk_tableitem b ON b._ID=r._needitemid2
                LEFT JOIN apk_tableitem c ON c._ID=r._needitemid3
                ORDER BY r.rowid"""))
        joins["officers_map_id"] = shards("relations/officers_map_id", records(db, """
            SELECT o.*,p._name AS territory_name FROM apk_tablethreeworldofficer o
            LEFT JOIN apk_tablethreeworldpower p ON p._mapid1=o._mapid ORDER BY o.rowid"""))
        counts = Counter()
        for key, table in (("map_thresholds", "map_thresholds"), ("spirit_array", "spirit_array"),
                           ("buildings", "building_reference"), ("conflicts", "conflicts"),
                           ("apk_verified", "apk_verified"), ("rules", "logic_rules")):
            rows = list(records(db, f"SELECT * FROM {table} ORDER BY rowid"))
            counts[key] = len(rows)
            joins[key] = shards(f"verified/{key}", rows)
        joins["reviewed"] = shards("verified/reviewed", evidence)
        joins["pending_images"] = shards("quality/pending_images", ({"file": row["file"], "status": row["review_status"]} for row in images))
        audit = json.loads((ROOT / "research/external.json").read_text(encoding="utf-8"))
        joins["external"] = write("sources/external.json", audit)
        joins["combat_evidence"] = write("combat/model_evidence.json",
            json.loads((ROOT / "research/combat_evidence.json").read_text(encoding="utf-8")))
        joins["exploration_samples"] = write("exploration/samples.json",
            json.loads((ROOT / "research/exploration_samples.json").read_text(encoding="utf-8")))
        quality = write("data_quality.json", {
            "guides": len(sources), "guide_images": len(images),
            "images_fully_structured": 0, "images_partially_reviewed": len(reviewed_assets),
            "images_pending_full_review": len(images),
            "new_reviewed_records": len(evidence), "reused_records": dict(counts),
            "apk_tables": sum(map(len, catalog.values())),
            "apk_rows": sum(t["row_count"] for ts in catalog.values() for t in ts),
            "apk_tables_semantically_reviewed": None,
            "missing": ["守关阵容、各波血防、攻击类型", "当前版本暴击闪避转换及技能结算顺序", "出窍完整掉率"],
            "conflicts": joins["conflicts"], "qualification": "全量导出不等于完成语义审核。OCR 不计入结构化完成率。",
        })
        with (ROOT / "凡人传说.sqlite3").open("rb") as stream:
            db_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        write("latest.json", {"schema_version": 1, "database_sha256": db_hash, "max_file_bytes": LIMIT,
                              "topics": topics, "sources": source_index, "quality": quality, "indexes": joins,
                              "combat_model": "research/战斗验证.md"})
    stale = sorted(p.relative_to(DATA).as_posix() for p in DATA.rglob("*.json")
                   if p.relative_to(DATA).as_posix() not in expected)
    if stale or failures:
        raise SystemExit(f"Stale or changed generated files: {(stale + failures)[:20]}")
    print(f"{len(expected)} JSON files {'verified' if check else 'exported'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    export(parser.parse_args().check)
