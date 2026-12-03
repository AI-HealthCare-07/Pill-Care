# 의약품 데이터 규칙

의약품 테이블에 어떤 데이터가 어떤 규칙으로 들어가는지 정리한 문서입니다. 적재 스크립트(scripts/load\_e\_yak.py), 조회 스크립트(scripts/export\_drug\_bundle.py), 모델(app/models/drugs.py)과 같이 봐 주세요.

- 기준일: 2026-12-03  
- 범위: **초안, 식약처 e약은요 4,730품목**. 상세 데이터 17,710품목은 아직 넣지 않음  
- 원본 파일: e약은요\_항목별정리.xlsx (정제 결과를 합친 파일). 저장소에 올리지 않고 팀 드라이브·메신저로 공유

---

## 1\. 테이블 한눈에

| 테이블 | 행 | 내용 | 원본 시트 |
| :---- | ----: | :---- | :---- |
| drugs | 4,730 | 의약품 기본 정보. 약 1개당 1행 | 원문 |
| drug\_texts | 23,106 | 원문 (품목 × 섹션 × 출처마다 1행) | 원문 |
| drug\_symptoms | 32,955 | 효능 원문에서 뽑은 증상·질환 용어 | 증상 |
| drug\_dosages | 9,814 | 용법·용량 규칙(RULE 6,517)과 추가 안내(GUIDE 3,297) | 복용법 |
| drug\_side\_effects | 108,110 | 부작용 항목 | 부작용 |
| drug\_actions | 108,408 | 대상별 처치 | 처치방법 |
| drug\_ingredients | 0 | 성분·함량. 허가정보를 받으면 채움 | \- |
| drug\_aliases | 0 | 제품명 별칭. OCR 매칭 방식이 정해지면 채움 | \- |
| drug\_driving\_warnings | 0 | 운전주의 근거 원문 문장. 팀 논의 후 채움 | \- |

하위 테이블은 모두 drug\_id로 drugs를 가리킵니다. 품목코드(item\_seq)는 drugs에만 있습니다.

원문 섹션별 행 수: 효능 4,725 / 용법 4,728 / 경고 1,161 / 주의사항 4,719 / 상호작용 3,276 / 부작용 4,497

---

## 2\. 엑셀 열 → DB 컬럼

### 원문 시트 → drugs, drug\_texts

| 엑셀 열 | 컬럼 | 비고 |
| :---- | :---- | :---- |
| 품목코드 | drugs.item\_seq | 9자리 문자열 (3장) |
| 제품명 | drugs.item\_name, item\_name\_normalized | 정규화 규칙은 3장 |
| 업체명 | drugs.entp\_name |  |
| 낱알 이미지 | drugs.pill\_image\_url | 1,989품목은 없음 (NULL) |
| 운전주의 분류(엄격) | drugs.dw\_code\_strict | 5장 |
| 운전주의 분류(넓게) | drugs.dw\_code\_broad | 5장 |
| 수정일 | drugs.source\_updated\_at, drug\_texts.source\_updated\_at, drug\_dosages.source\_updated\_at |  |
| 효능(D) \~ 부작용(I) | drug\_texts 섹션별 1행 | 아래 표 |
| 공개일 | **적재 안 함** | 맞는 컬럼 없음 |
| 보관법 | **적재 안 함** | 팀 결정 |

| 엑셀 열 | drug\_texts.section |
| :---- | :---- |
| 효능(D) | EFFICACY |
| 복용법(E) | DOSAGE |
| 경고(F) | WARNING |
| 주의사항(G) | CAUTION |
| 상호작용(H) | INTERACTION |
| 부작용(I) | SIDE\_EFFECT |

원문 칸이 비어 있으면 그 섹션 행을 만들지 않습니다. drug\_texts.source는 모두 E\_YAK\_EUN\_YO입니다.

### 증상 시트 → drug\_symptoms

순번 → seq, 원본 용어 → raw\_term, 분류 → category, 표준 용어 → standard\_term, 쉬운 표현 → easy\_term, 확신도 → confidence

증상 태그(품목) 열은 품목마다 같은 값이 반복되므로 drugs.symptom\_tags(JSON 목록)에 품목당 한 번만 넣습니다. 태그가 없는 359품목은 NULL입니다.

### 복용법 시트 → drug\_dosages

| 엑셀 열 | 컬럼 | 엑셀 열 | 컬럼 |
| :---- | :---- | :---- | :---- |
| 구분 | kind (용법 규칙→RULE, 추가 안내→GUIDE) | 1일 최소 횟수 | times\_min |
| 문장 번호 | sentence\_no | 1일 최대 횟수 | times\_max |
| 대상 | target\_text | 1일 최대 횟수 제한 | times\_max\_limit |
| 대상 집단 | target\_group | 1일 최대량 | daily\_max\_raw |
| 최소 연령(개월) | age\_min\_months | 최소 간격(시간) | min\_interval\_hours |
| 최대 연령(개월) | age\_max\_months | 복용 시점 | timing |
| 조건 | condition\_text | 투여 방법 | route |
| 1회 최소량 | dose\_min | 투여 기간 | duration |
| 1회 최대량 | dose\_max | 증감 문구 | adjustment\_text |
| 단위 | dose\_unit | 안내 문장 | guide\_text |
| 1회량 원문 | dose\_raw | 안내 태그 | guide\_tags (JSON 목록) |
| 추출 신뢰도 | confidence (HIGH/MEDIUM/LOW) | 근거 원문 | source\_text |

### 부작용 시트 → drug\_side\_effects

순번 → seq, 유형 → kind, 빈도 → frequency, 빈도 근거 → frequency\_basis, 부작용 → effect, 표준 용어 → standard\_term, 쉬운 표현 → easy\_term, 상세 → detail, 계통 → body\_system, 대상 → target, 조건 → condition, 비고 → note

원본 행 열은 적재하지 않습니다.

### 처치방법 시트 → drug\_actions

| 엑셀 열 | 컬럼 | 비고 |
| :---- | :---- | :---- |
| 출처 | section | F 경고→WARNING, G 주의사항→CAUTION, H 상호작용→INTERACTION, I 부작용→SIDE\_EFFECT |
| 빈도 | frequency |  |
| 대상 | target | **빈칸(NULL) \= 그 약을 쓰는 모든 환자** |
| 조건 | condition |  |
| 처치내용 | action | 7장 데이터 문제 참고 |
| 조치 분류 | action\_type | 상호작용 행에만 있음 |

원본 행 열은 적재하지 않습니다.

---

## 3\. 값 변환 규칙

| 항목 | 규칙 | 이유 |
| :---- | :---- | :---- |
| 품목코드 | 엑셀 숫자 → 문자열. 9자리 숫자가 아니면 적재 중단 | 엑셀이 코드를 숫자로 저장해 앞자리 0이 사라질 위험 |
| 빈 값 | 빈 문자열·공백만 있는 칸은 NULL |  |
| 원문 | 시트 값 그대로 raw\_text에 저장 (가공하지 않음) | 운전주의 문장 위치(offset)의 기준이므로 |
| 1회 최소·최대량 | 소수 넷째 자리까지 (numeric(10,4)) | 2/3병 \= 0.6667 같은 값 153건. ERD의 소수 둘째 자리로는 잘림 |
| 정수 열 | 소수가 있으면 적재 중단 |  |
| 날짜 | 엑셀 날짜 → date |  |
| 태그 | 쉼표로 나눠 JSON 목록. "소화불량, 구역·구토" → \["소화불량", "구역·구토"\] |  |
| 제품명 정규화 | item\_name\_normalized \= NFKC(전각→반각) \+ 공백 제거 \+ 영문 소문자. 괄호 안 성분명은 유지 | 검색·OCR 매칭용. 다른 표기는 drug\_aliases에서 처리 |

원문 시트는 원본(e\_drug\_data\_all.xlsx)에서 공백만 정리한 버전입니다(NBSP→공백, 앞뒤 공백 정리). DB에는 이 버전이 들어갑니다. 일부 원문은 끝에 줄바꿈이 있고, 앞에 공백이 남은 원문도 10건 있습니다.

### seq (품목 안 행 번호)

| 테이블 | seq 기준 | 최댓값 |
| :---- | :---- | ----: |
| drug\_symptoms | 시트의 순번 | 28 |
| drug\_side\_effects | 시트의 순번 | 125 |
| drug\_dosages | 품목 안 시트 행 순서 (1부터) | 16 |
| drug\_actions | 품목 안 시트 행 순서 (1부터) | 126 |

(drug\_id, seq)는 UNIQUE입니다. 한 파일 안에서 키가 겹치면 적재를 중단합니다.

---

## 4\. 적재 방식 (upsert)

다시 적재해도 **id가 바뀌지 않도록** "있으면 수정, 없으면 추가"로 넣습니다. 나중에 복약 기록(medications.drug\_id)과 답변 근거(guide\_sources, message\_sources)가 이 id를 참조하기 때문입니다.

| 테이블 | 같은 행을 찾는 기준 |
| :---- | :---- |
| drugs | item\_seq |
| drug\_texts | (drug\_id, section, source) |
| 나머지 하위 테이블 | (drug\_id, seq) |

- 값이 실제로 달라진 행만 수정합니다. updated\_at도 그때만 바뀝니다.  
- 내용이 바뀐 행은 verified를 FALSE로 되돌립니다 (다시 검수 필요).  
- 엑셀에서 사라진 **하위 행은 삭제**합니다. 다른 테이블이 그 행을 참조하고 있으면 외래키가 막아 적재 전체가 취소됩니다.  
- 엑셀에 없는 **품목(drugs)은 지우지 않고** 개수만 알립니다.  
- 엑셀이 채우지 않는 컬럼(ingredient\_code 등)은 덮어쓰지 않습니다.  
- 전체가 한 트랜잭션입니다. 마지막 검증(테이블별 행 수, 섹션별 원문 수, 빈 값)이 어긋나면 전부 취소됩니다.

**주의: seq 밀림.** 하위 행은 행마다 고유 번호가 없어 "품목 안 몇 번째 행"으로 찾습니다. 엑셀 중간에 행이 빠지거나 끼면 뒤 행이 밀려 **같은 id에 다른 내용**이 들어갑니다. 엑셀을 갱신할 때는 \--preview로 "수정" 수를 먼저 확인하세요. 답변 근거 테이블을 설계할 때 대응 방법을 정합니다 (인용 문장을 함께 저장하는 방안 등).

```sh
uv run --with openpyxl python scripts/load_e_yak.py --file 엑셀경로 --dry-run   # DB 없이 변환만
uv run --with openpyxl python scripts/load_e_yak.py --file 엑셀경로 --preview   # DB에 적용해 집계를 본 뒤 취소
uv run --with openpyxl python scripts/load_e_yak.py --file 엑셀경로             # 적용
```

---

## 5\. 운전주의 분류

drugs에 두 기준을 모두 저장합니다. 서비스에서 어느 기준을 쓸지는 팀 회의 안건입니다 (LLM 파트 의견: 경고 표시는 넓게, 문장 강도 판단에는 엄격).

| 코드 | 유형 | 결과 화면 표시 | 엄격 | 넓게 |
| :---- | :---- | :---- | ----: | ----: |
| DW-01 | 운전 회피 관련 명시적 경고 | 공식 문구에 따른 운전 회피 안내 | 51 | 51 |
| DW-02 | 졸음·진정 관련 주의 | 졸음 주의 | 398 | 1,116 |
| DW-03 | 어지러움·시각·인지기능 관련 주의 | 운전 관련 증상 주의 | 172 | 894 |
| DW-04 | 운전 관련 정보 미확인 | 확인 필요 | 4,109 | 2,669 |

- 유형과 화면 표시 문구는 요구사항 정의서 8장 그대로이며, DB가 아니라 app/models/drugs.py의 DRIVING\_CODE\_INFO에 한 곳만 둡니다.  
- 팀 회의 결정: 운전주의 안내는 **의약품 원문 문구**로 보여 줍니다. 근거 문장은 drug\_driving\_warnings(문장, 섹션, drug\_texts.raw\_text 기준 위치)에 넣을 예정이며, 어떤 문장을 넣을지는 팀 논의 후 정합니다. 그전까지 비어 있습니다.  
- 참고: 원문에 "운전·기계조작"이 들어 있는 품목(넓게 기준)은 DW-01 51/51, DW-02 524/1,116, DW-03 44/894, DW-04 0입니다.

---

## 6\. 조회 형식 (품목 묶음 JSON)

get\_drug\_bundles(item\_seqs) (scripts/export\_drug\_bundle.py)가 품목 하나를 JSON 하나로 묶습니다. NULL 필드는 뺍니다. 형식이 확정되면 app/repositories로 옮깁니다.

```json
{
  "item_seq": "202106092",
  "item_name": "...",
  "entp_name": "...",
  "source": "식약처 e약은요",
  "source_updated_at": "2024-01-01",
  "driving": {
    "code_strict": "DW-04", "type_strict": "운전 관련 정보 미확인", "label_strict": "확인 필요",
    "code_broad": "DW-04", "type_broad": "운전 관련 정보 미확인", "label_broad": "확인 필요",
    "warnings": []
  },
  "symptom_tags": ["..."],
  "pill_image_url": "...",
  "texts": {"WARNING": {"text_id": 18413, "raw_text": "..."}},
  "symptoms": [], "dosages": [{"dosage_id": 1, "...": "..."}], "side_effects": [], "actions": []
}
```

답변 출처(근거)로 남길 id (재적재해도 바뀌지 않음, 단 4장 seq 밀림 참고)

| 키 | 가리키는 행 |
| :---- | :---- |
| texts.{섹션}.text\_id | drug\_texts.id |
| dosages\[\].dosage\_id | drug\_dosages.id |
| driving.warnings\[\].warning\_id | drug\_driving\_warnings.id |

원문은 뒤 공백만 지워 내보냅니다. 앞을 지우면 문장 위치가 DB 원문과 어긋나기 때문입니다.

---

## 7\. 알려진 데이터 문제

DB에는 시트 값을 그대로 넣었습니다. 고칠 곳은 정제 결과(엑셀)이며, 고친 엑셀은 같은 명령으로 다시 적재하면 됩니다.

| 문제 | 규모 | 영향 | 상태 |
| :---- | :---- | :---- | :---- |
| 처치방법 처치내용에 다른 대상이 섞임. 예) 타이레놀정500 상호작용: "투여 환자, 와파린, 플루클록사실린 복용 환자 의사, 약사 상의" | 최소 180행·70품목 (상호작용 135, 주의사항 45\) | 와파린 등이 target에 없어 대상으로 찾을 수 없음 | 정제 담당 확인 요청 |
| 처치내용에 말끝만 남음. 예) "복용 환자 의사, 약사 상의" | 약 2,100행 | 의미는 맞지만 문구가 지저분함 | 같이 확인 요청 |
| 처치방법 대상 이어 붙임 의심. 예) 활명수 "약 1개월 복용 후 증상 미개선 시 즉각 복용 중지"가 "임부, 임신 가능 여성" 등 행마다 반복 | 대상 빈칸 584행뿐 (108,408행 중) | "대상 빈칸 \= 모든 환자" 규칙이 제대로 쓰이지 않았을 수 있음 | 확인 요청 |
| 처치방법에 완전히 같은 행 | 294행 (전부 상호작용) | 중복 안내 | 지우지 않고 넣음, 의도 확인 요청 |
| 경고(F) 처치 행 감소 | 5,837 → 2,114 |  | 이유 확인 요청 |

챗봇 쪽 대응: 상호작용 질문에는 actions만 쓰지 말고 INTERACTION 원문 문장을 함께 넘깁니다 (원문에는 빠진 대상이 들어 있음). action\_type은 상호작용 행에만 있습니다.