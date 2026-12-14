import unittest, tempfile, os, asyncio, json
from pathlib import Path
from unittest.mock import patch
from pillcare import service, db, ocr_llm, ocr_match
from pillcare.main import app
from fastapi.testclient import TestClient

def payload(*texts):
    return {"images":[{"inferResult":"SUCCESS","fields":[{"inferText":t,"lineBreak":True,"inferConfidence":.98} for t in texts]}]}
class RawTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"PILLCARE_DB":str(Path(self.tmp.name)/"db.sqlite"),"DATABASE_URL":""})
        self.env.start();db.init()
        with db.connect() as c:
            for seq,name in [('A','가나다라마바정'),('B','가나다라마바정10mg'),('C','가나다라마바정20mg')]:
                db.upsert(c,seq,name,'전문의약품','정상','mfds',{})
    def tearDown(self):
        self.env.stop();self.tmp.cleanup()
    def test_raw_never_calls_v97(self):
        with patch.object(service.ocr_v97,'parse_clova',side_effect=AssertionError('unexpected')):
            for mode in ('raw','hybrid','openai','anthropic'):
                d=service.parse_payload(payload('제조원 가나다회사','가나다라마바정'),mode)
                self.assertIsNone(d['structured'])
                self.assertEqual(d['db_candidates'][0]['item_seq'],'A')
                self.assertIn('제조원',d['raw_pages'][0]['native_text'])
    def test_strength(self):
        d=service.parse_payload(payload('가나다라마바정10mg'))
        self.assertEqual([x['item_seq'] for x in d['db_candidates']],['B'])
    def test_strength_missing(self):
        d=service.parse_payload(payload('가나다라마바정'))
        self.assertEqual({x['item_seq']:x['match_type'] for x in d['db_candidates']},{'A':'exact_normalized','B':'strength_unconfirmed','C':'strength_unconfirmed'})
    def test_fuzzy(self):
        d=service.parse_payload(payload('가나다라마사정'))
        self.assertEqual(d['db_candidates'][0]['match_type'],'fuzzy_unconfirmed')
    def test_parenthetical_alias(self):
        with db.connect() as c:
            db.upsert(c,'D','예시정500밀리그램(예시성분)','일반의약품','정상','mfds',{})
        d=service.parse_payload(payload('예시정500mg'))
        self.assertEqual(d['db_candidates'][0]['match_type'],'alias_unconfirmed')
    def test_llm_grounded(self):
        p=service.parse_payload(payload('제조원 가나다','가나다라마바정','1일 2회'))['raw_pages']
        d=ocr_llm.validate(json.dumps({'products':[{'page':0,'field_ids':[1]},{'page':0,'field_ids':[99]},{'page':0,'field_ids':[0]},{'page':0,'field_ids':[1,2]}],'dosage':[{'page':0,'field_ids':[2]}]}),p)
        self.assertEqual(d['products'],[{'page':0,'field_ids':[1],'text':'가나다라마바정'}])
        self.assertEqual(d['dosage'][0]['text'],'1일 2회')
    def test_consent(self):
        with TestClient(app) as c, patch.object(service,'recognize') as f:
            resp=c.post('/api/ocr',files={'file':('x.jpg',b'x','image/jpeg')},data={'mode':'openai'})
            self.assertEqual(resp.status_code,400);f.assert_not_called()
    def test_disabled_llm(self):
        self.assertEqual(asyncio.run(ocr_llm.analyze([], 'none'))['status'],'disabled')
