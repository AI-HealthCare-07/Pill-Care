
import unittest
import test_raw_pipeline as helper
from test_raw_pipeline import payload
from pillcare import db,service,ocr_match
class DictionaryTests(unittest.TestCase):
    def setUp(self):
        self.helper=helper.RawTests()
        self.helper.setUp()
        self.addCleanup(self.helper.tearDown)
        with db.connect() as c:
            for seq,name in [('K','코푸시럽'),('KS','코푸시럽에스'),('T','타이레놀정500밀리그람(아세트아미노펜)')]:
                db.upsert(c,seq,name,'전문의약품','정상','mfds',{})
    def test_split_missing_coordinates(self):
        d=service.parse_payload(payload('20mL×12포','진해 거담제','코푸','시럽','Sugar Free','유한양행'))
        self.assertEqual(d['db_candidates'][0]['item_seq'],'K')
        self.assertEqual(d['db_candidates'][0]['match_type'],'joined_unconfirmed')
        self.assertEqual(d['db_candidates'][0]['evidence'][0]['field_ids'],[2,3])
    def test_vertical(self):
        p=payload('코푸','시럽')
        for i,f in enumerate(p['images'][0]['fields']):
            y=i*24
            f['boundingPoly']={'vertices':[{'x':0,'y':y},{'x':80,'y':y+20}]}
        self.assertEqual(service.parse_payload(p)['db_candidates'][0]['match_type'],'exact_normalized')
    def test_longest(self):
        self.assertEqual([d['item_seq'] for d in service.parse_payload(payload('코푸시럽에스'))['db_candidates']],['KS'])
    def test_inside_field(self):
        self.assertEqual(service.parse_payload(payload('제품명: 코푸시럽'))['db_candidates'][0]['match_type'],'substring_unconfirmed')
    def test_no_cross_page(self):
        p=payload('코푸');p['images']+=payload('시럽')['images']
        self.assertFalse(service.parse_payload(p)['db_candidates'])
    def test_distant(self):
        p=payload('코푸','시럽')
        for i,f in enumerate(p['images'][0]['fields']):
            y=i*1000
            f['boundingPoly']={'vertices':[{'x':0,'y':y},{'x':80,'y':y+20}]}
        self.assertFalse(service.parse_payload(p)['db_candidates'])
    def test_db_update(self):
        self.assertFalse(service.parse_payload(payload('신규예시캡슐'))['db_candidates'])
        with db.connect() as c: db.upsert(c,'NEW','신규예시캡슐',None,'정상','mfds',{})
        self.assertEqual(service.parse_payload(payload('신규예시캡슐'))['db_candidates'][0]['item_seq'],'NEW')
    def test_index(self):
        self.assertEqual(set(ocr_match.NameIndex(['코푸','코푸시럽','시럽']).scan('코푸시럽')), {(0,2,'코푸'),(0,4,'코푸시럽'),(2,4,'시럽')})
