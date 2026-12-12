import argparse,json,sqlite3,pathlib
p=argparse.ArgumentParser(description='凡人传说资料库检索：输出原文命中与来源，不自动将作者观点视为事实。');p.add_argument('keyword');p.add_argument('--limit',type=int,default=5)
p.add_argument('--private-preferences',type=pathlib.Path,help='本地查询偏好 JSON')
p.add_argument('--decision-only',action='store_true',help='只查询轻量结构化 JSON，不需要 SQLite')
args=p.parse_args()
root=pathlib.Path(__file__).resolve().parent
original_keyword=args.keyword.strip()
if not original_keyword or not 1 <= args.limit <= 50:
    p.error('关键词不能为空，--limit 必须在 1–50 之间。')
if args.private_preferences:
    preference=json.loads(args.private_preferences.read_text(encoding='utf-8')).get(original_keyword)
    if preference is not None:
        print(json.dumps({'input_keyword':original_keyword,'private_image_preference':preference},ensure_ascii=False))
        p.exit()
if args.decision_only:
    from tools.discovery import lookup
    print(json.dumps(lookup(root,original_keyword,args.limit),ensure_ascii=False,indent=2))
    p.exit()
aliases=json.loads((root/'检索别名.json').read_text(encoding='utf-8'))
args.keyword=aliases.get(original_keyword,original_keyword)
db=root/'凡人传说.sqlite3'
if not db.is_file():
    p.exit(1,'缺少凡人传说.sqlite3，请先获取完整资料库。\n')
c=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
q='%'+args.keyword+'%'
out={'keyword':args.keyword,'guides':[dict(r) for r in c.execute('SELECT id,title,url,author,edited,section,version_status FROM guides WHERE title LIKE ? OR text LIKE ? LIMIT ?',(q,q,args.limit))],'paragraphs':[dict(r) for r in c.execute('SELECT p.guide_id,g.title,g.url,p.paragraph_index,p.text FROM paragraphs p JOIN guides g ON g.id=p.guide_id WHERE p.text LIKE ? LIMIT ?',(q,args.limit))],'conflicts':[dict(r) for r in c.execute('SELECT * FROM conflicts WHERE topic LIKE ? OR assessment LIKE ? LIMIT ?',(q,q,args.limit))],'image_matches':[dict(r) for r in c.execute('SELECT DISTINCT t.file,t.text,t.confidence,t.x,t.y,a.url AS image_url,g.id AS guide_id,g.title AS guide_title,g.url AS guide_url,ga.ordinal AS image_ordinal FROM asset_tokens t JOIN assets a ON a.file=t.file JOIN guide_assets ga ON ga.file=t.file JOIN guides g ON g.id=ga.guide_id WHERE t.text LIKE ? LIMIT ?',(q,args.limit))]}
out['input_keyword']=original_keyword
out['evidence_notes']=['APK 来自 Android 1.1.6，与当前 iOS/服务器配置是否一致待核实。','OCR 仅作线索，须查看原图；过图参考值不等于保证通关线。','--limit 分别限制每类结果，默认每类5条；无命中不代表游戏中不存在。']
out['image_catalog']=[dict(r) for r in c.execute('SELECT * FROM images WHERE topic LIKE ? LIMIT ?',(q,args.limit))]
reviews={}
entry=root/'data'/'latest.json'
if entry.is_file():
    index=json.loads(entry.read_text(encoding='utf-8'))['indexes']
    if 'quick_lookup' in index:
        from tools.discovery import lookup as decision_lookup
        out['structured_decisions']=decision_lookup(root,original_keyword,args.limit)
    for part in index.get('core_image_review',[]):
        for row in json.loads((root/'data'/part).read_text(encoding='utf-8')):
            reviews[row['source_image']]={'review_status':row['status'],'reviewed_topic':row['topic'],
                'structured_table':row.get('table_part'),'record_parts':row.get('record_parts',[])}
    for row in out['image_catalog']:
        row.update(reviews.get(row['id'],{}))
def with_image(record):
    result=dict(record)
    result['source']=[dict(r) for r in c.execute('SELECT id,topic,file,url,status FROM images WHERE id=?',(record['source_image'],))]
    for row in result['source']:
        row.update(reviews.get(row['id'],{}))
    return result
maps=json.loads((root/'verified_map_thresholds.json').read_text(encoding='utf-8'))
out['verified_map_thresholds']=[with_image(r) for r in maps if args.keyword in json.dumps(r,ensure_ascii=False)][:args.limit]
nodes=json.loads((root/'verified_spirit_array.json').read_text(encoding='utf-8'))
out['verified_spirit_array']=[with_image(r) for r in nodes if (args.keyword.isdigit() and r['level']==int(args.keyword)) or any(t in args.keyword for t in ('聚灵阵','节点'))][:args.limit]
out['gameplay_systems']=[dict(r) for r in c.execute('SELECT * FROM gameplay_systems WHERE name LIKE ? OR resources LIKE ? OR decision LIKE ? LIMIT ?',(q,q,q,args.limit))]
out['video_sources']=[dict(r) for r in c.execute('SELECT * FROM video_sources WHERE title LIKE ? OR note LIKE ? LIMIT ?',(q,q,args.limit))]
out['supplemental_research']=[dict(r) for r in c.execute('SELECT * FROM supplemental_research WHERE topic LIKE ? LIMIT ?',(q,args.limit))]
out['logic_rules']=[dict(r) for r in c.execute('SELECT * FROM logic_rules WHERE system LIKE ? OR statement LIKE ? OR do_not_infer LIKE ? LIMIT ?',(q,q,q,args.limit))]
out['advice_corrections']=[dict(r) for r in c.execute('SELECT * FROM advice_corrections WHERE previous_claim LIKE ? OR correction LIKE ? LIMIT ?',(q,q,args.limit))]
out['source_reviews']=[dict(r) for r in c.execute('SELECT * FROM source_reviews WHERE topic LIKE ? OR summary LIKE ? LIMIT ?',(q,q,args.limit))]
out['building_reference']=[dict(r) for r in c.execute('SELECT * FROM building_reference WHERE building LIKE ? LIMIT ?',(q,args.limit))]

has_apk = c.execute("SELECT 1 FROM sqlite_master WHERE name='apk_catalog'").fetchone()
if has_apk:
    out['apk_verified'] = [dict(row) for row in c.execute(
        'SELECT * FROM apk_verified WHERE topic LIKE ? OR result LIKE ? LIMIT ?',
        (q, q, args.limit),
    )]
    out['apk_tables'] = [dict(row) for row in c.execute(
        'SELECT * FROM apk_catalog WHERE topic LIKE ? OR source_table LIKE ? LIMIT ?',
        (q, q, args.limit),
    )]
    keyword = args.keyword.strip()
    if len(keyword) >= 3:
        phrase = '"' + keyword.replace('"', '""') + '"'
        lookup = c.execute(
            'SELECT table_name, source_rowid FROM apk_search WHERE apk_search MATCH ? ORDER BY rank LIMIT ?',
            (phrase, args.limit),
        )
    else:
        lookup = c.execute(
            'SELECT table_name, source_rowid FROM apk_search WHERE text LIKE ? LIMIT ?',
            (q, args.limit),
        )
    out['apk_records'] = []
    for table, rowid in lookup.fetchall():
        name = '"' + table.replace('"', '""') + '"'
        row = c.execute(f'SELECT * FROM {name} WHERE rowid=?', (rowid,)).fetchone()
        out['apk_records'].append({'source': 'Android APK 1.1.6', 'table': table, 'values': dict(row)})

print(json.dumps(out,ensure_ascii=False,indent=2))
c.close()
