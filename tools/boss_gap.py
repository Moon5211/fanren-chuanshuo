"""Counterfactual boss gap estimates from the observed stage and remaining HP."""
import argparse
import json
import math
from pathlib import Path


def project(case, plan, actions):
    """Each action is one estimated baseline outgoing opportunity during the boss stage."""
    if actions <= 0:
        raise ValueError("At least one baseline opportunity is required")
    damage = case["effective_player_per_action"] + case["effective_pet_per_action"]
    player_gain = plan.get("effective_player_gain", 0)
    pet_gain = plan.get("effective_pet_gain", 0)
    effective_gain = player_gain + pet_gain
    remaining = case["enemy_remaining_hp"]
    if remaining <= 0 or damage <= 0 or damage + effective_gain <= 0:
        raise ValueError("Positive damage and enemy remaining HP required")
    new_damage = damage + effective_gain
    baseline_incoming = case.get("regular_incoming")
    defense_delta = plan.get("defense_delta", 0)
    health_delta = plan.get("hp_delta", 0)
    if case["outcome"] == "timeout":
        # A high-HP timeout has room for more damage per action. HP savings do not
        # extend the action cap, and losing a buff may invalidate the survival premise.
        survival_supported = defense_delta >= 0 and health_delta >= 0
        return {"actions_after_plan": actions, "outgoing_gain": actions * effective_gain,
                "remaining_gap": max(0, remaining - actions * effective_gain),
                "effective_damage_gain_needed_per_action": math.ceil(remaining / actions),
                "conditional_pass": actions * effective_gain >= remaining if survival_supported else None,
                "survival_assumption_preserved": survival_supported}
    if case["outcome"] != "death" or baseline_incoming is None or baseline_incoming <= 0:
        raise ValueError("Death cases require the observed typical incoming hit")

    # Conditioning on one received effective hit per outgoing opportunity.
    # A censored last displayed value can anchor the remaining stage health only
    # if there was no healing and the display clipped rather than reduced damage.
    final_loss = case.get("final_hit_loss", baseline_incoming)
    stage_health = (actions - 1) * baseline_incoming + final_loss
    incoming = max(case.get("unbroken_nominal_damage", 3), baseline_incoming - defense_delta)
    new_health = stage_health + health_delta
    max_actions = case["assumed_action_cap"]
    new_actions = min(max_actions, max(0, math.ceil(new_health / incoming)))
    required = math.ceil((actions * damage + remaining) / new_damage)
    no_longer_enough_actions = required > max_actions
    # Last available attack is assumed to land before the fatal return hit.
    minimum_hp = (required - 1) * incoming + 1
    max_incoming_for_clear = (new_health - 1) // (required - 1) if required > 1 else None
    min_defense_delta = (max(0, baseline_incoming - max_incoming_for_clear)
                         if max_incoming_for_clear is not None and max_incoming_for_clear >= case.get("unbroken_nominal_damage", 3)
                         else None)
    return {"actions_after_plan": new_actions, "actions_required": required,
            "incoming_after_plan": incoming, "inferred_stage_hp_under_assumptions": stage_health,
            "extra_stage_hp_needed": None if no_longer_enough_actions else max(0, minimum_hp - new_health),
            "minimum_stage_hp": None if no_longer_enough_actions else minimum_hp,
            "remaining_gap": max(0, actions * damage + remaining - new_actions * new_damage),
            "additional_defense_above_original_needed": None if no_longer_enough_actions else min_defense_delta,
            "effective_damage_gain_needed_per_action": max(0, math.ceil((actions * damage + remaining) /
                new_actions - new_damage)) if new_actions > 0 else None,
            "conditional_pass": new_actions >= required, "cap_blocks_survival_only_clear": no_longer_enough_actions}


def compare(case, plans):
    rows = {}
    for name, plan in plans.items():
        rows[name] = {str(count): project(case, plan, count) for count in case["baseline_action_scenarios"]}
    return {"target": case["target"], "outcome": case["outcome"], "plans": rows,
            "assumptions": [
                "Inputs are effective observed damage. Translating a panel increment one-for-one is an optional scenario.",
                "Death model assumes one unavoided opposing hit per outgoing opportunity, player acts before the fatal hit, no healing.",
                "Prior waves and final-attack HP truncation must match the supplied conditions. Actual remaining actions and caps are unknown.",
                "Timeout model keeps modeled action count constant and requires baseline survival to persist.",
                "Buff coexistence must be supplied as a condition. No win probability is estimated."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    print(json.dumps([compare(case, case["plans"]) for case in data], indent=2, ensure_ascii=False))
