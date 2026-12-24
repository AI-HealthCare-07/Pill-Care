# 💬 LLM 복약 상담 챗봇

식약처 의약품개요정보(e약은요, 4,730품목) 원문만 근거로, 사용자가 고른 약의 운전·졸음·복용·음식 관련 주의사항을 안내하는 챗봇입니다.
데이터: 데이터 담당이 만든 의약품 테이블(`drugs`, `drug_texts`, `drug_dosages`, `drug_side_effects`, `drug_actions`, `drug_symptoms`)을 그대로 읽습니다.
챗봇은 `app/repositories/drug_repository.py`의 `get_drug_bundles()`(품목 묶음)로만 약 데이터를 가져옵니다.
설계: [`docs/superpowers/specs/2026-11-30-llm-chatbot-design.md`](../superpowers/specs/2026-11-30-llm-chatbot-design.md)

## 실행 방법

```bash
# 1. DB 실행 + 테이블 생성
docker compose up -d postgres
uv sync --group app --group dev
uv run aerich upgrade

# 2. 의약품 데이터 적재 (약 25초, 기존 약 데이터를 모두 지우고 새로 넣음)
uv run python scripts/load_e_yak.py --file "<저장소 밖 경로>/e약은요_항목별정리.xlsx"   # 엑셀은 커밋하지 않음

# 3. API 서버 (:8000, 문서는 /api/docs)
uv run uvicorn app.main:app --port 8000

# 4. 챗봇 단독 확인 화면 (:5174, /api는 :8000으로 프록시)
cd chatbot-ui && npm install && npm run dev
# 회원 전용: /api/docs에서 회원가입·로그인 후 받은 access_token으로
# http://localhost:5174/?token=<access_token> 을 한 번 열면 저장됩니다
```

이전 구조(UUID·session_token)의 chat 테이블이 이미 있는 개발 DB는 chat 마이그레이션을 다시 적용해야 합니다(아래 '개발 DB 옮기기' 참고).

`.env`에 아래 항목을 넣으면 Claude가 질문 분석과 답변을 맡습니다. 비워 두면 **규칙 기반 모드**로 동작합니다(시연 중 네트워크가 끊겨도 멈추지 않음).

```
ANTHROPIC_API_KEY=
LLM_MODEL=claude-opus-5-5
LLM_EFFORT=low
LLM_TIMEOUT_SECONDS=30
```

## 운전주의 분류 (팀 주의정보 분류체계)

`drugs.dw_code_broad`(넓게)를 안내에 씁니다. 경고를 놓치지 않는 쪽을 택했고, `dw_code_strict`(엄격)는 팀 결정에 따라 바꿀 수 있습니다.

이름과 색은 12/17 팀에서 확정한 계기판 4단계를 따릅니다. 결과 화면(`DRIVING_CODE_INFO`)과 같은 이름입니다.

| 코드 | 유형 | 화면 표시(`driving_label`) | 칩 색 |
|---|---|---|---|
| DW-01 | 운전 회피 관련 명시적 경고 | 운전 삼가 | 빨강 |
| DW-02 | 졸음·진정 관련 주의 | 졸음 주의 | 노랑 |
| DW-03 | 어지러움, 시야, 인지 등 운전 관련 주의 | 집중 주의 | 노랑 (졸음 주의와 같은 등급) |
| DW-04 | 공식 자료에 운전 주의 문구 없음 | 주의 없음 (운전 질문이면 "안전하다는 뜻은 아님" 고지) | 녹색 |
| (없음) | 운전주의 분류 전 (`dw_code_broad` NULL) | 분석 전 (DW-04로 보지 않음, 운전 질문이면 "분석 전, 안전하다는 뜻은 아님" 고지) | 회색 |

### 운전주의 문구 부각 (`retrieve.driving_cautions`)

상담 중인 약 가운데 운전주의 대상 약이 있으면 **질문 종류와 상관없이** 그 약의 운전 관련 원문 문장을 맨 앞에 보여 줍니다.

- 대상 정하기: 운전주의 분류(`dw_code_broad`)가 DW-01~03인 약이고, 이름도 분류 이름을 씁니다. 결과 화면(운전주의 API)과 같은 등급입니다.
  - DW-04(주의 없음)나 분류가 없는 약은 부각하지 않습니다. 전처리 주의 플래그(`drug_safety_flags`)는 보지 않습니다. 분류는 적재·재분류 스크립트가 플래그와 원문을 같이 보고 이미 정해 두었습니다 (`driving_warning.classify_drug`).
- 문장 찾기: `drug_driving_warnings`에 저장된 문장과 WARNING → CAUTION → SIDE_EFFECT 원문을 문장으로 나눠 `retrieve.caution_type`으로 고릅니다.
  - 운전·기계 조작 문장은 운전주의 API와 같은 기준(`driving_warning.classify_driving_sentence`, 12/17 회의)으로 봅니다.
    - '피하라·하지 마라·삼가라'가 있으면 운전 삼가, 그 밖에 졸음 단어가 있으면 졸음 주의, 나머지는 집중 주의입니다. "운전 시 주의하십시오"는 운전 삼가가 아닙니다.
    - "자동차, 기계 등을 작동할 시에는 주의한다"처럼 '운전'이라는 말이 없는 문장도 운전 문장으로 봅니다.
    - 소제목, '영향이 없다·연구되지 않았다' 문장은 뺍니다.
  - 운전 단어가 없는 부작용 문장은 단어로 봅니다. 전처리 데이터 감사에서 나온 놓침·오탐을 챗봇 쪽에서 보완합니다.
    - 더 잡는 표현: `어지럼`·`현훈`·`휘청`·`시력 장애`, `졸림`·`기면`
    - 빼는 문장: 과량투여·쇽·아나필락시스·금단 문장, 20자 미만 소제목, `암시야`, 환자군을 말하는 단독 `저혈압`("저혈압 환자")
  - 순서는 결과 화면(`relevant_warnings`)과 같습니다: 운전·기계 조작 문장 → 약 분류와 같은 종류 문장. 둘 다 없을 때만 다른 문장을 쓰고, 표·통계 문장은 뒤로 미룹니다.
  - 최대 2문장이고, 두 번째 문장은 첫 문장에 없던 종류일 때만 붙입니다. 띄어쓰기만 다른 같은 문장은 한 번만 씁니다.
- 원문은 그대로 씁니다. 화면용(`sentences`)은 150자 안팎으로 줄입니다 (근거 `citations`에는 문장 전체).
  - 나열 문장은 운전 관련 항목 앞뒤 2개만 (괄호 안 쉼표에서는 자르지 않음), 그래도 길면 관련 단어를 가운데 두고 글자 수로 자르고 `…`를 붙입니다.
  - 표 한 줄(`|`)은 숫자·빈도 칸을 빼고 `첫 칸: 관련 칸`으로 보여 줍니다.
  - 원문에 섞여 들어온 편집기 데이터(JSON 조각)는 그 앞까지만 씁니다.
- 로컬 DB(전처리 적재 + 12/17 재분류, 42,666개) 기준: 부각 대상(DW-01 6,247 / DW-02 11,113 / DW-03 13,989) 31,349개 중 30,913개(98.6%)에서 문장을 찾습니다. 못 찾은 약은 이름만 보여 줍니다.
- 응답에 쓰는 곳
  - `answer` 첫 줄: `[운전주의] 약 이름: 원문 문장` (약마다 한 줄). `summary`·`points`는 그대로라 화면이 따로 꾸밀 수 있습니다.
  - `driving_cautions`: `[{item_seq, item_name, driving_class, driving_label, sentences}]` — 챗봇 확인 화면(chatbot-ui)은 답변 위 강조 상자로 보여 줍니다.
  - `caution_card`: 운전·졸음·어지러움 질문일 때만 `{title, guide, original[{item_name, text}], source_label, original_caption}` (프론트 `chat.js`의 `cautionCard` 형식, `guide`는 `answer` 전체). 다른 질문은 `null`.
- 답변 속 `[n]` 번호가 어긋나지 않게, 운전주의 근거는 `citations` 뒤쪽에 붙습니다.

## 근거 고르기 (컨텍스트 빌더, `retrieve.py`)

품목 묶음(평균 약 27KB)을 통째로 LLM에 넘기지 않고, 질문 의도마다 필요한 것만 고릅니다.

| 의도 | 정형 데이터 (먼저) | 원문 문장 (뒤에) |
|---|---|---|
| 복용법·복용 누락 | `drug_dosages` 규칙·안내 (예: "만 15세 이상 및 성인: 1회 1병, 1일 3회, 식후") | 복용법 |
| 부작용 | `drug_side_effects` 쉬운 표현 목록 | 부작용, 경고 |
| 상호작용·음식·음주 | `drug_actions` (상호작용 대상: 조치) | 상호작용, 주의사항 |
| 운전·졸음·어지러움 | — | 경고, 주의사항, 부작용 (운전·졸음 태그 문장 우선) |
| 일반 | `drug_symptoms` 쉬운 표현 | 효능, 복용법, 경고, 주의사항 |

원문은 조회할 때 문장 단위(최대 250자)로 자릅니다. 출처는 `message_sources`에 근거 종류(`source_type`: DRUG_TEXT·DOSAGE·DRUG)와 `drug_id`, `text_id`(drug_texts.id) 또는 `dosage_id`(drug_dosages.id), 답변에 쓴 문장(`excerpt`)을 함께 남깁니다. 엑셀을 다시 적재해 원문이 바뀌어도 그때 무엇을 근거로 답했는지 남습니다.
벡터 DB는 쓰지 않습니다. 사용자가 고른 약 하나의 문서 안에서만 찾기 때문입니다.

## 처리 흐름

```
질문 → 질문 이해(LLM, 실패 시 규칙): 증상·운전 예정·시간대·약 이름·의도
     → 대화 상태 누적 (chat_sessions.state)
     → 약 특정 (이름 정규화 → 앞부분 → 포함 → 오타 유사도, 여러 개면 번호로 선택.
               규칙 모드에서 이름을 못 뽑으면 질문 속 단어를 약 이름 사전에서 직접 찾음)
     → 약이 없으면 되묻기 (증상으로 약을 추천하지 않음)
     → 그 약의 원문 조각 중 의도에 맞는 섹션·태그로 근거 검색
     → 안전 규칙 (응급 119 안내, 범위 밖 거절, 금지 표현 차단, 운전 주의 문구 없음(DW-04 주의 없음)·분석 전 약 고지)
     → 답변: 요약(summary) + 행동 지침(points) + 근거(citations)
```

코드: `app/services/chatbot/` (`pipeline.py`가 전체 순서, 나머지는 단계별 모듈). DB·FastAPI에 의존하지 않는 부분이 많아 나중에 `ai_worker`로 옮기기 쉽습니다.

## API (`/api/v1/chatbot`)

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/presets` | 버튼식 프리셋 4개 + 운전 안전 안내 |
| GET | `/drugs?q=` | 상담할 약 검색 (최대 10개) |
| POST | `/messages` | 질문 → 답변. `item_seqs`로 화면에서 고른 약 전달 |
| GET | `/sessions/{id}/messages` | 대화 이력 |
| POST | `/messages/{id}/feedback` | 👍/👎 (회원당 메시지 1회, 중복 409) |

인증: 대화·이력·피드백은 회원 전용 `Authorization: Bearer <JWT>` (비회원 제외 결정, 토큰이 없으면 401·403). 추천 질문(`/presets`)과 약 검색(`/drugs`)은 로그인 없이 볼 수 있습니다. 남의 세션은 404. `chat_session_id`·`message_id`는 정수입니다.

## 테이블 (백엔드 chat 6개 구조 기준)

`chat_preset_questions`, `chat_sessions`, `chat_messages`, `message_feedback`, `message_sources`, `voice_command_logs`는 백엔드(feat/backend) 구조를 그대로 따르고, 챗봇에 필요한 칸만 더했습니다.

| 테이블 | 더한 칸 | 용도 |
|---|---|---|
| chat_sessions | `state` | 대화 흐름 기억 (고른 약, 증상, 운전 계획) |
| chat_messages | `extracted` | 질문에서 뽑은 약·의도, 요약·요점, 답변 범위 여부, 버튼 preset_id |
| message_sources | `text_id`(FK drug_texts), `excerpt` | 원문 근거와 답변에 쓴 문장 |

가이드 화면에서 연 상담은 `chat_sessions.guide`(FK guides)로 연결합니다. `guide_id`만 보내고 `item_seqs`를 비우면 그 가이드의 약(`guides.input_snapshot.medications[].drug_id`, 매칭 안 된 약 제외)으로 상담을 시작하고, 이후 질문도 같은 약을 기억합니다. 화면에서 `item_seqs`를 주면 그쪽이 우선입니다. 남의 가이드는 404 `{"error_detail": "해당 가이드를 찾을 수 없습니다."}`.

한 세션은 처음 연결된 가이드를 유지합니다. 이미 가이드가 연결된 세션에 다른 `guide_id`가 오면 (본인 가이드인지 확인만 하고) 연결을 바꾸지 않습니다. 다른 가이드로 상담하려면 `session_id` 없이 새 세션을 시작하세요(프론트는 가이드가 바뀌면 새 세션을 만듭니다).

요청 예시:

```json
POST /api/v1/chatbot/messages
{ "question": "자몽 주스 마셔도 돼요?", "item_seqs": [200402637] }
```

응답 주요 필드: `summary`, `points`, `answer`(요약+지침 합친 문장), `citations[]`, `safety_flag`(`ESCALATED`/`REFUSED`/null), `selected_drugs[]`, `drug_candidates[]`, `suggested_followups[]`, `extracted`(화면의 "내부 처리 과정" 표시용).

### API 명세서와 다른 점
- `guide_id`는 선택 항목 (정수, 가이드 화면에서 연 상담일 때만)
- 요청 `item_seqs`, 응답 `summary`·`points`·`selected_drugs`·`extracted`·`drug_candidates` 추가
- 약 정보(`selected_drugs`·`drug_candidates`·약 검색)는 허가 상태 대신 `driving_class`·`driving_label`을 줌
- 약 검색은 다른 담당의 `/api/v1/drugs/search`와 겹치지 않게 `/api/v1/chatbot/drugs`에 둠

## 개발 DB 옮기기 (예전 chat 구조를 적용했던 경우만)

chat 마이그레이션 파일이 `2_20261202172407_add_chat.py` → `2_20261205103905_add_chat.py`로 바뀌었습니다. 예전 파일을 적용한 개발 DB에서는 예전 chat 테이블(테스트 대화 기록)을 지우고 다시 올립니다. 의약품 테이블은 그대로입니다.

```bash
docker exec -i postgres psql -U <DB_USER> -d <DB_NAME> <<'SQL'
DROP TABLE IF EXISTS message_feedback, message_sources, chat_messages, chat_sessions;
DELETE FROM aerich WHERE version LIKE '2_20261202172407%';
SQL
uv run aerich upgrade
```

## LLM 가이드 생성기

`ANTHROPIC_API_KEY`가 있으면 `get_guide_generator()`가 `LLMGuideGenerator`(`app/services/guide_llm.py`)를 돌려줍니다. 없으면 지금처럼 템플릿 가이드입니다.

- 템플릿 생성기 결과를 먼저 만들고, LLM은 사람이 읽는 문장만 씁니다. 복용량·횟수(`dosage_card`), 운전주의 코드·원문(`driving`), 주의 원문(`cautions`), 출처, 근거(`guide_sources`)는 템플릿 값 그대로입니다.
- 추가되는 칸: `content.overview`(전체 요약), `medication_guides[].ai_explanation`(쉬운 설명), `medication_guides[].key_points`(요점 0~3개), `content.generated_by`(`llm` 또는 `rule`). `life_guides[].body`는 사용자 생활 정보에 맞춰 다시 씁니다(제목은 그대로).
- 문장마다 안전 검사를 합니다: 운전 가능·안전 단정, 복용 중단·용량 변경, 복용량 숫자(예: `2정`), 300자 초과면 그 문장만 버리고 템플릿 값을 씁니다. 모르는 `medication_id`나 초안에 없는 생활 가이드 제목도 버립니다.
- LLM 호출이 실패하면 템플릿 결과에 `generated_by: "rule"`을 붙여 저장합니다.
- `guides.model`에는 `LLM_MODEL`, `prompt_version`에는 `guide-llm-v2`이 들어가므로 템플릿 가이드와 캐시가 섞이지 않습니다.

## 알려진 한계
- `drug_actions.action` 칸에 대상 이름이 섞인 행이 있어(예: 타이레놀정500 상호작용) `action_type`이 있으면 그것을 씁니다.
- `drug_driving_warnings`(운전주의 근거 문장)는 아직 비어 있어 쓰지 않습니다. 채워지면 운전 질문의 근거로 우선 쓰면 됩니다.
- 전문의약품(제품허가정보)은 이번 데이터에 없어서 처방약은 찾을 수 없습니다.
- 규칙 모드의 약 이름 추출은 제형 접미사(정·캡슐 등)나 "○○ 먹는" 형태에 의존합니다. 화면에서 약을 직접 고르면 이 한계를 피할 수 있습니다.
- 규칙 모드 답변은 근거 원문을 잘라 보여 줍니다. 쉬운 말 요약은 LLM 모드에서만 나옵니다.
- 실제 복약 안내에 쓰기 전에 의료 전문가 검토가 필요합니다.
