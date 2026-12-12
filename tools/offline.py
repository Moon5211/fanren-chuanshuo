"""Rebuild the offline decision page from public JSON. No user state is embedded."""
import argparse
import json
from pathlib import Path
if __package__:
    from .planner import Catalog, herb_exchanges, stone_bases, batches
    from .discovery import ALIASES
    from .encounter_budget import encounter_budget
else:
    from planner import Catalog, herb_exchanges, stone_bases, batches
    from discovery import ALIASES
    from encounter_budget import encounter_budget

ROOT=Path(__file__).resolve().parents[1]


def snapshot(c):
    tables = {r["source_image"]:r for r in c.get("image_tables")}
    fx = {r["name"]:r for r in c.get("craft_recipes") if r["kind"]=="talisman"}
    buffs = [[r["name"],r["points"],r["ink"],fx[r["name"]]["ingredients"]]
             for r in c.get("talisman_stat_buffs") if r.get("stat")=="防御"]
    if any(a[1]>=b[1] for a,b in zip(buffs,buffs[1:])):
        raise ValueError("Expected strictly increasing defense bonuses")
    worlds = {r["map"]:{"stars":r["stars"],"guard":[],"office":[]} for r in c.get("region_guards")}
    for r in c.get("region_guards"):
        worlds[r["map"]]["guard"].append([r["name"][-2:],r["attack_reference"],None,r["boss"],
                                          r["boss_npc_id"],r["area_templates"][r["boss"]]["level"],r["prerequisite_name"]])
    for r in c.get("world_offices"):
        worlds[r["map"]]["office"].append([r["slot"],r["attack_reference"],r["hp_reference"],
                                         r.get("alternate_15",{}).get("attack_reference")])
    special = [[r["target"],r["attack"],r.get("hp"),r.get("purpose")] for r in tables[5]["records"]
               if type(r.get("attack")) is int]
    # Let the public budget validate identity and provenance. Only source facts
    # go into the page, never the placeholder panel or its survival projections.
    names = {row[0] for row in special}
    guard_pairs = {}
    for guard in c.get("region_guards"):
        if guard["name"] not in names:
            continue
        pair = encounter_budget(c, map_id=guard["map_id"], attack=0, defense=0, hp=1,
                                actions=1, enemy_hits=0)["guard_comparison"]
        if pair:
            guard_pairs[pair["area"]] = {
                "scope": pair["scope"], "difference": pair["difference_05_minus_15"],
                "attacks": {str(row["source_image"]): row["attack"] for row in pair["candidates"]}}
    inner = [[r["name"],r["unlock"],r["effect"],r["costs"],r["gain_per_level_linear_scenario"],r["effect_conflict"]]
             for r in c.get("inner_training")]
    meds = [[r["name"],r["stat"],r["points"],r["safe_use_count"],r["ingredients"]]
            for r in c.get("stat_pills")]
    maps = {r["map"]:{ALIASES.get(name,name):[v["per_round"],v["rounds"]] for name,v in r["materials"].items()}
            for r in c.get("exploration_summary")}
    trade,limits = herb_exchanges(c,True)
    costs = {r["name"]:r["stones_per_round"] for r in c.get("exploration_costs")}
    bases = stone_bases(batches(c.get("exploration_samples")))
    source = {str(r["source_image"]):r["original"] for r in c.get("core_image_review")}
    links = {str(r["source_image"]):r["image_url"] for r in c.get("core_image_review")}
    return {"worlds":worlds,"special":special,"guardPairs":guard_pairs,
            "inner":inner,"meds":meds,"maps":maps,"buffs":buffs,
            "trade":trade,"limits":dict(limits),"source":source,"links":links,"costs":costs,"bases":bases,
            "sources":sorted({url for r in c.get("exploration_summary") for v in r["materials"].values()
                              for url in v["sources"]})}


def page(c):
    data=json.dumps(snapshot(c),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    return (ROOT/"tools"/"assistant.html").read_text(encoding="utf8").replace("__SNAPSHOT__",data)


def build(check=False):
    path=ROOT/"发育助手.html"
    blob=page(Catalog()).encode("utf8")
    if check:
        if not path.exists() or path.read_bytes()!=blob:
            raise SystemExit("Offline page mismatch. Run python tools/offline.py")
    elif not path.exists() or path.read_bytes()!=blob:
        path.write_bytes(blob)
    print("Offline snapshot",len(blob),"bytes", "verified" if check else "written")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--check",action="store_true")
    build(parser.parse_args().check)
