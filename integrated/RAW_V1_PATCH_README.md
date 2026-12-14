# Pill-Care Raw V1 중심 OCR 패치
V1.0 또는 이전 OCR 패치 위에 덮어쓰기. 서버 종료 후 프로젝트 루트에 압축 해제.
기존 .env, DB, .venv는 포함하지 않으며 변경하지 않음.
## 실행
```powershell
.\.venv\Scripts\python.exe -m uvicorn pillcare.main:app --host 127.0.0.1 --port 8000 --no-access-log
```
브라우저 Ctrl+F5. 기본 UI는 하이브리드이며 동의하지 않으면 원문+DB만 사용.
OpenAI/Claude 원문 분석은 별도 동의가 필요. 이미지 분석은 별도 선택과 동의 필요.
하이브리드에서 정규화 이름 완전 일치 후보가 있으면 Vision은 생략. 완전 일치도 사용자가 제품·함량 확인해야 함.
Raw V1은 원문, 재구성 텍스트, 좌표, 신뢰도, 필드 ID를 유지. 원문은 세션 응답에만 포함.
V9.7은 비교 모드를 명시적으로 선택한 경우에만 호출.
LLM 원문 분석은 제품 및 복용법의 실제 필드 ID를 반환하고 서버에서 검증. 복용법 후보는 약품 연결 미확정이며 자동 적용하지 않음.
괄호 부가정보 생략, 함량 누락, 유사 문자열 후보를 별도 표시. 후보 점수는 확률이 아님.
개인정보 자동 가림은 미구현: 사진에서 먼저 가린 뒤 전송 동의. 원문 분석에는 가린 사진의 OCR 문자 및 좌표가 전송됨.
기존 .env의 CLOVA_OCR_URL, CLOVA_OCR_SECRET, OPENAI_API_KEY, OPENAI_MODEL, ANTHROPIC_API_KEY, LLM_MODEL 사용.
ANTHROPIC_MODEL이 있으면 원문/이미지 분석에서 우선 사용. API 계정에서 허용된 모델을 지정.
## 테스트
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
18개 자동화 테스트 통과, JavaScript 문법 검사 통과.
실제 DB 22,440개에 대한 모의 OCR 텍스트 검색: 타이레놀정500밀리그램 → 타이레놀정500밀리그람(아세트아미노펜), 괄호 부가정보 미확인 후보.
실제 외부 API, Windows 브라우저, 485장 정확도 평가 미검증.
