"""Use supplied map waves, or query fog-sea guards and personal artifact scenarios.

  python tools/map_case.py --sea 漄海前域 --progress 1500 --refined 12039
  python tools/map_case.py --artifact-case case.json

An artifact case contains core_item_ids (tableitem, not tableminehe), attack,
defense, and optionally missing_hp, shape, base_fixed_damage, base_attack_pct,
base_trigger_pct, enemy_max_hp, previous_nonpet_damage. All damage is pre-mitigation.
"""
import argparse
import json
import math
from fractions import Fraction
from pathlib import Path

if __package__:
    from .combat import (PROFILES, Actor, apply_talisman, compare_plans, evaluate, observed_physical_bounds,
                         scenario_actor)
else:
    from combat import (PROFILES, Actor, apply_talisman, compare_plans, evaluate, observed_physical_bounds,
                        scenario_actor)

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {"枉死地狱", "始皇天", "火山地狱", "极风天"}


def _read_section(name):
    root = ROOT / "data"
    index = json.loads((root / "latest.json").read_text(encoding="utf-8"))["indexes"]
    parts = index[name]
    if isinstance(parts, str):
        return json.loads((root / parts).read_text(encoding="utf-8"))
    return [row for part in parts for row in json.loads((root / part).read_text(encoding="utf-8"))]


def fog_sea_lookup(name, *, progress=None, refined=(), source=None):
    """Use static area thresholds, keeping the two NPC identities separate."""
    sea = _read_section("combat_apk_rules")["fog_sea"] if source is None else source
    name = name.replace("涯海", "漄海")
    areas = [(key, region, guard, cap) for key, region, guard, cap in sea["areas"]
             if name in (region, region[:-2])]
    if not areas:
        raise ValueError("Expected an exact sea or area name")
    if progress is not None and (len(areas) != 1 or type(progress) is not int
                                 or not 0 <= progress <= areas[0][3]):
        raise ValueError("Exploration progress requires one area and a value within its cap")
    if any(type(item) is not int for item in refined) or set(refined) - {r[4] for r in sea["lucky_rewards"]}:
        raise ValueError("Unknown refined reward ID")
    water, level, realm, palace, treasury, _ = next(row for row in sea["sea"] if areas[0][0] in row[5])
    result = {"source": sea["version"], "sea": water, "realm_id": level, "realm": realm,
              "palace": {"npc_id": palace, "name": water + "龙宫龙族强者"},
              "treasury_id": treasury, "areas": [], "missing": ["攻防血", "出场波次", "战斗规则"],
              "scope": sea["limits"] + sea["lucky_formula"]}
    if level == sea["sea"][0][1]:
        result["artifact_merit"] = sea["artifact_merit"]
    for key, region, guard, cap in areas:
        islands = []
        for area, order, need, item, code, stat, points in sea["lucky_rewards"]:
            if area != key:
                continue
            islands.append({"order": order, "threshold": need, "item": item, "item_id": code,
                            "stat": stat, "first_only": points, "marked_refined": code in refined,
                            "potential_gain_if_unclaimed": 0 if code in refined else points,
                            "progress_needed": None if progress is None else max(0, need - progress)})
        result["areas"].append({"area_id": key, "name": region, "exploration_cap": cap,
                                "guard": {"npc_id": guard, "name": region + "龙宫强者"},
                                "islands": islands})
    return result


# Values are typed inputs, not a generic "attack bonus". In particular, pet damage
# cannot be used for 白虹 and the enemy's initial *maximum* HP is required for 墨魂.
_CORE_RULES = {
    4: ("heal", ("attack",)), 34: ("heal", ("defense",)),
    33: ("bonus_damage", ("enemy_max_hp",)), 29: ("bonus_damage", ("attack",)),
    36: ("bonus_damage", ("previous_nonpet_damage",)),
    30: ("increase", ("attack",)), 37: ("increase", ("defense", "wuxing_defense")),
    31: ("decrease", ("enemy_defense",)), 32: ("decrease", ("enemy_attack",)),
    35: ("decrease", ("enemy_wuxing_defense",)),
}


def _interval(raw):
    """Adjacent integers only. This does not assert the game's rounding mode."""
    return [math.floor(raw), math.ceil(raw)]


def artifact_case(case, *, catalog=None):
    """Project a single activation, preserving the scope of the available evidence.

    For a shape scenario supply base fields *before* the shape modifier; the
    shown alternatives are not added to the observed panel. Five-element defense
    is one specified element's value, never a sum across resistances.
    """
    rows = _read_section("artifact_effects") if catalog is None else catalog
    cores = {r["item_id"]: r for r in rows if r["system"] == "minehe"}
    shapes = {r["name"]: r for r in rows if r["system"] == "mineshape"}
    chosen = case["core_item_ids"]
    if (not isinstance(chosen, list) or not chosen or any(type(key) is not int or key not in cores for key in chosen)
            or len(chosen) != len(set(chosen))):
        raise ValueError("Provide one or more distinct core item IDs")
    shape = shapes.get(case.get("shape"))
    if case.get("shape") is not None and not shape:
        raise ValueError("Unknown artifact shape")
    for attr in {key for _, keys in _CORE_RULES.values() for key in keys} | {
            "missing_hp", "base_fixed_damage", "base_trigger_pct", "base_attack_pct"}:
        value = case.get(attr)
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(f"Expected nonnegative integer {attr}")
    if case.get("enemy_max_hp") == 0 or (case.get("base_trigger_pct") or 0) > 100:
        raise ValueError("Invalid enemy maximum HP or trigger chance")
    shape_rule = shape["type"] if shape else None
    ratio = Fraction(str(shape["percent"])) / 100 if shape else 0
    result = {"scope": "一次发动的边际量，未扣抗性、免疫、减伤。区间仅示未取整数的上下整数。"
                       "五行防御按给定单系计算，雷系适用性未知。形制只对未含形制加成的基础值作假设。",
              "shape": shape, "effects": [], "shape_scenarios": {}}
    variations = result["shape_scenarios"]
    if shape_rule == 1:
        # Historical TapTap note (2023-08-21) suggests fixed damage only.
        variations["guide"] = "https://www.taptap.cn/moment/434707947877043493"
        variations["missing"] = [k for k in ("base_fixed_damage", "attack", "base_attack_pct")
                                 if case.get(k) is None]
        if case.get("base_fixed_damage") is not None:
            base = case["base_fixed_damage"]
            variations["guide_fixed_only_increase"] = _interval(base * ratio)
            if not variations["missing"]:
                total = base + Fraction(case["attack"] * case["base_attack_pct"], 100)
                variations["if_also_scaled_increase"] = _interval(total * ratio)
    elif shape_rule == 2:
        variations["stun"] = {"chance_pct": shape["percent"], "turns": 1, "limit_per_battle": 1,
                              "unknown": "判定时机、免疫"}
    elif shape_rule == 3:
        base = case.get("base_trigger_pct")
        if base is None:
            variations["missing"] = ["base_trigger_pct"]
        else:
            variations["additive_pct"] = min(100, base + shape["percent"])
            variations["relative_pct"] = min(100, float(base * (1 + ratio)))
    healing = {}
    for item_id in chosen:
        row = cores[item_id]
        kind, keys = _CORE_RULES[row["type"]]
        output = {"core": row, "kind": kind, "amount_by_basis": {},
                  "missing": [key for key in keys if case.get(key) is None]}
        for key in keys:
            if key in output["missing"]:
                continue
            raw = case[key] * Fraction(str(row["percent"])) / 100
            output["amount_by_basis"][key] = _interval(raw)
            if kind == "heal":
                if shape_rule == 4:
                    raw *= 1 + ratio
                    output["with_shape_healing"] = _interval(raw)
                if case.get("missing_hp") is not None:
                    output["effective_healing"] = _interval(min(raw, case["missing_hp"]))
                healing[item_id] = raw
        result["effects"].append(output)
    if len(healing) > 1:
        result["highest_unrounded_healing_before_cap"] = [key for key, v in healing.items()
                                                          if v == max(healing.values())]
    return result


def sensitivity(player, pet, talisman, reference, seed, *, total_hp=3000000, trials=16):
    if type(total_hp) is not int or total_hp < 2:
        raise ValueError("Hypothetical pool requires at least two integer hit points")
    hero = apply_talisman(player, talisman) if talisman.get("active") is not False else player
    rows = []
    for defense in (0, 50000):
        for waves in (1, 2):
            # Hold the total HP, seed and trial count fixed when varying wave count.
            base, remainder = divmod(total_hp, waves)
            opponents = [Actor(reference, defense, base + (i < remainder), speed=hero.speed + 1)
                         for i in range(waves)]
            for profile in PROFILES:
                sample = evaluate(hero, opponents, pet=pet, profile=profile, seed=seed, trials=trials)
                rows.append({"profile":profile,"defense_assumption":defense,"waves":waves,
                             "hypothetical_total_hp":sum(enemy.hp for enemy in opponents), **sample})
    return rows


def assess(case):
    player = scenario_actor(case["player"])
    pet = scenario_actor(case["pet"]) if case.get("pet") else None
    output = []
    for row in json.loads((ROOT / "verified_map_thresholds.json").read_text(encoding="utf-8")):
        if row["map"] not in TARGETS:
            continue
        target = row["map"] + row["direction"] + "域"
        supplied = case.get("opponents", {}).get(target)
        missing = ["各波守关怪生命/防御", "完整阵容、出手与血量继承规则",
                   "双方技能与生效概率、宠物结算", "有效暴击率、闪避率"]
        envelopes = []
        for talisman in case["talismans"]:
            hero = apply_talisman(player, talisman) if talisman.get("active") is not False else player
            defense = hero.defense
            incoming = max(1, row["value"] - defense)
            # Conditional single-opponent projection only. Incoming attack uses the
            # author reference as a hypothesis, not a measured enemy stat.
            hits_before_death = math.ceil(hero.hp / incoming) - 1
            bounds = observed_physical_bounds(row["value"] - defense)
            turns = [min(50, math.ceil(hero.hp / value) - 1) for value in reversed(bounds)]
            guaranteed_turns_under_assumptions = min(50, hits_before_death)
            envelopes.append({
                "talisman": talisman["name"], "defense": defense,
                "assumed_enemy_basic_damage": incoming,
                "calibrated_incoming_support": bounds,
                "calibrated_enemy_first_turns": turns,
                "nonlethal_hits": hits_before_death,
                "outgoing_turn_budget_enemy_first": guaranteed_turns_under_assumptions,
                "basic_only_hp_budget_hero_zero_enemy_defense": guaranteed_turns_under_assumptions *
                hero.attack,
            })
        result = {"map": target, "author_reference": row["value"], "source_image": row["source_image"],
                  "conditional_screening": envelopes, "win_probability": None}
        if supplied:
            if supplied.get("kind", "gate") != "gate":
                raise ValueError("Only ordinary map guards can populate map targets")
            enemies = [scenario_actor(wave) for wave in supplied["waves"]]
            if not enemies:
                raise ValueError("Missing supplied map guards")
            rules = supplied.get("rules", {})
            result["simulation"] = compare_plans(player, enemies, case["talismans"], pet=pet,
                                                seed=case.get("seed", 0), trials=case.get("trials", 1), **rules)
            result["parameter_sources"] = supplied.get("sources", [])
            result["missing"] = supplied.get("missing", [])
            result["status"] = "给定守卫情景，非实测通关"
        else:
            result.update(status="需战报才能确定", missing=missing, expected_kill_rounds=None,
                          minimum_attack=None, minimum_defense=None, minimum_hp=None,
                          sensitivity={t["name"]: sensitivity(player, pet, t, row["value"], case.get("seed", 0),
                                                               total_hp=case.get("hypothetical_total_hp", 3000000),
                                                               trials=case.get("sensitivity_trials", 16))
                                       for t in case["talismans"]})
        output.append(result)
    return {"targets": output, "furthest_confirmed": None,
            "unlock": {"枉死地狱东域": "开该图三星出窍，用户实测确认"},
            "screening_assumptions": ["单敌人先手，无闪避、回血及额外伤害，推测参考值暂作普通攻击。",
                                      "敏感性分析固定总血量并假设敌方先手，分波共享50回合与生命。假想血防非怪物实测。",
                                      "暴击、闪避面板无通用转换率，未给有效率时按零增益情景；符箓生效条件须另核。",
                                      "仅用于排序与量化当前需要的实战信息。预算未计宠物。"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("panel", type=Path, nargs="?")
    mode.add_argument("--sea")
    mode.add_argument("--artifact-case", type=Path)
    parser.add_argument("--progress", type=int)
    parser.add_argument("--refined", nargs="+", type=int)
    args = parser.parse_args()
    if args.sea:
        result = fog_sea_lookup(args.sea, progress=args.progress, refined=args.refined or ())
    else:
        if args.refined or args.progress is not None:
            parser.error("--progress and --refined require --sea")
        case = json.loads((args.panel or args.artifact_case).read_text(encoding="utf-8"))
        result = assess(case) if args.panel else artifact_case(case)
    print(json.dumps(result, ensure_ascii=False, indent=2))
