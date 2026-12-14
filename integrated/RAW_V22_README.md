# Raw V2.2 offline name extraction
Requires existing Raw V2.1 patch and SQLite DB. No web changes. Reuses product_search_index, builds expanded aliases and Jamo lookup in memory once per run.
Run from Pill-Care-Integrated:
```powershell
$OCR_PATH = "D:\AI헬스케어\파이널\OCR\results\clova_raw"
$IMAGE_PATH = "D:\AI헬스케어\파이널\data\New_Sample"
.\.venv\Scripts\python.exe batch_ocr_eval_v22.py --ocr-dir "$OCR_PATH" --source-image-dir "$IMAGE_PATH" --limit 20
.\.venv\Scripts\python.exe batch_ocr_eval_v22.py --ocr-dir "$OCR_PATH" --source-image-dir "$IMAGE_PATH"
```
--compare optionally runs both old models, slower. --labels accepts original file,item_seq format.
Original image names are resolved by exact case-insensitive stem (remove _ocr) from the image root. Duplicates or missing files are not guessed. All CSVs and details JSONL include original_image_filename, original_image_path, image_filename_status, ocr_json_filename, image_stem. summary records counts.
All candidates require confirmation. Strength mismatch blocks that occurrence, unknown strength does not. Scores are ranking heuristics, not probabilities. No ingredient-only or barcode search. No new API calls in --ocr-dir mode.
Regression: actual saved OCR pages from 4 examples with 7 known database products, not a full database accuracy test.
Run `python -m unittest discover -s tests -p test_v22_name.py -v`.
