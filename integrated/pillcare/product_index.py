"""Derived product-name index. Official source tables are never modified."""
import hashlib,json,re,unicodedata
from decimal import Decimal
from functools import lru_cache
from . import db
from .drug_text import normalize_name
VERSION='2.1.0'
FORMS=sorted('서방정 장용정 구강붕해정 츄어블정 필름코팅정 점안액 점이액 점비액 연질캡슐 경질캡슐 캡슐 시럽 현탁액 주사액 주사제 주입제 크림 연고 겔 패취 패치 과립 산제 정제 정 액 주'.split(),key=len,reverse=True)
UNIT=re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)(mcg|mg|g|%)(?![a-z])')
# mL is not assumed to be strength. Ratios/combination products are not simplified.
def norm(s):
    s=unicodedata.normalize('NFKC',s.replace('®','').replace('™','')).lower().replace('μg','mcg').replace('µg','mcg').replace('㎍','mcg')
    s=re.sub(r'(?<=[가-힣])\s*[®™]|[®™]', '',s)
    s=re.sub(r'(?<=[가-힣])\s+[rR](?=\s|$)', '',s)
    return normalize_name(s)
def strength(s):
    s=norm(s)
    out=[]
    for m in UNIT.finditer(s):
        v,u=m.groups(); v=Decimal(v)
        if u=='g': v*=1000;u='mg'
        elif u=='mcg': v/=1000;u='mg'
        out.append(f'{v.normalize():f}{u}')
    return tuple(out)
def derive(row):
    name=row['name']; short=re.sub(r'\s*\([^()]*\)\s*$','',name); suffix=name[len(short):].strip() if name.startswith(short) else ''
    n=norm(short); st=strength(short)
    # Avoid ratio or multi-strength interpretation; preserve raw expressions.
    complex_strength=bool(re.search(r'[/＋+]',short)) or len(st)>1
    base=UNIT.sub('',n) if not complex_strength else n
    form=next((f for f in FORMS if base.endswith(f)), '')
    brand=base[:-len(form)] if form else ''
    return dict(row, normalized_name=norm(name), short_name=n,base_name=base,brand_name=brand,dosage_form=form,strengths=list(st),complex_strength=complex_strength,ingredient_candidate=suffix.strip('()') or None,manufacturer=None,package_volume=None,evidence={'source':'products.name','text':name,'ingredient_status':'parenthetical_unverified' if suffix else 'unknown'})

def load_rows(c):
    return [dict(r) for r in db.execute(c,'SELECT item_seq,name,norm,drug_type,status FROM products ORDER BY item_seq')]
def fingerprint(rows):
    return hashlib.sha256(json.dumps([VERSION,rows],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def ensure():
    with db.connect() as c:
        rows=load_rows(c); key=fingerprint(rows)
        db.execute(c,'CREATE TABLE IF NOT EXISTS product_search_index (item_seq TEXT PRIMARY KEY, base_name TEXT, brand_name TEXT, dosage_form TEXT, payload TEXT NOT NULL)')
        db.execute(c,'CREATE TABLE IF NOT EXISTS product_search_index_meta (id INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL)')
        old=db.execute(c,'SELECT fingerprint FROM product_search_index_meta WHERE id=1').fetchone()
        count=db.execute(c,'SELECT COUNT(*) AS n FROM product_search_index').fetchone()['n']
        if not old or old['fingerprint']!=key or count!=len(rows):
            items=[derive(r) for r in rows]
            db.execute(c,'DELETE FROM product_search_index')
            sql='INSERT INTO product_search_index VALUES (?,?,?,?,?)'
            params=[(r['item_seq'],r['base_name'],r['brand_name'],r['dosage_form'],json.dumps(r,ensure_ascii=False)) for r in items]
            if hasattr(c,'executemany'): c.executemany(sql,params)
            else:
                with c.cursor() as cur: cur.executemany(sql.replace('?','%s'),params)
            db.execute(c,'INSERT INTO product_search_index_meta VALUES (1,?) ON CONFLICT(id) DO UPDATE SET fingerprint=excluded.fingerprint',(key,))
            db.execute(c,'CREATE INDEX IF NOT EXISTS idx_product_search_brand ON product_search_index(brand_name)')
            db.execute(c,'CREATE INDEX IF NOT EXISTS idx_product_search_base ON product_search_index(base_name)')
        return key,len(rows)
@lru_cache(maxsize=2)
def _read(key):
    with db.connect() as c:
        return [json.loads(r['payload']) for r in db.execute(c,'SELECT payload FROM product_search_index')]
def get_index():
    key,_=ensure();return _read(key)
