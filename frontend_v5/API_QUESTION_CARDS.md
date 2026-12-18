# 진료 질문지 저장 API · DB 구조 (연결용 설계)

프론트(`js/api.js`의 `*QuestionCard` 함수, `js/pages/questions.js`)는 아래 형식을 기준으로 이미 만들어져 있습니다.
**백엔드 API와 DB만 이 문서대로 구현해 연결하면 바로 동작합니다.** 연결 전에는 화면에 "준비중입니다. (원인)"이 표시됩니다.

## 인증
기존 API와 동일합니다. 로그인은 `Authorization: Bearer <JWT>`, 비로그인은 `X-Session-Token`.
저장한 질문지는 **요청한 사용자(로그인 계정 또는 세션 토큰)의 것만** 조회·수정·삭제할 수 있어야 합니다(다른 사람의 `card_id`를 알아도 404).

## 엔드포인트 (`/api/v1`)
| 메서드 | 주소 | 설명 | 성공 |
|---|---|---|---|
| GET | `/question-cards?page=1&size=20` | 내 질문지 목록(최신 수정순) | 200 `{ items: [Card], total }` |
| POST | `/question-cards` | 질문지 저장 | 201 `Card` |
| PUT | `/question-cards/{card_id}` | 질문지 수정(전체 교체) | 200 `Card` |
| DELETE | `/question-cards/{card_id}` | 질문지 1개 삭제 | 204 |
| DELETE | `/question-cards` | 내 질문지 전체 삭제 | 204 |

없는/남의 `card_id` → 404 (`{"detail": "..."}`).

### 요청 본문 (POST·PUT)
```json
{
  "medications": ["아모잘탄정", "메트포르민"],
  "allergies": ["페니실린"],
  "symptoms": ["낮에 졸리고 어지러워요"],
  "lifestyle": ["직업·운전 형태: 야간 택시 운전기사", "운전: 매일, 하루 평균 8시간", "음주: 월 1~2회"]
}
```
- 모든 목록은 문자열 배열이며 비어 있을 수 있습니다. 이름은 받지 않습니다(질문지에 보이는 이름은 로그인 사용자 아이디).
- 검증: 약·알러지·증상은 각 항목 ≤ 60자, 각 목록 ≤ 50개.
- `lifestyle`(선택): 저장할 때의 생활 습관(내 정보의 직업·운전·음주를 줄 글로). 각 줄 ≤ 120자, ≤ 10줄. 보내지 않으면 빈 목록.
  지난 질문지를 열면 이 값을 "생활 습관 (저장 당시)"로 보여 줍니다.
- 프론트는 질문지를 저장한 뒤, 질문지에서 새로 적은 알러지·증상을 `PUT /users/me/profile`로 내 정보에도 더합니다(지우지는 않음).

### 응답 `Card`
```json
{
  "card_id": "qc_...",
  "medications": [], "allergies": [], "symptoms": [], "lifestyle": [],
  "created_at": "2026-12-08T10:00:00Z",
  "updated_at": "2026-12-08T10:00:00Z"
}
```

## DB 테이블 제안 `question_cards`
| 컬럼 | 타입 | 비고 |
|---|---|---|
| `id` | UUID / BIGINT PK | `card_id`로 노출 |
| `user_id` | FK → users.id, NULL 허용 | 로그인 사용자 |
| `session_token` | VARCHAR, NULL 허용, 인덱스 | 비로그인 사용자(둘 중 하나는 필수) |
| `medications` | JSON(배열) | |
| `allergies` | JSON(배열) | |
| `symptoms` | JSON(배열) | |
| `lifestyle` | JSON(배열), 기본 `[]` | 저장 당시 생활 습관 (마이그레이션 11) |
| `created_at` / `updated_at` | TIMESTAMPTZ | |

- 인덱스: `(user_id, updated_at DESC)`, `(session_token, updated_at DESC)`
- 약·알러지·증상은 **개인 건강정보**입니다. 로그·분석 도구로 내보내지 않고, 접근 제어와 계정 삭제 시 함께 삭제되도록 해 주세요.
- 비로그인 → 로그인 시 같은 세션 토큰의 질문지를 계정으로 옮길지(병합)는 정책 결정이 필요합니다.

## 내 정보(생활정보) API 변경 요청
질문지에 알러지를 자동으로 넣기 위해 프론트가 `PUT /drivers/profile` 본문에 **`allergies: string[]`** 을 함께 보내고,
`GET /drivers/profile` 응답에서 `allergies`를 읽습니다. 서버가 이 필드를 저장·반환하도록 추가해 주세요.
(알려지지 않은 필드를 거부하는 검증이 있다면 이 필드를 허용해야 합니다.)
