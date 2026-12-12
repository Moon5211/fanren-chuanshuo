"""Compare upgrade costs on one time scale while retaining missing account inputs."""
import argparse
import json
import math
from pathlib import Path

if __package__:
    from .exploration_yield import batches, summarize
else:
    from exploration_yield import batches, summarize


def pill_option(recipe, used, inventory, yields, *, real_seconds_per_pill=None, aliases=None):
    if not 0 <= used <= recipe["safe_use_count"]:
        raise ValueError("Consumed count is outside the supported non-toxic range")
    remainder = recipe["safe_use_count"] - used
    aliases = aliases or {}
    needs = {name: amount * remainder for name, amount in recipe["ingredients"].items()}
    deficits = {name: max(0, amount - inventory.get(name, 0)) for name, amount in needs.items()}
    pace = {name: yields.get(aliases.get(name, name), {}).get("per_day") for name in needs}
    missing = [name for name in deficits if deficits[name] and not pace[name]]
    collection = None if missing else max((deficits[name] / pace[name] for name in needs if deficits[name]), default=0)
    craft = None if real_seconds_per_pill is None else remainder * real_seconds_per_pill / 86400
    duration = None if collection is None or craft is None else max(collection, craft)
    gain = recipe["points"] * remainder
    return {"remaining_pills": remainder, "deficits": deficits, "gain": {recipe["stat"]: gain},
            "resource_days_lower_bound": collection, "craft_days": craft,
            "completion_days_if_perfect_overlap": duration, "missing_rates_or_observed_zero": missing,
            "points_per_material": {k: recipe["points"] / v for k,v in recipe["ingredients"].items()},
            "points_per_day": None if not duration else {recipe["stat"]: gain/duration}}


def compare_treasures(levels, current, *, liquid, income_per_day, days_to_unlock,
                      stockpile_target, pill_xp, bottle_claims_per_day=None, lotus_claims_per_day=None,
                      queue_seconds_per_game_year=None, usable_queue_fraction=None):
    if liquid < 0 or income_per_day < 0 or days_to_unlock < 0 or stockpile_target < 0:
        raise ValueError("Liquid, income, days and reserve must be nonnegative")
    # Compare actual adjacent steps. Acquisition and upgrades have distinct costs.
    def buffer(cost):
        after = liquid - cost + days_to_unlock * income_per_day
        return {"can_pay_now": liquid >= cost, "liquid_at_unlock_after_upgrade": after,
                "reserve_shortfall_at_unlock": max(0, stockpile_target - after),
                "days_after_unlock_until_reserve": (max(0, stockpile_target - after) / income_per_day
                    if income_per_day else (0 if after >= stockpile_target else None))}

    output = {}
    for item, rank in current.items():
        if not 1 <= rank < len(levels):
            raise ValueError("Current rank does not have a known adjacent upgrade")
        previous, next_level = levels[rank-1:rank+1]
        # In figure 11 each row gives the price of LEAVING the displayed
        # star. A caller supplying a target-only quote may omit the first fee.
        cost = previous.get("upgrade_liquid")
        if cost is None:
            cost = next_level["upgrade_liquid"]
        if item == "purple_bottle":
            delta = (next_level["purple_pill_count"] * pill_xp[next_level["purple_pill_tier"]] -
                     previous["purple_pill_count"] * pill_xp[previous["purple_pill_tier"]])
            value = {"extra_xp_per_claim": delta, "extra_xp_per_liquid_per_claim": delta/cost,
                     "extra_xp_per_day": None if bottle_claims_per_day is None else delta*bottle_claims_per_day}
        elif item == "lotus":
            delta = next_level["lotus_reduction_years"] - previous["lotus_reduction_years"]
            queue_seconds = (None if None in (lotus_claims_per_day, queue_seconds_per_game_year, usable_queue_fraction)
                             else delta * lotus_claims_per_day * queue_seconds_per_game_year * usable_queue_fraction)
            value = {"extra_game_years_off_queue_per_claim": delta,
                     "extra_game_years_per_liquid_per_claim": delta/cost, "queue_seconds_saved_per_day": queue_seconds}
        else:
            raise ValueError("Unknown treasure type")
        output[item] = {**value, "from": previous["rank"], "to": next_level["rank"], "liquid_cost": cost, **buffer(cost)}
    return {"buy_compass_reserve": stockpile_target, "reserve_without_upgrade": buffer(0), "one_step_options": output,
            "selection": "优先保留预计散仙兑换所需灵液，再按目标比较每滴修为或实际节约的功法队列时间。"}


def rank_options(options, weights, horizons=(1, 7, 30)):
    """Rank complete options by explicit stat weights at each planning horizon."""
    result = {}
    for days in horizons:
        ranked, pending = [], []
        for option in options:
            duration = option.get("completion_days")
            if duration is None or option.get("requires"):
                pending.append(option["name"])
            elif duration <= days:
                gains = option.get("once", {})
                recurring = option.get("per_day_after_completion", {})
                score = sum(weight * (gains.get(stat, 0) + max(0, days-duration)*recurring.get(stat, 0))
                            for stat, weight in weights.items())
                ranked.append({"name": option["name"], "score": score, "days": duration,
                               "once": gains, "per_day_after_completion": recurring})
        result[days] = {"ranked": sorted(ranked, key=lambda x: (-x["score"], x["days"])), "missing_inputs": pending}
    return result


def inner_options(catalog, profile):
    """Project the next paid level only, preserving each unlock and predecessor."""
    rows = []
    rate = profile["rate_per_tick"]
    tick_seconds = profile.get("tick_seconds", 5)
    balance = profile["balance"]
    if rate <= 0 or tick_seconds <= 0 or balance < 0:
        raise ValueError("Invalid cultivation profile")
    for row in catalog:
        current = profile["levels"].get(str(row["id"]))
        if current is None or row["unlock_level_id"] > profile["realm_level_id"]:
            continue
        if not 0 <= current <= row["max_level"]:
            raise ValueError(f"Invalid current level for {row['id']}")
        if current == row["max_level"]:
            continue
        effect = row["effect"]
        gain = row["gain_per_level_linear_scenario"]
        cost = row["costs"][current]
        option = {"name": f"{row['name']} {current+1}重", "cost": {"修为": cost}, "once": {},
                  "completion_days": math.ceil(max(0, cost-balance)/rate)*tick_seconds/86400,
                  "source": "APK成本、原图满重收益线性情景"}
        if gain is None:
            option["requires"] = ["当前重数的收益"]
        elif effect.startswith("修炼速度"):
            option["per_day_after_completion"] = {"修为": gain*86400/tick_seconds}
        else:
            stat = next((stat for stat in ("攻击", "防御", "生命", "闪避", "暴击") if effect.startswith(stat)), None)
            if stat:
                option["once"] = {stat: gain}
            elif "出窍" in effect:
                option["requires"] = ["实际出窍使用率和频次；由内修优化器估值"]
        rows.append(option)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    args = parser.parse_args()
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))
    c = read(args.config)
    index = read(args.data / "latest.json")["indexes"]
    recipes = {row["name"]: row for part in index["pill_decisions"] for row in read(args.data / part)}
    source = read(args.data / index["exploration_samples"])
    market = summarize(batches(source), c.get("daily_rounds", 0)).get(c.get("map"), {}).get("materials", {})
    planned = []
    for name, info in c.get("pills", {}).items():
        row = pill_option(recipes[name], info["used"], c.get("inventory", {}), market,
                          real_seconds_per_pill=info.get("seconds_each"), aliases=c.get("material_aliases"))
        planned.append({"name": name, **row})
    inner = inner_options([row for part in index["inner_training"] for row in read(args.data / part)],
                          c["inner_panel"]) if c.get("inner_panel") else []
    dist = rank_options(c.get("options", []) + inner + [
        {"name": row["name"], "once": row["gain"], "completion_days": row["completion_days_if_perfect_overlap"]}
        for row in planned], c["stat_weights"], horizons=c.get("horizons", (1, 7, 30)))
    treasures = None
    if "treasure_plan" in c:
        tr = read(args.data / index["treasure_decisions"])
        treasures = compare_treasures(tr["levels"], **c["treasure_plan"],
                                      pill_xp={int(k): v for k,v in tr["pill_xp"].items()})
    print(json.dumps({"pills": planned,"inner_next_steps": inner,"priorities": dist,"treasures":treasures},
                     ensure_ascii=False, indent=2))
