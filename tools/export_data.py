"""Export versioned, size-bounded JSON from the existing library."""
import argparse
import hashlib
import json
import re
import sqlite3
from inner_training import catalog as inner_catalog
from apk_relations import audit as relation_audit, building_matches
from exploration_yield import batches as exploration_batches, summarize as exploration_summary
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
        image_tables = []
        core_tables = json.loads((ROOT / "research/core_verified.json").read_text(encoding="utf-8"))
        round_four_tables = json.loads((ROOT / "research/round4_images.json").read_text(encoding="utf-8"))
        for filename in ("image_tables.json", "pet_tables.json", "proficiency_table.json", "officer_tables.json",
                         "treasure_tables.json", "wine_table.json"):
            parsed = json.loads((ROOT / "research" / filename).read_text(encoding="utf-8"))
            image_tables.extend(parsed if isinstance(parsed, list) else [parsed])
        inner_review = json.loads((ROOT / "research/inner_training.json").read_text(encoding="utf-8"))
        image_tables.append(inner_review)
        earlier_image_tables = list(image_tables)
        image_tables.extend(core_tables)
        image_tables.extend(round_four_tables)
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
        reviewed_ids.update(row["source_image"] for row in image_tables)
        for table in ("map_thresholds", "spirit_array"):
            reviewed_ids.update(row[0] for row in db.execute(f"SELECT DISTINCT source_image FROM {table}"))
        asset_by_hash = dict(db.execute("SELECT sha256,file FROM assets"))
        for item in originals:
            item["asset"] = asset_by_hash.get(item["sha256"])
            item["guide_references"] = links.get(item["asset"], [])
        reviewed_assets = {item["asset"] for item in originals if item["id"] in reviewed_ids and item["asset"]}
        reviewed_tables = {}
        def count_fields(value):
            if isinstance(value, dict):
                return sum(count_fields(v) for v in value.values())
            if isinstance(value, list):
                return sum(count_fields(v) for v in value)
            return int(value is not None)
        for table in image_tables:
            original = indexed_images[table["source_image"]]
            payload = {k:v for k,v in table.items() if k not in
                       ("source_image","title","review","image_review","scope","unresolved_regions","units")}
            table["verified_field_count"] = count_fields(payload)
            table["original"] = original["file"]
            table["image_url"] = original["url"]
            table["guide_references"] = links.get(original["asset"], [])
            table["image_validation"] = "目视核对原图"
            if original["asset"]:
                reviewed_tables[original["asset"]] = table
        full_assets = {file for file, table in reviewed_tables.items() if table.get("review") == "完整结构化"}
        images = []
        for item in records(db, "SELECT * FROM assets ORDER BY file"):
            item["guide_references"] = links.get(item["file"], [])
            table = reviewed_tables.get(item["file"], {})
            item["review_status"] = ("完整结构化" if item["file"] in full_assets else
                                     "部分字段已核对" if item["file"] in reviewed_assets else "待逐图结构化复核")
            item["new_verified_field_count"] = table.get("verified_field_count", 0)
            item["image_validation"] = table.get("image_validation", "核对范围见对应原数据记录" if item["file"] in reviewed_assets else "未逐图核对")
            item["unresolved_regions"] = table.get("unresolved_regions", ["剩余字段待逐项核对"] if item["file"] in reviewed_assets else ["整图待核对"])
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
        talismans = []
        for row in records(db, """SELECT f._ID AS formula_id,f._quality AS quality,f._Time AS craft_time_raw,
                f._Mo AS ink,f._Difficult AS difficulty_raw,i._ID AS item_id,i._Name AS name,i._Desc AS description
                FROM apk_tablefuzhuan f JOIN apk_tableitem i ON i._ID=f._itemid ORDER BY f._ID"""):
            match = re.search(r"一年时间内加持自身(攻击|防御|生命|血量|闪避|速度|暴击|[金木水火土雷]抗)(\d+)点", row["description"])
            if match:
                row.update(stat="生命" if match[1] == "血量" else match[1], points=int(match[2]), duration_game_years=1,
                           applies_to_pvp=False if "PVP的功能无效果" in row["description"] else None,
                           source=APK)
            talismans.append(row)
        joins["talisman_stat_buffs"] = shards("talismans/stat_buffs", talismans)
        pills = []
        for row in records(db, """SELECT f.*,i._ID AS item_id,i._Name AS name,i._Desc AS description,
                    a._Name AS mat1,b._Name AS mat2,c._Name AS mat3
                FROM apk_tableelixirsformula f JOIN apk_tableitem i ON i._ID=f._itemid
                JOIN apk_tableitem a ON a._ID=f._needitemid1 JOIN apk_tableitem b ON b._ID=f._needitemid2
                JOIN apk_tableitem c ON c._ID=f._needitemid3
                WHERE i._Name IN ('一品洗髓丹','二品洗髓丹','三品洗髓丹','四品洗髓丹','五品洗髓丹','六品洗髓丹',
                                  '一品浑天丹','二品浑天丹','三品浑天丹','四品浑天丹','五品浑天丹','六品浑天丹')
                ORDER BY i._ID"""):
            gain = re.search(r"永久增加(\d+)点(攻击|防御).*?超过(\d+)颗",row["description"])
            if gain:
                pills.append({"item_id": row["item_id"], "name": row["name"], "points": int(gain[1]),
                              "stat": gain[2], "safe_use_count": int(gain[3]), "source": APK,
                              "craft_time_raw": row["_Time"], "ingredients": {
                                  row[f"mat{i}"]: row[f"_needitemnum{i}"] for i in (1,2,3)}})
        joins["pill_decisions"] = shards("alchemy/decisions", pills)
        treasure_table = next(row for row in image_tables if row["source_image"] == 11)
        pill_xp = {}
        for row in records(db, "SELECT _ID,_Desc FROM apk_tableitem WHERE _ID BETWEEN 25 AND 33 ORDER BY _ID"):
            pill_xp[row["_ID"]-24] = int(re.fullmatch(r"增加(\d+)点修为", row["_Desc"])[1])
        joins["treasure_decisions"] = write("treasures/decisions.json", {"levels": treasure_table["common_levels"],
            "pill_xp": pill_xp, "level_costs_source_image": 11, "pill_xp_source": APK,
            "compass_cost_apk_raw": db.execute("SELECT _Get FROM apk_tablexuantiantreasure WHERE _Item=1963").fetchone()[0],
            "compass_need_apk_raw": db.execute("SELECT _Need FROM apk_tablexuantiantreasure WHERE _Item=1963").fetchone()[0],
            "compass_unlock_note": "3.2攻略为散仙1；早期APK _Need 原值保留，不能直接套为当前入口解锁",
            "compass_source": "https://www.taptap.cn/moment/676554726136876456"})
        joins["officers_map_id"] = shards("relations/officers_map_id", records(db, """
            SELECT o.*,p._name AS territory_name FROM apk_tablethreeworldofficer o
            LEFT JOIN apk_tablethreeworldpower p ON p._mapid1=o._mapid ORDER BY o.rowid"""))
        merit_rows = []
        for row in records(db, """SELECT * FROM apk_tablethreeworldgongcaodian WHERE _Npcs<>'' ORDER BY _TaskID"""):
            npc_ids = [int(value) for value in row["_Npcs"].split(";") if value.isdecimal()]
            distinct_ids = sorted(set(npc_ids))
            placeholders = ",".join("?" for _ in distinct_ids)
            npcs = list(records(db,
                f"SELECT _npcid,_name,_level FROM apk_tablenpc WHERE _npcid IN ({placeholders}) ORDER BY _npcid",
                distinct_ids))
            merit_rows.append({"task_id": row["_TaskID"], "title": row["_Title"], "merit": row["_Merit"],
                               "description": row["_Desc"], "npc_id_slots": npc_ids, "npc_candidates": npcs,
                               "source": APK, "scope": "模板引用槽位，槽位重复不能当作已证实的出场次数"})
        joins["merit_npc_references"] = shards("merit/npc_references", merit_rows)
        counts = Counter()
        for key, table in (("map_thresholds", "map_thresholds"), ("spirit_array", "spirit_array"),
                           ("buildings", "building_reference"), ("conflicts", "conflicts"),
                           ("apk_verified", "apk_verified"), ("rules", "logic_rules")):
            rows = list(records(db, f"SELECT * FROM {table} ORDER BY rowid"))
            counts[key] = len(rows)
            joins[key] = shards(f"verified/{key}", rows)
        joins["reviewed"] = shards("verified/reviewed", evidence)
        joins["image_tables"] = shards("verified/image_tables", image_tables)
        joins["inner_training"] = shards("skills/inner_training", inner_catalog(db))
        core_review = json.loads((ROOT / "research/core_review.json").read_text(encoding="utf-8"))
        core = []
        for index, topic in enumerate(core_review, 1):
            original = indexed_images[index]
            table = reviewed_tables.get(original["asset"], {})
            complete = original["asset"] in full_assets
            core.append({"source_image": index, "topic": topic, "original": original["file"],
                         "image_url": original["url"], "guide_references": original["guide_references"],
                         "sha256": original["sha256"], "version": None,
                         "confidence": "整图目视抄录，版本适用性待核实" if complete else "未核对的字段没有数据置信度",
                         "status": "完整结构化" if complete else "部分字段已核对" if index in reviewed_ids else "缩略图已判读主题",
                         "verified_field_count": table.get("verified_field_count", 0),
                         "units": table.get("units"),
                         "checked_region": table.get("image_review", "已有核对记录" if index in reviewed_ids else "缩略图版式与主题"),
                         "unchecked_regions": table.get("unresolved_regions", [] if complete else ["原尺寸数值及脚注待逐格确认"])})
        joins["core_image_review"] = shards("quality/core_images", core)
        joins["building_image_crosscheck"] = shards("buildings/image_apk_crosscheck", building_matches(db, image_tables))
        pet_table = next(row for row in image_tables if row["source_image"] == 41)
        pet_review = []
        for item in pet_table["records"]:
            matches = list(records(db, """SELECT _ID,_Name,_Word1,_Effect1,_Chance,_Xing
                FROM apk_tablepetdecision WHERE _Name=? ORDER BY _Xing,_ID""", (item["name"],)))
            pet_review.append({"image": item, "source_image": 41, "apk_candidates": matches,
                               "units": "原图百分数与APK原始编码分别保留，换算待逐技能确认"})
        joins["pet_technique_comparison"] = shards("pets/technique_comparison", pet_review)
        joins["liquid_conversion"] = shards("exploration/liquid_conversion", records(db, """
            SELECT i._Name AS name,e._ID AS item_id,e._Number AS liquid,e._Type AS type_code
            FROM apk_tablelingyeexchange e JOIN apk_tableitem i ON i._ID=e._ID ORDER BY e._ID"""))
        joins["pending_images"] = shards("quality/pending_images", ({"file": row["file"], "status": row["review_status"]} for row in images if row["file"] not in full_assets))
        audit = json.loads((ROOT / "research/external.json").read_text(encoding="utf-8"))
        joins["external"] = write("sources/external.json", audit)
        joins["combat_evidence"] = write("combat/model_evidence.json",
            json.loads((ROOT / "research/combat_evidence.json").read_text(encoding="utf-8")))
        exploration = json.loads((ROOT / "research/exploration_samples.json").read_text(encoding="utf-8"))
        joins["exploration_samples"] = write("exploration/samples.json", exploration)
        joins["exploration_summary"] = shards("exploration/observed_yield",
            ({"map": name, **summary} for name, summary in exploration_summary(exploration_batches(exploration), 336).items()))
        semantic_audit = json.loads((ROOT / "research/apk_audit.json").read_text(encoding="utf-8"))
        joins["apk_audit"] = write("sources/apk_audit.json", semantic_audit)
        relation_report = relation_audit(db)
        joins["apk_relation_checks"] = write("sources/apk_relation_checks.json", relation_report)
        path_by_table = {table["table_name"]: table["parts"] for tables in catalog.values() for table in tables}
        curated_domains = {
            "exploration": ("tabletravelmap", "tablemapexploreevent1", "tablemapexploreevent2",
                            "tablemapexploreevent3", "tablethreeworldtourmonster"),
            "alchemy": ("tableelixirsformula",),
            "buildings": ("tableherbalgarden", "tabledaotongroom", "tabletuiyanroom"),
            "skills": ("tableinnertraining", "tablelevel"),
            "talismans": ("tablefuzhuan",),
        }
        joins["apk_domain_navigation"] = write("sources/domain_navigation.json", {
            domain: {table: path_by_table["apk_" + table] for table in tables}
            for domain, tables in curated_domains.items()})
        quality = write("data_quality.json", {
            "guides": len(sources), "guide_images": len(images),
            "images_fully_structured": len(full_assets), "images_partially_reviewed": len(reviewed_assets - full_assets),
            "images_pending_full_review": len(images) - len(full_assets),
            "round_2_image_tables": len(earlier_image_tables),
            "round_2_image_fields": sum(row["verified_field_count"] for row in earlier_image_tables),
            "round_3_core_images_triaged": len(core),
            "round_3_core_images_fully_structured": sum(
                row.get("review") == "完整结构化" for row in earlier_image_tables + core_tables),
            "round_3_newly_structured_images": sum(row["review"] == "完整结构化" for row in core_tables),
            "round_3_transcribed_image_records": sum(len(row["records"]) for row in core_tables),
            "round_3_reused_image_records": sum(row.get("reused_existing_records", 0) for row in core_tables),
            "round_3_transcribed_image_fields": sum(row["verified_field_count"] for row in core_tables),
            "round_3_new_exploration_batches": len(exploration["additional_batches"]),
            "round_3_new_exploration_material_totals": sum(len(batch["totals"]) for batch in exploration["additional_batches"]),
            "round_3_talisman_stat_buffs": sum("stat" in row for row in talismans),
            "round_4_core_images_fully_structured": sum(row["status"] == "完整结构化" for row in core),
            "round_4_newly_structured_images": sum(row["review"] == "完整结构化" for row in round_four_tables),
            "round_4_new_image_records": sum(len(row["records"]) for row in round_four_tables),
            "round_4_pill_decision_rows": len(pills),
            "new_reviewed_records": len(evidence), "reused_records": dict(counts),
            "apk_tables": sum(map(len, catalog.values())),
            "apk_rows": sum(t["row_count"] for ts in catalog.values() for t in ts),
            "apk_tables_semantically_reviewed": len(semantic_audit["reviewed_tables"]),
            "apk_schema_tables_screened": relation_report["apk_schema_tables_scanned"],
            "apk_semantic_review_scope": "至少有已确认含义或关系的关键字段，详见核查清单",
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
