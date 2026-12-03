"""Semantic V6: explicit ingredient-amount evidence, contamination flag and contacts.
Requires 09_ocr_semantic_parser_v5.py alongside. No database/API calls.
"""
from pathlib import Path
import argparse,csv,importlib.util,json,re
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
BASE=Path(__file__).with_name('09_ocr_semantic_parser_v5.py')
if not BASE.exists():raise SystemExit(f'V5 기반 파일이 없습니다: {BASE}')
spec=importlib.util.spec_from_file_location('ocr_semantic_v5',BASE)
v5=importlib.util.module_from_spec(spec);spec.loader.exec_module(v5)
CONTACT=re.compile(r'부작용\s*보고|피해\s*구제|고객\s*만족|고객센터|소비자\s*상담',re.I)
NOISE=re.compile(r'품질검사|[日]{2,}|[가-힣][A-Z]{2,}',re.I)

def parse_one(doc):
    result=v5.parse_one(doc)
    result['schema_version']='ocr-semantic-v6'
    new=[];contaminated=[]
    for item in result['fields']:
        text=item.get('text','')
        if item['category']=='product_name_candidate' and CONTACT.search(text):
            item={**item,'category':'contact_information','note':'contact_heading_not_product'}
        elif item['category'] in ('excipient','preservative','active_ingredient') and NOISE.search(text):
            # Do not substitute a guessed clean ingredient name.
            item={**item,'category':'unresolved_section_text','note':'suspected_ocr_overlay_contamination','requires_review':True}
            contaminated.append(item)
        new.append(item)
    for sec in doc.get('sections',[]):
        if sec['kind']=='contact_information' and sec.get('body'):
            new.append(v5.ev('contact_information',sec['text'],sec['body'],method='explicit_contact_section',status='unverified'))
    result['fields']=new
    # Preserve legacy candidates independently; V6 only adds strict geometric proposals.
    result['ingredient_amount_relations_v6']=[]
    for p in doc.get('v6_ingredient_amount_proposals',[]):
        result['ingredient_amount_relations_v6'].append({
            'ingredient_text':p['ingredient_text_candidate'],'amount_text':p['amount_text'],
            'amount_basis':None,'category':p['category'],
            'ingredient_field_ids':p['ingredient_field_ids'],
            'amount_field_ids':p['amount_field_ids'],
            'evidence':p['evidence'],'method':p['method'],
            'verification':'unverified','requires_review':True,
            'medical_dosage':False})
    result['contamination_review']=doc.get('contamination_flags',[])
    result['handoff']['db_lookup_performed']=False
    result['handoff']['driving_risk_assessed']=False
    result['notes']=['원본 OCR과 제안값을 구분','연결된 성분-함량은 승인 전 미검증','혼입 의심 문자열은 자동 보정하지 않음']
    return result

def main():
    ap=argparse.ArgumentParser()
    g=ap.add_mutually_exclusive_group();g.add_argument('--all',action='store_true');g.add_argument('--limit',type=int);g.add_argument('--file',type=Path)
    ap.add_argument('--source-dir',type=Path,default=ROOT/'results'/'reconstructed_v6');ap.add_argument('--out-dir',type=Path,default=ROOT/'results'/'semantic_v6')
    ap.add_argument('--eval-dir',type=Path,default=ROOT/'results'/'evaluation');ap.add_argument('--overwrite',action='store_true')
    a=ap.parse_args();files=([a.file if a.file.is_absolute() else ROOT/a.file] if a.file else sorted(a.source_dir.glob('*_reconstructed.json')))
    if not a.all and not a.file:files=files[:a.limit if a.limit is not None else 10]
    a.out_dir.mkdir(parents=True,exist_ok=True);a.eval_dir.mkdir(parents=True,exist_ok=True)
    stats=Counter();review=[];relations=[]
    for src in files:
        dst=a.out_dir/(src.stem.removesuffix('_reconstructed')+'_semantic.json')
        try:
            if dst.exists() and not a.overwrite:d=json.loads(dst.read_text(encoding='utf-8'));stats['reused']+=1
            else:d=parse_one(json.loads(src.read_text(encoding='utf-8-sig')));dst.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8');stats['processed']+=1
            for e in d['fields']:
                stats[e['category']]+=1
                review.append({'file':src.name,'category':e['category'],'text':e['text'],'verification':e.get('verification'),'field_ids':'|'.join(e.get('field_ids',[])),'requires_review':e.get('requires_review',False)})
            for p in d.get('ingredient_amount_relations_v6',[]):relations.append({'file':src.name,'ingredient':p['ingredient_text'],'amount':p['amount_text'],'status':p['verification'],'requires_review':p['requires_review'],'source_ids':'|'.join(p['ingredient_field_ids']+p['amount_field_ids'])})
            stats['strict_relations']+=len(d.get('ingredient_amount_relations_v6',[]))
            stats['contamination_review']+=len(d.get('contamination_review',[]))
        except Exception as e:stats['errors']+=1;print('[ERROR]',src.name,e)
    for fn,cols,rows in [('ocr_semantic_v6_review.csv',['file','category','text','verification','field_ids','requires_review'],review),('ocr_semantic_v6_relations.csv',['file','ingredient','amount','status','requires_review','source_ids'],relations)]:
        with (a.eval_dir/fn).open('w',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
    (a.eval_dir/'ocr_semantic_v6_summary.json').write_text(json.dumps({'selected':len(files),'statistics':dict(stats)},ensure_ascii=False,indent=2),encoding='utf-8')
    print('의미 V6:',dict(stats))
if __name__=='__main__':main()
