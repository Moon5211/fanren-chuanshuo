"""验证 SQLite、JSON 清单、图片路径和 APK 行数；可重建导航与报告。"""
import argparse
import hashlib
import json
import pathlib
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import quote

ROOT = pathlib.Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text(encoding='utf-8'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hash', action='store_true', help='逐张复核清单中的图片 SHA-256')
    parser.add_argument('--write', action='store_true', help='写入质量报告.json、导航.md')
    args = parser.parse_args()
    errors = []
    with sqlite3.connect((ROOT / '凡人传说.sqlite3').as_uri() + '?mode=ro', uri=True) as c:
        integrity = [r[0] for r in c.execute('PRAGMA quick_check')]
        if integrity != ['ok']:
            errors.append({'database_integrity': integrity})
        full = [r[0] for r in c.execute('PRAGMA integrity_check')]
        fk = list(c.execute('PRAGMA foreign_key_check'))
        if full != ['ok'] or fk:
            errors.append({'sqlite_integrity':full[:6],'foreign_keys':fk[:6]})
        tables = ['guides', 'assets', 'asset_tokens', 'map_thresholds', 'spirit_array',
                  'logic_rules', 'advice_corrections', 'source_reviews', 'gameplay_systems',
                  'video_sources', 'apk_catalog', 'apk_verified']
        counts = {t: c.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in tables}
        apk_rows = 0
        for name, expected in c.execute('SELECT table_name,row_count FROM apk_catalog'):
            quoted = '"' + name.replace('"', '""') + '"'
            actual = c.execute(f'SELECT count(*) FROM {quoted}').fetchone()[0]
            apk_rows += actual
            if actual != expected:
                errors.append({'apk_table': name, 'expected': expected, 'actual': actual})
        for label, sql in {
            'paragraph_missing_guide': 'SELECT count(*) FROM paragraphs p LEFT JOIN guides g ON g.id=p.guide_id WHERE g.id IS NULL',
            'image_reference_missing_asset': 'SELECT count(*) FROM guide_assets ga LEFT JOIN assets a ON a.file=ga.file WHERE a.file IS NULL',
            'image_reference_missing_guide': 'SELECT count(*) FROM guide_assets ga LEFT JOIN guides g ON g.id=ga.guide_id WHERE g.id IS NULL',
        }.items():
            amount = c.execute(sql).fetchone()[0]
            if amount:
                errors.append({label: amount})
        for filename, table in [('verified_map_thresholds.json', 'map_thresholds'),
                                ('verified_spirit_array.json', 'spirit_array')]:
            items = read(filename)
            if len(items) != counts[table]:
                errors.append({'manifest_count': filename})
            for item in items:
                if not c.execute('SELECT 1 FROM images WHERE id=?', (item['source_image'],)).fetchone():
                    errors.append({'unknown_source_image': item['source_image'], 'manifest': filename})
        ocr_images = c.execute('SELECT count(DISTINCT file) FROM asset_tokens').fetchone()[0]
        guides = c.execute('SELECT id,title,url,section FROM guides ORDER BY section,title').fetchall()

    # 先解析所有公开 JSON，防止局部损坏被掩盖。不读取私有 account/。
    json_count = 0
    data_files = {}
    for path in ROOT.rglob('*.json'):
        if '.git' in path.relative_to(ROOT).parts or 'account' in path.relative_to(ROOT).parts:
            continue
        try:
            json.loads(path.read_text(encoding='utf-8-sig'))
            if path.is_relative_to(ROOT/'data'):
                data_files[path.relative_to(ROOT/'data').as_posix()] = path.stat().st_size
            json_count += 1
        except (ValueError, OSError) as exc:
            errors.append({'json': str(path.relative_to(ROOT)), 'error': str(exc)})
    initial = read('index.json')
    assets = read('assets.json')
    checked = set()
    for item in initial + assets:
        file = item['file']
        if file in checked:
            continue
        checked.add(file)
        path = (ROOT / file).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            errors.append({'missing_or_invalid_image_path': file})
            continue
        if args.hash and item.get('sha256'):
            if hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
                errors.append({'image_hash_mismatch': file})

    layer = check_exports(data_files,counts,apk_rows,errors)
    report = {
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'ok': not errors, 'sqlite_quick_check': integrity,
        'sqlite_integrity_check':full,'foreign_key_violations':len(fk),'json_layer':layer,
        'counts': counts, 'apk_rows': apk_rows, 'json_files_checked': json_count,
        'image_files_checked': len(checked), 'ocr_asset_images': ocr_images,
        'image_hashes_checked': args.hash, 'errors': errors,
        'limitations': ['文件完整性不等于游戏机制已验证。',
                       'OCR覆盖不等于逐图人工核实。',
                       '未访问线上来源，不代表原帖或服务器当前数值无变化。',
                       '账号目录不在公开检查范围内。'],
    }
    if args.write:
        (ROOT / '质量报告.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        nav = ['# 资料导航', '', '由 `python 检查资料库.py --write` 生成；对应当前本地快照。', '',
               '[离线发育助手](发育助手.html) · [名称查表](data/lookup/index.json) · [第五轮复核](research/第五轮复核.md)', '',
               '## 快速调用', '', '```powershell', 'python 查询.py "始皇天南域" --decision-only --limit 2',
               'python 查询.py "灵地位置" --limit 3',
               'python 查询.py "昆仑虚" --limit 3', 'python 查询.py "聚灵阵" --limit 5',
               'python 查询.py "96" --limit 3', '```', '',
               '纯数字仅精确匹配已核对的聚灵节点；未收录该等级时不会自动推算。', '',
               '## 数据覆盖', '',
               f'- 核心图完整 {layer["core_complete"]}/52，攻略图独立完整 {layer["complete"]}/{counts["assets"]}。已核准同图引用 {layer["duplicates"]} 张，未重复计入。',
               f'- 已有关键字段语义说明的 APK 表 {layer["reviewed_tables"]} 张。详见 [第五轮复核](research/第五轮复核.md)。',
               '- [按名称查询](data/lookup/index.json) · [发育规划示例](research/规划示例.json) · [结构化质量](data/data_quality.json)',
               f'- 攻略 {counts["guides"]} 篇，攻略配图 {counts["assets"]} 张；其中 {ocr_images} 张有 OCR。',
               f'- 已目视核对过图参考 {counts["map_thresholds"]} 项、聚灵节点 {counts["spirit_array"]} 项。',
               f'- APK 静态配置 {counts["apk_catalog"]} 表、{apk_rows:,} 行，Android 1.1.6。',
               '- 精确 Boss 战斗属性、出窍掉率不保证可从 APK 得到；不能用名字表冒充战斗数值。',
               '- [质量报告](质量报告.json) · [冲突记录](冲突与判断.md) · [使用规则](AGENTS.md)', '',
               '## 主题原图', '', '|主题|本地图|原图来源|', '|---|---|---|']
        for item in initial:
            nav.append(f'|{item["topic"]}|[查看]({quote(item["file"])})|[来源]({item["url"]})|')
        nav += ['', '## 攻略原文', '', '|主题|离线正文|原帖|', '|---|---|---|']
        for gid, title, url, section in guides:
            nav.append(f'|{title.replace("|", "／")}|[正文](pages/{gid}.html)|[原帖]({url})|')
        (ROOT / '导航.md').write_text('\n'.join(nav) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report['ok'] else 1)


def check_exports(files,counts,apk_rows,errors):
    entry=read('data/latest.json')
    def fetch(file):
        if file not in files:
            raise ValueError(f'未知数据分片 {file}')
        return read('data/'+file)
    def rows(parts):
        return [row for part in parts for row in fetch(part)]
    def require(condition,label):
        if not condition:
            errors.append({'export':label})
    require(max(files.values())<=min(60000,entry['max_file_bytes']),'分片大小')
    with (ROOT/'凡人传说.sqlite3').open('rb') as f:
        require(hashlib.file_digest(f,'sha256').hexdigest()==entry['database_sha256'],'SQLite 校验和')
    quality=fetch(entry['quality'])
    sources=fetch(entry['sources'])
    names=entry['indexes']
    for k,parts in names.items():
        for path in ([parts] if isinstance(parts,str) else parts):
            require(path in files,k)
    core=rows(names['core_image_review'])
    images=rows(sources['guide_images'])
    by_file={x['file']:x for x in images}
    guide_ids={g['id'] for g in sources['guides']}
    require(len(by_file)==len(images)==counts['assets'],'攻略图片数')
    for r in images:
        require(all(x['guide_id'] in guide_ids for x in r['guide_references']),r['file'])
    require({r['source_image'] for r in core}==set(range(1,53)) and len(core)==52,'核心图编号')
    for r in core:
        if r['status']!='完整结构化':
            continue
        items=[t for t in fetch(r['table_part']) if t['source_image']==r['source_image']]
        require(len(items)==1 and items[0]['image_url']==r['image_url'] and r['guide_references']
                and not r['unchecked_regions'] and r['units'] and r['checked_region']
                and r['verified_field_count']>0, r['original'])
        for part in r['record_parts']:
            require(part in files,part)
    extras=rows(names['additional_images'])
    for r in extras:
        art=by_file[r['file']]
        require(art['sha256']==r['sha256'] and art['guide_references'] and r['source_post'] and
                r['units'] and r['confidence'] and r['image_review'] and 'version' in r, r['file'])
        if r['review']=='完整结构化':
            require(not r['unresolved_regions'] and r['verified_field_count']>0,r['file'])
        if 'record_parts' in r:
            require(len(rows(r['record_parts']))==r['record_count'],r['file'])
    tally=Counter(i['review_status'] for i in images)
    complete=sum(r['status']=='完整结构化' for r in core)
    duplicates=fetch(names['verified_duplicates'])
    require(tally['完整结构化']==quality['images_fully_structured']==complete+
            sum(t['review']=='完整结构化' for t in extras),'结构化数量')
    require(tally['同内容复核引用']==len(duplicates)==quality['verified_duplicate_references_excluded'],'同图引用')
    pending=rows(names['pending_images'])
    require({r['file'] for r in pending}=={r['file'] for r in images if r['review_status'] not in
            ('完整结构化','同内容复核引用')} and len(pending)==quality['images_pending_full_review'],'未完图片')
    audit=fetch(names['apk_audit'])['reviewed_tables']
    require(len({r['table'] for r in audit})==len(audit)==quality['apk_tables_semantically_reviewed']
            and all(r['finding'] for r in audit),'语义审核表重复或无依据')
    require(quality['apk_rows']==apk_rows and quality['apk_tables']==counts['apk_catalog'],'APK 行数')
    return {'files':len(files),'max_bytes':max(files.values()),'core_complete':complete,
            'complete':tally['完整结构化'],'duplicates':len(duplicates),'image_status':dict(tally),
            'reviewed_tables':len(audit),'name_count':fetch(names['quick_lookup'])['name_count']}


if __name__ == '__main__':
    main()
