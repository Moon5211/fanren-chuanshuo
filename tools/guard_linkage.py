"""Link area names and merit references. Template membership never implies a wave."""
from collections import Counter, defaultdict
import re

APK = "Android APK 1.1.6"


def merit_routes(db, groups, charts):
    """Join by the location in the task AND the exact referenced NPCs, never by reward alone."""
    north = {r["map"]:r for r in groups["region_guards"] if r["name"].endswith("北域")}
    levels = dict(db.execute("SELECT _level,_name FROM apk_tablelevel"))
    npc = defaultdict(list)
    for row in groups["merit_opponents"]:
        npc[row["task_id"]].append(row)
    guide, = (page for page in charts if page["source_image"]==5)
    refs = {}
    for r in guide["records"]:
        m = re.fullmatch(r"(.+?)(\d+)功德",r["target"])
        if m:
            key = ("荣华天" if m[1]=="荣华" else m[1], int(m[2]))
            if key in refs or not r.get("hp") or not r.get("attack"):
                raise ValueError(("功德原图存在重复或缺项",key))
            refs[key] = r
    tasks = list(db.execute("""SELECT _TaskID,_Title,_Desc,_Merit,_NeedLevel,_ZhenLevel
                               FROM apk_tablethreeworldgongcaodian ORDER BY _TaskID"""))
    same = Counter(t["_Merit"] for t in tasks)
    result, seen, linked = [], set(), set()
    for t in tasks:
        n,title,desc,points = t["_TaskID"], t["_Title"],t["_Desc"],t["_Merit"]
        opponents = npc.get(n,[])
        if title.startswith("看守"):
            world, role = None, "看守界门"
        elif title.startswith("守卫"):
            world, role = title[2:], "守卫界域"
            if desc != f"在外敌入侵之际，守卫{world}。":
                raise ValueError(("守卫地区不符",n))
        else:
            role = title
            suffix = "范围内，" if role=="开辟小世界" else "界域外围，"
            if not desc.startswith("在") or suffix not in desc:
                raise ValueError(("功德任务描述变化",n))
            world = desc[1:].split(suffix,1)[0]
        area = "极乐魔界" if world=="极乐界" else world
        guard = north[area] if area else None
        key = (area,points)
        if key in seen:
            raise ValueError(("同图同功德任务存在歧义",key))
        seen.add(key)
        ids = {r["npc_id"] for r in opponents}
        if role=="开辟小世界":
            if ids!={r["id"] for r in guard["area_templates"].values()}:
                raise ValueError(("小世界模板与北域不一致",n))
            scope = "仅证实与北域共用四个模板编号。不得套用北域王攻击或把引用当作出场顺序。"
        elif role in ("抵御域外天魔","抵御域外天魔王"):
            if len(opponents)!=1 or opponents[0]["name"]!=world+role[2:]:
                raise ValueError(("域外对手与任务所在地不符",n))
            scope = "域外任务独用。相同功德的其他地图、同图普通守关及星君不适用。"
        elif not ids and role in ("看守界门","守卫界域"):
            scope = "旧包没有引用对手。境界是条件字段对应条目，不能据此认定无战斗或解锁全部玩法。"
        else:
            raise ValueError(("未复核功德任务",n))
        r = refs.get(key)
        match = None
        if r:
            if not role.startswith("抵御域外") or len(ids)!=1:
                raise ValueError(("攻略对应任务类型异常",key))
            linked.add(key)
            match = dict(source_image=5, label=r["target"], enemy_attack=r["attack"], hp=r["hp"],
                         enemy_defense=None, mean_output_required={str(a):r["hp"]/a for a in (50,45,40)},
                         scope="图05对应地图和功德唯一匹配的候选。非实测初始值。假定单场满血无回血，"
                               "按有效出手机会计算每次所需总扣血，包含所有伤害来源，不是面板攻击。")
        result.append(dict(name=r["target"] if r else (f"{area}{points}功德" if area else title),
                           display_name=f"{area}功德" if area else "看守界门",map=area,
                           stars=guard["stars"] if guard else None, role=role,task=title,task_id=n,
                           merit=points, tasks_with_same_merit=same[points],need_level_raw=t["_NeedLevel"],
                           level_name=levels[t["_NeedLevel"]] if t["_NeedLevel"] else None,
                           zhen_level_raw=t["_ZhenLevel"],npc_ids=sorted(ids),
                           npc_names=[o["name"] for o in opponents],guide_candidate=match,
                           source=APK+" / tablethreeworldgongcaodian / tablenpc / tablelevel",scope=scope))
    if linked!=set(refs):
        raise ValueError(("未匹配的功德原图",set(refs)-linked))
    return result


def add_guard_links(db, groups):
    """Enrich world_records in place using only tablemap, tablenpc and the task table."""
    maps = {r["_ID"]: r for r in db.execute("SELECT _ID,_Name,_Boss,_BossName,_Preposition FROM apk_tablemap")}
    npcs = {}
    names = defaultdict(list)
    for row in db.execute("SELECT _npcid,_name,_level,_race,_picture FROM apk_tablenpc"):
        npc_id = row["_npcid"]
        if npc_id in npcs:
            raise ValueError(("Duplicate NPC id", npc_id))
        npcs[npc_id] = row
        names[row["_name"]].append(npc_id)

    guards = groups["region_guards"]
    for guard in guards:
        area = maps[guard["map_id"]]
        boss = area["_BossName"]
        prefix = area["_Name"].replace("极乐魔界", "极乐界")
        if (area["_Name"] != guard["name"] or boss != guard["boss"]
                or boss not in {prefix + role for role in ("妖王", "鬼王", "魔王")}):
            raise ValueError(("Inconsistent guard map", guard["map_id"], boss))
        templates = {}
        for name in (prefix + "妖兽", prefix + "鬼怪", prefix + "魔物", boss):
            if len(names[name]) != 1:
                raise ValueError(("Missing or ambiguous area NPC", name, names[name]))
            npc = npcs[names[name][0]]
            templates[name] = {"id": npc["_npcid"], "level": npc["_level"],
                               "race": npc["_race"], "picture": npc["_picture"]}
        # _Boss is a small portrait code shared across many maps, not a tablenpc key.
        picture_id = int(area["_Boss"])
        if picture_id != templates[boss]["picture"]:
            raise ValueError(("Boss portrait mismatch", boss, picture_id))
        if len({t["level"] for t in templates.values()}) != 1:
            raise ValueError(("Area template levels differ", guard["name"]))
        prior = area["_Preposition"]
        if prior != guard["prerequisite_raw"] or prior not in maps or prior == area["_ID"]:
            raise ValueError(("Invalid prerequisite", area["_ID"],prior))
        guard.update(area_templates=templates, boss_picture_id=picture_id, prerequisite_name=maps[prior]["_Name"],
                     boss_npc_id=templates[boss]["id"])

    opponents = []
    tasks = db.execute("""SELECT _TaskID,_Title,_Merit,_Npcs FROM apk_tablethreeworldgongcaodian
                          WHERE _Npcs IS NOT NULL AND trim(_Npcs) <> '' ORDER BY _TaskID""")
    task_count = 0
    for task in tasks:
        raw = task["_Npcs"]
        counts = Counter(int(code) for code in raw.split(";") if code.strip())
        if not counts:
            raise ValueError(("Empty merit references", task["_TaskID"]))
        task_count += 1
        for npc_id, count in sorted(counts.items()):
            if npc_id not in npcs:
                raise ValueError(("Invalid merit NPC", task["_TaskID"], npc_id))
            npc = npcs[npc_id]
            opponents.append({
                "name": npc["_name"], "task_id": task["_TaskID"], "task": task["_Title"],
                "merit": task["_Merit"], "npc_id": npc_id, "level": npc["_level"],
                "race": npc["_race"], "picture": npc["_picture"], "reference_count": count,
                "npc_refs_raw": raw, "source":APK, "scope": "功曹殿任务专用。引用次数不代表波次、敌人数或出场顺序。"
            })
    groups["merit_opponents"] = opponents
    findings = {
        "tablemap": f"{len(guards)} 个分域的 _Boss 转整数均匹配 _BossName 同名 NPC 的 _picture。模板 ID 另取 _npcid。_Preposition 关联分域 _ID，仅作配置前置参考。",
        "tablenpc": f"{len(guards)} 个分域按全名各匹配妖兽、鬼怪、魔物及守关王，四者同级。极乐魔界模板使用极乐界简称。无法据此确定普通守关出场顺序、攻防或生命。",
        "tablethreeworldgongcaodian": f"{task_count} 个有 _Npcs 的任务按任务和 NPC ID 合并为 {len(opponents)} 项。保留分号原串和各 ID 出现次数，不能据此推定战斗波数。",
    }
    return [{"table": table, "source": APK, "finding": text} for table, text in findings.items()]
