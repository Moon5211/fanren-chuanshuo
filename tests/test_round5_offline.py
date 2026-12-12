"""Exercise the actual offline calculations in Node. No browser or network required."""
import json
import re
import shutil
import subprocess
import unittest

from tools.offline import ROOT, Catalog, snapshot, page
from tools.discovery import lookup
from tools.encounter_budget import encounter_budget


class OfflineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog()
        cls.html = (ROOT / '发育助手.html').read_text(encoding='utf-8')

    def test_snapshot_is_current(self):
        self.assertEqual(self.html, page(self.catalog))
        ids = re.findall(r'\sid="([^"]+)"', self.html.split('<script>')[0])
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(re.findall(r'\$\("(\w+)"\)', self.html))-set(ids))
        self.assertNotRegex(self.html, r'(?i)<script[^>]*\bsrc=|\bfetch\(|localStorage\.|XMLHttpRequest')
        s = snapshot(self.catalog)
        for name, world in s['worlds'].items():
            self.assertEqual(len(world['guard']), 4, name)
            self.assertTrue(all(row[2] is None for row in world['guard']))
            self.assertEqual(len(world['office']), 14)
        for key in ('5', '15', '16', '28'):
            self.assertTrue((ROOT / s['source'][key]).is_file())
            self.assertTrue(s['links'][key].startswith("https://"))

    def test_references_and_sources(self):
        index = json.loads((ROOT/'data/latest.json').read_text(encoding='utf8'))['indexes']
        read = lambda path: json.loads((ROOT/'data'/path).read_text(encoding='utf8'))
        refs = read(index['verified_duplicates'])
        rows = [r for p in index['additional_images'] for r in read(p)]
        self.assertFalse({r['file'] for r in refs} & {r['file'] for r in rows})
        self.assertEqual(len({r['file'] for r in rows}),len(rows))
        for r in rows:
            self.assertIn(str(r['guide_id']),r['source_post'])
            self.assertTrue(r['image_url'].startswith('https://'))
            self.assertEqual(r['review']=='完整结构化',not r['unresolved_regions'])
        for title in ['氪金档位表','天命坛评分','道童属性节点','金阳心法']:
            got = lookup(ROOT,title,1)
            hits = [r for r in got['matches'] if r['kind']=='攻略附图']
            self.assertEqual(len(hits),1,title)
            self.assertIn(title,hits[0]['name'])
            self.assertEqual(len(hits[0]['rows']),1)

    def test_guard_pairs_match_budget_sources_only(self):
        pairs = snapshot(self.catalog)["guardPairs"]
        self.assertNotIn("血莲地狱东域", pairs)
        self.assertEqual(pairs["血池地狱东域"]["attacks"], {"15":405978, "5":371000})
        self.assertEqual(pairs["血池地狱东域"]["difference"], -34978)
        self.assertEqual(pairs["枉死地狱东域"]["difference"], 980)
        for guard in self.catalog.get("region_guards"):
            pair = encounter_budget(self.catalog, map_id=guard["map_id"], attack=100, defense=300,
                                    hp=400, actions=5)["guard_comparison"]
            name = guard["name"]
            if pair is None:
                self.assertNotIn(name, pairs)
            else:
                self.assertEqual(pairs[name], dict(
                    attacks={str(r["source_image"]):r["attack"] for r in pair["candidates"]},
                    scope=pair["scope"], difference=pair["difference_05_minus_15"]))

    @unittest.skipUnless(shutil.which("node"),"Node.js absent")
    def test_offline_calculation_boundaries(self):
        js = page(self.catalog).split('<script>')[1].split('</script>')[0]
        bootstrap = """
const assert = require('node:assert/strict');
const inputs = {snapshot:{textContent:require('fs').readFileSync(0,'utf8')}};
const document = {getElementById:id=>inputs[id]};
for (const id of 'kind area enemy talis def hp pill used rounds stock0 stock1 stock2 exchange track rank to multiple'.split(' '))
  inputs[id]={valueAsNumber:0,selectedIndex:0, parentElement:{textContent:id}};
"""
        checks = """
const number = (id,n)=>inputs[id].valueAsNumber=n;
const index = (id,i)=>inputs[id].selectedIndex=i;
inputs.kind.value="guard";index('area',areas.indexOf('始皇天'));index('enemy',2);
number('def',200000);number('hp',180000);index('talis',5);
assert.match(renderWorld(),/232,223/);assert.match(renderWorld(),/223,000/);
assert.match(renderWorld(),/始皇天南域魔王　生命 未知/);
assert.match(renderWorld(),/1219 · 79 级/);assert.match(renderWorld(),/始皇天西域/);
assert.match(renderWorld(),/情景最低档/);assert.match(renderWorld(),/七品坤地符/);
number('def',232223);assert.match(renderWorld(),/无符/);number('def',200000);
index('talis',0);assert.match(renderWorld(),/200,000/);
number('hp',50);assert.match(renderWorld(),/保底待核/);
number('hp',0);assert.throws(renderWorld,/hp/);number('hp',1);
number('def',370000);number('hp',100000);
index('area',areas.indexOf("血池地狱"));index('enemy',0);
const guard=renderWorld();
inputs.kind.value="special";index('enemy',db.special.findIndex(r=>r[0]==="血池地狱东域"));
const special=renderWorld();
for (const html of [guard,special]){
  assert.match(html,/图 05 比图 15 低 34,978 点/);
  assert.match(html,/图 15 35,973 – 35,983　图 05 995 – 1,005/);
  assert.ok(html.includes("<td>50</td><td>图 15</td><td>1,999</td><td>403,984</td><td>33,984</td><td>八品坤地符</td>"));
  assert.ok(html.includes("<td>50</td><td>图 05</td><td>1,999</td><td>369,006</td><td>0</td><td>无符</td>"));
  assert.match(html,/两图最低档不同/);assert.match(html,/不能据此直接选符/);
  assert.match(html,/血池和血莲/);assert.match(html,/原图 05/);assert.match(html,/原图 15/);
}
index('talis',8);assert.match(renderWorld(),/图 15 1 – 5　图 05 1 – 5/);
assert.match(renderWorld(),/两图最低档不同/);
number('hp',250);assert.match(renderWorld(),/保底待核/);
inputs.kind.value="guard";index('talis',0);index('area',areas.indexOf("血莲地狱"));index('enemy',0);
assert.doesNotMatch(renderWorld(),/同名分域|371,000|405,978/);
index('area',areas.indexOf("枉死地狱"));assert.match(renderWorld(),/图 05 比图 15 高 980 点/);
inputs.kind.value="office";assert.doesNotMatch(renderWorld(),/同名分域/);
number('hp',1);
for (const mode of ["guard","special","office"]){
  inputs.kind.value=mode;
  for(let a=0;a<(mode==="special"?1:areas.length);a++){
    index("area",a);
    enemies().forEach((_,i)=>{index("enemy",i);assert.doesNotMatch(renderWorld(),/NaN|undefined|null/)});
  }
}
index("track",db.inner.findIndex(r=>r[0]==="真元"));number('rank',3);number('to',5);number('multiple',1);
assert.match(renderLearn(),/547,339,770/);assert.match(renderLearn(),/24.4 天/);
number('rank',5);assert.throws(renderLearn,/to/);number('rank',0);
db.inner.forEach((r,i)=>{index("track",i);number('to',r[3].length);
  assert.doesNotMatch(renderLearn(),/NaN|undefined|null|Infinity/);if(r[5])assert.match(renderLearn(),/待核/)});
index('pill',db.meds.findIndex(r=>r[0]==='四品洗髓丹'));number('rounds',336);
assert.match(renderDrug(),/6,000/);assert.match(renderDrug(),/9 天/);assert.match(renderDrug(),/缺样本/);
assert.match(renderDrug(),/168,000/);assert.match(renderDrug(),/119,662.17/);assert.match(renderDrug(),/140,010.08/);
number('used',50);assert.match(renderDrug(),/0 天/);assert.doesNotMatch(renderDrug(),/缺样本/);
number('used',51);assert.throws(renderDrug,/used/);number('used',0);
number('rounds',0);assert.throws(renderDrug,/rounds/);number('rounds',300);
db.meds.forEach((r,i)=>{index('pill',i);inputs.exchange.checked=true;
  for(let n=0;n<Object.keys(r[4]).length;n++)inputs['stock'+n]={valueAsNumber:0};
  assert.doesNotMatch(renderDrug(),/NaN|undefined|null|Infinity/);});
"""
        result = subprocess.run(['node','-e',bootstrap+js.split('opts("area",')[0]+checks],
                                input=json.dumps(snapshot(self.catalog)), capture_output=True, text=True,
                                encoding="utf8", timeout=30, cwd=ROOT)
        self.assertEqual(result.returncode,0,result.stderr[:1500])
