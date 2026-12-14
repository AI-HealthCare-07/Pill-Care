import unittest
import test_raw_pipeline as helper
from test_raw_pipeline import payload
from pillcare import db,service,product_index
class V21Tests(unittest.TestCase):
    def setUp(self):
        self.helper=helper.RawTests();self.helper.setUp();self.addCleanup(self.helper.tearDown)
        with db.connect() as c:
            for seq,name in [('200500257','자이데나정200밀리그램(유데나필)'),('200500258','자이데나정100밀리그램(유데나필)'),('201005841','자이데나정50밀리그램(유데나필)'),('201309741','자이데나정75밀리그램(유데나필)'),('201704746','크라비트점안액1.5%(레보플록사신수화물)'),('200109567','크라비트점안액(레보플록사신 수화물)'),('196900130','코푸시럽')]:
                db.upsert(c,seq,name,'전문의약품','정상','mfds',{})
    def run_fields(self,texts,boxes=None):
        p=payload(*texts)
        if boxes:
            for f,(x,y,r,b) in zip(p['images'][0]['fields'],boxes): f['boundingPoly']={'vertices':[{'x':x,'y':y},{'x':r,'y':b}]}
        return service.parse_payload(p)['db_candidates']
    def test_zydena(self):
        rows=self.run_fields(['R','자이데나','정','200 mg','유데나필 4정(2정 X 2)','ROST'],[(850,270,880,300),(130,290,900,440),(920,360,975,430),(990,340,1350,450),(140,550,800,620),(150,840,530,910)])
        self.assertEqual([r['item_seq'] for r in rows],['200500257'])
        self.assertIn('200mg',rows[0]['evidence'][0].get('strengths',[]))
    def test_zydena_missing_coords(self):
        self.assertEqual(self.run_fields(['자이데나','정','200 mg','유데나필 4정'])[0]['item_seq'],'200500257')
    def test_cravit(self):
        self.assertEqual([r['item_seq'] for r in self.run_fields(['크라비트 R','점안액 1.5%','(레보플록사신수화물)','5mL','1.5%'])],['201704746'])
    def test_cofu(self):
        self.assertEqual(self.run_fields(['코푸','시럽'])[0]['item_seq'],'196900130')
    def test_distant_strength(self):
        self.assertFalse(self.run_fields(['자이데나','정','200mg'],[(0,0,100,20),(105,0,120,20),(0,1000,100,1020)]))
    def test_other_product_anchor(self):
        self.assertNotIn('200500257',[r['item_seq'] for r in self.run_fields(['자이데나','정','크라비트점안액','200mg'])])
    def test_multiple_strengths(self):
        rows=self.run_fields(['자이데나','정','200mg','100mg']); self.assertTrue(all(r.get('selection_blocked') for r in rows))
    def test_index_preserve_update(self):
        key,n=product_index.ensure()
        with db.connect() as c:
            self.assertEqual(db.execute(c,'SELECT COUNT(*) AS n FROM products').fetchone()['n'],n)
            db.upsert(c,'NEW','새예시정2mg','전문의약품','정상','mfds',{})
        key2,n2=product_index.ensure();self.assertNotEqual(key,key2);self.assertEqual(n2,n+1)
    def test_units(self):
        self.assertEqual(product_index.strength('0.2g'),('200mg',));self.assertEqual(product_index.strength('5mL 4정'),())
    def test_unknown_strength(self):
        row=product_index.derive(dict(name='크라비트점안액(레보플록사신 수화물)',item_seq='X'))
        self.assertEqual(row['strengths'],[]);self.assertIsNone(row['manufacturer'])
