# Raw V2 / V2.1 batch evaluation
Copy `batch_ocr_eval.py` into the root of the existing Raw V2.1 project. No frontend or Uvicorn required. The existing database and matchers are reused. Stop database imports during evaluation. The derived index may be rebuilt; official source tables are not changed.

## Offline (recommended)
```powershell
.\.venv\Scripts\python.exe batch_ocr_eval.py --ocr-dir "D:\AI헬스케어\파이널\OCR\results\clova_raw" --compare --limit 20
```
Use the actual folder containing CLOVA JSON responses (`images[].fields[]`). Remove `--limit 20` for all files. Only `--compare` enables the additional V2 baseline. No LLM or OCR API calls are made in JSON mode.

## Labels
Use `labels_template.csv` from the output folder. Fill in `item_seq` with independently verified official product codes. Keep `file` as the exact relative input filename, including extension. For multiple products, use multiple rows with the same filename. Run with `--labels "path\labels.csv"`. Without labels candidate rate is not accuracy. Top1/Top5 are calculated on single-label records with successful processing (including products missing from DB); errors and multi-product records are counted separately. Candidate ranks exclude selection-blocked candidates for metric calculation. Multi-product coverage is reported in `expected_count` and `expected_found`.

## Image input if raw JSON is unavailable
Only use de-identified pictures for which external transmission is permitted. CLOVA requests may incur charges. WebP inputs are converted to PNG when needed. Successful OCR responses are cached by source-image SHA-256. API failures are not cached. No automatic retries. `--limit 10` recommended first.
```powershell
.\.venv\Scripts\python.exe batch_ocr_eval.py --image-dir "D:\path\images" --allow-clova --compare --limit 10
```

## Outputs
A new timestamped folder under `results/batch_ocr` each run: results.csv, candidates.csv, review.csv, errors.csv, labels_template.csv, details.jsonl, summary.json. CSV uses UTF-8 BOM. JSONL contains original OCR text, tokens and candidate evidence; do not commit personal information or share unredacted results. Review.csv includes unlabeled records and ambiguous/multiple candidates. No final product selection is performed. Match score is not a probability. Existing matching algorithms are unchanged; V2 and V2.1 may reconstruct their internal search structures for each image. No live CLOVA calls or full 42,645-product/485-image evaluation were performed here. A local five-input mock smoke test passed (three labeled product examples, one unknown, one malformed JSON). Its accuracy is not representative of real images.
