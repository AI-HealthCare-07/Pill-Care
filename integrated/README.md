# 운전해도 되약? — Pill-Care Integrated 1.0 개발판

이 패키지는 팀의 7개 브랜치와 제공된 의약품 데이터로 만든 **로컬 통합 개발판**이다. 의료진 검증 또는 운영 배포가 완료된 서비스가 아니다. 운전 중에는 사용하지 않는다.

## Windows / VS Code 실행 (Python 3.13 권장)

1. 프로그램 ZIP을 압축 해제하고 VS Code에서 `Pill-Care-Integrated` 폴더를 연다.
2. PowerShell 터미널에서 다음 명령을 실행한다. PowerShell 실행 정책 변경이 필요 없는 방식이다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

이미 `.env`가 있으면 덮어쓰지 않는다. `setup.ps1`을 대신 사용할 수도 있다.

### A. 적재 완료 DB 사용 (가장 쉬운 방법)

별도 `Pill-Care-Integrated-data.zip`을 풀어 그 안의 `pillcare.sqlite3`를 프로그램의 `data/pillcare.sqlite3` 위치에 넣는다. 이 DB에는 제공된 두 파일의 데이터만 들어 있다. 22,440개 고유 제품. 전체 허가정보는 포함되지 않았다. `.env`의 `DATABASE_URL`은 빈 상태로 둔다.

### B. 원본 데이터에서 직접 적재 (A와 둘 중 하나)

제공한 CSV와 Excel 파일을 `data/raw/`에 넣고 실행한다. 파일명이 다르면 명령의 경로만 변경한다. 약 500MB 이상의 디스크 공간(전체 데이터일 경우 더 많이)과 추가 임시 공간이 필요하다. 원본 파일은 수정하지 않는다.

```powershell
.\.venv\Scripts\python.exe import_data.py --mfds "data/raw/drug_details_flat_20000.csv" --edrug "data/raw/e약은요_항목별정리(1).xlsx"
```

### 실행

```powershell
.\.venv\Scripts\python.exe -m uvicorn pillcare.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

브라우저에서 http://127.0.0.1:8000 접속. 포트와 호스트는 로컬 접근 제한에 맞춰 그대로 사용한다. API 명세는 http://127.0.0.1:8000/docs 에서 확인할 수 있다. 종료는 Ctrl+C.

### 전체 의약품 데이터 추가

전체 파일이 동일한 컬럼 형식이면 다음 명령만 다시 실행한다. 복수 CSV를 함께 지정할 수 있다. 품목코드+출처 기준 갱신이며 원본 파일은 변경하지 않는다. 동일 출처·품목코드의 경우 마지막 적재 데이터가 기존 값을 대체하므로 백업 후 실행하고 최신 파일을 마지막에 적재한다. 전체 파일에 없는 기존 품목은 자동 삭제하지 않는다. Excel 구조화 시트는 전체 스냅샷 교체 방식으로, 일부 시트만 담은 증분 파일 적재는 지원하지 않는다. 적재 오류는 해당 파일 트랜잭션 전체를 롤백한다.

```powershell
.\.venv\Scripts\python.exe import_data.py --mfds "D:\AI헬스케어\파이널\data\전체허가정보.csv"
```

필수 CSV 컬럼: item_seq, item_name, drug_type, cancel_name, efficacy, dosage, precautions. 추가 컬럼도 원본 JSON에 보존한다. e약은요 Excel은 원문·증상·복용법·부작용·처치방법 시트가 있어야 한다.

### OCR 설정

`.env`에 CLOVA General OCR V2 호출 URL 및 Secret을 입력한다.

```
CLOVA_OCR_URL=https://.../general
CLOVA_OCR_SECRET=...
```

이미지 1장당 API 1회 호출 후 Raw V1 및 V9.7 파서에 동일 응답 전달. JPG/PNG, 최대 10MB, 최대 2500만 픽셀. 원문·좌표·신뢰도 및 구조화 후보는 응답으로 전달하고 서버 DB에는 의료 문서를 저장하지 않는다. 사진은 외부 OCR 서버에 전송되므로 불필요한 개인정보를 가리고 동의 후 사용한다. 외부 사업자의 보존 정책은 별도로 확인해야 한다. API 키가 없으면 고정 예시를 반환하지 않고 오류를 표시한다.

### LLM 설정 (선택)

`.env`에 실제 접근 가능한 Anthropic 모델 ID와 API 키를 입력한다.

```
ANTHROPIC_API_KEY=...
LLM_MODEL=...
```

질문에 대해 사용자가 외부 전송에 동의한 경우에만 호출한다. LLM은 공식 근거 후보 번호를 고르는 역할만 수행하며, 의료적 판단이나 자유 생성 복용법을 화면에 출력하지 않는다. 응답 오류 또는 키 미설정 시 규칙 기반 검색으로 대체한다. 원본 팀 챗봇의 전체 파이프라인을 그대로 연결한 상태는 아니다. 질문에 개인 식별정보를 입력하지 않는다.

### PostgreSQL (선택, 미검증)

기존 팀 DB가 아닌 독립 DB만 사용한다. `.env`의 POSTGRES_PASSWORD를 지정하고 `docker compose up -d db` 실행. DATABASE_URL에 `postgresql://pillcare:<비밀번호>@127.0.0.1:55432/pillcare_integrated`를 입력한 후 원본 데이터를 B 방식으로 다시 적재한다. 비밀번호의 URL 특수문자는 인코딩한다. 기존 SQLite 파일은 자동 이전하지 않는다. SQL 분기와 Compose 설정은 제공하나 이 환경에서는 PostgreSQL 서버/드라이버로 실제 실행하지 못했다. 기존 Tortoise/Aerich 스키마에 연결하는 용도가 아니다.

## 기능 사용 순서

1. 직접 검색 또는 동의 후 OCR 업로드 → OCR 원문과 후보 확인 → 수정한 이름 검색.
2. 후보의 제품명·품목코드·허가 상태 확인 후 명시적으로 선택. 여러 제품을 추가 가능.
3. 선택 제품의 공식 문구 후보, 출처, 원문 조회. 개인 처방 복용법은 사용자 확인 후 직접 입력하고 공식 허가 용법과 구분.
4. 선택 제품 비교: 구조화된 복용 횟수 조건과 허가 용법 비교. 이는 상담 참고 정보이며 동일성분 또는 대체 가능 제품 추천이 아님.
5. 챗봇: 버튼 또는 직접 질문, 근거 확인. 음성 입력은 브라우저 지원 및 동의 필요. 음성 답변은 브라우저 TTS. 브라우저에 따라 음성 서비스가 외부로 전송될 수 있음.
6. 의료진 상담용 질문지 생성 → 인쇄 또는 브라우저 PDF 저장. 확인한 복약 기록은 사용자가 명시적으로 JSON 파일로 저장할 수 있음.
7. 초기화하면 화면 내 선택·질문·OCR 결과가 삭제됨. 이미 다운로드한 파일과 외부 제공자의 저장본은 삭제되지 않음.

## 주요 파일 및 팀 코드 활용

| 경로 | 역할/출처 |
|---|---|
| pillcare/raw_v1.py | 조예진 Raw V1 원본 |
| pillcare/ocr_v97.py | 조예진 V9.7 원본 |
| pillcare/drug_text.py | 영철 백엔드 원문 처리·약품명 정규화 원본 |
| pillcare/chat_understand.py, chat_types.py, chat_validate.py | 지영 챗봇 규칙/타입/안전 규칙을 독립 모듈로 이식; 기존 DB 의존성 제거 |
| pillcare/chat_llm.py | 기존 질문이해 모듈의 LLM 호출을 비활성화하는 어댑터; 실제 선택형 LLM 호출은 service.py |
| pillcare/db.py | 은지의 제공 데이터 필드에 맞춘 독립 적재/조회 어댑터. SQLite 기본, PostgreSQL 선택 |
| pillcare/service.py | OCR 연결·근거 탐지·질문 처리 통합 서비스 |
| pillcare/main.py | 신규 FastAPI API |
| web/css/ | 새봄 프론트의 CSS 원본; 활성 화면은 tokens.css 및 통합 UI 스타일 사용 |
| web/index.html, web/app.js | API 충돌을 피하기 위해 새로 작성한 단일 화면 통합 UI |
| original_branches/ | 제공받은 7개 ZIP 원본 보존(실행 경로에는 포함하지 않음) |
| tests/test_integration.py | 독립 테스트 DB를 사용하는 테스트 |

## 검증 결과 및 남은 작업

- 실제 두 파일 적재 성공: 허가정보 CSV 19,981행, e약은요 원문 4,730행, 증상 32,955행, 복용법 9,814행, 부작용 108,110행, 처치방법 108,408행. 고유 품목 22,440개. 두 원문 출처 모두 있는 품목 2,271개.
- Python 3.13 환경에서 테스트 5개 통과(검색/출처·허가 상태, 주의 분류, 챗봇/응급 및 범위 밖 질문, 모의 OCR JSON 파싱 및 미설정 키, 정적 UI/API 접근). 실제 DB 기반 API 검색·상세·질문 응답 HTTP 테스트 및 JavaScript 구문 검사 수행.
- 실물 이미지에 대한 CLOVA API 호출과 Anthropic 호출, 브라우저 직접 조작/음성/PDF 출력, Windows에서 설치, PostgreSQL 실동작은 미검증.
- 요구사항 정의서의 모든 기능을 완료한 것은 아니다. 기존 JWT/회원가입/관리자/서버 복약 기록 재조회, 원래 팀 프론트 화면 전체, Tortoise/Aerich 통합, LLM 자유 생성 가이드·대화 상태, 다중 이미지 업로드, 동일 성분·약효군 검색, PNG 질문지 저장 등은 미완료. 전문약 성분·함량 전용 데이터가 제공 CSV에 없음.
- 주의 분류는 키워드 후보 탐지이며 임상적으로 검증되지 않았다. 부정 표현·조건·빈도·문장 문맥을 오탐/누락할 수 있다. DW-04는 안전이라는 의미가 아니다. 상호작용의 종합 임상 판정 및 개인별 운전 가능 판단은 제공하지 않는다.
- 로그인 없는 로컬 단일 사용자 개발판으로 운영 서버에 공개하면 안 된다. 의료정보 보안, 인증, 접근제어, 로그·삭제 정책, 개인정보 동의, 의료 전문가 검토, 정확도/성능 평가가 필요하다.

## 테스트 다시 실행

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

샘플 테스트는 임시 DB에서 실행되므로 실데이터 DB에 영향을 주지 않는다.
