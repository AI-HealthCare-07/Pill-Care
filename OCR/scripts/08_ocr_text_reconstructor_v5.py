"""CLOVA OCR JSON -> layout-aware lines and heading-bounded blocks.
No external packages, API calls, or inferred medical facts.
Usage: python scripts/08_ocr_text_reconstructor_v2.py --all
"""
from __future__ import annotations
import argparse, csv, json, re, statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'results'/'clova_raw'
OUT=ROOT/'results'/'reconstructed_v5'
EVAL=ROOT/'results'/'evaluation'

# Ordered labels: one printed heading can refer to multiple sections.
HEADING_MAP=[
 ('ingredient_section',r'원료\s*약품(?:\s*및(?:\s*그)?|\s*의)?\s*분량|원료약품의분량'),
 ('active_ingredient',r'유효\s*성분|주\s*성분'),
 ('preservative',r'첨가제\s*\(\s*보존제\s*\)|보존제'),
 ('excipient',r'기타\s*첨가제|첨가제\s*\([^)]*\)|첨가제'),
 ('appearance',r'성\s*상'),
 ('efficacy',r'효능\s*[·ㆍ.\-]\s*효과|효능\s*효과'),
 ('dosage',r'용법\s*[·ㆍ.\-]\s*용량|용법\s*용량'),
 ('precautions',r'사용\s*상의?\s*주의\s*사항|주의\s*사항'),
 ('storage',r'저장\s*방법|보관\s*방법'),
 ('package_quantity',r'포장\s*단위'),
 ('manufacturer',r'제조\s*의뢰자|제조자|제조원|수입자|판매원'),
 ('manufacturing',r'제조\s*번호|사용\s*기한|유효\s*기한'),
 ('insurance_code',r'보험\s*코드'),
]
LABELS=[(k,re.compile(r'(?<![가-힣])'+p+r'(?![가-힣])',re.I)) for k,p in HEADING_MAP]
PUNCT=re.compile(r'^[,.:：;%)】\]]')

def tokens(data):
    out=[]
    for pi,img in enumerate(data.get('images',[])):
        for fi,f in enumerate(img.get('fields',[])):
            v=(f.get('boundingPoly') or {}).get('vertices') or []
            xs=[float(z['x']) for z in v if isinstance(z,dict) and isinstance(z.get('x'),(float,int))]
            ys=[float(z['y']) for z in v if isinstance(z,dict) and isinstance(z.get('y'),(float,int))]
            b={'x':min(xs),'y':min(ys),'w':max(xs)-min(xs),'h':max(ys)-min(ys)} if xs and ys else None
            out.append({'id':f'p{pi}_f{fi}','page':pi,'text':str(f.get('inferText') or '').strip(),
                        'confidence':f.get('inferConfidence'),'bbox':b,'vertices':v,
                        'line_break':bool(f.get('lineBreak'))})
    return out

def b_union(ts):
    bs=[t['bbox'] for t in ts if t.get('bbox')]
    if not bs:return None
    left=min(x['x'] for x in bs);top=min(x['y'] for x in bs)
    right=max(x['x']+x['w'] for x in bs); bottom=max(x['y']+x['h'] for x in bs)
    return {'x':left,'y':top,'w':right-left,'h':bottom-top}

def join_text(items):
    s=''
    for f in items:
        t=f['text'].strip()
        if not t:continue
        if not s:s=t
        elif PUNCT.match(t) or s.endswith(('(', '[','【','/','·','ㆍ')):s+=t
        else:s+=' '+t
    # Restore only unambiguous headings, not arbitrary compound drug names.
    s=re.sub(r'\b성\s+상\s*[:：]', '성상:',s)
    s=re.sub(r'\b효능\s*[·ㆍ.]\s*효과','효능·효과',s)
    s=re.sub(r'\b용법\s*[·ㆍ.]\s*용량','용법·용량',s)
    s=re.sub(r'\s+([,.:：])',r'\1',s)
    return s.strip()

def reconstruct_lines(fields):
    bypage=defaultdict(list)
    for f in fields:
        if f['text']:bypage[f['page']].append(f)
    lines=[]
    for page,items in sorted(bypage.items()):
        positioned=[f for f in items if f['bbox']]
        loose=[f for f in items if not f['bbox']]
        # Adaptive vertical overlap; oversized labels are still separate objects.
        bands=[]
        for f in sorted(positioned,key=lambda z:(z['bbox']['y']+z['bbox']['h']*.5,z['bbox']['x'])):
            b=f['bbox'];yc=b['y']+b['h']/2
            choices=[]
            for group in bands:
                heights=[a['bbox']['h'] for a in group]
                h=statistics.median(heights)
                cy=statistics.median(a['bbox']['y']+a['bbox']['h']/2 for a in group)
                ov=max(0,min(b['y']+b['h'],max(a['bbox']['y']+a['bbox']['h'] for a in group))-
                       max(b['y'],min(a['bbox']['y'] for a in group)))
                if ov>=.40*min(max(h,1),max(b['h'],1)) and abs(yc-cy)<.65*max(h,b['h']):
                    choices.append((abs(yc-cy),group))
            if choices:min(choices,key=lambda z:z[0])[1].append(f)
            else:bands.append([f])
        for band in bands:
            band.sort(key=lambda z:z['bbox']['x'])
            medh=max(1,statistics.median(f['bbox']['h'] for f in band))
            cur=[]
            for f in band:
                if cur:
                    prev=cur[-1]['bbox'];gap=f['bbox']['x']-(prev['x']+prev['w'])
                    # Guard against combining text separated by a large column gutter.
                    if gap>max(160,medh*4):
                        lines.append(make_line(page,cur,len(lines)));cur=[]
                cur.append(f)
            if cur:lines.append(make_line(page,cur,len(lines)))
        for f in loose:lines.append(make_line(page,[f],len(lines)))
    return lines

def make_line(page,frags,idx):
    return {'id':f'line_{idx:05d}','page':page,'text':join_text(frags),
            'bbox':b_union(frags),'field_ids':[f['id'] for f in frags],
            'fragments':[f['text'] for f in frags]}

def detect_columns(lines):
    """Use midpoint density to infer a large persistent gap; no column guessed if weak."""
    pages=defaultdict(list)
    for ln in lines:pages[ln['page']].append(ln)
    for page,ll in pages.items():
        pos=[x for x in ll if x['bbox']]
        if len(pos)<9:
            for x in ll:x['column']=0
            continue
        right=max(x['bbox']['x']+x['bbox']['w'] for x in pos)
        # Evidence of independent columns: lines on both sides with scant crossing.
        candidates=[right*0.40,right*.45,right*.50,right*.55,right*.60]
        best=None
        for cut in candidates:
            left=[x for x in pos if x['bbox']['x']+x['bbox']['w']<=cut-15]
            rr=[x for x in pos if x['bbox']['x']>=cut+15]
            crossing=len(pos)-len(left)-len(rr)
            if len(left)>=4 and len(rr)>=4 and crossing<=max(2,len(pos)*.18):
                val=(len(left)+len(rr)-3*crossing,cut)
                if best is None or val[0]>best[0]:best=val
        cut=best[1] if best else None
        for ln in ll:
            b=ln['bbox']
            ln['column']=0 if not b or cut is None else 1 if b['x']>=cut+15 else 0 if b['x']+b['w']<=cut-15 else -1
    return sorted(lines,key=lambda x:(x['page'],x['column'] if x['column']>=0 else 0,x['bbox']['y'] if x['bbox'] else 0,x['bbox']['x'] if x['bbox'] else 0))

def label_spans(text):
    """Split multiple headings on a line, including [효능·효과][용법·용량]..."""
    hits=[]
    for kind,rx in LABELS:
        for m in rx.finditer(text):
            a,b=m.span()
            # Require plausible label boundary, except bracketed/adjacent headings.
            prev=text[:a].rstrip()
            if prev and prev[-1].isalnum() and prev[-1] not in ')]】':continue
            hits.append((a,b,kind))
    hits.sort(key=lambda h:(h[0],-(h[1]-h[0])))
    retained=[]
    for h in hits:
        if retained and h[0]<retained[-1][1]:continue
        retained.append(h)
    return retained

def split_segments(ln):
    text=ln['text'];hits=label_spans(text)
    if not hits:return [{'kind':None,'text':text,'is_heading':False,'line_id':ln['id'],'field_ids':ln['field_ids']}]
    pieces=[];cursor=0
    for i,(a,b,kind) in enumerate(hits):
        if a>cursor and text[cursor:a].strip(' \t:【】[]·ㆍ.'):pieces.append({'kind':None,'text':text[cursor:a].strip(),'is_heading':False,'line_id':ln['id'],'field_ids':ln['field_ids']})
        pieces.append({'kind':kind,'text':text[a:b].strip(),'is_heading':True,'line_id':ln['id'],'field_ids':ln['field_ids']})
        cursor=b
    trailing=text[cursor:].strip(' \t:：【】[]')
    if trailing:pieces.append({'kind':None,'text':trailing,'is_heading':False,'line_id':ln['id'],'field_ids':ln['field_ids']})
    return pieces

def sections_from_lines(lines):
    groups=defaultdict(list)
    for ln in lines:groups[(ln['page'],ln['column'])].append(ln)
    sections=[];outside=[]
    for (page,col),ll in sorted(groups.items()):
        current=None;last=None
        def flush():
            nonlocal current
            if current:
                current['text']='\n'.join(x['text'] for x in current['body'])
                sections.append(current);current=None
        for ln in sorted(ll,key=lambda x:(x['bbox']['y'] if x['bbox'] else 0,x['bbox']['x'] if x['bbox'] else 0)):
            # A printed bracket may contain several section names that share
            # the same explicit '첨부문서 참조' statement, not a separate sentence.
            multi=re.match(r'^\s*[【\[]([^】\]]{5,100})[】\]]\s*(.*)$',ln['text'])
            if multi and re.search(r'첨부\s*문서',multi.group(2)):
                found=label_spans(multi.group(1))
                kinds=list(dict.fromkeys(k for _,_,k in found))
                if len(kinds)>=2:
                    flush()
                    for kind in kinds:
                        sections.append({'id':f'section_{len(sections):05d}',
                            'kind':kind,'heading':multi.group(1),'page':page,
                            'column':col,'heading_line_id':ln['id'],
                            'body':[{'kind':None,'text':multi.group(2).strip(),
                                'is_heading':False,'line_id':ln['id'],'field_ids':ln['field_ids']}],
                            'text':multi.group(2).strip(),
                            'shared_heading_group':True})
                    last=ln
                    continue
            segments=split_segments(ln)
            for part in segments:
                if part['is_heading']:
                    flush()
                    current={'id':f'section_{len(sections):05d}','kind':part['kind'],
                             'heading':part['text'],'page':page,'column':col,
                             'heading_line_id':ln['id'],'body':[]}
                elif current:
                    if (last and ln['id']!=last['id'] and ln['bbox'] and last['bbox'] and
                        ln['bbox']['y']-(last['bbox']['y']+last['bbox']['h']) > max(130,2.4*last['bbox']['h'])):
                        flush()
                    if current:current['body'].append(part)
                    else:outside.append(part)
                else:outside.append(part)
            last=ln
        flush()
    return sections,outside


# --- V3: detect independent reading columns BEFORE combining OCR tokens. ---
def infer_page_cut(items):
    bs=[f['bbox'] for f in items if f.get('bbox') and f['bbox']['w']>0 and f['bbox']['h']>0]
    if len(bs)<12:return None
    lo=min(b['x'] for b in bs);hi=max(b['x']+b['w'] for b in bs);span=hi-lo
    if span<350:return None
    # A genuine two-column layout has a persistent empty central gutter.
    # Important: maximize whiteness, require substantial text on both sides,
    # and check that both sides occupy overlapping vertical ranges.
    candidates=[]
    for i in range(35,71):
        cut=lo+span*i/100
        left=[b for b in bs if b['x']+b['w']<cut-8]
        right=[b for b in bs if b['x']>cut+8]
        crossed=len(bs)-len(left)-len(right)
        if len(left)<max(5,len(bs)*.22) or len(right)<max(4,len(bs)*.13):continue
        if crossed>max(2,len(bs)*.075):continue
        ly0=min(b['y'] for b in left);ly1=max(b['y']+b['h'] for b in left)
        ry0=min(b['y'] for b in right);ry1=max(b['y']+b['h'] for b in right)
        overlap=max(0,min(ly1,ry1)-max(ly0,ry0))
        if overlap<.25*min(ly1-ly0,ry1-ry0):continue
        a=max(b['x']+b['w'] for b in left);z=min(b['x'] for b in right)
        gap=z-a
        # Do not split a single broad paragraph without evidence of gutter.
        if gap<max(18,span*.018):continue
        candidates.append((gap-12*crossed,cut))
    return max(candidates)[1] if candidates else None

def reconstruct_lines(fields):
    bypage=defaultdict(list)
    for f in fields:
        if f['text']:bypage[f['page']].append(f)
    lines=[]
    for page,items in sorted(bypage.items()):
        cut=infer_page_cut(items)
        columns=defaultdict(list)
        for f in items:
            b=f.get('bbox')
            if not b or cut is None:col=0
            elif b['x']+b['w']<=cut:col=0
            elif b['x']>=cut:col=1
            else:
                # Crossing tokens are retained in their own region; do not
                # join into either column's chemistry or manufacturer text.
                col=-1
            columns[col].append(f)
        for col,ls in sorted(columns.items()):
            if col==-1:
                for f in ls:
                    ln=make_line(page,[f],len(lines));ln['column']=col;lines.append(ln)
                continue
            positioned=[x for x in ls if x.get('bbox')]
            loose=[x for x in ls if not x.get('bbox')]
            bands=[]
            for f in sorted(positioned,key=lambda z:(z['bbox']['y']+z['bbox']['h']*.5,z['bbox']['x'])):
                b=f['bbox'];cy=b['y']+b['h']*.5
                selected=None;best=float('inf')
                for group in bands:
                    hh=statistics.median(x['bbox']['h'] for x in group)
                    center=statistics.median(x['bbox']['y']+x['bbox']['h']*.5 for x in group)
                    overlap=max(0,min(b['y']+b['h'],max(x['bbox']['y']+x['bbox']['h'] for x in group))-max(b['y'],min(x['bbox']['y'] for x in group)))
                    distance=abs(cy-center)
                    if overlap>=.35*min(max(hh,1),max(b['h'],1)) and distance<.65*max(hh,b['h']) and distance<best:
                        best=distance;selected=group
                if selected is None:bands.append([f])
                else:selected.append(f)
            for band in bands:
                band.sort(key=lambda x:x['bbox']['x'])
                medh=max(1,statistics.median(x['bbox']['h'] for x in band))
                chunk=[]
                for f in band:
                    if chunk:
                        prev=chunk[-1]['bbox'];gap=f['bbox']['x']-(prev['x']+prev['w'])
                        if gap>max(120,medh*3.2):
                            ln=make_line(page,chunk,len(lines));ln['column']=col;lines.append(ln);chunk=[]
                    chunk.append(f)
                if chunk:
                    ln=make_line(page,chunk,len(lines));ln['column']=col;lines.append(ln)
            for f in loose:
                ln=make_line(page,[f],len(lines));ln['column']=col;lines.append(ln)
    return sorted(lines,key=lambda ln:(ln['page'],ln['column'] if ln['column']>=0 else 2,ln['bbox']['y'] if ln['bbox'] else 0,ln['bbox']['x'] if ln['bbox'] else 0))

def detect_columns(lines):
    # Columns were established at OCR-token level before any line fusion.
    for ln in lines:ln.setdefault('column',0)
    return lines

# Fix heading boundaries and support common variants from box labels.
# Reuse the V2 heading patterns without altering the original source labels.
LABELS=[(k,re.compile(r'(?<![가-힣])'+p+r'(?![가-힣])',re.I)) for k,p in HEADING_MAP]

def label_spans(text):
    hits=[]
    for kind,rx in LABELS:
        for m in rx.finditer(text):
            a,b=m.span()
            if kind=='manufacturing' and re.match(r'\s*(?:이|을|은|지난|초과)',text[b:]):continue
            # Heading should be near a printed delimiter or start of line,
            # not a substring of narrative text.
            pre=text[:a].rstrip()
            if pre and pre[-1].isalnum() and pre[-1] not in ')]】':continue
            hits.append((a,b,kind))
    hits.sort(key=lambda h:(h[0],-(h[1]-h[0])))
    out=[]
    for h in hits:
        if out and h[0]<out[-1][1]:continue
        out.append(h)
    return out

def sections_from_lines(lines):
    groups=defaultdict(list)
    for ln in lines:groups[(ln['page'],ln['column'])].append(ln)
    sections=[];outside=[]
    for (page,col),ll in sorted(groups.items()):
        current=None;last=None;pending_shared=[]
        def flush():
            nonlocal current
            if current:
                current['text']='\n'.join(x['text'] for x in current['body'])
                sections.append(current);current=None
        def create(kind,heading,line):
            return {'id':f'section_{len(sections):05d}','kind':kind,'heading':heading,
                    'page':page,'column':col,'heading_line_id':line['id'],'body':[]}
        def add_shared(heading,kinds,ref,ln):
            for kind in kinds:
                section=create(kind,heading,ln)
                part={'kind':None,'text':'첨부문서 참조','is_heading':False,'line_id':ln['id'],'field_ids':ln['field_ids']}
                section['body']=[part];section['text']='첨부문서 참조';section['shared_heading_group']=True
                sections.append(section)
        for ln in sorted(ll,key=lambda x:(x['bbox']['y'] if x.get('bbox') else 0,x['bbox']['x'] if x.get('bbox') else 0)):
            txt=ln['text'];hits=label_spans(txt)
            kinds=list(dict.fromkeys(h[2] for h in hits))
            has_ref=bool(re.search(r'첨부\s*문서\s*(?:참조|확인)',txt))
            multi_kinds=[x for x in kinds if x in ('efficacy','dosage','precautions')]
            if len(multi_kinds)>=2 and (has_ref or txt.rstrip().endswith(('】',']',':'))):
                flush()
                if has_ref:add_shared(txt,multi_kinds,'첨부문서 참조',ln)
                else:pending_shared=[(txt,multi_kinds,ln)]
                last=ln;continue
            if pending_shared:
                heading,kinds0,head_ln=pending_shared[-1]
                if re.fullmatch(r'\s*첨부\s*문서\s*(?:참조|확인)\s*',txt):
                    add_shared(heading,kinds0,'첨부문서 참조',ln)
                    pending_shared=[];last=ln;continue
                pending_shared=[]
            # A short section must end at a following independent sentence,
            # even if there is no explicit heading (e.g. safety advice following packaging count).
            if current and current['kind']=='package_quantity' and not hits and current['body']:
                if re.search(r'(?:하십시오|하세요|마십시오|바랍니다|참고하고|이 약을|어린이의|사용기한이|홈페이지)',txt):flush()
            if current and current['kind'] in ('appearance','manufacturer','excipient','active_ingredient') and not hits and re.search(r'^(?:[※■]\s*)?(?:어린이의|사용기한이|이 약을 사용|이 약을 처방)',txt):flush()
            parts=split_segments(ln)
            for part in parts:
                if part['is_heading']:
                    # Adjacent headings separated only by comma or punctuation
                    # must not be assigned fake comma body text.
                    flush();current=create(part['kind'],part['text'],ln)
                else:
                    body=part['text'].strip()
                    if not body.strip(' ,，·ㆍ.:;【】[]\t'):
                        continue
                    if current:current['body'].append(part)
                    else:outside.append(part)
            last=ln
        flush()
    return sections,outside

def parse(path):
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    raw=tokens(data);lines=detect_columns(reconstruct_lines(raw));secs,outside=sections_from_lines(lines)
    return {'schema_version':'ocr-reconstruction-v5','source_file':path.name,
            'raw_fields':raw,'lines':lines,'sections':secs,'outside_segments':outside,
            'notes':['섹션/문장은 추정값이며 모든 원본 OCR 영역을 보존','다열 배치 감지는 휴리스틱; 표/회전 문구는 수동 검토 필요']}


# --- V4: repair orphan amount/units and detect independent sticker blocks ---
_V3_reconstruct_lines = reconstruct_lines
_STICKER_RE = re.compile(r'(?:제조번호\s*/\s*사용기한|사용기한\s*/\s*제조번호|\b(?:LOT|EXP)\b|\b\d{4}[.\-]\d{2}[.\-]\d{2}\b|\b[A-Z]{2,5}\d{2,}[A-Z0-9]*\b)', re.I)
_AMOUNT_RE = re.compile(r'\d+(?:\.\d+)?\s*(?:mg|μg|㎍|g|mL|ml|%)\b',re.I)
_UNIT_RE = re.compile(r'^(?:mg|μg|㎍|mL|ml|g|%)$',re.I)

def _cy(b):return b['y']+b['h']/2

def _closest_left(orphan, lines, require_numeric=False):
    b=orphan.get('bbox')
    if not b:return None
    opts=[]
    for ln in lines:
        q=ln.get('bbox')
        if not q or ln['page']!=orphan['page'] or ln.get('column',0)<0:continue
        if require_numeric and not re.search(r'\d\s*$',ln['text']):continue
        # Prefer the preceding text on the same visual baseline.
        if _cy(b)-_cy(q)>max(b['h'],q['h'])*0.73 or _cy(q)-_cy(b)>max(b['h'],q['h'])*0.73:continue
        gap=b['x']-(q['x']+q['w'])
        if gap < -max(50,b['w']*.8) or gap>max(170,4*max(b['h'],q['h'])):continue
        opts.append((abs(gap)+abs(_cy(b)-_cy(q))*2,ln))
    return min(opts,key=lambda x:x[0])[1] if opts else None

def _merge_orphan(ln,orphan,raw_lookup):
    a=ln['bbox'];b=orphan['bbox'];ids=ln['field_ids']+orphan['field_ids']
    frags=[raw_lookup[k] for k in ids if k in raw_lookup]
    frags=sorted(frags,key=lambda t:t['bbox']['x'] if t.get('bbox') else 0)
    ln['text']=join_text(frags)
    ln['field_ids']=ids
    ln['fragments']=[t['text'] for t in frags]
    ln['bbox']=b_union(frags)
    ln.setdefault('repair_notes',[]).append({'action':'merged_orphan_by_baseline','orphan':orphan['text']})
    return ln

def _reassign_sticker(lines):
    pages=defaultdict(list)
    for ln in lines:pages[ln['page']].append(ln)
    for page,ll in pages.items():
        candidates=[ln for ln in ll if re.search(r'제조번호\s*/\s*사용기한|사용기한\s*/\s*제조번호',ln['text']) and ln.get('bbox')]
        if not candidates:continue
        bs=[ln['bbox'] for ln in ll if ln.get('bbox')]
        left=min(b['x'] for b in bs);right=max(b['x']+b['w'] for b in bs)
        width=right-left
        for anchor in candidates:
            ab=anchor['bbox']
            if ab['x']<left+width*.48:continue
            # A label inside a right-hand sticker defines an independent region.
            sticker_x=ab['x']-max(25,ab['h']*1.3)
            sticker_y=ab['y']-ab['h']*1.2
            sticker_bottom=ab['y']+max(260,ab['h']*10)
            for ln in ll:
                b=ln.get('bbox')
                if not b or ln.get('column')==1 or b['x']<sticker_x:continue
                if sticker_y<=_cy(b)<=sticker_bottom and (ln is anchor or _STICKER_RE.search(ln['text']) or re.fullmatch(r'[A-Z0-9()\-./\s]{5,}',ln['text'])):
                    ln['column']=2
                    ln.setdefault('repair_notes',[]).append({'action':'sticker_region','basis':anchor['text']})

def reconstruct_lines(fields):
    lines=_V3_reconstruct_lines(fields)
    lookup={f['id']:f for f in fields}
    # Repair small orphaned amount text, retaining source field IDs and geometry.
    kept=[]
    for orphan in lines:
        if orphan.get('column')!=-1:
            kept.append(orphan);continue
        text=orphan['text'].strip()
        if not (_UNIT_RE.fullmatch(text) or _AMOUNT_RE.fullmatch(text) or re.match(r'^\S+(?:수화물|셀룰로오스)\b',text)):
            kept.append(orphan);continue
        target=_closest_left(orphan,kept,require_numeric=bool(_UNIT_RE.fullmatch(text)))
        if target and (_UNIT_RE.fullmatch(text) or target['text'].endswith((':','-',',','중','성분')) or re.search(r'(?:성분|첨가제|피나스테리드|유효)',target['text'])):
            _merge_orphan(target,orphan,lookup)
        else:kept.append(orphan)
    _reassign_sticker(kept)
    return sorted(kept,key=lambda z:(z['page'],z.get('column',0) if z.get('column',0)>=0 else 9,z['bbox']['y'] if z.get('bbox') else 0,z['bbox']['x'] if z.get('bbox') else 0))

_V3_parse=parse
def parse(path):
    doc=_V3_parse(path)
    doc['schema_version']='ocr-reconstruction-v5'
    doc['notes'].append('V4: 단위/함량 미배정 영역 복구, 스티커 영역 분리 시도; 모든 보정은 검증 필요')
    return doc

def main():
    p=argparse.ArgumentParser()
    g=p.add_mutually_exclusive_group();g.add_argument('--all',action='store_true');g.add_argument('--limit',type=int);g.add_argument('--file',type=Path)
    p.add_argument('--source-dir',type=Path,default=SOURCE);p.add_argument('--out-dir',type=Path,default=OUT)
    p.add_argument('--eval-dir',type=Path,default=EVAL);p.add_argument('--overwrite',action='store_true')
    a=p.parse_args();files=([a.file if a.file.is_absolute() else ROOT/a.file] if a.file else sorted(a.source_dir.glob('*_ocr.json')))
    if not a.all and not a.file:files=files[:a.limit if a.limit is not None else 10]
    a.out_dir.mkdir(parents=True,exist_ok=True);a.eval_dir.mkdir(parents=True,exist_ok=True)
    stats=Counter();rows=[];section_rows=[]
    for src in files:
        dest=a.out_dir/(src.stem.removesuffix('_ocr')+'_reconstructed.json')
        try:
            if dest.exists() and not a.overwrite:doc=json.loads(dest.read_text(encoding='utf-8'));stats['reused']+=1
            else:doc=parse(src);dest.write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding='utf-8');stats['processed']+=1
            stats['fields']+=len(doc['raw_fields']);stats['lines']+=len(doc['lines']);stats['sections']+=len(doc['sections'])
            for ln in doc['lines']:
                rows.append({'file':src.name,'line_id':ln['id'],'column':ln['column'],'text':ln['text'],
                             'fragments':' | '.join(ln['fragments']),'field_ids':'|'.join(ln['field_ids'])})
            for s in doc['sections']:
                section_rows.append({'file':src.name,'section':s['kind'],'column':s['column'],'heading':s['heading'],
                                     'text':s['text'],'line_ids':'|'.join(dict.fromkeys(x['line_id'] for x in s['body']))})
        except Exception as e:stats['errors']+=1;print('[ERROR]',src.name,str(e))
    for name,fields,rr in [('ocr_reconstruction_v5_review.csv',['file','line_id','column','text','fragments','field_ids'],rows),
                           ('ocr_reconstruction_v5_sections.csv',['file','section','column','heading','text','line_ids'],section_rows)]:
        with (a.eval_dir/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rr)
    (a.eval_dir/'ocr_reconstruction_v5_summary.json').write_text(json.dumps({'selected':len(files),'statistics':dict(stats)},ensure_ascii=False,indent=2),encoding='utf-8')
    print('재구성 V5:',dict(stats))

# V5: preserve spatial evidence and flag suspicious composition/sticker intersections.
# Crucially, do not force a long-range merge of chemically meaningful terms.
_v4_reconstruct_lines = reconstruct_lines
_v4_parse = parse
_V5_AMOUNT_ONLY = re.compile(r'^\s*\d+(?:[.,]\d+)?\s*(?:mg|㎎|μg|㎍|g|mL|ml|%)\s*$', re.I)
_V5_UNIT_ONLY = re.compile(r'^\s*(?:mg|㎎|μg|㎍|g|mL|ml|%)\s*$', re.I)
_V5_COMPOUND = re.compile(r'(?:유효\s*성분|주\s*성분|피나스테리드|이미퀴모드|플루오로메톨론|알렌드론산|\([^)]*(?:USP|EP|KP|별규)[^)]*\))', re.I)
_V5_OTHER_HEAD = re.compile(r'^\s*(?:[■※•\-]\s*)?[【\[]?\s*(?:부작용\s*보고|피해구제\s*신청|고객\s*만족|고객센터|소비자\s*상담|전화\s*번호)[】\]]?', re.I)
_V5_NUMERIC_STICKER = re.compile(r'^(?:[A-Z]{2,6}\d{2,}[A-Z0-9]*|\(?0[1-9]\)?\d{8,}|\d{4}[.\-]\d{2}[.\-]\d{2})$', re.I)

def _v5_vertical_overlap(a,b):
    return max(0, min(a['y']+a['h'],b['y']+b['h'])-max(a['y'],b['y']))

def _v5_recover_amounts(lines, fields):
    # V4 already resolves clear unit orphans. V5 handles still-orphaned full
    # amount tokens where column split misassigned a right-aligned strength.
    raw={f['id']:f for f in fields}
    ordered=list(lines)
    repairs=[]
    for orphan in list(ordered):
        if orphan.get('column')!=-1 or not _V5_AMOUNT_ONLY.fullmatch(orphan['text']):continue
        b=orphan.get('bbox')
        if not b:continue
        options=[]
        for ln in ordered:
            if ln is orphan or ln['page']!=orphan['page'] or ln.get('column') not in (0,1):continue
            q=ln.get('bbox')
            if not q or b['x']<=q['x']:continue
            overlap=_v5_vertical_overlap(b,q)
            if overlap < .47*min(max(b['h'],1),max(q['h'],1)):continue
            gap=b['x']-(q['x']+q['w'])
            if gap < -12 or gap > max(380,14*max(q['h'],b['h'])):continue
            # Require a chemical ingredient context, not just an arbitrary amount.
            if not _V5_COMPOUND.search(ln['text']):continue
            # Long-range alignment is evidence only if a composition heading is
            # above this line in the same column, with no intervening new heading.
            prior=[x for x in ordered if x is not orphan and x['page']==orphan['page']
                   and x.get('column')==ln['column'] and x.get('bbox')
                   and x['bbox']['y']<q['y'] and q['y']-x['bbox']['y']<250]
            prior.sort(key=lambda x:x['bbox']['y'],reverse=True)
            if prior and any(re.search(r'(?:성상|효능|용법|제조|수입)',x['text']) for x in prior[:2]):continue
            score=abs((_cy(b)-_cy(q)))/max(b['h'],q['h'],1)+max(gap,0)/max(300,20*q['h'])
            options.append((score,ln))
        options.sort(key=lambda x:x[0])
        if not options:continue
        if len(options)>1 and options[1][0]-options[0][0]<.18:
            orphan.setdefault('review_flags',[]).append('ambiguous_ingredient_amount_alignment')
            continue
        target=options[0][1]
        # Store a proposed relation without changing OCR text or token ownership.
        info={'ingredient_line_id':target['id'],'amount_line_id':orphan['id'],
              'ingredient_text':target['text'],'amount_text':orphan['text'],
              'ingredient_field_ids':target['field_ids'],'amount_field_ids':orphan['field_ids'],
              'status':'unverified','method':'horizontal_amount_same_baseline'}
        repairs.append(info)
        orphan.setdefault('relation_proposals',[]).append(info)
    return repairs

def reconstruct_lines(fields):
    return _v4_reconstruct_lines(fields)

def _v5_rewrite_section_boundaries(doc):
    # Manufacturer must terminate at new, independently labeled sections.
    # Never merge call-centre, adverse-event reporting and manufacturer data.
    new_sections=[];outside=list(doc['outside_segments'])
    for sec in doc['sections']:
        if sec['kind']!='manufacturer':
            new_sections.append(sec);continue
        body=[];split=False
        for part in sec['body']:
            if _V5_OTHER_HEAD.search(part['text']):split=True
            if split:
                outside.append({**part,'review_type':'independent_contact_or_reporting'})
            else:body.append(part)
        sec={**sec,'body':body,'text':'\n'.join(x['text'] for x in body)}
        new_sections.append(sec)
    doc['sections']=new_sections;doc['outside_segments']=outside
    return doc

def parse(path):
    doc=_v4_parse(path)
    doc['schema_version']='ocr-reconstruction-v5'
    doc['ingredient_amount_alignment_proposals']=_v5_recover_amounts(doc['lines'],doc['raw_fields'])
    doc=_v5_rewrite_section_boundaries(doc)
    # Flag likely contamination rather than silently correct recognized chemical strings.
    for sec in doc['sections']:
        if sec['kind'] not in ('excipient','ingredient_section','preservative','active_ingredient'):continue
        if re.search(r'(?:품질검사|\d{4}[.\-]\d{2}[.\-]\d{2}|\b[A-Z]{3,}\d{3,})',sec.get('text',''),re.I):
            sec.setdefault('review_flags',[]).append('possible_sticker_or_overprint_contamination')
    doc['notes'].append('V5: 함량 위치 관계 제안은 원문을 고치지 않으며 반드시 검증 필요')
    return doc

if __name__=='__main__':main()
