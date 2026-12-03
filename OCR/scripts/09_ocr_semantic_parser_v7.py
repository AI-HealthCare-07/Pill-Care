"""V7 semantic handoff: one OCR ingredient / amount per relation candidate.
Requires 09_ocr_semantic_parser_v6.py and _v5.py in the same scripts directory.
Never infer drug identity, clinical dosage or driving safety.
"""
from pathlib import Path
from collections import Counter
import argparse, csv, importlib.util, json, re
ROOT=Path(__file__).resolve().parents[1]

def load_module(filename, name):
    path=Path(__file__).with_name(filename)
    if not path.is_file():raise SystemExit(f'필수 기존 스크립트가 없습니다: {path}')
    sp=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
v6=load_module('09_ocr_semantic_parser_v6.py','ocr_semantic_v6')
NOISE=re.compile(r'(?:품질검사|[日]{2,}|[가-힣][A-Z]{2,}|\b(?:LOT|EXP|GTIN|RFID)\b)',re.I)
NOT_PRODUCT=re.compile(r'(?:부작용|피해구제|고객만족|고객센터|문의|사용기한|제조번호|첨부문서|제품정보|식품의약품안전처)',re.I)


def parse_one(doc):
    result=v6.parse_one(doc)
    result['schema_version']='ocr-semantic-v7'
    # Avoid conflating a broad V6 composition group with a single medication amount.
    # Only V7 one-row proposals are shown as structured ingredient-amount candidates.
    strict=[]
    for r in doc.get('v7_ingredient_amount_proposals',[]):
        name=r['ingredient_text_candidate']; flags=list(r.get('review_reasons',[]))
        if NOISE.search(name):flags.append('suspected_ocr_contamination')
        strict.append({
            'ingredient_name_raw':name,'amount_raw':r['amount_text'],
            'ingredient_type':r['category'],'basis_raw':r.get('basis_text'),
            'source_field_ids':list(dict.fromkeys(r['ingredient_field_ids']+r['amount_field_ids'])),
            'ingredient_field_ids':r['ingredient_field_ids'],'amount_field_ids':r['amount_field_ids'],
            'method':r['method'],'evidence':r['evidence'],
            'verification':'unverified','requires_review':True,
            'review_reasons':list(dict.fromkeys(flags)),
            'patient_dosage':False
        })
    result['ingredient_amount_relations_v7']=strict
    result['ingredient_amount_relations_v6_diagnostic_only']=result.pop('ingredient_amount_relations_v6',[])
    result['raw_noise_review_v7']=doc.get('v7_raw_noise_review',[])
    filtered=[]
    for row in result['fields']:
        if row.get('category')=='product_name_candidate' and NOT_PRODUCT.search(row.get('text','')):
            row={**row,'category':'other_information','requires_review':True,'note':'excluded_non_product_language'}
        if row.get('category') in ('active_ingredient','excipient','preservative') and NOISE.search(row.get('text','')):
            row={**row,'category':'unresolved_section_text','requires_review':True,'note':'suspected_mixed_ocr_content'}
        filtered.append(row)
    result['fields']=filtered
    result['handoff']['db_lookup_performed']=False
    result['handoff']['driving_risk_assessed']=False
    result['handoff']['requires_user_confirmation']=True
    result['notes'].append('V7: 신뢰 검증 전 성분-함량 관계는 모두 가설; 라벨/DB 조회 없음')
    return result

def main():
    p=argparse.ArgumentParser()
    g=p.add_mutually_exclusive_group();g.add_argument('--all',action='store_true');g.add_argument('--limit',type=int);g.add_argument('--file',type=Path)
    p.add_argument('--source-dir',type=Path,default=ROOT/'results'/'reconstructed_v7')
    p.add_argument('--out-dir',type=Path,default=ROOT/'results'/'semantic_v7')
    p.add_argument('--eval-dir',type=Path,default=ROOT/'results'/'evaluation')
    p.add_argument('--overwrite',action='store_true')
    a=p.parse_args();paths=([a.file if a.file.is_absolute() else ROOT/a.file] if a.file else sorted(a.source_dir.glob('*_reconstructed.json')))
    if not a.all and not a.file:paths=paths[:a.limit if a.limit is not None else 10]
    a.out_dir.mkdir(parents=True,exist_ok=True);a.eval_dir.mkdir(parents=True,exist_ok=True)
    stats=Counter();rows=[]
    for src in paths:
        dest=a.out_dir/(src.stem.removesuffix('_reconstructed')+'_semantic.json')
        try:
            if dest.exists() and not a.overwrite:d=json.loads(dest.read_text(encoding='utf-8'));stats['reused']+=1
            else:d=parse_one(json.loads(src.read_text(encoding='utf-8-sig')));dest.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8');stats['processed']+=1
            stats['one_to_one_candidate_relations']+=len(d.get('ingredient_amount_relations_v7',[]))
            for r in d.get('ingredient_amount_relations_v7',[]):
                rows.append({'file':src.stem.removesuffix('_reconstructed'),'ingredient_type':r['ingredient_type'],'ingredient':r['ingredient_name_raw'],'amount':r['amount_raw'], 'basis':r['basis_raw'] or '','status':r['verification'], 'review_reasons':'|'.join(r['review_reasons']), 'source_field_ids':'|'.join(r['source_field_ids'])})
        except Exception as exc:stats['errors']+=1;print('[오류]',src.name,exc)
    with (a.eval_dir/'ocr_semantic_v7_relations.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['file','ingredient_type','ingredient','amount','basis','status','review_reasons','source_field_ids']);w.writeheader();w.writerows(rows)
    (a.eval_dir/'ocr_semantic_v7_summary.json').write_text(json.dumps({'selected':len(paths),'statistics':dict(stats)},ensure_ascii=False,indent=2),encoding='utf-8')
    print('OCR 의미분류 V7:',dict(stats))
if __name__=='__main__':main()
