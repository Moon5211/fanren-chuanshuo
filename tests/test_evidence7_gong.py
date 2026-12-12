"""Historical guide image evidence. Run independently before or after data export."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3
import unittest


ROOT = Path(__file__).resolve().parents[1]
GUIDE = "664941210875462850"


class GongEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect((ROOT / "凡人传说.sqlite3").as_uri()+"?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.row_factory = sqlite3.Row
        cls.db.execute("PRAGMA query_only=ON")
        cls.data = json.loads((ROOT / "research/evidence7_gong.json").read_text(encoding="utf8"))
        cls.images = {x["ordinal"]: x for x in cls.data}
        cls.records = {i: x["records"] for i, x in cls.images.items()}

    def one(self, sql, *args):
        row, = self.db.execute(sql, args)
        return row

    def test_original_files_and_review_boundaries(self):
        guide = self.one("SELECT * FROM guides WHERE id=?", GUIDE)
        self.assertEqual(len(self.data), 12)
        self.assertEqual(set(self.images), set(range(1, 13)))
        self.assertEqual(sum(map(len, self.records.values())), 341)
        self.assertEqual(len({x["sha256"] for x in self.data}), 12)
        for ordinal, x in self.images.items():
            with self.subTest(image=ordinal):
                r = self.one("""SELECT a.file, a.sha256, a.bytes, g.source_url
                    FROM guide_assets g JOIN assets a ON a.file=g.file
                    WHERE g.guide_id=? AND g.ordinal=?""", GUIDE, ordinal)
                self.assertEqual(x["guide_id"], GUIDE)
                self.assertEqual((x["author"], x["source_post"], x["post_edited_unix"]),
                                 (guide["author"], guide["url"], guide["edited"]))
                self.assertEqual((x["file"], x["sha256"], x["image_url"]),
                                 (r["file"], r["sha256"], r["source_url"]))
                self.assertTrue(x["file"].startswith("assets/"))
                content = (ROOT / r["file"]).read_bytes()
                self.assertEqual(len(content), r["bytes"])
                self.assertEqual(hashlib.sha256(content).hexdigest(), x["sha256"])
                self.assertEqual(x["version"], "2.6.1")
                self.assertIn(x["version"], guide["text"])
                for field in ("title", "units", "scope", "image_review", "confidence", "records"):
                    self.assertTrue(x[field])
                self.assertTrue(all(isinstance(v, dict) and v["name"] for v in x["records"]))
                partial = ordinal not in (4, 5)
                self.assertEqual(x["review"], "部分字段已核对" if partial else "完整结构化")
                self.assertEqual(bool(x["unresolved_regions"]), partial)

    def test_shop_and_learning(self):
        shop, school, learning = (self.records[i] for i in (1, 2, 3))
        self.assertEqual([r["price"] for r in shop], list(range(300, 701, 50)))
        self.assertEqual(sum(r["price"] for r in shop), self.images[1]["one_each"])
        self.assertEqual([r["name"] for r in shop],
                         [r["name"] for r in self.records[4] if r["source"] == "神界奇珍会"])
        groups = {star: list(map(int, ids.strip(";").split(";"))) for star, ids in
                  self.db.execute("SELECT _ID,_Inclued FROM apk_tablegodganginhertstarsea")}
        for star in range(1, 10):
            self.assertEqual(groups[star], [r["apk_id"] for r in self.records[4]
                             if r["purple_star"] == star and "神宗领悟" in r["source"]])
        for r in shop + school + learning:
            self.assertEqual(r["name"], self.one("SELECT _Name FROM apk_tablegongfagod WHERE _ID=?",
                                                  r["apk_id"])[0])
        for r in school:
            self.assertIn(r["apk_id"], groups[r["star"]])
        r, = learning
        self.assertEqual(sum(map(len, groups.values())), r["book_count"])
        self.assertEqual(r["target"], self.one("SELECT _Wu FROM apk_tablegongfagod WHERE _ID=?",
                                              r["apk_id"])[0])
        self.assertEqual(r["target"] - r["progress"], r["remaining"])
        self.assertEqual(r["post_prices"], [0, 500, 1000, r["current_price"]])
        self.assertEqual([sum(r["post_prices"][:i]) for i in range(1, 5)], r["cumulative"])
        for scenario in r["post_scenarios"]:
            p = scenario["points"]
            self.assertEqual((r["remaining"] + p - 1) // p, scenario["actions"])
        truth, books = self.records[12]
        self.assertEqual(truth["price"], truth["limit"] * truth["unit_price"])
        self.assertEqual(books["price"], 4500)

    def test_attributes(self):
        rows = self.records[4]
        self.assertEqual(len(rows), 54)
        self.assertEqual({r["apk_id"] for r in rows}, set(range(1, 55)))
        swapped = []
        for i, r in enumerate(rows):
            book = r["apk_id"]
            self.assertEqual(r["row"], i + 1)
            self.assertEqual(self.one("SELECT _Name FROM apk_tablegongfagod WHERE _ID=?", book)[0],
                             r["name"])
            values = dict(self.db.execute("""SELECT _Type, SUM(_Base*_Max)
                FROM apk_tablegongfagodassist WHERE _Belong=? GROUP BY _Type""", (book,)))
            expected = [values[k] for k in (2, 3, 4, 5, 7, 6, 8, 9, 10, 11, 12, 13, 14)]
            if expected != r["assist"]:
                swapped.append(book)
                expected[4], expected[5] = expected[5], expected[4]
            self.assertEqual(expected, r["assist"])
            kinds = {k for k, in self.db.execute(
                "SELECT _Type FROM apk_tablegongfagodmain WHERE _Belong=?", (book,))}
            columns = (2, 3, 4, 5, 6, 1, 11, -8, 12, -9, 13, -10, -14)
            self.assertEqual(r["main_pct"], [None if abs(k) not in kinds else
                                             (1 if k > 0 else -1) for k in columns])
        self.assertEqual(swapped, [2, 3, 36])
        for key in ("assist", "main_pct"):
            sums = [sum(v or 0 for v in col) for col in zip(*(r[key] for r in rows), strict=True)]
            self.assertEqual(sums, self.images[4][key + "_total"])

    def test_material_costs(self):
        image = self.images[5]
        materials = dict(self.db.execute(
            "SELECT _ID,_Name FROM apk_tableitem WHERE _ID BETWEEN 13146 AND 13151 ORDER BY _ID"))
        self.assertEqual(list(materials.values()), image["materials"])
        apk = Counter()
        for kind in ("assist", "main"):
            for node in self.db.execute("SELECT * FROM apk_tablegongfagod" + kind):
                costs = Counter()
                for lv in range(1, node["_Max"] + 1):
                    for pair in node[f"_Cost{lv}"].strip(";").split(";"):
                        item, amount = map(int, pair.split(","))
                        self.assertIn(item, materials)
                        costs[item] += amount
                apk[node["_Belong"], kind, tuple(costs[k] for k in materials)] += 1
        self.assertEqual(len(image["records"]), 216)
        self.assertEqual(len(apk), 432)
        totals, single, config, config_single = [Counter() for _ in range(4)]
        exceptions = []
        for i, r in enumerate(image["records"]):
            book = self.records[4][i // 4]
            for key in ("name", "apk_id", "purple_star", "source"):
                self.assertEqual(r[key], book[key])
            self.assertEqual(r["row"], i + 1)
            self.assertEqual(r["multiple"], [1, 2, 3, 6][i % 4])
            main = r["per_main"]
            self.assertEqual(main, [image["records"][i - i % 4]["per_main"][0] * r["multiple"]] * 6)
            assist = r["per_assist"]
            self.assertEqual(r["total"], [x*r["assist_count"] + y*r["main_count"]
                             for x, y in zip(assist, main, strict=True)])
            adjusted = assist[:]
            if r["multiple"] == 1 and r["purple_star"] in (7, 9):
                old = {7: 1047, 9: 755}[r["purple_star"]]
                self.assertEqual(assist.count(old), 3)
                adjusted = [x-100 if x == old else x for x in assist]
                exceptions.append(r["apk_id"])
            for kind, amounts in (("main", main), ("assist", adjusted)):
                count = apk.pop((r["apk_id"], kind, tuple(amounts)))
                self.assertEqual(count, r[kind + "_count"])
                for k, amount in enumerate(amounts):
                    config[k] += amount * count
                    if r["multiple"] == 1:
                        config_single[k] += amount * count
            for k, amount in enumerate(r["total"]):
                totals[k] += amount
                if r["multiple"] == 1:
                    single[k] += amount
        self.assertFalse(apk)
        self.assertEqual(len(exceptions), 12)
        self.assertEqual(list(totals.values()), image["material_total"])
        self.assertEqual((sum(totals.values()), sum(single.values())), (image["all"], image["one_x"]))
        result = image["apk_comparison"]
        self.assertEqual(list(config.values()), [result["per_material"]] * 6)
        self.assertEqual(sum(config.values()), result["all"])
        self.assertEqual(sum(config_single.values()), result["one_x"])
        for field in ("all", "one_x"):
            self.assertEqual(image[field] - result[field], result["difference"])

    def test_illustrated_routes(self):
        prices = {k: int(c.split(";")[0].split(",")[1]) for k, c in self.db.execute(
            "SELECT _PlaceID,_Cost1 FROM apk_tablegongfagodmain WHERE _Belong=1")}
        self.assertEqual({self.images[i]["apk_candidate_place"] for i in range(6, 12)}, set(prices))
        for i in range(6, 12):
            image = self.images[i]
            nodes = {r["node"]: r for r in image["records"]}
            target = nodes[image["target_node"]]
            self.assertEqual(prices[image["apk_candidate_place"]], min(prices.values()) * target["multiple"])
            width, height = self.one("SELECT width,height FROM assets WHERE file=?", image["file"])
            edges = set()
            for n, r in nodes.items():
                self.assertTrue(0 <= r["x"] < width and 0 <= r["y"] < height)
                self.assertTrue(0 <= r["level"] <= r["cap"])
                for nxt in r["next"]:
                    self.assertIn(nxt, nodes)
                    edges.add((n, nxt))
            self.assertEqual(len(edges), len(nodes) - 1)
            seen = {image["target_node"]}
            for _ in nodes:
                for first, second in edges:
                    if first in seen or second in seen:
                        seen.update((first, second))
            self.assertEqual(seen, set(nodes))


if __name__ == "__main__":
    unittest.main()
