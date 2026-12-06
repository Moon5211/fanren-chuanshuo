"""Configurable model. A simulation result is conditional on its supplied scenario."""
import argparse
import json
import math
import random
from dataclasses import dataclass, field, replace
from pathlib import Path
from statistics import mean

ELEMENTS = ("金", "木", "水", "火", "土", "雷")
PROFILES = {
    "baseline": {},
    "historical": {"proc_mode": "cumulative", "physical_jitter": (1, 5),
                   "spell_physical": True, "pet_follows_owner": True, "pet_true_damage": True},
    "candidate": {"spell_physical": True, "pet_follows_owner": True, "pet_true_damage": True},
    "calibrated": {"spell_physical": True, "pet_follows_owner": True, "pet_true_damage": True,
                   "physical_jitter": (-5, 5), "unbroken_jitter": (1, 5),
                   "pet_jitter": (-5, 5), "physical_crit_multiplier": 2, "element_crit_multiplier": 1},
}


@dataclass
class Effect:
    name: str
    kind: str
    chance: float
    scale: float = 0
    flat: float = 0
    hits: int = 1
    max_triggers: int | None = None
    element: str | None = None
    cooldown: int = 0
    replaces_basic: bool = False
    bypass_defense: bool = False
    duration: int = 1
    group: str | None = None
    category: str = "skill"
    penetration: float = 0
    hp_below_fraction: float | None = None

    def __post_init__(self):
        if not 0 <= self.chance <= 1 or self.hits < 1 or self.duration < 1 or self.cooldown < 0:
            raise ValueError(f"Invalid effect: {self.name}")
        if self.kind not in ("damage", "heal", "stun", "reduction"):
            raise ValueError(f"Unknown effect kind: {self.kind}")
        if self.element and self.element not in ELEMENTS:
            raise ValueError(f"Unknown element: {self.element}")
        if self.flat < 0 or self.scale < 0 or self.max_triggers is not None and self.max_triggers < 0:
            raise ValueError(f"Negative effect input: {self.name}")
        if self.penetration < 0 or self.hp_below_fraction is not None and not 0 < self.hp_below_fraction <= 1:
            raise ValueError(f"Invalid penetration or HP trigger: {self.name}")


@dataclass
class Actor:
    attack: float
    defense: float
    hp: float
    speed: float = 0
    crit_rate: float = 0
    crit_multiplier: float = 1.5
    dodge_rate: float = 0
    reduction: float = 0
    resist: dict = field(default_factory=dict)
    effects: list[Effect] = field(default_factory=list)
    basic_scale: float = 1
    basic_bypass_defense: bool = False
    crit_rating: int | None = None
    dodge_rating: int | None = None

    def __post_init__(self):
        if self.hp <= 0 or min(self.attack, self.defense, self.basic_scale) < 0:
            raise ValueError("Invalid panel")
        if any(not 0 <= x <= 1 for x in (self.crit_rate, self.dodge_rate, self.reduction)):
            raise ValueError("Effective rates must be between 0 and 1")


class State:
    def __init__(self, actor):
        self.actor = actor
        self.hp = actor.hp
        self.stunned = 0
        self.reduction = 0
        self.reduction_left = 0
        self.cooldowns = {}
        self.triggers = {}


def damage(amount, target, bypass, element, floor):
    mitigation = target.actor.resist.get(element, 0) if element else 0 if bypass else target.actor.defense
    reduction = min(1, target.actor.reduction + target.reduction)
    return max(floor, math.floor(max(0, amount - mitigation) * (1 - reduction)))


def observed_physical_bounds(base, *, floating=(-5, 5), unbroken=(1, 5)):
    """Conditional support for a landed hit before reduction and HP truncation."""
    if base <= 0:
        return unbroken
    return tuple(max(1, math.floor(base + bound)) for bound in floating)


def duel(player, enemies, rng, *, pet=None, round_limit=50, round_scope="battle",
         carry_hp=True, carry_effects=True, min_damage=1, pet_target_chance=0,
         trace=False, profile="baseline", proc_mode=None, physical_jitter=None,
         spell_physical=None, pet_follows_owner=None, pet_true_damage=None,
         unbroken_jitter=None, pet_jitter=None, physical_crit_multiplier=None,
         element_crit_multiplier=None):
    """Each enemy is a wave. The caller chooses carryover and round-limit rules."""
    if not enemies or round_limit < 1 or round_scope not in ("battle", "wave"):
        raise ValueError("Invalid round limit, scope or enemy list")
    if min_damage < 0 or not 0 <= pet_target_chance <= 1:
        raise ValueError("Invalid damage floor or target chance")
    defaults = PROFILES.get(profile)
    if defaults is None:
        raise ValueError("Unknown profile")
    proc_mode = proc_mode if proc_mode is not None else defaults.get("proc_mode", "independent")
    physical_jitter = physical_jitter if physical_jitter is not None else defaults.get("physical_jitter", (0, 0))
    spell_physical = spell_physical if spell_physical is not None else defaults.get("spell_physical", False)
    pet_follows_owner = pet_follows_owner if pet_follows_owner is not None else defaults.get("pet_follows_owner", False)
    pet_true_damage = pet_true_damage if pet_true_damage is not None else defaults.get("pet_true_damage", False)
    unbroken_jitter = unbroken_jitter if unbroken_jitter is not None else defaults.get("unbroken_jitter")
    pet_jitter = pet_jitter if pet_jitter is not None else defaults.get("pet_jitter")
    if physical_crit_multiplier is None:
        physical_crit_multiplier = defaults.get("physical_crit_multiplier")
    if element_crit_multiplier is None:
        element_crit_multiplier = defaults.get("element_crit_multiplier")
    ranges = (physical_jitter, unbroken_jitter, pet_jitter)
    if proc_mode not in ("cumulative", "independent") or any(
        len(bounds) != 2 or any(type(v) is not int for v in bounds) or bounds[0] > bounds[1]
        for bounds in ranges if bounds is not None
    ):
        raise ValueError("Invalid proc mode or physical jitter")
    hero = State(player)
    companion = State(pet) if pet else None
    total_rounds = player_damage_taken = pet_damage_taken = damage_done = 0
    events = []
    waves_cleared = 0

    def strike(attacker, target, amount, bypass=False, element=None, name="basic",
               penetration=0, physical_component=0):
        nonlocal player_damage_taken, pet_damage_taken, damage_done
        evaded = rng.random() < target.actor.dodge_rate
        is_critical = False
        physical = elemental = None
        if evaded:
            amount = 0
        else:
            is_critical = rng.random() < attacker.actor.crit_rate
            critical = attacker.actor.crit_multiplier if is_critical else 1
            if unbroken_jitter is not None:
                is_pet = attacker is companion
                has_physical = not element or physical_component > 0
                raw = amount if not element else physical_component
                defense = 0 if bypass or is_pet and pet_true_damage else target.actor.defense
                physical_multiplier = (physical_crit_multiplier or critical) if is_critical else 1
                # The calibrated multiplier applies to the post-defense physical component.
                base = max(0, raw - defense) * physical_multiplier
                bounds = observed_physical_bounds(base, floating=pet_jitter if is_pet and pet_jitter else physical_jitter,
                                                  unbroken=unbroken_jitter)
                physical = rng.randint(*bounds) if has_physical else 0
                elemental_multiplier = (element_crit_multiplier or critical) if is_critical else 1
                elemental = max(0, amount * elemental_multiplier - max(0, target.actor.resist.get(element, 0) - penetration)) if element else 0
                reduction = min(1, target.actor.reduction + target.reduction)
                amount = max(min_damage, math.floor((physical + elemental) * (1 - reduction)))
            elif element and (physical_component or penetration) or physical_jitter[1] or attacker is companion and pet_true_damage:
                true = attacker is companion and pet_true_damage and element is None
                physical = amount if element is None else physical_component
                physical_defense = 0 if bypass or true else target.actor.defense
                physical = max(0, physical * critical - physical_defense)
                if not true and (element is None or physical_component) and physical_jitter[1]:
                    physical += rng.randint(*physical_jitter)
                elemental = max(0, amount * critical - max(0, target.actor.resist.get(element, 0) - penetration)) if element else 0
                reduction = min(1, target.actor.reduction + target.reduction)
                amount = max(min_damage, math.floor((physical + elemental) * (1 - reduction)))
            else:
                amount = damage(amount * critical, target, bypass, element, min_damage)
        actual = min(target.hp, amount)
        target.hp -= actual
        if target is hero:
            player_damage_taken += actual
        elif target is companion:
            pet_damage_taken += actual
        else:
            damage_done += actual
        if trace:
            events.append({"wave": wave + 1, "round": total_rounds, "action": name,
                           "actor": "player" if attacker is hero else "pet" if attacker is companion else "enemy",
                           "target": "player" if target is hero else "pet" if target is companion else "enemy",
                           "damage": actual, "uncapped_damage": amount, "critical": is_critical,
                           "evaded": evaded, "hp_capped": actual < amount,
                           "physical_before_reduction": physical, "element_before_reduction": elemental})

    def turn(attacker, target):
        if attacker.stunned:
            attacker.stunned -= 1
        else:
            replaced = False
            groups = set()
            roll = rng.random() if proc_mode == "cumulative" else None
            for index, skill in enumerate(attacker.actor.effects):
                if target.hp <= 0:
                    break
                if skill.replaces_basic and replaced or skill.group and skill.group in groups:
                    continue
                if total_rounds < attacker.cooldowns.get(index, 0):
                    continue
                count = attacker.triggers.get(index, 0)
                if skill.max_triggers is not None and count >= skill.max_triggers:
                    continue
                if skill.hp_below_fraction is not None and attacker.hp >= attacker.actor.hp * skill.hp_below_fraction:
                    continue
                if roll is not None:
                    roll -= skill.chance
                    triggered = roll < 0
                else:
                    triggered = rng.random() < skill.chance
                if not triggered:
                    continue
                attacker.triggers[index] = count + 1
                attacker.cooldowns[index] = total_rounds + skill.cooldown + 1
                if skill.group:
                    groups.add(skill.group)
                replaced |= skill.replaces_basic or proc_mode == "cumulative" or bool(skill.element and spell_physical)
                amount = skill.flat + skill.scale * attacker.actor.attack
                for hit in range(skill.hits):
                    if target.hp <= 0:
                        break
                    if skill.kind == "damage":
                        physical = attacker.actor.attack * attacker.actor.basic_scale if (
                            not hit and attacker is not companion and skill.element and spell_physical) else 0
                        strike(attacker, target, amount, skill.bypass_defense, skill.element,
                               skill.name, skill.penetration, physical)
                    elif skill.kind == "heal":
                        attacker.hp = min(attacker.actor.hp, attacker.hp + amount)
                    elif skill.kind == "stun":
                        target.stunned = max(target.stunned, skill.duration)
                    elif skill.kind == "reduction":
                        attacker.reduction = min(1, amount)
                        attacker.reduction_left = skill.duration + 1
                if roll is not None:
                    break
            if not replaced and target.hp > 0:
                strike(attacker, target, attacker.actor.attack * attacker.actor.basic_scale,
                       attacker.actor.basic_bypass_defense)
        if attacker.reduction_left:
            attacker.reduction_left -= 1
            if not attacker.reduction_left:
                attacker.reduction = 0

    for wave, actor in enumerate(enemies):
        if wave:
            for state in (hero, companion):
                if state is None:
                    continue
                if not carry_hp:
                    state.hp = state.actor.hp
                if not carry_effects:
                    state.stunned = state.reduction_left = state.reduction = 0
                    state.cooldowns.clear()
                    state.triggers.clear()
        enemy = State(actor)
        participants = [hero] + ([companion] if companion and not pet_follows_owner else []) + [enemy]
        order = sorted(participants, key=lambda s: s.actor.speed, reverse=True)
        allowance = round_limit - total_rounds if round_scope == "battle" else round_limit
        for _ in range(allowance):
            total_rounds += 1
            for state in order:
                if hero.hp <= 0 or enemy.hp <= 0:
                    break
                if state.hp <= 0:
                    continue
                target = enemy
                if state is enemy:
                    target = (companion if companion and companion.hp > 0 and
                              pet_target_chance and rng.random() < pet_target_chance else hero)
                turn(state, target)
                if state is hero and pet_follows_owner and companion and companion.hp > 0 and enemy.hp > 0:
                    turn(companion, enemy)
            if hero.hp <= 0 or enemy.hp <= 0:
                break
        if enemy.hp > 0 or hero.hp <= 0:
            break
        waves_cleared += 1
    result = {"win": waves_cleared == len(enemies), "rounds": total_rounds,
              "outcome": "win" if waves_cleared == len(enemies) else "death" if hero.hp <= 0 else "timeout",
              "waves_cleared": waves_cleared, "remaining_hp": hero.hp,
              "damage_taken": player_damage_taken, "pet_damage_taken": pet_damage_taken,
              "damage_done": damage_done, "remaining_enemy_hp": enemy.hp}
    if trace:
        result["events"] = events
    return result


def evaluate(player, enemies, *, trials=1, seed=0, calibrated=False, **kwargs):
    if not 1 <= trials <= 20000:
        raise ValueError("trials must be in 1..20000")
    if calibrated and kwargs.get("profile") != "calibrated":
        raise ValueError("Use explicit calibrated profile before reporting a probability")
    results = [duel(player, enemies, random.Random(seed + i), **kwargs) for i in range(trials)]
    wins = [r for r in results if r["win"]]
    return {
        "type": "模型推算", "seed": seed, "trials": trials, "scenario_wins": len(wins),
        "win_probability": len(wins) / trials if calibrated and trials >= 30 else None,
        "probability_status": "仅在输入的已校准场景下估计" if calibrated and trials >= 30 else "参数未校准或样本不足",
        "expected_kill_rounds_given_win": mean(r["rounds"] for r in wins) if wins else None,
        **{key: mean(r[key] for r in results)
           for key in ("damage_taken", "remaining_hp", "damage_done", "remaining_enemy_hp")},
    }


def minimum_stat(player, enemies, stat, upper, *, target=1, trials=1, seed=0, **rules):
    if stat not in ("attack", "defense", "hp") or upper < 1 or not 0 < target <= 1:
        raise ValueError("Invalid threshold request")
    jitter = rules.get("physical_jitter", PROFILES.get(rules.get("profile", "baseline"), {}).get("physical_jitter", (0, 0)))
    if jitter[0] != jitter[1]:
        raise ValueError("Threshold search requires deterministic physical damage")
    if any(e.kind in ("heal", "reduction") for enemy in enemies for e in enemy.effects):
        raise ValueError("Threshold search requires a monotone scenario; reactive enemies may break it")
    if any(a.crit_rate or a.dodge_rate or any(e.chance not in (0, 1) for e in a.effects)
           for a in [player, *enemies, *([rules["pet"]] if rules.get("pet") else [])]) or rules.get("pet_target_chance", 0) not in (0, 1):
        raise ValueError("Threshold search is deterministic only")

    def passes(value):
        return evaluate(replace(player, **{stat: value}), enemies, trials=trials, seed=seed,
                        **rules)["scenario_wins"] >= target * trials

    low = 1 if stat == "hp" else 0
    if not passes(upper):
        return None
    while low < upper:
        mid = (low + upper) // 2
        if passes(mid):
            upper = mid
        else:
            low = mid + 1
    return low


def compare_plans(player, enemies, talismans, *, trials=1, seed=0, target=1,
                  threshold_upper=None, **rules):
    plans = []
    for talisman in talismans:
        panel = replace(player, attack=player.attack + talisman.get("attack", 0),
                        defense=player.defense + talisman.get("defense", 0))
        result = {"talisman": talisman, **evaluate(panel, enemies, trials=trials, seed=seed, **rules)}
        if threshold_upper:
            result["minimum_post_talisman_stats"] = {}
            for stat, upper in threshold_upper.items():
                threshold_rules = {k: v for k, v in rules.items() if k != "calibrated"}
                try:
                    result["minimum_post_talisman_stats"][stat] = minimum_stat(
                        panel, enemies, stat, upper, target=target, seed=seed, **threshold_rules)
                except ValueError as exc:
                    result["threshold_status"] = str(exc)
                    break
        plans.append(result)
    passing = [row for row in plans if row["scenario_wins"] >= target * trials]
    passing.sort(key=lambda row: row["talisman"].get("cost", math.inf))
    return {"plans": plans, "lowest_cost_scenario_plan":
            passing[0] if passing and "cost" in passing[0]["talisman"] else None}


def scenario_actor(value):
    return Actor(**{**value, "effects": [Effect(**effect) for effect in value.get("effects", [])]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path)
    args = parser.parse_args()
    scenario = json.loads(args.scenario.read_text(encoding="utf-8"))
    rules = scenario.get("rules", {})
    if scenario.get("pet"):
        rules["pet"] = scenario_actor(scenario["pet"])
    result = compare_plans(scenario_actor(scenario["player"]),
                           [scenario_actor(e) for e in scenario["enemies"]],
                           scenario.get("talismans", [{"name": "无符", "cost": 0}]),
                           trials=scenario.get("trials", 1), seed=scenario.get("seed", 0),
                           threshold_upper=scenario.get("threshold_upper"), **rules)
    result["parameter_sources"] = scenario.get("parameter_sources", [])
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
