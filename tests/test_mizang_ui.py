"""核对旧版客户端秘藏面板证据。只读公开数据，不依赖游戏或本地分析缓存。"""
import json
import operator
from pathlib import Path
import sqlite3
import unittest


ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / "research" / name).read_text(encoding="utf-8"))


class MizangUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.ui = read("mizang_ui.json")
        cls.domains = {r["id"]: r for r in cls.ui["domains"]}
        cls.paths = {r["token"]: r for r in cls.ui["paths"]}

    def test_source_and_il_locations(self):
        audit = read("client_table_checks.json")
        self.assertEqual(self.ui["apk_sha256"], audit["apk_sha256"])
        self.assertEqual(self.ui["sha256"], audit["managed_game_sha256"])
        self.assertIn("Android APK 1.1.6", self.ui["source"])
        self.assertEqual(len(self.paths), len(self.ui["paths"]))
        for token, path in self.paths.items():
            self.assertRegex(token, r"^0x06[0-9A-F]{6}$")
            self.assertTrue(path["method"] and path["finding"])
            for span in path["il"].split(","):
                self.assertRegex(span, r"^[0-9A-F]{4}(?:–[0-9A-F]{4})?$")
                self.assertLessEqual(int(span[:4], 16), int(span[-4:], 16))

    def test_method_specs_and_single_column_tables(self):
        # 以 get_treasureId 关联，页面顺序与编号不同。GetAll 的实参可区分内容相同的两表。
        expected = {
            1: ("ZiJingPing", "_Level", 16, "52", "53", "54"),
            2: ("JingXinLianTai", "_Level", 18, "6D", "6E", "6F"),
            3: ("WuZiTianShu", "_ID", 50, "64", "65", "66"),
            4: ("DaoXuanFu", "_ID", 18, "5B", "5C", "5D"),
            5: ("JingHunYu", "_Level", 18, "76", "77", "78"),
        }
        audit = {r["name"]: r for r in read("client_table_checks.json")["tables"]}
        self.assertEqual(set(self.domains), set(expected))
        self.assertEqual(len(self.ui["domains"]), 5)
        for key, (suffix, column, count, cap, level, ident) in expected.items():
            r = self.domains[key]
            with self.subTest(name=r["name"]):
                name, = self.db.execute("SELECT _Name FROM apk_tablexuantiantreasure WHERE _ID=?", (key,)).fetchone()
                self.assertEqual(r["name"], name)
                self.assertEqual(r["method"], "XuanTianMiZang" + suffix + ".get_isMax")
                self.assertEqual([r[k] for k in ("token", "level_token", "id_token")],
                                 ["0x06002D" + s for s in (cap, level, ident)])
                self.assertEqual(r["get_all_il"], "IL_000C" if key == 1 else "IL_0011")
                self.assertEqual(r["generic_type"], "TableMiZang" + suffix)
                table = ("TableMiZang" + suffix).lower()
                self.assertEqual((r["table"], r["column"], r["threshold"]), (table, column, count))
                self.assertEqual(audit[table]["columns"], [column])
                self.assertEqual(audit[table]["rows"], count)
                cur = self.db.execute(f"SELECT * FROM apk_{table} ORDER BY 1")
                self.assertEqual([c[0] for c in cur.description], [column])
                self.assertEqual([v for v, in cur], list(range(1, count + 1)))

    def test_progress_is_not_the_display_level(self):
        self.assertEqual(self.ui["display"]["preview_ids"], [1, 2, 5])
        for key, r in self.domains.items():
            with self.subTest(name=r["name"]):
                display = key in (1, 2, 5)
                self.assertIs(r["compared_to_display_level"], display)
                self.assertEqual(r["display_level_cap"], r["threshold"] if display else None)
                self.assertEqual(r["condition"], ("level" if display else "progress") + " >= row_count")
                self.assertEqual(r["upgrade_gate"], "alchemy" if key == 4 else "realm")
                self.assertTrue(self.paths[r["gate_token"]]["method"].endswith(".OnClickButtons"))
        self.assertEqual(self.domains[4]["gate_token"], "0x06004D19")
        self.assertEqual(self.domains[3]["gate_token"], "0x06004D23")
        # 初始 9 星不能据此定为已领悟 9 本功法或 9 张丹方。
        self.assertEqual(self.db.execute(
            "SELECT _ID,_Level,_Get FROM apk_tablexuantiantreasure WHERE _ID IN (3,4) ORDER BY _ID"
        ).fetchall(), [(3, 9, 10), (4, 9, 15)])

    def test_purchase_thresholds_and_bag(self):
        rule = self.ui["exchange"]
        self.assertEqual(self.paths["0x06002CE3"]["method"], "XuanTianData.IsFloorPassed")
        self.assertEqual(self.paths["0x06004E4E"]["method"], "UIXuanTianExchange.OnClickButtons")
        self.assertEqual((rule["table"], rule["trial_column"], rule["cost_column"],
                          rule["currency"], rule["initial_star_column"]),
                         ("tablexuantiantreasure", "_Need", "_Get", "玄天灵液", "_Level"))
        compare = {">": operator.gt, ">=": operator.ge}
        floor = compare[rule["current_floor_operator"]]
        cleared = compare[rule["cleared_floor_operator"]]
        balance = compare[rule["balance_operator"]]
        for trial, price in self.db.execute("SELECT _Need,_Get FROM apk_tablexuantiantreasure"):
            self.assertFalse(floor(trial, trial))
            self.assertTrue(floor(trial + 1, trial))
            self.assertFalse(cleared(trial - 1, trial))
            self.assertTrue(cleared(trial, trial))
            self.assertFalse(balance(price - 1, price))
            self.assertTrue(balance(price, price))
        self.assertEqual(rule["bag_slots"], 1)
        self.assertEqual(self.db.execute(
            "SELECT _Need,_Get,_Level FROM apk_tablexuantiantreasure WHERE _Name='天引罗盘'"
        ).fetchone(), (91, 40, 18))
        self.assertNotIn(9, self.ui["display"]["preview_ids"])

    def test_display_rounding_and_guide_boundaries(self):
        d = self.ui["display"]
        self.assertEqual((d["stars_per_group"], d["preview_step"]), (9, 1))
        self.assertEqual((d["lotus_game_year_minutes_initial"], d["lotus_rounding"]), (15, "ceil"))
        pages = {p["ordinal"]: p["records"] for p in read("round5_extra_maps.json")
                 if p["guide_id"] == "676554870316076230"}
        for key, ordinal in ((1, 4), (2, 6), (5, 13)):
            self.assertEqual([r["stage"] for r in pages[ordinal]],
                             list(range(1, self.domains[key]["display_level_cap"] + 1)))
        self.assertEqual((pages[7][0]["cost"], pages[8][0]["cost"]), (10, 20))
        for ordinal, field, visible in ((8, "skill", 49), (10, "recipe", 17)):
            self.assertEqual(pages[ordinal][0]["action"], "兑换")
            self.assertEqual(sum(field in r for r in pages[ordinal]), visible)
