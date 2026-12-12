"""Score four profiles, or invert partial observations under explicit assumptions."""
import argparse
import json
import math
import random
import re
from fractions import Fraction
from pathlib import Path
from statistics import mean

if __package__:
    from .combat import ELEMENTS, duel, observed_physical_bounds, scenario_actor
else:
    from combat import ELEMENTS, duel, observed_physical_bounds, scenario_actor

PROFILES = ("baseline", "historical", "candidate", "calibrated")
OUTCOMES = ("rounds", "damage_taken", "remaining_hp", "damage_done", "remaining_enemy_hp")
MECHANISMS = {"proc_mode": "independent", "physical_jitter": (0, 0), "spell_physical": False,
              "pet_follows_owner": False, "pet_true_damage": False}


def _secondary_effect(text):
    """Explicitly distinguish flat ratings from probabilities in secret spells."""
    result = {}
    for pattern, key in (
        (r"低于(\d+)%", "hp_below_pct"),
        (r"恢复自身最大生命值(\d+)%", "heal_max_hp_pct"),
        (r"恢复自身(\d+)点生命", "heal_flat"),
        (r"眩晕对方(\d+)回合", "stun_turns"),
    ):
        match = re.search(pattern, text)
        if match:
            result[key] = int(match[1])
    if "不会被对方闪避" in text:
        result["cannot_dodge"] = True
    buff = re.search(r"提高自身(攻击|防御|暴击|闪避)(\d+)点，持续(\d+)回合", text)
    if buff:
        result["buff"] = dict(stat=buff[1], points=int(buff[2]), turns=int(buff[3]))
    return result


def apk_damage_catalog(db):
    """Compilable combat effects from APK descriptions, checked against table values.

    The second Effect1 field is percent of attack, not the proc chance or hit count.
    Raw item text and weapon combat data can disagree; never silently choose a side.
    """
    pattern = re.compile(r"有(\d+)%几率.*?造成自身攻击(\d+)%加上(\d+|\{0\})点(.)属性伤害。"
                         r".*?每场战斗仅(?:能触发|可发动)(\d+)次")
    out = []
    for kind, sql in (
        ("spell", "SELECT * FROM apk_tablespells ORDER BY _ID"),
        ("artifact", """SELECT w.*, i._Desc, i._Name AS label FROM apk_tableweapon w
                       LEFT JOIN apk_tableitem i ON i._ID=w._ItemID ORDER BY w._ItemID"""),
    ):
        cursor = db.execute(sql)
        fields = [col[0] for col in cursor.description]
        for values in cursor:
            raw = dict(zip(fields, values))
            is_item = kind == "artifact"
            name = raw["_Name"]
            text = raw["_Desc" if is_item else "_Word"]
            match = pattern.search(text or "")
            if not match or not 1 <= raw["_Wuxing"] <= len(ELEMENTS) or ELEMENTS[raw["_Wuxing"] - 1] != match[4]:
                raise ValueError(f"Unrecognized APK damage text or element: {name}")
            row = {"name": name, "id": raw["_ItemID" if is_item else "_ID"],
                   "category": kind, "element": match[4], "chance_pct": int(match[1]),
                   "attack_pct": int(match[2]), "max_triggers": int(match[5])}
            if is_item:
                if (name != raw["label"] or int(raw["_Start1"]) != row["chance_pct"]
                        or raw["_Time"] != row["max_triggers"]
                        or raw["_Effect1"].split(",")[1] != match[2]):
                    raise ValueError(f"APK weapon trigger/scale mismatch: {name}")
                row["flat_by_rank"] = [raw["_Damage"]]
                if raw["_Damage"] != int(match[3]):
                    row["item_description_flat"] = int(match[3])
                    row["conflict"] = "tableweapon._Damage ≠ tableitem._Desc"
            else:
                if match[3] != "{0}" or raw["_Type"] not in (1, 2):
                    raise ValueError(f"Unexpected spell type or level template: {name}")
                row["flat_by_rank"] = [raw[f"_Level{level}"] for level in range(1, raw["_Max"] + 1)]
                if raw["_Type"] == 2:
                    row["category"] = "secret"
                    row["secondary"] = _secondary_effect(text)
                    if not row["secondary"]:
                        raise ValueError(f"Unparsed secondary effect: {name}")
            out.append(row)
    return out


def _merge(ranges):
    result = []
    for lo, hi in sorted(ranges):
        if lo > hi:
            continue
        if result and result[-1][1] + 1 >= lo:
            result[-1][1] = max(hi, result[-1][1])
        else:
            result.append([lo, hi])
    return result


def _common(left, right):
    """None means unconstrained, [] means the evidence is incompatible."""
    if left is None:
        return right
    if right is None:
        return left
    return _merge((max(a, c), min(b, d)) for a, b in left for c, d in right)


def _interval(hit):
    lo, hi = hit["observed"]
    if type(lo) is not int or type(hi) is not int or lo < 0 or hi < lo:
        raise ValueError("Observed damage must be a non-negative integer interval")
    return lo, hi


def _ceildiv(x, y):
    return -(-x // y)


def infer_physical(hits, *, jitter=(-5, 5), unbroken=(1, 5), critical_multiplier=2):
    """Invert max(1, floor(k * net) + jitter) for hits on one target.

    net is attack minus effective defense, *not* panel attack. Unbroken
    damage is a separate branch and can give no precise defense estimate.
    The endpoints are observations whose support must be fully explained.
    """
    if (len(jitter) != 2 or len(unbroken) != 2 or jitter[0] > jitter[1]
            or any(type(n) is not int for n in (*jitter, *unbroken))
            or not 1 <= unbroken[0] <= unbroken[1]
            or type(critical_multiplier) not in (int, float)
            or not math.isfinite(critical_multiplier) or critical_multiplier < 1):
        raise ValueError("Invalid inverse physical model")
    positive, unbroken_possible = None, True
    ignored, used = [], []
    seen = set()
    for hit in hits:
        if hit["id"] in seen:
            raise ValueError("Deduplicate repeated observations before inverse fitting")
        seen.add(hit["id"])
        if (hit.get("censored") or hit.get("evaded") or hit.get("layer") not in ("L1", "L2")
                or hit["layer"] == "L2" and hit.get("displayed_element") is None):
            ignored.append(hit["id"])
            continue
        element = hit.get("displayed_element", 0)
        if type(element) is not int or element < 0 or (hit["layer"] == "L1" and element != 0):
            raise ValueError("Invalid elemental component for the evidence layer")
        lo, hi = (value - element for value in _interval(hit))
        if lo < 0:
            raise ValueError("Displayed element exceeds observed total")
        k = Fraction(str(critical_multiplier)) if hit.get("critical") else Fraction(1)
        left = max(1, math.ceil((hi - jitter[1]) / k)) if hi > 1 else 1
        right = math.ceil((lo - jitter[0] + 1) / k) - 1
        support = [[left, right]] if left <= right and lo >= 1 else []
        positive = _common(positive, support)
        unbroken_possible &= unbroken[0] <= lo <= hi <= unbroken[1]
        used.append({"id": hit["id"], "display_minus_element": [lo, hi],
                     "positive_net_support": support})
    return {"positive_net_support": positive, "unbroken_possible": unbroken_possible if used else None,
            "included": used, "excluded": ignored,
            "assumption": "同攻防、无减伤无额外物伤。扣除已显示元素后，仅检验净物理区间，末击截断及闪避不拟合。"}


def _element_support(hit, flat, pct, bonus, resistance, multiplier):
    """Solve a nested-floor formula without scanning all possible attack values."""
    displayed = hit["displayed_element"]
    if any(type(i) is not int or i < 0 for i in (flat, pct, resistance, displayed, bonus, multiplier)):
        raise ValueError("Element fit expects non-negative integer terms")
    if pct == 0 or multiplier == 0:
        raise ValueError("Positive element multiplier and attack percentage required")

    def threshold(value):
        before_crit = _ceildiv(value + resistance, multiplier)
        before_bonus = _ceildiv(before_crit * 100, 100 + bonus)
        return max(0, _ceildiv((before_bonus - flat) * 100, pct))

    return threshold(displayed) if displayed else 0, threshold(displayed + 1) - 1


def infer_attack(hits, catalog, *, effective_defense=None, resist=None,
                 artifact_bonus_pct=(0,), element_crit_multiplier=1,
                 critical_multiplier=2, jitter=(-5, 5), unbroken=(1, 5)):
    """Find compatible integer attack intervals for a single attacker and target.

    L2 records supply an explicit effect_id. Each ID must use one consistent
    rank, flat source and bonus in all occurrences. Absence of a bonus list
    means no enhancement. Pass an explicit resistance per element to use L2
    elemental measurements. Never invent unknown active levels or panel stats.
    """
    hits = list(hits)
    if effective_defense is not None and (type(effective_defense) is not int or effective_defense < 0):
        raise ValueError("Defense must be a non-negative integer or null")
    if not artifact_bonus_pct:
        raise ValueError("At least one weapon bonus hypothesis required")
    effects = {row["id"]: row for row in catalog}
    physical = infer_physical(hits, jitter=jitter, unbroken=unbroken,
                              critical_multiplier=critical_multiplier)
    net = physical["positive_net_support"]
    possible = None
    if net is not None:
        if effective_defense is not None:
            possible = [[lo + effective_defense, hi + effective_defense] for lo, hi in net]
            if physical["unbroken_possible"]:
                possible = _merge([[0, effective_defense], *possible])
        elif not physical["unbroken_possible"] and not net:
            possible = []
    grouped, skipped = {}, []
    for hit in hits:
        if hit.get("layer") != "L2" or hit.get("censored") or hit.get("evaded"):
            continue
        effect = effects.get(hit.get("effect_id"))
        if (not effect or hit.get("displayed_element") is None
                or (resist or {}).get(effect["element"]) is None):
            skipped.append(hit["id"])
            continue
        grouped.setdefault(effect["id"], []).append(hit)
    details, element_only = [], None
    for effect_id, group in grouped.items():
        row = effects[effect_id]
        flat_options = [(rank, value, "table") for rank, value in enumerate(row["flat_by_rank"], 1)]
        if "item_description_flat" in row:
            flat_options.append((1, row["item_description_flat"], "description"))
        bonuses = artifact_bonus_pct if row["category"] == "artifact" else [0]
        matches = []
        for rank, flat, source in flat_options:
            for bonus in sorted(set(bonuses)):
                bounds = None
                for hit in group:
                    if (hit.get("rank", rank) != rank or hit.get("flat_source", source) != source
                            or hit.get("bonus_pct", bonus) != bonus):
                        bounds = []
                        break
                    multiplier = element_crit_multiplier if hit.get("critical") else 1
                    lo, hi = _element_support(hit, flat, row["attack_pct"], bonus,
                                              resist[row["element"]], multiplier)
                    bounds = _common(bounds, [[lo, hi]] if lo <= hi else [])
                if bounds:
                    matches.append({"rank": rank, "flat": flat, "flat_source": source,
                                    "bonus_pct": bonus, "support": bounds})
        support = _merge(interval for m in matches for interval in m["support"])
        details.append({"effect_id": effect_id, "name": row["name"],
                        "observations": [h["id"] for h in group], "alternatives": matches})
        element_only = _common(element_only, support)
    possible = _common(possible, element_only)
    if effective_defense is None and possible and net and not physical["unbroken_possible"]:
        # A non-negative defense can only reduce the physical base.
        possible = _merge((max(a, net[0][0]), b) for a, b in possible)
    for item in details:
        item["alternatives"] = [m for m in item["alternatives"] if _common(m["support"], possible)]
    return {"physical": physical, "element_only_support": element_only,
            "joint_attack_support": possible, "effects": details, "unresolved_elements": skipped,
            "conditions": {"effective_defense": effective_defense, "effective_resist": resist,
                "artifact_bonus_pct": list(artifact_bonus_pct), "element_crit_multiplier": element_crit_multiplier,
                "critical_multiplier": critical_multiplier, "jitter": list(jitter), "unbroken": list(unbroken)},
            "interpretation": "条件反推。元素按攻击比例取整加固定值，再乘增幅取整，应用候选暴击后扣抗。"
                              "空数组表示这些假设无法共同解释样本，null 表示没有足够约束。拟合值不更新人物面板。"}


def fit_cases(cases, db):
    """Separate CLI for partial inversions; never added to validation scores."""
    catalog = apk_damage_catalog(db)
    return [{"id": case["id"], **infer_attack(case["hits"], catalog, **case.get("conditions", {}))}
            for case in cases]


def predict_observation(hit, profile):
    """Use only known inputs for the particular damage segment being tested."""
    layer = hit["layer"]
    if profile not in PROFILES:
        raise ValueError("Unknown profile")
    if (layer not in ("L1", "L2", "L3") or hit.get("censored") or hit.get("evaded")
            or hit.get("net_physical_base") is None):
        return None
    base = hit["net_physical_base"]
    defense = hit.get("target_defense")
    if layer == "L3":
        scale = hit.get("pet_scale", 1)
        if profile == "baseline" and defense is None:
            return None
        defense = defense if profile == "baseline" else 0
        base = base * scale - defense
    if layer == "L2" and hit.get("displayed_element") is None:
        return None
    if layer == "L2" and profile == "baseline":
        physical = (0, 0)
    else:
        critical = (2 if profile == "calibrated" else 1.5) if hit.get("critical") else 1
        # Old models apply crit before defense. An observed net anchor alone
        # doesn't identify their crit prediction when enemy defense is missing.
        if profile != "calibrated" and critical != 1:
            if defense is None:
                return None
            base = (base + defense) * critical - defense
        else:
            base *= critical
        if profile == "calibrated":
            physical = observed_physical_bounds(base)
        elif profile == "historical" and layer != "L3":
            physical = (int(max(0, base) + 1), int(max(0, base) + 5))
        else:
            value = max(0 if layer == "L2" else 1, int(base))
            physical = (value, value)
    # Displayed element is already an observed component. Raw element and resist
    # are required to compare hypotheses for elemental criticals themselves.
    element = hit.get("displayed_element", 0)
    return tuple(max(1, v + element) for v in physical)


def assess_layers(cases):
    result = {}
    owners = {}
    seen = {}
    for case in cases:
        split = case["split"]
        battle = case.get("battle_id", case["id"])
        if split not in ("calibration", "validation") or owners.setdefault(battle, split) != split:
            raise ValueError("All screenshots from the same battle must stay in one split")
        for hit in case.get("observations", []):
            layer, id = hit["layer"], hit["id"]
            if layer not in ("L1", "L2", "L3", "L4", "L5", "L6"):
                raise ValueError("Invalid evidence layer")
            key = (battle, id)
            if key in seen:
                if seen[key] != hit:
                    raise ValueError(f"Conflicting observations for {battle}/{id}")
                continue
            seen[key] = hit
            group = result.setdefault(split, {}).setdefault(layer, {"battle_ids": set(), "parameters_unverified": set(),
                "observation_count": 0, "sequences": [], "profiles": {profile: [] for profile in PROFILES}})
            group["battle_ids"].add(battle)
            group["observation_count"] += 1
            group["parameters_unverified"].update(hit.get("unknown", ()))
            if layer == "L4" and hit.get("actors"):
                group["sequences"].append({"battle_id": battle, "actors": hit["actors"],
                    "dodge_seen": hit.get("observed_dodge"), "scope": "局部连续结算，无全场频率和速度"})
            for profile, rows in group["profiles"].items():
                prediction = predict_observation(hit, profile)
                if prediction is None:
                    continue
                lo, hi = _interval(hit)
                a, b = prediction
                midpoint = (lo + hi) / 2
                absolute = abs((a + b) / 2 - midpoint)
                rows.append({"battle_id": battle, "id": id, "observed": [lo, hi], "prediction": [a,b],
                             "midpoint_absolute_error": absolute,
                             "relative_error": absolute / abs(midpoint) if midpoint else None,
                             "interval_covered": a <= lo and b >= hi})
    for layers in result.values():
        for group in layers.values():
            group["battle_count"] = len(group.pop("battle_ids"))
            group["parameters_unverified"] = sorted(group["parameters_unverified"])
            # Profiles with missing inputs must not win by skipping the harder hits.
            shared = set.intersection(*({(r["battle_id"], r["id"]) for r in rows}
                                        for rows in group["profiles"].values()))
            group["common_samples"] = len(shared)
            for profile, rows in group["profiles"].items():
                relative = [row["relative_error"] for row in rows if row["relative_error"] is not None]
                common = [r for r in rows if (r["battle_id"], r["id"]) in shared]
                group["profiles"][profile] = {"samples": len(rows), "interval_midpoint_mae":
                    mean(row["midpoint_absolute_error"] for row in rows) if rows else None,
                    "unscored": group["observation_count"] - len(rows),
                    "common_interval_midpoint_mae": mean(r["midpoint_absolute_error"] for r in common) if common else None,
                    "mean_relative_error": mean(relative) if relative else None,
                    "full_interval_coverage": mean(row["interval_covered"] for row in rows) if rows else None,
                    "details": rows}
    return result


def validate(cases, trials=16, seed=0):
    if type(trials) is not int or not 1 <= trials <= 20000:
        raise ValueError("trials must be in 1..20000")
    cases = list(cases)
    output = {"calibration": {}, "validation": {}, "skipped": [], "seed": seed, "trials": trials,
              "scope": "L2 使用战报已显示的元素量检验物理组成，不能独立验证元素公式。"
                       "旧模型的暴击预测如缺目标防御则跳过。比较误差时优先使用同一组观测。"
                       "完整对战区间是指定随机种子下的样本范围，不是置信区间。",
              "local_evidence": assess_layers(cases)}
    groups = {"calibration": [], "validation": []}
    seen = set()
    scored_battle_ids = {}
    for case in cases:
        id = case["id"]
        if id in seen or case["split"] not in groups:
            raise ValueError("Each battle needs a unique ID and exactly one split")
        seen.add(id)
        missing = [key for key in ("player", "enemies", "observed", "source") if not case.get(key)]
        actors = [("player", case.get("player")), ("pet", case.get("pet"))]
        actors.extend((f"enemy[{i}]", actor) for i, actor in enumerate(case.get("enemies") or []))
        for name, actor in actors:
            if actor is None and name in ("player", "pet"):
                continue
            missing.extend(f"{name}.{k}" for k in ("attack", "defense", "hp")
                           if (actor or {}).get(k) is None)
            for attr in ("crit", "dodge"):
                if (actor or {}).get(f"{attr}_rating") and actor.get(f"{attr}_rate") is None:
                    missing.append(f"{name}.{attr}_rate")
        if case.get("observed") and not any(case["observed"].get(k) is not None for k in (*OUTCOMES, "win", "outcome")):
            missing.append("observed.metrics")
        battle_id = case.get("battle_id", id)
        if missing or case.get("unknown_inputs"):
            output["skipped"].append({"id": id, "missing": missing + case.get("unknown_inputs", [])})
            continue
        payload = {k: case.get(k) for k in ("player", "enemies", "pet", "rules", "observed")}
        if battle_id in scored_battle_ids:
            if scored_battle_ids[battle_id] != payload:
                raise ValueError(f"Conflicting complete reports for {battle_id}")
            continue
        groups[case["split"]].append(case)
        scored_battle_ids[battle_id] = payload

    def score(case, profile, overrides=None, include_details=False):
        player = scenario_actor(case["player"])
        enemies = [scenario_actor(enemy) for enemy in case["enemies"]]
        pet = scenario_actor(case["pet"]) if case.get("pet") else None
        rules = case.get("rules", {})
        if {"profile", *MECHANISMS, "unbroken_jitter", "pet_jitter",
            "physical_crit_multiplier", "element_crit_multiplier"} & rules.keys():
            raise ValueError("Rules cannot force a model comparison profile or mechanism")
        samples = [duel(player, enemies, random.Random(seed + i), pet=pet, profile=profile,
                        **rules, **(overrides or {})) for i in range(trials)]
        observed = {key: value for key, value in case["observed"].items() if value is not None}
        if "outcome" in observed:
            if observed["outcome"] not in ("death", "timeout", "win"):
                raise ValueError("Unknown observed outcome")
            if observed.setdefault("win", observed["outcome"] == "win") != (observed["outcome"] == "win"):
                raise ValueError("Inconsistent observed outcome and win flag")
        errors = {key: abs(mean(sample[key] for sample in samples) - observed[key])
                  for key in OUTCOMES if key in observed}
        if "win" in observed:
            wins = sum(sample["win"] for sample in samples)
            errors["win_error"] = int(2 * wins != trials and (2 * wins > trials) != observed["win"])
            if 2 * wins == trials:
                errors["win_error"] = 0.5
        if "outcome" in observed:
            errors["outcome_mismatch_fraction"] = mean(r["outcome"] != observed["outcome"] for r in samples)
        if not include_details:
            return errors
        fields = {}
        for key in OUTCOMES:
            if key not in observed:
                continue
            low, high = min(s[key] for s in samples), max(s[key] for s in samples)
            fields[key] = {"range": [low, high], "covers": low <= observed[key] <= high,
                           "relative_error": errors[key] / abs(observed[key]) if observed[key] else None}
        return {"id": case["id"], "errors": errors, "details": fields,
                "layer": "L6" if len(enemies) > 1 else "L5"}

    for split, rows in groups.items():
        for profile in PROFILES:
            errors = [score(case, profile, include_details=True) for case in rows]
            keys = set().union(*(record["errors"] for record in errors))
            aggregate = {key: [record["errors"][key] for record in errors if key in record["errors"]] for key in keys}
            per_layer = {}
            for layer in ("L5", "L6"):
                layer_rows = [r for r in errors if r["layer"] == layer]
                layer_fields = set().union(*(row["details"] for row in layer_rows))
                measurements = {}
                for key in sorted(layer_fields):
                    subset = [r for r in layer_rows if key in r["details"]]
                    relative = [r["details"][key]["relative_error"] for r in subset
                                if r["details"][key]["relative_error"] is not None]
                    measurements[key] = {"samples": len(subset), "mae": mean(r["errors"][key] for r in subset),
                                         "mean_relative_error": mean(relative) if relative else None,
                                         "interval_coverage": mean(r["details"][key]["covers"] for r in subset)}
                per_layer[layer] = {"battles": len(layer_rows), "measurements": measurements}
            output[split][profile] = {"cases": len(rows), "case_errors": errors, "by_layer": per_layer, "metrics": {
                key: {"observations": len(values), "mae": mean(values)}
                for key, values in sorted(aggregate.items())}}
        # Effects interact. Each delta changes one historical switch while holding the others.
        output[split]["historical_ablation"] = {
            mechanism: [{"id": case["id"], "delta_error": {
                key: difference - base[key] for key, difference in score(case, "historical", {mechanism: setting}).items()
            }} for case, base in zip(rows, (row["errors"] for row in output[split]["historical"]["case_errors"]))]
            for mechanism, setting in MECHANISMS.items()}
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--trials", type=int, default=16)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--inverse", action="store_true",
                        help="Infer conditional attack intervals for [{id,hits,conditions}] using the local APK data")
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.inverse:
        import sqlite3
        from contextlib import closing
        path = Path(__file__).resolve().parents[1] / "凡人传说.sqlite3"
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            result = fit_cases(cases, db)
    else:
        result = validate(cases, args.trials, args.seed)
    print(json.dumps(result, indent=2, ensure_ascii=False))
