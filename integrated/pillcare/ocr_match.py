"""Raw OCR candidates. Every match remains unconfirmed."""
import re
from collections import defaultdict
from difflib import SequenceMatcher
from . import db
from .drug_text import normalize_name

BLOCK = re.compile(r'제조원|제조사|판매원|판매사|주식회사|제약회사|유통기한|사용기한|제조번호|보관방법|효능효과|용법용량|주민등록|전화번호')
STRENGTH = re.compile(r'\d+(?:\.\d+)?(?:mg|mcg|g|ml|%)')
def grams(s): return set(s[i:i+2] for i in range(len(s)-1))
def adjacent(a,b):
    if a.get('line_break'): return False
    x,y=a.get('bounds'),b.get('bounds')
    if not x or not y: return False
    h=max(1,min(x[3]-x[1],y[3]-y[1]))
    return abs((x[1]+x[3]-y[1]-y[3])/2)<=.55*h and y[0]>=x[0] and y[0]-x[2]<=2*h

def spans(pages, focus=None):
    for pn,p in enumerate(pages):
        tokens=p['tokens']
        byid={t['id']:t for t in tokens}
        orders=[tokens,[byid[i] for i in p.get('reading_order',[]) if i in byid]]
        seen=set()
        for ts in orders:
            for i in range(len(ts)):
                span=[]
                for j in range(i,min(i+5,len(ts))):
                    if j>i and not adjacent(ts[j-1],ts[j]): break
                    span.append(ts[j]); ids=tuple(t['id'] for t in span)
                    if ids in seen: continue
                    seen.add(ids)
                    if focus is not None and (pn,ids) not in focus: continue
                    text=' '.join(t['text'] for t in span)
                    norm=normalize_name(text)
                    if 2<=len(norm)<=100 and not BLOCK.search(text):
                        yield pn,ids,text,norm

def legacy_candidates(pages, parsed=None, focus=None):
    with db.connect() as c:
        rows=[dict(x) for x in db.execute(c,"SELECT item_seq,name,norm,drug_type,status FROM products WHERE status='정상' OR status IS NULL")]
    exact=defaultdict(list); aliases=defaultdict(list); stems=defaultdict(list); inv=defaultdict(set)
    for row in rows:
        n=row['norm']
        if not n: continue
        exact[n].append(row)
        # Parenthetical suffix often contains an ingredient, but may also distinguish products.
        # Keep it as an explicitly unconfirmed alias, never a full match.
        short=re.sub(r'\s*\([^()]*\)\s*$', '', row['name'])
        alias=normalize_name(short)
        if alias!=n and len(alias)>=3 and re.findall(r'\d+',alias)==re.findall(r'\d+',n):
            aliases[alias].append(row)
        stem=STRENGTH.sub('',n)
        if stem!=n: stems[stem].append(row)
        for g in grams(n): inv[g].add(n)
    hits={}
    def add(row,kind,score,pn,ids,text):
        key=row['item_seq']
        ev={'page':pn,'field_ids':list(ids),'text':text,'match_type':kind}
        if key not in hits:
            hits[key]={k:v for k,v in row.items() if k!='norm'}|{'match_type':kind,'score':score,'evidence':[]}
        h=hits[key]
        if score>h['score']: h.update(match_type=kind,score=score)
        if ev not in h['evidence']: h['evidence'].append(ev)
    for pn,ids,text,n in spans(pages,focus):
        for row in exact.get(n,[]): add(row,'exact_normalized',1,pn,ids,text)
        for row in aliases.get(n,[]): add(row,'alias_unconfirmed',.9,pn,ids,text)
        if not STRENGTH.search(n) and len(n)>=3:
            for row in stems.get(n,[]): add(row,'strength_unconfirmed',.85,pn,ids,text)
        if n in exact or len(n)<4 or len(n)>45: continue
        gs=grams(n)
        from collections import Counter
        counts=Counter(x for g in gs for x in inv.get(g,()))
        for other,overlap in counts.most_common(35):
            if abs(len(other)-len(n))>2 or overlap<max(1,len(gs)//2): continue
            if STRENGTH.findall(n)!=STRENGTH.findall(other): continue
            if re.findall(r'\d+',n)!=re.findall(r'\d+',other): continue
            ratio=SequenceMatcher(None,n,other,autojunk=False).ratio()
            if ratio<.84: continue
            for row in exact[other]: add(row,'fuzzy_unconfirmed',round(ratio*.8,3),pn,ids,text)
    return sorted(hits.values(),key=lambda h:(-h['score'],-len(h['evidence']),h['name']))[:50]


from collections import deque
class NameIndex:
    """Aho-Corasick multi-pattern index, standard library only."""
    def __init__(self, patterns):
        self.edges=[{}]; self.fail=[0]; self.out=[[]]
        for name in patterns:
            state=0
            for ch in name:
                if ch not in self.edges[state]:
                    self.edges[state][ch]=len(self.edges)
                    self.edges.append({}); self.fail.append(0); self.out.append([])
                state=self.edges[state][ch]
            self.out[state].append(name)
        queue=deque(self.edges[0].values())
        while queue:
            state=queue.popleft()
            for ch,nxt in self.edges[state].items():
                queue.append(nxt)
                f=self.fail[state]
                while f and ch not in self.edges[f]: f=self.fail[f]
                self.fail[nxt]=self.edges[f].get(ch,0)
                self.out[nxt].extend(self.out[self.fail[nxt]])
    def scan(self,text):
        state=0
        for end,ch in enumerate(text,1):
            while state and ch not in self.edges[state]: state=self.fail[state]
            state=self.edges[state].get(ch,0)
            for name in self.out[state]: yield end-len(name),end,name

def vertical(a,b):
    x,y=a.get('bounds'),b.get('bounds')
    if not x or not y: return False
    h=max(1,min(x[3]-x[1],y[3]-y[1]))
    overlap=min(x[2],y[2])-max(x[0],y[0])
    return overlap>=.35*max(1,min(x[2]-x[0],y[2]-y[0])) and y[1]>=x[1] and -.25*h<=y[1]-x[3]<=1.5*h

def dictionary_windows(page):
    tokens=page['tokens']; byid={t['id']:t for t in tokens}
    seen=set()
    for order in (tokens,[byid[i] for i in page.get('reading_order',[]) if i in byid]):
        for i in range(len(order)):
            group=[]; weak=False
            for j in range(i,min(i+5,len(order))):
                t=order[j]
                if j>i:
                    a=order[j-1]
                    if a.get('bounds') and t.get('bounds'):
                        if not (adjacent({**a,'line_break':False},t) or vertical(a,t)): break
                    else:
                        weak=True
                if not t['text'].strip(): break
                group.append(t)
                ids=tuple(x['id'] for x in group)
                if ids in seen: continue
                seen.add(ids)
                text=' '.join(x['text'] for x in group)
                n=normalize_name(text)
                if 2<=len(n)<=180 and not BLOCK.search(text):
                    yield ids,text,n,weak

def candidates(pages, parsed=None, focus=None):
    # Keep field-constrained LLM validation separate.
    if focus is not None: return legacy_candidates(pages,parsed,focus)
    with db.connect() as c:
        rows=[dict(x) for x in db.execute(c,"SELECT item_seq,name,norm,drug_type,status FROM products WHERE status='정상' OR status IS NULL")]
    names=defaultdict(list)
    for row in rows:
        n=normalize_name(row['name'])
        if len(n)>=2: names[n].append((row,'exact_normalized',1.0))
        alias=normalize_name(re.sub(r'\s*\([^()]*\)\s*$','',row['name']))
        if alias!=n and len(alias)>=3 and re.findall(r'\d+',alias)==re.findall(r'\d+',n):
            names[alias].append((row,'alias_unconfirmed',.90))
    index=NameIndex(names)
    hits={}
    for pn,page in enumerate(pages):
        for ids,text,n,weak in dictionary_windows(page):
            found=list(index.scan(n))
            for start,end,name in found:
                # Contained shorter names are not separate candidates in this window.
                if any(a<=start and b>=end and b-a>end-start for a,b,_ in found): continue
                whole=start==0 and end==len(n)
                # Avoid tiny incidental substrings and explicit conflicting suffixes.
                if not whole and (len(name)<4 or re.match(r'\d|에스|서방|엑스|플러스',n[end:])): continue
                for row,kind,score in names[name]:
                    if weak: kind,score='joined_unconfirmed',(.88 if whole else .79)
                    elif not whole: kind,score='substring_unconfirmed',.86
                    key=row['item_seq']
                    ev={'page':pn,'field_ids':list(ids),'text':text,'matched_name':name,'match_type':kind}
                    if key not in hits or score>hits[key]['score']:
                        hits[key]={k:v for k,v in row.items() if k!='norm'}|{'match_type':kind,'score':score,'evidence':[ev]}
                    elif score==hits[key]['score'] and ev not in hits[key]['evidence'] and len(hits[key]['evidence'])<8:
                        hits[key]['evidence'].append(ev)
    # Remove shorter hits from overlapping windows when a longer name is found
    # on the same fields (retain independently occurring drugs).
    for key,h in list(hits.items()):
        hn=normalize_name(h['name'])
        if all(any(key!=k and normalize_name(g['name']).startswith(hn) and
                   len(normalize_name(g['name']))>len(hn) and
                   any(e['page']==f['page'] and set(e['field_ids'])<=set(f['field_ids']) for f in g['evidence'])
                   for k,g in hits.items()) for e in h['evidence']):
            hits.pop(key,None)
    if not hits: return legacy_candidates(pages,parsed)
    # Preserve missing-strength alternatives for independently matching base names.
    base_hits={normalize_name(h['name']):h for h in hits.values() if h['match_type']=='exact_normalized'}
    for row in rows:
        n=normalize_name(row['name']); stem=STRENGTH.sub('',n)
        if stem==n or row['item_seq'] in hits: continue
        h=base_hits.get(stem)
        if h:
            hits[row['item_seq']]={k:v for k,v in row.items() if k!='norm'}|{'match_type':'strength_unconfirmed','score':.85,'evidence':h['evidence']}
    return sorted(hits.values(),key=lambda h:(-h['score'],-len(normalize_name(h['name'])),h['name']))[:50]

# Raw V2.1: component evidence, independent of strict same-height joins.
from . import product_index as pi
_v2_candidates=candidates

def _near(a,b):
    x,y=a.get('bounds'),b.get('bounds')
    if not x or not y: return None
    h=max(1,x[3]-x[1],y[3]-y[1]); gapx=max(0,y[0]-x[2],x[0]-y[2]); gapy=max(0,y[1]-x[3],x[1]-y[3])
    overlap_y=min(x[3],y[3])-max(x[1],y[1]); overlap_x=min(x[2],y[2])-max(x[0],y[0])
    return (overlap_y>=0 and gapx<=1.6*h) or (overlap_x>=0 and gapy<=1.2*h)

def candidates(pages,parsed=None,focus=None):
    if focus is not None: return _v2_candidates(pages,parsed,focus)
    original=_v2_candidates(pages,parsed)
    rows=[r for r in pi.get_index() if r['status'] in ('정상',None)]
    byseq={r['item_seq']:r for r in rows}
    brands=defaultdict(list)
    for r in rows:
        if len(r['brand_name'])>=3 and r['strengths'] and not r['complex_strength']:
            brands[r['brand_name']].append(r)
    trie=NameIndex(brands); hits={r['item_seq']:r for r in original}; verified=[]; observed_groups=[]; ambiguous=[]
    for pn,page in enumerate(pages):
        ts=page['tokens']; ns=[pi.norm(t['text']) for t in ts]
        anchors=[{name for a,b,name in trie.scan(n) if a==0 and (b==len(n) or any(n[b:].startswith(f) for f in pi.FORMS))} for n in ns]
        for i,n in enumerate(ns):
            for brand in anchors[i]:
                # Restrict to contiguous, local evidence; stop at a different product anchor.
                local=[i]
                for j in range(i+1,min(i+5,len(ts))):
                    if anchors[j] or BLOCK.search(ts[j]['text']): break
                    near=_near(ts[local[-1]],ts[j])
                    if near is False: break
                    local.append(j)
                for r in brands[brand]:
                    form=r['dosage_form']; remainder=n[len(brand):]
                    def matches_form(t):
                        if next((f for f in pi.FORMS if t.startswith(f)), '') != form: return False
                        tail=t[len(form):]
                        return not tail or bool(pi.UNIT.match(tail))
                    form_ids=[i] if matches_form(remainder) else [j for j in local[1:] if matches_form(ns[j])]
                    if not form_ids: continue
                    # Do not use package counts or mL as strength; require one unambiguous strength expression.
                    sids=[j for j in local if pi.strength(ts[j]['text'])]
                    observed={s for j in sids for s in pi.strength(ts[j]['text'])}
                    if len(observed)>1:
                        ambiguous.append((r['base_name'],pn,{ts[j]['id'] for j in local})); continue
                    if len(observed)!=1 or len(r['strengths'])!=1: continue
                    # Brand + form must precede strength in native field order (or share field).
                    if min(sids)<min(form_ids): continue
                    ids=sorted(set([i,min(form_ids),*sids])); weak=any(not ts[j].get('bounds') for j in ids)
                    observed_groups.append((r['base_name'],pn,{ts[j]['id'] for j in ids},observed,weak))
                    if observed!=set(r['strengths']): continue
                    ev={'page':pn,'field_ids':[ts[j]['id'] for j in ids],'text':' / '.join(ts[j]['text'] for j in ids),'match_type':'component_unconfirmed','strengths':sorted(observed)}
                    key=r['item_seq']; verified.append((r,pn,set(ev['field_ids'])))
                    if key not in hits or hits[key]['score']<.96:
                        hits[key]={k:r[k] for k in ('item_seq','name','drug_type','status')}|{'match_type':'component_unconfirmed','score':.96,'evidence':[ev],'attribute_status':'strength_matched','coordinate_status':'unverified' if weak else 'local'}
    # Suppress weaker same-occurrence alternatives only when an explicit strength match exists.
    # Unknown strength is NOT a proven contradiction. Preserve independently occurring products.
    for key,h in list(hits.items()):
        r=byseq.get(key)
        if not r: continue
        if h.get('evidence') and all(any(base==r['base_name'] and e['page']==pn and set(e['field_ids']) & ids for base,pn,ids in ambiguous) for e in h['evidence']):
            h.update(match_type='strength_ambiguous',score=.3,selection_blocked=True)
            continue
        conflicts=[]
        for good,pn,ids in verified:
            if good['item_seq']==key or good['base_name']!=r['base_name']: continue
            if r['strengths']==good['strengths']: continue
            conflicts.append((pn,ids))
        if r['strengths'] and not r['complex_strength']:
            conflicts.extend((pn,ids) for base,pn,ids,obs,weak in observed_groups if base==r['base_name'] and obs!=set(r['strengths']) and not weak)
        if conflicts and h.get('evidence') and all(any(e['page']==pn and set(e['field_ids']) & ids for pn,ids in conflicts) for e in h['evidence']):
            hits.pop(key,None)
    return sorted(hits.values(),key=lambda h:(-h['score'],-len(pi.norm(h['name'])),h['name']))[:50]
