import json,unittest
from pathlib import Path
from pillcare.name_v22 import DrugNameEngine
class TestActualOCR(unittest.TestCase):
    def test_actual_cases(self):
        data=json.loads(Path(__file__).with_name("v22_actual_cases.json").read_text(encoding="utf8"))
        e=DrugNameEngine(data["rows"])
        expected={"00007":"196900130","00022":"200500257","00025":"200500258","00062":"201704746"}
        for file,pages in data["cases"].items():
            with self.subTest(file=file):
                hits=e.candidates(pages)
                self.assertTrue(hits)
                self.assertFalse(hits[0]["selection_blocked"])
                self.assertEqual(hits[0]["item_seq"],expected[file.split("_")[1]])
if __name__=="__main__": unittest.main()
