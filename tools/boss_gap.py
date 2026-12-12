"""Counterfactual boss gap estimates from the observed stage and remaining HP."""
import argparse
import json
import math
from itertools import product
from pathlib import Path


def _amount(value, *, positive=False):
    if type(value) is not int or value < int(positive):
        raise ValueError("Enter integer counts and damage amounts in game points")
    return value


def project(case, plan, actions):
    """Each action is one estimated baseline outgoing opportunity during the boss stage."""
    _amount(actions, positive=True)
    damage = _amount(case["effective_player_per_action"]) + _amount(case["effective_pet_per_action"])
    player_gain = plan.get("effective_player_gain", 0)
    pet_gain = plan.get("effective_pet_gain", 0)
    if any(type(x) is not int for x in (player_gain, pet_gain)):
        raise ValueError("Enter signed integer damage gains")
    effective_gain = player_gain + pet_gain
    remaining = _amount(case["enemy_remaining_hp"], positive=True)
    if remaining <= 0 or damage <= 0 or damage + effective_gain <= 0:
        raise ValueError("Positive damage and enemy remaining HP required")
    new_damage = damage + effective_gain
    baseline_incoming = case.get("regular_incoming")
    defense_delta = plan.get("defense_delta", 0)
    health_delta = plan.get("hp_delta", 0)
    if any(type(x) is not int for x in (defense_delta, health_delta)):
        raise ValueError("Enter signed integer plan deltas")
    if player_gain + case["effective_player_per_action"] < 0 or pet_gain + case["effective_pet_per_action"] < 0:
        raise ValueError("Damage cannot be negative")
    if case["outcome"] == "timeout":
        # A high-HP timeout has room for more damage per action. HP savings do not
        # extend the action cap, and losing a buff may invalidate the survival premise.
        survival_supported = defense_delta >= 0 and health_delta >= 0
        hp_budget = case.get("player_remaining_hp")
        incoming_cap = case.get("incoming_hit_cap")
        extra_loss = safe_defense_loss = None
        if hp_budget is not None and incoming_cap is not None:
            # Optional one-for-one upper bound on the *increment* of each hit.
            # No inference from the protagonist's action count alone.
            _amount(hp_budget, positive=True)
            _amount(incoming_cap, positive=True)
            extra_loss = max(0, -defense_delta) * incoming_cap
            safe_defense_loss = max(0, (hp_budget + health_delta - 1) // incoming_cap)
            survival_supported = hp_budget + health_delta > extra_loss
        gap = max(0, remaining - actions * effective_gain)
        return {"actions_after_plan": actions, "outgoing_gain": actions * effective_gain,
                "remaining_gap": gap, "maximum_extra_loss_under_linear_assumption": extra_loss,
                "safe_defense_loss_under_linear_assumption": safe_defense_loss,
                "baseline_effective_gain_needed_per_action": math.ceil(remaining / actions),
                "effective_damage_gain_needed_per_action": math.ceil(gap / actions),
                "conditional_pass": False if gap else True if survival_supported else None,
                "survival_assumption_preserved": survival_supported}
    if case["outcome"] != "death" or baseline_incoming is None or baseline_incoming <= 0:
        raise ValueError("Death cases require the observed typical incoming hit")

    # Conditioning on one received effective hit per outgoing opportunity.
    # A censored last displayed value can anchor the remaining stage health only
    # if there was no healing and the display clipped rather than reduced damage.
    _amount(baseline_incoming, positive=True)
    final_loss = _amount(case.get("final_hit_loss", baseline_incoming), positive=True)
    enemy_first = case.get("enemy_first", False)
    if type(enemy_first) is not bool:
        raise ValueError("enemy_first must be boolean")
    misses = _amount(case.get("early_enemy_misses", 0))
    # An enemy-first final hit occurs before the next player action. Misses
    # are assumed to occur early enough to benefit all tested clear horizons.
    first_free = int(not enemy_first) + misses
    landed_hits = actions + 1 - first_free
    if landed_hits < 1 or final_loss > baseline_incoming:
        raise ValueError("Last hit / miss assumptions contradict the observed death")
    stage_health = (landed_hits - 1) * baseline_incoming + final_loss
    if case.get("stage_entry_hp") is not None:
        supplied = _amount(case["stage_entry_hp"], positive=True)
        if (supplied - 1) // baseline_incoming + 1 != landed_hits:
            raise ValueError("Supplied stage health conflicts with hit count")
        if "final_hit_loss" in case and supplied != stage_health:
            raise ValueError("Supplied stage health conflicts with the clipped final hit")
        stage_health = supplied
    # Maintain the monotone planning assumption if a displayed low hit is
    # already below the nominal floor. This is not a draw from the hit model.
    floor = min(baseline_incoming, _amount(case.get("unbroken_nominal_damage", 3), positive=True))
    incoming = max(floor, baseline_incoming - defense_delta)
    new_health = stage_health + health_delta
    max_actions = _amount(case["assumed_action_cap"], positive=True)
    if max_actions < actions:
        raise ValueError("Cap cannot be lower than the observed action count")
    new_actions = min(max_actions, (new_health - 1) // incoming + first_free) if new_health > 0 else 0
    required = math.ceil((actions * damage + remaining) / new_damage)
    no_longer_enough_actions = required > max_actions
    nonlethal = max(0, required - first_free)
    minimum_hp = nonlethal * incoming + 1
    max_incoming_for_clear = (new_health - 1) // nonlethal if nonlethal else None
    # The feasible defense reduction is signed: switching off a defense
    # talisman may cost less than its full face value to make up.
    further = None
    min_defense_delta = None
    if new_health > 0:
        if not nonlethal:
            min_defense_delta = further = 0
        elif max_incoming_for_clear >= floor:
            signed = baseline_incoming - max_incoming_for_clear
            min_defense_delta = max(0, signed)
            further = max(0, signed - defense_delta)
    return {"actions_after_plan": new_actions, "actions_required": required,
            "incoming_after_plan": incoming, "inferred_stage_hp_under_assumptions": stage_health,
            "enemy_first": enemy_first, "baseline_hits_including_fatal": landed_hits,
            "minimum_effective_damage_at_action_cap": math.ceil((actions * damage + remaining) / max_actions),
            "extra_stage_hp_needed": None if no_longer_enough_actions else max(0, minimum_hp - new_health),
            "minimum_stage_hp": None if no_longer_enough_actions else minimum_hp,
            "remaining_gap": max(0, actions * damage + remaining - new_actions * new_damage),
            "additional_defense_above_original_needed": None if no_longer_enough_actions else min_defense_delta,
            "further_defense_needed_after_plan": None if no_longer_enough_actions else further,
            "effective_damage_gain_needed_per_action": max(0, math.ceil((actions * damage + remaining) /
                new_actions - new_damage)) if new_actions > 0 else None,
            "conditional_pass": new_actions >= required, "cap_blocks_survival_only_clear": no_longer_enough_actions}


def sensitivity(case, plan):
    """Enumerate named assumptions without treating scenario counts as probabilities."""
    axes = case.get("vary", {})
    permitted = {"enemy_first", "early_enemy_misses", "regular_incoming", "assumed_action_cap",
                 "final_hit_loss", "unbroken_nominal_damage", "incoming_hit_cap",
                 "effective_player_per_action", "effective_pet_per_action"}
    if set(axes) - permitted:
        raise ValueError("Unsupported sensitivity input")
    choices = [case["baseline_action_scenarios"], *axes.values()]
    if any(not x for x in choices) or math.prod(map(len, choices)) > 100000:
        raise ValueError("Use 1..100000 sensitivity scenarios")
    tested = []
    for count, *values in product(*choices):
        settings = dict(zip(axes, values))
        row = project({**case, **settings}, plan, count)
        tested.append(({"actions": count, **settings}, row))

    def bounds(key):
        values = [row[key] for _, row in tested if row.get(key) is not None]
        return [min(values), max(values)] if values else None

    status = {r["conditional_pass"] for _, r in tested}
    return {"scenarios": len(tested), "all_pass": status == {True}, "all_fail": status == {False},
            "survival_unknown": None in status, "remaining_gap": bounds("remaining_gap"),
            "needed_effective_gain_per_action": bounds("effective_damage_gain_needed_per_action"),
            "defense_above_original_if_feasible": bounds("additional_defense_above_original_needed"),
            "extra_stage_hp_if_feasible": bounds("extra_stage_hp_needed"),
            "actions_after_plan": bounds("actions_after_plan"),
            "cap_blocks_any": any(row.get("cap_blocks_survival_only_clear") for _, row in tested),
            "largest_gap_example": max(tested, key=lambda pair: pair[1]["remaining_gap"])[0]}


def compare(case, plans):
    rows = {}
    for name, plan in plans.items():
        rows[name] = {str(count): project(case, plan, count) for count in case["baseline_action_scenarios"]}
    return {"target": case["target"], "outcome": case["outcome"], "plans": rows,
            "sensitivity": {name: sensitivity(case, plan) for name, plan in plans.items()},
            "assumptions": [
                "Inputs are effective observed damage. Translating a panel increment one-for-one is an optional scenario.",
                "Death model assumes alternating actions, no healing, player first unless overridden. Any modeled misses occur early.",
                "Prior waves and final-attack HP truncation must match the supplied conditions. Actual remaining actions and caps are unknown.",
                "Timeout holds action count fixed. Optional incoming_hit_cap assumes at most one extra point per lost defense per hit.",
                "Ranges are extrema across supplied scenarios, not confidence intervals. Feasible-only bounds exclude impossible cases.",
                "Buff coexistence must be supplied as a condition. No win probability is estimated."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    print(json.dumps([compare(case, case["plans"]) for case in data], indent=2, ensure_ascii=False))
