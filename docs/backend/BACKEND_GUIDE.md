# 필케어 백엔드 — 버전 1 (API 명세서 + ERD 기준)

기능 확인용으로 백엔드 전체 흐름을 먼저 동작하게 만든 버전. AI 부분(OCR·LLM)은 교체 가능한 기본 구현이 들어 있음.

## 실행 방법 (로컬)

```bash
# 0) .env의 DB 항목: DB_HOST=localhost, DB_PORT=5432, DB_EXPOSE_PORT=5432, DB_USER/DB_PASSWORD/DB_NAME
docker compose up -d postgres          # DB 실행
uv sync --group app                    # Python 3.13 (.python-version)
uv run aerich upgrade                  # 테이블 생성 (마이그레이션 전체 적용)
uv run python -m app.scripts.seed      # 샘플 의약품 5종·건강정보·추천 질문 적재
uv run uvicorn app.main:app --reload   # http://localhost:8000/api/docs 에서 전체 API 확인·호출
uv run pytest app                      # 테스트
```

- 로그인 없이 확인: `POST /api/v1/auth/demo` → `access_token`을 Swagger 우측 상단 Authorize에 입력
- 실제 의약품 데이터: e약은요 엑셀을 'CSV UTF-8'로 저장 후 `uv run python -m app.scripts.load_edrug_csv 파일.csv`
- 관리자 지정: `uv run python -m app.scripts.create_admin 이메일` (회원가입 후)

## 시연 흐름 (처방전 사진 1장으로 전체 확인)

현재 OCR은 CLOVA 연동 전이라 **어떤 이미지를 올려도 같은 예시 처방전 텍스트**(아모디핀정·메트포르민정(5OOmg 오인식 예시)·코메키나캡슐)를 돌려준다.

1. `POST /auth/demo` → 토큰
2. `POST /documents` (multipart: files, doc_type=PRESCRIPTION) → 202
3. `GET /documents/{id}` → status DONE, 처방 의료기관·처방일
4. `GET /medications?document_id={id}` → 인식된 약 3개 (매칭 상태·후보)
5. `PATCH /medications/{id}` (수정 + confirm) 또는 `POST /medications/confirm`
6. `POST /analysis/driving-cautions` → DW-01~04
7. `PUT /users/me/profile` → `POST /guides` (202) → `GET /guides/{id}`
8. `POST /consultations` → `GET /consultations/{id}/export` (인쇄용 HTML)
9. `POST /chat/sessions` → `POST /chat/sessions/{id}/messages` · `/voice-commands` · `POST /tts/synthesize`

## API 목록 (모두 /api/v1, 데모 포함 로그인 필요)

| 구분 | API |
|---|---|
| 인증 | `POST /auth/signup` `POST /auth/login` `POST /auth/demo` `POST /auth/token/refresh` `POST /auth/logout` |
| 회원 | `GET·PATCH·DELETE /users/me` `GET·PUT /users/me/profile` |
| 처방전 | `POST /documents` `GET /documents` `GET·DELETE /documents/{id}` |
| 복약 항목 | `GET·POST /medications` `POST /medications/confirm` `GET·PATCH·DELETE /medications/{id}` |
| 의약품 | `GET /drugs/search` `GET /drugs/{item_seq}` `GET /drugs/{item_seq}/similar` |
| 운전 분석 | `POST /analysis/driving-cautions` |
| 가이드 | `POST /guides` `GET /guides` `GET /guides/{id}` `POST /guides/{id}/feedback` |
| 상담 질문지 | `POST /consultations` `GET /consultations/{id}` `GET /consultations/{id}/export` |
| 챗봇 | `GET /chat/presets` `POST·GET /chat/sessions` `GET·POST /chat/sessions/{id}/messages` `POST /chat/sessions/{id}/voice-commands` `POST /chat/messages/{id}/feedback` |
| 음성 | `POST /tts/synthesize` (문장 분할, 재생은 브라우저 speechSynthesis) |
| 관리자 | `GET /admin/health` `POST /admin/drugs/sync` `GET /admin/drugs/sync-logs` |

### 첫 주 명세서와 달라진 점

- 비로그인 `X-Session-Token` → 데모 사용자(`POST /auth/demo`, `users.is_demo`)로 통일
- OCR·가이드: 동기 응답 → 202 + 상태 조회 (P95 3초 대응)
- `session_id`·`analysis_id`·`records` → ERD 기준 `upload_group_id`·document id, 분석은 ID 없이 계산, 기록은 `/guides`·`/medications`로 대체
- 회원가입 `nickname`·`driver_type` → ERD 기준 `name`·`birth_year`·`gender` + 필수 동의 5개
- 프로필 `discomfort_symptoms`·`supplements` → 상담 질문지 요청으로 이동
- 에러 형식은 FastAPI 기본(`detail`, 검증 오류 422)

## 다른 담당자가 교체할 부분 (인터페이스만 맞추면 백엔드 수정 불필요)

| 담당 | 파일 | 함수 | 현재 동작 |
|---|---|---|---|
| OCR | `app/services/ocr_client.py` | `get_ocr_client()` → `recognize(content, mime_type)` | 고정 예시 텍스트 (StubOcrClient) |
| OCR·LLM | `app/services/prescription_parser.py` | `get_prescription_parser()` → `parse(full_text)` | 규칙 기반 파싱 |
| LLM | `app/services/guides.py` | `get_guide_generator()` → `generate(contexts, profile)` | 템플릿 가이드 |
| 챗봇 | `app/services/chatbot.py` | `get_chat_responder()` → `respond(question, contexts)` | 공식 문장 검색 + 규칙 답변 |
| 의약품DB | `app/services/drug_import.py` | `upsert_drug(DrugRecord)` / CSV 적재 | 샘플 5종 + e약은요 CSV |

## 안전 규칙 반영

- SAF-002·003: 운전 가능 여부를 확정하지 않음. 운전 문구가 없으면 '안전'이 아니라 DW-04 "확인된 운전 관련 문구 없음, 의사·약사와 상담하세요"
- SAF-004: 약품명 매칭은 단계별(정확 일치 → 함량 불일치·누락 → 성분명만 → 앞글자 → 유사도 0.7). 자동 연결은 이름+함량이 정확히 같을 때만, 나머지는 `NEEDS_CONFIRM`(후보 최대 3개) 또는 `UNMATCHED`. OCR 오인식 의심(예: 5OOmg)도 확인 필요. 사용자 확인 전에는 가이드·분석에 사용 안 함
- 원본 이미지 즉시 파기(NFR-004): 업로드 이미지는 디스크에 저장하지 않고 메모리에서 OCR 후 버림 (`documents`에는 형식·크기만)
- OCR 텍스트 개인정보: 주민번호·전화번호·'환자명/성명' 옆 이름을 가린 뒤 저장, CLOVA 원본 응답은 저장 안 함 (`app/services/privacy.py`)
- 피드백 보존(논의 안건 3): 가이드·메시지·회원이 지워져도 피드백은 연결만 끊기고 남음 (평가용 model·prompt_version 복사)
- SAF-001: 가이드 생성 결과에 복용 중단·용량 변경 권고가 있으면 차단, 챗봇은 해당 질문에 답변 거절(REFUSED)
- 응급 증상 질문은 119·응급실 안내(ESCALATED), 챗봇·음성 응답에 운전 중 사용 금지 안내 포함

## 한계 (현재 버전)

- 샘플 의약품 정보는 화면 확인용 요약이며 공식 원문이 아님 (출처에 '개발용 샘플 데이터'로 표시)
- OCR·가이드·챗봇은 규칙 기반 (LLM·CLOVA 미연동), 처리는 FastAPI 백그라운드 작업이라 서버 재시작 시 진행 중 작업 유실
- 상담 질문지 내보내기는 인쇄용 HTML (서버 PDF·PNG 변환 미구현, 의존성 추가 필요)
- 평가용 eval_* 테이블은 미구현
