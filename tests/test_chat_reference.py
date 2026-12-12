"""Read the chat excerpt as a standalone table, without its grouping implementation."""
import re
from pathlib import Path
import unittest

from tools.chat_reference import ingredients, render
from tools.planner import Catalog


class ChatReference(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog()
        cls.doc = render(cls.cat)

    def rows(self, title):
        block = self.doc.split("## "+title,1)[1].split("\n## ",1)[0]
        return [s[2:-2].split(" | ") for s in block.splitlines() if s.startswith("| ")][1:]

    def test_standalone(self):
        self.assertLess(len(self.doc.encode()),60000)
        self.assertNotRegex(self.doc, r"(?i)file:|[a-z]:\\|/account/|github_pat_|ghp_|attachments|\.private/")
        urls = re.findall(r"\]\(([^)]+)\)",self.doc)
        self.assertGreater(len(urls), 10)
        for url in urls:
            self.assertRegex(url, r"^https://(?:www\.taptap\.cn|img2-tc\.tapimg\.com)/moment/")
        self.assertRegex(self.doc, r"SHA-256  [0-9a-f]{64}\n$")
        self.assertIn("250–500", self.doc)
        self.assertIn("不能用中点", self.doc)
        self.assertIn("292与作者汇总192冲突", self.doc)
        self.assertEqual(len(self.rows("妖宠资质浮动")),9)
        self.assertEqual(len(self.rows("妖宠潜力")),9)
        self.assertEqual(len(self.rows("境界修为与渡劫丹")),14)
        self.assertEqual(len(self.rows("属性丹")),42)
        samples = self.rows("出窍原始批次")
        self.assertEqual(len(samples),9)
        taian, = [r for r in samples if r[0].startswith("[太安天]")]
        self.assertEqual(taian[2:], ["300", "500", "灵石×265158、洞府灵草×6037、玄铁×6071、灵识碎片×32908"])
        self.assertIn(["五品符","23000","50"],self.rows("属性符"))
        self.assertEqual(len(self.rows("功德任务")),10)
        self.assertEqual(len(self.rows("一至三星初始界主")),22)
        self.assertIn(["赤明天","1","225671","225605","6240000","500"],self.rows("一至三星初始界主"))
        self.assertEqual(len(self.rows("器纹实物与精炼预览")),7)

    def test_shared_file_matches_public_shards(self):
        path = Path(__file__).resolve().parents[1] / "金仙前速查.md"
        self.assertEqual(path.read_text(encoding="utf-8"), self.doc)

    def test_inner_and_trials(self):
        rows=self.rows("内修")
        self.assertEqual(len(rows),63)
        self.assertEqual(sum(len(r[-1].split(",")) for r in rows),621)
        line, = [r for r in rows if r[1]=="真元"]
        self.assertEqual(line[:3],["洞真3阶","真元","修炼速度提高649点"])
        self.assertEqual(sum(map(int,line[3].split(",")[:5])),912232950)
        self.assertIn(["元天炉","61","通关梵度天北域","合体6阶","25","未列"],self.rows("玄天秘藏"))

    def test_all_gear_prices_round_trip(self):
        actual={}
        for names,grades,materials,fire in self.rows("战斗法宝普通重铸基价"):
            for name in names.split("、"):
                for grade in grades.split("、"):
                    item=f"{name}【{grade}】"
                    self.assertNotIn(item,actual)
                    actual[item]=(materials,int(fire))
        for names,materials,fire in self.rows("穿戴装备普通重铸基价"):
            for name in names.split("、"):
                self.assertNotIn(name,actual)
                actual[name]=(materials,int(fire))
        expected = {r["name"]:(ingredients(r["reforge"]["cost1"]),r["reforge"]["cost2"]["火髓"])
                    for key in ("gear_refinement","gear_equipment") for r in self.cat.get(key)
                    if r["level_id"]<=140}
        self.assertEqual(len(actual),1535)
        self.assertEqual(actual,expected)
        self.assertEqual(actual["太玄天罡剑【仙一】"],("墨烛铁×500、不周石×500、星蓝石×500",50))
        self.assertEqual(len(re.findall("预览区间不能确定", self.doc)),1)
