"""Score the three profiles on the same independently recorded battle inputs."""
import argparse
import json
import random
from pathlib import Path
from statistics import mean

if __package__:
    from .combat import duel, observed_physical_bounds, scenario_actor
else:
    from combat import duel, observed_physical_bounds, scenario_actor

PROFILES = ("baseline", "historical", "candidate", "calibrated")
OUTCOMES = ("rounds", "damage_taken", "remaining_hp", "damage_done", "remaining_enemy_hp")
MECHANISMS = {"proc_mode": "independent", "physical_jitter": (0, 0), "spell_physical": False,
              "pet_follows_owner": False, "pet_true_damage": False}


def predict_observation(hit, profile):
    """Use only known inputs for the particular damage segment being tested."""
    layer = hit["layer"]
    if layer not in ("L1", "L2", "L3") or hit.get("censored") or hit.get("net_physical_base") is None:
        return None
    base = hit["net_physical_base"]
    if layer == "L3":
        scale = hit.get("pet_scale", 1)
        if profile == "baseline" and hit.get("target_defense") is None:
            return None
        base = base * scale - (hit.get("target_defense", 0) if profile == "baseline" else 0)
    if layer == "L2" and "displayed_element" not in hit:
        return None
    if layer == "L2" and profile == "baseline":
        physical = (0, 0)
    else:
        critical = (2 if profile == "calibrated" else 1.5) if hit.get("critical") else 1
        base *= critical
        if profile == "calibrated":
            physical = observed_physical_bounds(base)
        elif profile == "historical" and layer != "L3":
            physical = (int(max(0, base) + 1), int(max(0, base) + 5))
        else:
            value = max(1, int(base))
            physical = (value, value)
    # Displayed element is already an observed component. Raw element and resist
    # are required to compare hypotheses for elemental criticals themselves.
    element = hit.get("displayed_element", 0)
    return tuple(v + element for v in physical)


def assess_layers(cases):
    result = {}
    owners = {}
    seen = set()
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
                continue
            seen.add(key)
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
                lo, hi = hit["observed"]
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
            for profile, rows in group["profiles"].items():
                relative = [row["relative_error"] for row in rows if row["relative_error"] is not None]
                group["profiles"][profile] = {"samples": len(rows), "interval_midpoint_mae":
                    mean(row["midpoint_absolute_error"] for row in rows) if rows else None,
                    "mean_relative_error": mean(relative) if relative else None,
                    "full_interval_coverage": mean(row["interval_covered"] for row in rows) if rows else None,
                    "details": rows}
    return result


def validate(cases, trials=16, seed=0):
    if not 1 <= trials <= 20000:
        raise ValueError("trials must be in 1..20000")
    output = {"calibration": {}, "validation": {}, "skipped": [], "seed": seed, "trials": trials,
              "local_evidence": assess_layers(cases)}
    groups = {"calibration": [], "validation": []}
    seen = set()
    scored_battle_ids = set()
    for case in cases:
        id = case["id"]
        if id in seen or case["split"] not in groups:
            raise ValueError("Each battle needs a unique ID and exactly one split")
        seen.add(id)
        missing = [key for key in ("player", "enemies", "observed", "source") if not case.get(key)]
        if missing or case.get("unknown_inputs"):
            output["skipped"].append({"id": id, "missing": missing + case.get("unknown_inputs", [])})
        elif case.get("battle_id", id) not in scored_battle_ids:
            groups[case["split"]].append(case)
            scored_battle_ids.add(case.get("battle_id", id))

    def score(case, profile, overrides=None, include_details=False):
        player = scenario_actor(case["player"])
        enemies = [scenario_actor(enemy) for enemy in case["enemies"]]
        pet = scenario_actor(case["pet"]) if case.get("pet") else None
        rules = case.get("rules", {})
        if {"profile", *MECHANISMS} & rules.keys():
            raise ValueError("Rules cannot force a model comparison profile or mechanism")
        samples = [duel(player, enemies, random.Random(seed + i), pet=pet, profile=profile,
                        **rules, **(overrides or {})) for i in range(trials)]
        observed = case["observed"]
        errors = {key: abs(mean(sample[key] for sample in samples) - observed[key])
                  for key in OUTCOMES if key in observed}
        if "win" in observed:
            wins = sum(sample["win"] for sample in samples)
            errors["win_error"] = int(2 * wins != trials and (2 * wins > trials) != observed["win"])
            if 2 * wins == trials:
                errors["win_error"] = 0.5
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
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    print(json.dumps(validate(cases, args.trials, args.seed), indent=2, ensure_ascii=False))
