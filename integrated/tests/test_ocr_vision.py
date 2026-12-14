import unittest, asyncio, os
from unittest.mock import patch
from pillcare import ocr_vision
class VisionTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(ocr_vision.validate_names('```json\n{"names":["예시정", "예시정", 5]}\n```'),['예시정'])
    def test_db_candidates(self):
        with patch.object(ocr_vision.db,'search',return_value=[{'item_seq':'A','name':'예시정','status':'정상'},{'item_seq':'B','name':'예시정10mg','status':'정상'}]):
            r=ocr_vision.match_names(['예시정']); self.assertEqual([x['match_type'] for x in r],['vision_exact','vision_partial'])
    def test_disabled(self):
        self.assertEqual(asyncio.run(ocr_vision.analyze(b'', 'jpg','none'))['status'],'disabled')
    def test_missing_key(self):
        with patch.dict(os.environ,{'OPENAI_API_KEY':''}):
            self.assertEqual(asyncio.run(ocr_vision.analyze(b'', 'jpg','openai'))['status'],'missing_config')
