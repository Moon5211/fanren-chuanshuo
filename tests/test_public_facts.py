"""Guard the public-source ledger, its generated readers and map-specific lookups."""

import copy
import json
import sqlite3
import unittest

from tools import public_facts as facts
from tools.discovery import lookup
from tools.planner import Catalog


def fixture():
    return {
        "game": "凡人传说", "app": 308659, "fields": list(facts.COLUMNS[:8]),
        "sources": [{
            "url": "https://www.taptap.cn/moment/123456789", "title": "测试公告",
            "author": None, "version": "1.0", "published": "2023-05-01", "checked": "2023-05-02",
            "facts": [
                ["aa", "示例", "甲", "价格", 0, "滴", "免费", "版本公告"],
                ["bb", "示例", "乙", "价格", 10, "滴", "首次", "版本公告"],
                ["cc", "示例", "乙", "价格", 12.5, "滴", "组合", "条件推算"],
            ],
        }],
    }


class FactRules(unittest.TestCase):
    def reject(self, doc):
        with self.assertRaises(ValueError):
            facts.verified_rows(doc)

    def test_game_column_order_and_row_length(self):
        for key, bad in (("game", "其他游戏"), ("app", 0), ("sources", []),
                         ("fields", list(reversed(facts.COLUMNS[:8])))):
            with self.subTest(key=key):
                self.reject(dict(fixture(), **{key: bad}))
        for size in ("missing", "extra"):
            doc = fixture()
            row = doc["sources"][0]["facts"][0]
            if size == "missing":
                row.pop()
            else:
                row.append("extra")
            with self.subTest(size=size):
                self.reject(doc)

    def test_duplicate_url_across_hosts_and_tracking_links(self):
        for url in ("https://www.taptap.cn/moment/123456789",
                    "https://m.taptap.cn/moment/123456789/",
                    "https://taptap.cn/moment/123456789/"):
            doc = fixture()
            second = copy.deepcopy(doc["sources"][0])
            second.update(url=url, facts=[["dd", "示例", "丙", "价格", 7, "滴", "首次", "版本公告"]])
            doc["sources"].append(second)
            with self.subTest(url=url):
                self.reject(doc)
        for bad in ("http://example.org/view", "https://example.org/view?q=1",
                    "https://example.org/view#id", "https://user@example.org/view"):
            doc = fixture()
            doc["sources"][0]["url"] = bad
            with self.subTest(url=bad):
                self.reject(doc)

    def test_duplicate_fact_collision_independent_of_id(self):
        # Same source and metric under genuinely different conditions is valid.
        self.assertEqual([r["id"] for r in facts.verified_rows(fixture())], ["aa", "bb", "cc"])
        for key, value in (("id", "aa"), ("condition", "首次")):
            doc = fixture()
            doc["sources"][0]["facts"][2][facts.COLUMNS.index(key)] = value
            with self.subTest(key=key):
                self.reject(doc)

    def test_numeric_unit_basis_version_and_dates(self):
        for key, value in (("unit", None), ("unit", " "), ("value", True),
                           ("value", None), ("value", float("nan")), ("value", float("inf")),
                           ("basis", "官方实测"), ("version", None), ("published", "2023-05-03"),
                           ("published", "02/30"), ("checked", "2023-02-29")):
            doc = fixture()
            source = doc["sources"][0]
            if key in doc["fields"]:
                source["facts"][0][doc["fields"].index(key)] = value
            else:
                source[key] = value
            with self.subTest(key=key, value=value):
                self.reject(doc)
        doc = fixture()
        doc["sources"][0].update(version=None, published="03/13",
                                  facts=[["xx", "示例", "乙", "状态", "已开放", None, "样本", "玩家记录"]])
        row, = facts.verified_rows(doc)
        self.assertEqual((row["published"], row["version"], row["unit"]), ("03/13", None, None))


class FactAppend(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.rows = facts.verified_rows(fixture())
        self.assertEqual(facts.append_facts(self.db, self.rows[:1]), 1)

    def test_append_only_idempotent_and_typed(self):
        self.assertEqual(facts.append_facts(self.db, self.rows), 2)
        previous = self.db.total_changes
        self.assertEqual(facts.append_facts(self.db, self.rows), 0)
        self.assertEqual(self.db.total_changes, previous)
        self.assertEqual(facts.checked_facts(self.db, self.rows), self.rows)
        self.assertEqual([t[0] for t in self.db.execute(
            "SELECT typeof(value) FROM public_guide_facts ORDER BY id")], ["integer", "integer", "real"])

    def test_cannot_replace_or_drop_old_facts(self):
        for bad in ([], self.rows[1:], self.rows + self.rows[:1],
                    [dict(self.rows[0], unit="点"), *self.rows[1:]],
                    [dict(self.rows[0], version="2.0"), *self.rows[1:]]):
            with self.assertRaises(ValueError):
                facts.append_facts(self.db, bad)
            self.assertFalse(self.db.in_transaction)
            self.assertEqual(facts.from_db(self.db), self.rows[:1])
        self.db.execute("UPDATE public_guide_facts SET value=100")
        self.db.commit()
        with self.assertRaises(ValueError):
            facts.checked_facts(self.db, self.rows[:1])
        with self.assertRaises(ValueError):
            facts.append_facts(self.db, self.rows)
        self.assertEqual(facts.from_db(self.db), [dict(self.rows[0], value=100)])

    def test_rollback_on_silent_change_during_insert(self):
        # A trigger alters a new row after the earlier insert succeeded.
        self.db.execute("""CREATE TRIGGER change_cc AFTER INSERT ON public_guide_facts
                           WHEN NEW.id = 'cc' BEGIN
                               UPDATE public_guide_facts SET value=99 WHERE id='cc';
                           END""")
        with self.assertRaises(ValueError):
            facts.append_facts(self.db, self.rows)
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(facts.from_db(self.db), self.rows[:1])
        self.db.execute("DROP TRIGGER change_cc")
        self.assertEqual(facts.append_facts(self.db, self.rows), 2)


class PublicFactReaders(unittest.TestCase):
    def test_reviewed_source_sqlite_shards_and_markdown_match(self):
        rows = facts.requested()
        database = (facts.ROOT / "凡人传说.sqlite3").as_uri() + "?mode=ro"
        db = sqlite3.connect(database, uri=True)
        self.addCleanup(db.close)
        self.assertEqual([r[1] for r in db.execute("PRAGMA table_info(public_guide_facts)")],
                         list(facts.COLUMNS))
        self.assertEqual(facts.checked_facts(db), rows)
        domain = lookup(facts.ROOT, "攻略补充")["domain"]
        self.assertEqual(Catalog().get("public_guide_facts"), rows)
        exported = []
        for part in domain["public_guide_facts"]:
            file = facts.ROOT / "data" / part
            self.assertLessEqual(file.stat().st_size, 60000)
            exported.extend(json.loads(file.read_text(encoding="utf-8")))
        self.assertEqual(exported, rows)
        self.assertEqual((facts.ROOT / "公开攻略补充.md").read_text(encoding="utf-8"), facts.render(rows))

    def test_named_material_does_not_fall_back_to_cross_star_estimates(self):
        summaries = {r["map"]: r["materials"] for r in Catalog().get("exploration_summary")}
        for alias, area in (("天一", "梵度天"), ("天1", "梵度天"), ("极风天", "极风天"),
                            ("白骨地狱", "白骨地狱"), ("天16", "极风天"), ("冥3", "白骨地狱")):
            with self.subTest(alias=alias):
                result = lookup(facts.ROOT, alias + "龙鳞果", 50)
                self.assertFalse({"yield_high", "yield_low"} & {r["id"] for r in result["guide_facts"]})
                self.assertEqual(result["non_planning_estimates"], [])
                obs, = result["exploration"]
                self.assertEqual(obs["map"], area)
                expected = summaries.get(area, {}).get("龙鳞果")
                if expected is None:
                    self.assertEqual(obs["observed"], {})
                    self.assertEqual(obs["missing_materials"], ["龙鳞果"])
                else:
                    self.assertEqual(obs["observed"], {"龙鳞果": expected})
                    self.assertEqual(obs["missing_materials"], [])

    def test_short_numbers_are_not_prefixes_of_longer_world_ids(self):
        for query, target in (("天1折价", "梵度天"), ("天16折价", "极风天"),
                              ("极风天一轮折价", "极风天")):
            with self.subTest(query=query):
                item, = lookup(facts.ROOT, query)["non_planning_estimates"]
                self.assertEqual(item["map"], target)
                self.assertFalse(item["eligible_for_planning"])

    def test_treasure_price_precedes_combo_and_topic_does_not_leak(self):
        first, = lookup(facts.ROOT, "造化玉碟", 1)["guide_facts"]
        self.assertEqual((first["id"], first["value"], first["unit"], first["version"]),
                         ("xt_tablet", 45, "滴玄天灵液", "2.3"))
        items = lookup(facts.ROOT, "玄天秘藏造化玉碟", 50)["guide_facts"]
        ids = [r["id"] for r in items]
        self.assertLess(ids.index("xt_tablet"), ids.index("xt_combo"))
        combo = items[ids.index("xt_combo")]
        self.assertEqual((combo["basis"], combo["value"]), ("条件推算", 85))
        unrelated = lookup(facts.ROOT, "玄天秘藏无字天书", 50)["guide_facts"]
        self.assertTrue(all("无字天书" in r["subject"] or "无字天书" in r["metric"]
                            for r in unrelated), unrelated)
