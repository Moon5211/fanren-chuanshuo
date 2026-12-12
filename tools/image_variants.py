"""Optional offline comparison of the two data compilations. Requires Pillow + numpy."""
import argparse
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def compare(db):
    import numpy as np
    from PIL import Image

    def small(path):
        with Image.open(ROOT / path) as im:
            im.draft("L", (64,88))
            return np.asarray(im.convert("L").resize((64,88),Image.Resampling.LANCZOS),dtype=np.float32)

    core = list(db.execute("SELECT id,file,sha256 FROM images ORDER BY id"))
    baseline = np.array([small(f) for _, f, _ in core])
    results = []
    for f,sha,ord_ in db.execute("""SELECT a.file,a.sha256,g.ordinal FROM assets a JOIN guide_assets g
                  ON g.file=a.file WHERE g.guide_id='385816438130084654' ORDER BY g.ordinal"""):
        errors = np.mean(abs(baseline-small(f)),axis=(1,2))
        idx = np.argmin(errors)
        code, source, source_hash = core[idx]
        if errors[idx] > 13:
            continue
        with Image.open(ROOT / source) as left, Image.open(ROOT / f) as right:
            if abs(left.width/left.height - right.width/right.height) > .01:
                continue
            low, high = sorted((left,right),key=lambda im:im.width)
            if low.width*low.height>40000000:
                continue
            result = np.asarray(high.convert("L").resize(low.size,Image.Resampling.LANCZOS),dtype=np.int16)
            diff = np.abs(np.asarray(low.convert("L"),dtype=np.int16)-result)
            if diff.max() > 80:
                continue
            results.append({"core_id":code,"core_sha256":source_hash,"file":f,"sha256":sha,"ordinal":ord_,
                            "core_size":left.size,"other_size":right.size,"max_abs_gray_error":int(diff.max()),
                            "mean_abs_gray_error":round(float(diff.mean()),4)})
    return {"guide_id":"385816438130084654",
            "scope":"先比较64×88灰度缩略图，再按较小尺寸逐像素比较。最大灰差≤80仅为同版候选。未逐格验证的变体不增加完整张数或独立样本数。",
            "candidates":results,
            "identical_sha256":[{"sha256":s,"files":sorted(f.split(","))} for s,f in db.execute(
                "SELECT sha256,group_concat(file) FROM assets GROUP BY sha256 HAVING count(*)>1 ORDER BY sha256")]}


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true")
    args = parser.parse_args()
    with sqlite3.connect((ROOT/"凡人传说.sqlite3").as_uri()+"?mode=ro",uri=True) as db:
        obj = compare(db)
    target=ROOT/"research/round5_variants.json"
    data=json.dumps(obj,ensure_ascii=False,indent=2)+"\n"
    if args.check:
        if target.read_text(encoding="utf-8")!=data:
            raise SystemExit("Image candidates changed")
    else:
        target.write_text(data,encoding="utf-8",newline="\n")
    print(len(obj["candidates"]),"candidates,",len(obj["identical_sha256"]),"identical groups")
