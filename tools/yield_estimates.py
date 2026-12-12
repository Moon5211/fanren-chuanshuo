"""Validate the author's chart against its own batches, outside the yield planner."""
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path

if __package__:
    from .exploration_yield import source_key
else:
    from exploration_yield import source_key


_FILE = Path(__file__).resolve().parents[1] / "research" / "exploration_estimates.json"
_COMPONENTS = ("灵石", "洞府灵草", "玄铁", "灵识碎片")


def _rounded(value, digits=2):
    return float(value.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def _pct(value, base, digits):
    if value is None or base is None:
        return None
    return _rounded((Decimal(value) / base - 1) * 100, digits)


def _recompute(batch, taian):
    name, rounds = batch["map"], batch["rounds"]
    amounts = {key: batch["totals"].get(key) for key in _COMPONENTS}
    if (batch.get("stone_basis") != "gross" or type(rounds) is not int or rounds <= 0
            or any(type(x) is not int or x < 0 for x in amounts.values())):
        raise ValueError(f"{name} 需提供同帖毛灵石、洞府灵草、玄铁、灵识碎片总数及轮数")
    means = {key: _rounded(Decimal(x) / rounds) for key, x in amounts.items()}
    # Use unrounded totals, not the sum of the four two-decimal column averages.
    observed = Decimal(sum(amounts.values())) / rounds - 500
    detail = {
        "image": batch["image"], "rounds": rounds,
        "component_totals": amounts, "component_means": means,
        "charge_per_round": 500, "combined_per_round": _rounded(observed),
    }
    if name == taian["map"]:
        rows = taian["rows"]
        if (batch["image"] != taian["image_url"]
                or tuple(taian["normalized_names"]) != _COMPONENTS
                or [r[1] for r in rows] != list(amounts.values())
                or [r[2] for r in rows] != [rounds, None, None, None]
                or [r[3] for r in rows] != list(means.values())):
            raise ValueError("太安天图3与实测批次不符")
        detail.update(sha256=taian["sha256"], figure=taian["figure_1based"])
    return observed, detail


def build(evidence):
    """Return comparison rows, never batches. Fail on drift in the seven source samples."""
    doc = json.loads(_FILE.read_text(encoding="utf-8"))
    table = doc["maps"]
    samples = {}
    for batch in evidence["additional_batches"]:
        if source_key(batch["source"]) != doc["source"]:
            continue
        name = batch["map"]
        if name in samples:
            raise ValueError(f"同帖{name}存在多批，需人工核对汇总图对应的批次")
        samples[name] = batch

    result = []
    first_value = previous_value = previous_estimate = None
    for pos, raw in enumerate(table["rows"], 1):
        item = dict(zip(table["columns"], raw, strict=True))
        name = table["map_aliases"].get(item["source_map"], item["source_map"])
        index = item["index"]
        world_id = table["world_id_offsets"][index[0]] + int(index[1:])
        estimate = item["combined_estimate"]
        if pos == 1:
            first_estimate = estimate
        if (item["gross_estimate"] != 856 + (pos - 1) * 4
                or estimate != item["gross_estimate"] + 40 * item["stars"] + 109 - 500
                or item["estimate_vs_first_pct"] != _pct(estimate, first_estimate, 1)
                or item["estimate_vs_previous_pct"] != _pct(estimate, previous_estimate, 2)):
            raise ValueError(f"{name} 推测列或相对提升不符")

        value = check = None
        observed = item["observed_combined"]
        raw_pct = item.pop("observed_vs_first_pct_raw")
        if observed is not None:
            if name not in samples:
                raise ValueError(f"缺少同帖{name}的核算批次")
            value, check = _recompute(samples[name], doc["taian"])
            if pos == 1:
                first_value = value
            if observed != check["combined_per_round"] or raw_pct != _pct(value, first_value, 1):
                raise ValueError(f"{name} 实测折价或相对天一提升不符")
        elif raw_pct != -100:
            raise ValueError(f"{name} 缺失列标记不符")
        if item["observed_vs_previous_pct"] != _pct(value, previous_value, 2):
            raise ValueError(f"{name} 实测相邻行提升不符")

        item.update(
            row=pos, map=name, world_id=world_id, crosscheck=check,
            observed_vs_first_pct=raw_pct if observed is not None else None,
            missing_reason=None if check else "原表折价空白，−100%是空值占位，无此行实测",
            units=doc["units"], source=doc["source"], author=doc["author"],
            image=table["image_url"], figure=table["figure_1based"], sha256=table["sha256"],
            version=doc["version"], scope=doc["scope"], evidence_type="攻略作者推算",
            eligible_for_planning=False,
        )
        result.append(item)
        previous_value, previous_estimate = value, estimate
    return result
