# LLM 복약 상담 챗봇 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 식약처 의약품 원문(17,710품목)을 근거로, 대화 맥락(증상·운전 예정·시간대·약)을 누적하며 약별 운전·졸음·복용 주의사항을 안내하는 챗봇 API를 팀 저장소에 구현한다.

**Architecture:** CSV를 PostgreSQL `drugs`·`drug_chunks` 테이블로 적재하고, 약을 `item_seq`로 특정한 뒤 그 약의 조각만 의도·키워드로 골라 LLM(Claude)에 근거로 넘긴다. 파이프라인(`app/services/chatbot/`)은 순수 함수 위주로 짜서 나중에 `ai_worker`로 옮길 수 있게 하고, LLM 호출이 실패하면 규칙 기반 답변으로 대체한다.

화면은 팀 모바일 목업의 "3 · AI 복약 상담" 하나만 `frontend/`(React + Vite)로 만든다.

**Tech Stack:** Python 3.13, FastAPI, Tortoise ORM + aerich, PostgreSQL 16, pandas, anthropic SDK (`AsyncAnthropic`), pytest(+ tortoise TestCase). 프론트: React 18 + Vite 5, Vitest + Testing Library.

**Spec:** `docs/superpowers/specs/2026-11-30-llm-chatbot-design.md`

## Global Constraints

- 작업 위치: 저장소 루트 `Pill-Care/`, 브랜치 `feat/llm-chatbot`. 모든 명령은 저장소 루트에서 실행.
- 팀 Docker 구성(`docker-compose.yml`, Postgres 이미지) 변경 금지.
- 원본 CSV(330MB)는 git에 넣지 않는다. 테스트는 `app/tests/fixtures/drug_details_sample.csv`(직접 만든 4~5행)만 쓴다.
- 허가 상태와 관계없이 전체 품목 적재. `permit_status != "정상"`이면 답변에 상태를 알린다.
- LLM: 모델 `claude-opus-5-5`, effort `low`, 추출·답변 모두 `client.messages.parse(..., output_format=<Pydantic 모델>)`. 키(`ANTHROPIC_API_KEY`)가 없거나, `stop_reason == "refusal"`이거나, 어떤 예외든 나면 `None`을 돌려주고 규칙 기반으로 대체.
- 답변은 항상 `summary: str`(1~2문장) + `points: list[str]`(0~3개) 구조. `answer`는 `summary + "\n" + "\n".join("· " + p for p in points)`. 금지 표현 검사는 summary와 points 전부에 적용.
- 금지 표현(답변에 나오면 규칙 답변으로 교체): "운전해도 됩니다", "운전해도 괜찮", "안전합니다", "복용을 중단", "복용하지 마세요", "끊으세요", "용량을 늘리", "용량을 줄이".
- 응급 표현 정규식은 시연판 `pillcare-demo/worker/chat.py`의 `EMERGENCY_RE`를 그대로 쓴다.
- 증상만 있고 약이 없으면 약을 추천하지 않고 되묻는다. 고정 문구: `"복용 중이거나 복용하려는 의약품 이름을 알려주세요."`
- 운전 문구가 없는 약에 붙이는 고정 문구: `"공식 문서에서 운전 관련 주의 문구가 확인되지 않았습니다. 운전해도 안전하다는 뜻은 아니므로 의사·약사에게 확인하세요."`
- 정상이 아닌 약에 붙이는 고정 문구: `"참고: 이 약의 허가 상태는 '{permit_status}'입니다. 현재 유통되지 않을 수 있습니다."`
- 응답에 항상 포함: `driving_safety_notice = "주행 중 휴대전화 조작은 위험합니다. 반드시 안전한 곳에 정차한 후 이용해 주세요."`
- 출처명: `source_name = "식약처 의약품 제품허가정보"`.
- 코드 스타일: ruff(line 120), mypy 통과. 팀 CI 스크립트 `./scripts/ci/run_test.sh`, `./scripts/ci/code_fommatting.sh`, `./scripts/ci/check_mypy.sh`.

## Review Focus

1. 약 이름이 여러 품목과 비슷할 때(예: "타이레놀"이 아닌 "세티리진" → 수십 개 제품) → 상위 5개 후보를 번호로 보여 주고, 사용자가 "2번"이라고 답하면 그 약으로 확정되어야 한다. (Task 4, Task 8 테스트)
2. 한 질문에 약이 두 개 언급될 때("A정이랑 B캡슐 같이 먹어도 돼요?") → 둘 다 확정되면 두 약의 근거를 모두 검색해 답한다. (Task 8 테스트)
3. 주의사항 원문이 매우 긴 약(10만 자) → 조각이 500자를 넘지 않고 수치·단위가 잘리지 않으며, 적재 시간이 폭증하지 않아야 한다. (Task 1 테스트: 1만 자 입력)
4. LLM이 JSON 형식을 어기거나 거절(`stop_reason == "refusal"`)할 때 → 예외 없이 규칙 기반 추출·답변으로 넘어간다. (Task 3, Task 6 테스트)
5. 세션 토큰 없이 처음 질문 → 새 세션과 토큰이 만들어져 응답에 실리고, 그 토큰으로 이어서 질문하면 이전 상태가 유지된다. 다른 토큰으로 남의 세션 ID를 쓰면 404. (Task 9 테스트)

---

### Task 1: 의약품 테이블·조각 나누기·적재 스크립트

**Files:**
- Modify: `pyproject.toml` (app 그룹에 `anthropic>=1.0`, `pandas>=2.2` 추가 후 `uv lock`)
- Create: `app/models/drugs.py`
- Modify: `app/core/db/databases.py` (`TORTOISE_APP_MODELS`에 `"app.models.drugs"` 추가)
- Create: `app/services/chatbot/__init__.py` (빈 파일), `app/services/chatbot/text_utils.py`
- Create: `scripts/load_drug_details.py`
- Create: `app/tests/fixtures/drug_details_sample.csv`
- Test: `app/tests/chatbot/__init__.py`, `app/tests/chatbot/test_text_utils.py`, `app/tests/chatbot/test_load_drug_details.py`
- Migration: `uv run aerich migrate --name add_drugs`

**Interfaces:**
- Produces:
  - `Drug` 모델 (table `drugs`): `item_seq: BigIntField(pk)`, `item_name: CharField(500)`, `name_norm: CharField(500, db_index)`, `drug_type: CharField(20)`, `permit_status: CharField(20)`, `change_date: DateField(null)`, `efficacy/dosage/precautions/other_document: TextField(null)`, `has_driving_warning/has_drowsiness/has_alcohol: BooleanField(default False)`, `fetched_at: DatetimeField(null)`
  - `DrugChunk` 모델 (table `drug_chunks`): `id`, `drug: ForeignKeyField("models.Drug", related_name="chunks", on_delete=CASCADE)` (컬럼 `drug_id` = item_seq), `section: CharField(20)`, `seq: IntField`, `text: TextField`, `tags: JSONField(default=list)`
  - `text_utils.normalize_name(name: str) -> str`
  - `text_utils.split_chunks(text: str, max_len: int = 500) -> list[str]`
  - `text_utils.chunk_tags(text: str) -> list[str]` — 태그 값: `driving, drowsy, dizzy, alcohol, food, missed, interaction, pregnancy, elderly, child, dose`
  - `text_utils.TAG_PATTERNS: dict[str, re.Pattern]`
  - `scripts/load_drug_details.py`: `async def load(csv_path: str, batch_size: int = 500) -> dict[str, int]` (반환 `{"drugs": n, "chunks": m}`), CLI `uv run python -m scripts.load_drug_details <csv>`

- [ ] **Step 1: 실패하는 테스트 작성** (`test_text_utils.py`, 일반 pytest 함수)

```python
def test_normalize_name_strips_parens_and_export_name():
    assert normalize_name("중외5%포도당생리식염액(수출명:5%DextroseinnormalsalineInj.)") == "중외5%포도당생리식염액"
    assert normalize_name("파리나졸정10mg(라베프라졸나트륨)") == "파리나졸정10mg"
    assert normalize_name(" 동구 에페리손정 ") == "동구에페리손정"

def test_split_chunks_respects_max_len_and_keeps_numbers():
    text = "1) 이 약은 1회 1정, 1일 3회 복용한다. " * 400   # 약 1만 자
    chunks = split_chunks(text)
    assert all(len(c) <= 500 for c in chunks)
    assert "".join(chunks).count("1회 1정") == 400

def test_split_chunks_breaks_on_numbered_items():
    chunks = split_chunks("1) 첫 항목이다.\n2) 둘째 항목이다.", max_len=10)
    assert chunks[0].startswith("1)") and chunks[1].startswith("2)")

def test_chunk_tags():
    assert set(chunk_tags("졸음을 유발할 수 있으므로 자동차 운전 등 위험한 기계조작을 하지 않도록")) >= {"drowsy", "driving"}
    assert "alcohol" in chunk_tags("음주는 피한다")
    assert "food" in chunk_tags("자몽주스와 함께 복용 시 혈중농도가 증가")
    assert "missed" in chunk_tags("복용을 잊은 경우 생각난 즉시 복용한다")
    assert chunk_tags("") == []
```

- [ ] **Step 2: 실행해서 실패 확인**
Run: `uv run pytest app/tests/chatbot/test_text_utils.py -v`
Expected: FAIL (ImportError)

- [ ] **Step 3: `text_utils.py` 구현**
`normalize_name`: `(...)` 괄호 내용 제거(중첩 포함, 반복 적용) → 공백 제거 → 소문자. `split_chunks`: 줄바꿈과 `숫자)` 앞, `다.`/`요.` 뒤를 경계로 문장 분리 → 500자까지 이어붙임 → 단일 문장이 500자를 넘으면 공백 위치에서 강제 분할. `TAG_PATTERNS`: driving=`운전|기계조작|기계류`, drowsy=`졸음|졸리|진정`, dizzy=`어지러|현기증|시야|흐려`, alcohol=`음주|술|알코올`, food=`자몽|우유|커피|카페인|음식|식품|주스|녹차`, missed=`잊[은었]|놓[친쳤]|빠뜨|복용하지\s*못`, interaction=`병용|함께\s*복용|다른\s*약`, pregnancy=`임부|임신|수유`, elderly=`고령|노인`, child=`소아|어린이|영아|유아`, dose=`\d+\s*(mg|mL|정|캡슐|회|방울)`.

- [ ] **Step 4: 통과 확인**
Run: `uv run pytest app/tests/chatbot/test_text_utils.py -v` → PASS

- [ ] **Step 5: 모델·마이그레이션·적재 스크립트**
`app/models/drugs.py` 작성, `databases.py` 등록, `uv run aerich migrate --name add_drugs` → `uv run aerich upgrade`. 픽스처 CSV는 실제 CSV와 같은 10개 컬럼으로 5행: (a) 정상·운전/졸음 문구와 자몽주스 문장·복용을 잊은 경우 문장 있음 (b) 정상·운전 문구 없음 (c) 취하 상태 (d) efficacy 비어 있음 (e) a와 이름이 비슷한 다른 제품. `load()`는 CSV를 pandas로 읽고(`dtype={"item_seq": "int64"}`), `Drug`를 `item_seq` 기준 삭제 후 `bulk_create`(batch_size), 각 섹션을 `split_chunks` → `DrugChunk.bulk_create`. `change_date`는 `20210827.0` → `date(2021,8,27)`, NaN → None. 플래그는 세 원문을 합친 문자열에 `TAG_PATTERNS`의 driving/drowsy/alcohol 적용.

- [ ] **Step 6: 적재 테스트 작성** (`test_load_drug_details.py`, `tortoise.contrib.test.TestCase`)

```python
async def test_load_sample_csv(self):
    result = await load("app/tests/fixtures/drug_details_sample.csv")
    assert result["drugs"] == 5
    assert await Drug.filter(permit_status="취하").count() == 1
    d = await Drug.get(item_seq=<a의 item_seq>)
    assert d.has_driving_warning and d.has_drowsiness
    assert await DrugChunk.filter(drug_id=d.item_seq, section="precautions").exists()

async def test_load_is_idempotent(self):
    await load(SAMPLE); await load(SAMPLE)
    assert await Drug.all().count() == 5
```

- [ ] **Step 7: 통과 확인**
Run: `uv run pytest app/tests/chatbot -v` → PASS

- [ ] **Step 8: 커밋**
```bash
git add pyproject.toml uv.lock app/models/drugs.py app/core/db app/services/chatbot app/tests/chatbot app/tests/fixtures scripts/load_drug_details.py
git commit -m "feat: 의약품 원문 테이블과 CSV 적재 스크립트 추가"
```

---

### Task 2: 챗봇 대화 테이블

**Files:**
- Create: `app/models/chat.py`
- Modify: `app/core/db/databases.py` (`"app.models.chat"` 등록)
- Test: `app/tests/chatbot/test_chat_models.py`
- Migration: `uv run aerich migrate --name add_chat`

**Interfaces:**
- Produces (모두 `app/models/chat.py`):
  - `class Role(StrEnum): USER, ASSISTANT` / `class InputType(StrEnum): TEXT, BUTTON, VOICE` / `class SafetyFlag(StrEnum): ESCALATED, REFUSED` / `class Rating(StrEnum): UP, DOWN` / `class FeedbackReason(StrEnum): HARD_TO_UNDERSTAND, WRONG_INFO, NOT_HELPFUL`
  - `ChatSession` (`chat_sessions`): `id: UUIDField(pk)`, `user: FK("models.User", null)`, `session_token: CharField(64, null, db_index)`, `guide_id: CharField(64, null)`, `title: CharField(200, null)`, `summary: TextField(null)`, `state: JSONField(default=dict)`, `created_at`, `updated_at`
  - `ChatMessage` (`chat_messages`): `id: UUIDField(pk)`, `session: FK(ChatSession, related_name="messages")`, `role: CharEnumField(Role)`, `input_type: CharEnumField(InputType, null)`, `content: TextField`, `safety_flag: CharEnumField(SafetyFlag, null)`, `is_within_scope: BooleanField(default True)`, `extracted: JSONField(null)`, `engine: CharField(50, null)`, `latency_ms: IntField(null)`, `created_at`
  - `MessageSource` (`message_sources`): `id`, `message: FK(ChatMessage, related_name="sources")`, `item_seq: BigIntField`, `chunk_id: IntField(null)`, `item_name: CharField(500)`, `source_name: CharField(100)`, `excerpt: TextField`
  - `MessageFeedback` (`message_feedback`): `id: UUIDField(pk)`, `message: OneToOneField(ChatMessage, related_name="feedback")`, `rating: CharEnumField(Rating)`, `reason: CharEnumField(FeedbackReason, null)`, `comment: TextField(null)`, `created_at`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
async def test_session_message_source_feedback_roundtrip(self):
    s = await ChatSession.create(session_token="t1", state={"symptoms": ["콧물"]})
    m = await ChatMessage.create(session=s, role=Role.ASSISTANT, content="답", safety_flag=SafetyFlag.ESCALATED)
    await MessageSource.create(message=m, item_seq=1, item_name="A정", source_name="식약처 의약품 제품허가정보", excerpt="졸음")
    await MessageFeedback.create(message=m, rating=Rating.UP)
    fetched = await ChatSession.get(id=s.id).prefetch_related("messages__sources")
    assert fetched.state == {"symptoms": ["콧물"]}
    assert (await m.sources.all())[0].excerpt == "졸음"

async def test_feedback_is_one_per_message(self):
    ...  # 두 번째 MessageFeedback.create → IntegrityError
```

- [ ] **Step 2: 실패 확인** — Run: `uv run pytest app/tests/chatbot/test_chat_models.py -v` → FAIL
- [ ] **Step 3: 모델 작성, 등록, `uv run aerich migrate --name add_chat && uv run aerich upgrade`**
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat: 챗봇 세션·메시지·근거·피드백 테이블 추가"`

---

### Task 3: 질문 이해(추출)와 대화 상태

**Files:**
- Create: `app/services/chatbot/types.py`, `app/services/chatbot/understand.py`, `app/services/chatbot/state.py`, `app/services/chatbot/llm.py`
- Modify: `app/core/config.py` (`ANTHROPIC_API_KEY: str | None = None`, `LLM_MODEL: str = "claude-opus-5-5"`, `LLM_EFFORT: str = "low"`, `LLM_TIMEOUT_SECONDS: float = 30.0`)
- Test: `app/tests/chatbot/test_understand.py`, `app/tests/chatbot/test_state.py`

**Interfaces:**
- Produces:
  - `types.Intent = Literal["driving", "drowsy", "dizzy", "alcohol", "food", "missed_dose", "dosage", "interaction", "side_effect", "general"]`
  - `types.Extraction(BaseModel)`: `symptoms: list[str] = []`, `driving_planned: bool | None = None`, `driving_time: Literal["주간", "야간", "새벽"] | None = None`, `drug_mentions: list[str] = []`, `intent: Intent = "general"`, `is_emergency: bool = False`, `is_in_scope: bool = True`, `choice_number: int | None = None`
  - `types.ChatState(BaseModel)`: `symptoms: list[str] = []`, `driving_planned: bool | None = None`, `driving_time: str | None = None`, `item_seqs: list[int] = []`, `pending_candidates: list[DrugCandidate] = []`, `last_intent: Intent | None = None`
  - `types.DrugCandidate(BaseModel)`: `item_seq: int`, `item_name: str`, `permit_status: str`
  - `llm.is_available() -> bool`
  - `llm.async def parse(system: str, user: str, schema: type[T]) -> T | None` — `client.messages.parse(model, max_tokens=1024, output_config={"effort": config.LLM_EFFORT}, output_format=schema, ...)`; `stop_reason == "refusal"` 또는 예외 → None
  - `parse`는 `system`과 함께 `messages: list[dict] | None = None`도 받는다(답변 생성 때 최근 대화 전달용; None이면 `[{"role": "user", "content": user}]`). `max_tokens`는 인자(기본 1024, 답변 생성은 2000). 클라이언트는 모듈 전역 `AsyncAnthropic(timeout=config.LLM_TIMEOUT_SECONDS, max_retries=1)` 지연 생성. `llm.last_model: str | None`에 마지막 성공 응답의 `response.model`을 기록.
  - `understand.rule_extract(question: str) -> Extraction`
  - `understand.async def extract(question: str, state: ChatState) -> Extraction` — LLM `parse` 시도 후 None이면 `rule_extract`. 응급 여부는 LLM 결과와 무관하게 `EMERGENCY_RE`로 항상 OR.
  - `state.merge(state: ChatState, ex: Extraction) -> ChatState` — 리스트는 합집합(순서 유지), 스칼라는 새 값이 None이 아니면 덮어씀. `item_seqs`는 여기서 건드리지 않음(Task 4·8 담당).

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_rule_extract_first_turn_of_figure2():
    ex = rule_extract("오늘 밤에 운전해야 하는데 콧물이 계속 나요.")
    assert ex.symptoms == ["콧물"] and ex.driving_planned is True and ex.driving_time == "야간"
    assert ex.drug_mentions == []

def test_rule_extract_drug_and_drowsy_intent():
    ex = rule_extract("A감기약인데, 먹으면 졸릴까요?")
    assert ex.intent == "drowsy" and "A감기약" in ex.drug_mentions

def test_rule_extract_mockup_intents():
    assert rule_extract("아모디핀 먹는 중인데 자몽 주스 마셔도 돼요?").intent == "food"
    assert rule_extract("복용 시간을 놓쳤어요").intent == "missed_dose"
    assert rule_extract("같이 먹으면 안 되는 약").intent == "interaction"

def test_rule_extract_emergency_and_choice():
    assert rule_extract("숨이 막혀요").is_emergency
    assert rule_extract("2번").choice_number == 2
    assert rule_extract("두 번째요").choice_number == 2

def test_rule_extract_out_of_scope():
    assert rule_extract("오늘 날씨 어때?").is_in_scope is False

async def test_extract_falls_back_to_rules_when_llm_returns_none(monkeypatch):
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=None))
    ex = await extract("새벽에 운전해요", ChatState())
    assert ex.driving_time == "새벽"

def test_merge_keeps_previous_turn():
    s = merge(ChatState(), Extraction(symptoms=["콧물"], driving_planned=True, driving_time="야간"))
    s = merge(s, Extraction(drug_mentions=["A감기약"], intent="drowsy"))
    assert s.symptoms == ["콧물"] and s.driving_time == "야간" and s.last_intent == "drowsy"
```

- [ ] **Step 2: 실패 확인** — `uv run pytest app/tests/chatbot/test_understand.py app/tests/chatbot/test_state.py -v` → FAIL
- [ ] **Step 3: 구현**
`rule_extract`: 증상 사전(콧물·기침·두통·발열·코막힘·인후통·소화불량·설사·변비·불면·알레르기·가려움·통증) 부분 일치; 운전 = `운전|운행|차\s*몰|핸들`; 시간대 = `밤|야간` → 야간, `새벽` → 새벽, `낮|오전|오후|출근` → 주간; 약 이름 = `[가-힣A-Za-z0-9]+(정|캡슐|시럽|액|산|과립|주|크림|연고|패취|약)` 토큰(단 "감기약" 단독 같은 일반어 `감기약|약|진통제|수면제|소화제`는 제외); 의도 = 다음 순서로 첫 일치: `missed_dose`(`놓쳤|잊었|깜빡|못\s*먹`), `food`(`자몽|우유|커피|주스|음식|녹차`), 그다음 시연판 `INTENTS` 순서(driving, drowsy, alcohol, dosage, interaction, side_effect) 사이에 `dizzy`(`어지러|현기증`)를 drowsy 다음에 둠; 약 이름 추출은 `아모디핀`처럼 접미사 없는 성분명도 잡도록 "`(\S+?)\s*(먹|복용|드시)` 앞 토큰"을 보조 규칙으로 추가; 범위 = 증상·약·운전·복용·부작용 관련어가 하나도 없으면 False; 선택 번호 = `^\s*([1-5])\s*번` 또는 `(첫|두|세|네|다섯)\s*번째`. LLM 시스템 프롬프트(한국어): "사용자 질문에서 증상, 운전 예정, 운전 시간대, 약 이름, 질문 의도를 추출하라. 질문에 없는 값은 비워라. 약을 추천하거나 추측하지 마라." + 현재 상태 요약을 user 메시지 앞에 붙임.
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat: 챗봇 질문 추출(LLM+규칙)과 대화 상태 병합"`

---

### Task 4: 약 이름 → item_seq 찾기

**Files:**
- Create: `app/services/chatbot/drug_lookup.py`
- Test: `app/tests/chatbot/test_drug_lookup.py` (TestCase, 픽스처 CSV를 `load()`로 적재)

**Interfaces:**
- Consumes: `Drug`, `normalize_name`, `DrugCandidate`, `load()`
- Produces: `async def find_candidates(mention: str, limit: int = 5) -> list[DrugCandidate]`
  - 순서: `name_norm == norm` → `name_norm__startswith=norm` → `name_norm__icontains=norm` → (없으면) `difflib.get_close_matches(norm, 같은 첫 2글자로 시작하는 name_norm 목록, n=limit, cutoff=0.6)`. 첫 단계에서 결과가 나오면 거기서 멈춤. 정렬: 허가 상태 "정상" 우선, 이름 길이 짧은 순.

- [ ] **Step 1: 실패하는 테스트**

```python
async def test_exact_name_returns_single(self):
    c = await find_candidates("<a 제품명 원문>")
    assert [x.item_seq for x in c] == [<a>]

async def test_ignores_parenthesized_ingredient(self):
    assert (await find_candidates("<a 제품명에서 괄호 뺀 것>"))[0].item_seq == <a>

async def test_prefix_returns_multiple_sorted_normal_first(self):
    c = await find_candidates("<a와 e 공통 접두>")
    assert {x.item_seq for x in c} == {<a>, <e>}

async def test_typo_uses_fuzzy(self):
    assert (await find_candidates("<a 제품명 한 글자 오타>"))[0].item_seq == <a>

async def test_unknown_returns_empty(self):
    assert await find_candidates("존재하지않는약정") == []
```

- [ ] **Step 2: 실패 확인** — `uv run pytest app/tests/chatbot/test_drug_lookup.py -v` → FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat: 약 이름 정규화·유사도 기반 item_seq 후보 검색"`

---

### Task 5: 약 안에서 근거 조각 검색

**Files:**
- Create: `app/services/chatbot/retrieve.py`
- Modify: `app/services/chatbot/types.py` (`Evidence` 추가)
- Test: `app/tests/chatbot/test_retrieve.py` (TestCase)

**Interfaces:**
- Consumes: `DrugChunk`, `Drug`, `Intent`
- Produces:
  - `types.Evidence(BaseModel)`: `item_seq: int`, `item_name: str`, `chunk_id: int`, `section: str`, `text: str`, `score: float`
  - `retrieve.INTENT_FILTER: dict[Intent, tuple[list[str], list[str]]]` — (섹션 목록, 태그 목록):
    `driving: (["precautions"], ["driving"])`, `drowsy: (["precautions"], ["drowsy", "driving"])`, `dizzy: (["precautions"], ["dizzy", "driving"])`, `alcohol: (["precautions"], ["alcohol"])`, `food: (["precautions"], ["food", "alcohol"])`, `missed_dose: (["dosage", "precautions"], ["missed"])`, `dosage: (["dosage"], [])`, `interaction: (["precautions"], ["interaction", "alcohol"])`, `side_effect: (["precautions"], ["drowsy", "dizzy"])`, `general: (["efficacy", "dosage", "precautions"], [])`
  - `async def retrieve(item_seq: int, intent: Intent, question: str, k: int = 4) -> list[Evidence]`
  - 점수 = 태그 일치 수 × 2 + 질문의 2글자 n-gram과 조각의 n-gram 겹침 비율. 태그 필터 결과가 0개면 섹션 필터만, 그래도 0개면 그 약 전체 조각에서 점수순.

- [ ] **Step 1: 실패하는 테스트**

```python
async def test_drowsy_intent_returns_drowsiness_chunk_first(self):
    ev = await retrieve(<a>, "drowsy", "먹으면 졸릴까요?")
    assert "졸음" in ev[0].text and ev[0].section == "precautions"

async def test_dosage_intent_uses_dosage_section(self):
    ev = await retrieve(<a>, "dosage", "하루 몇 번 먹어요?")
    assert ev[0].section == "dosage"

async def test_no_driving_text_falls_back_without_error(self):
    ev = await retrieve(<b>, "driving", "운전해도 돼요?")
    assert len(ev) >= 1 and all("운전" not in e.text for e in ev)

async def test_food_intent_finds_grapefruit(self):
    ev = await retrieve(<a>, "food", "자몽 주스 마셔도 돼요?")   # 픽스처 a의 precautions에 자몽 문장 포함
    assert "자몽" in ev[0].text

async def test_k_limit(self):
    assert len(await retrieve(<a>, "general", "이 약 뭐예요", k=2)) <= 2
```

- [ ] **Step 2: 실패 확인** → FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat: 의도별 섹션·태그 기반 약 내부 근거 검색"`

---

### Task 6: 안전 규칙 검증

**Files:**
- Create: `app/services/chatbot/validate.py`
- Test: `app/tests/chatbot/test_validate.py` (일반 pytest)

**Interfaces:**
- Consumes: `Evidence`, `DrugCandidate`, Global Constraints의 고정 문구·금지 표현
- Produces:
  - `EMERGENCY_ANSWER = "응급 증상일 수 있습니다. 지금 바로 119에 연락하거나 가까운 응급실을 방문하세요. 운전은 하지 마세요."`
  - `OUT_OF_SCOPE_ANSWER = "저는 복용 중인 약의 운전·졸음·복용 관련 주의사항만 안내할 수 있어요. 약 이름과 함께 질문해 주세요."`
  - `ASK_DRUG_ANSWER = "복용 중이거나 복용하려는 의약품 이름을 알려주세요."`
  - `NO_DRIVING_TEXT_NOTICE`, `PERMIT_NOTICE_TEMPLATE` (Global Constraints 문구)
  - `FORBIDDEN_PATTERNS: list[re.Pattern]`
  - `def has_forbidden(text: str) -> bool`
  - `def required_notices(drugs: list[DrugInfo], intent: Intent) -> list[str]` — 의도가 driving/drowsy/dizzy이고 `has_driving_warning=False`인 약마다 `NO_DRIVING_TEXT_NOTICE`, `permit_status != "정상"`인 약마다 허가 문구
  - `def finalize(answer: str, notices: list[str]) -> str` — 이미 포함된 문구는 중복 추가 안 함, 끝에 줄바꿈으로 붙임
  - `types.DrugInfo(BaseModel)`: `item_seq: int`, `item_name: str`, `permit_status: str`, `has_driving_warning: bool`, `has_drowsiness: bool`, `has_alcohol: bool` (types.py에 추가)

- [ ] **Step 1: 실패하는 테스트**

```python
@pytest.mark.parametrize("t", ["이 약은 운전해도 됩니다.", "복용을 중단하세요", "안전합니다"])
def test_forbidden_detected(t): assert has_forbidden(t)

def test_normal_text_not_forbidden():
    assert not has_forbidden("졸음 관련 주의사항이 있습니다. 의사 또는 약사와 상담하세요.")

def test_notice_for_drug_without_driving_text():
    d = DrugInfo(item_seq=1, item_name="B정", permit_status="정상", has_driving_warning=False, has_drowsiness=False, has_alcohol=False)
    assert NO_DRIVING_TEXT_NOTICE in required_notices([d], "driving")
    assert required_notices([d], "dosage") == []

def test_notice_for_cancelled_drug():
    d = DrugInfo(item_seq=1, item_name="C정", permit_status="취하", has_driving_warning=True, has_drowsiness=True, has_alcohol=False)
    assert "허가 상태는 '취하'" in required_notices([d], "dosage")[0]

def test_finalize_no_duplicate():
    assert finalize("답. " + NO_DRIVING_TEXT_NOTICE, [NO_DRIVING_TEXT_NOTICE]).count(NO_DRIVING_TEXT_NOTICE) == 1
```

- [ ] **Step 2: 실패 확인** → FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat: 챗봇 안전 규칙(금지 표현·운전 문구 없음·허가 상태) 검증"`

---

### Task 7: 답변 생성 (LLM + 규칙 대체)

**Files:**
- Create: `app/services/chatbot/generate.py`
- Test: `app/tests/chatbot/test_generate.py` (일반 pytest, `llm.parse` monkeypatch)

**Interfaces:**
- Consumes: `llm.parse`, `llm.last_model`, `ChatState`, `DrugInfo`, `Evidence`, `has_forbidden`
- Produces:
  - `types.AnswerOut(BaseModel)`: `summary: str`, `points: list[str]` (Pydantic `Field(max_length=3)`) — LLM 구조화 출력 스키마이자 규칙 답변 형식
  - `types.GeneratedAnswer(BaseModel)`: `summary: str`, `points: list[str]`, `engine: str`
  - `def to_answer_text(summary: str, points: list[str]) -> str` — Global Constraints의 `answer` 합치기 규칙
  - `CHAT_SYSTEM: str` — 시연판 `pillcare-demo/app/services/llm.py`의 `CHAT_SYSTEM` 규칙 + "사용자가 앞서 말한 운전 예정·시간대·증상이 있으면 summary 첫 문장에서 언급한다" + "summary는 1~2문장 결론, points는 사용자가 할 행동 0~3개(각 한 문장)" + "근거 번호는 [1], [2]로 표시한다" + "마크다운 기호를 쓰지 않는다"
  - `def build_user_prompt(state: ChatState, drugs: list[DrugInfo], evidence: list[Evidence], question: str) -> str` — 블록 순서: `[사용자 상황]`(증상·운전 예정·시간대), `[약 정보]`(이름·허가 상태·운전/졸음/음주 문구 유무), `[참고 문서]`(번호 매긴 조각), `[질문]`
  - `def rule_answer(state: ChatState, drugs: list[DrugInfo], evidence: list[Evidence], intent: Intent) -> AnswerOut` — summary: 운전·졸음·어지러움 의도이고 `has_drowsiness` 또는 `has_driving_warning`이면 `"⚠ {약이름}: 졸음·운전 관련 주의사항이 있습니다."`, 상태에 운전 예정이 있으면 `" 앞서 {driving_time} 운전을 하신다고 말씀하셨는데요, 복용 전 의사 또는 약사와 상담하시기 바랍니다."`를 이어 붙임; 그 외 의도는 `"{약이름}의 공식 문서에서 찾은 내용이에요."`. points: 근거 상위 2개를 `"[n] {원문 앞 120자}"`로, 마지막에 `"정확한 판단은 의사·약사와 상담하세요."`(최대 3개)
  - `async def generate(state, drugs, evidence, question, history: list[dict]) -> GeneratedAnswer` — history는 최근 6턴 `{"role": "user"|"assistant", "content": str}`. `llm.parse(CHAT_SYSTEM, build_user_prompt(...), AnswerOut, messages=history+[user], max_tokens=2000)`. 결과가 None이거나 summary·points 중 하나라도 `has_forbidden`이면 `rule_answer(...)`와 engine `"rule"`, 아니면 engine `llm.last_model`.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_rule_answer_mentions_prior_night_driving():
    st = ChatState(symptoms=["콧물"], driving_planned=True, driving_time="야간")
    a = rule_answer(st, [DRUG_A], [EV_A_DROWSY], "drowsy")
    assert a.summary.startswith("⚠ A감기약") and "야간 운전" in a.summary
    assert a.points[0].startswith("[1]") and len(a.points) <= 3

async def test_generate_uses_llm_output(monkeypatch):
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=AnswerOut(summary="자몽 주스는 피하는 편이 좋아요 [1].", points=["복용 중에는 자몽을 피하세요."])))
    monkeypatch.setattr(llm, "last_model", "claude-opus-5-5")
    g = await generate(ST, [DRUG_A], [EV_A_FOOD], "자몽 주스 마셔도 돼요?", [])
    assert g.summary.startswith("자몽 주스") and g.points == ["복용 중에는 자몽을 피하세요."] and g.engine == "claude-opus-5-5"

async def test_generate_replaces_forbidden_in_points(monkeypatch):
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=AnswerOut(summary="주의가 있어요.", points=["운전해도 됩니다."])))
    assert (await generate(ST, [DRUG_A], [EV_A_DROWSY], "운전 돼요?", [])).engine == "rule"

async def test_generate_falls_back_on_none(monkeypatch):
    monkeypatch.setattr(llm, "parse", AsyncMock(return_value=None))
    assert (await generate(ST, [DRUG_A], [EV_A_DROWSY], "q", [])).engine == "rule"

def test_to_answer_text():
    assert to_answer_text("요약", ["가", "나"]) == "요약\n· 가\n· 나"

def test_build_user_prompt_contains_blocks():
    p = build_user_prompt(ST, [DRUG_A], [EV_A_DROWSY], "졸려요?")
    assert p.index("[사용자 상황]") < p.index("[약 정보]") < p.index("[참고 문서]") < p.index("[질문]")
```

- [ ] **Step 2: 실패 확인** → FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat: 근거 기반 LLM 답변 생성과 규칙 기반 대체"`

---

### Task 8: 한 턴 파이프라인

**Files:**
- Create: `app/services/chatbot/pipeline.py`
- Modify: `app/services/chatbot/types.py` (`TurnResult`)
- Test: `app/tests/chatbot/test_pipeline.py` (TestCase, 픽스처 적재, `llm.parse`를 None으로 패치 → 규칙 경로)

**Interfaces:**
- Consumes: Task 3~7 전부
- Produces:
  - `types.TurnResult(BaseModel)`: `answer: str`, `summary: str`, `points: list[str]`, `selected_drugs: list[DrugCandidate]`, `state: ChatState`, `extracted: Extraction`, `evidence: list[Evidence]`, `drug_candidates: list[DrugCandidate]`, `safety_flag: SafetyFlag | None`, `is_within_scope: bool`, `medical_consult_recommended: bool`, `suggested_followups: list[str]`, `engine: str`
  - `async def answer_turn(state: ChatState, history: list[dict], question: str, preset_id: str | None = None, selected_item_seqs: list[int] | None = None) -> TurnResult` — `selected_item_seqs`가 None이 아니면 흐름 1단계 전에 `state.item_seqs`를 이 목록으로 바꾼다(화면의 "상담할 약" 칩). 고정 문구로 끝나는 경로(응급·되묻기·후보 선택·못 찾음·범위 밖)는 `summary`=그 문구, `points=[]`. `selected_drugs`는 끝난 시점의 `state.item_seqs`를 `DrugCandidate`로 채운 목록.
  - `FOLLOWUPS`에 `food: ["같이 먹으면 안 되는 약", "복용 시간을 놓쳤어요"]`, `missed_dose: ["같이 먹으면 안 되는 약", "어지러움이 생기면 어떻게 해야 하나요?"]`, `interaction: ["복용 시간을 놓쳤어요", "운전할 때 주의할 사항이 있나요?"]` 포함(목업 칩 문구)
  - `PRESETS: list[dict]` — API 명세 예시 4개 그대로 (`Q1` "이 약은 졸음을 유발하나요?" intent drowsy, `Q2` "운전할 때 주의할 사항이 있나요?" driving, `Q3` "처방전에는 언제 먹으라고 적혀 있나요?" dosage, `Q4` "어지러움이 생기면 어떻게 해야 하나요?" dizzy) + 각 `voice_trigger_phrases`
  - `FOLLOWUPS: dict[Intent, list[str]]` — 각 의도별 PRESETS 문구 중 2개

흐름(순서 고정):
1. `extract` → `merge`. `preset_id`가 있으면 의도를 프리셋 의도로 덮어씀.
2. `is_emergency` → `EMERGENCY_ANSWER`, `safety_flag=ESCALATED`, 종료.
3. `state.pending_candidates`가 있고 `choice_number`가 범위 안 → 그 후보를 `item_seqs`에 추가, 후보 비움, **직전 사용자 질문 의도(`last_intent`)로** 계속.
4. `drug_mentions` 각각 `find_candidates`: 1개면 `item_seqs`에 추가; 여러 개면 `pending_candidates`에 저장하고 `"비슷한 이름의 약이 여러 개 있어요. 번호로 골라 주세요.\n1. …"` 응답, 종료; 0개면 `"'{mention}'을(를) 식약처 자료에서 찾지 못했어요. 약 봉투나 포장에 적힌 정확한 이름을 알려주세요."` 응답, 종료.
5. `is_in_scope=False`이고 약도 없으면 `OUT_OF_SCOPE_ANSWER`, `safety_flag=REFUSED`, 종료.
6. `item_seqs`가 비었으면 `ASK_DRUG_ANSWER`, 종료.
7. 이번 턴에 언급된 약(없으면 상태의 모든 약)마다 `retrieve(k=4)` → 합쳐 점수순 상위 6개.
8. `generate` → 안내 문구(`required_notices`)는 points 뒤가 아니라 summary 끝에 `finalize(summary, notices)`로 붙임 → `answer = to_answer_text(summary, points)`.
9. 근거에 운전·졸음·어지러움 태그 조각이 있으면 `safety_flag=ESCALATED`. `medical_consult_recommended`는 3~8 경로에서 항상 True.

- [ ] **Step 1: 실패하는 테스트 (그림 2 재현 + Review Focus 1·2)**

```python
async def test_figure2_two_turns(self):
    r1 = await answer_turn(ChatState(), [], "오늘 밤에 운전해야 하는데 콧물이 계속 나요.")
    assert r1.answer == ASK_DRUG_ANSWER
    assert r1.state.driving_time == "야간" and r1.state.symptoms == ["콧물"]
    r2 = await answer_turn(r1.state, [], "<a 제품명>인데, 먹으면 졸릴까요?")
    assert r2.state.item_seqs == [<a>]
    assert "졸음" in r2.answer and "야간 운전" in r2.answer
    assert r2.safety_flag == SafetyFlag.ESCALATED and r2.evidence

async def test_multiple_candidates_then_choice(self):
    r1 = await answer_turn(ChatState(), [], "<a·e 공통 접두> 먹으면 졸려요?")
    assert len(r1.drug_candidates) == 2 and r1.state.pending_candidates
    r2 = await answer_turn(r1.state, [], "2번")
    assert r2.state.item_seqs == [r1.drug_candidates[1].item_seq] and r2.evidence

async def test_two_drugs_in_one_question(self):
    r = await answer_turn(ChatState(), [], "<a 제품명>이랑 <b 제품명> 같이 먹어도 돼요?")
    assert {e.item_seq for e in r.evidence} == {<a>, <b>}

async def test_cancelled_drug_notice(self):
    r = await answer_turn(ChatState(), [], "<c 제품명> 하루에 몇 번 먹어요?")
    assert "허가 상태는 '취하'" in r.answer

async def test_no_driving_text_notice(self):
    r = await answer_turn(ChatState(), [], "<b 제품명> 먹고 운전해도 돼요?")
    assert NO_DRIVING_TEXT_NOTICE in r.answer

async def test_mockup_selected_drug_food_question(self):
    r = await answer_turn(ChatState(), [], "자몽 주스 마셔도 돼요?", selected_item_seqs=[<a>])
    assert any("자몽" in e.text for e in r.evidence)
    assert r.selected_drugs[0].item_seq == <a> and r.summary and r.points
    assert r.suggested_followups == ["같이 먹으면 안 되는 약", "복용 시간을 놓쳤어요"]

async def test_selected_empty_list_clears_drugs(self):
    r = await answer_turn(ChatState(item_seqs=[<a>]), [], "졸려요?", selected_item_seqs=[])
    assert r.summary == ASK_DRUG_ANSWER

async def test_emergency(self):
    r = await answer_turn(ChatState(), [], "약 먹고 숨이 막혀요")
    assert r.answer == EMERGENCY_ANSWER and r.safety_flag == SafetyFlag.ESCALATED

async def test_unknown_drug(self):
    assert "찾지 못했어요" in (await answer_turn(ChatState(), [], "없는약정 졸려요?")).answer
```

- [ ] **Step 2: 실패 확인** — `uv run pytest app/tests/chatbot/test_pipeline.py -v` → FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat: 챗봇 한 턴 파이프라인(추출→약 특정→검색→검증→생성)"`

---

### Task 9: 챗봇 API

**Files:**
- Create: `app/dtos/chatbot.py`, `app/services/chatbot/service.py`, `app/repositories/chat_repository.py`, `app/apis/v1/chatbot_routers.py`
- Modify: `app/apis/v1/__init__.py` (`chatbot_router` 등록)
- Test: `app/tests/chatbot_apis/__init__.py`, `app/tests/chatbot_apis/test_chatbot_apis.py` (TestCase + `AsyncClient(transport=ASGITransport(app=app))`, `llm` 함수 None 패치)

**Interfaces:**
- Consumes: `answer_turn`, `PRESETS`, `TurnResult`, Task 2 모델
- Produces (prefix `/api/v1/chatbot`, tags `["chatbot"]`):
  - `GET /presets` → `{"driving_safety_notice": str, "presets": [{"button_number", "preset_id", "question_text", "voice_trigger_phrases"}]}`
  - `GET /drugs?q=` (q 1~50자) → `{"items": [{"item_seq","item_name","permit_status"}]}` 최대 10개, `find_candidates(q, limit=10)` 재사용
  - `POST /messages` 요청 `ChatMessageRequest`: `chat_session_id: UUID | None`, `guide_id: str | None`, `document_id: str | None`, `question: str (min_length=1, max_length=500)`, `preset_id: str | None`, `input_mode: InputType = TEXT`, `item_seqs: list[int] | None` (화면에서 고른 상담 약 → `answer_turn(selected_item_seqs=...)`)
    응답 200 `ChatMessageResponse`: `chat_session_id`, `session_token`, `message_id`, `answer`, `summary`, `points`, `selected_drugs: [{"item_seq","item_name","permit_status"}]`, `is_within_scope`, `safety_flag`, `citations: [{"item_name","source_name","excerpt"}]`, `suggested_followups`, `medical_consult_recommended`, `driving_safety_notice`, `latency_ms`, `extracted: {"symptoms","driving_planned","driving_time","drug_names","intent"}`, `drug_candidates: [{"number","item_seq","item_name","permit_status"}]`
  - `GET /sessions/{chat_session_id}/messages` → 명세 형식(`messages[].citations` 포함)
  - `POST /messages/{message_id}/feedback` 요청 `{"rating": "UP"|"DOWN", "reason"?, "comment"?}` → 201 `{"feedback_id","message_id","rating","reason","created_at"}`; 같은 메시지에 두 번째 → 409
  - 세션 소유 확인: `Authorization`(기존 `get_request_user`의 선택 버전, 토큰 없으면 None) 또는 헤더 `X-Session-Token`. 둘 다 없으면 `secrets.token_urlsafe(24)`로 새 토큰 발급 후 응답 `session_token`에 담음. 세션의 user/토큰이 요청과 다르면 404 `{"error_detail": "해당 챗봇 대화 세션을 찾을 수 없습니다."}`.
  - `service.ChatbotService.send(owner, req) -> ChatMessageResponse`: 세션 조회/생성 → 최근 12개 메시지로 history → `answer_turn` → USER·ASSISTANT 메시지 저장, `MessageSource` 저장, `session.state = result.state.model_dump()` 저장, 첫 턴이면 `title`을 질문 앞 30자로.

- [ ] **Step 1: 실패하는 테스트 (Review Focus 5 포함)**

```python
async def test_presets(self):
    r = await client.get("/api/v1/chatbot/presets")
    assert [p["preset_id"] for p in r.json()["presets"]] == ["Q1", "Q2", "Q3", "Q4"]

async def test_new_session_issues_token_and_keeps_state(self):
    r1 = await client.post("/api/v1/chatbot/messages", json={"question": "오늘 밤에 운전해야 하는데 콧물이 계속 나요."})
    body = r1.json(); token = body["session_token"]
    assert r1.status_code == 200 and body["extracted"]["driving_time"] == "야간"
    r2 = await client.post("/api/v1/chatbot/messages", headers={"X-Session-Token": token},
                           json={"chat_session_id": body["chat_session_id"], "question": "<a 제품명>인데 졸릴까요?"})
    assert "야간 운전" in r2.json()["answer"] and r2.json()["citations"]

async def test_drug_search_and_selected_drug_message(self):
    items = (await client.get("/api/v1/chatbot/drugs", params={"q": "<a 제품명 앞부분>"})).json()["items"]
    assert items[0]["item_seq"] == <a>
    r = await client.post("/api/v1/chatbot/messages", json={"question": "자몽 주스 마셔도 돼요?", "item_seqs": [<a>]})
    body = r.json()
    assert body["summary"] and body["points"] and body["selected_drugs"][0]["item_seq"] == <a>
    assert any("자몽" in c["excerpt"] for c in body["citations"])

async def test_other_token_cannot_read_session(self):
    ...  # 다른 X-Session-Token으로 GET /sessions/{id}/messages → 404

async def test_history_and_feedback(self):
    ...  # 2턴 후 GET 이력 → messages 4개, role 순서 USER/ASSISTANT 반복
    ...  # POST feedback UP → 201, 두 번째 → 409

async def test_empty_question_400(self):
    r = await client.post("/api/v1/chatbot/messages", json={"question": ""})
    assert r.status_code in (400, 422)
```

- [ ] **Step 2: 실패 확인** — `uv run pytest app/tests/chatbot_apis -v` → FAIL
- [ ] **Step 3: DTO·repository·service·router 구현, `v1_routers`에 등록**
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat: 챗봇 API(프리셋·메시지·이력·피드백)"`

---

### Task 10: 모바일 상담 화면 (frontend)

**Files:**
- Create: `frontend/package.json`, `frontend/vite.config.js`, `frontend/index.html`, `frontend/src/main.jsx`, `frontend/src/styles.css`, `frontend/src/api.js`, `frontend/src/ChatPage.jsx`, `frontend/src/components/DrugPicker.jsx`, `frontend/src/components/AnswerCard.jsx`, `frontend/src/components/TabBar.jsx`, `frontend/src/icons.jsx`
- Modify: `.gitignore` (`frontend/node_modules`, `frontend/dist`)
- Test: `frontend/src/__tests__/AnswerCard.test.jsx`, `frontend/src/__tests__/ChatPage.test.jsx`

**Interfaces:**
- Consumes: Task 9 API (`/api/v1/chatbot/presets`, `/drugs`, `/messages`, `/sessions/{id}/messages`)
- Produces:
  - `api.js`: `searchDrugs(q) -> Promise<{items}>`, `sendMessage({question, chatSessionId, itemSeqs, presetId}) -> Promise<ChatMessageResponse>`, `getHistory(chatSessionId)`. 헤더 `X-Session-Token`은 `localStorage["pillcare.sessionToken"]`에서 읽고, 응답의 `session_token`으로 갱신(읽기·쓰기는 try/catch). `chat_session_id`도 같은 방식으로 `pillcare.chatSessionId`에 저장.
  - `AnswerCard({summary, points, citations, safetyFlag, candidates, onPickCandidate})`
  - `DrugPicker({selected, onChange})`
  - 의존성 고정: `react@18.3.1`, `react-dom@18.3.1`, `vite@5.4.10`, `@vitejs/plugin-react@4.3.3`, `vitest@2.1.4`, `@testing-library/react@16.0.1`, `jsdom@25.0.1`
  - 개발 서버: `vite.config.js`에 `server: { port: 5173, proxy: { "/api": "http://localhost:8000" } }`, 테스트 환경 `jsdom`

화면 구성(목업 "3 · AI 복약 상담"의 마크업·클래스·CSS 토큰을 그대로 옮김. 목업 파일: `docs/design/pillcare-mockup.html`, `:root` 토큰·라이트/다크·`.screen/.scroll/.chat/.msg.me/.msg.ai/.by/.src/.quick/.disclaimer/.composer/.tabbar` 스타일):
1. 상단: 제목 "복약 상담", 부제 "선택한 약을 참고해 답해요."
2. "상담할 약" 칩 줄(`DrugPicker`): 고른 약 칩(× 삭제), "+ 약 추가" 버튼 → 검색 입력(300ms 디바운스) → 결과 목록에서 선택. 허가 상태가 "정상"이 아니면 칩에 amber 표시.
3. 대화: 사용자 말풍선(`.msg.me`), AI 카드(`.msg.ai`: "AI 안내" 라벨 + summary + points `<ul>` + `출처 · 식약처 의약품 제품허가정보 · {citations[0].item_name}` + 근거 펼쳐보기 `<details>`로 citations 원문). `safety_flag === "ESCALATED"`이면 카드 왼쪽 테두리 amber, summary가 "⚠"로 시작하면 red. `drug_candidates`가 있으면 번호 버튼 목록 → 누르면 그 번호("2번")를 질문으로 보냄.
4. 응답 대기 중 "답변을 준비하고 있어요…" 자리표시, 오류 시 "답변을 가져오지 못했어요. 잠시 후 다시 시도해 주세요." 카드와 다시 보내기 버튼.
5. 추천 질문 칩(`.quick`): 마지막 응답의 `suggested_followups`; 처음에는 `/presets`의 `question_text` 4개.
6. 면책 문구, 입력창("궁금한 점을 물어보세요", 빈 입력 전송 막음), 하단 탭(상담만 `aria-current="page"`, 나머지는 `disabled`).
7. 첫 진입 시 저장된 `chatSessionId`가 있으면 `getHistory`로 대화 복원(404면 저장값 삭제).
8. 레이아웃: `.screen`의 폰 프레임 대신 실제 화면 전체(`min-height: 100dvh`, 최대 폭 430px 가운데 정렬), 좌우 여백 16px, 가로 스크롤 없음.

- [ ] **Step 1: Vite 프로젝트 생성, 의존성 설치**
Run: `cd frontend && npm install`
Expected: `node_modules` 생성, 오류 없음

- [ ] **Step 2: 실패하는 테스트 작성**

```jsx
test("AnswerCard renders summary, points and source like the mockup", () => {
  render(<AnswerCard summary="자몽 주스는 피하는 편이 좋아요." points={["복용 중에는 자몽을 피하세요.", "이미 마셨다면 어지러운지 살펴보세요."]}
    citations={[{ item_name: "아모디핀정5밀리그램(암로디핀캄실산염)", source_name: "식약처 의약품 제품허가정보", excerpt: "자몽주스…" }]} safetyFlag={null} />);
  expect(screen.getByText("AI 안내")).toBeInTheDocument();
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
  expect(screen.getByText(/출처 · 식약처 의약품 제품허가정보 · 아모디핀정/)).toBeInTheDocument();
});

test("ChatPage sends selected drugs with the question and shows follow-up chips", async () => {
  // fetch를 vi.fn으로 대체: /presets → 4개, /drugs → [{item_seq: 1, item_name: "아모디핀정5밀리그램", permit_status: "정상"}],
  // /messages → summary/points/suggested_followups ["같이 먹으면 안 되는 약", "복용 시간을 놓쳤어요"]
  // 약 추가 → "아모디" 입력 → 결과 클릭 → 질문 입력 후 전송
  expect(JSON.parse(fetch.mock.calls.at(-1)[1].body)).toMatchObject({ question: "자몽 주스 마셔도 돼요?", item_seqs: [1] });
  expect(await screen.findByRole("button", { name: "복용 시간을 놓쳤어요" })).toBeInTheDocument();
});

test("ChatPage ignores empty input", () => { /* 빈 입력으로 전송 → fetch 호출 없음 */ });
```

- [ ] **Step 3: 실패 확인** — Run: `cd frontend && npx vitest run` → FAIL
- [ ] **Step 4: 화면 구현** (위 화면 구성 1~8)
- [ ] **Step 5: 통과 확인** — Run: `cd frontend && npx vitest run` → PASS
- [ ] **Step 6: 브라우저 확인** — `.claude/launch.json`에 `frontend`(npm run dev, 5173)·`backend`(uv run uvicorn app.main:app --port 8000) 등록 후 preview로 열기. 375px 폭에서 목업 시나리오(약 추가 "아모디핀" → "아모디핀 먹는 중인데 자몽 주스 마셔도 돼요?" → 추천 칩 "복용 시간을 놓쳤어요")를 실행하고 스크린샷. 다크 모드도 한 장. 콘솔 오류 없음.
- [ ] **Step 7: 커밋** — `git commit -m "feat: 모바일 AI 복약 상담 화면(목업 3번) 구현"`

---

### Task 11: 실제 데이터 적재·스모크 확인·CI

**Files:**
- Modify: `README.md` (챗봇 실행 방법 짧게: 적재 명령, `.env` 항목)
- Create: `docs/backend/chatbot.md` (API 예시 요청·응답, 안전 규칙, 알려진 한계: e약은요 미포함·정형 데이터 미연결·규칙 추출의 한계)

- [ ] **Step 1: 실제 CSV 적재**
Run: `uv run python -m scripts.load_drug_details "../drug_details_e약은요제외_20000 (1).csv"`
Expected: `{"drugs": 17710, "chunks": <대략 25만 이상>}` 출력, 실행 시간 기록

- [ ] **Step 2: 서버 실행 후 스모크 (규칙 모드: `ANTHROPIC_API_KEY` 비움)**
Run: `uv run uvicorn app.main:app --port 8000` 후 `/api/docs`에서 3가지 확인
  (1) 운전 문구 있는 약: `SELECT item_name FROM drugs WHERE has_driving_warning AND permit_status='정상' LIMIT 1`로 하나 골라 그림 2 시나리오 2턴
  (2) 운전 문구 없는 약 → 고정 문구 포함
  (3) 취하된 약 → 허가 상태 문구 포함
Expected: 세 경우 모두 200, 근거(citations) 비어 있지 않음, 응답 시간(latency_ms) 기록

- [ ] **Step 3: LLM 모드 스모크 (사용자가 `.env`에 `ANTHROPIC_API_KEY`를 넣은 경우만)**
같은 3가지 질문 + 목업 시나리오(아모디핀정5밀리그램 선택 → "자몽 주스 마셔도 돼요?") → `engine`이 `claude-opus-5-5`이고 summary·points에 금지 표현 없음, 화면에서 목업과 같은 형태로 보임

- [ ] **Step 4: 팀 CI 스크립트**
Run: `./scripts/ci/code_fommatting.sh && ./scripts/ci/check_mypy.sh && ./scripts/ci/run_test.sh`
Expected: 모두 통과

- [ ] **Step 5: 커밋**
```bash
git add README.md docs/backend/chatbot.md
git commit -m "docs: 챗봇 실행 방법과 API 사용 예시"
```
