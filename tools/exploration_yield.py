"""Aggregate measured exploration batches and project resource objectives."""
import argparse
import json
import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

if __package__:
    from .discovery import ALIASES
else:
    from discovery import ALIASES


def batches(evidence):
    for map_name, row in evidence["maps"].items():
        yield {"map": map_name, "source": evidence["source"], **row}
    yield from evidence.get("additional_batches", ())


def _label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonempty name or source")
    return value.strip()


def _canonical(value):
    name = _label(value)
    return ALIASES.get(name, name)


def source_key(source):
    """Identify a public post independently of sharing links and fragments."""
    source = _label(source)
    url = urlsplit(source)
    if url.scheme not in ("https", "http") or not url.netloc:
        return source
    path = url.path.rstrip("/")
    host = url.netloc.lower()
    if host in ("www.taptap.cn", "taptap.cn", "m.taptap.cn") and path.startswith("/moment/"):
        return f"https://www.taptap.cn{path}"
    return urlunsplit((url.scheme, host, path, "", ""))


def _named(values, context):
    """Return one canonical key per material, keeping the caller's spelling."""
    result, labels = {}, {}
    for label, value in (values or {}).items():
        label = _label(label)
        key = _canonical(label)
        if key in result:
            raise ValueError(f"Two names for one ingredient in {context}: {key}")
        result[key] = value
        labels[key] = label
    return result, labels


_INVENTORY_FIELDS = ("before", "after", "consumed", "other_income")


def _inventory_sample(row):
    """Convert one audited, single-map stock interval to ordinary observed totals.

    Explicit zeros distinguish no changes from missing measurements. The four
    inputs use the same units; no stone fees or currency conversions belong here.
    """
    if "totals" in row:
        raise ValueError("库存明细与 totals 不能同时填写")
    if row.get("single_map") is not True or row.get("complete") is not True:
        raise ValueError("确认单图且收支无漏记后，填写 single_map=true 和 complete=true")
    area = _label(row.get("map"))
    if any(sep in area for sep in "、,，/+＋→|;；\n"):
        raise ValueError("库存记录只能填写一张地图")
    counts = {}
    for key in _INVENTORY_FIELDS:
        values = row.get(key)
        if not isinstance(values, dict) or not values:
            raise ValueError(f"库存明细 {key} 须逐项填写，已确认无变化请填 0")
        amounts, names = _named(values, key)
        if any(type(n) is not int or n<0 for n in amounts.values()):
            raise ValueError(f"库存明细 {key} 须为非负整数")
        if key == "before":
            labels = names
        elif amounts.keys() != labels.keys():
            raise ValueError(f"库存明细 {key} 的材料须与 before 一致，缺项不能按 0 处理")
        counts[key] = amounts
    if "灵石" in labels or "stone_basis" in row:
        raise ValueError("请将灵石单列为 totals 并注明 stone_basis，避免出窍费用重复计入")
    totals = {}
    for item, label in labels.items():
        amount = (counts["after"][item] - counts["before"][item]
                  + counts["consumed"][item] - counts["other_income"][item])
        if amount < 0:
            raise ValueError(f"{item} 还原的出窍掉落为负，请核对期间的收支")
        totals[label] = amount
    # The planner normalizes again after selecting batches. Keep the caller's
    # original measurements untouched, and return only one input representation.
    sample = {k:v for k,v in row.items() if k not in _INVENTORY_FIELDS}
    sample["totals"] = totals
    return sample


def _disputed(evidence):
    """Only exclude items omitted from the accepted totals for that batch."""
    excluded = defaultdict(set)
    for conflict in evidence.get("conflicts", ()):
        for alternative in conflict.get("alternatives", ()):
            for area, counts in alternative.items():
                if isinstance(counts, dict):
                    excluded[_canonical(area)].update(_canonical(item) for item in counts)
    for name, row in evidence.get("maps", {}).items():
        area = _canonical(name)
        items = excluded[area].difference(_canonical(k) for k in row["totals"])
        if items:
            source = source_key(row.get("source", evidence.get("source")))
            yield (source, area, row["rounds"]), items


@lru_cache(maxsize=1)
def _public_disputes():
    # Direct API calls may supply just the replayed row, without the original.
    root = Path(__file__).resolve().parents[1]
    for path in (root / "research/exploration_samples.json", root / "data/exploration/samples.json"):
        if path.is_file():
            return tuple(_disputed(json.loads(path.read_text(encoding="utf-8"))))
    return ()


def check_conflict_replay(evidence, samples):
    disputed = defaultdict(set)
    for key, items in (*_public_disputes(), *_disputed(evidence or {})):
        disputed[key].update(items)
    for row in samples:
        area = _canonical(row["map"])
        key = (source_key(row["source"]), area, row["rounds"])
        overlap = disputed.get(key, set()).intersection(_canonical(k) for k in row["totals"])
        if overlap:
            raise ValueError(f"{area} 原帖样本存在冲突，请改用独立来源核实 {'、'.join(sorted(overlap))}")


def stone_bases(samples, fees=()):
    """Legacy totals can imply gross only when the caller supplies a fee."""
    fee_areas = {_canonical(name) for name in fees}
    bases = defaultdict(set)
    for row in samples:
        if "灵石" not in row["totals"]:
            continue
        area = _canonical(row["map"])
        basis = row.get("stone_basis", "gross" if area in fee_areas else "unknown")
        if basis not in ("gross", "net", "unknown"):
            raise ValueError("Expected gross, net or unknown for stone_basis")
        bases[area].add(basis)
    return {area: next(iter(values)) if len(values) == 1 else "mixed" for area, values in bases.items()}


def normalized_samples(rows, *, labels=None, evidence=None):
    """Accept totals or complete inventory deltas. Untracked items have no denominator."""
    result, seen_ids, observed = [], set(), {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each observation must be a batch object")
        if row.get("eligible_for_rate", True) is not True:
            raise ValueError("This record is not eligible_for_rate and cannot be averaged")
        if any(key in row for key in _INVENTORY_FIELDS):
            row = _inventory_sample(row)
        if not row.get("source") or not row.get("map") or not isinstance(row.get("totals"), dict) or not row["totals"]:
            raise ValueError("Each sample requires a map, source and observed totals")
        source, area = source_key(row["source"]), _canonical(row["map"])
        totals, spellings = _named(row["totals"], "a single sample")
        if type(row.get("rounds")) is not int or row["rounds"] <= 0:
            raise ValueError("Batch rounds must be a positive integer")
        if any(type(n) is not int or n < 0 for n in totals.values()):
            raise ValueError("Observed totals must be nonnegative integers")
        batch_id = row.get("batch_id")
        if batch_id is not None:
            batch_id = _label(str(batch_id) if type(batch_id) is int else batch_id)
            key = (source, area, batch_id)
            if key in seen_ids:
                raise ValueError("Duplicate observation with the same batch_id")
            seen_ids.add(key)
        for item in totals:
            # A partial transcription must not add a second denominator.
            key = (source, area, row["rounds"], item)
            if key in observed and (batch_id is None or observed[key] is None):
                raise ValueError(f"Duplicate observation for {area} {item}. "
                                 "Use distinct batch_id values for independent samples.")
            observed[key] = batch_id
        if labels is not None:
            # The published shards use 人参. The planner already feeds 千年人参.
            # Keep each interface's first spelling without emitting both keys.
            _, names = labels.setdefault(area, (_label(row["map"]), {}))
            for item, label in spellings.items():
                names.setdefault(item, label)
        result.append(dict(row, map=area, source=source, totals=totals))
    check_conflict_replay(evidence, result)
    return result


def summarize(samples, daily_rounds, recipe=None, inventory=None, weights=None, *, evidence=None, fees=None):
    """Keep raw stone observations, but use only comparable net income for objectives."""
    if daily_rounds < 0:
        raise ValueError("Daily rounds cannot be negative")
    recipe, recipe_labels = _named(recipe, "recipe")
    inventory, _ = _named(inventory, "inventory")
    weights, weight_labels = _named(weights, "weights")
    fees, _ = _named(fees, "cost_per_round")
    if any(type(n) not in (int, float) or not math.isfinite(n) or n < 0 for n in fees.values()):
        raise ValueError("cost_per_round must contain finite nonnegative numbers")
    labels = {}
    grouped = defaultdict(lambda: defaultdict(list))
    samples = normalized_samples(samples, labels=labels, evidence=evidence)
    bases = stone_bases(samples, fees)
    for batch in samples:
        materials = grouped[batch["map"]]
        for item, total in batch["totals"].items():
            if item == "灵石" and bases[batch["map"]] == "mixed":
                continue
            materials[item].append((total, batch["rounds"], batch["source"]))
    results = {}
    for area, materials in grouped.items():
        map_name, names = labels[area]
        observed, amounts = {}, {}
        for item, rows in materials.items():
            total = sum(row[0] for row in rows)
            rounds = sum(row[1] for row in rows)
            amounts[item] = total
            per_round = total / rounds
            spread = [100 * amount / count for amount, count, _ in rows]
            observed[item] = {"samples": len(rows), "rounds": rounds, "per_round": per_round,
                              "per_100_rounds": 100 * per_round, "per_day": daily_rounds * per_round,
                              "batch_spread_per_100": [min(spread), max(spread)] if len(rows) > 1 else None,
                              "confidence": "单一来源" if len({row[2] for row in rows}) == 1 else "多个来源",
                              "sources": sorted({row[2] for row in rows})}
        results[map_name] = {"materials": {names[k]: v for k, v in observed.items()}}
        basis = bases.get(area)
        if basis and (basis != "gross" or area in fees or "灵石" in recipe or "灵石" in weights):
            results[map_name]["stone_basis"] = basis
            if basis == "gross" and area in fees:
                amounts["灵石"] -= fees[area] * observed["灵石"]["rounds"]
            elif basis != "net":
                amounts.pop("灵石", None)
            results[map_name]["stone_net_per_day"] = (
                daily_rounds * (amounts["灵石"] / observed["灵石"]["rounds"]) if "灵石" in amounts else None)
        if recipe:
            deficits = {key: max(0, count - inventory.get(key, 0)) for key, count in recipe.items()}
            missing = [recipe_labels[key] for key, count in deficits.items() if count and key not in amounts]
            no_observed_drops = [recipe_labels[key] for key, count in deficits.items() if count and key in amounts
                                 and amounts[key] <= 0]
            # Use measured totals directly. 207 / (207 / 100) rounds up to 101.
            work = {recipe_labels[key]: math.ceil(count * observed[key]["rounds"] / amounts[key])
                    for key, count in deficits.items() if count and amounts.get(key, 0) > 0}
            results[map_name]["recipe"] = {"deficits": {recipe_labels[k]: v for k, v in deficits.items()}, "missing": missing,
                "zero_in_observed_batches": no_observed_drops, "rounds_by_material": work,
                "projected_rounds": None if missing or no_observed_drops else max(work.values(), default=0)}
        if weights:
            missing = [weight_labels[key] for key, weight in weights.items() if weight and key not in amounts]
            results[map_name]["weighted_objective"] = {"missing": missing, "points_per_day":
                None if missing else sum(weight * daily_rounds * (amounts[key] / observed[key]["rounds"])
                                         for key, weight in weights.items() if weight)}
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--daily-rounds", type=int, required=True)
    parser.add_argument("--scenario", type=Path, help="JSON recipe, inventory, weights, cost_per_round and additional_batches. "
                        "Use totals or before, after, consumed, other_income with single_map=true and complete=true.")
    args = parser.parse_args(argv)
    evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    scenario = json.loads(args.scenario.read_text(encoding="utf-8")) if args.scenario else {}
    samples = [] if scenario.get("only_input_batches") else list(batches(evidence))
    samples.extend(scenario.get("additional_batches", ()))
    maps = summarize(samples, args.daily_rounds, scenario.get("recipe"),
                     scenario.get("inventory"), scenario.get("weights"), evidence=evidence,
                     fees=scenario.get("cost_per_round"))
    recipes = {name: row["recipe"]["projected_rounds"] for name, row in maps.items() if "recipe" in row}
    objectives = {name: row["weighted_objective"]["points_per_day"] for name, row in maps.items()
                  if "weighted_objective" in row}
    output = {"maps": maps,
              "recipe_rank_comparable_maps": sorted((name for name in recipes if recipes[name] is not None),
                                                    key=recipes.get),
              "objective_rank_comparable_maps": sorted((name for name in objectives if objectives[name] is not None),
                                                       key=objectives.get, reverse=True)}
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
