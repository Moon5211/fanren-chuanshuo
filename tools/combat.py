"""Configurable model. A simulation result is conditional on its supplied scenario."""
import argparse
import json
import math
import random
from dataclasses import dataclass, field, replace
from pathlib import Path
from statistics import mean

ELEMENTS = ("金", "木", "水", "火", "土", "雷")
# Version 1.2, 仙兽坊 (2), (13). The source identifies the mitigation
# channel and active-skill exclusion, not a formula or skill priority.
# https://game.xiaomi.com/viewpoint/1154299525_1686557585177_100
PET_ACTIVE = ("pet_technique", "pet_talent")
PET_SUBTRACT_NOTE = ("1.2 公告区分妖防与普通防御。妖伤按目标妖防逐击相减仅为模型假设，"
                     "暴击顺序、浮动、最低伤害及通用减伤沿用所选情景，均未据此核实。")
PROFILES = {
    "baseline": {},
    "historical": {"proc_mode": "cumulative", "physical_jitter": (1, 5),
                   "spell_physical": True, "pet_follows_owner": True, "pet_true_damage": True},
    "candidate": {"spell_physical": True, "pet_follows_owner": True, "pet_true_damage": True},
    "calibrated": {"proc_mode": "catalog_priority", "spell_physical": True,
                   "pet_follows_owner": True, "pet_true_damage": True,
                   "physical_jitter": (-5, 5), "unbroken_jitter": (1, 5),
                   "pet_jitter": (-5, 5), "physical_crit_multiplier": 2, "element_crit_multiplier": 1},
}


def _numeric(*values):
    return all(type(value) in (int, float) and math.isfinite(value) and value >= 0 for value in values)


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
    # Integer percent fields preserve nested rounding when using an APK record.
    attack_pct: int | None = None
    bonus_pct: int = 0
    secondary: dict = field(default_factory=dict)
    post_bonus_flat: int = 0

    def __post_init__(self):
        if (any(type(x) is not int for x in (self.hits, self.cooldown, self.duration, self.bonus_pct))
                or type(self.post_bonus_flat) is not int or self.post_bonus_flat < 0
                or self.post_bonus_flat and self.attack_pct is None
                or not _numeric(self.chance, self.scale, self.flat, self.penetration, self.bonus_pct)
                or self.chance > 1 or self.hits < 1 or self.duration < 1 or self.cooldown < 0):
            raise ValueError(f"Invalid effect: {self.name}")
        if self.kind not in ("damage", "heal", "stun", "reduction"):
            raise ValueError(f"Unknown effect kind: {self.kind}")
        if self.element and self.element not in ELEMENTS:
            raise ValueError(f"Unknown element: {self.element}")
        if self.max_triggers is not None and (type(self.max_triggers) is not int or self.max_triggers < 0):
            raise ValueError(f"Invalid trigger limit: {self.name}")
        if self.penetration < 0 or self.hp_below_fraction is not None and not 0 < self.hp_below_fraction <= 1:
            raise ValueError(f"Invalid penetration or HP trigger: {self.name}")
        if self.attack_pct is not None and (type(self.attack_pct) is not int or self.attack_pct < 0 or self.scale):
            raise ValueError("Use an integer attack_pct or a fractional scale, not both")
        if self.bonus_pct and self.attack_pct is None:
            raise ValueError("bonus_pct requires attack_pct")
        if self.secondary:
            allowed = {"cannot_dodge", "heal_flat", "heal_max_hp_pct", "stun_turns", "buff"}
            if self.kind != "damage" or set(self.secondary) - allowed:
                raise ValueError("Invalid linked skill effect")
            buff = self.secondary.get("buff")
            if buff is not None:
                if (buff.get("stat") not in ("攻击", "防御", "闪避", "暴击")
                        or not _numeric(buff.get("points")) or type(buff.get("turns")) is not int
                        or buff["turns"] < 1):
                    raise ValueError("Invalid linked buff")
                if buff["stat"] in ("闪避", "暴击") and (
                        not _numeric(buff.get("rate_delta")) or buff["rate_delta"] > 1):
                    raise ValueError("Rating buffs need a scenario-specific effective rate_delta")
            if (not _numeric(*(self.secondary.get(k, 0) for k in ("heal_flat", "heal_max_hp_pct", "stun_turns")))
                    or type(self.secondary.get("stun_turns", 0)) is not int
                    or self.secondary.get("heal_max_hp_pct", 0) > 100):
                raise ValueError("Invalid linked healing or control effect")

    def magnitude(self, attack):
        if self.attack_pct is None:
            return self.flat + self.scale * attack
        base = self.flat + attack * self.attack_pct // 100
        return base * (100 + self.bonus_pct) // 100 + self.post_bonus_flat


def catalog_effect(row, *, rank=1, bonus_pct=0, flat_source=None, rate_delta=None,
                   runes=None, flat_order=None):
    """Compile one published 'combat/effects' row into a scenario.

    Unverified enhancements are opt-in. Two sources disagree for some items;
    force an explicit choice instead of using whichever happens to load first.
    """
    if type(rank) is not int or not 1 <= rank <= len(row["flat_by_rank"]):
        raise ValueError("Rank outside APK range")
    if flat_source not in (None, "table", "description"):
        raise ValueError("Unknown flat source")
    if row.get("conflict") and not flat_source:
        raise ValueError("Conflicting item description and combat table; choose a flat_source")
    flat = row["flat_by_rank"][rank - 1]
    if flat_source == "description":
        if row["category"] != "artifact":
            raise ValueError("Description alternative is only available for combat artifacts")
        flat = row.get("item_description_flat", flat)
    runes = {} if runes is None else runes
    if (not isinstance(runes, dict) or set(runes) - {"element_bonus_pct", "extra_element_flat", "extra_triggers"}
            or any(type(value) is not int or value < 0 for value in runes.values())
            or runes and row["category"] != "artifact"):
        raise ValueError("Invalid artifact rune specification")
    if runes.get("element_bonus_pct"):
        if bonus_pct:
            raise ValueError("Resolve rune and other percentage bonuses once before applying")
        bonus_pct = runes["element_bonus_pct"]
    extra = runes.get("extra_element_flat", 0)
    if flat_order not in (None, "before", "after") or (extra and bonus_pct and flat_order is None):
        raise ValueError("Choose flat_order before or after the percentage when both bonuses are present")
    if flat_order != "after":
        flat, extra = flat + extra, 0
    secondary = dict(row.get("secondary", {}))
    hp_below = secondary.pop("hp_below_pct", None)
    if rate_delta is not None:
        if secondary.get("buff", {}).get("stat") not in ("闪避", "暴击"):
            raise ValueError("No rating conversion is applicable")
        secondary["buff"] = dict(secondary["buff"], rate_delta=rate_delta)
    return Effect(row["name"], "damage", row["chance_pct"] / 100, flat=flat,
                  category=row["category"], attack_pct=row["attack_pct"], bonus_pct=bonus_pct,
                  max_triggers=row["max_triggers"] + runes.get("extra_triggers", 0),
                  element=row["element"], replaces_basic=True, post_bonus_flat=extra,
                  hp_below_fraction=hp_below / 100 if hp_below is not None else None, secondary=secondary)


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
    pet_defense: float | None = None  # Target's 妖防. Unknown is not zero.

    def __post_init__(self):
        if (not _numeric(self.attack, self.defense, self.hp, self.speed, self.basic_scale,
                         self.crit_multiplier, *self.resist.values())
                or self.hp <= 0 or self.crit_multiplier < 1 or set(self.resist) - set(ELEMENTS)):
            raise ValueError("Invalid panel")
        if any(not 0 <= x <= 1 for x in (self.crit_rate, self.dodge_rate, self.reduction)):
            raise ValueError("Effective rates must be between 0 and 1")
        if self.pet_defense is not None and not _numeric(self.pet_defense):
            raise ValueError("Invalid pet_defense")


class State:
    def __init__(self, actor):
        self.actor = actor
        self.hp = actor.hp
        self.stunned = 0
        self.reduction = 0
        self.reduction_left = 0
        self.cooldowns = {}
        self.triggers = {}
        self.buffs = {}

    def stat(self, key, base, current_round):
        return base + sum(value for stat, value, end in self.buffs.values()
                          if key == stat and current_round < end)


def damage(amount, target, bypass, element, floor):
    mitigation = target.actor.resist.get(element, 0) if element else 0 if bypass else target.actor.defense
    reduction = min(1, target.actor.reduction + target.reduction)
    return max(floor, math.floor(max(0, amount - mitigation) * (1 - reduction)))


def observed_physical_bounds(base, *, floating=(-5, 5), unbroken=(1, 5)):
    """Conditional support for a landed hit before reduction and HP truncation."""
    if base <= 0:
        return unbroken
    return tuple(max(1, math.floor(base + bound)) for bound in floating)


def priority_window(chances):
    """Alternative probabilities over currently eligible, ordered effects.

    The settings screen documents blocking *after* the 100% prefix, not how
    the marginal skill is allocated inside it. Pass fractions, e.g. [.25,.55,.25].
    These single-trigger hypotheses do not describe independent rolls.
    """
    cumulative = 0.0
    clipped, weights = [], []
    for probability in chances:
        if not _numeric(probability) or probability > 1:
            raise ValueError("Use fractions in [0, 1]")
        eligible = probability if cumulative < 1 else 0
        clipped.append(min(eligible, max(0, round(1 - cumulative, 12))))
        weights.append(eligible)
        cumulative = round(cumulative + eligible, 12)
    return {"cumulative": clipped, "weighted_prefix": [p / max(1, cumulative) for p in weights],
            "no_skill": max(0, round(1 - cumulative, 12)), "prefix_mass": cumulative}


def duel(player, enemies, rng, *, pet=None, round_limit=50, round_scope="battle",
         carry_hp=True, carry_effects=True, min_damage=1, pet_target_chance=0,
         trace=False, profile="baseline", proc_mode=None, physical_jitter=None,
         spell_physical=None, pet_follows_owner=None, pet_true_damage=None,
         unbroken_jitter=None, pet_jitter=None, physical_crit_multiplier=None,
         element_crit_multiplier=None, pet_after_dodge=True, pet_after_stun=True,
         consume_on_dodge=True, secondary_on_dodge=False, pet_defense_mode=None):
    """Each enemy is a wave. The caller chooses carryover and round-limit rules.

    None retains legacy profile behavior. 'subtract' models non-elemental pet
    hits with a separate enemy.pet_defense in every wave. It assumes a flat
    subtraction, not an empirically established damage formula. The legacy
    bypass flags concern ordinary defense only. For active pet effects use
    category='pet_technique' or 'pet_talent'; one can trigger per round.
    """
    if not enemies or type(round_limit) is not int or round_limit < 1 or round_scope not in ("battle", "wave"):
        raise ValueError("Invalid round limit, scope or enemy list")
    if not _numeric(min_damage) or not 0 <= pet_target_chance <= 1:
        raise ValueError("Invalid damage floor or target chance")
    defaults = PROFILES.get(profile)
    if defaults is None:
        raise ValueError("Unknown profile")
    if pet_defense_mode not in (None, "subtract"):
        raise ValueError("Unknown pet_defense_mode")
    if pet_defense_mode == "subtract":
        if pet_true_damage:
            raise ValueError("pet_true_damage conflicts with subtracting pet_defense")
        if pet and any(not _numeric(enemy.pet_defense) for enemy in enemies):
            raise ValueError("Explicit enemy pet_defense required in every wave")
        if pet and any(skill.element and skill.kind == "damage" for skill in pet.effects):
            raise ValueError("Elemental pet damage is not modeled with pet_defense")
        pet_true_damage = False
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
    if any(not _numeric(v) or v < 1 for v in (element_crit_multiplier, physical_crit_multiplier) if v is not None):
        raise ValueError("Invalid damage multiplier")
    ranges = (physical_jitter, unbroken_jitter, pet_jitter)
    if proc_mode not in ("cumulative", "weighted_prefix", "independent", "catalog_priority") or any(
        not isinstance(bounds, (list, tuple)) or len(bounds) != 2
        or any(type(v) is not int for v in bounds) or bounds[0] > bounds[1]
        for bounds in ranges if bounds is not None
    ):
        raise ValueError("Invalid proc mode or physical jitter")
    if unbroken_jitter is not None and unbroken_jitter[0] < 0:
        raise ValueError("Unbroken hits cannot have negative damage")
    hero = State(player)
    companion = State(pet) if pet else None
    total_rounds = player_damage_taken = pet_damage_taken = damage_done = 0
    events = []
    wave_log = []
    turn_log = []
    waves_cleared = 0

    def strike(attacker, target, amount, bypass=False, element=None, name="basic",
               penetration=0, physical_component=0, cannot_dodge=False):
        nonlocal player_damage_taken, pet_damage_taken, damage_done
        dodge = min(1, target.stat("闪避", target.actor.dodge_rate, total_rounds))
        evaded = rng.random() < dodge and not cannot_dodge
        is_critical = False
        physical = elemental = None
        if evaded:
            amount = 0
        else:
            is_critical = rng.random() < min(1, attacker.stat("暴击", attacker.actor.crit_rate, total_rounds))
            critical = attacker.actor.crit_multiplier if is_critical else 1
            is_pet = attacker is companion
            has_physical = not element or physical_component > 0
            raw = amount if not element else physical_component
            true_damage = is_pet and pet_true_damage
            if is_pet and pet_defense_mode == "subtract":
                defense = target.actor.pet_defense
            else:
                defense = 0 if bypass or true_damage else target.stat("防御", target.actor.defense, total_rounds)
            physical_multiplier = (physical_crit_multiplier or critical) if is_critical else 1
            elemental_multiplier = (element_crit_multiplier or critical) if is_critical else 1
            if unbroken_jitter is not None:
                # The calibrated multiplier applies to the post-defense physical component.
                base = max(0, raw - defense) * physical_multiplier
                bounds = observed_physical_bounds(base, floating=pet_jitter if is_pet and pet_jitter else physical_jitter,
                                                  unbroken=unbroken_jitter)
                physical = rng.randint(*bounds) if has_physical else 0
            else:
                physical = max(0, raw * physical_multiplier - defense)
                jitter = pet_jitter if is_pet and pet_jitter is not None else (0, 0) if true_damage else physical_jitter
                if has_physical and any(jitter):
                    physical = max(0, physical + rng.randint(*jitter))
            elemental = max(0, amount * elemental_multiplier - max(
                0, target.actor.resist.get(element, 0) - penetration)) if element else 0
            reduction = min(1, target.actor.reduction + target.reduction)
            amount = max(min_damage, math.floor((physical + elemental) * (1 - reduction)))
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
                           "target_hp_after": target.hp, "cannot_dodge": cannot_dodge,
                           "evaded": evaded, "hp_capped": actual < amount,
                           "physical_before_reduction": physical, "element_before_reduction": elemental})
        return not evaded

    def secondary(attacker, target, skill):
        # Candidate timing: apply once per activation, including this round for buffs.
        linked = skill.secondary
        recovered = linked.get("heal_flat", 0) + attacker.actor.hp * linked.get("heal_max_hp_pct", 0) // 100
        attacker.hp = min(attacker.actor.hp, attacker.hp + recovered)
        target.stunned = max(target.stunned, linked.get("stun_turns", 0))
        buff = linked.get("buff")
        if buff:
            value = buff["rate_delta"] if buff["stat"] in ("闪避", "暴击") else buff["points"]
            attacker.buffs[skill.name] = (buff["stat"], value, total_rounds + buff["turns"])

    # The screen's prefix cutoff applies to spells and combat artifacts. Do
    # not assume pet skills or enemies share the player's priority mechanism.
    player_prefix = bool(player.effects) and all(
        e.category in {"spell", "artifact"} and e.kind == "damage" and e.replaces_basic
        and e.group == player.effects[0].group for e in player.effects
    )

    def eligible(attacker, index, skill):
        return (total_rounds >= attacker.cooldowns.get(index, 0)
                and (skill.max_triggers is None or attacker.triggers.get(index, 0) < skill.max_triggers)
                and (skill.hp_below_fraction is None or attacker.hp < attacker.actor.hp * skill.hp_below_fraction))

    def turn(attacker, target):
        stunned = attacker.stunned > 0
        attempted = landed = False
        before = attacker.hp
        if attacker.stunned:
            attacker.stunned -= 1
        else:
            replaced = physical_used = pet_active_used = False
            groups = set()
            mode = proc_mode
            if mode == "catalog_priority":
                mode = "cumulative" if player_prefix and attacker is hero else "independent"
            roll = rng.random() if mode in ("cumulative", "weighted_prefix") else None
            probabilities = None
            if roll is not None and attacker.actor.effects:
                # Only the first successful skill can consume the turn. Count
                # eligible effects before drawing from the active prefix.
                probabilities = priority_window(
                    skill.chance if eligible(attacker, index, skill) else 0
                    for index, skill in enumerate(attacker.actor.effects)
                )[mode]
            for index, skill in enumerate(attacker.actor.effects):
                if target.hp <= 0:
                    break
                active_pet = attacker is companion and skill.category in PET_ACTIVE
                if active_pet and pet_active_used:
                    continue
                if skill.replaces_basic and replaced or skill.group and skill.group in groups:
                    continue
                if not eligible(attacker, index, skill):
                    continue
                count = attacker.triggers.get(index, 0)
                if roll is not None:
                    roll -= probabilities[index]
                    triggered = roll < 0
                else:
                    triggered = rng.random() < skill.chance
                if not triggered:
                    continue
                pet_active_used |= active_pet
                if skill.group:
                    groups.add(skill.group)
                replaced |= skill.replaces_basic or roll is not None or bool(skill.element and spell_physical)
                attack = attacker.stat("攻击", attacker.actor.attack, total_rounds)
                amount = skill.magnitude(attack)
                skill_landed = False
                for hit in range(skill.hits):
                    if target.hp <= 0:
                        break
                    if skill.kind == "damage":
                        attempted = True
                        attach = not physical_used and not hit and attacker is not companion and skill.element and spell_physical
                        physical = attack * attacker.actor.basic_scale if attach else 0
                        physical_used |= bool(attach)
                        skill_landed |= strike(attacker, target, amount, skill.bypass_defense, skill.element,
                                               skill.name, skill.penetration, physical,
                                               skill.secondary.get("cannot_dodge", False))
                    elif skill.kind == "heal":
                        attacker.hp = min(attacker.actor.hp, attacker.hp + amount)
                    elif skill.kind == "stun":
                        target.stunned = max(target.stunned, skill.duration)
                    elif skill.kind == "reduction":
                        attacker.reduction = min(1, amount)
                        attacker.reduction_left = skill.duration + 1
                landed |= skill_landed
                if skill.secondary and (skill_landed or secondary_on_dodge):
                    secondary(attacker, target, skill)
                if skill.kind != "damage" or skill_landed or consume_on_dodge:
                    attacker.triggers[index] = count + 1
                    attacker.cooldowns[index] = total_rounds + skill.cooldown + 1
                if roll is not None:
                    break
            if not replaced and target.hp > 0:
                attempted = True
                landed |= strike(attacker, target, attacker.stat("攻击", attacker.actor.attack, total_rounds)
                                 * attacker.actor.basic_scale, attacker.actor.basic_bypass_defense)
        if attacker.reduction_left:
            attacker.reduction_left -= 1
            if not attacker.reduction_left:
                attacker.reduction = 0
        if trace:
            turn_log.append({"wave": wave + 1, "round": total_rounds,
                             "actor": "player" if attacker is hero else "pet" if attacker is companion else "enemy",
                             "stunned": stunned, "all_hits_evaded": attempted and not landed,
                             "hp_before": before, "hp_after": attacker.hp,
                             "triggers": dict(attacker.triggers)})
        return (not stunned or pet_after_stun) and (not attempted or landed or pet_after_dodge)

    for wave, actor in enumerate(enemies):
        allowance = round_limit - total_rounds if round_scope == "battle" else round_limit
        # Keep the pending enemy in the timeout report, but only reset on entry.
        if wave and allowance > 0:
            for state in (hero, companion):
                if state is None:
                    continue
                if not carry_hp:
                    state.hp = state.actor.hp
                if not carry_effects:
                    state.stunned = state.reduction_left = state.reduction = 0
                    state.cooldowns.clear()
                    state.triggers.clear()
                    state.buffs.clear()
        enemy = State(actor)
        participants = [hero] + ([companion] if companion and not pet_follows_owner else []) + [enemy]
        order = sorted(participants, key=lambda s: s.actor.speed, reverse=True)
        wave_start = total_rounds
        entry_hp = hero.hp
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
                can_follow = turn(state, target)
                if state is hero and can_follow and pet_follows_owner and companion and companion.hp > 0 and enemy.hp > 0:
                    turn(companion, enemy)
            if hero.hp <= 0 or enemy.hp <= 0:
                break
        if trace:
            wave_log.append({"wave": wave + 1, "rounds": total_rounds - wave_start,
                             "entry_hp": entry_hp, "exit_hp": hero.hp, "enemy_hp": enemy.hp,
                             "entered": total_rounds > wave_start})
        if enemy.hp > 0 or hero.hp <= 0:
            break
        waves_cleared += 1
    result = {"win": waves_cleared == len(enemies), "rounds": total_rounds,
              "outcome": "win" if waves_cleared == len(enemies) else "death" if hero.hp <= 0 else "timeout",
              "waves_cleared": waves_cleared, "remaining_hp": hero.hp,
              "damage_taken": player_damage_taken, "pet_damage_taken": pet_damage_taken,
              "damage_done": damage_done, "remaining_enemy_hp": enemy.hp}
    if pet and pet_defense_mode == "subtract":
        result.update(pet_defense_mode=pet_defense_mode, pet_defense_assumption=PET_SUBTRACT_NOTE)
    if trace:
        result["events"] = events
        result["turn_log"] = turn_log
        result["wave_log"] = wave_log
    return result


def evaluate(player, enemies, *, trials=1, seed=0, calibrated=False, **kwargs):
    if type(trials) is not int or not 1 <= trials <= 20000:
        raise ValueError("trials must be in 1..20000")
    if calibrated and kwargs.get("profile") != "calibrated":
        raise ValueError("Use explicit calibrated profile before reporting a probability")
    kwargs["trace"] = False  # Only duel() returns traces; do not retain thousands of unused copies.
    results = [duel(player, enemies, random.Random(seed + i), **kwargs) for i in range(trials)]
    wins = [r for r in results if r["win"]]
    return {
        "type": "模型推算", "seed": seed, "trials": trials, "scenario_wins": len(wins),
        "scenario_win_fraction": len(wins) / trials,
        "outcome_counts": {key: sum(r["outcome"] == key for r in results) for key in ("death", "timeout", "win")},
        "win_probability": None,
        **{k: results[0][k] for k in ("pet_defense_mode", "pet_defense_assumption") if k in results[0]},
        "probability_status": "命中与伤害区间的局部校准不等于胜率校准。样本比例仅适用于输入场景。",
        "expected_kill_rounds_given_win": mean(r["rounds"] for r in wins) if wins else None,
        **{key: mean(r[key] for r in results)
           for key in ("damage_taken", "remaining_hp", "damage_done", "remaining_enemy_hp")},
    }


def minimum_stat(player, enemies, stat, upper, *, target=1, trials=1, seed=0, **rules):
    if stat not in ("attack", "defense", "hp") or type(upper) is not int or upper < 1 or not 0 < target <= 1:
        raise ValueError("Invalid threshold request")
    model = PROFILES.get(rules.get("profile", "baseline"), {})
    jitter = rules.get("physical_jitter") or model.get("physical_jitter", (0, 0))
    unbroken = rules.get("unbroken_jitter") or model.get("unbroken_jitter")
    pet_jitter = (rules.get("pet_jitter") or model.get("pet_jitter")) if rules.get("pet") else None
    if any(span and span[0] != span[1] for span in (jitter, unbroken, pet_jitter)):
        raise ValueError("Threshold search requires deterministic physical damage")
    if unbroken and unbroken[0] > max(1, jitter[0]):
        raise ValueError("Unbroken damage can exceed landed damage at the defense boundary")
    actors = [player, *enemies, *([rules["pet"]] if rules.get("pet") else [])]
    if any(e.hp_below_fraction is not None or e.secondary.get("buff", {}).get("stat") in ("暴击", "闪避")
           for a in actors for e in a.effects):
        raise ValueError("Reactive HP or rating triggers can violate deterministic monotonicity")
    if len(enemies) > 1 and any(a.effects for a in actors):
        raise ValueError("Wave timing may change cooldown or activation availability")
    if any(e.kind in ("heal", "reduction") for enemy in enemies for e in enemy.effects):
        raise ValueError("Threshold search requires a monotone scenario; reactive enemies may break it")
    if any(a.crit_rate not in (0, 1) or a.dodge_rate not in (0, 1) or any(e.chance not in (0, 1) for e in a.effects)
           for a in actors) or rules.get("pet_target_chance", 0) not in (0, 1):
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


_FLAT_STATS = {"攻击": "attack", "防御": "defense", "生命": "hp", "速度": "speed"}
_RATINGS = {"暴击": "crit", "闪避": "dodge"}
_TALISMAN_EFFECTS = set(_FLAT_STATS.values()) | {
    "crit_rating", "dodge_rating", "crit_rate_delta", "dodge_rate_delta"}
_TALISMAN_INFO = {"name", "source", "description", "cost", "active", "stacking_confirmed",
                  "formula_id", "item_id", "quality", "craft_time_raw", "ink", "difficulty_raw",
                  "duration_game_years", "applies_to_pvp", "stat", "points"}


def _talisman_panel(player, talisman, pvp, *, compare=False):
    """Resolve one catalog row OR an existing scenario without mutating either input."""
    if not isinstance(talisman, dict) or talisman.keys() - _TALISMAN_INFO - _TALISMAN_EFFECTS:
        raise ValueError("Unsupported talisman fields")
    if type(pvp) is not bool or any(type(talisman[k]) is not bool for k in
                                   ("active", "stacking_confirmed") if k in talisman):
        raise ValueError("Invalid talisman activation or stacking flag")
    if talisman.get("applies_to_pvp") is not None and type(talisman["applies_to_pvp"]) is not bool:
        raise ValueError("Invalid talisman PvP flag")
    if "duration_game_years" in talisman:
        years = talisman["duration_game_years"]
        if type(years) is not int or years <= 0:
            raise ValueError("Invalid talisman duration")
    active = not pvp and talisman.get("active", True)
    effects = {k: talisman[k] for k in _TALISMAN_EFFECTS.intersection(talisman)}
    changes = {}
    if "stat" in talisman or "points" in talisman:
        stat, points = talisman.get("stat"), talisman.get("points")
        if not isinstance(stat, str) or type(points) is not int or points <= 0:
            raise ValueError("Catalog talismans require a stat and positive integer points")
        rating = _RATINGS.get(stat)
        if effects.keys() - ({rating + "_rate_delta"} if rating else set()):
            raise ValueError("Do not combine a catalog row with an already-resolved talisman effect")
        if stat in _FLAT_STATS:
            effects[_FLAT_STATS[stat]] = points
        elif rating:
            effects[rating + "_rating"] = points
        elif len(stat) == 2 and stat[0] in ELEMENTS and stat[1] == "抗":
            element = stat[0]
            changes["resist"] = {**player.resist, element: player.resist.get(element, 0) + points}
        else:
            raise ValueError(f"Unsupported talisman stat: {stat}")
    elif not effects and ("item_id" in talisman or "formula_id" in talisman):
        raise ValueError("Missing catalog talisman effect")

    if not _numeric(*effects.values()):
        raise ValueError("Invalid talisman effect")
    count = len(changes)
    for attr in _FLAT_STATS.values():
        if amount := effects.get(attr, 0):
            changes[attr] = getattr(player, attr) + amount
            count += 1
    for attr in _RATINGS.values():
        rating = effects.get(attr + "_rating", 0)
        if active and rating and attr + "_rate_delta" not in effects:
            raise ValueError("Rating talismans require an explicit scenario-specific rate delta")
        delta = effects.get(attr + "_rate_delta", 0)
        if delta > 1:
            raise ValueError("Invalid talisman rate delta")
        if rating or delta:
            count += 1
            changes[attr + "_rate"] = min(1, getattr(player, attr + "_rate") + delta)
            base = getattr(player, attr + "_rating")
            if rating and base is not None:
                changes[attr + "_rating"] = base + rating
    uncertain = count > 1 and talisman.get("stacking_confirmed") is not True
    if uncertain and (talisman.get("stacking_confirmed") is False or (active and not compare)):
        raise ValueError("Split unconfirmed combinations or compare them as conditional plans")
    return (replace(player, **changes) if active else player), active, uncertain


def apply_talisman(player, talisman, *, pvp=False):
    """Assume an active PvE scenario unless disabled. A catalog row is one effect."""
    return _talisman_panel(player, talisman, pvp)[0]


def compare_plans(player, enemies, talismans, *, trials=1, seed=0, target=1,
                  threshold_upper=None, pvp=False, **rules):
    """Compare alternatives. Catalog rows assume full-duration PvE activation unless disabled.

    Set active=True only after checking the mode and expiry before ranking a catalog
    item by an explicit common-unit cost. Ink alone never supplies that cost.
    """
    if not 0 < target <= 1:
        raise ValueError("Invalid target")
    plans = []
    for talisman in talismans:
        if not isinstance(talisman, dict) or not _numeric(talisman.get("cost", 0)):
            raise ValueError("Invalid talisman cost")
        panel, active, uncertain = _talisman_panel(player, talisman, pvp, compare=True)
        result = {"talisman": talisman, "applied": active,
                  "activation_unverified": active and "stat" in talisman and "active" not in talisman,
                  "stacking_unverified": uncertain, **evaluate(panel, enemies, trials=trials, seed=seed, **rules)}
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
    passing = []
    for row in plans:
        item = row["talisman"]
        bare = item.get("cost") == 0 and item.keys().isdisjoint(_TALISMAN_EFFECTS | {"stat"})
        if ("cost" in item and (row["applied"] or bare) and row["scenario_wins"] >= target * trials
                and not row["stacking_unverified"] and not row["activation_unverified"]):
            passing.append(row)
    return {"plans": plans, "lowest_cost_scenario_plan":
            min(passing, key=lambda row: row["talisman"]["cost"], default=None)}


def scenario_actor(value):
    effects = [catalog_effect(**effect) if "row" in effect else Effect(**effect)
               for effect in value.get("effects", [])]
    return Actor(**{**value, "effects": effects})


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
