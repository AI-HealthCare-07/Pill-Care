"""OCR 파트(조예진) Raw V2.2 약 이름 엔진.

feature/integrated-v1.1의 integrated/pillcare/ 원본 파일을 그대로 가져왔다 (raw_v1, ocr_match, name_v22,
product_index, drug_text). 원본은 SQLite(products 테이블)를 쓰지만, 팀 백엔드에서는 PostgreSQL drugs 테이블에서
제품 목록을 읽어 DrugNameEngine에 넘긴다 (app/services/ocr_yejin.py). 원본의 DB 직접 접근 함수는 쓰지 않으며,
import만 되도록 db.py를 자리 표시용으로 둔다.
"""
