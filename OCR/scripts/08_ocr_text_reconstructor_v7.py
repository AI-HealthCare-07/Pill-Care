"""CLOVA OCR -> language/relative-layout relation proposals (V7).

Keep 08_ocr_text_reconstructor_v5.py and _v6.py alongside this file.
This module never uses AI-Hub label content or fixed pixel anchors.
All proposals are unverified; original OCR evidence is preserved.
"""
from pathlib import Path
from collections import Counter, defaultdict
import argparse, csv, importlib.util, json, re, statistics

ROOT = Path(__file__).resolve().parents[1]
def load_module(filename, name):
    path = Path(__file__).with_name(filename)
    if not path.is_file():
        raise SystemExit(f'필수 기존 스크립트가 없습니다: {path}')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

v6 = load_module('08_ocr_text_reconstructor_v6.py', 'ocr_recon_v6')
AMOUNT = re.compile(r'^\s*\d+(?:[.,]\d+)?\s*(?:mg|㎎|g|μg|㎍|mcg|mL|ml|%)\s*$', re.I)
BASE = re.compile(r'(?:이\s*약\s*)?\d+(?:[.,]\d+)?\s*(?:정|mL|ml|g)\s*중', re.I)
ACTIVE = re.compile(r'(?:유효\s*성분|주\s*성분)')
PRESERVE = re.compile(r'(?:첨가제\s*\(\s*보존제\s*\)|보존제)')
EXCIPIENT = re.compile(r'(?:기타\s*첨가제|첨가제\s*\([^)]*\)|첨가제)')
STOP = re.compile(r'(?:성\s*상|효능\s*[·ㆍ.\-]?\s*효과|용법\s*[·ㆍ.\-]?\s*용량|사용상의?\s*주의|저장\s*방법|제조\s*(?:번호|자|원)|사용\s*기한|유효\s*기한|고객\s*센터|품질검사)')
NOISE = re.compile(r'(?:품질검사|\b(?:LOT|EXP|GTIN|RFID|S/N)\b|[日]{2,}|[가-힣][A-Z]{2,}|\b[A-Z0-9]{7,}\b)', re.I)
UNIT_QUAL = re.compile(r'^\(?\s*(?:KP|USP|EP|별규|K\.P\.|U\.S\.P\.)\s*\)?$', re.I)
NAME = re.compile(r'[가-힣A-Za-z]{2,}')

def center(b): return b['y'] + b['h']/2

def detect_kind(text):
    if ACTIVE.search(text): return 'active_ingredient'
    if PRESERVE.search(text): return 'preservative'
    if EXCIPIENT.search(text): return 'excipient'
    return None

def strip_label(text):
    s = re.sub(r'^(?:[·•\-]\s*)?(?:유효\s*성분|주\s*성분|기타\s*첨가제|첨가제\s*\(\s*보존제\s*\)|첨가제)\s*[:：]?', '', text).strip()
    s = re.sub(r'\((?:USP|KP|EP|별규)\)', '', s, flags=re.I)
    return s.strip(' :：,·-')

def relations_from_raw(doc):
    """One printed ingredient row -> one printed amount token.

    Use relative *within-image* vertical alignment and explicit headings;
    do not hardcode crop, image dimensions, medicine names, or x/y values.
    """
    proposals=[]; diagnostics=[]
    pages=defaultdict(list)
    for f in doc['raw_fields']:
        if f.get('bbox') and str(f.get('text','')).strip(): pages[f['page']].append(f)
    for page, fields in pages.items():
        fields.sort(key=lambda f:(center(f['bbox']),f['bbox']['x']))
        h0=statistics.median(f['bbox']['h'] for f in fields if f['bbox']['h']>0) if fields else 1
        # composition headings and document section boundaries; all dynamic
        headings=[]
        for f in fields:
            t=f['text'];kind=detect_kind(t)
            if kind or STOP.search(t):
                headings.append((center(f['bbox']),kind or 'stop',f['id']))
        headings.sort()
        for amt in fields:
            text=amt['text'].strip(); b=amt['bbox']
            if not AMOUNT.fullmatch(text):continue
            cy=center(b)
            prior=[k for y,k,_ in headings if y <= cy+min(h0*.35,b['h']*.35)]
            category=prior[-1] if prior else None
            # Require explicit earlier ingredient/preservative heading; an excipient
            # amount is not assumed to be an active ingredient.
            if category not in ('active_ingredient','preservative'):
                continue
            candidates=[]
            for f in fields:
                if f['id']==amt['id']:continue
                fb=f['bbox']; t=f['text'].strip()
                if not NAME.search(t) or AMOUNT.fullmatch(t) or BASE.search(t):continue
                if UNIT_QUAL.fullmatch(t) or STOP.search(t) or NOISE.search(t):continue
                # Require this text to be left of the amount, same printed row.
                if fb['x']+fb['w'] > b['x']+max(2,.08*b['h']):continue
                tolerance=.60*max(fb['h'],b['h'])
                dy=abs(center(fb)-cy)
                if dy>tolerance:continue
                tx=strip_label(t)
                if not tx or not NAME.search(tx):continue
                # Reject heading by itself; permit heading + ingredient on same fragment.
                if detect_kind(t) and not tx:continue
                # Name should not be excessively distant relative to character height.
                gap=max(0,b['x']-fb['x']-fb['w'])
                score=dy/max(1,tolerance)+.18*gap/max(h0*16,1)
                candidates.append((score,fb['x'],f,tx))
            if not candidates:continue
            candidates.sort(key=lambda x:(x[0],-x[1]))
            best=candidates[0]
            # Multiple ingredient-looking phrases can sit on same row, e.g. headings.
            # Accept only nearest candidate with sufficient margin; otherwise review.
            others=[c for c in candidates[1:] if c[2]['id']!=best[2]['id']]
            ambiguous=bool(others and abs(others[0][0]-best[0])<.12)
            f=best[2]
            # Do not split compound names on spaces; comma-separated names are ambiguous.
            normalized=best[3]
            if ',' in normalized or '，' in normalized: ambiguous=True
            flags=[]
            if ambiguous:flags.append('competing_or_multiple_names')
            if NOISE.search(normalized):flags.append('suspected_overlay')
            if len(normalized)>70:flags.append('long_name_candidate')
            proposals.append({
                'page':page,'category':category,'ingredient_text_candidate':normalized,
                'amount_text':text,'ingredient_field_ids':[f['id']],
                'amount_field_ids':[amt['id']],
                'basis_text':next((x['text'] for x in fields if BASE.search(x['text']) and center(x['bbox'])<cy),None),
                'evidence':{'relative_vertical_delta':round(abs(center(fb)-cy)/max(fb['h'],b['h'],1),3),
                            'same_printed_row':True,'name_bbox':fb,'amount_bbox':b},
                'method':'relative_row_and_composition_heading',
                'verification':'unverified','requires_review':True,
                'review_reasons':flags,
            })
        # Conservative contamination evidence at the raw field level
        for f in fields:
            if NOISE.search(f['text']) and not detect_kind(f['text']):
                diagnostics.append({'page':page,'field_id':f['id'],'text':f['text'],'reason':'non_medical_or_overprinted_token'})
    return proposals, diagnostics

def parse(path):
    doc=v6.parse(path)
    row_rel, flags=relations_from_raw(doc)
    doc['schema_version']='ocr-reconstruction-v7'
    doc['v7_ingredient_amount_proposals']=row_rel
    doc['v7_raw_noise_review']=flags
    doc.setdefault('notes',[]).append('V7: 절대좌표/정답라벨/의약품DB 미사용; 상대 행 관계와 문맥 기반 후보만 생성')
    return doc

def main():
    ap=argparse.ArgumentParser()
    g=ap.add_mutually_exclusive_group();g.add_argument('--all',action='store_true');g.add_argument('--limit',type=int);g.add_argument('--file',type=Path)
    ap.add_argument('--source-dir',type=Path,default=ROOT/'results'/'clova_raw')
    ap.add_argument('--out-dir',type=Path,default=ROOT/'results'/'reconstructed_v7')
    ap.add_argument('--eval-dir',type=Path,default=ROOT/'results'/'evaluation')
    ap.add_argument('--overwrite',action='store_true')
    a=ap.parse_args(); files=([a.file if a.file.is_absolute() else ROOT/a.file] if a.file else sorted(a.source_dir.glob('*_ocr.json')))
    if not a.all and not a.file:files=files[:a.limit if a.limit is not None else 10]
    a.out_dir.mkdir(parents=True,exist_ok=True);a.eval_dir.mkdir(parents=True,exist_ok=True)
    stats=Counter(); rows=[]
    for path in files:
        dest=a.out_dir/(path.stem.removesuffix('_ocr')+'_reconstructed.json')
        try:
            if dest.exists() and not a.overwrite: d=json.loads(dest.read_text(encoding='utf-8'));stats['reused']+=1
            else:d=parse(path);dest.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8');stats['processed']+=1
            stats['fields']+=len(d.get('raw_fields',[]));stats['v7_relations']+=len(d.get('v7_ingredient_amount_proposals',[]));stats['noise_flags']+=len(d.get('v7_raw_noise_review',[]))
            for r in d.get('v7_ingredient_amount_proposals',[]):
                rows.append({'file':path.stem.removesuffix('_ocr'),'category':r['category'],'ingredient':r['ingredient_text_candidate'],'amount':r['amount_text'],'review_reasons':'|'.join(r['review_reasons']),'ingredient_ids':'|'.join(r['ingredient_field_ids']),'amount_ids':'|'.join(r['amount_field_ids'])})
        except Exception as exc:stats['errors']+=1;print('[오류]',path,exc)
    with (a.eval_dir/'ocr_reconstruction_v7_relations.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['file','category','ingredient','amount','review_reasons','ingredient_ids','amount_ids']);w.writeheader();w.writerows(rows)
    (a.eval_dir/'ocr_reconstruction_v7_summary.json').write_text(json.dumps({'selected':len(files),'statistics':dict(stats)},ensure_ascii=False,indent=2),encoding='utf-8')
    print('OCR 재구성 V7:',dict(stats))
if __name__=='__main__':main()
