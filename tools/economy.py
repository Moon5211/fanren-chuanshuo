"""Evidence-bound yield and production arithmetic."""
import math


def project_yields(totals, observed_rounds, daily_rounds, *, keep=None, conversion=None):
    """Unknown materials remain unknown. keep is a daily quantity per material."""
    if observed_rounds <= 0 or daily_rounds < 0:
        raise ValueError("Invalid sample or daily rounds")
    keep, conversion = keep or {}, conversion or {}
    per_round = {name: count / observed_rounds for name, count in totals.items()}
    daily = {name: rate * daily_rounds for name, rate in per_round.items()}
    converted = {name: max(0, daily[name] - keep.get(name, 0)) * ratio
                 for name, ratio in conversion.items() if name in daily}
    return {"per_round": per_round, "daily_projection": daily,
            "per_100_rounds": {name: rate * 100 for name, rate in per_round.items()},
            "converted_by_material": converted,
            "remaining_after_reserve": {name: max(0, amount - keep.get(name, 0)) for name, amount in daily.items()},
            "converted_subtotal": sum(converted.values()),
            "missing_conversion_or_sample": sorted(daily.keys() ^ conversion.keys())}


def production_budget(recipe, units, stock, seconds_per_attempt, *, guaranteed=False):
    """Each unit costs one recipe. Timing excludes any unverified failures."""
    if units < 0 or seconds_per_attempt < 0 or any(v < 0 for v in recipe.values()):
        raise ValueError("Invalid production parameters")
    needed = {name: qty * units for name, qty in recipe.items()}
    return {"required": needed,
            "deficit": {name: max(0, qty - stock.get(name, 0)) for name, qty in needed.items()},
            "ideal_seconds": units * seconds_per_attempt,
            "guaranteed_seconds_at_supplied_speed": units * seconds_per_attempt if guaranteed else None}


def payback(cost, daily_gain):
    """Both arguments must use the same unit; no implicit currency conversion."""
    if cost < 0:
        raise ValueError("Invalid cost")
    return math.ceil(cost / daily_gain) if daily_gain > 0 else None
