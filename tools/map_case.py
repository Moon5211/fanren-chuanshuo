"""Run a private panel against selected map references and observed/supplied waves."""
import argparse
import json
from pathlib import Path
from dataclasses import replace

from combat import Actor, compare_plans, evaluate, scenario_actor

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {"枉死地狱", "始皇天", "火山地狱", "极风天"}


def sensitivity(player, pet, talisman, reference, seed):
    hero = replace(player, attack=player.attack + talisman.get("attack", 0),
                   defense=player.defense + talisman.get("defense", 0))
    rows = []
    for defense in (0, 50000):
        for waves in (1, 2):
            for profile in ("baseline", "historical", "candidate"):
                # Probe output capacity using an enemy pool larger than achievable damage.
                opponents = [Actor(reference, defense, 100000000 // waves, speed=hero.speed + 1)] * waves
                # For two waves, split a fixed hypothetical total HP evenly.
                if waves == 2:
                    opponents = [replace(enemy, hp=1500000) for enemy in opponents]
                sample = evaluate(hero, opponents, pet=pet, profile=profile, seed=seed,
                                  trials=16 if profile == "historical" else 1)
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
            defense = player.defense + talisman.get("defense", 0)
            incoming = max(1, row["value"] - defense)
            # Conditional single-opponent projection only. Incoming attack uses the
            # author reference as a hypothesis, not a measured enemy stat.
            hits_before_death = int((player.hp - 1) // incoming)
            guaranteed_turns_under_assumptions = min(50, hits_before_death)
            envelopes.append({
                "talisman": talisman["name"], "defense": defense,
                "assumed_enemy_basic_damage": incoming,
                "nonlethal_hits": hits_before_death,
                "outgoing_turn_budget_enemy_first": guaranteed_turns_under_assumptions,
                "basic_only_hp_budget_hero_zero_enemy_defense": guaranteed_turns_under_assumptions *
                (player.attack + talisman.get("attack", 0)),
            })
        result = {"map": target, "author_reference": row["value"], "source_image": row["source_image"],
                  "conditional_screening": envelopes, "win_probability": None}
        if supplied:
            enemies = [scenario_actor(wave) for wave in supplied["waves"]]
            rules = supplied.get("rules", {})
            result["simulation"] = compare_plans(player, enemies, case["talismans"], pet=pet,
                                                seed=case.get("seed", 0), trials=case.get("trials", 1), **rules)
            result["parameter_sources"] = supplied.get("sources", [])
            result["missing"] = supplied.get("missing", [])
        else:
            result.update(status="需战报才能确定", missing=missing, expected_kill_rounds=None,
                          minimum_attack=None, minimum_defense=None, minimum_hp=None,
                          sensitivity={t["name"]: sensitivity(player, pet, t, row["value"], case.get("seed", 0))
                                       for t in case["talismans"]})
        output.append(result)
    return {"targets": output, "furthest_confirmed": None,
            "unlock": {"枉死地狱东域": "开该图三星出窍，用户实测确认"},
            "screening_assumptions": ["单敌人先手，无闪避、回血及额外伤害，推测参考值暂作普通攻击。",
                                      "仅用于排序与量化当前需要的实战信息。预算未计宠物。"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path)
    args = parser.parse_args()
    case = json.loads(args.panel.read_text(encoding="utf-8"))
    print(json.dumps(assess(case), ensure_ascii=False, indent=2))
