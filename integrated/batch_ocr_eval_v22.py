"""Offline batch evaluator for Raw V2 / V2.1. No web server or LLM required."""
import argparse, csv, json, os, time, hashlib, uuid, io
from pathlib import Path
from datetime import datetime
from collections import Counter


def write_csv(path, rows, columns):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore'); w.writeheader(); w.writerows(rows)


def pages_from_payload(payload):
    from pillcare import raw_v1
    pages=[]
    for _,tokens in raw_v1.extract(payload):
        text,order,notes=raw_v1.reconstruct(tokens)
        pages.append(dict(native_text=raw_v1.native_text(tokens),reconstructed_text=text,tokens=tokens,reading_order=order,warnings=notes))
    return pages


def fetch_image(path,cache,delay):
    from PIL import Image
    import httpx
    data=path.read_bytes(); key=hashlib.sha256(data).hexdigest(); dest=cache/(key+'.json')
    if dest.exists(): return json.loads(dest.read_text(encoding='utf-8')),False
    url=os.getenv('CLOVA_OCR_URL',''); secret=os.getenv('CLOVA_OCR_SECRET','')
    if not url.startswith('https://') or not secret: raise ValueError('CLOVA configuration missing')
    with Image.open(io.BytesIO(data)) as im:
        if im.width*im.height>25_000_000: raise ValueError('image exceeds 25 megapixels')
        fmt={'JPEG':'jpg','PNG':'png'}.get(im.format)
        if fmt is None:
            out=io.BytesIO(); im.convert('RGB').save(out,format='PNG'); data=out.getvalue(); fmt='png'
    if len(data)>10*1024*1024: raise ValueError('image exceeds 10 MB')
    msg=dict(version='V2',requestId=str(uuid.uuid4()),timestamp=int(time.time()*1000),images=[dict(format=fmt,name='document')])
    try:
        with httpx.Client(timeout=45) as client:
            r=client.post(url,headers={'X-OCR-SECRET':secret},data={'message':json.dumps(msg)},files={'file':('document.'+fmt,data,'image/'+('jpeg' if fmt=='jpg' else 'png'))})
            if r.status_code>=400: raise ValueError(f'CLOVA HTTP {r.status_code}')
            payload=r.json()
    finally: time.sleep(delay)
    pages_from_payload(payload)  # do not cache failed OCR
    dest.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8'); return payload,True


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True); g.add_argument('--ocr-dir',type=Path); g.add_argument('--image-dir',type=Path)
    p.add_argument('--allow-clova',action='store_true',help='Permit external image transmission, only with de-identified images')
    p.add_argument('--cache',type=Path,default=Path('data/batch_clova_cache')); p.add_argument('--out',type=Path,default=Path('results/batch_ocr'))
    p.add_argument('--labels',type=Path,help='UTF-8 CSV: file,item_seq; repeated file rows allowed')
    p.add_argument('--source-image-dir',type=Path,help='Original image root for exact filename lookup'); p.add_argument('--limit',type=int); p.add_argument('--compare',action='store_true'); p.add_argument('--delay',type=float,default=1.5)
    a=p.parse_args(); root=(a.ocr_dir or a.image_dir)
    if not root.is_dir(): p.error(f'Folder not found: {root}')
    if a.image_dir and not a.allow_clova: p.error('--image-dir requires --allow-clova (external transmission)')
    if a.delay<0 or (a.limit is not None and a.limit<1): p.error('Invalid delay or limit')
    suffixes={'.json'} if a.ocr_dir else {'.jpg','.jpeg','.png','.webp'}
    files=sorted(x for x in root.rglob('*') if x.is_file() and x.suffix.lower() in suffixes)
    if a.limit: files=files[:a.limit]
    if not files: p.error('No matching files')
    from pillcare import db,ocr_match,product_index
    if not os.getenv('DATABASE_URL','').strip() and not Path(os.getenv('PILLCARE_DB',str(db.ROOT/'data'/'pillcare.sqlite3'))).is_file(): p.error('DB file not found')
    labels={}
    if a.labels:
        with a.labels.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f)
            if not {'file','item_seq'}.issubset(reader.fieldnames or []): p.error('Labels require file,item_seq columns')
            for r in reader:
                seq=r['item_seq'].strip(); file=r['file'].strip().replace('\\','/')
                if seq and file: labels.setdefault(file,set()).add(seq)
    # Snapshot the derived index for this run; the database should not be edited during evaluation.
    fingerprint,count=product_index.ensure(); snapshot=product_index.get_index(); product_index.get_index=lambda: snapshot
    with db.connect() as c: known={str(r['item_seq']) for r in db.execute(c,'SELECT item_seq FROM products')}
    run=a.out/(datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6]); run.mkdir(parents=True)
    if a.image_dir: a.cache.mkdir(parents=True,exist_ok=True)
    from pillcare.name_v22 import DrugNameEngine
    engine=DrugNameEngine(snapshot)
    methods={'v2.2':engine.candidates};
    if a.compare: methods={'v2':ocr_match._v2_candidates,'v2.1':ocr_match.candidates,**methods}
    image_lookup={}
    if a.source_image_dir:
        if not a.source_image_dir.is_dir(): p.error('Original image folder not found')
        for im in sorted(a.source_image_dir.rglob('*')):
            if im.is_file() and im.suffix.lower() in {'.jpg','.jpeg','.png','.webp','.bmp','.tif','.tiff'}:
                image_lookup.setdefault(im.stem.casefold(),[]).append(im)
    def source_info(path):
        if a.image_dir:
            return dict(original_image_filename=path.name,original_image_path=path.relative_to(root).as_posix(),image_filename_status='verified',ocr_json_filename='')
        stem=path.stem
        if stem.lower().endswith('_ocr'): stem=stem[:-4]
        matches=image_lookup.get(stem.casefold(),[])
        return dict(original_image_filename=matches[0].name if len(matches)==1 else '',original_image_path=matches[0].relative_to(a.source_image_dir).as_posix() if len(matches)==1 else '',image_filename_status='verified' if len(matches)==1 else 'ambiguous' if matches else 'unresolved',ocr_json_filename=path.name,image_stem=stem)
    source_map={path.relative_to(root).as_posix():source_info(path) for path in files}
    rows=[]; candidates=[]; errors=[]; calls=0
    with (run/'details.jsonl').open('w',encoding='utf-8') as detail:
        for n,path in enumerate(files,1):
            file=path.relative_to(root).as_posix(); expected=labels.get(file,set()); print(f'[{n}/{len(files)}] {file}',flush=True)
            try:
                start=time.perf_counter()
                if a.ocr_dir: payload=json.loads(path.read_text(encoding='utf-8-sig')); fresh=False
                else: payload,fresh=fetch_image(path,a.cache,a.delay); calls+=int(fresh)
                pages=pages_from_payload(payload); ocr_ms=round((time.perf_counter()-start)*1000,2)
            except Exception as e:
                errors.append(dict(file=file,model='input',error=type(e).__name__,message=str(e)[:300] if not a.image_dir else 'OCR input/API failure; check config or image'))
                for model in methods: rows.append(dict(file=file,model=model,status='error',expected=';'.join(sorted(expected))))
                continue
            for model,fn in methods.items():
                try:
                    start=time.perf_counter(); hits=fn(pages); ms=round((time.perf_counter()-start)*1000,2)
                    eligible=[h for h in hits if not h.get('selection_blocked')]; ids=[str(h['item_seq']) for h in eligible]; top=eligible[0] if eligible else {}
                    # Single-label Top-k; for multiple labels report coverage separately.
                    single=len(expected)==1; top1=int(bool(expected.intersection(ids[:1]))) if single else ''; top5=int(bool(expected.intersection(ids[:5]))) if single else ''
                    status='no_candidate' if not eligible else 'candidate_found'
                    if expected:
                        if not expected<=known: status='label_not_in_db'
                        elif expected<=set(ids): status='all_expected_found'
                        elif not expected.intersection(ids): status='expected_missing'
                        else: status='partial_expected_found'
                    row=dict(file=file,model=model,status=status,expected=';'.join(sorted(expected)),top1_seq=top.get('item_seq',''),top1_name=top.get('name',''),candidate_count=len(eligible),blocked_count=len(hits)-len(eligible),top1_correct=top1,top5_correct=top5,expected_count=len(expected),expected_found=len(expected.intersection(ids)) if expected else '',matching_ms=ms,input_ms=ocr_ms,clova_fresh=int(fresh))
                    rows.append(row)
                    for rank,h in enumerate(hits,1): candidates.append(dict(file=file,model=model,rank=rank,item_seq=h['item_seq'],name=h['name'],match_type=h.get('match_type'),score=h.get('score'),selection_blocked=bool(h.get('selection_blocked')),expected_match=int(str(h['item_seq']) in expected) if expected else '',evidence=json.dumps(h.get('evidence',[]),ensure_ascii=False)))
                    detail.write(json.dumps(dict(**row,**source_map[file],pages=pages,candidates=hits),ensure_ascii=False)+'\n'); detail.flush()
                except Exception as e:
                    errors.append(dict(file=file,model=model,error=type(e).__name__,message=str(e)[:300])); rows.append(dict(file=file,model=model,status='error',expected=';'.join(sorted(expected))))
    for rec in rows+candidates+errors: rec.update(source_map[rec['file']])
    source_cols='original_image_filename original_image_path image_filename_status ocr_json_filename image_stem'.split()
    cols='file model status expected top1_seq top1_name candidate_count blocked_count top1_correct top5_correct expected_count expected_found matching_ms input_ms clova_fresh'.split()
    cols=source_cols+cols
    write_csv(run/'results.csv',rows,cols); write_csv(run/'candidates.csv',candidates,source_cols+'file model rank item_seq name match_type score selection_blocked expected_match evidence'.split()); write_csv(run/'review.csv',[r for r in rows if r['status'] not in ('all_expected_found',) or r.get('top1_correct')==0 or r.get('candidate_count',0)>1 or r.get('blocked_count',0)>0],cols); write_csv(run/'errors.csv',errors,source_cols+['file','model','error','message'])
    write_csv(run/'labels_template.csv',[{'file':path.relative_to(root).as_posix(),'item_seq':'',**source_map[path.relative_to(root).as_posix()]} for path in files],source_cols+['file','item_seq'])
    report=dict(image_filename_status_counts=dict(Counter(v['image_filename_status'] for v in source_map.values())),products=count,index_fingerprint=fingerprint,files=len(files),successful_new_clova_responses=calls,labels_matched=sum(path.relative_to(root).as_posix() in labels for path in files),models={})
    for model in methods:
        rs=[r for r in rows if r['model']==model]; valid=[r for r in rs if r['status']!='error']; single=[r for r in valid if r.get('top1_correct') in (0,1)]; labeled_total=sum(bool(labels.get(path.relative_to(root).as_posix())) for path in files)
        report['models'][model]=dict(status_counts=dict(Counter(r['status'] for r in rs)),candidate_rate=sum(r.get('candidate_count',0)>0 for r in rs)/len(rs),single_label_evaluated=len(single),labeled_files=labeled_total,top1=sum(r['top1_correct'] for r in single)/len(single) if single else None,top5=sum(r['top5_correct'] for r in single)/len(single) if single else None,mean_matching_ms=sum(r['matching_ms'] for r in valid)/len(valid) if valid else None)
    (run/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8'); print(json.dumps(report,ensure_ascii=False,indent=2)); print(run.resolve())

if __name__=='__main__': main()
