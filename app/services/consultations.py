"""의료진 상담 질문지·카드 생성 (템플릿 기반, LLM 교체 가능)."""

import html
import time
from typing import Any

from fastapi import HTTPException, status

from app.models.enums import JobStatus
from app.models.guides import ConsultQuestionnaire
from app.models.medications import Medication
from app.models.users import User, UserLifeProfile
from app.services.drug_text import SECTION_INTERACTION
from app.services.med_context import DrugContext, build_contexts, dose_text, frequency_text, profile_snapshot

MODEL = "rule-template"
PROMPT_VERSION = "consult-rule-v1"
NOTICE = "이 질문지는 진료·상담 때 참고하도록 정리한 것이며 의학적 판단을 대신하지 않습니다."


def build_questions(
    contexts: list[DrugContext], profile: dict[str, Any] | None, discomfort: str | None, others: str | None
) -> list[str]:
    questions: list[str] = []
    job = (profile or {}).get("occupation") or "운전"
    for ctx in contexts:
        if ctx.driving_code != "DW-04":
            questions.append(
                f"{ctx.name} 복용 중 졸음·어지러움 안내가 있는데, {job} 일정에 맞춰 복용 시간을 조정해도 될까요?"
            )
    if profile and profile.get("work_start_time") and profile.get("work_end_time"):
        questions.append(
            f"근무 시간이 {profile['work_start_time']}~{profile['work_end_time']}인데, 이 시간에 맞는 복용 시간을 알려주실 수 있나요?"
        )
    if discomfort:
        questions.append(f"최근 '{discomfort}' 증상이 있는데, 복용 중인 약과 관련이 있을까요?")
    if others:
        questions.append(f"함께 먹고 있는 '{others}'를 지금 약과 같이 복용해도 괜찮을까요?")
    for ctx in contexts:
        if ctx.sections.get(SECTION_INTERACTION):
            questions.append(f"{ctx.name}과 함께 피해야 할 약이나 음식을 다시 확인하고 싶어요.")
            break
    questions.append("복용 기간이 끝난 뒤에도 계속 먹어야 하는지, 언제 다시 진료를 받으면 될까요?")
    return list(dict.fromkeys(questions))


class ConsultationService:
    async def create(self, user: User, discomfort: str | None, others: str | None) -> ConsultQuestionnaire:
        started = time.perf_counter()
        meds = await Medication.filter(user_id=user.id, is_active=True).order_by("id")
        contexts = await build_contexts(meds)
        profile = profile_snapshot(await UserLifeProfile.get_or_none(user_id=user.id))
        questions = build_questions(contexts, profile, discomfort, others)
        card = {
            "title": "의료진 상담 질문지",
            "patient_context": profile,
            "medications": [
                {
                    "name": c.name,
                    "dosage": " ".join(x for x in (dose_text(c.medication), frequency_text(c.medication)) if x),
                }
                for c in contexts
            ],
            "questions": questions,
            "notice": NOTICE,
        }
        return await ConsultQuestionnaire.create(
            user=user,
            discomfort_text=discomfort,
            other_medications_text=others,
            input_snapshot={"medication_ids": [m.id for m in meds], "life_profile": profile},
            questions=questions,
            card_content=card,
            safety_passed=True,
            model=MODEL,
            prompt_version=PROMPT_VERSION,
            latency_ms=int((time.perf_counter() - started) * 1000),
            status=JobStatus.DONE,
        )

    async def get(self, user: User, questionnaire_id: int) -> ConsultQuestionnaire:
        q = await ConsultQuestionnaire.get_or_none(id=questionnaire_id, user_id=user.id)
        if q is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="상담 질문지를 찾을 수 없습니다.")
        return q


def render_card_html(card: dict[str, Any]) -> str:
    """인쇄·PDF 저장용 HTML (브라우저에서 '인쇄 → PDF로 저장')."""
    e = html.escape
    meds = "".join(f"<li><b>{e(m['name'])}</b> {e(m['dosage'] or '')}</li>" for m in card.get("medications", []))
    questions = "".join(f"<li>{e(q)}</li>" for q in card.get("questions", []))
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>{e(card.get("title", ""))}</title>
<style>body{{font-family:system-ui,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;max-width:640px;margin:32px auto;padding:0 16px;color:#0E2A2B}}
h1{{font-size:22px}}h2{{font-size:16px;margin-top:24px}}li{{margin:6px 0}}.notice{{font-size:12px;color:#4F6968;margin-top:24px}}</style>
</head><body><h1>{e(card.get("title", ""))}</h1>
<h2>복용 중인 약</h2><ul>{meds or "<li>등록된 약 없음</li>"}</ul>
<h2>여쭤볼 질문</h2><ol>{questions}</ol>
<p class="notice">{e(card.get("notice", ""))}</p></body></html>"""
