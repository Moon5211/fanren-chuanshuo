"""Cross-check public APK data and synthetic mechanics only. No account inputs."""
import json
import hashlib
import random
import re
import sqlite3
import unittest
from dataclasses import replace
from pathlib import Path

from tools.boss_gap import project, sensitivity
from tools.combat import (Actor, Effect, apply_talisman, catalog_effect, compare_plans,
                          duel, evaluate, minimum_stat, priority_window, scenario_actor)
from tools.combat_validation import (apk_damage_catalog, assess_layers, infer_attack,
                                     infer_physical, predict_observation, validate)
from tools.map_case import artifact_case, fog_sea_lookup, sensitivity as map_sensitivity


ROOT = Path(__file__).resolve().parents[1]


class ApkBattleTests(unittest.TestCase):
    def test_reused_chart_values_match_source(self):
        charts = json.loads((ROOT / "research/round5_extra_battle_pk.json").read_text(encoding="utf-8"))
        refs = [r for im in charts for r in im["records"] if "sha256_of_selection" in r]
        self.assertEqual([r["source_image"] for r in refs], [4, 14])
        for r in refs:
            entries = json.loads((ROOT / r["record_path"]).read_text(encoding="utf-8"))
            chart = next(e for e in entries if e["source_image"] == r["source_image"])
            subset = chart["records"][:r["first_records"]]
            digest = hashlib.sha256(json.dumps(subset, sort_keys=True, ensure_ascii=False,
                                               separators=(",", ":")).encode()).hexdigest()
            self.assertEqual(digest, r["sha256_of_selection"])
        tablets = {im["ordinal"]: im for im in charts if im["guide_id"] == "416326388568557774"}
        self.assertEqual(len(tablets[4]["records"]), 6)
        for tier in tablets[4]["records"]:
            actual = self.db.execute("""
                SELECT l._name, t._cost, t._Star FROM apk_tablewudaobei t
                JOIN apk_tablelevel l ON t._Level = l._level WHERE t._ID = ?
            """, (tier["apk_wudaobei_id"],)).fetchone()
            self.assertEqual(tuple(actual), (tier["realm"], tier["fragments"], tier["stars"]))
        for ordinal in (5, 6):
            entry = tablets[ordinal]
            value, cost, pool = self.db.execute("""
                SELECT g._WorkValue, t._Need, t._Xin FROM apk_tablegongfa g
                JOIN apk_tablewudaobei t ON g._Level = t._Star WHERE g._ID = ?
            """, (entry["apk_gongfa_id"],)).fetchone()
            self.assertIn(str(entry["apk_gongfa_id"]), pool.split(";"))
            self.assertEqual(entry["required_xinde"], cost)
            for item in entry["records"]:
                self.assertEqual(item["bonus"], item["derived_base"] * entry["root_bonus_pct"] // 100)
                self.assertEqual(item["defense"], item["derived_base"] + item["bonus"])
                self.assertEqual(item["running_defense"], value * item["defense"])
                self.assertEqual(item["running_bonus"], value * item["bonus"])

    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.catalog = apk_damage_catalog(cls.db)
        cls.by_id = {row["id"]: row for row in cls.catalog}
        cls.audit = json.loads((ROOT / "research/round5_combat.json").read_text(encoding="utf-8"))
        images = json.loads((ROOT / "research/round5_extra_battle.json").read_text(encoding="utf-8"))
        cls.images = {(r["guide_id"], r["ordinal"]): r for r in images}

    def test_catalog_trigger_counts_ranks_and_conflicts(self):
        self.assertEqual(len(self.catalog), len(self.by_id))
        self.assertEqual(len(self.catalog), 2683)
        self.assertEqual(sum(len(row["flat_by_rank"]) for row in self.catalog), 5795)
        conflicts = [r for r in self.catalog if r.get("conflict")]
        self.assertEqual([r["id"] for r in conflicts],
                         [r["item_id"] for r in self.audit["catalog"]["fixed_damage_conflicts"]])
        for row in conflicts:
            with self.assertRaises(ValueError):
                catalog_effect(row)
            self.assertNotEqual(catalog_effect(row, flat_source="table").flat,
                                catalog_effect(row, flat_source="description").flat)
        for row in self.catalog:
            extra = {}
            if row.get("secondary", {}).get("buff", {}).get("stat") in ("暴击", "闪避"):
                with self.assertRaises(ValueError):
                    catalog_effect(row)
                extra["rate_delta"] = .1
            for rank, flat in enumerate(row["flat_by_rank"], 1):
                effect = catalog_effect(row, rank=rank, flat_source="table", **extra)
                self.assertEqual(effect.magnitude(1000), flat + row["attack_pct"] * 10)

    def test_spell_and_secret_upgrade_links(self):
        q = self.db.execute
        self.assertEqual(q("SELECT count(*) FROM apk_tablehelpcontent h JOIN apk_tablehelproot r ON r._ID=h._index").fetchone()[0], 46)
        self.assertIn("不会造成暴击", q("SELECT _answer FROM apk_tablehelpcontent WHERE _ID=18").fetchone()[0])
        cumulative = 0
        for level, cost, total, refund, loss in q(
                "SELECT _Level,_Cost,_Costalll,_Return,_Lose FROM apk_tablespellupgrade ORDER BY _Level"):
            self.assertEqual((total, refund + loss, loss * 25), (cumulative,) * 3)
            cumulative += cost
        self.assertEqual(level, 9)
        for row in self.audit["ancient_spell_costs"]:
            self.assertEqual(self.by_id[row["spell_id"]]["name"], row["name"])
            query = """SELECT _Type,_TypeID,_Up,_Cost FROM apk_tableancientspellupgrade u
                   JOIN apk_tableancientspell a ON a._ID=u._XianID WHERE a._Mi=?"""
            unique = set()
            for kind, index, gain, cost in q(query, (row["spell_id"],)):
                unique.add((kind, index))
                self.assertEqual(int(gain.split(",")[0]), index + 1)
                self.assertEqual(cost, f"34,{row['spirit_stones']};12337,{row['immortal_qi']};")
            self.assertEqual(len(unique), 120)

    def test_visible_rune_examples_preserve_both_flat_orders(self):
        rows = json.loads((ROOT / "research/round5_extra_battle_pk.json").read_text(encoding="utf-8"))
        examples = [r["records"][0] for r in rows if r["guide_id"] == "440221181275016869" and r["ordinal"] > 1]
        self.assertEqual(len(examples), 2)
        for example in examples:
            source = self.by_id[example["item_id"]]
            self.assertEqual([example["flat"]], source["flat_by_rank"])
            for key in ("chance_pct", "attack_pct", "element", "name"):
                self.assertEqual(example[key], source[key])
            runes = example["runes"]
            if "extra_element_flat" in runes:
                with self.assertRaises(ValueError):
                    catalog_effect(source, runes=runes)
                before = catalog_effect(source, runes=runes, flat_order="before")
                after = catalog_effect(source, runes=runes, flat_order="after")
                self.assertEqual(before.magnitude(1000), (30024 + 150 + 10244) * 123 // 100)
                self.assertEqual(after.magnitude(1000), (30024 + 150) * 123 // 100 + 10244)
                self.assertEqual(before.max_triggers, 2)
            else:
                item = catalog_effect(source, runes=runes)
                self.assertEqual(item.max_triggers, 4)
                self.assertEqual(item.magnitude(1000), (33980 + 150) * 128 // 100)

    def test_demon_guide_samples_and_apk_conflicts(self):
        file = self.audit["pet_guide"]["file"]
        rows = json.loads((ROOT / file).read_text(encoding="utf-8"))
        images = {r["ordinal"]: r["records"] for r in rows if r["guide_id"] == "417966507004266001"}
        self.assertEqual(len(images), 11)
        q = self.db.execute
        pet = images[3][0]
        self.assertEqual(pet["needed"], q("""SELECT a._Exp2-b._Exp2 FROM apk_tablepetlevel a JOIN
                apk_tablepetlevel b ON a._level=b._level+1 WHERE b._level=?""", (pet["level"],)).fetchone()[0])
        self.assertEqual(pet["slots"], q("SELECT _Number FROM apk_tablepethome WHERE _ID=?",
                                          (pet["stable_level"],)).fetchone()[0])
        for row in images[7]:
            fields = "_Att3,_Def3" if row["grade"] == "玄" else "_Att4,_Def4"
            apk = q(f"SELECT {fields} FROM apk_tablepetblood WHERE _ID=?", (row["apk_blood_id"],)).fetchone()
            self.assertEqual(apk, (row["attack"], row["defense"]))
        rage = next(r for r in images[5] if r["name"] == "狂暴")
        self.assertEqual(rage["guide_effect"]["extra_damage_attack_pct"], 5)
        self.assertIn("50%", q("SELECT _Word1 FROM apk_tablepettalent WHERE _ID=?",
                               (rage["apk_talent_id"],)).fetchone()[0])
        self.assertEqual(len(images[6]), 54)
        self.assertTrue(all(len(pet["talents"]) == 5 for pet in images[6]))
        self.assertEqual(len(images[9]), 30)
        for skill in images[9]:
            name, chance, raw, description = q("""SELECT _Name,_Chance,_Effect1,_Word1
                FROM apk_tablepetdecision WHERE _ID=?""", (skill["apk_skill_id"],)).fetchone()
            self.assertEqual(name.removeprefix("凡级"), skill["name"])
            self.assertEqual(chance, skill.get("chance_pct", 0))
            if skill["effect"] == "damage_pct_of_attack":
                self.assertEqual(skill["value"] * 10, raw)
            elif skill["name"] == "御主":
                self.assertIn("极大概率", description)
            else:
                self.assertEqual(skill["value"], raw)

    def test_demon_shop_keys_and_merchant_tokens(self):
        q = self.db.execute
        expected = self.audit["pet_guide"]["token_skills"]
        rows = q("""SELECT w._Name1,d._Index,d._ItemID,d._Name,p._ID
            FROM apk_tabledemonshop d JOIN apk_tabledemonworld w ON d._Area=w._ID
            JOIN apk_tablepetdecision p ON p._Name=d._Name
            WHERE d._Need='1977,1;' AND d._MaxTimes=1 ORDER BY d._Index""")
        self.assertEqual([list(r) for r in rows], expected)
        self.assertEqual(len(expected), 10)
        items = {i for i, in q("SELECT _ID FROM apk_tableitem")}
        needs = q("""SELECT d._Need FROM apk_tabledemonshop d
                  JOIN apk_tableitem i ON i._ID=d._ItemID AND i._Name=d._Name""").fetchall()
        self.assertEqual(len(needs), 391)
        costs = [entry.split(",") for need, in needs for entry in need.split(";") if entry]
        self.assertEqual(len(costs), 638)
        self.assertTrue(all(int(code) in items and int(n) > 0 for code, n in costs))

    def test_ancient_spell_1080_nodes_against_screenshot(self):
        row = self.images["449762121962489094", 9]["records"][0]
        self.assertEqual(sum(node["complete"] for node in row["nodes"]), row["progress"])
        names = dict(self.audit["body_power_types"])
        names.update({"4": "生命", "6": "速度"})
        observed = {stat: 0 for stat in names.values()}
        nodes = list(self.db.execute("""SELECT _XianID,_Type,_TypeID,_Up FROM apk_tableancientspellupgrade
                                       ORDER BY _XianID,_Type,_TypeID"""))
        self.assertEqual(len(nodes), 1080)
        for pos, (i, j, k, effect) in enumerate(nodes):
            base = 300 + 20 * (i + j - 2)
            points = base * 10 if k == 3 else base // 2 if k >= 7 else base
            self.assertEqual(effect, f"{k + 1},{points};")
            if pos < row["progress"]:
                observed[names[str(k+1)]] += points
        self.assertEqual(observed, row["cumulative"])

    def test_fog_sea_guards_and_first_refinement(self):
        sea = self.audit["fog_sea"]
        query = self.db.execute
        self.assertEqual(len(sea["sea"]), 10)
        self.assertEqual(len(sea["areas"]), 30)
        self.assertEqual(len(sea["lucky_rewards"]), 60)
        for name, level, realm, palace_id, treasury, area_ids in sea["sea"]:
            view = fog_sea_lookup(name, source=sea)
            record = query("""SELECT f._Level,l._name,n._npcid,n._name,f._Treasury,f._Include
                FROM apk_tablefogsea f JOIN apk_tablelevel l ON l._level=f._Level
                JOIN apk_tablenpc n ON n._npcid=f._Challenge WHERE f._Name=?""", (name,)).fetchone()
            self.assertEqual(record, (level, realm, palace_id, view["palace"]["name"], treasury,
                                      "".join(f"{n};" for n in area_ids)))
            self.assertEqual([r["area_id"] for r in view["areas"]], area_ids)
            for area in view["areas"]:
                guard = area["guard"]
                npc = query("""SELECT n._npcid,n._name,a._Explore FROM apk_tablefogseaarea a
                               JOIN apk_tablenpc n ON n._npcid=a._Guard WHERE a._ID=?""",
                            (area["area_id"],)).fetchone()
                self.assertEqual(npc, (guard["npc_id"], guard["name"], area["exploration_cap"]))
                self.assertNotEqual(guard["npc_id"], palace_id)
                self.assertEqual(len(area["islands"]), 2)
                for i in area["islands"]:
                    value = query("""SELECT f._Place, f._Word, t._Desc,i._explore FROM apk_tablefogsealucky f
                      JOIN apk_tableitem t ON t._ID=f._Reward
                      JOIN apk_tablefogseaisland i ON i._Type=4 AND i._TypeID=f._ID
                      WHERE f._Reward=?""", (i["item_id"],)).fetchone()
                    self.assertEqual(value[0], f"{area['area_id']},{i['order']};")
                    self.assertEqual(value[3], i["threshold"])
                    for desc in value[1:3]:
                        self.assertIn(f"{i['stat']}{i['first_only']}点", desc)
                        self.assertIn("只有第一次炼化时有效", desc)
        islands = fog_sea_lookup("涯海前域", progress=1500, refined=[12039], source=sea)["areas"][0]["islands"]
        self.assertEqual([r["progress_needed"] for r in islands], [0, 1500])
        self.assertEqual([r["potential_gain_if_unclaimed"] for r in islands], [0, 300])
        with self.assertRaises(ValueError):
            fog_sea_lookup("漄海", progress=5, source=sea)
        with self.assertRaises(ValueError):
            fog_sea_lookup("始皇天东域", source=sea)

    def test_treasury_costs_and_mismatched_names(self):
        sea = self.audit["fog_sea"]
        q = self.db.execute
        names = []
        for treasury, row_id, code, item, currency, amount, raw_time in sea["treasury"]:
            record = q("""SELECT d._Name,i._Name,d._Need,d._Time FROM apk_tabledragontreasure d
                    JOIN apk_tableitem i ON d._Get=i._ID||',1;'
                    WHERE d._ID=? AND d._KuID=? AND i._ID=?""", (row_id, treasury, code)).fetchone()
            self.assertEqual(record[1:], (item, f"{currency},{amount};", raw_time))
            if item != record[0]:
                names.append(record[0])
                self.assertEqual(record[0].replace("魔核", "灵核"), item)
        self.assertEqual(len(names), 10)
        self.assertEqual(q("""SELECT count(*) FROM apk_tablefogseaisland i
            JOIN apk_tablefogseaarea a ON a._id=i._Area WHERE i._explore*10=i._Order*a._Explore""").fetchone()[0],
                         300)
        self.assertEqual(q("""SELECT count(*) FROM apk_tablefogseaisland i
            JOIN apk_tablefogseanamelessisland n ON n._PlaceID=i._TypeID WHERE i._Type=5""").fetchone()[0], 60)
        first = sea["artifact_merit"]
        self.assertEqual(first["blueprint_cost_apk"] + first["embryo_cost_apk"] + first["entry_cost_guide"],
                         first["total_with_entry_guide"])

    def test_artifact_basis_all_270_cores_and_first_grade(self):
        q = self.db.execute
        table = q("""SELECT h._ID,h._ItemID,h._Word1,i._Color FROM apk_tableminehe h
                     JOIN apk_tableitem i ON i._ID=h._ItemID""")
        cores = {key: (item, desc, color) for key, item, desc, color in table}
        self.assertEqual(len(cores), 270)
        sample = self.images["434707947877043493", 10]["records"]
        for rec in sample:
            rows = [cores[n] for n in rec["apk_minehe_ids"]]
            self.assertEqual([r[2] for r in rows], [2, 3, 4])
            self.assertEqual([float(re.search(r"([\d.]+)%", r[1])[1]) for r in rows], rec["colors_pct"])
        result = artifact_case(dict(core_item_ids=[v[0] for v in cores.values()], attack=100, defense=200,
                                    enemy_max_hp=1000, previous_nonpet_damage=2))
        effects = {r["core"]["id"]: r for r in result["effects"]}
        self.assertEqual(len(effects), 270)
        self.assertEqual(effects[56]["amount_by_basis"], {"enemy_max_hp": [13, 13]})
        self.assertEqual(effects[136]["amount_by_basis"], {"previous_nonpet_damage": [2, 2]})
        self.assertEqual(effects[190]["amount_by_basis"], {"attack": [30, 30]})
        self.assertEqual(effects[217]["missing"], ["wuxing_defense"])
        self.assertEqual(effects[244]["missing"], ["enemy_defense"])

    def test_artifact_exact_ratio_and_shape_scenarios(self):
        data = dict(core_item_ids=[12359, 12440], attack=10000, defense=18301, missing_hp=50,
                    base_trigger_pct=10, base_attack_pct=14, base_fixed_damage=3000)
        result = artifact_case(dict(data, shape="瓶"))
        # The guide threshold 1.83 is rounded and would pick the wrong item.
        self.assertEqual(result["highest_unrounded_healing_before_cap"], [12359])
        self.assertEqual(result["effects"][0]["with_shape_healing"], [2420, 2420])
        self.assertEqual(result["effects"][1]["effective_healing"], [50, 50])
        self.assertEqual(artifact_case(dict(data, shape="印"))["shape_scenarios"]["stun"]["turns"], 1)
        chance = artifact_case(dict(data, shape="幡"))["shape_scenarios"]
        self.assertEqual((chance["additive_pct"], chance["relative_pct"]), (13, 10.3))
        sword = artifact_case(dict(data, shape="剑"))["shape_scenarios"]
        self.assertEqual(sword["guide_fixed_only_increase"], [300, 300])
        self.assertEqual(sword["if_also_scaled_increase"], [440, 440])
        with self.assertRaises(ValueError):
            artifact_case(dict(data, core_item_ids=[1, 2]))

    def test_body_powers_and_essences(self):
        q = self.db.execute
        notes = self.audit["body_power_types"]
        rows = list(q("""SELECT s._Type,i._Desc FROM apk_tablebodymagicpowersmall s
            JOIN apk_tablebodymagicpowerbig b ON b._ID=s._DaID AND instr(s._Name,b._Name)=1
            JOIN apk_tableitem i ON i._ID=s._ItemID AND i._Name=s._Name"""))
        self.assertEqual(len(rows), 110)
        for kind, desc in rows:
            self.assertIn("增加" + notes[str(kind)], desc)
        links = list(q("""SELECT a._ID,b._ID,b._Name FROM apk_tableactiveffect a
                   JOIN apk_tablebodymagicpowerbig b ON instr(a._Word2,b._Name)>0 ORDER BY a._ID"""))
        self.assertEqual(links, [(x["log_id"], x["power_id"], x["name"]) for x in self.audit["body_power_active_link"]])
        blood = self.audit["blood_essence"]
        names = {name for name, in q("""SELECT r._Name FROM apk_tablepetrace r
                 JOIN apk_tablepetblood b ON b._ID=r._ID AND b._Name=r._Name||'血脉'""")}
        ids = set()
        species = set()
        for first, others in q("SELECT _Txm,_Glxm FROM apk_tablepetbloodclould"):
            item_ids = [first, *map(int, others.strip(";").split(";"))]
            ids.update(item_ids)
            for i, (code, tier) in enumerate(zip(item_ids, blood["grades"], strict=True)):
                name, desc = q("SELECT _Name,_Desc FROM apk_tableitem WHERE _ID=?", (code,)).fetchone()
                if i == 0:
                    key = name.split("精血（")[0]
                    self.assertIn(key, names)
                    species.add(key)
                self.assertEqual(name, f"{key}精血（{tier['grade']}品）")
                self.assertIn(f"修为{tier['xp']}点，并有{tier['insight_or_upgrade_pct']}%几率", desc)
        self.assertEqual((len(species), len(ids)), (blood["species"], 480))

    def test_conditional_secret_spell_and_healing(self):
        player = scenario_actor({"attack": 10, "defense": 0, "hp": 100,
                                 "effects": [{"row": self.by_id[97]}]})
        enemy = Actor(60, 0, 100000, speed=2, dodge_rate=1)
        trace = duel(player, [enemy], random.Random(0), round_limit=1, trace=True)
        self.assertTrue(trace["events"][1]["cannot_dodge"])
        self.assertFalse(trace["events"][1]["evaded"])
        self.assertEqual(trace["remaining_hp"], 60)
        self.assertEqual(trace["damage_done"], self.by_id[97]["flat_by_rank"][0] + 3)
        edge = duel(player, [replace(enemy, attack=50)], random.Random(0), round_limit=1)
        self.assertEqual(edge["damage_done"], 0)

    def test_secret_buff_duration_and_linked_control(self):
        stun = replace(catalog_effect(self.by_id[102]), chance=1)
        hero = Actor(20, 0, 100, effects=[stun])
        enemy = Actor(20, 0, 100000)
        result = duel(hero, [enemy], random.Random(1), round_limit=2, trace=True)
        self.assertEqual(result["damage_taken"], 20)
        self.assertTrue(result["turn_log"][1]["stunned"])
        shield = replace(catalog_effect(self.by_id[98]), chance=1)
        result = duel(replace(hero, effects=[shield]), [enemy], random.Random(1), round_limit=11)
        self.assertEqual(result["damage_taken"], 30)


class PartialEvidenceTests(unittest.TestCase):
    def test_integer_inversion_matches_full_grid(self):
        row = {"id": 1, "category": "artifact", "flat_by_rank": [10], "attack_pct": 17,
               "element": "土", "name": "example"}
        for boost in (0, 4):
            for resist in (0, 14):
                for multiplier in (1, 2):
                    def predicted(attack):
                        return max(0, ((attack * 17 // 100 + 10) * (100 + boost) // 100) * multiplier - resist)
                    for obs in range(40):
                        hit = {"id": "1", "layer": "L2", "observed": [obs + 25, obs + 25],
                               "effect_id": 1, "displayed_element": obs, "critical": True}
                        result = infer_attack([hit], [row], resist={"土": resist},
                                              artifact_bonus_pct=[boost], element_crit_multiplier=multiplier)
                        values = [i for lo, hi in result["element_only_support"] for i in range(lo, hi + 1)]
                        self.assertEqual(values, [i for i in range(350) if predicted(i) == obs])

    def test_physical_inversion_with_truncation_and_unbroken_branch(self):
        hits = [{"id": 1, "layer": "L1", "observed": [95, 105]},
                {"id": 2, "layer": "L1", "observed": [10, 10], "censored": True}]
        fit = infer_attack(hits, [], effective_defense=80)
        self.assertEqual(fit["joint_attack_support"], [[180, 180]])
        self.assertEqual(fit["physical"]["excluded"], [2])
        self.assertEqual(infer_physical(hits, jitter=(1, 5))["positive_net_support"], [])
        low = infer_physical([dict(hits[0], observed=[1, 5])])
        self.assertTrue(low["unbroken_possible"])
        self.assertEqual(low["positive_net_support"], [[1, 6]])
        with self.assertRaises(ValueError):
            infer_attack(hits + [hits[0]], [])

    def test_repeated_spell_cannot_change_rank_between_hits(self):
        row = {"id": 1, "category": "spell", "flat_by_rank": [10, 20], "attack_pct": 50,
               "element": "金", "name": "example"}
        hit = {"id": 1, "layer": "L2", "observed": [40, 40], "effect_id": 1, "displayed_element": 20}
        fit = infer_attack([hit, dict(hit, id=2, displayed_element=30, observed=[50, 50])],
                           [row], resist={"金": 0})
        self.assertEqual(fit["element_only_support"], [])
        self.assertEqual(infer_attack([hit], [row])["unresolved_elements"], [1])

    def test_partial_critical_before_and_after_defense(self):
        hit = {"layer": "L1", "critical": True, "net_physical_base": 20}
        self.assertIsNone(predict_observation(hit, "historical"))
        self.assertEqual(predict_observation(dict(hit, target_defense=60), "historical"), (61, 65))
        self.assertEqual(predict_observation(hit, "calibrated"), (35, 45))

    def test_duplicate_conflicts_missing_fields_and_outcomes(self):
        observation = {"id": 1, "layer": "L1", "observed": [10, 10], "net_physical_base": 10}
        case = {"id": "a", "split": "calibration", "source": "synthetic",
                "observations": [observation, dict(observation, observed=[11, 11])]}
        with self.assertRaises(ValueError):
            assess_layers([case])
        actor = {"attack": 10, "defense": 0, "hp": 100}
        case = dict(case, observations=[], player=actor, enemies=[actor],
                    observed={"outcome": "death"}, rules={"round_limit": 1})
        row = validate([case], trials=2)["calibration"]["candidate"]
        self.assertEqual(row["metrics"]["outcome_mismatch_fraction"]["mae"], 1)
        partial = dict(case, player=dict(actor, hp=None, crit_rating=10))
        self.assertEqual(validate([partial])["skipped"][0]["missing"], ["player.hp", "player.crit_rate"])
        with self.assertRaises(ValueError):
            validate([case, dict(case, id="b", battle_id="a", observed={"outcome": "timeout"})])


class ScenarioTests(unittest.TestCase):
    def test_eligible_prefix_sensitivity(self):
        window = priority_window([.25, .55, .25, .25])
        self.assertEqual(window["cumulative"], [.25, .55, .20, 0])
        self.assertAlmostEqual(window["weighted_prefix"][2], .25 / 1.05)
        self.assertEqual(window["weighted_prefix"][3], 0)
        self.assertEqual(priority_window([.55, .25])["no_skill"], .2)
        self.assertEqual(priority_window([.1] * 11)["cumulative"][-1], 0)
        spells = [Effect(name, "damage", chance, flat=1, category="spell", replaces_basic=True)
                  for name, chance in zip("ABC", (.5, .5, 1))]
        # Seed zero has .844 then .758, so independent rolls would reach C.
        kwargs = {"enemies": [Actor(1, 0, 100)], "profile": "calibrated", "trace": True, "round_limit": 1}
        hero = Actor(5, 0, 100, effects=spells)
        self.assertEqual(duel(hero, rng=random.Random(0), **kwargs)["events"][0]["action"], "B")
        self.assertEqual(duel(hero, rng=random.Random(0), proc_mode="independent",
                              **kwargs)["events"][0]["action"], "C")
        for extra in (replace(spells[0], group="other"), replace(spells[0], replaces_basic=False),
                      replace(spells[0], category="secret")):
            mixed = replace(hero, effects=[extra, *spells[1:]])
            self.assertEqual(duel(mixed, rng=random.Random(0), **kwargs),
                             duel(mixed, rng=random.Random(0), proc_mode="independent", **kwargs))
        for mode in ("cumulative", "weighted_prefix"):
            effects = [Effect("below threshold", "damage", 1, hp_below_fraction=.5),
                       Effect("limited", "damage", 1, flat=10, max_triggers=1),
                       Effect("tail", "damage", 1, flat=5)]
            result = duel(Actor(5, 0, 100, effects=effects), [Actor(1, 0, 100)],
                          random.Random(0), proc_mode=mode, trace=True, round_limit=2)
            self.assertEqual([e["action"] for e in result["events"] if e["actor"] == "player"],
                             ["limited", "tail"])

    def test_implicit_physical_only_once_and_dodge_controls(self):
        skills = [Effect(s, "damage", 1, flat=30, element=s) for s in ("土", "火")]
        player = Actor(100, 0, 100, effects=skills)
        enemy = Actor(1, 10, 500)
        result = duel(player, [enemy], random.Random(0), profile="candidate", round_limit=1)
        self.assertEqual(result["damage_done"], 150)
        skill = replace(skills[0], max_triggers=1, replaces_basic=True)
        player = replace(player, effects=[skill])
        result = duel(player, [replace(enemy, dodge_rate=1)], random.Random(0), pet=enemy,
                      profile="candidate", pet_after_dodge=False, consume_on_dodge=False,
                      round_limit=2, trace=True)
        self.assertEqual([e["action"] for e in result["events"] if e["actor"] != "enemy"], ["土", "土"])

    def test_wave_entry_hp_and_effects(self):
        player = Actor(1, 0, 10, effects=[Effect("beam", "damage", 1, flat=100,
                                                max_triggers=1, replaces_basic=True)])
        enemies = [Actor(2, 0, 50, speed=1)] * 2
        result = duel(player, enemies, random.Random(0), trace=True, round_limit=2)
        self.assertEqual(result["outcome"], "timeout")
        self.assertEqual(result["wave_log"][1]["entry_hp"], 8)
        reset = duel(player, enemies, random.Random(0), trace=True, round_limit=2, carry_effects=False, carry_hp=False)
        self.assertTrue(reset["win"])
        self.assertEqual(reset["wave_log"][1]["entry_hp"], 10)

    def test_probability_and_threshold_guards(self):
        hero = Actor(20, 10, 100)
        enemy = Actor(10, 10, 100)
        result = evaluate(hero, [enemy], profile="calibrated", trials=30, calibrated=True)
        self.assertIsNone(result["win_probability"])
        self.assertEqual(sum(result["outcome_counts"].values()), 30)
        for kwargs in ({"profile": "calibrated", "physical_jitter": [0, 0]},
                       {"pet": hero, "pet_jitter": [-1, 0]}, {"unbroken_jitter": [3, 3]}):
            with self.assertRaises(ValueError):
                minimum_stat(hero, [enemy], "hp", 100, **kwargs)
        with self.assertRaises(ValueError):
            Actor(float("nan"), 10, 10)

    def test_talisman_hp_speed_and_unknown_stack(self):
        hero = Actor(20, 0, 10)
        enemy = Actor(10, 0, 20, speed=1)
        plans = [{"name": "combination", "attack": 20, "defense": 20, "cost": 1},
                 {"name": "single", "hp": 3, "cost": 5}, {"name": "speed", "speed": 2, "cost": 3}]
        best = compare_plans(hero, [enemy], plans)
        self.assertEqual(best["lowest_cost_scenario_plan"]["talisman"]["name"], "speed")
        self.assertTrue(best["plans"][0]["stacking_unverified"])
        self.assertIsNone(compare_plans(hero, [enemy], plans, pvp=True)["lowest_cost_scenario_plan"])
        with self.assertRaises(ValueError):
            apply_talisman(hero, {"dodge_rating": 100})

    def test_conditional_gap_range_and_preservation(self):
        death = {"outcome": "death", "enemy_remaining_hp": 40, "regular_incoming": 10, "final_hit_loss": 5,
                 "effective_player_per_action": 20, "effective_pet_per_action": 0,
                 "assumed_action_cap": 10, "baseline_action_scenarios": [3],
                 "vary": {"enemy_first": [True, False]}}
        self.assertEqual(project(death, {}, 3)["inferred_stage_hp_under_assumptions"], 25)
        self.assertEqual(project(dict(death, enemy_first=True), {}, 3)["inferred_stage_hp_under_assumptions"], 35)
        s = sensitivity(death, {})
        self.assertEqual(s["defense_above_original_if_feasible"], [4, 4])
        self.assertEqual(s["extra_stage_hp_if_feasible"], [16, 16])
        # Three 20-point hits and 40 HP left imply 100 HP at the start.
        # At 50 per action, two actions suffice: one incoming hit may cost 24.
        switch = project(death, {"defense_delta": -20, "effective_player_gain": 30}, 3)
        self.assertEqual(switch["further_defense_needed_after_plan"], 6)
        with self.assertRaises(ValueError):
            project(dict(death, stage_entry_hp=24), {}, 3)
        small = dict(death, regular_incoming=1, final_hit_loss=1)
        self.assertEqual(project(small, {"defense_delta": 2}, 3)["incoming_after_plan"], 1)
        timeout = dict(death, outcome="timeout", player_remaining_hp=21, incoming_hit_cap=10)
        gain = {"effective_player_gain": 20, "defense_delta": -2}
        self.assertTrue(project(timeout, gain, 3)["conditional_pass"])
        self.assertIsNone(project(dict(timeout, player_remaining_hp=20), gain, 3)["conditional_pass"])
        self.assertEqual(project(timeout, gain, 3)["effective_damage_gain_needed_per_action"], 0)

    def test_map_apples_to_apples(self):
        output = map_sensitivity(Actor(2, 0, 20), None, {"hp": 30}, 20, 5, total_hp=111, trials=2)
        self.assertEqual({row["hypothetical_total_hp"] for row in output}, {111})
        self.assertEqual({row["trials"] for row in output}, {2})
        self.assertEqual({row["profile"] for row in output}, {"baseline", "candidate", "historical", "calibrated"})


if __name__ == "__main__":
    unittest.main()
