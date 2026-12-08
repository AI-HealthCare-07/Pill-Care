import argparse
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_SOURCE = ROOT.parent / 'OCR' / 'results' / 'clova_raw'

def extract(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get('images'), list):
        raise ValueError('Expected CLOVA response with images list')
    if not payload['images']:
        raise ValueError('Empty images list')
    for page in payload['images']:
        if page.get('inferResult', 'SUCCESS') != 'SUCCESS':
            raise ValueError(str(page.get('message', 'OCR failed')))
        fields = page.get('fields')
        if not isinstance(fields, list):
            raise ValueError('Missing fields list')
        tokens = []
        for i, field in enumerate(fields):
            value = field.get('inferText')
            if not isinstance(value, str):
                raise ValueError(f'Missing inferText at field {i}')
            vertices = field.get('boundingPoly', {}).get('vertices', [])
            bounds = None
            if vertices and all(isinstance(v.get(k), (int, float)) for v in vertices for k in ('x','y')):
                xs = [v['x'] for v in vertices]; ys = [v['y'] for v in vertices]
                bounds = [min(xs), min(ys), max(xs), max(ys)]
            tokens.append(dict(id=i, text=value, confidence=field.get('inferConfidence'), vertices=vertices, bounds=bounds, line_break=field.get('lineBreak')))
        yield page, tokens

def native_text(tokens):
    return ''.join(t['text'] + ('\n' if t['line_break'] is True else ' ' if i < len(tokens)-1 else '') for i,t in enumerate(tokens))

def reconstruct(tokens):
    # Conservative geometric baseline; not a table or multi-column parser.
    if any(t['bounds'] is None for t in tokens):
        return native_text(tokens), [t['id'] for t in tokens], ['missing_coordinates_native_order']
    rows = []
    for t in sorted(tokens, key=lambda t: ((t['bounds'][1]+t['bounds'][3])/2,t['bounds'][0],t['id'])):
        x,y,r,b = t['bounds']; cy=(y+b)/2; h=max(1,b-y)
        candidates = [row for row in rows if abs(cy-row['cy']) <= .45*min(h,row['h'])]
        if candidates:
            row=min(candidates,key=lambda row: abs(cy-row['cy']))
            row['tokens'].append(t)
            row['cy']=statistics.median((a['bounds'][1]+a['bounds'][3])/2 for a in row['tokens'])
            row['h']=statistics.median(max(1,a['bounds'][3]-a['bounds'][1]) for a in row['tokens'])
        else:
            rows.append(dict(cy=cy,h=h,tokens=[t]))
    lines=[]; order=[]
    for row in sorted(rows,key=lambda r:r['cy']):
        ts=sorted(row['tokens'],key=lambda t:(t['bounds'][0],t['id']))
        lines.append(' '.join(t['text'] for t in ts)); order.extend(t['id'] for t in ts)
    assert sorted(order)==list(range(len(tokens)))
    return '\n'.join(lines), order, ['geometric_order_unverified']

def run(source, output):
    files=sorted(source.rglob('*.json'))
    if not files: raise SystemExit(f'No JSON files: {source}')
    report=[]
    for path in files:
        rel=path.relative_to(source).with_suffix('')
        try:
            payload=json.loads(path.read_text(encoding='utf-8-sig'))
            pages=[]
            for page,tokens in extract(payload):
                reconstructed,order,warnings=reconstruct(tokens)
                pages.append(dict(name=page.get('name'),tokens=tokens,native_text=native_text(tokens),reconstructed_text=reconstructed,reading_order=order,warnings=warnings))
            for folder,suffix,content in [('raw_ocr','.json',path.read_text(encoding='utf-8-sig')),('json','.json',json.dumps(dict(source=str(path),pages=pages),ensure_ascii=False,indent=2)),('txt','.txt','\n\n'.join(p['native_text'] for p in pages)),('reconstructed','.txt','\n\n'.join(p['reconstructed_text'] for p in pages))]:
                dest=output/folder/rel.parent/(rel.name+suffix); dest.parent.mkdir(parents=True,exist_ok=True); dest.write_text(content,encoding='utf-8')
            report.append(dict(file=str(rel),status='ok',tokens=sum(len(p['tokens']) for p in pages)))
        except Exception as exc:
            report.append(dict(file=str(rel),status='error',error=str(exc)))
    dest=output/'evaluation'/'run_summary.json'; dest.parent.mkdir(parents=True,exist_ok=True); dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    ok=[r for r in report if r['status']=='ok']; print(f'Files: {len(files)} | OK: {len(ok)} | Errors: {len(files)-len(ok)} | Tokens: {sum(r["tokens"] for r in ok)}'); print(dest)

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--source',type=Path,default=DEFAULT_SOURCE); parser.add_argument('--output',type=Path,default=ROOT/'results'); args=parser.parse_args(); run(args.source,args.output)
