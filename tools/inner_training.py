"""Compare upgrade routes using exact APK costs and reviewed image gains."""
import argparse
import json
import math
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def catalog(db):
    db.row_factory = sqlite3.Row
    evidence = json.loads((ROOT / "research/inner_training.json").read_text(encoding="utf-8"))
    gains = evidence["gains_by_id"]
    transcriptions = json.loads((ROOT / "research/round5_tables.json").read_text(encoding="utf-8"))
    details = {r["apk_id"]:r for t in transcriptions if t["source_image"]==28 for r in t["records"]}
    query = """SELECT t.*,l._name AS unlock FROM apk_tableinnertraining t
               LEFT JOIN apk_tablelevel l ON l._level=t._Level2 ORDER BY t._ID"""
    for row in db.execute(query):
        code = row["_ID"]
        cap = row["_Max"]
        total = gains[code - 1] if code <= len(gains) else None
        costs = [int(row[f"_Cost{i}"]) for i in range(1, cap + 1)]
        shown = details.get(code, {})
        if shown and shown["name"] != row["_Name"]:
            raise ValueError(f"Different inner training names at ID {code}")
        expected = row["_word"].replace("{0}",str(total)).replace("修练","修炼")
        observed = re.sub(r"(?<!\d)0+(?=\d)", "",shown.get("gain","")).replace("修练","修炼")
        conflict = bool(shown and observed != expected)
        yield {"id": code, "name": row["_Name"], "unlock": row["unlock"],
               "unlock_level_id": row["_Level2"], "effect": row["_word"], "max_level": cap,
               "costs": costs, "total_cost": sum(costs), "max_gain": total,
               "image_effect": shown.get("gain"), "effect_conflict": conflict,
               "gain_per_level_linear_scenario": None if total is None or conflict else total / cap,
               "source_image": 28 if code <= len(gains) else None,
               "cost_source": "Android APK 1.1.6 / tableinnertraining",
               "gain_source": "原图已人工核对（满重列）" if total is not None else "尚未验证"}


def route(records, upgrades, base_per_tick, tick_seconds=5, breakthrough=None, balance=0,
          rate_multiplier=1):
    records = {item["id"]: item for item in records}
    if min(base_per_tick, tick_seconds, rate_multiplier) <= 0 or balance < 0:
        raise ValueError("Positive rates and nonnegative balance required")
    if breakthrough is not None and breakthrough < 0:
        raise ValueError("Breakthrough cost cannot be negative")
    elapsed = 0.0
    bank = balance
    rate = base_per_tick
    total_cost = 0
    gains = {}
    current_levels = {}
    steps = []
    for code, start, end in upgrades:
        item = records[code]
        if not 0 <= start <= end <= item["max_level"] or current_levels.get(code, start) != start:
            raise ValueError("Invalid or non-contiguous levels")
        current_levels[code] = end
        for level in range(start + 1, end + 1):
            cost = item["costs"][level - 1]
            total_cost += cost
            ticks = math.ceil(max(0, cost - bank) / rate)
            wait = ticks * tick_seconds
            bank += ticks * rate - cost
            elapsed += wait
            gain = item["gain_per_level_linear_scenario"]
            if gain is None:
                raise ValueError(f"No verified image gain for {item['name']}")
            effect = item["effect"]
            gains[effect] = gains.get(effect, 0) + gain
            if effect.startswith("修炼速度"):
                rate += gain * rate_multiplier
            steps.append({"id": code, "level": level, "cost": cost, "gain_linear": gain,
                          "seconds_from_start": elapsed, "rate_per_tick": rate})
    new_rate = rate - base_per_tick
    result = {"cost": total_cost, "gain_by_effect": gains, "steps": steps,
              "points_per_100m_xp": {k: v * 1e8 / total_cost for k, v in gains.items()} if total_cost else {},
              "payback_seconds_at_final_increment": total_cost / new_rate * tick_seconds if new_rate else None}
    if breakthrough is not None:
        baseline = math.ceil(max(0, breakthrough - balance) / base_per_tick) * tick_seconds
        completion = elapsed + math.ceil(max(0, breakthrough - bank) / rate) * tick_seconds
        result["breakthrough_delay_seconds"] = completion - baseline
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rate", type=float, required=True, help="每跳修为")
    parser.add_argument("--tick", type=float, default=5)
    parser.add_argument("--balance", type=float, default=0)
    parser.add_argument("--breakthrough", type=float)
    parser.add_argument("--multiplier", type=float, default=1)
    parser.add_argument("upgrades", nargs="+", help="ID:当前重:目标重，按升级顺序")
    args = parser.parse_args()
    with sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        result = route(catalog(db), [tuple(map(int, spec.split(":"))) for spec in args.upgrades],
                       args.rate, args.tick, args.breakthrough, args.balance, args.multiplier)
    print(json.dumps(result, ensure_ascii=False, indent=2))
