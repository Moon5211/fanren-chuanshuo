"""Score the three profiles on the same independently recorded battle inputs."""
import argparse
import json
import random
from pathlib import Path
from statistics import mean

if __package__:
    from .combat import duel, scenario_actor
else:
    from combat import duel, scenario_actor

PROFILES = ("baseline", "historical", "candidate")
OUTCOMES = ("rounds", "damage_taken", "remaining_hp", "damage_done", "remaining_enemy_hp")
MECHANISMS = {"proc_mode": "independent", "physical_jitter": (0, 0), "spell_physical": False,
              "pet_follows_owner": False, "pet_true_damage": False}


def validate(cases, trials=16, seed=0):
    if not 1 <= trials <= 20000:
        raise ValueError("trials must be in 1..20000")
    output = {"calibration": {}, "validation": {}, "skipped": [], "seed": seed, "trials": trials}
    groups = {"calibration": [], "validation": []}
    seen = set()
    for case in cases:
        id = case["id"]
        if id in seen or case["split"] not in groups:
            raise ValueError("Each battle needs a unique ID and exactly one split")
        seen.add(id)
        missing = [key for key in ("player", "enemies", "observed", "source") if not case.get(key)]
        if missing or case.get("unknown_inputs"):
            output["skipped"].append({"id": id, "missing": missing + case.get("unknown_inputs", [])})
        else:
            groups[case["split"]].append(case)

    def score(case, profile, overrides=None):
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
        return errors

    for split, rows in groups.items():
        for profile in PROFILES:
            errors = [{"id": case["id"], "errors": score(case, profile)} for case in rows]
            keys = set().union(*(record["errors"] for record in errors))
            aggregate = {key: [record["errors"][key] for record in errors if key in record["errors"]] for key in keys}
            output[split][profile] = {"cases": len(rows), "case_errors": errors, "metrics": {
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
