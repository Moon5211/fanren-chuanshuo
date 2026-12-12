"""按原图、历史图证据与 Android 1.1.6 交叉核对器纹面板。"""
import hashlib
import json
from pathlib import Path
import sqlite3
import unittest


ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class QiwenPanels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.db.row_factory = sqlite3.Row
        cls.addClassCleanup(cls.db.close)
        cls.pages = read("research/qiwen_panels.json")
        cls.records = {r["item_id"]: r for page in cls.pages for r in page["records"]}

    def one(self, sql, *args):
        row, = self.db.execute(sql, args)
        return row

    def test_sources_and_locations(self):
        self.assertEqual(len(self.pages), 6)
        self.assertEqual(len({p["sha256"] for p in self.pages}), 6)
        self.assertEqual(set(self.records), {1052, 1062, 4199, 4200, 6150, 7157, 7516})
        for p in self.pages:
            with self.subTest(file=p["file"]):
                src = self.one(
                    "SELECT a.file,a.sha256,a.width,a.height,ga.source_url,g.url,g.author,g.edited,g.text "
                    "FROM guide_assets ga JOIN guides g ON g.id=ga.guide_id JOIN assets a ON a.file=ga.file "
                    "WHERE ga.guide_id=? AND ga.ordinal=?", p["guide_id"], p["ordinal"])
                self.assertEqual(tuple(src)[:8], (p["file"], p["sha256"], *p["image_size_px"],
                                 p["image_url"], p["source_post"], p["author"], p["post_edited_unix"]))
                self.assertEqual(hashlib.sha256((ROOT / p["file"]).read_bytes()).hexdigest(), p["sha256"])
                self.assertIsNone(p["version"])
                for ref in p["post_locations"]:
                    text, = self.one("SELECT text FROM paragraphs WHERE guide_id=? AND paragraph_index=?",
                                     p["guide_id"], ref["paragraphs_index"])
                    self.assertEqual(src["text"].splitlines()[ref["guides_text_line_1based"]-1].strip(), text.strip())
                for r in p["records"]:
                    name, = self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", r["item_id"])
                    self.assertEqual(r["name"], name)
                    for rune in r["runes"]:
                        x1, y1, x2, y2 = rune["image_box"]
                        self.assertTrue(0 <= x1 < x2 <= src["width"] and 0 <= y1 < y2 <= src["height"])
                        # 既有 OCR 只核定位，类型、数值与颜色按目视样本断言。
                        label, = self.one(
                            "SELECT text FROM asset_tokens WHERE file=? AND x BETWEEN ? AND ? "
                            "AND y BETWEEN ? AND ? AND instr(text,?)>0",
                            p["file"], x1, x2, y1, y2, rune["name"])
                        self.assertIn(rune.get("raw_text", rune["name"]), label)

    def test_refinement_range_is_not_a_roll(self):
        page, = [p for p in self.pages if "evidence_ref" not in p]
        before, preview = page["records"]
        self.assertEqual((before["item_id"], preview["item_id"]), (4199, 4200))
        step = self.one("SELECT * FROM apk_tablejinglian WHERE _ID1=4199 AND _ID2=4200")
        for key, value in page["apk_check"].items():
            if key.startswith("_"):
                self.assertEqual(step[key], value)
        for r in (before, preview):
            item = self.one("SELECT i._Level,l._name,w._Wuxing,w._Damage,w._Start1,w._Time,w._Effect1 "
                            "FROM apk_tableitem i JOIN apk_tablelevel l ON l._level=i._Level "
                            "JOIN apk_tableweapon w ON w._ItemID=i._ID WHERE i._ID=?", r["item_id"])
            self.assertEqual(tuple(item), (r["wear_level_id"], r["requires"], 5, r["flat"], str(r["chance_pct"]),
                                           r["base_activations_per_battle"], f"29,{r['attack_pct']},1"))
            self.assertEqual(r["element"], "土")
            self.assertEqual([v["type_id"] for v in r["runes"]], [26, 17])
        self.assertEqual([v["value"] for v in before["runes"]], [147, 183])
        delta = page["preview_delta"]
        self.assertEqual(delta["flat"], preview["flat"] - before["flat"])
        self.assertEqual(len(delta["runes"]), 2)
        for a, b, change in zip(before["runes"], preview["runes"], delta["runes"]):
            self.assertIsNone(b["value"])
            self.assertEqual(b["value_range"], [170, 226])
            self.assertEqual(change, {"type_id": a["type_id"], "range": [n-a["value"] for n in b["value_range"]]})
        self.assertEqual(delta["runes"][1]["range"], [-13, 43])
        cond = page["conditions"]
        self.assertEqual(cond["mixer_name"], self.one("SELECT _name FROM apk_tablemixer WHERE _quality=?", step["_Qi"])[0])
        self.assertEqual(cond["furnace_name"], self.one("SELECT _Name FROM apk_tableqifurnace WHERE _ID=?", step["_Lu2"])[0])
        mats = cond["materials"]
        self.assertEqual("".join(f"{m['item_id']},{m['needed']};" for m in mats), step["_cost"])
        self.assertEqual([m["deficit"] for m in mats], [0, 73, 96])
        for m in mats:
            self.assertEqual(m["deficit"], max(0, m["needed"]-m["observed"]))
            self.assertEqual(m["name"], self.one("SELECT _Name FROM apk_tableitem WHERE _ID=?", m["item_id"])[0])

    def test_old_panels_and_distinct_units(self):
        observed = {}
        for p in self.pages:
            if "evidence_ref" not in p:
                continue
            source, = [s for s in read(p["evidence_ref"]) if s["file"] == p["file"]]
            self.assertEqual(source["sha256"], p["sha256"])
            ref = source["records"][p["record_index"]]
            r, = p["records"]
            item = r["item_id"]
            self.assertEqual(r["name"], ref["name"])
            if item == 1052:
                self.assertEqual(r["base"]["防御"], ref["base"]["defence"])
                self.assertEqual(r["base"]["防御"] + r["runes"][0]["value"], 2565)
                self.assertEqual([v["value"] for v in r["runes"]],
                                 [ref["inscription"]["gold_defence"], ref["inscription"]["attack"]])
            if item == 1062:
                self.assertNotIn("防御", ref["base"])
                self.assertEqual(r["runes"][0]["value"], ref["runes"][0]["value"])
            if item == 7516:
                self.assertEqual([v["value"] for v in r["runes"]], [ref["runes"][k] for k in
                                 ("element_bonus_pct", "element_bonus_flat", "ignore_metal_resistance")])
            observed[item] = []
            for v in r["runes"]:
                if item in (6150, 7157):
                    self.assertNotIn("value", v)
                    value = ref["runes"][v["value_ref"]]
                else:
                    value = v["value"]
                observed[item].append((v["type_id"], value, v["unit"], v["color"]))
        self.assertEqual(observed, {
            1052: [(None, 1024, "点", "金"), (None, 344, "点", "黑")],
            1062: [(None, 1376, "点", "金")],
            7516: [(27, 29, "%", "金"), (13, 4099, "点", "绿"), (21, 5955, "点", "蓝")],
            6150: [(20, 3, "次", "金"), (30, 28, "%", "金")],
            7157: [(29, 23, "%", "紫"), (20, 1, "次", "绿"), (15, 10244, "点", "金")],
        })

    def test_type_labels(self):
        for r in self.records.values():
            for v in r["runes"]:
                if v["type_id"] is None:
                    self.assertIn(r["item_id"], (1052, 1062))
                    continue
                label = v["name"].replace("属性", "")
                if label.endswith("伤害提高"):
                    label += "百分比" if v["unit"] == "%" else "固定"
                elif label == "发动次数":
                    label += "提高"
                self.assertEqual(self.one("SELECT DISTINCT _Word FROM apk_tableqiwen WHERE _Type=?",
                                          v["type_id"])[0], label)
