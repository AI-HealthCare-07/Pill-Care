import os, sqlite3, json, csv, re
from pathlib import Path
from contextlib import contextmanager
from .drug_text import normalize_name
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1]/'.env')
except ImportError: pass
ROOT=Path(__file__).resolve().parents[1]
@contextmanager
def connect():
    url=os.getenv('DATABASE_URL','').strip()
    if url:
        import psycopg
        from psycopg.rows import dict_row
        c=psycopg.connect(url,row_factory=dict_row)
    else:
        path=Path(os.getenv('PILLCARE_DB',str(ROOT/'data'/'pillcare.sqlite3'))); path.parent.mkdir(parents=True,exist_ok=True)
        c=sqlite3.connect(path,timeout=30); c.row_factory=sqlite3.Row
    try:
        yield c; c.commit()
    except Exception:
        c.rollback(); raise
    finally: c.close()
def execute(c,sql,params=()):
    return c.execute(sql.replace('?', '%s') if not isinstance(c,sqlite3.Connection) else sql,params)
def init():
    with connect() as c:
        execute(c,'CREATE TABLE IF NOT EXISTS products (item_seq TEXT PRIMARY KEY, name TEXT NOT NULL, norm TEXT NOT NULL, drug_type TEXT, status TEXT)')
        execute(c,'CREATE TABLE IF NOT EXISTS sources (item_seq TEXT NOT NULL, source TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(item_seq,source))')
        execute(c,'CREATE TABLE IF NOT EXISTS structured (item_seq TEXT NOT NULL, sheet TEXT NOT NULL, row_no INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(item_seq,sheet,row_no))')
        execute(c,'CREATE INDEX IF NOT EXISTS products_norm ON products(norm)')
        execute(c,'CREATE INDEX IF NOT EXISTS structured_item ON structured(item_seq,sheet)')
def upsert(c,seq,name,kind,status,source,payload):
    if not seq or not name: raise ValueError('missing product key/name')
    execute(c,"INSERT INTO products VALUES (?,?,?,?,?) ON CONFLICT(item_seq) DO UPDATE SET name=CASE WHEN excluded.drug_type IS NOT NULL THEN excluded.name ELSE products.name END,norm=CASE WHEN excluded.drug_type IS NOT NULL THEN excluded.norm ELSE products.norm END,drug_type=COALESCE(excluded.drug_type,products.drug_type),status=COALESCE(excluded.status,products.status)",(seq,name,normalize_name(name),kind,status))
    execute(c,'INSERT INTO sources VALUES (?,?,?) ON CONFLICT(item_seq,source) DO UPDATE SET payload=excluded.payload',(seq,source,json.dumps(payload,ensure_ascii=False,default=str)))
def import_csv(path):
    init(); csv.field_size_limit(100_000_000); count=0
    with open(path,encoding='utf-8-sig',newline='') as f,connect() as c:
        reader=csv.DictReader(f)
        required={'item_seq','item_name','drug_type','cancel_name','efficacy','dosage','precautions'}
        if not required.issubset(reader.fieldnames or []): raise ValueError('CSV 필수 컬럼 누락')
        for r in reader:
            upsert(c,r['item_seq'].strip(),r['item_name'].strip(),r['drug_type'] or None,r['cancel_name'] or None,'mfds',r); count+=1
            if count%1000==0: print(f'MFDS {count:,}',flush=True)
    return count
def import_excel(path):
    from openpyxl import load_workbook
    init(); wb=load_workbook(path,read_only=True,data_only=True); counts={}
    try:
        with connect() as c:
            for sheet in ['원문','증상','복용법','부작용','처치방법']:
                rows=wb[sheet].values; headers=next(rows); n=0
                if sheet!='원문': execute(c,'DELETE FROM structured WHERE sheet=?',(sheet,))
                for i,row in enumerate(rows,2):
                    r=dict(zip(headers,row)); seq=str(r.get('품목코드') or '').removesuffix('.0').strip(); name=str(r.get('제품명') or '').strip()
                    if not seq or not name: continue
                    if sheet=='원문': upsert(c,seq,name,None,None,'edrug',r)
                    else: execute(c,'INSERT INTO structured VALUES (?,?,?,?)',(seq,sheet,i,json.dumps(r,ensure_ascii=False,default=str)))
                    n+=1
                counts[sheet]=n; print(sheet,n,flush=True)
    finally: wb.close()
    return counts
def search(q,include_inactive=False):
    q=normalize_name(q)
    if not q: return []
    with connect() as c:
        rows=execute(c,"SELECT item_seq,name,drug_type,status FROM products WHERE (norm LIKE ? OR item_seq=?) "+('' if include_inactive else "AND (status='정상' OR status IS NULL) ")+"ORDER BY CASE WHEN norm=? OR item_seq=? THEN 0 ELSE 1 END,length(name),name LIMIT 30",('%'+q.replace('%','')+'%',q,q,q)).fetchall()
        return [dict(r) for r in rows]
def get(seq):
    with connect() as c:
        r=execute(c,'SELECT * FROM products WHERE item_seq=?',(seq,)).fetchone()
        if not r: return None
        out=dict(r); out['sources']={x['source']:json.loads(x['payload']) for x in execute(c,'SELECT source,payload FROM sources WHERE item_seq=?',(seq,))}; return out
def structured(seq,sheet):
    with connect() as c: return [json.loads(r['payload']) for r in execute(c,'SELECT payload FROM structured WHERE item_seq=? AND sheet=? ORDER BY row_no LIMIT 300',(seq,sheet))]
def count():
    with connect() as c: return execute(c,'SELECT COUNT(*) AS n FROM products').fetchone()['n']
