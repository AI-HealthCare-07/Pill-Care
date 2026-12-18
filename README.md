# 💊 필케어(PillCare) 팀 프로젝트

> 진료 기록 기반 복약 안내 및 생활습관 개선 가이드 자동 생성 시스템 개발  
> 의료 기록을 기반으로 개인 맞춤형 AI 복약 안내 및 건강 가이드를 자동으로 생성하는 웹 서비스

## 📌 1. 팀 및 프로젝트 기본 정보

| 구분 | 내용 |
|---|---|
| 팀명 | 필케어(PillCare) |
| 프로젝트명 | 진료 기록 기반 복약 안내 및 생활습관 개선 가이드 자동 생성 시스템 개발 |
| 프로젝트 유형 | AI 기반 헬스케어 웹 서비스 |
| 핵심 기술 | LLM, OCR, AI 챗봇 |

## 🎯 2. 프로젝트 배경 및 목적

진료 기록은 개인 맞춤형 의료 서비스를 구현하는 데 핵심적인 데이터입니다.

본 프로젝트에서는 LLM 기술을 활용하여 사용자의 진료 기록과 의료 정보를 분석하고, 개인의 건강 상태와 처방 내역에 맞는 복약 안내 및 생활습관 개선 가이드를 자동으로 제공하는 시스템을 개발하고자 합니다.

이를 통해 다음과 같은 문제 해결을 목표로 합니다.

- **개인별 복약 안내 제공:** 처방 내역을 바탕으로 개인 맞춤형 복약 정보 제공
- **환자 건강 모니터링 지원:** 진료 기록을 기반으로 건강 상태 관리 지원
- **생활습관 개선 가이드 제공:** 개인의 건강 상태에 맞는 생활습관 개선 방향 제안
- **AI 기반 의료 상담 챗봇 구현:** 사용자 질문에 맞는 건강 및 복약 관련 정보 제공

## ⚙️ 3. 주요 구현 기능

### 필수 구현 기능

| 기능 | 설명 |
|---|---|
| LLM 기반 안내 생성 | 진료 기록 및 처방 정보를 분석하여 개인 맞춤형 복약 안내와 건강 가이드 생성 |
| 실시간 챗봇 | 사용자와 AI 간 실시간 질의응답 기능 |
| OCR 기반 의료 정보 인식 | 의료 문서 및 처방전 이미지에서 텍스트와 의료 정보 추출 |

### 선택 구현 기능

| 기능 | 설명 |
|---|---|
| 시각·음성 콘텐츠 변환 | 복약 및 건강 안내 정보를 음성이나 시각 콘텐츠로 변환 |
| 이미지 분류 기반 의약품 분석 | 의약품 이미지를 분석하여 의약품 정보 제공 |
| 알림 기능 | 복약 시간 및 건강 관리 일정 알림 제공 |

## 🏗️ 서비스 구성과 실행 방법

### 구성

```
브라우저 ── nginx(:80) ──┬─ frontend_v5/   정적 화면 (HTML+JS, 빌드 불필요)
                         └─ /api/* ──> fastapi(:8000) ──┬─ PostgreSQL  (의약품·사용자·가이드·챗봇 기록)
                                                        ├─ Redis
                                                        ├─ CLOVA OCR   (외부 API, 처방전 인식)
                                                        └─ Anthropic   (외부 API, 가이드·챗봇 LLM)
```

- **OCR과 LLM은 별도 서버가 아닙니다.** FastAPI(`app/`) 안에서 외부 API를 호출합니다. 따로 띄울 서버는 없고 `.env` 키만 있으면 됩니다.
- **키가 없어도 실행됩니다.** `CLOVA_OCR_URL`·`CLOVA_OCR_SECRET`이 비어 있으면 개발용 고정 OCR 결과를, `ANTHROPIC_API_KEY`가 비어 있으면 규칙 기반 모드를 씁니다.
- **약품 데이터는 PostgreSQL에 있습니다.** 모든 사용자가 같은 DB를 보지만, 새로 만든 DB는 비어 있으므로 아래 3단계로 데이터를 한 번 적재해야 약 검색·약 상세·챗봇이 동작합니다.

### 전체 스택 실행 (Docker, 권장)

```bash
# 1. 환경 변수 준비
cp .env.example .env        # DB 계정·SECRET_KEY 수정, 필요하면 CLOVA OCR·Anthropic 키 입력

# 2. 서비스 실행 (postgres, redis, fastapi, nginx — ai-worker는 기본 제외, 필요하면 --profile ai)
docker compose up -d --build

# 3. 테이블 생성 + 의약품 데이터 적재 (최초 1회, 호스트에서 실행 → .env의 DB_HOST=localhost로 접속)
uv sync --group app --group dev
uv run aerich upgrade
uv run python scripts/load_e_yak.py --file "<저장소 밖 경로>/e약은요_항목별정리.xlsx"   # 쉬운 요약 보조 자료
uv run python scripts/load_preprocessed.py --dir "<전처리 폴더>"                       # 허가정보 상세 (약 4만 2천 건)
uv run python scripts/load_ocr_reference.py --dir "<전처리 폴더>"                      # OCR용 바코드·포장 표기 정보
uv run python -m app.scripts.seed                                                      # 건강정보(생활 가이드 근거)·추천 질문
```

- 전처리 폴더(`out/chunk_*/*.csv`) 없이 통합 엑셀만 있으면 먼저 변환합니다: `uv run python scripts/xlsx_to_chunks.py "<엑셀 경로>" "<전처리 폴더>"`

- 화면: http://localhost · API 문서: http://localhost/api/docs
- 데이터 파일(엑셀·전처리 결과)은 용량 때문에 git에 올리지 않습니다. 팀 드라이브에서 받아 경로를 인자로 넘깁니다.
- 상세(허가정보 등 전처리 결과) 적재는 `scripts/load_preprocessed.py`, 규칙은 [docs/database/drug_data_rules.md](docs/database/drug_data_rules.md)를 보세요.

### 화면만 빠르게 개발할 때

백엔드(:8000)가 떠 있는 상태에서 프론트 개발 서버를 따로 실행합니다.

```bash
docker compose up -d postgres redis                      # DB만 띄우기
uv run uvicorn app.main:app --port 8000                  # API 서버
cd frontend_v5 && node dev-server.mjs                    # http://localhost:5178 (/api → :8000 프록시)
```

`frontend_v5`는 모바일 하단 탭 + 넓은 화면 상단 메뉴의 반응형 화면입니다. 화면별 API와 "준비중입니다" 처리 규칙은 [frontend_v5/README.md](frontend_v5/README.md)에 있습니다.

### 폴더 구조

| 폴더 | 설명 |
|---|---|
| `frontend_v5/` | 서비스 프론트엔드 (nginx가 정적으로 서빙) |
| `chatbot-ui/` | 챗봇 단독 확인용 화면 (React + Vite, :5174) |
| `app/` | FastAPI 백엔드 (API, 서비스, 모델, OCR 연결부) |
| `ai_worker/` | AI 워커 |
| `scripts/` | 의약품 데이터 적재·OCR 평가 등 보조 스크립트 |
| `infra/` | nginx 설정, 운영 배포용 compose |
| `docs/` | 기획·회의록·백엔드·DB 문서 |

## 💬 LLM 복약 상담 챗봇

식약처 공식 문서 기반 복약 상담 챗봇(API + 모바일 상담 화면). 실행 방법·API·한계는 **[docs/backend/chatbot.md](docs/backend/chatbot.md)** 를 보세요.

## 🤝 팀 협업 규칙

원활한 프로젝트 진행을 위해 팀 운영 규칙과 Discord 채널 이용 규칙을 준수합니다.

📌 **[팀 운영 및 Discord 채널 이용 규칙 확인하기](docs/team_rules.md)**


## 📅 4. 프로젝트 개발 일정

![필케어 프로젝트 개발 일정](docs/images/일정표.png)

## 📁 5. 바로가기 (Documentation)

| 폴더 | 설명 |
|---|---|
| [📋 Planning](./docs/planning/) | 프로젝트 기획 문서 |
| [🤝 Meetings](./docs/meetings/) | 팀 회의록 |
| [💬 Mentoring](./docs/mentoring/) | 멘토링 기록 |

🎨 **[모바일 디자인 목업 바로 보기](https://claude.ai/artifact/Qa96nqjK7uxuoVuHoDfS68)**