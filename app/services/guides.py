"""개인 맞춤 복약·운전 주의·생활 가이드 생성.

템플릿 생성기(TemplateGuideGenerator)는 API 키 없이도 동작한다.
ANTHROPIC_API_KEY가 있으면 LLM 생성기(app/services/guide_llm.py)가 템플릿 결과의 문장만 쉽게 다시 쓴다.
"""

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from fastapi import HTTPException, status
from tortoise.transactions import in_transaction

from app.core import default_logger
from app.models.enums import JobStatus
from app.models.guides import FeedbackReason, Guide, GuideFeedback, GuideSource, HealthContent, RatingType, SourceType
from app.models.medications import Medication
from app.models.users import AlcoholFrequency, DrivingFrequency, User, UserLifeProfile
from app.services.driving_warning import DW_LABEL, SAFETY_NOTICE, overall_code
from app.services.drug_text import SECTION_INTERACTION, SECTION_WARNING, split_sentences
from app.services.med_context import DrugContext, build_contexts, dose_text, frequency_text, profile_snapshot

SAFETY_DISCLAIMER = (
    "이 가이드는 식약처 공식 허가정보를 바탕으로 정리한 참고 안내입니다. "
    "처방 변경이나 복용 중단은 반드시 의사·약사와 상의하세요."
)
# SAF-001: 생성 문장에 임의 중단·용량 변경 권고가 들어가면 차단
_FORBIDDEN = re.compile(r"(복용|약)을?\s*(중단|끊)(하세요|하십시오|해도\s*됩니다)|용량을\s*(늘리|줄이)세요")


@dataclass
class GenerationResult:
    content: dict[str, Any]
    sources: list[tuple[SourceType, int]] = field(default_factory=list)


class GuideGenerator(Protocol):
    model: str
    prompt_version: str
    temperature: float | None

    async def generate(self, contexts: list[DrugContext], profile: dict[str, Any] | None) -> GenerationResult: ...


def life_rules(contexts: list[DrugContext], profile: dict[str, Any] | None) -> list[tuple[str, str, str]]:
    """(제목, 내용, 근거) 목록."""
    all_text = " ".join(" ".join(c.sections.values()) for c in contexts)
    classes = " ".join((c.drug.class_name or "") for c in contexts if c.drug)
    tips: list[tuple[str, str, str]] = []
    if "자몽" in all_text:
        names = [c.name for c in contexts if "자몽" in " ".join(c.sections.values())]
        tips.append(
            (
                "자몽·자몽주스 피하기",
                f"{', '.join(names)} 복용 중에는 자몽과 자몽주스를 피하세요.",
                "공식 상호작용 문구",
            )
        )
    if re.search(r"술|음주|알코올", all_text):
        body = "복용하는 동안에는 음주를 피하는 것이 좋아요."
        if profile and profile.get("alcohol_frequency") not in (None, AlcoholFrequency.NONE):
            body += " 평소 음주를 하신다면 복용 기간에는 특히 주의하세요."
        tips.append(("약과 음주", body, "공식 주의사항 문구"))
    driving_codes = [c.driving_code for c in contexts]
    if overall_code(driving_codes) != "DW-04":
        body = "졸음·어지러움이 느껴지면 운전을 미루고 충분히 쉬세요."
        frequent = profile and profile.get("driving_frequency") in (
            DrivingFrequency.DAILY,
            DrivingFrequency.WEEKLY_3_PLUS,
        )
        if frequent or (profile and profile.get("occupation")):
            body += " 운전 일정이 잦다면 복용 시간을 의사·약사와 상의해 보세요."
        tips.append(("졸음과 운전", body, "운전 주의 분석 결과"))
    if "혈압" in classes:
        tips.append(("혈압 관리와 나트륨", "국물 요리 등 짠 음식을 줄이면 혈압 관리에 도움이 돼요.", "건강정보"))
    tips.append(("복약 시간 지키기", "매일 같은 시간에 복용하면 잊지 않고 복용하기 쉬워요.", "건강정보"))
    return tips


class TemplateGuideGenerator:
    model = "rule-template"
    prompt_version = "guide-rule-v1"
    temperature: float | None = None

    async def generate(self, contexts: list[DrugContext], profile: dict[str, Any] | None) -> GenerationResult:
        sources: list[tuple[SourceType, int]] = []
        guides = []
        for ctx in contexts:
            med = ctx.medication
            if ctx.drug:
                sources.append((SourceType.DRUG, ctx.drug.id))
            sources += [(SourceType.DOSAGE, d.id) for d in ctx.dosages]
            sources += [(SourceType.DRIVING_WARNING, w.id) for w in ctx.warnings]
            cautions = [
                {"type": section, "text": sentence}
                for section in (SECTION_WARNING, SECTION_INTERACTION)
                for sentence, _, _ in split_sentences(ctx.sections.get(section))[:2]
            ]
            guides.append(
                {
                    "medication_id": med.id,
                    "item_seq": ctx.drug.item_seq if ctx.drug else None,
                    "item_name": ctx.name,
                    "easy_summary": (ctx.drug.easy_summary or ctx.efficacy) if ctx.drug else None,
                    # SAF-005/NFR-011: 수치·단위·횟수는 처방 원문 값을 그대로 사용
                    "dosage_card": {
                        "dose_per_intake": dose_text(med),
                        "daily_frequency": frequency_text(med),
                        "administration_route": med.route,
                        "duration_days": med.total_days,
                        "conditional_note": med.condition_text,
                        "prescribed_dosage_raw": med.prescription_text,
                        "official_dosage_raw": ctx.official_dosage,
                        "dosage_basis": "PERSONAL_PRESCRIPTION" if med.dose_per_time else "OFFICIAL_LABEL",
                    },
                    "driving": ctx.driving(),
                    "cautions": cautions,
                    "source": ctx.citation(),
                }
            )

        tips = life_rules(contexts, profile)
        contents = {c.title: c for c in await HealthContent.filter(title__in=[t[0] for t in tips])}
        sources += [(SourceType.HEALTH_INFO, contents[t[0]].id) for t in tips if t[0] in contents]

        overall = overall_code([c.driving_code for c in contexts])
        meds = [c.medication for c in contexts]
        content = {
            "prescription_summary": {
                "max_duration_days": max((m.total_days or 0 for m in meds), default=0) or None,
                "total_drug_count": len(meds),
            },
            "driving_overall": {
                "caution_code": overall,
                "display_label": DW_LABEL[overall][1],
                "safety_notice": SAFETY_NOTICE,
            },
            "medication_guides": guides,
            "life_guides": [{"title": t, "body": b, "basis": basis} for t, b, basis in tips],
            "safety_disclaimer": SAFETY_DISCLAIMER,
        }
        return GenerationResult(content=content, sources=sources)


def get_guide_generator() -> GuideGenerator:
    """LLM 키가 있으면 LLM 생성기(문장만 LLM, 숫자·근거는 템플릿), 없으면 템플릿 생성기.
    model·prompt_version이 캐시 키에 들어가므로 생성기가 바뀌면 가이드도 새로 만든다."""
    from app.services.chatbot import llm
    from app.services.guide_llm import LLMGuideGenerator  # guide_llm이 이 모듈을 import하므로 여기서 불러옴

    return LLMGuideGenerator() if llm.is_available() else TemplateGuideGenerator()


def check_safety(content: dict[str, Any]) -> None:
    text = json.dumps(content, ensure_ascii=False)
    if _FORBIDDEN.search(text):
        raise ValueError("안전 필터: 복용 중단·용량 변경 권고 문구가 포함되어 생성 결과를 차단했습니다.")


async def _target_medications(user: User, medication_ids: list[int] | None) -> list[Medication]:
    query = Medication.filter(user_id=user.id, is_active=True)
    if medication_ids:
        query = query.filter(id__in=medication_ids)
    meds = await query.order_by("id")
    if medication_ids and len(meds) != len(set(medication_ids)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="확인(저장)되지 않았거나 존재하지 않는 복약 항목이 있습니다.",
        )
    if not meds:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="확인된 복약 항목이 없습니다. 처방전 인식 결과를 먼저 확인·저장해 주세요.",
        )
    return meds


class GuideService:
    def __init__(self) -> None:
        self.generator: GuideGenerator = get_guide_generator()

    async def request(self, user: User, medication_ids: list[int] | None, regenerate: bool) -> tuple[Guide, bool]:
        """(가이드, 새로 생성 여부). 같은 입력이면 기존 가이드를 그대로 반환."""
        meds = await _target_medications(user, medication_ids)
        contexts = await build_contexts(meds)
        profile = profile_snapshot(await UserLifeProfile.get_or_none(user_id=user.id))
        snapshot = {"medications": [c.snapshot() for c in contexts], "life_profile": profile}
        raw = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, default=str)
        input_hash = hashlib.sha256(
            f"{raw}|{self.generator.prompt_version}|{self.generator.model}".encode()
        ).hexdigest()

        previous = (
            await Guide.filter(
                user_id=user.id,
                input_hash=input_hash,
                prompt_version=self.generator.prompt_version,
                model=self.generator.model,
                status=JobStatus.DONE,
            )
            .order_by("-id")
            .first()
        )
        if previous and not regenerate:
            return previous, False

        guide = await Guide.create(
            user=user,
            regenerated_from=previous if regenerate else None,
            input_hash=input_hash,
            input_snapshot=snapshot,
            model=self.generator.model,
            prompt_version=self.generator.prompt_version,
            temperature=self.generator.temperature,
        )
        return guide, True

    async def generate(self, guide_id: int) -> None:
        guide = await Guide.get_or_none(id=guide_id)
        if guide is None or guide.status != JobStatus.PENDING:
            return
        guide.status = JobStatus.PROCESSING
        await guide.save(update_fields=["status"])
        started = time.perf_counter()
        try:
            med_ids = [m["medication_id"] for m in guide.input_snapshot["medications"]]
            meds = await Medication.filter(id__in=med_ids).order_by("id")
            contexts = await build_contexts(meds)
            result = await self.generator.generate(contexts, guide.input_snapshot.get("life_profile"))
            check_safety(result.content)
            async with in_transaction():
                for source_type, ref_id in dict.fromkeys(result.sources):
                    ref: dict[str, Any] = {_SOURCE_FIELD[source_type]: ref_id}
                    await GuideSource.create(guide=guide, source_type=source_type, **ref)
                guide.content = result.content
                guide.status = JobStatus.DONE
                guide.latency_ms = int((time.perf_counter() - started) * 1000)
                await guide.save()
        except Exception as exc:
            default_logger.exception("가이드 생성 실패 (guide_id=%s)", guide_id)
            guide.status = JobStatus.FAILED
            guide.error_message = f"{type(exc).__name__}: {exc}"
            guide.latency_ms = int((time.perf_counter() - started) * 1000)
            await guide.save()

    async def get(self, user: User, guide_id: int) -> Guide:
        guide = await Guide.get_or_none(id=guide_id, user_id=user.id)
        if guide is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="가이드를 찾을 수 없습니다.")
        return guide

    async def list_for_user(self, user: User, limit: int) -> list[Guide]:
        return await Guide.filter(user_id=user.id).order_by("-id").limit(limit)

    async def add_feedback(
        self, user: User, guide_id: int, rating: RatingType, reason: FeedbackReason | None, comment: str | None
    ) -> GuideFeedback:
        guide = await self.get(user, guide_id)
        return await GuideFeedback.create(
            guide=guide,
            user=user,
            rating=rating,
            reason=reason,
            comment=comment,
            model=guide.model,
            prompt_version=guide.prompt_version,
        )


_SOURCE_FIELD = {
    SourceType.DRUG: "drug_id",
    SourceType.DOSAGE: "dosage_id",
    SourceType.DRIVING_WARNING: "driving_warning_id",
    SourceType.HEALTH_INFO: "health_content_id",
}
