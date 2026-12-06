"""Reproduce APK relationship checks without ascribing officer stats to gate bosses."""


def ids(text):
    return [int(item) for item in text.strip(";").split(";") if item] if text else []


def audit(db):
    schema = [row[0] for row in db.execute("SELECT table_name FROM apk_catalog ORDER BY table_name")]
    stat_tokens = ("attack", "damage", "defence", "defense", "maxhp", "hp", "dodge", "bang")
    direct_stats = {}
    npc_references = {}
    paths = {}
    npcs = {r[0]: (r[1], r[2]) for r in db.execute("SELECT _npcid,_name,_level FROM apk_tablenpc")}
    for name in schema:
        fields = [r[1] for r in db.execute(f'PRAGMA table_info("{name}")')]
        matches = [field for field in fields if any(word in field.casefold() for word in stat_tokens)]
        if matches:
            direct_stats[name] = matches
        for field in (f for f in fields if f.casefold().startswith("_npc") and name != "apk_tablenpc"):
            values = [row[0] for row in db.execute(f'SELECT "{field}" FROM "{name}"')]
            codes = [value for value in values if type(value) is int and value > 0]
            npc_references[f"{name}.{field}"] = {
                "positive_integer_rows": len(codes), "id_matches": sum(code in npcs for code in codes),
                "other_nonblank_rows": sum(value not in (0, None, "") for value in values) - len(codes)}

    maps = {r[0]: r[1] for r in db.execute("SELECT _mapid1,_mapid2 FROM apk_tabletravelmap")}
    submaps = {r[0]: (r[1], r[2]) for r in db.execute("SELECT _ID,_Name,_BossName FROM apk_tablemap")}
    names = {}
    for code, (name, level) in npcs.items():
        names.setdefault(name, []).append({"npc_id": code, "level": level})
    targets = ("枉死地狱", "始皇天", "火山地狱", "极风天")
    for row in db.execute("SELECT _name,_mapid1,_mapid2,_personchanllenge FROM apk_tablethreeworldpower"):
        name, map_id, sub_ids, officer_ids = row
        if name not in targets:
            continue
        list_ids = ids(sub_ids)
        regions = []
        for sub_id in list_ids:
            region, gate = submaps[sub_id]
            regions.append({"submap_id": sub_id, "name": region, "gate_name": gate,
                            "gate_npcs": names.get(gate, [])})
        officers = [{"npc_id": i, "name": npcs[i][0], "level": npcs[i][1]} for i in ids(officer_ids) if i in npcs]
        paths[name] = {"map_id": map_id, "travel_map_list_matches": ids(maps.get(map_id)) == list_ids,
                       "regions": regions, "title_challenge_npcs": officers,
                       "gate_and_title_overlap": sorted({npc["npc_id"] for region in regions
                                   for npc in region["gate_npcs"]} & {npc["npc_id"] for npc in officers})}

    tour_matches = db.execute("""SELECT count(*) FROM apk_tablethreeworldtourmonster a
        JOIN apk_tablenpc n ON n._npcid=a._NPC AND n._name=a._Name""").fetchone()[0]
    return {"apk_schema_tables_scanned": len(schema), "stat_spelling_candidates": direct_stats,
            "npc_integer_reference_candidates": npc_references, "gate_paths": paths,
            "tour_hunt_id_and_name_matches": tour_matches,
            "scope": "字段候选扫描仅用于定位，数字 ID 命中可能只是重号。已确认链接见 gate_paths 与语义审核记录。"}


def building_matches(db, image_tables):
    data = {row["source_image"]: row["records"] for row in image_tables if row["source_image"] in (50, 51, 52)}
    results = []
    for image_id, table, query, fields in (
        (50, "tableherbalgarden", "_ID,_Number,_Yaotong,_Mu,_Cao,_Tie", "level plots attendants wood grass iron"),
        (51, "tabledaotongroom", "_ID,_Number,_Level,_Mu,_Cao,_Tie", "level capacity spirit_array wood grass iron"),
    ):
        apk_rows = db.execute(f"SELECT {query} FROM apk_{table} ORDER BY _ID")
        for source, apk in zip(data[image_id], apk_rows, strict=True):
            discrepancies = {key: {"image": source[key], "apk": value}
                             for key, value in zip(fields.split(), apk) if source[key] is not None and source[key] != value}
            results.append({"source_image": image_id, "table": table, "key": apk[0],
                            "compared_fields": sum(value is not None for value in source.values()), "differences": discrepancies})
    for source, apk in zip(data[52], db.execute("SELECT _ID,_Name,_Cost1 FROM apk_tabletuiyanroom ORDER BY _ID"), strict=True):
        apk_cost = dict(tuple(map(int, part.split(","))) for part in apk[2].strip(";").split(";") if part)
        expected = {54: source["wood"], 55: source["grass"], 56: source["iron"]}
        differences = {key: {"image": value, "apk": apk_cost.get(key, 0)} for key, value in expected.items()
                       if value != apk_cost.get(key, 0)}
        if not apk[1].startswith(source["slot"] + "位"):
            differences["slot"] = {"image": source["slot"], "apk": apk[1]}
        results.append({"source_image": 52, "table": "tabletuiyanroom", "key": apk[0],
                        "compared_fields": 4, "differences": differences})
    return results
