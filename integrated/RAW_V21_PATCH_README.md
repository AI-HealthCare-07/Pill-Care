# Raw V2.1 — 구성요소 기반 검색 및 검색 인덱스

기존 Raw V2 Dictionary Patch 위에 덮어쓰는 패치입니다. Python 표준 라이브러리 외 신규 패키지는 없습니다. 기존 .env, .venv, DB, Raw V1 및 V9.7은 변경하지 않습니다.

## 적용 (Windows PowerShell)
서버를 Ctrl+C로 종료하고 프로젝트 폴더에 ZIP을 풀어 덮어씁니다.

```powershell
cd "D:\AI헬스케어\파이널\팀\Pill-Care-Integrated"
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
Copy-Item "data\pillcare.sqlite3" "data\pillcare_backup_$timestamp.sqlite3"
.\.venv\Scripts\python.exe build_search_index.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
.\.venv\Scripts\python.exe -m uvicorn pillcare.main:app --host 127.0.0.1 --port 8000 --no-access-log
```
Ctrl+F5 후 Raw V1 + DB 모드를 선택합니다. 화면 헤더는 Raw V2.1입니다.

## 인덱스
기존 products를 읽어 product_search_index와 product_search_index_meta를 생성합니다. 원본 3개 테이블은 변경하지 않습니다. 인덱스에는 품목코드, 기본명, 브랜드 후보, 제형 후보, JSON payload(원문명, 정규화명, 함량 목록, 괄호 부가정보 후보, 출처 등)가 있습니다. 원본 제품 행의 SHA-256 지문이 변경되면 다음 OCR 호출에서 재구축합니다. 전체 제품을 읽는 비용은 남아 있습니다.

성분 후보는 괄호 표기에서 유도한 것으로 성분 확정값이 아닙니다. 제조사/포장 용량은 미확인(null)입니다. 함량은 제품명에서 명시된 mg/g/mcg/%만 처리하며 mL 및 정/포 수량을 함량으로 가정하지 않습니다. 복합 및 비율 표현은 단일 함량으로 단순화하지 않습니다. 공식 허가 원문에서 함량을 추가 추출하는 기능은 아직 없습니다.

## 매칭
기존 Aho-Corasick 탐색에 브랜드·제형·함량 구성요소 검색을 더합니다. 같은 페이지의 제한된 인접 영역에서 명시적 함량 일치를 탐색합니다. 좌표가 없으면 미검증 후보입니다. 동일 영역에 더 구체적인 함량 일치 제품이 있으면 약한 후보를 숨깁니다. 이는 함량 미기재 제품이 실제로 다른 농도라는 확정이 아닙니다. 여러 함량이 관찰되면 일부 후보 선택 버튼을 비활성화합니다. 모든 일반 후보도 직접 확인이 필요합니다. 독립적인 여러 약품의 완전한 행 분리, 모든 제형/함량 표현, AI 후보 경로 전반의 교차 검증은 아직 미완료입니다. 본 기능은 제품 식별 보조 도구입니다.

## 검증
기존 26개 + 신규 10개 unittest 통과. JavaScript 문법 검사 통과. 제공된 22,440개 제품 DB 복사본에 인덱스 구축 성공. 사용자 로그의 크라비트 및 자이데나 제품 행과 OCR 텍스트로 구성한 테스트 fixture 사용. 자이데나 좌표는 원본 사진을 참고한 모의 좌표이며 실제 CLOVA 응답은 아님. 42,645개 로컬 DB 및 485장 이미지 평가는 미실행.
