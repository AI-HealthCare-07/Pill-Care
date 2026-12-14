"""Drug-name only matcher. All output is unconfirmed; no clinical inference."""
import re, unicodedata
from collections import defaultdict, Counter
from difflib import SequenceMatcher
from . import product_index as pi
from .ocr_match import NameIndex, BLOCK

def norm(s):
    s=unicodedata.normalize('NFKC',s)
    s=re.sub(r'(?<=\d)\s*(?:rng|rmg)(?![a-z])','mg',s,flags=re.I)
    return pi.norm(s)
def jamo(s): return unicodedata.normalize('NFD',s)
def grams(s): return set(s[i:i+2] for i in range(len(s)-1))
def near(a,b):
    x,y=a.get('bounds'),b.get('bounds')
    if not x or not y: return False
    h=max(1,x[3]-x[1],y[3]-y[1])
    gx=max(0,y[0]-x[2],x[0]-y[2]); gy=max(0,y[1]-x[3],x[1]-y[3])
    ox=min(x[2],y[2])-max(x[0],y[0]); oy=min(x[3],y[3])-max(x[1],y[1])
    return (oy>=0 and gx<=1.3*h) or (ox>=0 and gy<=1.0*h)
def form_of(s):
    return next((f for f in pi.FORMS if s==f or (s.startswith(f) and pi.strength(s[len(f):]))),'')
def strengths(s): return set(pi.strength(norm(s)))
class DrugNameEngine:
    def __init__(self, rows):
        self.rows={str(r['item_seq']):r for r in rows if r.get('status') in ('정상',None)}
        self.alias=defaultdict(dict)
        self.inv=defaultdict(set)
        for k,r in self.rows.items():
            for field,score in [('normalized_name',1.),('short_name',.96),('base_name',.88),('brand_name',.76)]:
                a=norm(r.get(field) or '')
                if len(a)<2 or (field=='brand_name' and len(a)<3) or not re.search('[가-힣]',a): continue
                if a in pi.FORMS or BLOCK.search(a): continue
                self.alias[a][k]=max(score,self.alias[a].get(k,0))
        self.trie=NameIndex(self.alias)
        for a,rs in self.alias.items():
            if 4<=len(a)<=24 and not re.search(r'\d',a):
                for g in grams(jamo(a)): self.inv[g].add(a)
    def fuzzy(self,n):
        if not re.fullmatch('[가-힣]{4,24}',n): return []
        j=jamo(n); gs=grams(j)
        counts=Counter(a for g in gs for a in self.inv.get(g,()))
        hits=[]
        for a,c in counts.most_common(60):
            if abs(len(a)-len(n))>1 or c<max(2,len(gs)//2): continue
            ratio=SequenceMatcher(None,j,jamo(a),autojunk=False).ratio()
            if ratio>=.90: hits.append((a,ratio))
        return sorted(hits,key=lambda x:(-x[1],x[0]))[:3]
    def candidates(self,pages):
        hits={}
        for pn,page in enumerate(pages):
            ts=page['tokens']; ns=[norm(t['text']) for t in ts]
            anchors=[]
            for i,n in enumerate(ns):
                found=[]
                if n and not BLOCK.search(ts[i]['text']):
                    if n in self.alias: found.append((n,1.,[i],False))
                    # Prefix only with a recognizable form/strength suffix, never arbitrary substring.
                    for a,b,name in self.trie.scan(n):
                        if a==0 and b<len(n) and len(name)>=3 and (form_of(n[b:]) or pi.strength(n[b:]) and re.match(r'\d',n[b:])):
                            found.append((name,1.,[i],False))
                    # Join adjacent name fragments, including different font sizes.
                    group=[i]
                    for j in range(i+1,min(i+5,len(ts))):
                        if ts[j]['text'].strip().lower() in ('r','®','™'): continue
                        if BLOCK.search(ts[j]['text']) or not near(ts[group[-1]],ts[j]): break
                        group.append(j)
                        joined=''.join(ns[k] for k in group)
                        if joined in self.alias: found.append((joined,1.,group[:],False))
                    if not found:
                        found.extend((a,ratio,[i],True) for a,ratio in self.fuzzy(n))
                anchors.append(found)
            for i,found in enumerate(anchors):
                for alias,ratio,ids,fuzzy in found:
                    # Local evidence only. Stop at a different product anchor.
                    local=set(ids)
                    for j in range(i+1,min(i+7,len(ts))):
                        if j in local: continue
                        if ts[j]['text'].strip().lower() in ('r','®','™'): continue
                        if BLOCK.search(ts[j]['text']): break
                        if anchors[j] and not any(set(self.alias[a]) & set(self.alias[alias]) for a,_,_,_ in anchors[j]): break
                        if not any(near(ts[k],ts[j]) for k in local): continue
                        local.add(j)
                    ordered=sorted(local)
                    # Preserve split numeric/unit evidence (200 + mg or rng).
                    obs=set(); observed_forms=set()
                    for j in ordered:
                        obs |= strengths(ts[j]['text'])
                        if form_of(ns[j]): observed_forms.add(form_of(ns[j]))
                        if j+1 in local and re.fullmatch(r'\d+(?:\.\d+)?',ns[j]) and near(ts[j],ts[j+1]):
                            obs |= strengths(ts[j]['text']+' '+ts[j+1]['text'])
                    for k,base in self.alias[alias].items():
                        r=self.rows[k]; st=set(r.get('strengths',[])); form=r.get('dosage_form','')
                        # Missing strength is not a contradiction. Multiple strengths are ambiguous.
                        mismatch=bool(len(obs)==1 and len(st)==1 and not r.get('complex_strength') and obs!=st)
                        match=bool(len(obs)==1 and obs==st and not r.get('complex_strength'))
                        form_match=form in observed_forms
                        form_conflict=bool(len(observed_forms)==1 and form and not form_match)
                        score=base if not fuzzy else min(.69,base*ratio*.77)
                        score+=.10*match+.035*form_match
                        if obs and not st: score-=.06
                        if form_conflict: score-=.12
                        ev=dict(page=pn,field_ids=[ts[j]['id'] for j in ordered],name_field_ids=[ts[j]['id'] for j in ids],text=' / '.join(ts[j]['text'] for j in ordered),matched_name=alias,observed_strengths=sorted(obs),strength_status='conflict' if mismatch else 'matched' if match else 'unverified',form_status='matched' if form_match else 'unverified',match_type='name_fuzzy_unconfirmed' if fuzzy else 'name_alias_unconfirmed')
                        h=dict(item_seq=k,name=r['name'],drug_type=r.get('drug_type'),status=r.get('status'),match_type=ev['match_type'],score=round(score,4),selection_blocked=mismatch,evidence=[ev])
                        old=hits.get(k)
                        if old is None or (not mismatch,score)>(not old['selection_blocked'],old['score']): hits[k]=h
        return sorted(hits.values(),key=lambda h:(h['selection_blocked'],-h['score'],h['name'],h['item_seq']))[:50]
