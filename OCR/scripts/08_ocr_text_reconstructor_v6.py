"""V6 OCR reading-order repair, evidence-based ingredient/amount proposals.
Requires 08_ocr_text_reconstructor_v5.py in the same scripts directory.
No API calls; no medical knowledge inferred.
"""
from pathlib import Path
import argparse, csv, importlib.util, json, re, statistics
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
BASE=Path(__file__).with_name('08_ocr_text_reconstructor_v5.py')
if not BASE.exists():
    raise SystemExit(f'V5 기반 파일이 없습니다: {BASE}')
spec=importlib.util.spec_from_file_location('ocr_recon_v5',BASE)
v5=importlib.util.module_from_spec(spec);spec.loader.exec_module(v5)
AMOUNT=re.compile(r'^\s*(\d+(?:\.\d+)?)\s*(mg|㎎|g|μg|㎍|mL|ml|%)\s*$',re.I)
CONTACT=re.compile(r'부작용\s*보고|피해\s*구제|고객\s*만족|고객\s*센터|소비자\s*상담|문의\s*전화|1644-\d+|1588-\d+',re.I)
CONTAM=re.compile(r'품질검사|[日]{2,}|[가-힣][A-Z]{2,}|\b[A-Z0-9]{7,}\b')

def cy(b): return b['y']+b['h']/2

def relation_proposals(doc):
    """Link exact printed amount to composition heading's ingredient by geometry.
    Proposal only, no alteration of raw OCR / no medical assertion.
    """
    lines=doc['lines']; raw={f['id']:f for f in doc['raw_fields']}
    eligible=[]
    for sec in doc['sections']:
        if sec['kind'] not in ('active_ingredient','preservative'):continue
        heading=next((ln for ln in lines if ln['id']==sec.get('heading_line_id')),None)
        members=[ln for ln in lines if any(ln['id']==p.get('line_id') for p in sec.get('body',[]))]
        bodies=[ln for ln in members if ln.get('bbox')]
        if not bodies:continue
        src=' '.join(p.get('text','') for p in sec.get('body',[]))
        # Avoid treating heading or amount itself as name.
        name=re.sub(r'\b\d+(?:\.\d+)?\s*(?:mg|㎎|g|μg|㎍|mL|ml|%)\b','',src,flags=re.I)
        name=re.sub(r'\([^)]*(?:USP|KP|EP|별규)[^)]*\)','',name,flags=re.I)
        name=re.sub(r'[.·…\-]{3,}',' ',name).strip(' \t\n:.,·-')
        if not re.search(r'[가-힣A-Za-z]{2,}',name):continue
        anchor=heading or bodies[0]
        b=bodies[0]['bbox'];line_y=cy(b)
        # Exclude large vertically distant sections / manufacturer.
        h=max(10,b['h'])
        eligible.append((sec,name,anchor,b,line_y,h))
    proposals=[]; seen=set()
    for ln in lines:
        m=AMOUNT.fullmatch(ln['text'])
        if not m or not ln.get('bbox'):continue
        b=ln['bbox']; candidates=[]
        for sec,name,anchor,ab,ay,ah in eligible:
            if sec['page']!=ln['page']:continue
            # A token may cross the detected column cut (column=-1); allow
            # only if within the exact same horizontal text line.
            delta=abs(cy(b)-ay)
            tol=max(ah,b['h'])*0.85
            if delta>tol:continue
            # Amount should normally be to right of ingredient label.
            if b['x'] < ab['x']-max(25,ah):continue
            # Reject huge geometric jumps unless row is clearly matched.
            gap=b['x']-(ab['x']+ab['w'])
            if gap>max(600,18*ah) or gap < -max(100,3*ah):continue
            # Keep other column names separate: only linked composition section.
            score=delta/max(tol,1)+max(0,gap)/max(120,12*ah)
            candidates.append((score,sec,name,anchor))
        candidates.sort(key=lambda v:v[0])
        if not candidates:continue
        score,sec,name,anchor=candidates[0]
        if len(candidates)>1 and candidates[1][0]-score<.18:continue
        key=(sec['page'],sec['heading_line_id'],ln['id'])
        if key in seen:continue
        seen.add(key)
        proposals.append({'ingredient_text_candidate':name,'amount_text':ln['text'],
                          'category':sec['kind'],'page':ln['page'],
                          'ingredient_heading_line_id':sec['heading_line_id'],
                          'amount_line_id':ln['id'],
                          'ingredient_field_ids':list(dict.fromkeys(fid for p in sec['body'] if not AMOUNT.fullmatch(p.get('text','').strip()) for fid in p.get('field_ids',[]))),
                          'amount_field_ids':ln['field_ids'],
                          'method':'same_visual_baseline_of_composition_section',
                          'evidence':{'vertical_center_delta':round(abs(cy(b)-ay),2),
                                      'amount_column':ln.get('column'),
                                      'section_column':sec['column']},
                          'verified':False,'requires_review':True})
    return proposals

def annotate_contamination(doc):
    # Surface suspect OCR fragments; do not silently delete uncertain text.
    field_map={f['id']:f for f in doc['raw_fields']}
    flagged=[]
    for sec in doc['sections']:
        if sec['kind'] not in ('excipient','active_ingredient','preservative'):continue
        for part in sec.get('body',[]):
            text=part.get('text','')
            if CONTAM.search(text):
                part['requires_review']=True
                part['review_reason']='suspected_overlay_or_manufacturing_text'
                flagged.append({'section':sec['kind'],'text':text,'line_id':part.get('line_id'),
                                'field_ids':part.get('field_ids',[])})
    return flagged

def split_contact_sections(doc):
    """Do not leave standalone contact labels inside manufacturer text.
    Keep original text in review records; split only explicit headings.
    """
    out=[]; count=0
    for sec in doc['sections']:
        if sec['kind'] not in ('manufacturer','excipient','active_ingredient','preservative','package_quantity'):
            out.append(sec);continue
        body=sec.get('body',[])
        ix=next((i for i,p in enumerate(body) if CONTACT.search(p.get('text',''))),None)
        if ix is None:out.append(sec);continue
        left=body[:ix];right=body[ix:]
        if left:
            sec['body']=left;sec['text']='\n'.join(p['text'] for p in left)
            out.append(sec)
        out.append({'id':f"contact_split_{count:04d}",'kind':'contact_information',
                    'page':sec['page'],'column':sec['column'],
                    'heading':'독립 연락처/피해구제 안내(추정)',
                    'heading_line_id':right[0].get('line_id'),
                    'body':right,'text':'\n'.join(p['text'] for p in right),
                    'requires_review':True})
        count+=1
    doc['sections']=out
    return count

def parse(path):
    doc=v5.parse(path)
    doc['schema_version']='ocr-reconstruction-v6'
    doc['contact_split_count']=split_contact_sections(doc)
    doc['contamination_flags']=annotate_contamination(doc)
    doc['v6_ingredient_amount_proposals']=relation_proposals(doc)
    doc.setdefault('notes',[]).append('V6 연결은 위치 기반 미검증 후보이며 원본 OCR은 수정하지 않음')
    return doc

def main():
    ap=argparse.ArgumentParser()
    g=ap.add_mutually_exclusive_group();g.add_argument('--all',action='store_true');g.add_argument('--limit',type=int);g.add_argument('--file',type=Path)
    ap.add_argument('--source-dir',type=Path,default=ROOT/'results'/'clova_raw')
    ap.add_argument('--out-dir',type=Path,default=ROOT/'results'/'reconstructed_v6')
    ap.add_argument('--eval-dir',type=Path,default=ROOT/'results'/'evaluation')
    ap.add_argument('--overwrite',action='store_true');a=ap.parse_args()
    files=([a.file if a.file.is_absolute() else ROOT/a.file] if a.file else sorted(a.source_dir.glob('*_ocr.json')))
    if not a.all and not a.file:files=files[:a.limit if a.limit is not None else 10]
    a.out_dir.mkdir(parents=True,exist_ok=True);a.eval_dir.mkdir(parents=True,exist_ok=True)
    stats=Counter();rows=[];sect=[];proposals=[]
    for src in files:
        dst=a.out_dir/(src.stem.removesuffix('_ocr')+'_reconstructed.json')
        try:
            if dst.exists() and not a.overwrite:d=json.loads(dst.read_text(encoding='utf-8'));stats['reused']+=1
            else:d=parse(src);dst.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8');stats['processed']+=1
            stats['fields']+=len(d['raw_fields']);stats['lines']+=len(d['lines']);stats['sections']+=len(d['sections'])
            stats['relation_proposals']+=len(d.get('v6_ingredient_amount_proposals',[]))
            stats['contamination_flags']+=len(d.get('contamination_flags',[]))
            for l in d['lines']:rows.append({'file':src.name,'line_id':l['id'],'column':l.get('column'), 'text':l['text'],'field_ids':'|'.join(l['field_ids'])})
            for s in d['sections']:sect.append({'file':src.name,'section':s['kind'],'column':s['column'],'heading':s['heading'],'text':s.get('text','')})
            for p in d.get('v6_ingredient_amount_proposals',[]):proposals.append({'file':src.name,'ingredient':p['ingredient_text_candidate'],'amount':p['amount_text'],'amount_column':p['evidence']['amount_column'],'basis':p['method'],'verification':'unverified'})
        except Exception as e:stats['errors']+=1;print('[ERROR]',src.name,e)
    for filename,fields,records in [('ocr_reconstruction_v6_review.csv',['file','line_id','column','text','field_ids'],rows),('ocr_reconstruction_v6_sections.csv',['file','section','column','heading','text'],sect),('ocr_reconstruction_v6_relations.csv',['file','ingredient','amount','amount_column','basis','verification'],proposals)]:
        with (a.eval_dir/filename).open('w',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(records)
    (a.eval_dir/'ocr_reconstruction_v6_summary.json').write_text(json.dumps({'selected':len(files),'statistics':dict(stats)},ensure_ascii=False,indent=2),encoding='utf-8')
    print('재구성 V6:',dict(stats))
if __name__=='__main__':main()
