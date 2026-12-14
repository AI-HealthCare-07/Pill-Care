# Raw V2 — Dictionary-Based Drug Matching
기존 Raw V1 Hybrid Patch가 적용된 Pill-Care-Integrated 전용.
서버 종료 후 ZIP을 프로젝트 루트에 덮어쓰기. .env, DB, 가상환경, Raw V1, V9.7 원본은 변경하지 않음.
실행: .\.venv\Scripts\python.exe -m uvicorn pillcare.main:app --host 127.0.0.1 --port 8000 --no-access-log
브라우저 Ctrl+F5.
기본 하이브리드 모드에서 정규화 완전 일치 후보가 있으면 LLM 및 Vision 호출을 생략한다.
Raw V1 + DB 모드에서는 외부 AI 분석 없이 CLOVA 원문으로 제품 사전을 검색한다 (Vision 사용 안 함 선택).
DB의 정상 또는 상태 미확인 제품명을 매 요청에 다시 읽어 표준 라이브러리 Aho-Corasick 인덱스를 구성한다.
최대 5개 인접 OCR 필드를 가로/세로 결합; 좌표 누락 시 연속 필드 결합은 미확인 후보로 표시.
원문 포함 일치와 괄호 별칭, 함량 미확인, 유사 검색은 사용자 확인 필요. 후보 최대 50개.
짧은 포함 이름은 중첩 긴 이름과 충돌할 때 제외. 사전에 없는 이름, 떨어진 영역, OCR 오류는 탐지 실패할 수 있음.
제조사 일치 검증은 미구현 (기존 products 테이블에 제조사 컬럼 없음). 전체 데이터 성능 및 실제 OCR API 재검증 필요.
테스트: .\.venv\Scripts\python.exe -m unittest discover -s tests
기존 18 + 추가 8 = 26개 테스트 통과. 제공된 SQLite DB 22,440개에서 화면의 코푸/시럽 텍스트를 모의 입력으로 재현: 코푸시럽(196900130) 후보 1개, 좌표 미확인.
