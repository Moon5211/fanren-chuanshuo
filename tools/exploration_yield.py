"""Aggregate measured exploration batches and project resource objectives."""
import argparse
import json
import math
from collections import defaultdict
from pathlib import Path


def batches(evidence):
    for map_name, row in evidence["maps"].items():
        yield {"map": map_name, "source": evidence["source"], **row}
    yield from evidence.get("additional_batches", ())


def summarize(samples, daily_rounds, recipe=None, inventory=None, weights=None):
    if daily_rounds < 0:
        raise ValueError("Daily rounds cannot be negative")
    grouped = defaultdict(lambda: defaultdict(list))
    for batch in samples:
        rounds = batch["rounds"]
        if type(rounds) is not int or rounds <= 0:
            raise ValueError("Batch rounds must be a positive integer")
        for item, total in batch["totals"].items():
            if type(total) is not int or total < 0:
                raise ValueError("Observed totals must be nonnegative integers")
            grouped[batch["map"]][item].append((total, rounds, batch["source"]))
    results = {}
    for map_name, materials in grouped.items():
        observed = {}
        for item, rows in materials.items():
            total = sum(row[0] for row in rows)
            rounds = sum(row[1] for row in rows)
            per_round = total / rounds
            spread = [100 * amount / count for amount, count, _ in rows]
            observed[item] = {"samples": len(rows), "rounds": rounds, "per_round": per_round,
                              "per_100_rounds": 100 * per_round, "per_day": daily_rounds * per_round,
                              "batch_spread_per_100": [min(spread), max(spread)] if len(rows) > 1 else None,
                              "confidence": "单一来源" if len({row[2] for row in rows}) == 1 else "多个来源",
                              "sources": sorted({row[2] for row in rows})}
        results[map_name] = {"materials": observed}
        if recipe:
            deficits = {key: max(0, count - (inventory or {}).get(key, 0)) for key, count in recipe.items()}
            missing = [key for key, count in deficits.items() if count and key not in observed]
            no_observed_drops = [key for key, count in deficits.items() if count and key in observed
                                 and not observed[key]["per_round"]]
            work = {key: math.ceil(count / observed[key]["per_round"]) for key, count in deficits.items()
                    if count and key in observed and observed[key]["per_round"]}
            results[map_name]["recipe"] = {"deficits": deficits, "missing": missing,
                "zero_in_observed_batches": no_observed_drops, "rounds_by_material": work,
                "projected_rounds": None if missing or no_observed_drops else max(work.values(), default=0)}
        if weights:
            missing = [key for key, weight in weights.items() if weight and key not in observed]
            results[map_name]["weighted_objective"] = {"missing": missing, "points_per_day":
                None if missing else sum(weight * observed[key]["per_day"] for key, weight in weights.items() if weight)}
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--daily-rounds", type=int, required=True)
    parser.add_argument("--scenario", type=Path, help="Optional JSON recipe, inventory, weights and additional_batches")
    args = parser.parse_args()
    evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    scenario = json.loads(args.scenario.read_text(encoding="utf-8")) if args.scenario else {}
    samples = [*batches(evidence), *scenario.get("additional_batches", ())]
    maps = summarize(samples, args.daily_rounds, scenario.get("recipe"),
                     scenario.get("inventory"), scenario.get("weights"))
    recipes = {name: row["recipe"]["projected_rounds"] for name, row in maps.items() if "recipe" in row}
    objectives = {name: row["weighted_objective"]["points_per_day"] for name, row in maps.items()
                  if "weighted_objective" in row}
    output = {"maps": maps,
              "recipe_rank_comparable_maps": sorted((name for name in recipes if recipes[name] is not None),
                                                    key=recipes.get),
              "objective_rank_comparable_maps": sorted((name for name in objectives if objectives[name] is not None),
                                                       key=objectives.get, reverse=True)}
    print(json.dumps(output, indent=2, ensure_ascii=False))
