from pathlib import Path
import csv
import hashlib
import io
import json
import sqlite3
import zipfile

ROOT = Path(__file__).resolve().parent
APK_DATABASE = ROOT.parent / 'apk-audit' / '凡人传说_APK数值.sqlite3'
APK_CSV = APK_DATABASE.with_name('凡人传说_常用数值.zip')
DATABASE = ROOT / '凡人传说.sqlite3'
APK_NAME = '6a8812b3f3922a40026b447eFwKNtJN907.apk'
PACKAGE = 'com.lywl.frcs.official'
VERSION = '1.1.6'
AUDIT_DATE = '2026-11-12'

LABELS = {
    'tablelingyeexchange': '药材炼化 榨汁 灵液',
    'tablegangpractice': '凡宗练功房 掌门 练功阵 修速',
    'tablepracticeincrease': '修炼增幅 修速',
    'tableitem': '道具',
    'tableelixirsformula': '丹方 炼丹',
    'tablewineformula': '酒方 酿酒',
    'tableforgingformula': '炼器图纸',
    'tablemap': '过图 守关 Boss 地图',
    'tablenpc': 'NPC 守关怪 身份',
    'tablethreeworldpower': '三界天图 界主',
    'tablethreeworldgongcaodian': '功曹殿 功德任务',
    'tablethreeworldofficer': '仙官 天将 星君 官位',
    'tablethreeworldtourholyplace': '悟道圣地',
    'tablethreeworldtourchancefield': '机缘之地',
    'tablefairygangruins': '仙宗遗址',
    'tablejulingzhen': '聚灵阵 产出',
    'tablexuantanformation': '玄天灵阵 产出',
    'tablexuantantrial': '玄天试炼',
    'tablebodylevel': '肉身境界 淬体',
    'tabletrainbodybook': '炼体诀 气血',
    'tablespells': '法术',
    'tablespellupgrade': '法术精研',
    'tableweapon': '战斗法宝',
    'tableweaponupgrade': '法宝精炼',
}

def identifier(value):
    return '"' + value.replace('"', '""') + '"'

def merge():
    apk_path = next(Path('D:/').glob('*/' + APK_NAME))
    with apk_path.open('rb') as stream:
        apk_hash = hashlib.file_digest(stream, 'sha256').hexdigest()
    with sqlite3.connect(DATABASE) as db:
        db.execute('ATTACH DATABASE ? AS source', (str(APK_DATABASE),))
        configs = db.execute("SELECT name, sql FROM source.sqlite_master WHERE type='table' ORDER BY name").fetchall()
        assert len(configs) == 455
        original_counts = {name: db.execute(f'SELECT count(*) FROM {name}').fetchone()[0]
                           for name in ('map_thresholds', 'spirit_array', 'guides', 'assets', 'logic_rules')}
        db.execute('BEGIN IMMEDIATE')
        db.execute('DROP TABLE IF EXISTS apk_search')
        db.execute('CREATE VIRTUAL TABLE apk_search USING fts5(table_name UNINDEXED, source_rowid UNINDEXED, text, tokenize="trigram")')
        db.execute('DROP TABLE IF EXISTS apk_catalog')
        db.execute('CREATE TABLE apk_catalog(table_name TEXT PRIMARY KEY, source_table TEXT, topic TEXT, row_count INTEGER)')
        db.execute('DROP TABLE IF EXISTS apk_verified')
        db.execute('CREATE TABLE apk_verified(topic TEXT PRIMARY KEY, result TEXT, source TEXT, applicability TEXT)')
        total_rows = 0
        for raw, ddl in configs:
            name = 'apk_' + raw
            target = identifier(name)
            source = identifier(raw)
            db.execute(f'DROP TABLE IF EXISTS {target}')
            db.execute(f'CREATE TABLE {target} ' + ddl[ddl.index('('):])
            db.execute(f'INSERT INTO {target} SELECT * FROM source.{source}')
            n = db.execute(f'SELECT count(*) FROM {target}').fetchone()[0]
            assert n == db.execute(f'SELECT count(*) FROM source.{source}').fetchone()[0]
            total_rows += n
            db.execute('INSERT INTO apk_catalog VALUES (?,?,?,?)', (name, raw, LABELS.get(raw, ''), n))
            text_columns = [row[1] for row in db.execute(f'PRAGMA table_info({target})')
                            if row[2] == 'TEXT' and any(key in row[1].lower() for key in ('name', 'title', 'desc', 'word', 'text'))]
            if text_columns:
                fields = " || ' ' || ".join(f"coalesce({identifier(col)}, '')" for col in text_columns)
                db.execute(f'INSERT INTO apk_search SELECT ?, rowid, {fields} FROM {target}', (name,))
        for name, count in original_counts.items():
            assert db.execute(f'SELECT count(*) FROM {name}').fetchone()[0] == count
        assert db.execute('SELECT _Word FROM apk_tablexuantantrial WHERE _ID=91').fetchone() == ('通关剧毒魔界北域',)
        assert db.execute('SELECT _Yield FROM apk_tablejulingzhen WHERE _Level=103').fetchone() == (169,)
        assert db.execute('SELECT _Number FROM apk_tablelingyeexchange WHERE _ID=770').fetchone() == (9,)
        verified = [
            ('玄天试炼89–91重', '89重虚无天北域，90重黑绳地狱北域，91重剧毒魔界北域。', 'apk_tablexuantantrial', '关卡条件已核实。怪物精确攻防血仍按战报或攻略参考。'),
            ('榨汁 灵液 药材炼化', '人参1；何首乌、虫草2；血精草、清灵草4；太玄果5；天青菊6；活气果、醉龙草7；朱雀果、龙鳞果8；长生果9。', 'apk_tablelingyeexchange + apk_tableitem', '每个药材，普通灵液。'),
            ('练功房 聚灵符', '三品聚灵符额外2倍，六品额外3.5倍，凡宗六品阵额外5倍。', 'apk_tableitem + apk_tablegangpractice', '符与阵的倍率均为额外增幅；具体总修速另看角色增幅。'),
            ('聚灵阵', 'APK收录1–1000级产出配置。74级99，83级117，95级141，103级169。', 'apk_tablejulingzhen', '字段为产出 _Yield。攻略的肉、铁、草节点是另一口径，原表仍可查。'),
            ('三界 Boss 攻防血', 'NPC ID、名称、等级等身份配置已收录。', 'apk_tablenpc + apk_tablemap', '精确攻防血尚无可对应的静态字段；原攻略参考继续可查。'),
            ('出窍掉率 淬体消耗', '客户端具有掉落数据和下一阶淬体需求的运行时字段。', '客户端协议字段', '仍使用有来源的战报、截图或实测数据，暂未由静态表核实。'),
        ]
        db.executemany('INSERT INTO apk_verified VALUES (?,?,?,?)', verified)
        metadata = {
            'apk_package': PACKAGE, 'apk_manifest_version': VERSION, 'apk_sha256': apk_hash,
            'apk_import_date': AUDIT_DATE, 'apk_tables': str(len(configs)), 'apk_rows': str(total_rows),
            'apk_scope': 'Android APK内识别出的静态配置。线上热更新及iOS同服一致性未核实。',
        }
        db.executemany('INSERT OR REPLACE INTO metadata VALUES (?,?)', metadata.items())
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    return len(configs), total_rows, apk_hash

def export_csv():
    additions = [
        ('玄天试炼', 'SELECT _ID, _Word, _Type, _Number, _Reward FROM apk_tablexuantantrial ORDER BY _ID',
         ['重数', '条件', '条件类型ID', '条件值', '奖励配置']),
        ('聚灵阵各级产出', 'SELECT _Level, _Yield FROM apk_tablejulingzhen ORDER BY _Level',
         ['等级', '产出配置值']),
        ('玄天灵阵各级产出', 'SELECT _Level, _Yield FROM apk_tablexuantanformation ORDER BY _Level',
         ['等级', '产出配置值']),
        ('NPC身份', 'SELECT _npcid, _name, _level FROM apk_tablenpc ORDER BY _npcid',
         ['NPC ID', '名称', '等级字段']),
    ]
    out = ROOT / 'APK常用数值.zip'
    with sqlite3.connect(DATABASE) as db, zipfile.ZipFile(APK_CSV) as base, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dest:
        for name in base.namelist():
            dest.writestr(name, base.read(name))
        for name, sql, header in additions:
            stream = io.StringIO(newline='')
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(db.execute(sql))
            dest.writestr(name + '.csv', stream.getvalue().encode('utf-8-sig'))
    with zipfile.ZipFile(out) as result:
        assert result.testzip() is None
        return len(result.namelist())

if __name__ == '__main__':
    tables, rows, sha256 = merge()
    csv_count = export_csv()
    audit = ROOT / '验收记录.json'
    record = json.loads(audit.read_text(encoding='utf-8'))
    record['apk_import'] = {'date': AUDIT_DATE, 'package': PACKAGE, 'manifest_version': VERSION,
                            'sha256': sha256, 'tables': tables, 'rows': rows, 'csv_files': csv_count,
                            'database_integrity': 'ok', 'zip_integrity': 'ok'}
    audit.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'APK tables: {tables}, rows: {rows}, CSV files: {csv_count}')
