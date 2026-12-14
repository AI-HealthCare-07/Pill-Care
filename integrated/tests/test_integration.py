import os,tempfile,unittest,asyncio
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from pillcare import db,service
from pillcare.main import app
class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.env=patch.dict(os.environ,{'PILLCARE_DB':str(Path(self.tmp.name)/'test.sqlite3'),'DATABASE_URL':'','CLOVA_OCR_URL':'','CLOVA_OCR_SECRET':''});self.env.start();db.init()
        with db.connect() as c:
            db.upsert(c,'TEST1','테스트정','전문의약품','정상','mfds',{'precautions':'복용 후 졸음이 나타날 수 있으므로 운전하지 않도록 한다.','dosage':'1회 1정, 1일 2회.'})
            db.upsert(c,'TEST1','테스트정',None,None,'edrug',{'복용법(E)':'공식 예시'})
            db.upsert(c,'TEST2','테스트액','일반의약품','취하','mfds',{})
            db.upsert(c,'TEST3','미확인정','일반의약품','정상','mfds',{})
        self.client=TestClient(app);self.client.__enter__()
    def tearDown(self):self.client.__exit__(None,None,None);self.env.stop();self.tmp.cleanup()
    def test_search_and_sources(self):
        c=self.client;self.assertEqual(c.get('/api/health').json()['products'],3);self.assertEqual(len(c.get('/api/drugs?q=테스트').json()),1);self.assertEqual(len(c.get('/api/drugs?q=테스트&inactive=true').json()),2);self.assertEqual(set(db.get('TEST1')['sources']),{'mfds','edrug'});self.assertEqual(c.get('/api/drugs/invalid').status_code,404)
    def test_warning(self):
        c=self.client;d=c.get('/api/drugs/TEST1').json();self.assertIn('DW-01',d['warnings']['codes']);self.assertIn('DW-02',d['warnings']['codes']);self.assertEqual(c.get('/api/drugs/TEST3').json()['warnings']['codes'],['DW-04']);self.assertEqual(d['warnings']['evidence'][0]['offset'],0)
    def test_chat_and_safety(self):
        c=self.client;r=c.post('/api/chat',json={'ids':['TEST1'],'question':'졸음 주의사항은?'}).json();self.assertEqual(r['engine'],'rule');self.assertTrue(r['evidence']);r=c.post('/api/chat',json={'ids':[],'question':'호흡곤란'}).json();self.assertEqual(r['engine'],'safety');self.assertIn('119',r['answer']);self.assertFalse(c.post('/api/chat',json={'ids':['TEST1'],'question':'오늘 날씨는?'}).json()['evidence'])
    def test_ocr(self):
        payload={'images':[{'inferResult':'SUCCESS','fields':[{'inferText':'처방전','inferConfidence':.99,'boundingPoly':{'vertices':[{'x':0,'y':0},{'x':100,'y':0},{'x':100,'y':20},{'x':0,'y':20}]},'lineBreak':True}]}]};r=service.parse_payload(payload);self.assertIn('처방전',r['raw_pages'][0]['native_text']);self.assertIsNone(r['structured']);self.assertEqual(service.parse_payload(payload,'v97')['structured']['schema_version'],'ocr_v9.7');self.assertEqual(self.client.post('/api/ocr',files={'file':('x.png',b'x','image/png')}).status_code,400)
    def test_ocr_db_candidates(self):
        from pillcare.ocr_match import candidates
        p=[{'tokens':[{'id':0,'text':'제조사명','line_break':True},{'id':1,'text':'테스트정','line_break':True},{'id':2,'text':'테스트액','line_break':True}]}]
        result=candidates(p,{})
        self.assertEqual([r['item_seq'] for r in result],['TEST1'])
        self.assertEqual(result[0]['evidence'][0]['field_ids'],[1])
        self.assertEqual(candidates([{'tokens':[{'id':0,'text':'제조사명'}]}],{}),[])
    def test_local_ui(self):self.assertEqual(self.client.get('/').status_code,200);self.assertEqual(self.client.post('/api/chat',headers={'Origin':'https://example.com'},json={'ids':[],'question':'운전'}).status_code,403)
if __name__=='__main__':unittest.main()
