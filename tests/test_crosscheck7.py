"""Inter-guide comparisons: reprints are not independent samples."""
import unittest
import json
import hashlib
import struct
from pathlib import Path

from tools.discovery import lookup
from tools.planner import Catalog

ROOT=Path(__file__).resolve().parents[1]


class CrossChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat=Catalog()
        cls.originals={r["source_image"]:r for r in cls.cat.get("image_tables")}
        cls.refs={(r["guide_id"],r["ordinal"]):r for r in cls.cat.get("image_cross_checks")}

    def test_sky_figure_matches_across_all_targets(self):
        guide=self.refs["406784100133766389",1]
        rows=self.originals[5]["records"]
        self.assertEqual(guide["header_note"]["reference_attack"],rows[0]["player_attack_reference"])
        self.assertEqual(len(rows),130)
        aliases={"荣华7功德":"荣华天7功德","无尽荒域守门（未削弱）":"无尽荒域守门"}
        for primary, reread in zip(rows[1:],guide["records"],strict=True):
            name=primary["target"]
            self.assertEqual(aliases.get(name,name).lower(),reread["target"].lower())
            for field in ("attack","hp","spell_damage"):
                self.assertEqual(primary.get(field),reread.get(field),name)
        self.assertEqual(self.originals[17]["floor_material_cycle"][7]["material"],"墨蚀铁")

    def test_transcription_is_an_excerpt(self):
        sample=self.refs["696782784374506749",7]
        for row,primary in zip(sample["records"],self.originals[25]["records"][:9],strict=True):
            for a,b in [("name","name"),("realm","realm"),("speed_per_contribution","speed_per_contribution"),
                        ("item_id","item_id"),("base","base_speed"),("cost","contribution")]:
                self.assertEqual(row[a],primary[b])
        self.assertEqual(self.originals[25]["image_assumptions"]["root_bonus_percent"],435)

    def test_coordinate_disagreements_survive_query(self):
        variants=self.cat.get("spirit_field_variants")
        self.assertEqual(len(variants),5)
        locations={r["name"]:r["original_location"] for r in variants if r["location"]!=r["original_location"]}
        self.assertEqual(locations,{"玄明天北域己子域":"玄明天北域癸未域",
                         **{"太明天东域"+s+"域":"太明天南域"+s+"域" for s in ("丁巳","丁午","戊戌")}})
        q=lookup(ROOT,"四品金灵地",5)
        row,=[v for v in q["matches"] if "异版图" in v["kind"]]
        self.assertEqual({e["value"]["location"] for e in row["rows"]},{"太明天东域丁午域","太明天东域戊戌域"})

    def test_cost_is_next_rank_not_current(self):
        rows=self.cat.get("inner_ranks")
        self.assertEqual([(r["name"],r["rank"],r["displayed_total"]) for r in rows if "gain_evidence" in r],
                         [("炼虚",1,528),("灵虚",1,419),("冲虚",1,852),("阴虚",1,198)])
        self.assertEqual([r["cost"] for r in rows if "cost_evidence" in r],
                         [22883130,45766260,68649390,91532520,57207825])
        for r in rows:
            if "gain_evidence" in r:
                self.assertEqual(r["gain_check"],"同重累计吻合")

    def test_420_percent_not_a_general_rounding_rule(self):
        # A single screen differentiates the two formulas, not the client implementation.
        rows=next(r for r in self.cat.get("additional_images")
                  if r["guide_id"]=="693485218966798504" and r["ordinal"]==4)["records"]
        def single(x):
            return struct.unpack("f",struct.pack("f",x))[0]
        self.assertEqual(len(rows),16)
        self.assertEqual({r["root_bonus_pct"] for r in rows},{420})
        misses=[]
        for r in rows:
            base=r["defence"]-r["bonus"]
            self.assertEqual(int(single(single(4.2)*base)),r["bonus"])
            if base*420//100!=r["bonus"]:
                misses.append(r["name"])
        self.assertEqual(set(misses),{"青霞心法","天心心法","茅山心法","斗狂心法"})

    def test_source_counts_and_unique_observations(self):
        data=ROOT/"data"
        for r in self.refs.values():
            self.assertEqual(hashlib.sha256((ROOT/r["file"]).read_bytes()).hexdigest(),r["sha256"])
        checked={r["file"] for r in self.cat.get("additional_images")}
        dup={r["file"] for r in self.cat.get("verified_duplicates")}
        self.assertFalse(dup & checked)
        self.assertTrue({r["file"] for r in self.refs.values()} <= dup)
        summary=json.loads((data/"data_quality.json").read_text("utf8"))
        self.assertEqual(summary["images_fully_structured"],52+sum(
            row["review"]=="完整结构化" for row in self.cat.get("additional_images")))
        self.assertEqual(len(checked),len(self.cat.get("additional_images")))
