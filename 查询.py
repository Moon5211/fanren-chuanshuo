import argparse,json,sqlite3,pathlib
p=argparse.ArgumentParser(description='凡人传说资料库检索：输出原文命中与来源，不自动将作者观点视为事实。');p.add_argument('keyword');p.add_argument('--limit',type=int,default=12);args=p.parse_args()
db=pathlib.Path(__file__).with_name('凡人传说.sqlite3');c=sqlite3.connect(db);c.row_factory=sqlite3.Row
q='%'+args.keyword+'%'
out={'keyword':args.keyword,'guides':[dict(r) for r in c.execute('SELECT id,title,url,section,version_status FROM guides WHERE title LIKE ? OR text LIKE ? LIMIT ?',(q,q,args.limit))],'paragraphs':[dict(r) for r in c.execute('SELECT p.guide_id,g.title,g.url,p.paragraph_index,p.text FROM paragraphs p JOIN guides g ON g.id=p.guide_id WHERE p.text LIKE ? LIMIT ?',(q,args.limit))],'conflicts':[dict(r) for r in c.execute('SELECT * FROM conflicts WHERE topic LIKE ? OR assessment LIKE ? LIMIT ?',(q,q,args.limit))],'image_matches':[dict(r) for r in c.execute('SELECT DISTINCT t.file,t.text,a.url AS image_url,g.id AS guide_id,g.title AS guide_title,g.url AS guide_url,ga.ordinal AS image_ordinal FROM asset_tokens t JOIN assets a ON a.file=t.file JOIN guide_assets ga ON ga.file=t.file JOIN guides g ON g.id=ga.guide_id WHERE t.text LIKE ? LIMIT ?',(q,args.limit))]}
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
