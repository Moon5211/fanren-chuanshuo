"""Export versioned, size-bounded JSON from the existing library."""
import argparse
import hashlib
import json
import re
import sqlite3
from inner_training import catalog as inner_catalog
from apk_relations import audit as relation_audit, building_matches
from exploration_yield import batches as exploration_batches, summarize as exploration_summary
from decision_data import assemble, world_records
from guard_linkage import add_guard_links, merit_routes
from furnace_links import furnace_links
from loot_linkage import build_loot
from client_values import client_values
from check_client_tables import verify as verify_client_tables, EVIDENCE as CLIENT_TABLE_CHECKS
from gear_links import build_gear_links
from reforge import attach_runes
from ascend_links import build_ascend_links
from pet_links import build_pet_links
from sect_links import build_sect_links
from sword_links import build_sword_links, sword_fitness_rows
from pre_jinxian import build_pre_jinxian
from gear_gate import build_gear_gates
from treasure_budget import build_treasure_steps
from heart_routes import build_heart_routes, attach_heart_sources
from underworld_links import build_underworld_links
from tour_links import build_tour_links
from hermit_links import build_hermit_links
from residence_links import build_residence_links
from ruin_links import build_ruin_links
from scholar_links import build_scholar_links
from divine_links import build_divine_links
from frontier_links import build_frontier_links
from xuantian_links import build_xuantian_links
from path_links import build_path_links
from vocation_links import build_vocation_links
from fate_links import build_fate_links
from clan_links import build_clan_links
from destiny_links import build_destiny_links
from legacy_links import build_legacy_links
from relic_links import build_relic_links
from ancient_links import build_ancient_links
from discovery import build_lookup, material_use
from progression import craft_catalog, rank_costs, presets
from combat_validation import apk_damage_catalog
from round5_maps import map_indexes, REVIEWED_TABLES as MAP_AUDIT
from round5_tables import REVIEWED_TABLES as TABLE_AUDIT
from collections import Counter
from pathlib import Path
from public_facts import checked_facts, render as render_public
from yield_estimates import build as build_yield_estimates
from skill_time_evidence import build as build_skill_times

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LIMIT = 60000
# Raw sequences, even when consistent, have no demonstrated gameplay effect.
STRUCTURE_ONLY = {
    "tableshenshipoint":"单列连续编号。当前无直接读取证据，无法从此表确认效果或定价。"
}
STRUCTURE_ONLY.update({
    "tabledemonbasematrix":"名称相符的阵灵说明不能证明阵表数值与生效幅度的对应关系。",
    "tableyuanchunlundao":"编号与次数递增，尚不能证实绑定条件和周期。",
    "tableyaochiflowerupgrade":"瑶池玄衍图中一品及1/50对应品级与收集数，无法验证品阶与升级等级组合。",
    "tablexuanhuangmudian":"一级母殿图显示升级需70玄黄母气，未绑定旧包编号或产出。"
})
APK = "Android APK 1.1.6"
LEGACY_UNITS = {
    11:"液耗按滴，丹药按颗，卷册按本，等级与境界分开，倍率按原列。",
    17:"塔层与周期为层，灵石和道具为数量，抗性按属性名称。",
    33:"成本和整本收益为熟练度点，价格为灵石，阅读时长为小时。",
    40:"未带后缀的属性为点，pct 为百分数，per_level 为每级。",
    41:"属性为点，pct 为百分数，书价为上品灵石，等级按原图。",
    49:"持续时间为游戏年，修速与各属性为点，材料为个，熟练度为点。"}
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

    placements = {}

    def shards(prefix, items):
        result = []
        batch, size = [], 3
        for row in items:
            cost = len(dump(row).encode())
            if batch and size + cost > LIMIT:
                result.append(write(f"{prefix}/{len(result)+1:03}.json", batch))
                batch, size = [], 3
            if prefix.startswith(("verified/image_tables","decision/","combat/effects","lookup/by_name",
                                  "skills/inner_training","talismans/stat_buffs","exploration/liquid_conversion",
                                  "maps/ruin_sites","verified/additional_images")):
                placements[id(row)] = f"{prefix}/{len(result)+1:03}.json"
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
        previous_full = {t["source_image"] for t in image_tables if t.get("review") == "完整结构化"}
        fifth = [row for file in ("round5_tables.json", "round5_maps.json")
                 for row in json.loads((ROOT / "research" / file).read_text(encoding="utf-8"))]
        new_ids = {row["source_image"] for row in fifth}
        if len(new_ids) != len(fifth) or new_ids & previous_full:
            raise ValueError("Repeated primary review")
        image_tables.extend(fifth)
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
            if table["source_image"] in new_ids and "records" in payload and table in fifth:
                if table.get("source_sha256", original["sha256"]) != original["sha256"]:
                    raise ValueError(("Review references another image", table["source_image"]))
                if table.get("review") == "完整结构化" and (not table.get("records") or
                        not table.get("image_review") or table.get("unresolved_regions") != []):
                    raise ValueError(("Incomplete review", table["source_image"]))
                payload = [{k:v for k,v in r.items() if k not in ("image_box","image_boxes","row","ordinal")}
                           for r in table["records"]]
            table["verified_field_count"] = count_fields(payload)
            table["original"] = original["file"]
            table["image_url"] = original["url"]
            table["guide_references"] = links.get(original["asset"], [])
            table["image_validation"] = "目视核对原图"
            if original["asset"]:
                reviewed_tables[original["asset"]] = table
        extra = []
        duplicates = json.loads((ROOT/"research/round5_duplicate_proof.json").read_text(encoding="utf-8"))
        fragments = []
        hashes = dict(db.execute("SELECT file,sha256 FROM assets"))
        previous_files = sorted((ROOT/"research").glob("round5_extra_*.json"))
        current_files = [ROOT/"research/queue_evidence.json", *sorted((ROOT/"research").glob("evidence7_*.json"))]
        next_files = sorted((ROOT/"research").glob("evidence8_*.json"))
        rune_path = ROOT/"research/qiwen_panels.json"
        rune_panels = json.loads(rune_path.read_text(encoding="utf-8"))
        previous_extra, current_extra, new_extra = [], [], []
        cross_checks = []
        field_source, field_rows = None, []
        for file in [*previous_files, *current_files, *next_files, rune_path]:
            pages = (rune_panels if file==rune_path else json.loads(file.read_text(encoding="utf-8")))
            for t in pages:
                target = t["file"]
                if file==rune_path and t.get("evidence_ref"):
                    if target not in reviewed_tables or t["review"]!="补充核对":
                        raise ValueError(("器纹补充记录须引用已审图",target))
                    continue
                if target in reviewed_tables or t["sha256"] != hashes[target] or not links.get(target):
                    raise ValueError(("Duplicate or unknown image", target))
                if t.get("guide_id") and str(t["guide_id"]) not in {str(r["guide_id"]) for r in links[target]}:
                    raise ValueError(("Wrong guide",target))
                relation, = [r for r in links[target] if str(r["guide_id"])==str(t["guide_id"]) and
                             r["ordinal"]==t.get("ordinal",r["ordinal"])]
                if t.setdefault("image_url",relation["source_url"])!=relation["source_url"]:
                    raise ValueError(("Source link mismatch",target))
                t.setdefault("ordinal",relation["ordinal"])
                if t.get("review")=="完整结构化" and (not t["records"] or not t["image_review"] or t["unresolved_regions"]):
                    raise ValueError(("Incomplete secondary review",target))
                # The second transcript is evidence of agreement or conflict, not a second sample.
                if str(t["guide_id"])=="406784100133766389" and t["ordinal"]==2:
                    field_source, field_rows = t, t["records"]
                if "canonical_review" in t:
                    ref = t["canonical_review"]
                    original = indexed_images[ref["source_image"]]
                    duplicates.append(dict(file=target,canonical=original["file"],canonical_asset=original["asset"],
                                           source_image=ref["source_image"],sha256=t["sha256"],
                                           canonical_sha256=original["sha256"], evidence=ref["evidence"],
                                           source_post=t["source_post"], reference_scope="image_cross_checks"))
                    if len(dump(t).encode())>LIMIT-16:
                        t["record_count"]=len(t["records"])
                        t["record_parts"]=shards(f"verified/cross_{Path(target).stem}",t.pop("records"))
                    cross_checks.append(t)
                    continue
                # A cropped panel proves only the cited fields, not a second set of observations.
                if len(t["records"])==1 and ("sha256_of_selection" in t["records"][0] or
                                             "reference_ordinal" in t["records"][0]):
                    fragments.append(t)
                    continue
                t["verified_field_count"]=count_fields(t["records"])
                t["image_validation"]=t["image_review"]
                if len(dump(t).encode())>LIMIT-16:
                    t["record_count"]=len(t["records"])
                    t["record_parts"]=shards(f"verified/extra_{Path(target).stem}",t.pop("records"))
                reviewed_tables[target]=t
                reviewed_assets.add(target)
                extra.append(t)
                if file==rune_path:
                    continue
                group = new_extra if file in next_files else current_extra if file in current_files else previous_extra
                group.append(t)
        full_assets = {file for file, table in reviewed_tables.items() if table.get("review") == "完整结构化"}
        if not field_source or len(field_rows)!=345:
            raise ValueError("仙界攻略第2图缺少灵地位置")
        for t in fragments:
            selection = t["records"][0]
            n = selection.get("source_image")
            if n is None:
                ref, = [r for r in extra if r["guide_id"]==t["guide_id"] and
                        r["ordinal"]==selection["reference_ordinal"]]
                if not set(selection["fields"]).issubset(ref["records"][0]):
                    raise ValueError(("Unknown fields",t["file"]))
                original = dict(ref,asset=ref["file"])
            else:
                original = indexed_images[n]
            duplicates.append(dict(file=t["file"],canonical=original["file"],canonical_asset=original["asset"],
                                   source_image=n,sha256=t["sha256"],canonical_sha256=original["sha256"],
                                   evidence=t["image_review"],reference_scope=selection,source_post=t["source_post"]))
        def variants_for(batch):
            return [row for proof in sorted((ROOT/"research").glob(f"variants{batch}_*.json"))
                    for row in json.loads(proof.read_text(encoding="utf8"))]
        previous_variants, new_variants = variants_for(7), variants_for(8)
        high_res = previous_variants + new_variants
        if len({v["file"] for v in high_res})!=len(high_res):
            raise ValueError("Duplicate high resolution review")
        for review in high_res:
            if (type(review["equivalent"]) is not bool or not review.get("evidence")
                    or not isinstance(review["corrections"],list) or
                    hashes.get(review["file"])!=review["sha256"] or
                    indexed_images[review["source_image"]]["sha256"]!=review["canonical_sha256"]):
                raise ValueError(("Missing evidence",review["file"]))
            selection = review.get("selection_equivalent",False)
            if type(selection) is not bool or (selection and review["equivalent"]):
                raise ValueError(("Ambiguous selection",review["file"]))
            if review["equivalent"] or selection:
                link = {k:review[k] for k in ("file","canonical","canonical_asset","source_image",
                                               "sha256","canonical_sha256","evidence")}
                if selection:
                    ref = review["reference_scope"]
                    if (ref["source_image"]!=review["source_image"] or not ref["fields"] or
                            ref["record_path"]!="research/core_verified.json" or review["corrections"]):
                        raise ValueError(("Ambiguous chart selection",review["file"]))
                    chart, = [r for r in core_tables if r["source_image"]==ref["source_image"]]
                    subset = [{k:r[k] for k in ref["fields"]} for r in chart[ref["group"]]]
                    raw = json.dumps(subset,sort_keys=True,ensure_ascii=False,separators=(",",":"))
                    if (not subset or len(subset)!=ref["row_count"] or
                            hashlib.sha256(raw.encode()).hexdigest()!=ref["sha256_of_selection"]):
                        raise ValueError(("Changed chart selection",review["file"]))
                    link["reference_scope"] = ref
                duplicates.append(link)
        linked = {p["file"]: p for p in duplicates}
        if len(linked)!=len(duplicates):
            raise ValueError("Multiple references to the same asset")
        for p in duplicates:
            original = (indexed_images[p["source_image"]] if p["source_image"] is not None else
                        dict(reviewed_tables[p["canonical"]],asset=p["canonical"]))
            if not (p["file"] not in reviewed_tables and hashes[p["file"]]==p["sha256"] and
                    p["canonical_asset"]==original["asset"] and original["sha256"]==p["canonical_sha256"]
                    and original["asset"] in full_assets and p["canonical"]==original["file"] and p["evidence"]):
                raise ValueError(("Invalid image equivalence",p["file"]))
        effects = list(apk_damage_catalog(db))
        gear_sections,gear_audit=build_gear_links(db,effects)
        attach_runes(gear_sections,rune_panels,reviewed_tables)
        for r in gear_sections["gear_condition_evidence"]:
            if r["file"] in full_assets:
                table=reviewed_tables[r["file"]]
                if (table.get("related_section") and table.get("apk_check",{}).get("_ID")==r["id"]
                        and [v["item_id"] for v in table["records"]]==[r["previous_item_id"],r["item_id"]]
                        and all(table["conditions"][k]==r[k] for k in ("mixer_name","furnace_name"))):
                    r["full_review"]="additional_images"
                    continue
            if r["file"] in reviewed_tables or r["file"] in linked:
                raise ValueError(("Merge overlapping refinement image evidence",r["file"]))
            fields=("previous_name","target_name","previous_realm","wear_realm","mixer_name","furnace_name")
            reviewed_assets.add(r["file"])
            reviewed_tables[r["file"]]=dict(verified_field_count=sum(bool(r[k]) for k in fields),
                image_validation="已核前后物品名、佩用境界、炼器师、炉名。像素范围见 gear_condition_evidence。",
                unresolved_regions=["其余属性、材料、精炼结果及其他界面区域"])
        images = []
        for item in records(db, "SELECT * FROM assets ORDER BY file"):
            item["guide_references"] = links.get(item["file"], [])
            table = reviewed_tables.get(item["file"], {})
            item["review_status"] = ("完整结构化" if item["file"] in full_assets else
                                     "部分字段已核对" if item["file"] in reviewed_assets else "待逐图结构化复核")
            item["new_verified_field_count"] = table.get("verified_field_count", 0)
            item["image_validation"] = table.get("image_validation", "核对范围见对应原数据记录" if item["file"] in reviewed_assets else "未逐图核对")
            item["unresolved_regions"] = table.get("unresolved_regions", ["剩余字段待逐项核对"] if item["file"] in reviewed_assets else ["整图待核对"])
            if item["file"] in linked:
                link=linked[item["file"]]
                item.update(review_status="同内容复核引用",canonical=link["canonical"],
                            image_validation=link["evidence"],unresolved_regions=[])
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
        treasure_table = next(row for row in image_tables if row["source_image"] == 11)
        pill_xp = {}
        for row in records(db, "SELECT _ID,_Desc FROM apk_tableitem WHERE _ID BETWEEN 25 AND 33 ORDER BY _ID"):
            pill_xp[row["_ID"]-24] = int(re.fullmatch(r"增加(\d+)点修为", row["_Desc"])[1])
        joins["treasure_decisions"] = write("treasures/decisions.json", {"levels": treasure_table["common_levels"],
            "pill_xp": pill_xp, "level_costs_source_image": 11, "pill_xp_source": APK,
            "compass_cost_apk_raw": db.execute("SELECT _Get FROM apk_tablexuantiantreasure WHERE _Item=1963").fetchone()[0],
            "compass_need_apk_raw": db.execute("SELECT _Need FROM apk_tablexuantiantreasure WHERE _Item=1963").fetchone()[0],
            "cost_direction": "图11的产出按当前档，升级消耗和境界限制按当前档升下一档。首购和逐档差值见 treasure_steps。",
            "compass_unlock_note": "旧包试炼91要求通关剧毒魔界北域。按顺序还需过88层散仙1阶，并非人物91级。未核现版。",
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
        # Keep the original partial transcriptions in research/. Publish just one
        # primary transcription per image so readers do not double count it.
        primary = list({t["source_image"]: t for t in image_tables}.values())
        for t in primary:
            if t["source_image"] in LEGACY_UNITS:
                t.setdefault("units",LEGACY_UNITS[t["source_image"]])
                t.setdefault("image_review","沿用已复核的整图记录，适用范围见 scope。")
        if any(t.get("review") == "完整结构化" and t["source_image"] not in
               {p["source_image"] for p in primary if p.get("review") == "完整结构化"} for t in image_tables):
            raise ValueError("A full review was overwritten by a partial review")
        fifth_count = sum(len(t["records"]) for t in fifth)
        for t in fifth:
            if len(dump(t).encode()) > LIMIT - 16:
                t["record_parts"] = shards(f"verified/grid_{t['source_image']:02}", t.pop("records"))
        joins["image_tables"] = shards("verified/image_tables", primary)
        joins["additional_images"] = shards("verified/additional_images",extra)
        joins["image_cross_checks"] = shards("verified/image_cross_checks",cross_checks)
        variants = json.loads((ROOT/"research/round5_variants.json").read_text(encoding="utf-8"))
        for pair in variants["candidates"]:
            if indexed_images[pair["core_id"]]["sha256"]!=pair["core_sha256"] or hashes[pair["file"]]!=pair["sha256"]:
                raise ValueError("Image variants need another pass")
        joins["image_variants"] = write("quality/image_variants.json",variants)
        if high_res:
            joins["variant_reviews"] = shards("quality/variant_reviews",high_res)
        joins["verified_duplicates"] = write("quality/verified_duplicates.json", duplicates)
        inner = list(inner_catalog(db))
        joins["inner_training"] = shards("skills/inner_training", inner)
        core_review = json.loads((ROOT / "research/core_review.json").read_text(encoding="utf-8"))
        core = []
        for index, topic in enumerate(core_review, 1):
            original = indexed_images[index]
            table = reviewed_tables.get(original["asset"], {})
            complete = original["asset"] in full_assets
            core.append({"source_image": index, "topic": table.get("title", topic) if index in new_ids else topic,
                         "legacy_topic": topic, "table_part": placements.get(id(table)),
                         "record_parts": table.get("record_parts", []), "original": original["file"],
                         "image_url": original["url"], "guide_references": original["guide_references"],
                         "sha256": original["sha256"], "version": table.get("version"),
                         "confidence": table.get("confidence") or ("整图目视抄录，版本适用性待核实" if complete else "未核对的字段没有数据置信度"),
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
        liquid = list(records(db, """
            SELECT i._Name AS name,e._ID AS item_id,e._Number AS liquid,e._Type AS type_code
            FROM apk_tablelingyeexchange e JOIN apk_tableitem i ON i._ID=e._ID ORDER BY e._ID"""))
        joins["liquid_conversion"] = shards("exploration/liquid_conversion", liquid)
        joins["pending_images"] = shards("quality/pending_images", ({"file": row["file"], "status": row["review_status"]} for row in images if row["file"] not in full_assets and row["file"] not in linked))
        audit = json.loads((ROOT / "research/external.json").read_text(encoding="utf-8"))
        joins["external"] = write("sources/external.json", audit)
        public = checked_facts(db)
        joins["public_guide_facts"] = shards("sources/public_guide_facts", public)
        search = json.loads((ROOT / "research/public_search.json").read_text(encoding="utf-8"))
        joins["public_search"] = write("sources/public_search.json", search)
        sources_checked = json.loads((ROOT / "research/round5_external.json").read_text(encoding="utf-8"))
        joins["version_evidence"] = write("sources/version_evidence.json",sources_checked)
        joins["inner_presets"] = write("skills/inner_presets.json", presets(inner,sources_checked))
        joins["combat_evidence"] = write("combat/model_evidence.json",
            json.loads((ROOT / "research/combat_evidence.json").read_text(encoding="utf-8")))
        exploration = json.loads((ROOT / "research/exploration_samples.json").read_text(encoding="utf-8"))
        joins["exploration_samples"] = write("exploration/samples.json", exploration)
        estimates = build_yield_estimates(exploration)
        joins["exploration_estimates"] = shards("exploration/estimates", estimates)
        joins["skill_time_evidence"] = shards("skills/time_evidence", build_skill_times(db))
        observed = exploration_summary(exploration_batches(exploration), 336)
        joins["exploration_summary"] = shards("exploration/observed_yield",
            ({"map": name, **summary} for name, summary in observed.items()))
        semantic_audit = json.loads((ROOT / "research/apk_audit.json").read_text(encoding="utf-8"))
        sections, decision_audit = assemble(db)
        # Legacy readers consume a narrow, ordinary attack/defence view. Keep
        # one recipe parser and verify the actual manual and product links.
        pills = [dict(r) for r in sections["stat_pills"]
                 if re.fullmatch("[一二三四五六七八九]品(?:洗髓丹|浑天丹)", r["name"])]
        if len(pills) != 18 or len({r["name"] for r in pills}) != len(pills):
            raise ValueError("普通攻防丹品级不完整或名称重复")
        for pill in pills:
            manual, = db.execute("""SELECT b._ID,b._Name,i._UseLimit FROM apk_tableitem b
                JOIN apk_tableelixirsformula f ON f._dan=b._MinAttack
                JOIN apk_tableitem i ON i._ID=f._itemid
                WHERE b._Type=18 AND i._Type=22 AND i._Use=1 AND f._dan=? AND i._ID=?""",
                (pill["formula_id"],pill["item_id"]))
            if manual[1] != pill["name"]+"丹方" or manual[2] != pill["safe_use_count"]:
                raise ValueError(("丹方名称或服用警戒数量不符",pill["name"],tuple(manual)))
            pill.update(manual_id=manual[0],manual_name=manual[1])
        joins["pill_decisions"] = shards("alchemy/decisions", pills)
        world_records(db, primary, sections, decision_audit)
        # Keep both historical observations. The guide's number also occurs in an
        # unrelated field. This equality alone cannot establish a transcription error.
        note = next(t["secret"] for t in primary if t["source_image"] == 8)
        spell = next(r for r in effects if r["category"]=="secret" and r["name"]==note["name"])
        fixed = spell["flat_by_rank"][note["level"]-1]
        icon, = db.execute("SELECT _Icon FROM apk_tablespells WHERE _ID=?", (spell["id"],)).fetchone()
        if fixed != note["lightning_damage"]:
            sections["decision_conflicts"].append({
                "name":note["name"],"id":spell["id"],"table":"tablespells",
                "kind":"攻略与旧包雷伤不一致","source_image":8,"source":"images/08.jpg 下方天元秘术注释",
                "rank":note["level"],"guide_flat":note["lightning_damage"],"apk_flat":fixed,
                "icon_id":icon, "scope":"图中数值与图标ID相同，原因不明。模拟器选旧包等级列，当前版本须看同重详情。"})
        book = next(t for t in primary if t["source_image"]==33)
        joins["craft_ranks"] = write("decision/craft_ranks.json",book["upgrades"])
        sections["craft_offers"] = list(craft_catalog(book,sections["craft_manuals"]))
        sections["inner_ranks"] = list(rank_costs(inner))
        panel = next(t for t in current_extra if t["guide_id"]=="696782784374506749" and t["ordinal"]==1)
        ranks = {(s["id"],s["rank"]):s for s in sections["inner_ranks"]}
        for sample in panel["records"]:
            if sample["panel"]!="内修" or "next_cost" not in sample:
                continue
            following = ranks[sample["id"],sample["layer"]+1]
            if following["name"]!=sample["name"] or following["cost"]!=sample["next_cost"]:
                raise ValueError(("内修下重费用分歧",sample))
            following.update(cost_evidence=panel["file"])
            if sample["layer"]>0:
                current = ranks[sample["id"],sample["layer"]]
                current["displayed_total"]=sample["value"]
                current["gain_evidence"]=panel["file"]
                current["gain_check"]="同重累计吻合" if (current["effect"].startswith(sample["stat"])
                    and current["linear_total"]==sample["value"]) else "原图显示值与线性情景有分歧"
        sections["materials"] = material_use(sections, observed)
        previous_sections = set(sections)
        evidence_client = json.loads((ROOT/"research/client_numeric.json").read_text(encoding="utf8"))
        if evidence_client["apk_sha256"] != apk_metadata["apk_sha256"]:
            raise ValueError("Client evidence belongs to another APK")
        joins["client_numeric_evidence"] = write("sources/client_numeric.json",evidence_client)
        client_audit = add_guard_links(db,sections)
        sections["merit_routes"] = merit_routes(db,sections,primary)
        hall = {r["ordinal"]:r for r in current_extra if str(r["guide_id"])=="693485218966798504"}
        rule,repeat = hall[2],hall[25]
        evidence = []
        tasks = {r["task_id"]:r for r in sections["merit_routes"]}
        for picture in (rule,repeat):
            for panel in picture["records"]:
                if "task_id" not in panel:
                    continue
                task = tasks[panel["task_id"]]
                if (task["task"]!=panel["name"] or task["merit"]!=panel["merit"]
                        or (task["need_level_raw"] or None)!=panel["level_id"]
                        or bool(task["npc_ids"])!=(panel["requirement"]=="战胜所有敌人")):
                    raise ValueError(("功曹殿截图条件不符",task["task_id"]))
                evidence.append(dict(ordinal=picture["ordinal"],image_url=picture["image_url"],**panel))
        if len(evidence)!=5 or {r["ordinal"] for r in evidence if r["task_id"]==2156}!={2,25}:
            raise ValueError("梵度天功德案例缺少双图对照")
        joins["merit_policy"] = write("merit/policy.json",dict(name="功曹殿单任务规则",
            scope=rule["scope"],source_post=rule["source_post"],ordinal=rule["ordinal"],
            version=rule["version"],proof=evidence,example_task_id=2156,
            limitation="图2和图25同一攻略。两处计时条不证明完整周期。接引试炼不计为功德来源。"))
        sections["smith_titles"] = [dict(id=i,name=name,source=APK+" / tablemixer")
                                    for i,name in db.execute("SELECT _quality,_name FROM apk_tablemixer ORDER BY _quality")]
        sections["furnace_upgrades"] = furnace_links(db,sections)
        loot, checks = build_loot(db)
        sections.update(loot)
        client_audit.extend(checks)
        client_audit.extend(client_values(db,sections))
        combat_report = json.loads((ROOT / "research/round5_combat.json").read_text(encoding="utf-8"))
        joins["combat_apk_rules"] = write("combat/apk_rules.json", combat_report)
        joins["spell_study"] = write("combat/spell_study.json", [
            dict(level=level, damage=damage, times=times, chance=chance, cost_total=cost,
                 source="tablespellupgrade._Level/_Damage/_Times/_Chance/_Costalll")
            for level, damage, times, chance, cost in db.execute(
                "SELECT _Level,_Damage,_Times,_Chance,_Costalll FROM apk_tablespellupgrade ORDER BY _Level")])
        joins["combat_effects"] = shards("combat/effects", effects)
        client_tables = verify_client_tables(db,json.loads(CLIENT_TABLE_CHECKS.read_text(encoding="utf8")),evidence_client)
        before_expansion = set(sections)
        prior_client_tables = {r["table"] for r in client_audit}
        chart, = [t for t in new_extra if str(t["guide_id"]) == "730529854058924822" and t["ordinal"] == 13]
        sections["sword_fitness"] = sword_fitness_rows(db, chart)
        client_audit.append(dict(table="tableswordfitness", source=chart["source_post"],
            finding="间接对照同帖图13的0至50%共101档及图8双剑座41.5%和41%。_Grade与契合度显示百分数的十倍相符。表中无消耗，不证实客户端读取、ID绑定或上限。"))
        for build_links in (build_ascend_links,build_pet_links,build_gear_links,
                            build_sect_links,build_sword_links,build_underworld_links,
                            build_tour_links,build_hermit_links,build_residence_links,
                            build_ruin_links,build_scholar_links,build_divine_links,build_frontier_links,
                            build_xuantian_links,build_path_links,build_vocation_links,build_fate_links,
                            build_clan_links,build_destiny_links,build_legacy_links,build_relic_links,
                            build_ancient_links):
            new, audit_rows = (gear_sections,gear_audit) if build_links is build_gear_links else build_links(db)
            if (sections.keys() | joins.keys()) & new.keys() or any(not isinstance(r.get("name"),str) or not r["name"]
                                                   for group in new.values() for r in group):
                raise ValueError(("Invalid or duplicate section",build_links.__name__))
            sections.update(new)
            client_audit.extend(audit_rows)
        sections["pre_jinxian"] = build_pre_jinxian(db, sections)
        hearts, = (r for r in current_extra if str(r["guide_id"])=="670104113182146655" and r["ordinal"]==6)
        sections["heart_routes"] = build_heart_routes(sections,hearts)
        sections["gear_gates"] = build_gear_gates(sections)
        map_data = map_indexes(db)
        attach_heart_sources(db,sections,map_data)
        sections["treasure_steps"] = build_treasure_steps(map_data,sections,treasure_table,pill_xp)
        # Match the second print by element, grade, coordinates AND APK key,
        # retaining every conflict in the original comparison against figure 43.
        field_index = {(r["element"],r["grade"],r["location"]): r for r in map_data["spirit_field_comparison"]}
        field_variants = []
        for r in field_rows:
            value = field_index[r["element"],r["grade"],r["location"]]
            if (value.get("apk_id"),value.get("place_raw")) != (r["apk_id"],r["apk_place"]):
                raise ValueError(("灵地异版图与旧包不符",r))
            if value["comparison"]=="两表一致":
                continue
            old, = [s for s in map_data["spirit_field_comparison"] if s.get("source_image")==43
                    and s["element"]==r["element"] and s["row"]==r["row"]]
            field_variants.append(dict(name=r["location"],element=r["element"],grade=r["grade"],
                location=r["location"],row=r["row"],original_location=old["location"],
                original_note=old.get("annotation"),original_image=43,source=field_source["file"],
                source_post=field_source["source_post"],apk_table=value["apk_table"],apk_id=r["apk_id"],
                place_raw=r["apk_place"],scope="仙界攻略图2与旧包位置一致，保留图43异文。未实测当前版本。"))
        map_data["spirit_field_variants"] = field_variants
        for key, rows in map_data.items():
            area = "treasures" if key.startswith(("xuantian_","xutianding_")) else "maps"
            joins[key] = shards(f"{area}/{key}", rows)
        for key, rows in sections.items():
            joins[key] = shards(f"decision/{key}", rows)
        baseline_tables = {r["table"] for r in semantic_audit["reviewed_tables"]}
        semantic_audit["reviewed_tables"] = [r for r in semantic_audit["reviewed_tables"]
                                             if r["table"] not in STRUCTURE_ONLY]
        known = {r["table"] for r in semantic_audit["reviewed_tables"]}
        by_name = {r["table"]: r for r in semantic_audit["reviewed_tables"]}
        prior_audit = [*decision_audit, *combat_report["reviewed_tables"], *MAP_AUDIT, *TABLE_AUDIT]
        previous_tables = baseline_tables | {r["table"] for r in prior_audit}
        pending_notes = STRUCTURE_ONLY.copy()
        for r in [*prior_audit, *client_audit]:
            if r["table"] in pending_notes:
                pending_notes[r["table"]] += " "+r["finding"]
                continue
            if r["table"] not in known:
                if not db.execute("SELECT 1 FROM apk_catalog WHERE source_table=?", (r["table"],)).fetchone():
                    raise ValueError(("Unknown table", r))
                semantic_audit["reviewed_tables"].append(r)
                known.add(r["table"])
                by_name[r["table"]] = r
            elif r["finding"] != by_name[r["table"]]["finding"]:
                by_name[r["table"]].setdefault("crosschecks",[]).append(r["finding"])
        semantic_audit["related_conflicts"] = joins["decision_conflicts"]
        path_by_table = {t["table_name"]: t["parts"] for rows in catalog.values() for t in rows}
        count_readers = {r["table"] for r in sections["xuantian_partial"]}
        for r in client_tables:
            r["source_parts"] = path_by_table["apk_"+r["name"]]
            r["review"] = by_name.get(r["name"])
            if not r["review"]:
                r["pending"] = pending_notes.get(r["name"],"尚未核实关键字段含义。")
            r["audit_basis"] = ("仅结构或语义待核" if not r["review"] else
                "有字段读取证据" if r["readers"] else
                "客户端读取整表行数" if r["name"] in count_readers else "仅跨表或原图对照")
        if not pending_notes.keys() <= {r["name"] for r in client_tables if not r["review"]}:
            raise ValueError("Reconcile structural and semantic audits")
        joins["client_tables"] = shards("decision/client_tables", client_tables)
        sections["client_tables"] = client_tables
        # Preserve complete findings and crosschecks in each table's evidence row.
        # The original summary entry stays readable as more areas are verified.
        if len(dump(semantic_audit).encode())>LIMIT:
            semantic_audit["details"] = "按表名查 client_tables 的 review，含完整说明、交叉核验与字段读取位置。"
            condensed = [{"table":v["table"],"finding":v["finding"]} for v in by_name.values()]
            semantic_audit["reviewed_tables"] = condensed
            if len(dump(semantic_audit).encode())>LIMIT:
                for v in condensed:
                    if len(v["finding"])>21:
                        v["finding"]=v["finding"][:20]+"…"
        joins["apk_audit"] = write("sources/apk_audit.json", semantic_audit)
        indexed = {**sections,"talisman_stat_buffs":talismans,"inner_training":inner,
                   "liquid_conversion":liquid,"ruin_sites":map_data["ruin_sites"]}
        joins["quick_lookup"] = build_lookup(joins, indexed, effects, primary, core, placements,
            json.loads((ROOT / "检索别名.json").read_text(encoding="utf-8")),shards,write,extra)
        relation_report = relation_audit(db)
        joins["apk_relation_checks"] = write("sources/apk_relation_checks.json", relation_report)
        curated_domains = {
            "exploration": ("tabletravelmap", "tablemapexploreevent1", "tablemapexploreevent2",
                            "tablemapexploreevent3", "tablethreeworldtourmonster"),
            "alchemy": ("tableelixirsformula","tabledandaodian","tabledanfurnace","tablewineformula","tablelingcao"),
            "buildings": ("tableherbalgarden", "tabledaotongroom", "tabletuiyanroom","tablekidslinggen",
                          "tablespiritfield","tablejulingzhen","tablesetformation"),
            "skills": ("tableinnertraining", "tablelevel","tablegongfa","tablewudaobei","tablelinggen","tabletrainbodybook"),
            "artifacts": ("tableminehe","tableminefu","tablemineshape","tableminematrix"),
            "treasures": ("tablexutianding","tablexuantiantreasure","tablexuantantrial"),
            "forging": ("tableforgingformula","tableqidaodian","tableqifurnace"),
            "sect": ("tablegangduty","tablefairygangduty","tablegodgangduty","tablegangtreasure",
                     "tablefairygangtreasure","tablegodgangtreasure","tablefairygangxt"),
            "talismans": ("tablefuzhuan",),
        }
        joins["apk_domain_navigation"] = write("sources/domain_navigation.json", {
            domain: {table: path_by_table["apk_" + table] for table in tables}
            for domain, tables in curated_domains.items()})
        quality = write("data_quality.json", {
            "guides": len(sources), "guide_images": len(images),
            "images_fully_structured": len(full_assets), "images_partially_reviewed": len(reviewed_assets - full_assets),
            "images_pending_full_review": len(images) - len(full_assets) - len(linked),
            "image_status_counts":dict(Counter(r["review_status"] for r in images)),
            "image_counting_rule":"部分核实包含在待完整核实内。同内容引用独立列出，不计入完整或新增记录。行数含重核，不等于新增独立实测。",
            "fully_structured_percent":round(len(full_assets)*100/len(images),2),
            "round_2_image_tables": len(earlier_image_tables),
            "round_2_image_fields": sum(row["verified_field_count"] for row in earlier_image_tables),
            "round_3_core_images_triaged": len(core),
            "round_3_core_images_fully_structured": sum(
                row.get("review") == "完整结构化" for row in earlier_image_tables + core_tables),
            "round_3_newly_structured_images": sum(row["review"] == "完整结构化" for row in core_tables),
            "round_3_transcribed_image_records": sum(len(row["records"]) for row in core_tables),
            "round_3_reused_image_records": sum(row.get("reused_existing_records", 0) for row in core_tables),
            "round_3_transcribed_image_fields": sum(row["verified_field_count"] for row in core_tables),
            "round_3_new_exploration_batches": sum(b.get("added_round",3)==3 for b in exploration["additional_batches"]),
            "round_3_new_exploration_material_totals": sum(len(b["totals"]) for b in exploration["additional_batches"] if b.get("added_round",3)==3),
            "exploration_estimates_not_for_planning":len(estimates),
            "exploration_combined_crosschecks":sum(row["crosscheck"] is not None for row in estimates),
            "public_guide_facts":len(public), "public_guide_sources":len({r["url"] for r in public}),
            "public_search_topics":len(search["topics"]),
            "exploration_sample_batches":sum(1 for _ in exploration_batches(exploration)),
            "round_3_talisman_stat_buffs": sum("stat" in row for row in talismans),
            "round_4_core_images_fully_structured": len(previous_full),
            "round_5_core_images_fully_structured": sum(row["status"] == "完整结构化" for row in core),
            "round_5_reviewed_ids": sorted(new_ids),
            "round_5_image_rows_including_rechecks": fifth_count,
            "round_5_other_image_rows":sum(t.get("record_count",len(t.get("records",[]))) for t in previous_extra),
            "round_5_other_images_completed":sum(t["review"]=="完整结构化" for t in previous_extra),
            "round_7_rows":sum(t.get("record_count",len(t.get("records",[]))) for t in current_extra),
            "round_7_images_completed":sum(t["review"]=="完整结构化" for t in current_extra),
            "round_7_images_partial":sum(t["review"]!="完整结构化" for t in current_extra),
            "round_7_refs_excluded":len(cross_checks)+sum(r["equivalent"] for r in previous_variants),
            "round_7_variant_reviews":len(previous_variants),
            "round_8_same_chart":sum(r["equivalent"] for r in new_variants),
            "round_8_same_selection":sum(r.get("selection_equivalent",False) for r in new_variants),
            "round_8_merit_routes":len(sections["merit_routes"]),
            "round_8_merit_guide_candidates":sum(r["guide_candidate"] is not None for r in sections["merit_routes"]),
            "round_7_rechecked_field_rows":len(field_rows)-len(field_variants),
            "round_8_rows":sum(t.get("record_count",len(t.get("records",[]))) for t in new_extra),
            "round_8_images_completed":sum(t["review"]=="完整结构化" for t in new_extra),
            "round_8_images_partial":sum(t["review"]!="完整结构化" for t in new_extra),
            "near_image_candidates_not_counted":len(variants["candidates"]),
            "near_image_candidates_unresolved":sum(r["file"] not in linked and r["file"] not in full_assets
                                                   for r in variants["candidates"]),
            "verified_duplicate_references_excluded":len(duplicates),
            "round_5_reused_rows_declared": sum(t.get("reused_existing_records",0) for t in fifth),
            "round_5_decision_views": {k:len(rows) for k,rows in sections.items() if k in previous_sections},
            "client_decision_views": {k:len(rows) for k,rows in sections.items() if k in before_expansion-previous_sections},
            "expanded_decision_views": {k:len(rows) for k,rows in sections.items()
                                        if k not in before_expansion and k!="client_tables"},
            "client_area_npc_templates":sum(len(r["area_templates"]) for r in sections["region_guards"]),
            "client_newly_reviewed_tables": len(known-previous_tables),
            "expanded_newly_reviewed_tables": len(known-previous_tables-prior_client_tables),
            "expanded_reclassified_pending": sorted((previous_tables|prior_client_tables)-known),
            "audit_basis": dict(Counter(r["audit_basis"] for r in client_tables)),
            "tables_without_semantic_review": [r["name"] for r in client_tables if not r["review"]],
            "client_sql_verification": {
                "decoded_tables":len(client_tables),"matched_columns":sum(len(r["columns"]) for r in client_tables),
                "matched_cells":sum(len(r["columns"])*r["rows"] for r in client_tables),
                "columns_with_direct_read":sum(len(r["readers"]) for r in client_tables),
                "tables_with_direct_read":sum(bool(r["readers"]) for r in client_tables),
                "scope":"本地已解出的静态表可用 SQL 逐值重新编码复原，库内列对应客户端字段。引用计数不计作语义审核或线上验证。"},
            "round_5_skill_base_values": sum(r["base"] is not None for r in sections["skill_upgrades"]),
            "skill_book_candidates": sum("book_candidate" in r for r in sections["skill_upgrades"]),
            "skill_book_learning_title_conflicts": sum("unresolved_book" in r for r in sections["skill_upgrades"]),
            "round_5_combat_catalog_rows": len(effects),
            "round_5_lord_comparison":{"checked":sum("agreement" in r for r in sections["world_offices"]),
                "differ":sum(r.get("agreement") is False for r in sections["world_offices"]),
                "hp_differ":sum(r["alternate_15"]["hp_reference"]!=r["hp_reference"]
                                for r in sections["world_offices"] if "agreement" in r)},
            "round_5_checked_tables_added": len(previous_tables)-len(baseline_tables),
            "round_4_newly_structured_images": sum(row["review"] == "完整结构化" for row in round_four_tables),
            "round_4_new_image_records": sum(len(row["records"]) for row in round_four_tables),
            "round_4_pill_decision_rows": len(pills),
            "new_reviewed_records": len(evidence), "reused_records": dict(counts),
            "apk_tables": sum(map(len, catalog.values())),
            "apk_rows": sum(t["row_count"] for ts in catalog.values() for t in ts),
            "public_supplement": {"facts": len(public), "pages": len({r["url"] for r in public}),
                                  "by_basis": dict(Counter(r["basis"] for r in public)),
                                  "scope": "补充规则及有条件的估计，均不作为新增出窍结算样本。"},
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
    from offline import build
    build(check)
    from chat_reference import render
    from planner import Catalog
    guide = ROOT / "公开攻略补充.md"
    guide_content = render_public(public)
    if check:
        if not guide.exists() or guide.read_text(encoding="utf8") != guide_content:
            raise SystemExit("公开攻略补充与数据库不同，请重新导出")
    else:
        guide.write_text(guide_content,encoding="utf8",newline="\n")
    portable = ROOT / "金仙前速查.md"
    content = render(Catalog(DATA))
    if check:
        if not portable.exists() or portable.read_text(encoding="utf8") != content:
            raise SystemExit("金仙前速查与数据分片不同，请重新导出")
    else:
        portable.write_text(content,encoding="utf8",newline="\n")
    print(f"{len(expected)} JSON files {'verified' if check else 'exported'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    export(parser.parse_args().check)
