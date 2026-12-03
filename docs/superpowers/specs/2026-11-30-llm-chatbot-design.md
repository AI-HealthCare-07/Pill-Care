# LLM 복약 상담 챗봇 설계 (MVP)

- 작성일: 2026-11-30
- 담당: LLM·챗봇 파트
- 브랜치: `feat/llm-chatbot` (develop에서 분기)

## 1. 목적과 이유

사용자가 자연어로 "오늘 밤 운전해야 하는데 콧물이 나요", "A감기약 먹으면 졸릴까요?"처럼 물으면,
식약처 공식 문서만 근거로 **그 약의 운전·졸음·복용 관련 주의사항**을 쉬운 말로 안내하는 챗봇을 만든다.

- 프로젝트 핵심 기능(README 필수 구현 "실시간 챗봇", 요구사항 FR-021~026)이다.
- 11/27 멘토링: "약물 코드(item_seq) 기준으로 매칭해 DB에서 필요한 정보를 꺼내라", "고도화보다 핵심 기능이 다양한 입력에서 정상 동작하는 것이 우선".

### 목표 흐름 (그림 1·2 기준)

```
사용자 질문
  → 질문 이해: 증상·운전 여부·운전 시간대·약 이름·질문 의도 추출 (LLM, 실패 시 규칙)
  → 대화 상태에 누적 (이전 턴 정보 유지)
  → 약이 특정되지 않았으면: 약 이름을 되물음 (추천하지 않음)
  → 약 특정 (item_seq)
  → 검색: 정형(약 기본정보·플래그) + 비정형(그 약의 원문 조각 중 의도에 맞는 것)
  → 통합 및 규칙 검증 (안전 규칙)
  → LLM 답변 생성 (이전 대화 맥락 + 근거 조각)
  → 답변 + 근거(citations) + 추출 결과(화면의 "내부 데이터 처리 과정" 박스용) 반환
```

예시 (그림 2):
1. "오늘 밤에 운전해야 하는데 콧물이 계속 나요." → 추출 {증상: 콧물, 운전: 예정, 시간대: 야간}, 약 없음 → "복용 중이거나 복용하려는 의약품 이름을 알려주세요."
2. "A감기약인데, 먹으면 졸릴까요?" → 약 A 특정, 의도=졸음 → 주의사항 중 졸음·운전 문장 검색 → "⚠ 졸음 관련 주의사항이 있습니다. 앞서 야간 운전을 하신다고 하셨는데… 의사·약사와 상담하세요."

## 2. 목표 / 비목표 / 반목표

**목표**
- 멀티턴 대화에서 증상·운전 예정·시간대·약을 기억하고 누적한다.
- 약 이름(오타·괄호·용량 표기 차이 포함)으로 `item_seq`를 찾는다. 후보가 여러 개면 사용자에게 고르게 한다.
- 답변마다 근거 원문 조각(citations)을 돌려준다.
- LLM API 키가 없거나 호출이 실패해도 규칙 기반 답변으로 동작한다 (시연 안정성).
- API는 팀 API 명세서의 `/api/v1/chatbot/*` 형식을 따른다.

**비목표 (이번 범위 밖)**
- 증상만으로 약을 추천하거나 후보를 보여주기 (결정: A안. FR-039 대체 약 추천 금지와 일치)
- pgvector·별도 벡터 DB, 25만 조각 사전 임베딩
- 복약 가이드 생성, 상담 질문지 생성, OCR, TTS·음성 명령 (다른 API. 이후 같은 LLM 모듈을 재사용 가능)
- 팀원들의 정형 데이터(복용법 dosage_rules, 부작용 분류, 효능 용어 사전) 통합 — 통합 담당자가 완료하면 연결 지점만 열어 둔다

**반목표 (동작해도 실패로 보는 것)**
- 운전 문구가 없는 약을 "운전해도 안전하다"고 말함 (SAF-002/003)
- 복용 중단·처방 변경을 지시함 (SAF-001)
- 근거 문서에 없는 사실(용량·질환·시간)을 지어냄, 원문 수치를 바꿈 (SAF-005)
- 허가 취하·유효기간만료 약을 정상 약처럼 안내함

## 3. 제약

- 팀 저장소 구조: FastAPI + Tortoise ORM + PostgreSQL 16 + aerich, Python 3.13, uv. 팀 Docker 구성(Postgres 이미지)은 바꾸지 않는다.
- 데이터: `drug_details_e약은요제외_20000 (1).csv` (330MB, 17,710품목, 컬럼 10개).
  - **허가 상태와 관계없이 전체 17,710개를 넣는다** (사용자 결정). 정상이 아닌 약(취하 1,493 · 유효기간만료 1,453 · 폐업 54 · 취소 6)은 답변에 상태를 알린다.
  - e약은요(일반약 4,730품목)는 이 파일에 없다. 같은 적재 스크립트로 나중에 추가할 수 있게 만든다.
  - 330MB 원본 CSV는 git에 올리지 않는다 (경로를 인자로 받음).
- 주의사항 원문이 매우 길다(중간값 약 4,500자, 최대 약 10.8만 자) → 조각으로 나눠 저장해야 한다.

## 4. 접근 방식

| 방식 | 내용 | 장점 | 단점 |
|---|---|---|---|
| **1. PostgreSQL만 + 약 안에서 검색 (선택)** | CSV를 `drugs`·`drug_chunks` 테이블로 적재. 약을 item_seq로 특정한 뒤 그 약의 조각만 의도·키워드로 순위화 | Docker 변경 없음, 사전 임베딩 불필요, 멘토링 권고와 일치, 바로 시작 가능 | 약 없이 전체 의미 검색 불가 (A안이라 불필요) |
| 2. PostgreSQL + pgvector | 25만 조각 사전 임베딩, 벡터 검색 | 정석 RAG 구조 | 팀 전원 DB 이미지 교체, 임베딩에 수십 분~1시간+ |
| 3. 별도 벡터 DB(Chroma 등) | 워커에 벡터 DB 추가 | 검색 기능 풍부 | 서비스 추가, 아키텍처 문서에 없음, MVP에 과함 |

**선택: 1번** (사용자 결정, 2026-11-30). 검색은 `retrieve(item_seq, intent, question)` 하나의 함수 뒤에 숨겨서 나중에 2번으로 바꿀 때 그 함수 안만 수정한다.

## 5. 설계

### 5.1 데이터 적재

`scripts/load_drug_details.py <csv 경로>` — pandas로 읽어 Tortoise로 bulk insert. 다시 실행해도 같은 결과(기존 행 삭제 후 재적재 또는 upsert).

**`drugs`** (1품목 1행)
| 컬럼 | 설명 |
|---|---|
| item_seq (PK, bigint) | 품목기준코드 |
| item_name | 원본 이름 |
| name_norm | 검색용 정규화 이름 (괄호·수출명·공백·용량 표기 제거, 소문자) |
| drug_type | 전문의약품 / 일반의약품 |
| permit_status | cancel_name 원문 (정상·취하·유효기간만료…) |
| change_date | 정보 변경일 (date, null 허용) |
| efficacy, dosage, precautions, other_document | 원문 (text) |
| has_driving_warning | 원문에 운전·기계조작·기계류 언급 여부 |
| has_drowsiness | 졸음 언급 여부 |
| has_alcohol | 음주·알코올 언급 여부 |
| source_name | "식약처 의약품 제품허가정보" (고정) |
| fetched_at | 수집 시각 |

**`drug_chunks`** (원문 조각)
| 컬럼 | 설명 |
|---|---|
| id (PK) | |
| item_seq (FK → drugs) | 인덱스 |
| section | efficacy / dosage / precautions / other_document |
| seq | 섹션 내 순서 |
| text | 약 500자 이내 조각 (문장·번호 항목 경계에서 자름) |
| tags | 조각 단위 키워드 태그 배열: driving, drowsy, dizzy, alcohol, interaction, pregnancy, elderly, child, dose 등 |

조각 나누기: 줄바꿈과 `1)`, `2)` 같은 번호 항목, 문장 끝(`다.`)을 경계로 나누고 500자를 넘기면 자른다. 원문 수치·단위는 그대로 둔다.

### 5.2 챗봇 테이블 (ERD chat_sessions / chat_messages / message_sources / message_feedback)

| 테이블 | 주요 컬럼 |
|---|---|
| chat_sessions | id, user_id(null), session_token(null), guide_id(null), title, summary, **state(JSON: symptoms, driving_planned, driving_time, item_seqs, pending_candidates)**, created_at, updated_at |
| chat_messages | id, chat_session_id, role(USER/ASSISTANT), input_type(TEXT/BUTTON/VOICE), content, safety_flag(ESCALATED/REFUSED/null), is_within_scope, extracted(JSON: 이번 턴 추출 결과), engine(LLM 모델명 또는 rule), latency_ms, created_at |
| message_sources | id, message_id, item_seq, chunk_id, source_name, excerpt |
| message_feedback | id, message_id(unique), rating(UP/DOWN), reason, comment, created_at |

ERD PDF의 컬럼명과 다르면 ERD를 따른다 (구현 시 확인).

### 5.3 파이프라인 모듈 (`app/services/chatbot/`)

나중에 `ai_worker`로 옮기기 쉽도록 FastAPI·DB에 의존하지 않는 순수 함수 위주로 만든다. DB 조회는 repository 함수로 분리.

| 파일 | 역할 |
|---|---|
| `understand.py` | 질문 → `{symptoms, driving_planned, driving_time, drug_mentions, intent, is_emergency, is_in_scope}`. LLM에 JSON 출력으로 요청, 실패 시 정규식 규칙(시연판 `chat.py`의 INTENTS·EMERGENCY_RE 이식) |
| `state.py` | 이전 상태 + 이번 추출 결과 병합 (새 값이 있으면 덮어씀, 없으면 유지) |
| `drug_lookup.py` | 약 이름 → item_seq 후보. 순서: 정규화 이름 완전 일치 → 접두 일치 → PostgreSQL `ILIKE`/유사도(difflib) 상위 5개. 1개면 확정, 여러 개면 후보를 상태에 저장하고 번호로 고르게 함 |
| `retrieve.py` | `retrieve(item_seq, intent, question) → list[Chunk]`. 의도 → 섹션·태그 매핑(예: drowsy → precautions + drowsy/driving 태그)으로 1차 필터 후, 질문 키워드 겹침으로 순위화, 상위 4개 |
| `validate.py` | 안전 규칙: (1) 응급 증상 → 119 안내로 즉시 응답 (2) 범위 밖 질문 → REFUSED (3) 운전 문구 없음 → "공식 문서에서 운전 관련 문구가 확인되지 않음, 안전하다는 뜻은 아님" 강제 (4) 허가 상태 ≠ 정상 → 상태 고지 (5) LLM 답변 사후 검사: "안전합니다/운전해도 됩니다/복용을 중단하세요" 등 금지 표현 탐지 시 규칙 답변으로 대체 |
| `generate.py` | 시스템 프롬프트(시연판 CHAT_SYSTEM 기반) + 최근 6턴 + 상태 요약 + 근거 조각 → 답변. 실패 시 규칙 기반 답변 |
| `llm.py` | LLM 호출 래퍼. 키 없음·오류 → None 반환. 모델명은 환경변수(`LLM_MODEL`) |
| `pipeline.py` | 위 단계를 묶은 `answer_turn(session_state, history, question, preset_id) → TurnResult` |

### 5.4 API (`app/apis/v1/chatbot_routers.py`, 명세서 기준)

| API | 비고 |
|---|---|
| `GET /api/v1/chatbot/presets` | 명세 예시의 4개 프리셋 + driving_safety_notice |
| `POST /api/v1/chatbot/messages` | 명세 응답 필드 + **`extracted`(추출 결과, 그림 2의 처리 과정 박스용)·`drug_candidates`(후보 선택용)** 추가. `guide_id`는 가이드 기능이 없으므로 **선택 항목**으로 둠 (명세와 다른 점) |
| `GET /api/v1/chatbot/sessions/{id}/messages` | 이력 조회 |
| `POST /api/v1/chatbot/messages/{id}/feedback` | 좋아요/싫어요 |

인증: Authorization(JWT) 또는 X-Session-Token 중 하나. 둘 다 없으면 세션 토큰을 새로 발급해 응답에 포함.

### 5.5 설정 (.env 추가 항목)

```
ANTHROPIC_API_KEY=        # 비우면 규칙 기반 모드
LLM_MODEL=claude-opus-5-5
LLM_EFFORT=low
LLM_TIMEOUT_SECONDS=30
```

모델은 Claude Opus 5.5(`claude-opus-5-5`)를 쓰고, 채팅 응답 속도를 위해 effort를 `low`로 둔다. 추출과 답변 모두 구조화 출력(`messages.parse`)으로 받고, 안전 분류기 거절(`stop_reason == "refusal"`)이나 오류가 나면 규칙 기반 결과로 대체한다.

`pyproject.toml` app 그룹에 `anthropic`, `pandas` 추가 (pandas는 적재 스크립트용).

### 5.6 모바일 상담 화면 반영 (2026-11-30 추가)

기준: 팀 모바일 목업 `docs/design/pillcare-mockup.html`의 "3 · AI 복약 상담" 화면. 담당 범위(LLM·챗봇)에 맞춰 **이 화면만** 구현한다. 홈·스캔·약 상세는 다른 담당자 범위라 만들지 않는다(하단 탭은 모양만 두고 상담 탭만 활성).

**목업에서 가져오는 요구사항**
- 답변 형식: 한 줄 요약(`summary`) + 행동 지침 목록(`points`, 0~3개) + 출처 줄(`출처 · 식약처 의약품 제품허가정보 · {약 이름}`). 주의가 필요한 답(safety_flag=ESCALATED)은 목업의 amber/red 톤으로 강조.
- 추천 질문 칩(`suggested_followups`), 입력창("궁금한 점을 물어보세요"), 하단 면책 문구("AI 안내는 참고용이에요. 정확한 판단은 의사·약사와 상담하세요.").
- 목업의 색·글꼴·카드·하단 탭 디자인 토큰(`--teal`, `--amber`, `--red`, Noto Sans KR, 라이트·다크)을 그대로 쓴다.
- 질문 유형 추가: **음식 상호작용**(자몽·우유·커피 등, intent `food`), **복용을 놓쳤을 때**(intent `missed_dose`), 같이 먹으면 안 되는 약(기존 `interaction`).

**"내 처방 기록을 참고해 답해요"의 처리**
- 처방 기록(OCR·복약 일정)은 다른 담당자 기능이라 아직 없다. 대신 화면 상단에 **"상담할 약" 칩 영역**을 두고, 사용자가 약 이름을 검색해 추가·삭제한다. 고른 약은 세션 상태(`item_seqs`)에 들어가 이후 질문의 맥락이 된다. 대화 중 약 이름을 말해도 같은 방식으로 추가된다.
- 부제는 "선택한 약을 참고해 답해요."로 바꾼다. 처방 기록 연동이 생기면 그 약들을 처음부터 칩에 채우면 된다(API의 `item_seqs` 필드로 전달).
- 약이 하나도 없으면 기존 결정(A안)대로 되묻는다.

**API 추가·변경**
- `GET /api/v1/chatbot/drugs?q=` : 상담할 약 검색(최대 10개, `item_seq`·`item_name`·`permit_status`). 명세서의 `/api/v1/drugs/search`는 다른 담당 API라 겹치지 않게 챗봇 아래에 둔다.
- `POST /api/v1/chatbot/messages` 요청에 `item_seqs: list[int] | None`(선택한 약, 주면 세션 상태를 이 목록으로 맞춤), 응답에 `summary`, `points`, `selected_drugs`(현재 상담 약 목록) 추가. `answer`는 summary와 points를 합친 전체 문장으로 유지(명세 호환).

**프론트엔드**
- 위치: 팀 저장소 `chatbot-ui/` (React + Vite). 팀 프론트엔드(`frontend/`, 순수 HTML/JS)와 겹치지 않게 분리한 챗봇 단독 확인용 화면. 개발 서버 `:5174`, `/api`는 FastAPI `:8000`으로 프록시. 2026-12-03 `frontend/`에서 이동.
- 화면 하나(`ChatPage`), 휴대폰 폭(최대 430px) 기준, 데스크톱에서는 가운데 정렬.
- 세션 토큰은 `localStorage`에 저장해 새로고침 후에도 대화를 이어간다(실패해도 동작).

## 6. 테스트

- 단위: 조각 나누기(수치 보존), 이름 정규화·매칭(괄호·수출명·용량 표기), 상태 병합, 의도→섹션 매핑, 안전 규칙(금지 표현 대체, 운전 문구 없음, 허가 상태 고지, 응급).
- API: LLM을 가짜로 바꾼 상태에서 그림 2의 2턴 시나리오가 그대로 재현되는지, 후보 여러 개 → 번호 선택 흐름, 피드백 저장.
- 실제 데이터 스모크: 운전 문구 있는 약 / 없는 약 / 취하된 약 각 1개로 수동 확인.
- 팀 CI 스크립트(ruff, mypy, pytest) 통과.

## 7. 빌더에게 맡기는 것 / 나중 과제

- 조각 태그 키워드 목록과 의도별 섹션 매핑 세부값
- 이름 유사도 임계값
- 추천 질문(suggested_followups) 문구
- 나중: 팀원 정형 데이터(복용법 연령·횟수, 부작용 분류, 효능 용어 사전) 테이블이 생기면 `retrieve.py`에 정형 검색 단계 추가, e약은요 데이터 적재, Redis 워커 이전, pgvector 전환
