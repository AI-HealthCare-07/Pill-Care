"""Layout-aware reconstructed OCR -> conservative semantic fields.
No drug-name database and no invented medicine facts.
Usage: python scripts/09_ocr_semantic_parser_v2.py --all
"""
from __future__ import annotations
import argparse,csv,json,re
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'results'/'reconstructed_v5'
OUT=ROOT/'results'/'semantic_v5'
EVAL=ROOT/'results'/'evaluation'

AMOUNT=re.compile(r'(?<![\dA-Za-z])\d+(?:[.,]\d+)?\s*(?:mg|㎎|mcg|㎍|μg|µg|mL|ml|g|IU|%|밀리그램)(?![A-Za-z])',re.I)
BASE=re.compile(r'(?:이\s*약\s*)?(\d+(?:[.,]\d+)?\s*(?:mL|ml|g|정))\s*중',re.I)
REF=re.compile(r'첨부\s*문서\s*(?:참조|확인)|첨부문서를?\s*참조',re.I)
FORM=re.compile(r'(?:점안액|점안현탁액|필름코팅정|서방정|연질캡슐|캡슐|정|시럽|겔|크림|연고|로션|주사액)$')
EXCLUDE=re.compile(r'(?:제조|수입|제약|보관|사용기한|유효기한|보험코드|번호|RFID|GTIN|LOT|S/N|EXP|첨부문서|참조|성상|유효성분|기타첨가제|원료약품|효능|용법|용량|주의사항|사용하기|사용하지|사용하여|주의하|저장방법|포장단위|진료|보건복지부|성분|정제수|벤질알코올)',re.I)
COMPOSITION_SPLIT=re.compile(r'(?P<label>유효\s*성분|주\s*성분|첨가제\s*\(\s*보존제\s*\)|첨가제\s*\(\s*[^)]{1,24}\)|기타\s*첨가제|첨가제)\s*[:：]',re.I)
UNITS=re.compile(r'\([^)]*(?:KP|USP|EP|별규|K\.P\.|U\.S\.P\.)[^)]*\)',re.I)
DOTS=re.compile(r'[.·ㆍ\-]{3,}')

def compact(s):return re.sub(r'\s+','',str(s or '')).casefold()
def ev(kind,text,segs,**extra):
    ids=list(dict.fromkeys(x for s in segs for x in s.get('field_ids',[])))
    lids=list(dict.fromkeys(s.get('line_id') for s in segs if s.get('line_id')))
    verification=extra.pop('status','unverified')
    return {'category':kind,'text':text.strip(),'field_ids':ids,'line_ids':lids,'verification':verification,**extra}
def partition_composition(section):
    """Each explicitly labeled composition group; never infer clinical dosage."""
    segments=section.get('body',[])
    groups=[];cur=None
    for sg in segments:
        t=sg['text']
        matches=list(COMPOSITION_SPLIT.finditer(t))
        if not matches:
            if cur:cur['texts'].append(t);cur['segments'].append(sg)
            else:
                # An explicit heading was already removed by reconstruction.
                parent=section.get('kind')
                if parent in ('active_ingredient','preservative','excipient'):
                    cur={'kind':parent,'texts':[t],'segments':[sg]}
                else:
                    b=BASE.search(t)
                    if b:groups.append({'kind':'composition_basis','texts':[b.group(0)],'segments':[sg]})
            continue
        if matches[0].start()>0 and cur:
            cur['texts'].append(t[:matches[0].start()]);cur['segments'].append(sg)
        for i,m in enumerate(matches):
            if cur:groups.append(cur)
            label=compact(m.group('label'))
            kind=('active_ingredient' if label in ('유효성분','주성분') else
                  'preservative' if '보존제' in label else 'excipient')
            end=matches[i+1].start() if i+1<len(matches) else len(t)
            cur={'kind':kind,'texts':[t[m.end():end]],'segments':[sg]}
    if cur:groups.append(cur)
    return groups

def clean_composition_piece(s):
    s=UNITS.sub('',s)
    s=DOTS.sub(' ',s)
    s=AMOUNT.sub('',s)
    s=re.sub(r'\b(?:이\s*약\s*)?\d+(?:[.,]\d+)?\s*(?:mL|ml|g|정)\s*중\b','',s,flags=re.I)
    return re.sub(r'\s+',' ',s).strip(' \t:;•·-')

def composition_fields(sec):
    result=[]
    groups=partition_composition(sec)
    # On a line: 유효성분 : 피나스테리드 ... 1.00 mg
    # Only comma explicitly splits list items. Spaces are kept in one name.
    for group in groups:
        raw=' '.join(x for x in group['texts'] if x).strip()
        kind=group['kind']; segs=group['segments']
        if kind=='composition_basis':
            result.append(ev(kind,raw,segs,source_heading=sec['heading']))
            continue
        for m in AMOUNT.finditer(raw):
            result.append(ev('ingredient_amount_candidate',m.group(0),segs,relation_to=kind,
                             note='성분명과 함량의 연결은 검토 필요'))
        cleaned=clean_composition_piece(raw)
        for part in re.split(r'[,，]',cleaned):
            part=part.strip(' \t;:·-')
            if not part or len(part)<2 or part in ('및','중','분량','이약'):continue
            # E.g. line contains title for next region because the OCR missed its heading.
            if re.search(r'\[?\s*(?:성상|효능|용법|저장방법)\s*\]?',part):
                continue
            result.append(ev(kind,part,segs,source_heading=sec['heading'],
                             note='쉼표 기반 분할; 줄바꿈·공백은 성분명 분리 기준이 아님'))
    return result

def parse_one(doc):
    result=[];status=[]
    for sec in doc.get('sections',[]):
        kind=sec['kind'];body=sec.get('body',[])
        text=' '.join(x['text'] for x in body).strip()
        if kind in ('ingredient_section','active_ingredient','preservative','excipient'):
            result.extend(composition_fields(sec));continue
        if not text:continue
        if kind in ('efficacy','dosage','precautions','appearance') and REF.search(text):
            result.append(ev(kind,'첨부문서 참조',body,status='reference_only',source_heading=sec['heading']))
            status.append(kind)
            # If there are other statements mixed with reference, mark for review, do not delete them.
            remainder=re.sub(r'첨부\s*문서를?\s*참조(?:하십시오|하세요|합니다|하여\s*주십시오|바랍니다)?\.?','',text,flags=re.I).strip(' ;:.,')
            if remainder:result.append(ev('unresolved_section_text',remainder,body,source_heading=sec['heading']))
        else:
            result.append(ev(kind,text,body,source_heading=sec['heading']))
    # Explicitly no guess of product name using generic words on the back panel.
    # Product-name hypothesis only when short standalone visually prominent OCR line.
    sec_ids={fid for sec in doc.get('sections',[]) for b in sec.get('body',[]) for fid in b.get('field_ids',[])}
    candidate=[]
    for ln in doc.get('lines',[]):
        if any(fid in sec_ids for fid in ln['field_ids']):continue
        t=ln['text'].strip(' :[]【】')
        if not (3<=len(t)<=30) or EXCLUDE.search(t):continue
        if t in {'전문의약품','일반의약품','ANTIINFECTIVES','SANTEN','PHARMACEUTICAL','INNOVATIVE','K-INNO','점안액','현탁액','연고','크림','시럽','정제','필름코팅정','COMPANY'}:continue
        if t.startswith(('(', '（')) or t.endswith((')', '）')):continue
        if re.search(r'[,;]|(?:합니다|하십시오|이다|있다|합니다\.)$',t):continue
        if re.fullmatch(r'[0-9. %/\-]+',t):continue
        if not (re.fullmatch(r'[가-힣]{3,18}(?:\d+(?:[.]\d+)?%?)?',t) or re.fullmatch(r'[A-Z][A-Z0-9\-]{4,20}',t)):
            continue
        candidate.append(ev('product_name_candidate',t,[{'field_ids':ln['field_ids'],'line_id':ln['id']}],
                            method='conservative_visible_title'))
    # Strict candidates may be absent on box backs. Do not fill with ingredient names.
    # Recover standalone prominent OCR fragments when a larger line contains a name
    # next to a strength or decorative symbol. Never select section or ingredient text.
    existing={compact(x['text']) for x in candidate}
    heights=[f['bbox']['h'] for f in doc.get('raw_fields',[]) if f.get('bbox') and f['bbox']['h']>0]
    cutoff=sorted(heights)[int(0.72*(len(heights)-1))] if heights else float('inf')
    protected={fid for sec in doc.get('sections',[]) for b in sec.get('body',[]) for fid in b.get('field_ids',[])}
    for f in doc.get('raw_fields',[]):
        t=f['text'].strip(' :[]【】');box=f.get('bbox')
        if f['id'] in protected or not box or box['h']<cutoff:continue
        if not (re.fullmatch(r'[가-힣]{3,14}',t) or re.fullmatch(r'[A-Z][A-Z0-9-]{4,20}',t)):continue
        if t in {'전문의약품','일반의약품','ANTIINFECTIVES','SANTEN','PHARMACEUTICAL','INNOVATIVE','K-INNO','점안액','현탁액','연고','크림','시럽','정제','필름코팅정','COMPANY'}:continue
        if EXCLUDE.search(t) or compact(t) in existing:continue
        candidate.append(ev('product_name_candidate',t,[{'field_ids':[f['id']],'line_id':None}],
                            method='prominent_raw_field_unverified'))
        existing.add(compact(t))
    result.extend(candidate)
    categorized={fid for e in result for fid in e.get('field_ids',[])}
    unassigned=[{'line_id':x['id'],'text':x['text'],'field_ids':x['field_ids']} for x in doc.get('lines',[])
                if not set(x['field_ids'])&categorized]
    return {'schema_version':'ocr-semantic-v5','source_file':doc.get('source_file'),
            'document_type':{'value':'unknown','verified':False},'fields':result,
            'unassigned_lines':unassigned,'reference_only_sections':status,
            'raw_field_count':len(doc.get('raw_fields',[])),
            'handoff':{'db_lookup_performed':False,'driving_risk_assessed':False,
                       'requires_user_confirmation':True,'item_seq':None},
            'warning':'모든 항목은 이미지에 보이는 OCR 문구 기반 후보입니다. 복용 지시·약품명은 미확정.'}

# --- V3 semantics: conservative lists and independent safety statements ---
SAFETY_SENTENCE=re.compile(r'(?:어린이의\s*손|사용\s*기한이\s*지난|사용하지\s*마십시오|보관하십시오|복용하지\s*마십시오|사용하기\s*전에|첨부문서를?\s*보관)',re.I)
INDEPENDENT_NOTE=re.compile(r'(?:홈페이지|품목\s*허가|고객\s*만족|식품의약품안전처|www\.|https?://)',re.I)

def composition_fields(sec):
    out=[]
    for group in partition_composition(sec):
        raw=' '.join(x for x in group['texts'] if x).strip()
        kind=group['kind'];segs=group['segments']
        if kind=='composition_basis':
            out.append(ev(kind,raw,segs,source_heading=sec['heading']));continue
        for m in AMOUNT.finditer(raw):
            out.append(ev('ingredient_amount_candidate',m.group(0),segs,relation_to=kind,
                          note='정확한 성분-함량 대응은 별도 검증'))
        cleaned=clean_composition_piece(raw)
        # A hyphen starting another item is a list separator only if
        # it begins a new printed OCR line; hyphens within chemical names stay.
        for part in re.split(r'[,，]|\s+-\s+(?=[가-힣])',cleaned):
            part=part.strip(' \t;:·-')
            if not part or len(part)<2 or part in ('및','중','분량','이약'):continue
            if re.search(r'(?:제조번호|사용기한|효능|용법|저장방법|성상)',part):
                out.append(ev('unresolved_section_text',part,segs,note='섹션 혼입 가능'))
                continue
            out.append(ev(kind,part,segs,source_heading=sec['heading'],
                          note='원문 쉼표 기준 분할; 공백은 성분명 경계로 간주하지 않음'))
    return out

def parse_one(doc):
    fields=[];reference=[]
    protected=set()
    for sec in doc.get('sections',[]):
        kind=sec['kind'];body=sec.get('body',[])
        for x in body:protected.update(x.get('field_ids',[]))
        txt=' '.join(x['text'] for x in body).strip()
        if kind in ('ingredient_section','active_ingredient','preservative','excipient'):
            fields.extend(composition_fields(sec));continue
        if not txt:continue
        if kind in ('efficacy','dosage','precautions','appearance') and REF.search(txt):
            fields.append(ev(kind,'첨부문서 참조',body,status='reference_only',source_heading=sec['heading']))
            reference.append(kind)
            rem=re.sub(r'첨부\s*문서를?\s*(?:참조|확인)(?:하십시오|하세요|합니다|하여\s*주십시오|바랍니다)?\.?','',txt,flags=re.I).strip(' ,;:.■')
            if rem:fields.append(ev('unresolved_section_text',rem,body,source_heading=sec['heading']))
        else:fields.append(ev(kind,txt,body,source_heading=sec['heading']))
    # Safety sentences not covered by any heading should not be absorbed into
    # the preceding '포장단위' or '제조번호' section.
    for x in doc.get('outside_segments',[]):
        txt=x.get('text','').strip()
        if SAFETY_SENTENCE.search(txt):
            fields.append(ev('precautions',txt,[x],method='independent_safety_sentence'))
        elif INDEPENDENT_NOTE.search(txt):
            fields.append(ev('other_information',txt,[x],method='outside_heading'))
    # Only propose product names from high-contrast, standalone, non-section text.
    # Avoid manufacturing, ingredients, and explanatory / mandatory statements.
    excluded=re.compile(r'(?:제조|수입|제약|보관|사용기한|유효기한|보험코드|번호|RFID|GTIN|LOT|S/N|EXP|첨부문서|참조|성상|유효성분|첨가제|원료약품|효능|용법|용량|주의사항|사용하기|사용하지|주의하|저장방법|포장단위|진료|보건복지부|정제수|성분|연구|의뢰|어린이|홈페이지|골다공증치료제)',re.I)
    generic={'전문의약품','일반의약품','ANTIINFECTIVES','SANTEN','PHARMACEUTICAL','INNOVATIVE','K-INNO','COMPANY','점안액','현탁액','연고','크림','시럽','정제','필름코팅정'}
    seen=set()
    for ln in doc.get('lines',[]):
        if any(fid in protected for fid in ln.get('field_ids',[])):continue
        t=ln.get('text','').strip(' :[]【】■·')
        if not(3<=len(t)<=30) or t in generic or excluded.search(t):continue
        if re.search(r'[,;:/()\[\]]|(?:합니다|하십시오|이다|있다)$',t):continue
        if not (re.fullmatch(r'[가-힣]{3,18}(?:\d+(?:\.\d+)?%?)?',t) or re.fullmatch(r'[A-Z][A-Z0-9-]{4,20}',t)):continue
        key=compact(t)
        if key not in seen:
            fields.append(ev('product_name_candidate',t,[{'field_ids':ln['field_ids'],'line_id':ln['id']}],
                             method='standalone_visual_candidate'))
            seen.add(key)
    # A brand name can be one prominent OCR fragment within a decorated line
    # (e.g. "산 텐 히아레인 R 0.1"). Keep it a tentative candidate.
    heights=sorted([f['bbox']['h'] for f in doc.get('raw_fields',[])
                    if f.get('bbox') and f['bbox']['h']>0])
    threshold=heights[int(.72*(len(heights)-1))] if heights else float('inf')
    for f in doc.get('raw_fields',[]):
        name=f.get('text','').strip(' :[]【】■·');bbox=f.get('bbox')
        if not bbox or bbox['h']<threshold or f['id'] in protected:continue
        if not (re.fullmatch(r'[가-힣]{3,16}',name) or re.fullmatch(r'[A-Z][A-Z0-9-]{4,20}',name)):continue
        if name in generic or excluded.search(name) or compact(name) in seen:continue
        fields.append(ev('product_name_candidate',name,
                         [{'field_ids':[f['id']],'line_id':None}],
                         method='prominent_fragment_unverified'))
        seen.add(compact(name))
    categorized={fid for e in fields for fid in e.get('field_ids',[])}
    return {'schema_version':'ocr-semantic-v5','source_file':doc.get('source_file'),
            'document_type':{'value':'unknown','verified':False},'fields':fields,
            'unassigned_lines':[{'line_id':ln['id'],'text':ln['text'],'field_ids':ln['field_ids']}
                for ln in doc.get('lines',[]) if not any(i in categorized for i in ln['field_ids'])],
            'reference_only_sections':list(dict.fromkeys(reference)),
            'raw_field_count':len(doc.get('raw_fields',[])),
            'handoff':{'db_lookup_performed':False,'driving_risk_assessed':False,
                       'requires_user_confirmation':True,'item_seq':None},
            'warning':'OCR 기반 미검증 후보. 성분·함량·복용지시는 직접 검증 전 확정 금지.'}


# --- V4: composition amount linkage and contamination checks ---
_AMOUNT_LINK_RE = re.compile(r'(\d+(?:\.\d+)?\s*(?:mg|g|μg|㎍|mL|ml|%))\b',re.I)
_STICKER_VALUE_RE = re.compile(r'(?:제조\s*번호|사용\s*기한|\b(?:LOT|EXP)\b|\b\d{4}[.\-]\d{2}[.\-]\d{2}\b|\b[A-Z]{2,6}\d{3,}[A-Z0-9]*\b)',re.I)
_BAD_NAME_RE = re.compile(r'(?:신고사항|홈페이지|식품의약품|온라인|사용상의|참조하세요|성분|함량|제조|효능|용법|정제수|첨가제|성상|사용기한|저장방법)',re.I)
_V3_parse_one=parse_one

def parse_one(doc):
    result=_V3_parse_one(doc)
    result['schema_version']='ocr-semantic-v5'
    all_fields=result['fields']
    retained=[];removed=[]
    for entry in all_fields:
        val=entry.get('text','')
        if entry['category']=='product_name_candidate' and (_BAD_NAME_RE.search(val) or re.search(r'(?:합니다|하세요|십시오|되었습니다)$',val)):
            removed.append(entry);continue
        if entry['category'] in ('active_ingredient','excipient','preservative') and _STICKER_VALUE_RE.search(val):
            # Suppress this contaminated candidate; preserve original as unresolved.
            entry={**entry,'category':'unresolved_section_text','note':'possible_manufacturing_contamination'}
        retained.append(entry)
    # Link numerical amount to the nearest ingredient if the two belong to the
    # same OCR line or composition section. Never fill in inferred amounts.
    relations=[]
    for e in retained:
        if e['category'] not in ('active_ingredient','preservative'):continue
        lines=set(e.get('line_ids',[]));fids=set(e.get('field_ids',[]))
        for amount in retained:
            if amount['category']!='ingredient_amount_candidate':continue
            if lines.intersection(amount.get('line_ids',[])) or fids.intersection(amount.get('field_ids',[])):
                relations.append({'ingredient_text':e['text'],'amount_text':amount['text'],
                                  'field_ids':list(dict.fromkeys(e.get('field_ids',[])+amount.get('field_ids',[]))),
                                  'verification':'unverified','rule':'shared_ocr_line_or_section'})
    result['fields']=retained
    result['ingredient_amount_relations']=relations
    result['filtered_product_candidates']=removed
    result['handoff']['requires_user_confirmation']=True
    return result

def main():
    p=argparse.ArgumentParser()
    g=p.add_mutually_exclusive_group();g.add_argument('--all',action='store_true');g.add_argument('--limit',type=int);g.add_argument('--file',type=Path)
    p.add_argument('--source-dir',type=Path,default=SOURCE);p.add_argument('--out-dir',type=Path,default=OUT)
    p.add_argument('--eval-dir',type=Path,default=EVAL);p.add_argument('--overwrite',action='store_true')
    a=p.parse_args();files=([a.file if a.file.is_absolute() else ROOT/a.file] if a.file else sorted(a.source_dir.glob('*_reconstructed.json')))
    if not a.all and not a.file:files=files[:a.limit if a.limit is not None else 10]
    a.out_dir.mkdir(parents=True,exist_ok=True);a.eval_dir.mkdir(parents=True,exist_ok=True)
    stats=Counter();rows=[]
    for src in files:
        dest=a.out_dir/(src.stem.removesuffix('_reconstructed')+'_semantic.json')
        try:
            if dest.exists() and not a.overwrite:d=json.loads(dest.read_text(encoding='utf-8'));stats['reused']+=1
            else:
                d=parse_one(json.loads(src.read_text(encoding='utf-8-sig')))
                dest.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8');stats['processed']+=1
            for e in d['fields']:
                stats[e['category']]+=1
                rows.append({'file':src.name,'category':e['category'],'text':e['text'],
                             'field_ids':'|'.join(e['field_ids']),'line_ids':'|'.join(e['line_ids']),
                             'verification':e['verification']})
        except Exception as e:stats['errors']+=1;print('[ERROR]',src.name,str(e))
    with (a.eval_dir/'ocr_semantic_v5_review.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=['file','category','text','field_ids','line_ids','verification']);w.writeheader();w.writerows(rows)
    (a.eval_dir/'ocr_semantic_v5_summary.json').write_text(json.dumps({'selected':len(files),'statistics':dict(stats)},ensure_ascii=False,indent=2),encoding='utf-8')
    print('의미 분류 V5:',dict(stats))

# V5: relation proposals from geometry; keep candidate + evidence and never
# promote them to a confirmed dose / product match.
_v4_parse_one = parse_one
_V5_CONTACT = re.compile(r'(?:부작용\s*보고|피해구제\s*신청|고객\s*만족|고객센터|소비자\s*상담)', re.I)
_V5_STICKER = re.compile(r'(?:품질검사|\d{4}[.\-]\d{2}[.\-]\d{2}|\b[A-Z]{3,}\d{3,})',re.I)

def parse_one(doc):
    result=_v4_parse_one(doc)
    result['schema_version']='ocr-semantic-v5'
    confirmed=[]
    for entry in result['fields']:
        if entry['category']=='manufacturer' and _V5_CONTACT.search(entry.get('text','')):
            entry={**entry,'category':'unresolved_section_text','note':'customer_service_or_reporting_text'}
        if entry['category'] in ('active_ingredient','excipient','preservative') and _V5_STICKER.search(entry.get('text','')):
            entry={**entry,'category':'unresolved_section_text','note':'possible_text_contamination'}
        confirmed.append(entry)
    result['fields']=confirmed
    # Preserve both original raw OCR evidence and proposed geometry relation.
    relations=[]
    for proposal in doc.get('ingredient_amount_alignment_proposals',[]):
        relations.append({**proposal,'verified':False,'requires_review':True})
    # V4 generated possible same-line relationships; they are also unverified.
    for rel in result.get('ingredient_amount_relations',[]):
        relations.append({**rel,'verified':False,'requires_review':True,'method':rel.get('rule','same_line')})
    result['ingredient_amount_relations']=relations
    result['handoff']['db_lookup_performed']=False
    result['handoff']['driving_risk_assessed']=False
    result['handoff']['requires_user_confirmation']=True
    result['notes']=['함량 관계는 좌표/문맥 기반 후보이며 의학적 복용량 아님',
                     '제조 및 고객센터 텍스트와 의약품 성분정보는 구분하여 검토 필요']
    return result

if __name__=='__main__':main()
