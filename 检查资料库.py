"""验证 SQLite、JSON 清单、图片路径和 APK 行数；可重建导航与报告。"""
import argparse
import hashlib
import json
import pathlib
import sqlite3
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
    for path in ROOT.rglob('*.json'):
        if '.git' in path.relative_to(ROOT).parts or 'account' in path.relative_to(ROOT).parts:
            continue
        try:
            json.loads(path.read_text(encoding='utf-8-sig'))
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

    report = {
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'ok': not errors, 'sqlite_quick_check': integrity,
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
               '## 快速调用', '', '```powershell', 'python 查询.py "灵地位置" --limit 3',
               'python 查询.py "昆仑虚" --limit 3', 'python 查询.py "聚灵阵" --limit 5',
               'python 查询.py "96" --limit 3', '```', '',
               '纯数字仅精确匹配已核对的聚灵节点；未收录该等级时不会自动推算。', '',
               '## 数据覆盖', '',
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


if __name__ == '__main__':
    main()
