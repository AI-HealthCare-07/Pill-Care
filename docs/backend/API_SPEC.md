# 필케어 (운전해도 되약?) API 명세서 v0.2

> 기준: 백엔드 코드 `develop` 브랜치 `dbebce9` (2026-12-28), API 48개
> 요구사항 번호·우선순위: `요구사항정의서_최종개정` v2.0 (2026-12-28) 기준. `MVP`와 `추가`는 정의서 10장의 구분을 따르고, 같은 성분·약효군 약 조회(API 23)는 비교 화면이 향후 범위라 `추가`로 적었습니다. 와이어프레임 대신 현재 화면(`frontend_v5`)의 이름을 썼습니다.
> 응답 예시: 백엔드에서 API를 실제로 불러 받은 값을 바탕으로 했습니다. 약 정보는 식약처 데이터를 넣은 DB의 값입니다. 목록은 첫 항목만 남기고 긴 문장은 줄였으며, 일부 예시는 코드의 필드에 맞춰 값을 채웠습니다.

---

## ⚠️ 작성 규칙 (충돌 방지)

1. **자기 구역(`<!-- 0X START -->` ~ `<!-- 0X END -->`) 안만 수정합니다.** 다른 구역·공통 규칙은 건드리지 않습니다.
2. 구역 사이 빈 줄과 구분선(`---`)은 지우지 않습니다.
3. 작업 전 `develop` 최신을 받고 브랜치를 따로 만듭니다. PR은 `develop`으로 올립니다.
4. 코드와 문서가 다르면 코드를 먼저 확인하고, 문서를 고치거나 "확인 필요"에 적습니다.

---

## 공통 규칙

| 항목 | 규칙 |
|---|---|
| Base URL | `/api/v1` |
| 형식 | 요청·응답 모두 JSON. 업로드(API 11)는 `multipart/form-data`, 내보내기(API 40)는 HTML |
| 네이밍 | 필드는 **snake_case** |
| 인증 | `Authorization: Bearer {access_token}` (JWT). 관리자 API는 `role = ADMIN` 필요 |
| 토큰 재발급 | refresh token은 HttpOnly 쿠키로만 주고받음 (API 4) |
| 날짜 | ISO 8601 (`2026-12-28T11:00:00+09:00`) |
| 데이터 범위 | 문서·약·가이드·대화·질문지는 본인 것만 조회·수정 가능. 남의 것은 403이 아니라 404 |
| 의료 안전 | 운전 가능 여부를 확정하지 않고, 복용 중단·처방 변경을 권하지 않음 (SAF-001~003) |
| 자동 문서 | `/api/docs` (Swagger), `/api/redoc` |

### 공통 에러 응답

```json
{ "detail": "로그인이 필요합니다." }
```

챗봇·음성(05 구역)의 404·409는 키 이름이 다릅니다.

```json
{ "error_detail": "해당 챗봇 대화 세션을 찾을 수 없습니다." }
```

입력 검증 오류(422)는 `detail`이 목록입니다.

```json
{ "detail": [ { "type": "string_too_short", "loc": ["body", "question"], "msg": "String should have at least 1 character", "input": "", "ctx": { "min_length": 1 } } ] }
```

| 코드 | 의미 | 예시 |
|---|---|---|
| 400 | 요청 값 오류 | 동의 누락, 파일 5장 초과, 토큰 형식 오류 |
| 401 | 인증 실패 | 토큰 없음·만료, 비밀번호 불일치 |
| 403 | 권한 없음 | 일반 사용자가 관리자 API 호출 |
| 404 | 대상 없음 | 없는 번호, 남의 데이터 |
| 409 | 중복·충돌 | 이메일 중복, 이미 평가한 답변, 확인하지 않은 약 분석 |
| 413 | 파일이 너무 큼 | 파일당 10MB 초과 |
| 415 | 지원하지 않는 형식 | JPEG·PNG·WebP·PDF가 아닌 파일 |
| 422 | 입력 검증 실패 | 글자 수·개수·범위 초과, 필수값 누락 |

### 화면과 주소

| 화면 | 주소 | 화면 | 주소 |
|---|---|---|---|
| 시작 / 홈 | `#/` | AI 상담 | `#/chat` |
| 로그인 | `#/login` | 의료진 상담 질문지 | `#/consult` |
| 회원가입 | `#/signup` | 진료 질문지 | `#/questions` |
| 1차 확인 | `#/scan` | 내 정보 | `#/me` |
| 운전 주의정보 | `#/guide` | 내 약 | `#/mymeds` |
| 약 상세 | `#/drug` | 약 검색 | `#/search` |

### API 작성 양식 (각 API마다 복사해서 사용)

```
### [No]. [기능명] · [MVP / 추가]
API 개요 (표)
| 항목 | 내용 |
| API 이름 | |
| 설명 | |
| 엔드포인트(Endpoint) | |
| 메서드(Method) | |
| 인증 필요 여부 | Y / N |

요청 · 응답
- Request Header:
- Request Parameter (Path / Query):
- Request Body:
  (필드 표, JSON 예시)
- Response Body (성공 코드):
  (JSON 예시)
- Status Code: 성공 코드 / 에러 코드와 이유
- 관련 테이블:
- 관련 요구사항: FR-0XX
- 관련 화면:
- 비고:
```

---

## 전체 목록

| 구역 | No | Method | Endpoint | 설명 | 우선순위 |
|---|---|---|---|---|---|
| 01 | 1 | POST | `/api/v1/auth/signup` | 회원가입 | MVP |
| 01 | 2 | POST | `/api/v1/auth/login` | 로그인 | MVP |
| 01 | 3 | POST | `/api/v1/auth/demo` | 로그인 없이 시작 (임시 계정) | MVP |
| 01 | 4 | POST | `/api/v1/auth/token/refresh` | 토큰 재발급 | MVP |
| 01 | 5 | POST | `/api/v1/auth/logout` | 로그아웃 | MVP |
| 01 | 6 | GET | `/api/v1/users/me` | 내 계정 조회 | MVP |
| 01 | 7 | PATCH | `/api/v1/users/me` | 내 계정 수정 | MVP |
| 01 | 8 | DELETE | `/api/v1/users/me` | 회원 탈퇴 | MVP |
| 01 | 9 | GET | `/api/v1/users/me/profile` | 생활정보 조회 | MVP |
| 01 | 10 | PUT | `/api/v1/users/me/profile` | 생활정보 저장 | MVP |
| 02 | 11 | POST | `/api/v1/documents` | 처방전·약봉투 업로드 | MVP |
| 02 | 12 | GET | `/api/v1/documents/{document_id}` | 업로드 처리 상태 조회 | MVP |
| 02 | 13 | GET | `/api/v1/documents` | 업로드 목록 조회 | MVP |
| 02 | 14 | DELETE | `/api/v1/documents/{document_id}` | 업로드 삭제 | MVP |
| 02 | 15 | GET | `/api/v1/medications` | 복용 약 목록 | MVP |
| 02 | 16 | POST | `/api/v1/medications` | 복용 약 직접 추가 | MVP |
| 02 | 17 | POST | `/api/v1/medications/confirm` | 복용 약 여러 개 확인 | MVP |
| 02 | 18 | GET | `/api/v1/medications/{medication_id}` | 복용 약 한 개 조회 | MVP |
| 02 | 19 | PATCH | `/api/v1/medications/{medication_id}` | 복용 약 수정·확인 | MVP |
| 02 | 20 | DELETE | `/api/v1/medications/{medication_id}` | 복용 약 삭제 | MVP |
| 03 | 21 | GET | `/api/v1/drugs/search` | 약 검색 | MVP |
| 03 | 22 | GET | `/api/v1/drugs/{item_seq}` | 약 상세 조회 | MVP |
| 03 | 23 | GET | `/api/v1/drugs/{item_seq}/similar` | 같은 성분·약효군 약 조회 | 추가 |
| 03 | 24 | POST | `/api/v1/analysis/driving-cautions` | 운전 주의 분석 | MVP |
| 04 | 25 | POST | `/api/v1/guides` | 가이드 생성 요청 | MVP |
| 04 | 26 | GET | `/api/v1/guides/{guide_id}` | 가이드 조회 | MVP |
| 04 | 27 | GET | `/api/v1/guides` | 가이드 목록 | MVP |
| 04 | 28 | DELETE | `/api/v1/guides/{guide_id}` | 가이드 폐기 | MVP |
| 04 | 29 | POST | `/api/v1/guides/{guide_id}/feedback` | 가이드 평가 | 추가 |
| 05 | 30 | GET | `/api/v1/chatbot/presets` | 추천 질문 버튼 | MVP |
| 05 | 31 | GET | `/api/v1/chatbot/drugs` | 상담할 약 검색 | MVP |
| 05 | 32 | GET | `/api/v1/chatbot/driving-questions` | 운전 관련 질문 예시 | MVP |
| 05 | 33 | POST | `/api/v1/chatbot/messages` | 질문 보내기 | MVP |
| 05 | 34 | GET | `/api/v1/chatbot/sessions/{chat_session_id}/messages` | 대화 내역 조회 | MVP |
| 05 | 35 | POST | `/api/v1/chatbot/messages/{message_id}/feedback` | 답변 평가 | 추가 |
| 05 | 36 | POST | `/api/v1/chatbot/voice-commands` | 음성으로 질문 선택 | 추가 |
| 05 | 37 | POST | `/api/v1/tts/synthesize` | 읽어주기 문장 나누기 | 추가 |
| 06 | 38 | POST | `/api/v1/consultations` | 의료진 상담 질문지 생성 | MVP |
| 06 | 39 | GET | `/api/v1/consultations/{questionnaire_id}` | 의료진 상담 질문지 조회 | MVP |
| 06 | 40 | GET | `/api/v1/consultations/{questionnaire_id}/export` | 의료진 상담 질문지 내보내기 | MVP |
| 06 | 41 | GET | `/api/v1/question-cards` | 진료 질문지 목록 | 추가 |
| 06 | 42 | POST | `/api/v1/question-cards` | 진료 질문지 저장 | MVP |
| 06 | 43 | PUT | `/api/v1/question-cards/{card_id}` | 진료 질문지 수정 | 추가 |
| 06 | 44 | DELETE | `/api/v1/question-cards/{card_id}` | 진료 질문지 한 개 삭제 | 추가 |
| 06 | 45 | DELETE | `/api/v1/question-cards` | 진료 질문지 모두 삭제 | 추가 |
| 07 | 46 | GET | `/api/v1/admin/health` | 서비스 상태·응답시간 | 추가 |
| 07 | 47 | GET | `/api/v1/admin/drugs/sync-logs` | 약 데이터 적재 이력 | 추가 |
| 07 | 48 | GET | `/api/v1/admin/feedback/summary` | 평가 모아보기 | 추가 |

---

<!-- 01 START · 회원·내 정보 · 담당: 백엔드 -->

## 01. 회원·내 정보

> 담당: 백엔드
> 관련 화면: 시작, 로그인, 회원가입, 내 정보
> 기준 테이블: `users`, `user_consents`, `refresh_tokens`, `user_life_profiles`
>
> Enum: `gender` = `MALE` / `FEMALE` · `role` = `USER` / `ADMIN` · `consent_type` = `TERMS` / `PRIVACY` / `SENSITIVE_HEALTH_INFO` / `AI_NOTICE` / `AGE_14_PLUS` / `LIFE_INFO_USE` / `MARKETING` · `driving_frequency` = `RARELY` / `SOMETIMES` / `WEEKLY_3_PLUS` / `DAILY` · `alcohol_frequency` = `NONE` / `MONTHLY_1_2` / `WEEKLY_1_2` / `WEEKLY_3_PLUS`

### 1. 회원가입 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 회원가입 API |
| 설명 | 이메일로 가입하고 동의 항목을 함께 저장합니다. 가입만 하며 토큰은 주지 않습니다. |
| 엔드포인트(Endpoint) | `/api/v1/auth/signup` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | N |

**요청 · 응답**

- **Request Header**: 없음
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `email` | str | 필수 | 255자 이하 |
  | `password` | str | 필수 | 8자 이상, 64자 이하 |
  | `name` | str | 필수 | 1자 이상, 50자 이하 |
  | `birth_year` | int / null | 선택 |  |
  | `gender` | enum / null | 선택 |  |
  | `consents` | list[object] | 필수 | 1개 이상 |

  예시

  ```json
  {
    "email": "user@example.com",
    "password": "(8~64자)",
    "name": "김필케어",
    "birth_year": 1990,
    "gender": "MALE",
    "consents": [
      {
        "consent_type": "TERMS",
        "agreed": true
      },
      {
        "consent_type": "PRIVACY",
        "agreed": true
      },
      {
        "consent_type": "SENSITIVE_HEALTH_INFO",
        "agreed": true
      },
      {
        "consent_type": "AI_NOTICE",
        "agreed": true
      },
      {
        "consent_type": "AGE_14_PLUS",
        "agreed": true
      }
    ]
  }
  ```

- **Response Body (201)**:

  ```json
  {
    "user_id": 2,
    "detail": "회원가입이 완료되었습니다."
  }
  ```

- **Status Code**: 201 성공 / 409 이미 사용 중인 이메일 / 422 이메일 형식·비밀번호 규칙·필수 동의 누락·동의 항목 중복
- **관련 테이블**: `users`, `user_consents`
- **관련 요구사항**: FR-064, FR-066, NFR-003
- **관련 화면**: 회원가입
- **비고**: 비밀번호는 8~64자이며 대문자·소문자·숫자·특수문자를 각 1개 이상 포함해야 합니다. 서버의 필수 동의는 `TERMS`, `PRIVACY`, `SENSITIVE_HEALTH_INFO`, `AI_NOTICE`, `AGE_14_PLUS` 5개입니다. `birth_year`, `gender`는 선택입니다.

### 2. 로그인 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 로그인 API |
| 설명 | 이메일·비밀번호를 확인하고 access token을 줍니다. refresh token은 HttpOnly 쿠키(`refresh_token`)로 내려갑니다. |
| 엔드포인트(Endpoint) | `/api/v1/auth/login` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | N |

**요청 · 응답**

- **Request Header**: 없음
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `email` | str | 필수 |  |
  | `password` | str | 필수 | 1자 이상 |

  예시

  ```json
  {
    "email": "user@example.com",
    "password": "(비밀번호)"
  }
  ```

- **Response Body (200)**:

  ```json
  {
    "access_token": "eyJ...",
    "token_type": "Bearer",
    "is_demo": false
  }
  ```

- **Status Code**: 200 성공 / 401 이메일 또는 비밀번호 불일치 / 422 형식 오류
- **관련 테이블**: `users`, `refresh_tokens`
- **관련 요구사항**: FR-064, NFR-003
- **관련 화면**: 로그인
- **비고**: access token은 60분, refresh token은 14일이 기본값입니다. 쿠키 경로는 `/api/v1/auth`로 제한됩니다.

### 3. 로그인 없이 시작 (임시 계정) · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 로그인 없이 시작 (임시 계정) API |
| 설명 | 임시 사용자(`is_demo=true`)를 만들고 토큰을 줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/auth/demo` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | N |

**요청 · 응답**

- **Request Header**: 없음
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (201)**:

  ```json
  {
    "access_token": "eyJ...",
    "token_type": "Bearer",
    "is_demo": true
  }
  ```

- **Status Code**: 201 성공
- **관련 테이블**: `users`, `refresh_tokens`
- **관련 요구사항**: FR-065, FR-066, NFR-003
- **관련 화면**: 시작
- **비고**: 화면은 `consents`를 본문에 담아 보내지만 서버는 본문을 읽지 않습니다. (확인 필요 1번)

### 4. 토큰 재발급 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 토큰 재발급 API |
| 설명 | 쿠키의 refresh token을 확인하고 새 토큰 쌍으로 바꿉니다. |
| 엔드포인트(Endpoint) | `/api/v1/auth/token/refresh` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y (refresh 쿠키) |

**요청 · 응답**

- **Request Header**: `Cookie: refresh_token`
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "access_token": "eyJ...",
    "token_type": "Bearer",
    "is_demo": false
  }
  ```

- **Status Code**: 200 성공 / 401 쿠키 없음·만료·이미 폐기된 토큰 / 400 토큰 형식 오류
- **관련 테이블**: `refresh_tokens`
- **관련 요구사항**: FR-064, NFR-003
- **관련 화면**: 공통 (access token이 만료되면 화면이 자동 호출)
- **비고**: 이미 폐기된 토큰이 다시 쓰이면 그 사용자의 refresh token을 모두 폐기합니다.

### 5. 로그아웃 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 로그아웃 API |
| 설명 | refresh token을 폐기하고 쿠키를 지웁니다. |
| 엔드포인트(Endpoint) | `/api/v1/auth/logout` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | N (쿠키가 있으면 폐기) |

**요청 · 응답**

- **Request Header**: `Cookie: refresh_token`
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "detail": "로그아웃되었습니다."
  }
  ```

- **Status Code**: 200 성공
- **관련 테이블**: `refresh_tokens`
- **관련 요구사항**: FR-064
- **관련 화면**: 내 정보

### 6. 내 계정 조회 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 내 계정 조회 API |
| 설명 | 로그인한 사용자의 기본 정보를 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/users/me` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "id": 92,
    "email": "me@example.com",
    "name": "테스터",
    "birth_year": 1990,
    "gender": "MALE",
    "role": "USER",
    "voice_input_enabled": false,
    "tts_enabled": false,
    "is_demo": false,
    "created_at": "2026-12-28T11:00:30.302598+09:00"
  }
  ```

- **Status Code**: 200 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `users`
- **관련 요구사항**: FR-064, FR-071
- **관련 화면**: 로그인 직후 (이름 표시용)

### 7. 내 계정 수정 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 내 계정 수정 API |
| 설명 | 이름, 출생연도, 성별, 음성 입력·읽어주기 설정을 바꿉니다. 보낸 항목만 바뀝니다. |
| 엔드포인트(Endpoint) | `/api/v1/users/me` |
| 메서드(Method) | `PATCH` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `name` | str / null | 선택 | 1자 이상, 50자 이하 |
  | `birth_year` | int / null | 선택 |  |
  | `gender` | enum / null | 선택 |  |
  | `voice_input_enabled` | bool / null | 선택 |  |
  | `tts_enabled` | bool / null | 선택 |  |

  예시

  ```json
  {
    "name": "수정후",
    "tts_enabled": true
  }
  ```

- **Response Body (200)**:

  ```json
  {
    "id": 93,
    "email": "update@example.com",
    "name": "수정후",
    "birth_year": 1990,
    "gender": "MALE",
    "role": "USER",
    "voice_input_enabled": false,
    "tts_enabled": true,
    "is_demo": false,
    "created_at": "2026-12-28T11:00:30.899768+09:00"
  }
  ```

- **Status Code**: 200 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 형식 오류
- **관련 테이블**: `users`
- **관련 요구사항**: FR-071
- **관련 화면**: 현재 화면에서 부르지 않음

### 8. 회원 탈퇴 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 회원 탈퇴 API |
| 설명 | 탈퇴 시각(`deleted_at`)을 기록하고 refresh token을 모두 폐기합니다. |
| 엔드포인트(Endpoint) | `/api/v1/users/me` |
| 메서드(Method) | `DELETE` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "detail": "회원 탈퇴가 완료되었습니다."
  }
  ```

- **Status Code**: 200 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `users`, `refresh_tokens`
- **관련 요구사항**: FR-071, NFR-004
- **관련 화면**: 현재 화면에서 부르지 않음
- **비고**: 실제 데이터 삭제는 별도 배치에서 하도록 설계되어 있습니다.

### 9. 생활정보 조회 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 생활정보 조회 API |
| 설명 | 직업, 근무시간, 운전·음주 빈도, 증상, 함께 먹는 약, 알러지를 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/users/me/profile` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "occupation": "택배",
    "work_start_time": "22:00:00",
    "work_end_time": "04:00:00",
    "driving_hours_per_day": null,
    "driving_frequency": "DAILY",
    "alcohol_frequency": "NONE",
    "discomfort_symptoms": [],
    "supplements": [],
    "allergies": [],
    "updated_at": "2026-12-28T11:00:13.482947+09:00"
  }
  ```

- **Status Code**: 200 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `user_life_profiles`
- **관련 요구사항**: FR-045, FR-068, FR-071, DR-009
- **관련 화면**: 내 정보, 내 약, 진료 질문지, 의료진 상담 질문지
- **비고**: 아직 등록하지 않았으면 404가 아니라 `200` + `null`입니다.

### 10. 생활정보 저장 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 생활정보 저장 API |
| 설명 | 생활정보 전체를 등록하거나 덮어씁니다. |
| 엔드포인트(Endpoint) | `/api/v1/users/me/profile` |
| 메서드(Method) | `PUT` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `occupation` | str / null | 선택 | 예: 야간 택시 운전기사 · 50자 이하 |
  | `work_start_time` | time / null | 선택 | HH:MM |
  | `work_end_time` | time / null | 선택 | HH:MM |
  | `driving_hours_per_day` | float / str / null | 선택 | 0 이상, 24 이하 |
  | `driving_frequency` | enum / null | 선택 |  |
  | `alcohol_frequency` | enum / null | 선택 |  |
  | `discomfort_symptoms` | list[str] | 선택 | 불편한 증상 (예: 감기약 먹고 졸음) · 10개 이하 |
  | `supplements` | list[str] | 선택 | 함께 먹는 약·건강기능식품 · 10개 이하 |
  | `allergies` | list[str] | 선택 | 약·음식 알러지 (예: 페니실린) · 20개 이하 |
  | `consent_to_use` | bool | 필수 | 생활정보 수집·활용 동의 (LIFE_INFO_USE). 처음 저장할 때 true 필요 |

  예시

  ```json
  {
    "occupation": "야간 택시 운전기사",
    "work_start_time": "22:00",
    "work_end_time": "04:00",
    "driving_hours_per_day": 8,
    "driving_frequency": "DAILY",
    "alcohol_frequency": "NONE",
    "discomfort_symptoms": [
      "낮에 졸려요"
    ],
    "supplements": [
      "비타민C"
    ],
    "allergies": [
      "페니실린"
    ],
    "consent_to_use": true
  }
  ```

- **Response Body (200)**:

  ```json
  {
    "occupation": "야간 택시 운전기사",
    "work_start_time": "22:00:00",
    "work_end_time": "04:00:00",
    "driving_hours_per_day": 8.0,
    "driving_frequency": "DAILY",
    "alcohol_frequency": "NONE",
    "discomfort_symptoms": [
      "낮에 졸려요"
    ],
    "supplements": [
      "비타민C"
    ],
    "allergies": [
      "페니실린"
    ],
    "updated_at": "2026-12-28T11:00:13.468114+09:00"
  }
  ```

- **Status Code**: 200 성공 / 400 처음 저장할 때 활용 동의(`consent_to_use`)가 없음 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 길이·개수 초과
- **관련 테이블**: `user_life_profiles`, `user_consents`
- **관련 요구사항**: FR-045, FR-068, FR-071, NFR-014, DR-009
- **관련 화면**: 내 정보, 내 약, 진료 질문지
- **비고**: `discomfort_symptoms`·`supplements`는 각 10개(100자), `allergies`는 20개(60자)까지입니다. 저장하면 `LIFE_INFO_USE` 동의를 함께 기록합니다.

#### 01 구역 팀 확인 요청

| 항목 | 지금 상태 | 정할 것 |
|---|---|---|
| 임시 계정 동의 기록 | `POST /auth/demo`가 화면이 보낸 `consents`를 저장하지 않음 | 비회원 동의를 `user_consents`에 남길지 결정 |
| 필수 동의 개수 | 서버 필수 5개, 화면 필수 6개(`LIFE_INFO_USE` 포함) | 생활정보 활용 동의를 필수로 할지 한쪽으로 통일 |

<!-- 01 END -->

---

<!-- 02 START · 처방 업로드·복용 약 · 담당: OCR · 백엔드 -->

## 02. 처방 업로드·복용 약

> 담당: OCR · 백엔드
> 관련 화면: 홈, 1차 확인, 내 약
> 기준 테이블: `documents`, `ocr_results`, `medications`, `medication_corrections`, `drug_aliases`
>
> Enum: `doc_type` = `PRESCRIPTION` / `PILL_ENVELOPE` / `DRUG_PACKAGE` / `OTHER` · 문서 `status` = `PENDING` / `PROCESSING` / `DONE` / `FAILED` · `quality_status` = `OK` / `LOW_QUALITY` · `match_status` = `AUTO_MATCHED` / `NEEDS_CONFIRM` / `CONFIRMED` / `UNMATCHED` · `input_method` = `OCR` / `SEARCH` / `MANUAL`

### 11. 처방전·약봉투 업로드 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 처방전·약봉투 업로드 API |
| 설명 | 사진을 받아 바로 `202`로 응답하고, 글자 인식과 약 매칭은 백그라운드에서 처리합니다. |
| 엔드포인트(Endpoint) | `/api/v1/documents` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `files` | list[file] | 필수 | jpg·png·webp·pdf, 최대 5장, 파일당 10MB |
  | `doc_type` | enum | 필수 |  |

  예시

  ```text
  multipart/form-data
    files     파일 1~5개 (필수)
    doc_type  PRESCRIPTION / PILL_ENVELOPE / DRUG_PACKAGE / OTHER (필수)
  ```

- **Response Body (202)**:

  ```json
  {
    "upload_group_id": "e812809a-6c92-4975-82a6-4c57774e2258",
    "documents": [
      {
        "id": 20,
        "upload_group_id": "e812809a-6c92-4975-82a6-4c57774e2258",
        "doc_type": "PRESCRIPTION",
        "mime_type": "image/png",
        "file_size": 72,
        "status": "PENDING",
        "quality_status": null,
        "institution_name": null,
        "issued_date": null,
        "created_at": "2026-12-28T11:00:21.740113+09:00",
        "ocr_result": null
      }
    ]
  }
  ```

- **Status Code**: 202 접수 / 400 파일 없음·5장 초과·빈 파일 / 413 파일당 10MB 초과 / 415 지원하지 않는 형식 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `documents`, `ocr_results`, `medications`
- **관련 요구사항**: FR-001~003, FR-005~007, FR-058, NFR-004, NFR-007, SAF-007
- **관련 화면**: 홈, 1차 확인
- **비고**: JPEG·PNG·WebP·PDF를 받습니다. 원본 이미지는 저장하지 않습니다. 화면은 이어서 API 12(상태) → API 15(인식된 약) 순서로 부릅니다.

### 12. 업로드 처리 상태 조회 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 업로드 처리 상태 조회 API |
| 설명 | 문서 하나의 처리 상태와 인식 결과를 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/documents/{document_id}` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `document_id` (int)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "id": 40,
    "upload_group_id": "bbc24e77-d845-4d53-8dc2-fbdc56fe5db6",
    "doc_type": "PRESCRIPTION",
    "mime_type": "image/png",
    "file_size": 129091,
    "status": "DONE",
    "quality_status": "OK",
    "institution_name": "○○내과의원",
    "issued_date": "2026-11-24",
    "created_at": "2026-12-28T11:43:10.274827+09:00",
    "ocr_result": {
      "engine": "CLOVA",
      "full_text": "처 방 전\n교부일 2026-11-24\n환자명 김**   ○○내과의원\n아모디핀정 5mg 1일 2회 1정 식후 30분 30일분\n메트포르민정 5OOmg 1일 1회 1정 저녁 식사 직후 30일분\n코메키나캡슐 1일 3회 1캡슐 식후 30분 3일분\n조제 시 참고…",
      "avg_confidence": 0.99,
      "parsed_json": {
        "items": [
          {
            "route": "식후 30분",
            "raw_name": "아모디핀정 5mg",
            "raw_text": "아모디핀정 5mg 1일 2회 1정 식후 30분 30일분",
            "dose_unit": "정",
            "field_ids": [],
            "total_days": 30,
            "dose_per_time": 1.0,
            "times_per_day": 2,
            "condition_text": null,
            "ocr_confidence": null,
            "engine_evidence": [],
            "possible_repeat": false,
            "ocr_suspect_text": null,
            "dose_per_time_max": null,
            "engine_candidates": [],
            "times_per_day_max": null,
            "unconfirmed_fields": []
          }
        ],
        "notices": [],
        "issued_date": "2026-11-24",
        "review_reasons": [],
        "institution_name": "○○내과의원",
        "detected_doc_type": null
      },
      "ocr_ms": 0,
      "parse_ms": 0,
      "error_message": null,
      "created_at": "2026-12-28T11:43:10.309141+09:00"
    }
  }
  ```

- **Status Code**: 200 성공 / 404 없거나 내 문서가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `documents`, `ocr_results`
- **관련 요구사항**: FR-002, FR-003, FR-007, FR-073, NFR-005
- **관련 화면**: 홈, 1차 확인
- **비고**: 화면은 1.5초 간격으로 최대 40번 조회합니다. `FAILED`면 `ocr_result.error_message`에 이유가 있습니다.

### 13. 업로드 목록 조회 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 업로드 목록 조회 API |
| 설명 | 내 문서 목록을 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/documents` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Query `upload_group_id` (UUID, 선택), `limit` (1~100, 기본 20)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  [
    {
      "id": 40,
      "upload_group_id": "bbc24e77-d845-4d53-8dc2-fbdc56fe5db6",
      "doc_type": "PRESCRIPTION",
      "mime_type": "image/png",
      "file_size": 129091,
      "status": "DONE",
      "quality_status": "OK",
      "institution_name": "○○내과의원",
      "issued_date": "2026-11-24",
      "created_at": "2026-12-28T11:43:10.274827+09:00",
      "ocr_result": {
        "engine": "CLOVA",
        "full_text": "처 방 전\n교부일 2026-11-24\n환자명 김**   ○○내과의원\n아모디핀정 5mg 1일 2회 1정 식후 30분 30일분\n메트포르민정 5OOmg 1일 1회 1정 저녁 식사 직후 30일분\n코메키나캡슐 1일 3회 1캡슐 식후 30분 3일분\n조제 시 참고…",
        "avg_confidence": 0.99,
        "parsed_json": {
          "items": [
            {
              "route": "식후 30분",
              "raw_name": "아모디핀정 5mg",
              "raw_text": "아모디핀정 5mg 1일 2회 1정 식후 30분 30일분",
              "dose_unit": "정",
              "field_ids": [],
              "total_days": 30,
              "dose_per_time": 1.0,
              "times_per_day": 2,
              "condition_text": null,
              "ocr_confidence": null,
              "engine_evidence": [],
              "possible_repeat": false,
              "ocr_suspect_text": null,
              "dose_per_time_max": null,
              "engine_candidates": [],
              "times_per_day_max": null,
              "unconfirmed_fields": []
            }
          ],
          "notices": [],
          "issued_date": "2026-11-24",
          "review_reasons": [],
          "institution_name": "○○내과의원",
          "detected_doc_type": null
        },
        "ocr_ms": 0,
        "parse_ms": 0,
        "error_message": null,
        "created_at": "2026-12-28T11:43:10.309141+09:00"
      }
    }
  ]
  ```

- **Status Code**: 200 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 형식 오류
- **관련 테이블**: `documents`, `ocr_results`
- **관련 요구사항**: FR-071
- **관련 화면**: 현재 화면에서 부르지 않음

### 14. 업로드 삭제 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 업로드 삭제 API |
| 설명 | 문서를 삭제 처리합니다(기록만 남기는 방식). |
| 엔드포인트(Endpoint) | `/api/v1/documents/{document_id}` |
| 메서드(Method) | `DELETE` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `document_id` (int)
- **Request Body**: 없음
- **Response Body (204)**: 없음
- **Status Code**: 204 성공 / 404 없거나 내 문서가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `documents`
- **관련 요구사항**: FR-071, NFR-004
- **관련 화면**: 현재 화면에서 부르지 않음

### 15. 복용 약 목록 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 복용 약 목록 API |
| 설명 | 인식된 약이나 저장된 약을 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/medications` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Query `document_id` (int, 선택), `active_only` (bool, 기본 false. true면 확인한 약만)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  [
    {
      "id": 142,
      "document_id": 40,
      "drug": {
        "drug_id": 17165,
        "item_seq": "200402637",
        "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
        "entp_name": "한미약품"
      },
      "raw_name": "아모디핀정 5mg",
      "match_status": "CONFIRMED",
      "match_score": 1.0,
      "match_candidates": [
        {
          "drug_id": 17165,
          "item_seq": "200402637",
          "entp_name": "한미약품",
          "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
          "similarity_score": 1.0
        }
      ],
      "prescription_text": "아모디핀정 5mg 1일 2회 1정 식후 30분 30일분",
      "dose_per_time": 1.0,
      "dose_per_time_max": null,
      "dose_unit": "정",
      "times_per_day": 1,
      "times_per_day_max": null,
      "route": "식후 30분",
      "total_days": 30,
      "condition_text": null,
      "start_date": "2026-11-24",
      "end_date": "2026-12-23",
      "is_active": true,
      "input_method": "OCR",
      "confirmed_at": "2026-12-28T11:43:10.563925+09:00",
      "requires_user_confirmation": false
    }
  ]
  ```

- **Status Code**: 200 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `medications`, `drugs`
- **관련 요구사항**: FR-004, FR-006, FR-028
- **관련 화면**: 1차 확인, 내 약, 진료 질문지, 의료진 상담 질문지
- **비고**: `requires_user_confirmation`이 true면 아직 사용자가 확인하지 않은 약입니다.

### 16. 복용 약 직접 추가 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 복용 약 직접 추가 API |
| 설명 | 검색한 약(`drug_id`)이나 직접 쓴 이름(`raw_name`)으로 추가합니다. 추가하면 바로 복용 중으로 처리됩니다. |
| 엔드포인트(Endpoint) | `/api/v1/medications` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `raw_name` | str / null | 선택 | 200자 이하 |
  | `dose_per_time` | float / str / null | 선택 | 0 초과 |
  | `dose_per_time_max` | float / str / null | 선택 | 0 초과 |
  | `dose_unit` | str / null | 선택 | 20자 이하 |
  | `times_per_day` | int / null | 선택 | 1 이상, 12 이하 |
  | `times_per_day_max` | int / null | 선택 | 1 이상, 12 이하 |
  | `route` | str / null | 선택 | 30자 이하 |
  | `total_days` | int / null | 선택 | 1 이상, 365 이하 |
  | `condition_text` | str / null | 선택 | 300자 이하 |
  | `start_date` | date / null | 선택 |  |
  | `drug_id` | int / null | 선택 |  |

  예시

  ```json
  {
    "drug_id": 2749,
    "dose_per_time": 1,
    "dose_unit": "캡슐",
    "times_per_day": 3
  }
  ```

- **Response Body (201)**:

  ```json
  {
    "id": 145,
    "document_id": null,
    "drug": {
      "drug_id": 2749,
      "item_seq": "201706199",
      "item_name": "코메키나캡슐",
      "entp_name": "대웅제약"
    },
    "raw_name": "코메키나캡슐",
    "match_status": "CONFIRMED",
    "match_score": null,
    "match_candidates": null,
    "prescription_text": null,
    "dose_per_time": 1.0,
    "dose_per_time_max": null,
    "dose_unit": "캡슐",
    "times_per_day": 3,
    "times_per_day_max": null,
    "route": null,
    "total_days": null,
    "condition_text": null,
    "start_date": "2026-12-28",
    "end_date": null,
    "is_active": true,
    "input_method": "SEARCH",
    "confirmed_at": "2026-12-28T11:43:10.851884+09:00",
    "requires_user_confirmation": false
  }
  ```

- **Status Code**: 201 성공 / 400 `drug_id`와 `raw_name`이 모두 없음 / 404 없는 `drug_id` / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 범위 오류
- **관련 테이블**: `medications`
- **관련 요구사항**: FR-004, FR-061
- **관련 화면**: 1차 확인

### 17. 복용 약 여러 개 확인 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 복용 약 여러 개 확인 API |
| 설명 | 인식된 약을 한 번에 확인 완료로 바꿉니다. |
| 엔드포인트(Endpoint) | `/api/v1/medications/confirm` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `medication_ids` | list[int] | 필수 | 1개 이상 |

  예시

  ```json
  {
    "medication_ids": [
      142
    ]
  }
  ```

- **Response Body (200)**:

  ```json
  [
    {
      "id": 142,
      "document_id": 40,
      "drug": {
        "drug_id": 17165,
        "item_seq": "200402637",
        "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
        "entp_name": "한미약품"
      },
      "raw_name": "아모디핀정 5mg",
      "match_status": "CONFIRMED",
      "match_score": 1.0,
      "match_candidates": [
        {
          "drug_id": 17165,
          "item_seq": "200402637",
          "entp_name": "한미약품",
          "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
          "similarity_score": 1.0
        }
      ],
      "prescription_text": "아모디핀정 5mg 1일 2회 1정 식후 30분 30일분",
      "dose_per_time": 1.0,
      "dose_per_time_max": null,
      "dose_unit": "정",
      "times_per_day": 2,
      "times_per_day_max": null,
      "route": "식후 30분",
      "total_days": 30,
      "condition_text": null,
      "start_date": "2026-11-24",
      "end_date": "2026-12-23",
      "is_active": true,
      "input_method": "OCR",
      "confirmed_at": "2026-12-28T11:43:10.541693+09:00",
      "requires_user_confirmation": false
    }
  ]
  ```

- **Status Code**: 200 성공 / 404 없는 항목 포함(전체 취소) / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 빈 목록
- **관련 테이블**: `medications`, `drug_aliases`
- **관련 요구사항**: FR-004, FR-060, SAF-004
- **관련 화면**: 1차 확인
- **비고**: 확인한 약만 분석과 가이드에 씁니다.

### 18. 복용 약 한 개 조회 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 복용 약 한 개 조회 API |
| 설명 | 약 한 개의 상세를 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/medications/{medication_id}` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `medication_id` (int)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "id": 142,
    "document_id": 40,
    "drug": {
      "drug_id": 17165,
      "item_seq": "200402637",
      "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
      "entp_name": "한미약품"
    },
    "raw_name": "아모디핀정 5mg",
    "match_status": "CONFIRMED",
    "match_score": 1.0,
    "match_candidates": [
      {
        "drug_id": 17165,
        "item_seq": "200402637",
        "entp_name": "한미약품",
        "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
        "similarity_score": 1.0
      }
    ],
    "prescription_text": "아모디핀정 5mg 1일 2회 1정 식후 30분 30일분",
    "dose_per_time": 1.0,
    "dose_per_time_max": null,
    "dose_unit": "정",
    "times_per_day": 1,
    "times_per_day_max": null,
    "route": "식후 30분",
    "total_days": 30,
    "condition_text": null,
    "start_date": "2026-11-24",
    "end_date": "2026-12-23",
    "is_active": true,
    "input_method": "OCR",
    "confirmed_at": "2026-12-28T11:43:10.563925+09:00",
    "requires_user_confirmation": false
  }
  ```

- **Status Code**: 200 성공 / 404 없거나 내 약이 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `medications`
- **관련 요구사항**: FR-004
- **관련 화면**: 현재 화면에서 부르지 않음

### 19. 복용 약 수정·확인 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 복용 약 수정·확인 API |
| 설명 | 인식 결과를 고치거나 약을 고르고, `confirm: true`면 확인까지 마칩니다. |
| 엔드포인트(Endpoint) | `/api/v1/medications/{medication_id}` |
| 메서드(Method) | `PATCH` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `medication_id` (int)
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `raw_name` | str / null | 선택 | 200자 이하 |
  | `dose_per_time` | float / str / null | 선택 | 0 초과 |
  | `dose_per_time_max` | float / str / null | 선택 | 0 초과 |
  | `dose_unit` | str / null | 선택 | 20자 이하 |
  | `times_per_day` | int / null | 선택 | 1 이상, 12 이하 |
  | `times_per_day_max` | int / null | 선택 | 1 이상, 12 이하 |
  | `route` | str / null | 선택 | 30자 이하 |
  | `total_days` | int / null | 선택 | 1 이상, 365 이하 |
  | `condition_text` | str / null | 선택 | 300자 이하 |
  | `start_date` | date / null | 선택 |  |
  | `drug_id` | int / null | 선택 |  |
  | `confirm` | bool | 선택 | true면 사용자 확인 완료 처리 (복약 목록에 활성화) · 기본 `false` |

  예시

  ```json
  {
    "times_per_day": 1,
    "confirm": true
  }
  ```

- **Response Body (200)**:

  ```json
  {
    "id": 142,
    "document_id": 40,
    "drug": {
      "drug_id": 17165,
      "item_seq": "200402637",
      "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
      "entp_name": "한미약품"
    },
    "raw_name": "아모디핀정 5mg",
    "match_status": "CONFIRMED",
    "match_score": 1.0,
    "match_candidates": [
      {
        "drug_id": 17165,
        "item_seq": "200402637",
        "entp_name": "한미약품",
        "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
        "similarity_score": 1.0
      }
    ],
    "prescription_text": "아모디핀정 5mg 1일 2회 1정 식후 30분 30일분",
    "dose_per_time": 1.0,
    "dose_per_time_max": null,
    "dose_unit": "정",
    "times_per_day": 1,
    "times_per_day_max": null,
    "route": "식후 30분",
    "total_days": 30,
    "condition_text": null,
    "start_date": "2026-11-24",
    "end_date": "2026-12-23",
    "is_active": true,
    "input_method": "OCR",
    "confirmed_at": "2026-12-28T11:43:10.563925+09:00",
    "requires_user_confirmation": false
  }
  ```

- **Status Code**: 200 성공 / 404 없는 항목 또는 없는 `drug_id` / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 범위 오류
- **관련 테이블**: `medications`, `medication_corrections`, `drug_aliases`
- **관련 요구사항**: FR-004, FR-005, FR-060, FR-063, SAF-004
- **관련 화면**: 1차 확인
- **비고**: 바뀐 값은 `medication_corrections`에 남습니다. 1일 횟수는 1~12, 일수는 1~365입니다.

### 20. 복용 약 삭제 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 복용 약 삭제 API |
| 설명 | 약을 목록에서 삭제합니다. |
| 엔드포인트(Endpoint) | `/api/v1/medications/{medication_id}` |
| 메서드(Method) | `DELETE` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `medication_id` (int)
- **Request Body**: 없음
- **Response Body (204)**: 없음
- **Status Code**: 204 성공 / 404 없거나 내 약이 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `medications`
- **관련 요구사항**: FR-004, FR-071, NFR-004
- **관련 화면**: 내 약

<!-- 02 END -->

---

<!-- 03 START · 약 정보·운전 주의 분석 · 담당: 의약품 DB · 운전 주의정보 -->

## 03. 약 정보·운전 주의 분석

> 담당: 의약품 DB · 운전 주의정보
> 관련 화면: 약 검색, 약 상세, 1차 확인
> 기준 테이블: `drugs`, `drug_texts`, `drug_dosages`, `drug_ingredients`, `drug_driving_warnings`, `drug_aliases`
>
> 운전 주의 코드: `DW-01` 운전 삼가 · `DW-02` 졸음 주의 · `DW-03` 집중 주의 · `DW-04` 주의 없음. `DW-04`는 "안전"이라는 뜻이 아닙니다(SAF-003). · `driving_check_status` = `WARNING_FOUND` / `NO_WARNING_TEXT` / `NOT_ANALYZED`

### 21. 약 검색 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 약 검색 API |
| 설명 | 약 이름, 성분명, 별칭으로 검색합니다. |
| 엔드포인트(Endpoint) | `/api/v1/drugs/search` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Query `keyword` (2~50자, 필수), `page` (기본 1), `size` (1~50, 기본 10)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "total_count": 1,
    "page": 1,
    "size": 10,
    "items": [
      {
        "drug_id": 2749,
        "item_seq": "201706199",
        "item_name": "코메키나캡슐",
        "entp_name": "대웅제약",
        "main_ingredient": "메퀴타진 | 슈도에페드린염산염 | 카페인무수물 | 글리시리진산이칼륨 | 밸라돈나총알카로이드",
        "strength": null,
        "class_name": null,
        "dosage_form": "캡슐",
        "is_prescription": false,
        "permit_status": "정상",
        "driving_check_status": "WARNING_FOUND",
        "dw_code_strict": "DW-01",
        "dw_code_broad": "DW-01"
      }
    ]
  }
  ```

- **Status Code**: 200 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 검색어 2자 미만
- **관련 테이블**: `drugs`, `drug_aliases`
- **관련 요구사항**: FR-008, FR-013, FR-061
- **관련 화면**: 약 검색, 1차 확인

### 22. 약 상세 조회 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 약 상세 조회 API |
| 설명 | 기본 정보, 공식 원문, 운전 주의 분석, 출처를 함께 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/drugs/{item_seq}` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `item_seq` (품목기준코드)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "drug_id": 2749,
    "item_seq": "201706199",
    "item_name": "코메키나캡슐",
    "entp_name": "대웅제약",
    "main_ingredient": "메퀴타진 | 슈도에페드린염산염 | 카페인무수물 | 글리시리진산이칼륨 | 밸라돈나총알카로이드",
    "strength": null,
    "class_name": null,
    "dosage_form": "캡슐",
    "is_prescription": false,
    "permit_status": "정상",
    "driving_check_status": "WARNING_FOUND",
    "dw_code_strict": "DW-01",
    "dw_code_broad": "DW-01",
    "main_ingredients": [
      "메퀴타진"
    ],
    "dur_info": [
      "슈도에페드린 함유 의약품: 병용주의"
    ],
    "efficacy": "코감기(급성비염), 알레르기성 비염 또는 부비강염에 의한 다음 증상의 완화\n: 코막힘, 콧물, 재채기, 눈물, 목의 통증, 머리 무거움",
    "easy_summary": "이 약은 코감기(급성비염), 알레르기성 비염 또는 부비강염에 의한 코막힘, 콧물, 재채기, 눈물, 목의 통증, 머리 무거움 완화에 사용합니다.\n",
    "symptom_tags": [
      "감기"
    ],
    "official_dosage_raw": "성인(15세 이상) : 1회 1캡슐씩 1일 3회, 매 식후에 복용한다.",
    "official_warning_raw": "슈도에페드린 함유 의약품 복용시 급성 전신성 발진성 농포증(AGEP)과 같은 중증 피부 이상반응이 나타날 수 있다. 발열, 홍반, 다수의 작은 농포와 같은 증상이 관찰될 경우 이 약의 복용을 중단하고 의사 또는 약사와 상의해야 한다.",
    "official_caution_raw": "다음과 같은 사람은 이 약을 복용하지 말 것\n1) 15세 미만 소아\n2) 이 약 또는 이 약의 성분에 대한 과민반응 및 그 병력이 있는 사람\n3) 임부 및 수유부\n4) MAO억제제(항우울제, 항정신병제, 감정조절제, 항파킨슨제 등)를 복용하고 있거나 …",
    "official_interaction_raw": "MAO 억제제(항우울제, 항정신병제, 감정조절제, 항파킨슨제 등), 다른 비염용 경구제, 항히스타민제를 함유하는 내복약(감기약, 진해거담제, 멀미약, 알레르기용약 등)과 함께 복용(사용)하지 마십시오.\n\n복용 중에는 음주하지 마십시오.\n",
    "official_side_effects_raw": "급성전신성발진성농포증, 피부 이상반응(발열, 홍반, 다수의 작은 농포 등), 출혈성뇌졸중, 구역·구토, 목마름(지속적이거나 심한), 변비, 식욕부진, 발진·발적, 가려움, 배뇨곤란, 두통, 안면홍조, 비정상적인 눈부심, 쇽(복용 후 바로 두드러기, 부…",
    "pill_image_url": "https://nedrug.mfds.go.kr/pbp/cmn/itemImageDownload/151698121845500002",
    "structured_dosages": [
      {
        "dosage_id": 360788,
        "kind": "RULE",
        "target_text": "성인(15세 이상)",
        "dose_min": 1.0,
        "dose_max": 1.0,
        "dose_unit": "캡슐",
        "times_min": 3,
        "times_max": 3,
        "route": "경구",
        "timing": "식후",
        "dose_raw": "1 ~ 1 캡슐",
        "guide_text": null,
        "extracted_by": "MODEL",
        "verified": false
      }
    ],
    "driving": {
      "item_seq": "201706199",
      "item_name": "코메키나캡슐",
      "caution_code": "DW-01",
      "caution_type_label": "운전 회피 관련 명시적 경고",
      "display_label": "운전 삼가",
      "summary_plain_korean": "복용 중 운전이나 위험한 기계 조작을 피하라는 공식 안내가 있습니다.",
      "matched_spans": [
        {
          "warning_id": 118,
          "caution_code": "DW-01",
          "section_name": "주의사항",
          "matched_sentence": "4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것.",
          "start_offset": 1756,
          "end_offset": 1810
        }
      ],
      "source_citation": {
        "source_name": "식품의약품안전처 의약품개요정보(e약은요)",
        "source_updated_at": "2025-07-30"
      }
    },
    "source_metadata": {
      "source_name": "식품의약품안전처 의약품개요정보(e약은요)",
      "source_updated_at": "2025-07-30",
      "last_synced_at": "2026-12-18T16:52:11.737897+09:00"
    }
  }
  ```

- **Status Code**: 200 성공 / 404 약 정보 없음 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `drugs`, `drug_texts`, `drug_dosages`, `drug_driving_warnings`
- **관련 요구사항**: FR-008, FR-012, FR-013, FR-044, FR-063, NFR-010
- **관련 화면**: 약 상세, 1차 확인, 원문 보기
- **비고**: 이 API의 404는 `detail`이 문자열이 아니라 `{"error_detail": "…", "lookup_status": "UNVERIFIED"}` 객체입니다.

### 23. 같은 성분·약효군 약 조회 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 같은 성분·약효군 약 조회 API |
| 설명 | 의료진 상담에 참고할 약 목록을 돌려줍니다. 바꿔 먹으라는 권고가 아닙니다. |
| 엔드포인트(Endpoint) | `/api/v1/drugs/{item_seq}/similar` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `item_seq` (품목기준코드)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "base": {
      "drug_id": 17165,
      "item_seq": "200402637",
      "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
      "entp_name": "한미약품",
      "main_ingredient": "암로디핀캄실산염",
      "strength": "5mg",
      "class_name": null,
      "dosage_form": "정제",
      "is_prescription": true,
      "permit_status": "정상",
      "driving_check_status": "WARNING_FOUND",
      "dw_code_strict": "DW-02",
      "dw_code_broad": "DW-02"
    },
    "items": [
      {
        "drug_id": 41384,
        "item_seq": "202002271",
        "item_name": "아모디핀정2.5밀리그램(암로디핀캄실산염)",
        "entp_name": "한미약품",
        "main_ingredient": "암로디핀캄실산염",
        "strength": "2.5mg",
        "class_name": null,
        "dosage_form": "정제",
        "is_prescription": true,
        "permit_status": "정상",
        "driving_check_status": "WARNING_FOUND",
        "dw_code_strict": "DW-02",
        "dw_code_broad": "DW-02"
      }
    ],
    "notice": "같은 성분·약효군 목록은 의료진 상담 참고용이며, 약을 바꿔 복용하라는 안내가 아닙니다."
  }
  ```

- **Status Code**: 200 성공 / 404 약 정보 없음 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `drugs`
- **관련 요구사항**: FR-034, FR-035, FR-039, FR-062
- **관련 화면**: 현재 화면에서 부르지 않음

### 24. 운전 주의 분석 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 운전 주의 분석 API |
| 설명 | 약 하나 또는 여러 개의 운전 주의를 원문 문장과 함께 정리합니다. |
| 엔드포인트(Endpoint) | `/api/v1/analysis/driving-cautions` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `item_seqs` | list[str] / null | 선택 | 분석할 품목기준코드 목록 |
  | `medication_ids` | list[int] / null | 선택 | 또는 내 복약 항목 ID 목록 (확인된 항목만) |

  예시

  ```json
  {
    "item_seqs": [
      "201706199"
    ],
    "medication_ids": null
  }
  ```

- **Response Body (200)**:

  ```json
  {
    "overall_caution_code": "DW-01",
    "overall_display_label": "운전 삼가",
    "safety_notice": "본 정보는 공식 허가사항 기반 참고 안내이며, 개인의 운전 가능 여부를 확정하지 않습니다. 복용 지속 여부는 의사·약사와 확인하세요.",
    "integrated_summary": "복용 중인 1개 약 중 코메키나캡슐에 운전 관련 주의문구가 있습니다.",
    "drug_analyses": [
      {
        "item_seq": "201706199",
        "item_name": "코메키나캡슐",
        "caution_code": "DW-01",
        "caution_type_label": "운전 회피 관련 명시적 경고",
        "display_label": "운전 삼가",
        "summary_plain_korean": "복용 중 운전이나 위험한 기계 조작을 피하라는 공식 안내가 있습니다.",
        "matched_spans": [
          {
            "warning_id": 118,
            "caution_code": "DW-01",
            "section_name": "주의사항",
            "matched_sentence": "4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것.",
            "start_offset": 1756,
            "end_offset": 1810
          }
        ],
        "source_citation": {
          "source_name": "식품의약품안전처 의약품개요정보(e약은요)",
          "source_updated_at": "2025-07-30"
        }
      }
    ],
    "latency_ms": 348
  }
  ```

- **Status Code**: 200 성공 / 400 약이 하나도 없음 / 404 없는 약·복용 항목 / 409 아직 확인하지 않은 복용 항목 포함 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `drugs`, `drug_driving_warnings`, `medications`
- **관련 요구사항**: FR-009~014, NFR-007, SAF-002~004
- **관련 화면**: 1차 확인
- **비고**: `item_seqs`와 `medication_ids` 중 하나 이상을 보냅니다. 운전 가능 여부는 확정하지 않습니다.

<!-- 03 END -->

---

<!-- 04 START · 복약·운전 가이드 · 담당: LLM·복약 가이드 · 백엔드 -->

## 04. 복약·운전 가이드

> 담당: LLM·복약 가이드 · 백엔드
> 관련 화면: 운전 주의정보, 내 약
> 기준 테이블: `guides`, `guide_sources`, `guide_feedback`, `health_contents`
>
> Enum: 가이드 `status` = `PENDING` / `PROCESSING` / `DONE` / `FAILED` · `rating` = `UP` / `DOWN` · `reason` = `HARD_TO_UNDERSTAND` / `WRONG_INFO` / `NOT_HELPFUL`

### 25. 가이드 생성 요청 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 가이드 생성 요청 API |
| 설명 | 확인한 약으로 복약·운전 가이드를 만듭니다. 새로 만들면 `202`와 번호를, 같은 입력의 가이드가 있으면 `200`과 결과를 바로 줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/guides` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `medication_ids` | list[int] / null | 선택 | 비우면 확인된(복용 중) 약 전체 |
  | `regenerate` | bool | 선택 | 같은 입력이어도 새로 생성 · 기본 `false` |

  예시

  ```json
  {
    "medication_ids": [
      33,
      34
    ],
    "regenerate": false
  }
  ```

- **Response Body (202)**:

  ```json
  {
    "guide_id": 24,
    "status": "PENDING",
    "cached": false
  }
  ```

- **Status Code**: 202 생성 시작 / 200 기존 결과 재사용 / 400 확인한 약이 없음·확인하지 않은 항목 포함 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `guides`, `guide_sources`, `medications`
- **관련 요구사항**: FR-015~020, FR-040~043, FR-073, NFR-011
- **관련 화면**: 1차 확인
- **비고**: `medication_ids`를 비우면 확인한 약 전체를 씁니다. `regenerate: true`면 같은 입력도 새로 만듭니다. `202`를 받으면 API 26으로 상태를 확인합니다. `200` 응답은 API 26의 응답에 `"cached": true`가 더해진 모양입니다.

### 26. 가이드 조회 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 가이드 조회 API |
| 설명 | 가이드의 상태와 내용을 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/guides/{guide_id}` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `guide_id` (int)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "guide_id": 15,
    "status": "DONE",
    "regenerated_from_id": null,
    "model": "rule-template",
    "prompt_version": "guide-rule-v2",
    "latency_ms": 55,
    "error_message": null,
    "created_at": "2026-12-28T11:43:10.634367+09:00",
    "content": {
      "life_guides": [
        {
          "body": "아모디핀정5밀리그램(암로디핀캄실산염) 복용 중에는 자몽과 자몽주스를 피하세요.",
          "basis": "공식 상호작용 문구",
          "title": "자몽·자몽주스 피하기"
        }
      ],
      "driving_overall": {
        "caution_code": "DW-01",
        "display_label": "운전 삼가",
        "safety_notice": "본 정보는 공식 허가사항 기반 참고 안내이며, 개인의 운전 가능 여부를 확정하지 않습니다. 복용 지속 여부는 의사·약사와 확인하세요."
      },
      "document_notices": [],
      "medication_guides": [
        {
          "source": {
            "source_name": "식품의약품안전처 의약품개요정보(e약은요)",
            "source_updated_at": "2026-02-11"
          },
          "driving": {
            "sentences": [
              "중추 및 말초신경계: 현기증, 두통, 졸음"
            ],
            "warning_ids": [
              123
            ],
            "caution_code": "DW-02",
            "display_label": "졸음 주의"
          },
          "cautions": [
            {
              "text": "1) 암로디핀은 티아지드계 이뇨제, 알파차단제, 베타차단제, ACE저해제, 작용시간이 긴 질산염제제, 니트로글리세린 설하정, 비스테로이드성 소염제, 항생제, 경구 혈당강하제와 병용 시 안전하였다.",
              "type": "INTERACTION"
            }
          ],
          "item_seq": "200402637",
          "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
          "dosage_card": {
            "dosage_basis": "PERSONAL_PRESCRIPTION",
            "duration_days": 30,
            "daily_frequency": "하루 1번",
            "dose_per_intake": "1정",
            "conditional_note": null,
            "official_dosage_raw": "<성인>\n암로디핀으로서 1일 1회 5mg을 경구투여하며 환자의 반응에 따라 1일 최고 10 mg까지 증량할 수 있다. 연령, 증상에 따라 적절히 증감한다.\n<소아 (6-17세)>\n효과적인 혈압강하를 위한 암로디핀의 경구투여 용량은 1일 1회 2.5 m…",
            "administration_route": "식후 30분",
            "prescribed_dosage_raw": "아모디핀정 5mg 1일 2회 1정 식후 30분 30일분"
          },
          "easy_summary": "1. 고혈압, 관상동맥의 고정폐쇄(안정형협심증) 또는 관상혈관계의 혈관경련과 혈관수축(이형협심증)에 의한 심근성허혈증\n2. 최근 혈관조영술로 관상동맥심질환이 확인된 환자로 심부전이 없거나 심박출량이 40% 미만이 아닌 환자의\n-협심증으로 인한 입원의 …",
          "side_effects": [
            "홍조"
          ],
          "medication_id": 142,
          "driving_symptoms": [
            "피로"
          ]
        }
      ],
      "safety_disclaimer": "이 가이드는 식약처 공식 허가정보를 바탕으로 정리한 참고 안내입니다. 처방 변경이나 복용 중단은 반드시 의사·약사와 상의하세요.",
      "symptom_checklist": [
        "아모디핀정5밀리그램(암로디핀캄실산염): 알려진 부작용 중 피로, 현기증, 졸음, 무력, 권태감, 실신 증상이 나타나면 운전을 멈추고 안전한 곳에서 쉬세요."
      ],
      "prescription_summary": {
        "total_drug_count": 3,
        "max_duration_days": 30
      }
    },
    "prescription_summary": {
      "total_drug_count": 3,
      "max_duration_days": 30
    },
    "safety_disclaimer": "이 가이드는 식약처 공식 허가정보를 바탕으로 정리한 참고 안내입니다. 처방 변경이나 복용 중단은 반드시 의사·약사와 상의하세요.",
    "driving_overall": {
      "caution_code": "DW-01",
      "display_label": "운전 삼가",
      "safety_notice": "본 정보는 공식 허가사항 기반 참고 안내이며, 개인의 운전 가능 여부를 확정하지 않습니다. 복용 지속 여부는 의사·약사와 확인하세요."
    },
    "medication_guides": [
      {
        "medication_id": 142,
        "item_seq": "200402637",
        "item_name": "아모디핀정5밀리그램(암로디핀캄실산염)",
        "source_labels": [
          "OCR_TEXT"
        ],
        "dosage_card": {
          "dosage_basis": "PERSONAL_PRESCRIPTION",
          "duration_days": 30,
          "daily_frequency": "하루 1번",
          "dose_per_intake": "1정",
          "conditional_note": null,
          "official_dosage_raw": "<성인>\n암로디핀으로서 1일 1회 5mg을 경구투여하며 환자의 반응에 따라 1일 최고 10 mg까지 증량할 수 있다. 연령, 증상에 따라 적절히 증감한다.\n<소아 (6-17세)>\n효과적인 혈압강하를 위한 암로디핀의 경구투여 용량은 1일 1회 2.5 m…",
          "administration_route": "식후 30분",
          "prescribed_dosage_raw": "아모디핀정 5mg 1일 2회 1정 식후 30분 30일분"
        },
        "driving_caution_code": "DW-02",
        "driving_guide_plain": "졸음이나 나른함이 나타날 수 있다는 공식 안내가 있습니다.",
        "easy_summary": "1. 고혈압, 관상동맥의 고정폐쇄(안정형협심증) 또는 관상혈관계의 혈관경련과 혈관수축(이형협심증)에 의한 심근성허혈증\n2. 최근 혈관조영술로 관상동맥심질환이 확인된 환자로 심부전이 없거나 심박출량이 40% 미만이 아닌 환자의\n-협심증으로 인한 입원의 …",
        "official_caution_raw": "중추 및 말초신경계: 현기증, 두통, 졸음",
        "driving_symptoms": [
          "피로"
        ],
        "side_effects": [
          "홍조"
        ],
        "cautions": [
          {
            "text": "1) 암로디핀은 티아지드계 이뇨제, 알파차단제, 베타차단제, ACE저해제, 작용시간이 긴 질산염제제, 니트로글리세린 설하정, 비스테로이드성 소염제, 항생제, 경구 혈당강하제와 병용 시 안전하였다.",
            "type": "INTERACTION"
          }
        ],
        "source": {
          "source_name": "식품의약품안전처 의약품개요정보(e약은요)",
          "source_updated_at": "2026-02-11"
        }
      }
    ],
    "life_guides": [
      {
        "body": "아모디핀정5밀리그램(암로디핀캄실산염) 복용 중에는 자몽과 자몽주스를 피하세요.",
        "basis": "공식 상호작용 문구",
        "title": "자몽·자몽주스 피하기"
      }
    ],
    "overall_summary": null,
    "generation": {
      "engine": "template"
    },
    "symptom_safety_checklist": [
      "아모디핀정5밀리그램(암로디핀캄실산염): 알려진 부작용 중 피로, 현기증, 졸음, 무력, 권태감, 실신 증상이 나타나면 운전을 멈추고 안전한 곳에서 쉬세요."
    ],
    "grounding_verified": true
  }
  ```

- **Status Code**: 200 성공 / 404 없거나 내 가이드가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `guides`, `guide_sources`
- **관련 요구사항**: FR-015~019, FR-029, FR-041~043, FR-059, FR-063, FR-073, SAF-005
- **관련 화면**: 운전 주의정보, 내 약, AI 상담
- **비고**: `model`이 `rule-template`이면 AI 설명 없이 규칙으로 만든 결과입니다. 내용이 만들어지기 전에는 `content`가 `null`입니다.

### 27. 가이드 목록 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 가이드 목록 API |
| 설명 | 내 가이드 이력을 최신순으로 돌려줍니다. 내용(`content`)은 빠집니다. |
| 엔드포인트(Endpoint) | `/api/v1/guides` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Query `limit` (1~50, 기본 20)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  [
    {
      "guide_id": 25,
      "status": "DONE",
      "regenerated_from_id": 24,
      "model": "rule-template",
      "prompt_version": "guide-rule-v2",
      "latency_ms": 64,
      "error_message": null,
      "created_at": "2026-12-28T11:00:29.639768+09:00"
    }
  ]
  ```

- **Status Code**: 200 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `guides`
- **관련 요구사항**: FR-032, FR-071
- **관련 화면**: 내 약, 하단 '약조사' 메뉴

### 28. 가이드 폐기 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 가이드 폐기 API |
| 설명 | 처방 결과를 삭제합니다. |
| 엔드포인트(Endpoint) | `/api/v1/guides/{guide_id}` |
| 메서드(Method) | `DELETE` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `guide_id` (int)
- **Request Body**: 없음
- **Response Body (204)**: 없음
- **Status Code**: 204 성공 / 404 없거나 내 가이드가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `guides`, `guide_sources`, `guide_feedback`, `medications`
- **관련 요구사항**: FR-032, FR-071, NFR-004
- **관련 화면**: 운전 주의정보, 내 약
- **비고**: 다른 가이드에 없는 약은 복용 약 목록에서도 함께 삭제됩니다. 평가 점수는 남기고 자유 의견은 비웁니다.

### 29. 가이드 평가 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 가이드 평가 API |
| 설명 | 도움이 됐는지와 이유를 저장합니다. |
| 엔드포인트(Endpoint) | `/api/v1/guides/{guide_id}/feedback` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `guide_id` (int)
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `rating` | enum | 필수 |  |
  | `reason` | enum / null | 선택 |  |
  | `comment` | str / null | 선택 | 500자 이하 |

  예시

  ```json
  {
    "rating": "DOWN",
    "reason": "WRONG_INFO",
    "comment": "설명이 원문과 달라요"
  }
  ```

- **Response Body (201)**:

  ```json
  {
    "feedback_id": 2,
    "detail": "피드백이 저장되었습니다."
  }
  ```

- **Status Code**: 201 성공 / 404 없거나 내 가이드가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 의견 500자 초과
- **관련 테이블**: `guide_feedback`
- **관련 요구사항**: FR-070
- **관련 화면**: 운전 주의정보

<!-- 04 END -->

---

<!-- 05 START · AI 상담 (챗봇·음성) · 담당: LLM·챗봇 -->

## 05. AI 상담 (챗봇·음성)

> 담당: LLM·챗봇
> 관련 화면: AI 상담, 내 정보
> 기준 테이블: `chat_sessions`, `chat_messages`, `message_sources`, `message_feedback`, `voice_command_logs`, `drugs`
>
> Enum: `input_mode` = `TEXT` / `BUTTON` / `VOICE` · `safety_flag` = `ESCALATED`(위험 신호, 의료기관 안내) / `REFUSED`(답변 범위 밖) / `null` · 음성 `result` = `MATCHED` / `INVALID_NUMBER` / `NOT_RECOGNIZED` / `FREE_QUESTION`

### 30. 추천 질문 버튼 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 추천 질문 버튼 API |
| 설명 | 질문 버튼과 음성으로 부를 말을 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/chatbot/presets` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | N |

**요청 · 응답**

- **Request Header**: 없음
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "driving_safety_notice": "주행 중 휴대전화 조작은 위험합니다. 반드시 안전한 곳에 정차한 후 이용해 주세요.",
    "presets": [
      {
        "button_number": 1,
        "preset_id": "Q1",
        "question_text": "이 약은 졸음을 유발하나요?",
        "voice_trigger_phrases": [
          "1번"
        ]
      }
    ]
  }
  ```

- **Status Code**: 200 성공
- **관련 테이블**: 서버 고정 목록
- **관련 요구사항**: FR-024, FR-051, FR-057, SAF-006
- **관련 화면**: AI 상담
- **비고**: 화면이 `guide_id`를 붙여 보내기도 하지만 서버는 쓰지 않습니다.

### 31. 상담할 약 검색 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 상담할 약 검색 API |
| 설명 | 약 이름으로 후보를 최대 10개 찾습니다. |
| 엔드포인트(Endpoint) | `/api/v1/chatbot/drugs` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | N |

**요청 · 응답**

- **Request Header**: 없음
- **Request Parameter**: Query `q` (1~50자, 필수)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "items": [
      {
        "item_seq": "900000001",
        "item_name": "테스트코감정(클로르페니라민말레산염)",
        "driving_class": "DW-02",
        "driving_label": "졸음 주의"
      }
    ]
  }
  ```

- **Status Code**: 200 성공 / 422 검색어 없음·길이 초과
- **관련 테이블**: `drugs`, `drug_aliases`
- **관련 요구사항**: FR-021
- **관련 화면**: AI 상담, 내 정보

### 32. 운전 관련 질문 예시 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 운전 관련 질문 예시 API |
| 설명 | 고른 약에 맞는 운전 질문 예시를 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/chatbot/driving-questions` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | N |

**요청 · 응답**

- **Request Header**: 없음
- **Request Parameter**: Query `item_seqs` (여러 번 반복, 최대 20개, 선택)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "questions": [
      {
        "question_id": "DQ1",
        "question_text": "이 감기약 먹고 운전해도 돼요?",
        "reason": "[운전삼가] 성분이 있어 보여드려요",
        "matched_drug": "테스트코감정",
        "matched_ingredient": "클로르페니라민"
      }
    ]
  }
  ```

- **Status Code**: 200 성공 / 422 20개 초과
- **관련 테이블**: `drugs`, `drug_ingredients`
- **관련 요구사항**: FR-023, FR-024
- **관련 화면**: AI 상담
- **비고**: 감기약 문항은 졸음을 부르는 항히스타민제가 든 약을 골랐을 때만 나오고, 그때 `reason`에 안내 문구가 들어갑니다.

### 33. 질문 보내기 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 질문 보내기 API |
| 설명 | 질문에 공식 원문을 근거로 답합니다. |
| 엔드포인트(Endpoint) | `/api/v1/chatbot/messages` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `chat_session_id` | int / null | 선택 |  |
  | `guide_id` | int / null | 선택 | 가이드 화면에서 연 상담이면 가이드 id (그 가이드의 약 기준으로 답함) |
  | `document_id` | str / null | 선택 |  |
  | `question` | str | 필수 | 1자 이상, 500자 이하 |
  | `preset_id` | str / null | 선택 |  |
  | `input_mode` | enum | 선택 |  |
  | `item_seqs` | list[str] / null | 선택 | 화면에서 고른 상담할 약 (주면 세션의 약 목록을 이것으로 맞춤) |

  예시

  ```json
  {
    "chat_session_id": null,
    "guide_id": 15,
    "question": "운전할 때 주의할 사항이 있나요?",
    "preset_id": "Q2",
    "input_mode": "BUTTON",
    "item_seqs": [
      "201706199"
    ]
  }
  ```

- **Response Body (200)**:

  ```json
  {
    "chat_session_id": 99,
    "message_id": 316,
    "answer": "[운전주의] 코메키나캡슐: 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것.\n⚠ 코메키나캡슐(운전 삼가): 운전 관련 주의사항이 있습니다.\n· [1] 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동…",
    "summary": "⚠ 코메키나캡슐(운전 삼가): 운전 관련 주의사항이 있습니다.",
    "points": [
      "[1] 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것."
    ],
    "selected_drugs": [
      {
        "item_seq": "201706199",
        "item_name": "코메키나캡슐",
        "driving_class": "DW-01",
        "driving_label": "운전 삼가"
      }
    ],
    "is_within_scope": true,
    "safety_flag": "ESCALATED",
    "citations": [
      {
        "item_name": "코메키나캡슐",
        "source_name": "식약처 의약품개요정보(e약은요)",
        "excerpt": "4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것."
      }
    ],
    "suggested_followups": [
      "이 약은 졸음을 유발하나요?"
    ],
    "medical_consult_recommended": true,
    "driving_safety_notice": "주행 중 휴대전화 조작은 위험합니다. 반드시 안전한 곳에 정차한 후 이용해 주세요.",
    "latency_ms": 46,
    "extracted": {
      "symptoms": [],
      "driving_planned": null,
      "driving_time": null,
      "drug_names": [],
      "intent": "driving"
    },
    "drug_candidates": [],
    "driving_cautions": [
      {
        "item_seq": "201706199",
        "item_name": "코메키나캡슐",
        "driving_class": "DW-01",
        "driving_label": "운전 삼가",
        "sentences": [
          "4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것."
        ]
      }
    ],
    "caution_card": {
      "title": "운전 전에 확인하세요: 코메키나캡슐(운전 삼가)",
      "guide": "[운전주의] 코메키나캡슐: 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것.\n⚠ 코메키나캡슐(운전 삼가): 운전 관련 주의사항이 있습니다.\n· [1] 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동…",
      "original": [
        {
          "item_name": "코메키나캡슐",
          "text": "4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것."
        }
      ],
      "source_label": "식약처 의약품개요정보(e약은요)",
      "original_caption": "식약처 허가정보 원문을 그대로 옮겼어요. 운전 가능 여부는 의사·약사와 확인하세요."
    },
    "ai_generated": false
  }
  ```

- **Status Code**: 200 성공 / 404 없는 대화·가이드(또는 내 것이 아님) / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 질문이 비었거나 500자 초과
- **관련 테이블**: `chat_sessions`, `chat_messages`, `message_sources`
- **관련 요구사항**: FR-021~023, FR-025, FR-026, FR-051, SAF-001~003
- **관련 화면**: AI 상담
- **비고**: `chat_session_id`를 비우면 새 대화가 시작됩니다. `ai_generated`가 false면 규칙으로 만든 답입니다. 스트리밍이 아니라 답변을 한 번에 돌려줍니다. 이 구역의 404·409 오류 키는 `error_detail`입니다.

### 34. 대화 내역 조회 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 대화 내역 조회 API |
| 설명 | 대화 한 개의 약 목록과 메시지를 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/chatbot/sessions/{chat_session_id}/messages` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `chat_session_id` (int)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "chat_session_id": 19,
    "guide_id": 5,
    "title": "이 약은 졸음을 유발하나요?",
    "summary": null,
    "selected_drugs": [
      {
        "item_seq": "900000001",
        "item_name": "테스트코감정(클로르페니라민말레산염)",
        "driving_class": "DW-02",
        "driving_label": "졸음 주의"
      }
    ],
    "messages": [
      {
        "message_id": 47,
        "role": "USER",
        "input_type": "TEXT",
        "content": "이 약은 졸음을 유발하나요?",
        "summary": null,
        "points": [],
        "safety_flag": null,
        "citations": [],
        "created_at": "2026-12-28T11:00:04.326285+09:00",
        "ai_generated": false
      }
    ]
  }
  ```

- **Status Code**: 200 성공 / 404 없거나 내 대화가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `chat_sessions`, `chat_messages`, `message_sources`
- **관련 요구사항**: FR-021, FR-025
- **관련 화면**: 현재 화면에서 부르지 않음

### 35. 답변 평가 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 답변 평가 API |
| 설명 | 답변이 도움이 됐는지 저장합니다. 답변마다 한 번만 남길 수 있습니다. |
| 엔드포인트(Endpoint) | `/api/v1/chatbot/messages/{message_id}/feedback` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `message_id` (int)
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `rating` | enum | 필수 |  |
  | `reason` | enum / null | 선택 |  |
  | `comment` | str / null | 선택 | 1000자 이하 |

  예시

  ```json
  {
    "rating": "UP",
    "reason": null,
    "comment": null
  }
  ```

- **Response Body (201)**:

  ```json
  {
    "feedback_id": 1,
    "message_id": 12,
    "rating": "UP",
    "reason": null,
    "created_at": "2026-12-28T11:00:02.814415+09:00"
  }
  ```

- **Status Code**: 201 성공 / 404 메시지 없음 / 409 이미 평가함 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 의견 1000자 초과
- **관련 테이블**: `message_feedback`
- **관련 요구사항**: FR-070
- **관련 화면**: AI 상담

### 36. 음성으로 질문 선택 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 음성으로 질문 선택 API |
| 설명 | 말한 내용을 글로 바꾼 결과를 받아 버튼 번호나 질문으로 처리합니다. |
| 엔드포인트(Endpoint) | `/api/v1/chatbot/voice-commands` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `recognized_text` | str | 필수 | STT 결과 (예: '3번') · 1자 이상, 100자 이하 |
  | `chat_session_id` | int / null | 선택 |  |
  | `item_seqs` | list[str] / null | 선택 |  |
  | `guide_id` | int / null | 선택 | 가이드 화면에서 연 상담이면 가이드 id ("12" 같은 문자열도 허용) |

  예시

  ```json
  {
    "recognized_text": "일 번",
    "guide_id": 15,
    "item_seqs": [
      "201706199"
    ]
  }
  ```

- **Response Body (200)**:

  ```json
  {
    "result": "MATCHED",
    "parsed_number": 1,
    "preset_id": "Q1",
    "question_text": "이 약은 졸음을 유발하나요?",
    "answer": {
      "chat_session_id": 100,
      "message_id": 318,
      "answer": "[운전주의] 코메키나캡슐: 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것.\n⚠ 코메키나캡슐(운전 삼가): 운전 관련 주의사항이 있습니다.\n· [1] 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동…",
      "summary": "⚠ 코메키나캡슐(운전 삼가): 운전 관련 주의사항이 있습니다.",
      "points": [
        "[1] 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것."
      ],
      "selected_drugs": [
        {
          "item_seq": "201706199",
          "item_name": "코메키나캡슐",
          "driving_class": "DW-01",
          "driving_label": "운전 삼가"
        }
      ],
      "is_within_scope": true,
      "safety_flag": "ESCALATED",
      "citations": [
        {
          "item_name": "코메키나캡슐",
          "source_name": "식약처 의약품개요정보(e약은요)",
          "excerpt": "4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것."
        }
      ],
      "suggested_followups": [
        "운전할 때 주의할 사항이 있나요?"
      ],
      "medical_consult_recommended": true,
      "driving_safety_notice": "주행 중 휴대전화 조작은 위험합니다. 반드시 안전한 곳에 정차한 후 이용해 주세요.",
      "latency_ms": 23,
      "extracted": {
        "symptoms": [],
        "driving_planned": null,
        "driving_time": null,
        "drug_names": [],
        "intent": "drowsy"
      },
      "drug_candidates": [],
      "driving_cautions": [
        {
          "item_seq": "201706199",
          "item_name": "코메키나캡슐",
          "driving_class": "DW-01",
          "driving_label": "운전 삼가",
          "sentences": [
            "4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것."
          ]
        }
      ],
      "caution_card": {
        "title": "운전 전에 확인하세요: 코메키나캡슐(운전 삼가)",
        "guide": "[운전주의] 코메키나캡슐: 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것.\n⚠ 코메키나캡슐(운전 삼가): 운전 관련 주의사항이 있습니다.\n· [1] 4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동…",
        "original": [
          {
            "item_name": "코메키나캡슐",
            "text": "4) 복용하는 동안 졸음이 오는 경우가 있으므로 자동차 운전 또는 기계류의 운전 조작을 피할 것."
          }
        ],
        "source_label": "식약처 의약품개요정보(e약은요)",
        "original_caption": "식약처 허가정보 원문을 그대로 옮겼어요. 운전 가능 여부는 의사·약사와 확인하세요."
      },
      "ai_generated": false
    },
    "guide_text": null,
    "driving_safety_notice": "주행 중 휴대전화 조작은 위험합니다. 반드시 안전한 곳에 정차한 후 이용해 주세요."
  }
  ```

- **Status Code**: 200 성공 / 404 없는 대화·가이드 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 100자 초과
- **관련 테이블**: `voice_command_logs`, `chat_messages`
- **관련 요구사항**: FR-052, FR-053, FR-055, FR-057, NFR-013, NFR-015, SAF-006
- **관련 화면**: AI 상담
- **비고**: 음성 인식은 브라우저가 합니다. 번호를 못 알아들으면 `200`과 함께 `answer: null`, `guide_text`에 다시 말해 달라는 안내가 옵니다. `answer`의 모양은 API 33의 응답과 같습니다.

### 37. 읽어주기 문장 나누기 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 읽어주기 문장 나누기 API |
| 설명 | 글이나 챗봇 답변을 읽기 좋은 문장으로 나눕니다. |
| 엔드포인트(Endpoint) | `/api/v1/tts/synthesize` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `text` | str / null | 선택 | 2000자 이하 |
  | `message_id` | int / null | 선택 | 챗봇 답변을 읽을 때 |

  예시

  ```json
  {
    "text": null,
    "message_id": 54
  }
  ```

- **Response Body (200)**:

  ```json
  {
    "mode": "CLIENT_SPEECH_SYNTHESIS",
    "lang": "ko-KR",
    "segments": [
      "하루 2번 드세요.",
      "자몽은 피하세요."
    ],
    "audio_url": null,
    "driving_safety_notice": "운전 중에는 화면 조작을 하지 말고, 안전한 곳에 정차한 뒤 이용하세요."
  }
  ```

- **Status Code**: 200 성공 / 400 `text`와 `message_id`가 모두 없음 / 404 메시지 없음 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 2000자 초과
- **관련 테이블**: `chat_messages`
- **관련 요구사항**: FR-031, FR-054, NFR-015
- **관련 화면**: AI 상담
- **비고**: 소리는 브라우저 음성 기능으로 재생하므로 `audio_url`은 항상 `null`입니다.

#### 05 구역 팀 확인 요청

| 항목 | 지금 상태 | 정할 것 |
|---|---|---|
| 오류 키 이름 | 챗봇은 `error_detail`, 다른 구역은 `detail` | 한 가지로 통일할지 결정 (화면은 지금 둘 다 처리) |

<!-- 05 END -->

---

<!-- 06 START · 질문지 (의료진 상담·진료) · 담당: 백엔드 · LLM -->

## 06. 질문지 (의료진 상담·진료)

> 담당: 백엔드 · LLM
> 관련 화면: 의료진 상담 질문지, 진료 질문지
> 기준 테이블: `consult_questionnaires`, `question_cards`, `user_life_profiles`, `medications`

### 38. 의료진 상담 질문지 생성 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 의료진 상담 질문지 생성 API |
| 설명 | 생활정보와 복용 약으로 의사·약사에게 물어볼 질문을 만듭니다. |
| 엔드포인트(Endpoint) | `/api/v1/consultations` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `discomfort_text` | str / null | 선택 | 불편한 점 · 300자 이하 |
  | `other_medications_text` | str / null | 선택 | 함께 먹는 약·건강기능식품 · 300자 이하 |

  예시

  ```json
  {
    "discomfort_text": "감기약 복용 후 졸음",
    "other_medications_text": "비타민C"
  }
  ```

- **Response Body (201)**:

  ```json
  {
    "questionnaire_id": 1,
    "status": "DONE",
    "questions": [
      "아모디핀정5밀리그램(암로디핀캄실산염) 복용 중 졸음·어지러움 안내가 있는데, 운전 일정에 맞춰 복용 시간을 조정해도 될까요?"
    ],
    "card_content": {
      "title": "의료진 상담 질문지",
      "patient_context": null,
      "medications": [
        {
          "name": "아모디핀정5밀리그램(암로디핀캄실산염)",
          "dosage": "1정 하루 1번"
        }
      ],
      "questions": [
        "아모디핀정5밀리그램(암로디핀캄실산염) 복용 중 졸음·어지러움 안내가 있는데, 운전 일정에 맞춰 복용 시간을 조정해도 될까요?"
      ],
      "notice": "이 질문지는 진료·상담 때 참고하도록 정리한 것이며 의학적 판단을 대신하지 않습니다."
    },
    "safety_passed": true,
    "latency_ms": 28,
    "created_at": "2026-12-28T11:43:10.843339+09:00"
  }
  ```

- **Status Code**: 201 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 항목당 300자 초과
- **관련 테이블**: `consult_questionnaires`
- **관련 요구사항**: FR-046~048, FR-050, NFR-012
- **관련 화면**: 의료진 상담 질문지

### 39. 의료진 상담 질문지 조회 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 의료진 상담 질문지 조회 API |
| 설명 | 만들어 둔 질문지를 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/consultations/{questionnaire_id}` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `questionnaire_id` (int)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "questionnaire_id": 1,
    "status": "DONE",
    "questions": [
      "아모디핀정5밀리그램(암로디핀캄실산염) 복용 중 졸음·어지러움 안내가 있는데, 운전 일정에 맞춰 복용 시간을 조정해도 될까요?"
    ],
    "card_content": {
      "title": "의료진 상담 질문지",
      "patient_context": null,
      "medications": [
        {
          "name": "아모디핀정5밀리그램(암로디핀캄실산염)",
          "dosage": "1정 하루 1번"
        }
      ],
      "questions": [
        "아모디핀정5밀리그램(암로디핀캄실산염) 복용 중 졸음·어지러움 안내가 있는데, 운전 일정에 맞춰 복용 시간을 조정해도 될까요?"
      ],
      "notice": "이 질문지는 진료·상담 때 참고하도록 정리한 것이며 의학적 판단을 대신하지 않습니다."
    },
    "safety_passed": true,
    "latency_ms": 28,
    "created_at": "2026-12-28T11:43:10.843339+09:00"
  }
  ```

- **Status Code**: 200 성공 / 404 없거나 내 질문지가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `consult_questionnaires`
- **관련 요구사항**: FR-047, FR-048
- **관련 화면**: 현재 화면에서 부르지 않음

### 40. 의료진 상담 질문지 내보내기 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 의료진 상담 질문지 내보내기 API |
| 설명 | 인쇄용 HTML을 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/consultations/{questionnaire_id}/export` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `questionnaire_id` (int)
- **Request Body**: 없음
- **Response Body (200)**:

  ```text
  text/html (인쇄용 문서)
  ```

- **Status Code**: 200 성공 / 404 없거나 내 질문지가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `consult_questionnaires`
- **관련 요구사항**: FR-049
- **관련 화면**: 의료진 상담 질문지
- **비고**: 서버는 PDF·PNG를 만들지 않습니다. 브라우저의 '인쇄 → PDF로 저장'을 씁니다.

### 41. 진료 질문지 목록 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 진료 질문지 목록 API |
| 설명 | 저장한 질문지를 최근 수정순으로 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/question-cards` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Query `page` (기본 1), `size` (1~50, 기본 20)
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "items": [
      {
        "card_id": "qc_3",
        "medications": [],
        "allergies": [],
        "symptoms": [
          "낮에 졸려요"
        ],
        "lifestyle": [
          "직업·운전 형태: 야간 택시 운전기사"
        ],
        "created_at": "2026-12-28T11:00:11.857369+09:00",
        "updated_at": "2026-12-28T11:00:11.857378+09:00"
      }
    ],
    "total": 1
  }
  ```

- **Status Code**: 200 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `question_cards`
- **관련 요구사항**: FR-049, FR-067, FR-071
- **관련 화면**: 진료 질문지

### 42. 진료 질문지 저장 · MVP

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 진료 질문지 저장 API |
| 설명 | 복용 약, 알러지, 증상, 생활 습관을 질문지로 저장합니다. |
| 엔드포인트(Endpoint) | `/api/v1/question-cards` |
| 메서드(Method) | `POST` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `medications` | list[str] | 선택 | 50개 이하 |
  | `allergies` | list[str] | 선택 | 50개 이하 |
  | `symptoms` | list[str] | 선택 | 50개 이하 |
  | `lifestyle` | list[str] | 선택 | 10개 이하 |

  예시

  ```json
  {
    "medications": [
      "아모잘탄정"
    ],
    "allergies": [
      "페니실린"
    ],
    "symptoms": [
      "낮에 졸려요"
    ],
    "lifestyle": [
      "직업·운전 형태: 야간 택시 운전기사"
    ]
  }
  ```

- **Response Body (201)**:

  ```json
  {
    "card_id": "qc_1",
    "medications": [
      "아모잘탄정"
    ],
    "allergies": [
      "페니실린"
    ],
    "symptoms": [
      "낮에 졸려요"
    ],
    "lifestyle": [
      "직업·운전 형태: 야간 택시 운전기사"
    ],
    "created_at": "2026-12-28T11:00:11.767793+09:00",
    "updated_at": "2026-12-28T11:00:11.767799+09:00"
  }
  ```

- **Status Code**: 201 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 길이·개수 초과
- **관련 테이블**: `question_cards`
- **관련 요구사항**: FR-048, FR-049, FR-067, NFR-012, NFR-014
- **관련 화면**: 진료 질문지
- **비고**: `medications`·`allergies`·`symptoms`는 각 50개(60자), `lifestyle`은 10줄(120자)까지입니다. 중복과 빈칸은 서버가 정리합니다.

### 43. 진료 질문지 수정 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 진료 질문지 수정 API |
| 설명 | 질문지 내용을 통째로 바꿉니다. |
| 엔드포인트(Endpoint) | `/api/v1/question-cards/{card_id}` |
| 메서드(Method) | `PUT` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `card_id` (예: `qc_1`)
- **Request Body**:

  | 필드 | 타입 | 필수 | 설명 |
  |---|---|---|---|
  | `medications` | list[str] | 선택 | 50개 이하 |
  | `allergies` | list[str] | 선택 | 50개 이하 |
  | `symptoms` | list[str] | 선택 | 50개 이하 |
  | `lifestyle` | list[str] | 선택 | 10개 이하 |

  예시

  ```json
  {
    "symptoms": [
      "어지러워요"
    ]
  }
  ```

- **Response Body (200)**:

  ```json
  {
    "card_id": "qc_1",
    "medications": [],
    "allergies": [],
    "symptoms": [
      "어지러워요"
    ],
    "lifestyle": [],
    "created_at": "2026-12-28T11:00:11.767793+09:00",
    "updated_at": "2026-12-28T11:00:11.779193+09:00"
  }
  ```

- **Status Code**: 200 성공 / 404 없거나 내 질문지가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류 / 422 길이·개수 초과
- **관련 테이블**: `question_cards`
- **관련 요구사항**: FR-049, FR-067
- **관련 화면**: 진료 질문지
- **비고**: 보내지 않은 항목은 빈 목록이 됩니다.

### 44. 진료 질문지 한 개 삭제 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 진료 질문지 한 개 삭제 API |
| 설명 | 질문지 한 개를 삭제합니다. |
| 엔드포인트(Endpoint) | `/api/v1/question-cards/{card_id}` |
| 메서드(Method) | `DELETE` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: Path `card_id` (예: `qc_1`)
- **Request Body**: 없음
- **Response Body (204)**: 없음
- **Status Code**: 204 성공 / 404 없거나 내 질문지가 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `question_cards`
- **관련 요구사항**: FR-049, FR-067, NFR-004
- **관련 화면**: 진료 질문지

### 45. 진료 질문지 모두 삭제 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 진료 질문지 모두 삭제 API |
| 설명 | 내 질문지를 모두 삭제합니다. |
| 엔드포인트(Endpoint) | `/api/v1/question-cards` |
| 메서드(Method) | `DELETE` |
| 인증 필요 여부 | Y |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (204)**: 없음
- **Status Code**: 204 성공 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `question_cards`
- **관련 요구사항**: FR-067, NFR-004
- **관련 화면**: 진료 질문지
- **비고**: 저장된 질문지가 없어도 `204`입니다.

<!-- 06 END -->

---

<!-- 07 START · 관리자 · 담당: 백엔드 -->

## 07. 관리자

> 담당: 백엔드
> 관련 화면: 화면 없음 (API만 있음)
> 기준 테이블: `external_api_logs`, `data_sync_logs`, `ocr_results`, `guides`, `chat_messages`, `guide_feedback`, `message_feedback`, `drug_aliases`

### 46. 서비스 상태·응답시간 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 서비스 상태·응답시간 API |
| 설명 | 최근 24시간의 외부 API 성공률과 단계별 응답시간(P95)을 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/admin/health` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y (관리자만) |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "window": "24h",
    "external_apis": {
      "CLOVA_OCR": {
        "calls": 12,
        "success_rate": 0.917,
        "p95_ms": 2100
      }
    },
    "stages_p95_ms": {
      "ocr": 2100,
      "parse": 40,
      "guide_generation": 900,
      "chat_answer": 3200
    },
    "counts": {
      "ocr": 12,
      "guides": 8,
      "chat_answers": 30
    }
  }
  ```

- **Status Code**: 200 성공 / 403 관리자 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `external_api_logs`, `ocr_results`, `guides`, `chat_messages`
- **관련 요구사항**: FR-072, NFR-005, NFR-007, NFR-016
- **관련 화면**: 없음
- **비고**: 기록이 없는 단계는 `null`입니다. 로그인 없이 서버가 켜졌는지만 보는 주소는 `/api/health`입니다.

### 47. 약 데이터 적재 이력 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 약 데이터 적재 이력 API |
| 설명 | 최근 적재 기록 20건을 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/admin/drugs/sync-logs` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y (관리자만) |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  [
    {
      "sync_log_id": 1,
      "source_name": "(자료 이름)",
      "status": "SUCCESS",
      "rows_upserted": 100,
      "rows_failed": 0,
      "started_at": "2026-12-18T10:00:00+09:00",
      "finished_at": "2026-12-18T10:03:00+09:00"
    }
  ]
  ```

- **Status Code**: 200 성공 / 403 관리자 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `data_sync_logs`
- **관련 요구사항**: FR-072, NFR-010
- **관련 화면**: 없음
- **비고**: `status` = `SUCCESS` / `PARTIAL` / `FAILED`

### 48. 평가 모아보기 · 추가

**API 개요**

| 항목 | 내용 |
|---|---|
| API 이름 | 평가 모아보기 API |
| 설명 | 가이드와 챗봇 평가를 모델·프롬프트 버전별로 모아 돌려줍니다. |
| 엔드포인트(Endpoint) | `/api/v1/admin/feedback/summary` |
| 메서드(Method) | `GET` |
| 인증 필요 여부 | Y (관리자만) |

**요청 · 응답**

- **Request Header**: `Authorization: Bearer {access_token}`
- **Request Parameter**: 없음
- **Request Body**: 없음
- **Response Body (200)**:

  ```json
  {
    "guides": [
      {
        "model": "rule-template",
        "prompt_version": "guide-rule-v2",
        "up": 1,
        "down": 1,
        "down_reasons": {
          "WRONG_INFO": 1
        },
        "total": 2,
        "up_rate": 0.5
      }
    ],
    "chatbot": [],
    "wrong_info_guides": [
      {
        "guide_id": 7,
        "model": "rule-template",
        "prompt_version": "guide-rule-v2",
        "created_at": "2026-12-28T11:00:05.361749+09:00"
      }
    ],
    "learned_aliases": 0
  }
  ```

- **Status Code**: 200 성공 / 403 관리자 아님 / 401 토큰 없음·만료 / 400 토큰 형식 오류
- **관련 테이블**: `guide_feedback`, `message_feedback`, `drug_aliases`
- **관련 요구사항**: FR-070, FR-072
- **관련 화면**: 없음
- **비고**: `wrong_info_guides`는 '내용이 달라요' 평가를 받은 가이드 최근 20건입니다.

#### 07 구역 팀 확인 요청

| 항목 | 지금 상태 | 정할 것 |
|---|---|---|
| 관리자 화면 | API 3개는 있지만 화면이 없음 | 발표·제출 범위에 관리자 화면을 넣을지 결정 |

<!-- 07 END -->

---

## 부록. 현재 화면이 쓰지 않는 예전 주소

서버에는 남아 있지만 현재 화면은 부르지 않습니다. 새로 개발할 때는 오른쪽의 API를 씁니다.

| Method | Endpoint | 설명 | 대신 쓰는 API |
|---|---|---|---|
| POST | `/api/v1/accounts/signup` | 회원가입 | 1 |
| POST | `/api/v1/accounts/login` | 로그인 | 2 |
| GET | `/api/v1/drivers/profile` | 생활정보 조회 | 9 |
| PUT | `/api/v1/drivers/profile` | 생활정보 저장 | 10 |
| POST | `/api/v1/ocr/prescriptions` | 처방전 인식 | 11, 12, 15 |
| PATCH | `/api/v1/ocr/sessions/{session_id}/items` | 인식 결과 확인 | 16, 17, 19 |
| POST | `/api/v1/guides/generate` | 가이드 생성 | 25, 26 |
| POST | `/api/v1/consultations/questions/generate` | 상담 질문지 생성 | 38 |
| GET | `/api/v1/consultations/questions/{question_id}/export` | 상담 질문지 내보내기 | 40 |
| GET | `/api/v1/records` | 복약 기록 목록 | 27 |
| POST | `/api/v1/records` | 복약 기록 저장 | — |
| DELETE | `/api/v1/records/{record_id}` | 복약 기록 삭제 | 28 |

---

## 확인 필요

| No | 구역 | 내용 | 확인할 사람 |
|---|---|---|---|
| 1 | 01 | 비회원 시작(API 3)은 화면이 동의 내용을 보내지만 서버가 저장하지 않습니다. | 백엔드 |
| 2 | 01 | 생활정보 활용 동의가 화면에서는 필수, 서버에서는 선택입니다. | 프론트엔드 · 백엔드 |
| 3 | 공통 | 토큰이 만료되면 401인데, 형식이 틀리면 400입니다. 두 오류 문구는 영어입니다. | 백엔드 |
| 4 | 공통 | 오류 키가 `detail`과 `error_detail`로 나뉘어 있고, 약 상세(API 22)의 404는 객체입니다. | 백엔드 · LLM·챗봇 |
| 5 | 공통 | 본문 API 중 현재 화면이 부르지 않는 것: 7, 8, 13, 14, 18, 23, 34, 39번, 관리자 API(46~48번) | 프론트엔드 · 백엔드 |
| 6 | 공통 | 현재 화면이 쓰지 않는 예전 주소 12개(부록)를 남길지 지울지 정해야 합니다. | 백엔드 |
| 7 | 01 | 필수 동의 개수가 다릅니다. 정의서(FR-066)는 생활정보 활용을 포함한 6개, 서버의 가입 검증은 5개입니다. | 기획 · 백엔드 |
| 8 | 03 | `DW-04`의 표시 문구 "주의 없음"은 안전하다는 뜻으로 오해할 수 있어, 정의서 8.1이 "문구 미확인" 같은 표현을 검토하라고 권합니다. | LLM·챗봇 · 의약품 DB |
| 9 | 03·06 | 정의서에서 미구현·부분인 것: 복용 횟수 필터(FR-033, 미구현), 약 비교 화면(FR-034~038, 부분), 질문지 PNG·PDF 파일 생성(FR-049, 지금은 인쇄용 HTML). 복약 알림 내보내기(FR-069)는 API 없이 화면에서 `.ics` 파일을 만듭니다. | 기획 |

---

## 변경 이력

| 버전 | 날짜 | 내용 | 작성 |
|---|---|---|---|
| v0.2 | 2026-12-28 | 현재 백엔드 코드 기준으로 새로 작성 (본문 48개, 부록 12개). 기존 `03_필케어_API명세서.xlsx`를 대신함 | LLM·챗봇 |
